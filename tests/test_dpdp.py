"""
EvidenceVault BSA — DPDP Act 2023 tests.

Three guarantees:

  1. Retention never destroys evidence that is still needed. The clock
     does not run on a live matter, and a hold cannot be lifted by
     nobody.
  2. The ROPA reports what is actually held, not what a policy says
     should be held.
  3. The transfer register accounts for every outbound attempt,
     including the ones that were blocked.
"""

from datetime import datetime, timedelta, timezone

import pytest

from config.settings import (
    MATTER_STATUS_ACTIVE,
    MATTER_STATUS_CLOSED,
    MATTER_STATUS_DISPOSED,
)
from database.models import Case, EvidenceRecord, RetentionTombstone
from services.retention_service import (
    PurgeBlockedError,
    assess_case,
    get_tombstones,
    purge_case,
    retention_due_at,
    set_legal_hold,
    set_matter_status,
)
from services.ropa_service import generate_ropa


@pytest.fixture()
def case(session):
    c = Case(
        id="dpdp-case-1",
        case_number="CASE-DPDP-0001",
        case_name="Retention Test Matter",
        matter_type="Civil",
        client_name="Meena Devi",
        opposing_party="Ravi Kumar",
        advocate_name="Adv. Anita Rao",
        matter_status=MATTER_STATUS_ACTIVE,
        legal_hold=True,
    )
    session.add(c)
    session.flush()
    return c


@pytest.fixture()
def case_with_evidence(session, case):
    record = EvidenceRecord(
        id="dpdp-ev-1",
        case_id=case.id,
        file_name="chat.txt",
        file_size=42,
        file_type="text/plain",
        sha256_hash="a" * 64,
        sha1_hash="b" * 40,
        md5_hash="c" * 32,
        device_type="Mobile Device",
        device_imei="123456789012345",
        device_owned_by="Ravi Kumar",
        received_from="Investigating Officer",
        status="active",
    )
    session.add(record)
    session.flush()
    return case


def _dispose_and_lift(case, session, days_ago: int):
    """Put a case fully past its gates except the clock."""
    set_matter_status(case, MATTER_STATUS_DISPOSED, session)
    case.closed_at = datetime.now(timezone.utc) - timedelta(days=days_ago)
    set_legal_hold(
        case, False, session,
        reason="Appeal period expired", lifted_by="Adv. Rao",
    )
    return case


# ══════════════════════════════════════════════
# RETENTION
# ══════════════════════════════════════════════


class TestRetentionClock:
    """The clock must not run while the matter is live."""

    def test_active_matter_has_no_due_date(self, case, session):
        assert retention_due_at(case) is None
        assert assess_case(case).days_remaining is None

    def test_closing_starts_the_clock(self, case, session):
        set_matter_status(case, MATTER_STATUS_CLOSED, session)
        assert case.closed_at is not None
        assert retention_due_at(case) is not None

    def test_reopening_stops_and_resets_the_clock(self, case, session):
        set_matter_status(case, MATTER_STATUS_CLOSED, session)
        set_matter_status(case, MATTER_STATUS_ACTIVE, session)

        assert case.closed_at is None
        assert retention_due_at(case) is None
        # A matter that goes live again is back under hold.
        assert case.legal_hold is True

    def test_case_period_overrides_the_default(self, case, session):
        set_matter_status(case, MATTER_STATUS_CLOSED, session)
        case.retention_years = 1
        due = retention_due_at(case)
        assert (due - case.closed_at.replace(tzinfo=timezone.utc)).days == 365

    def test_unknown_status_is_rejected(self, case, session):
        with pytest.raises(ValueError, match="Unknown matter status"):
            set_matter_status(case, "archived", session)


class TestLegalHold:
    """The hold is what stands between evidence and destruction."""

    def test_hold_is_on_by_default(self, case):
        assert case.legal_hold is True
        assert assess_case(case).legal_hold is True

    def test_lifting_requires_a_named_person(self, case, session):
        with pytest.raises(ValueError, match="named person"):
            set_legal_hold(case, False, session, reason="done", lifted_by="")

    def test_lifting_requires_a_reason(self, case, session):
        with pytest.raises(ValueError, match="reason"):
            set_legal_hold(case, False, session, reason="", lifted_by="Adv. Rao")

    def test_lift_records_who_and_why(self, case, session):
        set_legal_hold(
            case, False, session,
            reason="Appeal period expired", lifted_by="Adv. Rao",
        )
        assert case.legal_hold is False
        assert "Adv. Rao" in case.legal_hold_reason
        assert "Appeal period expired" in case.legal_hold_reason

    def test_hold_can_be_reapplied_without_ceremony(self, case, session):
        set_legal_hold(
            case, False, session, reason="x", lifted_by="Adv. Rao"
        )
        set_legal_hold(case, True, session)
        assert case.legal_hold is True


