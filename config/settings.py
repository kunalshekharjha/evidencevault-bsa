"""
EvidenceVault BSA — Application Configuration & Constants.

Centralises all configurable values so they can be adjusted
in a single place without touching business logic.
"""

import enum
import os
from pathlib import Path

# ──────────────────────────────────────────────
# Application Identity
# ──────────────────────────────────────────────
APP_NAME = "EvidenceVault BSA"
APP_VERSION = "1.0.0"
APP_TAGLINE = "Electronic Evidence Management & Section 63 Compliance Assistant"
APP_DESCRIPTION = (
    "Assist lawyers, litigants, investigators and forensic professionals "
    "in documenting, preserving, and preparing electronic evidence for "
    "court proceedings under the Bharatiya Sakshya Adhiniyam, 2023."
)

# ──────────────────────────────────────────────
# Directory Paths
# ──────────────────────────────────────────────
BASE_DIR = Path(__file__).resolve().parent.parent
UPLOAD_DIR = BASE_DIR / "uploads"
EXPORT_DIR = BASE_DIR / "exports"
DATABASE_DIR = BASE_DIR / "data"

# Ensure directories exist
for _dir in (UPLOAD_DIR, EXPORT_DIR, DATABASE_DIR):
    _dir.mkdir(parents=True, exist_ok=True)

# ──────────────────────────────────────────────
# Database
# ──────────────────────────────────────────────
DATABASE_URL = f"sqlite:///{DATABASE_DIR / 'evidencevault.db'}"

# ──────────────────────────────────────────────
# Hashing
# ──────────────────────────────────────────────
SUPPORTED_HASH_ALGORITHMS = ["SHA-256", "SHA-1", "MD5"]
DEFAULT_HASH_ALGORITHM = "SHA-256"
HASH_CHUNK_SIZE = 8192  # bytes per read when streaming

# ──────────────────────────────────────────────
# Upload Limits
# ──────────────────────────────────────────────
MAX_UPLOAD_SIZE_MB = 200

# ──────────────────────────────────────────────
# Certificate
# ──────────────────────────────────────────────
CERTIFICATE_PREFIX = "EVBSA"

# ──────────────────────────────────────────────
# Evidence Number Prefix
# ──────────────────────────────────────────────
EVIDENCE_PREFIX = "EV"


class DeviceType(enum.Enum):
    """Source device categories per BSA Schedule."""

    COMPUTER = "Computer / Storage Media"
    MOBILE = "Mobile Device"
    DVR = "DVR / CCTV"
    FLASH_DRIVE = "Flash Drive / Pen Drive"
    CD_DVD = "CD / DVD"
    SERVER = "Server"
    CLOUD = "Cloud Storage"
    OTHER = "Other"


class EvidenceStatus(enum.Enum):
    """Lifecycle status of an evidence record."""

    ACTIVE = "active"
    ARCHIVED = "archived"


# ──────────────────────────────────────────────
# Matter Types
# ──────────────────────────────────────────────
MATTER_TYPES = [
    "Civil",
    "Criminal",
    "Arbitration",
    "Consumer",
    "Family",
    "Intellectual Property",
    "Labour & Employment",
    "Tax",
    "Corporate / Commercial",
    "Cybercrime",
    "Other",
]

# ──────────────────────────────────────────────
# Chain of Custody Event Types
# ──────────────────────────────────────────────
# ──────────────────────────────────────────────
# Integrity verification events
# ──────────────────────────────────────────────
# A verification is a custody event. Recorded with a date and a name it
# becomes evidence that the file was intact on that date; unrecorded it
# is only a reassurance. Failures are logged as loudly as successes.
COC_EVENT_VERIFICATION = "Integrity Verification — Passed"
COC_EVENT_VERIFICATION_FAILED = "Integrity Verification — FAILED"

COC_EVENT_TYPES = [
    "Intake / Received",
    "Transfer",
    "Analysis / Examination",
    "Storage",
    "Imaging / Cloning",
    "Court Submission",
    "Return to Owner",
    "Destruction",
    "Other",
]

# ──────────────────────────────────────────────
# Device Type Options
# ──────────────────────────────────────────────
DEVICE_TYPE_OPTIONS = [dt.value for dt in DeviceType]

