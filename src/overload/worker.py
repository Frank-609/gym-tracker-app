"""Background worker: one image with the web app, started with a different command.

    python -m overload.worker sync                 # scheduled: download the sheet and analyse it
    python -m overload.worker sync --file x.xlsx   # same, from a local file (development)
    python -m overload.worker drain                # queue-triggered: handle "Sync now" requests

A run keeps a raw copy of the sheet in Blob storage, writes every logged set to
Table storage, and writes the analysis (latest.json + a weekly Markdown report)
to Blob storage, where the web app reads it. The exit code is non-zero when a run
fails, so failed job executions show up in monitoring.
"""

from __future__ import annotations

import datetime as dt
import json
import sys
import urllib.request
from collections import defaultdict
from pathlib import Path

from opentelemetry import propagate, trace
from opentelemetry.context import Context
from opentelemetry.instrumentation.utils import suppress_http_instrumentation

from . import analysis
from .config import (
    POISON_QUEUE,
    RAW_CONTAINER,
    REPORTS_CONTAINER,
    SETS_TABLE,
    SHEET_URL_SECRET,
    TIMEZONE,
    Settings,
    get_secret,
    load_settings,
    setup_logging,
)
from .parsing import read_workbook
from .storage import Storage, get_storage, safe_key

log = setup_logging("worker")
tracer = trace.get_tracer("overload.worker")

MAX_DOWNLOAD_BYTES = 10 * 1024 * 1024
MAX_ATTEMPTS = 5  # a message that keeps failing is parked so it cannot re-trigger the job forever


PUBLISH_HELP = ("In Google Sheets: File > Share > Publish to web > Entire document > "
                "Microsoft Excel (.xlsx) > Publish, and use that link as SHEET_URL.")


class _HttpsOnlyRedirects(urllib.request.HTTPRedirectHandler):
    """Google answers the published link with a redirect: follow it, but never to plain http."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not newurl.startswith("https://"):
            raise ValueError(f"Refusing to follow a redirect to a non-https address: {newurl[:60]}")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def sheet_download_url(url: str) -> str:
    """Accept the 'web page' variant of a published link too: .../pubhtml -> .../pub?output=xlsx."""
    url = url.strip()
    if "/pubhtml" in url:
        url = url.split("/pubhtml")[0] + "/pub?output=xlsx"
    return url


def download_sheet(url: str) -> bytes:
    url = sheet_download_url(url)
    if not url.startswith("https://"):
        raise ValueError("SHEET_URL must be an https:// link")
    opener = urllib.request.build_opener(_HttpsOnlyRedirects)
    with (tracer.start_as_current_span("download sheet", kind=trace.SpanKind.CLIENT),
          suppress_http_instrumentation(), opener.open(url, timeout=30) as resp):
        data = resp.read(MAX_DOWNLOAD_BYTES + 1)
    if len(data) > MAX_DOWNLOAD_BYTES:
        raise ValueError("Sheet is larger than 10 MB")
    if not data.startswith(b"PK"):  # .xlsx files are zip archives; anything else is an HTML/error page
        raise ValueError(f"SHEET_URL did not return an .xlsx file. {PUBLISH_HELP}")
    return data


def process(data: bytes, settings: Settings, storage: Storage, today: dt.date | None = None) -> dict:
    """Parse, analyse and store one version of the workbook."""
    wb = read_workbook(data)
    today = today or dt.datetime.now(TIMEZONE).date()
    summary = analysis.summarize(wb, settings.program_start, today, settings.bodyweight_kg)

    by_week: dict[str, list[dict]] = defaultdict(list)
    for s in wb.sets:
        entity = {"PartitionKey": f"week-{s.week:02d}", "RowKey": safe_key(f"d{s.day}-{s.exercise}-s{s.set_no}"),
                  "date": s.date.isoformat(), "week": s.week, "day": s.day, "exercise": s.exercise,
                  "set_no": s.set_no, "reps": s.reps, "weight_kg": s.weight_kg, "rpe": s.rpe, "setting": s.setting}
        by_week[entity["PartitionKey"]].append({k: v for k, v in entity.items() if v not in (None, "")})
    for partition, entities in by_week.items():
        storage.replace_partition(SETS_TABLE, partition, entities)

    if live := summary["live"]:  # remember when this colour and message were first seen
        previous = storage.get_blob(REPORTS_CONTAINER, "latest.json")
        old = json.loads(previous).get("live") if previous else None
        unchanged = old and (old["colour"], old["message"]) == (live["colour"], live["message"])
        live["changed_at"] = old["changed_at"] if unchanged else summary["generated_at"]
        if not unchanged:
            log.info("dashboard settings changed: colour=%s message=%r", live["colour"], live["message"])

    week = summary["current_week"]
    storage.put_blob(REPORTS_CONTAINER, "latest.json", json.dumps(summary, indent=1).encode(), "application/json")
    storage.put_blob(REPORTS_CONTAINER, f"weekly/week-{week:02d}.md",
                     analysis.weekly_report_markdown(summary).encode(), "text/markdown")
    for warning in summary["warnings"]:
        log.warning("data check: %s", warning)
    log.info("sync done: %d sets, %d stalls, %d data warnings, week %d",
             len(wb.sets), len(summary["stalls"]), len(summary["warnings"]), week)
    return summary


def sync(settings: Settings, storage: Storage, today: dt.date | None = None, parent: Context | None = None) -> dict:
    """One run is one trace. After "Sync now", it belongs to the trace of the click (parent)."""
    with tracer.start_as_current_span("sync", context=parent, kind=trace.SpanKind.CONSUMER):
        sheet_url = get_secret(settings, SHEET_URL_SECRET)
        if not sheet_url:
            raise RuntimeError(f"The sheet link is not configured (SHEET_URL, or Key Vault secret {SHEET_URL_SECRET})")
        data = download_sheet(sheet_url)
        storage.put_blob(RAW_CONTAINER, f"{dt.datetime.now(TIMEZONE):%Y/%m/%d/%H%M%S}.xlsx", data)
        return process(data, settings, storage, today)


def drain(settings: Settings, storage: Storage, today: dt.date | None = None) -> bool:
    """Handle every waiting "Sync now" request with a single sync. Returns True on success."""
    pending = []
    for text, attempts, delete in storage.receive_messages():
        if attempts > MAX_ATTEMPTS:
            storage.send_message(text, queue=POISON_QUEUE)
            delete()
            log.error("request moved to %s after %d failed attempts", POISON_QUEUE, attempts - 1)
        else:
            pending.append((text, delete))
    if not pending:
        return True
    try:
        sync(settings, storage, today, parent=propagate.extract({"traceparent": pending[0][0]}))
    except Exception:
        log.exception("sync failed; the request stays on the queue and is retried")
        return False
    for _, delete in pending:
        delete()
    return True


def main(argv: list[str]) -> int:
    settings = load_settings()
    storage = get_storage(settings)
    if argv[1:2] == ["sync"]:
        try:
            if argv[2:3] == ["--file"] and len(argv) > 3:
                process(Path(argv[3]).read_bytes(), settings, storage)
            else:
                sync(settings, storage)
        except Exception:
            log.exception("sync failed")  # sent to Application Insights: the "sync failures" alert
            return 1
        return 0
    if argv[1:2] == ["drain"]:
        return 0 if drain(settings, storage) else 1
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
