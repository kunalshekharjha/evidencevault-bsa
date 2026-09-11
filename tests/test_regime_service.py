"""
EvidenceVault BSA — Tests for regime determination (P0-1).

TestSpecifiedCases holds the ten cases named in the Vibeathon checklist,
one test each, named so the result is identifiable by case in the output.
Everything after that covers the rules those ten do not reach.
"""

from datetime import date

import pytest

from services.regime_service import (
    BSA_COMMENCEMENT,
    LAST_IEA_DAY,
    MatterFacts,
    ProceedingType,
    Regime,
    RegimeStatus,
    determine_regime,
)


# ══════════════════════════════════════════════
# THE TEN SPECIFIED CASES
# ══════════════════════════════════════════════


class TestSpecifiedCases:
    """The ten cases the checklist requires to pass."""

    def test_01_suit_instituted_30_06_2024_is_IEA(self):
        r = determine_regime(MatterFacts(
            proceeding_type=ProceedingType.CIVIL_SUIT,
            institution_date=date(2024, 6, 30),
        ))
        assert r.regime == Regime.IEA_65B
        assert r.status == RegimeStatus.DECIDED

    def test_02_suit_instituted_01_07_2024_is_BSA(self):
        r = determine_regime(MatterFacts(
            proceeding_type=ProceedingType.CIVIL_SUIT,
            institution_date=date(2024, 7, 1),
        ))
        assert r.regime == Regime.BSA_63
        assert r.status == RegimeStatus.DECIDED

    def test_03_suit_instituted_15_03_2023_is_IEA(self):
        r = determine_regime(MatterFacts(
            proceeding_type=ProceedingType.CIVIL_SUIT,
            institution_date=date(2023, 3, 15),
        ))
        assert r.regime == Regime.IEA_65B
        assert r.status == RegimeStatus.DECIDED
        # The checklist's worked example of the reason format.
        assert "15/03/2023" in r.reason
        assert "s.170(2) BSA" in r.reason

    def test_04_application_10_10_2024_in_suit_15_03_2023_is_IEA(self):
        r = determine_regime(MatterFacts(
            proceeding_type=ProceedingType.APPLICATION,
            parent_proceeding_type=ProceedingType.CIVIL_SUIT,
            institution_date=date(2023, 3, 15),
            application_filing_date=date(2024, 10, 10),
        ))
        assert r.regime == Regime.IEA_65B
        assert r.status == RegimeStatus.DECIDED

    def test_05_FIR_01_03_2024_cognizance_10_06_2024_is_IEA(self):
        r = determine_regime(MatterFacts(
            proceeding_type=ProceedingType.CRIMINAL_CASE,
            fir_date=date(2024, 3, 1),
            cognizance_date=date(2024, 6, 10),
        ))
        assert r.regime == Regime.IEA_65B
        assert r.status == RegimeStatus.DECIDED

    def test_06_FIR_20_05_2024_cognizance_15_01_2025_is_GREY_ZONE(self):
        r = determine_regime(MatterFacts(
            proceeding_type=ProceedingType.CRIMINAL_CASE,
            fir_date=date(2024, 5, 20),
            cognizance_date=date(2025, 1, 15),
        ))
        assert r.status == RegimeStatus.FLAG_GREY_ZONE
        assert r.regime is None
        assert set(r.options) == {Regime.IEA_65B, Regime.BSA_63}

    def test_07_FIR_10_08_2024_is_BSA(self):
        # No cognizance date supplied, and none is needed: an FIR after
        # commencement means cognizance cannot precede it.
        r = determine_regime(MatterFacts(
            proceeding_type=ProceedingType.CRIMINAL_CASE,
            fir_date=date(2024, 8, 10),
        ))
        assert r.regime == Regime.BSA_63
        assert r.status == RegimeStatus.DECIDED

    def test_08_appeal_05_09_2024_from_suit_12_04_2022_is_GREY_ZONE(self):
        r = determine_regime(MatterFacts(
            proceeding_type=ProceedingType.APPEAL,
            appeal_filing_date=date(2024, 9, 5),
            original_proceeding_date=date(2022, 4, 12),
        ))
        assert r.status == RegimeStatus.FLAG_GREY_ZONE
        assert r.regime is None
        assert set(r.options) == {Regime.IEA_65B, Regime.BSA_63}

    def test_09_original_device_flags_but_still_computes_regime(self):
        r = determine_regime(MatterFacts(
            proceeding_type=ProceedingType.CIVIL_SUIT,
            institution_date=date(2023, 3, 15),
            original_device_produced=True,
        ))
        assert r.status == RegimeStatus.FLAG_ORIGINAL_DEVICE
        assert r.regime == Regime.IEA_65B          # still computed
        assert "Arjun Panditrao" in r.reason

    def test_10_missing_date_flags_needs_input(self):
        r = determine_regime(MatterFacts(
            proceeding_type=ProceedingType.CIVIL_SUIT,
            institution_date=None,
        ))
        assert r.status == RegimeStatus.FLAG_NEEDS_INPUT
        assert r.regime is None
        assert r.missing  # names what is missing


