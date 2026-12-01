import os
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session

from relwatch.api.app import create_app
from relwatch.config import Settings
from relwatch.domain.models import Role, User
from relwatch.services.passwords import hash_password
from relwatch.storage.db import make_engine
from relwatch.storage.repositories import UserRepository

ROOT = Path(__file__).resolve().parents[2]
TEST_DATABASE_URL = os.environ.get(
    "TEST_DATABASE_URL",
    "postgresql+psycopg://relwatch:relwatch@localhost:5433/relwatch_test",
)
TEST_JWT_SECRET = "integration-test-secret-at-least-32-bytes"


def alembic_config(url: str) -> Config:
    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "src/relwatch/storage/migrations"))
    cfg.attributes["database_url"] = url
    return cfg


@pytest.fixture(scope="session")
def engine() -> Iterator[Engine]:
    eng = make_engine(TEST_DATABASE_URL)
    with eng.begin() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE"))
        conn.execute(text("CREATE SCHEMA public"))
    command.upgrade(alembic_config(TEST_DATABASE_URL), "head")
    yield eng
    eng.dispose()


@pytest.fixture
def session(engine: Engine) -> Iterator[Session]:
    with engine.connect() as conn:
        outer = conn.begin()
        sess = Session(bind=conn, join_transaction_mode="create_savepoint")
        try:
            yield sess
        finally:
            sess.close()
            outer.rollback()


@pytest.fixture
def clean_db(engine: Engine) -> Iterator[Engine]:
    """Для тестів, де код комітить по-справжньому (API, CLI): після тесту чистимо таблиці."""
    yield engine
    with engine.begin() as conn:
        conn.execute(text("TRUNCATE users, repos RESTART IDENTITY CASCADE"))


@pytest.fixture
def api(clean_db: Engine) -> Iterator[TestClient]:
    settings = Settings(
        _env_file=None,
        database_url=TEST_DATABASE_URL,
        jwt_secret=SecretStr(TEST_JWT_SECRET),
    )
    with TestClient(create_app(settings)) as client:
        yield client


@pytest.fixture
def create_user(clean_db: Engine) -> Callable[..., User]:
    """Створює користувача напряму в базі, зокрема адміністратора."""

    def _create(email: str, password: str = "password123", role: Role = Role.USER) -> User:
        with Session(clean_db) as sess:
            user = UserRepository(sess).add(
                User(email=email, password_hash=hash_password(password), role=role)
            )
            sess.commit()
            return user

    return _create


def login(api: TestClient, email: str, password: str = "password123") -> dict[str, str]:
    """Входить і повертає заголовок Authorization для наступних запитів."""
    response = api.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}
