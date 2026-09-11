"""
EvidenceVault BSA — Regime determination for a stored matter.

This is the database-facing half of P0-1. The legal logic itself lives in
``services.regime_service`` and is kept free of any I/O so it can be
reasoned about and tested on its own; this module reads the facts off a
Case, calls that pure function, applies any decision the advocate has
recorded, and appends to the decision log.

WHY THE RESULT IS NOT CACHED
────────────────────────────
The determination is recomputed from the stored dates every time it is
needed rather than written back to the Case. A cached regime would
silently go stale the moment someone corrected an institution date, and a
stale regime means the wrong certificate template. Computing is cheap;
being wrong in court is not.

WHAT IS STORED
──────────────
Only the facts, and the advocate's decisions. ``regime_override`` on the
Case is the current effective decision; ``regime_decisions`` is the
append-only history of how it got there.
"""

from __future__ import annotations

from datetime import date, datetime, timezone
from typing import List, Optional

from sqlalchemy.orm import Session

from database.models import Case, RegimeDecision
from services.regime_service import (
    MatterFacts,
    Regime,
    RegimeResult,
    RegimeStatus,
    determine_regime,
)

# ── Decision log actions ──
ACTION_COMPUTED = "COMPUTED"
ACTION_GREY_ZONE_CHOICE = "GREY_ZONE_CHOICE"
ACTION_OVERRIDE = "OVERRIDE"
ACTION_GENERATE_ANYWAY = "GENERATE_ANYWAY"

VALID_REGIMES = (Regime.IEA_65B, Regime.BSA_63)


def _as_date(value) -> Optional[date]:
    """Columns are DateTime; the rules work in whole days."""
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return None


def facts_from_case(case: Case) -> MatterFacts:
    """Read the regime-relevant facts off a stored Case."""
    return MatterFacts(
        proceeding_type=case.proceeding_type or "",
        institution_date=_as_date(case.institution_date),
        fir_date=_as_date(case.fir_date),
        cognizance_date=_as_date(case.cognizance_date),
        appeal_filing_date=_as_date(case.appeal_filing_date),
        original_proceeding_date=_as_date(case.original_proceeding_date),
        parent_proceeding_type=case.parent_proceeding_type,
        application_filing_date=_as_date(case.application_filing_date),
        original_device_produced=bool(case.original_device_produced),
    )


def computed_regime(case: Case) -> RegimeResult:
    """The deterministic result, before any human decision is applied."""
    return determine_regime(facts_from_case(case))


def effective_regime(case: Case) -> RegimeResult:
    """
    The regime that actually governs this matter right now.

    If the advocate has recorded a decision — resolving a grey zone or
    overriding the computed result — that decision governs, and the reason
    they gave is carried through so the screen can show both what the tool
    computed and what the human chose instead.
    """
    computed = computed_regime(case)

    if not case.regime_override:
        return computed

    who = case.regime_override_by or "advocate"
    given = (case.regime_override_reason or "").strip()

    return RegimeResult(
        regime=case.regime_override,
        status=RegimeStatus.DECIDED,
        reason=(
            f"{case.regime_override} applied by {who}. "
            f"Reason given: {given} "
            f"(Tool computed: {computed.status}"
            + (f" / {computed.regime}" if computed.regime else "")
            + f". {computed.reason})"
        ),
    )


# ══════════════════════════════════════════════════════════════
# Decision log — append only
# ══════════════════════════════════════════════════════════════


def _append(
    session: Session,
    case: Case,
    action: str,
    computed: RegimeResult,
    chosen_regime: Optional[str],
    reason: Optional[str],
    decided_by: Optional[str],
) -> RegimeDecision:
    entry = RegimeDecision(
        case_id=case.id,
        action=action,
        computed_regime=computed.regime,
        computed_status=computed.status,
        computed_reason=computed.reason,
        chosen_regime=chosen_regime,
        reason=reason,
        decided_by=decided_by,
    )
    session.add(entry)
    session.flush()
    return entry


def _require_reason(reason: Optional[str]) -> str:
    """
    A written reason is mandatory for every human decision.

    Rules 8 and 9 both require one. Refusing blank input here rather than
    in the UI means the rule holds however the function is called.
    """
    cleaned = (reason or "").strip()
    if not cleaned:
        raise ValueError(
            "A written reason is required and cannot be blank. The decision "
            "and its reason are recorded in the matter's audit trail."
        )
    return cleaned


