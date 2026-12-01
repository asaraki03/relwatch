import base64
import binascii
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from relwatch.domain.errors import NotFoundError, ValidationError
from relwatch.domain.models import Release
from relwatch.domain.queries import ReleaseCursor, ReleaseFilter, check_page_size


class ReleaseStore(Protocol):
    def get(self, release_id: int) -> Release | None: ...

    def list_page(
        self, filters: ReleaseFilter, *, limit: int, after: ReleaseCursor | None = None
    ) -> list[Release]: ...

    def unread_feed(
        self, user_id: int, *, limit: int, after: ReleaseCursor | None = None
    ) -> list[Release]: ...


def encode_cursor(release: Release) -> str:
    """Курсор для клієнта: непрозорий рядок, з якого сервер відновлює позицію."""
    raw = f"{release.published_at.isoformat()}|{release.id}"
    return base64.urlsafe_b64encode(raw.encode()).decode()


def decode_cursor(value: str) -> ReleaseCursor:
    try:
        published, _, release_id = base64.urlsafe_b64decode(value.encode()).decode().partition("|")
        cursor = ReleaseCursor(published_at=datetime.fromisoformat(published), id=int(release_id))
    except (binascii.Error, UnicodeDecodeError, ValueError) as exc:
        raise ValidationError("invalid cursor") from exc
    if cursor.published_at.tzinfo is None:
        raise ValidationError("invalid cursor")
    return cursor


@dataclass(frozen=True, slots=True)
class ReleasePage:
    items: list[Release]
    next_cursor: str | None  # None означає, що далі сторінок немає


class ReleaseFeed:
    def __init__(self, releases: ReleaseStore) -> None:
        self._releases = releases

    def get(self, release_id: int) -> Release:
        release = self._releases.get(release_id)
        if release is None:
            raise NotFoundError(f"release {release_id} not found")
        return release

    def list_page(
        self, filters: ReleaseFilter, *, limit: int, cursor: str | None = None
    ) -> ReleasePage:
        check_page_size(limit)
        after = decode_cursor(cursor) if cursor else None
        items = self._releases.list_page(filters, limit=limit, after=after)
        return _page(items, limit)

    def unread(self, user_id: int, *, limit: int, cursor: str | None = None) -> ReleasePage:
        check_page_size(limit)
        after = decode_cursor(cursor) if cursor else None
        items = self._releases.unread_feed(user_id, limit=limit, after=after)
        return _page(items, limit)


def _page(items: list[Release], limit: int) -> ReleasePage:
    # Повна сторінка означає, що, можливо, є ще; неповна точно остання.
    next_cursor = encode_cursor(items[-1]) if len(items) == limit else None
    return ReleasePage(items=items, next_cursor=next_cursor)
