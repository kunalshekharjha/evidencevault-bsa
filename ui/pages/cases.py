"""
EvidenceVault BSA — Cases Page.

Full case management: create, search, view, and edit cases.
Every evidence item must belong to a case.
"""

from __future__ import annotations

from datetime import datetime

import streamlit as st
from sqlalchemy.orm import Session

from database.models import Case, EvidenceRecord
from services.case_service import (
    create_case,
    get_all_cases,
    get_case_by_id,
    search_cases,
    update_case,
)
from services.demo_matters import (
    demo_matters_loaded,
    demo_summary_lines,
    load_all_demo_matters,
)
from services.demo_service import demo_is_loaded, load_demo_case
from ui.regime_panel import render_regime_panel
from config.settings import MATTER_TYPES


def _render_demo_loader(session: Session) -> None:
    """
    One-click loader for the deterministic demo case.

    Loading is idempotent — pressing it again rebuilds the same records
    with the same hashes, so a walkthrough always starts from the same
    state.
    """
    loaded = demo_is_loaded(session)
    matters_loaded = demo_matters_loaded(session)

    col_text, col_btn = st.columns([3, 1])
    with col_text:
        st.markdown(
            '<div class="info-box">'
            "🎬 <b>Demo data</b> — three synthetic matters, one for each "
            "regime outcome, plus a tamper case. All parties and files are "
            "fictional."
            "<ul style='margin:0.4rem 0 0 1rem;font-size:0.87rem;'>"
            + "".join(f"<li>{line}</li>" for line in demo_summary_lines())
            + "</ul></div>",
            unsafe_allow_html=True,
        )
    with col_btn:
        label = "🔄  Reload demo data" if matters_loaded else "🎬  Load demo data"
        if st.button(label, key="load_demo_matters", type="primary"):
            try:
                info = load_all_demo_matters(session)
                session.commit()
                st.success(
                    f"Loaded {len(info['matters'])} matters and "
                    f"{info['evidence_count']} exhibits, including the "
                    f"tamper case ({info['tamper_exhibit']})."
                )
                st.rerun()
            except Exception as exc:
                session.rollback()
                st.error(f"Could not load demo data: {exc}")

        st.caption("Loading is idempotent — it rebuilds the same records.")

        gap_label = "🔄  Reload gap-analysis case" if loaded else "🎬  Gap-analysis case"
        if st.button(gap_label, key="load_demo_case", type="secondary"):
            try:
                info = load_demo_case(session)
                session.commit()
                st.success(
                    f"Loaded **{info['case_number']}** — "
                    f"{info['evidence_number']}. Produces 1 critical, "
                    f"4 warning and 3 informational findings."
                )
                st.rerun()
            except Exception as exc:
                session.rollback()
                st.error(f"Could not load demo case: {exc}")


def render_cases_page(session: Session) -> None:
    """Render the case management page."""

    # ── Header ──
    st.markdown(
        """
        <div class="page-header fade-in-up">
            <div class="header-icon">📁</div>
            <div class="header-text">
                <h1>Case Management</h1>
                <p>Create and manage legal cases — all evidence must belong to a case</p>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    # ── One-click demo case ──
    _render_demo_loader(session)

    # ── Tabs ──
    tab_list, tab_create = st.tabs(["📋 Case Register", "➕ Create Case"])

    # ─────────────────────────────────────────
    # TAB 1: Case Register
    # ─────────────────────────────────────────
    with tab_list:
        # Search
        search_query = st.text_input(
            "🔍 Search Cases",
            placeholder="Search by case name, number, client, advocate…",
            key="case_search",
        )

        st.markdown('<div class="section-divider"></div>', unsafe_allow_html=True)

        # Fetch
        if search_query:
            cases = search_cases(search_query, session)
        else:
            cases = get_all_cases(session)

        st.markdown(f"**{len(cases)}** case(s) found")

        if not cases:
            st.markdown(
                """
                <div class="info-box">
                    No cases found. Create a case first using the
                    <b>Create Case</b> tab.
                </div>
                """,
                unsafe_allow_html=True,
            )
        else:
            for case in cases:
                # Count evidence items
                ev_count = (
                    session.query(EvidenceRecord)
                    .filter_by(case_id=case.id)
                    .count()
                )
                created = case.created_at.strftime("%d %b %Y") if case.created_at else "—"

                st.markdown(
                    f"""
                    <div class="evidence-card fade-in-up">
                        <div style="display:flex; justify-content:space-between; align-items:center;">
                            <div>
                                <strong style="color: var(--text-primary); font-size:1.05rem;">
                                    📁 {case.case_name}
                                </strong>
                                <span class="badge badge-active" style="margin-left: 10px;">
                                    {case.case_number}
                                </span>
                            </div>
                            <span style="font-size:0.8rem; color: var(--text-muted);">
                                Created: {created}
                            </span>
                        </div>
                        <div style="margin-top:0.4rem; font-size:0.82rem; color: var(--text-secondary);">
                            {case.matter_type or 'General'} • Client: {case.client_name or '—'}
                            • Advocate: {case.advocate_name or '—'}
                            • <b>{ev_count}</b> evidence item(s)
                        </div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )

                with st.expander(f"View / Edit — {case.case_number}", expanded=False):
                    _render_case_detail(case, session)

    # ─────────────────────────────────────────
    # TAB 2: Create Case
    # ─────────────────────────────────────────
    with tab_create:
        st.markdown(
            """
            <div class="info-box">
                Fill in the case details below. Case Number will be
                auto-generated if left blank.
            </div>
            """,
            unsafe_allow_html=True,
        )

        with st.form("create_case_form", clear_on_submit=True):
            col1, col2 = st.columns(2)
            with col1:
                case_name = st.text_input("Case Name *", key="new_case_name")
                case_number = st.text_input(
                    "Case Number (auto-generated if blank)",
                    key="new_case_number",
                )
                matter_type = st.selectbox(
                    "Matter Type",
                    [""] + MATTER_TYPES,
                    key="new_matter_type",
                )
                client_name = st.text_input("Client Name", key="new_client_name")

            with col2:
                opposing_party = st.text_input(
                    "Opposing Party", key="new_opposing"
                )
                advocate_name = st.text_input(
                    "Advocate Handling Matter", key="new_advocate"
                )
                case_description = st.text_area(
                    "Case Description", key="new_case_desc", height=150
                )

            submitted = st.form_submit_button(
                "💾  Create Case", type="primary"
            )

        if submitted:
            if not case_name.strip():
                st.error("⚠️ Case Name is required.")
            else:
                try:
                    new_case = create_case(
                        {
                            "case_name": case_name,
                            "case_number": case_number,
                            "matter_type": matter_type,
                            "client_name": client_name,
                            "opposing_party": opposing_party,
                            "advocate_name": advocate_name,
                            "case_description": case_description,
                        },
                        session,
                    )
                    session.commit()
                    st.success(
                        f"✅ Case created successfully!\n\n"
                        f"**Case Number:** `{new_case.case_number}`\n\n"
                        f"**Case Name:** {new_case.case_name}"
                    )
                    st.balloons()
                except ValueError as ve:
                    st.error(f"⚠️ {ve}")
                except Exception as exc:
                    session.rollback()
                    st.error(f"❌ Error creating case: {exc}")


