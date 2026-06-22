"""
EvidenceVault BSA — Section 63 Certificate Page.

Provides forms for Part A (Party declaration) and Part B
(Expert verification) of the Section 63 BSA certificate,
with preview, PDF download, and text export.
"""

from __future__ import annotations

import streamlit as st
from sqlalchemy.orm import Session

from database.models import EvidenceRecord
from services.certificate_service import (
    build_certificate_data,
    save_certificate,
)
from services.pdf_service import generate_certificate_pdf, generate_certificate_text


def render_certificate_page(session: Session) -> None:
    """Render the certificate generation page."""

    # ── Header ──
    st.markdown(
        """
        <div class="page-header fade-in-up">
            <div class="header-icon">📜</div>
            <div class="header-text">
                <h1>Section 63 Certificate</h1>
                <p>Bharatiya Sakshya Adhiniyam, 2023 — Section 63(4)(c) / Schedule Part A</p>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    st.markdown(
        """
        <div class="warning-box">
            ⚖️ <b>Important:</b> This certificate has been generated based on information
            provided by the user. The software does not independently verify the truth,
            authenticity, admissibility, or legal validity of the evidence.
        </div>
        """,
        unsafe_allow_html=True,
    )

    # ── Select Evidence ──
    evidence_list = (
        session.query(EvidenceRecord)
        .filter_by(status="active")
        .order_by(EvidenceRecord.upload_timestamp.desc())
        .all()
    )

    if not evidence_list:
        st.markdown(
            """
            <div class="warning-box">
                No evidence records found. Please upload evidence first
                from the <b>Evidence Intake</b> page.
            </div>
            """,
            unsafe_allow_html=True,
        )
        return

    # Build display options
    options = {}
    for ev in evidence_list:
        case = ev.case
        case_info = f" | Case: {case.case_number}" if case else ""
        ts = ev.upload_timestamp.strftime("%d %b %Y") if ev.upload_timestamp else "—"
        label = f"{ev.evidence_number or ev.id[:8]} — {ev.file_name} ({ts}){case_info}"
        options[label] = ev

    selected_label = st.selectbox("Select Evidence Record", list(options.keys()))
    evidence = options[selected_label]

    # Show evidence summary
    case = evidence.case
    case_num = case.case_number if case else "—"
    st.markdown(
        f"""
        <div class="evidence-card fade-in-up">
            <strong>📄 {evidence.file_name}</strong>
            <span class="badge badge-active" style="margin-left:8px;">
                {evidence.evidence_number or evidence.id[:8]}
            </span><br/>
            <span style="font-size:0.85rem; color: var(--text-secondary);">
                {evidence.file_type} • {evidence.file_size:,} bytes • Case: {case_num}
            </span>
            <div class="hash-display" style="margin-top:0.5rem; font-size:0.7rem;">
                <span class="hash-label">SHA-256</span><br/>{evidence.sha256_hash}
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    # Show device info summary if available
    if evidence.device_type:
        device_info_parts = [f"Device: {evidence.device_type}"]
        if evidence.device_make:
            device_info_parts.append(f"Make: {evidence.device_make}")
        if evidence.device_model:
            device_info_parts.append(f"Model: {evidence.device_model}")
        if evidence.device_serial:
            device_info_parts.append(f"S/N: {evidence.device_serial}")
        st.caption(" • ".join(device_info_parts))

    st.markdown('<div class="section-divider"></div>', unsafe_allow_html=True)

    # ── Certificate Form ──
    with st.form("certificate_form"):
        # ──── PART A ────
        st.markdown("### 📋 Part A — Declaration by the Party")
        st.markdown(
            """
            <div class="info-box">
                Fill in the details of the person producing the electronic record.
                All fields marked <b>*</b> are mandatory.
            </div>
            """,
            unsafe_allow_html=True,
        )

        col1, col2 = st.columns(2)
        with col1:
            certifier_name = st.text_input("Full Name *")
            certifier_parentage = st.text_input(
                "S/o, D/o, W/o (Parent's / Spouse's Name) *"
            )
            certifier_designation = st.text_input("Designation (optional)")
        with col2:
            certifier_address = st.text_area(
                "Address / Organisation *", height=100
            )
            place_of_signing = st.text_input("Place of Signing *")

        st.markdown("**Declarations (all must be affirmed):**")
        device_lawful_control = st.checkbox(
            "The device was under my lawful control at all material times.",
            value=False,
        )
        device_proper_working = st.checkbox(
            "The device was operating properly; any defect did not affect the record.",
            value=False,
        )
        ordinary_course = st.checkbox(
            "Information was fed in the ordinary course of activities.",
            value=False,
        )

        st.markdown('<div class="section-divider"></div>', unsafe_allow_html=True)

        # ──── PART B (optional) ────
        st.markdown("### 🔬 Part B — Expert Verification (Optional)")
        st.markdown(
            """
            <div class="info-box">
                Complete this section only if an expert is verifying the electronic record.
                Leave blank if not applicable.
            </div>
            """,
            unsafe_allow_html=True,
        )

        col3, col4 = st.columns(2)
        with col3:
            expert_name = st.text_input("Expert Name")
            expert_parentage = st.text_input("Expert S/o, D/o")
            expert_designation = st.text_input("Expert Designation")
        with col4:
            expert_address = st.text_area("Expert Address", height=80)
            expert_remarks = st.text_area("Expert Remarks", height=80)

        st.markdown("")
        submitted = st.form_submit_button(
            "📜  Generate Certificate", type="primary"
        )

    # ── Process Submission ──
    if submitted:
        form_data = {
            "certifier_name": certifier_name,
            "certifier_parentage": certifier_parentage,
            "certifier_designation": certifier_designation,
            "certifier_address": certifier_address,
            "place_of_signing": place_of_signing,
            "device_lawful_control": device_lawful_control,
            "device_proper_working": device_proper_working,
            "ordinary_course": ordinary_course,
            "expert_name": expert_name,
            "expert_parentage": expert_parentage,
            "expert_designation": expert_designation,
            "expert_address": expert_address,
            "expert_remarks": expert_remarks,
        }

        try:
            # Build certificate data (validates fields)
            cert_data = build_certificate_data(evidence, form_data, session)

            # Generate PDF
            pdf_bytes = generate_certificate_pdf(cert_data)

            # Generate text version
            text_content = generate_certificate_text(cert_data)

            # Save to database
            cert_record = save_certificate(cert_data, session)
            session.commit()

            st.success(
                f"✅ Certificate **{cert_data.certificate_number}** "
                f"generated successfully!"
            )

            # ── Preview ──
            st.markdown("### 📋 Certificate Preview")
            st.text(text_content)

            # ── Downloads ──
            st.markdown('<div class="section-divider"></div>', unsafe_allow_html=True)

            dl_col1, dl_col2 = st.columns(2)
            with dl_col1:
                st.download_button(
                    label="📥  Download Certificate PDF",
                    data=pdf_bytes,
                    file_name=f"Certificate_{cert_data.certificate_number}.pdf",
                    mime="application/pdf",
                    type="primary",
                    key="cert_pdf_dl",
                )
            with dl_col2:
                st.download_button(
                    label="📥  Download Certificate (Text)",
                    data=text_content.encode("utf-8"),
                    file_name=f"Certificate_{cert_data.certificate_number}.txt",
                    mime="text/plain",
                    key="cert_text_dl",
                )

            st.balloons()

        except ValueError as ve:
            st.error(f"⚠️ Validation Error: {ve}")
        except Exception as exc:
            session.rollback()
            st.error(f"❌ Error generating certificate: {exc}")
