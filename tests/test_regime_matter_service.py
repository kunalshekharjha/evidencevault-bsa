"""
EvidenceVault BSA — Tests for the stored-matter half of P0-1.

Covers reading facts off a Case, applying the advocate's decision,
the mandatory-reason rule, and the append-only decision log.
"""

from datetime import datetime

import pytest

from database.models import Case, RegimeDecision
from services.regime_matter_service import (
    ACTION_GENERATE_ANYWAY,
    ACTION_GREY_ZONE_CHOICE,
    ACTION_OVERRIDE,
    certificate_is_blocked,
    clear_override,
    computed_regime,
    effective_regime,
    facts_from_case,
    get_decisions,
    log_generate_anyway,
    override_regime,
    resolve_grey_zone,
)
from services.regime_service import ProceedingType, Regime, RegimeStatus


def _case(session, number="CASE-T-1", **kwargs) -> Case:
    case = Case(
        case_number=number,
        case_name="Test Matter",
        matter_type="Civil",
        **kwargs,
    )
    session.add(case)
    session.flush()
    return case


@pytest.fixture()
def iea_case(session):
    return _case(
        session,
        proceeding_type=ProceedingType.CIVIL_SUIT,
        institution_date=datetime(2023, 3, 15),
    )


@pytest.fixture()
def grey_case(session):
    return _case(
        session, "CASE-T-2",
        proceeding_type=ProceedingType.CRIMINAL_CASE,
        fir_date=datetime(2024, 5, 20),
        cognizance_date=datetime(2025, 1, 15),
    )


class TestFactsFromCase:

    def test_datetime_columns_become_dates(self, iea_case):
        facts = facts_from_case(iea_case)
        assert facts.institution_date.isoformat() == "2023-03-15"
        assert facts.proceeding_type == ProceedingType.CIVIL_SUIT

    def test_unset_case_needs_input(self, session):
        case = _case(session, "CASE-T-3")
        assert computed_regime(case).status == RegimeStatus.FLAG_NEEDS_INPUT

    def test_computed_matches_the_pure_function(self, iea_case):
        assert computed_regime(iea_case).regime == Regime.IEA_65B


class TestEffectiveRegime:

    def test_without_override_matches_computed(self, iea_case):
        assert effective_regime(iea_case).regime == Regime.IEA_65B

    def test_override_governs_and_shows_both(self, iea_case, session):
        override_regime(
            iea_case, Regime.BSA_63,
            "Parties agreed the BSA applies to this exhibit.",
            "Adv. Test", session,
        )
        result = effective_regime(iea_case)
        assert result.regime == Regime.BSA_63
        assert result.status == RegimeStatus.DECIDED
        # The screen must still show what the tool computed.
        assert "Adv. Test" in result.reason
        assert "Parties agreed" in result.reason
        assert "IEA_65B" in result.reason

    def test_recomputes_when_the_date_changes(self, iea_case):
        assert effective_regime(iea_case).regime == Regime.IEA_65B
        iea_case.institution_date = datetime(2025, 2, 10)
        # Nothing was cached, so the answer moves with the fact.
        assert effective_regime(iea_case).regime == Regime.BSA_63


class TestMandatoryReason:
    """Rules 8 and 9 both require a written reason."""

    @pytest.mark.parametrize("blank", ["", "   ", "\n\t "])
    def test_override_rejects_blank_reason(self, iea_case, session, blank):
        with pytest.raises(ValueError, match="reason is required"):
            override_regime(iea_case, Regime.BSA_63, blank, "Adv. Test", session)

    @pytest.mark.parametrize("blank", ["", "   "])
    def test_grey_zone_rejects_blank_reason(self, grey_case, session, blank):
        with pytest.raises(ValueError, match="reason is required"):
            resolve_grey_zone(grey_case, Regime.IEA_65B, blank, "Adv. Test", session)

    def test_generate_anyway_rejects_blank_reason(self, iea_case, session):
        with pytest.raises(ValueError, match="reason is required"):
            log_generate_anyway(iea_case, "  ", "Adv. Test", session)

    def test_rejected_reason_leaves_no_trace(self, iea_case, session):
        with pytest.raises(ValueError):
            override_regime(iea_case, Regime.BSA_63, "", "Adv. Test", session)
        assert iea_case.regime_override is None
        assert get_decisions(iea_case.id, session) == []

    def test_invalid_regime_rejected(self, iea_case, session):
        with pytest.raises(ValueError, match="Regime must be one of"):
            override_regime(iea_case, "SOMETHING", "because", "Adv. Test", session)


