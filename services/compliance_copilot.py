"""
EvidenceVault BSA — AI Compliance Copilot Service.

Provides automated gap-checking against Section 63 BSA statutory
requirements and structured drafting of Part B certificate narratives.

ARCHITECTURE OVERVIEW
─────────────────────
1. Statutory Knowledge Base — curated corpus of real authorities
2. Metadata Sanitizer       — privacy-safe extraction from EvidenceRecord
3. Gap Checker              — validates metadata, grounding every finding
4. Deterministic Drafter    — compiles Part B narrative in DRAFT state
5. Draft Lifecycle Manager  — human-in-the-loop approval workflow

DATA PRIVACY BOUNDARY (CRITICAL)
─────────────────────────────────
This module NEVER receives, processes, or stores:
  • Raw file contents or binary data
  • The stored file path on disk
  • Raw metadata_json blobs

Only sanitized structural metadata (hashes, device fields, timestamps,
case context) and user-supplied text narratives are processed.

CHAIN OF CUSTODY
────────────────
Every copilot action — draft generation, and each acceptance or
rejection by a human expert — is written into the chain of custody
via ``services.coc_service``.  The custody log is the record of what
the tool suggested and what the human decided.
"""

from __future__ import annotations

import dataclasses
import json
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from config.settings import (
    AI_SUGGESTION_LABEL,
    BSA_FIELD_AUTHORITY,
    BSA_REQUIRED_FIELDS,
    COC_EVENT_COPILOT_AI_CALL,
    COC_EVENT_COPILOT_APPROVED,
    COC_EVENT_COPILOT_FINALIZED,
    COC_EVENT_COPILOT_GENERATED,
    COC_EVENT_COPILOT_REJECTED,
    COC_EVENT_COPILOT_REVIEWED,
    DRAFT_STATUS_APPROVED,
    DRAFT_STATUS_DRAFT,
    DRAFT_STATUS_FINALIZED,
    DRAFT_STATUS_REVIEWED,
    DRAFT_VALID_TRANSITIONS,
    LEGAL_DISCLAIMER,
)
from database.models import CopilotDraft, EvidenceRecord
from services.coc_service import create_coc_event


# ══════════════════════════════════════════════════════════════
# 1. STATUTORY KNOWLEDGE BASE
# ══════════════════════════════════════════════════════════════
# A curated, static corpus of the authorities this tool relies on.
# Retrieval happens at query time against this corpus; nothing is
# trained on case data and no evidence ever enters the corpus.
#
# PROVENANCE RULE
# ───────────────
# Every passage below is a PARAPHRASE or a statement of HOLDING,
# never a verbatim quotation, and each is bound to a full formal
# citation so a reader can check the primary source.  Do not add a
# passage here without a citation resolving to a real authority.
# ══════════════════════════════════════════════════════════════


@dataclasses.dataclass(frozen=True)
class Authority:
    """A single legal authority and the passages drawn from it."""

    key: str
    citation: str        # Full formal citation
    short_cite: str      # Compact form for inline display
    nature: str          # "statute" | "judgment"
    passages: tuple      # tuple[str, ...] — paraphrase / holding


# ── Full formal citations ──
_CITE_BSA_63 = "Bharatiya Sakshya Adhiniyam, 2023, s. 63"
_CITE_BSA_63_2 = "Bharatiya Sakshya Adhiniyam, 2023, s. 63(2)"
_CITE_BSA_63_4 = "Bharatiya Sakshya Adhiniyam, 2023, s. 63(4)"
_CITE_BSA_63_4_C = "Bharatiya Sakshya Adhiniyam, 2023, s. 63(4)(c)"
_CITE_BSA_SCHEDULE = "Bharatiya Sakshya Adhiniyam, 2023, the Schedule"
_CITE_BSA_39 = "Bharatiya Sakshya Adhiniyam, 2023, ss. 39(1) and 39(2)"
_CITE_IT_79A = "Information Technology Act, 2000, s. 79A"
_CITE_PUNE_BAR = (
    "Pune Bar Assn. v. Union of India, 2026 SCC OnLine SC 1297, "
    "W.P.(C) No. 599/2026, decided 22 May 2026 "
    "(Surya Kant CJ, Bagchi and Pancholi JJ)"
)