class TestPurgeGate:
    """Three gates, and every one that is shut must be reported."""

    def test_live_matter_reports_all_three_blockers(self, case, session):
        blockers = assess_case(case).blockers
        assert len(blockers) == 3
        assert any("matter status" in b for b in blockers)
        assert any("legal hold" in b for b in blockers)
        assert any("clock has not started" in b for b in blockers)

    def test_purge_refuses_a_live_matter(self, case, session):
        with pytest.raises(PurgeBlockedError) as exc:
            purge_case(case.id, session, purged_by="Adv. Rao", reason="cleanup")
        assert len(exc.value.reasons) == 3

    def test_hold_alone_blocks_a_disposed_expired_matter(self, case, session):
        set_matter_status(case, MATTER_STATUS_DISPOSED, session)
        case.closed_at = datetime.now(timezone.utc) - timedelta(days=365 * 20)
        blockers = assess_case(case).blockers
        assert len(blockers) == 1
        assert "legal hold" in blockers[0]

    def test_unexpired_period_blocks_even_with_hold_lifted(self, case, session):
        _dispose_and_lift(case, session, days_ago=1)
        blockers = assess_case(case).blockers
        assert len(blockers) == 1
        assert "retention period runs until" in blockers[0]

    def test_all_three_open_makes_it_purgeable(self, case, session):
        _dispose_and_lift(case, session, days_ago=365 * 20)
        assert assess_case(case).is_purgeable

    def test_purge_requires_a_named_person(self, case, session):
        _dispose_and_lift(case, session, days_ago=365 * 20)
        with pytest.raises(ValueError, match="named person"):
            purge_case(case.id, session, purged_by="  ", reason="expired")


class TestPurgeLeavesATombstone:
    """A purge with no record looks identical to data going missing."""

    def test_purge_destroys_the_case_and_its_evidence(
        self, case_with_evidence, session
    ):
        case = _dispose_and_lift(case_with_evidence, session, 365 * 20)
        purge_case(case.id, session, purged_by="Adv. Rao", reason="expired")

        assert session.get(Case, "dpdp-case-1") is None
        assert session.get(EvidenceRecord, "dpdp-ev-1") is None

    def test_tombstone_records_what_was_destroyed(
        self, case_with_evidence, session
    ):
        case = _dispose_and_lift(case_with_evidence, session, 365 * 20)
        tomb = purge_case(
            case.id, session, purged_by="Adv. Rao", reason="period expired"
        )

        assert tomb.case_number == "CASE-DPDP-0001"
        assert tomb.evidence_count == 1
        assert tomb.purged_by == "Adv. Rao"
        assert "period expired" in tomb.purge_reason
        assert "a" * 64 in tomb.evidence_hashes

    def test_tombstone_holds_no_personal_data(
        self, case_with_evidence, session
    ):
        case = _dispose_and_lift(case_with_evidence, session, 365 * 20)
        tomb = purge_case(case.id, session, purged_by="Adv. Rao", reason="x")

        blob = " ".join(
            str(getattr(tomb, col.name))
            for col in RetentionTombstone.__table__.columns
        )
        for personal in (
            "Meena Devi", "Ravi Kumar", "Anita Rao",
            "chat.txt", "123456789012345", "Investigating Officer",
        ):
            assert personal not in blob

    def test_tombstone_survives_and_is_listed(
        self, case_with_evidence, session
    ):
        case = _dispose_and_lift(case_with_evidence, session, 365 * 20)
        purge_case(case.id, session, purged_by="Adv. Rao", reason="x")

        tombstones = get_tombstones(session)
        assert len(tombstones) == 1
        assert tombstones[0].case_number == "CASE-DPDP-0001"

    def test_force_still_writes_a_tombstone_and_says_it_was_forced(
        self, case_with_evidence, session
    ):
        tomb = purge_case(
            case_with_evidence.id, session,
            purged_by="Adv. Rao",
            reason="court order dated 1 Aug 2026",
            force=True,
        )
        assert "GATE FORCED" in tomb.purge_reason
        assert "legal hold" in tomb.purge_reason
        assert session.get(Case, "dpdp-case-1") is None


