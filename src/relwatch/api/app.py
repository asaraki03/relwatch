from fastapi import FastAPI

from relwatch.api import auth, health, releases, repos, subscriptions
from relwatch.api.errors import register_error_handlers
from relwatch.api.middleware import RequestContextMiddleware
from relwatch.config import Settings, get_settings
from relwatch.logging_setup import configure_logging
from relwatch.storage.db import make_engine, make_session_factory


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level, json_format=settings.log_json)
    app = FastAPI(
        title="relwatch",
        version="0.1.0",
        description="Трекер релізів open-source бібліотек на основі GitHub REST API.",
    )
    app.state.settings = settings
    app.state.session_factory = make_session_factory(make_engine(settings.database_url))
    register_error_handlers(app)
    app.add_middleware(RequestContextMiddleware)
    app.include_router(health.router)
    app.include_router(auth.router)
    app.include_router(repos.router)
    app.include_router(subscriptions.router)
    app.include_router(releases.router)
    return app
