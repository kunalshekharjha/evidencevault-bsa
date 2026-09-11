"""
EvidenceVault BSA — Tests for the demo matters (P0-5).

The important one is TestFromACompletelyEmptyDatabase. Streamlit
Community Cloud wipes the filesystem on restart, so the deployed app
rebuilds from nothing — that, not loading onto a warm database, is the
path a judge actually hits.
"""

import pytest

from database.models import (
    Case,
    CertificateRecord,
    ChainOfCustodyEvent,
    EvidenceRecord,
    RegimeDecision,
)
from services.certificate_service import (
    EvidenceTamperedError,
    build_certificate_data,
)
from services.demo_matters import (
    ALL_CASE_IDS,
    ALL_EVIDENCE_IDS,
    CASE_A_ID,
    CASE_B_ID,
    CASE_C_ID,
    EMAIL_B,
    EMAIL_B_TAMPERED,
    EV_A_CHAT_ID,
    EV_A_PDF_ID,
    EV_B_EMAIL_ID,
    EV_C_CALLLOG_ID,
    EV_TAMPERED_ID,
    demo_matters_loaded,
    load_all_demo_matters,
    remove_demo_matters,
)
from services.regime_matter_service import computed_regime, effective_regime
from services.regime_service import Regime, RegimeStatus
from services.verification_service import verify_stored_file

_FORM = {
    "certifier_name": "Adv. Demo",
    "certifier_parentage": "S/o Demo Sr.",
    "certifier_address": "Chambers, Pune",
    "place_of_signing": "Pune",
    "device_lawful_control": True,
    "device_proper_working": True,
    "ordinary_course": True,
}


def _case(session, case_id):
    return session.query(Case).filter_by(id=case_id).one()


def _evidence(session, evidence_id):
    return session.query(EvidenceRecord).filter_by(id=evidence_id).one()


class TestFromACompletelyEmptyDatabase:
    """
    The deployed path. The `session` fixture is a fresh in-memory
    database with nothing in it at all — no cases, no evidence, no
    seed data.
    """

    def test_database_really_is_empty_first(self, session):
        assert session.query(Case).count() == 0
        assert session.query(EvidenceRecord).count() == 0
        assert session.query(ChainOfCustodyEvent).count() == 0

    def test_one_call_builds_everything(self, session):
        load_all_demo_matters(session)

        assert session.query(Case).count() == 3
        assert session.query(EvidenceRecord).count() == 5
        assert demo_matters_loaded(session) is True

    def test_all_three_matters_present_by_id(self, session):
        load_all_demo_matters(session)
        for case_id in ALL_CASE_IDS:
            assert _case(session, case_id) is not None

    def test_all_five_exhibits_present_with_files_on_disk(self, session):
        import pathlib

        load_all_demo_matters(session)
        for evidence_id in ALL_EVIDENCE_IDS:
            record = _evidence(session, evidence_id)
            assert record.stored_path
            assert pathlib.Path(record.stored_path).exists(), record.file_name

    def test_custody_events_created(self, session):
        load_all_demo_matters(session)
        assert session.query(ChainOfCustodyEvent).count() == 5

    def test_grey_zone_decision_recorded(self, session):
        load_all_demo_matters(session)
        entries = session.query(RegimeDecision).filter_by(
            case_id=CASE_C_ID).all()
        assert len(entries) == 1
        assert entries[0].chosen_regime == Regime.IEA_65B
        assert entries[0].reason.strip()
        assert entries[0].decided_by

    def test_upload_directories_are_created_not_assumed(self, session):
        """Nothing here may depend on a directory a previous run made."""
        import pathlib
        import shutil

        from config.settings import UPLOAD_DIR

        for evidence_id in ALL_EVIDENCE_IDS:
            shutil.rmtree(UPLOAD_DIR / evidence_id, ignore_errors=True)

        load_all_demo_matters(session)
        for evidence_id in ALL_EVIDENCE_IDS:
            record = _evidence(session, evidence_id)
            assert pathlib.Path(record.stored_path).exists()


