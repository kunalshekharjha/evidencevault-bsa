"""
EvidenceVault BSA — SQLAlchemy ORM Models.

Tables:
  • Case               — parent entity, every evidence item belongs to a case.
  • EvidenceRecord     — uploaded file plus integrity and device data.
  • ChainOfCustodyEvent— custody lifecycle log per evidence item.
  • CertificateRecord  — Section 63 BSA certificates linked to evidence.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    text,
)
from sqlalchemy.orm import DeclarativeBase, relationship


class Base(DeclarativeBase):
    """Shared declarative base for all models."""
    pass


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _new_uuid() -> str:
    return str(uuid.uuid4())


# ══════════════════════════════════════════════
# CASE
# ══════════════════════════════════════════════

class Case(Base):
    """A legal case / matter to which evidence items are attached."""

    __tablename__ = "cases"

    id = Column(String(36), primary_key=True, default=_new_uuid)
    case_number = Column(String(128), unique=True, nullable=False)
    case_name = Column(String(512), nullable=False)
    matter_type = Column(String(128), nullable=True)
    client_name = Column(String(256), nullable=True)
    opposing_party = Column(String(256), nullable=True)
    advocate_name = Column(String(256), nullable=True)
    case_description = Column(Text, nullable=True)

    # ── Matter lifecycle & retention (DPDP s. 8(7), read with s. 17(1)) ──
    # The retention clock starts when the matter closes, never while it
    # is live. Legal hold defaults ON: evidence attached to a pending or
    # contemplated proceeding must not be destroyed, and DPDP does not
    # ask for it to be — s. 17(1)(a) exempts processing necessary for
    # enforcing a legal right or claim.
    matter_status = Column(
        String(32), default="active", server_default="active", nullable=False
    )
    closed_at = Column(DateTime, nullable=True)
    legal_hold = Column(
        Boolean, default=True, server_default=text("1"), nullable=False
    )
    legal_hold_reason = Column(Text, nullable=True)
    retention_years = Column(Integer, nullable=True)

    # ── Regime determination facts (BSA 2023 vs Evidence Act 1872) ──
    # Which statute governs the certificate turns on when the PROCEEDING
    # was pending, not on when the record was made or filed. These are
    # the facts services.regime_service needs; the determination itself
    # is computed on demand rather than cached, so it can never go stale
    # against the dates it was derived from.
    #
    # For an APPLICATION the date fields carry the PARENT proceeding's
    # dates — that is what the rule requires — and the application's own
    # filing date is recorded but never used in the logic.
    proceeding_type = Column(String(32), nullable=True)
    institution_date = Column(DateTime, nullable=True)
    fir_date = Column(DateTime, nullable=True)
    cognizance_date = Column(DateTime, nullable=True)
    appeal_filing_date = Column(DateTime, nullable=True)
    original_proceeding_date = Column(DateTime, nullable=True)
    parent_proceeding_type = Column(String(32), nullable=True)
    application_filing_date = Column(DateTime, nullable=True)
    original_device_produced = Column(
        Boolean, default=False, server_default=text("0"), nullable=False
    )

    # ── The advocate's decision, where one was required ──
    # Set when a grey zone is resolved or a computed result is overridden.
    # A reason is mandatory in both cases; the audit trail is in
    # regime_decisions, which is append-only.
    regime_override = Column(String(16), nullable=True)
    regime_override_reason = Column(Text, nullable=True)
    regime_override_by = Column(String(256), nullable=True)
    regime_override_at = Column(DateTime, nullable=True)

    created_at = Column(DateTime, default=_utcnow, nullable=False)
    updated_at = Column(DateTime, default=_utcnow, onupdate=_utcnow, nullable=False)

    # Relationships
    evidence_items = relationship(
        "EvidenceRecord",
        back_populates="case",
        cascade="all, delete-orphan",
        order_by="EvidenceRecord.upload_timestamp.desc()",
    )

    def __repr__(self) -> str:
        return f"<Case {self.case_number} '{self.case_name}'>"


# ══════════════════════════════════════════════
# EVIDENCE RECORD
# ══════════════════════════════════════════════

class EvidenceRecord(Base):
    """Represents a single piece of uploaded electronic evidence."""

    __tablename__ = "evidence_records"

    id = Column(String(36), primary_key=True, default=_new_uuid)

    # ── Case association ──
    case_id = Column(
        String(36),
        ForeignKey("cases.id", ondelete="SET NULL"),
        nullable=True,
    )

    # ── File information ──
    file_name = Column(String(512), nullable=False)
    file_size = Column(Integer, nullable=False)  # bytes
    file_type = Column(String(128), nullable=False)  # MIME type

    # ── Hash values ──
    sha256_hash = Column(String(64), nullable=False)
    sha1_hash = Column(String(40), nullable=False)
    md5_hash = Column(String(32), nullable=False)

    # ── Extracted metadata stored as JSON text ──
    metadata_json = Column(Text, nullable=True)

    # ── Evidence intake fields ──
    evidence_number = Column(String(128), nullable=True)
    description = Column(Text, nullable=True)
    source_of_evidence = Column(String(512), nullable=True)
    date_received = Column(DateTime, nullable=True)
    received_from = Column(String(256), nullable=True)
    uploaded_by = Column(String(256), nullable=True)

    # ── Device information (BSA Schedule fields) ──
    device_type = Column(String(64), nullable=True)
    device_make = Column(String(256), nullable=True)
    device_model = Column(String(256), nullable=True)
    device_colour = Column(String(128), nullable=True)
    device_serial = Column(String(256), nullable=True)
    device_imei = Column(String(64), nullable=True)
    device_uin = Column(String(128), nullable=True)
    device_uid = Column(String(128), nullable=True)
    device_mac_address = Column(String(64), nullable=True)
    device_cloud_identifier = Column(String(512), nullable=True)

    # ── Control information ──
    device_owned_by = Column(String(256), nullable=True)
    device_maintained_by = Column(String(256), nullable=True)
    device_managed_by = Column(String(256), nullable=True)
    device_operated_by = Column(String(256), nullable=True)
    device_location = Column(String(512), nullable=True)

    # ── Provenance ──
    upload_timestamp = Column(DateTime, default=_utcnow, nullable=False)
    status = Column(String(16), default="active", nullable=False)

    # ── File path on disk (relative to uploads dir) ──
    stored_path = Column(String(1024), nullable=True)

    # ── Relationships ──
    case = relationship("Case", back_populates="evidence_items")
    certificates = relationship(
        "CertificateRecord",
        back_populates="evidence",
        cascade="all, delete-orphan",
    )
    coc_events = relationship(
        "ChainOfCustodyEvent",
        back_populates="evidence",
        cascade="all, delete-orphan",
        order_by="ChainOfCustodyEvent.timestamp",
    )
    copilot_drafts = relationship(
        "CopilotDraft",
        back_populates="evidence",
        cascade="all, delete-orphan",
        order_by="CopilotDraft.created_at.desc()",
    )

    def __repr__(self) -> str:
        return f"<Evidence {self.id[:8]}… '{self.file_name}'>"


# ══════════════════════════════════════════════
# CHAIN OF CUSTODY EVENT
# ══════════════════════════════════════════════

class ChainOfCustodyEvent(Base):
    """Logs every transfer and significant event in the life of the evidence."""

    __tablename__ = "coc_events"

    id = Column(String(36), primary_key=True, default=_new_uuid)
    evidence_id = Column(
        String(36),
        ForeignKey("evidence_records.id", ondelete="CASCADE"),
        nullable=False,
    )
    timestamp = Column(DateTime, default=_utcnow, nullable=False)

    event_type = Column(String(128), nullable=False)  # e.g. Intake, Transfer, Analysis
    person_handling = Column(String(256), nullable=True)
    from_person = Column(String(256), nullable=True)
    to_person = Column(String(256), nullable=True)
    storage_location = Column(String(512), nullable=True)
    remarks = Column(Text, nullable=True)

    # Relationships
    evidence = relationship("EvidenceRecord", back_populates="coc_events")

    def __repr__(self) -> str:
        return f"<CoC Event {self.event_type} on {self.timestamp}>"


# ══════════════════════════════════════════════
# CERTIFICATE RECORD
# ══════════════════════════════════════════════

class CertificateRecord(Base):
    """Section 63 BSA certificate linked to an evidence record."""

    __tablename__ = "certificate_records"

    id = Column(String(36), primary_key=True, default=_new_uuid)
    evidence_id = Column(
        String(36),
        ForeignKey("evidence_records.id", ondelete="CASCADE"),
        nullable=False,
    )
    certificate_number = Column(String(32), unique=True, nullable=False)

    # Part A — Certifier (Party)
    certifier_name = Column(String(256), nullable=False)
    certifier_parentage = Column(String(256), nullable=False)
    certifier_designation = Column(String(256), nullable=True)
    certifier_address = Column(Text, nullable=False)
    device_lawful_control = Column(Boolean, default=False, nullable=False)
    device_proper_working = Column(Boolean, default=False, nullable=False)
    ordinary_course = Column(Boolean, default=False, nullable=False)

    # Part B — Expert (optional)
    expert_name = Column(String(256), nullable=True)
    expert_parentage = Column(String(256), nullable=True)
    expert_designation = Column(String(256), nullable=True)
    expert_address = Column(Text, nullable=True)
    expert_remarks = Column(Text, nullable=True)

    # ── Part B — expert qualification (P0-4) ──
    # s.63(4) does not say who qualifies as an expert, and Pune Bar Assn.
    # v. Union of India (SC, 22 May 2026) held that notification under
    # s.79A IT Act is not the only route. So this is recorded, never
    # validated: the tool states the position and the advocate decides.
    expert_qualification = Column(String(512), nullable=True)
    expert_examination_basis = Column(Text, nullable=True)
    expert_s79a_notified = Column(String(16), nullable=True)  # yes|no|unknown

    # ── Which statute this certificate was drawn under ──
    # Recorded at generation time rather than derived later: the matter's
    # facts can be corrected afterwards, and a certificate already issued
    # was issued under the regime that applied when it was drawn.
    regime = Column(String(16), nullable=True)  # IEA_65B | BSA_63

    # Metadata
    place_of_signing = Column(String(256), nullable=False)
    generated_at = Column(DateTime, default=_utcnow, nullable=False)
    pdf_path = Column(String(1024), nullable=True)

    # Relationships
    evidence = relationship("EvidenceRecord", back_populates="certificates")

    def __repr__(self) -> str:
        return f"<Certificate {self.certificate_number}>"


# ══════════════════════════════════════════════
# RETENTION TOMBSTONE
# ══════════════════════════════════════════════

class RetentionTombstone(Base):
    """
    What survives a purge.

    Deleting a case removes the personal data, but the fact that the
    case existed and was destroyed on a given date by a named person is
    itself the evidence that retention was handled lawfully. A purge
    with no record of it looks identical to data going missing.

    Nothing here is personal data: case reference, counts, timestamps
    and the SHA-256 digests of the files destroyed. The digests let a
    later dispute establish whether a document produced by someone else
    is the same one this office once held.
    """

    __tablename__ = "retention_tombstones"

    id = Column(String(36), primary_key=True, default=_new_uuid)

    case_number = Column(String(128), nullable=False)
    matter_type = Column(String(128), nullable=True)

    evidence_count = Column(Integer, nullable=False, default=0)
    certificate_count = Column(Integer, nullable=False, default=0)
    coc_event_count = Column(Integer, nullable=False, default=0)

    # Newline-separated SHA-256 digests of the destroyed files.
    evidence_hashes = Column(Text, nullable=True)

    case_opened_at = Column(DateTime, nullable=True)
    matter_closed_at = Column(DateTime, nullable=True)
    retention_due_at = Column(DateTime, nullable=True)

    purged_at = Column(DateTime, default=_utcnow, nullable=False)
    purged_by = Column(String(256), nullable=False)
    purge_reason = Column(Text, nullable=True)

    def __repr__(self) -> str:
        return f"<Tombstone {self.case_number} purged {self.purged_at}>"


# ══════════════════════════════════════════════
# COPILOT DRAFT
# ══════════════════════════════════════════════

class CopilotDraft(Base):
    """
    AI Compliance Copilot draft record.

    Tracks generated compliance gap reports and Part B certificate
    narrative drafts.  Every draft enters as ``draft`` and MUST be
    explicitly approved by a human expert before it can be used.

    Lifecycle:  draft → reviewed → approved → finalized
    """

    __tablename__ = "copilot_drafts"

    id = Column(String(36), primary_key=True, default=_new_uuid)
    evidence_id = Column(
        String(36),
        ForeignKey("evidence_records.id", ondelete="CASCADE"),
        nullable=False,
    )

    # Draft classification
    draft_type = Column(String(64), nullable=False)  # part_b_narrative | compliance_report

    # Generated content
    generated_text = Column(Text, nullable=False)
    edited_text = Column(Text, nullable=True)  # Human-edited version

    # Compliance analysis
    gap_report_json = Column(Text, nullable=True)  # Serialized gap findings

    # User input
    user_narrative = Column(Text, nullable=True)

    # Lifecycle state — enforces human-in-the-loop
    status = Column(String(32), default="draft", nullable=False)

    # One column per role, never overwritten by a later transition. A
    # single shared field would leave the record showing only whoever
    # acted last, so it could not answer "who reviewed this?" once the
    # draft had moved on.
    reviewed_by = Column(String(256), nullable=True)
    approved_by = Column(String(256), nullable=True)
    finalized_by = Column(String(256), nullable=True)
    approved_at = Column(DateTime, nullable=True)
    finalized_at = Column(DateTime, nullable=True)

    # Audit
    created_at = Column(DateTime, default=_utcnow, nullable=False)
    updated_at = Column(DateTime, default=_utcnow, onupdate=_utcnow, nullable=False)

    # Relationships
    evidence = relationship("EvidenceRecord", back_populates="copilot_drafts")

    def __repr__(self) -> str:
        return f"<CopilotDraft {self.id[:8]}… [{self.status}]>"


# ══════════════════════════════════════════════
# REGIME DECISION LOG
# ══════════════════════════════════════════════


class RegimeDecision(Base):
    """
    Append-only record of every regime determination and every human
    decision taken on it.

    A regime determination is a legal position. Where the advocate
    resolved a grey zone, overrode the computed result, or chose to
    generate a certificate despite the original device being produced,
    the record has to show what the tool computed, what the human chose
    instead, and the reason they gave.

    There is deliberately no update or delete path for this table: the
    service layer only appends. A correction is a new row, not an edit.
    """

    __tablename__ = "regime_decisions"

    id = Column(String(36), primary_key=True, default=_new_uuid)
    case_id = Column(
        String(36),
        ForeignKey("cases.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    # COMPUTED | GREY_ZONE_CHOICE | OVERRIDE | GENERATE_ANYWAY
    action = Column(String(32), nullable=False)

    # What the deterministic function produced
    computed_regime = Column(String(16), nullable=True)
    computed_status = Column(String(32), nullable=True)
    computed_reason = Column(Text, nullable=True)

    # What the human settled on, and why
    chosen_regime = Column(String(16), nullable=True)
    reason = Column(Text, nullable=True)

    decided_by = Column(String(256), nullable=True)
    decided_at = Column(DateTime, default=_utcnow, nullable=False)

    def __repr__(self) -> str:
        return f"<RegimeDecision {self.id[:8]}… {self.action}>"
