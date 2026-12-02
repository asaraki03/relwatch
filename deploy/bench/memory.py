"""Порівняння пікової пам'яті: лінивий конвеєр збору проти «жадібного».

Лінивий: CollectService читає записи по одному й вставляє пачками по 100.
Жадібний: спершу всі сирі записи в список, потім усі Release у список, потім одна вставка.
База даних і мережа не потрібні: джерело й сховище замінено простими заглушками.

Запуск:  python deploy/bench/memory.py
"""

import asyncio
import tracemalloc
from collections.abc import AsyncIterator, Callable, Coroutine, Iterable, Mapping
from typing import Any

from relwatch.domain.models import Release, Repo
from relwatch.services.collect import CollectService, parse_release

BODY = "x" * 2000  # типовий опис релізу на GitHub займає кілька кілобайт


def fake_raw(i: int) -> dict[str, Any]:
    return {
        "id": i,
        "tag_name": f"v{i // 100}.{i % 100}.0",
        "name": f"Release {i}",
        "published_at": "2026-11-01T12:00:00+00:00",
        "prerelease": False,
        "html_url": f"https://github.com/demo/demo/releases/{i}",
        "body": BODY + str(i),  # окремий рядок для кожного запису, як після JSON-розбору
    }


class FakeSource:
    def __init__(self, count: int) -> None:
        self._count = count

    async def iter_releases(self, owner: str, name: str) -> AsyncIterator[Mapping[str, Any]]:
        for i in range(1, self._count + 1):
            yield fake_raw(i)


class CountingStore:
    """Нічого не зберігає, лише рахує: так вимірюється пам'ять самого конвеєра."""

    def __init__(self) -> None:
        self.total = 0

    def add_many(self, releases: Iterable[Release]) -> int:
        n = sum(1 for _ in releases)
        self.total += n
        return n


class NoTx:
    def commit(self) -> None: ...

    def rollback(self) -> None: ...


REPO = Repo(id=1, owner="demo", name="demo")


async def lazy(count: int) -> int:
    store = CountingStore()
    service = CollectService(FakeSource(count), store, NoTx(), batch_size=100)
    await service.collect_repo(REPO)
    return store.total


async def eager(count: int) -> int:
    store = CountingStore()
    raws = [raw async for raw in FakeSource(count).iter_releases("demo", "demo")]
    releases = [parse_release(raw, repo_id=1) for raw in raws]
    return store.add_many(releases)


def peak_mib(run: Callable[[int], Coroutine[Any, Any, int]], count: int) -> tuple[int, float]:
    tracemalloc.start()
    total = asyncio.run(run(count))
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    return total, peak / 1024 / 1024


def main() -> None:
    print(f"{'записів':>9} | {'лінивий, МіБ':>13} | {'жадібний, МіБ':>14}")
    for count in (1_000, 10_000, 50_000):
        n_lazy, lazy_mib = peak_mib(lazy, count)
        n_eager, eager_mib = peak_mib(eager, count)
        assert n_lazy == n_eager == count
        print(f"{count:>9} | {lazy_mib:>13.2f} | {eager_mib:>14.2f}")


if __name__ == "__main__":
    main()
