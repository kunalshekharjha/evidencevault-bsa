"""
EvidenceVault BSA — Regime determination panel (P0-1 UI).

Renders, for one matter:
  • the facts the determination rests on, and a form to capture them
  • the computed result and its reason
  • the grey-zone choice, shown as two options side by side
  • the override path, with a mandatory written reason
  • the append-only decision history

THE REASON STRING STAYS HERE
────────────────────────────
``RegimeResult.reason`` explains the tool's working. It is rendered on
this screen and nowhere else — never onto a certificate or a hash report,
because those are filed in court and this tool's reasoning is not
evidence. See checklist rule P0-1.10.
"""

from __future__ import annotations

from datetime import date, datetime

import streamlit as st
from sqlalchemy.orm import Session

from database.models import Case
from services.regime_matter_service import (
    ACTION_GENERATE_ANYWAY,
    ACTION_GREY_ZONE_CHOICE,
    ACTION_OVERRIDE,
    clear_override,
    computed_regime,
    effective_regime,
    get_decisions,
    override_regime,
    resolve_grey_zone,
)
from services.regime_service import (
    PROCEEDING_TYPE_LABELS,
    ProceedingType,
    Regime,
    RegimeStatus,
)

# ── Presentation ──
_REGIME_LABELS = {
    Regime.IEA_65B: "Evidence Act 1872, s. 65B",
    Regime.BSA_63: "BSA 2023, s. 63",
    None: "Not determined",
}

_STATUS_STYLE = {
    RegimeStatus.DECIDED: ("✅", "var(--success, #2C6248)"),
    RegimeStatus.FLAG_GREY_ZONE: ("⚖️", "var(--warning, #8A5A12)"),
    RegimeStatus.FLAG_ORIGINAL_DEVICE: ("📦", "var(--info, #2A5A86)"),
    RegimeStatus.FLAG_NEEDS_INPUT: ("❓", "var(--danger, #A32A2A)"),
}

_STATUS_WORDS = {
    RegimeStatus.DECIDED: "Determined",
    RegimeStatus.FLAG_GREY_ZONE: "Grey zone — advocate must decide",
    RegimeStatus.FLAG_ORIGINAL_DEVICE: "Original device produced",
    RegimeStatus.FLAG_NEEDS_INPUT: "More information needed",
}

# Which date fields each proceeding type actually needs.
_FIELDS_FOR = {
    ProceedingType.CIVIL_SUIT: ("institution_date",),
    ProceedingType.STANDALONE_PETITION: ("institution_date",),
    ProceedingType.CRIMINAL_CASE: ("fir_date", "cognizance_date"),
    ProceedingType.APPEAL: ("appeal_filing_date", "original_proceeding_date"),
    ProceedingType.APPLICATION: ("parent",),
    ProceedingType.ARBITRATION_TRIBUNAL: (),
    ProceedingType.OTHER: (),
}

_DATE_LABELS = {
    "institution_date": "Date the proceeding was instituted",
    "fir_date": "FIR / complaint date",
    "cognizance_date": "Date the court took cognizance",
    "appeal_filing_date": "Date the appeal was filed",
    "original_proceeding_date": "Institution date of the original proceeding",
    "application_filing_date": "Date the application was filed (recorded only)",
}

_MIN_DATE = date(1900, 1, 1)
_MAX_DATE = date(2100, 1, 1)


def _d(value):
    """DateTime column → date for a Streamlit date_input."""
    if isinstance(value, datetime):
        return value.date()
    return value


def _fmt(value) -> str:
    value = _d(value)
    return value.strftime("%d/%m/%Y") if value else "—"


# ══════════════════════════════════════════════════════════════
# Result banner
# ══════════════════════════════════════════════════════════════


