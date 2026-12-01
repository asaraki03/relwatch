"""Параметри запитів до переліків: фільтри та курсор посторінкового виведення."""

from dataclasses import dataclass
from datetime import datetime

from relwatch.domain.errors import ValidationError

MAX_PAGE_SIZE = 100


@dataclass(frozen=True, slots=True, kw_only=True)
class ReleaseCursor:
    """Позиція в переліку релізів, відсортованому за (published_at, id) за спаданням."""

    published_at: datetime
    id: int


@dataclass(frozen=True, slots=True, kw_only=True)
class ReleaseFilter:
    repo_id: int | None = None
    prerelease: bool | None = None
    published_from: datetime | None = None
    published_to: datetime | None = None
    tag: str | None = None  # пошук за входженням підрядка, без урахування регістру

    def __post_init__(self) -> None:
        if (
            self.published_from is not None
            and self.published_to is not None
            and self.published_from > self.published_to
        ):
            raise ValidationError("published_from must not be later than published_to")


def check_page_size(limit: int) -> int:
    if not 1 <= limit <= MAX_PAGE_SIZE:
        raise ValidationError(f"limit must be between 1 and {MAX_PAGE_SIZE}")
    return limit
