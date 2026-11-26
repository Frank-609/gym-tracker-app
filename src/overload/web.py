"""Web app: the dashboard, a health endpoint, the sets API, and the "Sync now"
button. It never downloads or parses the sheet itself: it reads what the worker
wrote and hands work to the worker through the queue."""

from __future__ import annotations

import hmac
import json
from collections import defaultdict
from pathlib import Path

from fastapi import FastAPI, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from .config import REPORTS_CONTAINER, SETS_TABLE, Settings, load_settings, setup_logging
from .storage import Storage, get_storage

log = setup_logging("web")
templates = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))


def create_app(settings: Settings | None = None, storage: Storage | None = None) -> FastAPI:
    settings = settings or load_settings()
    storage = storage or get_storage(settings)
    app = FastAPI(title="Overload Coach", docs_url=None, redoc_url=None, openapi_url=None)

    @app.get("/health")
    def health():
        """Liveness probe for the App Service health check and the availability alert."""
        return {"status": "ok"}

    @app.get("/api/sets")
    def api_sets(week: int):
        """Sets logged in one week, read from Table storage."""
        keep = ("date", "day", "exercise", "set_no", "reps", "weight_kg", "rpe", "setting")
        rows = storage.query(SETS_TABLE, f"week-{week:02d}")
        return sorted(({k: r.get(k) for k in keep} for r in rows),
                      key=lambda r: (r["day"], r["exercise"], r["set_no"]))

    @app.get("/", response_class=HTMLResponse)
    def dashboard(request: Request, msg: str | None = None):
        raw = storage.get_blob(REPORTS_CONTAINER, "latest.json")
        summary = json.loads(raw) if raw else None
        context = {"s": summary, "msg": msg, "needs_token": bool(settings.admin_token)}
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

    @app.post("/sync")
    def request_sync(token: str = Form("")):
        if settings.admin_token and not hmac.compare_digest(token, settings.admin_token):
            raise HTTPException(status_code=403, detail="Invalid token")
        storage.send_message("sync")
        log.info("sync requested")
        return RedirectResponse("/?msg=Sync+requested:+refresh+in+a+minute", status_code=303)

    return app
