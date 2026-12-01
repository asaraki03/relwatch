from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy.orm import Session

from relwatch.domain.errors import ConflictError, NotFoundError, ValidationError
from relwatch.domain.models import Release, ReleaseView, Repo, Role, Subscription, User
from relwatch.domain.queries import ReleaseCursor, ReleaseFilter
from relwatch.storage.repositories import (
    ReleaseRepository,
    ReleaseViewRepository,
    RepoRepository,
    SubscriptionRepository,
    UserRepository,
)

T0 = datetime(2026, 1, 1, tzinfo=UTC)


def make_user(session: Session, email: str = "alice@example.com") -> User:
    return UserRepository(session).add(User(email=email, password_hash="hash"))


def make_repo(session: Session, full_name: str = "pallets/flask") -> Repo:
    return RepoRepository(session).add(Repo.parse(full_name))


def make_releases(repo_id: int, count: int, *, start_id: int = 1) -> list[Release]:
    return [
        Release(
            repo_id=repo_id,
            github_id=start_id + i,
            tag=f"v1.{i}.0",
            published_at=T0 + timedelta(days=i),
            prerelease=i % 3 == 0,
        )
        for i in range(count)
    ]


def repo_id(repo: Repo) -> int:
    assert repo.id is not None
    return repo.id


class TestUsers:
    def test_add_and_find_by_email_case_insensitive(self, session: Session) -> None:
        repo = UserRepository(session)
        user = repo.add(User(email="Bob@Example.com", password_hash="h", role=Role.ADMIN))
        assert user.id is not None
        found = repo.get_by_email("BOB@example.COM")
        assert found == user
        assert found.is_admin
        assert repo.get(user.id) == user

    def test_duplicate_email_is_conflict_and_session_stays_usable(self, session: Session) -> None:
        make_user(session)
        with pytest.raises(ConflictError):
            make_user(session)
        assert UserRepository(session).get_by_email("alice@example.com") is not None

    def test_missing(self, session: Session) -> None:
        assert UserRepository(session).get(999_999) is None
        assert UserRepository(session).get_by_email("nobody@example.com") is None


class TestRepos:
    def test_crud(self, session: Session) -> None:
        repos = RepoRepository(session)
        flask = make_repo(session)
        assert repos.get_by_full_name("PALLETS", "Flask") == flask

        renamed = repos.update(Repo(id=flask.id, owner="pallets", name="quart"))
        assert renamed.full_name == "pallets/quart"
        assert repos.delete(repo_id(renamed)) is True
        assert repos.get(repo_id(renamed)) is None
        assert repos.delete(repo_id(renamed)) is False

    def test_duplicate_is_conflict(self, session: Session) -> None:
        make_repo(session)
        with pytest.raises(ConflictError):
            make_repo(session)

    def test_update_to_existing_name_is_conflict(self, session: Session) -> None:
        make_repo(session, "a/one")
        two = make_repo(session, "a/two")
        with pytest.raises(ConflictError):
            RepoRepository(session).update(Repo(id=two.id, owner="a", name="one"))

    def test_update_missing(self, session: Session) -> None:
        with pytest.raises(NotFoundError):
            RepoRepository(session).update(Repo(id=999_999, owner="a", name="b"))
        with pytest.raises(NotFoundError):
            RepoRepository(session).update(Repo(owner="a", name="b"))

    def test_list_page_and_count(self, session: Session) -> None:
        for name in ["c/c", "a/a", "b/b"]:
            make_repo(session, name)
        repos = RepoRepository(session)
        assert repos.count() == 3
        assert [r.full_name for r in repos.list_page(limit=2)] == ["a/a", "b/b"]
        assert [r.full_name for r in repos.list_page(limit=2, offset=2)] == ["c/c"]
        assert [r.full_name for r in repos.all()] == ["c/c", "a/a", "b/b"]

    def test_page_size_is_validated(self, session: Session) -> None:
        with pytest.raises(ValidationError):
            RepoRepository(session).list_page(limit=0)


