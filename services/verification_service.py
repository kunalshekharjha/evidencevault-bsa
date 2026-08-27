"""
EvidenceVault BSA — Integrity Verification Service.

Computing a hash at intake proves nothing on its own. The value arrives
later, when someone produces a file and says "this is the one from the
case" — and you can answer whether it is.

Two questions this answers:

  1. Is the file we stored still the file we registered?
     ``verify_stored_file`` re-reads it from disk and compares. Catches
     disk corruption, a botched restore, or interference with the vault.

  2. Is this file the one we hold?
     ``identify_file`` hashes an arbitrary file and looks for it across
     every record. Answers "have we seen this before" without needing to
     know which record to look at.

ALL THREE ALGORITHMS ARE CHECKED
A partial match is more alarming than no match at all. If SHA-256 agrees
but MD5 does not, the file is not the problem — the record is, or the
comparison is being fed something unexpected. Reporting per algorithm
makes that visible instead of hiding it behind a single boolean.

EVERY VERIFICATION IS LOGGED
A verification nobody recorded is a reassurance. Written into the chain
of custody with a date and a name, it is evidence that the file was
intact on that date.
"""

from __future__ import annotations

import dataclasses
from pathlib import Path
from typing import Dict, List, Optional

from sqlalchemy.orm import Session

from config.settings import (
    COC_EVENT_VERIFICATION,
    COC_EVENT_VERIFICATION_FAILED,
)
from database.models import EvidenceRecord
from services.coc_service import create_coc_event
from services.hash_service import calculate_hashes


@dataclasses.dataclass
class VerificationResult:
    """Outcome of comparing a file against a registered record."""

    evidence_id: str
    evidence_number: Optional[str]
    file_name: str

    # algorithm -> (expected, actual, matched)
    comparisons: Dict[str, tuple]

    file_found: bool = True
    error: Optional[str] = None

    @property
    def matched(self) -> bool:
        """True only when every algorithm agrees."""
        return (
            self.file_found
            and self.error is None
            and bool(self.comparisons)
            and all(c[2] for c in self.comparisons.values())
        )

    @property
    def partial(self) -> bool:
        """
        Some algorithms agree and others do not.

        This should be impossible for an honest file. It means the
        stored record is inconsistent, and it deserves louder handling
        than a plain mismatch.
        """
        if not self.comparisons:
            return False
        results = [c[2] for c in self.comparisons.values()]
        return any(results) and not all(results)

    @property
    def mismatched_algorithms(self) -> List[str]:
        return [a for a, c in self.comparisons.items() if not c[2]]

    @property
    def verdict(self) -> str:
        if self.error:
            return "error"
        if not self.file_found:
            return "missing"
        if self.matched:
            return "match"
        if self.partial:
            return "inconsistent"
        return "mismatch"

    @property
    def summary(self) -> str:
        """One line, suitable for a custody log entry."""
        if self.error:
            return f"Verification could not be completed: {self.error}"
        if not self.file_found:
            return (
                "The stored file is missing from disk. The record exists "
                "but the evidence it refers to cannot be read."
            )
        if self.matched:
            return (
                "File matches the registered hashes on all "
                f"{len(self.comparisons)} algorithms. Unaltered since intake."
            )
        if self.partial:
            return (
                "INCONSISTENT — "
                f"{', '.join(self.mismatched_algorithms)} did not match while "
                "others did. The stored record is internally inconsistent and "
                "should not be relied on until investigated."
            )
        return (
            "FILE DOES NOT MATCH. The content differs from what was "
            "registered at intake."
        )


def _compare(
    actual: Dict[str, str], evidence: EvidenceRecord
) -> Dict[str, tuple]:
    """Build the per-algorithm comparison against the stored record."""
    expected = {
        "SHA-256": evidence.sha256_hash,
        "SHA-1": evidence.sha1_hash,
        "MD5": evidence.md5_hash,
    }
    comparisons: Dict[str, tuple] = {}
    for algorithm, expected_value in expected.items():
        if not expected_value:
            continue
        actual_value = actual.get(algorithm, "")
        comparisons[algorithm] = (
            expected_value,
            actual_value,
            actual_value.lower() == expected_value.lower(),
        )
    return comparisons


def verify_bytes(
    file_data: bytes,
    evidence: EvidenceRecord,
) -> VerificationResult:
    """Compare arbitrary file content against one registered record."""
    return VerificationResult(
        evidence_id=evidence.id,
        evidence_number=evidence.evidence_number,
        file_name=evidence.file_name,
        comparisons=_compare(calculate_hashes(file_data), evidence),
    )


def verify_stored_file(
    evidence: EvidenceRecord,
    session: Optional[Session] = None,
    verified_by: Optional[str] = None,
) -> VerificationResult:
    """
    Re-read the stored file from disk and check it against its record.

    When a session is given the outcome is written into the chain of
    custody — including a failure. A verification that only gets logged
    when it passes is not an audit trail.
    """
    if not evidence.stored_path:
        result = VerificationResult(
            evidence_id=evidence.id,
            evidence_number=evidence.evidence_number,
            file_name=evidence.file_name,
            comparisons={},
            file_found=False,
        )
    else:
        path = Path(evidence.stored_path)
        if not path.exists():
            result = VerificationResult(
                evidence_id=evidence.id,
                evidence_number=evidence.evidence_number,
                file_name=evidence.file_name,
                comparisons={},
                file_found=False,
            )
        else:
            try:
                result = verify_bytes(path.read_bytes(), evidence)
            except OSError as exc:
                result = VerificationResult(
                    evidence_id=evidence.id,
                    evidence_number=evidence.evidence_number,
                    file_name=evidence.file_name,
                    comparisons={},
                    error=str(exc),
                )

    if session is not None:
        log_verification(result, session, verified_by)

    return result


def log_verification(
    result: VerificationResult,
    session: Session,
    verified_by: Optional[str] = None,
) -> None:
    """Write a verification outcome into the chain of custody."""
    create_coc_event(
        evidence_id=result.evidence_id,
        event_type=(
            COC_EVENT_VERIFICATION if result.matched
            else COC_EVENT_VERIFICATION_FAILED
        ),
        session=session,
        person_handling=verified_by,
        remarks=(
            f"Integrity check [{result.verdict.upper()}]. {result.summary}"
        ),
    )
    session.flush()


def identify_file(
    file_data: bytes,
    session: Session,
) -> List[VerificationResult]:
    """
    Find every registered record whose hashes match this file.

    Answers "do we already hold this?" without needing to know which
    record to compare against. An empty list means the file is not in
    the vault — which is itself worth knowing when someone hands you a
    document claiming it came from the case.
    """
    actual = calculate_hashes(file_data)
    sha256 = actual["SHA-256"]

    candidates = (
        session.query(EvidenceRecord)
        .filter(EvidenceRecord.sha256_hash == sha256)
        .all()
    )

    return [
        VerificationResult(
            evidence_id=record.id,
            evidence_number=record.evidence_number,
            file_name=record.file_name,
            comparisons=_compare(actual, record),
        )
        for record in candidates
    ]


def verify_all_stored(session: Session) -> List[VerificationResult]:
    """
    Sweep every record in the vault.

    Nothing is logged — a bulk sweep would flood the custody log of
    every item. Use it to find problems, then verify the affected
    records individually so that check is recorded against them.
    """
    return [
        verify_stored_file(record)
        for record in session.query(EvidenceRecord).all()
    ]
