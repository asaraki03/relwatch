import pytest

from relwatch.config import Settings


@pytest.mark.parametrize(
    ("given", "expected"),
    [
        ("postgres://u:p@host/db", "postgresql+psycopg://u:p@host/db"),
        (
            "postgresql://u:p@ep-x.neon.tech/db?sslmode=require",
            "postgresql+psycopg://u:p@ep-x.neon.tech/db?sslmode=require",
        ),
        (
            "postgresql+psycopg://u:p@localhost:5433/db",
            "postgresql+psycopg://u:p@localhost:5433/db",
        ),
    ],
)
def test_database_url_gets_psycopg_driver(given: str, expected: str) -> None:
    assert Settings(_env_file=None, database_url=given).database_url == expected


def test_short_jwt_secret_is_rejected() -> None:
    with pytest.raises(ValueError):
        Settings(_env_file=None, jwt_secret="too-short")
