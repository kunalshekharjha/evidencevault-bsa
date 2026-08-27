"""
Tests for services.export_service
"""

import csv
import io
import json
import sys
import zipfile

import pytest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from services.export_service import export_evidence_bundle, export_register_csv


class TestExportEvidenceBundle:
    """Test ZIP bundle creation."""

    def test_creates_valid_zip(self, session, sample_evidence):
        zip_bytes = export_evidence_bundle([sample_evidence.id], session, require_finalized=False)
        assert isinstance(zip_bytes, bytes)

        # Verify it's a valid ZIP
        zf = zipfile.ZipFile(io.BytesIO(zip_bytes))
        names = zf.namelist()
        assert len(names) >= 3  # hash_report.pdf, metadata.json, MANIFEST.txt

    def test_contains_hash_report(self, session, sample_evidence):
        zip_bytes = export_evidence_bundle([sample_evidence.id], session, require_finalized=False)
        zf = zipfile.ZipFile(io.BytesIO(zip_bytes))
        names = zf.namelist()
        hash_reports = [n for n in names if "hash_report.pdf" in n]
        assert len(hash_reports) == 1

    def test_contains_metadata_json(self, session, sample_evidence):
        zip_bytes = export_evidence_bundle([sample_evidence.id], session, require_finalized=False)
        zf = zipfile.ZipFile(io.BytesIO(zip_bytes))
        names = zf.namelist()
        meta_files = [n for n in names if "metadata.json" in n]
        assert len(meta_files) == 1

        # Verify it's valid JSON
        meta_content = zf.read(meta_files[0])
        meta_dict = json.loads(meta_content)
        assert meta_dict["evidence_id"] == sample_evidence.id

    def test_contains_manifest(self, session, sample_evidence):
        zip_bytes = export_evidence_bundle([sample_evidence.id], session, require_finalized=False)
        zf = zipfile.ZipFile(io.BytesIO(zip_bytes))
        assert "MANIFEST.txt" in zf.namelist()
        manifest = zf.read("MANIFEST.txt").decode("utf-8")
        assert "EvidenceVault BSA" in manifest

    def test_empty_ids_list(self, session):
        zip_bytes = export_evidence_bundle([], session)
        zf = zipfile.ZipFile(io.BytesIO(zip_bytes))
        # Should still have a manifest
        assert "MANIFEST.txt" in zf.namelist()

    def test_nonexistent_id_is_blocked(self, session):
        """
        A bundle is court-facing, so asking for an unknown record is
        refused rather than silently yielding an empty archive.
        """
        from services.export_service import ExportBlockedError

        with pytest.raises(ExportBlockedError):
            export_evidence_bundle(["nonexistent-id"], session)

    def test_nonexistent_id_skipped_when_gate_bypassed(self, session):
        zip_bytes = export_evidence_bundle(
            ["nonexistent-id"], session, require_finalized=False
        )
        zf = zipfile.ZipFile(io.BytesIO(zip_bytes))
        # Only manifest, no evidence folders
        assert len(zf.namelist()) == 1


class TestExportRegisterCsv:
    """Test CSV register export."""

    def test_creates_valid_csv(self, session, sample_evidence):
        csv_bytes = export_register_csv(session)
        assert isinstance(csv_bytes, bytes)

        reader = csv.reader(io.StringIO(csv_bytes.decode("utf-8")))
        rows = list(reader)
        assert len(rows) >= 2  # header + at least 1 data row

    def test_csv_header(self, session, sample_evidence):
        csv_bytes = export_register_csv(session)
        reader = csv.reader(io.StringIO(csv_bytes.decode("utf-8")))
        header = next(reader)
        assert "Evidence ID" in header
        assert "SHA-256" in header
        assert "File Name" in header

    def test_csv_contains_evidence_data(self, session, sample_evidence):
        csv_bytes = export_register_csv(session)
        content = csv_bytes.decode("utf-8")
        assert sample_evidence.file_name in content
        assert sample_evidence.sha256_hash in content
