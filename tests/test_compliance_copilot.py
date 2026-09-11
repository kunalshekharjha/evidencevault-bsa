"""
EvidenceVault BSA — Compliance Copilot Unit Tests.

Covers:
  1. Metadata sanitizer — privacy boundary enforcement
  2. Gap checker — all severity levels and edge cases
  3. Generative drafter — output structure and content
  4. Draft lifecycle — state transitions and validation
  5. Knowledge base — query and fallback behaviour
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from unittest.mock import MagicMock

import pytest

from config.settings import (
    DRAFT_STATUS_APPROVED,
    DRAFT_STATUS_DRAFT,
    DRAFT_STATUS_FINALIZED,
    DRAFT_STATUS_REVIEWED,
)
from services.compliance_copilot import (
    ComplianceGapReport,
    GapItem,
    _StatutoryKnowledgeBase,
    _is_empty,
    _has_any_device_identifier,
    check_compliance_gaps,
    generate_part_b_draft,
    query_knowledge_base,
    sanitize_evidence_metadata,
    save_draft,
    transition_draft,
    update_draft_text,
)


# ══════════════════════════════════════════════
# FIXTURES
# ══════════════════════════════════════════════

def _make_mock_evidence(**overrides) -> MagicMock:
    """Create a mock EvidenceRecord with all fields populated."""
    defaults = {
        "id": "test-uuid-1234-5678",
        "evidence_number": "EV-2026-0001",
        "file_name": "bank_statement.pdf",
        "file_size": 45678,
        "file_type": "application/pdf",
        "sha256_hash": "a" * 64,
        "sha1_hash": "b" * 40,
        "md5_hash": "c" * 32,
        "description": "January bank statement",
        "source_of_evidence": "HDFC Bank",
        "date_received": datetime(2026, 5, 21, tzinfo=timezone.utc),
        "received_from": "Branch Manager",
        "device_type": "Computer / Storage Media",
        "device_make": "Dell",
        "device_model": "Latitude 5520",
        "device_colour": "Silver",
        "device_serial": "SN-12345",
        "device_imei": "123456789012345",
        "device_uin": "UIN-001",
        "device_uid": "UID-ABC",
        "device_mac_address": "AA:BB:CC:DD:EE:FF",
        "device_cloud_identifier": None,
        "device_owned_by": "Priya Mehta",
        "device_maintained_by": "IT Department",
        "device_managed_by": "Admin",
        "device_operated_by": "Priya Mehta",
        "device_location": "Mumbai Office",
        "upload_timestamp": datetime(2026, 5, 21, 5, 29, tzinfo=timezone.utc),
        "status": "active",
        "stored_path": "uploads/secret_path/bank_statement.pdf",
        "metadata_json": '{"internal": "data"}',
    }
    defaults.update(overrides)

    ev = MagicMock()
    for key, val in defaults.items():
        setattr(ev, key, val)

    # Mock case relationship
    case = MagicMock()
    case.case_number = "CASE-2026-0001"
    case.case_name = "Fraud Investigation"
    case.matter_type = "Criminal"
    ev.case = case

    return ev


def _make_empty_evidence() -> MagicMock:
    """Evidence with minimal fields — triggers many gaps."""
    return _make_mock_evidence(
        sha256_hash="a" * 64,
        sha1_hash="b" * 40,
        md5_hash="c" * 32,
        device_type=None,
        device_make=None,
        device_model=None,
        device_colour=None,
        device_serial=None,
        device_imei=None,
        device_uin=None,
        device_uid=None,
        device_mac_address=None,
        device_cloud_identifier=None,
        device_owned_by=None,
        device_maintained_by=None,
        device_managed_by=None,
        device_operated_by=None,
        device_location=None,
        source_of_evidence=None,
    )


# ══════════════════════════════════════════════
# 1. METADATA SANITIZER TESTS
# ══════════════════════════════════════════════

class TestSanitizeEvidenceMetadata:
    """Verify the privacy boundary in metadata extraction."""

    def test_blocked_fields_excluded(self):
        """stored_path and metadata_json must NEVER appear."""
        ev = _make_mock_evidence()
        meta = sanitize_evidence_metadata(ev)

        assert "stored_path" not in meta
        assert "metadata_json" not in meta

    def test_safe_fields_present(self):
        """All whitelisted fields should be in the output."""
        ev = _make_mock_evidence()
        meta = sanitize_evidence_metadata(ev)

        assert meta["file_name"] == "bank_statement.pdf"
        assert meta["sha256_hash"] == "a" * 64
        assert meta["device_imei"] == "123456789012345"
        assert meta["device_owned_by"] == "Priya Mehta"

    def test_case_fields_populated(self):
        """Case relationship fields should be extracted."""
        ev = _make_mock_evidence()
        meta = sanitize_evidence_metadata(ev)

        assert meta["case_number"] == "CASE-2026-0001"
        assert meta["case_name"] == "Fraud Investigation"
        assert meta["matter_type"] == "Criminal"

    def test_case_fields_none_when_no_case(self):
        """If evidence has no case, case fields should be None."""
        ev = _make_mock_evidence()
        ev.case = None
        meta = sanitize_evidence_metadata(ev)

        assert meta["case_number"] is None
        assert meta["case_name"] is None

    def test_returns_dict(self):
        """Output must be a plain dictionary."""
        ev = _make_mock_evidence()
        meta = sanitize_evidence_metadata(ev)
        assert isinstance(meta, dict)


# ══════════════════════════════════════════════
# 2. GAP CHECKER TESTS
# ══════════════════════════════════════════════

class TestCheckComplianceGaps:
    """Verify gap detection logic across severity levels."""

    def test_complete_metadata_no_critical_gaps(self):
        """Fully populated metadata should have no critical gaps."""
        ev = _make_mock_evidence()
        meta = sanitize_evidence_metadata(ev)
        report = check_compliance_gaps(meta)

        assert report.critical_count == 0
        assert report.overall_status in ("compliant", "at_risk")

    def test_missing_hash_is_critical(self):
        """Missing SHA-256 hash triggers a CRITICAL finding."""
        ev = _make_mock_evidence(sha256_hash=None)
        meta = sanitize_evidence_metadata(ev)
        report = check_compliance_gaps(meta)

        critical_fields = [i.field for i in report.items if i.severity == "critical"]
        assert "sha256_hash" in critical_fields
        assert report.overall_status == "deficient"

    def test_missing_device_identifier_is_critical(self):
        """No device identifier at all triggers critical."""
        ev = _make_mock_evidence(
            device_imei=None, device_uid=None, device_serial=None,
            device_mac_address=None, device_uin=None,
            device_cloud_identifier=None,
        )
        meta = sanitize_evidence_metadata(ev)
        report = check_compliance_gaps(meta)

        critical_fields = [i.field for i in report.items if i.severity == "critical"]
        assert "device_identifier" in critical_fields

    def test_missing_device_type_is_warning(self):
        """Missing device_type triggers a WARNING."""
        ev = _make_mock_evidence(device_type=None)
        meta = sanitize_evidence_metadata(ev)
        report = check_compliance_gaps(meta)

        warning_fields = [i.field for i in report.items if i.severity == "warning"]
        assert "device_type" in warning_fields

    def test_missing_source_is_info(self):
        """Missing source_of_evidence is an INFO-level finding."""
        ev = _make_mock_evidence(source_of_evidence=None)
        meta = sanitize_evidence_metadata(ev)
        report = check_compliance_gaps(meta)

        info_fields = [i.field for i in report.items if i.severity == "info"]
        assert "source_of_evidence" in info_fields

    def test_empty_metadata_triggers_many_gaps(self):
        """Minimal evidence should trigger multiple findings."""
        ev = _make_empty_evidence()
        meta = sanitize_evidence_metadata(ev)
        report = check_compliance_gaps(meta)

        assert len(report.items) > 5
        assert report.warning_count > 0
        assert report.info_count > 0

    def test_report_serializable(self):
        """Gap report must serialize to valid JSON."""
        ev = _make_mock_evidence()
        meta = sanitize_evidence_metadata(ev)
        report = check_compliance_gaps(meta)

        data = report.to_dict()
        json_str = json.dumps(data)
        assert isinstance(json_str, str)
        parsed = json.loads(json_str)
        assert "overall_status" in parsed

    def test_single_identifier_prevents_critical(self):
        """Having just one device ID (e.g. MAC) should prevent the
        'no device identifier' critical finding."""
        ev = _make_mock_evidence(
            device_imei=None, device_uid=None, device_serial=None,
            device_uin=None, device_cloud_identifier=None,
            device_mac_address="AA:BB:CC:DD:EE:FF",
        )
        meta = sanitize_evidence_metadata(ev)
        report = check_compliance_gaps(meta)

        critical_fields = [i.field for i in report.items if i.severity == "critical"]
        assert "device_identifier" not in critical_fields


# ══════════════════════════════════════════════
# 3. GENERATIVE DRAFTER TESTS
# ══════════════════════════════════════════════

class TestGeneratePartBDraft:
    """Verify Part B narrative draft generation."""

    def _generate(self, ev=None, narrative=""):
        ev = ev or _make_mock_evidence()
        meta = sanitize_evidence_metadata(ev)
        report = check_compliance_gaps(meta)
        return generate_part_b_draft(meta, report, narrative)

    def test_draft_contains_header(self):
        """Output must contain the Part B header."""
        text = self._generate()
        assert "PART B" in text
        assert "EXPERT VERIFICATION NARRATIVE" in text

    def test_draft_contains_evidence_info(self):
        """Output must contain evidence identification."""
        text = self._generate()
        assert "bank_statement.pdf" in text
        assert "EV-2026-0001" in text

    def test_draft_contains_hash_values(self):
        """Hash values must appear in the draft."""
        text = self._generate()
        assert "a" * 64 in text  # SHA-256

    def test_draft_contains_device_info(self):
        """Device details must appear."""
        text = self._generate()
        assert "Dell" in text
        assert "123456789012345" in text  # IMEI

    def test_draft_contains_disclaimer(self):
        """Legal disclaimer must be present."""
        text = self._generate()
        assert "does not independently verify" in text

    def test_draft_contains_signature_block(self):
        """Signature block must be present."""
        text = self._generate()
        assert "SIGNATURE:" in text

    def test_draft_marked_as_draft(self):
        """Output must be clearly marked as a draft."""
        text = self._generate()
        assert "DRAFT" in text
        assert "REQUIRES EXPERT REVIEW" in text

    def test_user_narrative_included(self):
        """User narrative should be incorporated."""
        text = self._generate(narrative="Extraction via FTK Imager v4.7")
        assert "FTK Imager" in text

    def test_empty_narrative_placeholder(self):
        """Without user narrative, placeholder should appear."""
        text = self._generate(narrative="")
        assert "Expert to provide examination narrative" in text

    def test_compliance_status_included(self):
        """Compliance status must be shown."""
        text = self._generate()
        assert "COMPLIANCE STATUS" in text


# ══════════════════════════════════════════════
# 4. DRAFT LIFECYCLE TESTS
# ══════════════════════════════════════════════

class TestDraftLifecycle:
    """Verify state machine transitions."""

    def _make_draft(self, status=DRAFT_STATUS_DRAFT):
        draft = MagicMock()
        draft.id = "draft-test-id"
        draft.status = status
        draft.edited_text = None
        draft.reviewed_by = None
        draft.approved_by = None
        draft.finalized_by = None
        draft.approved_at = None
        draft.finalized_at = None
        return draft

    def test_valid_transition_draft_to_reviewed(self):
        """draft → reviewed should succeed."""
        draft = self._make_draft(DRAFT_STATUS_DRAFT)
        session = MagicMock()
        session.get.return_value = draft

        result = transition_draft(
            "draft-test-id", DRAFT_STATUS_REVIEWED, session, "Adv. Rao"
        )
        assert result.status == DRAFT_STATUS_REVIEWED
        assert result.reviewed_by == "Adv. Rao"

    def test_valid_transition_reviewed_to_approved(self):
        """reviewed → approved should succeed and set timestamp."""
        draft = self._make_draft(DRAFT_STATUS_REVIEWED)
        session = MagicMock()
        session.get.return_value = draft

        result = transition_draft(
            "draft-test-id", DRAFT_STATUS_APPROVED, session, "Adv. Mehta"
        )
        assert result.status == DRAFT_STATUS_APPROVED
        assert result.approved_at is not None

    def test_invalid_transition_draft_to_approved(self):
        """draft → approved (skipping reviewed) should fail."""
        draft = self._make_draft(DRAFT_STATUS_DRAFT)
        session = MagicMock()
        session.get.return_value = draft

        with pytest.raises(ValueError, match="Invalid transition"):
            transition_draft(
                "draft-test-id", DRAFT_STATUS_APPROVED, session
            )

    def test_invalid_transition_finalized(self):
        """finalized is terminal — no further transitions."""
        draft = self._make_draft(DRAFT_STATUS_FINALIZED)
        session = MagicMock()
        session.get.return_value = draft

        with pytest.raises(ValueError, match="Invalid transition"):
            transition_draft(
                "draft-test-id", DRAFT_STATUS_DRAFT, session
            )

    def test_draft_not_found(self):
        """Transitioning a non-existent draft should fail."""
        session = MagicMock()
        session.get.return_value = None

        with pytest.raises(ValueError, match="not found"):
            transition_draft("nonexistent", DRAFT_STATUS_REVIEWED, session)

    def test_update_finalized_draft_fails(self):
        """Cannot edit a finalized draft."""
        draft = self._make_draft(DRAFT_STATUS_FINALIZED)
        session = MagicMock()
        session.get.return_value = draft

        with pytest.raises(ValueError, match="Cannot edit a finalized"):
            update_draft_text("draft-test-id", "new text", session)

    def test_update_draft_text_succeeds(self):
        """Editing a non-finalized draft should work."""
        draft = self._make_draft(DRAFT_STATUS_DRAFT)
        session = MagicMock()
        session.get.return_value = draft

        result = update_draft_text("draft-test-id", "edited text", session)
        assert result.edited_text == "edited text"

    def test_reviewed_can_be_sent_back_to_draft(self):
        """reviewed → draft (send-back) should succeed."""
        draft = self._make_draft(DRAFT_STATUS_REVIEWED)
        session = MagicMock()
        session.get.return_value = draft

        result = transition_draft(
            "draft-test-id", DRAFT_STATUS_DRAFT, session
        )
        assert result.status == DRAFT_STATUS_DRAFT


# ══════════════════════════════════════════════
# 5. KNOWLEDGE BASE TESTS
# ══════════════════════════════════════════════

class TestKnowledgeBase:
    """Verify the statutory knowledge base and its citations."""

    def test_direct_key_match(self):
        """Direct key lookup should return relevant passages."""
        results = query_knowledge_base("section_63_certificate")
        assert len(results) > 0
        assert any("s. 63" in r for r in results)

    def test_keyword_search(self):
        """Keyword search should find related entries."""
        results = query_knowledge_base("hash")
        assert len(results) > 0
        assert any("hash" in r.lower() for r in results)

    def test_unknown_topic_fallback(self):
        """Unknown topics should return fallback text."""
        results = query_knowledge_base("completely_unknown_xyz_topic")
        assert len(results) > 0
        assert any("s. 63" in r for r in results)

    def test_device_identification_guidance(self):
        """Device identification query should return guidance."""
        results = query_knowledge_base("device_identification")
        assert len(results) > 0

    def test_no_fabricated_practice_direction(self):
        """
        The invented 'Practice Direction 2026/ED-xx' references must not
        reappear anywhere in the corpus.
        """
        from services.compliance_copilot import all_authorities

        for authority in all_authorities():
            blob = authority.citation + " " + " ".join(authority.passages)
            assert "Practice Direction" not in blob
            assert "2026/ED-" not in blob

    @staticmethod
    def _bsa_attributed(authority) -> bool:
        """
        Is this authority speaking for the BSA?

        Both guards below are scoped to BSA-attributed authorities only.
        'A person occupying a responsible official position' is CORRECT
        wording for the Evidence Act s.65B(4) certificate — the defect is
        presenting it as a BSA requirement, not using it at all. An IEA
        authority describing s.65B in its own right must stay legal.
        """
        return "Bharatiya Sakshya Adhiniyam" in authority.citation

    def test_no_repealed_65b_wording_in_bsa_passages(self):
        """
        s.65B(4) Indian Evidence Act 1872 required a certificate signed by
        a person in a 'responsible official position'. Presenting that as
        what the BSA requires is the error this guards against.
        """
        from services.compliance_copilot import all_authorities

        for authority in all_authorities():
            if not self._bsa_attributed(authority):
                continue
            blob = (authority.citation + " " + " ".join(authority.passages))
            assert "responsible official position" not in blob.lower(), (
                f"Repealed s.65B(4) wording presented as BSA in "
                f"{authority.key}"
            )

    def test_65b_may_only_appear_as_an_explicit_contrast(self):
        """
        A BSA-attributed passage may name the old Evidence Act, but only
        to mark the contrast — never as a statement of what the BSA
        itself requires.

        Scoped to BSA authorities so a future IEA authority, which would
        describe s.65B as live law for pre-cutoff matters rather than as
        repealed, is not blocked by this.
        """
        from services.compliance_copilot import all_authorities

        for authority in all_authorities():
            if not self._bsa_attributed(authority):
                continue
            for passage in authority.passages:
                if "65B" in passage or "1872" in passage:
                    assert "repealed" in passage.lower(), (
                        f"{authority.key} mentions the old Evidence Act "
                        f"without marking it repealed: {passage[:80]}"
                    )

    def test_iea_template_may_use_the_responsible_position_wording(self):
        """
        The narrowing above must actually permit the IEA template. That
        phrase is correct for a s.65B(4) certificate.
        """
        from templates.certificate_template import IEA_RESPONSIBLE_POSITION

        assert "responsible official position" in IEA_RESPONSIBLE_POSITION.lower()

    def test_correct_bsa_signatory_wording(self):
        """s.63(4)(c) names the person in charge, not an 'official position'."""
        from services.compliance_copilot import get_authority

        blob = " ".join(get_authority("section_63_certificate").passages)
        assert "person in charge of the computer or communication device" in blob
        assert "management of the relevant activities" in blob
        assert "whichever is appropriate" in blob

    def test_dual_signature_requirement_encoded(self):
        """
        The BSA requires two signatories — the person in charge AND an
        expert. This is the key departure from s.65B(4).
        """
        from services.compliance_copilot import get_authority

        blob = " ".join(get_authority("section_63_certificate").passages)
        assert "DUAL SIGNATURE" in blob
        assert "expert" in blob.lower()
        assert "Part A" in blob and "Part B" in blob

    def test_part_b_rule_flags_a_part_a_only_certificate(self):
        """A certificate with no expert is CRITICAL, grounded in s.63(4)(c)."""
        class _Cert:
            expert_name = None

        report = check_compliance_gaps({"id": "x"}, certificate=_Cert())
        item = next(
            i for i in report.items if i.field == "part_b_expert_signature"
        )
        assert item.severity == "critical"
        assert "63(4)(c)" in item.description
        assert "65B(4)" in item.description
        assert "DUAL SIGNATURE" in " ".join(item.grounding_passages)

    def test_part_b_rule_silent_when_expert_signed(self):
        class _Cert:
            expert_name = "Dr. E. Expert"

        report = check_compliance_gaps({"id": "x"}, certificate=_Cert())
        assert not any(
            i.field == "part_b_expert_signature" for i in report.items
        )

    def test_part_b_rule_does_not_fire_without_a_certificate(self):
        """
        No certificate means nothing to be defective — primary evidence
        under ss. 57/61 needs no s. 63(4) certificate at all.
        """
        report = check_compliance_gaps({"id": "x"})
        assert not any(
            i.field == "part_b_expert_signature" for i in report.items
        )

    def test_part_b_rule_does_not_block(self):
        """The rule flags. It must never raise or prevent anything."""
        class _Cert:
            expert_name = ""

        report = check_compliance_gaps({"id": "x"}, certificate=_Cert())
        assert report.overall_status == "deficient"
        assert len(report.items) > 0

    def test_pune_bar_authority_present_and_cited(self):
        """The real Supreme Court authority must be in the corpus."""
        from services.compliance_copilot import get_authority

        authority = get_authority("pune_bar_2026_part_b_signatory")
        assert authority.nature == "judgment"
        assert "2026 SCC OnLine SC 1297" in authority.citation
        assert "W.P.(C) No. 599/2026" in authority.citation
        assert "22 May 2026" in authority.citation

    def test_pune_bar_holdings_encoded(self):
        """The three limbs of the holding must be recorded."""
        from services.compliance_copilot import get_authority

        blob = " ".join(get_authority("pune_bar_2026_part_b_signatory").passages)
        assert "upheld the constitutional validity" in blob
        assert "Madras High Court" in blob
        assert "79A" in blob
        assert "39(1)" in blob and "39(2)" in blob

    def test_every_authority_has_a_citation(self):
        """No passage may float free of an authority."""
        from services.compliance_copilot import all_authorities

        for authority in all_authorities():
            assert authority.citation.strip()
            assert authority.short_cite.strip()
            assert len(authority.passages) > 0


class TestFindingsAreGrounded:
    """Every finding must carry the authority it rests on."""

    def test_all_findings_have_grounding(self):
        report = check_compliance_gaps({"id": "x"})
        assert len(report.items) > 0
        for item in report.items:
            assert item.authority_citation, f"{item.field} has no citation"
            assert item.grounding_passages, f"{item.field} has no passages"

    def test_device_identifier_passage_not_truncated(self):
        """The device-identifier finding used to be cut at 120 chars."""
        report = check_compliance_gaps({"id": "x"})
        item = next(i for i in report.items if i.field == "device_identifier")
        assert "..." not in item.description
        for passage in item.grounding_passages:
            assert not passage.endswith("...")

    def test_report_lists_distinct_authorities(self):
        report = check_compliance_gaps({"id": "x"})
        assert len(report.authorities_relied_on) > 0
        assert len(report.authorities_relied_on) == len(
            set(report.authorities_relied_on)
        )

    def test_serialized_report_carries_grounding(self):
        data = check_compliance_gaps({"id": "x"}).to_dict()
        assert data["authorities_relied_on"]
        assert data["label"]
        for item in data["items"]:
            assert item["authority_citation"]
            assert item["grounding_passages"]


# ══════════════════════════════════════════════
# 6. HELPER FUNCTION TESTS
# ══════════════════════════════════════════════

class TestHelpers:
    """Verify utility functions."""

    def test_is_empty_none(self):
        assert _is_empty(None) is True

    def test_is_empty_blank_string(self):
        assert _is_empty("") is True
        assert _is_empty("   ") is True

    def test_is_empty_with_value(self):
        assert _is_empty("hello") is False
        assert _is_empty(42) is False

    def test_has_device_id_with_imei(self):
        assert _has_any_device_identifier({"device_imei": "123"}) is True

    def test_has_device_id_with_mac(self):
        assert _has_any_device_identifier({"device_mac_address": "AA:BB"}) is True

    def test_has_no_device_id(self):
        assert _has_any_device_identifier({}) is False
        assert _has_any_device_identifier({"device_imei": None}) is False
