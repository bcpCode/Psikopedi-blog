"""FastAPI application: JSON API under /api, static frontend at the site root.

Run with the app factory, so importing this module has no side effects:
    uvicorn backend.main:create_app --factory
"""

import logging
from contextlib import asynccontextmanager

import redis
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from .config import BASE_DIR, Settings, get_settings
from .database import ensure_schema_is_current, make_engine, make_session_factory, session_dependency
from .headers import OriginCheckMiddleware, SecurityHeadersMiddleware
from .mail import Mailer
from .ratelimit import RateLimiter
from .routers import admin, articles, auth, media, panel, taxonomy, team
from .storage import LocalStorage

log = logging.getLogger("psikopedi")


def make_redis(settings: Settings) -> redis.Redis:
    return redis.Redis.from_url(
        settings.redis_url, socket_timeout=2, socket_connect_timeout=2, health_check_interval=30, decode_responses=True
    )


def create_app(settings: Settings | None = None) -> FastAPI:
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
    )
    app.state.get_db = session_dependency(session_factory)
    app.state.limiter = RateLimiter(redis_client, settings.secret_key)
    app.state.mailer = Mailer(settings)
    app.state.storage = LocalStorage(settings.media_root)
    app.dependency_overrides[get_settings] = lambda: settings

    @app.exception_handler(redis.RedisError)
    async def redis_unavailable(request: Request, exc: redis.RedisError):
        # Rate limits cannot be checked, so the request is refused rather than run unlimited.
        log.error("Redis unavailable: %s", exc)
        return JSONResponse({"detail": "Hizmet geçici olarak kullanılamıyor."}, status_code=503)

    app.add_middleware(OriginCheckMiddleware, allowed_origin=settings.public_origin)
    app.add_middleware(SecurityHeadersMiddleware, hsts=settings.enable_hsts)

    @app.get("/api/health", tags=["health"])
    def health():
        return {"status": "ok"}

    app.include_router(articles.router)
    app.include_router(auth.router)
    app.include_router(team.router)
    app.include_router(admin.router)
    app.include_router(taxonomy.router)
    app.include_router(media.router)
    app.include_router(panel.router)

    frontend_path = BASE_DIR / "frontend"
    if frontend_path.exists():
        app.mount("/", StaticFiles(directory=str(frontend_path), html=True), name="frontend")
    return app
