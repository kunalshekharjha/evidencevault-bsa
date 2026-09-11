"""
EvidenceVault BSA — Section 63 Certificate Service.

Builds certificate data structures, generates unique certificate
numbers, and validates that all mandatory Part A fields are present.
"""

from __future__ import annotations

import dataclasses
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy.orm import Session

from config.settings import CERTIFICATE_PREFIX
from database.models import CertificateRecord, EvidenceRecord


@dataclasses.dataclass
class CertificateData:
    """Immutable value object holding all certificate fields."""

    # Evidence reference
    evidence_id: str
    file_name: str
    file_size: int
    file_type: str
    sha256_hash: str
    sha1_hash: str
    md5_hash: str

    # Device
    device_type: str
    device_make: Optional[str]
    device_model: Optional[str]
    device_colour: Optional[str]
    device_serial: Optional[str]
    device_imei: Optional[str]
    device_uin: Optional[str]
    device_uid: Optional[str]
    device_mac_address: Optional[str]
    device_cloud_identifier: Optional[str]
    device_owned_by: Optional[str]
    device_maintained_by: Optional[str]
    device_managed_by: Optional[str]
    device_operated_by: Optional[str]
    device_location: Optional[str]

    # Case
    case_number: Optional[str]
    case_name: Optional[str]
    matter_type: Optional[str]
    client_name: Optional[str]

    # Part A — Certifier
    certificate_number: str
    certifier_name: str
    certifier_parentage: str
    certifier_designation: Optional[str]
    certifier_address: str
    device_lawful_control: bool
    device_proper_working: bool
    ordinary_course: bool
    place_of_signing: str
    generated_at: datetime

    # Which statute this certificate is drawn under.
    # Defaults to BSA so existing callers keep their behaviour.
    regime: str = "BSA_63"

    # Part B — Expert (all optional)
    expert_name: Optional[str] = None
    expert_parentage: Optional[str] = None
    expert_designation: Optional[str] = None
    expert_address: Optional[str] = None
    expert_remarks: Optional[str] = None

    # Part B — expert qualification. Recorded, never validated:
    # s.63(4) does not say who qualifies, and Pune Bar Assn. (SC, 2026)
    # held s.79A notification is not the only route.
    expert_qualification: Optional[str] = None
    expert_examination_basis: Optional[str] = None
    expert_s79a_notified: Optional[str] = None   # yes | no | unknown


def generate_certificate_number(session: Session) -> str:
    """
    Create a unique certificate number in the format
    ``EVBSA-YYYY-NNNN`` where NNNN is a zero-padded sequence
    within the current year.
    """
    year = datetime.now(timezone.utc).year
    prefix = f"{CERTIFICATE_PREFIX}-{year}-"

    last = (
        session.query(CertificateRecord)
        .filter(CertificateRecord.certificate_number.like(f"{prefix}%"))
        .order_by(CertificateRecord.certificate_number.desc())
        .first()
    )

    if last:
        try:
            last_seq = int(last.certificate_number.split("-")[-1])
            next_seq = last_seq + 1
        except (ValueError, IndexError):
            next_seq = 1
    else:
        next_seq = 1

    return f"{prefix}{next_seq:04d}"


class EvidenceTamperedError(ValueError):
    """
    Raised when the stored file no longer matches its recorded hash.

    A hard block, not a warning. The whole point of hashing at intake is
    that a later mismatch means the bytes are not the ones that were
    registered — certifying them would put a false statement about the
    identity of the electronic record on a document filed in court.
    """

    def __init__(self, result):
        self.result = result
        super().__init__(
            "Integrity check failed: the stored file does not match the "
            "hash recorded at intake. A certificate cannot be generated "
            "for it. Re-verify the exhibit on the Evidence Register and "
            "establish which copy is authentic."
        )


def assert_integrity(evidence) -> None:
    """
    Re-hash the stored file and compare it with the record.

    Called before a certificate is drawn. An exhibit with no stored file
    passes — some records are registered from hashes alone — but one
    whose bytes have changed does not.
    """
    from services.verification_service import verify_stored_file

    if not getattr(evidence, "stored_path", None):
        return

    result = verify_stored_file(evidence)
    if not result.file_found:
        return
    if not result.matched:
        raise EvidenceTamperedError(result)


def _regime_for_evidence(evidence) -> str:
    """
    The governing statute for the matter this evidence belongs to.

    Imported lazily so certificate_service keeps no import-time dependency
    on the regime layer, and so a certificate can still be built for a
    stray exhibit with no case attached.
    """
    from services.regime_matter_service import effective_regime

    case = getattr(evidence, "case", None)
    if case is None:
        return ""
    result = effective_regime(case)
    return result.regime or ""


