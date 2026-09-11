"""
EvidenceVault BSA — Tests for P0-4: two genuinely different certificates.

The IEA s.65B(4) certificate and the BSA s.63(4)(c) certificate are not
one template with a switch. One signatory versus two, no Part B versus a
mandatory Part B, and — until the statutory wording is confirmed —
[[VERIFY]] markers rendered on the face of the IEA document.
"""

import io
from datetime import datetime, timezone

import pytest

from database.models import Case, EvidenceRecord
from services.certificate_service import (
    CertificateData,
    build_certificate_data,
    save_certificate,
)
from services.pdf_service import (
    generate_certificate_pdf_for_regime,
    generate_certificate_text_for_regime,
    generate_iea_certificate_pdf,
    generate_iea_certificate_text,
    iea_markers_present,
)
from services.regime_service import ProceedingType
from templates.certificate_template import (
    IEA_RESPONSIBLE_POSITION,
    IEA_UNVERIFIED_BANNER,
    IEA_VERIFY_MARKERS,
)

_BASE = dict(
    evidence_id="ev-1", file_name="chat.txt", file_size=4096,
    file_type="text/plain",
    sha256_hash="a" * 64, sha1_hash="b" * 40, md5_hash="c" * 32,
    device_type="Mobile Device", device_make="Generic", device_model=None,
    device_colour=None, device_serial=None, device_imei="123456789012345",
    device_uin=None, device_uid=None, device_mac_address=None,
    device_cloud_identifier=None, device_owned_by="A. Complainant",
    device_maintained_by=None, device_managed_by=None,
    device_operated_by="A. Complainant", device_location="Pune",
    case_number="CASE-A", case_name="Test Matter", matter_type="Civil",
    client_name="X",
    certificate_number="EVBSA-2026-0001", certifier_name="Adv. Demo",
    certifier_parentage="S/o Demo Sr.", certifier_designation="Advocate",
    certifier_address="Chambers, Pune",
    device_lawful_control=True, device_proper_working=True,
    ordinary_course=True, place_of_signing="Pune",
    generated_at=datetime(2026, 9, 11, 14, 30, tzinfo=timezone.utc),
)


def _pdf_text(pdf_bytes: bytes) -> str:
    try:
        from pypdf import PdfReader
    except ImportError:                                   # pragma: no cover
        from PyPDF2 import PdfReader
    reader = PdfReader(io.BytesIO(pdf_bytes))
    return "\n".join(page.extract_text() or "" for page in reader.pages)


@pytest.fixture()
def iea_cert():
    return CertificateData(regime="IEA_65B", **_BASE)


@pytest.fixture()
def bsa_cert():
    return CertificateData(regime="BSA_63", **_BASE)


class TestVerifyMarkersAreOnTheDocument:
    """
    A placeholder that only exists in a developer report is one an
    advocate can file without noticing.
    """

    def test_markers_render_in_the_pdf_itself(self, iea_cert):
        text = _pdf_text(generate_iea_certificate_pdf(iea_cert))
        assert "[[VERIFY" in text
        assert text.count("[[VERIFY") >= len(IEA_VERIFY_MARKERS)

    def test_banner_is_on_the_document(self, iea_cert):
        text = _pdf_text(generate_iea_certificate_pdf(iea_cert))
        assert "CONTAINS UNCONFIRMED" in text
        assert "Do not file this document" in text

    def test_every_defined_marker_appears(self, iea_cert):
        text = generate_iea_certificate_text(iea_cert)
        for marker in IEA_VERIFY_MARKERS:
            assert marker in text, f"marker missing from document: {marker[:50]}"

    def test_markers_listed_at_the_foot_as_well(self, iea_cert):
        text = generate_iea_certificate_text(iea_cert)
        assert "UNCONFIRMED WORDING IN THIS DOCUMENT" in text
        # once in the body, once in the index
        for marker in IEA_VERIFY_MARKERS:
            assert text.count(marker) >= 2

    def test_four_s65b2_conditions_are_each_marked(self, iea_cert):
        text = generate_iea_certificate_text(iea_cert)
        assert text.count("s.65B(2)") >= 4

    def test_bsa_certificate_carries_no_markers(self, bsa_cert):
        assert "[[VERIFY" not in generate_certificate_text_for_regime(bsa_cert)

    def test_marker_list_matches_the_document(self, iea_cert):
        assert set(iea_markers_present(iea_cert)) == set(IEA_VERIFY_MARKERS)


