"""Runtime configuration and logging.

Every setting comes from an environment variable (12-factor III). Logs go to
stdout (12-factor XI) and, when the Application Insights connection string is
set, are exported there too together with request traces and exceptions.
"""

from __future__ import annotations

import datetime as dt
import logging
import os
from dataclasses import dataclass

# Fixed resource names. Terraform creates the same names in the storage account.
RAW_CONTAINER = "raw-snapshots"   # every downloaded copy of the sheet (lifecycle-managed)
REPORTS_CONTAINER = "reports"     # latest.json + weekly/week-NN.md
QUEUE = "sync-requests"           # "Sync now" button -> worker
POISON_QUEUE = "sync-requests-poison"
SETS_TABLE = "sets"               # one entity per logged set, partitioned by week


@dataclass(frozen=True)
class Settings:
    storage_backend: str = "local"        # "azure" in the cloud, "local" for development and tests
    storage_account: str | None = None    # reached with the managed identity, no keys
    local_data_dir: str = ".data"
    program_start: dt.date = dt.date(2026, 10, 13)  # week 1, day 1
    bodyweight_kg: float = 75.0           # added to weight_kg for bodyweight exercises
    sheet_url: str | None = None          # secret (Key Vault): published .xlsx link of the Google Sheet
    admin_token: str | None = None        # secret (Key Vault): protects the "Sync now" button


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
        sheet_url=_env("SHEET_URL"),
        admin_token=_env("ADMIN_TOKEN"),
    )


def setup_logging(service: str) -> logging.Logger:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    if _env("APPLICATIONINSIGHTS_CONNECTION_STRING"):
        os.environ.setdefault("OTEL_SERVICE_NAME", f"overload-{service}")  # role name in App Insights
        from azure.monitor.opentelemetry import configure_azure_monitor

        configure_azure_monitor(logger_name="overload")
    return logging.getLogger(f"overload.{service}")
