from collections.abc import AsyncIterator

import httpx
import pytest
import respx

from relwatch.sources.errors import (
    RateLimitError,
    RepoNotFoundError,
    SourceError,
    SourceUnavailableError,
)
from relwatch.sources.github import GITHUB_API_URL, GitHubClient, make_http_client

RELEASES_URL = f"{GITHUB_API_URL}/repos/pallets/flask/releases"


class FakeTime:
    """Підмінює годинник і sleep: тести не чекають по-справжньому."""

    def __init__(self) -> None:
        self.now = 1_000_000.0
        self.sleeps: list[float] = []

    def clock(self) -> float:
        return self.now

    async def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds


@pytest.fixture
def fake_time() -> FakeTime:
    return FakeTime()


@pytest.fixture
async def client(fake_time: FakeTime) -> AsyncIterator[GitHubClient]:
    async with make_http_client("secret-token") as http:
        yield GitHubClient(http, sleep=fake_time.sleep, clock=fake_time.clock)


async def collect(client: GitHubClient) -> list[dict[str, object]]:
    return [item async for item in client.iter_releases("pallets", "flask")]


@respx.mock
async def test_follows_pagination_links(client: GitHubClient) -> None:
    next_url = f"{RELEASES_URL}?per_page=100&page=2"
    # respx перевіряє маршрути в порядку оголошення: спершу конкретніший (page=2).
    second = respx.get(RELEASES_URL, params={"page": "2"}).respond(json=[{"id": 3}])
    first = respx.get(RELEASES_URL).respond(
        json=[{"id": 1}, {"id": 2}], headers={"link": f'<{next_url}>; rel="next"'}
    )

    assert [r["id"] for r in await collect(client)] == [1, 2, 3]
    assert first.called and second.called


@respx.mock
async def test_sends_token_and_api_headers(client: GitHubClient) -> None:
    route = respx.get(RELEASES_URL).respond(json=[])
    await collect(client)
    request = route.calls.last.request
    assert request.headers["authorization"] == "Bearer secret-token"
    assert request.headers["accept"] == "application/vnd.github+json"


@respx.mock
async def test_retries_network_errors_with_growing_delay(
    client: GitHubClient, fake_time: FakeTime
) -> None:
    respx.get(RELEASES_URL).mock(
        side_effect=[
            httpx.ConnectTimeout("t"),
            httpx.ConnectError("c"),
            httpx.Response(200, json=[]),
        ]
    )
    assert await collect(client) == []
    assert fake_time.sleeps == [1.0, 2.0]


@respx.mock
async def test_retries_server_errors_then_gives_up(
    client: GitHubClient, fake_time: FakeTime
) -> None:
    route = respx.get(RELEASES_URL).respond(502)
    with pytest.raises(SourceUnavailableError):
        await collect(client)
    assert route.call_count == 4
    assert fake_time.sleeps == [1.0, 2.0, 4.0]


@respx.mock
async def test_network_error_after_all_attempts(client: GitHubClient) -> None:
    respx.get(RELEASES_URL).mock(side_effect=httpx.ReadTimeout("slow"))
    with pytest.raises(SourceUnavailableError) as info:
        await collect(client)
    assert isinstance(info.value.__cause__, httpx.ReadTimeout)


@respx.mock
async def test_not_found(client: GitHubClient) -> None:
    respx.get(RELEASES_URL).respond(404)
    with pytest.raises(RepoNotFoundError):
        await collect(client)


@respx.mock
async def test_unexpected_status_is_not_retried(client: GitHubClient) -> None:
    route = respx.get(RELEASES_URL).respond(401)
    with pytest.raises(SourceError):
        await collect(client)
    assert route.call_count == 1


@respx.mock
async def test_rejects_non_list_payload(client: GitHubClient) -> None:
    respx.get(RELEASES_URL).respond(json={"message": "oops"})
    with pytest.raises(SourceError):
        await collect(client)


@respx.mock
async def test_honours_retry_after(client: GitHubClient, fake_time: FakeTime) -> None:
    respx.get(RELEASES_URL).mock(
        side_effect=[
            httpx.Response(429, headers={"retry-after": "7"}),
            httpx.Response(200, json=[{"id": 1}]),
        ]
    )
    assert len(await collect(client)) == 1
    assert fake_time.sleeps == [7.0]


@respx.mock
async def test_waits_for_primary_limit_reset(client: GitHubClient, fake_time: FakeTime) -> None:
    reset = int(fake_time.now) + 30
    respx.get(RELEASES_URL).mock(
        side_effect=[
            httpx.Response(
                403, headers={"x-ratelimit-remaining": "0", "x-ratelimit-reset": str(reset)}
            ),
            httpx.Response(200, json=[]),
        ]
    )
    await collect(client)
    # Перед повтором клієнт чекає до скидання ліміту (+1 с запасу).
    assert sum(fake_time.sleeps) >= 31.0


@respx.mock
async def test_secondary_limit_without_hint_waits_a_minute(
    client: GitHubClient, fake_time: FakeTime
) -> None:
    respx.get(RELEASES_URL).mock(side_effect=[httpx.Response(429), httpx.Response(200, json=[])])
    await collect(client)
    assert fake_time.sleeps == [60.0]


@respx.mock
async def test_does_not_send_request_when_limit_is_exhausted(
    client: GitHubClient, fake_time: FakeTime
) -> None:
    """Остання успішна відповідь сказала remaining=0: наступний запит чекає скидання."""
    reset = int(fake_time.now) + 10
    exhausted = {"x-ratelimit-remaining": "0", "x-ratelimit-reset": str(reset)}
    respx.get(RELEASES_URL).respond(json=[], headers=exhausted)
    await collect(client)
    assert fake_time.sleeps == []
    await collect(client)
    assert fake_time.sleeps == [11.0]


@respx.mock
async def test_gives_up_when_reset_is_too_far(client: GitHubClient, fake_time: FakeTime) -> None:
    reset = int(fake_time.now) + 3600
    respx.get(RELEASES_URL).respond(
        403, headers={"x-ratelimit-remaining": "0", "x-ratelimit-reset": str(reset)}
    )
    with pytest.raises(RateLimitError):
        await collect(client)
    with pytest.raises(RateLimitError):
        await collect(client)
    assert fake_time.sleeps == []


async def test_respects_max_pages(fake_time: FakeTime) -> None:
    with respx.mock:
        respx.get(RELEASES_URL).respond(
            json=[{"id": 1}], headers={"link": f'<{RELEASES_URL}?page=2>; rel="next"'}
        )
        async with make_http_client() as http:
            client = GitHubClient(http, max_pages=3, sleep=fake_time.sleep, clock=fake_time.clock)
            assert len(await collect(client)) == 3
            assert "authorization" not in http.headers