def _render_case_detail(case: Case, session: Session) -> None:
    """Render case detail view with edit capability."""
    col1, col2 = st.columns(2)

    with col1:
        st.markdown(f"**Case Number:** {case.case_number}")
        st.markdown(f"**Case Name:** {case.case_name}")
        st.markdown(f"**Matter Type:** {case.matter_type or '—'}")
        st.markdown(f"**Client Name:** {case.client_name or '—'}")

    with col2:
        st.markdown(f"**Opposing Party:** {case.opposing_party or '—'}")
        st.markdown(f"**Advocate:** {case.advocate_name or '—'}")
        created = case.created_at.strftime("%d %b %Y, %H:%M") if case.created_at else "—"
        st.markdown(f"**Created:** {created}")

    if case.case_description:
        st.markdown(f"**Description:** {case.case_description}")

    # ── Which statute governs this matter (P0-1) ──
    st.markdown('<div class="section-divider"></div>', unsafe_allow_html=True)
    render_regime_panel(case, session)
    st.markdown('<div class="section-divider"></div>', unsafe_allow_html=True)

    # ── Retention posture (managed on the Data Protection page) ──
    from services.retention_service import assess_case

    retention = assess_case(case)
    hold = "🔒 legal hold ON" if retention.legal_hold else "hold lifted"
    st.caption(
        f"**Retention:** matter is *{retention.matter_status}* — {hold}. "
        f"{retention.summary} Manage on the Data Protection page."
    )

    # Evidence linked to this case
    evidence_items = (
        session.query(EvidenceRecord)
        .filter_by(case_id=case.id)
        .order_by(EvidenceRecord.upload_timestamp.desc())
        .all()
    )
    if evidence_items:
        st.markdown(f"**📄 Linked Evidence ({len(evidence_items)}):**")
        for ev in evidence_items:
            ts = ev.upload_timestamp.strftime("%d %b %Y") if ev.upload_timestamp else "—"
            st.caption(
                f"• {ev.evidence_number or ev.id[:8]} — {ev.file_name} "
                f"({ev.file_type}, {ev.file_size:,} bytes) — {ts}"
            )

    # Edit form
    st.markdown("---")
    st.markdown("##### ✏️ Edit Case")

    with st.form(f"edit_case_{case.id}"):
        e_col1, e_col2 = st.columns(2)
        with e_col1:
            e_name = st.text_input("Case Name", value=case.case_name, key=f"e_name_{case.id}")
            e_matter = st.selectbox(
                "Matter Type",
                [""] + MATTER_TYPES,
                index=(MATTER_TYPES.index(case.matter_type) + 1) if case.matter_type in MATTER_TYPES else 0,
                key=f"e_matter_{case.id}",
            )
            e_client = st.text_input("Client Name", value=case.client_name or "", key=f"e_client_{case.id}")
        with e_col2:
            e_opposing = st.text_input("Opposing Party", value=case.opposing_party or "", key=f"e_opp_{case.id}")
            e_advocate = st.text_input("Advocate", value=case.advocate_name or "", key=f"e_adv_{case.id}")
            e_desc = st.text_area("Description", value=case.case_description or "", key=f"e_desc_{case.id}")

        if st.form_submit_button("💾 Update Case"):
            try:
                update_case(
                    case.id,
                    {
                        "case_name": e_name,
                        "matter_type": e_matter,
                        "client_name": e_client,
                        "opposing_party": e_opposing,
                        "advocate_name": e_advocate,
                        "case_description": e_desc,
                    },
                    session,
                )
                session.commit()
                st.success("✅ Case updated!")
                st.rerun()
            except Exception as exc:
                session.rollback()
                st.error(f"❌ {exc}")
