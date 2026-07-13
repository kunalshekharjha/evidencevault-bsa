"""
EvidenceVault BSA — AI Compliance Copilot Service.

Provides automated gap-checking against Section 63 BSA statutory
requirements and generative drafting of Part B certificate narratives.

ARCHITECTURE OVERVIEW
─────────────────────
1. Mock RAG Knowledge Base  — Simulated vector store of statutory rules
2. Metadata Sanitizer       — Privacy-safe extraction from EvidenceRecord
3. Gap Checker              — Validates metadata against BSA requirements
4. Generative Drafter       — Compiles Part B narrative in DRAFT state
5. Draft Lifecycle Manager  — Human-in-the-loop approval workflow

DATA PRIVACY BOUNDARY (CRITICAL)
─────────────────────────────────
This module NEVER receives, processes, or stores:
  • Raw file contents or binary data
  • The stored file path on disk
  • Raw metadata_json blobs

Only sanitized structural metadata (hashes, device fields, timestamps,
case context) and user-supplied text narratives are processed.
"""

from __future__ import annotations

import dataclasses
import json
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from config.settings import (
    BSA_REQUIRED_FIELDS,
    DRAFT_STATUS_APPROVED,
    DRAFT_STATUS_DRAFT,
    DRAFT_STATUS_FINALIZED,
    DRAFT_STATUS_REVIEWED,
    DRAFT_VALID_TRANSITIONS,
    LEGAL_DISCLAIMER,
)
from database.models import CopilotDraft, EvidenceRecord


# ══════════════════════════════════════════════════════════════
# 1. MOCK RAG KNOWLEDGE BASE
# ══════════════════════════════════════════════════════════════
# Simulates a vector store / retrieval-augmented generation
# pipeline.  Designed as an isolated interface that can be
# replaced with a real LLM or vector engine (e.g. ChromaDB,
# LangChain, Ollama) without changing the consumer API.
# ══════════════════════════════════════════════════════════════

class _StatutoryKnowledgeBase:
    """
    Mock vector store containing Section 63 BSA statutory rules
    and Pune Bar Association (2026) practice guidelines.

    In production, replace ``_KNOWLEDGE`` with embeddings in a
    real vector database and ``query()`` with semantic search.
    """

    _KNOWLEDGE: Dict[str, List[str]] = {
        # ── BSA Section 63 Core Rules ──
        "section_63_admissibility": [
            "Under Section 63(1) BSA 2023, the contents of electronic "
            "records may be proved by producing a computer output, provided "
            "conditions specified in subsection (2) are satisfied.",
            "Section 63(2) requires that the computer producing the output "
            "was used regularly to store or process information for "
            "activities regularly carried on by the person using it.",
        ],
        "section_63_certificate": [
            "Section 63(4) BSA 2023 mandates a certificate signed by a "
            "person occupying a responsible official position in relation "
            "to the operation of the relevant device or management of "
            "relevant activities.",
            "The certificate must identify the electronic record and "
            "describe the manner in which it was produced, giving "
            "particulars of the device involved.",
        ],
        "section_63_device_identification": [
            "Section 63(4)(c) requires the certificate to identify the "
            "electronic record to which it relates and describe the manner "
            "in which it was produced.",
            "The certificate must give particulars of any device involved "
            "in the production of the electronic record to show that the "
            "electronic record was produced by a computer.",
            "At minimum, a device identifier (IMEI, MAC address, serial "
            "number, or unique ID) must be documented to establish the "
            "provenance of the electronic record.",
        ],
        "section_63_hash_integrity": [
            "Best practice under Section 63(4)(c) requires that the "
            "cryptographic hash (SHA-256 preferred) of the electronic "
            "record be computed at the time of acquisition and documented "
            "in the certificate to prove integrity.",
            "The hash value serves as a digital fingerprint — any "
            "alteration to the electronic record will produce a different "
            "hash, thereby detecting tampering.",
        ],
        # ── Pune Bar Association 2026 Guidelines ──
        "pune_bar_2026_device_fields": [
            "Per Pune Bar Association Practice Direction 2026/ED-03, "
            "electronic evidence certificates should document: device "
            "make, model, serial number, IMEI (if mobile), MAC address "
            "(if networked), and cloud identifier (if cloud-stored).",
            "The Direction recommends documenting the chain of custody "
            "alongside the certificate to establish unbroken possession.",
        ],
        "pune_bar_2026_control_info": [
            "Practice Direction 2026/ED-03 Para 4.2 recommends documenting "
            "four control dimensions: (a) who owned the device, (b) who "
            "maintained it, (c) who managed it, and (d) who operated it "
            "at the material time.",
            "This information helps establish the reliability condition "
            "under Section 63(2)(b) BSA 2023.",
        ],
        "pune_bar_2026_narrative": [
            "Practice Direction 2026/ED-05 Para 6.1 advises that the "
            "Part B expert narrative should include: (a) a description of "
            "the extraction method, (b) hash verification results, "
            "(c) chain of custody confirmation, and (d) any limitations "
            "or caveats noted during examination.",
        ],
    }

    _FALLBACK = [
        "No specific statutory guidance found for this topic. "
        "Refer to Bharatiya Sakshya Adhiniyam 2023, Section 63 "
        "and accompanying Schedule for general requirements."
    ]

    def query(self, topic: str) -> List[str]:
        """
        Retrieve statutory excerpts relevant to the given topic.

        Parameters
        ----------
        topic : str
            A key or keyword to search the knowledge base.

        Returns
        -------
        list[str]
            Relevant statutory text passages, or a fallback if
            no match is found.
        """
        # Direct key match
        if topic in self._KNOWLEDGE:
            return self._KNOWLEDGE[topic]

        # Fuzzy keyword search across all entries
        topic_lower = topic.lower()
        results = []
        for key, passages in self._KNOWLEDGE.items():
            if topic_lower in key.lower():
                results.extend(passages)
            else:
                for passage in passages:
                    if topic_lower in passage.lower():
                        results.append(passage)

        return results if results else list(self._FALLBACK)