class TestReleases:
    def test_add_many_is_idempotent(self, session: Session) -> None:
        rid = repo_id(make_repo(session))
        releases = ReleaseRepository(session)
        assert releases.add_many(make_releases(rid, 5)) == 5
        assert releases.add_many(make_releases(rid, 7)) == 2
        assert releases.add_many([]) == 0
        assert len(releases.list_page(ReleaseFilter(), limit=100)) == 7

    def test_add_for_missing_repo_is_not_found(self, session: Session) -> None:
        with pytest.raises(NotFoundError):
            ReleaseRepository(session).add_many(make_releases(999_999, 1))

    def test_get(self, session: Session) -> None:
        rid = repo_id(make_repo(session))
        releases = ReleaseRepository(session)
        releases.add_many(make_releases(rid, 1))
        [stored] = releases.list_page(ReleaseFilter(), limit=1)
        assert stored.id is not None
        assert releases.get(stored.id) == stored
        assert releases.get(999_999) is None

    def test_filters(self, session: Session) -> None:
        a = repo_id(make_repo(session, "a/a"))
        b = repo_id(make_repo(session, "b/b"))
        releases = ReleaseRepository(session)
        releases.add_many(make_releases(a, 10))
        releases.add_many(make_releases(b, 4, start_id=100))
        releases.add_many([Release(repo_id=b, github_id=500, tag="v2.0_rc%", published_at=T0)])

        def tags(f: ReleaseFilter) -> set[str]:
            return {r.tag for r in releases.list_page(f, limit=100)}

        assert len(tags(ReleaseFilter(repo_id=a))) == 10
        assert tags(ReleaseFilter(repo_id=a, prerelease=True)) == {
            "v1.0.0",
            "v1.3.0",
            "v1.6.0",
            "v1.9.0",
        }
        window = ReleaseFilter(
            repo_id=a, published_from=T0 + timedelta(days=2), published_to=T0 + timedelta(days=4)
        )
        assert tags(window) == {"v1.2.0", "v1.3.0", "v1.4.0"}
        # % і _ у пошуку — звичайні символи, а не шаблони LIKE.
        assert tags(ReleaseFilter(tag="_RC%")) == {"v2.0_rc%"}
        assert tags(ReleaseFilter(tag="1.1")) == {"v1.1.0"}

    def test_keyset_pagination_has_no_duplicates_or_gaps(self, session: Session) -> None:
        rid = repo_id(make_repo(session))
        same_time = [
            Release(repo_id=rid, github_id=i, tag=f"t{i}", published_at=T0) for i in range(1, 8)
        ]
        releases = ReleaseRepository(session)
        releases.add_many(same_time + make_releases(rid, 6, start_id=100))

        seen: list[int] = []
        cursor: ReleaseCursor | None = None
        while page := releases.list_page(ReleaseFilter(), limit=4, after=cursor):
            seen += [r.github_id for r in page]
            last = page[-1]
            assert last.id is not None
            cursor = ReleaseCursor(published_at=last.published_at, id=last.id)
        assert len(seen) == len(set(seen)) == 13


class TestSubscriptionsAndFeed:
    def test_subscribe_is_idempotent(self, session: Session) -> None:
        user, repo = make_user(session), make_repo(session)
        assert user.id is not None and repo.id is not None
        subs = SubscriptionRepository(session)
        sub = Subscription(user_id=user.id, repo_id=repo.id)
        assert subs.add(sub) is True
        assert subs.add(sub) is False
        assert subs.exists(user.id, repo.id, lock=True)
        assert subs.remove(user.id, repo.id) is True
        assert subs.remove(user.id, repo.id) is False
        assert not subs.exists(user.id, repo.id)

    def test_subscribe_to_missing_repo(self, session: Session) -> None:
        user = make_user(session)
        assert user.id is not None
        with pytest.raises(NotFoundError):
            SubscriptionRepository(session).add(Subscription(user_id=user.id, repo_id=999_999))

    def test_unread_feed(self, session: Session) -> None:
        user = make_user(session)
        assert user.id is not None
        followed = repo_id(make_repo(session, "a/followed"))
        other = repo_id(make_repo(session, "a/other"))
        releases = ReleaseRepository(session)
        releases.add_many(make_releases(followed, 3))
        releases.add_many(make_releases(other, 3, start_id=100))
        SubscriptionRepository(session).add(Subscription(user_id=user.id, repo_id=followed))

        feed = releases.unread_feed(user.id, limit=10)
        assert [r.tag for r in feed] == ["v1.2.0", "v1.1.0", "v1.0.0"]

        views = ReleaseViewRepository(session)
        newest_id = feed[0].id
        assert newest_id is not None
        assert views.add(ReleaseView(user_id=user.id, release_id=newest_id)) is True
        assert views.add(ReleaseView(user_id=user.id, release_id=newest_id)) is False
        assert [r.tag for r in releases.unread_feed(user.id, limit=10)] == ["v1.1.0", "v1.0.0"]

        # Інший користувач бачить свою стрічку незалежно.
        bob = make_user(session, "bob@example.com")
        assert bob.id is not None
        assert releases.unread_feed(bob.id, limit=10) == []
