"""Runtime configuration and logging.

Every setting comes from an environment variable (12-factor III). Logs go to
stdout (12-factor XI) and, when the Application Insights connection string is
set, are exported there too together with exceptions.
"""

from __future__ import annotations

import datetime as dt
import logging
import os
import time
from dataclasses import dataclass
from zoneinfo import ZoneInfo

TIMEZONE = ZoneInfo("Europe/Paris")  # every date and time in the app; follows summer time

# Fixed resource names. Terraform creates the same names in the storage account.
RAW_CONTAINER = "raw-snapshots"   # every downloaded copy of the sheet (lifecycle-managed)
REPORTS_CONTAINER = "reports"     # latest.json + weekly/week-NN.md
QUEUE = "sync-requests"           # "Sync now" button -> worker
POISON_QUEUE = "sync-requests-poison"
SETS_TABLE = "sets"               # one entity per logged set, partitioned by week

# Key Vault secret names. Terraform never sees their values: they are set with `az keyvault secret set`.
SHEET_URL_SECRET = "sheet-url"  # noqa: S105 (a secret name, not a value): published .xlsx link of the sheet
ADMIN_TOKEN_SECRET = "admin-token"  # noqa: S105 (a secret name, not a value): protects "Sync now"
SECRET_CACHE_SECONDS = 300  # a changed secret is picked up within 5 minutes, without a restart


@dataclass(frozen=True)
class Settings:
    storage_backend: str = "local"        # "azure" in the cloud, "local" for development and tests
    storage_account: str | None = None    # reached with the managed identity, no keys
    local_data_dir: str = ".data"
    program_start: dt.date = dt.date(2026, 10, 13)  # week 1, day 1
    bodyweight_kg: float = 75.0           # added to weight_kg for bodyweight exercises
    key_vault_url: str | None = None      # Azure: secrets are read from Key Vault with the managed identity
    sheet_url: str | None = None          # local development only; in Azure, Key Vault secret sheet-url
    admin_token: str | None = None        # local development only; in Azure, Key Vault secret admin-token


def local_time(iso: str) -> str:
    """'2026-12-06T17:30:00+00:00' -> '2026-12-06 18:30 (French time)'"""
    return f"{dt.datetime.fromisoformat(iso).astimezone(TIMEZONE):%Y-%m-%d %H:%M} (French time)"


def _env(name: str) -> str | None:
    return os.environ.get(name) or None


def load_settings() -> Settings:
    defaults = Settings()
    return Settings(
        storage_backend=_env("STORAGE_BACKEND") or defaults.storage_backend,
        storage_account=_env("STORAGE_ACCOUNT_NAME"),
        local_data_dir=_env("LOCAL_DATA_DIR") or defaults.local_data_dir,
        program_start=dt.date.fromisoformat(_env("PROGRAM_START") or defaults.program_start.isoformat()),
        bodyweight_kg=float(_env("BODYWEIGHT_KG") or defaults.bodyweight_kg),
        key_vault_url=_env("KEY_VAULT_URL"),
        sheet_url=_env("SHEET_URL"),
        admin_token=_env("ADMIN_TOKEN"),
    )


_secret_cache: dict[tuple[str, str], tuple[float, str | None]] = {}


def _read_key_vault(vault_url: str, name: str) -> str | None:
    from azure.core.exceptions import ResourceNotFoundError
    from azure.identity import DefaultAzureCredential  # picks the managed identity named by AZURE_CLIENT_ID
    from azure.keyvault.secrets import SecretClient

    try:
        return SecretClient(vault_url, DefaultAzureCredential()).get_secret(name).value
    except ResourceNotFoundError:
        return None


def get_secret(settings: Settings, name: str) -> str | None:
    """A secret's value: from the environment in local development (SHEET_URL, ADMIN_TOKEN),
    from Key Vault in Azure. Key Vault answers are kept for SECRET_CACHE_SECONDS."""
    local = {SHEET_URL_SECRET: settings.sheet_url, ADMIN_TOKEN_SECRET: settings.admin_token}[name]
    if local or not settings.key_vault_url:
        return local
    key, now = (settings.key_vault_url, name), time.monotonic()
    cached = _secret_cache.get(key)
    if cached is None or now - cached[0] > SECRET_CACHE_SECONDS:
        cached = _secret_cache[key] = (now, _read_key_vault(settings.key_vault_url, name))
    return cached[1]


def setup_logging(service: str) -> logging.Logger:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    if _env("APPLICATIONINSIGHTS_CONNECTION_STRING"):
        os.environ.setdefault("OTEL_SERVICE_NAME", f"overload-{service}")  # role name in App Insights
        from azure.monitor.opentelemetry import configure_azure_monitor

        configure_azure_monitor(logger_name="overload", sampling_ratio=1.0)  # few visitors: keep every trace
    return logging.getLogger(f"overload.{service}")
