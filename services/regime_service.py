"""
EvidenceVault BSA — Regime determination: Evidence Act 1872 or BSA 2023.

Which statute governs the certificate for an electronic record depends on
when the *proceeding* was pending, not on when the record was made or when
it is filed. The Bharatiya Sakshya Adhiniyam came into force on 1 July 2024,
and s.170(2) BSA preserves the Indian Evidence Act 1872 for anything pending
immediately before that date.

This module is PURE AND DETERMINISTIC:
  • no LLM call, no network, no database, no clock
  • the same facts always produce the same result
  • every date must be supplied by the caller — nothing is defaulted

That is deliberate. A regime determination is a legal position an advocate
will stand behind in court, so it has to be reproducible and inspectable,
not inferred.

WHAT THIS MODULE WILL NOT DO
────────────────────────────
It does not decide anything the statute leaves open. Where the position is
genuinely unsettled — a criminal case where the FIR predates the cutoff but
cognizance follows it, an appeal filed after the cutoff from an older suit —
it returns FLAG_GREY_ZONE with both options and leaves the choice to the
advocate. It never guesses, and it never picks the convenient answer.

THE REASON STRING
─────────────────
``RegimeResult.reason`` is written for the advocate, on screen. It must
NEVER be rendered onto a certificate or a hash report: those are filed in
court, and this tool's reasoning is not evidence. See checklist rule P0-1.10.
"""

from __future__ import annotations

import dataclasses
from datetime import date
from typing import Optional, Tuple

# ══════════════════════════════════════════════════════════════
# 1. THE CUTOFF
# ══════════════════════════════════════════════════════════════

# The Bharatiya Sakshya Adhiniyam 2023 came into force on 1 July 2024.
BSA_COMMENCEMENT = date(2024, 7, 1)

# The last day on which a proceeding could be instituted and still be
# "pending immediately before" commencement for s.170(2) purposes.
LAST_IEA_DAY = date(2024, 6, 30)


# ══════════════════════════════════════════════════════════════
# 2. VOCABULARY
# ══════════════════════════════════════════════════════════════

class Regime:
    """Which statute governs the certificate."""

    IEA_65B = "IEA_65B"
    BSA_63 = "BSA_63"


class RegimeStatus:
    """How settled the determination is."""

    DECIDED = "DECIDED"
    FLAG_GREY_ZONE = "FLAG_GREY_ZONE"
    FLAG_ORIGINAL_DEVICE = "FLAG_ORIGINAL_DEVICE"
    FLAG_NEEDS_INPUT = "FLAG_NEEDS_INPUT"


class ProceedingType:
    """The kind of proceeding the evidence is being tendered in."""

    CIVIL_SUIT = "CIVIL_SUIT"
    CRIMINAL_CASE = "CRIMINAL_CASE"
    APPEAL = "APPEAL"
    APPLICATION = "APPLICATION"          # within an existing proceeding
    STANDALONE_PETITION = "STANDALONE_PETITION"
    ARBITRATION_TRIBUNAL = "ARBITRATION_TRIBUNAL"
    OTHER = "OTHER"


PROCEEDING_TYPE_LABELS = {
    ProceedingType.CIVIL_SUIT: "Civil suit",
    ProceedingType.CRIMINAL_CASE: "Criminal case",
    ProceedingType.APPEAL: "Appeal",
    ProceedingType.APPLICATION: "Application within an existing proceeding",
    ProceedingType.STANDALONE_PETITION: "Standalone petition",
    ProceedingType.ARBITRATION_TRIBUNAL: "Arbitration or tribunal",
    ProceedingType.OTHER: "Other forum",
}

# Types that are decided on a single institution date.
_INSTITUTION_TYPES = (
    ProceedingType.CIVIL_SUIT,
    ProceedingType.STANDALONE_PETITION,
)

# Types this tool declines to decide (checklist rule 2).
_OUT_OF_SCOPE_TYPES = (
    ProceedingType.ARBITRATION_TRIBUNAL,
    ProceedingType.OTHER,
)

# A parent proceeding must itself be something we can decide.
_VALID_PARENT_TYPES = (
    ProceedingType.CIVIL_SUIT,
    ProceedingType.STANDALONE_PETITION,
    ProceedingType.CRIMINAL_CASE,
    ProceedingType.APPEAL,
)


