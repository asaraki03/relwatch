"""Налаштування застосунку, що читаються зі змінних середовища (.env)."""

from functools import lru_cache

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://relwatch:relwatch@localhost:5432/relwatch"
    github_token: SecretStr | None = None
    jwt_secret: SecretStr = SecretStr("change-me")


@lru_cache
def get_settings() -> Settings:
    return Settings()
