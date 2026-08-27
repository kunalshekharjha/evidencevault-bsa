"""
EvidenceVault BSA — Export Service.

Creates ZIP bundles containing evidence files, hash reports,
certificates, chain of custody reports, metadata, and manifest files.
Also supports CSV export of the full evidence register.
"""

from __future__ import annotations

import csv
import io
import json
import zipfile
from datetime import datetime, timezone
from typing import List, Optional

from sqlalchemy.orm import Session

from database.models import CertificateRecord, EvidenceRecord
from services.evidence_service import (
    get_evidence_by_id,
    get_evidence_file_bytes,
    get_evidence_metadata,
    safe_filename,
)
from services.ai_assist import transfer_summary
from services.coc_service import get_coc_timeline
from services.compliance_copilot import get_finalized_draft
from services.ropa_service import generate_ropa
from services.pdf_service import generate_certificate_pdf, generate_hash_report_pdf, generate_coc_report_pdf
from templates.certificate_template import (
    PART_B_INCOMPLETE_BANNER,
    PART_B_NOT_FILLED,
)


class ExportBlockedError(RuntimeError):
    """
    Raised when an evidence bundle is requested before the certificate
    package is actually complete.

    A bundle is a court-facing artifact. Exporting one that contains a
    draft or unfinalized narrative invites it being filed as if it were
    settled, so the export is refused until a human has finalized it.
    """

    def __init__(self, reasons: dict):
        self.reasons = reasons
        detail = "; ".join(
            f"{eid[:8]}: {', '.join(rs)}" for eid, rs in reasons.items()
        )
        super().__init__(f"Export blocked — {detail}")


def check_export_readiness(
    evidence_ids: List[str],
    session: Session,
) -> dict:
    """
    Return ``{evidence_id: [blocking reasons]}`` for the given records.

    An evidence record is ready to export when:
      1. a Section 63 certificate has been generated for it, and
      2. a Part B copilot narrative has been FINALIZED by a human expert.

    An empty dict means every record is ready.
    """
    blocked: dict = {}

    for eid in evidence_ids:
        reasons: List[str] = []

        evidence = get_evidence_by_id(eid, session)
        if evidence is None:
            blocked[eid] = ["evidence record not found"]
            continue

        certificate = (
            session.query(CertificateRecord)
            .filter_by(evidence_id=eid)
            .first()
        )
        if certificate is None:
            reasons.append(
                "no Section 63 certificate has been generated "
                "(Certificates page)"
            )

        if get_finalized_draft(eid, session) is None:
            reasons.append(
                "no FINALIZED Part B narrative — an expert must review, "
                "approve and finalize the draft (Compliance Copilot page)"
            )

        if reasons:
            blocked[eid] = reasons

    return blocked


