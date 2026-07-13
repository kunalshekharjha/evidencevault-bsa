"""
EvidenceVault BSA — AI Compliance Copilot Page.

Provides three workflow tabs:
  1. Gap Analysis     — Run compliance checks against BSA Section 63
  2. Draft Generator  — Generate Part B certificate narrative drafts
  3. Draft Manager    — Review, edit, and approve drafts (human-in-the-loop)
"""

from __future__ import annotations

import json
from datetime import datetime, timezone

import streamlit as st
from sqlalchemy.orm import Session

from config.settings import (
    DRAFT_STATUS_APPROVED,
    DRAFT_STATUS_DRAFT,
    DRAFT_STATUS_FINALIZED,
    DRAFT_STATUS_REVIEWED,
    LEGAL_DISCLAIMER,
)
from database.models import CopilotDraft, EvidenceRecord
from services.compliance_copilot import (
    approve_draft,
    check_compliance_gaps,
    generate_part_b_draft,
    get_drafts_for_evidence,
    save_draft,
    sanitize_evidence_metadata,
    transition_draft,
    update_draft_text,
)


# ── Severity badge colours ──
_SEVERITY_COLOURS = {
    "critical": "#FF4B4B",
    "warning": "#FFA726",
    "info": "#42A5F5",
}

_STATUS_COLOURS = {
    "draft": "#FFA726",
    "reviewed": "#42A5F5",
    "approved": "#66BB6A",
    "finalized": "#AB47BC",
}