class _StatutoryKnowledgeBase:
    """
    Static corpus of statutory and case-law authorities relevant to
    Section 63 BSA electronic-evidence certification.

    Retrieval is a deterministic keyword lookup over this corpus. It is
    deliberately simple so that every finding the tool produces can be
    traced back to a named authority.
    """

    _AUTHORITIES: Dict[str, Authority] = {
        # ── BSA Section 63 — admissibility ──
        "section_63_admissibility": Authority(
            key="section_63_admissibility",
            citation=_CITE_BSA_63,
            short_cite="BSA 2023, s. 63",
            nature="statute",
            passages=(
                "Paraphrase: the contents of an electronic record may be "
                "proved by producing a computer output, provided the "
                "conditions in s. 63(2) are satisfied.",
                "Paraphrase: s. 63(2) requires that the computer was used "
                "regularly to store or process information for activities "
                "regularly carried on by the person having lawful control "
                "over its use.",
            ),
        ),
        # ── BSA Section 63(4) — the certificate ──
        "section_63_certificate": Authority(
            key="section_63_certificate",
            citation=_CITE_BSA_63_4_C,
            short_cite="BSA 2023, s. 63(4)(c)",
            nature="statute",
            passages=(
                "s. 63(4)(c) BSA 2023 requires the certificate to be "
                "'purporting to be signed by a person in charge of the "
                "computer or communication device or the management of the "
                "relevant activities (whichever is appropriate) and an "
                "expert'.",
                "DUAL SIGNATURE: the BSA requires TWO signatories — the "
                "person in charge of the device or of the management of the "
                "relevant activities, AND an expert. Part A is signed by the "
                "person in charge; Part B is signed by the expert.",
                "This is the key departure from the repealed s. 65B(4) of "
                "the Indian Evidence Act 1872, which required only the "
                "responsible person and no independent expert. Certificates "
                "drafted to the old s. 65B(4) pattern, with a single "
                "signatory and no expert, do not satisfy s. 63(4)(c) BSA.",
                "Paraphrase: the certificate must identify the electronic "
                "record, describe the manner in which it was produced, and "
                "give particulars of the device involved.",
            ),
        ),
        # ── BSA Section 63(4)(c) + Schedule — device particulars ──
        "section_63_device_identification": Authority(
            key="section_63_device_identification",
            citation=_CITE_BSA_63_4_C + "; " + _CITE_BSA_SCHEDULE,
            short_cite="BSA 2023, s. 63(4)(c) and the Schedule",
            nature="statute",
            passages=(
                "Paraphrase: the certificate must identify the electronic "
                "record to which it relates and describe the manner in "
                "which it was produced.",
                "Paraphrase: particulars of any device involved in the "
                "production of the electronic record must be given, so as "
                "to show that the record was produced by a computer.",
                "Practice note: at least one device identifier (IMEI, MAC "
                "address, serial number, UID, UIN or cloud identifier) "
                "should be recorded, since the Schedule calls for "
                "particulars sufficient to identify the source device.",
            ),
        ),
        # ── BSA Schedule — control and reliability fields ──
        "schedule_control_information": Authority(
            key="schedule_control_information",
            citation=_CITE_BSA_SCHEDULE + "; " + _CITE_BSA_63_2,
            short_cite="BSA 2023, the Schedule; s. 63(2)",
            nature="statute",
            passages=(
                "Paraphrase: the Schedule calls for particulars of the "
                "person who owned, maintained, managed or operated the "
                "device at the material time.",
                "Paraphrase: recording who had lawful control of the device "
                "supports the reliability condition in s. 63(2).",
            ),
        ),
        # ── Hash / integrity ──
        "section_63_hash_integrity": Authority(
            key="section_63_hash_integrity",
            citation=_CITE_BSA_63_4_C + "; " + _CITE_BSA_SCHEDULE,
            short_cite="BSA 2023, s. 63(4)(c) and the Schedule",
            nature="statute",
            passages=(
                "Paraphrase: the Schedule contemplates that the hash value "
                "of the electronic record be stated in the certificate.",
                "Practice note: a cryptographic hash (SHA-256 preferred) "
                "computed at the time of acquisition acts as a digital "
                "fingerprint — any later alteration produces a different "
                "hash, which is what makes tampering detectable.",
            ),
        ),
        # ── Pune Bar Assn. — who may sign Part B ──
        "pune_bar_2026_part_b_signatory": Authority(
            key="pune_bar_2026_part_b_signatory",
            citation=_CITE_PUNE_BAR,
            short_cite="Pune Bar Assn. v. Union of India (SC, 22 May 2026)",
            nature="judgment",
            passages=(
                "Holding: the Court upheld the constitutional validity of "
                "s. 63(4) BSA 2023 and the Schedule.",
                "Holding: the Court disagreed with the Madras High Court in "
                "R. v. B & Anr. that Part B of the certificate may be signed "
                "only by an Examiner of Electronic Evidence notified under "
                "s. 79A of the Information Technology Act, 2000.",
                "Holding: reading ss. 39(1) and 39(2) BSA harmoniously, a "
                "person with special skill in computer science or cyber "
                "forensics may qualify to sign Part B, subject to the court "
                "being satisfied on reliable material as to that expertise.",
            ),
        ),
        # ── Expert qualification ──
        "expert_qualification": Authority(
            key="expert_qualification",
            citation=_CITE_BSA_39 + "; " + _CITE_IT_79A + "; " + _CITE_PUNE_BAR,
            short_cite="BSA 2023, ss. 39(1)-(2); IT Act 2000, s. 79A",
            nature="statute",
            passages=(
                "Paraphrase: s. 39 BSA governs the opinion of persons with "
                "special skill; s. 39(2) addresses the opinion of an "
                "Examiner of Electronic Evidence.",
                "Paraphrase: s. 79A of the IT Act 2000 provides for the "
                "notification of Examiners of Electronic Evidence.",
                "Holding (Pune Bar Assn., 22 May 2026): notification under "
                "s. 79A is not the only route to signing Part B; special "
                "skill in computer science or cyber forensics may suffice "
                "where the court is satisfied on reliable material.",
            ),
        ),
    }

    _FALLBACK_AUTHORITY = Authority(
        key="_fallback",
        citation=_CITE_BSA_63 + "; " + _CITE_BSA_SCHEDULE,
        short_cite="BSA 2023, s. 63 and the Schedule",
        nature="statute",
        passages=(
            "No specific authority is indexed for this topic. Refer to s. 63 "
            "of the Bharatiya Sakshya Adhiniyam 2023 and the accompanying "
            "Schedule for the general requirements.",
        ),
    )

    def get(self, key: str) -> Authority:
        """Return the Authority for an exact topic key, or the fallback."""
        return self._AUTHORITIES.get(key, self._FALLBACK_AUTHORITY)

    def query(self, topic: str) -> List[str]:
        """
        Retrieve passages relevant to the given topic.

        Exact key match first, then substring search over keys and
        passage text.  Returns the fallback passage if nothing matches.
        """
        if topic in self._AUTHORITIES:
            return list(self._AUTHORITIES[topic].passages)

        topic_lower = topic.lower()
        results: List[str] = []
        for key, authority in self._AUTHORITIES.items():
            if topic_lower in key.lower():
                results.extend(authority.passages)
            else:
                for passage in authority.passages:
                    if topic_lower in passage.lower():
                        results.append(passage)

        return results if results else list(self._FALLBACK_AUTHORITY.passages)