# ══════════════════════════════════════════════════════════════
# 3. INPUT AND OUTPUT
# ══════════════════════════════════════════════════════════════


@dataclasses.dataclass(frozen=True)
class MatterFacts:
    """
    The facts a regime determination needs.

    For an APPLICATION, the date fields carry the PARENT proceeding's
    dates — that is what the rule requires. ``application_filing_date``
    is recorded for the file but is deliberately never read by the
    logic (checklist rule 3: never use the date it is filed).
    """

    proceeding_type: str

    # Civil suit / standalone petition — and the parent of an application
    institution_date: Optional[date] = None

    # Criminal
    fir_date: Optional[date] = None
    cognizance_date: Optional[date] = None

    # Appeal
    appeal_filing_date: Optional[date] = None
    original_proceeding_date: Optional[date] = None

    # Application within an existing proceeding
    parent_proceeding_type: Optional[str] = None
    application_filing_date: Optional[date] = None   # recorded, never used

    # Is the original device itself being produced?
    original_device_produced: bool = False


@dataclasses.dataclass(frozen=True)
class RegimeResult:
    """The determination, and why."""

    regime: Optional[str]
    status: str
    reason: str
    options: Tuple[str, ...] = ()      # populated for a grey zone
    missing: Tuple[str, ...] = ()      # populated when input is missing

    @property
    def is_decided(self) -> bool:
        return self.status == RegimeStatus.DECIDED

    @property
    def needs_advocate(self) -> bool:
        """True when a human has to resolve this before a certificate."""
        return self.status != RegimeStatus.DECIDED

    def to_dict(self) -> dict:
        return {
            "regime": self.regime,
            "status": self.status,
            "reason": self.reason,
            "options": list(self.options),
            "missing": list(self.missing),
        }


# ══════════════════════════════════════════════════════════════
# 4. HELPERS
# ══════════════════════════════════════════════════════════════

# Certificates use DD/MM/YYYY; the reason string follows suit so that a
# date read on screen matches the date read on the document.
def _fmt(value: date) -> str:
    return value.strftime("%d/%m/%Y")


_CUTOFF_LABEL = "1 Jul 2024"


def _needs_input(*fields: str, note: str = "") -> RegimeResult:
    """Rule 1 / rule 2: never default a date, never guess a forum."""
    listed = ", ".join(fields)
    reason = note or (
        f"Cannot determine the regime: {listed} not supplied. "
        f"Supply the date to continue — this tool never assumes one."
    )
    return RegimeResult(
        regime=None,
        status=RegimeStatus.FLAG_NEEDS_INPUT,
        reason=reason,
        missing=tuple(fields),
    )


def _grey_zone(reason: str) -> RegimeResult:
    """Rule 8: both readings are arguable; the advocate chooses."""
    return RegimeResult(
        regime=None,
        status=RegimeStatus.FLAG_GREY_ZONE,
        reason=reason,
        options=(Regime.IEA_65B, Regime.BSA_63),
    )


# ══════════════════════════════════════════════════════════════
# 5. PER-PROCEEDING RULES
# ══════════════════════════════════════════════════════════════


def _decide_institution(facts: MatterFacts, noun: str) -> RegimeResult:
    """Rule 4 — civil suit or standalone petition, on its institution date."""
    if facts.institution_date is None:
        return _needs_input("institution date")

    if facts.institution_date <= LAST_IEA_DAY:
        return RegimeResult(
            regime=Regime.IEA_65B,
            status=RegimeStatus.DECIDED,
            reason=(
                f"Evidence Act applies: {noun} instituted "
                f"{_fmt(facts.institution_date)}, pending on {_CUTOFF_LABEL}, "
                f"s.170(2) BSA."
            ),
        )

    return RegimeResult(
        regime=Regime.BSA_63,
        status=RegimeStatus.DECIDED,
        reason=(
            f"BSA applies: {noun} instituted {_fmt(facts.institution_date)}, "
            f"on or after the BSA came into force on {_CUTOFF_LABEL}."
        ),
    )