# Module-level singleton
_knowledge_base = _StatutoryKnowledgeBase()


def query_knowledge_base(topic: str) -> List[str]:
    """Public interface to the statutory knowledge base."""
    return _knowledge_base.query(topic)


# ══════════════════════════════════════════════════════════════
# 2. METADATA SANITIZER
# ══════════════════════════════════════════════════════════════
# PRIVACY BOUNDARY: This function enforces a strict whitelist.
# Only structural metadata fields are extracted.  Raw file
# contents, stored file paths, and metadata_json blobs are
# EXPLICITLY EXCLUDED to prevent any data leakage to the
# copilot analysis layer.
# ══════════════════════════════════════════════════════════════

# Fields that MUST NEVER be passed to the copilot
_BLOCKED_FIELDS = frozenset({
    "stored_path",      # Disk location of the raw file
    "metadata_json",    # Raw extracted metadata blob
})

# Fields safe for copilot analysis
_SAFE_FIELDS = frozenset({
    "id", "evidence_number", "file_name", "file_size", "file_type",
    "sha256_hash", "sha1_hash", "md5_hash",
    "description", "source_of_evidence", "date_received", "received_from",
    "device_type", "device_make", "device_model", "device_colour",
    "device_serial", "device_imei", "device_uin", "device_uid",
    "device_mac_address", "device_cloud_identifier",
    "device_owned_by", "device_maintained_by",
    "device_managed_by", "device_operated_by", "device_location",
    "upload_timestamp", "status",
    "case_number", "case_name", "matter_type",
})


def sanitize_evidence_metadata(evidence: EvidenceRecord) -> Dict[str, Any]:
    """
    Extract ONLY safe structural metadata from an EvidenceRecord.

    PRIVACY GUARANTEE: This function never includes raw file contents,
    stored file paths, or raw metadata JSON.  The returned dictionary
    contains only the fields listed in ``_SAFE_FIELDS``.

    Parameters
    ----------
    evidence : EvidenceRecord
        The evidence ORM object.

    Returns
    -------
    dict
        Sanitized metadata dictionary suitable for compliance analysis.
    """
    # Assertion-level safety check
    metadata: Dict[str, Any] = {}

    for field in _SAFE_FIELDS:
        # Case fields come from the relationship, not the evidence directly
        if field in ("case_number", "case_name", "matter_type"):
            case = evidence.case
            if case:
                metadata[field] = getattr(case, field, None)
            else:
                metadata[field] = None
        else:
            value = getattr(evidence, field, None)
            metadata[field] = value

    # Final safety assertion: ensure no blocked field slipped through
    for blocked in _BLOCKED_FIELDS:
        assert blocked not in metadata, (
            f"PRIVACY VIOLATION: blocked field '{blocked}' found in "
            f"sanitized metadata. This should never happen."
        )

    return metadata


