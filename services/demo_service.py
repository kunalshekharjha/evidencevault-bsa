"""
EvidenceVault BSA — Deterministic Demo Case.

Loads a single synthetic WhatsApp-export case designed to exercise the
Compliance Copilot: its metadata is deliberately partial, so the gap
checker produces a mix of CRITICAL, WARNING and INFO findings.

DETERMINISM
───────────
Every identifier, timestamp and byte of file content below is fixed.
Loading the demo twice produces byte-identical records, the same hashes
and the same findings — so a walkthrough behaves the same every time.

The data is entirely fictional. No real litigant, advocate, device or
phone number appears here.
"""

from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from typing import Dict

from sqlalchemy.orm import Session

from config.settings import UPLOAD_DIR
from database.models import (
    CertificateRecord,
    ChainOfCustodyEvent,
    CopilotDraft,
    Case,
    EvidenceRecord,
)

# ── Fixed identifiers (never regenerate these) ──
DEMO_CASE_ID = "d0000000-0000-4000-8000-000000000001"
DEMO_EVIDENCE_ID = "d0000000-0000-4000-8000-000000000002"
DEMO_COC_INTAKE_ID = "d0000000-0000-4000-8000-000000000003"
DEMO_COC_STORAGE_ID = "d0000000-0000-4000-8000-000000000004"

DEMO_CASE_NUMBER = "CASE-2026-DEMO"
DEMO_EVIDENCE_NUMBER = "EV-2026-DEMO"

# ── Fixed timestamps ──
_T_CASE = datetime(2026, 3, 1, 10, 0, 0, tzinfo=timezone.utc)
_T_RECEIVED = datetime(2026, 3, 2, 9, 15, 0, tzinfo=timezone.utc)
_T_INTAKE = datetime(2026, 3, 2, 9, 30, 0, tzinfo=timezone.utc)
_T_STORAGE = datetime(2026, 3, 3, 14, 0, 0, tzinfo=timezone.utc)

# ── Fixed file content (drives the hashes) ──
DEMO_FILE_NAME = "whatsapp_chat_export_demo.txt"
DEMO_FILE_CONTENT = (
    "WhatsApp Chat with Respondent\n"
    "[01/02/2026, 19:42:11] Complainant: I have asked you to stop "
    "contacting me.\n"
    "[01/02/2026, 19:44:02] Respondent: I will keep messaging until "
    "you reply.\n"
    "[02/02/2026, 08:03:55] Respondent: You cannot ignore this.\n"
    "[02/02/2026, 08:19:30] Complainant: I am keeping a record of "
    "these messages.\n"
    "-- end of export --\n"
)


def _hashes(data: bytes) -> Dict[str, str]:
    return {
        "sha256": hashlib.sha256(data).hexdigest(),
        "sha1": hashlib.sha1(data).hexdigest(),
        "md5": hashlib.md5(data).hexdigest(),
    }


def demo_is_loaded(session: Session) -> bool:
    """Return True if the demo case is currently present."""
    return session.query(Case).filter_by(id=DEMO_CASE_ID).first() is not None


def remove_demo_case(session: Session) -> None:
    """
    Delete the demo case and everything hanging off it.

    Called before every load so the demo is idempotent: loading twice
    leaves exactly one copy, in exactly the same state.
    """
    session.query(CopilotDraft).filter_by(evidence_id=DEMO_EVIDENCE_ID).delete()
    session.query(CertificateRecord).filter_by(
        evidence_id=DEMO_EVIDENCE_ID
    ).delete()
    session.query(ChainOfCustodyEvent).filter_by(
        evidence_id=DEMO_EVIDENCE_ID
    ).delete()
    session.query(EvidenceRecord).filter_by(id=DEMO_EVIDENCE_ID).delete()
    session.query(Case).filter_by(id=DEMO_CASE_ID).delete()
    session.flush()


