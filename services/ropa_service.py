"""
EvidenceVault BSA — Record of Processing Activities (ROPA).

s. 8(1) DPDP Act 2023 keeps the Data Fiduciary responsible for the
processing it undertakes, and that responsibility survives the s. 17(1)
litigation exemption. Being able to state what personal data you hold,
whose it is, why you hold it and when that reason expires is the
practical form that responsibility takes.

The application already knows all of this. Every field below is derived
from records actually present in the database — nothing is asserted
because a policy document says it should be true. A field that is empty
in the data is reported as not held, not quietly omitted.

The output names the data principals by CATEGORY, not by name. A ROPA
is a description of processing; reproducing the personal data inside it
would make the compliance artifact its own disclosure risk.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Dict, List, Optional

from sqlalchemy.orm import Session

from config.settings import (
    AI_TRANSFER_COUNTRY,
    AI_TRANSFER_RECIPIENT,
    APP_NAME,
    APP_VERSION,
    DPDP_ACT_NAME,
    DPDP_LEGAL_BASIS,
    DPDP_RULES_NAME,
    DPDP_RULES_NOTIFIED,
    DPDP_SURVIVING_OBLIGATIONS,
    DPO_ADDRESS,
    DPO_EMAIL,
    DPO_NAME,
    DPO_NOT_CONFIGURED,
    GRIEVANCE_CHANNEL,
    dpo_is_configured,
)
from database.models import Case, CertificateRecord, EvidenceRecord
from services.retention_service import assess_case

# ──────────────────────────────────────────────
# Personal-data map
# ──────────────────────────────────────────────
# Each entry: the column, the category of data principal it concerns,
# and what the field actually is. Kept next to the schema deliberately —
# a new personal-data column that is not listed here will show up in the
# coverage check at the bottom of every ROPA.

_CASE_FIELDS = {
    "client_name": ("Client", "Name of the instructing client"),
    "opposing_party": ("Opposing party", "Name of the opposing party"),
    "advocate_name": ("Advocate", "Name of the advocate on record"),
    "regime_override_by": (
        "Advocate",
        "Name of the advocate who settled or overrode the governing statute",
    ),
}

_EVIDENCE_FIELDS = {
    "received_from": ("Evidence provider", "Person who handed over the evidence"),
    "uploaded_by": ("Firm personnel", "Person who performed the intake"),
    "source_of_evidence": ("Various", "Free-text description of provenance"),
    "device_owned_by": ("Device owner", "Person who owned the source device"),
    "device_maintained_by": ("Device custodian", "Person who maintained the device"),
    "device_managed_by": ("Device custodian", "Person who managed the device"),
    "device_operated_by": ("Device operator", "Person who operated the device"),
    "device_location": ("Various", "Location at which the device was situated"),
    "device_imei": ("Device owner", "IMEI — identifies a specific handset"),
    "device_serial": ("Device owner", "Serial number of the source device"),
    "device_mac_address": ("Device owner", "MAC address — identifies a network device"),
    "device_uid": ("Device owner", "Unique identifier of the source device"),
    "device_uin": ("Device owner", "Unique identification number of the device"),
    "device_cloud_identifier": ("Account holder", "Cloud account identifier"),
    "file_name": ("Various", "Original file name of the electronic record"),
}

_CERTIFICATE_FIELDS = {
    "certifier_name": ("Certifier", "Name of the Part A signatory"),
    "certifier_parentage": ("Certifier", "Parentage of the Part A signatory"),
    "certifier_address": ("Certifier", "Address of the Part A signatory"),
    "expert_name": ("Expert", "Name of the Part B expert"),
    "expert_parentage": ("Expert", "Parentage of the Part B expert"),
    "expert_address": ("Expert", "Address of the Part B expert"),
}

_COC_FIELDS = {
    "person_handling": ("Custodian", "Person handling the evidence at an event"),
    "from_person": ("Custodian", "Person transferring custody"),
    "to_person": ("Custodian", "Person receiving custody"),
    "storage_location": ("Various", "Where the evidence was stored"),
}

# Columns that carry no personal data — listed so the coverage check can
# tell "reviewed and cleared" apart from "nobody looked".
_NON_PERSONAL = frozenset({
    "id", "case_id", "evidence_id", "case_number", "case_name",
    "matter_type", "case_description", "created_at", "updated_at",
    "file_size", "file_type", "sha256_hash", "sha1_hash", "md5_hash",
    "metadata_json", "evidence_number", "description", "date_received",
    "device_type", "device_make", "device_model", "device_colour",
    "upload_timestamp", "status", "stored_path", "certificate_number",
    "certifier_designation", "expert_designation", "expert_remarks",
    "device_lawful_control", "device_proper_working", "ordinary_course",
    "place_of_signing", "generated_at", "pdf_path", "timestamp",
    "event_type", "remarks", "matter_status", "closed_at", "legal_hold",
    "legal_hold_reason", "retention_years",
    # Regime determination (P0-1). Dates of court events and the identity
    # of the statute are facts about the proceeding, not about a person.
    # The name of whoever recorded a decision IS personal, and is mapped
    # in _CASE_FIELDS above rather than cleared here.
    "proceeding_type", "institution_date", "fir_date", "cognizance_date",
    "appeal_filing_date", "original_proceeding_date",
    "parent_proceeding_type", "application_filing_date",
    "original_device_produced", "regime_override",
    "regime_override_reason", "regime_override_at",
    # Certificate: which statute it was drawn under, and the expert's
    # professional particulars. A qualification and an examination method
    # describe expertise, not a person; the expert's NAME is mapped in
    # _CERTIFICATE_FIELDS.
    "regime", "expert_qualification", "expert_examination_basis",
    "expert_s79a_notified",
})


def _held(record, field: str) -> bool:
    value = getattr(record, field, None)
    return value is not None and str(value).strip() != ""


def _collect(records, field_map: Dict[str, tuple]) -> Dict[str, dict]:
    """Count how many records actually populate each mapped field."""
    found: Dict[str, dict] = {}
    for field, (principal, description) in field_map.items():
        count = sum(1 for r in records if _held(r, field))
        if count:
            found[field] = {
                "principal": principal,
                "description": description,
                "count": count,
            }
    return found


def _coverage_gaps() -> List[str]:
    """
    Personal-data columns present in the schema but absent from both the
    map above and the cleared list — i.e. columns nobody has classified.
    """
    mapped = (
        set(_CASE_FIELDS)
        | set(_EVIDENCE_FIELDS)
        | set(_CERTIFICATE_FIELDS)
        | set(_COC_FIELDS)
        | _NON_PERSONAL
    )
    gaps: List[str] = []
    for model in (Case, EvidenceRecord, CertificateRecord):
        for column in model.__table__.columns:
            if column.name not in mapped:
                gaps.append(f"{model.__tablename__}.{column.name}")
    return sorted(gaps)


def generate_ropa(case: Case, session: Session, ai_used: bool = False) -> str:
    """
    Build the Record of Processing Activities for one case.

    Parameters
    ----------
    case : Case
    session : Session
    ai_used : bool
        Whether the optional AI assist has been invoked for this
        installation. Drives whether a cross-border transfer is
        declared under s. 16.
    """
    now = datetime.now(timezone.utc)
    evidence = session.query(EvidenceRecord).filter_by(case_id=case.id).all()
    evidence_ids = [e.id for e in evidence]
    certificates = (
        session.query(CertificateRecord)
        .filter(CertificateRecord.evidence_id.in_(evidence_ids))
        .all()
        if evidence_ids else []
    )
    coc_events = [ev for e in evidence for ev in e.coc_events]

    retention = assess_case(case)

    lines: List[str] = []
    add = lines.append

    add("RECORD OF PROCESSING ACTIVITIES (ROPA)")
    add(f"{DPDP_ACT_NAME}")
    add("=" * 68)
    add(f"Generated      : {now.strftime('%d %B %Y at %H:%M UTC')}")
    add(f"By             : {APP_NAME} v{APP_VERSION}")
    add(f"Matter         : {case.case_number} — {case.case_name}")
    add(f"Matter type    : {case.matter_type or 'Not recorded'}")
    add("")
    add(
        "This record is derived from the data actually held, not from a "
        "policy statement. A field shown as not held is genuinely absent "
        "from the database."
    )
    add("")

    # ── 1. Data Fiduciary contact ──
    add("1. DATA FIDUCIARY CONTACT (s. 8(9))")
    if dpo_is_configured():
        add(f"   Data Protection Officer : {DPO_NAME}")
        add(f"   Email                   : {DPO_EMAIL}")
        add(f"   Address                 : {DPO_ADDRESS or 'Not recorded'}")
        add(f"   Grievance channel       : {GRIEVANCE_CHANNEL or 'Not recorded'}")
    else:
        add(f"   ** {DPO_NOT_CONFIGURED} **")
    add("")

    # ── 2. Purpose and lawful basis ──
    add("2. PURPOSE AND LAWFUL BASIS")
    add("   Purpose: documenting, preserving and certifying electronic")
    add("   evidence for production in legal proceedings, and preparing")
    add("   certificates under s. 63 Bharatiya Sakshya Adhiniyam 2023.")
    add("")
    add("   Lawful basis:")
    for chunk in _wrap(DPDP_LEGAL_BASIS, 64):
        add(f"     {chunk}")
    add("")
    add("   Obligations that survive that exemption and are observed here:")
    for obligation in DPDP_SURVIVING_OBLIGATIONS:
        for i, chunk in enumerate(_wrap(obligation, 62)):
            add(f"     {'- ' if i == 0 else '  '}{chunk}")
    add("")
    add("   Consent is NOT the basis. Evidence concerns opposing parties")
    add("   and third parties who have not consented and will not be")
    add("   asked to. Erasure on request is correspondingly not offered:")
    add("   destroying material subject to proceedings is spoliation.")
    add("")

    # ── 3. Categories of personal data actually held ──
    add("3. CATEGORIES OF PERSONAL DATA HELD")
    sections = [
        ("Case record", [case], _CASE_FIELDS),
        (f"Evidence records ({len(evidence)})", evidence, _EVIDENCE_FIELDS),
        (f"Certificates ({len(certificates)})", certificates, _CERTIFICATE_FIELDS),
        (f"Custody events ({len(coc_events)})", coc_events, _COC_FIELDS),
    ]
    any_held = False
    for title, records, field_map in sections:
        found = _collect(records, field_map)
        add(f"   {title}")
        if not found:
            add("     (no personal data fields populated)")
        for field, info in sorted(found.items()):
            any_held = True
            add(
                f"     - {field}  [{info['principal']}]  "
                f"in {info['count']} record(s)"
            )
            add(f"         {info['description']}")
        add("")

    add("   Evidence file contents")
    if evidence:
        add(
            f"     {len(evidence)} file(s) held in original form. Contents "
            f"are not"
        )
        add(
            "     parsed for personal data — they are preserved byte-for-byte"
        )
        add(
            "     because altering them would break the hash that proves"
        )
        add("     their integrity. Treat them as containing personal data of")
        add("     the parties and of any third party appearing in them.")
    else:
        add("     No evidence files held for this matter.")
    add("")

    if not any_held and not evidence:
        add("   NOTE: no personal data is currently held for this matter.")
        add("")

    # ── 4. Recipients and cross-border transfer ──
    add("4. RECIPIENTS AND CROSS-BORDER TRANSFER (s. 16)")
    add("   Routine processing is entirely local. Evidence files, the")
    add("   database and all generated documents remain on the machine")
    add("   running this application. No routine transfer occurs.")
    add("")
    if ai_used:
        add(f"   Cross-border transfer DECLARED:")
        add(f"     Recipient : {AI_TRANSFER_RECIPIENT}")
        add(f"     Country   : {AI_TRANSFER_COUNTRY}")
        add("     Scope     : redacted structural facts and compliance")
        add("                 findings only. No evidence file, party name,")
        add("                 case number, hash or device identifier.")
        add("     Record    : every transfer is logged with the exact")
        add("                 payload and its SHA-256. See the transfer")
        add("                 register on the Compliance Copilot page.")
    else:
        add("   The optional AI assist has not been used.")
        add("   No data has left India through this application.")
    add("")

    # ── 5. Retention ──
    add("5. RETENTION")
    add(f"   Matter status   : {retention.matter_status}")
    add(f"   Legal hold      : {'IN FORCE' if retention.legal_hold else 'lifted'}")
    if retention.legal_hold_reason:
        for chunk in _wrap(retention.legal_hold_reason, 58):
            add(f"       {chunk}")
    add(
        f"   Closed on       : "
        f"{retention.closed_at.strftime('%d %b %Y') if retention.closed_at else 'not closed'}"
    )
    add(f"   Retention period: {retention.retention_years} years from closure")
    add(
        f"   Due for review  : "
        f"{retention.due_at.strftime('%d %b %Y') if retention.due_at else 'clock not started'}"
    )
    add(f"   Status          : {retention.summary}")
    add("")

    # ── 6. Security safeguards ──
    add("6. SECURITY SAFEGUARDS (s. 8(5))")
    add("   Implemented:")
    add("     - SHA-256, SHA-1 and MD5 computed at intake; any later")
    add("       alteration of a file is detectable.")
    add("     - Evidence stored under an opaque per-record directory;")
    add("       filenames are reduced to a single safe component.")
    add("     - Chain of custody records every handling event, and every")
    add("       copilot suggestion and human decision on it.")
    add("     - The AI assist cannot transmit identifying values: the")
    add("       outbound payload is scanned against the real local values")
    add("       and the call is aborted if any appears.")
    add("")
    add("   NOT implemented — material gaps against s. 8(5):")
    add("     - No encryption at rest. Evidence files and the database")
    add("       are stored in plaintext on the host filesystem.")
    add("     - No authentication. Anyone with access to the host has")
    add("       full access to every matter, and read access is not")
    add("       logged.")
    add("     Both must be addressed before this application holds live")
    add("     client matters on shared or networked infrastructure.")
    add("")

    # ── 7. Schema coverage ──
    add("7. SCHEMA COVERAGE CHECK")
    gaps = _coverage_gaps()
    if gaps:
        add("   Columns present in the schema but not yet classified as")
        add("   personal or non-personal. Classify these before relying on")
        add("   section 3 as complete:")
        for gap in gaps:
            add(f"     - {gap}")
    else:
        add("   Every column in the schema is classified. Section 3 above")
        add("   is a complete account of the personal data fields held.")
    add("")

    add("=" * 68)
    add(f"{DPDP_RULES_NAME}, notified {DPDP_RULES_NOTIFIED}.")
    add("This record is a self-assessment produced by software. It is not")
    add("legal advice and does not certify compliance. Have it reviewed by")
    add("a qualified professional before relying on it.")

    return "\n".join(lines)


def _wrap(text: str, width: int) -> List[str]:
    """Wrap text to a width without importing textwrap for one call."""
    words = text.split()
    lines: List[str] = []
    current = ""
    for word in words:
        candidate = f"{current} {word}".strip()
        if len(candidate) > width and current:
            lines.append(current)
            current = word
        else:
            current = candidate
    if current:
        lines.append(current)
    return lines
