"""
EvidenceVault BSA — Custom CSS Styles.

Injects premium CSS into the Streamlit app for a professional
legal-tech appearance: dark navy palette, gold accents,
glassmorphism cards, micro-animations, and chain of custody timeline.
"""

import streamlit as st


def inject_custom_css() -> None:
    """Inject custom CSS into the Streamlit page."""
    st.markdown(_CSS, unsafe_allow_html=True)


_CSS = """
<style>
/* ── Import Google Font ── */
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600;700;800&display=swap');

/* ── Root Variables ── */
:root {
    --navy: #0A1628;
    --navy-light: #132240;
    --navy-mid: #1A2D50;
    --gold: #D4A843;
    --gold-dim: #B8912F;
    --gold-glow: rgba(212, 168, 67, 0.15);
    --text-primary: #E8ECF1;
    --text-secondary: #8B95A5;
    --text-muted: #5A6577;
    --success: #34D399;
    --danger: #F87171;
    --warning: #FBBF24;
    --info: #60A5FA;
    --card-bg: rgba(19, 34, 64, 0.7);
    --card-border: rgba(212, 168, 67, 0.2);
    --card-shadow: 0 4px 24px rgba(0, 0, 0, 0.3);
}

/* ── Global ── */
.stApp {
    font-family: 'Inter', -apple-system, BlinkMacSystemFont, sans-serif !important;
}

/* ── Metric Cards ── */
.metric-card {
    background: var(--card-bg);
    backdrop-filter: blur(12px);
    border: 1px solid var(--card-border);
    border-radius: 12px;
    padding: 1.25rem 1.5rem;
    box-shadow: var(--card-shadow);
    transition: transform 0.2s ease, box-shadow 0.2s ease;
}
.metric-card:hover {
    transform: translateY(-2px);
    box-shadow: 0 8px 32px rgba(0, 0, 0, 0.4);
}
.metric-card .metric-value {
    font-size: 2rem;
    font-weight: 700;
    color: var(--gold);
    line-height: 1.2;
}
.metric-card .metric-label {
    font-size: 0.85rem;
    color: var(--text-secondary);
    text-transform: uppercase;
    letter-spacing: 0.5px;
    margin-top: 0.25rem;
}

/* ── Evidence Card ── */
.evidence-card {
    background: var(--card-bg);
    backdrop-filter: blur(12px);
    border: 1px solid var(--card-border);
    border-radius: 12px;
    padding: 1.25rem 1.5rem;
    margin-bottom: 0.75rem;
    box-shadow: var(--card-shadow);
    transition: all 0.25s ease;
}
.evidence-card:hover {
    border-color: var(--gold);
    box-shadow: 0 0 20px var(--gold-glow);
}

/* ── Hash Display ── */
.hash-display {
    background: var(--navy);
    border: 1px solid var(--card-border);
    border-radius: 8px;
    padding: 0.75rem 1rem;
    font-family: 'Courier New', monospace;
    font-size: 0.78rem;
    color: var(--success);
    word-break: break-all;
    letter-spacing: 0.3px;
}
.hash-label {
    font-size: 0.7rem;
    color: var(--text-muted);
    text-transform: uppercase;
    letter-spacing: 1px;
    margin-bottom: 0.25rem;
    font-weight: 600;
}

/* ── Status Badges ── */
.badge {
    display: inline-block;
    padding: 0.2rem 0.7rem;
    border-radius: 20px;
    font-size: 0.72rem;
    font-weight: 600;
    letter-spacing: 0.5px;
    text-transform: uppercase;
}
.badge-active {
    background: rgba(52, 211, 153, 0.15);
    color: var(--success);
    border: 1px solid rgba(52, 211, 153, 0.3);
}
.badge-archived {
    background: rgba(139, 149, 165, 0.15);
    color: var(--text-secondary);
    border: 1px solid rgba(139, 149, 165, 0.3);
}

/* ── Section Divider ── */
.section-divider {
    height: 1px;
    background: linear-gradient(90deg, transparent, var(--gold), transparent);
    margin: 1.5rem 0;
    border: none;
}

/* ── Header with Icon ── */
.page-header {
    display: flex;
    align-items: center;
    gap: 0.75rem;
    margin-bottom: 1.5rem;
}
.page-header .header-icon {
    font-size: 2rem;
}
.page-header .header-text h1 {
    margin: 0;
    font-size: 1.75rem;
    font-weight: 700;
    color: var(--text-primary);
}
.page-header .header-text p {
    margin: 0;
    font-size: 0.9rem;
    color: var(--text-secondary);
}

/* ── Info Box ── */
.info-box {
    background: rgba(96, 165, 250, 0.08);
    border-left: 3px solid var(--info);
    border-radius: 0 8px 8px 0;
    padding: 0.75rem 1rem;
    font-size: 0.85rem;
    color: var(--text-secondary);
    margin: 0.75rem 0;
}

/* ── Warning Box ── */
.warning-box {
    background: rgba(251, 191, 36, 0.08);
    border-left: 3px solid var(--warning);
    border-radius: 0 8px 8px 0;
    padding: 0.75rem 1rem;
    font-size: 0.85rem;
    color: var(--text-secondary);
    margin: 0.75rem 0;
}

/* ── Success animation ── */
@keyframes fadeInUp {
    from {
        opacity: 0;
        transform: translateY(10px);
    }
    to {
        opacity: 1;
        transform: translateY(0);
    }
}
.fade-in-up {
    animation: fadeInUp 0.4s ease-out;
}

/* ── Pulse dot (live status) ── */
@keyframes pulse {
    0%, 100% { opacity: 1; }
    50% { opacity: 0.4; }
}
.pulse-dot {
    display: inline-block;
    width: 8px;
    height: 8px;
    border-radius: 50%;
    background: var(--success);
    animation: pulse 1.5s infinite;
    margin-right: 6px;
}

/* ── Sidebar branding ── */
.sidebar-brand {
    text-align: center;
    padding: 1rem 0 0.5rem;
}
.sidebar-brand .brand-icon {
    font-size: 2.5rem;
    margin-bottom: 0.25rem;
}
.sidebar-brand .brand-name {
    font-size: 1.3rem;
    font-weight: 700;
    color: var(--gold);
    letter-spacing: 0.5px;
}
.sidebar-brand .brand-tagline {
    font-size: 0.7rem;
    color: var(--text-muted);
    margin-top: 0.15rem;
}
.sidebar-version {
    font-size: 0.65rem;
    color: var(--text-muted);
    text-align: center;
    margin-top: 0.25rem;
}

/* ── Button overrides ── */
.stButton > button[kind="primary"] {
    background: linear-gradient(135deg, var(--gold), var(--gold-dim)) !important;
    color: var(--navy) !important;
    font-weight: 600 !important;
    border: none !important;
    border-radius: 8px !important;
    transition: all 0.2s ease !important;
}
.stButton > button[kind="primary"]:hover {
    box-shadow: 0 4px 16px var(--gold-glow) !important;
    transform: translateY(-1px) !important;
}

/* ── Disclaimer footer ── */
.disclaimer {
    font-size: 0.65rem;
    color: var(--text-muted);
    text-align: center;
    padding: 1rem 0;
    border-top: 1px solid rgba(255,255,255,0.05);
    margin-top: 2rem;
}

/* ══════════════════════════════════════════════
   CHAIN OF CUSTODY TIMELINE
   ══════════════════════════════════════════════ */

.coc-timeline-item {
    position: relative;
    padding-left: 2.5rem;
    padding-bottom: 1.5rem;
    margin-left: 0.75rem;
}

/* Vertical connector line */
.coc-connector::before {
    content: '';
    position: absolute;
    left: 0.55rem;
    top: 1.5rem;
    bottom: 0;
    width: 2px;
    background: linear-gradient(180deg, var(--gold), var(--card-border));
}

/* Timeline dot */
.coc-dot {
    position: absolute;
    left: 0;
    top: 0.35rem;
    width: 1.25rem;
    height: 1.25rem;
    border-radius: 50%;
    background: var(--navy);
    border: 2px solid var(--gold);
    box-shadow: 0 0 8px var(--gold-glow);
    z-index: 1;
}

.coc-content {
    background: var(--card-bg);
    border: 1px solid var(--card-border);
    border-radius: 10px;
    padding: 1rem 1.25rem;
    transition: all 0.25s ease;
}
.coc-content:hover {
    border-color: var(--gold);
    box-shadow: 0 0 16px var(--gold-glow);
}

.coc-header {
    display: flex;
    align-items: center;
    gap: 0.5rem;
    flex-wrap: wrap;
}
.coc-icon {
    font-size: 1.1rem;
}
.coc-event-type {
    font-weight: 600;
    font-size: 0.95rem;
    color: var(--text-primary);
}
.coc-timestamp {
    font-size: 0.75rem;
    color: var(--text-muted);
    margin-left: auto;
}

.coc-details {
    margin-top: 0.5rem;
    font-size: 0.82rem;
    color: var(--text-secondary);
    line-height: 1.6;
}
.coc-remarks {
    margin-top: 0.3rem;
    font-style: italic;
    color: var(--text-muted);
}

</style>
"""
