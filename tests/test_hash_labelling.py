"""
EvidenceVault BSA — Tests for P0-3 labelling: IST, provenance, warnings.

Browser-side Web Crypto hashing is deliberately not implemented; the
deviation is recorded as a [[VERIFY]] item and every hash report states
where the value was actually computed.
"""

import io
from datetime import datetime, timedelta, timezone

import pytest

from config.settings import (
    HASH_COMPUTED_NOTE,
    HASH_COMPUTED_WHERE,
    WEAK_ALGORITHMS,
    WEAK_ALGORITHM_WARNING,
)
from services.pdf_service import generate_hash_report_pdf
from services.timefmt import (
    IST,
    IST_OFFSET,
    fmt_date,
    fmt_datetime,
    fmt_datetime_seconds,
    fmt_iso,
    now_ist,
    to_ist,
)


def _pdf_text(pdf_bytes: bytes) -> str:
    try:
        from pypdf import PdfReader
    except ImportError:                                   # pragma: no cover
        from PyPDF2 import PdfReader
    reader = PdfReader(io.BytesIO(pdf_bytes))
    return "\n".join(page.extract_text() or "" for page in reader.pages)


@pytest.fixture()
def report_text():
    return _pdf_text(generate_hash_report_pdf(
        evidence_id="ev-1", file_name="chat.txt", file_size=4096,
        file_type="text/plain",
        sha256_hash="a" * 64, sha1_hash="b" * 40, md5_hash="c" * 32,
        metadata={"mime_type": "text/plain"},
        case_number="CASE-A", case_name="Test Matter",
    ))


class TestIndianStandardTime:

    def test_offset_is_five_thirty(self):
        assert IST.utcoffset(None) == timedelta(hours=5, minutes=30)
        assert IST_OFFSET == "+05:30"

    def test_utc_converts_correctly(self):
        utc = datetime(2026, 9, 11, 6, 0, tzinfo=timezone.utc)
        assert to_ist(utc).hour == 11
        assert to_ist(utc).minute == 30

    def test_naive_is_treated_as_utc_not_guessed(self):
        naive = datetime(2026, 9, 11, 6, 0)
        assert to_ist(naive).hour == 11

    def test_date_rolls_over_correctly(self):
        """20:00 UTC is the next day in IST."""
        utc = datetime(2026, 9, 11, 20, 0, tzinfo=timezone.utc)
        assert fmt_date(utc) == "12/09/2026"

    def test_certificate_format_is_ddmmyyyy_24_hour(self):
        utc = datetime(2026, 9, 11, 6, 0, tzinfo=timezone.utc)
        out = fmt_datetime(utc)
        assert "11/09/2026" in out
        assert "11:30" in out
        assert out.endswith("IST")
        assert "AM" not in out and "PM" not in out

    def test_log_format_is_iso_with_offset(self):
        utc = datetime(2026, 9, 11, 6, 0, tzinfo=timezone.utc)
        out = fmt_iso(utc)
        assert out.startswith("2026-09-11T11:30")
        assert out.endswith("+05:30")

    def test_none_is_handled(self):
        assert fmt_date(None) == "—"
        assert fmt_datetime(None) == "—"
        assert fmt_iso(None) == ""

    def test_now_is_timezone_aware(self):
        assert now_ist().tzinfo is not None

    def test_no_dependency_on_the_iana_database(self):
        """
        A named zone would need tzdata, which Windows does not ship. The
        fixed offset keeps the app working on any host.
        """
        import pathlib
        import re

        src = pathlib.Path("services/timefmt.py").read_text(encoding="utf-8")
        imports = re.findall(r"^\s*(?:from|import)\s+([\w.]+)", src, re.M)
        assert "zoneinfo" not in imports
        assert "pytz" not in imports


