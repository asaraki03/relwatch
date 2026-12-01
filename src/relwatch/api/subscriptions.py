from typing import Annotated

from fastapi import APIRouter, Depends, Response, status
from pydantic import BaseModel

from relwatch.api.deps import CurrentUser, SessionDep
from relwatch.services.subscriptions import SubscriptionService
from relwatch.storage.repositories import (
    ReleaseRepository,
    ReleaseViewRepository,
    RepoRepository,
    SubscriptionRepository,
)

router = APIRouter(prefix="/api/v1/repos", tags=["subscriptions"])


def get_subscriptions(session: SessionDep) -> SubscriptionService:
    return SubscriptionService(
        repos=RepoRepository(session),
        releases=ReleaseRepository(session),
        subscriptions=SubscriptionRepository(session),
        views=ReleaseViewRepository(session),
        tx=session,
    )


SubscriptionsDep = Annotated[SubscriptionService, Depends(get_subscriptions)]


class SubscriptionOut(BaseModel):
    repo_id: int
    subscribed: bool = True


@router.put(
    "/{repo_id}/subscription",
    summary="Підписатися на репозиторій (ідемпотентно)",
    responses={
        200: {"description": "Підписка вже була"},
        201: {"description": "Підписку створено"},
        404: {"description": "Репозиторій не знайдено"},
    },
)
def subscribe(
    repo_id: int, user: CurrentUser, service: SubscriptionsDep, response: Response
) -> SubscriptionOut:
    created = service.subscribe(user, repo_id)
    # PUT ідемпотентний: повтор дає той самий стан, різниться лише код 201/200.
    response.status_code = status.HTTP_201_CREATED if created else status.HTTP_200_OK
    return SubscriptionOut(repo_id=repo_id)


@router.delete(
    "/{repo_id}/subscription",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Відписатися (ідемпотентно: 204 навіть якщо підписки не було)",
)
def unsubscribe(repo_id: int, user: CurrentUser, service: SubscriptionsDep) -> Response:
    service.unsubscribe(user, repo_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
