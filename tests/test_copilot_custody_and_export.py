"""
EvidenceVault BSA — Tests for copilot custody logging and the export gate.

Covers two guarantees the application makes:

  1. Every copilot action — generation, acceptance, rejection —
     is written into the chain of custody.
  2. An evidence bundle is not produced until a human expert has
     finalized the package.
"""

from datetime import datetime

import pytest

from config.settings import (
    COC_EVENT_COPILOT_APPROVED,
    COC_EVENT_COPILOT_FINALIZED,
    COC_EVENT_COPILOT_GENERATED,
    COC_EVENT_COPILOT_REJECTED,
    COC_EVENT_COPILOT_REVIEWED,
)
from database.models import Case, ChainOfCustodyEvent, EvidenceRecord
from services.compliance_copilot import (
    approve_draft,
    check_compliance_gaps,
    generate_part_b_draft,
    get_finalized_draft,
    sanitize_evidence_metadata,
    save_draft,
    transition_draft,
)


@pytest.fixture()
def evidence(session):
    """A minimal evidence record attached to a case."""
    # Proceeding facts included: a certificate cannot be drawn for a
    # matter whose governing statute is undetermined. Post-cutoff, so
    # this is a BSA s.63 matter.
    case = Case(
        id="case-0001",
        case_number="CASE-TEST-0001",
        case_name="Test Matter",
        matter_type="Civil",
        proceeding_type="CIVIL_SUIT",
        institution_date=datetime(2024, 9, 1),
    )
    session.add(case)
    record = EvidenceRecord(
        id="ev-0001",
        case_id="case-0001",
        evidence_number="EV-TEST-0001",
        file_name="chat.txt",
        file_size=42,
        file_type="text/plain",
        sha256_hash="a" * 64,
        sha1_hash="b" * 40,
        md5_hash="c" * 32,
        device_type="Mobile Device",
        device_imei="123456789012345",
        status="active",
    )
    session.add(record)
    session.flush()
    return record


def _custody(session, evidence_id):
    return (
        session.query(ChainOfCustodyEvent)
        .filter_by(evidence_id=evidence_id)
        .order_by(ChainOfCustodyEvent.timestamp)
        .all()
    )


def _make_draft(session, evidence, generated_by="Adv. Test"):
    metadata = sanitize_evidence_metadata(evidence)
    report = check_compliance_gaps(metadata)
    return save_draft(
        evidence_id=evidence.id,
        draft_type="part_b_narrative",
        generated_text=generate_part_b_draft(metadata, report),
        session=session,
        gap_report=report,
        generated_by=generated_by,
    )


class TestCopilotCustodyLogging:
    """Every copilot action must leave a custody record."""

    def test_generation_is_logged(self, session, evidence):
        assert _custody(session, evidence.id) == []
        _make_draft(session, evidence)

        events = _custody(session, evidence.id)
        assert len(events) == 1
        assert events[0].event_type == COC_EVENT_COPILOT_GENERATED
        assert events[0].person_handling == "Adv. Test"

    def test_generation_remarks_record_the_findings(self, session, evidence):
        _make_draft(session, evidence)
        remarks = _custody(session, evidence.id)[0].remarks
        assert "finding(s)" in remarks
        assert "critical" in remarks
        assert "AI-assisted" in remarks

    def test_acceptance_is_logged_with_the_approver(self, session, evidence):
        draft = _make_draft(session, evidence)
        transition_draft(draft.id, "reviewed", session, reviewed_by="Adv. Test")
        approve_draft(draft.id, session, "Dr. Expert")

        events = _custody(session, evidence.id)
        types = [e.event_type for e in events]
        assert COC_EVENT_COPILOT_REVIEWED in types
        assert COC_EVENT_COPILOT_APPROVED in types

        approval = next(
            e for e in events if e.event_type == COC_EVENT_COPILOT_APPROVED
        )
        assert approval.person_handling == "Dr. Expert"
        assert "ACCEPTED" in approval.remarks

    def test_rejection_is_logged(self, session, evidence):
        draft = _make_draft(session, evidence)
        transition_draft(draft.id, "reviewed", session, reviewed_by="Adv. Test")
        transition_draft(draft.id, "draft", session, reviewed_by="Dr. Expert")

        rejection = next(
            e for e in _custody(session, evidence.id)
            if e.event_type == COC_EVENT_COPILOT_REJECTED
        )
        assert "REJECTED" in rejection.remarks
        assert rejection.person_handling == "Dr. Expert"

    def test_full_lifecycle_produces_four_events(self, session, evidence):
        draft = _make_draft(session, evidence)
        transition_draft(draft.id, "reviewed", session, reviewed_by="Adv. Test")
        approve_draft(draft.id, session, "Dr. Expert")
        transition_draft(draft.id, "finalized", session, reviewed_by="Dr. Expert")

        types = [e.event_type for e in _custody(session, evidence.id)]
        assert types == [
            COC_EVENT_COPILOT_GENERATED,
            COC_EVENT_COPILOT_REVIEWED,
            COC_EVENT_COPILOT_APPROVED,
            COC_EVENT_COPILOT_FINALIZED,
        ]

    def test_invalid_transition_writes_no_custody_event(self, session, evidence):
        draft = _make_draft(session, evidence)
        before = len(_custody(session, evidence.id))

        with pytest.raises(ValueError):
            transition_draft(draft.id, "approved", session)

        assert len(_custody(session, evidence.id)) == before


