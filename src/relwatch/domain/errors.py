"""Винятки доменного шару."""

from relwatch.domain.errors import RelwatchError


class DomainError(RelwatchError):
    """Порушено правило предметної області."""


class ValidationError(DomainError):
    """Значення не відповідає правилам сутності."""


class NotFoundError(DomainError):
    """Сутність не знайдено."""


class ConflictError(DomainError):
    """Сутність уже існує або конфліктує з іншою."""


class NotSubscribedError(DomainError):
    """Користувач не підписаний на репозиторій."""