def _decide_criminal(facts: MatterFacts) -> RegimeResult:
    """
    Rule 5 — criminal case.

    The FIR is checked first: if it postdates commencement then cognizance
    necessarily does too, so no cognizance date is required to decide.
    """
    if facts.fir_date is None:
        return _needs_input("FIR or complaint date")

    if facts.fir_date >= BSA_COMMENCEMENT:
        return RegimeResult(
            regime=Regime.BSA_63,
            status=RegimeStatus.DECIDED,
            reason=(
                f"BSA applies: FIR/complaint dated {_fmt(facts.fir_date)}, "
                f"on or after {_CUTOFF_LABEL}."
            ),
        )

    # FIR predates commencement — the answer turns on cognizance.
    if facts.cognizance_date is None:
        return _needs_input(
            "date of cognizance",
            note=(
                f"Cannot determine the regime: FIR/complaint dated "
                f"{_fmt(facts.fir_date)} predates {_CUTOFF_LABEL}, so the "
                f"date the court took cognizance decides it. That date was "
                f"not supplied."
            ),
        )

    if facts.cognizance_date <= LAST_IEA_DAY:
        return RegimeResult(
            regime=Regime.IEA_65B,
            status=RegimeStatus.DECIDED,
            reason=(
                f"Evidence Act applies: cognizance taken "
                f"{_fmt(facts.cognizance_date)}, proceeding pending on "
                f"{_CUTOFF_LABEL}, s.170(2) BSA."
            ),
        )

    return _grey_zone(
        f"Grey zone: FIR/complaint dated {_fmt(facts.fir_date)} predates "
        f"{_CUTOFF_LABEL}, but cognizance was taken "
        f"{_fmt(facts.cognizance_date)}, after it. Whether the proceeding "
        f"was pending immediately before commencement is arguable both "
        f"ways. Advocate to decide and record a reason."
    )


def _decide_appeal(facts: MatterFacts) -> RegimeResult:
    """Rule 6 — appeal, on its own filing date then the original's."""
    if facts.appeal_filing_date is None:
        return _needs_input("appeal filing date")

    if facts.appeal_filing_date <= LAST_IEA_DAY:
        return RegimeResult(
            regime=Regime.IEA_65B,
            status=RegimeStatus.DECIDED,
            reason=(
                f"Evidence Act applies: appeal filed "
                f"{_fmt(facts.appeal_filing_date)}, pending on "
                f"{_CUTOFF_LABEL}, s.170(2) BSA."
            ),
        )

    if facts.original_proceeding_date is None:
        return _needs_input(
            "institution date of the original proceeding",
            note=(
                f"Cannot determine the regime: appeal filed "
                f"{_fmt(facts.appeal_filing_date)}, after {_CUTOFF_LABEL}, so "
                f"the institution date of the original proceeding decides it. "
                f"That date was not supplied."
            ),
        )

    if facts.original_proceeding_date >= BSA_COMMENCEMENT:
        return RegimeResult(
            regime=Regime.BSA_63,
            status=RegimeStatus.DECIDED,
            reason=(
                f"BSA applies: original proceeding instituted "
                f"{_fmt(facts.original_proceeding_date)} and appeal filed "
                f"{_fmt(facts.appeal_filing_date)}, both on or after "
                f"{_CUTOFF_LABEL}."
            ),
        )

    return _grey_zone(
        f"Grey zone: original proceeding instituted "
        f"{_fmt(facts.original_proceeding_date)}, before {_CUTOFF_LABEL}, but "
        f"the appeal was filed {_fmt(facts.appeal_filing_date)}, after it. "
        f"Whether the appeal continues the original proceeding for s.170(2) "
        f"purposes is arguable both ways. Advocate to decide and record a "
        f"reason."
    )


def _decide_application(facts: MatterFacts) -> RegimeResult:
    """
    An application takes the regime of the proceeding it sits inside.

    The application's own filing date is never used — checklist rule 3.
    """
    if facts.parent_proceeding_type is None:
        return _needs_input(
            "type of the parent proceeding",
            note=(
                "Cannot determine the regime: an application takes the regime "
                "of the proceeding it is filed in, and the parent "
                "proceeding's type was not supplied."
            ),
        )

    if facts.parent_proceeding_type not in _VALID_PARENT_TYPES:
        return _needs_input(
            "type of the parent proceeding",
            note=(
                f"Cannot determine the regime: the parent proceeding is "
                f"recorded as "
                f"'{PROCEEDING_TYPE_LABELS.get(facts.parent_proceeding_type, facts.parent_proceeding_type)}', "
                f"which this tool does not decide. Advocate to decide."
            ),
        )

    # Re-run against the parent, carrying the parent's dates across.
    parent = dataclasses.replace(
        facts,
        proceeding_type=facts.parent_proceeding_type,
        parent_proceeding_type=None,
        application_filing_date=None,
        original_device_produced=False,
    )
    result = _determine_by_type(parent)

    suffix = (
        " Determined from the parent proceeding; the application's own "
        "filing date is not relevant."
    )
    return dataclasses.replace(result, reason=result.reason + suffix)


