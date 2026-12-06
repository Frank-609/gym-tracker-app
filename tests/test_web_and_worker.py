import dataclasses

import pytest
from conftest import TODAY, day, make_workbook
from fastapi.testclient import TestClient

from overload import config, worker
from overload.config import POISON_QUEUE, RAW_CONTAINER, REPORTS_CONTAINER
from overload.storage import LocalStorage
from overload.web import create_app


@pytest.fixture
def storage(settings):
    return LocalStorage(settings)


@pytest.fixture
def with_sheet(settings, workbook, monkeypatch):
    monkeypatch.setattr(worker, "download_sheet", lambda url: workbook)
    return dataclasses.replace(settings, sheet_url="https://example.test/sheet.xlsx")


def test_health(settings, storage):
    assert TestClient(create_app(settings, storage)).get("/health").json() == {"status": "ok"}


def test_data_freshness(with_sheet, storage):
    client = TestClient(create_app(with_sheet, storage))
    assert client.get("/health/data").status_code == 503  # no sync yet
    worker.sync(with_sheet, storage, today=TODAY)
    fresh = client.get("/health/data")
    assert fresh.status_code == 200 and fresh.json()["age_minutes"] == 0


def test_dashboard_before_first_sync(settings, storage):
    assert "No data yet" in TestClient(create_app(settings, storage)).get("/").text


def test_sync_button_queue_worker_dashboard(with_sheet, storage):
    client = TestClient(create_app(with_sheet, storage))
    assert client.post("/sync", follow_redirects=False).status_code == 303
    assert worker.drain(with_sheet, storage, TODAY)

    page = client.get("/").text
    assert "Next session" in page and "Bench" in page and "BW + 5 kg" in page
    assert len(client.get("/api/sets", params={"week": 3}).json()) == 3
    assert storage.get_blob(REPORTS_CONTAINER, "weekly/week-03.md")
    assert list((storage.root / RAW_CONTAINER).rglob("*.xlsx"))  # raw snapshot kept


def test_deleted_set_disappears_from_table(with_sheet, storage, workbook, monkeypatch):
    worker.sync(with_sheet, storage, TODAY)
    assert len(storage.query("sets", "week-01")) == 5
    monkeypatch.setattr(worker, "download_sheet", lambda url: make_workbook([[day(1), 1, 1, "Bench", 1, 8, 60]]))
    worker.sync(with_sheet, storage, TODAY)
    assert len(storage.query("sets", "week-01")) == 1


def test_token_protects_sync(settings, storage):
    client = TestClient(create_app(dataclasses.replace(settings, admin_token="s3cret"), storage))
    assert client.post("/sync", data={"token": "wrong"}).status_code == 403
    assert client.post("/sync", data={"token": "s3cret"}, follow_redirects=False).status_code == 303


@pytest.fixture
def key_vault(settings, monkeypatch):
    """Settings as in Azure (KEY_VAULT_URL set), with a fake vault that counts its reads."""
    secrets, reads = {}, []

    def read(vault_url, name):
        reads.append(name)
        return secrets.get(name)

    monkeypatch.setattr(config, "_read_key_vault", read)
    monkeypatch.setattr(config, "_secret_cache", {})
    return dataclasses.replace(settings, key_vault_url="https://kv.example.test/"), secrets, reads


def test_secrets_come_from_key_vault_and_are_cached(key_vault):
    settings, secrets, reads = key_vault
    secrets["sheet-url"] = "https://example.test/sheet.xlsx"
    assert config.get_secret(settings, "sheet-url") == "https://example.test/sheet.xlsx"
    assert config.get_secret(settings, "sheet-url") == "https://example.test/sheet.xlsx"
    assert reads == ["sheet-url"]  # the second call used the cache
    local = dataclasses.replace(settings, sheet_url="https://local.test/x.xlsx")
    assert config.get_secret(local, "sheet-url") == "https://local.test/x.xlsx"  # environment wins


def test_sync_button_is_always_protected_in_azure(key_vault, storage):
    settings, secrets, _ = key_vault
    client = TestClient(create_app(settings, storage))
    assert client.post("/sync", data={"token": ""}).status_code == 403  # admin-token not set yet: refuse
    config._secret_cache.clear()
    secrets["admin-token"] = "s3cret"
    assert client.post("/sync", data={"token": "wrong"}).status_code == 403
    assert client.post("/sync", data={"token": "s3cret"}, follow_redirects=False).status_code == 303


def test_failed_sync_keeps_request_then_parks_it(settings, storage, monkeypatch):
    storage.send_message("sync")
    assert not worker.drain(settings, storage)  # no SHEET_URL -> fails
    assert [m[0] for m in storage.receive_messages()] == ["sync"]  # ...and the request is still queued
    monkeypatch.setattr(storage, "receive_messages", lambda: iter([("sync", 6, lambda: None)]))
    assert worker.drain(settings, storage)
    assert (storage.root / "queues" / f"{POISON_QUEUE}.jsonl").exists()