# ══════════════════════════════════════════════════════════════
# 3. GAP CHECKER
# ══════════════════════════════════════════════════════════════
# Validates a sanitized metadata dictionary against Section 63
# BSA statutory requirements.  Returns structured findings with
# severity levels (CRITICAL, WARNING, INFO).
# ══════════════════════════════════════════════════════════════

@dataclasses.dataclass
class GapItem:
    """A single compliance gap finding."""
    severity: str        # "critical", "warning", "info"
    field: str           # Metadata field name
    description: str     # Human-readable description
    statutory_ref: str   # Legal reference


@dataclasses.dataclass
class ComplianceGapReport:
    """Structured compliance gap report."""
    evidence_id: str
    evidence_number: Optional[str]
    file_name: str
    items: List[GapItem]
    checked_at: datetime

    @property
    def critical_count(self) -> int:
        return sum(1 for item in self.items if item.severity == "critical")

    @property
    def warning_count(self) -> int:
        return sum(1 for item in self.items if item.severity == "warning")

    @property
    def info_count(self) -> int:
        return sum(1 for item in self.items if item.severity == "info")

    @property
    def overall_status(self) -> str:
        """
        Return overall compliance status:
        - ``compliant``  — no critical or warning gaps
        - ``at_risk``    — warnings but no critical gaps
        - ``deficient``  — one or more critical gaps
        """
        if self.critical_count > 0:
            return "deficient"
        if self.warning_count > 0:
            return "at_risk"
        return "compliant"

    def to_dict(self) -> Dict[str, Any]:
        """Serialize to a JSON-safe dictionary."""
        return {
            "evidence_id": self.evidence_id,
            "evidence_number": self.evidence_number,
            "file_name": self.file_name,
            "checked_at": self.checked_at.isoformat(),
            "overall_status": self.overall_status,
            "critical_count": self.critical_count,
            "warning_count": self.warning_count,
            "info_count": self.info_count,
            "items": [
                {
                    "severity": item.severity,
                    "field": item.field,
                    "description": item.description,
                    "statutory_ref": item.statutory_ref,
                }
                for item in self.items
            ],
        }


# Statutory reference mapping for gap findings
_STATUTORY_REFS = {
    "critical": "BSA 2023, Section 63(4)(c)",
    "warning": "BSA 2023, Section 63(2) / Schedule",
    "info": "Pune Bar Association Practice Direction 2026/ED-03",
}


def _is_empty(value: Any) -> bool:
    """Check if a metadata value is effectively empty."""
    if value is None:
        return True
    if isinstance(value, str) and not value.strip():
        return True
    return False


def _has_any_device_identifier(metadata: Dict[str, Any]) -> bool:
    """Check if at least one device identifier is present."""
    id_fields = [
        "device_imei", "device_uid", "device_serial",
        "device_mac_address", "device_uin", "device_cloud_identifier",
    ]
    return any(not _is_empty(metadata.get(f)) for f in id_fields)