# ══════════════════════════════════════════════
# ROPA
# ══════════════════════════════════════════════


class TestROPA:
    """The record must describe what is held, not what should be held."""

    def test_reports_fields_that_are_populated(
        self, case_with_evidence, session
    ):
        ropa = generate_ropa(case_with_evidence, session)
        assert "client_name" in ropa
        assert "device_imei" in ropa
        assert "received_from" in ropa

    def test_does_not_report_fields_that_are_empty(
        self, case_with_evidence, session
    ):
        # No certificate exists, so no certifier fields should appear.
        ropa = generate_ropa(case_with_evidence, session)
        assert "certifier_parentage" not in ropa
        assert "expert_address" not in ropa

    def test_names_the_lawful_basis_as_the_litigation_exemption(
        self, case, session
    ):
        ropa = generate_ropa(case, session)
        assert "17(1)(a)" in ropa
        assert "Consent is NOT the basis" in ropa

    def test_states_that_erasure_on_request_is_not_offered(
        self, case, session
    ):
        assert "spoliation" in generate_ropa(case, session)

    def test_names_the_obligations_that_survive_the_exemption(
        self, case, session
    ):
        ropa = generate_ropa(case, session)
        assert "8(1)" in ropa and "8(5)" in ropa

    def test_declares_no_transfer_when_ai_unused(self, case, session):
        ropa = generate_ropa(case, session, ai_used=False)
        assert "No data has left India" in ropa
        assert "Cross-border transfer DECLARED" not in ropa

    def test_declares_the_transfer_when_ai_used(self, case, session):
        ropa = generate_ropa(case, session, ai_used=True)
        assert "Cross-border transfer DECLARED" in ropa
        assert "Anthropic PBC" in ropa

    def test_names_the_known_security_gaps(self, case, session):
        """An honest ROPA states what is missing, not only what exists."""
        ropa = generate_ropa(case, session)
        assert "No encryption at rest" in ropa
        assert "No authentication" in ropa

    def test_reports_the_retention_position(self, case, session):
        ropa = generate_ropa(case, session)
        assert "IN FORCE" in ropa
        assert "clock not started" in ropa

    def test_schema_coverage_check_is_clean(self, case, session):
        """
        Every column is classified as personal or not. A new unclassified
        column should make this fail, which is the point.
        """
        ropa = generate_ropa(case, session)
        assert "Every column in the schema is classified" in ropa

    def test_ropa_does_not_leak_the_data_it_describes(
        self, case_with_evidence, session
    ):
        """
        A ROPA names categories, never values. Reproducing the personal
        data would make the compliance artifact its own disclosure risk.
        """
        ropa = generate_ropa(case_with_evidence, session)
        for value in (
            "Meena Devi", "Ravi Kumar", "Anita Rao",
            "123456789012345", "Investigating Officer",
        ):
            assert value not in ropa


# ══════════════════════════════════════════════
# TRANSFER REGISTER
# ══════════════════════════════════════════════


