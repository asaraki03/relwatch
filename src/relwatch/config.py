from functools import lru_cache

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://relwatch:relwatch@localhost:5433/relwatch"
    github_token: SecretStr | None = None
    jwt_secret: SecretStr = Field(
        default=SecretStr("dev-only-secret-change-me-in-production"), min_length=32
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()
