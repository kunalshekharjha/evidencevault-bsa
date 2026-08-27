"""
EvidenceVault BSA — Chain of Custody Page.

Manages custody records with timeline and table views,
custody event creation, and PDF report generation.
"""

from __future__ import annotations

from datetime import datetime, date, time

import streamlit as st
from sqlalchemy.orm import Session

from config.settings import COC_EVENT_TYPES
from database.models import EvidenceRecord
from services.coc_service import create_coc_event, get_coc_timeline, delete_coc_event
from services.pdf_service import generate_coc_report_pdf


def render_coc_page(session: Session) -> None:
    """Render the chain of custody page."""

    # ── Header ──
    st.markdown(
        """
        <div class="page-header fade-in-up">
            <div class="header-icon">🔗</div>
            <div class="header-text">
                <h1>Chain of Custody</h1>
                <p>Document every transfer and event in the lifecycle of electronic evidence</p>
            </div>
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

    options = {}
    for ev in evidence_list:
        case = ev.case
        case_info = f" | Case: {case.case_number}" if case else ""
        label = f"{ev.evidence_number or ev.id[:8]} — {ev.file_name}{case_info}"
        options[label] = ev

    selected_label = st.selectbox("Select Evidence Record", list(options.keys()))
    evidence = options[selected_label]

    # Evidence summary card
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
        </div>
        """,
        unsafe_allow_html=True,
    )

    st.markdown('<div class="section-divider"></div>', unsafe_allow_html=True)

    # ── Tabs: Timeline | Table | Add Event ──
    tab_timeline, tab_table, tab_add = st.tabs([
        "📅 Timeline View", "📊 Table View", "➕ Add Custody Event"
    ])

    # Fetch events
    events = get_coc_timeline(evidence.id, session)

    # ─────────────────────────────────────────
    # Timeline View
    # ─────────────────────────────────────────
    with tab_timeline:
        if not events:
            st.markdown(
                """
                <div class="info-box">
                    No custody events recorded yet. Add an event using the
                    <b>Add Custody Event</b> tab.
                </div>
                """,
                unsafe_allow_html=True,
            )
        else:
            st.markdown(f"**{len(events)}** custody event(s)")
            st.markdown("")

            for idx, event in enumerate(events):
                ts = event.timestamp.strftime("%d %b %Y, %H:%M") if event.timestamp else "—"
                is_last = idx == len(events) - 1

                # Event type icon mapping
                icon_map = {
                    "Intake / Received": "📥",
                    "Transfer": "🔄",
                    "Analysis / Examination": "🔬",
                    "Storage": "🗄️",
                    "Imaging / Cloning": "💾",
                    "Court Submission": "⚖️",
                    "Return to Owner": "↩️",
                    "Destruction": "🗑️",
                    "Other": "📋",
                }
                icon = icon_map.get(event.event_type, "📋")

                connector_class = "" if is_last else "coc-connector"

                # Build detail lines using spans (Streamlit strips <div> and <b> in nested contexts)
                detail_html = ""
                if event.person_handling:
                    detail_html += f'<span style="color:#A3AEBE;font-size:0.82rem;"><strong style="color:#E8ECF1;">Person Handling:</strong> {event.person_handling}</span><br>'
                if event.from_person:
                    detail_html += f'<span style="color:#A3AEBE;font-size:0.82rem;"><strong style="color:#E8ECF1;">From:</strong> {event.from_person}</span><br>'
                if event.to_person:
                    detail_html += f'<span style="color:#A3AEBE;font-size:0.82rem;"><strong style="color:#E8ECF1;">To:</strong> {event.to_person}</span><br>'
                if event.storage_location:
                    detail_html += f'<span style="color:#A3AEBE;font-size:0.82rem;"><strong style="color:#E8ECF1;">Storage:</strong> {event.storage_location}</span><br>'
                if event.remarks:
                    detail_html += f'<span style="color:#98A3B4;font-size:0.82rem;font-style:italic;">Remarks: {event.remarks}</span>'
                if not detail_html:
                    detail_html = '<span style="color:#98A3B4;font-size:0.8rem;font-style:italic;">No details recorded</span>'

                st.markdown(
                    f'<div class="coc-timeline-item fade-in-up {connector_class}">'
                    f'<div class="coc-dot"></div>'
                    f'<div class="coc-content">'
                    f'<div class="coc-header">'
                    f'<span class="coc-icon">{icon}</span>'
                    f'<span class="coc-event-type">{event.event_type}</span>'
                    f'<span class="coc-timestamp">{ts}</span>'
                    f'</div>'
                    f'<p style="margin-top:0.5rem;margin-bottom:0;line-height:1.7;">{detail_html}</p>'
                    f'</div>'
                    f'</div>',
                    unsafe_allow_html=True,
                )

            # Download PDF
            st.markdown('<div class="section-divider"></div>', unsafe_allow_html=True)
            case_number = case.case_number if case else None
            case_name = case.case_name if case else None
            coc_pdf = generate_coc_report_pdf(
                evidence_id=evidence.id,
                file_name=evidence.file_name,
                case_number=case_number,
                case_name=case_name,
                coc_events=events,
            )
            st.download_button(
                "📥  Download Custody Report PDF",
                data=coc_pdf,
                file_name=f"CoC_Report_{evidence.evidence_number or evidence.id[:8]}.pdf",
                mime="application/pdf",
                type="primary",
                key="coc_pdf_timeline",
            )

    # ─────────────────────────────────────────
    # Table View
    # ─────────────────────────────────────────
    with tab_table:
        if not events:
            st.markdown(
                """
                <div class="info-box">
                    No custody events to display.
                </div>
                """,
                unsafe_allow_html=True,
            )
        else:
            import pandas as pd

            table_data = []
            for event in events:
                ts = event.timestamp.strftime("%d %b %Y, %H:%M") if event.timestamp else "—"
                table_data.append({
                    "Date & Time": ts,
                    "Event Type": event.event_type,
                    "Person Handling": event.person_handling or "—",
                    "From": event.from_person or "—",
                    "To": event.to_person or "—",
                    "Storage Location": event.storage_location or "—",
                    "Remarks": event.remarks or "—",
                })

            df = pd.DataFrame(table_data)
            st.dataframe(df, width="stretch", hide_index=True)

            # Download PDF
            st.markdown('<div class="section-divider"></div>', unsafe_allow_html=True)
            case_number = case.case_number if case else None
            case_name = case.case_name if case else None
            coc_pdf = generate_coc_report_pdf(
                evidence_id=evidence.id,
                file_name=evidence.file_name,
                case_number=case_number,
                case_name=case_name,
                coc_events=events,
            )
            st.download_button(
                "📥  Download Custody Report PDF",
                data=coc_pdf,
                file_name=f"CoC_Report_{evidence.evidence_number or evidence.id[:8]}.pdf",
                mime="application/pdf",
                type="primary",
                key="coc_pdf_table",
            )

    # ─────────────────────────────────────────
    # Add Event
    # ─────────────────────────────────────────
    with tab_add:
        st.markdown(
            """
            <div class="info-box">
                Record a new custody event for this evidence item.
                Each event documents a transfer, analysis, storage change,
                or other significant action.
            </div>
            """,
            unsafe_allow_html=True,
        )

        with st.form(f"coc_form_{evidence.id}"):
            col1, col2 = st.columns(2)
            with col1:
                event_type = st.selectbox(
                    "Event Type *",
                    COC_EVENT_TYPES,
                    key=f"coc_type_{evidence.id}",
                )
                event_date = st.date_input(
                    "Date",
                    value=date.today(),
                    key=f"coc_date_{evidence.id}",
                )
                event_time = st.time_input(
                    "Time",
                    value=datetime.now().time(),
                    key=f"coc_time_{evidence.id}",
                )
                person_handling = st.text_input(
                    "Person Handling Evidence",
                    key=f"coc_person_{evidence.id}",
                )

            with col2:
                from_person = st.text_input(
                    "From (Handing Over)",
                    key=f"coc_from_{evidence.id}",
                )
                to_person = st.text_input(
                    "To (Receiving)",
                    key=f"coc_to_{evidence.id}",
                )
                storage_location = st.text_input(
                    "Storage Location",
                    key=f"coc_storage_{evidence.id}",
                )
                remarks = st.text_area(
                    "Remarks",
                    key=f"coc_remarks_{evidence.id}",
                    height=80,
                )

            submitted = st.form_submit_button(
                "📝  Record Custody Event", type="primary"
            )

        if submitted:
            try:
                event_timestamp = datetime.combine(event_date, event_time)
                create_coc_event(
                    evidence_id=evidence.id,
                    event_type=event_type,
                    session=session,
                    timestamp=event_timestamp,
                    person_handling=person_handling or None,
                    from_person=from_person or None,
                    to_person=to_person or None,
                    storage_location=storage_location or None,
                    remarks=remarks or None,
                )
                session.commit()
                st.success(
                    f"✅ Custody event recorded: **{event_type}**"
                )
                st.rerun()
            except Exception as exc:
                session.rollback()
                st.error(f"❌ Error recording event: {exc}")
