import asyncio
import logging
from collections.abc import AsyncIterator, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Protocol

from relwatch.domain.errors import ValidationError
from relwatch.domain.models import Release, Repo
from relwatch.errors import RelwatchError

logger = logging.getLogger(__name__)

# --- протоколи, які сервіс очікує від адаптерів (оголошені з боку споживача) ---


class ReleaseSource(Protocol):
    def iter_releases(self, owner: str, name: str) -> AsyncIterator[Mapping[str, Any]]: ...


class ReleaseStore(Protocol):
    def add_many(self, releases: Iterable[Release]) -> int: ...


class Transaction(Protocol):
    def commit(self) -> None: ...

    def rollback(self) -> None: ...


# --- звіт про збір ---


@dataclass
class RepoReport:
    repo: str
    fetched: int = 0
    inserted: int = 0
    rejected: int = 0
    error: str | None = None


@dataclass
class CollectReport:
    repos: list[RepoReport] = field(default_factory=list)

    @property
    def fetched(self) -> int:
        return sum(r.fetched for r in self.repos)

    @property
    def inserted(self) -> int:
        return sum(r.inserted for r in self.repos)

    @property
    def rejected(self) -> int:
        return sum(r.rejected for r in self.repos)

    @property
    def failed(self) -> int:
        return sum(1 for r in self.repos if r.error is not None)


# --- етапи конвеєра ---


def parse_release(raw: Mapping[str, Any], repo_id: int) -> Release:
    """Перетворює сирий запис GitHub на доменний Release або кидає ValidationError."""
    if raw.get("draft"):
        raise ValidationError("draft releases are not tracked")
    try:
        github_id = raw["id"]
        tag = raw["tag_name"]
        published_raw = raw["published_at"]
        if not isinstance(github_id, int) or not isinstance(tag, str):
            raise TypeError("id must be int and tag_name must be str")
        if not isinstance(published_raw, str):
            raise TypeError("published_at must be a string")
        published_at = datetime.fromisoformat(published_raw)
    except (KeyError, TypeError, ValueError) as exc:
        raise ValidationError(f"malformed release record: {exc}") from exc
    return Release(
        repo_id=repo_id,
        github_id=github_id,
        tag=tag,
        published_at=published_at,
        name=(raw.get("name") or "")[:255],
        prerelease=bool(raw.get("prerelease", False)),
        html_url=(raw.get("html_url") or "")[:500],
        body=raw.get("body") or "",
    )


async def normalize(
    raws: AsyncIterator[Mapping[str, Any]], repo_id: int, report: RepoReport
) -> AsyncIterator[Release]:
    """Розбирає записи; некоректні пропускає й рахує, обробка не зупиняється."""
    async for raw in raws:
        report.fetched += 1
        try:
            yield parse_release(raw, repo_id)
        except ValidationError as exc:
            report.rejected += 1
            logger.info(
                "release rejected",
                extra={"repo": report.repo, "github_id": raw.get("id"), "reason": str(exc)},
            )


async def batched(items: AsyncIterator[Release], size: int) -> AsyncIterator[list[Release]]:
    """Групує записи в пачки по size штук для вставки одним запитом."""
    batch: list[Release] = []
    async for item in items:
        batch.append(item)
        if len(batch) >= size:
            yield batch
            batch = []
    if batch:
        yield batch


# --- сервіс ---


class CollectService:
    """Збирає релізи для списку репозиторіїв.

    Репозиторії обробляються паралельно (asyncio, не більше concurrency
    одночасно): більшість часу йде на очікування мережі. Кожна пачка
    одразу фіксується, тож задачі не змішують незафіксовані зміни.
    """

    def __init__(
        self,
        source: ReleaseSource,
        store: ReleaseStore,
        tx: Transaction,
        *,
        batch_size: int = 100,
        concurrency: int = 4,
    ) -> None:
        self._source = source
        self._store = store
        self._tx = tx
        self._batch_size = batch_size
        self._concurrency = concurrency

    async def collect(self, repos: Sequence[Repo]) -> CollectReport:
        semaphore = asyncio.Semaphore(self._concurrency)

        async def limited(repo: Repo) -> RepoReport:
            async with semaphore:
                return await self.collect_repo(repo)

        reports = await asyncio.gather(*(limited(repo) for repo in repos))
        return CollectReport(repos=list(reports))

    async def collect_repo(self, repo: Repo) -> RepoReport:
        if repo.id is None:
            raise ValueError("repository must be saved before collecting")
        report = RepoReport(repo=repo.full_name)
        raws = self._source.iter_releases(repo.owner, repo.name)
        try:
            async for batch in batched(normalize(raws, repo.id, report), self._batch_size):
                try:
                    report.inserted += self._store.add_many(batch)
                    self._tx.commit()
                except RelwatchError:
                    self._tx.rollback()
                    raise
        except RelwatchError as exc:
            # Збій одного репозиторію (мережа, ліміт, 404) не зупиняє збір інших.
            report.error = f"{type(exc).__name__}: {exc}"
            logger.warning("collect failed", extra={"repo": repo.full_name, "error": report.error})
        logger.info(
            "collect finished",
            extra={
                "repo": report.repo,
                "fetched": report.fetched,
                "inserted": report.inserted,
                "rejected": report.rejected,
            },
        )
        return report