def _require_regime(regime: str) -> str:
    if regime not in VALID_REGIMES:
        raise ValueError(
            f"Regime must be one of {VALID_REGIMES}, got {regime!r}."
        )
    return regime


def resolve_grey_zone(
    case: Case,
    chosen_regime: str,
    reason: str,
    decided_by: str,
    session: Session,
) -> RegimeDecision:
    """
    Record the advocate's choice where the position was genuinely arguable.

    Raises
    ------
    ValueError
        If the matter is not in a grey zone, the regime is not one of the
        two options, or no reason was given.
    """
    computed = computed_regime(case)
    if computed.status != RegimeStatus.FLAG_GREY_ZONE:
        raise ValueError(
            f"This matter is not in a grey zone (status "
            f"{computed.status}). Use override_regime() to depart from a "
            f"computed result."
        )

    _require_regime(chosen_regime)
    cleaned = _require_reason(reason)

    case.regime_override = chosen_regime
    case.regime_override_reason = cleaned
    case.regime_override_by = decided_by
    case.regime_override_at = datetime.now(timezone.utc)

    entry = _append(
        session, case, ACTION_GREY_ZONE_CHOICE,
        computed, chosen_regime, cleaned, decided_by,
    )
    session.flush()
    return entry


def override_regime(
    case: Case,
    chosen_regime: str,
    reason: str,
    decided_by: str,
    session: Session,
) -> RegimeDecision:
    """
    Record an advocate overriding the computed result (rule 9).

    The computed result is preserved in the log entry, so the record shows
    what the tool said as well as what was done instead.
    """
    _require_regime(chosen_regime)
    cleaned = _require_reason(reason)
    computed = computed_regime(case)

    case.regime_override = chosen_regime
    case.regime_override_reason = cleaned
    case.regime_override_by = decided_by
    case.regime_override_at = datetime.now(timezone.utc)

    entry = _append(
        session, case, ACTION_OVERRIDE,
        computed, chosen_regime, cleaned, decided_by,
    )
    session.flush()
    return entry


def clear_override(
    case: Case,
    reason: str,
    decided_by: str,
    session: Session,
) -> RegimeDecision:
    """
    Withdraw a recorded decision and fall back to the computed result.

    This is not a delete: the withdrawal is itself appended to the log.
    """
    cleaned = _require_reason(reason)
    computed = computed_regime(case)

    case.regime_override = None
    case.regime_override_reason = None
    case.regime_override_by = None
    case.regime_override_at = None

    entry = _append(
        session, case, ACTION_OVERRIDE,
        computed, None, f"Override withdrawn. {cleaned}", decided_by,
    )
    session.flush()
    return entry


def log_generate_anyway(
    case: Case,
    reason: str,
    decided_by: str,
    session: Session,
) -> RegimeDecision:
    """
    Record a decision to generate a certificate even though the original
    device is being produced (rule 7).

    The tool does not block this. Whether a certificate is needed where
    the original is produced is a question for the advocate — under the
    Evidence Act, Arjun Panditrao Khotkar (2020) says it is not; under the
    BSA the position is less settled. What the tool does is make sure the
    decision is recorded.
    """
    cleaned = _require_reason(reason)
    computed = computed_regime(case)

    return _append(
        session, case, ACTION_GENERATE_ANYWAY,
        computed, computed.regime, cleaned, decided_by,
    )


def get_decisions(case_id: str, session: Session) -> List[RegimeDecision]:
    """Every decision recorded for a matter, oldest first."""
    return (
        session.query(RegimeDecision)
        .filter_by(case_id=case_id)
        .order_by(RegimeDecision.decided_at.asc())
        .all()
    )


def certificate_is_blocked(case: Case) -> Optional[str]:
    """
    Return a reason a certificate should not be auto-generated yet, or
    ``None`` if it may proceed.

    This gates *automatic* generation only. The advocate can still choose
    to generate, via ``log_generate_anyway``.
    """
    result = effective_regime(case)

    if result.status == RegimeStatus.FLAG_NEEDS_INPUT:
        return (
            "The governing statute has not been determined yet. "
            + result.reason
        )
    if result.status == RegimeStatus.FLAG_GREY_ZONE:
        return (
            "The governing statute is arguable both ways and has not been "
            "settled. An advocate must choose, with a written reason, "
            "before a certificate is generated."
        )
    if result.status == RegimeStatus.FLAG_ORIGINAL_DEVICE:
        return (
            "The original device is being produced, so a certificate may "
            "not be required. Confirm and record a reason to generate one "
            "anyway."
        )
    return None
