"""
EvidenceVault BSA — Database Connection Management.

Provides a centralised SQLAlchemy engine and session factory.
Uses a context-manager pattern to ensure sessions are properly
closed after each unit of work, which is critical in Streamlit
where scripts re-run on every interaction.
"""

from contextlib import contextmanager
from typing import Generator

from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker

from config.settings import DATABASE_URL

# ──────────────────────────────────────────────
# Engine (singleton per process)
# ──────────────────────────────────────────────
engine = create_engine(
    DATABASE_URL,
    echo=False,
    connect_args={"check_same_thread": False},  # required for SQLite + threads
    pool_pre_ping=True,
)


# Enable WAL mode and foreign keys for SQLite
@event.listens_for(engine, "connect")
def _set_sqlite_pragma(dbapi_connection, connection_record):
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA journal_mode=WAL;")
    cursor.execute("PRAGMA foreign_keys=ON;")
    cursor.close()


# ──────────────────────────────────────────────
# Session factory
# ──────────────────────────────────────────────
SessionFactory = sessionmaker(bind=engine, expire_on_commit=False)


@contextmanager
def get_session() -> Generator[Session, None, None]:
    """
    Yield a SQLAlchemy session that auto-commits on success
    and rolls back on exception.  Always closes at the end.

    Usage::

        with get_session() as session:
            session.add(record)
    """
    session = SessionFactory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def init_db() -> None:
    """Create all tables that don't yet exist."""
    # Explicit imports ensure every model is registered with Base.metadata.
    from database.models import (  # noqa: F401
        Base,
        Case,
        CertificateRecord,
        ChainOfCustodyEvent,
        CopilotDraft,
        EvidenceRecord,
    )

    Base.metadata.create_all(bind=engine)
