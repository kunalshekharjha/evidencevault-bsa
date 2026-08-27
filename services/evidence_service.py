"""
EvidenceVault BSA — Evidence CRUD Service.

Provides create / read / update / delete / search operations
for evidence records, encapsulating all database interaction
behind a clean service API.
"""

from __future__ import annotations

import json
import shutil
import uuid
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Any, Dict, List, Optional

from sqlalchemy import or_
from sqlalchemy.orm import Session

from config.settings import EVIDENCE_PREFIX, UPLOAD_DIR
from database.models import Case, EvidenceRecord
from services.hash_service import calculate_hashes
from services.metadata_service import extract_metadata, metadata_to_json


def generate_evidence_number(session: Session) -> str:
    """
    Create a unique evidence number in the format ``EV-YYYY-NNNN``.
    """
    year = datetime.now(timezone.utc).year
    prefix = f"{EVIDENCE_PREFIX}-{year}-"

    last = (
        session.query(EvidenceRecord)
        .filter(EvidenceRecord.evidence_number.like(f"{prefix}%"))
        .order_by(EvidenceRecord.evidence_number.desc())
        .first()
    )

    if last and last.evidence_number:
        try:
            last_seq = int(last.evidence_number.split("-")[-1])
            next_seq = last_seq + 1
        except (ValueError, IndexError):
            next_seq = 1
    else:
        next_seq = 1

    return f"{prefix}{next_seq:04d}"



def safe_filename(name: str) -> str:
    """
    Reduce an untrusted filename to a single, harmless path component.

    Directory separators of either flavour are stripped, as are traversal
    segments and control characters, so a name like ``../../evil.txt``
    cannot escape the directory it is written into — whether that is the
    uploads folder on disk or an entry path inside an export ZIP.

    The name is otherwise left alone: it is quoted verbatim in the
    Section 63 certificate as the identity of the electronic record, so
    mangling legitimate characters would put the certificate and the
    bundle out of step.
    """
    # Strip any directory part under both POSIX and Windows rules — an
    # upload named "a/b\c.txt" must not depend on the host OS.
    candidate = PureWindowsPath(PurePosixPath(str(name)).name).name
    candidate = "".join(ch for ch in candidate if ch.isprintable()).strip()

    if not candidate or candidate in (".", ".."):
        return "unnamed_evidence_file"
    return candidate


def create_evidence(
    file_data: bytes,
    filename: str,
    form_data: Dict[str, Any],
    session: Session,
) -> EvidenceRecord:
    """
    Process an uploaded file — hash it, extract metadata, persist
    the file to disk, and create a database record.

    Parameters
    ----------
    file_data : bytes
        Raw file content.
    filename : str
        Original filename.
    form_data : dict
        User-supplied fields including case_id, device info, etc.
    session : Session

    Returns
    -------
    EvidenceRecord
    """
    # 1. Compute hashes
    hashes = calculate_hashes(file_data)

    # 2. Extract metadata
    metadata = extract_metadata(file_data, filename)

    # 3. Generate evidence number
    evidence_number = form_data.get("evidence_number", "").strip()
    if not evidence_number:
        evidence_number = generate_evidence_number(session)

    # 4. Store file on disk under a name that cannot escape the folder
    evidence_id = str(uuid.uuid4())
    stored_dir = UPLOAD_DIR / evidence_id
    stored_dir.mkdir(parents=True, exist_ok=True)
    stored_path = stored_dir / safe_filename(filename)
    stored_path.write_bytes(file_data)

    # 5. Parse date_received
    date_received = form_data.get("date_received")
    if isinstance(date_received, str) and date_received.strip():
        try:
            date_received = datetime.fromisoformat(date_received)
        except ValueError:
            date_received = None

    # 6. Create record
    record = EvidenceRecord(
        id=evidence_id,
        case_id=form_data.get("case_id") or None,
        file_name=filename,
        file_size=len(file_data),
        file_type=metadata.get("mime_type", "application/octet-stream"),
        sha256_hash=hashes["SHA-256"],
        sha1_hash=hashes["SHA-1"],
        md5_hash=hashes["MD5"],
        metadata_json=metadata_to_json(metadata),
        evidence_number=evidence_number,
        description=form_data.get("description", "").strip() or None,
        source_of_evidence=form_data.get("source_of_evidence", "").strip() or None,
        date_received=date_received if date_received else None,
        received_from=form_data.get("received_from", "").strip() or None,
        uploaded_by=form_data.get("uploaded_by", "").strip() or None,
        # Device information
        device_type=form_data.get("device_type", "Other"),
        device_make=form_data.get("device_make", "").strip() or None,
        device_model=form_data.get("device_model", "").strip() or None,
        device_colour=form_data.get("device_colour", "").strip() or None,
        device_serial=form_data.get("device_serial", "").strip() or None,
        device_imei=form_data.get("device_imei", "").strip() or None,
        device_uin=form_data.get("device_uin", "").strip() or None,
        device_uid=form_data.get("device_uid", "").strip() or None,
        device_mac_address=form_data.get("device_mac_address", "").strip() or None,
        device_cloud_identifier=form_data.get("device_cloud_identifier", "").strip() or None,
        # Control info
        device_owned_by=form_data.get("device_owned_by", "").strip() or None,
        device_maintained_by=form_data.get("device_maintained_by", "").strip() or None,
        device_managed_by=form_data.get("device_managed_by", "").strip() or None,
        device_operated_by=form_data.get("device_operated_by", "").strip() or None,
        device_location=form_data.get("device_location", "").strip() or None,
        stored_path=str(stored_path),
        status="active",
    )
    session.add(record)
    session.flush()
    return record


