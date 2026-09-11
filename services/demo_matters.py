"""
EvidenceVault BSA — Demo matters A, B and C, plus the tamper case (P0-5).

Three matters, one for each regime outcome, and a fourth exhibit whose
stored bytes no longer match its record.

DETERMINISM
───────────
Every identifier, date and byte below is fixed. Loading twice produces
byte-identical records and the same hashes, so a walkthrough behaves the
same every time and a judge who reloads sees what the last one saw.

EPHEMERAL HOSTING
─────────────────
Streamlit Community Cloud wipes the filesystem on restart, so the
deployed app rebuilds from an empty database. ``load_all_demo_matters``
is therefore written to work from nothing: it creates the upload
directories, writes the files, and inserts the records itself. Nothing
here assumes a previous run.

Every party, advocate and file is fictional.
"""

from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from typing import Dict, List

from sqlalchemy.orm import Session

from config.settings import UPLOAD_DIR
from database.models import (
    Case,
    CertificateRecord,
    ChainOfCustodyEvent,
    CopilotDraft,
    EvidenceRecord,
    RegimeDecision,
)
from services.regime_matter_service import resolve_grey_zone
from services.regime_service import ProceedingType, Regime

# ══════════════════════════════════════════════════════════════
# Fixed identifiers — never regenerate these
# ══════════════════════════════════════════════════════════════

CASE_A_ID = "dA000000-0000-4000-8000-00000000000a"
CASE_B_ID = "dB000000-0000-4000-8000-00000000000b"
CASE_C_ID = "dC000000-0000-4000-8000-00000000000c"

EV_A_CHAT_ID = "dA000000-0000-4000-8000-0000000000a1"
EV_A_PDF_ID = "dA000000-0000-4000-8000-0000000000a2"
EV_B_EMAIL_ID = "dB000000-0000-4000-8000-0000000000b1"
EV_TAMPERED_ID = "dB000000-0000-4000-8000-0000000000b9"
EV_C_CALLLOG_ID = "dC000000-0000-4000-8000-0000000000c1"

CASE_A_NUMBER = "CASE-DEMO-A"
CASE_B_NUMBER = "CASE-DEMO-B"
CASE_C_NUMBER = "CASE-DEMO-C"

ALL_CASE_IDS = (CASE_A_ID, CASE_B_ID, CASE_C_ID)
ALL_EVIDENCE_IDS = (
    EV_A_CHAT_ID, EV_A_PDF_ID, EV_B_EMAIL_ID, EV_TAMPERED_ID, EV_C_CALLLOG_ID,
)

# ── Fixed timestamps ──
_T = lambda *a: datetime(*a, tzinfo=timezone.utc)          # noqa: E731

A_INSTITUTED = _T(2023, 3, 15)
B_INSTITUTED = _T(2025, 2, 10)
C_FIR = _T(2024, 5, 20)
C_COGNIZANCE = _T(2025, 1, 15)

_T_INTAKE_A = _T(2023, 4, 2, 9, 30)
_T_INTAKE_B = _T(2025, 3, 1, 11, 15)
_T_INTAKE_C = _T(2025, 2, 3, 15, 45)

# ══════════════════════════════════════════════════════════════
# Fixed file content — drives the hashes
# ══════════════════════════════════════════════════════════════

CHAT_A = (
    "WhatsApp Chat with Contractor\n"
    "[04/01/2023, 10:12:03] Claimant: The work was due in December.\n"
    "[04/01/2023, 10:18:44] Contractor: I will finish by the end of "
    "the month.\n"
    "[02/02/2023, 08:55:10] Claimant: It is February and nothing has "
    "moved.\n"
    "-- end of export --\n"
)

# The same conversation, printed to PDF. A different file, so a
# different hash — never the original's.
PDF_A = (
    "%PDF-1.4\n"
    "% Printed export of the WhatsApp conversation, produced for filing.\n"
    "% Derived from whatsapp_chat_export_A.txt\n"
    "1 0 obj<</Type/Catalog>>endobj\n"
    "trailer<</Root 1 0 R>>\n"
    "%%EOF\n"
)

