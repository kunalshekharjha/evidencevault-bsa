"""
EvidenceVault BSA — Pytest Fixtures.

Provides shared test infrastructure: in-memory SQLite database,
sample file bytes, and pre-populated evidence records.
"""

import sys
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

# Ensure project root is importable
_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from database.models import Base, EvidenceRecord


@pytest.fixture()
def engine():
    """Create an in-memory SQLite engine with all tables."""
    eng = create_engine("sqlite:///:memory:", echo=False)
    Base.metadata.create_all(eng)
    return eng


@pytest.fixture()
def session(engine):
    """Yield a DB session that rolls back after each test."""
    Session = sessionmaker(bind=engine)
    sess = Session()
    try:
        yield sess
    finally:
        sess.rollback()
        sess.close()


@pytest.fixture()
def sample_text_bytes():
    """Simple UTF-8 text content for testing."""
    return b"The quick brown fox jumps over the lazy dog."


@pytest.fixture()
def sample_pdf_bytes():
    """Minimal valid PDF content for testing."""
    return (
        b"%PDF-1.0\n"
        b"1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n"
        b"2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj\n"
        b"3 0 obj<</Type/Page/MediaBox[0 0 612 792]/Parent 2 0 R>>endobj\n"
        b"xref\n0 4\n"
        b"0000000000 65535 f \n"
        b"0000000009 00000 n \n"
        b"0000000058 00000 n \n"
        b"0000000115 00000 n \n"
        b"trailer<</Size 4/Root 1 0 R>>\n"
        b"startxref\n190\n%%EOF"
    )


@pytest.fixture()
def sample_evidence(session, sample_text_bytes):
    """Insert and return a sample EvidenceRecord."""
    from services.hash_service import calculate_hashes

    hashes = calculate_hashes(sample_text_bytes)
    record = EvidenceRecord(
        id="test-evidence-0001",
        file_name="test_document.txt",
        file_size=len(sample_text_bytes),
        file_type="text/plain",
        sha256_hash=hashes["SHA-256"],
        sha1_hash=hashes["SHA-1"],
        md5_hash=hashes["MD5"],
        metadata_json='{"file_name":"test_document.txt"}',
        case_number="CASE-2024-001",
        case_title="Test vs. Test",
        device_type="Computer / Storage Media",
        status="active",
    )
    session.add(record)
    session.flush()
    return record