# ──────────────────────────────────────────────
# UI — Page Keys (workflow-driven navigation)
# ──────────────────────────────────────────────
PAGE_CASES = "📁 Cases"
PAGE_INTAKE = "📤 Evidence Intake"
PAGE_REGISTER = "🗄️ Evidence Register"
PAGE_COC = "🔗 Chain of Custody"
PAGE_CERTIFICATE = "📜 Section 63 Certificates"
PAGE_COPILOT = "🤖 Compliance Copilot"
PAGE_EXPORT = "📦 Exports"
PAGE_DPDP = "🛡️ Data Protection"

PAGES = [
    PAGE_CASES,
    PAGE_INTAKE,
    PAGE_REGISTER,
    PAGE_COC,
    PAGE_CERTIFICATE,
    PAGE_COPILOT,
    PAGE_EXPORT,
    PAGE_DPDP,
]

# ──────────────────────────────────────────────
# Legal Disclaimer
# ──────────────────────────────────────────────
# ──────────────────────────────────────────────
# Copilot Draft Statuses
# ──────────────────────────────────────────────
DRAFT_STATUS_DRAFT = "draft"
DRAFT_STATUS_REVIEWED = "reviewed"
DRAFT_STATUS_APPROVED = "approved"
DRAFT_STATUS_FINALIZED = "finalized"

DRAFT_VALID_TRANSITIONS = {
    DRAFT_STATUS_DRAFT: [DRAFT_STATUS_REVIEWED],
    DRAFT_STATUS_REVIEWED: [DRAFT_STATUS_APPROVED, DRAFT_STATUS_DRAFT],
    DRAFT_STATUS_APPROVED: [DRAFT_STATUS_FINALIZED, DRAFT_STATUS_REVIEWED],
    DRAFT_STATUS_FINALIZED: [],
}

# ──────────────────────────────────────────────
# BSA Section 63 — Required Metadata Fields
# ──────────────────────────────────────────────
# Fields required by the statute for a valid Section 63 certificate.
# Used by the Compliance Copilot gap checker.
BSA_REQUIRED_FIELDS = {
    # Critical — certificate is deficient without these
    "critical": {
        "sha256_hash": "SHA-256 hash value (Section 63(4)(c) — integrity proof)",
        "file_name": "Original file name of the electronic record",
        "file_type": "MIME type / format of the electronic record",
    },
    # Warning — strongly recommended for compliance
    "warning": {
        "device_type": "Type of device that produced the electronic record",
        "device_imei": "IMEI number of the device (if mobile)",
        "device_mac_address": "MAC address of the device (if networked)",
        "device_uid": "Unique Identifier of the source device",
        "device_serial": "Serial number of the source device",
        "device_owned_by": "Person who owned the device (BSA Schedule field)",
        "device_operated_by": "Person who operated the device (BSA Schedule field)",
    },
    # Info — supporting particulars called for by the BSA Schedule
    "info": {
        "source_of_evidence": "Source / origin of the electronic evidence",
        "device_make": "Make / manufacturer of the device",
        "device_model": "Model of the device",
        "device_location": "Location where the device was situated",
        "device_maintained_by": "Person responsible for maintaining the device",
        "device_managed_by": "Person responsible for managing the device",
    },
}

# ──────────────────────────────────────────────
# BSA Section 63 — Field → Authority Mapping
# ──────────────────────────────────────────────
# Binds every gap-checker rule to a key in the statutory knowledge
# base, so that each finding can surface the authority it rests on.
# Keys must exist in services.compliance_copilot._StatutoryKnowledgeBase.
BSA_FIELD_AUTHORITY = {
    # Critical
    "sha256_hash": "section_63_hash_integrity",
    "file_name": "section_63_device_identification",
    "file_type": "section_63_device_identification",
    "device_identifier": "section_63_device_identification",
    "part_b_expert_signature": "section_63_certificate",
    # Warning
    "device_type": "section_63_device_identification",
    "device_imei": "section_63_device_identification",
    "device_mac_address": "section_63_device_identification",
    "device_uid": "section_63_device_identification",
    "device_serial": "section_63_device_identification",
    "device_owned_by": "schedule_control_information",
    "device_operated_by": "schedule_control_information",
    # Info
    "source_of_evidence": "section_63_certificate",
    "device_make": "section_63_device_identification",
    "device_model": "section_63_device_identification",
    "device_location": "schedule_control_information",
    "device_maintained_by": "schedule_control_information",
    "device_managed_by": "schedule_control_information",
}

