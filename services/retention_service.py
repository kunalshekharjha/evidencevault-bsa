"""
EvidenceVault BSA — Retention & Legal Hold Service.

WHY THIS IS NOT AN "ERASE MY DATA" BUTTON
──────────────────────────────────────────
s. 8(7) DPDP Act 2023 requires a Data Fiduciary to erase personal data
once consent is withdrawn or the purpose is served. Applied literally to
an evidence vault it would be a machine for destroying material that is
subject to litigation, which is spoliation.

It does not apply literally, because s. 17(1)(a)-(c) exempts processing
necessary for enforcing a legal right or claim, for the functions of a
court or tribunal, and for the investigation or prosecution of an
offence. The evidence held here sits inside that exemption for as long
as the matter — or an appeal from it — is live.

What survives the exemption is s. 8(1) accountability and s. 8(5)
security safeguards. So the obligation this module discharges is not
"delete on request". It is: know what you hold, know why you are still
holding it, know when that reason expires, and be able to show that the
destruction was deliberate rather than accidental.

THE MODEL
─────────
  matter_status  active → closed → disposed
  legal_hold     defaults ON, must be lifted by a named person
  clock          starts at closed_at, never while the matter is active

A case becomes purgeable only when all three line up: the matter is
disposed, the hold is lifted, and the retention period has run. Until
then ``purge_case`` refuses and says which of the three is missing.
"""

from __future__ import annotations

import dataclasses
import shutil
from datetime import datetime, timedelta, timezone
from typing import List, Optional

from sqlalchemy.orm import Session

from config.settings import (
    DEFAULT_RETENTION_YEARS,
    LEGAL_HOLD_DEFAULT_REASON,
    MATTER_STATUS_ACTIVE,
    MATTER_STATUS_CLOSED,
    MATTER_STATUS_DISPOSED,
    UPLOAD_DIR,
)
from database.models import (
    Case,
    CertificateRecord,
    ChainOfCustodyEvent,
    EvidenceRecord,
    RetentionTombstone,
)


class PurgeBlockedError(RuntimeError):
    """
    Raised when a purge is attempted before it is lawful to destroy.

    Carries every reason at once, so the caller learns the full picture
    instead of clearing one blocker and discovering the next.
    """

    def __init__(self, reasons: List[str]):
        self.reasons = reasons
        super().__init__("Purge blocked — " + "; ".join(reasons))


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _aware(value: Optional[datetime]) -> Optional[datetime]:
    """Treat a naive timestamp from SQLite as UTC."""
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


# ══════════════════════════════════════════════
# ASSESSMENT
# ══════════════════════════════════════════════


@dataclasses.dataclass
class RetentionStatus:
    """Where a case stands against its retention policy."""

    case_id: str
    case_number: str
    matter_status: str
    legal_hold: bool
    legal_hold_reason: Optional[str]
    closed_at: Optional[datetime]
    retention_years: int
    due_at: Optional[datetime]
    blockers: List[str]

    @property
    def is_purgeable(self) -> bool:
        return not self.blockers

    @property
    def days_remaining(self) -> Optional[int]:
        """Days until the retention period runs, or None if not started."""
        if self.due_at is None:
            return None
        return (self.due_at - _utcnow()).days

    @property
    def summary(self) -> str:
        if self.is_purgeable:
            return "Retention period has run and the hold is lifted."
        if self.matter_status == MATTER_STATUS_ACTIVE:
            return "Matter is live — the retention clock has not started."
        remaining = self.days_remaining
        if self.legal_hold:
            return "Under legal hold — evidence must be preserved."
        if remaining is not None and remaining > 0:
            return f"Retention period runs for a further {remaining} day(s)."
        return "Not yet eligible for destruction."


def retention_years_for(case: Case) -> int:
    """The case's own period, or the configured default."""
    return case.retention_years or DEFAULT_RETENTION_YEARS


def retention_due_at(case: Case) -> Optional[datetime]:
    """
    When the retention period expires, or ``None`` while the matter is
    still live — the clock does not run on an open matter.
    """
    closed = _aware(case.closed_at)
    if closed is None or case.matter_status == MATTER_STATUS_ACTIVE:
        return None
    return closed + timedelta(days=365 * retention_years_for(case))


def assess_case(case: Case) -> RetentionStatus:
    """Evaluate one case against the retention policy."""
    blockers: List[str] = []
    due = retention_due_at(case)

    if case.matter_status != MATTER_STATUS_DISPOSED:
        blockers.append(
            f"matter status is '{case.matter_status}' — destruction is only "
            f"considered once the matter is '{MATTER_STATUS_DISPOSED}' "
            f"(finally decided, no proceeding pending)"
        )

    if case.legal_hold:
        reason = case.legal_hold_reason or LEGAL_HOLD_DEFAULT_REASON
        blockers.append(f"legal hold is in force — {reason}")

    if due is None:
        blockers.append(
            "the retention clock has not started — the matter has no "
            "closure date recorded"
        )
    elif due > _utcnow():
        blockers.append(
            f"retention period runs until {due.strftime('%d %b %Y')} "
            f"({retention_years_for(case)} years from closure)"
        )

    return RetentionStatus(
        case_id=case.id,
        case_number=case.case_number,
        matter_status=case.matter_status,
        legal_hold=bool(case.legal_hold),
        legal_hold_reason=case.legal_hold_reason,
        closed_at=_aware(case.closed_at),
        retention_years=retention_years_for(case),
        due_at=due,
        blockers=blockers,
    )