def _select_evidence(session: Session) -> EvidenceRecord | None:
    """Render evidence selector and return the chosen record."""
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
                No evidence records found. Upload evidence from the
                <b>Evidence Intake</b> page first.
            </div>
            """,
            unsafe_allow_html=True,
        )
        return None

    options = {}
    for ev in evidence_list:
        case = ev.case
        case_info = f" | Case: {case.case_number}" if case else ""
        label = f"{ev.evidence_number or ev.id[:8]} — {ev.file_name}{case_info}"
        options[label] = ev

    selected = st.selectbox(
        "Select Evidence Record",
        list(options.keys()),
        key="copilot_evidence_select",
    )
    return options[selected]


def _render_evidence_card(evidence: EvidenceRecord) -> None:
    """Display a summary card for the selected evidence."""
    case = evidence.case
    case_num = case.case_number if case else "—"
    st.markdown(
        f'<div class="evidence-card fade-in-up">'
        f'<strong>📄 {evidence.file_name}</strong>'
        f'<span class="badge badge-active" style="margin-left:8px;">'
        f'{evidence.evidence_number or evidence.id[:8]}'
        f'</span><br/>'
        f'<span style="font-size:0.85rem; color: var(--text-secondary);">'
        f'{evidence.file_type} • {evidence.file_size:,} bytes • Case: {case_num}'
        f'</span>'
        f'</div>',
        unsafe_allow_html=True,
    )


def render_copilot_page(session: Session) -> None:
    """Render the AI Compliance Copilot page."""

    # ── Header ──
    st.markdown(
        """
        <div class="page-header fade-in-up">
            <div class="header-icon">🤖</div>
            <div class="header-text">
                <h1>Compliance Copilot</h1>
                <p>AI-assisted gap analysis and Part B narrative drafting under BSA Section 63</p>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    st.markdown(
        """
        <div class="info-box">
            🔒 <b>Privacy:</b> The copilot analyses only structural metadata
            (hashes, device fields, timestamps). Raw file contents are
            <b>never</b> accessed or processed.
        </div>
        """,
        unsafe_allow_html=True,
    )

    # ── Select Evidence ──
    evidence = _select_evidence(session)
    if not evidence:
        return

    _render_evidence_card(evidence)
    st.markdown('<div class="section-divider"></div>', unsafe_allow_html=True)

    # ── Tabs ──
    tab_gaps, tab_draft, tab_manage = st.tabs([
        "🔍 Gap Analysis",
        "✍️ Draft Generator",
        "📋 Draft Manager",
    ])

    # ─────────────────────────────────────────
    # TAB 1: Gap Analysis
    # ─────────────────────────────────────────
    with tab_gaps:
        st.markdown(
            """
            <div class="info-box">
                Analyse the evidence metadata against Section 63 BSA
                requirements and Pune Bar Association (2026) guidelines.
            </div>
            """,
            unsafe_allow_html=True,
        )

        if st.button("🔍  Run Compliance Check", type="primary", key="run_gap_check"):
            with st.spinner("Analysing compliance gaps..."):
                metadata = sanitize_evidence_metadata(evidence)
                report = check_compliance_gaps(metadata)

            # ── Overall Status ──
            status_color = {
                "compliant": "#66BB6A",
                "at_risk": "#FFA726",
                "deficient": "#FF4B4B",
            }
            status_icon = {
                "compliant": "✅",
                "at_risk": "⚠️",
                "deficient": "🚨",
            }

            st.markdown(
                f'<div style="padding:1rem;border-radius:12px;'
                f'border:1px solid {status_color.get(report.overall_status, "#888")};'
                f'margin:1rem 0;">'
                f'<span style="font-size:1.5rem;">'
                f'{status_icon.get(report.overall_status, "❓")}</span> '
                f'<strong style="font-size:1.1rem;">'
                f'Overall Status: {report.overall_status.upper()}</strong>'
                f'<br/><span style="font-size:0.85rem;color:#8B95A5;">'
                f'Critical: {report.critical_count} | '
                f'Warnings: {report.warning_count} | '
                f'Info: {report.info_count}</span>'
                f'</div>',
                unsafe_allow_html=True,
            )

            # ── Gap Items ──
            if report.items:
                for item in report.items:
                    colour = _SEVERITY_COLOURS.get(item.severity, "#888")
                    st.markdown(
                        f'<div style="padding:0.75rem 1rem;margin:0.5rem 0;'
                        f'border-left:4px solid {colour};'
                        f'border-radius:0 8px 8px 0;'
                        f'background:rgba(255,255,255,0.03);">'
                        f'<span style="color:{colour};font-weight:700;'
                        f'text-transform:uppercase;font-size:0.75rem;">'
                        f'{item.severity}</span> '
                        f'<strong>{item.field}</strong><br/>'
                        f'<span style="color:#8B95A5;font-size:0.85rem;">'
                        f'{item.description}</span><br/>'
                        f'<span style="color:#5A6577;font-size:0.75rem;">'
                        f'📖 {item.statutory_ref}</span>'
                        f'</div>',
                        unsafe_allow_html=True,
                    )
            else:
                st.success("No compliance gaps found. All required fields are documented.")

            # Store report in session state for the draft generator
            st.session_state["copilot_gap_report"] = report
            st.session_state["copilot_metadata"] = metadata

    # ─────────────────────────────────────────
    # TAB 2: Draft Generator
    # ─────────────────────────────────────────
    with tab_draft:
        st.markdown(
            """
            <div class="info-box">
                Generate a structured Part B certificate narrative draft.
                The draft will enter an editable state and <b>must be
                explicitly approved</b> by an expert before use.
            </div>
            """,
            unsafe_allow_html=True,
        )

        # Check if gap analysis was run
        metadata = st.session_state.get("copilot_metadata")
        gap_report = st.session_state.get("copilot_gap_report")

        if not metadata or not gap_report:
            st.markdown(
                """
                <div class="warning-box">
                    Run a <b>Gap Analysis</b> first (in the previous tab)
                    to populate the compliance data needed for drafting.
                </div>
                """,
                unsafe_allow_html=True,
            )
        else:
            user_narrative = st.text_area(
                "Expert Narrative (optional)",
                placeholder=(
                    "Describe the extraction method, hash verification steps, "
                    "chain of custody, and any limitations noted..."
                ),
                height=120,
                key="copilot_narrative",
            )

            if st.button(
                "✍️  Generate Part B Draft",
                type="primary",
                key="generate_draft",
            ):
                with st.spinner("Generating draft..."):
                    draft_text = generate_part_b_draft(
                        metadata=metadata,
                        gap_report=gap_report,
                        user_narrative=user_narrative,
                    )

                st.markdown("### 📄 Generated Draft")
                st.text(draft_text)

                # Save to database
                try:
                    draft_record = save_draft(
                        evidence_id=evidence.id,
                        draft_type="part_b_narrative",
                        generated_text=draft_text,
                        session=session,
                        gap_report=gap_report,
                        user_narrative=user_narrative,
                    )
                    session.commit()
                    st.success(
                        f"Draft saved with ID: **{draft_record.id[:8]}...** "
                        f"(Status: DRAFT). Go to the Draft Manager tab to "
                        f"review and approve."
                    )
                except Exception as exc:
                    session.rollback()
                    st.error(f"Error saving draft: {exc}")

    # ─────────────────────────────────────────
    # TAB 3: Draft Manager
    # ─────────────────────────────────────────
    with tab_manage:
        st.markdown(
            """
            <div class="info-box">
                Review, edit, and approve AI-generated drafts.
                Drafts must progress through:
                <b>Draft → Reviewed → Approved → Finalized</b>.
            </div>
            """,
            unsafe_allow_html=True,
        )

        drafts = get_drafts_for_evidence(evidence.id, session)

        if not drafts:
            st.markdown(
                """
                <div class="info-box">
                    No drafts found for this evidence. Generate one
                    from the <b>Draft Generator</b> tab.
                </div>
                """,
                unsafe_allow_html=True,
            )
        else:
            st.markdown(f"**{len(drafts)}** draft(s) found")

            for draft in drafts:
                colour = _STATUS_COLOURS.get(draft.status, "#888")
                created = draft.created_at.strftime("%d %b %Y, %H:%M") if draft.created_at else "—"

                st.markdown(
                    f'<div style="padding:0.75rem 1rem;margin:0.5rem 0;'
                    f'border:1px solid {colour};border-radius:10px;'
                    f'background:rgba(255,255,255,0.02);">'
                    f'<strong>{draft.draft_type}</strong> '
                    f'<span style="background:{colour};color:#fff;'
                    f'padding:2px 8px;border-radius:4px;font-size:0.7rem;'
                    f'text-transform:uppercase;margin-left:6px;">'
                    f'{draft.status}</span>'
                    f'<span style="float:right;color:#5A6577;font-size:0.8rem;">'
                    f'{created}</span>'
                    f'</div>',
                    unsafe_allow_html=True,
                )

                with st.expander(f"View / Manage — {draft.id[:8]}...", expanded=False):
                    # Show current text
                    current_text = draft.edited_text or draft.generated_text
                    st.text(current_text)

                    # Gap report summary
                    if draft.gap_report_json:
                        try:
                            gap_data = json.loads(draft.gap_report_json)
                            st.caption(
                                f"Gap Report: {gap_data.get('overall_status', '?').upper()} "
                                f"(C:{gap_data.get('critical_count', 0)} "
                                f"W:{gap_data.get('warning_count', 0)} "
                                f"I:{gap_data.get('info_count', 0)})"
                            )
                        except json.JSONDecodeError:
                            pass

                    if draft.reviewed_by:
                        st.caption(f"Reviewed by: {draft.reviewed_by}")
                    if draft.approved_at:
                        st.caption(
                            f"Approved: {draft.approved_at.strftime('%d %b %Y, %H:%M')}"
                        )

                    st.markdown("---")

                    # ── Actions based on current status ──
                    if draft.status == DRAFT_STATUS_DRAFT:
                        col_a, col_b = st.columns(2)
                        with col_a:
                            edited = st.text_area(
                                "Edit Draft Text",
                                value=current_text,
                                height=200,
                                key=f"edit_{draft.id}",
                            )
                        with col_b:
                            reviewer = st.text_input(
                                "Reviewer Name",
                                key=f"reviewer_{draft.id}",
                            )
                            if st.button(
                                "📝 Mark as Reviewed",
                                key=f"review_{draft.id}",
                                type="primary",
                            ):
                                if not reviewer.strip():
                                    st.error("Reviewer name is required.")
                                else:
                                    try:
                                        update_draft_text(draft.id, edited, session)
                                        transition_draft(
                                            draft.id,
                                            DRAFT_STATUS_REVIEWED,
                                            session,
                                            reviewed_by=reviewer.strip(),
                                        )
                                        session.commit()
                                        st.success("Draft marked as REVIEWED.")
                                        st.rerun()
                                    except Exception as exc:
                                        session.rollback()
                                        st.error(f"Error: {exc}")

                    elif draft.status == DRAFT_STATUS_REVIEWED:
                        col_a, col_b = st.columns(2)
                        with col_a:
                            approver = st.text_input(
                                "Approver Name",
                                key=f"approver_{draft.id}",
                            )
                            if st.button(
                                "✅ Approve Draft",
                                key=f"approve_{draft.id}",
                                type="primary",
                            ):
                                if not approver.strip():
                                    st.error("Approver name is required.")
                                else:
                                    try:
                                        approve_draft(
                                            draft.id, session, approver.strip()
                                        )
                                        session.commit()
                                        st.success("Draft APPROVED.")
                                        st.rerun()
                                    except Exception as exc:
                                        session.rollback()
                                        st.error(f"Error: {exc}")
                        with col_b:
                            if st.button(
                                "↩️ Send Back to Draft",
                                key=f"sendback_{draft.id}",
                            ):
                                try:
                                    transition_draft(
                                        draft.id,
                                        DRAFT_STATUS_DRAFT,
                                        session,
                                    )
                                    session.commit()
                                    st.info("Draft sent back for editing.")
                                    st.rerun()
                                except Exception as exc:
                                    session.rollback()
                                    st.error(f"Error: {exc}")

                    elif draft.status == DRAFT_STATUS_APPROVED:
                        if st.button(
                            "🔒 Finalize Draft",
                            key=f"finalize_{draft.id}",
                            type="primary",
                        ):
                            try:
                                transition_draft(
                                    draft.id,
                                    DRAFT_STATUS_FINALIZED,
                                    session,
                                )
                                session.commit()
                                st.success(
                                    "Draft FINALIZED. It can now be attached "
                                    "to a Section 63 certificate."
                                )
                                st.rerun()
                            except Exception as exc:
                                session.rollback()
                                st.error(f"Error: {exc}")

                    elif draft.status == DRAFT_STATUS_FINALIZED:
                        st.markdown(
                            '<span style="color:#66BB6A;">🔒 This draft '
                            "is finalized and locked.</span>",
                            unsafe_allow_html=True,
                        )

                        # Download the finalized text
                        final_text = draft.edited_text or draft.generated_text
                        st.download_button(
                            "📥 Download Finalized Narrative",
                            data=final_text.encode("utf-8"),
                            file_name=f"PartB_Narrative_{draft.id[:8]}.txt",
                            mime="text/plain",
                            key=f"dl_{draft.id}",
                        )
