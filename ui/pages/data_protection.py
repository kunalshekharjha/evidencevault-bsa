"""
EvidenceVault BSA — Data Protection page (DPDP Act 2023).

Four things a Data Fiduciary has to be able to produce on demand:
what personal data is held and why (ROPA), how long it will be held
(retention), what left the country (transfer register), and what was
destroyed (tombstones).
"""

from __future__ import annotations

from datetime import datetime, timezone

import pandas as pd
import streamlit as st
from sqlalchemy.orm import Session

from config.settings import (
    AI_TRANSFER_NOTICE,
    DPDP_COMPLIANCE_DEADLINE,
    DPDP_LEGAL_BASIS,
    DPDP_RULES_NAME,
    DPDP_RULES_NOTIFIED,
    DPO_ADDRESS,
    DPO_EMAIL,
    DPO_NAME,
    DPO_NOT_CONFIGURED,
    GRIEVANCE_CHANNEL,
    MATTER_STATUS_DISPOSED,
    MATTER_STATUS_LABELS,
    MATTER_STATUSES,
    dpo_is_configured,
)
from database.models import Case
from services.ai_assist import transfer_register, transfer_summary
from services.retention_service import (
    PurgeBlockedError,
    assess_all,
    assess_case,
    get_tombstones,
    purge_case,
    set_legal_hold,
    set_matter_status,
)
from services.ropa_service import generate_ropa


def render_data_protection_page(session: Session) -> None:
    """Render the Data Protection page."""

    st.markdown(
        '<div class="page-header">'
        '<div class="page-icon">🛡️</div>'
        "<div><h2>Data Protection</h2>"
        "<p>Record of processing, retention, and cross-border transfer "
        "under the Digital Personal Data Protection Act, 2023</p></div>"
        "</div>",
        unsafe_allow_html=True,
    )

    st.markdown(
        f"""
        <div class="info-box">
            <b>Why most of the Act does not bite on the evidence itself.</b><br/>
            s. 17(1)(a)–(c) exempts processing necessary for enforcing a legal
            right or claim, for the functions of a court, and for the
            investigation or prosecution of an offence — which is what this
            application is for. The exemption is drafted as Chapter II
            <i>except</i> s. 8(1) and s. 8(5), so <b>accountability and security
            safeguards survive it</b>. Those are what this page evidences.<br/><br/>
            Erasure on request is deliberately <b>not</b> offered. Destroying
            material subject to proceedings is spoliation. Retention is handled
            by a clock that starts when the matter closes, gated behind a
            legal hold.<br/><br/>
            <i>{DPDP_RULES_NAME}, notified {DPDP_RULES_NOTIFIED}. Bulk of Data
            Fiduciary obligations commence {DPDP_COMPLIANCE_DEADLINE}.</i>
        </div>
        """,
        unsafe_allow_html=True,
    )

    _render_dpo_banner()

    tab_ropa, tab_retention, tab_transfer, tab_tombstones = st.tabs([
        "📋 ROPA",
        "⏳ Retention & Legal Hold",
        "🌐 Transfer Register",
        "🪦 Destruction Record",
    ])

    with tab_ropa:
        _render_ropa_tab(session)
    with tab_retention:
        _render_retention_tab(session)
    with tab_transfer:
        _render_transfer_tab()
    with tab_tombstones:
        _render_tombstone_tab(session)


# ══════════════════════════════════════════════
# DPO contact — s. 8(9)
# ══════════════════════════════════════════════


def _render_dpo_banner() -> None:
    if dpo_is_configured():
        st.markdown(
            f'<div class="info-box">'
            f"📇 <b>Data Protection Officer:</b> {DPO_NAME} — {DPO_EMAIL}"
            + (f"<br/>{DPO_ADDRESS}" if DPO_ADDRESS else "")
            + (
                f"<br/><b>Grievances:</b> {GRIEVANCE_CHANNEL}"
                if GRIEVANCE_CHANNEL else ""
            )
            + "</div>",
            unsafe_allow_html=True,
        )
    else:
        st.markdown(
            f'<div class="warning-box">📇 <b>DPO contact not published.</b> '
            f"{DPO_NOT_CONFIGURED}</div>",
            unsafe_allow_html=True,
        )


# ══════════════════════════════════════════════
# ROPA
# ══════════════════════════════════════════════


def _render_ropa_tab(session: Session) -> None:
    st.markdown("### Record of Processing Activities")
    st.caption(
        "Derived from the data actually held, not from a policy statement. "
        "A field shown as not held is genuinely absent from the database."
    )

    cases = session.query(Case).order_by(Case.created_at.desc()).all()
    if not cases:
        st.info("No cases yet. Create one to generate a ROPA.")
        return

    labels = {f"{c.case_number} — {c.case_name}": c for c in cases}
    chosen = st.selectbox("Matter", list(labels.keys()), key="ropa_case")
    case = labels[chosen]

    summary = transfer_summary()
    ropa = generate_ropa(case, session, ai_used=summary["any_transfer"])

    st.text(ropa)

    st.download_button(
        "📥  Download ROPA (TXT)",
        data=ropa.encode("utf-8"),
        file_name=f"ROPA_{case.case_number}.txt",
        mime="text/plain",
        key=f"ropa_dl_{case.id}",
    )