def _render_result(case: Case) -> None:
    result = effective_regime(case)
    icon, colour = _STATUS_STYLE.get(result.status, ("•", "var(--text-muted)"))

    st.markdown(
        f'<div style="padding:1rem 1.15rem;margin:0.5rem 0;'
        f'border-left:4px solid {colour};border-radius:0 8px 8px 0;'
        f'background:rgba(255,255,255,0.03);">'
        f'<span style="font-size:1.25rem;">{icon}</span> '
        f'<strong style="font-size:1.05rem;">'
        f'{_REGIME_LABELS.get(result.regime, result.regime)}</strong>'
        f'<br/><span style="font-size:0.78rem;letter-spacing:0.08em;'
        f'text-transform:uppercase;color:{colour};">'
        f'{_STATUS_WORDS.get(result.status, result.status)}</span>'
        f'<br/><span style="font-size:0.9rem;color:var(--text-secondary);">'
        f'{result.reason}</span>'
        f'</div>',
        unsafe_allow_html=True,
    )
    st.caption(
        "This reasoning is shown here only. It is never printed on a "
        "certificate or a hash report — those are filed in court."
    )


# ══════════════════════════════════════════════════════════════
# Facts form
# ══════════════════════════════════════════════════════════════


def _render_facts_form(case: Case, session: Session) -> None:
    """Capture the facts the determination needs. Never defaults a date."""
    types = list(PROCEEDING_TYPE_LABELS.keys())
    current = case.proceeding_type if case.proceeding_type in types else None

    with st.form(f"regime_facts_{case.id}"):
        st.markdown("##### Proceeding")

        ptype = st.selectbox(
            "Type of proceeding",
            options=types,
            index=types.index(current) if current else None,
            format_func=lambda t: PROCEEDING_TYPE_LABELS[t],
            placeholder="Select the proceeding type…",
            key=f"ptype_{case.id}",
        )

        st.caption(
            "The regime turns on when the **proceeding** was pending — never "
            "on when the record was created or when it is filed."
        )

        col1, col2 = st.columns(2)

        with col1:
            institution = st.date_input(
                _DATE_LABELS["institution_date"],
                value=_d(case.institution_date),
                min_value=_MIN_DATE, max_value=_MAX_DATE,
                format="DD/MM/YYYY",
                key=f"inst_{case.id}",
            )
            fir = st.date_input(
                _DATE_LABELS["fir_date"],
                value=_d(case.fir_date),
                min_value=_MIN_DATE, max_value=_MAX_DATE,
                format="DD/MM/YYYY",
                key=f"fir_{case.id}",
            )
            cognizance = st.date_input(
                _DATE_LABELS["cognizance_date"],
                value=_d(case.cognizance_date),
                min_value=_MIN_DATE, max_value=_MAX_DATE,
                format="DD/MM/YYYY",
                key=f"cog_{case.id}",
            )

        with col2:
            appeal = st.date_input(
                _DATE_LABELS["appeal_filing_date"],
                value=_d(case.appeal_filing_date),
                min_value=_MIN_DATE, max_value=_MAX_DATE,
                format="DD/MM/YYYY",
                key=f"app_{case.id}",
            )
            original = st.date_input(
                _DATE_LABELS["original_proceeding_date"],
                value=_d(case.original_proceeding_date),
                min_value=_MIN_DATE, max_value=_MAX_DATE,
                format="DD/MM/YYYY",
                key=f"orig_{case.id}",
            )
            app_filed = st.date_input(
                _DATE_LABELS["application_filing_date"],
                value=_d(case.application_filing_date),
                min_value=_MIN_DATE, max_value=_MAX_DATE,
                format="DD/MM/YYYY",
                key=f"appfiled_{case.id}",
            )

        parent_types = [None] + [
            ProceedingType.CIVIL_SUIT,
            ProceedingType.STANDALONE_PETITION,
            ProceedingType.CRIMINAL_CASE,
            ProceedingType.APPEAL,
        ]
        parent = st.selectbox(
            "If this is an application: type of the parent proceeding",
            options=parent_types,
            index=(
                parent_types.index(case.parent_proceeding_type)
                if case.parent_proceeding_type in parent_types else 0
            ),
            format_func=lambda t: "—" if t is None else PROCEEDING_TYPE_LABELS[t],
            key=f"parent_{case.id}",
        )
        st.caption(
            "An application takes the regime of the proceeding it sits "
            "inside, so fill in the **parent's** dates above."
        )

        device = st.checkbox(
            "The original device itself is being produced",
            value=bool(case.original_device_produced),
            key=f"device_{case.id}",
        )

        if st.form_submit_button("💾  Save and determine regime", type="primary"):
            case.proceeding_type = ptype
            case.institution_date = (
                datetime.combine(institution, datetime.min.time())
                if institution else None
            )
            case.fir_date = (
                datetime.combine(fir, datetime.min.time()) if fir else None
            )
            case.cognizance_date = (
                datetime.combine(cognizance, datetime.min.time())
                if cognizance else None
            )
            case.appeal_filing_date = (
                datetime.combine(appeal, datetime.min.time()) if appeal else None
            )
            case.original_proceeding_date = (
                datetime.combine(original, datetime.min.time())
                if original else None
            )
            case.application_filing_date = (
                datetime.combine(app_filed, datetime.min.time())
                if app_filed else None
            )
            case.parent_proceeding_type = parent
            case.original_device_produced = bool(device)

            try:
                session.commit()
                st.success("Facts saved. Regime recomputed below.")
                st.rerun()
            except Exception as exc:
                session.rollback()
                st.error(f"Could not save: {exc}")


