from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Response, status
from pydantic import BaseModel, Field

from relwatch.api.deps import CurrentAdmin, CurrentUser, SessionDep
from relwatch.domain.models import Repo
from relwatch.domain.queries import MAX_PAGE_SIZE
from relwatch.services.repos import RepoCatalog
from relwatch.storage.repositories import RepoRepository

router = APIRouter(prefix="/api/v1/repos", tags=["repos"])


def get_catalog(session: SessionDep) -> RepoCatalog:
    return RepoCatalog(RepoRepository(session), session)


CatalogDep = Annotated[RepoCatalog, Depends(get_catalog)]


class RepoIn(BaseModel):
    full_name: str = Field(min_length=3, max_length=140, examples=["psf/requests"])


class RepoOut(BaseModel):
    id: int
    owner: str
    name: str
    full_name: str
    created_at: datetime

    @classmethod
    def from_domain(cls, repo: Repo) -> "RepoOut":
        assert repo.id is not None
        return cls(
            id=repo.id,
            owner=repo.owner,
            name=repo.name,
            full_name=repo.full_name,
            created_at=repo.created_at,
        )


class RepoPageOut(BaseModel):
    items: list[RepoOut]
    total: int
    limit: int
    offset: int


NOT_FOUND: dict[int | str, dict[str, Any]] = {404: {"description": "Репозиторій не знайдено"}}
ADMIN_ONLY: dict[int | str, dict[str, Any]] = {
    401: {"description": "Немає токена"},
    403: {"description": "Потрібна роль admin"},
}


@router.get("", summary="Список репозиторіїв (пагінація limit/offset)")
def list_repos(
    _: CurrentUser,
    catalog: CatalogDep,
    limit: Annotated[int, Query(ge=1, le=MAX_PAGE_SIZE)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> RepoPageOut:
    page = catalog.list_page(limit=limit, offset=offset)
    return RepoPageOut(
        items=[RepoOut.from_domain(r) for r in page.items],
        total=page.total,
        limit=page.limit,
        offset=page.offset,
    )


@router.get("/{repo_id}", summary="Один репозиторій", responses=NOT_FOUND)
def get_repo(repo_id: int, _: CurrentUser, catalog: CatalogDep) -> RepoOut:
    return RepoOut.from_domain(catalog.get(repo_id))


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    summary="Додати репозиторій (адмін)",
    responses={**ADMIN_ONLY, 409: {"description": "Репозиторій уже є"}},
)
def create_repo(body: RepoIn, _: CurrentAdmin, catalog: CatalogDep) -> RepoOut:
    return RepoOut.from_domain(catalog.add(body.full_name))


@router.put(
    "/{repo_id}",
    summary="Перейменувати репозиторій (адмін)",
    responses={**ADMIN_ONLY, **NOT_FOUND, 409: {"description": "Таке ім'я вже зайняте"}},
)
def rename_repo(repo_id: int, body: RepoIn, _: CurrentAdmin, catalog: CatalogDep) -> RepoOut:
    return RepoOut.from_domain(catalog.rename(repo_id, body.full_name))


@router.delete(
    "/{repo_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Видалити репозиторій разом з його релізами (адмін)",
    responses={**ADMIN_ONLY, **NOT_FOUND},
)
def delete_repo(repo_id: int, _: CurrentAdmin, catalog: CatalogDep) -> Response:
    catalog.delete(repo_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
