from fastapi import FastAPI

from relwatch.api import health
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
    # Об'єкти створюються тут, в одному місці, і доступні маршрутам через app.state.
    app.state.settings = settings
    app.state.session_factory = make_session_factory(make_engine(settings.database_url))
    register_error_handlers(app)
    app.include_router(health.router)
    return app