class TestTheTwoTemplatesDiffer:

    def test_different_bytes(self, iea_cert, bsa_cert):
        assert (generate_certificate_pdf_for_regime(iea_cert)
                != generate_certificate_pdf_for_regime(bsa_cert))

    def test_iea_cites_65b_not_63(self, iea_cert):
        text = generate_iea_certificate_text(iea_cert)
        assert "65B(4)" in text
        assert "Indian Evidence Act, 1872" in text

    def test_iea_has_no_part_b(self, iea_cert):
        text = generate_iea_certificate_text(iea_cert)
        assert "PART B" not in text.upper()

    def test_iea_states_it_needs_one_signatory(self, iea_cert):
        text = generate_iea_certificate_text(iea_cert)
        assert "one person occupying a responsible official position" in text
        assert "does not" in text and "expert" in text

    def test_iea_may_use_responsible_official_position(self):
        """Correct wording for s.65B(4); the BSA guard must not block it."""
        assert "responsible official position" in IEA_RESPONSIBLE_POSITION.lower()

    def test_iea_notes_hash_is_optional(self, iea_cert):
        text = generate_iea_certificate_text(iea_cert)
        assert "does not require a hash value" in text

    def test_dispatch_defaults_to_bsa(self):
        data = CertificateData(**_BASE)          # regime not given
        assert "[[VERIFY" not in generate_certificate_text_for_regime(data)


class TestRegimeDrivenSelection:
    """The template follows the matter, not the caller's preference."""

    def _matter(self, session, number, **facts):
        case = Case(case_number=number, case_name="M", matter_type="Civil",
                    **facts)
        session.add(case)
        evidence = EvidenceRecord(
            case=case, file_name="f.txt", file_size=10, file_type="text/plain",
            sha256_hash="a" * 64, sha1_hash="b" * 40, md5_hash="c" * 32,
            device_type="Mobile Device", status="active",
        )
        session.add(evidence)
        session.flush()
        return evidence

    _FORM = {
        "certifier_name": "Adv. Demo",
        "certifier_parentage": "S/o Demo Sr.",
        "certifier_address": "Chambers, Pune",
        "place_of_signing": "Pune",
        "device_lawful_control": True,
        "device_proper_working": True,
        "ordinary_course": True,
    }

    def test_pre_cutoff_matter_produces_an_iea_certificate(self, session):
        evidence = self._matter(
            session, "C-IEA",
            proceeding_type=ProceedingType.CIVIL_SUIT,
            institution_date=datetime(2023, 3, 15),
        )
        data = build_certificate_data(evidence, dict(self._FORM), session)
        assert data.regime == "IEA_65B"
        assert "[[VERIFY" in generate_certificate_text_for_regime(data)

    def test_post_cutoff_matter_produces_a_bsa_certificate(self, session):
        evidence = self._matter(
            session, "C-BSA",
            proceeding_type=ProceedingType.CIVIL_SUIT,
            institution_date=datetime(2025, 2, 10),
        )
        data = build_certificate_data(evidence, dict(self._FORM), session)
        assert data.regime == "BSA_63"
        assert "[[VERIFY" not in generate_certificate_text_for_regime(data)

    def test_unsettled_matter_refuses_to_draw_a_certificate(self, session):
        evidence = self._matter(session, "C-NONE")     # no facts at all
        with pytest.raises(ValueError, match="governing statute"):
            build_certificate_data(evidence, dict(self._FORM), session)

    def test_iea_does_not_demand_the_bsa_affirmations(self, session):
        """
        The three affirmations are BSA Part A declarations. Under the
        Evidence Act the ground is covered by the s.65B(2) conditions,
        whose wording is not yet confirmed — so they are not demanded.
        """
        evidence = self._matter(
            session, "C-IEA2",
            proceeding_type=ProceedingType.CIVIL_SUIT,
            institution_date=datetime(2023, 3, 15),
        )
        form = {k: v for k, v in self._FORM.items()
                if k not in ("device_lawful_control", "device_proper_working",
                             "ordinary_course")}
        data = build_certificate_data(evidence, form, session)
        assert data.regime == "IEA_65B"

    def test_bsa_still_demands_the_affirmations(self, session):
        evidence = self._matter(
            session, "C-BSA2",
            proceeding_type=ProceedingType.CIVIL_SUIT,
            institution_date=datetime(2025, 2, 10),
        )
        form = dict(self._FORM)
        form["device_lawful_control"] = False
        with pytest.raises(ValueError, match="lawful control"):
            build_certificate_data(evidence, form, session)

    def test_override_on_the_matter_drives_the_template(self, session):
        from services.regime_matter_service import override_regime

        evidence = self._matter(
            session, "C-OV",
            proceeding_type=ProceedingType.CIVIL_SUIT,
            institution_date=datetime(2023, 3, 15),      # computes IEA
        )
        override_regime(
            evidence.case, "BSA_63", "instructed otherwise", "Adv. T", session)
        data = build_certificate_data(evidence, dict(self._FORM), session)
        assert data.regime == "BSA_63"


