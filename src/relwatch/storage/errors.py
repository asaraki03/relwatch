"""Винятки шару зберігання."""

from relwatch.errors import RelwatchError


class StorageError(RelwatchError):
    """Помилка бази даних, загорнута у власний виняток (причина в __cause__)."""
