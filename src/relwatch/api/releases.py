from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Response, status
from pydantic import AwareDatetime, BaseModel

from relwatch.api.deps import CurrentUser, SessionDep
from relwatch.api.subscriptions import SubscriptionsDep
from relwatch.domain.models import Release
from relwatch.domain.queries import MAX_PAGE_SIZE, ReleaseFilter
from relwatch.services.releases import ReleaseFeed, ReleasePage
from relwatch.storage.repositories import ReleaseRepository

router = APIRouter(prefix="/api/v1", tags=["releases"])


def get_feed(session: SessionDep) -> ReleaseFeed:
    return ReleaseFeed(ReleaseRepository(session))


FeedDep = Annotated[ReleaseFeed, Depends(get_feed)]
Limit = Annotated[int, Query(ge=1, le=MAX_PAGE_SIZE)]
Cursor = Annotated[str | None, Query(description="next_cursor з попередньої сторінки")]


class ReleaseOut(BaseModel):
    id: int
    repo_id: int
    tag: str
    title: str
    published_at: datetime
    prerelease: bool
    html_url: str
    body: str

    @classmethod
    def from_domain(cls, release: Release) -> "ReleaseOut":
        assert release.id is not None
        return cls(
            id=release.id,
            repo_id=release.repo_id,
            tag=release.tag,
            title=release.title,
            published_at=release.published_at,
            prerelease=release.prerelease,
            html_url=release.html_url,
            body=release.body,
        )


class ReleasePageOut(BaseModel):
    items: list[ReleaseOut]
    next_cursor: str | None

    @classmethod
    def from_page(cls, page: ReleasePage) -> "ReleasePageOut":
        return cls(
            items=[ReleaseOut.from_domain(r) for r in page.items], next_cursor=page.next_cursor
        )


class ViewOut(BaseModel):
    release_id: int
    viewed: bool = True


NOT_FOUND: dict[int | str, dict[str, Any]] = {404: {"description": "Реліз не знайдено"}}


@router.get("/releases", summary="Релізи з фільтрами, найновіші першими (курсорна пагінація)")
def list_releases(
    _: CurrentUser,
    feed: FeedDep,
    repo_id: int | None = None,
    prerelease: bool | None = None,
    published_from: AwareDatetime | None = None,
    published_to: AwareDatetime | None = None,
    tag: Annotated[str | None, Query(max_length=255, description="Частина тегу")] = None,
    limit: Limit = 20,
    cursor: Cursor = None,
) -> ReleasePageOut:
    filters = ReleaseFilter(
        repo_id=repo_id,
        prerelease=prerelease,
        published_from=published_from,
        published_to=published_to,
        tag=tag,
    )
    return ReleasePageOut.from_page(feed.list_page(filters, limit=limit, cursor=cursor))


@router.get("/releases/{release_id}", summary="Один реліз", responses=NOT_FOUND)
def get_release(release_id: int, _: CurrentUser, feed: FeedDep) -> ReleaseOut:
    return ReleaseOut.from_domain(feed.get(release_id))


@router.get("/feed", summary="Непереглянуті релізи репозиторіїв, на які я підписаний")
def unread_feed(
    user: CurrentUser, feed: FeedDep, limit: Limit = 20, cursor: Cursor = None
) -> ReleasePageOut:
    assert user.id is not None
    return ReleasePageOut.from_page(feed.unread(user.id, limit=limit, cursor=cursor))


@router.put(
    "/releases/{release_id}/view",
    summary="Позначити реліз переглянутим (ідемпотентно)",
    responses={
        200: {"description": "Вже було позначено раніше"},
        201: {"description": "Позначено зараз"},
        **NOT_FOUND,
        409: {"description": "Немає підписки на репозиторій релізу"},
    },
)
def mark_viewed(
    release_id: int, user: CurrentUser, service: SubscriptionsDep, response: Response
) -> ViewOut:
    created = service.mark_viewed(user, release_id)
    response.status_code = status.HTTP_201_CREATED if created else status.HTTP_200_OK
    return ViewOut(release_id=release_id)