# ══════════════════════════════════════════════
# BOUNDARY AND RULE COVERAGE
# ══════════════════════════════════════════════


class TestCutoffBoundary:
    """The cutoff is a hard edge; check both sides of it."""

    def test_commencement_constants(self):
        assert BSA_COMMENCEMENT == date(2024, 7, 1)
        assert LAST_IEA_DAY == date(2024, 6, 30)

    @pytest.mark.parametrize("day,expected", [
        (date(2024, 6, 29), Regime.IEA_65B),
        (date(2024, 6, 30), Regime.IEA_65B),
        (date(2024, 7, 1), Regime.BSA_63),
        (date(2024, 7, 2), Regime.BSA_63),
    ])
    def test_civil_suit_across_the_boundary(self, day, expected):
        r = determine_regime(MatterFacts(
            proceeding_type=ProceedingType.CIVIL_SUIT,
            institution_date=day,
        ))
        assert r.regime == expected

    def test_standalone_petition_uses_the_same_rule(self):
        r = determine_regime(MatterFacts(
            proceeding_type=ProceedingType.STANDALONE_PETITION,
            institution_date=date(2024, 6, 30),
        ))
        assert r.regime == Regime.IEA_65B
        assert "petition" in r.reason


class TestRuleThreeFilingDateIrrelevant:
    """Rule 3: never use the date the record is filed."""

    def test_application_filing_date_does_not_change_the_outcome(self):
        base = dict(
            proceeding_type=ProceedingType.APPLICATION,
            parent_proceeding_type=ProceedingType.CIVIL_SUIT,
            institution_date=date(2023, 3, 15),
        )
        early = determine_regime(MatterFacts(
            **base, application_filing_date=date(2024, 1, 1)))
        late = determine_regime(MatterFacts(
            **base, application_filing_date=date(2026, 12, 31)))

        assert early.regime == late.regime == Regime.IEA_65B
        assert early.status == late.status

    def test_application_in_a_post_cutoff_suit_is_BSA(self):
        r = determine_regime(MatterFacts(
            proceeding_type=ProceedingType.APPLICATION,
            parent_proceeding_type=ProceedingType.CIVIL_SUIT,
            institution_date=date(2025, 2, 10),
            application_filing_date=date(2025, 3, 1),
        ))
        assert r.regime == Regime.BSA_63

    def test_application_in_a_criminal_parent(self):
        r = determine_regime(MatterFacts(
            proceeding_type=ProceedingType.APPLICATION,
            parent_proceeding_type=ProceedingType.CRIMINAL_CASE,
            fir_date=date(2024, 3, 1),
            cognizance_date=date(2024, 6, 10),
        ))
        assert r.regime == Regime.IEA_65B

    def test_application_without_parent_type_needs_input(self):
        r = determine_regime(MatterFacts(
            proceeding_type=ProceedingType.APPLICATION,
            institution_date=date(2023, 3, 15),
        ))
        assert r.status == RegimeStatus.FLAG_NEEDS_INPUT

    def test_application_in_an_arbitration_parent_needs_input(self):
        r = determine_regime(MatterFacts(
            proceeding_type=ProceedingType.APPLICATION,
            parent_proceeding_type=ProceedingType.ARBITRATION_TRIBUNAL,
        ))
        assert r.status == RegimeStatus.FLAG_NEEDS_INPUT


class TestCriminalRules:

    def test_cognizance_on_cutoff_eve_is_IEA(self):
        r = determine_regime(MatterFacts(
            proceeding_type=ProceedingType.CRIMINAL_CASE,
            fir_date=date(2024, 1, 1),
            cognizance_date=date(2024, 6, 30),
        ))
        assert r.regime == Regime.IEA_65B

    def test_fir_on_commencement_day_is_BSA(self):
        r = determine_regime(MatterFacts(
            proceeding_type=ProceedingType.CRIMINAL_CASE,
            fir_date=date(2024, 7, 1),
        ))
        assert r.regime == Regime.BSA_63

    def test_missing_fir_needs_input(self):
        r = determine_regime(MatterFacts(
            proceeding_type=ProceedingType.CRIMINAL_CASE,
            cognizance_date=date(2024, 6, 10),
        ))
        assert r.status == RegimeStatus.FLAG_NEEDS_INPUT

    def test_pre_cutoff_fir_without_cognizance_needs_input(self):
        r = determine_regime(MatterFacts(
            proceeding_type=ProceedingType.CRIMINAL_CASE,
            fir_date=date(2024, 5, 20),
        ))
        assert r.status == RegimeStatus.FLAG_NEEDS_INPUT
        assert "cognizance" in r.reason.lower()