class TestHashReportCarriesEveryRequiredField:
    """P0-3: the fields the checklist names, all on one report."""

    def test_file_name(self, report_text):
        assert "chat.txt" in report_text

    def test_size_in_bytes(self, report_text):
        assert "4,096" in report_text or "4096" in report_text

    def test_mime_type(self, report_text):
        assert "text/plain" in report_text

    def test_algorithms_named(self, report_text):
        for algo in ("SHA-256", "SHA-1", "MD5"):
            assert algo in report_text

    def test_hash_values_present(self, report_text):
        assert "a" * 32 in report_text

    def test_date_and_time_in_ist(self, report_text):
        assert "IST" in report_text

    def test_no_utc_anywhere_on_the_report(self, report_text):
        assert "UTC" not in report_text

    def test_where_it_was_computed(self, report_text):
        assert "Server" in report_text
        assert "hashlib" in report_text

    def test_tool_name_and_version(self, report_text):
        assert "EvidenceVault BSA" in report_text
        assert "v1.0.0" in report_text


class TestWeakAlgorithmWarning:

    def test_warning_is_on_the_report(self, report_text):
        assert "cryptographically broken" in report_text

    def test_warning_names_both_weak_algorithms(self):
        for algo in WEAK_ALGORITHMS:
            assert algo in WEAK_ALGORITHM_WARNING

    def test_warning_points_at_sha256(self):
        assert "SHA-256 is the value to rely on" in WEAK_ALGORITHM_WARNING

    def test_sha256_is_not_described_as_broken(self):
        broken_clause = WEAK_ALGORITHM_WARNING.split("broken")[0]
        assert "SHA-256 and" not in broken_clause


class TestServerSideProvenanceIsStated:
    """
    Browser hashing is not implemented. The report must say where the
    value actually came from rather than leave it ambiguous.
    """

    def test_provenance_constant_says_server(self):
        assert "Server" in HASH_COMPUTED_WHERE
        assert "hashlib" in HASH_COMPUTED_WHERE

    def test_note_explains_the_streaming_read(self):
        assert "8 KB" in HASH_COMPUTED_NOTE or "8KB" in HASH_COMPUTED_NOTE

    def test_report_does_not_claim_browser_computation(self, report_text):
        assert "browser" not in report_text.lower() or "not in the browser" in report_text.lower()


class TestRecordedDeviations:
    """Every knowing departure from the spec is a [[VERIFY]] item."""

    def test_browser_hashing_deviation_is_recorded(self):
        from templates.certificate_template import DEVIATION_BROWSER_HASHING

        assert DEVIATION_BROWSER_HASHING.startswith("[[VERIFY")
        assert "Web Crypto" in DEVIATION_BROWSER_HASHING
        assert "hashlib" in DEVIATION_BROWSER_HASHING

    def test_per_filing_register_deviation_is_recorded(self):
        from templates.certificate_template import DEVIATION_PER_FILING_REGISTER

        assert DEVIATION_PER_FILING_REGISTER.startswith("[[VERIFY")
        assert "P0-2" in DEVIATION_PER_FILING_REGISTER

    def test_all_deviations_are_verify_markers(self):
        from templates.certificate_template import ALL_DEVIATIONS

        assert len(ALL_DEVIATIONS) == 2
        for item in ALL_DEVIATIONS:
            assert item.startswith("[[VERIFY") and item.endswith("]]")


class TestCertificatesUseIST:

    def test_certificate_time_is_ist(self):
        from services.certificate_service import CertificateData
        from services.pdf_service import generate_certificate_text_for_regime

        data = CertificateData(
            evidence_id="ev", file_name="f.txt", file_size=10,
            file_type="text/plain", sha256_hash="a" * 64,
            sha1_hash="b" * 40, md5_hash="c" * 32,
            device_type="Mobile Device", device_make=None, device_model=None,
            device_colour=None, device_serial=None, device_imei=None,
            device_uin=None, device_uid=None, device_mac_address=None,
            device_cloud_identifier=None, device_owned_by=None,
            device_maintained_by=None, device_managed_by=None,
            device_operated_by=None, device_location=None,
            case_number="C", case_name="N", matter_type="Civil",
            client_name="X", certificate_number="EVBSA-2026-0001",
            certifier_name="Adv. Demo", certifier_parentage="S/o D",
            certifier_designation=None, certifier_address="Pune",
            device_lawful_control=True, device_proper_working=True,
            ordinary_course=True, place_of_signing="Pune",
            generated_at=datetime(2026, 9, 11, 6, 0, tzinfo=timezone.utc),
        )
        text = generate_certificate_text_for_regime(data)
        assert "11/09/2026" in text
        assert "11:30" in text
        assert "IST" in text