# Module-level singleton
_knowledge_base = _StatutoryKnowledgeBase()


def query_knowledge_base(topic: str) -> List[str]:
    """Public interface to the statutory knowledge base (passages only)."""
    return _knowledge_base.query(topic)


def get_authority(key: str) -> Authority:
    """Return the full Authority record (citation + passages) for a topic."""
    return _knowledge_base.get(key)


def all_authorities() -> List[Authority]:
    """Return every authority in the corpus, for display and audit."""
    return list(_StatutoryKnowledgeBase._AUTHORITIES.values())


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
#
# GROUNDING: every finding carries the full citation and the
# untruncated passages of the authority it rests on.
# ══════════════════════════════════════════════════════════════


@dataclasses.dataclass
class GapItem:
    """A single compliance gap finding, grounded in a named authority."""

    severity: str        # "critical", "warning", "info"
    field: str           # Metadata field name
    description: str     # Human-readable description
    statutory_ref: str   # Short-form legal reference (display)
    authority_key: str = ""              # Knowledge base key
    authority_citation: str = ""         # Full formal citation
    authority_nature: str = ""           # "statute" | "judgment"
    grounding_passages: List[str] = dataclasses.field(default_factory=list)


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

    @property
    def authorities_relied_on(self) -> List[str]:
        """Distinct full citations behind the findings, in first-seen order."""
        seen: List[str] = []
        for item in self.items:
            if item.authority_citation and item.authority_citation not in seen:
                seen.append(item.authority_citation)
        return seen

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
            "label": AI_SUGGESTION_LABEL,
            "authorities_relied_on": self.authorities_relied_on,
            "items": [
                {
                    "severity": item.severity,
                    "field": item.field,
                    "description": item.description,
                    "statutory_ref": item.statutory_ref,
                    "authority_key": item.authority_key,
                    "authority_citation": item.authority_citation,
                    "authority_nature": item.authority_nature,
                    "grounding_passages": list(item.grounding_passages),
                }
                for item in self.items
            ],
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