# ══════════════════════════════════════════════
# Retention & legal hold
# ══════════════════════════════════════════════


def _render_retention_tab(session: Session) -> None:
    st.markdown("### Retention & Legal Hold")
    st.caption(
        "The clock starts when the matter closes, never while it is live. "
        "A case can only be destroyed once it is disposed, the hold is "
        "lifted, and the period has run."
    )

    statuses = assess_all(session)
    if not statuses:
        st.info("No cases yet.")
        return

    rows = [
        {
            "Case": s.case_number,
            "Status": s.matter_status,
            "Hold": "🔒 ON" if s.legal_hold else "— lifted",
            "Closed": s.closed_at.strftime("%d %b %Y") if s.closed_at else "—",
            "Review due": s.due_at.strftime("%d %b %Y") if s.due_at else "—",
            "Purgeable": "✅" if s.is_purgeable else "no",
        }
        for s in statuses
    ]
    st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)

    st.markdown("---")
    st.markdown("#### Manage a matter")

    cases = {c.case_number: c for c in session.query(Case).all()}
    if not cases:
        return
    chosen = st.selectbox("Matter", list(cases.keys()), key="retention_case")
    case = cases[chosen]
    status = assess_case(case)

    st.markdown(f"**{status.summary}**")
    if status.blockers:
        st.markdown(
            '<div class="info-box">Outstanding before destruction:<ul>'
            + "".join(f"<li>{b}</li>" for b in status.blockers)
            + "</ul></div>",
            unsafe_allow_html=True,
        )

    col_a, col_b = st.columns(2)

    # ── Matter status ──
    with col_a:
        st.markdown("**Matter status**")
        new_status = st.selectbox(
            "Status",
            MATTER_STATUSES,
            index=MATTER_STATUSES.index(case.matter_status)
            if case.matter_status in MATTER_STATUSES else 0,
            format_func=lambda s: MATTER_STATUS_LABELS.get(s, s),
            key=f"status_{case.id}",
            label_visibility="collapsed",
        )
        if st.button("Update status", key=f"set_status_{case.id}"):
            try:
                set_matter_status(case, new_status, session)
                session.commit()
                st.success(f"Matter is now '{new_status}'.")
                st.rerun()
            except Exception as exc:
                session.rollback()
                st.error(f"Error: {exc}")

    # ── Legal hold ──
    with col_b:
        st.markdown("**Legal hold**")
        if case.legal_hold:
            st.caption(
                "Lifting the hold requires a named person and a reason. "
                "It is the step that makes destruction possible."
            )
            lifted_by = st.text_input("Lifted by", key=f"lift_by_{case.id}")
            lift_reason = st.text_input(
                "Reason", key=f"lift_reason_{case.id}",
                placeholder="e.g. Appeal period expired, no proceeding pending",
            )
            if st.button("🔓 Lift legal hold", key=f"lift_{case.id}"):
                try:
                    set_legal_hold(
                        case, False, session,
                        reason=lift_reason, lifted_by=lifted_by,
                    )
                    session.commit()
                    st.success("Legal hold lifted.")
                    st.rerun()
                except ValueError as exc:
                    session.rollback()
                    st.error(str(exc))
        else:
            st.caption(case.legal_hold_reason or "Hold is lifted.")
            if st.button("🔒 Re-apply legal hold", key=f"reapply_{case.id}"):
                set_legal_hold(case, True, session)
                session.commit()
                st.success("Legal hold re-applied.")
                st.rerun()

    # ── Purge ──
    st.markdown("---")
    st.markdown("#### Destroy the matter")

    if status.is_purgeable:
        st.markdown(
            '<div class="warning-box">⚠️ This matter is eligible for '
            "destruction. Every evidence file, certificate and custody "
            "record goes. A tombstone recording the case number, counts, "
            "SHA-256 digests and who authorised it survives.</div>",
            unsafe_allow_html=True,
        )
    else:
        st.caption(
            "Not eligible — see the outstanding items above. A court order "
            "to destroy earlier can be actioned by forcing the gate; the "
            "tombstone will record that it was forced."
        )

    purged_by = st.text_input("Authorised by", key=f"purge_by_{case.id}")
    purge_reason = st.text_area(
        "Reason for destruction", key=f"purge_reason_{case.id}", height=68
    )
    force = False
    if not status.is_purgeable:
        force = st.checkbox(
            "Force — I am acting under a court order or equivalent "
            "authority to destroy ahead of policy.",
            key=f"force_{case.id}",
        )
    confirm = st.checkbox(
        f"I confirm the permanent destruction of {case.case_number} "
        f"and everything attached to it.",
        key=f"confirm_purge_{case.id}",
    )

    if st.button(
        "🗑️  Destroy matter permanently",
        key=f"purge_{case.id}",
        disabled=not confirm or (not status.is_purgeable and not force),
    ):
        try:
            tombstone = purge_case(
                case.id, session,
                purged_by=purged_by, reason=purge_reason, force=force,
            )
            session.commit()
            st.success(
                f"{tombstone.case_number} destroyed. "
                f"{tombstone.evidence_count} evidence record(s) removed. "
                f"Tombstone {tombstone.id[:8]} written."
            )
            st.rerun()
        except PurgeBlockedError as exc:
            session.rollback()
            st.error(f"🔒 {exc}")
        except ValueError as exc:
            session.rollback()
            st.error(str(exc))
        except Exception as exc:
            session.rollback()
            st.error(f"Destruction failed: {exc}")


