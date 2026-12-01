from collections.abc import Iterator
from typing import Any

import pytest
import respx
from sqlalchemy import Engine, func, select, text
from sqlalchemy.orm import Session
from typer.testing import CliRunner

from relwatch.cli import app
from relwatch.config import get_settings
from relwatch.services.passwords import verify_password
from relwatch.sources.github import GITHUB_API_URL
from relwatch.storage.repositories import UserRepository
from relwatch.storage.seed import DEMO_PASSWORD
from relwatch.storage.tables import ReleaseRow

from .conftest import TEST_DATABASE_URL

runner = CliRunner()


@pytest.fixture
def cli_db(engine: Engine, monkeypatch: pytest.MonkeyPatch) -> Iterator[Engine]:
    """CLI комітить по-справжньому, тож після тесту очищаємо таблиці."""
    monkeypatch.setenv("DATABASE_URL", TEST_DATABASE_URL)
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    get_settings.cache_clear()
    yield engine
    get_settings.cache_clear()
    with engine.begin() as conn:
        conn.execute(text("TRUNCATE users, repos RESTART IDENTITY CASCADE"))


def release(github_id: int, **overrides: Any) -> dict[str, Any]:
    record = {
        "id": github_id,
        "tag_name": f"v{github_id}",
        "name": "",
        "published_at": "2026-02-19T05:01:30Z",
        "prerelease": False,
        "draft": False,
        "html_url": "",
        "body": "",
    }
    record.update(overrides)
    return record


def count_releases(engine: Engine) -> int:
    with engine.connect() as conn:
        return conn.scalar(select(func.count()).select_from(ReleaseRow)) or 0


def test_seed_command(cli_db: Engine) -> None:
    result = runner.invoke(app, ["seed"])
    assert result.exit_code == 0, result.output
    assert "релізів 300" in result.output
    assert count_releases(cli_db) == 300

    again = runner.invoke(app, ["seed"])
    assert "релізів 0" in again.output


def test_seed_with_own_password(cli_db: Engine) -> None:
    assert runner.invoke(app, ["seed", "--password", "short"]).exit_code == 1
    result = runner.invoke(app, ["seed", "--password", "my-own-secret-pass"])
    assert result.exit_code == 0, result.output
    with Session(cli_db) as sess:
        admin = UserRepository(sess).get_by_email("admin@relwatch.local")
    assert admin is not None
    assert verify_password(admin.password_hash, "my-own-secret-pass")
    assert not verify_password(admin.password_hash, DEMO_PASSWORD)


def test_add_repo_validation_and_duplicates(cli_db: Engine) -> None:
    assert runner.invoke(app, ["add-repo", "not-a-repo"]).exit_code == 2
    assert runner.invoke(app, ["add-repo", "pallets/flask"]).exit_code == 0
    duplicate = runner.invoke(app, ["add-repo", "pallets/flask"])
    assert duplicate.exit_code == 1


@respx.mock
def test_collect_end_to_end(cli_db: Engine) -> None:
    runner.invoke(app, ["add-repo", "pallets/flask"])
    runner.invoke(app, ["add-repo", "ghost/missing"])
    runner.invoke(app, ["seed"])  # демо-репозиторії збір має пропустити
    respx.get(f"{GITHUB_API_URL}/repos/pallets/flask/releases").respond(
        json=[release(1), release(2, tag_name=""), release(3, draft=True), release(4)]
    )
    respx.get(f"{GITHUB_API_URL}/repos/ghost/missing/releases").respond(404)

    result = runner.invoke(app, ["collect"])
    assert result.exit_code == 1, result.output
    assert "pallets/flask: оброблено 4, нових 2, відхилено 2, OK" in result.output
    assert "ghost/missing" in result.output and "RepoNotFoundError" in result.output
    assert "з помилкою 1" in result.output
    assert count_releases(cli_db) == 300 + 2

    again = runner.invoke(app, ["collect", "--repo", "pallets/flask"])
    assert again.exit_code == 0, again.output
    assert "нових 0" in again.output
    assert count_releases(cli_db) == 302


def test_collect_unknown_repo(cli_db: Engine) -> None:
    result = runner.invoke(app, ["collect", "--repo", "nobody/nothing"])
    assert result.exit_code != 0
