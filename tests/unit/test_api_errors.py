import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from pydantic import BaseModel

from relwatch.api.app import create_app
from relwatch.config import Settings
from relwatch.domain.errors import (
    ConflictError,
    NotFoundError,
    NotSubscribedError,
    ValidationError,
)

UNREACHABLE_DB = "postgresql+psycopg://x:x@127.0.0.1:1/x?connect_timeout=1"


class Payload(BaseModel):
    count: int


def make_app() -> FastAPI:
    app = create_app(Settings(database_url=UNREACHABLE_DB))

    @app.get("/raise/{kind}")
    def raise_error(kind: str) -> None:
        errors: dict[str, Exception] = {
            "validation": ValidationError("bad value"),
            "not-found": NotFoundError("no such repo"),
            "conflict": ConflictError("already exists"),
            "not-subscribed": NotSubscribedError("subscribe first"),
            "http": HTTPException(status_code=401, detail="Not authenticated"),
            "boom": RuntimeError("secret internal details"),
        }
        raise errors[kind]

    @app.post("/echo")
    def echo(payload: Payload) -> Payload:
        return payload

    return app


@pytest.fixture
def client() -> TestClient:
    return TestClient(make_app(), raise_server_exceptions=False)


@pytest.mark.parametrize(
    ("kind", "status", "slug"),
    [
        ("validation", 422, "validation-error"),
        ("not-found", 404, "not-found"),
        ("conflict", 409, "conflict"),
        ("not-subscribed", 409, "not-subscribed"),
        ("http", 401, "http-401"),
    ],
)
def test_errors_are_problem_json(client: TestClient, kind: str, status: int, slug: str) -> None:
    response = client.get(f"/raise/{kind}")
    assert response.status_code == status
    assert response.headers["content-type"] == "application/problem+json"
    body = response.json()
    assert body["type"] == f"/problems/{slug}"
    assert body["status"] == status
    assert body["title"]
    assert body["instance"] == f"/raise/{kind}"


def test_500_hides_internal_details(client: TestClient) -> None:
    response = client.get("/raise/boom")
    assert response.status_code == 500
    body = response.json()
    assert body["type"] == "/problems/internal-error"
    assert "secret" not in response.text
    assert "Traceback" not in response.text


def test_request_validation_lists_fields(client: TestClient) -> None:
    response = client.post("/echo", json={"count": "many"})
    assert response.status_code == 422
    body = response.json()
    assert body["type"] == "/problems/request-validation"
    assert body["errors"][0]["loc"] == ["body", "count"]


def test_healthz_reports_database_down(client: TestClient) -> None:
    response = client.get("/healthz")
    assert response.status_code == 503
    assert response.json() == {"status": "unavailable", "database": "down"}


def test_openapi_is_available(client: TestClient) -> None:
    response = client.get("/openapi.json")
    assert response.status_code == 200
    assert response.json()["info"]["title"] == "relwatch"
