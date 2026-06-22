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
from services.evidence_service import get_evidence_by_id, get_evidence_file_bytes, get_evidence_metadata
from services.coc_service import get_coc_timeline
from services.pdf_service import generate_certificate_pdf, generate_hash_report_pdf, generate_coc_report_pdf


def export_evidence_bundle(
    evidence_ids: List[str],
    session: Session,
) -> bytes:
    """
    Create a ZIP archive containing, for each evidence item:

    1. The original uploaded file
    2. A Hash Integrity Report (PDF)
    3. Metadata JSON
    4. Chain of Custody Report (PDF), if events exist
    5. Section 63 Certificate (PDF), if one has been generated
    6. A MANIFEST.txt listing all contents

    Parameters
    ----------
    evidence_ids : list[str]
    session : Session

    Returns
    -------
    bytes
        ZIP file content.
    """
    buf = io.BytesIO()

    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        manifest_lines: list = [
            "EvidenceVault BSA — Export Manifest",
            f"Generated: {datetime.now(timezone.utc).isoformat()}",
            f"Total Items: {len(evidence_ids)}",
            "=" * 60,
            "",
        ]

        for eid in evidence_ids:
            evidence = get_evidence_by_id(eid, session)
            if evidence is None:
                continue

            safe_name = _safe_filename(evidence.file_name)
            folder = f"{evidence.id[:8]}_{safe_name}"

            # Pull case info from relationship
            case = evidence.case
            case_number = case.case_number if case else None
            case_name = case.case_name if case else None

            # 1. Original file
            file_bytes = get_evidence_file_bytes(evidence)
            if file_bytes:
                zf.writestr(f"{folder}/{evidence.file_name}", file_bytes)
                manifest_lines.append(f"[FILE]  {folder}/{evidence.file_name}")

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
                cert_filename = f"certificate_{cert.certificate_number}.pdf"
                zf.writestr(f"{folder}/{cert_filename}", cert_pdf)
                manifest_lines.append(f"[CERT]  {folder}/{cert_filename}")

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

        # 6. Write manifest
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


def _safe_filename(name: str) -> str:
    """Sanitise a filename for use in ZIP paths."""
    keep = set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._-")
    return "".join(c if c in keep else "_" for c in name)[:50]