class TestPartBExpertFields:
    """The three fields P0-4 adds, recorded but never validated."""

    def test_fields_persist(self, session):
        case = Case(case_number="C-PB", case_name="M",
                    proceeding_type=ProceedingType.CIVIL_SUIT,
                    institution_date=datetime(2025, 2, 10))
        session.add(case)
        evidence = EvidenceRecord(
            case=case, file_name="f.txt", file_size=10, file_type="text/plain",
            sha256_hash="a" * 64, sha1_hash="b" * 40, md5_hash="c" * 32,
            device_type="Mobile Device", status="active",
        )
        session.add(evidence)
        session.flush()

        form = {
            "certifier_name": "Adv. Demo",
            "certifier_parentage": "S/o Demo Sr.",
            "certifier_address": "Chambers, Pune",
            "place_of_signing": "Pune",
            "device_lawful_control": True,
            "device_proper_working": True,
            "ordinary_course": True,
            "expert_name": "Dr. E. Expert",
            "expert_qualification": "M.Tech (Computer Science)",
            "expert_examination_basis": "Static analysis of the export file.",
            "expert_s79a_notified": "unknown",
        }
        data = build_certificate_data(evidence, form, session)
        assert data.expert_qualification == "M.Tech (Computer Science)"
        assert data.expert_examination_basis.startswith("Static analysis")
        assert data.expert_s79a_notified == "unknown"

        record = save_certificate(data, session)
        session.flush()
        assert record.expert_qualification == "M.Tech (Computer Science)"
        assert record.expert_s79a_notified == "unknown"
        assert record.regime == "BSA_63"

    @pytest.mark.parametrize("value", ["yes", "no", "unknown"])
    def test_s79a_accepts_all_three_answers(self, value):
        data = CertificateData(expert_s79a_notified=value, **_BASE)
        assert data.expert_s79a_notified == value

    def test_s79a_is_not_validated_against_who_qualifies(self):
        """
        s.63(4) does not say who qualifies, and Pune Bar Assn. held s.79A
        notification is not the only route. The tool records; it does not
        gatekeep.
        """
        data = CertificateData(
            expert_name="Dr. E. Expert", expert_s79a_notified="no", **_BASE)
        # 'no' must not prevent a certificate being produced.
        assert generate_certificate_text_for_regime(data)
