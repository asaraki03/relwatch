from fastapi.testclient import TestClient
from sqlalchemy import Engine

from relwatch.api.app import create_app
from relwatch.config import Settings

from .conftest import TEST_DATABASE_URL


def test_healthz_ok(engine: Engine) -> None:
    client = TestClient(create_app(Settings(database_url=TEST_DATABASE_URL)))
    response = client.get("/healthz")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "ok"}
