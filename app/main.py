"""pocket-nutrition-community FastAPI application — public read-only portal."""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from typing import AsyncIterator

from fastapi import FastAPI, Request
from fastapi.exception_handlers import http_exception_handler
from fastapi.responses import JSONResponse, RedirectResponse, Response
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.config import settings
from app.loader import reload
from app.routes import account, admin, ingredients, mappings, relationships, ui
from app.static_assets import STATIC_DIR, VersionedStaticFiles

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger(__name__)


@asynccontextmanager
async def _lifespan(app: FastAPI) -> AsyncIterator[None]:
    if not settings.reload_token:
        log.warning("RELOAD_TOKEN is not set — POST /admin/reload is disabled.")
    log.info("Loading knowledge cache from GitHub…")
    try:
        reload()
    except Exception as exc:
        log.warning("Initial reload failed (GitHub may not be reachable): %s", exc)
    yield


app = FastAPI(title="Pocket Nutrition — Food Dataset", lifespan=_lifespan)

app.mount("/static", VersionedStaticFiles(directory=STATIC_DIR), name="static")

app.include_router(ingredients.router)
app.include_router(mappings.router)
app.include_router(relationships.router)
app.include_router(admin.router)
app.include_router(ui.router)
app.include_router(account.router)


# Machine clients keep FastAPI's JSON errors; a person opening a page gets the styled error page.
_JSON_PREFIXES = ("/api/", "/admin", "/health", "/docs", "/redoc", "/openapi.json", "/static/")


def _wants_page(request: Request) -> bool:
    return request.method in ("GET", "HEAD") and not request.url.path.startswith(_JSON_PREFIXES)


@app.exception_handler(StarletteHTTPException)
async def _http_error(request: Request, exc: StarletteHTTPException) -> Response:
    if exc.status_code == 404 and _wants_page(request):
        return ui.render_not_found(request)
    return await http_exception_handler(request, exc)


@app.exception_handler(Exception)
async def _server_error(request: Request, exc: Exception) -> Response:
    log.exception("Unhandled error on %s", request.url.path, exc_info=exc)
    if _wants_page(request):
        return ui.templates.TemplateResponse(request, "error.html", {"request": request, "status": 500}, status_code=500)
    return JSONResponse({"detail": "Internal Server Error"}, status_code=500)


@app.get("/", include_in_schema=False)
def root() -> RedirectResponse:
    return RedirectResponse("/ui/ingredients")


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}
