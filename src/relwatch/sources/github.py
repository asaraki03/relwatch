import asyncio
import logging
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from typing import Any

import httpx

from relwatch.sources.errors import (
    RateLimitError,
    RepoNotFoundError,
    SourceError,
    SourceUnavailableError,
)

logger = logging.getLogger(__name__)

GITHUB_API_URL = "https://api.github.com"
RawRelease = dict[str, Any]


def make_http_client(token: str | None = None, *, timeout: float = 10.0) -> httpx.AsyncClient:
    """Створює HTTP-клієнт із базовою адресою, заголовками GitHub і таймаутом."""
    headers = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "relwatch",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return httpx.AsyncClient(
        base_url=GITHUB_API_URL, headers=headers, timeout=httpx.Timeout(timeout)
    )


class GitHubClient:
    def __init__(
        self,
        http: httpx.AsyncClient,
        *,
        per_page: int = 100,
        max_pages: int = 10,
        max_attempts: int = 4,
        base_delay: float = 1.0,
        max_delay: float = 60.0,
        max_rate_limit_wait: float = 900.0,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._http = http
        self._per_page = per_page
        self._max_pages = max_pages
        self._max_attempts = max_attempts
        self._base_delay = base_delay
        self._max_delay = max_delay
        self._max_rate_limit_wait = max_rate_limit_wait
        self._sleep = sleep
        self._clock = clock
        # Момент (epoch-секунди), до якого запити робити не можна: ліміт вичерпано.
        self._blocked_until = 0.0

    async def iter_releases(self, owner: str, name: str) -> AsyncIterator[RawRelease]:
        """Повертає сирі записи релізів, переходячи сторінками за заголовком Link."""
        url: str | None = f"/repos/{owner}/{name}/releases"
        params: dict[str, int] | None = {"per_page": self._per_page}
        pages = 0
        while url is not None and pages < self._max_pages:
            response = await self._get(url, params)
            payload = response.json()
            if not isinstance(payload, list):
                raise SourceError(f"{owner}/{name}: expected a JSON list of releases")
            for item in payload:
                yield item
            pages += 1
            # Наступна сторінка вже містить усі параметри у своєму URL.
            url = response.links.get("next", {}).get("url")
            params = None

    async def _get(self, url: str, params: dict[str, int] | None) -> httpx.Response:
        for attempt in range(1, self._max_attempts + 1):
            await self._wait_if_blocked()
            last = attempt == self._max_attempts
            try:
                response = await self._http.get(url, params=params)
            except httpx.TransportError as exc:  # таймаут, обрив з'єднання, DNS
                if last:
                    raise SourceUnavailableError(f"GET {url}: {exc!r}") from exc
                delay = self._backoff(attempt)
                reason = type(exc).__name__
            else:
                self._remember_rate_limit(response)
                status = response.status_code
                if response.is_success:
                    return response
                if status == 404:
                    raise RepoNotFoundError(f"GET {url}: not found")
                if self._is_rate_limited(response):
                    delay = self._rate_limit_delay(response, attempt)
                elif status >= 500:
                    delay = self._backoff(attempt)
                else:
                    raise SourceError(f"GET {url}: unexpected status {status}")
                if last:
                    raise SourceUnavailableError(f"GET {url}: status {status} after retries")
                reason = f"status {status}"
            logger.warning(
                "github request failed, retrying",
                extra={"url": url, "attempt": attempt, "delay": delay, "reason": reason},
            )
            await self._sleep(delay)
        raise AssertionError("unreachable")  # pragma: no cover

    def _backoff(self, attempt: int) -> float:
        """Наростаюча пауза: 1, 2, 4, 8 ... секунд, але не більше max_delay."""
        return float(min(self._max_delay, self._base_delay * 2 ** (attempt - 1)))

    @staticmethod
    def _is_rate_limited(response: httpx.Response) -> bool:
        if response.status_code not in (403, 429):
            return False
        return (
            response.status_code == 429
            or "retry-after" in response.headers
            or response.headers.get("x-ratelimit-remaining") == "0"
        )

    def _rate_limit_delay(self, response: httpx.Response, attempt: int) -> float:
        retry_after = response.headers.get("retry-after")
        if retry_after is not None and retry_after.isdigit():
            delay = float(retry_after)
        elif response.headers.get("x-ratelimit-remaining") == "0":
            delay = self._seconds_until_reset(response)
        else:
            # Вторинний ліміт без підказки: чекати щонайменше хвилину (документація GitHub).
            delay = max(60.0, self._backoff(attempt))
        if delay > self._max_rate_limit_wait:
            raise RateLimitError(f"rate limit resets in {delay:.0f}s, giving up")
        return delay

    def _seconds_until_reset(self, response: httpx.Response) -> float:
        reset = response.headers.get("x-ratelimit-reset", "")
        if not reset.isdigit():
            return 60.0
        return max(0.0, float(reset) - self._clock()) + 1.0

    def _remember_rate_limit(self, response: httpx.Response) -> None:
        """Якщо запитів не лишилося, наступний запит чекатиме скидання ліміту."""
        if response.headers.get("x-ratelimit-remaining") == "0":
            self._blocked_until = self._clock() + self._seconds_until_reset(response)

    async def _wait_if_blocked(self) -> None:
        wait = self._blocked_until - self._clock()
        if wait <= 0:
            return
        if wait > self._max_rate_limit_wait:
            raise RateLimitError(f"rate limit resets in {wait:.0f}s, giving up")
        logger.info("rate limit exhausted, waiting", extra={"delay": wait})
        await self._sleep(wait)