EMAIL_B = (
    "From: accounts@fictional-supplier.example\n"
    "To: finance@fictional-buyer.example\n"
    "Subject: Invoice 2025-0118 — revised terms\n"
    "Date: Tue, 21 Jan 2025 16:04:22 +0530\n"
    "Message-ID: <20250121160422.0118@fictional-supplier.example>\n"
    "\n"
    "Please find the revised payment terms confirmed on the call.\n"
    "Net 30 from the date of delivery, as agreed.\n"
)

CALL_LOG_C = (
    "Call log export — handset A\n"
    "2024-05-18 21:14:02  OUTGOING  +91-90000-00001  00:04:12\n"
    "2024-05-18 22:40:55  MISSED    +91-90000-00001  00:00:00\n"
    "2024-05-19 07:02:31  INCOMING  +91-90000-00001  00:11:47\n"
    "-- end of export --\n"
)

# One byte changed: "Net 30" becomes "Net 90". Everything else is
# identical, which is exactly what makes it a good demonstration —
# the eye cannot see it and the hash cannot miss it.
EMAIL_B_TAMPERED = EMAIL_B.replace("Net 30 from", "Net 90 from")

TAMPERED_BYTE_NOTE = (
    'One byte differs from the registered file: "Net 30" reads "Net 90". '
    "Nothing else changed."
)


def _hashes(data: bytes) -> Dict[str, str]:
    return {
        "sha256": hashlib.sha256(data).hexdigest(),
        "sha1": hashlib.sha1(data).hexdigest(),
        "md5": hashlib.md5(data).hexdigest(),
    }


def _write(evidence_id: str, file_name: str, content: str) -> tuple:
    """Write a demo file to disk, creating the directory if needed."""
    data = content.encode("utf-8")
    folder = UPLOAD_DIR / evidence_id
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / file_name
    path.write_bytes(data)
    return str(path), data


def _evidence(
    evidence_id: str,
    case_id: str,
    number: str,
    file_name: str,
    content: str,
    file_type: str,
    received: datetime,
    *,
    recorded_content: str = None,
    **fields,
) -> EvidenceRecord:
    """
    Build one evidence record and its file.

    ``recorded_content`` exists for the tamper case: the hashes are
    computed from it while different bytes are written to disk, which is
    exactly the state a tampered exhibit is in.
    """
    stored_path, data = _write(evidence_id, file_name, content)
    hashed = _hashes((recorded_content or content).encode("utf-8"))

    return EvidenceRecord(
        id=evidence_id,
        case_id=case_id,
        evidence_number=number,
        file_name=file_name,
        file_size=len(data),
        file_type=file_type,
        sha256_hash=hashed["sha256"],
        sha1_hash=hashed["sha1"],
        md5_hash=hashed["md5"],
        metadata_json='{"file_name": "%s", "mime_type": "%s"}'
                      % (file_name, file_type),
        date_received=received,
        upload_timestamp=received,
        status="active",
        stored_path=stored_path,
        **fields,
    )


# ══════════════════════════════════════════════════════════════
# Removal — so loading is idempotent
# ══════════════════════════════════════════════════════════════


def remove_demo_matters(session: Session) -> None:
    """
    Delete matters A, B and C and everything hanging off them.

    Runs before every load, so loading twice leaves exactly one copy in
    exactly the same state.
    """
    for evidence_id in ALL_EVIDENCE_IDS:
        session.query(CopilotDraft).filter_by(evidence_id=evidence_id).delete()
        session.query(CertificateRecord).filter_by(
            evidence_id=evidence_id).delete()
        session.query(ChainOfCustodyEvent).filter_by(
            evidence_id=evidence_id).delete()
        session.query(EvidenceRecord).filter_by(id=evidence_id).delete()

    for case_id in ALL_CASE_IDS:
        session.query(RegimeDecision).filter_by(case_id=case_id).delete()
        session.query(Case).filter_by(id=case_id).delete()

    session.flush()