class TestExportGate:
    """A bundle is not built until the package is finalized."""

    def test_blocked_without_certificate_or_narrative(self, session, evidence):
        from services.export_service import check_export_readiness

        reasons = check_export_readiness([evidence.id], session)[evidence.id]
        assert any("certificate" in r for r in reasons)
        assert any("FINALIZED" in r for r in reasons)

    def test_blocked_while_draft_not_finalized(self, session, evidence):
        from services.export_service import check_export_readiness

        draft = _make_draft(session, evidence)
        transition_draft(draft.id, "reviewed", session, reviewed_by="Adv. Test")
        approve_draft(draft.id, session, "Dr. Expert")

        # Approved is not finalized.
        assert get_finalized_draft(evidence.id, session) is None
        reasons = check_export_readiness([evidence.id], session)[evidence.id]
        assert any("FINALIZED" in r for r in reasons)

    def test_finalized_draft_is_found(self, session, evidence):
        draft = _make_draft(session, evidence)
        transition_draft(draft.id, "reviewed", session, reviewed_by="Adv. Test")
        approve_draft(draft.id, session, "Dr. Expert")
        transition_draft(draft.id, "finalized", session, reviewed_by="Dr. Expert")

        assert get_finalized_draft(evidence.id, session) is not None

    def test_export_raises_when_blocked(self, session, evidence):
        from services.export_service import (
            ExportBlockedError,
            export_evidence_bundle,
        )

        with pytest.raises(ExportBlockedError):
            export_evidence_bundle([evidence.id], session)

    def test_override_bypasses_the_gate(self, session, evidence):
        from services.export_service import export_evidence_bundle

        data = export_evidence_bundle(
            [evidence.id], session, require_finalized=False
        )
        assert data[:2] == b"PK"

    def test_overridden_bundle_declares_itself_incomplete(
        self, session, evidence
    ):
        """
        Whoever opens the ZIP later did not see the override checkbox,
        so the bundle has to carry the fact itself.
        """
        import io
        import zipfile

        from services.export_service import export_evidence_bundle

        data = export_evidence_bundle(
            [evidence.id], session, require_finalized=False
        )
        manifest = zipfile.ZipFile(io.BytesIO(data)).read(
            "MANIFEST.txt"
        ).decode("utf-8")

        assert "READINESS GATE OVERRIDDEN" in manifest
        assert evidence.id[:8] in manifest
        assert "certificate" in manifest
        assert "FINALIZED" in manifest

    def test_complete_bundle_carries_no_override_banner(
        self, session, evidence
    ):
        import io
        import zipfile

        from services.certificate_service import (
            build_certificate_data,
            save_certificate,
        )
        from services.export_service import export_evidence_bundle

        cert = build_certificate_data(
            evidence,
            {
                "certifier_name": "Adv. Test",
                "certifier_parentage": "Shri Parent",
                "certifier_address": "Court Lane",
                "place_of_signing": "New Delhi",
                "device_lawful_control": True,
                "device_proper_working": True,
                "ordinary_course": True,
            },
            session,
        )
        save_certificate(cert, session)

        draft = _make_draft(session, evidence)
        transition_draft(draft.id, "reviewed", session, reviewed_by="Adv. Test")
        approve_draft(draft.id, session, "Dr. Expert")
        transition_draft(
            draft.id, "finalized", session, reviewed_by="Dr. Expert"
        )

        data = export_evidence_bundle([evidence.id], session)
        manifest = zipfile.ZipFile(io.BytesIO(data)).read(
            "MANIFEST.txt"
        ).decode("utf-8")

        assert "READINESS GATE OVERRIDDEN" not in manifest


