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
    AI_SUGGESTION_LABEL,
    DRAFT_STATUS_APPROVED,
    DRAFT_STATUS_DRAFT,
    DRAFT_STATUS_FINALIZED,
    DRAFT_STATUS_REVIEWED,
    LEGAL_DISCLAIMER,
)
from database.models import CertificateRecord, CopilotDraft, EvidenceRecord
from services.ai_assist import (
    ai_available,
    availability_reason,
    enhance_part_b_draft,
)
from services.compliance_copilot import (
    all_authorities,
    approve_draft,
    check_compliance_gaps,
    generate_part_b_draft,
    get_drafts_for_evidence,
    log_ai_assist_event,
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


def _render_ai_label() -> None:
    """
    Render the standing label applied to every copilot output.

    Findings are suggestions for a qualified professional to verify —
    they are never presented as findings of fact.
    """
    st.markdown(
        f'<div style="padding:0.85rem 1rem;margin:0.75rem 0;'
        f'border-left:4px solid var(--warning);border-radius:0 8px 8px 0;'
        f'background:rgba(251,191,36,0.08);">'
        f'<strong style="color:var(--warning);">⚠️ AI-ASSISTED SUGGESTION</strong>'
        f'<br/><span style="font-size:0.85rem;color:var(--text-secondary);">'
        f'{AI_SUGGESTION_LABEL}</span>'
        f'<br/><span style="font-size:0.78rem;color:var(--text-muted);">'
        f'{LEGAL_DISCLAIMER}</span>'
        f'</div>',
        unsafe_allow_html=True,
    )


def _render_ai_status() -> None:
    """
    Show whether the optional AI step is active, and what it may send.

    The core workflow never needs connectivity; this panel exists so the
    user can see at a glance whether anything will leave the machine.
    """
    if ai_available():
        st.markdown(
            '<div class="info-box">'
            "🌐 <b>AI assist: ENABLED.</b> The deterministic draft will be "
            "rewritten into fluent prose. Only redacted structural data and "
            "public legal text are transmitted — never the file, the file "
            "name, hashes, party names or case identifiers. Every call is "
            "recorded in the transmission log and the chain of custody."
            "</div>",
            unsafe_allow_html=True,
        )
    else:
        st.markdown(
            '<div class="info-box">'
            f"🔌 <b>AI assist: OFF — fully offline.</b> {availability_reason()}"
            "</div>",
            unsafe_allow_html=True,
        )


def _render_authorities_reference() -> None:
    """Show the full corpus this tool reasons from, so it can be checked."""
    with st.expander("📚 Authorities relied on by this tool", expanded=False):
        st.caption(
            "This tool reasons from the static corpus below. Passages are "
            "paraphrases or statements of holding, not verbatim quotations — "
            "always check the primary source."
        )
        for authority in all_authorities():
            st.markdown(
                f"**{authority.short_cite}**  \n"
                f"<span style='font-size:0.8rem;color:var(--text-muted);'>"
                f"{authority.citation}</span>",
                unsafe_allow_html=True,
            )
            for passage in authority.passages:
                st.markdown(
                    f"<div style='font-size:0.85rem;color:var(--text-secondary);"
                    f"margin:0.2rem 0 0.2rem 1rem;'>• {passage}</div>",
                    unsafe_allow_html=True,
                )
            st.markdown("---")



def _render_cross_border_notice() -> None:
    """
    Say plainly whether data leaves India before the user acts.

    s. 16 DPDP Act permits transfer outside India, but a user who has
    set an API key without realising the assist calls a US service has
    not made an informed decision about their client's matter.
    """
    from config.settings import AI_TRANSFER_NOTICE
    from services.ai_assist import ai_available, transfer_summary

    if not ai_available():
        st.markdown(
            '<div class="info-box">🇮🇳 <b>Running fully offline.</b> '
            "The AI assist is not configured, so nothing leaves this "
            "machine. Drafts are compiled deterministically.</div>",
            unsafe_allow_html=True,
        )
        return

    summary = transfer_summary()
    st.markdown(
        f'<div class="warning-box">🌐 <b>Cross-border transfer active '
        f"(s. 16 DPDP Act 2023).</b><br/>{AI_TRANSFER_NOTICE}</div>",
        unsafe_allow_html=True,
    )
    if summary["total_attempts"]:
        st.caption(
            f"Register: {summary['transferred']} transfer(s), "
            f"{summary['blocked']} blocked at the boundary, "
            f"{summary['total_bytes']:,} bytes total. "
            f"Full register on the Data Protection page."
        )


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

    _render_cross_border_notice()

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
                Analyse the evidence metadata against the requirements of
                Section 63 of the Bharatiya Sakshya Adhiniyam 2023 and the
                Schedule. Every finding below cites the authority it rests on.
            </div>
            """,
            unsafe_allow_html=True,
        )

        # ── AI output labelling (never present findings as fact) ──
        _render_ai_label()

        if st.button("🔍  Run Compliance Check", type="primary", key="run_gap_check"):
            with st.spinner("Analysing compliance gaps..."):
                metadata = sanitize_evidence_metadata(evidence)
                # Pass the certificate, if one exists, so the Part B
                # dual-signature rule can run against it.
                certificate = (
                    session.query(CertificateRecord)
                    .filter_by(evidence_id=evidence.id)
                    .order_by(CertificateRecord.generated_at.desc())
                    .first()
                )
                report = check_compliance_gaps(metadata, certificate=certificate)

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
                f'<br/><span style="font-size:0.85rem;color:#A3AEBE;">'
                f'Critical: {report.critical_count} | '
                f'Warnings: {report.warning_count} | '
                f'Info: {report.info_count}</span>'
                f'</div>',
                unsafe_allow_html=True,
            )

            # ── Gap Items — each grounded in a cited authority ──
            if report.items:
                for idx, item in enumerate(report.items):
                    colour = _SEVERITY_COLOURS.get(item.severity, "#888")
                    st.markdown(
                        f'<div style="padding:0.75rem 1rem;margin:0.5rem 0 0 0;'
                        f'border-left:4px solid {colour};'
                        f'border-radius:0 8px 8px 0;'
                        f'background:rgba(255,255,255,0.03);">'
                        f'<span style="color:{colour};font-weight:700;'
                        f'text-transform:uppercase;font-size:0.75rem;">'
                        f'{item.severity}</span> '
                        f'<strong>{item.field}</strong><br/>'
                        f'<span style="color:var(--text-secondary);font-size:0.85rem;">'
                        f'{item.description}</span><br/>'
                        f'<span style="color:var(--text-muted);font-size:0.78rem;">'
                        f'📖 {item.authority_citation}</span>'
                        f'</div>',
                        unsafe_allow_html=True,
                    )

                    # Grounding passages — untruncated, from the corpus
                    with st.expander(
                        f"Why this matters — {item.statutory_ref}",
                        expanded=False,
                    ):
                        for passage in item.grounding_passages:
                            st.markdown(
                                f"<div style='font-size:0.87rem;"
                                f"color:var(--text-secondary);margin:0.3rem 0;'>"
                                f"• {passage}</div>",
                                unsafe_allow_html=True,
                            )
                        st.caption(f"Authority: {item.authority_citation}")

                # ── Distinct authorities behind this report ──
                st.markdown("#### Authorities relied on in this report")
                for i, citation in enumerate(report.authorities_relied_on, 1):
                    st.markdown(
                        f"<div style='font-size:0.82rem;color:var(--text-muted);'>"
                        f"{i}. {citation}</div>",
                        unsafe_allow_html=True,
                    )
            else:
                st.success("No compliance gaps found. All required fields are documented.")

            _render_authorities_reference()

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

        # Connectivity status is shown regardless of workflow state, so
        # it is always clear whether anything can leave the machine.
        _render_ai_status()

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
            _render_ai_label()

            generated_by = st.text_input(
                "Generated by (recorded in the chain of custody)",
                placeholder="e.g. Adv. Priya Mehta",
                key="copilot_generated_by",
            )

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

                    # Optional generative step. Falls back silently.
                    assist = enhance_part_b_draft(
                        metadata=metadata,
                        gap_report=gap_report,
                        deterministic_draft=draft_text,
                        evidence_id=evidence.id,
                        user_narrative=user_narrative,
                    )
                    draft_text = assist.narrative

                if assist.used_ai:
                    st.info(
                        "✨ Draft rewritten by the AI assist. "
                        f"{len(assist.additional_findings)} additional "
                        "concern(s) raised — all require expert verification."
                    )
                    if assist.transmission:
                        with st.expander(
                            "🔐 Exactly what was transmitted", expanded=False
                        ):
                            st.caption(assist.transmission.summary())
                            st.json(assist.transmission.payload)
                else:
                    st.caption(
                        f"Deterministic offline draft used "
                        f"({assist.failure_reason})."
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
                        generated_by=generated_by.strip() or None,
                    )
                    log_ai_assist_event(
                        session=session,
                        evidence_id=evidence.id,
                        result=assist,
                        person_handling=generated_by.strip() or None,
                    )
                    session.commit()
                    st.success(
                        f"Draft saved with ID: **{draft_record.id[:8]}...** "
                        f"(Status: DRAFT). Logged to the chain of custody. "
                        f"Go to the Draft Manager tab to review and approve."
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
                    f'<span style="float:right;color:#98A3B4;font-size:0.8rem;">'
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
                    if draft.approved_by or draft.approved_at:
                        when = (
                            draft.approved_at.strftime("%d %b %Y, %H:%M")
                            if draft.approved_at else "—"
                        )
                        st.caption(
                            f"Approved by: {draft.approved_by or 'unnamed'} "
                            f"({when})"
                        )
                    if draft.finalized_by or draft.finalized_at:
                        when = (
                            draft.finalized_at.strftime("%d %b %Y, %H:%M")
                            if draft.finalized_at else "—"
                        )
                        st.caption(
                            f"Finalized by: {draft.finalized_by or 'unnamed'} "
                            f"({when})"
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
                            st.caption(
                                "Rejecting records the decision, and who made "
                                "it, in the chain of custody."
                            )
                            if st.button(
                                "↩️ Reject / Send Back to Draft",
                                key=f"sendback_{draft.id}",
                            ):
                                try:
                                    transition_draft(
                                        draft.id,
                                        DRAFT_STATUS_DRAFT,
                                        session,
                                        reviewed_by=approver.strip() or None,
                                    )
                                    session.commit()
                                    st.info(
                                        "Suggestion rejected and sent back "
                                        "for editing. Logged to the chain "
                                        "of custody."
                                    )
                                    st.rerun()
                                except Exception as exc:
                                    session.rollback()
                                    st.error(f"Error: {exc}")

                    elif draft.status == DRAFT_STATUS_APPROVED:
                        st.caption(
                            "Finalizing locks the draft permanently. The "
                            "name entered here is recorded against that "
                            "decision in the chain of custody."
                        )
                        finalizer = st.text_input(
                            "Finalized by",
                            key=f"finalizer_{draft.id}",
                        )
                        if st.button(
                            "🔒 Finalize Draft",
                            key=f"finalize_{draft.id}",
                            type="primary",
                        ):
                            if not finalizer.strip():
                                st.error("Finalizer name is required.")
                            else:
                                try:
                                    transition_draft(
                                        draft.id,
                                        DRAFT_STATUS_FINALIZED,
                                        session,
                                        reviewed_by=finalizer.strip(),
                                    )
                                    session.commit()
                                    st.success(
                                        "Draft FINALIZED. It can now be "
                                        "attached to a Section 63 "
                                        "certificate."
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
