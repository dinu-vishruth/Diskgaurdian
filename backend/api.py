from __future__ import annotations

import os
import secrets
import time
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import Field, SecretStr

from .analysis import history
from .background import Acknowledge, BackgroundStatus, Pause
from .config import Key, Settings, Strict
from .database import decode, uid
from .dialog import Answer, Ask, EditSearch, SavedSearch, SaveSearch
from .duplicates import CompareRequest, Comparison, compare_pair
from .folders import FilePage, FileQuery, FolderRequest, FolderView, browse
from .forecast import Forecast
from .insights import Insights, insights
from .maintenance import CacheDecision, CleanupState, InspectCache, Preview, Receipt, Rule
from .partials import PartialDecision, PartialPreview, PartialReceipt, ReviewPartial
from .planner import Plan, PreviewRequest, QueueRequest, QueueResult
from .policy import classify
from .providers import LLMProvider, ProviderStatus, ProviderTest, dpapi
from .recovery import Inspection, InspectRequest, inspect_transfer
from .scanner import check_path
from .service import Busy, Guardian
from .transfers import Operation, Progress


class Drive(Strict):
    drive: Key


class FileRequest(Drive):
    identity: str = Field(pattern=r"^[0-9]+:[0-9]+$", max_length=100)


class Refresh(FileRequest):
    report: str = Field(pattern="^[a-f0-9]{32}$")


class Proposal(FileRequest):
    target: Key
    remove: bool = Field(strict=True)


class Decision(Strict):
    id: str = Field(pattern="^[a-f0-9]{32}$")
    action: Literal["approved", "rejected", "skipped", "protect_file", "protect_folder", "restore"]


class Credential(Strict):
    key: SecretStr = Field(max_length=300)


class Note(Strict):
    id: str | None = Field(None, pattern="^[a-f0-9]{32}$")
    body: str = Field(max_length=500)


def error(status, message):
    return JSONResponse({"detail": message}, status_code=status)


