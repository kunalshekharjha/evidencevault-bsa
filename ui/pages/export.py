"""
EvidenceVault BSA — Export Page.

Allows users to select evidence items and export them as
ZIP bundles or download the full register as CSV.
"""

from __future__ import annotations

import streamlit as st
from sqlalchemy.orm import Session

from database.models import EvidenceRecord
from services.export_service import export_evidence_bundle, export_register_csv
from services.pdf_service import generate_hash_report_pdf
from services.evidence_service import get_evidence_metadata


def render_export_page(session: Session) -> None:
    """Render the export page."""

    # ── Header ──
    st.markdown(
        """
        <div class="page-header fade-in-up">
            <div class="header-icon">📦</div>
            <div class="header-text">
                <h1>Export Evidence Package</h1>
                <p>Download evidence bundles, hash reports, and register exports</p>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    evidence_list = (
        session.query(EvidenceRecord)
        .order_by(EvidenceRecord.upload_timestamp.desc())
        .all()
    )

    if not evidence_list:
        st.markdown(
            """
            <div class="warning-box">
                No evidence records found. Upload evidence first to enable exports.
            </div>
            """,
            unsafe_allow_html=True,
        )
        return

    # ── Section 1: ZIP Bundle Export ──
    st.markdown("### 📦 Complete Evidence Package (ZIP)")
    st.markdown(
        """
        <div class="info-box">
            Select evidence items to include in a ZIP bundle. Each item will include:
            <ol style="margin:0.5rem 0; padding-left:1.2rem; font-size:0.85rem;">
                <li>Original File</li>
                <li>Hash Report PDF</li>
                <li>Metadata JSON</li>
                <li>Chain of Custody Report PDF (if events exist)</li>
                <li>Section 63 Certificate PDF (if generated)</li>
                <li>Manifest File</li>
            </ol>
        </div>
        """,
        unsafe_allow_html=True,
    )

    # Multi-select
    options = {}
    for ev in evidence_list:
        case = ev.case
        case_tag = f" | {case.case_number}" if case else ""
        label = f"{ev.evidence_number or ev.id[:8]} — {ev.file_name}{case_tag}"
        options[label] = ev.id

    selected_labels = st.multiselect(
        "Select Evidence Items",
        list(options.keys()),
        default=list(options.keys()),
    )
    selected_ids = [options[label] for label in selected_labels]

    if selected_ids:
        st.markdown(f"**{len(selected_ids)}** item(s) selected")

        if st.button("🗜️  Generate ZIP Bundle", type="primary"):
            with st.spinner("Building export bundle…"):
                try:
                    zip_bytes = export_evidence_bundle(selected_ids, session)
                    st.download_button(
                        label="📥  Download ZIP Bundle",
                        data=zip_bytes,
                        file_name="EvidenceVault_Export.zip",
                        mime="application/zip",
                        key="zip_download",
                    )
                    st.success(
                        f"✅ Bundle ready! {len(selected_ids)} item(s) packaged."
                    )
                except Exception as exc:
                    st.error(f"❌ Export failed: {exc}")

    st.markdown('<div class="section-divider"></div>', unsafe_allow_html=True)

    # ── Section 2: Individual Hash Reports ──
    st.markdown("### 📄 Individual Hash Reports")
    st.markdown(
        """
        <div class="info-box">
            Download standalone Hash Integrity Report PDFs for individual evidence items.
        </div>
        """,
        unsafe_allow_html=True,
    )

    for ev in evidence_list:
        case = ev.case
        col_info, col_action = st.columns([3, 1])
        with col_info:
            case_tag = f" • Case: {case.case_number}" if case else ""
            st.markdown(
                f"**📄 {ev.file_name}** — "
                f"`{ev.sha256_hash[:16]}…`{case_tag}"
            )
        with col_action:
            meta = get_evidence_metadata(ev)
            case_number = case.case_number if case else None
            case_name = case.case_name if case else None
            hash_pdf = generate_hash_report_pdf(
                evidence_id=ev.id,
                file_name=ev.file_name,
                file_size=ev.file_size,
                file_type=ev.file_type,
                sha256_hash=ev.sha256_hash,
                sha1_hash=ev.sha1_hash,
                md5_hash=ev.md5_hash,
                metadata=meta,
                case_number=case_number,
                case_name=case_name,
            )
            st.download_button(
                "📥 PDF",
                data=hash_pdf,
                file_name=f"HashReport_{ev.evidence_number or ev.id[:8]}.pdf",
                mime="application/pdf",
                key=f"export_hash_{ev.id}",
            )

    st.markdown('<div class="section-divider"></div>', unsafe_allow_html=True)

    # ── Section 3: Register CSV Export ──
    st.markdown("### 📊 Evidence Register (CSV)")
    st.markdown(
        """
        <div class="info-box">
            Export the complete evidence register as a CSV file for record-keeping
            or import into other tools.
        </div>
        """,
        unsafe_allow_html=True,
    )

    if st.button("📊  Generate CSV Export"):
        try:
            csv_bytes = export_register_csv(session)
            st.download_button(
                label="📥  Download Register CSV",
                data=csv_bytes,
                file_name="EvidenceRegister.csv",
                mime="text/csv",
                key="csv_download",
            )
            st.success(
                f"✅ CSV export ready with {len(evidence_list)} records."
            )
        except Exception as exc:
            st.error(f"❌ CSV export failed: {exc}")
