from dataclasses import dataclass
from datetime import UTC, datetime

import pytest

from relwatch.domain.errors import NotFoundError, NotSubscribedError
from relwatch.domain.models import Release, ReleaseView, Repo, Subscription, User
from relwatch.services.subscriptions import SubscriptionService

USER = User(id=1, email="u@example.com", password_hash="x")
REPO = Repo(id=10, owner="psf", name="requests")
RELEASE = Release(
    id=100, repo_id=10, github_id=1, tag="v1", published_at=datetime(2026, 1, 1, tzinfo=UTC)
)


class FakeRepos:
    def get(self, repo_id: int) -> Repo | None:
        return REPO if repo_id == REPO.id else None


class FakeReleases:
    def get(self, release_id: int) -> Release | None:
        return RELEASE if release_id == RELEASE.id else None


class FakeSubs:
    def __init__(self) -> None:
        self.keys: set[tuple[int, int]] = set()
        self.locked: list[tuple[int, int]] = []

    def add(self, sub: Subscription) -> bool:
        key = (sub.user_id, sub.repo_id)
        created = key not in self.keys
        self.keys.add(key)
        return created

    def remove(self, user_id: int, repo_id: int) -> bool:
        if (user_id, repo_id) not in self.keys:
            return False
        self.keys.remove((user_id, repo_id))
        return True

    def exists(self, user_id: int, repo_id: int, *, lock: bool = False) -> bool:
        if lock:
            self.locked.append((user_id, repo_id))
        return (user_id, repo_id) in self.keys


class FakeViews:
    def __init__(self) -> None:
        self.keys: set[tuple[int, int]] = set()

    def add(self, view: ReleaseView) -> bool:
        key = (view.user_id, view.release_id)
        created = key not in self.keys
        self.keys.add(key)
        return created


class FakeTx:
    def __init__(self) -> None:
        self.commits = 0

    def commit(self) -> None:
        self.commits += 1


@dataclass
class Env:
    service: SubscriptionService
    subs: FakeSubs
    views: FakeViews
    tx: FakeTx


@pytest.fixture
def env() -> Env:
    subs, views, tx = FakeSubs(), FakeViews(), FakeTx()
    service = SubscriptionService(
        repos=FakeRepos(), releases=FakeReleases(), subscriptions=subs, views=views, tx=tx
    )
    return Env(service, subs, views, tx)


def test_subscribe_is_idempotent(env: Env) -> None:
    assert env.service.subscribe(USER, 10) is True
    assert env.service.subscribe(USER, 10) is False
    assert env.subs.keys == {(1, 10)}


def test_subscribe_unknown_repo(env: Env) -> None:
    with pytest.raises(NotFoundError):
        env.service.subscribe(USER, 999)
    assert env.tx.commits == 0


def test_unsubscribe_is_idempotent(env: Env) -> None:
    env.service.subscribe(USER, 10)
    assert env.service.unsubscribe(USER, 10) is True
    assert env.service.unsubscribe(USER, 10) is False
    assert env.subs.keys == set()


def test_mark_viewed_requires_subscription(env: Env) -> None:
    with pytest.raises(NotSubscribedError):
        env.service.mark_viewed(USER, 100)
    assert env.views.keys == set()
    assert env.tx.commits == 0


def test_mark_viewed_is_idempotent_and_locks(env: Env) -> None:
    env.service.subscribe(USER, 10)
    assert env.service.mark_viewed(USER, 100) is True
    assert env.service.mark_viewed(USER, 100) is False
    assert env.views.keys == {(1, 100)}
    assert env.subs.locked == [(1, 10), (1, 10)]


def test_mark_viewed_unknown_release(env: Env) -> None:
    with pytest.raises(NotFoundError):
        env.service.mark_viewed(USER, 555)