class TestAppealRules:

    def test_appeal_filed_before_cutoff_is_IEA(self):
        r = determine_regime(MatterFacts(
            proceeding_type=ProceedingType.APPEAL,
            appeal_filing_date=date(2024, 6, 30),
            original_proceeding_date=date(2020, 1, 1),
        ))
        assert r.regime == Regime.IEA_65B

    def test_both_after_cutoff_is_BSA(self):
        r = determine_regime(MatterFacts(
            proceeding_type=ProceedingType.APPEAL,
            appeal_filing_date=date(2025, 3, 1),
            original_proceeding_date=date(2024, 9, 1),
        ))
        assert r.regime == Regime.BSA_63

    def test_missing_appeal_date_needs_input(self):
        r = determine_regime(MatterFacts(
            proceeding_type=ProceedingType.APPEAL,
            original_proceeding_date=date(2022, 4, 12),
        ))
        assert r.status == RegimeStatus.FLAG_NEEDS_INPUT

    def test_post_cutoff_appeal_without_original_date_needs_input(self):
        r = determine_regime(MatterFacts(
            proceeding_type=ProceedingType.APPEAL,
            appeal_filing_date=date(2024, 9, 5),
        ))
        assert r.status == RegimeStatus.FLAG_NEEDS_INPUT


class TestOutOfScopeForums:
    """Rule 2: neither Act governs an arbitration; tribunals vary."""

    @pytest.mark.parametrize("ptype", [
        ProceedingType.ARBITRATION_TRIBUNAL,
        ProceedingType.OTHER,
    ])
    def test_forum_is_not_decided(self, ptype):
        r = determine_regime(MatterFacts(
            proceeding_type=ptype,
            institution_date=date(2023, 1, 1),
        ))
        assert r.status == RegimeStatus.FLAG_NEEDS_INPUT
        assert r.regime is None

    def test_unrecognised_type_is_not_guessed(self):
        r = determine_regime(MatterFacts(proceeding_type="SOMETHING_ELSE"))
        assert r.status == RegimeStatus.FLAG_NEEDS_INPUT
        assert r.regime is None


class TestOriginalDevicePrecedence:
    """Rule 7 against the other flags."""

    def test_device_plus_grey_zone_keeps_grey_zone(self):
        r = determine_regime(MatterFacts(
            proceeding_type=ProceedingType.CRIMINAL_CASE,
            fir_date=date(2024, 5, 20),
            cognizance_date=date(2025, 1, 15),
            original_device_produced=True,
        ))
        assert r.status == RegimeStatus.FLAG_GREY_ZONE
        assert "original device" in r.reason.lower()

    def test_device_plus_missing_date_keeps_needs_input(self):
        r = determine_regime(MatterFacts(
            proceeding_type=ProceedingType.CIVIL_SUIT,
            original_device_produced=True,
        ))
        assert r.status == RegimeStatus.FLAG_NEEDS_INPUT

    def test_device_on_a_BSA_matter_notes_the_unsettled_position(self):
        r = determine_regime(MatterFacts(
            proceeding_type=ProceedingType.CIVIL_SUIT,
            institution_date=date(2025, 2, 10),
            original_device_produced=True,
        ))
        assert r.status == RegimeStatus.FLAG_ORIGINAL_DEVICE
        assert r.regime == Regime.BSA_63
        assert "less settled" in r.reason


class TestDeterminism:
    """Same facts, same answer — no clock, no randomness, no I/O."""

    def test_repeated_calls_are_identical(self):
        facts = MatterFacts(
            proceeding_type=ProceedingType.CRIMINAL_CASE,
            fir_date=date(2024, 5, 20),
            cognizance_date=date(2025, 1, 15),
        )
        results = [determine_regime(facts).to_dict() for _ in range(25)]
        assert all(r == results[0] for r in results)

    def test_no_date_is_ever_defaulted(self):
        """Every proceeding type with no dates must ask, never assume."""
        for ptype in (
            ProceedingType.CIVIL_SUIT,
            ProceedingType.STANDALONE_PETITION,
            ProceedingType.CRIMINAL_CASE,
            ProceedingType.APPEAL,
            ProceedingType.APPLICATION,
        ):
            r = determine_regime(MatterFacts(proceeding_type=ptype))
            assert r.status == RegimeStatus.FLAG_NEEDS_INPUT, ptype
            assert r.regime is None, ptype


class TestReasonString:
    """Rule 10 — the reason is for the screen, and must read cleanly."""

    def test_reason_uses_ddmmyyyy(self):
        r = determine_regime(MatterFacts(
            proceeding_type=ProceedingType.CIVIL_SUIT,
            institution_date=date(2023, 3, 15),
        ))
        assert "15/03/2023" in r.reason
        assert "2023-03-15" not in r.reason

    def test_every_outcome_carries_a_reason(self):
        for facts in (
            MatterFacts(ProceedingType.CIVIL_SUIT, institution_date=date(2023, 1, 1)),
            MatterFacts(ProceedingType.CIVIL_SUIT, institution_date=date(2025, 1, 1)),
            MatterFacts(ProceedingType.CIVIL_SUIT),
            MatterFacts(ProceedingType.CRIMINAL_CASE,
                        fir_date=date(2024, 5, 20),
                        cognizance_date=date(2025, 1, 15)),
            MatterFacts(ProceedingType.ARBITRATION_TRIBUNAL),
        ):
            r = determine_regime(facts)
            assert r.reason.strip()
            assert len(r.reason) > 20
