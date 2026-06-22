"""
EvidenceVault BSA — Sidebar Navigation Component.

Renders the sidebar with branding, workflow-driven navigation,
and a legal disclaimer.
"""

from __future__ import annotations

import streamlit as st
from sqlalchemy.orm import Session

from config.settings import (
    APP_NAME,
    APP_TAGLINE,
    APP_VERSION,
    LEGAL_DISCLAIMER,
    PAGES,
)
from database.models import Case, CertificateRecord, EvidenceRecord


def render_sidebar(session: Session) -> str:
    """
    Render the sidebar and return the selected page name.
    """
    with st.sidebar:
        # ── Branding ──
        st.markdown(
            f"""
            <div class="sidebar-brand">
                <div class="brand-icon">🔒</div>
                <div class="brand-name">{APP_NAME}</div>
                <div class="brand-tagline">{APP_TAGLINE}</div>
            </div>
            <div class="sidebar-version">v{APP_VERSION}</div>
            """,
            unsafe_allow_html=True,
        )

        st.markdown('<div class="section-divider"></div>', unsafe_allow_html=True)

        # ── Navigation ──
        selected = st.radio(
            "Navigation",
            PAGES,
            label_visibility="collapsed",
        )

        st.markdown('<div class="section-divider"></div>', unsafe_allow_html=True)

        # ── Quick Stats ──
        try:
            total_cases = session.query(Case).count()
            total_evidence = session.query(EvidenceRecord).count()
            total_certs = session.query(CertificateRecord).count()
        except Exception:
            total_cases = 0
            total_evidence = 0
            total_certs = 0

        st.markdown("##### 📊 Quick Stats")
        c1, c2, c3 = st.columns(3)
        with c1:
            st.metric("Cases", total_cases)
        with c2:
            st.metric("Evidence", total_evidence)
        with c3:
            st.metric("Certs", total_certs)

        st.markdown('<div class="section-divider"></div>', unsafe_allow_html=True)

        # ── Disclaimer ──
        with st.expander("⚖️ Legal Disclaimer", expanded=False):
            st.caption(LEGAL_DISCLAIMER)

    return selected
