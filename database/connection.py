"""
EvidenceVault BSA — Database Connection Management.

Provides a centralised SQLAlchemy engine and session factory.
Uses a context-manager pattern to ensure sessions are properly
closed after each unit of work, which is critical in Streamlit
where scripts re-run on every interaction.
"""

from contextlib import contextmanager
from typing import Generator

from sqlalchemy import create_engine, event, inspect, text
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


def _add_missing_columns() -> None:
    """
    Add columns that exist on the models but not yet in the database.

    ``create_all`` only creates missing tables, so a database written by
    an earlier version keeps its old column set. These drafts carry the
    audit trail for who reviewed, approved and finalized a narrative, so
    an existing install must pick the new columns up rather than fail on
    first read.
    """
    from database.models import Base

    inspector = inspect(engine)
    existing_tables = set(inspector.get_table_names())

    with engine.begin() as connection:
        for table in Base.metadata.sorted_tables:
            if table.name not in existing_tables:
                continue  # create_all just made it, with every column
            present = {col["name"] for col in inspector.get_columns(table.name)}
            for column in table.columns:
                if column.name in present:
                    continue
                if not column.nullable and column.server_default is None:
                    # SQLite cannot add a NOT NULL column without a
                    # default. Leave it to a real migration rather than
                    # crash the app on startup.
                    continue
                col_type = column.type.compile(dialect=engine.dialect)
                connection.execute(
                    text(
                        f'ALTER TABLE "{table.name}" '
                        f'ADD COLUMN "{column.name}" {col_type}'
                    )
                )


def init_db() -> None:
    """Create all tables that don't yet exist, and backfill new columns."""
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
    _add_missing_columns()