# ──────────────────────────────────────────────
# Copilot — Chain of Custody Event Types
# ──────────────────────────────────────────────
# Every copilot action is written into the chain of custody so that
# the record shows what the tool suggested and what the human did
# with that suggestion.
COC_EVENT_COPILOT_GENERATED = "Copilot — Draft Generated"
COC_EVENT_COPILOT_REVIEWED = "Copilot — Suggestion Reviewed"
COC_EVENT_COPILOT_APPROVED = "Copilot — Suggestion Accepted"
COC_EVENT_COPILOT_REJECTED = "Copilot — Suggestion Rejected"
COC_EVENT_COPILOT_FINALIZED = "Copilot — Draft Finalized"
COC_EVENT_COPILOT_AI_CALL = "Copilot — AI Assist Invoked"

COC_EVENT_TYPES_COPILOT = [
    COC_EVENT_COPILOT_GENERATED,
    COC_EVENT_COPILOT_REVIEWED,
    COC_EVENT_COPILOT_APPROVED,
    COC_EVENT_COPILOT_REJECTED,
    COC_EVENT_COPILOT_FINALIZED,
    COC_EVENT_COPILOT_AI_CALL,
]

# ──────────────────────────────────────────────
# AI / Copilot Output Labelling
# ──────────────────────────────────────────────
# Applied to every copilot output surfaced in the UI or written into
# a draft, so no generated text is ever presented as a finding of fact.
AI_SUGGESTION_LABEL = (
    "AI-assisted suggestion — requires verification by a qualified "
    "legal professional. This is not legal advice and not a finding "
    "of fact."
)

# ══════════════════════════════════════════════
# DPDP ACT 2023 — DATA PROTECTION CONFIGURATION
# ══════════════════════════════════════════════
# The Digital Personal Data Protection Rules, 2025 were notified by
# gazette on 13 November 2025, with the bulk of Data Fiduciary
# obligations commencing 13 May 2027.
#
# WHY MOST OF THE ACT DOES NOT BITE ON THE EVIDENCE ITSELF
# ─────────────────────────────────────────────────────────
# s. 17(1)(a)-(c) DPDP Act exempts processing necessary for enforcing a
# legal right or claim, for the functions of a court or tribunal, and
# for the investigation or prosecution of an offence. That describes
# what this application is for, so consent, notice and erasure-on-
# request do not govern the evidence held here.
#
# The exemption is drafted as Chapter II "except sub-sections (1) and
# (5) of section 8", so ACCOUNTABILITY and SECURITY SAFEGUARDS survive
# it and apply in full. Those are the obligations this application is
# built to meet.
#
# The practical consequence is that erasure is NOT offered on request.
# Destroying material subject to legal proceedings is spoliation. What
# is offered instead is a retention clock that starts when the matter
# closes, gated behind an explicit legal hold.
#
# Verify the exemption's scope against the gazette text before relying
# on it. Rule and section numbering shifted between the January 2025
# draft rules and the notified version.
# ──────────────────────────────────────────────

DPDP_ACT_NAME = "Digital Personal Data Protection Act, 2023"
DPDP_RULES_NAME = "Digital Personal Data Protection Rules, 2025"
DPDP_RULES_NOTIFIED = "13 November 2025"
DPDP_COMPLIANCE_DEADLINE = "13 May 2027"

# The lawful basis every evidence record in this application rests on.
DPDP_LEGAL_BASIS = (
    "s. 17(1)(a) DPDP Act 2023 — processing necessary for enforcing a "
    "legal right or claim. Read with s. 17(1)(b) where the processing "
    "is for the functions of a court or tribunal, and s. 17(1)(c) where "
    "it is for the investigation or prosecution of an offence."
)

DPDP_SURVIVING_OBLIGATIONS = (
    "s. 8(1) DPDP Act 2023 — the Data Fiduciary remains responsible for "
    "compliance in respect of processing undertaken by it or on its "
    "behalf.",
    "s. 8(5) DPDP Act 2023 — the Data Fiduciary shall protect personal "
    "data in its possession by taking reasonable security safeguards to "
    "prevent a personal data breach.",
)

# ──────────────────────────────────────────────
# Data Protection Officer / grievance contact
# ──────────────────────────────────────────────
# s. 8(9) requires the business contact information of the DPO (or the
# person able to answer questions about the processing) to be
# published; s. 8(10) requires an effective grievance mechanism.
# Set these per deployment — they appear in the footer and in every
# generated ROPA.
DPO_NAME = os.environ.get("EVIDENCEVAULT_DPO_NAME", "").strip()
DPO_EMAIL = os.environ.get("EVIDENCEVAULT_DPO_EMAIL", "").strip()
DPO_ADDRESS = os.environ.get("EVIDENCEVAULT_DPO_ADDRESS", "").strip()
GRIEVANCE_CHANNEL = os.environ.get("EVIDENCEVAULT_GRIEVANCE", "").strip()

