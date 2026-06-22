"""
Tests for services.certificate_service
"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from services.certificate_service import (
    build_certificate_data,
    generate_certificate_number,
    save_certificate,
)
from database.models import CertificateRecord


class TestGenerateCertificateNumber:
    """Test certificate number generation."""

    def test_first_certificate_number(self, session):
        num = generate_certificate_number(session)
        assert num.startswith("EVBSA-")
        assert num.endswith("-0001")

    def test_sequential_numbering(self, session, sample_evidence):
        # Create a first certificate manually
        first = generate_certificate_number(session)
        record = CertificateRecord(
            evidence_id=sample_evidence.id,
            certificate_number=first,
            certifier_name="Test",
            certifier_parentage="Test Parent",
            certifier_address="Test Address",
            place_of_signing="Test Place",
        )
        session.add(record)
        session.flush()

        second = generate_certificate_number(session)
        assert second.endswith("-0002")


class TestBuildCertificateData:
    """Test certificate data building and validation."""

    def _valid_form_data(self):
        return {
            "certifier_name": "Advocate Kumar",
            "certifier_parentage": "Shri Ram Kumar",
            "certifier_address": "123 Law Chambers, New Delhi",
            "certifier_designation": "Senior Advocate",
            "place_of_signing": "New Delhi",
            "device_lawful_control": True,
            "device_proper_working": True,
            "ordinary_course": True,
        }

    def test_valid_build(self, session, sample_evidence):
        form_data = self._valid_form_data()
        cert_data = build_certificate_data(sample_evidence, form_data, session)
        assert cert_data.certifier_name == "Advocate Kumar"
        assert cert_data.certificate_number.startswith("EVBSA-")
        assert cert_data.sha256_hash == sample_evidence.sha256_hash

    def test_missing_name_raises(self, session, sample_evidence):
        form_data = self._valid_form_data()
        form_data["certifier_name"] = ""
        with pytest.raises(ValueError, match="Missing required fields"):
            build_certificate_data(sample_evidence, form_data, session)

    def test_missing_parentage_raises(self, session, sample_evidence):
        form_data = self._valid_form_data()
        form_data["certifier_parentage"] = "  "
        with pytest.raises(ValueError, match="Missing required fields"):
            build_certificate_data(sample_evidence, form_data, session)

    def test_lawful_control_not_affirmed(self, session, sample_evidence):
        form_data = self._valid_form_data()
        form_data["device_lawful_control"] = False
        with pytest.raises(ValueError, match="lawful control"):
            build_certificate_data(sample_evidence, form_data, session)

    def test_proper_working_not_affirmed(self, session, sample_evidence):
        form_data = self._valid_form_data()
        form_data["device_proper_working"] = False
        with pytest.raises(ValueError, match="proper working"):
            build_certificate_data(sample_evidence, form_data, session)

    def test_ordinary_course_not_affirmed(self, session, sample_evidence):
        form_data = self._valid_form_data()
        form_data["ordinary_course"] = False
        with pytest.raises(ValueError, match="ordinary course"):
            build_certificate_data(sample_evidence, form_data, session)

    def test_expert_fields_optional(self, session, sample_evidence):
        form_data = self._valid_form_data()
        cert_data = build_certificate_data(sample_evidence, form_data, session)
        assert cert_data.expert_name is None

    def test_expert_fields_populated(self, session, sample_evidence):
        form_data = self._valid_form_data()
        form_data["expert_name"] = "Dr. Expert"
        form_data["expert_parentage"] = "Shri Expert Sr"
        form_data["expert_address"] = "Lab, Mumbai"
        form_data["expert_remarks"] = "Record verified."
        cert_data = build_certificate_data(sample_evidence, form_data, session)
        assert cert_data.expert_name == "Dr. Expert"
        assert cert_data.expert_remarks == "Record verified."


class TestSaveCertificate:
    """Test certificate persistence."""

    def test_save_and_retrieve(self, session, sample_evidence):
        form_data = {
            "certifier_name": "Test User",
            "certifier_parentage": "Test Parent",
            "certifier_address": "Test Address",
            "place_of_signing": "Test City",
            "device_lawful_control": True,
            "device_proper_working": True,
            "ordinary_course": True,
        }
        cert_data = build_certificate_data(sample_evidence, form_data, session)
        record = save_certificate(cert_data, session)

        assert record.id is not None
        assert record.certificate_number == cert_data.certificate_number

        # Verify it's in the database
        found = (
            session.query(CertificateRecord)
            .filter_by(certificate_number=cert_data.certificate_number)
            .first()
        )
        assert found is not None
        assert found.certifier_name == "Test User"
