import dataclasses
import io

import pytest
from conftest import TODAY
from fastapi.testclient import TestClient
from opentelemetry import trace
from opentelemetry.instrumentation.urllib import URLLibInstrumentor
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from overload import worker
from overload.storage import LocalStorage
from overload.web import create_app

exporter = InMemorySpanExporter()


@pytest.fixture
def spans():
    if not isinstance(trace.get_tracer_provider(), TracerProvider):  # can only be set once
        trace.set_tracer_provider(TracerProvider())
        trace.get_tracer_provider().add_span_processor(SimpleSpanProcessor(exporter))
    exporter.clear()
    return exporter.get_finished_spans


def test_a_page_is_traced_but_not_the_health_check(settings, spans):
    client = TestClient(create_app(settings, LocalStorage(settings)))
    client.get("/health")
    assert not spans()
    client.get("/progress")
    assert [s.name for s in spans()] == ["GET /progress"]


def test_sync_now_is_one_trace_from_the_click_to_the_worker(settings, workbook, spans, monkeypatch):
    monkeypatch.setattr(worker, "download_sheet", lambda url: workbook)
    settings = dataclasses.replace(settings, sheet_url="https://example.test/sheet.xlsx")
    storage = LocalStorage(settings)
    TestClient(create_app(settings, storage)).post("/sync", follow_redirects=False)
    assert worker.drain(settings, storage, TODAY)
    click, run = spans()
    assert (click.name, run.name) == ("POST /sync", "sync")
    assert run.context.trace_id == click.context.trace_id and run.parent.span_id == click.context.span_id


def test_a_failed_sync_is_a_failed_trace(settings, spans):
    storage = LocalStorage(settings)
    storage.send_message("sync")  # a message without a trace still works
    assert not worker.drain(settings, storage)  # no sheet link
    assert [(s.name, s.status.is_ok) for s in spans()] == [("sync", False)]


def test_the_download_has_its_own_step(spans, monkeypatch):
    class Page(io.BytesIO):
        status = code = 200
        reason = msg = "OK"
        version = 11
        headers = {}

        def info(self):
            return self.headers

        def getcode(self):
            return self.status

    URLLibInstrumentor().instrument()
    try:
        monkeypatch.setattr("urllib.request.HTTPSHandler.https_open", lambda self, req: Page(b"PK data"))
        assert worker.download_sheet("https://example.test/sheet.xlsx") == b"PK data"
    finally:
        URLLibInstrumentor().uninstrument()
    assert [(s.name, dict(s.attributes)) for s in spans()] == [("download sheet", {})]
