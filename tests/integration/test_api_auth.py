from collections.abc import Callable

from fastapi.testclient import TestClient

from relwatch.domain.models import Role, User

from .conftest import login


def test_register_login_me(api: TestClient) -> None:
    response = api.post(
        "/api/v1/auth/register", json={"email": "Alice@Example.com", "password": "password123"}
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["email"] == "alice@example.com"
    assert body["role"] == "user"
    assert "password" not in response.text

    headers = login(api, "alice@example.com")
    me = api.get("/api/v1/auth/me", headers=headers)
    assert me.status_code == 200
    assert me.json() == body


def test_duplicate_registration_is_conflict(api: TestClient) -> None:
    payload = {"email": "bob@example.com", "password": "password123"}
    assert api.post("/api/v1/auth/register", json=payload).status_code == 201
    again = api.post("/api/v1/auth/register", json=payload)
    assert again.status_code == 409
    assert again.json()["type"] == "/problems/conflict"


def test_register_validation(api: TestClient) -> None:
    short = api.post("/api/v1/auth/register", json={"email": "c@example.com", "password": "123"})
    assert short.status_code == 422
    assert short.json()["type"] == "/problems/request-validation"
    bad_email = api.post(
        "/api/v1/auth/register", json={"email": "not-an-email", "password": "password123"}
    )
    assert bad_email.status_code == 422
    assert bad_email.json()["type"] == "/problems/validation-error"


def test_wrong_password(api: TestClient, create_user: Callable[..., User]) -> None:
    create_user("dave@example.com")
    response = api.post(
        "/api/v1/auth/login", json={"email": "dave@example.com", "password": "wrong-password"}
    )
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"
    assert response.json()["type"] == "/problems/unauthorized"


def test_me_requires_valid_token(api: TestClient) -> None:
    assert api.get("/api/v1/auth/me").status_code == 401
    bad = api.get("/api/v1/auth/me", headers={"Authorization": "Bearer nonsense"})
    assert bad.status_code == 401
    assert bad.headers["content-type"] == "application/problem+json"


def test_admin_role_in_profile(api: TestClient, create_user: Callable[..., User]) -> None:
    create_user("root@example.com", role=Role.ADMIN)
    me = api.get("/api/v1/auth/me", headers=login(api, "root@example.com"))
    assert me.json()["role"] == "admin"