def test_download_requires_https():
    with pytest.raises(ValueError):
        worker.download_sheet("http://example.test/sheet.xlsx")


def test_published_web_page_link_is_turned_into_xlsx_link():
    page = "https://docs.google.com/spreadsheets/d/e/2PACX-abc/pubhtml"
    assert worker.sheet_download_url(page) == "https://docs.google.com/spreadsheets/d/e/2PACX-abc/pub?output=xlsx"
    xlsx = "https://docs.google.com/spreadsheets/d/e/2PACX-abc/pub?output=xlsx"
    assert worker.sheet_download_url(xlsx) == xlsx


def test_html_instead_of_xlsx_gives_a_clear_error(monkeypatch):
    class Page:
        def read(self, n):
            return b"<html>Sign in</html>"

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    class Opener:
        def open(self, url, timeout):
            return Page()

    monkeypatch.setattr(worker.urllib.request, "build_opener", lambda *handlers: Opener())
    with pytest.raises(ValueError, match="Publish to web"):
        worker.download_sheet("https://docs.google.com/spreadsheets/d/e/x/pub?output=xlsx")


def test_banner_change_time_is_kept_until_the_value_changes(settings, storage):
    import io
    import json

    import openpyxl

    def sheet(colour, message):
        wb = openpyxl.load_workbook(io.BytesIO(make_workbook([[day(1), 1, 1, "Bench", 1, 8, 60]])))
        ws = wb.create_sheet("Dashboard Settings")
        ws["B1"], ws["B2"] = colour, message
        buf = io.BytesIO()
        wb.save(buf)
        return buf.getvalue()

    first = worker.process(sheet("green", "hi"), settings, storage, today=TODAY)["live"]
    again = worker.process(sheet("green", "hi"), settings, storage, today=TODAY)["live"]
    assert again["changed_at"] == first["changed_at"]
    changed = worker.process(sheet("red", "hi"), settings, storage, today=TODAY)["live"]
    assert changed["colour"] == "red"
    assert json.loads(storage.get_blob(REPORTS_CONTAINER, "latest.json"))["live"] == changed
    page = TestClient(create_app(settings, storage)).get("/").text
    assert 'class="live live-red"' in page and "hi" in page
    worker.process(sheet("gren", "hi"), settings, storage, today=TODAY)
    page = TestClient(create_app(settings, storage)).get("/").text
    assert 'class="live live-blue"' in page and "colour &#39;gren&#39; is not one of" in page


def test_times_are_shown_in_french_time():
    assert config.local_time("2026-12-06T17:30:00+00:00") == "2026-12-06 18:30 (French time)"
    assert config.local_time("2026-07-14T22:30:00+00:00") == "2026-07-15 00:30 (French time)"  # summer time


def test_pages_and_weekly_report_use_french_time(with_sheet, storage):
    summary = worker.sync(with_sheet, storage, today=TODAY)
    shown = config.local_time(summary["generated_at"])
    page = TestClient(create_app(with_sheet, storage)).get("/").text
    assert f"updated {shown}" in page and "UTC" not in page
    report = storage.get_blob(REPORTS_CONTAINER, f"weekly/week-{summary['current_week']:02d}.md").decode()
    assert f"Generated {shown}" in report


def test_each_page_shows_the_synced_data(with_sheet, storage):
    client = TestClient(create_app(with_sheet, storage))
    for path in ("/", "/next-session", "/progress", "/records"):
        assert "No data yet" in client.get(path).text
    worker.sync(with_sheet, storage, today=TODAY)
    next_page = client.get("/next-session").text
    assert "Week 4, day 1" in next_page and "go up to 65 kg" in next_page
    progress = client.get("/progress").text
    assert "Weekly tonnage" in progress and "Chest" in progress
    assert "62.5 kg × 10" in client.get("/records").text
    assert "Sync requested" not in client.get("/").text
    sent = client.post("/sync", follow_redirects=False)
    assert sent.headers["location"] == "/" and "Max-Age=60" in sent.headers["set-cookie"]
    assert "Sync requested" in client.get("/").text
    client.cookies.clear()  # what the browser does after a minute
    assert "Sync requested" not in client.get("/").text


def test_next_session_page_when_the_program_is_finished(settings, storage):
    program = {1: [("A1", "Bench", 1, 8, 60)]}
    worker.process(make_workbook([[day(1), 1, 1, "Bench", 1, 8, 60]], program), settings, storage, today=TODAY)
    assert "No session planned" in TestClient(create_app(settings, storage)).get("/next-session").text
