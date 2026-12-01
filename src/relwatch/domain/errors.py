"""Винятки доменного шару."""

from relwatch.errors import RelwatchError


class DomainError(RelwatchError):
    """Порушено правило предметної області."""


class ValidationError(DomainError):
    """Значення не відповідає інваріанту сутності."""


class NotFoundError(DomainError):
    """Сутність не знайдено (або вона недоступна поточному користувачу)."""


class ConflictError(DomainError):
    """Операція суперечить поточному стану (наприклад, дубль)."""


class NotSubscribedError(DomainError):
    """Користувач не підписаний на репозиторій релізу."""
