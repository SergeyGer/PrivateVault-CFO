"""FastAPI application factory for the local PrivateVault CFO service."""

from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, HTMLResponse, Response
from fastapi.staticfiles import StaticFiles

from pvcfo import APP_NAME, __version__
from pvcfo.api.errors import install_error_handlers
from pvcfo.api.middleware import RequestGuardMiddleware, SecurityHeadersMiddleware
from pvcfo.api.routes import register_routes
from pvcfo.config import Settings, get_settings
from pvcfo.core.timeutil import utcnow
from pvcfo.db.session import bootstrap_database, reset_engines

logger = logging.getLogger("pvcfo.api")


async def _worker_loop(app: FastAPI) -> None:
    settings: Settings = app.state.settings
    while True:
        try:
            await asyncio.to_thread(_worker_tick, settings)
        except asyncio.CancelledError:  # pragma: no cover - shutdown path
            raise
        except Exception as exc:  # noqa: BLE001 - worker must keep polling
            logger.warning("worker_tick_failed type=%s", type(exc).__name__)
        await asyncio.sleep(max(0.2, settings.worker_poll_seconds))


def _worker_tick(settings: Settings) -> None:
    """Process pending import jobs and outbox events (best effort, retryable)."""
    try:
        from pvcfo.ingestion.service import process_pending_imports

        process_pending_imports(settings, limit=10)
    except Exception as exc:  # noqa: BLE001 - worker must keep polling
        logger.warning("import_worker_failed type=%s", type(exc).__name__)
    try:
        from pvcfo.db.session import session_scope
        from pvcfo.rag.outbox import process_outbox

        with session_scope(settings) as session:
            process_outbox(session, settings=settings, limit=50)
    except Exception as exc:  # noqa: BLE001
        logger.warning("outbox_worker_failed type=%s", type(exc).__name__)


def _bootstrap(settings: Settings) -> None:
    try:
        bootstrap_database(settings)
    except Exception as exc:  # noqa: BLE001 - readiness reports DB failure
        logger.error("database_bootstrap_failed type=%s", type(exc).__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings: Settings = app.state.settings
    _bootstrap(settings)
    task: asyncio.Task | None = None
    if settings.worker_enabled:
        task = asyncio.create_task(_worker_loop(app), name="pvcfo-worker")
    app.state.worker_task = task
    try:
        yield
    finally:
        if task is not None:
            task.cancel()
            try:
                await task
            except (asyncio.CancelledError, Exception):  # noqa: BLE001
                pass


def _safe_static_file(root: Path, relative: str) -> Path | None:
    if not relative:
        return None
    candidate = (root / relative).resolve()
    try:
        candidate.relative_to(root.resolve())
    except ValueError:
        return None
    return candidate if candidate.is_file() else None


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    app = FastAPI(
        title=APP_NAME,
        version=__version__,
        description="Local-first, privacy-preserving personal CFO API",
        docs_url=None,
        redoc_url=None,
        openapi_url="/openapi.json",
        lifespan=lifespan,
    )
    app.state.settings = settings
    app.state.started_at = utcnow()
    app.state.worker_task = None
    _bootstrap(settings)

    # Apply guards, then security headers as the outermost layer.
    app.add_middleware(RequestGuardMiddleware)
    app.add_middleware(SecurityHeadersMiddleware)

    install_error_handlers(app)
    register_routes(app)

    dist = settings.web_dist_path
    assets_dir = dist / "assets"
    if assets_dir.is_dir():
        app.mount("/assets", StaticFiles(directory=str(assets_dir), check_dir=False), name="assets")

    @app.get("/", include_in_schema=False)
    async def index() -> Response:
        index_file = dist / "index.html"
        if index_file.is_file():
            return FileResponse(index_file, media_type="text/html", headers={"Cache-Control": "no-store"})
        return HTMLResponse(
            "<!doctype html><html><head><title>PrivateVault CFO</title></head><body>"
            "<h1>PrivateVault CFO</h1><p>The local UI bundle is not built. "
            "Run <code>npm --prefix apps/web install &amp;&amp; npm --prefix apps/web run build</code>, "
            "then reload. The API is available under <code>/v1</code> and <code>/health/ready</code>.</p>"
            "</body></html>",
            headers={"Cache-Control": "no-store"},
        )

    @app.get("/favicon.svg", include_in_schema=False)
    async def favicon() -> Response:
        path = _safe_static_file(dist, "favicon.svg")
        if path is None:
            raise HTTPException(status_code=404)
        return FileResponse(path, media_type="image/svg+xml", headers={"Cache-Control": "public, max-age=86400"})

    @app.get("/{full_path:path}", include_in_schema=False)
    async def spa_fallback(full_path: str) -> Response:
        if full_path.startswith(("v1/", "health/", "openapi")):
            raise HTTPException(status_code=404)
        candidate = _safe_static_file(dist, full_path)
        if candidate is not None:
            media = None
            suffix = candidate.suffix.lower()
            media = {
                ".js": "text/javascript",
                ".css": "text/css",
                ".svg": "image/svg+xml",
                ".png": "image/png",
                ".jpg": "image/jpeg",
                ".jpeg": "image/jpeg",
                ".webp": "image/webp",
                ".ico": "image/x-icon",
                ".json": "application/json",
                ".woff2": "font/woff2",
            }.get(suffix)
            return FileResponse(candidate, media_type=media, headers={"Cache-Control": "public, max-age=300"})
        index_file = dist / "index.html"
        if index_file.is_file():
            return FileResponse(index_file, media_type="text/html", headers={"Cache-Control": "no-store"})
        raise HTTPException(status_code=404)

    return app


app = create_app()


__all__ = ["app", "create_app", "reset_engines"]
