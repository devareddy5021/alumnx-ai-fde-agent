"""SQLAlchemy engine & session management supporting SQLite locally and PostgreSQL in production."""

from __future__ import annotations

from typing import Generator

from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, declarative_base, sessionmaker

from app.core.config import get_settings

Base = declarative_base()

_engine = None
_SessionLocal = None


def _normalize_db_url(url: str) -> str:
    cleaned = url.strip().strip('"').strip("'")
    if cleaned.startswith("postgres://"):
        cleaned = cleaned.replace("postgres://", "postgresql://", 1)
    # Use psycopg2 driver explicitly if psycopg (v3) isn't installed on this runtime
    if cleaned.startswith("postgresql://"):
        try:
            import psycopg  # noqa: F401
        except ImportError:
            cleaned = cleaned.replace("postgresql://", "postgresql+psycopg2://", 1)
    return cleaned


def get_engine():
    global _engine
    if _engine is None:
        settings = get_settings()
        url = _normalize_db_url(settings.database_url)
        connect_args = {"check_same_thread": False} if url.startswith("sqlite") else {}
        _engine = create_engine(url, connect_args=connect_args, pool_pre_ping=True, future=True)

        if url.startswith("sqlite"):
            @event.listens_for(_engine, "connect")
            def _enable_fk(dbapi_conn, _conn_record):
                cursor = dbapi_conn.cursor()
                cursor.execute("PRAGMA foreign_keys=ON;")
                cursor.close()
    return _engine


def get_session_factory():
    global _SessionLocal
    if _SessionLocal is None:
        _SessionLocal = sessionmaker(bind=get_engine(), autoflush=False, autocommit=False, future=True)
    return _SessionLocal


def init_db() -> None:
    """Create all tables (idempotent)."""
    from app.db import models  # noqa: F401

    Base.metadata.create_all(bind=get_engine())


def reset_db_engine(new_url: str | None = None) -> None:
    """Helper for testing with an isolated database."""
    global _engine, _SessionLocal
    if _engine is not None:
        _engine.dispose()
    _engine = None
    _SessionLocal = None
    if new_url:
        connect_args = {"check_same_thread": False} if new_url.startswith("sqlite") else {}
        _engine = create_engine(
            _normalize_db_url(new_url), connect_args=connect_args, future=True
        )
        if new_url.startswith("sqlite"):
            @event.listens_for(_engine, "connect")
            def _enable_fk(dbapi_conn, _conn_record):
                cursor = dbapi_conn.cursor()
                cursor.execute("PRAGMA foreign_keys=ON;")
                cursor.close()
        _SessionLocal = sessionmaker(bind=_engine, autoflush=False, autocommit=False, future=True)


def get_db() -> Generator[Session, None, None]:
    session = get_session_factory()()
    try:
        yield session
    finally:
        session.close()
