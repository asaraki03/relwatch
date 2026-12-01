from collections.abc import AsyncIterator, Iterable, Mapping
from typing import Any

import pytest

from relwatch.domain.errors import ValidationError
from relwatch.domain.models import Release, Repo
from relwatch.services.collect import CollectService, batched, parse_release
from relwatch.sources.errors import SourceUnavailableError
from relwatch.storage.errors import StorageError


def raw(github_id: int, **overrides: Any) -> dict[str, Any]:
    record: dict[str, Any] = {
        "id": github_id,
        "tag_name": f"v{github_id}",
        "name": None,
        "published_at": "2026-02-19T05:01:30Z",
        "prerelease": False,
        "draft": False,
        "html_url": f"https://github.com/o/r/releases/tag/v{github_id}",
        "body": None,
    }
    record.update(overrides)
    return record


class FakeSource:
    def __init__(self, data: dict[str, list[dict[str, Any]]], fail: set[str] | None = None):
        self.data = data
        self.fail = fail or set()

    async def iter_releases(self, owner: str, name: str) -> AsyncIterator[Mapping[str, Any]]:
        full = f"{owner}/{name}"
        for item in self.data.get(full, []):
            yield item
        if full in self.fail:
            raise SourceUnavailableError("network down")


class FakeStore:
    """Імітує ReleaseRepository: пам'ятає github_id і не створює дублів."""

    def __init__(self, fail_on_batch: int | None = None) -> None:
        self.saved: dict[int, Release] = {}
        self.batches: list[int] = []
        self.fail_on_batch = fail_on_batch

    def add_many(self, releases: Iterable[Release]) -> int:
        items = list(releases)
        self.batches.append(len(items))
        if self.fail_on_batch == len(self.batches):
            raise StorageError("db down")
        new = [r for r in items if r.github_id not in self.saved]
        self.saved.update((r.github_id, r) for r in new)
        return len(new)


class FakeTx:
    def __init__(self) -> None:
        self.commits = 0
        self.rollbacks = 0

    def commit(self) -> None:
        self.commits += 1

    def rollback(self) -> None:
        self.rollbacks += 1


def repo(full_name: str, repo_id: int) -> Repo:
    owner, name = full_name.split("/")
    return Repo(id=repo_id, owner=owner, name=name)


class TestParseRelease:
    def test_parses_github_record(self) -> None:
        release = parse_release(raw(5, name="Flask 3", prerelease=True, body="notes"), repo_id=1)
        assert release.github_id == 5
        assert release.tag == "v5"
        assert release.title == "Flask 3"
        assert release.prerelease
        assert release.published_at.tzinfo is not None
        assert release.body == "notes"

    def test_null_name_and_body_become_empty(self) -> None:
        release = parse_release(raw(5), repo_id=1)
        assert (release.name, release.body) == ("", "")

    def test_truncates_long_name(self) -> None:
        assert len(parse_release(raw(5, name="x" * 300), repo_id=1).name) == 255

    @pytest.mark.parametrize(
        "overrides",
        [
            {"draft": True},
            {"published_at": None},
            {"published_at": "not a date"},
            {"published_at": "2026-02-19T05:01:30"},  # без часового поясу
            {"tag_name": ""},
            {"tag_name": 123},
            {"id": "1"},
            {"id": -1},
        ],
    )
    def test_rejects_bad_records(self, overrides: dict[str, Any]) -> None:
        with pytest.raises(ValidationError):
            parse_release(raw(5, **overrides), repo_id=1)

    def test_rejects_missing_field(self) -> None:
        record = raw(5)
        del record["tag_name"]
        with pytest.raises(ValidationError):
            parse_release(record, repo_id=1)


async def test_batched() -> None:
    async def gen() -> AsyncIterator[Release]:
        for i in range(1, 6):
            yield parse_release(raw(i), repo_id=1)

    sizes = [len(b) async for b in batched(gen(), 2)]
    assert sizes == [2, 2, 1]


async def test_collect_counts_rejected_and_continues() -> None:
    data = {"o/r": [raw(1), raw(2, tag_name=""), raw(3), raw(4, draft=True), raw(5)]}
    store, tx = FakeStore(), FakeTx()
    report = await CollectService(FakeSource(data), store, tx, batch_size=2).collect(
        [repo("o/r", 1)]
    )
    [r] = report.repos
    assert (r.fetched, r.inserted, r.rejected, r.error) == (5, 3, 2, None)
    assert store.batches == [2, 1]
    assert tx.commits == 2


async def test_collect_is_idempotent() -> None:
    data = {"o/r": [raw(i) for i in range(1, 4)]}
    store, tx = FakeStore(), FakeTx()
    service = CollectService(FakeSource(data), store, tx)
    first = await service.collect([repo("o/r", 1)])
    second = await service.collect([repo("o/r", 1)])
    assert (first.inserted, second.inserted) == (3, 0)
    assert second.fetched == 3


async def test_source_failure_does_not_stop_other_repos() -> None:
    data = {"a/broken": [raw(1)], "b/ok": [raw(10), raw(11)]}
    store, tx = FakeStore(), FakeTx()
    service = CollectService(FakeSource(data, fail={"a/broken"}), store, tx, batch_size=1)
    report = await service.collect([repo("a/broken", 1), repo("b/ok", 2)])
    broken, ok = report.repos
    assert broken.error is not None and "SourceUnavailableError" in broken.error
    assert broken.inserted == 1  # те, що встигли зібрати до збою, збережено
    assert ok.error is None and ok.inserted == 2
    assert report.failed == 1
    assert (report.fetched, report.inserted, report.rejected) == (3, 3, 0)


async def test_storage_failure_rolls_back_and_is_reported() -> None:
    data = {"o/r": [raw(1), raw(2), raw(3)]}
    store, tx = FakeStore(fail_on_batch=2), FakeTx()
    report = await CollectService(FakeSource(data), store, tx, batch_size=1).collect(
        [repo("o/r", 1)]
    )
    [r] = report.repos
    assert r.inserted == 1
    assert r.error is not None and "StorageError" in r.error
    assert (tx.commits, tx.rollbacks) == (1, 1)


async def test_unsaved_repo_is_programming_error() -> None:
    service = CollectService(FakeSource({}), FakeStore(), FakeTx())
    with pytest.raises(ValueError):
        await service.collect_repo(Repo(owner="o", name="r"))