def check_compliance_gaps(metadata: Dict[str, Any]) -> ComplianceGapReport:
    """
    Check a sanitized metadata dictionary against Section 63 BSA
    statutory requirements and return a structured gap report.

    Parameters
    ----------
    metadata : dict
        Sanitized metadata from ``sanitize_evidence_metadata()``.

    Returns
    -------
    ComplianceGapReport
        Structured findings with severity levels and statutory references.
    """
    items: List[GapItem] = []

    # ── Check each severity level ──
    for severity, fields in BSA_REQUIRED_FIELDS.items():
        statutory_ref = _STATUTORY_REFS[severity]
        for field_name, description in fields.items():
            if _is_empty(metadata.get(field_name)):
                items.append(GapItem(
                    severity=severity,
                    field=field_name,
                    description=f"Missing: {description}",
                    statutory_ref=statutory_ref,
                ))

    # ── Special rule: at least one device identifier must exist ──
    if not _has_any_device_identifier(metadata):
        # Retrieve relevant statutory guidance
        guidance = query_knowledge_base("section_63_device_identification")
        items.append(GapItem(
            severity="critical",
            field="device_identifier",
            description=(
                "No device identifier found. At least one of IMEI, MAC "
                "address, serial number, UID, UIN, or cloud identifier "
                "must be documented to establish provenance. "
                f"Guidance: {guidance[0][:120]}..."
            ),
            statutory_ref="BSA 2023, Section 63(4)(c)",
        ))

    return ComplianceGapReport(
        evidence_id=metadata.get("id", "unknown"),
        evidence_number=metadata.get("evidence_number"),
        file_name=metadata.get("file_name", "unknown"),
        items=items,
        checked_at=datetime.now(timezone.utc),
    )


# ══════════════════════════════════════════════════════════════
# 4. GENERATIVE DRAFTER
# ══════════════════════════════════════════════════════════════
# Template-based synthesis of Part B certificate narratives.
# Uses deterministic text compilation (not free-form LLM output)
# for reproducibility and auditability.
#
# HUMAN-IN-THE-LOOP: All drafts are created with status="draft"
# and MUST be explicitly approved by a human expert via
# ``approve_draft()`` before they can be used in certificates.
# ══════════════════════════════════════════════════════════════

def _format_device_block(metadata: Dict[str, Any]) -> str:
    """Compile the device identification section of the narrative."""
    lines = []

    device_type = metadata.get("device_type")
    if device_type:
        parts = [f"Device Type: {device_type}"]
        if metadata.get("device_make"):
            parts.append(f"Make: {metadata['device_make']}")
        if metadata.get("device_model"):
            parts.append(f"Model: {metadata['device_model']}")
        lines.append(", ".join(parts))

    # Identifiers
    id_fields = [
        ("device_serial", "Serial Number"),
        ("device_imei", "IMEI"),
        ("device_uid", "UID"),
        ("device_uin", "UIN"),
        ("device_mac_address", "MAC Address"),
        ("device_cloud_identifier", "Cloud Identifier"),
    ]
    id_parts = []
    for field, label in id_fields:
        val = metadata.get(field)
        if not _is_empty(val):
            id_parts.append(f"{label}: {val}")
    if id_parts:
        lines.append("Device Identifiers: " + "; ".join(id_parts))

    # Control information
    control_fields = [
        ("device_owned_by", "Owned by"),
        ("device_maintained_by", "Maintained by"),
        ("device_managed_by", "Managed by"),
        ("device_operated_by", "Operated by"),
    ]
    ctrl_parts = []
    for field, label in control_fields:
        val = metadata.get(field)
        if not _is_empty(val):
            ctrl_parts.append(f"{label}: {val}")
    if ctrl_parts:
        lines.append("Control Information: " + "; ".join(ctrl_parts))

    if metadata.get("device_location"):
        lines.append(f"Device Location: {metadata['device_location']}")

    return "\n".join(lines) if lines else "No device information available."


def _format_hash_block(metadata: Dict[str, Any]) -> str:
    """Compile the hash verification section of the narrative."""
    lines = []
    if metadata.get("sha256_hash"):
        lines.append(f"  SHA-256: {metadata['sha256_hash']}")
    if metadata.get("sha1_hash"):
        lines.append(f"  SHA-1:   {metadata['sha1_hash']}")
    if metadata.get("md5_hash"):
        lines.append(f"  MD5:     {metadata['md5_hash']}")
    return "\n".join(lines) if lines else "  No hash values recorded."


