"""
EvidenceVault BSA — Main Application Entry Point.

Electronic Evidence Management & Section 63 Compliance Assistant.

Launch with:
    streamlit run app.py
"""

from __future__ import annotations

import sys
from pathlib import Path

# Ensure the project root is on sys.path so that
# `config`, `database`, `services`, etc. are importable.
_PROJECT_ROOT = Path(__file__).resolve().parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

import streamlit as st

from config.settings import (
    APP_NAME,
    DPO_EMAIL,
    DPO_NAME,
    GRIEVANCE_CHANNEL,
    LEGAL_DISCLAIMER,
    PAGES,
    PAGE_CASES,
    PAGE_CERTIFICATE,
    PAGE_COC,
    PAGE_COPILOT,
    PAGE_DPDP,
    PAGE_EXPORT,
    PAGE_INTAKE,
    PAGE_REGISTER,
    dpo_is_configured,
)
from database.connection import get_session, init_db
from ui.styles import inject_custom_css
from ui.sidebar import render_sidebar
from ui.pages.cases import render_cases_page
from ui.pages.upload import render_intake_page
from ui.pages.evidence_register import render_evidence_register
from ui.pages.chain_of_custody import render_coc_page
from ui.pages.certificate import render_certificate_page
from ui.pages.copilot import render_copilot_page
from ui.pages.export import render_export_page
from ui.pages.data_protection import render_data_protection_page


def main() -> None:
    """Application entry point."""

    # ── Page Config ──
    st.set_page_config(
        page_title=APP_NAME,
        page_icon="🔒",
        layout="wide",
        initial_sidebar_state="expanded",
    )

    # ── Inject Custom CSS ──
    inject_custom_css()

    # ── Initialize Database ──
    init_db()

    # ── Render Sidebar & Get Selected Page ──
    with get_session() as session:
        selected_page = render_sidebar(session)

    # ── Route to Selected Page ──
    with get_session() as session:
        if selected_page == PAGE_CASES:
            render_cases_page(session)
        elif selected_page == PAGE_INTAKE:
            render_intake_page(session)
        elif selected_page == PAGE_REGISTER:
            render_evidence_register(session)
        elif selected_page == PAGE_COC:
            render_coc_page(session)
        elif selected_page == PAGE_CERTIFICATE:
            render_certificate_page(session)
        elif selected_page == PAGE_COPILOT:
            render_copilot_page(session)
        elif selected_page == PAGE_EXPORT:
            render_export_page(session)
        elif selected_page == PAGE_DPDP:
            render_data_protection_page(session)
        else:
            render_cases_page(session)

    # ── Footer: disclaimer + published DPO contact (s. 8(9) DPDP) ──
    st.markdown(
        f'<div class="disclaimer">⚖️ {LEGAL_DISCLAIMER}</div>',
        unsafe_allow_html=True,
    )
    if dpo_is_configured():
        st.markdown(
            f'<div class="disclaimer">🛡️ Data Protection Officer: '
            f"{DPO_NAME} — {DPO_EMAIL}"
            + (f" · Grievances: {GRIEVANCE_CHANNEL}" if GRIEVANCE_CHANNEL else "")
            + "</div>",
            unsafe_allow_html=True,
        )


if __name__ == "__main__":
    main()
