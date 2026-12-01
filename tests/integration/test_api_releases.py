from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from relwatch.domain.models import Release, Repo, User
from relwatch.storage.repositories import ReleaseRepository, RepoRepository
from relwatch.storage.tables import ReleaseViewRow

from .conftest import login

T0 = datetime(2026, 1, 1, tzinfo=UTC)


@dataclass
class Data:
    repo_id: int
    other_repo_id: int
    release_ids: list[int]  # релізи repo_id, найновіші першими
    headers: dict[str, str]


@pytest.fixture
def data(api: TestClient, clean_db: Engine, create_user: Callable[..., User]) -> Data:
    """Два репозиторії: у першому 5 релізів (v1.0.4 є pre-release), у другому 1 реліз."""
    with Session(clean_db) as sess:
        repo = RepoRepository(sess).add(Repo(owner="psf", name="requests"))
        other = RepoRepository(sess).add(Repo(owner="pallets", name="flask"))
        assert repo.id is not None and other.id is not None
        releases = [
            Release(
                repo_id=repo.id,
                github_id=i + 1,
                tag=f"v1.0.{i}",
                published_at=T0 + timedelta(days=i),
                prerelease=(i == 4),
            )
            for i in range(5)
        ]
        releases.append(Release(repo_id=other.id, github_id=100, tag="2.0.0", published_at=T0))
        ReleaseRepository(sess).add_many(releases)
        sess.commit()
        repo_id, other_id = repo.id, other.id
    create_user("reader@example.com")
    headers = login(api, "reader@example.com")
    page = api.get("/api/v1/releases", params={"repo_id": repo_id}, headers=headers).json()
    return Data(repo_id, other_id, [r["id"] for r in page["items"]], headers)


def test_list_with_cursor_walks_all_pages(api: TestClient, data: Data) -> None:
    tags: list[str] = []
    params: dict[str, str | int] = {"limit": 2}
    while True:
        page = api.get("/api/v1/releases", params=params, headers=data.headers).json()
        tags += [r["tag"] for r in page["items"]]
        if page["next_cursor"] is None:
            break
        params["cursor"] = page["next_cursor"]
    # v1.0.0 і 2.0.0 мають однаковий час: порядок між ними визначає id.
    assert tags == ["v1.0.4", "v1.0.3", "v1.0.2", "v1.0.1", "2.0.0", "v1.0.0"]


def test_filters(api: TestClient, data: Data) -> None:
    def tags(**params: str | int | bool) -> list[str]:
        page = api.get("/api/v1/releases", params=params, headers=data.headers).json()
        return [r["tag"] for r in page["items"]]

    assert tags(repo_id=data.other_repo_id) == ["2.0.0"]
    assert tags(prerelease=True) == ["v1.0.4"]
    assert tags(tag="1.0.2") == ["v1.0.2"]
    assert tags(published_from="2026-01-03T00:00:00Z", published_to="2026-01-04T00:00:00Z") == [
        "v1.0.3",
        "v1.0.2",
    ]


def test_bad_filters_and_cursor(api: TestClient, data: Data) -> None:
    url = "/api/v1/releases"
    reversed_dates = {
        "published_from": "2026-02-01T00:00:00Z",
        "published_to": "2026-01-01T00:00:00Z",
    }
    for params in (
        reversed_dates,
        {"cursor": "garbage"},
        {"published_from": "2026-01-01T00:00:00"},  # без часового поясу
    ):
        response = api.get(url, params=params, headers=data.headers)
        assert response.status_code == 422, params


def test_get_release(api: TestClient, data: Data) -> None:
    release_id = data.release_ids[0]
    assert api.get(f"/api/v1/releases/{release_id}", headers=data.headers).json()["tag"] == "v1.0.4"
    assert api.get("/api/v1/releases/999999", headers=data.headers).status_code == 404


def test_subscribe_is_idempotent(api: TestClient, data: Data) -> None:
    url = f"/api/v1/repos/{data.repo_id}/subscription"
    assert api.put(url, headers=data.headers).status_code == 201
    assert api.put(url, headers=data.headers).status_code == 200
    assert api.delete(url, headers=data.headers).status_code == 204
    assert api.delete(url, headers=data.headers).status_code == 204
    missing = api.put("/api/v1/repos/999999/subscription", headers=data.headers)
    assert missing.status_code == 404


def test_feed_and_mark_viewed(api: TestClient, data: Data) -> None:
    h = data.headers
    assert api.get("/api/v1/feed", headers=h).json()["items"] == []

    api.put(f"/api/v1/repos/{data.repo_id}/subscription", headers=h)
    feed = api.get("/api/v1/feed", headers=h).json()["items"]
    assert [r["id"] for r in feed] == data.release_ids

    newest = data.release_ids[0]
    assert api.put(f"/api/v1/releases/{newest}/view", headers=h).status_code == 201
    assert api.put(f"/api/v1/releases/{newest}/view", headers=h).status_code == 200
    feed = api.get("/api/v1/feed", headers=h).json()["items"]
    assert newest not in [r["id"] for r in feed]
    assert len(feed) == 4


def test_mark_viewed_without_subscription(api: TestClient, data: Data) -> None:
    response = api.put(f"/api/v1/releases/{data.release_ids[0]}/view", headers=data.headers)
    assert response.status_code == 409
    assert response.json()["type"] == "/problems/not-subscribed"
    missing = api.put("/api/v1/releases/999999/view", headers=data.headers)
    assert missing.status_code == 404


def test_concurrent_mark_viewed_creates_one_row(
    api: TestClient, data: Data, clean_db: Engine
) -> None:
    """Десять одночасних запитів: рівно один отримує 201, решта 200, у базі один рядок."""
    api.put(f"/api/v1/repos/{data.repo_id}/subscription", headers=data.headers)
    url = f"/api/v1/releases/{data.release_ids[0]}/view"
    with ThreadPoolExecutor(max_workers=10) as pool:
        codes = list(pool.map(lambda _: api.put(url, headers=data.headers).status_code, range(10)))
    assert sorted(codes) == [200] * 9 + [201]
    with Session(clean_db) as sess:
        assert sess.scalar(select(func.count()).select_from(ReleaseViewRow)) == 1