class TestTheThreeRegimeOutcomes:

    def test_matter_A_is_evidence_act(self, session):
        load_all_demo_matters(session)
        result = effective_regime(_case(session, CASE_A_ID))
        assert result.regime == Regime.IEA_65B
        assert result.status == RegimeStatus.DECIDED
        assert "15/03/2023" in result.reason

    def test_matter_B_is_bsa(self, session):
        load_all_demo_matters(session)
        result = effective_regime(_case(session, CASE_B_ID))
        assert result.regime == Regime.BSA_63
        assert result.status == RegimeStatus.DECIDED

    def test_matter_C_computes_as_a_grey_zone(self, session):
        load_all_demo_matters(session)
        # Before the advocate's choice is applied, the tool flags it.
        assert computed_regime(_case(session, CASE_C_ID)).status == \
            RegimeStatus.FLAG_GREY_ZONE

    def test_matter_C_resolves_to_the_recorded_choice(self, session):
        load_all_demo_matters(session)
        result = effective_regime(_case(session, CASE_C_ID))
        assert result.regime == Regime.IEA_65B
        assert result.status == RegimeStatus.DECIDED
        # The screen must still show what the tool computed.
        assert "GREY_ZONE" in result.reason

    def test_the_three_outcomes_are_genuinely_different(self, session):
        load_all_demo_matters(session)
        statuses = {
            computed_regime(_case(session, case_id)).status
            for case_id in ALL_CASE_IDS
        }
        assert RegimeStatus.DECIDED in statuses
        assert RegimeStatus.FLAG_GREY_ZONE in statuses


class TestCertificateTemplateFollowsTheMatter:

    def test_matter_A_draws_an_iea_certificate(self, session):
        from services.pdf_service import generate_certificate_text_for_regime

        load_all_demo_matters(session)
        data = build_certificate_data(
            _evidence(session, EV_A_CHAT_ID), dict(_FORM), session)
        assert data.regime == Regime.IEA_65B
        assert "[[VERIFY" in generate_certificate_text_for_regime(data)

    def test_matter_B_draws_a_bsa_certificate(self, session):
        from services.pdf_service import generate_certificate_text_for_regime

        load_all_demo_matters(session)
        data = build_certificate_data(
            _evidence(session, EV_B_EMAIL_ID), dict(_FORM), session)
        assert data.regime == Regime.BSA_63
        assert "[[VERIFY" not in generate_certificate_text_for_regime(data)

    def test_matter_C_draws_the_regime_the_advocate_chose(self, session):
        load_all_demo_matters(session)
        data = build_certificate_data(
            _evidence(session, EV_C_CALLLOG_ID), dict(_FORM), session)
        assert data.regime == Regime.IEA_65B


class TestDerivedExhibit:
    """Matter A's printed PDF is its own exhibit with its own hash."""

    def test_derived_file_has_a_different_hash(self, session):
        load_all_demo_matters(session)
        original = _evidence(session, EV_A_CHAT_ID)
        derived = _evidence(session, EV_A_PDF_ID)
        assert original.sha256_hash != derived.sha256_hash

    def test_original_hash_is_not_overwritten(self, session):
        import hashlib

        from services.demo_matters import CHAT_A

        load_all_demo_matters(session)
        original = _evidence(session, EV_A_CHAT_ID)
        assert original.sha256_hash == hashlib.sha256(
            CHAT_A.encode("utf-8")).hexdigest()

    def test_derivation_is_recorded_somewhere_visible(self, session):
        load_all_demo_matters(session)
        derived = _evidence(session, EV_A_PDF_ID)
        assert "DERIVED" in derived.description
        assert "EV-DEMO-A1" in derived.description

    def test_both_belong_to_matter_A(self, session):
        load_all_demo_matters(session)
        assert _evidence(session, EV_A_CHAT_ID).case_id == CASE_A_ID
        assert _evidence(session, EV_A_PDF_ID).case_id == CASE_A_ID


