from collections.abc import Callable

import pytest
from fastapi.testclient import TestClient

from relwatch.domain.models import Role, User

from .conftest import login

URL = "/api/v1/repos"


@pytest.fixture
def admin(api: TestClient, create_user: Callable[..., User]) -> dict[str, str]:
    create_user("admin@example.com", role=Role.ADMIN)
    return login(api, "admin@example.com")


@pytest.fixture
def user(api: TestClient, create_user: Callable[..., User]) -> dict[str, str]:
    create_user("user@example.com")
    return login(api, "user@example.com")


def test_admin_crud(api: TestClient, admin: dict[str, str]) -> None:
    created = api.post(URL, json={"full_name": "psf/requests"}, headers=admin)
    assert created.status_code == 201, created.text
    repo_id = created.json()["id"]
    assert created.json()["full_name"] == "psf/requests"

    assert api.get(f"{URL}/{repo_id}", headers=admin).json()["name"] == "requests"

    renamed = api.put(f"{URL}/{repo_id}", json={"full_name": "psf/httpx"}, headers=admin)
    assert renamed.status_code == 200
    assert renamed.json()["full_name"] == "psf/httpx"

    assert api.delete(f"{URL}/{repo_id}", headers=admin).status_code == 204
    missing = api.get(f"{URL}/{repo_id}", headers=admin)
    assert missing.status_code == 404
    assert missing.json()["type"] == "/problems/not-found"


def test_duplicate_is_conflict(api: TestClient, admin: dict[str, str]) -> None:
    api.post(URL, json={"full_name": "psf/requests"}, headers=admin)
    again = api.post(URL, json={"full_name": "PSF/Requests"}, headers=admin)
    assert again.status_code == 409
    assert again.json()["type"] == "/problems/conflict"


def test_bad_name_is_validation_error(api: TestClient, admin: dict[str, str]) -> None:
    response = api.post(URL, json={"full_name": "no-slash"}, headers=admin)
    assert response.status_code == 422
    assert response.json()["type"] == "/problems/validation-error"


def test_user_can_read_but_not_write(
    api: TestClient, admin: dict[str, str], user: dict[str, str]
) -> None:
    repo_id = api.post(URL, json={"full_name": "psf/requests"}, headers=admin).json()["id"]
    assert api.get(URL, headers=user).status_code == 200

    for response in (
        api.post(URL, json={"full_name": "pallets/flask"}, headers=user),
        api.put(f"{URL}/{repo_id}", json={"full_name": "a/b"}, headers=user),
        api.delete(f"{URL}/{repo_id}", headers=user),
    ):
        assert response.status_code == 403
        assert response.json()["type"] == "/problems/forbidden"


def test_anonymous_gets_401(api: TestClient) -> None:
    assert api.get(URL).status_code == 401


def test_pagination(api: TestClient, admin: dict[str, str]) -> None:
    for i in range(5):
        api.post(URL, json={"full_name": f"owner/repo{i}"}, headers=admin)
    page = api.get(URL, params={"limit": 2, "offset": 2}, headers=admin).json()
    assert page["total"] == 5
    assert [r["name"] for r in page["items"]] == ["repo2", "repo3"]
    too_big = api.get(URL, params={"limit": 1000}, headers=admin)
    assert too_big.status_code == 422