def assess_all(session: Session) -> List[RetentionStatus]:
    """Assess every case, most urgent first."""
    statuses = [assess_case(c) for c in session.query(Case).all()]
    return sorted(
        statuses,
        key=lambda s: (not s.is_purgeable, s.days_remaining is None, s.days_remaining or 0),
    )


# ══════════════════════════════════════════════
# LIFECYCLE TRANSITIONS
# ══════════════════════════════════════════════


def set_matter_status(
    case: Case,
    status: str,
    session: Session,
) -> Case:
    """
    Move a matter through its lifecycle.

    Closing stamps the closure date, which is what starts the retention
    clock. Reopening clears it — a matter that goes live again is back
    under hold, and its clock starts afresh whenever it next closes.
    """
    if status not in (
        MATTER_STATUS_ACTIVE,
        MATTER_STATUS_CLOSED,
        MATTER_STATUS_DISPOSED,
    ):
        raise ValueError(f"Unknown matter status '{status}'.")

    case.matter_status = status

    if status == MATTER_STATUS_ACTIVE:
        case.closed_at = None
        case.legal_hold = True
        case.legal_hold_reason = LEGAL_HOLD_DEFAULT_REASON
    elif case.closed_at is None:
        case.closed_at = _utcnow()

    session.flush()
    return case


def set_legal_hold(
    case: Case,
    hold: bool,
    session: Session,
    reason: Optional[str] = None,
    lifted_by: Optional[str] = None,
) -> Case:
    """
    Place or lift a legal hold.

    Lifting requires a named person and a reason. It is the step that
    makes destruction possible, so it should not be attributable to
    nobody.
    """
    if not hold:
        if not (lifted_by or "").strip():
            raise ValueError("Lifting a legal hold requires a named person.")
        if not (reason or "").strip():
            raise ValueError("Lifting a legal hold requires a reason.")
        case.legal_hold = False
        case.legal_hold_reason = (
            f"Lifted by {lifted_by.strip()} on "
            f"{_utcnow().strftime('%d %b %Y')}: {reason.strip()}"
        )
    else:
        case.legal_hold = True
        case.legal_hold_reason = (reason or "").strip() or LEGAL_HOLD_DEFAULT_REASON

    session.flush()
    return case


# ══════════════════════════════════════════════
# PURGE
# ══════════════════════════════════════════════


def purge_case(
    case_id: str,
    session: Session,
    purged_by: str,
    reason: str,
    force: bool = False,
) -> RetentionTombstone:
    """
    Destroy a case, its evidence records and the files on disk, leaving
    a tombstone behind.

    Refuses unless the case is eligible. ``force`` exists for a court
    order to destroy earlier than policy would allow — it still writes
    the tombstone, and the tombstone records that the gate was forced.

    Raises
    ------
    PurgeBlockedError
        If the case is not eligible and ``force`` is not set.
    ValueError
        If the case does not exist, or no purger is named.
    """
    if not (purged_by or "").strip():
        raise ValueError("A purge must be attributable to a named person.")

    case = session.get(Case, case_id)
    if case is None:
        raise ValueError(f"Case {case_id} not found.")

    status = assess_case(case)
    if status.blockers and not force:
        raise PurgeBlockedError(status.blockers)

    evidence = (
        session.query(EvidenceRecord).filter_by(case_id=case.id).all()
    )
    evidence_ids = [e.id for e in evidence]

    coc_count = (
        session.query(ChainOfCustodyEvent)
        .filter(ChainOfCustodyEvent.evidence_id.in_(evidence_ids))
        .count()
        if evidence_ids else 0
    )
    cert_count = (
        session.query(CertificateRecord)
        .filter(CertificateRecord.evidence_id.in_(evidence_ids))
        .count()
        if evidence_ids else 0
    )

    # ── The tombstone is written before anything is destroyed ──
    note = reason.strip() if reason else ""
    if force and status.blockers:
        note = (
            f"{note} [GATE FORCED — the following were outstanding: "
            f"{'; '.join(status.blockers)}]"
        ).strip()

    tombstone = RetentionTombstone(
        case_number=case.case_number,
        matter_type=case.matter_type,
        evidence_count=len(evidence),
        certificate_count=cert_count,
        coc_event_count=coc_count,
        evidence_hashes="\n".join(e.sha256_hash for e in evidence) or None,
        case_opened_at=_aware(case.created_at),
        matter_closed_at=status.closed_at,
        retention_due_at=status.due_at,
        purged_at=_utcnow(),
        purged_by=purged_by.strip(),
        purge_reason=note or None,
    )
    session.add(tombstone)
    session.flush()

    # ── Then the files, then the rows ──
    for eid in evidence_ids:
        stored_dir = UPLOAD_DIR / eid
        if stored_dir.exists():
            shutil.rmtree(stored_dir, ignore_errors=True)

    # Cascades take the evidence, certificates, custody events and
    # copilot drafts with the case.
    session.delete(case)
    session.flush()

    return tombstone


def get_tombstones(session: Session) -> List[RetentionTombstone]:
    """Every purge this installation has performed, newest first."""
    return (
        session.query(RetentionTombstone)
        .order_by(RetentionTombstone.purged_at.desc())
        .all()
    )
