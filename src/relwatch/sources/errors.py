from relwatch.errors import RelwatchError


class SourceError(RelwatchError):
    """Зовнішнє джерело повернуло неочікувану відповідь."""


class SourceUnavailableError(SourceError):
    """Джерело недоступне після всіх повторів (мережа, таймаут, 5xx)."""


class RepoNotFoundError(SourceError):
    """Репозиторій не існує або прихований."""


class RateLimitError(SourceError):
    """Ліміт запитів вичерпано, а чекати довелося б надто довго."""
