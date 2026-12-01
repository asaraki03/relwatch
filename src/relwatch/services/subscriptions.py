from typing import Protocol

from relwatch.domain.errors import NotFoundError, NotSubscribedError
from relwatch.domain.models import Release, ReleaseView, Repo, Subscription, User
from relwatch.services.auth import Committer


class RepoLookup(Protocol):
    def get(self, repo_id: int) -> Repo | None: ...


class ReleaseLookup(Protocol):
    def get(self, release_id: int) -> Release | None: ...


class SubscriptionStore(Protocol):
    def add(self, sub: Subscription) -> bool: ...

    def remove(self, user_id: int, repo_id: int) -> bool: ...

    def exists(self, user_id: int, repo_id: int, *, lock: bool = False) -> bool: ...


class ViewStore(Protocol):
    def add(self, view: ReleaseView) -> bool: ...


class SubscriptionService:
    def __init__(
        self,
        *,
        repos: RepoLookup,
        releases: ReleaseLookup,
        subscriptions: SubscriptionStore,
        views: ViewStore,
        tx: Committer,
    ) -> None:
        self._repos = repos
        self._releases = releases
        self._subs = subscriptions
        self._views = views
        self._tx = tx

    def subscribe(self, user: User, repo_id: int) -> bool:
        if self._repos.get(repo_id) is None:
            raise NotFoundError(f"repository {repo_id} not found")
        created = self._subs.add(Subscription(user_id=_id(user), repo_id=repo_id))
        self._tx.commit()
        return created

    def unsubscribe(self, user: User, repo_id: int) -> bool:
        removed = self._subs.remove(_id(user), repo_id)
        self._tx.commit()
        return removed

    def mark_viewed(self, user: User, release_id: int) -> bool:
        """Ключова операція: позначити реліз переглянутим.

        Усе відбувається в одній транзакції. Рядок підписки блокується (SELECT ... FOR SHARE),
        тому паралельна відписка дочекається кінця цієї транзакції і не залишить
        позначку для репозиторію, на який користувач уже не підписаний.
        """
        release = self._releases.get(release_id)
        if release is None:
            raise NotFoundError(f"release {release_id} not found")
        if not self._subs.exists(_id(user), release.repo_id, lock=True):
            raise NotSubscribedError(f"subscribe to repository {release.repo_id} first")
        created = self._views.add(ReleaseView(user_id=_id(user), release_id=release_id))
        self._tx.commit()
        return created


def _id(user: User) -> int:
    if user.id is None:
        raise NotFoundError("user is not saved")
    return user.id
