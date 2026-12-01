import pytest

from relwatch.domain.errors import ConflictError, NotFoundError, ValidationError
from relwatch.domain.models import Repo
from relwatch.services.repos import RepoCatalog


class FakeRepos:
    def __init__(self) -> None:
        self.by_id: dict[int, Repo] = {}
        self.next_id = 1

    def add(self, repo: Repo) -> Repo:
        saved = Repo(id=self.next_id, owner=repo.owner, name=repo.name)
        self.by_id[self.next_id] = saved
        self.next_id += 1
        return saved

    def get(self, repo_id: int) -> Repo | None:
        return self.by_id.get(repo_id)

    def get_by_full_name(self, owner: str, name: str) -> Repo | None:
        key = f"{owner}/{name}".lower()
        return next((r for r in self.by_id.values() if r.full_name.lower() == key), None)

    def list_page(self, *, limit: int, offset: int = 0) -> list[Repo]:
        ordered = sorted(self.by_id.values(), key=lambda r: (r.owner, r.name))
        return ordered[offset : offset + limit]

    def count(self) -> int:
        return len(self.by_id)

    def update(self, repo: Repo) -> Repo:
        assert repo.id is not None
        self.by_id[repo.id] = repo
        return repo

    def delete(self, repo_id: int) -> bool:
        return self.by_id.pop(repo_id, None) is not None


class FakeTx:
    def __init__(self) -> None:
        self.commits = 0

    def commit(self) -> None:
        self.commits += 1


@pytest.fixture
def tx() -> FakeTx:
    return FakeTx()


@pytest.fixture
def catalog(tx: FakeTx) -> RepoCatalog:
    return RepoCatalog(FakeRepos(), tx)


def test_add_and_get(catalog: RepoCatalog, tx: FakeTx) -> None:
    repo = catalog.add(" psf/requests ")
    assert repo.full_name == "psf/requests"
    assert catalog.get(repo.id or 0) == repo
    assert tx.commits == 1


def test_add_rejects_bad_name(catalog: RepoCatalog, tx: FakeTx) -> None:
    with pytest.raises(ValidationError):
        catalog.add("no-slash")
    assert tx.commits == 0


def test_duplicate_is_case_insensitive(catalog: RepoCatalog, tx: FakeTx) -> None:
    catalog.add("psf/requests")
    with pytest.raises(ConflictError):
        catalog.add("PSF/Requests")
    assert tx.commits == 1


def test_get_missing(catalog: RepoCatalog) -> None:
    with pytest.raises(NotFoundError):
        catalog.get(42)


def test_pagination(catalog: RepoCatalog) -> None:
    for name in ["c/c", "a/a", "b/b"]:
        catalog.add(name)
    page = catalog.list_page(limit=2, offset=1)
    assert [r.full_name for r in page.items] == ["b/b", "c/c"]
    assert (page.total, page.limit, page.offset) == (3, 2, 1)


def test_page_size_is_checked(catalog: RepoCatalog) -> None:
    with pytest.raises(ValidationError):
        catalog.list_page(limit=0, offset=0)


def test_rename(catalog: RepoCatalog) -> None:
    repo = catalog.add("psf/requests")
    renamed = catalog.rename(repo.id or 0, "psf/Requests")
    assert renamed.full_name == "psf/Requests"
    assert renamed.created_at == repo.created_at


def test_rename_to_taken_name(catalog: RepoCatalog) -> None:
    catalog.add("psf/requests")
    other = catalog.add("pallets/flask")
    with pytest.raises(ConflictError):
        catalog.rename(other.id or 0, "psf/requests")


def test_delete(catalog: RepoCatalog, tx: FakeTx) -> None:
    repo = catalog.add("psf/requests")
    catalog.delete(repo.id or 0)
    assert tx.commits == 2
    with pytest.raises(NotFoundError):
        catalog.delete(repo.id or 0)
