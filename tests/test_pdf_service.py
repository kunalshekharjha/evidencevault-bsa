"""
Tests for services.pdf_service
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from services.pdf_service import generate_certificate_pdf, generate_hash_report_pdf
from services.certificate_service import CertificateData
from datetime import datetime, timezone


class TestGenerateCertificatePdf:
    """Test certificate PDF generation."""

    def _make_cert_data(self):
        return CertificateData(
            evidence_id="test-001",
            file_name="evidence.pdf",
            file_size=12345,
            file_type="application/pdf",
            sha256_hash="a" * 64,
            sha1_hash="b" * 40,
            md5_hash="c" * 32,
            device_type="Computer / Storage Media",
            device_make="Dell",
            device_model="Latitude 5520",
            device_serial="SN123456",
            device_colour="Black",
            device_imei=None,
            device_uin=None,
            device_uid=None,
            device_mac_address="AA:BB:CC:DD:EE:FF",
            device_cloud_identifier=None,
            device_owned_by="Test Owner",
            device_maintained_by=None,
            device_managed_by=None,
            device_operated_by="Test Operator",
            device_location="New Delhi",
            matter_type="Civil",
            client_name="Test Client",
            case_number="CASE-2024-001",
            case_name="State vs. Defendant",
            certificate_number="EVBSA-2024-0001",
            certifier_name="Advocate Test",
            certifier_parentage="Shri Parent",
            certifier_designation="Senior Advocate",
            certifier_address="123 Court Lane, New Delhi",
            device_lawful_control=True,
            device_proper_working=True,
            ordinary_course=True,
            place_of_signing="New Delhi",
            generated_at=datetime.now(timezone.utc),
        )

    def test_generates_valid_pdf_bytes(self):
        cert_data = self._make_cert_data()
        pdf_bytes = generate_certificate_pdf(cert_data)
        assert isinstance(pdf_bytes, bytes)
        assert len(pdf_bytes) > 100
        assert pdf_bytes[:5] == b"%PDF-"

    def test_pdf_has_expected_structure(self):
        """Verify the PDF is parseable and has content pages."""
        import io
        try:
            from pypdf import PdfReader
        except ImportError:  # pragma: no cover
            from PyPDF2 import PdfReader

        cert_data = self._make_cert_data()
        pdf_bytes = generate_certificate_pdf(cert_data)
        reader = PdfReader(io.BytesIO(pdf_bytes))
        assert len(reader.pages) >= 1
        # Extract text from first page and verify key content
        text = reader.pages[0].extract_text()
        assert "CERTIFICATE" in text
        assert "Section 63" in text or "Bharatiya" in text

    def test_pdf_with_expert_section(self):
        cert_data = self._make_cert_data()
        cert_data = CertificateData(
            **{
                **{f.name: getattr(cert_data, f.name) for f in cert_data.__dataclass_fields__.values()},
                "expert_name": "Dr. Expert",
                "expert_parentage": "Shri Expert Sr",
                "expert_address": "Lab, Mumbai",
                "expert_remarks": "Record integrity verified.",
            }
        )
        pdf_bytes = generate_certificate_pdf(cert_data)
        assert isinstance(pdf_bytes, bytes)
        assert pdf_bytes[:5] == b"%PDF-"


class TestGenerateHashReportPdf:
    """Test hash report PDF generation."""

    def test_generates_valid_pdf(self):
        pdf_bytes = generate_hash_report_pdf(
            evidence_id="test-001",
            file_name="document.docx",
            file_size=54321,
            file_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            sha256_hash="a" * 64,
            sha1_hash="b" * 40,
            md5_hash="c" * 32,
        )
        assert isinstance(pdf_bytes, bytes)
        assert pdf_bytes[:5] == b"%PDF-"
        assert len(pdf_bytes) > 100

    def test_includes_hash_values(self):
        """Verify the hash report PDF is parseable and contains hash-related content."""
        import io
        try:
            from pypdf import PdfReader
        except ImportError:  # pragma: no cover
            from PyPDF2 import PdfReader

        sha256 = "ef537f25c895bfa782526529a9b63d97aa631564d5d789c2b765448c8635fb6c"
        pdf_bytes = generate_hash_report_pdf(
            evidence_id="test-002",
            file_name="test.txt",
            file_size=100,
            file_type="text/plain",
            sha256_hash=sha256,
            sha1_hash="b" * 40,
            md5_hash="c" * 32,
        )
        reader = PdfReader(io.BytesIO(pdf_bytes))
        assert len(reader.pages) >= 1
        text = reader.pages[0].extract_text()
        assert "SHA-256" in text
        assert "HASH" in text or "Hash" in text or "hash" in text

    def test_with_metadata(self):
        pdf_bytes = generate_hash_report_pdf(
            evidence_id="test-003",
            file_name="photo.jpg",
            file_size=2048000,
            file_type="image/jpeg",
            sha256_hash="a" * 64,
            sha1_hash="b" * 40,
            md5_hash="c" * 32,
            metadata={"image_width": 1920, "image_height": 1080},
            case_number="CASE-999",
        )
        assert isinstance(pdf_bytes, bytes)
        assert pdf_bytes[:5] == b"%PDF-"


class TestMarkupInUserSuppliedValues:
    """
    ReportLab's Paragraph parses a mini-HTML markup, so an unescaped
    value containing angle brackets is silently swallowed. A certificate
    that drops part of a file name misstates the identity of the
    electronic record — the one thing s. 63(4)(c) requires it to state.
    """

    def _pdf_text(self, cert_data) -> str:
        import io

        try:
            from pypdf import PdfReader
        except ImportError:  # pragma: no cover
            from PyPDF2 import PdfReader

        pdf_bytes = generate_certificate_pdf(cert_data)
        reader = PdfReader(io.BytesIO(pdf_bytes))
        return " ".join(
            "".join(page.extract_text() for page in reader.pages).split()
        )

    def _cert_with(self, **overrides):
        cert_data = TestGenerateCertificatePdf()._make_cert_data()
        for key, value in overrides.items():
            setattr(cert_data, key, value)
        return cert_data

    def test_angle_brackets_in_file_name_survive(self):
        cert = self._cert_with(file_name="WhatsApp_chat<redacted>.txt")
        assert "WhatsApp_chat<redacted>.txt" in self._pdf_text(cert)

    def test_markup_in_file_name_is_not_interpreted(self):
        cert = self._cert_with(file_name="x<b>bold</b>.txt")
        assert "x<b>bold</b>.txt" in self._pdf_text(cert)

    def test_ampersand_in_certifier_name_survives(self):
        cert = self._cert_with(certifier_name="Ram & Shyam Associates")
        assert "Ram & Shyam Associates" in self._pdf_text(cert)

    def test_angle_brackets_in_certifier_name_survive(self):
        cert = self._cert_with(certifier_name="A <Partner> B")
        assert "A <Partner> B" in self._pdf_text(cert)

    def test_markup_in_expert_remarks_survives(self):
        cert = self._cert_with(
            expert_name="Dr. Expert",
            expert_parentage="Shri Parent",
            expert_address="Lab Road",
            expert_remarks="Extracted <adb pull> from /sdcard & verified",
        )
        assert "<adb pull>" in self._pdf_text(cert)

    def test_markup_in_device_field_survives(self):
        cert = self._cert_with(device_model="Model<X> & Co")
        assert "Model<X> & Co" in self._pdf_text(cert)
