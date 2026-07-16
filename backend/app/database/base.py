"""Database engine, session factory, and declarative base.

SQLite for local dev, PostgreSQL in production (set CC_DATABASE_URL). In production the five
data classes from ARCHITECTURE.md §12 (PII / sensitive conversation / safety logs / analytics
/ training) live in separate schemas with separate encryption keys; here they are separate
tables on one engine for a runnable single-node reference.
"""

from __future__ import annotations

from collections.abc import Iterator

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import get_settings

settings = get_settings()

_connect_args = {"check_same_thread": False} if settings.is_sqlite else {}
# sqlalchemy_url normalises managed-Postgres DSNs to the psycopg-v3 driver; pre_ping keeps
# pooled connections healthy across a managed DB's idle timeouts.
engine = create_engine(
    settings.sqlalchemy_url,
    connect_args=_connect_args,
    pool_pre_ping=not settings.is_sqlite,
    future=True,
)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False, future=True)


class Base(DeclarativeBase):
    pass


def get_db() -> Iterator[Session]:
    """FastAPI dependency: yields a session and always closes it."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db() -> None:
    """Create tables. In production Alembic migrations own the schema; this is for dev."""
    from app.database import models  # noqa: F401  (register mappers)

    Base.metadata.create_all(bind=engine)