def load_demo_case(session: Session) -> Dict[str, object]:
    """
    Load (or reload) the deterministic demo case.

    The evidence metadata is deliberately incomplete:

      • no device identifier at all   → 1 CRITICAL finding
      • IMEI / MAC / UID / serial     → 4 WARNING findings
      • model / maintained / managed  → 3 INFO findings

    Returns a summary dict for the UI to display.
    """
    remove_demo_case(session)

    # ── Case ──
    case = Case(
        id=DEMO_CASE_ID,
        case_number=DEMO_CASE_NUMBER,
        case_name="Demo — Harassment via WhatsApp (synthetic)",
        matter_type="Family",
        client_name="A. Complainant (fictional)",
        opposing_party="B. Respondent (fictional)",
        advocate_name="Adv. D. Demo (fictional)",
        case_description=(
            "Synthetic demonstration matter. A WhatsApp chat export is "
            "tendered as electronic evidence. Device particulars are "
            "deliberately incomplete so the Compliance Copilot surfaces "
            "a mix of critical, warning and informational findings."
        ),
        created_at=_T_CASE,
        updated_at=_T_CASE,
    )
    session.add(case)

    # ── Evidence file on disk (fixed bytes → fixed hashes) ──
    data = DEMO_FILE_CONTENT.encode("utf-8")
    h = _hashes(data)
    ev_dir = UPLOAD_DIR / DEMO_EVIDENCE_ID
    ev_dir.mkdir(parents=True, exist_ok=True)
    ev_path = ev_dir / DEMO_FILE_NAME
    ev_path.write_bytes(data)

    # ── Evidence record — deliberately partial ──
    evidence = EvidenceRecord(
        id=DEMO_EVIDENCE_ID,
        case_id=DEMO_CASE_ID,
        evidence_number=DEMO_EVIDENCE_NUMBER,
        file_name=DEMO_FILE_NAME,
        file_size=len(data),
        file_type="text/plain",
        sha256_hash=h["sha256"],
        sha1_hash=h["sha1"],
        md5_hash=h["md5"],
        metadata_json=(
            '{"file_name": "%s", "file_size_bytes": %d, '
            '"mime_type": "text/plain", "line_count": 6}'
            % (DEMO_FILE_NAME, len(data))
        ),
        description="WhatsApp chat export tendered by the complainant.",
        source_of_evidence="Complainant's mobile handset (self-export)",
        date_received=_T_RECEIVED,
        received_from="A. Complainant (fictional)",
        uploaded_by="Adv. D. Demo (fictional)",

        # Present — so these do NOT raise findings
        device_type="Mobile Device",
        device_make="Generic",
        device_owned_by="A. Complainant (fictional)",
        device_operated_by="A. Complainant (fictional)",
        device_location="Pune, Maharashtra",

        # Absent — these DO raise findings
        device_model=None,            # info
        device_maintained_by=None,    # info
        device_managed_by=None,       # info
        device_serial=None,           # warning
        device_imei=None,             # warning
        device_uid=None,              # warning
        device_mac_address=None,      # warning
        device_uin=None,
        device_cloud_identifier=None,
        # → no identifier of any kind == 1 critical finding

        upload_timestamp=_T_RECEIVED,
        status="active",
        stored_path=str(ev_path),
    )
    session.add(evidence)

    # ── Chain of custody ──
    session.add(ChainOfCustodyEvent(
        id=DEMO_COC_INTAKE_ID,
        evidence_id=DEMO_EVIDENCE_ID,
        timestamp=_T_INTAKE,
        event_type="Intake / Received",
        person_handling="Adv. D. Demo (fictional)",
        from_person="A. Complainant (fictional)",
        storage_location="Office evidence drive",
        remarks="Chat export received from the client and hashed on intake.",
    ))
    session.add(ChainOfCustodyEvent(
        id=DEMO_COC_STORAGE_ID,
        evidence_id=DEMO_EVIDENCE_ID,
        timestamp=_T_STORAGE,
        event_type="Storage",
        person_handling="Adv. D. Demo (fictional)",
        storage_location="Office evidence drive, folder DEMO",
        remarks="Stored pending expert examination.",
    ))

    session.flush()

    return {
        "case_number": DEMO_CASE_NUMBER,
        "case_name": case.case_name,
        "evidence_number": DEMO_EVIDENCE_NUMBER,
        "file_name": DEMO_FILE_NAME,
        "sha256": h["sha256"],
        "expected_findings": {"critical": 1, "warning": 4, "info": 3},
    }