def export_evidence_bundle(
    evidence_ids: List[str],
    session: Session,
    require_finalized: bool = True,
) -> bytes:
    """
    Create a ZIP archive containing, for each evidence item:

    1. The original uploaded file
    2. A Hash Integrity Report (PDF)
    3. Metadata JSON
    4. Chain of Custody Report (PDF), if events exist
    5. Section 63 Certificate (PDF), if one has been generated
    6. The FINALIZED Part B expert narrative (TXT)
    7. A MANIFEST.txt listing all contents

    Parameters
    ----------
    evidence_ids : list[str]
    session : Session
    require_finalized : bool
        When True (the default), refuse to build the bundle unless every
        requested record has a Section 63 certificate and a finalized
        Part B narrative. When False the bundle is built regardless, and
        the MANIFEST states which records fell short and why.

    Returns
    -------
    bytes
        ZIP file content.

    Raises
    ------
    ExportBlockedError
        If ``require_finalized`` and any record is not ready.
    """
    blocked = check_export_readiness(evidence_ids, session)
    if blocked and require_finalized:
        raise ExportBlockedError(blocked)

    buf = io.BytesIO()

    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        manifest_lines: list = [
            "EvidenceVault BSA — Export Manifest",
            f"Generated: {datetime.now(timezone.utc).isoformat()}",
            f"Total Items: {len(evidence_ids)}",
            "=" * 60,
            "",
        ]

        # A bundle built past the readiness gate has to say so. Whoever
        # opens it later will not have seen the checkbox that produced it.
        if blocked:
            manifest_lines += [
                "*** INCOMPLETE PACKAGE — READINESS GATE OVERRIDDEN ***",
                "",
                "This bundle was built without a finalized certificate",
                "package for the items below. Each entry names what is",
                "missing. Verify these before the bundle is filed or served.",
                "",
            ]
            for eid, reasons in blocked.items():
                manifest_lines.append(f"  {eid[:8]}:")
                manifest_lines += [f"    - {r}" for r in reasons]
            manifest_lines += ["", "=" * 60, ""]

        for eid in evidence_ids:
            evidence = get_evidence_by_id(eid, session)
            if evidence is None:
                continue

            folder = f"{evidence.id[:8]}_{_safe_component(evidence.file_name)}"
            entry_name = safe_filename(evidence.file_name)

            # Pull case info from relationship
            case = evidence.case
            case_number = case.case_number if case else None
            case_name = case.case_name if case else None

            # 1. Original file
            file_bytes = get_evidence_file_bytes(evidence)
            if file_bytes:
                zf.writestr(f"{folder}/{entry_name}", file_bytes)
                manifest_lines.append(f"[FILE]  {folder}/{entry_name}")

            # 2. Hash report PDF
            metadata = get_evidence_metadata(evidence)
            hash_pdf = generate_hash_report_pdf(
                evidence_id=evidence.id,
                file_name=evidence.file_name,
                file_size=evidence.file_size,
                file_type=evidence.file_type,
                sha256_hash=evidence.sha256_hash,
                sha1_hash=evidence.sha1_hash,
                md5_hash=evidence.md5_hash,
                metadata=metadata,
                case_number=case_number,
                case_name=case_name,
            )
            zf.writestr(f"{folder}/hash_report.pdf", hash_pdf)
            manifest_lines.append(f"[HASH]  {folder}/hash_report.pdf")

            # 3. Metadata JSON
            full_meta = {
                "evidence_id": evidence.id,
                "evidence_number": evidence.evidence_number,
                "file_name": evidence.file_name,
                "file_size": evidence.file_size,
                "file_type": evidence.file_type,
                "sha256": evidence.sha256_hash,
                "sha1": evidence.sha1_hash,
                "md5": evidence.md5_hash,
                "case_number": case_number,
                "case_name": case_name,
                "device_type": evidence.device_type,
                "upload_timestamp": str(evidence.upload_timestamp),
                "status": evidence.status,
                "extracted_metadata": metadata,
            }
            zf.writestr(
                f"{folder}/metadata.json",
                json.dumps(full_meta, indent=2, default=str),
            )
            manifest_lines.append(f"[META]  {folder}/metadata.json")

            # 4. Chain of Custody Report PDF
            coc_events = get_coc_timeline(evidence.id, session)
            if coc_events:
                coc_pdf = generate_coc_report_pdf(
                    evidence_id=evidence.id,
                    file_name=evidence.file_name,
                    case_number=case_number,
                    case_name=case_name,
                    coc_events=coc_events,
                )
                zf.writestr(f"{folder}/chain_of_custody.pdf", coc_pdf)
                manifest_lines.append(f"[COC]   {folder}/chain_of_custody.pdf")

            # 5. Certificate PDF (if exists)
            cert: Optional[CertificateRecord] = (
                session.query(CertificateRecord)
                .filter_by(evidence_id=eid)
                .order_by(CertificateRecord.generated_at.desc())
                .first()
            )
            if cert:
                from services.certificate_service import CertificateData

                cert_data = CertificateData(
                    evidence_id=evidence.id,
                    file_name=evidence.file_name,
                    file_size=evidence.file_size,
                    file_type=evidence.file_type,
                    sha256_hash=evidence.sha256_hash,
                    sha1_hash=evidence.sha1_hash,
                    md5_hash=evidence.md5_hash,
                    device_type=evidence.device_type or "Other",
                    device_make=evidence.device_make,
                    device_model=evidence.device_model,
                    device_colour=evidence.device_colour,
                    device_serial=evidence.device_serial,
                    device_imei=evidence.device_imei,
                    device_uin=evidence.device_uin,
                    device_uid=evidence.device_uid,
                    device_mac_address=evidence.device_mac_address,
                    device_cloud_identifier=evidence.device_cloud_identifier,
                    device_owned_by=evidence.device_owned_by,
                    device_maintained_by=evidence.device_maintained_by,
                    device_managed_by=evidence.device_managed_by,
                    device_operated_by=evidence.device_operated_by,
                    device_location=evidence.device_location,
                    case_number=case_number,
                    case_name=case_name,
                    matter_type=case.matter_type if case else None,
                    client_name=case.client_name if case else None,
                    certificate_number=cert.certificate_number,
                    certifier_name=cert.certifier_name,
                    certifier_parentage=cert.certifier_parentage,
                    certifier_designation=cert.certifier_designation,
                    certifier_address=cert.certifier_address,
                    device_lawful_control=cert.device_lawful_control,
                    device_proper_working=cert.device_proper_working,
                    ordinary_course=cert.ordinary_course,
                    place_of_signing=cert.place_of_signing,
                    generated_at=cert.generated_at,
                    expert_name=cert.expert_name,
                    expert_parentage=cert.expert_parentage,
                    expert_designation=cert.expert_designation,
                    expert_address=cert.expert_address,
                    expert_remarks=cert.expert_remarks,
                )
                cert_pdf = generate_certificate_pdf(cert_data)

                # A Part A-only certificate is labelled in the bundle so
                # it cannot be mistaken for a complete one.
                part_b_unsigned = not (cert.expert_name or "").strip()
                suffix = "_INCOMPLETE_PARTB_UNSIGNED" if part_b_unsigned else ""
                cert_filename = (
                    f"certificate_{cert.certificate_number}{suffix}.pdf"
                )
                zf.writestr(f"{folder}/{cert_filename}", cert_pdf)

                if part_b_unsigned:
                    manifest_lines.append(
                        f"[CERT]  {folder}/{cert_filename}  "
                        f"** {PART_B_INCOMPLETE_BANNER} **"
                    )
                    manifest_lines.append(f"          {PART_B_NOT_FILLED}")
                else:
                    manifest_lines.append(f"[CERT]  {folder}/{cert_filename}")

            # 6. Finalized Part B expert narrative
            final_draft = get_finalized_draft(eid, session)
            if final_draft:
                narrative = final_draft.edited_text or final_draft.generated_text
                header = (
                    "PART B — EXPERT VERIFICATION NARRATIVE (FINALIZED)\n"
                    f"Draft ID     : {final_draft.id}\n"
                    f"Status       : {final_draft.status.upper()}\n"
                    f"Reviewed by  : {final_draft.reviewed_by or '—'}\n"
                    f"Approved by  : {final_draft.approved_by or '—'}\n"
                    f"Approved at  : {final_draft.approved_at or '—'}\n"
                    f"Finalized by : {final_draft.finalized_by or '—'}\n"
                    f"Finalized at : {final_draft.finalized_at or '—'}\n"
                    f"{'=' * 60}\n\n"
                )
                zf.writestr(
                    f"{folder}/part_b_narrative_FINAL.txt",
                    (header + narrative).encode("utf-8"),
                )
                manifest_lines.append(
                    f"[PARTB] {folder}/part_b_narrative_FINAL.txt "
                    f"(reviewed by {final_draft.reviewed_by or 'unnamed'}, "
                    f"approved by {final_draft.approved_by or 'unnamed'}, "
                    f"finalized by {final_draft.finalized_by or 'unnamed'})"
                )

            # Manifest entry separator
            manifest_lines.append(
                f"  Evidence ID  : {evidence.id}"
            )
            manifest_lines.append(
                f"  File Name    : {evidence.file_name}"
            )
            manifest_lines.append(
                f"  SHA-256      : {evidence.sha256_hash}"
            )
            manifest_lines.append(
                f"  SHA-1        : {evidence.sha1_hash}"
            )
            manifest_lines.append(
                f"  MD5          : {evidence.md5_hash}"
            )
            manifest_lines.append(
                f"  Export Time   : {datetime.now(timezone.utc).isoformat()}"
            )
            manifest_lines.append("")

        # 7. ROPA for every case represented in the bundle (s. 8(1) DPDP)
        #    A bundle leaves the building. Whoever receives it should be
        #    able to see what personal data it carries and on what basis,
        #    without having to open the application that produced it.
        seen_cases = set()
        for eid in evidence_ids:
            evidence = get_evidence_by_id(eid, session)
            if evidence is None or evidence.case is None:
                continue
            if evidence.case.id in seen_cases:
                continue
            seen_cases.add(evidence.case.id)

            ropa = generate_ropa(
                evidence.case,
                session,
                ai_used=transfer_summary()["any_transfer"],
            )
            ropa_name = f"ROPA_{_safe_component(evidence.case.case_number)}.txt"
            zf.writestr(ropa_name, ropa.encode("utf-8"))
            manifest_lines.append(
                f"[ROPA]  {ropa_name}  "
                f"(record of processing activities, {evidence.case.case_number})"
            )

        # 8. Write manifest
        zf.writestr("MANIFEST.txt", "\n".join(manifest_lines))

    return buf.getvalue()