# ══════════════════════════════════════════════
# Transfer register — s. 16
# ══════════════════════════════════════════════


def _render_transfer_tab() -> None:
    st.markdown("### Cross-Border Transfer Register")
    st.caption(
        "s. 16 permits transfer outside India except to a country the "
        "Central Government restricts by notification. The obligation "
        "that follows is evidential — this is that evidence."
    )

    summary = transfer_summary()

    if not summary["total_attempts"]:
        st.markdown(
            '<div class="info-box">🇮🇳 <b>No data has left India through '
            "this application.</b> The AI assist has never been invoked. "
            "Everything else runs locally.</div>",
            unsafe_allow_html=True,
        )
        return

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Attempts", summary["total_attempts"])
    c2.metric("Transferred", summary["transferred"])
    c3.metric("Blocked", summary["blocked"])
    c4.metric("Total bytes", f"{summary['total_bytes']:,}")

    st.markdown(
        f'<div class="info-box">'
        f"<b>Recipient:</b> {summary['recipient']} "
        f"({summary['country']})<br/>"
        f"<b>Values ever transmitted:</b> "
        f"{', '.join(summary['value_fields_ever_sent']) or 'none'}<br/>"
        f"Every other field crossed as a present/absent boolean only. "
        f"No evidence file, party name, case number, hash or device "
        f"identifier has ever been transmitted."
        f"</div>",
        unsafe_allow_html=True,
    )

    st.caption(AI_TRANSFER_NOTICE)

    rows = transfer_register()
    st.dataframe(
        pd.DataFrame([
            {
                "When": r["timestamp"][:19].replace("T", " "),
                "Outcome": "sent" if r["transferred"] else r["outcome"][:40],
                "Bytes": r["bytes"],
                "Payload SHA-256": r["payload_sha256"][:16] + "…"
                if r["payload_sha256"] else "—",
                "Value fields": ", ".join(r["value_fields"]) or "none",
                "Presence-only": r["presence_only_count"],
            }
            for r in rows
        ]),
        use_container_width=True,
        hide_index=True,
    )

    export = "\n".join(
        f"{r['timestamp']}\t{r['recipient']} ({r['country']})\t"
        f"{r['outcome']}\t{r['bytes']} bytes\t{r['payload_sha256']}"
        for r in rows
    )
    st.download_button(
        "📥  Download transfer register (TSV)",
        data=(
            "timestamp\trecipient\toutcome\tbytes\tpayload_sha256\n" + export
        ).encode("utf-8"),
        file_name="cross_border_transfer_register.tsv",
        mime="text/tab-separated-values",
        key="transfer_dl",
    )


# ══════════════════════════════════════════════
# Tombstones
# ══════════════════════════════════════════════


def _render_tombstone_tab(session: Session) -> None:
    st.markdown("### Destruction Record")
    st.caption(
        "A purge with no record of it looks identical to data going "
        "missing. These tombstones are what remains — no personal data, "
        "just the fact that destruction was deliberate and by whom."
    )

    tombstones = get_tombstones(session)
    if not tombstones:
        st.info("Nothing has been destroyed.")
        return

    for tomb in tombstones:
        with st.expander(
            f"{tomb.case_number} — destroyed "
            f"{tomb.purged_at.strftime('%d %b %Y')}",
            expanded=False,
        ):
            st.markdown(f"**Authorised by:** {tomb.purged_by}")
            st.markdown(f"**Matter type:** {tomb.matter_type or '—'}")
            st.markdown(
                f"**Destroyed:** {tomb.evidence_count} evidence record(s), "
                f"{tomb.certificate_count} certificate(s), "
                f"{tomb.coc_event_count} custody event(s)"
            )
            if tomb.matter_closed_at:
                st.markdown(
                    f"**Matter closed:** "
                    f"{tomb.matter_closed_at.strftime('%d %b %Y')}"
                )
            if tomb.retention_due_at:
                st.markdown(
                    f"**Retention was due:** "
                    f"{tomb.retention_due_at.strftime('%d %b %Y')}"
                )
            if tomb.purge_reason:
                st.markdown(f"**Reason:** {tomb.purge_reason}")
            if tomb.evidence_hashes:
                st.markdown("**SHA-256 of destroyed files:**")
                st.code(tomb.evidence_hashes, language=None)
                st.caption(
                    "Retained so a later dispute can establish whether a "
                    "document produced by someone else is the same one "
                    "this office once held. A hash is not personal data."
                )
