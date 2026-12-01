import json
import logging
import sys

import pytest
from fastapi.testclient import TestClient

from relwatch.api.app import create_app
from relwatch.config import Settings
from relwatch.logging_setup import JsonFormatter, RequestIdFilter, request_id_var

UNREACHABLE_DB = "postgresql+psycopg://x:x@127.0.0.1:1/x?connect_timeout=1"


def make_record(message: str, **extra: object) -> logging.LogRecord:
    record = logging.makeLogRecord({"name": "test", "levelname": "INFO", "msg": message})
    record.__dict__.update(extra)
    RequestIdFilter().filter(record)
    return record


def test_json_formatter_outputs_one_json_object() -> None:
    line = JsonFormatter().format(make_record("hello", path="/x", status=200))
    entry = json.loads(line)
    assert entry["message"] == "hello"
    assert entry["level"] == "INFO"
    assert entry["path"] == "/x"
    assert entry["status"] == 200
    assert entry["request_id"] is None
    assert entry["time"].endswith("+00:00")


def test_request_id_comes_from_context() -> None:
    token = request_id_var.set("abc-123")
    try:
        entry = json.loads(JsonFormatter().format(make_record("inside request")))
    finally:
        request_id_var.reset(token)
    assert entry["request_id"] == "abc-123"


def test_exception_is_included() -> None:
    try:
        raise RuntimeError("boom")
    except RuntimeError:
        record = logging.makeLogRecord({"msg": "failed", "exc_info": sys.exc_info()})
    entry = json.loads(JsonFormatter().format(record))
    assert "RuntimeError: boom" in entry["exception"]


@pytest.fixture
def client() -> TestClient:
    app = create_app(Settings(_env_file=None, database_url=UNREACHABLE_DB))

    @app.get("/boom")
    def boom() -> None:
        raise RuntimeError("secret internal details")

    return TestClient(app, raise_server_exceptions=False)


def test_request_id_is_generated(client: TestClient) -> None:
    response = client.get("/missing")
    request_id = response.headers["X-Request-ID"]
    assert len(request_id) == 32


def test_valid_incoming_request_id_is_kept(client: TestClient) -> None:
    response = client.get("/missing", headers={"X-Request-ID": "trace-42"})
    assert response.headers["X-Request-ID"] == "trace-42"


def test_unsafe_incoming_request_id_is_replaced(client: TestClient) -> None:
    unsafe = "has spaces and is far too long " + "x" * 80
    response = client.get("/missing", headers={"X-Request-ID": unsafe})
    assert response.headers["X-Request-ID"] != unsafe
    assert len(response.headers["X-Request-ID"]) == 32


def test_access_log_has_request_id(client: TestClient, caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.INFO, logger="relwatch.access"):
        response = client.get("/missing", headers={"X-Request-ID": "trace-7"})
    record = next(r for r in caplog.records if r.name == "relwatch.access")
    assert record.__dict__["request_id"] == "trace-7"
    assert record.__dict__["status"] == response.status_code == 404
    assert record.__dict__["path"] == "/missing"


def test_500_contains_same_request_id_as_log(
    client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    response = client.get("/boom", headers={"X-Request-ID": "trace-500"})
    assert response.status_code == 500
    assert response.json()["request_id"] == "trace-500"
    assert response.headers["X-Request-ID"] == "trace-500"
    assert "secret" not in response.text
    error = next(r for r in caplog.records if r.getMessage() == "unhandled error")
    assert error.__dict__["request_id"] == "trace-500"
