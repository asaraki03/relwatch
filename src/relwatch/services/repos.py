from dataclasses import dataclass
from typing import Protocol

from relwatch.domain.errors import ConflictError, NotFoundError
from relwatch.domain.models import Repo
from relwatch.domain.queries import check_page_size
from relwatch.services.auth import Committer


class RepoStore(Protocol):
    def add(self, repo: Repo) -> Repo: ...

    def get(self, repo_id: int) -> Repo | None: ...

    def get_by_full_name(self, owner: str, name: str) -> Repo | None: ...

    def list_page(self, *, limit: int, offset: int = 0) -> list[Repo]: ...

    def count(self) -> int: ...

    def update(self, repo: Repo) -> Repo: ...

    def delete(self, repo_id: int) -> bool: ...


@dataclass(frozen=True, slots=True)
class RepoPage:
    items: list[Repo]
    total: int
    limit: int
    offset: int


class RepoCatalog:
    def __init__(self, repos: RepoStore, tx: Committer) -> None:
        self._repos = repos
        self._tx = tx

    def list_page(self, *, limit: int, offset: int) -> RepoPage:
        check_page_size(limit)
        offset = max(offset, 0)
        return RepoPage(
            items=self._repos.list_page(limit=limit, offset=offset),
            total=self._repos.count(),
            limit=limit,
            offset=offset,
        )

    def get(self, repo_id: int) -> Repo:
        repo = self._repos.get(repo_id)
        if repo is None:
            raise NotFoundError(f"repository {repo_id} not found")
        return repo

    def add(self, full_name: str) -> Repo:
        repo = Repo.parse(full_name)
        self._ensure_unique(repo)
        saved = self._repos.add(repo)
        self._tx.commit()
        return saved

    def rename(self, repo_id: int, full_name: str) -> Repo:
        current = self.get(repo_id)
        parsed = Repo.parse(full_name)
        renamed = Repo(
            id=repo_id, owner=parsed.owner, name=parsed.name, created_at=current.created_at
        )
        self._ensure_unique(renamed)
        saved = self._repos.update(renamed)
        self._tx.commit()
        return saved

    def delete(self, repo_id: int) -> None:
        if not self._repos.delete(repo_id):
            raise NotFoundError(f"repository {repo_id} not found")
        self._tx.commit()

    def _ensure_unique(self, repo: Repo) -> None:
        # GitHub не розрізняє регістр імен: Psf/Requests і psf/requests є одним репозиторієм.
        existing = self._repos.get_by_full_name(repo.owner, repo.name)
        if existing is not None and existing.id != repo.id:
            raise ConflictError(f"repository {existing.full_name} already exists")
