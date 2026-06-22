"""
Tests for services.evidence_service

Note: These tests use an in-memory DB and mock the file storage
to avoid touching the real filesystem.
"""

import sys
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from database.models import EvidenceRecord
from services.evidence_service import (
    get_all_evidence,
    get_evidence_by_id,
    get_evidence_metadata,
    search_evidence,
    update_evidence,
)


class TestGetAllEvidence:
    """Test evidence listing and filtering."""

    def test_returns_all(self, session, sample_evidence):
        records = get_all_evidence(session)
        assert len(records) >= 1

    def test_filter_by_status(self, session, sample_evidence):
        records = get_all_evidence(session, status="active")
        assert all(r.status == "active" for r in records)

        records = get_all_evidence(session, status="archived")
        assert all(r.status == "archived" for r in records)


class TestGetEvidenceById:
    """Test single-record retrieval."""

    def test_found(self, session, sample_evidence):
        record = get_evidence_by_id(sample_evidence.id, session)
        assert record is not None
        assert record.file_name == "test_document.txt"

    def test_not_found(self, session):
        record = get_evidence_by_id("nonexistent-id", session)
        assert record is None


class TestUpdateEvidence:
    """Test evidence updates."""

    def test_update_case_number(self, session, sample_evidence):
        updated = update_evidence(
            sample_evidence.id, {"case_number": "CASE-NEW"}, session
        )
        assert updated is not None
        assert updated.case_number == "CASE-NEW"

    def test_update_status(self, session, sample_evidence):
        updated = update_evidence(
            sample_evidence.id, {"status": "archived"}, session
        )
        assert updated.status == "archived"

    def test_ignores_disallowed_fields(self, session, sample_evidence):
        original_hash = sample_evidence.sha256_hash
        update_evidence(
            sample_evidence.id, {"sha256_hash": "tampered"}, session
        )
        refreshed = get_evidence_by_id(sample_evidence.id, session)
        assert refreshed.sha256_hash == original_hash  # unchanged

    def test_update_nonexistent_returns_none(self, session):
        result = update_evidence("bogus-id", {"status": "archived"}, session)
        assert result is None


class TestSearchEvidence:
    """Test search functionality."""

    def test_search_by_filename(self, session, sample_evidence):
        results = search_evidence("test_document", session)
        assert len(results) >= 1
        assert results[0].file_name == "test_document.txt"

    def test_search_by_case_number(self, session, sample_evidence):
        results = search_evidence("CASE-2024", session)
        assert len(results) >= 1

    def test_search_no_match(self, session, sample_evidence):
        results = search_evidence("zzz_nonexistent_zzz", session)
        assert len(results) == 0


class TestGetEvidenceMetadata:
    """Test metadata JSON parsing."""

    def test_parse_metadata(self, sample_evidence):
        meta = get_evidence_metadata(sample_evidence)
        assert isinstance(meta, dict)
        assert meta["file_name"] == "test_document.txt"

    def test_empty_metadata(self, session):
        record = EvidenceRecord(
            id="no-meta",
            file_name="empty.bin",
            file_size=0,
            file_type="application/octet-stream",
            sha256_hash="a" * 64,
            sha1_hash="b" * 40,
            md5_hash="c" * 32,
            metadata_json=None,
        )
        session.add(record)
        session.flush()
        meta = get_evidence_metadata(record)
        assert meta == {}
