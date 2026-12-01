from datetime import UTC, datetime, timedelta

import pytest

from relwatch.domain.errors import NotFoundError, ValidationError
from relwatch.domain.models import Release
from relwatch.domain.queries import ReleaseCursor, ReleaseFilter
from relwatch.services.releases import ReleaseFeed, decode_cursor, encode_cursor

T0 = datetime(2026, 1, 1, tzinfo=UTC)


def make_release(i: int) -> Release:
    return Release(id=i, repo_id=1, github_id=i, tag=f"v{i}", published_at=T0 + timedelta(days=i))


class FakeReleases:
    def __init__(self, count: int) -> None:
        self.items = [make_release(i) for i in range(1, count + 1)]
        self.unread_calls: list[int] = []

    def get(self, release_id: int) -> Release | None:
        return next((r for r in self.items if r.id == release_id), None)

    def list_page(
        self, filters: ReleaseFilter, *, limit: int, after: ReleaseCursor | None = None
    ) -> list[Release]:
        ordered = sorted(self.items, key=lambda r: (r.published_at, r.id or 0), reverse=True)
        if after is not None:
            ordered = [
                r for r in ordered if (r.published_at, r.id or 0) < (after.published_at, after.id)
            ]
        return ordered[:limit]

    def unread_feed(
        self, user_id: int, *, limit: int, after: ReleaseCursor | None = None
    ) -> list[Release]:
        self.unread_calls.append(user_id)
        return self.list_page(ReleaseFilter(), limit=limit, after=after)


def test_cursor_round_trip() -> None:
    release = make_release(7)
    cursor = decode_cursor(encode_cursor(release))
    assert cursor == ReleaseCursor(published_at=release.published_at, id=7)


@pytest.mark.parametrize("bad", ["", "%%%", "bm90LWEtY3Vyc29y", "MjAyNi0wMS0wMXwx"])
def test_bad_cursor(bad: str) -> None:
    with pytest.raises(ValidationError):
        decode_cursor(bad)


def test_walk_all_pages() -> None:
    feed = ReleaseFeed(FakeReleases(5))
    seen: list[int] = []
    cursor: str | None = None
    while True:
        page = feed.list_page(ReleaseFilter(), limit=2, cursor=cursor)
        seen += [r.id or 0 for r in page.items]
        if page.next_cursor is None:
            break
        cursor = page.next_cursor
    assert seen == [5, 4, 3, 2, 1]


def test_last_page_has_no_cursor() -> None:
    page = ReleaseFeed(FakeReleases(3)).list_page(ReleaseFilter(), limit=10)
    assert len(page.items) == 3
    assert page.next_cursor is None


def test_unread_uses_user() -> None:
    store = FakeReleases(2)
    page = ReleaseFeed(store).unread(42, limit=10)
    assert len(page.items) == 2
    assert store.unread_calls == [42]


def test_limit_checked() -> None:
    with pytest.raises(ValidationError):
        ReleaseFeed(FakeReleases(1)).list_page(ReleaseFilter(), limit=500)


def test_get_missing() -> None:
    with pytest.raises(NotFoundError):
        ReleaseFeed(FakeReleases(1)).get(99)