class TestRoleAttribution:
    """
    Reviewer, approver and finalizer are distinct roles. A single shared
    column would leave the record showing only whoever acted last, so it
    could not answer "who reviewed this?" once the draft moved on.
    """

    def test_each_role_is_recorded_separately(self, session, evidence):
        draft = _make_draft(session, evidence)
        transition_draft(draft.id, "reviewed", session, reviewed_by="Adv. Rao")
        approve_draft(draft.id, session, "Dr. Expert")
        transition_draft(
            draft.id, "finalized", session, reviewed_by="Dr. Signatory"
        )

        assert draft.reviewed_by == "Adv. Rao"
        assert draft.approved_by == "Dr. Expert"
        assert draft.finalized_by == "Dr. Signatory"

    def test_approval_does_not_overwrite_the_reviewer(self, session, evidence):
        draft = _make_draft(session, evidence)
        transition_draft(draft.id, "reviewed", session, reviewed_by="Adv. Rao")
        approve_draft(draft.id, session, "Dr. Expert")

        assert draft.reviewed_by == "Adv. Rao"

    def test_rejection_preserves_the_earlier_reviewer(self, session, evidence):
        draft = _make_draft(session, evidence)
        transition_draft(draft.id, "reviewed", session, reviewed_by="Adv. Rao")
        transition_draft(draft.id, "draft", session, reviewed_by="Dr. Expert")

        # The rejection and its author live in the custody log; the
        # draft still records who actually reviewed it.
        assert draft.reviewed_by == "Adv. Rao"
        assert draft.status == "draft"
        rejection = _custody(session, evidence.id)[-1]
        assert rejection.person_handling == "Dr. Expert"

    def test_finalization_is_timestamped_and_attributed(
        self, session, evidence
    ):
        draft = _make_draft(session, evidence)
        transition_draft(draft.id, "reviewed", session, reviewed_by="Adv. Rao")
        approve_draft(draft.id, session, "Dr. Expert")
        transition_draft(
            draft.id, "finalized", session, reviewed_by="Dr. Signatory"
        )

        assert draft.finalized_at is not None
        final_event = _custody(session, evidence.id)[-1]
        assert final_event.event_type == COC_EVENT_COPILOT_FINALIZED
        assert final_event.person_handling == "Dr. Signatory"
        assert "Unnamed reviewer" not in final_event.remarks

    def test_roles_reach_the_exported_narrative(self, session, evidence):
        import io
        import zipfile

        from services.export_service import export_evidence_bundle

        draft = _make_draft(session, evidence)
        transition_draft(draft.id, "reviewed", session, reviewed_by="Adv. Rao")
        approve_draft(draft.id, session, "Dr. Expert")
        transition_draft(
            draft.id, "finalized", session, reviewed_by="Dr. Signatory"
        )

        data = export_evidence_bundle(
            [evidence.id], session, require_finalized=False
        )
        archive = zipfile.ZipFile(io.BytesIO(data))
        narrative_name = next(
            n for n in archive.namelist()
            if n.endswith("part_b_narrative_FINAL.txt")
        )
        narrative = archive.read(narrative_name).decode("utf-8")

        assert "Reviewed by  : Adv. Rao" in narrative
        assert "Approved by  : Dr. Expert" in narrative
        assert "Finalized by : Dr. Signatory" in narrative


class TestDemoCaseDeterminism:
    """The demo case must be identical every run."""

    def test_expected_finding_mix(self, session):
        from services.demo_service import load_demo_case
        from database.models import EvidenceRecord as ER
        from services.demo_service import DEMO_EVIDENCE_ID

        load_demo_case(session)
        record = session.query(ER).filter_by(id=DEMO_EVIDENCE_ID).one()
        report = check_compliance_gaps(sanitize_evidence_metadata(record))

        assert report.critical_count == 1
        assert report.warning_count == 4
        assert report.info_count == 3
        assert report.overall_status == "deficient"

    def test_demo_count_unaffected_by_the_part_b_rule(self, session):
        """
        The rehearsed demo numbers must not move. The demo case has no
        certificate, so the Part B rule cannot fire on it.
        """
        from services.demo_service import DEMO_EVIDENCE_ID, load_demo_case
        from database.models import CertificateRecord
        from database.models import EvidenceRecord as ER

        load_demo_case(session)
        assert session.query(CertificateRecord).filter_by(
            evidence_id=DEMO_EVIDENCE_ID
        ).count() == 0

        record = session.query(ER).filter_by(id=DEMO_EVIDENCE_ID).one()
        report = check_compliance_gaps(sanitize_evidence_metadata(record))
        assert (report.critical_count, report.warning_count,
                report.info_count) == (1, 4, 3)

    def test_hash_is_stable(self, session):
        from services.demo_service import load_demo_case

        first = load_demo_case(session)["sha256"]
        second = load_demo_case(session)["sha256"]
        assert first == second

    def test_reload_leaves_one_copy(self, session):
        from services.demo_service import DEMO_CASE_ID, load_demo_case

        load_demo_case(session)
        load_demo_case(session)
        assert session.query(Case).filter_by(id=DEMO_CASE_ID).count() == 1