DPO_NOT_CONFIGURED = (
    "Not configured — set EVIDENCEVAULT_DPO_NAME, "
    "EVIDENCEVAULT_DPO_EMAIL and EVIDENCEVAULT_DPO_ADDRESS. "
    "s. 8(9) DPDP Act requires this contact to be published."
)


def dpo_is_configured() -> bool:
    """True when enough DPO contact detail exists to publish."""
    return bool(DPO_NAME and DPO_EMAIL)


# ──────────────────────────────────────────────
# Retention
# ──────────────────────────────────────────────
# The clock starts when the matter closes, never while it is live.
DEFAULT_RETENTION_YEARS = int(
    os.environ.get("EVIDENCEVAULT_RETENTION_YEARS", "8")
)

MATTER_STATUS_ACTIVE = "active"
MATTER_STATUS_CLOSED = "closed"
MATTER_STATUS_DISPOSED = "disposed"

MATTER_STATUSES = [
    MATTER_STATUS_ACTIVE,
    MATTER_STATUS_CLOSED,
    MATTER_STATUS_DISPOSED,
]

MATTER_STATUS_LABELS = {
    MATTER_STATUS_ACTIVE: "Active — matter is live, retention clock not started",
    MATTER_STATUS_CLOSED: "Closed — clock running, appeal or review may follow",
    MATTER_STATUS_DISPOSED: "Disposed — finally decided, no proceeding pending",
}

LEGAL_HOLD_DEFAULT_REASON = (
    "Matter is live. Evidence subject to pending or contemplated "
    "proceedings must not be destroyed."
)

# ──────────────────────────────────────────────
# Cross-border transfer (s. 16 DPDP Act)
# ──────────────────────────────────────────────
# The optional AI assist is the only outbound path in the application.
# s. 16 permits transfer outside India except to countries the Central
# Government restricts by notification, so the obligation here is to
# keep a record of what was transferred and to say so before it happens.
AI_TRANSFER_RECIPIENT = "Anthropic PBC"
AI_TRANSFER_COUNTRY = "United States of America"
AI_TRANSFER_NOTICE = (
    "Enabling the AI assist transfers data outside India to "
    f"{AI_TRANSFER_RECIPIENT} ({AI_TRANSFER_COUNTRY}). Only redacted, "
    "non-identifying structural facts are sent — never the evidence "
    "file, a party name, a case number, a hash or a device identifier. "
    "Every transfer is recorded in the transfer register, which you can "
    "read on this page."
)

# ──────────────────────────────────────────────
# Legal Disclaimer
# ──────────────────────────────────────────────
LEGAL_DISCLAIMER = (
    "This certificate has been generated based on information provided by "
    "the user. The software does not independently verify the truth, "
    "authenticity, admissibility, or legal validity of the evidence. "
    "All certificates and reports should be reviewed and verified by a "
    "qualified legal professional before submission in any court of law."
)


# ──────────────────────────────────────────────
# Hashing provenance (P0-3)
# ──────────────────────────────────────────────
# Where the hash was computed is a fact about the evidence and belongs on
# the hash report. This build computes server-side with Python hashlib:
# Streamlit transfers the whole file to the server before any application
# code runs, so a browser-side digest would require a custom JavaScript
# component. See the [[VERIFY]] list for the recorded deviation.
HASH_COMPUTED_WHERE = "Server (Python hashlib, streaming)"

HASH_COMPUTED_NOTE = (
    "Computed on the server after upload, not in the browser. The file is "
    "read in 8 KB chunks so a large record never has to be held in memory "
    "in full."
)

# SHA-1 and MD5 are recorded because the Schedule lists them. Both are
# broken for collision resistance and neither should be relied on alone.
WEAK_ALGORITHMS = ("SHA-1", "MD5")

WEAK_ALGORITHM_WARNING = (
    "SHA-256 is the value to rely on. SHA-1 and MD5 are recorded because "
    "the Schedule lists them, but both are cryptographically broken for "
    "collision resistance — it is feasible to construct two different "
    "files sharing a SHA-1 or an MD5 value. Neither should be used on its "
    "own to establish that two records are the same."
)
