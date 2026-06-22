"""
EvidenceVault BSA — Chain of Custody Service.

Handles logging and retrieving chain of custody events for electronic evidence.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from database.models import ChainOfCustodyEvent


def create_coc_event(
    evidence_id: str,
    event_type: str,
    session: Session,
    timestamp: Optional[datetime] = None,
    person_handling: Optional[str] = None,
    from_person: Optional[str] = None,
    to_person: Optional[str] = None,
    storage_location: Optional[str] = None,
    remarks: Optional[str] = None,
) -> ChainOfCustodyEvent:
    """
    Log a new chain of custody event for an evidence record.

    Parameters
    ----------
    evidence_id : str
        ID of the EvidenceRecord.
    event_type : str
        Type of event (e.g., "Intake / Received", "Transfer").
    session : Session
        Active database session.
    timestamp : datetime, optional
        When the event occurred. Defaults to now (UTC).
    person_handling : str, optional
        Person handling the evidence during this event.
    from_person : str, optional
        Person handing over the evidence.
    to_person : str, optional
        Person receiving the evidence.
    storage_location : str, optional
        Where the evidence is stored after this event.
    remarks : str, optional
        Any additional remarks.

    Returns
    -------
    ChainOfCustodyEvent
        The created event record.
    """
    event = ChainOfCustodyEvent(
        evidence_id=evidence_id,
        event_type=event_type,
        timestamp=timestamp or datetime.now(timezone.utc),
        person_handling=person_handling,
        from_person=from_person,
        to_person=to_person,
        storage_location=storage_location,
        remarks=remarks,
    )
    session.add(event)
    session.flush()
    return event


def get_coc_timeline(evidence_id: str, session: Session) -> List[ChainOfCustodyEvent]:
    """
    Retrieve the chronological timeline of chain of custody events.

    Parameters
    ----------
    evidence_id : str
        ID of the EvidenceRecord.
    session : Session
        Active database session.

    Returns
    -------
    List[ChainOfCustodyEvent]
        Chronologically ordered list of events.
    """
    return (
        session.query(ChainOfCustodyEvent)
        .filter_by(evidence_id=evidence_id)
        .order_by(ChainOfCustodyEvent.timestamp.asc())
        .all()
    )


def delete_coc_event(event_id: str, session: Session) -> bool:
    """Delete a single chain of custody event."""
    event = session.query(ChainOfCustodyEvent).filter_by(id=event_id).first()
    if event is None:
        return False
    session.delete(event)
    session.flush()
    return True