def demo_matters_loaded(session: Session) -> bool:
    """True if the three matters are currently present."""
    return session.query(Case).filter(Case.id.in_(ALL_CASE_IDS)).count() == 3


# ══════════════════════════════════════════════════════════════
# The load
# ══════════════════════════════════════════════════════════════


def load_all_demo_matters(session: Session) -> Dict[str, object]:
    """
    Load (or reload) matters A, B and C plus the tamper exhibit.

    Written to work from a completely empty database, because that is
    what the deployed app starts from after every restart.

    Returns a summary for the UI.
    """
    remove_demo_matters(session)

    # ── Matter A — pre-cutoff civil suit → Evidence Act ──
    case_a = Case(
        id=CASE_A_ID,
        case_number=CASE_A_NUMBER,
        case_name="Demo A — Builder's delay (synthetic)",
        matter_type="Civil",
        client_name="P. Claimant (fictional)",
        opposing_party="Q. Contractor (fictional)",
        advocate_name="Adv. R. Demo (fictional)",
        case_description=(
            "Synthetic demonstration matter. Instituted 15/03/2023, so it "
            "was pending immediately before 1 July 2024 and remains under "
            "the Indian Evidence Act by force of s.170(2) BSA."
        ),
        proceeding_type=ProceedingType.CIVIL_SUIT,
        institution_date=A_INSTITUTED,
        created_at=A_INSTITUTED,
        updated_at=A_INSTITUTED,
    )
    session.add(case_a)

    session.add(_evidence(
        EV_A_CHAT_ID, CASE_A_ID, "EV-DEMO-A1",
        "whatsapp_chat_export_A.txt", CHAT_A, "text/plain", _T_INTAKE_A,
        description="WhatsApp chat export tendered by the claimant.",
        source_of_evidence="Claimant's mobile handset (self-export)",
        received_from="P. Claimant (fictional)",
        uploaded_by="Adv. R. Demo (fictional)",
        device_type="Mobile Device",
        device_make="Generic",
        device_imei="111111111111111",
        device_owned_by="P. Claimant (fictional)",
        device_operated_by="P. Claimant (fictional)",
        device_location="Pune, Maharashtra",
    ))

    # The printed version. A separate exhibit with its own hash — the
    # original's hash is never overwritten. The parent link itself waits
    # on P0-2 (parentExhibitId), so for now the derivation is recorded in
    # the description and in the custody log.
    session.add(_evidence(
        EV_A_PDF_ID, CASE_A_ID, "EV-DEMO-A2",
        "whatsapp_chat_export_A_printed.pdf", PDF_A, "application/pdf",
        _T_INTAKE_A,
        description=(
            "DERIVED EXHIBIT — printed to PDF from EV-DEMO-A1 "
            "(whatsapp_chat_export_A.txt) for filing. Its hash is its own; "
            "the original's hash is unchanged. The structural parent link "
            "is pending the per-filing register (P0-2)."
        ),
        source_of_evidence="Derived from EV-DEMO-A1 by printing to PDF",
        received_from="P. Claimant (fictional)",
        uploaded_by="Adv. R. Demo (fictional)",
        device_type="Computer / Storage Media",
        device_make="Generic",
        device_serial="WS-DEMO-0001",
        device_owned_by="Adv. R. Demo (fictional)",
        device_operated_by="Adv. R. Demo (fictional)",
    ))

    session.add(ChainOfCustodyEvent(
        evidence_id=EV_A_CHAT_ID, timestamp=_T_INTAKE_A,
        event_type="Intake / Received",
        person_handling="Adv. R. Demo (fictional)",
        from_person="P. Claimant (fictional)",
        storage_location="Office evidence drive",
        remarks="Chat export received from the client and hashed on intake.",
    ))
    session.add(ChainOfCustodyEvent(
        evidence_id=EV_A_PDF_ID, timestamp=_T_INTAKE_A,
        event_type="Imaging / Cloning",
        person_handling="Adv. R. Demo (fictional)",
        storage_location="Office evidence drive",
        remarks=(
            "Derived from EV-DEMO-A1 by printing to PDF. Registered as a "
            "separate exhibit with its own hash; the original is untouched."
        ),
    ))

    # ── Matter B — post-cutoff civil suit → BSA ──
    case_b = Case(
        id=CASE_B_ID,
        case_number=CASE_B_NUMBER,
        case_name="Demo B — Disputed invoice terms (synthetic)",
        matter_type="Civil",
        client_name="S. Buyer Pvt. Ltd. (fictional)",
        opposing_party="T. Supplier Pvt. Ltd. (fictional)",
        advocate_name="Adv. U. Demo (fictional)",
        case_description=(
            "Synthetic demonstration matter. Instituted 10/02/2025, after "
            "the BSA came into force, so s.63 governs and the certificate "
            "needs two signatories."
        ),
        proceeding_type=ProceedingType.CIVIL_SUIT,
        institution_date=B_INSTITUTED,
        created_at=B_INSTITUTED,
        updated_at=B_INSTITUTED,
    )
    session.add(case_b)

    session.add(_evidence(
        EV_B_EMAIL_ID, CASE_B_ID, "EV-DEMO-B1",
        "invoice_terms_email.eml", EMAIL_B, "message/rfc822", _T_INTAKE_B,
        description="Email confirming the revised payment terms.",
        source_of_evidence="Buyer's mail server export",
        received_from="S. Buyer Pvt. Ltd. (fictional)",
        uploaded_by="Adv. U. Demo (fictional)",
        device_type="Server",
        device_make="Generic",
        device_model="Mail Server",
        device_serial="SRV-DEMO-0002",
        device_mac_address="AA:BB:CC:00:00:02",
        device_owned_by="S. Buyer Pvt. Ltd. (fictional)",
        device_operated_by="IT Administrator (fictional)",
        device_maintained_by="IT Administrator (fictional)",
        device_location="Mumbai, Maharashtra",
    ))
    session.add(ChainOfCustodyEvent(
        evidence_id=EV_B_EMAIL_ID, timestamp=_T_INTAKE_B,
        event_type="Intake / Received",
        person_handling="Adv. U. Demo (fictional)",
        from_person="S. Buyer Pvt. Ltd. (fictional)",
        storage_location="Office evidence drive",
        remarks="Email exported from the mail server and hashed on intake.",
    ))

    # ── The tamper case ──
    # Hashes recorded from the original bytes; different bytes on disk.
    session.add(_evidence(
        EV_TAMPERED_ID, CASE_B_ID, "EV-DEMO-B2",
        "invoice_terms_email_COPY.eml", EMAIL_B_TAMPERED, "message/rfc822",
        _T_INTAKE_B,
        recorded_content=EMAIL_B,          # registered as the original
        description=(
            "TAMPER DEMONSTRATION — a copy of EV-DEMO-B1 with a single "
            "byte altered after registration. " + TAMPERED_BYTE_NOTE
        ),
        source_of_evidence="Copy circulated by the opposing party",
        received_from="T. Supplier Pvt. Ltd. (fictional)",
        uploaded_by="Adv. U. Demo (fictional)",
        device_type="Server",
        device_make="Generic",
        device_serial="SRV-DEMO-0002",
        device_owned_by="S. Buyer Pvt. Ltd. (fictional)",
        device_operated_by="IT Administrator (fictional)",
    ))
    session.add(ChainOfCustodyEvent(
        evidence_id=EV_TAMPERED_ID, timestamp=_T_INTAKE_B,
        event_type="Intake / Received",
        person_handling="Adv. U. Demo (fictional)",
        storage_location="Office evidence drive",
        remarks=(
            "Registered against the hash of the original. The stored bytes "
            "were subsequently altered, so a re-verification fails and a "
            "certificate is blocked."
        ),
    ))

    # ── Matter C — criminal, straddles the cutoff → grey zone ──
    case_c = Case(
        id=CASE_C_ID,
        case_number=CASE_C_NUMBER,
        case_name="Demo C — Harassment complaint (synthetic)",
        matter_type="Criminal",
        client_name="V. Complainant (fictional)",
        opposing_party="State (fictional)",
        advocate_name="Adv. W. Demo (fictional)",
        case_description=(
            "Synthetic demonstration matter. FIR 20/05/2024, before the "
            "BSA came into force; cognizance 15/01/2025, after. Whether "
            "the proceeding was pending immediately before commencement "
            "is arguable both ways."
        ),
        proceeding_type=ProceedingType.CRIMINAL_CASE,
        fir_date=C_FIR,
        cognizance_date=C_COGNIZANCE,
        created_at=C_FIR,
        updated_at=C_COGNIZANCE,
    )
    session.add(case_c)

    session.add(_evidence(
        EV_C_CALLLOG_ID, CASE_C_ID, "EV-DEMO-C1",
        "call_log_export.txt", CALL_LOG_C, "text/plain", _T_INTAKE_C,
        description="Call log export tendered by the complainant.",
        source_of_evidence="Complainant's mobile handset",
        received_from="V. Complainant (fictional)",
        uploaded_by="Adv. W. Demo (fictional)",
        device_type="Mobile Device",
        device_make="Generic",
        device_imei="333333333333333",
        device_owned_by="V. Complainant (fictional)",
        device_operated_by="V. Complainant (fictional)",
        device_location="Nagpur, Maharashtra",
    ))
    session.add(ChainOfCustodyEvent(
        evidence_id=EV_C_CALLLOG_ID, timestamp=_T_INTAKE_C,
        event_type="Intake / Received",
        person_handling="Adv. W. Demo (fictional)",
        from_person="V. Complainant (fictional)",
        storage_location="Office evidence drive",
        remarks="Call log received from the client and hashed on intake.",
    ))

    session.flush()

    # The advocate's grey-zone choice, recorded with its reason so the
    # demo shows a resolved grey zone and its audit entry rather than an
    # unresolved flag.
    resolve_grey_zone(
        case_c,
        Regime.IEA_65B,
        "Cognizance followed the FIR within months and the investigation "
        "was live before 1 July 2024; treating the proceeding as pending "
        "immediately before commencement.",
        "Adv. W. Demo (fictional)",
        session,
    )

    session.flush()

    return {
        "matters": [
            {"case": CASE_A_NUMBER, "expected": "IEA_65B",
             "why": "civil suit instituted 15/03/2023"},
            {"case": CASE_B_NUMBER, "expected": "BSA_63",
             "why": "civil suit instituted 10/02/2025"},
            {"case": CASE_C_NUMBER, "expected": "FLAG_GREY_ZONE → IEA_65B",
             "why": "FIR 20/05/2024, cognizance 15/01/2025; advocate chose"},
        ],
        "tamper_exhibit": "EV-DEMO-B2",
        "tamper_note": TAMPERED_BYTE_NOTE,
        "evidence_count": len(ALL_EVIDENCE_IDS),
    }


def demo_summary_lines() -> List[str]:
    """Short description of what the demo contains, for the UI."""
    return [
        "Matter A — civil suit instituted 15/03/2023 → Evidence Act s.65B. "
        "A WhatsApp export plus the PDF printed from it, each with its own "
        "hash.",
        "Matter B — civil suit instituted 10/02/2025 → BSA s.63, two "
        "signatories required.",
        "Matter C — FIR 20/05/2024, cognizance 15/01/2025 → grey zone, "
        "resolved by the advocate with a recorded reason.",
        "Tamper demo — EV-DEMO-B2 is a copy of Matter B's email with one "
        "byte changed. Re-verification fails and a certificate is blocked.",
    ]
