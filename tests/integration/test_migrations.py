from alembic.autogenerate import compare_metadata
from alembic.runtime.migration import MigrationContext
from sqlalchemy import Engine

from relwatch.storage.tables import Base


def test_migrations_match_orm_models(engine: Engine) -> None:
    """Після `alembic upgrade head` схема бази збігається з ORM-моделями."""
    with engine.connect() as conn:
        diff = compare_metadata(MigrationContext.configure(conn), Base.metadata)
    assert diff == []