def generate_part_b_draft(
    metadata: Dict[str, Any],
    gap_report: ComplianceGapReport,
    user_narrative: str = "",
) -> str:
    """
    Generate a structured Part B certificate narrative draft.

    This function compiles validated technical parameters into a
    compliant narrative structure.  The output is ALWAYS a draft
    that requires human expert review and approval.

    Parameters
    ----------
    metadata : dict
        Sanitized evidence metadata.
    gap_report : ComplianceGapReport
        Results of the compliance gap check.
    user_narrative : str
        Optional free-text narrative provided by the expert.

    Returns
    -------
    str
        The generated Part B narrative draft text.
    """
    now = datetime.now(timezone.utc)
    evidence_num = metadata.get("evidence_number") or metadata.get("id", "N/A")[:8]
    file_name = metadata.get("file_name", "Unknown")
    case_num = metadata.get("case_number", "N/A")
    case_name = metadata.get("case_name", "N/A")

    # ── Build the narrative ──
    sections = []

    # Header
    sections.append(
        "PART B — EXPERT VERIFICATION NARRATIVE\n"
        "Bharatiya Sakshya Adhiniyam 2023, Section 63 Certificate\n"
        f"{'=' * 56}\n"
        f"[DRAFT — REQUIRES EXPERT REVIEW AND APPROVAL]\n"
        f"Generated: {now.strftime('%d %B %Y at %H:%M UTC')}\n"
    )

    # 1. Evidence Identification
    sections.append(
        "1. EVIDENCE IDENTIFICATION\n"
        f"   Evidence Number: {evidence_num}\n"
        f"   File Name:       {file_name}\n"
        f"   File Type:       {metadata.get('file_type', 'N/A')}\n"
        f"   File Size:       {metadata.get('file_size', 'N/A'):,} bytes\n"
        f"   Case:            {case_num} — {case_name}\n"
    )

    # 2. Hash Verification
    sections.append(
        "2. HASH VERIFICATION (Integrity Proof)\n"
        "   The following cryptographic hash values were computed at\n"
        "   the time of evidence ingestion:\n"
        f"{_format_hash_block(metadata)}\n"
    )

    # 3. Device Identification
    sections.append(
        "3. DEVICE IDENTIFICATION\n"
        f"   {_format_device_block(metadata)}\n"
    )

    # 4. Compliance Status
    status_text = {
        "compliant": "All statutory fields are documented.",
        "at_risk": "Some recommended fields are missing (see warnings below).",
        "deficient": "CRITICAL gaps identified — certificate may be deficient.",
    }
    sections.append(
        "4. COMPLIANCE STATUS\n"
        f"   Overall: {gap_report.overall_status.upper()}\n"
        f"   {status_text.get(gap_report.overall_status, 'Unknown')}\n"
        f"   Critical: {gap_report.critical_count} | "
        f"Warnings: {gap_report.warning_count} | "
        f"Info: {gap_report.info_count}\n"
    )

    # Include gap details if any
    if gap_report.items:
        gap_lines = []
        for item in gap_report.items:
            gap_lines.append(
                f"   [{item.severity.upper()}] {item.field}: "
                f"{item.description}\n"
                f"     Reference: {item.statutory_ref}"
            )
        sections.append(
            "   Findings:\n" + "\n".join(gap_lines) + "\n"
        )

    # 5. Expert Narrative
    if user_narrative.strip():
        sections.append(
            "5. EXPERT NARRATIVE\n"
            f"   {user_narrative.strip()}\n"
        )
    else:
        sections.append(
            "5. EXPERT NARRATIVE\n"
            "   [Expert to provide examination narrative here]\n"
        )

    # 6. Disclaimer
    sections.append(
        "6. DISCLAIMER\n"
        f"   {LEGAL_DISCLAIMER}\n"
    )

    # Footer
    sections.append(
        f"{'=' * 56}\n"
        "SIGNATURE: ________________________  DATE: ____________\n"
        "           (Expert Name & Designation)\n"
        "\n[This draft requires explicit review and approval before\n"
        " it may be attached to a Section 63 certificate.]"
    )

    return "\n".join(sections)


# ══════════════════════════════════════════════════════════════
# 5. DRAFT LIFECYCLE MANAGER
# ══════════════════════════════════════════════════════════════
# Human-in-the-loop workflow:
#   save_draft()    → creates record with status="draft"
#   update_draft()  → updates edited_text (any status except finalized)
#   transition()    → moves draft through lifecycle states
#   approve_draft() → convenience wrapper for → approved
# ══════════════════════════════════════════════════════════════

