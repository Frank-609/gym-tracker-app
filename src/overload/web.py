"""Web app: the dashboard, a health endpoint, the sets API, and the "Sync now"
button. It never downloads or parses the sheet itself: it reads what the worker
wrote and hands work to the worker through the queue."""

from __future__ import annotations

import datetime as dt
import hmac
import json
import os
from collections import defaultdict
from pathlib import Path

from fastapi import FastAPI, Form, HTTPException, Request, Response
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from .config import (
    ADMIN_TOKEN_SECRET,
    REPORTS_CONTAINER,
    SETS_TABLE,
    Settings,
    get_secret,
    load_settings,
    setup_logging,
)
from .storage import Storage, get_storage

log = setup_logging("web")
MAX_DATA_AGE_MINUTES = 60  # the worker syncs every 15 minutes; older data means syncs are failing
templates = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))


def create_app(settings: Settings | None = None, storage: Storage | None = None) -> FastAPI:
    settings = settings or load_settings()
    storage = storage or get_storage(settings)
    app = FastAPI(title="Overload Coach", docs_url=None, redoc_url=None, openapi_url=None)
    needs_token = bool(settings.admin_token or settings.key_vault_url)  # in Azure the button is always protected

    @app.get("/health")
    def health():
        """Liveness probe for the App Service health check and the availability alert."""
        return {"status": "ok"}

    @app.get("/health/data")
    def data_freshness(response: Response):
        """Answers 503 when the last successful sync is more than an hour old (the "stale data" alert)."""
        raw = storage.get_blob(REPORTS_CONTAINER, "latest.json")
        last_sync = json.loads(raw)["generated_at"] if raw else None
        age = None
        if last_sync:
            age = (dt.datetime.now(dt.UTC) - dt.datetime.fromisoformat(last_sync)).total_seconds() / 60
        if age is None or age > MAX_DATA_AGE_MINUTES:
            response.status_code = 503
        return {"last_sync": last_sync, "age_minutes": None if age is None else round(age)}

    @app.get("/api/sets")
    def api_sets(week: int):
        """Sets logged in one week, read from Table storage."""
        keep = ("date", "day", "exercise", "set_no", "reps", "weight_kg", "rpe", "setting")
        rows = storage.query(SETS_TABLE, f"week-{week:02d}")
        return sorted(({k: r.get(k) for k in keep} for r in rows),
                      key=lambda r: (r["day"], r["exercise"], r["set_no"]))

    frontend_dist = Path(os.environ.get(
        "FRONTEND_DIST", str(Path(__file__).resolve().parents[2] / "frontend" / "dist")
    ))
    frontend_index = frontend_dist / "index.html"

    def legacy_page(request: Request, view: str):
        raw = storage.get_blob(REPORTS_CONTAINER, "latest.json")
        summary = json.loads(raw) if raw else None
        context = {"s": summary, "msg": None, "needs_token": needs_token, "view": view}
        if summary:
            this_week = [v for v in summary["volume"] if v["week"] == summary["current_week"]]
            per_week: dict[int, float] = defaultdict(float)
            for v in summary["volume"]:
                per_week[v["week"]] += v["tonnage_kg"]
            context |= {
                "muscles": sorted(this_week, key=lambda v: -v["sets"]),
                "max_sets": max((v["sets"] for v in this_week), default=1),
                "tonnage": sorted(per_week.items()),
                "max_tonnage": max(per_week.values(), default=1),
            }
        return templates.TemplateResponse(request, "dashboard.html", context)

    @app.get("/", response_class=HTMLResponse)
    def dashboard(request: Request):
        if frontend_index.exists():
            return HTMLResponse(frontend_index.read_text(encoding="utf-8"))
        return legacy_page(request, "overview")

    @app.get("/next-session", response_class=HTMLResponse)
    def legacy_next_session(request: Request):
        if frontend_index.exists():
            return HTMLResponse(frontend_index.read_text(encoding="utf-8"))
        return legacy_page(request, "next")

    @app.get("/progress", response_class=HTMLResponse)
    def legacy_progress(request: Request):
        if frontend_index.exists():
            return HTMLResponse(frontend_index.read_text(encoding="utf-8"))
        return legacy_page(request, "progress")

    @app.get("/records", response_class=HTMLResponse)
    def legacy_records(request: Request):
        if frontend_index.exists():
            return HTMLResponse(frontend_index.read_text(encoding="utf-8"))
        return legacy_page(request, "records")

    @app.get("/api/dashboard")
    def dashboard_data():
        raw = storage.get_blob(REPORTS_CONTAINER, "latest.json")
        return json.loads(raw) if raw else {"status": "no_data"}

    frontend_assets = frontend_dist / "assets"
    if frontend_assets.exists():
        app.mount("/assets", StaticFiles(directory=frontend_assets), name="frontend-assets")

    @app.post("/sync")
    def request_sync(token: str = Form("")):
        if needs_token:
            expected = get_secret(settings, ADMIN_TOKEN_SECRET)
            if not expected or not hmac.compare_digest(token.encode(), expected.encode()):
                raise HTTPException(status_code=403, detail="Invalid token")
        storage.send_message("sync")
        log.info("sync requested")
        return RedirectResponse("/?msg=Sync+requested:+refresh+in+a+minute", status_code=303)

    @app.get("/{path:path}", response_class=HTMLResponse, include_in_schema=False)
    def spa_fallback(path: str):
        index = frontend_dist / "index.html"
        if index.exists():
            return HTMLResponse(index.read_text(encoding="utf-8"))
        raise HTTPException(status_code=404, detail="Frontend not built")

    return app
