from fastapi import FastAPI

from relwatch.api import auth, health, repos
from relwatch.api.errors import register_error_handlers
from relwatch.config import Settings, get_settings
from relwatch.storage.db import make_engine, make_session_factory


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    app = FastAPI(
        title="relwatch",
        version="0.1.0",
        description="Трекер релізів open-source бібліотек на основі GitHub REST API.",
    )
    app.state.settings = settings
    app.state.session_factory = make_session_factory(make_engine(settings.database_url))
    register_error_handlers(app)
    app.include_router(health.router)
    app.include_router(auth.router)
    app.include_router(repos.router)
    return app