# ══════════════════════════════════════════════════════════════
# Grey zone: both options, side by side
# ══════════════════════════════════════════════════════════════


def _render_grey_zone(case: Case, session: Session) -> None:
    st.markdown("##### ⚖️ Both readings are arguable — you decide")
    st.caption(
        "The tool will not pick for you. Choose the regime you are "
        "prepared to argue, and record why. The choice and the reason "
        "are written to the matter's audit trail."
    )

    left, right = st.columns(2)
    for column, regime, blurb in (
        (left, Regime.IEA_65B,
         "Treats the proceeding as pending immediately before 1 Jul 2024, "
         "so s.170(2) BSA preserves the Evidence Act. One signatory, "
         "no prescribed form."),
        (right, Regime.BSA_63,
         "Treats the proceeding as governed by the new Act. Schedule "
         "format, Part A by the party and Part B by an expert — two "
         "signatories."),
    ):
        with column:
            st.markdown(
                f'<div style="border:1px solid var(--card-border,#333);'
                f'border-radius:8px;padding:0.85rem;min-height:8.5rem;">'
                f'<strong>{_REGIME_LABELS[regime]}</strong><br/>'
                f'<span style="font-size:0.85rem;'
                f'color:var(--text-secondary);">{blurb}</span></div>',
                unsafe_allow_html=True,
            )

    with st.form(f"grey_{case.id}"):
        choice = st.radio(
            "Regime to apply",
            options=[Regime.IEA_65B, Regime.BSA_63],
            format_func=lambda r: _REGIME_LABELS[r],
            horizontal=True,
            key=f"greychoice_{case.id}",
        )
        reason = st.text_area(
            "Reason for this choice (required)",
            placeholder="e.g. Cognizance followed the FIR within weeks; the "
                        "proceeding is treated as pending before 1 Jul 2024.",
            key=f"greyreason_{case.id}",
        )
        who = st.text_input("Recorded by (required)", key=f"greywho_{case.id}")

        if st.form_submit_button("⚖️  Record this choice", type="primary"):
            if not who.strip():
                st.error("A name is required — the choice is attributed.")
            else:
                try:
                    resolve_grey_zone(
                        case, choice, reason, who.strip(), session)
                    session.commit()
                    st.success("Choice recorded in the audit trail.")
                    st.rerun()
                except ValueError as exc:
                    session.rollback()
                    st.error(str(exc))


# ══════════════════════════════════════════════════════════════
# Override
# ══════════════════════════════════════════════════════════════


