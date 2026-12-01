from functools import lru_cache

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Хостинги (Neon, Render) видають адресу бази без назви драйвера.
# SQLAlchemy тоді спробувала б psycopg2, якого в проєкті немає, тому підставляємо psycopg 3.
_DRIVERLESS_PREFIXES = ("postgres://", "postgresql://")
_PSYCOPG_PREFIX = "postgresql+psycopg://"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://relwatch:relwatch@localhost:5433/relwatch"
    github_token: SecretStr | None = None
    jwt_secret: SecretStr = Field(
        default=SecretStr("dev-only-secret-change-me-in-production"), min_length=32
    )
    # Журнали: рівень (DEBUG, INFO, WARNING...) і формат (JSON для сервера, текст для читання).
    log_level: str = "INFO"
    log_json: bool = True

    @field_validator("database_url")
    @classmethod
    def _use_psycopg_driver(cls, value: str) -> str:
        for prefix in _DRIVERLESS_PREFIXES:
            if value.startswith(prefix):
                return _PSYCOPG_PREFIX + value.removeprefix(prefix)
        return value


@lru_cache
def get_settings() -> Settings:
    return Settings()