def save_draft(
    evidence_id: str,
    draft_type: str,
    generated_text: str,
    session: Session,
    gap_report: Optional[ComplianceGapReport] = None,
    user_narrative: Optional[str] = None,
) -> CopilotDraft:
    """
    Persist a new copilot draft with status='draft'.

    The draft MUST be reviewed and approved by a human expert
    before it can be used in a certificate.

    Parameters
    ----------
    evidence_id : str
        ID of the associated evidence record.
    draft_type : str
        Type of draft: 'part_b_narrative' or 'compliance_report'.
    generated_text : str
        The AI-generated text content.
    session : Session
        Database session.
    gap_report : ComplianceGapReport, optional
        Compliance gap findings to serialize and store.
    user_narrative : str, optional
        User's input narrative.

    Returns
    -------
    CopilotDraft
        The persisted draft record.
    """
    draft = CopilotDraft(
        evidence_id=evidence_id,
        draft_type=draft_type,
        generated_text=generated_text,
        gap_report_json=json.dumps(gap_report.to_dict()) if gap_report else None,
        user_narrative=user_narrative,
        status=DRAFT_STATUS_DRAFT,
    )
    session.add(draft)
    session.flush()
    return draft


def update_draft_text(
    draft_id: str,
    edited_text: str,
    session: Session,
) -> CopilotDraft:
    """
    Update the human-edited text of a draft.

    Cannot update a finalized draft.

    Raises
    ------
    ValueError
        If the draft is finalized or not found.
    """
    draft = session.query(CopilotDraft).get(draft_id)
    if not draft:
        raise ValueError(f"Draft {draft_id} not found.")
    if draft.status == DRAFT_STATUS_FINALIZED:
        raise ValueError("Cannot edit a finalized draft.")

    draft.edited_text = edited_text
    session.flush()
    return draft


def transition_draft(
    draft_id: str,
    new_status: str,
    session: Session,
    reviewed_by: Optional[str] = None,
) -> CopilotDraft:
    """
    Transition a draft to a new lifecycle state.

    Valid transitions:
        draft → reviewed
        reviewed → approved | draft
        approved → finalized | reviewed
        finalized → (terminal)

    Parameters
    ----------
    draft_id : str
    new_status : str
    session : Session
    reviewed_by : str, optional
        Name of the person reviewing/approving.

    Raises
    ------
    ValueError
        If the transition is invalid or draft not found.
    """
    draft = session.query(CopilotDraft).get(draft_id)
    if not draft:
        raise ValueError(f"Draft {draft_id} not found.")

    valid_next = DRAFT_VALID_TRANSITIONS.get(draft.status, [])
    if new_status not in valid_next:
        raise ValueError(
            f"Invalid transition: {draft.status} → {new_status}. "
            f"Valid next states: {valid_next}"
        )

    draft.status = new_status

    if reviewed_by:
        draft.reviewed_by = reviewed_by

    if new_status == DRAFT_STATUS_APPROVED:
        draft.approved_at = datetime.now(timezone.utc)

    session.flush()
    return draft


def approve_draft(
    draft_id: str,
    session: Session,
    approved_by: str,
) -> CopilotDraft:
    """
    Convenience function: mark a reviewed draft as approved.

    This is the explicit human-in-the-loop approval step.
    The draft must be in 'reviewed' status.

    Parameters
    ----------
    draft_id : str
    session : Session
    approved_by : str
        Name of the approving expert.

    Returns
    -------
    CopilotDraft
    """
    return transition_draft(
        draft_id=draft_id,
        new_status=DRAFT_STATUS_APPROVED,
        session=session,
        reviewed_by=approved_by,
    )


def get_drafts_for_evidence(
    evidence_id: str,
    session: Session,
) -> List[CopilotDraft]:
    """Retrieve all copilot drafts for an evidence record."""
    return (
        session.query(CopilotDraft)
        .filter_by(evidence_id=evidence_id)
        .order_by(CopilotDraft.created_at.desc())
        .all()
    )
