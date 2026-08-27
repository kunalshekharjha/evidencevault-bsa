"""
EvidenceVault BSA — Application Configuration & Constants.

Centralises all configurable values so they can be adjusted
in a single place without touching business logic.
"""

import enum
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

PAGES = [
    PAGE_CASES,
    PAGE_INTAKE,
    PAGE_REGISTER,
    PAGE_COC,
    PAGE_CERTIFICATE,
    PAGE_COPILOT,
    PAGE_EXPORT,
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
