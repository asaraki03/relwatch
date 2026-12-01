"""Репозиторії — доступ до даних, що приймає й повертає доменні сутності.

Репозиторій не керує транзакцією: commit/rollback виконує сервісний шар,
який передає сесію в конструктор. Вставки виконуються в точці збереження
(SAVEPOINT), тож помилка дубля не ламає зовнішню транзакцію.
"""

from collections.abc import Iterable, Iterator
from contextlib import contextmanager

from sqlalchemy import Select, and_, delete, exists, func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from relwatch.domain.errors import ConflictError, NotFoundError
from relwatch.domain.models import Release, ReleaseView, Repo, Role, Subscription, User
from relwatch.domain.queries import ReleaseCursor, ReleaseFilter, check_page_size
from relwatch.storage.errors import StorageError
from relwatch.storage.tables import (
    ReleaseRow,
    ReleaseViewRow,
    RepoRow,
    SubscriptionRow,
    UserRow,
)

# Коди помилок PostgreSQL (SQLSTATE).
_UNIQUE_VIOLATION = "23505"
_FOREIGN_KEY_VIOLATION = "23503"


@contextmanager
def _translate_errors(session: Session, what: str) -> Iterator[None]:
    """Виконує блок у SAVEPOINT і загортає помилки БД у власні винятки."""
    try:
        with session.begin_nested():
            yield
    except IntegrityError as exc:
        code = getattr(exc.orig, "sqlstate", None)
        if code == _UNIQUE_VIOLATION:
            raise ConflictError(f"{what} already exists") from exc
        if code == _FOREIGN_KEY_VIOLATION:
            raise NotFoundError(f"{what}: referenced entity not found") from exc
        raise StorageError(f"{what}: integrity error") from exc
    except SQLAlchemyError as exc:
        raise StorageError(f"{what}: database error") from exc


# --- перетворення рядків БД на доменні сутності ---------------------------------


def _user(row: UserRow) -> User:
    return User(
        id=row.id,
        email=row.email,
        password_hash=row.password_hash,
        role=Role(row.role),
        created_at=row.created_at,
    )


def _repo(row: RepoRow) -> Repo:
    return Repo(id=row.id, owner=row.owner, name=row.name, created_at=row.created_at)


def _release(row: ReleaseRow) -> Release:
    return Release(
        id=row.id,
        repo_id=row.repo_id,
        github_id=row.github_id,
        tag=row.tag,
        name=row.name,
        published_at=row.published_at,
        prerelease=row.prerelease,
        html_url=row.html_url,
        body=row.body,
    )


# --- репозиторії ---------------------------------------------------------------


class UserRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def add(self, user: User) -> User:
        row = UserRow(
            email=user.email.lower(),
            password_hash=user.password_hash,
            role=user.role.value,
            created_at=user.created_at,
        )
        with _translate_errors(self._session, "user"):
            self._session.add(row)
            self._session.flush()
        return _user(row)

    def get(self, user_id: int) -> User | None:
        row = self._session.get(UserRow, user_id)
        return _user(row) if row else None

    def get_by_email(self, email: str) -> User | None:
        row = self._session.scalar(select(UserRow).where(UserRow.email == email.lower()))
        return _user(row) if row else None


class RepoRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def add(self, repo: Repo) -> Repo:
        row = RepoRow(owner=repo.owner, name=repo.name, created_at=repo.created_at)
        with _translate_errors(self._session, f"repository {repo.full_name}"):
            self._session.add(row)
            self._session.flush()
        return _repo(row)

    def get(self, repo_id: int) -> Repo | None:
        row = self._session.get(RepoRow, repo_id)
        return _repo(row) if row else None

    def get_by_full_name(self, owner: str, name: str) -> Repo | None:
        row = self._session.scalar(
            select(RepoRow).where(
                func.lower(RepoRow.owner) == owner.lower(),
                func.lower(RepoRow.name) == name.lower(),
            )
        )
        return _repo(row) if row else None

    def list_page(self, *, limit: int, offset: int = 0) -> list[Repo]:
        check_page_size(limit)
        rows = self._session.scalars(
            select(RepoRow)
            .order_by(RepoRow.owner, RepoRow.name, RepoRow.id)
            .limit(limit)
            .offset(offset)
        )
        return [_repo(r) for r in rows]

    def count(self) -> int:
        return self._session.scalar(select(func.count()).select_from(RepoRow)) or 0

    def all(self) -> list[Repo]:
        """Усі репозиторії — для збору даних (їх десятки, не тисячі)."""
        return [_repo(r) for r in self._session.scalars(select(RepoRow).order_by(RepoRow.id))]

    def update(self, repo: Repo) -> Repo:
        if repo.id is None:
            raise NotFoundError("repository without id")
        row = self._session.get(RepoRow, repo.id)
        if row is None:
            raise NotFoundError(f"repository {repo.id} not found")
        with _translate_errors(self._session, f"repository {repo.full_name}"):
            row.owner, row.name = repo.owner, repo.name
            self._session.flush()
        return _repo(row)

    def delete(self, repo_id: int) -> bool:
        result = self._session.execute(delete(RepoRow).where(RepoRow.id == repo_id))
        return bool(getattr(result, "rowcount", 0))


class ReleaseRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def add_many(self, releases: Iterable[Release]) -> int:
        """Додає релізи; вже наявні (repo_id, github_id) пропускає.

        Повертає кількість нових записів. Повторний виклик з тими самими
        даними нічого не змінює — збір ідемпотентний.
        """
        values = [
            {
                "repo_id": r.repo_id,
                "github_id": r.github_id,
                "tag": r.tag,
                "name": r.name,
                "published_at": r.published_at,
                "prerelease": r.prerelease,
                "html_url": r.html_url,
                "body": r.body,
            }
            for r in releases
        ]
        if not values:
            return 0
        stmt = (
            insert(ReleaseRow)
            .values(values)
            .on_conflict_do_nothing(constraint="uq_releases_repo_github_id")
            .returning(ReleaseRow.id)
        )
        with _translate_errors(self._session, "releases"):
            inserted = self._session.scalars(stmt).all()
        return len(inserted)

    def get(self, release_id: int) -> Release | None:
        row = self._session.get(ReleaseRow, release_id)
        return _release(row) if row else None

    def list_page(
        self,
        filters: ReleaseFilter,
        *,
        limit: int,
        after: ReleaseCursor | None = None,
    ) -> list[Release]:
        """Сторінка релізів, найновіші першими (курсорна пагінація)."""
        check_page_size(limit)
        stmt = _apply_filters(select(ReleaseRow), filters)
        return self._page(stmt, limit=limit, after=after)

    def unread_feed(
        self, user_id: int, *, limit: int, after: ReleaseCursor | None = None
    ) -> list[Release]:
        """Непереглянуті релізи репозиторіїв, на які підписаний користувач."""
        check_page_size(limit)
        viewed = exists().where(
            ReleaseViewRow.user_id == user_id,
            ReleaseViewRow.release_id == ReleaseRow.id,
        )
        stmt = (
            select(ReleaseRow)
            .join(
                SubscriptionRow,
                and_(
                    SubscriptionRow.repo_id == ReleaseRow.repo_id,
                    SubscriptionRow.user_id == user_id,
                ),
            )
            .where(~viewed)
        )
        return self._page(stmt, limit=limit, after=after)

    def _page(
        self, stmt: Select[ReleaseRow], *, limit: int, after: ReleaseCursor | None
    ) -> list[Release]:
        if after is not None:
            stmt = stmt.where(
                or_(
                    ReleaseRow.published_at < after.published_at,
                    and_(
                        ReleaseRow.published_at == after.published_at,
                        ReleaseRow.id < after.id,
                    ),
                )
            )
        stmt = stmt.order_by(ReleaseRow.published_at.desc(), ReleaseRow.id.desc()).limit(limit)
        return [_release(r) for r in self._session.scalars(stmt)]


def _apply_filters(stmt: Select[ReleaseRow], f: ReleaseFilter) -> Select[ReleaseRow]:
    if f.repo_id is not None:
        stmt = stmt.where(ReleaseRow.repo_id == f.repo_id)
    if f.prerelease is not None:
        stmt = stmt.where(ReleaseRow.prerelease.is_(f.prerelease))
    if f.published_from is not None:
        stmt = stmt.where(ReleaseRow.published_at >= f.published_from)
    if f.published_to is not None:
        stmt = stmt.where(ReleaseRow.published_at <= f.published_to)
    if f.tag:
        escaped = f.tag.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        stmt = stmt.where(ReleaseRow.tag.ilike(f"%{escaped}%", escape="\\"))
    return stmt


class SubscriptionRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def add(self, sub: Subscription) -> bool:
        """Підписує користувача; повертає False, якщо підписка вже була."""
        stmt = (
            insert(SubscriptionRow)
            .values(user_id=sub.user_id, repo_id=sub.repo_id, created_at=sub.created_at)
            .on_conflict_do_nothing()
            .returning(SubscriptionRow.user_id)
        )
        with _translate_errors(self._session, "subscription"):
            created = self._session.scalar(stmt)
        return created is not None

    def remove(self, user_id: int, repo_id: int) -> bool:
        result = self._session.execute(
            delete(SubscriptionRow).where(
                SubscriptionRow.user_id == user_id, SubscriptionRow.repo_id == repo_id
            )
        )
        return bool(getattr(result, "rowcount", 0))

    def exists(self, user_id: int, repo_id: int, *, lock: bool = False) -> bool:
        """Перевіряє підписку; lock=True блокує рядок до кінця транзакції.

        Блокування (SELECT ... FOR SHARE) не дає одночасній відписці видалити
        підписку, поки реліз позначається переглянутим.
        """
        stmt = select(SubscriptionRow.user_id).where(
            SubscriptionRow.user_id == user_id, SubscriptionRow.repo_id == repo_id
        )
        if lock:
            stmt = stmt.with_for_update(read=True)
        return self._session.scalar(stmt) is not None


class ReleaseViewRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def add(self, view: ReleaseView) -> bool:
        """Позначає реліз переглянутим; повертає False, якщо позначка вже була."""
        stmt = (
            insert(ReleaseViewRow)
            .values(user_id=view.user_id, release_id=view.release_id, viewed_at=view.viewed_at)
            .on_conflict_do_nothing()
            .returning(ReleaseViewRow.user_id)
        )
        with _translate_errors(self._session, "release view"):
            created = self._session.scalar(stmt)
        return created is not None