def _determine_by_type(facts: MatterFacts) -> RegimeResult:
    """Dispatch on proceeding type, ignoring the original-device question."""
    if facts.proceeding_type in _INSTITUTION_TYPES:
        noun = (
            "suit"
            if facts.proceeding_type == ProceedingType.CIVIL_SUIT
            else "petition"
        )
        return _decide_institution(facts, noun)

    if facts.proceeding_type == ProceedingType.CRIMINAL_CASE:
        return _decide_criminal(facts)

    if facts.proceeding_type == ProceedingType.APPEAL:
        return _decide_appeal(facts)

    if facts.proceeding_type == ProceedingType.APPLICATION:
        return _decide_application(facts)

    # Unknown string — treat as undecidable rather than assume anything.
    return _needs_input(
        "a recognised proceeding type",
        note=(
            f"Cannot determine the regime: proceeding type "
            f"'{facts.proceeding_type}' is not recognised."
        ),
    )


# ══════════════════════════════════════════════════════════════
# 6. THE PUBLIC FUNCTION
# ══════════════════════════════════════════════════════════════

_ORIGINAL_DEVICE_NOTE = (
    " The original device is being produced, so a certificate may not be "
    "required at all. Under the Evidence Act, Arjun Panditrao Khotkar v. "
    "Kailash Kushanrao Gorantyal (2020) holds that no certificate is needed "
    "where the original is produced. The position under the BSA is less "
    "settled. Advocate to decide; a certificate can still be generated, and "
    "that decision is logged."
)


def determine_regime(facts: MatterFacts) -> RegimeResult:
    """
    Decide whether the Evidence Act 1872 or the BSA 2023 governs.

    Status precedence, highest first:

      1. FLAG_NEEDS_INPUT       — a required fact is missing, or the forum
                                  is one this tool does not decide
      2. FLAG_GREY_ZONE         — the position is genuinely arguable
      3. FLAG_ORIGINAL_DEVICE   — decidable, but the original device is
                                  being produced so a certificate may not
                                  be needed
      4. DECIDED

    Needs-input and grey-zone outrank the original-device flag because
    you cannot sensibly say "a certificate under regime X may be
    unnecessary" while regime X is still unknown or disputed. Where the
    original device is produced but the regime is unresolved, the device
    note is appended to the reason instead.

    Parameters
    ----------
    facts : MatterFacts

    Returns
    -------
    RegimeResult
        ``reason`` is for the advocate's screen only. It must never be
        rendered onto a certificate or a hash report.
    """
    # Rule 2 — forums outside both Acts.
    if facts.proceeding_type in _OUT_OF_SCOPE_TYPES:
        label = PROCEEDING_TYPE_LABELS.get(
            facts.proceeding_type, facts.proceeding_type
        )
        result = _needs_input(
            "a forum this tool can decide",
            note=(
                f"Not determined: {label.lower()}. Neither Act applies to "
                f"proceedings before an arbitrator, and tribunals vary. "
                f"Advocate to decide."
            ),
        )
        if facts.original_device_produced:
            result = dataclasses.replace(
                result, reason=result.reason + _ORIGINAL_DEVICE_NOTE
            )
        return result

    result = _determine_by_type(facts)

    # Rule 7 — the original device is being produced.
    if facts.original_device_produced:
        if result.status == RegimeStatus.DECIDED:
            return dataclasses.replace(
                result,
                status=RegimeStatus.FLAG_ORIGINAL_DEVICE,
                reason=result.reason + _ORIGINAL_DEVICE_NOTE,
            )
        # Unresolved regime: keep the stronger flag, note the device.
        return dataclasses.replace(
            result, reason=result.reason + _ORIGINAL_DEVICE_NOTE
        )

    return result
