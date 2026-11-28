"""FastAPI application: JSON API under /api, static frontend at the site root.

Run with the app factory, so importing this module has no side effects:
    uvicorn backend.main:create_app --factory
"""

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from .config import BASE_DIR, Settings, get_settings
from .database import ensure_schema_is_current, make_engine, make_session_factory, session_dependency
from .headers import SecurityHeadersMiddleware
from .ratelimit import FailedLoginLimiter
from .routers import admin, articles, auth


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    engine = make_engine(settings.database_url)
    session_factory = make_session_factory(engine)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        ensure_schema_is_current(engine)
        yield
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
    app.state.login_limiter = FailedLoginLimiter(settings.login_max_attempts, settings.login_window_seconds)
    app.dependency_overrides[get_settings] = lambda: settings

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_methods=["GET", "POST", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type"],
        expose_headers=["X-Total-Count"],
    )
    app.add_middleware(SecurityHeadersMiddleware, hsts=settings.enable_hsts)

    @app.get("/api/health", tags=["health"])
    def health():
        return {"status": "ok"}

    app.include_router(articles.router)
    app.include_router(auth.router)
    app.include_router(admin.router)

    frontend_path = BASE_DIR / "frontend"
    if frontend_path.exists():
        app.mount("/", StaticFiles(directory=str(frontend_path), html=True), name="frontend")
    return app
