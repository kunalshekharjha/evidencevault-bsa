"""
EvidenceVault BSA — Sample Data Seeder.

Creates sample cases, evidence records, chain of custody events,
and certificates for testing purposes.

Usage:
    python seed_data.py
"""

from __future__ import annotations

import hashlib
import json
import os
import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

# Ensure project root is on sys.path
_PROJECT_ROOT = Path(__file__).resolve().parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from config.settings import UPLOAD_DIR
from database.connection import get_session, init_db
from database.models import (
    Case,
    CertificateRecord,
    ChainOfCustodyEvent,
    EvidenceRecord,
)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _days_ago(n: int) -> datetime:
    return _utcnow() - timedelta(days=n)


def _hash_string(content: str) -> dict:
    """Generate real hashes from a string."""
    data = content.encode("utf-8")
    return {
        "sha256": hashlib.sha256(data).hexdigest(),
        "sha1": hashlib.sha1(data).hexdigest(),
        "md5": hashlib.md5(data).hexdigest(),
    }


def seed_database() -> None:
    """Populate the database with sample data."""

    init_db()

    with get_session() as session:
        # Check if data already exists
        existing_cases = session.query(Case).count()
        if existing_cases > 0:
            print(f"Database already contains {existing_cases} case(s). Skipping seed.")
            return

        print("[SEED] Seeding database with sample data...\n")

        # ═══════════════════════════════════════
        # CASES
        # ═══════════════════════════════════════
        cases = []

        case1 = Case(
            id=str(uuid.uuid4()),
            case_number="CASE-2026-0001",
            case_name="State v. Sharma — Digital Fraud Investigation",
            matter_type="Criminal",
            client_name="Rajesh Sharma",
            opposing_party="State of Maharashtra",
            advocate_name="Adv. Priya Mehta",
            case_description=(
                "Investigation into alleged digital fraud involving "
                "unauthorized access to banking systems and fabrication "
                "of electronic transaction records."
            ),
            created_at=_days_ago(30),
            updated_at=_days_ago(30),
        )
        cases.append(case1)

        case2 = Case(
            id=str(uuid.uuid4()),
            case_number="CASE-2026-0002",
            case_name="Gupta Industries v. TechCorp — IP Theft",
            matter_type="Intellectual Property",
            client_name="Gupta Industries Pvt. Ltd.",
            opposing_party="TechCorp Solutions Pvt. Ltd.",
            advocate_name="Adv. Sandeep Khanna",
            case_description=(
                "Civil dispute regarding alleged theft of proprietary "
                "software code and trade secrets via electronic means."
            ),
            created_at=_days_ago(20),
            updated_at=_days_ago(15),
        )
        cases.append(case2)

        case3 = Case(
            id=str(uuid.uuid4()),
            case_number="CASE-2026-0003",
            case_name="Domestic Violence — WhatsApp Evidence",
            matter_type="Family",
            client_name="Meena Devi",
            opposing_party="Suresh Kumar",
            advocate_name="Adv. Anita Rao",
            case_description=(
                "Family court matter involving WhatsApp messages "
                "and call recordings as evidence of harassment."
            ),
            created_at=_days_ago(10),
            updated_at=_days_ago(10),
        )
        cases.append(case3)

        for c in cases:
            session.add(c)
        session.flush()
        print(f"  [OK] Created {len(cases)} cases")

        # ═══════════════════════════════════════
        # EVIDENCE RECORDS
        # ═══════════════════════════════════════
        evidence_items = []

        # Evidence 1: Banking PDF
        content1 = "SAMPLE BANK STATEMENT - Account No: XXXX4567 - Transactions Jan-Mar 2026"
        hashes1 = _hash_string(content1)
        ev1_id = str(uuid.uuid4())
        ev1_dir = UPLOAD_DIR / ev1_id
        ev1_dir.mkdir(parents=True, exist_ok=True)
        ev1_path = ev1_dir / "bank_statement_jan_mar_2026.pdf"
        ev1_path.write_text(content1)

        ev1 = EvidenceRecord(
            id=ev1_id,
            case_id=case1.id,
            file_name="bank_statement_jan_mar_2026.pdf",
            file_size=len(content1),
            file_type="application/pdf",
            sha256_hash=hashes1["sha256"],
            sha1_hash=hashes1["sha1"],
            md5_hash=hashes1["md5"],
            metadata_json=json.dumps({
                "file_name": "bank_statement_jan_mar_2026.pdf",
                "file_size_bytes": len(content1),
                "mime_type": "application/pdf",
                "pdf_pages": 12,
            }),
            evidence_number="EV-2026-0001",
            description="Bank statement showing suspicious transactions",
            source_of_evidence="HDFC Bank Branch, Andheri West",
            date_received=_days_ago(28),
            received_from="Branch Manager, HDFC Bank",
            uploaded_by="Adv. Priya Mehta",
            device_type="Computer / Storage Media",
            device_make="HP",
            device_model="EliteBook 840",
            device_serial="HP-SN-2024-7890",
            stored_path=str(ev1_path),
            upload_timestamp=_days_ago(28),
            status="active",
        )
        evidence_items.append(ev1)

        # Evidence 2: Email screenshot
        content2 = "SAMPLE EMAIL SCREENSHOT - From: accounts@company.com"
        hashes2 = _hash_string(content2)
        ev2_id = str(uuid.uuid4())
        ev2_dir = UPLOAD_DIR / ev2_id
        ev2_dir.mkdir(parents=True, exist_ok=True)
        ev2_path = ev2_dir / "phishing_email_screenshot.png"
        ev2_path.write_text(content2)

        ev2 = EvidenceRecord(
            id=ev2_id,
            case_id=case1.id,
            file_name="phishing_email_screenshot.png",
            file_size=len(content2),
            file_type="image/png",
            sha256_hash=hashes2["sha256"],
            sha1_hash=hashes2["sha1"],
            md5_hash=hashes2["md5"],
            metadata_json=json.dumps({
                "file_name": "phishing_email_screenshot.png",
                "file_size_bytes": len(content2),
                "mime_type": "image/png",
                "image_width": 1920,
                "image_height": 1080,
            }),
            evidence_number="EV-2026-0002",
            description="Screenshot of phishing email used in the fraud",
            source_of_evidence="Complainant's email inbox",
            date_received=_days_ago(27),
            received_from="Rajesh Sharma",
            uploaded_by="Adv. Priya Mehta",
            device_type="Mobile Device",
            device_make="Samsung",
            device_model="Galaxy S24 Ultra",
            device_imei="123456789012345",
            stored_path=str(ev2_path),
            upload_timestamp=_days_ago(27),
            status="active",
        )
        evidence_items.append(ev2)

        # Evidence 3: Source code file
        content3 = "SAMPLE SOURCE CODE - proprietary algorithm v2.1"
        hashes3 = _hash_string(content3)
        ev3_id = str(uuid.uuid4())
        ev3_dir = UPLOAD_DIR / ev3_id
        ev3_dir.mkdir(parents=True, exist_ok=True)
        ev3_path = ev3_dir / "algorithm_v2.py"
        ev3_path.write_text(content3)

        ev3 = EvidenceRecord(
            id=ev3_id,
            case_id=case2.id,
            file_name="algorithm_v2.py",
            file_size=len(content3),
            file_type="text/x-python",
            sha256_hash=hashes3["sha256"],
            sha1_hash=hashes3["sha1"],
            md5_hash=hashes3["md5"],
            metadata_json=json.dumps({
                "file_name": "algorithm_v2.py",
                "file_size_bytes": len(content3),
                "mime_type": "text/x-python",
            }),
            evidence_number="EV-2026-0003",
            description="Proprietary algorithm code allegedly stolen",
            source_of_evidence="TechCorp server backup",
            date_received=_days_ago(18),
            received_from="CTO, TechCorp Solutions",
            uploaded_by="Adv. Sandeep Khanna",
            device_type="Server",
            device_make="Dell",
            device_model="PowerEdge R740",
            device_serial="DELL-PE-R740-001",
            device_mac_address="AA:BB:CC:DD:EE:FF",
            stored_path=str(ev3_path),
            upload_timestamp=_days_ago(18),
            status="active",
        )
        evidence_items.append(ev3)

        # Evidence 4: WhatsApp chat export
        content4 = "SAMPLE WHATSAPP CHAT - Messages from 01/01/2026 to 15/03/2026"
        hashes4 = _hash_string(content4)
        ev4_id = str(uuid.uuid4())
        ev4_dir = UPLOAD_DIR / ev4_id
        ev4_dir.mkdir(parents=True, exist_ok=True)
        ev4_path = ev4_dir / "whatsapp_chat_export.txt"
        ev4_path.write_text(content4)

        ev4 = EvidenceRecord(
            id=ev4_id,
            case_id=case3.id,
            file_name="whatsapp_chat_export.txt",
            file_size=len(content4),
            file_type="text/plain",
            sha256_hash=hashes4["sha256"],
            sha1_hash=hashes4["sha1"],
            md5_hash=hashes4["md5"],
            metadata_json=json.dumps({
                "file_name": "whatsapp_chat_export.txt",
                "file_size_bytes": len(content4),
                "mime_type": "text/plain",
            }),
            evidence_number="EV-2026-0004",
            description="WhatsApp chat messages showing harassment",
            source_of_evidence="Complainant's mobile phone",
            date_received=_days_ago(8),
            received_from="Meena Devi",
            uploaded_by="Adv. Anita Rao",
            device_type="Mobile Device",
            device_make="Apple",
            device_model="iPhone 15",
            device_imei="987654321098765",
            device_uid="ABC-DEF-GHI-JKL",
            device_owned_by="Meena Devi",
            device_operated_by="Meena Devi",
            device_location="Pune, Maharashtra",
            stored_path=str(ev4_path),
            upload_timestamp=_days_ago(8),
            status="active",
        )
        evidence_items.append(ev4)

        for ev in evidence_items:
            session.add(ev)
        session.flush()
        print(f"  [OK] Created {len(evidence_items)} evidence records")

        # ═══════════════════════════════════════
        # CHAIN OF CUSTODY EVENTS
        # ═══════════════════════════════════════
        coc_events = []

        # CoC for Evidence 1
        coc_events.append(ChainOfCustodyEvent(
            evidence_id=ev1.id,
            timestamp=_days_ago(28),
            event_type="Intake / Received",
            person_handling="Adv. Priya Mehta",
            from_person="Branch Manager, HDFC Bank",
            storage_location="Law Office Safe, Room 204",
            remarks="Original bank statement received in sealed envelope.",
        ))
        coc_events.append(ChainOfCustodyEvent(
            evidence_id=ev1.id,
            timestamp=_days_ago(25),
            event_type="Analysis / Examination",
            person_handling="Digital Forensics Team",
            storage_location="Forensics Lab",
            remarks="Hash values computed. Metadata extracted.",
        ))
        coc_events.append(ChainOfCustodyEvent(
            evidence_id=ev1.id,
            timestamp=_days_ago(20),
            event_type="Storage",
            person_handling="Adv. Priya Mehta",
            storage_location="Evidence Vault, Locker B-7",
            remarks="Transferred to secure evidence storage.",
        ))

        # CoC for Evidence 4
        coc_events.append(ChainOfCustodyEvent(
            evidence_id=ev4.id,
            timestamp=_days_ago(8),
            event_type="Intake / Received",
            person_handling="Adv. Anita Rao",
            from_person="Meena Devi",
            storage_location="Office Safe",
            remarks="WhatsApp chat exported and received from client.",
        ))
        coc_events.append(ChainOfCustodyEvent(
            evidence_id=ev4.id,
            timestamp=_days_ago(6),
            event_type="Imaging / Cloning",
            person_handling="Forensic Examiner Amit",
            storage_location="Forensics Lab",
            remarks="Forensic image of chat export created for preservation.",
        ))

        for event in coc_events:
            session.add(event)
        session.flush()
        print(f"  [OK] Created {len(coc_events)} chain of custody events")

        # ═══════════════════════════════════════
        # CERTIFICATE
        # ═══════════════════════════════════════
        cert = CertificateRecord(
            evidence_id=ev1.id,
            certificate_number="EVBSA-2026-0001",
            certifier_name="Adv. Priya Mehta",
            certifier_parentage="D/o Shri Ramesh Mehta",
            certifier_designation="Advocate, High Court of Bombay",
            certifier_address="204, Legal Chambers, Fort, Mumbai — 400001",
            device_lawful_control=True,
            device_proper_working=True,
            ordinary_course=True,
            place_of_signing="Mumbai",
            generated_at=_days_ago(19),
        )
        session.add(cert)
        session.flush()
        print("  [OK] Created 1 certificate")

        session.commit()
        print("\n[DONE] Database seeded successfully!")
        print(f"   - {len(cases)} cases")
        print(f"   - {len(evidence_items)} evidence records")
        print(f"   - {len(coc_events)} custody events")
        print(f"   - 1 certificate")


if __name__ == "__main__":
    seed_database()
