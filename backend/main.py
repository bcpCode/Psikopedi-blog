"""FastAPI application: JSON API under /api, the panel at /panel, server-rendered pages elsewhere.

Run with the app factory, so importing this module has no side effects:
    uvicorn backend.main:create_app --factory
"""

import logging
from contextlib import asynccontextmanager
from typing import Any

import redis
from fastapi import FastAPI, Request
from fastapi.exception_handlers import http_exception_handler, request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException as StarletteHTTPException

from . import logs, repository
from .botcheck import TURNSTILE_ORIGIN, make_bot_check
from .config import Settings, get_settings
from .database import ensure_schema_is_current, make_engine, make_session_factory, session_dependency
from .headers import (
    CanonicalHostMiddleware,
    OriginCheckMiddleware,
    SecurityHeadersMiddleware,
    SiteGZipMiddleware,
    site_csp,
)
from .mail import Mailer
from .ratelimit import RateLimiter
from .routers import (
    admin,
    articles,
    auth,
    feeds,
    interaction,
    media,
    moderation,
    panel,
    reports,
    site,
    taxonomy,
    team,
)
from .storage import LocalStorage
from .templating import IMMUTABLE, STATIC_DIR, Assets, CachedStaticFiles, make_templates

log = logging.getLogger("psikopedi")

# Request bodies: 1 MB unless a route allows more (posts, uploads).
MAX_BODY_BYTES = 1024 * 1024

# Paths that never get an HTML error page: API clients, the panel and files expect plain answers.
PLAIN_ERROR_PATHS = ("/api/", "/panel", "/media/", "/static/", "/docs", "/redoc", "/openapi.json")
ERROR_TEMPLATES = {404: "errors/404.html", 429: "errors/429.html"}


def _wants_html(request: Request) -> bool:
    return not request.url.path.startswith(PLAIN_ERROR_PATHS)


def make_redis(settings: Settings) -> redis.Redis:
    return redis.Redis.from_url(
        settings.redis_url, socket_timeout=2, socket_connect_timeout=2, health_check_interval=30, decode_responses=True
    )


def create_app(settings: Settings | None = None) -> FastAPI:
    logs.install()  # before anything logs: no e-mail, full IP or token in any log line
    settings = settings or get_settings()
    engine = make_engine(settings.database_url)
    session_factory = make_session_factory(engine)
    redis_client = make_redis(settings)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        ensure_schema_is_current(engine)
        redis_client.ping()  # fail fast: login and rate limits need Redis
        yield
        redis_client.close()
        engine.dispose()

    app = FastAPI(
        title="Psikopedi Blog API",
        version="2.0",
        lifespan=lifespan,
        # The interactive docs are for development; deployed sites do not advertise the API.
        docs_url=None if settings.is_deployed else "/docs",
        redoc_url=None if settings.is_deployed else "/redoc",
        openapi_url=None if settings.is_deployed else "/openapi.json",
        max_body_size=MAX_BODY_BYTES,
    )
    app.state.get_db = session_dependency(session_factory)
    app.state.limiter = RateLimiter(redis_client, settings.secret_key)
    app.state.bot_check = make_bot_check(settings)
    app.state.mailer = Mailer(settings)
    app.state.storage = LocalStorage(settings.media_root)
    app.state.assets = assets = Assets(STATIC_DIR, reload=not settings.is_deployed)
    app.state.templates = templates = make_templates(assets, settings.public_base_url)
    app.dependency_overrides[get_settings] = lambda: settings

    @app.exception_handler(redis.RedisError)
    async def redis_unavailable(request: Request, exc: redis.RedisError):
        # Rate limits cannot be checked, so the request is refused rather than run unlimited.
        log.error("Redis unavailable: %s", exc)
        return JSONResponse({"detail": "Hizmet geçici olarak kullanılamıyor."}, status_code=503)

    @app.exception_handler(StarletteHTTPException)
    async def http_error(request: Request, exc: StarletteHTTPException):
        if exc.status_code == 403:
            # Every refused access decision is logged (ASVS 7.2.2); sign-in failures are in the audit log.
            log.warning("access denied: %s %s", request.method, request.url.path)
        template = ERROR_TEMPLATES.get(exc.status_code)
        if template is None or not _wants_html(request):
            return await http_exception_handler(request, exc)
        context: dict[str, Any] = {"site": None, "categories": [], "static_pages": [], "latest": []}
        if exc.status_code == 404:
            context.update(await run_in_threadpool(_not_found_context))
        response = templates.TemplateResponse(request, template, context, status_code=exc.status_code)
        for name, value in (exc.headers or {}).items():
            response.headers[name] = value
        return response

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request: Request, exc: RequestValidationError):
        # A malformed address on the site (a slug with odd characters, ?sayfa=abc) is simply not a page,
        # including paths the static-page catch-all happened to match (/openapi.json when docs are off).
        route = request.scope.get("route")
        if getattr(getattr(route, "endpoint", None), "__module__", None) == site.__name__:
            return await http_error(request, StarletteHTTPException(status_code=404))
        return await request_validation_exception_handler(request, exc)

    @app.exception_handler(Exception)
    async def server_error(request: Request, exc: Exception):
        # Logged by Starlette; the page needs nothing from the database, which may be the problem.
        if not _wants_html(request):
            return JSONResponse({"detail": "Internal Server Error"}, status_code=500)
        context: dict[str, Any] = {"site": None, "categories": [], "static_pages": []}
        return templates.TemplateResponse(request, "errors/500.html", context, status_code=500)

    def _not_found_context() -> dict:
        db = session_factory()
        try:
            with db.begin():
                return {**site.site_context(db), "latest": repository.list_public(db, limit=3)[0]}
        except Exception:  # an error page must not fail because of the database
            log.exception("Could not load the 404 page's content")
            return {}
        finally:
            db.close()

    app.add_middleware(OriginCheckMiddleware, allowed_origin=settings.public_origin)
    turnstile = TURNSTILE_ORIGIN if settings.bot_check == "turnstile" else None
    app.add_middleware(
        SecurityHeadersMiddleware,
        hsts=settings.enable_hsts,
        hsts_preload=settings.hsts_preload,
        site_policy=site_csp(turnstile, upgrade_insecure=settings.enable_hsts),
        noindex=settings.environment == "staging",
    )
    app.add_middleware(SiteGZipMiddleware, minimum_size=1000)
    if settings.is_deployed:
        app.add_middleware(  # outermost
            CanonicalHostMiddleware, base_url=settings.public_base_url, redirect_hosts=settings.redirect_host_list
        )

    @app.get("/api/health", tags=["health"])
    def health():
        return {"status": "ok"}

    app.include_router(articles.router)
    app.include_router(auth.router)
    app.include_router(team.router)
    app.include_router(admin.router)
    app.include_router(taxonomy.router)
    app.include_router(media.router)
    app.include_router(interaction.router)
    app.include_router(moderation.router)
    app.include_router(reports.router)
    app.include_router(panel.router)

    @app.get("/static/site.{digest}.css", include_in_schema=False)
    def css_bundle(digest: str):
        name, body = assets.css_bundle()
        if name != f"site.{digest}.css":
            return Response(status_code=404)
        return Response(body, media_type="text/css; charset=utf-8", headers={"Cache-Control": IMMUTABLE})

    app.mount("/static", CachedStaticFiles(directory=str(STATIC_DIR)), name="static")
    app.include_router(feeds.router)
    app.include_router(site.router)  # last: it ends with a catch-all for static pages
    return app
