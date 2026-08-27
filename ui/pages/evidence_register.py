"""
EvidenceVault BSA — Evidence Register Page.

Displays all evidence records in a searchable, filterable register
with inline actions for viewing details, downloading reports,
and managing items.
"""

from __future__ import annotations

import json

import pandas as pd
import streamlit as st
from sqlalchemy.orm import Session

from database.models import CertificateRecord, EvidenceRecord
from services.evidence_service import (
    get_all_evidence,
    get_evidence_metadata,
    search_evidence,
    update_evidence,
)
from services.coc_service import get_coc_timeline
from services.pdf_service import generate_hash_report_pdf
from services.verification_service import (
    identify_file,
    verify_bytes,
    verify_stored_file,
)


def render_evidence_register(session: Session) -> None:
    """Render the evidence register page."""

    # ── Header ──
    st.markdown(
        """
        <div class="page-header fade-in-up">
            <div class="header-icon">🗄️</div>
            <div class="header-text">
                <h1>Evidence Register</h1>
                <p>Search, view, and manage all registered electronic evidence</p>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    # ── Vault-wide integrity tools ──
    _render_vault_tools(session)

    # ── Search & Filters ──
    col_search, col_status = st.columns([3, 1])
    with col_search:
        search_query = st.text_input(
            "🔍 Search",
            placeholder="Search by evidence number, filename, hash value…",
            label_visibility="collapsed",
        )
    with col_status:
        status_filter = st.selectbox(
            "Status",
            ["All", "Active", "Archived"],
            label_visibility="collapsed",
        )

    st.markdown('<div class="section-divider"></div>', unsafe_allow_html=True)

    # ── Fetch Records ──
    if search_query:
        records = search_evidence(search_query, session)
    else:
        status_val = None
        if status_filter == "Active":
            status_val = "active"
        elif status_filter == "Archived":
            status_val = "archived"
        records = get_all_evidence(session, status=status_val)

    # ── Summary ──
    st.markdown(f"**{len(records)}** record(s) found")

    if not records:
        st.markdown(
            """
            <div class="info-box">
                No evidence records match your criteria. Upload evidence to get started.
            </div>
            """,
            unsafe_allow_html=True,
        )
        return

    # ── Tabular View ──
    for idx, ev in enumerate(records):
        status_class = "badge-active" if ev.status == "active" else "badge-archived"
        status_label = ev.status.upper()

        case = ev.case
        case_info = f"Case: {case.case_number}" if case else "No case assigned"
        ts = (
            ev.upload_timestamp.strftime("%d %b %Y, %H:%M")
            if ev.upload_timestamp
            else "—"
        )

        with st.container():
            st.markdown(
                f"""
                <div class="evidence-card fade-in-up">
                    <div style="display:flex; justify-content:space-between; align-items:center;">
                        <div>
                            <strong style="color: var(--text-primary); font-size:1.05rem;">
                                📄 {ev.file_name}
                            </strong>
                            <span class="badge {status_class}" style="margin-left: 10px;">
                                {status_label}
                            </span>
                            <span style="font-size:0.78rem; color:var(--gold); margin-left:8px;">
                                {ev.evidence_number or '—'}
                            </span>
                        </div>
                        <span style="font-size:0.8rem; color: var(--text-muted);">
                            {ts}
                        </span>
                    </div>
                    <div style="margin-top:0.4rem; font-size:0.82rem; color: var(--text-secondary);">
                        {ev.file_type} • {ev.file_size:,} bytes • {case_info}
                    </div>
                </div>
                """,
                unsafe_allow_html=True,
            )

            # Detail expander
            with st.expander(f"View Details — {ev.evidence_number or ev.file_name}", expanded=False):
                _render_evidence_detail(ev, session)




def _render_vault_tools(session: Session) -> None:
    """Vault-wide integrity: sweep everything, or identify a loose file."""

    with st.expander("🔍 Integrity Tools", expanded=False):
        tab_sweep, tab_identify = st.tabs([
            "🧾 Verify the whole vault",
            "❓ Identify a file",
        ])

        # ── Sweep ──
        with tab_sweep:
            st.caption(
                "Re-reads every stored file and checks it against its "
                "registered hashes. Nothing is written to the custody "
                "logs — a bulk sweep would flood every record. Use it to "
                "find problems, then re-verify the affected records "
                "individually so that check is recorded against them."
            )
            if st.button("🧾 Sweep all records", key="vault_sweep"):
                from services.verification_service import verify_all_stored

                with st.spinner("Hashing every stored file…"):
                    results = verify_all_stored(session)

                if not results:
                    st.info("No evidence records to check.")
                else:
                    problems = [r for r in results if not r.matched]
                    if not problems:
                        st.markdown(
                            f'<div class="info-box">✅ <b>All '
                            f"{len(results)} record(s) verified.</b> Every "
                            f"stored file matches the hashes registered at "
                            f"intake.</div>",
                            unsafe_allow_html=True,
                        )
                    else:
                        st.markdown(
                            f'<div class="warning-box">⚠️ <b>'
                            f"{len(problems)} of {len(results)} record(s) "
                            f"did not verify.</b> Open each below and "
                            f"re-verify it individually so the finding is "
                            f"recorded in its custody log.</div>",
                            unsafe_allow_html=True,
                        )

                    st.dataframe(
                        pd.DataFrame([
                            {
                                "Evidence": r.evidence_number or r.evidence_id[:8],
                                "File": r.file_name,
                                "Result": r.verdict.upper(),
                                "Detail": r.summary,
                            }
                            for r in results
                        ]),
                        use_container_width=True,
                        hide_index=True,
                    )

        # ── Identify ──
        with tab_identify:
            st.caption(
                "Someone hands you a document and says it came from the "
                "case. Hash it and find out whether the vault holds it — "
                "without needing to know which record to look at."
            )
            unknown = st.file_uploader(
                "File to identify",
                key="identify_upload",
                label_visibility="collapsed",
            )
            if unknown is not None:
                with st.spinner("Hashing and searching…"):
                    matches = identify_file(unknown.getvalue(), session)

                if matches:
                    st.markdown(
                        f'<div class="info-box">✅ <b>Found in the vault.</b> '
                        f"This file matches {len(matches)} registered "
                        f"record(s).</div>",
                        unsafe_allow_html=True,
                    )
                    for match in matches:
                        st.markdown(
                            f"- **{match.evidence_number or match.evidence_id[:8]}** "
                            f"— registered as `{match.file_name}`"
                        )
                    st.caption(
                        "The registered file name may differ from the name "
                        "on the copy you were given. The hash is what "
                        "identifies the record, not the name."
                    )
                else:
                    st.markdown(
                        '<div class="warning-box">❌ <b>Not in the vault.</b> '
                        "No registered record has this file's hash. Either "
                        "it was never registered here, or its content "
                        "differs from what was.</div>",
                        unsafe_allow_html=True,
                    )


def _render_verification_result(result) -> None:
    """Render one verification outcome with the per-algorithm detail."""
    if result.verdict == "match":
        st.markdown(
            f'<div class="info-box">✅ <b>Match.</b> {result.summary}</div>',
            unsafe_allow_html=True,
        )
    elif result.verdict == "inconsistent":
        st.markdown(
            f'<div class="warning-box">⚠️ <b>Inconsistent record.</b> '
            f"{result.summary}</div>",
            unsafe_allow_html=True,
        )
    elif result.verdict == "missing":
        st.markdown(
            f'<div class="warning-box">📂 <b>Stored file missing.</b> '
            f"{result.summary}</div>",
            unsafe_allow_html=True,
        )
    elif result.verdict == "error":
        st.markdown(
            f'<div class="warning-box">⚠️ {result.summary}</div>',
            unsafe_allow_html=True,
        )
    else:
        st.markdown(
            f'<div class="warning-box">❌ <b>Does not match.</b> '
            f"{result.summary}</div>",
            unsafe_allow_html=True,
        )

    for algorithm, (expected, actual, ok) in result.comparisons.items():
        icon = "✅" if ok else "❌"
        st.markdown(
            f'<div class="hash-display" style="margin-bottom:0.4rem;'
            f'font-size:0.68rem;">'
            f'<span class="hash-label">{icon} {algorithm}</span><br/>'
            f"registered: {expected}<br/>"
            f"computed&nbsp;&nbsp;: {actual}"
            f"</div>",
            unsafe_allow_html=True,
        )


def _render_verify_panel(ev: EvidenceRecord, session: Session) -> None:
    """
    Two integrity checks on one record.

    Re-verify reads the file back off disk and confirms the vault still
    holds what it registered. Compare takes a file someone has handed
    you and answers whether it is the same one.
    """
    st.markdown("---")
    st.markdown("##### 🔍 Integrity Check")
    st.caption(
        "A hash proves nothing until it is checked again. Both checks "
        "below are written into this record's chain of custody, so a "
        "passing check on a given date becomes part of the evidence."
    )

    verified_by = st.text_input(
        "Checked by (recorded in the custody log)",
        key=f"verifier_{ev.id}",
        placeholder="e.g. Adv. Priya Mehta",
    )

    col_a, col_b = st.columns(2)

    with col_a:
        st.markdown("**Re-verify the stored file**")
        st.caption("Is the file in the vault still the one registered?")
        if st.button("🔐 Re-verify", key=f"reverify_{ev.id}"):
            with st.spinner("Reading and hashing…"):
                result = verify_stored_file(
                    ev, session, verified_by.strip() or None
                )
                session.commit()
            _render_verification_result(result)

    with col_b:
        st.markdown("**Compare a file you have been given**")
        st.caption("Is this the same file as the one on record?")
        candidate = st.file_uploader(
            "File to compare",
            key=f"compare_{ev.id}",
            label_visibility="collapsed",
        )
        if candidate is not None and st.button(
            "🔎 Compare", key=f"docompare_{ev.id}"
        ):
            with st.spinner("Hashing…"):
                from services.verification_service import log_verification

                result = verify_bytes(candidate.getvalue(), ev)
                log_verification(result, session, verified_by.strip() or None)
                session.commit()
            _render_verification_result(result)


def _render_evidence_detail(ev: EvidenceRecord, session: Session) -> None:
    """Render full detail view for a single evidence record."""

    case = ev.case
    detail_col1, detail_col2 = st.columns(2)

    with detail_col1:
        st.markdown("**Evidence ID:**")
        st.code(ev.id, language=None)
        st.markdown(f"**Evidence Number:** {ev.evidence_number or '—'}")
        st.markdown(f"**File Type:** {ev.file_type}")
        st.markdown(f"**File Size:** {ev.file_size:,} bytes")
        if ev.source_of_evidence:
            st.markdown(f"**Source:** {ev.source_of_evidence}")
        if ev.received_from:
            st.markdown(f"**Received From:** {ev.received_from}")
        if ev.uploaded_by:
            st.markdown(f"**Uploaded By:** {ev.uploaded_by}")

    with detail_col2:
        st.markdown(f"**Case Number:** {case.case_number if case else '—'}")
        st.markdown(f"**Case Name:** {case.case_name if case else '—'}")
        if ev.description:
            st.markdown(f"**Notes:** {ev.description}")

    # ── Device Information ──
    if ev.device_type:
        st.markdown("---")
        st.markdown("##### 📱 Device Information")
        dcol1, dcol2 = st.columns(2)
        with dcol1:
            st.markdown(f"**Device Type:** {ev.device_type}")
            if ev.device_make:
                st.markdown(f"**Make:** {ev.device_make}")
            if ev.device_model:
                st.markdown(f"**Model:** {ev.device_model}")
            if ev.device_colour:
                st.markdown(f"**Colour:** {ev.device_colour}")
            if ev.device_serial:
                st.markdown(f"**Serial No.:** {ev.device_serial}")
        with dcol2:
            if ev.device_imei:
                st.markdown(f"**IMEI:** {ev.device_imei}")
            if ev.device_uin:
                st.markdown(f"**UIN:** {ev.device_uin}")
            if ev.device_uid:
                st.markdown(f"**UID:** {ev.device_uid}")
            if ev.device_mac_address:
                st.markdown(f"**MAC:** {ev.device_mac_address}")
            if ev.device_cloud_identifier:
                st.markdown(f"**Cloud ID:** {ev.device_cloud_identifier}")
            if ev.device_location:
                st.markdown(f"**Location:** {ev.device_location}")

    # ── Hash Values ──
    st.markdown("---")
    st.markdown("##### 🔐 Hash Values")
    for algo, val in [
        ("SHA-256", ev.sha256_hash),
        ("SHA-1", ev.sha1_hash),
        ("MD5", ev.md5_hash),
    ]:
        st.markdown(
            f"""
            <div class="hash-display" style="margin-bottom:0.4rem; font-size:0.72rem;">
                <span class="hash-label">{algo}</span><br/>{val}
            </div>
            """,
            unsafe_allow_html=True,
        )

    # ── Integrity check ──
    _render_verify_panel(ev, session)

    # ── Metadata ──
    meta = get_evidence_metadata(ev)
    if meta:
        with st.expander("📊 Full Metadata JSON"):
            st.json(meta)

    # ── Custody History ──
    coc_events = get_coc_timeline(ev.id, session)
    if coc_events:
        st.markdown("---")
        st.markdown(f"##### 🔗 Custody History ({len(coc_events)} events)")
        for event in coc_events:
            ts = event.timestamp.strftime("%d %b %Y, %H:%M") if event.timestamp else "—"
            st.caption(
                f"• **{event.event_type}** — {ts}"
                + (f" — {event.person_handling}" if event.person_handling else "")
                + (f" — {event.remarks}" if event.remarks else "")
            )

    # ── Certificate Status ──
    certs = (
        session.query(CertificateRecord)
        .filter_by(evidence_id=ev.id)
        .all()
    )
    st.markdown("---")
    if certs:
        st.markdown(f"##### 📜 Certificates ({len(certs)} generated)")
        for cert in certs:
            st.caption(
                f"• {cert.certificate_number} — "
                f"{cert.generated_at.strftime('%d %b %Y') if cert.generated_at else '—'} — "
                f"Certifier: {cert.certifier_name}"
            )
    else:
        st.caption("📜 No certificates generated for this evidence.")

    # ── Actions ──
    st.markdown("---")
    action_col1, action_col2, action_col3 = st.columns(3)

    with action_col1:
        # Download hash report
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
            "📄 Hash Report PDF",
            data=hash_pdf,
            file_name=f"HashReport_{ev.evidence_number or ev.id[:8]}.pdf",
            mime="application/pdf",
            key=f"hash_dl_{ev.id}",
        )

    with action_col2:
        if ev.status == "active":
            if st.button(
                "📦 Archive",
                key=f"archive_{ev.id}",
            ):
                update_evidence(ev.id, {"status": "archived"}, session)
                session.commit()
                st.rerun()
        else:
            if st.button(
                "♻️ Restore",
                key=f"restore_{ev.id}",
            ):
                update_evidence(ev.id, {"status": "active"}, session)
                session.commit()
                st.rerun()
