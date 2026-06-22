"""
EvidenceVault BSA — Case Management Service.

Provides CRUD operations for legal cases, including
auto-generation of case numbers.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy import or_
from sqlalchemy.orm import Session

from database.models import Case


def generate_case_number(session: Session) -> str:
    """
    Create a unique case number in the format ``CASE-YYYY-NNNN``.
    """
    year = datetime.now(timezone.utc).year
    prefix = f"CASE-{year}-"

    last = (
        session.query(Case)
        .filter(Case.case_number.like(f"{prefix}%"))
        .order_by(Case.case_number.desc())
        .first()
    )

    if last:
        try:
            last_seq = int(last.case_number.split("-")[-1])
            next_seq = last_seq + 1
        except (ValueError, IndexError):
            next_seq = 1
    else:
        next_seq = 1

    return f"{prefix}{next_seq:04d}"


def create_case(
    form_data: Dict[str, Any],
    session: Session,
) -> Case:
    """
    Create a new case from form data.

    Parameters
    ----------
    form_data : dict
        Keys: case_name, matter_type, client_name, opposing_party,
        advocate_name, case_description.  case_number is optional
        (auto-generated if not provided).
    session : Session

    Returns
    -------
    Case
    """
    case_number = form_data.get("case_number", "").strip()
    if not case_number:
        case_number = generate_case_number(session)

    case_name = form_data.get("case_name", "").strip()
    if not case_name:
        raise ValueError("Case Name is required.")

    case = Case(
        case_number=case_number,
        case_name=case_name,
        matter_type=form_data.get("matter_type", "").strip() or None,
        client_name=form_data.get("client_name", "").strip() or None,
        opposing_party=form_data.get("opposing_party", "").strip() or None,
        advocate_name=form_data.get("advocate_name", "").strip() or None,
        case_description=form_data.get("case_description", "").strip() or None,
    )
    session.add(case)
    session.flush()
    return case


def get_all_cases(session: Session) -> List[Case]:
    """Fetch all cases ordered by creation date (newest first)."""
    return session.query(Case).order_by(Case.created_at.desc()).all()


def get_case_by_id(case_id: str, session: Session) -> Optional[Case]:
    """Get a single case by ID."""
    return session.query(Case).filter_by(id=case_id).first()


def search_cases(query_str: str, session: Session) -> List[Case]:
    """Search cases by name, number, client, or advocate."""
    pattern = f"%{query_str}%"
    return (
        session.query(Case)
        .filter(
            or_(
                Case.case_name.ilike(pattern),
                Case.case_number.ilike(pattern),
                Case.client_name.ilike(pattern),
                Case.advocate_name.ilike(pattern),
                Case.opposing_party.ilike(pattern),
            )
        )
        .order_by(Case.created_at.desc())
        .all()
    )


def update_case(
    case_id: str,
    updates: Dict[str, Any],
    session: Session,
) -> Optional[Case]:
    """Update selected fields on a case."""
    case = get_case_by_id(case_id, session)
    if case is None:
        return None

    allowed = {
        "case_name",
        "case_number",
        "matter_type",
        "client_name",
        "opposing_party",
        "advocate_name",
        "case_description",
    }

    for key, value in updates.items():
        if key in allowed:
            setattr(case, key, value if value else None)

    case.updated_at = datetime.now(timezone.utc)
    session.flush()
    return case
