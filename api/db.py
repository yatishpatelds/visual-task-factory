"""Database setup. DATABASE_URL selects the database (PostgreSQL in production,
SQLite for local runs and tests); the schema is managed by Alembic migrations."""

from __future__ import annotations

import os
from collections.abc import Iterator
from datetime import UTC, datetime

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker


class Base(DeclarativeBase):
    pass


def utcnow() -> datetime:
    """Naive UTC: stored the same way by PostgreSQL and SQLite."""
    return datetime.now(UTC).replace(tzinfo=None)


def database_url() -> str:
    return os.environ.get("DATABASE_URL", "sqlite:///./vtf.db")


_engine: Engine | None = None
_sessions: sessionmaker[Session] | None = None


def engine() -> Engine:
    global _engine, _sessions
    if _engine is None:
        url = database_url()
        if url.startswith("sqlite"):
            _engine = create_engine(url, connect_args={"check_same_thread": False, "timeout": 30})

            @event.listens_for(_engine, "connect")
            def _sqlite_pragmas(conn, _record):  # one writer at a time, readers never blocked
                conn.execute("PRAGMA journal_mode=WAL")
                conn.execute("PRAGMA foreign_keys=ON")
        else:
            _engine = create_engine(url, pool_pre_ping=True, pool_size=10, max_overflow=10)
        _sessions = sessionmaker(_engine, expire_on_commit=False)
    return _engine


def session() -> Session:
    engine()
    assert _sessions is not None
    return _sessions()


def get_db() -> Iterator[Session]:
    """FastAPI dependency: one session per request."""
    with session() as s:
        yield s


def reset_engine() -> None:
    """Forget the engine, so the next use reads DATABASE_URL again (tests)."""
    global _engine, _sessions
    if _engine is not None:
        _engine.dispose()
    _engine, _sessions = None, None


def is_postgres() -> bool:
    return engine().dialect.name == "postgresql"