def _render_override(case: Case, session: Session) -> None:
    computed = computed_regime(case)

    with st.expander("Override the determination", expanded=False):
        st.caption(
            "An advocate may depart from the computed result. The computed "
            "result is kept alongside the override, so the record shows both."
        )

        if case.regime_override:
            st.info(
                f"Currently overridden to **{_REGIME_LABELS[case.regime_override]}** "
                f"by {case.regime_override_by or '—'}."
            )
            with st.form(f"clearov_{case.id}"):
                reason = st.text_area(
                    "Reason for withdrawing the override (required)",
                    key=f"clearreason_{case.id}")
                who = st.text_input("Recorded by (required)",
                                    key=f"clearwho_{case.id}")
                if st.form_submit_button("↩️  Withdraw override"):
                    if not who.strip():
                        st.error("A name is required.")
                    else:
                        try:
                            clear_override(case, reason, who.strip(), session)
                            session.commit()
                            st.success("Override withdrawn and logged.")
                            st.rerun()
                        except ValueError as exc:
                            session.rollback()
                            st.error(str(exc))
            return

        with st.form(f"override_{case.id}"):
            st.caption(
                f"Tool computed: **{_REGIME_LABELS.get(computed.regime, '—')}** "
                f"({_STATUS_WORDS.get(computed.status, computed.status)})"
            )
            choice = st.radio(
                "Apply instead",
                options=[Regime.IEA_65B, Regime.BSA_63],
                format_func=lambda r: _REGIME_LABELS[r],
                horizontal=True,
                key=f"ovchoice_{case.id}",
            )
            reason = st.text_area(
                "Reason for the override (required)",
                key=f"ovreason_{case.id}")
            who = st.text_input("Recorded by (required)", key=f"ovwho_{case.id}")

            if st.form_submit_button("⚠️  Override"):
                if not who.strip():
                    st.error("A name is required — the override is attributed.")
                else:
                    try:
                        override_regime(case, choice, reason, who.strip(), session)
                        session.commit()
                        st.success("Override recorded in the audit trail.")
                        st.rerun()
                    except ValueError as exc:
                        session.rollback()
                        st.error(str(exc))


# ══════════════════════════════════════════════════════════════
# History
# ══════════════════════════════════════════════════════════════

_ACTION_WORDS = {
    ACTION_GREY_ZONE_CHOICE: "Grey zone resolved",
    ACTION_OVERRIDE: "Override",
    ACTION_GENERATE_ANYWAY: "Certificate generated despite original device",
}


def _render_history(case: Case, session: Session) -> None:
    entries = get_decisions(case.id, session)
    if not entries:
        return

    with st.expander(f"Decision history ({len(entries)})", expanded=False):
        st.caption("Append-only. A correction is a new entry, never an edit.")
        for entry in entries:
            when = (
                entry.decided_at.strftime("%d/%m/%Y %H:%M")
                if entry.decided_at else "—"
            )
            st.markdown(
                f"**{_ACTION_WORDS.get(entry.action, entry.action)}** — "
                f"{entry.decided_by or '—'} · {when}  \n"
                f"<span style='font-size:0.85rem;color:var(--text-secondary);'>"
                f"Tool computed: {entry.computed_status}"
                + (f" / {entry.computed_regime}" if entry.computed_regime else "")
                + (f" · Chosen: {entry.chosen_regime}" if entry.chosen_regime else "")
                + f"<br/>Reason: {entry.reason or '—'}</span>",
                unsafe_allow_html=True,
            )
            st.markdown("---")


# ══════════════════════════════════════════════════════════════
# Entry point
# ══════════════════════════════════════════════════════════════


def render_regime_panel(case: Case, session: Session) -> None:
    """Render the full regime section for one matter."""
    st.markdown("#### ⚖️ Governing statute")

    result = effective_regime(case)
    _render_result(case)

    if result.status == RegimeStatus.FLAG_ORIGINAL_DEVICE:
        st.warning(
            "A certificate will not be generated automatically for this "
            "matter. If one is needed anyway, record the reason on the "
            "Certificates page."
        )

    # Facts, shown open while the determination is unresolved.
    unresolved = result.status == RegimeStatus.FLAG_NEEDS_INPUT
    with st.expander(
        "Proceeding details" + (" — incomplete" if unresolved else ""),
        expanded=unresolved,
    ):
        st.markdown(
            f"Type: **{PROCEEDING_TYPE_LABELS.get(case.proceeding_type, '—')}** · "
            f"Instituted: **{_fmt(case.institution_date)}** · "
            f"FIR: **{_fmt(case.fir_date)}** · "
            f"Cognizance: **{_fmt(case.cognizance_date)}** · "
            f"Appeal: **{_fmt(case.appeal_filing_date)}** · "
            f"Original: **{_fmt(case.original_proceeding_date)}**"
        )
        _render_facts_form(case, session)

    if computed_regime(case).status == RegimeStatus.FLAG_GREY_ZONE \
            and not case.regime_override:
        _render_grey_zone(case, session)

    if case.proceeding_type:
        _render_override(case, session)

    _render_history(case, session)