def build_certificate_data(
    evidence: EvidenceRecord,
    form_data: dict,
    session: Session,
) -> CertificateData:
    """
    Merge evidence record data with user-supplied form data
    into a ``CertificateData`` value object, validating required
    fields along the way.

    Parameters
    ----------
    evidence : EvidenceRecord
    form_data : dict
        Keys expected: certifier_name, certifier_parentage,
        certifier_address, certifier_designation (opt),
        device_lawful_control, device_proper_working,
        ordinary_course, place_of_signing,
        expert_name (opt), expert_parentage (opt),
        expert_address (opt), expert_designation (opt),
        expert_remarks (opt).
    session : Session
        DB session for certificate-number generation.

    Raises
    ------
    ValueError
        If any required Part A field is missing or declarations
        are not affirmed.
    """
    # ── Integrity first ──
    # Nothing else matters if the bytes are not the registered bytes.
    assert_integrity(evidence)

    # ── Validate mandatory Part A fields ──
    required_fields = [
        "certifier_name",
        "certifier_parentage",
        "certifier_address",
        "place_of_signing",
    ]
    missing = [f for f in required_fields if not form_data.get(f, "").strip()]
    if missing:
        raise ValueError(f"Missing required fields: {', '.join(missing)}")

    # Which statute governs. Taken from the matter when the caller does
    # not say, so a certificate cannot silently be drawn under the wrong
    # Act; an explicit regime in form_data wins, which is what the
    # advocate's override on the matter ultimately feeds.
    regime = (form_data.get("regime") or "").strip()
    if not regime:
        regime = _regime_for_evidence(evidence)

    if regime not in ("IEA_65B", "BSA_63"):
        raise ValueError(
            f"Unknown regime {regime!r}. The governing statute must be "
            f"determined on the matter before a certificate is drawn."
        )

    # The three affirmations are the BSA Part A declarations. Under the
    # Evidence Act the equivalent ground is covered by the s.65B(2)
    # conditions, whose wording is not yet confirmed — so they are not
    # demanded here, and the certificate carries [[VERIFY]] markers
    # instead of pretending the statement has been made.
    if regime == "BSA_63":
        if not form_data.get("device_lawful_control"):
            raise ValueError("You must affirm lawful control of the device.")
        if not form_data.get("device_proper_working"):
            raise ValueError("You must affirm the device was in proper working order.")
        if not form_data.get("ordinary_course"):
            raise ValueError(
                "You must affirm information was fed in the ordinary course of business."
            )

    cert_number = generate_certificate_number(session)

    # Pull case info from the relationship
    case = evidence.case
    case_number = case.case_number if case else None
    case_name = case.case_name if case else None
    matter_type = case.matter_type if case else None
    client_name = case.client_name if case else None

    return CertificateData(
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
        matter_type=matter_type,
        client_name=client_name,
        certificate_number=cert_number,
        certifier_name=form_data["certifier_name"].strip(),
        certifier_parentage=form_data["certifier_parentage"].strip(),
        certifier_designation=form_data.get("certifier_designation", "").strip() or None,
        certifier_address=form_data["certifier_address"].strip(),
        device_lawful_control=True,
        device_proper_working=True,
        ordinary_course=True,
        place_of_signing=form_data["place_of_signing"].strip(),
        generated_at=datetime.now(timezone.utc),
        expert_name=form_data.get("expert_name", "").strip() or None,
        expert_parentage=form_data.get("expert_parentage", "").strip() or None,
        expert_designation=form_data.get("expert_designation", "").strip() or None,
        expert_address=form_data.get("expert_address", "").strip() or None,
        expert_remarks=form_data.get("expert_remarks", "").strip() or None,
        expert_qualification=form_data.get("expert_qualification", "").strip() or None,
        expert_examination_basis=(
            form_data.get("expert_examination_basis", "").strip() or None
        ),
        expert_s79a_notified=form_data.get("expert_s79a_notified") or None,
        regime=regime,
    )


def save_certificate(
    cert_data: CertificateData,
    session: Session,
    pdf_path: Optional[str] = None,
) -> CertificateRecord:
    """Persist a certificate record to the database."""
    record = CertificateRecord(
        evidence_id=cert_data.evidence_id,
        certificate_number=cert_data.certificate_number,
        certifier_name=cert_data.certifier_name,
        certifier_parentage=cert_data.certifier_parentage,
        certifier_designation=cert_data.certifier_designation,
        certifier_address=cert_data.certifier_address,
        device_lawful_control=cert_data.device_lawful_control,
        device_proper_working=cert_data.device_proper_working,
        ordinary_course=cert_data.ordinary_course,
        expert_name=cert_data.expert_name,
        expert_parentage=cert_data.expert_parentage,
        expert_designation=cert_data.expert_designation,
        expert_address=cert_data.expert_address,
        expert_remarks=cert_data.expert_remarks,
        expert_qualification=cert_data.expert_qualification,
        expert_examination_basis=cert_data.expert_examination_basis,
        expert_s79a_notified=cert_data.expert_s79a_notified,
        regime=cert_data.regime,
        place_of_signing=cert_data.place_of_signing,
        generated_at=cert_data.generated_at,
        pdf_path=pdf_path,
    )
    session.add(record)
    session.flush()
    return record