class TestTransferRegister:
    """Every outbound attempt is accounted for, blocked ones included."""

    def _log(self, monkeypatch, tmp_path, records):
        import json

        path = tmp_path / "log.jsonl"
        path.write_text(
            "\n".join(json.dumps(r) for r in records), encoding="utf-8"
        )
        monkeypatch.setattr(
            "services.ai_assist.TRANSMISSION_LOG_PATH", path
        )

    def test_empty_register_when_nothing_sent(self, monkeypatch, tmp_path):
        from services.ai_assist import transfer_summary

        self._log(monkeypatch, tmp_path, [])
        summary = transfer_summary()
        assert summary["any_transfer"] is False
        assert summary["total_attempts"] == 0

    def test_blocked_attempts_are_recorded_as_not_transferred(
        self, monkeypatch, tmp_path
    ):
        from services.ai_assist import transfer_summary

        self._log(monkeypatch, tmp_path, [
            {"timestamp": "2026-01-01T00:00:00+00:00", "model": "m",
             "outcome": "blocked: EGRESS BLOCKED", "payload_bytes": 17},
        ])
        summary = transfer_summary()
        assert summary["blocked"] == 1
        assert summary["transferred"] == 0
        assert summary["any_transfer"] is False
        assert summary["total_bytes"] == 0

    def test_sent_attempts_are_counted_and_sized(self, monkeypatch, tmp_path):
        from services.ai_assist import transfer_summary

        self._log(monkeypatch, tmp_path, [
            {"timestamp": "2026-01-01T00:00:00+00:00", "model": "m",
             "outcome": "sent", "payload_bytes": 100,
             "transmitted_value_fields": ["file_type"],
             "presence_only_fields": ["case_name", "file_name"]},
        ])
        summary = transfer_summary()
        assert summary["transferred"] == 1
        assert summary["total_bytes"] == 100
        assert summary["value_fields_ever_sent"] == ["file_type"]

    def test_register_never_reports_an_identifying_value_field(
        self, monkeypatch, tmp_path
    ):
        """
        Only fields on the transmittable allowlist may ever appear as
        values. Anything else is a presence boolean.
        """
        from services.ai_assist import _TRANSMITTABLE_VALUES, transfer_summary

        self._log(monkeypatch, tmp_path, [
            {"timestamp": "2026-01-01T00:00:00+00:00", "model": "m",
             "outcome": "sent", "payload_bytes": 100,
             "transmitted_value_fields": ["file_type", "device_make"],
             "presence_only_fields": ["case_name"]},
        ])
        for field in transfer_summary()["value_fields_ever_sent"]:
            assert field in _TRANSMITTABLE_VALUES

    def test_register_rows_are_newest_first(self, monkeypatch, tmp_path):
        from services.ai_assist import transfer_register

        self._log(monkeypatch, tmp_path, [
            {"timestamp": "2026-01-01T00:00:00+00:00", "outcome": "sent",
             "payload_bytes": 1},
            {"timestamp": "2026-06-01T00:00:00+00:00", "outcome": "sent",
             "payload_bytes": 2},
        ])
        rows = transfer_register()
        assert rows[0]["timestamp"].startswith("2026-06")


class TestROPAReachesTheBundle:
    """
    A bundle leaves the building. Whoever receives it should be able to
    see what personal data it carries without opening the application
    that produced it.
    """

    def test_bundle_carries_a_ropa_per_case(self, case_with_evidence, session):
        import io
        import zipfile

        from services.export_service import export_evidence_bundle

        data = export_evidence_bundle(
            ["dpdp-ev-1"], session, require_finalized=False
        )
        archive = zipfile.ZipFile(io.BytesIO(data))
        ropas = [n for n in archive.namelist() if n.startswith("ROPA_")]

        assert ropas == ["ROPA_CASE-DPDP-0001.txt"]

    def test_bundled_ropa_states_the_lawful_basis(
        self, case_with_evidence, session
    ):
        import io
        import zipfile

        from services.export_service import export_evidence_bundle

        data = export_evidence_bundle(
            ["dpdp-ev-1"], session, require_finalized=False
        )
        archive = zipfile.ZipFile(io.BytesIO(data))
        body = archive.read("ROPA_CASE-DPDP-0001.txt").decode("utf-8")

        assert "17(1)(a)" in body
        assert "5. RETENTION" in body
        assert "No encryption at rest" in body

    def test_manifest_lists_the_ropa(self, case_with_evidence, session):
        import io
        import zipfile

        from services.export_service import export_evidence_bundle

        data = export_evidence_bundle(
            ["dpdp-ev-1"], session, require_finalized=False
        )
        manifest = zipfile.ZipFile(io.BytesIO(data)).read(
            "MANIFEST.txt"
        ).decode("utf-8")

        assert "[ROPA]" in manifest
        assert "ROPA_CASE-DPDP-0001.txt" in manifest

    def test_one_ropa_per_case_not_per_evidence_item(self, session, case):
        """Two records on one matter must not produce two ROPAs."""
        import io
        import zipfile

        from database.models import EvidenceRecord
        from services.export_service import export_evidence_bundle

        for n in (1, 2):
            session.add(EvidenceRecord(
                id=f"multi-ev-{n}",
                case_id=case.id,
                file_name=f"file{n}.txt",
                file_size=10,
                file_type="text/plain",
                sha256_hash=str(n) * 64,
                sha1_hash=str(n) * 40,
                md5_hash=str(n) * 32,
                device_type="Mobile Device",
                status="active",
            ))
        session.flush()

        data = export_evidence_bundle(
            ["multi-ev-1", "multi-ev-2"], session, require_finalized=False
        )
        archive = zipfile.ZipFile(io.BytesIO(data))
        ropas = [n for n in archive.namelist() if n.startswith("ROPA_")]

        assert len(ropas) == 1