def get_all_evidence(
    session: Session,
    status: Optional[str] = None,
    case_id: Optional[str] = None,
) -> List[EvidenceRecord]:
    """Fetch evidence records with optional filters."""
    query = session.query(EvidenceRecord)
    if status:
        query = query.filter(EvidenceRecord.status == status)
    if case_id:
        query = query.filter(EvidenceRecord.case_id == case_id)
    return query.order_by(EvidenceRecord.upload_timestamp.desc()).all()


def get_evidence_by_id(
    evidence_id: str, session: Session
) -> Optional[EvidenceRecord]:
    """Get a single evidence record by ID."""
    return session.query(EvidenceRecord).filter_by(id=evidence_id).first()


def update_evidence(
    evidence_id: str,
    updates: Dict[str, Any],
    session: Session,
) -> Optional[EvidenceRecord]:
    """Update selected fields on an evidence record."""
    record = get_evidence_by_id(evidence_id, session)
    if record is None:
        return None

    allowed = {
        "case_id",
        "evidence_number",
        "description",
        "source_of_evidence",
        "date_received",
        "received_from",
        "uploaded_by",
        "device_type",
        "device_make",
        "device_model",
        "device_colour",
        "device_serial",
        "device_imei",
        "device_uin",
        "device_uid",
        "device_mac_address",
        "device_cloud_identifier",
        "device_owned_by",
        "device_maintained_by",
        "device_managed_by",
        "device_operated_by",
        "device_location",
        "status",
    }

    for key, value in updates.items():
        if key in allowed:
            setattr(record, key, value)

    session.flush()
    return record


def delete_evidence(evidence_id: str, session: Session) -> bool:
    """
    Delete an evidence record and its stored file.

    Returns True if a record was deleted, False if not found.
    """
    record = get_evidence_by_id(evidence_id, session)
    if record is None:
        return False

    # Remove files from disk
    stored_dir = UPLOAD_DIR / evidence_id
    if stored_dir.exists():
        shutil.rmtree(stored_dir, ignore_errors=True)

    session.delete(record)
    session.flush()
    return True


def search_evidence(query_str: str, session: Session) -> List[EvidenceRecord]:
    """
    Full-text-ish search across filename, evidence number,
    description, and hash values.
    """
    pattern = f"%{query_str}%"
    return (
        session.query(EvidenceRecord)
        # Outer join so evidence not yet attached to a case still matches
        .outerjoin(Case, EvidenceRecord.case_id == Case.id)
        .filter(
            or_(
                EvidenceRecord.file_name.ilike(pattern),
                EvidenceRecord.evidence_number.ilike(pattern),
                EvidenceRecord.description.ilike(pattern),
                EvidenceRecord.sha256_hash.ilike(pattern),
                EvidenceRecord.sha1_hash.ilike(pattern),
                EvidenceRecord.md5_hash.ilike(pattern),
                Case.case_number.ilike(pattern),
                Case.case_name.ilike(pattern),
            )
        )
        .order_by(EvidenceRecord.upload_timestamp.desc())
        .all()
    )


def get_evidence_file_bytes(evidence: EvidenceRecord) -> Optional[bytes]:
    """Read the original file from disk and return its bytes."""
    if evidence.stored_path:
        p = Path(evidence.stored_path)
        if p.exists():
            return p.read_bytes()
    return None


def get_evidence_metadata(evidence: EvidenceRecord) -> Dict[str, Any]:
    """Parse the stored metadata JSON back to a dict."""
    if evidence.metadata_json:
        return json.loads(evidence.metadata_json)
    return {}
