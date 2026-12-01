"""Сутності предметної області relwatch.

Сутності незмінні (frozen) і перевіряють свої інваріанти в __post_init__,
тому некоректний об'єкт неможливо створити в жодному шарі застосунку.
Ідентифікатор ``id`` дорівнює None, доки сутність не збережено.
"""

import re
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum

from relwatch.domain.errors import ValidationError

# Правила імен GitHub: логін до 39 символів (латиниця, цифри, дефіс, не на краях),
# назва репозиторію до 100 символів (латиниця, цифри, ".", "_", "-").
_OWNER_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?$")
_REPO_NAME_RE = re.compile(r"^[A-Za-z0-9._-]{1,100}$")
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def utc_now() -> datetime:
    return datetime.now(UTC)


def _require_aware(value: datetime, name: str) -> None:
    if value.tzinfo is None:
        raise ValidationError(f"{name} must be timezone-aware")


class Role(StrEnum):
    USER = "user"
    ADMIN = "admin"


@dataclass(frozen=True, slots=True, kw_only=True)
class User:
    email: str
    password_hash: str
    role: Role = Role.USER
    created_at: datetime = field(default_factory=utc_now)
    id: int | None = None

    def __post_init__(self) -> None:
        if not _EMAIL_RE.match(self.email):
            raise ValidationError(f"invalid email: {self.email!r}")
        if not self.password_hash:
            raise ValidationError("password_hash must not be empty")
        _require_aware(self.created_at, "created_at")

    @property
    def is_admin(self) -> bool:
        return self.role is Role.ADMIN


@dataclass(frozen=True, slots=True, kw_only=True)
class Repo:
    """Репозиторій GitHub, релізи якого відстежуються."""

    owner: str
    name: str
    created_at: datetime = field(default_factory=utc_now)
    id: int | None = None

    def __post_init__(self) -> None:
        if not _OWNER_RE.match(self.owner):
            raise ValidationError(f"invalid repository owner: {self.owner!r}")
        if not _REPO_NAME_RE.match(self.name) or self.name in {".", ".."}:
            raise ValidationError(f"invalid repository name: {self.name!r}")
        _require_aware(self.created_at, "created_at")

    @property
    def full_name(self) -> str:
        return f"{self.owner}/{self.name}"

    @classmethod
    def parse(cls, full_name: str) -> "Repo":
        """Створює репозиторій з рядка виду ``owner/name``."""
        owner, sep, name = full_name.strip().partition("/")
        if not sep:
            raise ValidationError(f"expected 'owner/name', got {full_name!r}")
        return cls(owner=owner, name=name)


@dataclass(frozen=True, slots=True, kw_only=True)
class Release:
    """Реліз репозиторію. Пара (repo_id, github_id) унікальна."""

    repo_id: int
    github_id: int
    tag: str
    published_at: datetime
    name: str = ""
    prerelease: bool = False
    html_url: str = ""
    body: str = ""
    id: int | None = None

    def __post_init__(self) -> None:
        if self.github_id <= 0:
            raise ValidationError("github_id must be positive")
        if not self.tag.strip():
            raise ValidationError("tag must not be empty")
        if len(self.tag) > 255:
            raise ValidationError("tag is longer than 255 characters")
        _require_aware(self.published_at, "published_at")

    @property
    def title(self) -> str:
        """Назва для відображення: name, а якщо його немає — тег."""
        return self.name or self.tag


@dataclass(frozen=True, slots=True, kw_only=True)
class Subscription:
    """Підписка користувача на репозиторій (зв'язок «багато-до-багатьох»)."""

    user_id: int
    repo_id: int
    created_at: datetime = field(default_factory=utc_now)


@dataclass(frozen=True, slots=True, kw_only=True)
class ReleaseView:
    """Позначка «реліз переглянуто» (зв'язок «багато-до-багатьох» user—release)."""

    user_id: int
    release_id: int
    viewed_at: datetime = field(default_factory=utc_now)
