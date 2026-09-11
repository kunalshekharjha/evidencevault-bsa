"""
EvidenceVault BSA — Evidence Intake Page.

Handles file upload, real-time hash calculation, metadata
extraction, device information capture, and evidence registration.
"""

from __future__ import annotations

import json
from datetime import date, datetime

import streamlit as st
from sqlalchemy.orm import Session

from config.settings import COC_EVENT_TYPES, DEVICE_TYPE_OPTIONS
from config.settings import (
    HASH_COMPUTED_NOTE,
    HASH_COMPUTED_WHERE,
    WEAK_ALGORITHM_WARNING,
)
from database.models import Case
from services.evidence_service import create_evidence
from services.hash_service import calculate_hashes
from services.metadata_service import extract_metadata
from services.coc_service import create_coc_event


def render_intake_page(session: Session) -> None:
    """Render the evidence intake page."""

    # ── Header ──
    st.markdown(
        """
        <div class="page-header fade-in-up">
            <div class="header-icon">📤</div>
            <div class="header-text">
                <h1>Evidence Intake</h1>
                <p>Upload electronic evidence, calculate hashes, extract metadata, and register</p>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    # ── File Uploader ──
    uploaded_files = st.file_uploader(
        "Select file(s) to upload",
        accept_multiple_files=True,
        help="Supported: PDF, DOCX, XLSX, Images, Videos, Audio, ZIP, and any digital file. Max 200 MB per file.",
    )

    if not uploaded_files:
        st.markdown(
            """
            <div class="info-box">
                Drag and drop files above, or click <b>Browse files</b> to select
                electronic evidence for hashing and registration.
            </div>
            """,
            unsafe_allow_html=True,
        )
        return

    # ── Load cases for dropdown ──
    cases = session.query(Case).order_by(Case.case_name).all()
    case_options = {"— Select Case —": None}
    for c in cases:
        case_options[f"{c.case_number} — {c.case_name}"] = c.id

    # ── Process each file ──
    for uploaded_file in uploaded_files:
        file_bytes = uploaded_file.read()
        file_name = uploaded_file.name

        st.markdown(f"### 📄 {file_name}")
        st.markdown('<div class="section-divider"></div>', unsafe_allow_html=True)

        # Hash Calculation
        with st.spinner("Calculating cryptographic hashes…"):
            hashes = calculate_hashes(file_bytes)

        st.markdown("#### 🔐 Hash Values")
        st.caption(
            f"🖥️ **{HASH_COMPUTED_WHERE}.** {HASH_COMPUTED_NOTE}"
        )
        for algo, digest in hashes.items():
            st.markdown(
                f"""
                <div class="hash-display fade-in-up">
                    <div class="hash-label">{algo}</div>
                    {digest}
                </div>
                """,
                unsafe_allow_html=True,
            )
            st.markdown("")

        st.markdown('<div class="section-divider"></div>', unsafe_allow_html=True)

        # Metadata Extraction
        with st.spinner("Extracting file metadata…"):
            metadata = extract_metadata(file_bytes, file_name)

        st.markdown(
            f'<div class="warning-box" style="font-size:0.85rem;">'
            f"⚠️ {WEAK_ALGORITHM_WARNING}</div>",
            unsafe_allow_html=True,
        )

        st.markdown("#### 📊 Extracted Metadata")
        with st.expander("View full metadata", expanded=True):
            display_meta = {
                k: v
                for k, v in metadata.items()
                if k not in ("extraction_timestamp",) and not isinstance(v, dict)
            }
            for key, val in display_meta.items():
                col_label, col_val = st.columns([1, 2])
                with col_label:
                    st.caption(key.replace("_", " ").title())
                with col_val:
                    st.text(str(val))

            if "exif" in metadata and metadata["exif"]:
                with st.expander("📷 EXIF Data"):
                    st.json(metadata["exif"])

            if "gps_info" in metadata and metadata["gps_info"]:
                with st.expander("📍 GPS Data"):
                    st.json(metadata["gps_info"])

        st.markdown('<div class="section-divider"></div>', unsafe_allow_html=True)

        # ── Evidence Registration Form ──
        st.markdown("#### 📝 Evidence Registration")
        st.markdown(
            """
            <div class="info-box">
                Fill in the details below to register this file in the evidence database.
                Evidence Number is auto-generated if left blank.
            </div>
            """,
            unsafe_allow_html=True,
        )

        form_key = f"intake_form_{file_name}_{len(file_bytes)}"
        with st.form(form_key):
            # ── Case & Basic Info ──
            st.markdown("##### 📁 Case & Evidence Details")
            col1, col2 = st.columns(2)
            with col1:
                selected_case = st.selectbox(
                    "Assign to Case *",
                    list(case_options.keys()),
                    key=f"case_{form_key}",
                )
                evidence_number = st.text_input(
                    "Evidence Number (auto if blank)",
                    key=f"evnum_{form_key}",
                )
                source_of_evidence = st.text_input(
                    "Source of Evidence",
                    key=f"source_{form_key}",
                    help="Where the evidence was obtained from",
                )
            with col2:
                description = st.text_area(
                    "Evidence Description",
                    key=f"desc_{form_key}",
                    height=80,
                )
                date_received = st.date_input(
                    "Date Received",
                    value=date.today(),
                    key=f"date_{form_key}",
                )
                received_from = st.text_input(
                    "Received From",
                    key=f"from_{form_key}",
                )

            col_up1, col_up2 = st.columns(2)
            with col_up1:
                uploaded_by = st.text_input(
                    "Uploaded By *",
                    key=f"uploader_{form_key}",
                )

            st.markdown('<div class="section-divider"></div>', unsafe_allow_html=True)

            # ── Device Information ──
            st.markdown("##### 📱 Source Device Information")
            st.caption("Relevant to Section 63 — Schedule Part A")

            dcol1, dcol2 = st.columns(2)
            with dcol1:
                device_type = st.selectbox(
                    "Device Type",
                    DEVICE_TYPE_OPTIONS,
                    key=f"devtype_{form_key}",
                )
                device_make = st.text_input(
                    "Make & Brand",
                    key=f"make_{form_key}",
                )
                device_model = st.text_input(
                    "Model",
                    key=f"model_{form_key}",
                )
                device_colour = st.text_input(
                    "Colour",
                    key=f"colour_{form_key}",
                )
                device_serial = st.text_input(
                    "Serial Number",
                    key=f"serial_{form_key}",
                )
            with dcol2:
                device_imei = st.text_input(
                    "IMEI",
                    key=f"imei_{form_key}",
                )
                device_uin = st.text_input(
                    "UIN",
                    key=f"uin_{form_key}",
                )
                device_uid = st.text_input(
                    "UID",
                    key=f"uid_{form_key}",
                )
                device_mac_address = st.text_input(
                    "MAC Address",
                    key=f"mac_{form_key}",
                )
                device_cloud_identifier = st.text_input(
                    "Cloud Identifier",
                    key=f"cloud_{form_key}",
                )

            st.markdown("##### 🔒 Control Information")
            ccol1, ccol2 = st.columns(2)
            with ccol1:
                device_owned_by = st.text_input(
                    "Owned By", key=f"owned_{form_key}"
                )
                device_maintained_by = st.text_input(
                    "Maintained By", key=f"maintained_{form_key}"
                )
            with ccol2:
                device_managed_by = st.text_input(
                    "Managed By", key=f"managed_{form_key}"
                )
                device_operated_by = st.text_input(
                    "Operated By", key=f"operated_{form_key}"
                )

            device_location = st.text_input(
                "Location of Device",
                key=f"location_{form_key}",
            )

            st.markdown("")
            submitted = st.form_submit_button(
                "💾  Register Evidence", type="primary"
            )

        if submitted:
            case_id = case_options.get(selected_case)

            form_data = {
                "case_id": case_id,
                "evidence_number": evidence_number,
                "description": description,
                "source_of_evidence": source_of_evidence,
                "date_received": str(date_received) if date_received else None,
                "received_from": received_from,
                "uploaded_by": uploaded_by,
                "device_type": device_type,
                "device_make": device_make,
                "device_model": device_model,
                "device_colour": device_colour,
                "device_serial": device_serial,
                "device_imei": device_imei,
                "device_uin": device_uin,
                "device_uid": device_uid,
                "device_mac_address": device_mac_address,
                "device_cloud_identifier": device_cloud_identifier,
                "device_owned_by": device_owned_by,
                "device_maintained_by": device_maintained_by,
                "device_managed_by": device_managed_by,
                "device_operated_by": device_operated_by,
                "device_location": device_location,
            }

            try:
                record = create_evidence(file_bytes, file_name, form_data, session)

                # Auto-create an "Intake" chain of custody event
                create_coc_event(
                    evidence_id=record.id,
                    event_type="Intake / Received",
                    session=session,
                    person_handling=uploaded_by or None,
                    from_person=received_from or None,
                    remarks=f"Evidence received and registered. Source: {source_of_evidence or 'N/A'}",
                )

                session.commit()
                st.success(
                    f"✅ Evidence registered successfully!\n\n"
                    f"**Evidence Number:** `{record.evidence_number}`\n\n"
                    f"**Evidence ID:** `{record.id}`\n\n"
                    f"**SHA-256:** `{record.sha256_hash}`"
                )
                st.balloons()
            except Exception as exc:
                session.rollback()
                st.error(f"❌ Error saving evidence: {exc}")
