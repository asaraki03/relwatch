"""Створення підключення до бази даних і фабрики сесій."""

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker


def make_engine(database_url: str, *, echo: bool = False) -> Engine:
    return create_engine(database_url, echo=echo, pool_pre_ping=True)


def make_session_factory(engine: Engine) -> sessionmaker[Session]:
    # expire_on_commit=False: доменні сутності будуються з рядків після commit.
    return sessionmaker(engine, expire_on_commit=False)