def export_register_csv(session: Session) -> bytes:
    """
    Export the full evidence register as a CSV file.

    Returns
    -------
    bytes
        UTF-8-encoded CSV content.
    """
    records = (
        session.query(EvidenceRecord)
        .order_by(EvidenceRecord.upload_timestamp.desc())
        .all()
    )

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([
        "Evidence ID",
        "Evidence Number",
        "File Name",
        "File Size (bytes)",
        "File Type",
        "SHA-256",
        "SHA-1",
        "MD5",
        "Case Number",
        "Case Name",
        "Description",
        "Source of Evidence",
        "Received From",
        "Device Type",
        "Uploaded By",
        "Upload Timestamp",
        "Status",
    ])

    for r in records:
        case = r.case
        writer.writerow([
            r.id,
            r.evidence_number or "",
            r.file_name,
            r.file_size,
            r.file_type,
            r.sha256_hash,
            r.sha1_hash,
            r.md5_hash,
            case.case_number if case else "",
            case.case_name if case else "",
            r.description or "",
            r.source_of_evidence or "",
            r.received_from or "",
            r.device_type or "",
            r.uploaded_by or "",
            str(r.upload_timestamp),
            r.status,
        ])

    return buf.getvalue().encode("utf-8")


def _safe_component(name: str) -> str:
    """Reduce a filename to a short ASCII slug for use as a ZIP folder name."""
    keep = set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._-")
    return "".join(c if c in keep else "_" for c in name)[:50]