class TestGreyZoneResolution:

    def test_choice_is_recorded(self, grey_case, session):
        assert computed_regime(grey_case).status == RegimeStatus.FLAG_GREY_ZONE
        resolve_grey_zone(
            grey_case, Regime.IEA_65B,
            "Cognizance followed the FIR closely; treating as pending.",
            "Adv. Test", session,
        )
        assert effective_regime(grey_case).regime == Regime.IEA_65B

        entries = get_decisions(grey_case.id, session)
        assert len(entries) == 1
        assert entries[0].action == ACTION_GREY_ZONE_CHOICE
        assert entries[0].computed_status == RegimeStatus.FLAG_GREY_ZONE
        assert entries[0].chosen_regime == Regime.IEA_65B
        assert entries[0].decided_by == "Adv. Test"

    def test_cannot_resolve_a_matter_that_is_not_grey(self, iea_case, session):
        with pytest.raises(ValueError, match="not in a grey zone"):
            resolve_grey_zone(
                iea_case, Regime.BSA_63, "because", "Adv. Test", session)


class TestDecisionLogIsAppendOnly:

    def test_every_decision_appends(self, grey_case, session):
        resolve_grey_zone(
            grey_case, Regime.IEA_65B, "first call", "Adv. A", session)
        override_regime(
            grey_case, Regime.BSA_63, "changed my mind", "Adv. B", session)
        clear_override(grey_case, "reverting to computed", "Adv. C", session)

        entries = get_decisions(grey_case.id, session)
        assert len(entries) == 3
        assert [e.decided_by for e in entries] == ["Adv. A", "Adv. B", "Adv. C"]
        # The first decision is still there, unmodified.
        assert entries[0].chosen_regime == Regime.IEA_65B
        assert entries[0].reason == "first call"

    def test_withdrawal_is_an_append_not_a_delete(self, grey_case, session):
        resolve_grey_zone(
            grey_case, Regime.IEA_65B, "first call", "Adv. A", session)
        clear_override(grey_case, "withdrawn", "Adv. A", session)

        assert grey_case.regime_override is None
        assert effective_regime(grey_case).status == RegimeStatus.FLAG_GREY_ZONE
        assert len(get_decisions(grey_case.id, session)) == 2

    def test_service_exposes_no_delete_path(self):
        import services.regime_matter_service as mod
        assert not [n for n in dir(mod)
                    if "delete" in n.lower() or "purge" in n.lower()]

    def test_computed_result_is_preserved_in_the_log(self, iea_case, session):
        override_regime(
            iea_case, Regime.BSA_63, "instructed otherwise", "Adv. Test", session)
        entry = get_decisions(iea_case.id, session)[0]
        assert entry.action == ACTION_OVERRIDE
        assert entry.computed_regime == Regime.IEA_65B      # what the tool said
        assert entry.chosen_regime == Regime.BSA_63         # what was done
        assert "15/03/2023" in entry.computed_reason


class TestOriginalDeviceGate:

    def test_generate_anyway_is_logged(self, session):
        case = _case(
            session, "CASE-T-4",
            proceeding_type=ProceedingType.CIVIL_SUIT,
            institution_date=datetime(2023, 3, 15),
            original_device_produced=True,
        )
        assert certificate_is_blocked(case) is not None

        log_generate_anyway(
            case, "Court directed a certificate notwithstanding.",
            "Adv. Test", session,
        )
        entries = get_decisions(case.id, session)
        assert entries[0].action == ACTION_GENERATE_ANYWAY
        assert entries[0].computed_regime == Regime.IEA_65B


class TestCertificateGate:

    def test_decided_matter_is_not_blocked(self, iea_case):
        assert certificate_is_blocked(iea_case) is None

    def test_grey_zone_blocks_until_resolved(self, grey_case, session):
        assert "arguable" in certificate_is_blocked(grey_case)
        resolve_grey_zone(
            grey_case, Regime.IEA_65B, "settled", "Adv. Test", session)
        assert certificate_is_blocked(grey_case) is None

    def test_needs_input_blocks(self, session):
        case = _case(session, "CASE-T-5")
        assert "not been determined" in certificate_is_blocked(case)


class TestPurityOfTheLegalLogic:
    """Ground rule: legal logic is deterministic code, never an LLM."""

    def test_regime_service_imports_no_io(self):
        import pathlib, re
        src = pathlib.Path("services/regime_service.py").read_text(encoding="utf-8")
        imports = re.findall(r"^\s*(?:from|import)\s+([\w.]+)", src, re.M)
        forbidden = {
            "anthropic", "openai", "requests", "httpx", "urllib",
            "sqlalchemy", "database", "streamlit", "random", "os",
        }
        assert not (forbidden & {i.split(".")[0] for i in imports})

    def test_no_ai_module_reachable_from_regime_logic(self):
        import services.regime_service as mod
        assert not hasattr(mod, "anthropic")
        assert "ai_assist" not in str(mod.__dict__.keys())