class TestTamperDemo:

    def test_the_two_files_differ_by_one_edit(self):
        assert EMAIL_B != EMAIL_B_TAMPERED
        assert len(EMAIL_B) == len(EMAIL_B_TAMPERED)
        differing = sum(1 for a, b in zip(EMAIL_B, EMAIL_B_TAMPERED) if a != b)
        assert differing == 1

    def test_stored_bytes_do_not_match_the_record(self, session):
        load_all_demo_matters(session)
        result = verify_stored_file(_evidence(session, EV_TAMPERED_ID))
        assert result.file_found is True
        assert result.matched is False

    def test_every_algorithm_disagrees(self, session):
        """An honest file cannot match on one algorithm and fail another."""
        load_all_demo_matters(session)
        result = verify_stored_file(_evidence(session, EV_TAMPERED_ID))
        assert not result.partial
        assert all(not matched for *_, matched in result.comparisons.values())

    def test_the_untampered_original_still_verifies(self, session):
        load_all_demo_matters(session)
        assert verify_stored_file(_evidence(session, EV_B_EMAIL_ID)).matched

    def test_certificate_is_blocked_for_the_tampered_exhibit(self, session):
        load_all_demo_matters(session)
        with pytest.raises(EvidenceTamperedError):
            build_certificate_data(
                _evidence(session, EV_TAMPERED_ID), dict(_FORM), session)

    def test_the_block_explains_itself(self, session):
        load_all_demo_matters(session)
        with pytest.raises(EvidenceTamperedError) as exc:
            build_certificate_data(
                _evidence(session, EV_TAMPERED_ID), dict(_FORM), session)
        assert "does not match the hash recorded at intake" in str(exc.value)

    def test_a_clean_exhibit_in_the_same_matter_is_not_blocked(self, session):
        load_all_demo_matters(session)
        data = build_certificate_data(
            _evidence(session, EV_B_EMAIL_ID), dict(_FORM), session)
        assert data.certificate_number


class TestDeterminismAndIdempotence:

    def test_hashes_are_identical_across_loads(self, session):
        load_all_demo_matters(session)
        first = {e.id: e.sha256_hash
                 for e in session.query(EvidenceRecord).all()}
        load_all_demo_matters(session)
        second = {e.id: e.sha256_hash
                  for e in session.query(EvidenceRecord).all()}
        assert first == second

    def test_reloading_leaves_exactly_one_copy(self, session):
        load_all_demo_matters(session)
        load_all_demo_matters(session)
        load_all_demo_matters(session)
        assert session.query(Case).filter(Case.id.in_(ALL_CASE_IDS)).count() == 3
        assert session.query(EvidenceRecord).count() == 5
        assert session.query(ChainOfCustodyEvent).count() == 5

    def test_reloading_does_not_stack_grey_zone_decisions(self, session):
        load_all_demo_matters(session)
        load_all_demo_matters(session)
        assert session.query(RegimeDecision).filter_by(
            case_id=CASE_C_ID).count() == 1

    def test_summary_is_stable(self, session):
        first = load_all_demo_matters(session)
        second = load_all_demo_matters(session)
        assert first == second

    def test_removal_clears_everything(self, session):
        load_all_demo_matters(session)
        remove_demo_matters(session)
        assert session.query(Case).filter(Case.id.in_(ALL_CASE_IDS)).count() == 0
        assert session.query(EvidenceRecord).count() == 0
        assert session.query(RegimeDecision).count() == 0
        assert demo_matters_loaded(session) is False


class TestDataIsFictional:
    """No real client, matter or firm material anywhere."""

    def test_every_party_is_marked_fictional(self, session):
        load_all_demo_matters(session)
        for case in session.query(Case).filter(Case.id.in_(ALL_CASE_IDS)):
            for field in (case.client_name, case.opposing_party,
                          case.advocate_name):
                assert "fictional" in field.lower(), field

    def test_case_names_say_demo(self, session):
        load_all_demo_matters(session)
        for case in session.query(Case).filter(Case.id.in_(ALL_CASE_IDS)):
            assert "Demo" in case.case_name
            assert "synthetic" in case.case_name.lower()

    def test_example_domains_only(self):
        for line in EMAIL_B.splitlines():
            if "@" in line:
                assert ".example" in line, line