def _build_gap_item(severity: str, field_name: str, description: str) -> GapItem:
    """
    Construct a GapItem grounded in the authority mapped to ``field_name``.

    Every finding goes through here, so no finding can be produced
    without an authority attached to it.
    """
    authority_key = BSA_FIELD_AUTHORITY.get(field_name, "")
    authority = get_authority(authority_key) if authority_key else get_authority("")

    return GapItem(
        severity=severity,
        field=field_name,
        description=description,
        statutory_ref=authority.short_cite,
        authority_key=authority.key,
        authority_citation=authority.citation,
        authority_nature=authority.nature,
        grounding_passages=list(authority.passages),
    )


def _part_b_is_unsigned(certificate: Any) -> bool:
    """True if a certificate exists but carries no expert signatory."""
    if certificate is None:
        return False
    return _is_empty(getattr(certificate, "expert_name", None))


def check_compliance_gaps(
    metadata: Dict[str, Any],
    certificate: Any = None,
) -> ComplianceGapReport:
    """
    Check a sanitized metadata dictionary against Section 63 BSA
    statutory requirements and return a structured gap report.

    Every finding carries the full citation and untruncated grounding
    passages of the authority it rests on.

    Parameters
    ----------
    metadata : dict
        Sanitized metadata from ``sanitize_evidence_metadata()``.
    certificate : CertificateRecord, optional
        The certificate issued for this evidence, if one exists. Passing
        it enables the Part B dual-signature check. When it is ``None``
        no certificate has been drawn up yet, so there is nothing for
        that rule to find and it does not fire.

    Returns
    -------
    ComplianceGapReport
        Structured findings with severity levels and grounded authorities.
    """
    items: List[GapItem] = []

    # ── Check each severity level ──
    for severity, fields in BSA_REQUIRED_FIELDS.items():
        for field_name, description in fields.items():
            if _is_empty(metadata.get(field_name)):
                items.append(_build_gap_item(
                    severity=severity,
                    field_name=field_name,
                    description=f"Missing: {description}",
                ))

    # ── Special rule: at least one device identifier must exist ──
    if not _has_any_device_identifier(metadata):
        items.append(_build_gap_item(
            severity="critical",
            field_name="device_identifier",
            description=(
                "No device identifier found. At least one of IMEI, MAC "
                "address, serial number, UID, UIN, or cloud identifier "
                "must be documented to establish provenance."
            ),
        ))

    # ── Part B dual-signature rule (only once a certificate exists) ──
    # Not a schema constraint: primary electronic evidence under ss. 57
    # and 61 needs no s. 63(4) certificate at all, and whether Part B is
    # necessary is fact-dependent. So this flags, it does not block.
    if _part_b_is_unsigned(certificate):
        items.append(_build_gap_item(
            severity="critical",
            field_name="part_b_expert_signature",
            description=(
                "Part B unsigned. s. 63(4)(c) requires signature by the "
                "person in charge of the computer or communication device "
                "or the management of the relevant activities (whichever "
                "is appropriate) AND an expert. A Part A-only certificate "
                "follows the repealed s. 65B(4) single-signatory pattern "
                "and is liable to be held defective."
            ),
        ))

    return ComplianceGapReport(
        evidence_id=metadata.get("id", "unknown"),
        evidence_number=metadata.get("evidence_number"),
        file_name=metadata.get("file_name", "unknown"),
        items=items,
        checked_at=datetime.now(timezone.utc),
    )