def create_app(g: Guardian, token: str, port: int, web=None, shutdown=None):
    app = FastAPI(
        title="DiskGuardian AI", version="0.9.0", docs_url=None, redoc_url=None, openapi_url=None
    )
    store = g.store
    host = f"127.0.0.1:{port}"

    @app.middleware("http")
    async def secure(request: Request, call_next):
        h = request.headers
        if (
            h.get("host") != host
            or h.get("origin", "http://" + host) != "http://" + host
            or h.get("sec-fetch-site", "none") not in ("same-origin", "none")
        ):
            return error(403, "Local requests only")
        if request.url.path.startswith("/api"):
            if not secrets.compare_digest(h.get("x-guardian", "").encode(), token.encode()):
                return error(403, "Reopen DiskGuardian from its launcher")
            if request.method != "GET" and (
                "transfer-encoding" in h
                or len(h.get("content-length", "")) > 6
                or h.get("content-type", "").split(";")[0] != "application/json"
                or not h.get("content-length", "").isdecimal()
                or int(h["content-length"]) > 65536
            ):
                return error(400, "Expected a small JSON request")
        response = await call_next(request)
        response.headers.update(
            {
                "Cache-Control": "no-store",
                "Referrer-Policy": "no-referrer",
                "X-Content-Type-Options": "nosniff",
                "Content-Security-Policy": "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; object-src 'none'; style-src 'self' 'unsafe-inline'; form-action 'none'",
            }
        )
        return response

    @app.exception_handler(RequestValidationError)
    async def invalid(_, exc):
        detail = exc.errors()[0]
        return error(422, " / ".join(map(str, detail["loc"][1:])) + " " + detail["msg"])

    @app.exception_handler(ValueError)
    async def denied(_, exc):
        return error(409, str(exc)[:160])

    @app.exception_handler(Busy)
    async def busy(_, exc):
        return error(409, "Another operation is running")

    @app.exception_handler(OSError)
    async def inaccessible(_, exc):
        return error(409, "Location locked, disconnected or inaccessible")

    @app.get("/api/overview")
    def overview():
        return g.overview()

    @app.get("/api/background")
    def background() -> BackgroundStatus:
        return g.background.status()

    @app.post("/api/background/pause")
    def pause(body: Pause) -> BackgroundStatus:
        g.background.pause(body)
        return g.background.status()

    @app.post("/api/background/check")
    def check_capacity() -> BackgroundStatus:
        g.background.check()
        return g.background.status()

    @app.post("/api/background/read")
    def mark_read(body: Acknowledge) -> BackgroundStatus:
        g.background.acknowledge(body)
        return g.background.status()

    @app.get("/api/forecast")
    def forecast(drive: Key) -> Forecast:
        _, watch, disk = g.watch(drive)
        data = history(store, watch.volume, watch.limits(disk.total)[0], disk=disk)
        return Forecast.model_validate(data["forecast"])

    @app.post("/api/settings")
    def configure(s: Settings):
        g.configure(s)
        return {"saved": True}

    @app.post("/api/investigate", status_code=202)
    def investigate(body: Drive):
        g.start(body.drive)
        return {"started": True}

    @app.post("/api/cancel")
    def cancel():
        g.cancel.set()
        return {"requested": True}

    @app.get("/api/index")
    def index(drive: Key, report: str = Query(pattern="^[a-f0-9]{32}$")) -> Insights:
        s, _, d = g.watch(drive)
        return insights(store, s, d, report)

    @app.post("/api/refresh")
    def refresh(body: Refresh):
        return g.refresh(body.drive, body.identity, body.report)

    @app.post("/api/duplicates/compare")
    def compare(body: CompareRequest) -> Comparison:
        return compare_pair(g, body)

    @app.post("/api/folders")
    def folders(body: FolderRequest) -> FolderView:
        return browse(g, body)

    @app.post("/api/folders/files")
    def folder_files(body: FileQuery) -> FilePage:
        return browse(g, body)

    @app.get("/api/files")
    def files(
        drive: Key,
        q: str = Query("", max_length=512),
        category: str = Query("", max_length=80),
        app: str = Query("", max_length=80),
    ):
        s, w, d = g.watch(drive)
        return [
            x.json() | dict(policy=classify(x, s, d.root))
            for x in store.items(w.volume, q, category, app=app)
        ]

    @app.post("/api/reveal")
    def reveal(body: FileRequest):
        s, w, d = g.watch(body.drive)
        p = Path(store.item(w.volume, body.identity).path).parent
        check_path(d.root, p)
        if not p.is_dir():
            raise ValueError("Expected directory")
        os.startfile(str(p), "explore")
        return {"requested": True}

    @app.post("/api/ask")
    def ask(body: Ask) -> Answer:
        with g.gate():
            return g.chat.ask(body)

    @app.post("/api/chat/clear")
    def clear_chat():
        with g.gate():
            g.chat.clear()
            return {"cleared": True}

    @app.get("/api/searches")
    def searches(drive: Key) -> list[SavedSearch]:
        return g.chat.searches(drive)

    @app.post("/api/searches")
    def save_search(body: SaveSearch):
        with g.gate():
            return g.chat.save(body)

    @app.post("/api/searches/edit")
    def edit_search(body: EditSearch):
        with g.gate():
            return g.chat.edit(body)

    @app.post("/api/provider/test")
    def test_provider(body: ProviderTest) -> ProviderStatus:
        with g.gate():
            s = store.settings()
            if not s or not body.confirmed or (s.provider, s.model) != (body.provider, body.model):
                raise ValueError("Confirm the current saved provider and model first")
            return LLMProvider(s, store, uid()).probe()

    @app.get("/api/maintenance")
    def maintenance() -> CleanupState:
        return g.maintenance.state()

    @app.post("/api/maintenance/preview")
    def cache_preview(body: InspectCache) -> Preview:
        with g.gate():
            return g.maintenance.preview(body)

    @app.post("/api/maintenance/decide")
    def cache_decide(body: CacheDecision) -> Receipt | Rule:
        with g.gate():
            return g.maintenance.decide(body)

    @app.post("/api/maintenance/revoke")
    def cache_revoke(body: Operation):
        with g.gate():
            return g.maintenance.revoke(body.id)

    @app.post("/api/plans")
    def preview(body: PreviewRequest) -> Plan:
        with g.gate():
            return g.planner.preview(body)

    @app.post("/api/plans/queue")
    def queue(body: QueueRequest) -> QueueResult:
        with g.gate():
            return g.planner.queue(body)

    @app.get("/api/proposals")
    def proposals():
        store.expire()
        return store.proposals()

    @app.post("/api/propose")
    def propose(body: Proposal):
        with g.gate():
            s, w, d = g.watch(body.drive)
            reports = store.reports(w.volume, 1)
            return dict(
                id=g.approvals.propose(
                    w,
                    store.item(w.volume, body.identity),
                    body.target,
                    body.remove,
                    trace=reports[0]["id"] if reports else None,
                )
            )

    @app.get("/api/transfers/current")
    def transfer_status() -> Progress | None:
        return g.approvals.activity.snapshot()

    @app.post("/api/transfers/cancel")
    def cancel_transfer(body: Operation):
        g.approvals.activity.cancel(body.id)
        store.event("transfer_cancel_requested", body.id)
        return {"requested": True}

    @app.post("/api/transfers/inspect")
    def inspect(body: InspectRequest) -> Inspection:
        with g.gate():
            return inspect_transfer(g.approvals, body)

    @app.post("/api/transfers/partial/preview")
    def partial_preview(body: ReviewPartial) -> PartialPreview:
        with g.gate():
            return g.partials.preview(body)

    @app.post("/api/transfers/partial/decide")
    def partial_decide(body: PartialDecision) -> PartialReceipt:
        with g.gate():
            return g.partials.decide(body)

    @app.post("/api/decide")
    def decide(body: Decision):
        with g.gate():
            if body.action == "restore":
                return dict(id=g.approvals.restore_supported_operation(body.id))
            result = g.approvals.decide(body.id, body.action)
            s = store.settings()
            if s:
                g.observe(s, g.discover())
            return dict(status=result)

    @app.get("/api/history")
    def audit():
        return [
            r | {"data": decode(r["data"])}
            for r in store.rows("SELECT * FROM events ORDER BY at DESC LIMIT 300")
        ]

    @app.get("/api/models")
    def models():
        # Always local. Listing models never contacts a cloud provider.
        return LLMProvider(
            Settings.model_construct(drives=[], provider="ollama"), store, "discovery"
        ).health_check()

    @app.post("/api/credential")
    def credential(body: Credential):
        with store.tx():
            if not store.settings():
                raise ValueError("Finish setup first")
            secret = body.key.get_secret_value().strip()
            if secret and (not secret.isascii() or not secret.isprintable()):
                raise ValueError("Invalid credential")
            store.set("key", dpapi(secret.encode()).hex() if secret else None)
            store.event("credential_updated", present=bool(secret))
            return {"stored": bool(secret)}

    @app.get("/api/notes")
    def notes():
        return store.rows("SELECT * FROM notes ORDER BY at DESC LIMIT 100")

    @app.post("/api/notes")
    def note(body: Note):
        with g.gate(), store.tx() as db:
            if not store.settings():
                raise ValueError("Finish setup first")
            key = body.id or uid()
            db.execute("DELETE FROM notes WHERE id=?", (key,))
            if body.body:
                if db.execute("SELECT count(*) FROM notes").fetchone()[0] >= 100:
                    raise ValueError("Note limit reached")
                db.execute("INSERT INTO notes VALUES(?,?,?)", (key, time.time(), body.body))
            store.event("note_changed")
            return {"id": key}

    @app.post("/api/forget")
    def forget():
        with g.gate():
            if not store.settings():
                raise ValueError("Finish setup first")
            store.prune(0, True)
            g.planner.clear()
            g.maintenance.clear()
            g.partials.clear()
            g.chat.clear()
            return {"cleared": True}

    @app.get("/api/schema")
    def schema():
        return app.openapi()

    @app.post("/api/quit")
    def quit_app():
        if g.lock.locked():
            raise Busy()
        if shutdown:
            shutdown()
        return {"stopping": True}

    spec = app.openapi()
    spec.setdefault("components", {})["securitySchemes"] = {
        "session": {"type": "apiKey", "name": "X-Guardian", "in": "header"}
    }
    spec["security"] = [{"session": []}]

    if web:
        app.mount("/", StaticFiles(directory=web, html=True), name="ui")
    return app
