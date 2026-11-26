"""Storage behind one small interface: Azure Blob + Queue + Table in the cloud,
plain files on disk for development and tests.

The Azure backend signs in with the app's managed identity (DefaultAzureCredential
reads AZURE_CLIENT_ID to pick the user-assigned identity): no keys, no connection strings.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Protocol

from .config import QUEUE, Settings

Message = tuple[str, int, Callable[[], None]]  # (text, delivery attempts so far, delete)


def safe_key(text: str) -> str:
    """Table keys may not contain / \\ # ? or control characters."""
    return re.sub(r"[^A-Za-z0-9_-]+", "-", text).strip("-").lower()


class Storage(Protocol):
    def put_blob(self, container: str, name: str, data: bytes, content_type: str = ...) -> None: ...
    def get_blob(self, container: str, name: str) -> bytes | None: ...
    def send_message(self, text: str, queue: str = QUEUE) -> None: ...
    def receive_messages(self) -> Iterator[Message]: ...
    def replace_partition(self, table: str, partition: str, entities: list[dict]) -> None: ...
    def query(self, table: str, partition: str) -> list[dict]: ...


class LocalStorage:
    def __init__(self, settings: Settings):
        self.root = Path(settings.local_data_dir)

    def _file(self, *parts: str) -> Path:
        path = self.root.joinpath(*parts)
        path.parent.mkdir(parents=True, exist_ok=True)
        return path

    def put_blob(self, container, name, data, content_type="application/octet-stream"):
        self._file(container, name).write_bytes(data)

    def get_blob(self, container, name):
        path = self.root / container / name
        return path.read_bytes() if path.exists() else None

    def send_message(self, text, queue=QUEUE):
        with self._file("queues", queue + ".jsonl").open("a") as fh:
            fh.write(text + "\n")

    def receive_messages(self):
        path = self.root / "queues" / (QUEUE + ".jsonl")
        lines = path.read_text().splitlines() if path.exists() else []
        deleted: set[int] = set()
        for i, line in enumerate(lines):
            yield line, 1, (lambda i=i: deleted.add(i))
        # Like Azure: messages that were not deleted stay on the queue.
        if path.exists():
            path.write_text("".join(line + "\n" for i, line in enumerate(lines) if i not in deleted))

    def replace_partition(self, table, partition, entities):
        path = self._file("tables", table + ".json")
        rows = json.loads(path.read_text()) if path.exists() else {}
        rows[partition] = entities
        path.write_text(json.dumps(rows))

    def query(self, table, partition):
        path = self.root / "tables" / (table + ".json")
        return json.loads(path.read_text()).get(partition, []) if path.exists() else []


class AzureStorage:
    def __init__(self, settings: Settings):
        from azure.data.tables import TableServiceClient
        from azure.identity import DefaultAzureCredential
        from azure.storage.blob import BlobServiceClient
        from azure.storage.queue import QueueServiceClient

        if not settings.storage_account:
            raise RuntimeError("STORAGE_ACCOUNT_NAME is required when STORAGE_BACKEND=azure")
        cred = DefaultAzureCredential()
        acct = settings.storage_account
        self.blobs = BlobServiceClient(f"https://{acct}.blob.core.windows.net", credential=cred)
        self.queues = QueueServiceClient(f"https://{acct}.queue.core.windows.net", credential=cred)
        self.tables = TableServiceClient(f"https://{acct}.table.core.windows.net", credential=cred)

    def put_blob(self, container, name, data, content_type="application/octet-stream"):
        from azure.storage.blob import ContentSettings

        self.blobs.get_blob_client(container, name).upload_blob(
            data, overwrite=True, content_settings=ContentSettings(content_type=content_type))

    def get_blob(self, container, name):
        from azure.core.exceptions import ResourceNotFoundError

        try:
            return self.blobs.get_blob_client(container, name).download_blob().readall()
        except ResourceNotFoundError:
            return None

    def send_message(self, text, queue=QUEUE):
        self.queues.get_queue_client(queue).send_message(text)

    def receive_messages(self):
        client = self.queues.get_queue_client(QUEUE)
        for msg in client.receive_messages(visibility_timeout=300):
            yield msg.content, msg.dequeue_count, (lambda m=msg: client.delete_message(m))

    def replace_partition(self, table, partition, entities):
        """Make the partition hold exactly `entities`, so a set deleted in the sheet
        disappears here too. Batches of 100 = the Table service's transaction limit."""
        client = self.tables.get_table_client(table)
        keep = {e["RowKey"] for e in entities}
        existing = client.query_entities("PartitionKey eq @p", parameters={"p": partition},
                                         select=["PartitionKey", "RowKey"])
        ops = [("delete", e) for e in existing if e["RowKey"] not in keep]
        ops += [("upsert", e, {"mode": "replace"}) for e in entities]
        for i in range(0, len(ops), 100):
            client.submit_transaction(ops[i:i + 100])

    def query(self, table, partition):
        client = self.tables.get_table_client(table)
        return list(client.query_entities("PartitionKey eq @p", parameters={"p": partition}))


def get_storage(settings: Settings) -> Storage:
    return AzureStorage(settings) if settings.storage_backend == "azure" else LocalStorage(settings)