# ══════════════════════════════════════════════════════════════
# 4. DETERMINISTIC DRAFTER
# ══════════════════════════════════════════════════════════════
# Template-based synthesis of Part B certificate narratives.
# Deterministic text compilation (not free-form model output) for
# reproducibility and auditability.  Runs fully offline.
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


def _format_findings_block(gap_report: ComplianceGapReport) -> str:
    """
    Render each finding with its full citation and grounding passages.

    Nothing is truncated: the reader sees the authority the finding
    rests on, in full.
    """
    blocks = []
    for item in gap_report.items:
        lines = [
            f"   [{item.severity.upper()}] {item.field}",
            f"     {item.description}",
            f"     Authority: {item.authority_citation}",
        ]
        for passage in item.grounding_passages:
            lines.append(f"       - {passage}")
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks)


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

    sections = []

    # Header
    sections.append(
        "PART B — EXPERT VERIFICATION NARRATIVE\n"
        "Bharatiya Sakshya Adhiniyam 2023, Section 63 Certificate\n"
        f"{'=' * 56}\n"
        f"[DRAFT — REQUIRES EXPERT REVIEW AND APPROVAL]\n"
        f"{AI_SUGGESTION_LABEL}\n"
        f"Generated: {now.strftime('%d %B %Y at %H:%M UTC')}\n"
    )

    # 1. Evidence Identification
    file_size = metadata.get("file_size")
    size_text = f"{file_size:,} bytes" if isinstance(file_size, int) else "N/A"
    sections.append(
        "1. EVIDENCE IDENTIFICATION\n"
        f"   Evidence Number: {evidence_num}\n"
        f"   File Name:       {file_name}\n"
        f"   File Type:       {metadata.get('file_type', 'N/A')}\n"
        f"   File Size:       {size_text}\n"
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
        "at_risk": "Some recommended fields are missing (see findings below).",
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

    # Findings, each grounded in its authority
    if gap_report.items:
        sections.append(
            "   FINDINGS AND SUPPORTING AUTHORITY\n"
            "   (each finding is a suggestion for expert verification)\n\n"
            + _format_findings_block(gap_report) + "\n"
        )

        sections.append(
            "   AUTHORITIES RELIED ON\n"
            + "\n".join(
                f"     {i}. {c}"
                for i, c in enumerate(gap_report.authorities_relied_on, 1)
            )
            + "\n"
        )

    # 5. Who may sign Part B
    signatory = get_authority("pune_bar_2026_part_b_signatory")
    qualification = get_authority("expert_qualification")
    sections.append(
        "5. QUALIFICATION OF THE PART B SIGNATORY\n"
        "   Guidance on who may sign this Part B narrative:\n"
        + "\n".join(f"     - {p}" for p in signatory.passages)
        + f"\n     Authority: {signatory.citation}\n"
        + "\n".join(f"     - {p}" for p in qualification.passages)
        + f"\n     Authority: {qualification.citation}\n"
    )

    # 6. Expert Narrative
    if user_narrative.strip():
        sections.append(
            "6. EXPERT NARRATIVE\n"
            f"   {user_narrative.strip()}\n"
        )
    else:
        sections.append(
            "6. EXPERT NARRATIVE\n"
            "   [Expert to provide examination narrative here]\n"
        )

    # 7. Disclaimer
    sections.append(
        "7. DISCLAIMER\n"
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
#
# Every state change is written to the chain of custody, so the
# custody log shows what the copilot proposed and what the human
# expert accepted or rejected.
# ══════════════════════════════════════════════════════════════


def _log_copilot_event(
    session: Session,
    evidence_id: str,
    event_type: str,
    remarks: str,
    person_handling: Optional[str] = None,
) -> None:
    """
    Write a copilot action into the chain of custody.

    Deliberately not wrapped in a try/except: the custody entry and the
    draft state change belong to the same transaction, so if the log
    cannot be written the state change must not be committed either.
    """
    create_coc_event(
        evidence_id=evidence_id,
        event_type=event_type,
        session=session,
        person_handling=person_handling,
        remarks=remarks,
    )


def save_draft(
    evidence_id: str,
    draft_type: str,
    generated_text: str,
    session: Session,
    gap_report: Optional[ComplianceGapReport] = None,
    user_narrative: Optional[str] = None,
    generated_by: Optional[str] = None,
) -> CopilotDraft:
    """
    Persist a new copilot draft with status='draft' and log the
    generation to the chain of custody.

    The draft MUST be reviewed and approved by a human expert
    before it can be used in a certificate.

    Parameters
    ----------
    evidence_id : str
        ID of the associated evidence record.
    draft_type : str
        Type of draft: 'part_b_narrative' or 'compliance_report'.
    generated_text : str
        The generated text content.
    session : Session
        Database session.
    gap_report : ComplianceGapReport, optional
        Compliance gap findings to serialize and store.
    user_narrative : str, optional
        User's input narrative.
    generated_by : str, optional
        Person who requested the draft.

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

    # ── Chain of custody: record that a suggestion was produced ──
    if gap_report is not None:
        summary = (
            f"{len(gap_report.items)} finding(s): "
            f"{gap_report.critical_count} critical, "
            f"{gap_report.warning_count} warning, "
            f"{gap_report.info_count} info; "
            f"overall {gap_report.overall_status.upper()}"
        )
    else:
        summary = "no gap report attached"

    _log_copilot_event(
        session=session,
        evidence_id=evidence_id,
        event_type=COC_EVENT_COPILOT_GENERATED,
        person_handling=generated_by,
        remarks=(
            f"Copilot generated a '{draft_type}' draft "
            f"(draft {draft.id[:8]}, status DRAFT). {summary}. "
            f"Not yet reviewed by a human expert. {AI_SUGGESTION_LABEL}"
        ),
    )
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
    draft = session.get(CopilotDraft, draft_id)
    if not draft:
        raise ValueError(f"Draft {draft_id} not found.")
    if draft.status == DRAFT_STATUS_FINALIZED:
        raise ValueError("Cannot edit a finalized draft.")

    draft.edited_text = edited_text
    session.flush()
    return draft


# Maps a destination status to the custody event that records it.
_TRANSITION_EVENTS = {
    DRAFT_STATUS_REVIEWED: (
        COC_EVENT_COPILOT_REVIEWED,
        "reviewed the copilot suggestion and advanced it to REVIEWED",
    ),
    DRAFT_STATUS_APPROVED: (
        COC_EVENT_COPILOT_APPROVED,
        "ACCEPTED the copilot suggestion and approved it for use",
    ),
    DRAFT_STATUS_FINALIZED: (
        COC_EVENT_COPILOT_FINALIZED,
        "finalized the approved narrative; the draft is now locked",
    ),
    DRAFT_STATUS_DRAFT: (
        COC_EVENT_COPILOT_REJECTED,
        "REJECTED the copilot suggestion and sent it back for editing",
    ),
}


def transition_draft(
    draft_id: str,
    new_status: str,
    session: Session,
    reviewed_by: Optional[str] = None,
) -> CopilotDraft:
    """
    Transition a draft to a new lifecycle state and log the decision
    to the chain of custody.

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
        Name of the person performing this transition. It is recorded
        against the role the transition represents — reviewer, approver
        or finalizer — never written over an earlier role's name.

    Raises
    ------
    ValueError
        If the transition is invalid or draft not found.
    """
    draft = session.get(CopilotDraft, draft_id)
    if not draft:
        raise ValueError(f"Draft {draft_id} not found.")

    previous_status = draft.status
    valid_next = DRAFT_VALID_TRANSITIONS.get(draft.status, [])
    if new_status not in valid_next:
        raise ValueError(
            f"Invalid transition: {draft.status} → {new_status}. "
            f"Valid next states: {valid_next}"
        )

    draft.status = new_status

    # Each role gets its own column. Rejection (back to DRAFT) records
    # no name on the draft — the decision and its author live in the
    # custody log, and the earlier reviewer's name still stands.
    now = datetime.now(timezone.utc)
    if reviewed_by:
        if new_status == DRAFT_STATUS_REVIEWED:
            draft.reviewed_by = reviewed_by
        elif new_status == DRAFT_STATUS_APPROVED:
            draft.approved_by = reviewed_by
        elif new_status == DRAFT_STATUS_FINALIZED:
            draft.finalized_by = reviewed_by

    if new_status == DRAFT_STATUS_APPROVED:
        draft.approved_at = now
    elif new_status == DRAFT_STATUS_FINALIZED:
        draft.finalized_at = now

    session.flush()

    # ── Chain of custody: record the human decision ──
    event_type, action_text = _TRANSITION_EVENTS.get(
        new_status, (COC_EVENT_COPILOT_REVIEWED, f"moved the draft to {new_status}")
    )
    actor = reviewed_by or draft.approved_by or draft.reviewed_by
    who = actor or "Unnamed reviewer"
    _log_copilot_event(
        session=session,
        evidence_id=draft.evidence_id,
        event_type=event_type,
        person_handling=actor,
        remarks=(
            f"{who} {action_text} "
            f"(draft {draft.id[:8]}, {previous_status.upper()} → "
            f"{new_status.upper()})."
        ),
    )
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


def log_ai_assist_event(
    session: Session,
    evidence_id: str,
    result: Any,
    person_handling: Optional[str] = None,
) -> None:
    """
    Record an AI-assist attempt in the chain of custody.

    Logged whether the call succeeded or fell back, so the custody
    record shows when the optional AI step was invoked and exactly what
    crossed the network boundary.

    Parameters
    ----------
    result : services.ai_assist.AIAssistResult
    """
    if getattr(result, "used_ai", False):
        transmission = getattr(result, "transmission", None)
        boundary = transmission.summary() if transmission else "no record"
        extra = getattr(result, "additional_findings", []) or []
        remarks = (
            f"AI assist invoked and used. {boundary} "
            f"The model raised {len(extra)} additional concern(s). "
            f"{AI_SUGGESTION_LABEL}"
        )
    else:
        reason = getattr(result, "failure_reason", None) or "unknown"
        remarks = (
            f"AI assist not used ({reason}); the deterministic offline "
            f"draft was retained. No content was accepted from any "
            f"external model."
        )

    _log_copilot_event(
        session=session,
        evidence_id=evidence_id,
        event_type=COC_EVENT_COPILOT_AI_CALL,
        person_handling=person_handling,
        remarks=remarks,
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


def get_finalized_draft(
    evidence_id: str,
    session: Session,
) -> Optional[CopilotDraft]:
    """
    Return the most recent FINALIZED Part B draft for an evidence
    record, or ``None`` if the expert has not finalized one.

    Used by the export service to decide whether a bundle may be built.
    """
    return (
        session.query(CopilotDraft)
        .filter_by(evidence_id=evidence_id, status=DRAFT_STATUS_FINALIZED)
        .order_by(CopilotDraft.updated_at.desc())
        .first()
    )
