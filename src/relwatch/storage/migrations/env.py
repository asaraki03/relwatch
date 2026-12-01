"""Оточення Alembic: підключення до бази з налаштувань застосунку."""

from logging.config import fileConfig

from alembic import context
from sqlalchemy import engine_from_config, pool

from relwatch.config import get_settings
from relwatch.storage.tables import Base

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# Тести передають власний URL через config.attributes; інакше — з DATABASE_URL.
url = config.attributes.get("database_url") or get_settings().database_url
config.set_main_option("sqlalchemy.url", url)
target_metadata = Base.metadata


def run_migrations_offline() -> None:
    context.configure(url=url, target_metadata=target_metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    with connectable.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
