"""
EvidenceVault BSA — PDF Generation Service.

Produces three types of PDF documents using ReportLab:

1. **Section 63 Certificate PDF** — formal legal certificate per BSA Schedule.
2. **Hash Report PDF** — standalone integrity / hash verification report.
3. **Chain of Custody Report PDF** — evidence transfer timeline.
"""

from __future__ import annotations

import io
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from xml.sax.saxutils import escape as _xml_escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm, mm
from reportlab.platypus import (
    HRFlowable,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from config.settings import (
    APP_NAME,
    APP_VERSION,
    HASH_COMPUTED_NOTE,
    HASH_COMPUTED_WHERE,
    LEGAL_DISCLAIMER,
    WEAK_ALGORITHM_WARNING,
)
from services.timefmt import (
    fmt_datetime,
    fmt_datetime_seconds,
    fmt_iso,
)
from templates.certificate_template import (
    IEA_BEST_KNOWLEDGE,
    IEA_CONDITION_PLACEHOLDERS,
    IEA_CONDITIONS_HEADER,
    IEA_DEVICE_PARTICULARS_HEADER,
    IEA_HASH_NOTE,
    IEA_IDENTIFICATION_HEADER,
    IEA_MANNER_OF_PRODUCTION,
    IEA_PART_A_HEADER,
    IEA_PREAMBLE,
    IEA_RESPONSIBLE_POSITION,
    IEA_SECTION_65B_SUBTITLE,
    IEA_SECTION_65B_TITLE,
    IEA_SIGNATORY_NOTE,
    IEA_UNVERIFIED_BANNER,
    IEA_VERIFY_MARKERS,
    PART_B_INCOMPLETE_BANNER,
    PART_B_NOT_FILLED,
)

# ──────────────────────────────────────────────
# Colour palette
# ──────────────────────────────────────────────
_NAVY = colors.HexColor("#0A1628")
_DARK_BLUE = colors.HexColor("#132240")
_GOLD = colors.HexColor("#D4A843")
_LIGHT_GREY = colors.HexColor("#E8ECF1")
_WHITE = colors.white
_BLACK = colors.black
_GREY_TEXT = colors.HexColor("#555555")

# ──────────────────────────────────────────────
# Markup escaping
# ──────────────────────────────────────────────
# ReportLab's Paragraph parses a mini-HTML markup, so any user-supplied
# value containing '<', '>' or '&' is either swallowed silently or
# breaks the parse.  A certificate that quietly drops part of a file
# name misstates the identity of the electronic record, which is the
# one thing s. 63(4)(c) requires it to state.  Every interpolated value
# below therefore goes through _esc().
def _esc(value: Any) -> str:
    """Escape a user-supplied value for safe inclusion in a Paragraph."""
    if value is None:
        return ""
    return _xml_escape(str(value))


# ──────────────────────────────────────────────
# Shared styles
# ──────────────────────────────────────────────
def _make_styles() -> dict:
    ss = getSampleStyleSheet()

    title_style = ParagraphStyle(
        "CertTitle",
        parent=ss["Title"],
        fontSize=16,
        leading=20,
        textColor=_NAVY,
        alignment=TA_CENTER,
        spaceAfter=4 * mm,
        fontName="Helvetica-Bold",
    )
    subtitle_style = ParagraphStyle(
        "CertSubtitle",
        parent=ss["Normal"],
        fontSize=11,
        leading=14,
        textColor=_DARK_BLUE,
        alignment=TA_CENTER,
        spaceAfter=6 * mm,
    )
    heading_style = ParagraphStyle(
        "CertHeading",
        parent=ss["Heading2"],
        fontSize=12,
        leading=15,
        textColor=_NAVY,
        spaceBefore=5 * mm,
        spaceAfter=3 * mm,
        fontName="Helvetica-Bold",
    )
    body_style = ParagraphStyle(
        "CertBody",
        parent=ss["Normal"],
        fontSize=10,
        leading=13,
        textColor=_BLACK,
        alignment=TA_JUSTIFY,
        spaceAfter=2 * mm,
    )
    label_style = ParagraphStyle(
        "CertLabel",
        parent=ss["Normal"],
        fontSize=9,
        leading=12,
        textColor=_GREY_TEXT,
    )
    value_style = ParagraphStyle(
        "CertValue",
        parent=ss["Normal"],
        fontSize=10,
        leading=13,
        textColor=_BLACK,
        fontName="Helvetica-Bold",
    )
    footer_style = ParagraphStyle(
        "CertFooter",
        parent=ss["Normal"],
        fontSize=7,
        leading=9,
        textColor=_GREY_TEXT,
        alignment=TA_CENTER,
    )
    return {
        "title": title_style,
        "subtitle": subtitle_style,
        "heading": heading_style,
        "body": body_style,
        "label": label_style,
        "value": value_style,
        "footer": footer_style,
    }


def _add_page_border(canvas, doc) -> None:
    """Draw a navy border and gold rule on every page."""
    canvas.saveState()
    w, h = A4

    # Outer border
    canvas.setStrokeColor(_NAVY)
    canvas.setLineWidth(2)
    canvas.rect(12 * mm, 12 * mm, w - 24 * mm, h - 24 * mm)

    # Inner gold rule
    canvas.setStrokeColor(_GOLD)
    canvas.setLineWidth(0.5)
    canvas.rect(14 * mm, 14 * mm, w - 28 * mm, h - 28 * mm)

    # Footer line
    canvas.setStrokeColor(_GOLD)
    canvas.setLineWidth(0.5)
    canvas.line(20 * mm, 22 * mm, w - 20 * mm, 22 * mm)

    # Footer text
    canvas.setFont("Helvetica", 6)
    canvas.setFillColor(_GREY_TEXT)
    canvas.drawCentredString(
        w / 2,
        16 * mm,
        f"Generated by {APP_NAME} v{APP_VERSION} • "
        f"{fmt_datetime_seconds(datetime.now(timezone.utc))} • "
        f"Page {doc.page}",
    )
    canvas.restoreState()


def _kv_table(data: list, styles: dict) -> Table:
    """Create a two-column key-value table."""
    table_data = []
    for label, value in data:
        table_data.append([
            Paragraph(_esc(label), styles["label"]),
            Paragraph(_esc(value), styles["value"]),
        ])

    tbl = Table(table_data, colWidths=[5.5 * cm, 11 * cm])
    tbl.setStyle(
        TableStyle([
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("TOPPADDING", (0, 0), (-1, -1), 2),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
            ("LINEBELOW", (0, 0), (-1, -2), 0.25, _LIGHT_GREY),
        ])
    )
    return tbl


# ══════════════════════════════════════════════
# 1. SECTION 63 CERTIFICATE PDF
# ══════════════════════════════════════════════

def generate_certificate_pdf(cert_data) -> bytes:
    """
    Generate a Section 63 BSA certificate PDF.

    Parameters
    ----------
    cert_data : CertificateData
        Populated certificate data object.

    Returns
    -------
    bytes
        PDF file content.
    """
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=22 * mm,
        rightMargin=22 * mm,
        topMargin=22 * mm,
        bottomMargin=28 * mm,
    )
    styles = _make_styles()
    story: list = []

    # ── Header ──
    story.append(Paragraph("CERTIFICATE", styles["title"]))
    story.append(
        Paragraph(
            "Under Section 63 of the Bharatiya Sakshya Adhiniyam, 2023<br/>"
            "(For Admissibility of Electronic Records)",
            styles["subtitle"],
        )
    )
    story.append(
        Paragraph(
            f"Certificate No: <b>{cert_data.certificate_number}</b>",
            styles["body"],
        )
    )
    story.append(Spacer(1, 3 * mm))
    story.append(HRFlowable(width="100%", thickness=1, color=_GOLD))
    story.append(Spacer(1, 4 * mm))

    # ── PART A — TO BE FILLED BY THE PARTY ──
    story.append(Paragraph("PART A — Declaration by the Party", styles["heading"]))

    story.append(
        Paragraph(
            f"I, <b>{_esc(cert_data.certifier_name)}</b>, "
            f"S/o / D/o / W/o <b>{_esc(cert_data.certifier_parentage)}</b>"
            + (f", Designation: <b>{_esc(cert_data.certifier_designation)}</b>" if cert_data.certifier_designation else "")
            + f", residing at / employed at <b>{_esc(cert_data.certifier_address)}</b>, "
            "do hereby certify the following in respect of the electronic record "
            "produced herewith:",
            styles["body"],
        )
    )
    story.append(Spacer(1, 3 * mm))

    # Electronic record details
    story.append(Paragraph("<b>Details of Electronic Record:</b>", styles["body"]))
    record_info = [
        ("File Name:", cert_data.file_name),
        ("File Size:", f"{cert_data.file_size:,} bytes"),
        ("File Type:", cert_data.file_type),
    ]
    if cert_data.case_number:
        record_info.append(("Case Number:", cert_data.case_number))
    if cert_data.case_name:
        record_info.append(("Case Name:", cert_data.case_name))
    if cert_data.matter_type:
        record_info.append(("Matter Type:", cert_data.matter_type))
    story.append(_kv_table(record_info, styles))
    story.append(Spacer(1, 3 * mm))

    # Source device
    story.append(Paragraph("<b>Source Device Information:</b>", styles["body"]))
    device_info = [("Device Type:", cert_data.device_type)]
    if cert_data.device_make:
        device_info.append(("Make:", cert_data.device_make))
    if cert_data.device_model:
        device_info.append(("Model:", cert_data.device_model))
    if cert_data.device_colour:
        device_info.append(("Colour:", cert_data.device_colour))
    if cert_data.device_serial:
        device_info.append(("Serial Number:", cert_data.device_serial))
    if cert_data.device_imei:
        device_info.append(("IMEI:", cert_data.device_imei))
    if cert_data.device_uin:
        device_info.append(("UIN:", cert_data.device_uin))
    if cert_data.device_uid:
        device_info.append(("UID:", cert_data.device_uid))
    if cert_data.device_mac_address:
        device_info.append(("MAC Address:", cert_data.device_mac_address))
    if cert_data.device_cloud_identifier:
        device_info.append(("Cloud Identifier:", cert_data.device_cloud_identifier))
    # Control information
    if cert_data.device_owned_by:
        device_info.append(("Owned By:", cert_data.device_owned_by))
    if cert_data.device_maintained_by:
        device_info.append(("Maintained By:", cert_data.device_maintained_by))
    if cert_data.device_managed_by:
        device_info.append(("Managed By:", cert_data.device_managed_by))
    if cert_data.device_operated_by:
        device_info.append(("Operated By:", cert_data.device_operated_by))
    if cert_data.device_location:
        device_info.append(("Location:", cert_data.device_location))
    story.append(_kv_table(device_info, styles))
    story.append(Spacer(1, 3 * mm))

    # Declarations
    story.append(Paragraph("<b>Declarations:</b>", styles["body"]))
    declarations = [
        (
            "1.",
            "The aforesaid device was under my lawful control and/or the control of "
            "the organisation I represent at all material times. — <b>AFFIRMED</b>",
        ),
        (
            "2.",
            "The said device was operating properly and, if not, any defect or "
            "malfunction did not affect the electronic record or its accuracy. — <b>AFFIRMED</b>",
        ),
        (
            "3.",
            "The information contained in the electronic record was fed into the "
            "device in the ordinary course of the activities of the person / "
            "organisation having lawful control over it. — <b>AFFIRMED</b>",
        ),
    ]
    decl_data = [[Paragraph(n, styles["label"]), Paragraph(t, styles["body"])] for n, t in declarations]
    decl_tbl = Table(decl_data, colWidths=[1 * cm, 15.5 * cm])
    decl_tbl.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 2),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    story.append(decl_tbl)
    story.append(Spacer(1, 3 * mm))

    # Hash values
    story.append(Paragraph("<b>Hash Values of the Electronic Record:</b>", styles["body"]))
    story.append(
        Paragraph(
            "(A Hash Report is enclosed herewith for detailed verification.)",
            styles["label"],
        )
    )
    hash_info = [
        ("SHA-256:", cert_data.sha256_hash),
        ("SHA-1:", cert_data.sha1_hash),
        ("MD5:", cert_data.md5_hash),
    ]
    story.append(_kv_table(hash_info, styles))
    story.append(Spacer(1, 5 * mm))

    # Signature block
    gen_time = fmt_datetime(cert_data.generated_at)
    story.append(
        Paragraph(
            f"Date &amp; Time: <b>{gen_time}</b><br/>"
            f"Place: <b>{cert_data.place_of_signing}</b>",
            styles["body"],
        )
    )
    story.append(Spacer(1, 12 * mm))

    sig_data = [
        ["", ""],
        [
            Paragraph("____________________________", styles["body"]),
            Paragraph("____________________________", styles["body"]),
        ],
        [
            Paragraph("Signature of the Declarant", styles["label"]),
            Paragraph("Name: " + _esc(cert_data.certifier_name), styles["label"]),
        ],
    ]
    sig_tbl = Table(sig_data, colWidths=[8.5 * cm, 8.5 * cm])
    sig_tbl.setStyle(TableStyle([
        ("ALIGN", (0, 0), (0, -1), "LEFT"),
        ("ALIGN", (1, 0), (1, -1), "RIGHT"),
        ("VALIGN", (0, 0), (-1, -1), "BOTTOM"),
    ]))
    story.append(sig_tbl)

    # ── PART B — TO BE FILLED BY THE EXPERT ──
    story.append(Spacer(1, 6 * mm))
    story.append(HRFlowable(width="100%", thickness=1, color=_GOLD))
    story.append(Spacer(1, 4 * mm))
    story.append(Paragraph("PART B — Verification by Expert", styles["heading"]))

    if cert_data.expert_name:
        story.append(
            Paragraph(
                f"I, <b>{_esc(cert_data.expert_name)}</b>, "
                f"S/o / D/o <b>{_esc(cert_data.expert_parentage) or '____________'}</b>"
                + (f", Designation: <b>{_esc(cert_data.expert_designation)}</b>" if cert_data.expert_designation else "")
                + f", residing at / employed at <b>{_esc(cert_data.expert_address) or '____________'}</b>, "
                "having examined the electronic record described in Part A above, "
                "do hereby certify the following:",
                styles["body"],
            )
        )
        if cert_data.expert_remarks:
            story.append(Spacer(1, 2 * mm))
            story.append(
                Paragraph(
                    f"<b>Remarks:</b> {_esc(cert_data.expert_remarks)}",
                    styles["body"],
                )
            )
        story.append(Spacer(1, 12 * mm))
        sig2_data = [
            [
                Paragraph("____________________________", styles["body"]),
                Paragraph("____________________________", styles["body"]),
            ],
            [
                Paragraph("Signature of the Expert", styles["label"]),
                Paragraph("Name: " + _esc(cert_data.expert_name), styles["label"]),
            ],
        ]
        sig2_tbl = Table(sig2_data, colWidths=[8.5 * cm, 8.5 * cm])
        sig2_tbl.setStyle(TableStyle([
            ("ALIGN", (0, 0), (0, -1), "LEFT"),
            ("ALIGN", (1, 0), (1, -1), "RIGHT"),
            ("VALIGN", (0, 0), (-1, -1), "BOTTOM"),
        ]))
        story.append(sig2_tbl)
    else:
        # Part A-only certificate — mark it clearly rather than let it
        # pass as complete. This flags; it does not block generation.
        story.append(
            Paragraph(
                f'<b><font color="#B00020">{PART_B_INCOMPLETE_BANNER}</font></b>',
                styles["body"],
            )
        )
        story.append(Spacer(1, 2 * mm))
        story.append(
            Paragraph(f"<i>{PART_B_NOT_FILLED}</i>", styles["body"])
        )

    # Disclaimer
    story.append(Spacer(1, 8 * mm))
    story.append(HRFlowable(width="100%", thickness=0.5, color=_LIGHT_GREY))
    story.append(Spacer(1, 2 * mm))
    story.append(Paragraph(f"<i>Disclaimer: {LEGAL_DISCLAIMER}</i>", styles["footer"]))

    # Build
    doc.build(story, onFirstPage=_add_page_border, onLaterPages=_add_page_border)
    return buf.getvalue()


def generate_certificate_text(cert_data) -> str:
    """
    Generate a plain-text version of the Section 63 certificate
    for text export.
    """
    lines = []
    lines.append("=" * 70)
    lines.append("CERTIFICATE")
    lines.append("Under Section 63 of the Bharatiya Sakshya Adhiniyam, 2023")
    lines.append("(For Admissibility of Electronic Records)")
    lines.append(f"Certificate No: {cert_data.certificate_number}")
    lines.append("=" * 70)
    lines.append("")
    lines.append("PART A — Declaration by the Party")
    lines.append("-" * 40)
    lines.append("")
    lines.append(
        f"I, {cert_data.certifier_name}, "
        f"S/o / D/o / W/o {cert_data.certifier_parentage}"
        + (f", Designation: {cert_data.certifier_designation}" if cert_data.certifier_designation else "")
        + f", residing at / employed at {cert_data.certifier_address}, "
        "do hereby certify the following in respect of the electronic record "
        "produced herewith:"
    )
    lines.append("")
    lines.append("Details of Electronic Record:")
    lines.append(f"  File Name    : {cert_data.file_name}")
    lines.append(f"  File Size    : {cert_data.file_size:,} bytes")
    lines.append(f"  File Type    : {cert_data.file_type}")
    if cert_data.case_number:
        lines.append(f"  Case Number  : {cert_data.case_number}")
    if cert_data.case_name:
        lines.append(f"  Case Name    : {cert_data.case_name}")
    lines.append("")
    lines.append("Source Device Information:")
    lines.append(f"  Device Type  : {cert_data.device_type}")
    if cert_data.device_make:
        lines.append(f"  Make         : {cert_data.device_make}")
    if cert_data.device_model:
        lines.append(f"  Model        : {cert_data.device_model}")
    if cert_data.device_serial:
        lines.append(f"  Serial No.   : {cert_data.device_serial}")
    if cert_data.device_imei:
        lines.append(f"  IMEI         : {cert_data.device_imei}")
    if cert_data.device_mac_address:
        lines.append(f"  MAC Address  : {cert_data.device_mac_address}")
    lines.append("")
    lines.append("Declarations:")
    lines.append("  1. The aforesaid device was under my lawful control — AFFIRMED")
    lines.append("  2. The device was operating properly — AFFIRMED")
    lines.append("  3. Information was fed in the ordinary course — AFFIRMED")
    lines.append("")
    lines.append("Hash Values:")
    lines.append(f"  SHA-256 : {cert_data.sha256_hash}")
    lines.append(f"  SHA-1   : {cert_data.sha1_hash}")
    lines.append(f"  MD5     : {cert_data.md5_hash}")
    lines.append("")
    gen_time = fmt_datetime(cert_data.generated_at)
    lines.append(f"Date & Time: {gen_time}")
    lines.append(f"Place: {cert_data.place_of_signing}")
    lines.append("")
    lines.append("")
    lines.append("____________________________          ____________________________")
    lines.append("Signature of the Declarant            Name: " + cert_data.certifier_name)
    lines.append("")
    lines.append("=" * 70)
    lines.append("PART B — Verification by Expert")
    lines.append("-" * 40)
    if cert_data.expert_name:
        lines.append(f"Expert: {cert_data.expert_name}")
        if cert_data.expert_remarks:
            lines.append(f"Remarks: {cert_data.expert_remarks}")
    else:
        lines.append(f"** {PART_B_INCOMPLETE_BANNER} **")
        lines.append(PART_B_NOT_FILLED)
    lines.append("")
    lines.append("=" * 70)
    lines.append(f"Disclaimer: {LEGAL_DISCLAIMER}")
    lines.append("=" * 70)
    return "\n".join(lines)


# ══════════════════════════════════════════════
# 1b. SECTION 65B(4) CERTIFICATE PDF (Evidence Act 1872)
# ══════════════════════════════════════════════
#
# UNCONFIRMED WORDING IS SHOWN ON THE DOCUMENT
# ────────────────────────────────────────────
# s.65B(4) prescribes no form, and the statutory text of the s.65B(2)
# conditions has not been supplied to this project. Every place needing
# that language renders a [[VERIFY]] marker in the body of the PDF, in
# red, under a banner at the top of page one.
#
# The alternative — collecting placeholders in a developer report and
# shipping a clean-looking PDF — produces a document an advocate can file
# without ever learning it contains unconfirmed wording. The marker has to
# be on the face of the thing that gets filed.


def iea_markers_present(cert_data) -> list:
    """Which [[VERIFY]] markers this certificate will carry."""
    return list(IEA_VERIFY_MARKERS)


def generate_iea_certificate_pdf(cert_data) -> bytes:
    """
    Generate a s.65B(4) Indian Evidence Act 1872 certificate PDF.

    One signatory, per s.65B(4) — there is no Part B. The two-signature
    requirement is a BSA innovation (s.63(4)(c)) and does not apply here.
    """
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf, pagesize=A4,
        leftMargin=22 * mm, rightMargin=22 * mm,
        topMargin=22 * mm, bottomMargin=28 * mm,
    )
    styles = _make_styles()
    story: list = []
    markers = iea_markers_present(cert_data)
    red = colors.HexColor("#B00020")

    # ── Unconfirmed-wording banner, first thing on the page ──
    if markers:
        story.append(Paragraph(
            '<b><font color="#B00020">' + _esc(IEA_UNVERIFIED_BANNER) + "</font></b>",
            styles["body"],
        ))
        story.append(Spacer(1, 4 * mm))
        story.append(HRFlowable(width="100%", thickness=1, color=red))
        story.append(Spacer(1, 4 * mm))

    # ── Header ──
    story.append(Paragraph("CERTIFICATE", styles["title"]))
    story.append(Paragraph(_esc(IEA_SECTION_65B_TITLE), styles["subtitle"]))
    story.append(Paragraph(_esc(IEA_SECTION_65B_SUBTITLE), styles["body"]))
    story.append(Spacer(1, 3 * mm))
    story.append(Paragraph(
        "Certificate No.: <b>" + _esc(cert_data.certificate_number) + "</b>",
        styles["body"],
    ))
    story.append(Spacer(1, 5 * mm))
    story.append(HRFlowable(width="100%", thickness=1, color=_GOLD))
    story.append(Spacer(1, 4 * mm))

    # ── Declarant ──
    story.append(Paragraph(_esc(IEA_PART_A_HEADER), styles["heading"]))
    story.append(Paragraph(_esc(IEA_PREAMBLE.format(
        certifier_name=cert_data.certifier_name,
        certifier_parentage=cert_data.certifier_parentage,
        certifier_address=cert_data.certifier_address,
    )), styles["body"]))
    if cert_data.certifier_designation:
        story.append(Paragraph(
            "Designation: <b>" + _esc(cert_data.certifier_designation) + "</b>",
            styles["body"],
        ))
    story.append(Spacer(1, 2 * mm))
    story.append(Paragraph(_esc(IEA_RESPONSIBLE_POSITION), styles["body"]))
    story.append(Spacer(1, 4 * mm))

    # ── Identification of the record ──
    story.append(Paragraph(_esc(IEA_IDENTIFICATION_HEADER), styles["heading"]))
    record_info = [
        ("File Name:", cert_data.file_name),
        ("File Size:", "{:,} bytes".format(cert_data.file_size)),
        ("File Type:", cert_data.file_type),
    ]
    if cert_data.case_number:
        record_info.append(("Case Number:", cert_data.case_number))
    if cert_data.case_name:
        record_info.append(("Case Name:", cert_data.case_name))
    story.append(_kv_table(record_info, styles))
    story.append(Spacer(1, 2 * mm))
    story.append(Paragraph(
        '<font color="#B00020">' + _esc(IEA_MANNER_OF_PRODUCTION) + "</font>",
        styles["body"],
    ))
    story.append(Spacer(1, 4 * mm))

    # ── Device particulars ──
    story.append(Paragraph(_esc(IEA_DEVICE_PARTICULARS_HEADER), styles["heading"]))
    device_info = [("Device Type:", cert_data.device_type)]
    for label, value in (
        ("Make:", cert_data.device_make),
        ("Model:", cert_data.device_model),
        ("Colour:", cert_data.device_colour),
        ("Serial Number:", cert_data.device_serial),
        ("IMEI:", cert_data.device_imei),
        ("UIN:", cert_data.device_uin),
        ("UID:", cert_data.device_uid),
        ("MAC Address:", cert_data.device_mac_address),
        ("Cloud Identifier:", cert_data.device_cloud_identifier),
        ("Owned by:", cert_data.device_owned_by),
        ("Maintained by:", cert_data.device_maintained_by),
        ("Managed by:", cert_data.device_managed_by),
        ("Operated by:", cert_data.device_operated_by),
        ("Location:", cert_data.device_location),
    ):
        if value:
            device_info.append((label, value))
    story.append(_kv_table(device_info, styles))
    story.append(Spacer(1, 4 * mm))

    # ── s.65B(2) conditions ──
    story.append(Paragraph(_esc(IEA_CONDITIONS_HEADER), styles["heading"]))
    for index, placeholder in enumerate(IEA_CONDITION_PLACEHOLDERS, 1):
        story.append(Paragraph(
            str(index) + '. <font color="#B00020">' + _esc(placeholder) + "</font>",
            styles["body"],
        ))
        story.append(Spacer(1, 1.5 * mm))
    story.append(Spacer(1, 2 * mm))
    story.append(Paragraph(
        '<font color="#B00020">' + _esc(IEA_BEST_KNOWLEDGE) + "</font>",
        styles["body"],
    ))
    story.append(Spacer(1, 4 * mm))

    # ── Hash values (optional under the Evidence Act) ──
    story.append(Paragraph("Integrity", styles["heading"]))
    story.append(Paragraph(_esc(IEA_HASH_NOTE), styles["body"]))
    story.append(Spacer(1, 2 * mm))
    story.append(_kv_table([
        ("SHA-256:", cert_data.sha256_hash),
        ("SHA-1:", cert_data.sha1_hash),
        ("MD5:", cert_data.md5_hash),
    ], styles))
    story.append(Spacer(1, 5 * mm))

    # ── Single signature ──
    story.append(HRFlowable(width="100%", thickness=1, color=_GOLD))
    story.append(Spacer(1, 3 * mm))
    story.append(Paragraph(_esc(IEA_SIGNATORY_NOTE), styles["body"]))
    story.append(Spacer(1, 5 * mm))

    gen_time = fmt_datetime(cert_data.generated_at)
    sig_tbl = Table([
        [
            Paragraph("Place: <b>" + _esc(cert_data.place_of_signing) + "</b>", styles["body"]),
            Paragraph("_____________________________", styles["body"]),
        ],
        [
            Paragraph("Date: <b>" + _esc(gen_time) + "</b>", styles["body"]),
            Paragraph("Signature of the Declarant", styles["label"]),
        ],
        [
            Paragraph("", styles["body"]),
            Paragraph("Name: " + _esc(cert_data.certifier_name), styles["label"]),
        ],
    ], colWidths=[8.5 * cm, 8.5 * cm])
    sig_tbl.setStyle(TableStyle([
        ("ALIGN", (0, 0), (0, -1), "LEFT"),
        ("ALIGN", (1, 0), (1, -1), "RIGHT"),
        ("VALIGN", (0, 0), (-1, -1), "BOTTOM"),
    ]))
    story.append(sig_tbl)

    # ── Marker index, repeated at the foot ──
    if markers:
        story.append(Spacer(1, 6 * mm))
        story.append(HRFlowable(width="100%", thickness=1, color=red))
        story.append(Spacer(1, 2 * mm))
        story.append(Paragraph(
            '<b><font color="#B00020">UNCONFIRMED WORDING IN THIS DOCUMENT ('
            + str(len(markers)) + ")</font></b>",
            styles["body"],
        ))
        for index, marker in enumerate(markers, 1):
            story.append(Paragraph(
                '<font size=8 color="#B00020">' + str(index) + ". "
                + _esc(marker) + "</font>",
                styles["body"],
            ))

    story.append(Spacer(1, 6 * mm))
    story.append(HRFlowable(width="100%", thickness=0.5, color=_LIGHT_GREY))
    story.append(Spacer(1, 2 * mm))
    story.append(Paragraph("<i>Disclaimer: " + LEGAL_DISCLAIMER + "</i>", styles["footer"]))

    doc.build(story, onFirstPage=_add_page_border, onLaterPages=_add_page_border)
    return buf.getvalue()


def generate_iea_certificate_text(cert_data) -> str:
    """Plain-text s.65B(4) certificate. Markers are kept verbatim."""
    lines = []
    markers = iea_markers_present(cert_data)

    if markers:
        lines.append("!" * 70)
        lines.append(IEA_UNVERIFIED_BANNER)
        lines.append("!" * 70)
        lines.append("")

    lines.append("=" * 70)
    lines.append(IEA_SECTION_65B_TITLE)
    lines.append(IEA_SECTION_65B_SUBTITLE)
    lines.append("=" * 70)
    lines.append("Certificate No.: " + cert_data.certificate_number)
    lines.append("")
    lines.append(IEA_PART_A_HEADER)
    lines.append("-" * 40)
    lines.append(IEA_PREAMBLE.format(
        certifier_name=cert_data.certifier_name,
        certifier_parentage=cert_data.certifier_parentage,
        certifier_address=cert_data.certifier_address,
    ))
    if cert_data.certifier_designation:
        lines.append("Designation: " + cert_data.certifier_designation)
    lines.append("")
    lines.append(IEA_RESPONSIBLE_POSITION)
    lines.append("")
    lines.append(IEA_IDENTIFICATION_HEADER)
    lines.append("-" * 40)
    lines.append("File Name : " + cert_data.file_name)
    lines.append("File Size : {:,} bytes".format(cert_data.file_size))
    lines.append("File Type : " + cert_data.file_type)
    if cert_data.case_number:
        lines.append("Case No.  : " + cert_data.case_number)
    lines.append("")
    lines.append(IEA_MANNER_OF_PRODUCTION)
    lines.append("")
    lines.append(IEA_CONDITIONS_HEADER)
    lines.append("-" * 40)
    for index, placeholder in enumerate(IEA_CONDITION_PLACEHOLDERS, 1):
        lines.append(str(index) + ". " + placeholder)
    lines.append("")
    lines.append(IEA_BEST_KNOWLEDGE)
    lines.append("")
    lines.append("Integrity")
    lines.append("-" * 40)
    lines.append(IEA_HASH_NOTE)
    lines.append("SHA-256 : " + cert_data.sha256_hash)
    lines.append("SHA-1   : " + cert_data.sha1_hash)
    lines.append("MD5     : " + cert_data.md5_hash)
    lines.append("")
    lines.append("=" * 70)
    lines.append(IEA_SIGNATORY_NOTE)
    lines.append("")
    lines.append("Place: " + cert_data.place_of_signing)
    lines.append("Date : " + cert_data.generated_at.strftime("%d/%m/%Y at %H:%M hrs"))
    lines.append("")
    lines.append("Signature of the Declarant            Name: " + cert_data.certifier_name)

    if markers:
        lines.append("")
        lines.append("!" * 70)
        lines.append("UNCONFIRMED WORDING IN THIS DOCUMENT (" + str(len(markers)) + ")")
        for index, marker in enumerate(markers, 1):
            lines.append("  " + str(index) + ". " + marker)
        lines.append("!" * 70)

    lines.append("")
    lines.append("Disclaimer: " + LEGAL_DISCLAIMER)
    lines.append("=" * 70)
    return chr(10).join(lines)


# ══════════════════════════════════════════════
# 1c. REGIME-DRIVEN DISPATCH
# ══════════════════════════════════════════════


def generate_certificate_pdf_for_regime(cert_data) -> bytes:
    """
    Render the certificate the matter's governing statute calls for.

    The two documents are genuinely different — one signatory under
    s.65B(4), two under s.63(4)(c) — so this dispatches rather than
    parameterising a single template.
    """
    if getattr(cert_data, "regime", "BSA_63") == "IEA_65B":
        return generate_iea_certificate_pdf(cert_data)
    return generate_certificate_pdf(cert_data)


def generate_certificate_text_for_regime(cert_data) -> str:
    """Plain-text counterpart of generate_certificate_pdf_for_regime."""
    if getattr(cert_data, "regime", "BSA_63") == "IEA_65B":
        return generate_iea_certificate_text(cert_data)
    return generate_certificate_text(cert_data)


# ══════════════════════════════════════════════
# 2. HASH REPORT PDF
# ══════════════════════════════════════════════

def generate_hash_report_pdf(
    evidence_id: str,
    file_name: str,
    file_size: int,
    file_type: str,
    sha256_hash: str,
    sha1_hash: str,
    md5_hash: str,
    metadata: Optional[Dict[str, Any]] = None,
    case_number: Optional[str] = None,
    case_name: Optional[str] = None,
) -> bytes:
    """
    Generate a standalone Hash Integrity Report PDF.

    Returns
    -------
    bytes
        PDF file content.
    """
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=22 * mm,
        rightMargin=22 * mm,
        topMargin=22 * mm,
        bottomMargin=28 * mm,
    )
    styles = _make_styles()
    story: list = []

    # Header
    story.append(Paragraph("HASH INTEGRITY REPORT", styles["title"]))
    story.append(
        Paragraph(
            "Electronic Evidence Hash Verification Report<br/>"
            f"Generated by {APP_NAME}",
            styles["subtitle"],
        )
    )
    story.append(HRFlowable(width="100%", thickness=1, color=_GOLD))
    story.append(Spacer(1, 4 * mm))

    # Evidence identification
    story.append(Paragraph("Evidence Identification", styles["heading"]))
    ev_info = [
        ("Evidence ID:", evidence_id),
        ("File Name:", file_name),
        ("File Size:", f"{file_size:,} bytes"),
        ("File Type:", file_type),
    ]
    if case_number:
        ev_info.append(("Case Number:", case_number))
    if case_name:
        ev_info.append(("Case Name:", case_name))
    story.append(_kv_table(ev_info, styles))
    story.append(Spacer(1, 5 * mm))

    # Hash values — prominent display
    story.append(Paragraph("Cryptographic Hash Values", styles["heading"]))
    story.append(
        Paragraph(
            "The following hash values were computed at the time of evidence ingestion "
            "and can be used to verify the integrity of the electronic record.",
            styles["body"],
        )
    )
    story.append(Spacer(1, 3 * mm))

    hash_table_data = [
        [
            Paragraph("<b>Algorithm</b>", styles["body"]),
            Paragraph("<b>Hash Value (Hex Digest)</b>", styles["body"]),
        ],
        [Paragraph("SHA-256", styles["body"]), Paragraph(f"<font size=8>{_esc(sha256_hash)}</font>", styles["value"])],
        [Paragraph("SHA-1", styles["body"]), Paragraph(f"<font size=9>{_esc(sha1_hash)}</font>", styles["value"])],
        [Paragraph("MD5", styles["body"]), Paragraph(f"<font size=9>{_esc(md5_hash)}</font>", styles["value"])],
    ]

    hash_tbl = Table(hash_table_data, colWidths=[3.5 * cm, 13 * cm])
    hash_tbl.setStyle(
        TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), _NAVY),
            ("TEXTCOLOR", (0, 0), (-1, 0), _WHITE),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("ALIGN", (0, 0), (-1, -1), "LEFT"),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("GRID", (0, 0), (-1, -1), 0.5, _LIGHT_GREY),
            ("TOPPADDING", (0, 0), (-1, -1), 4),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ("LEFTPADDING", (0, 0), (-1, -1), 6),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [_WHITE, colors.HexColor("#F5F5F5")]),
        ])
    )
    story.append(hash_tbl)
    story.append(Spacer(1, 5 * mm))

    # Metadata summary
    if metadata:
        story.append(Paragraph("File Metadata Summary", styles["heading"]))
        meta_rows = []
        skip_keys = {"file_name", "file_size_bytes", "file_size_human", "mime_type", "extraction_timestamp"}
        for k, v in metadata.items():
            if k in skip_keys:
                continue
            if isinstance(v, dict):
                v = str(v)[:200]
            meta_rows.append((k.replace("_", " ").title() + ":", str(v)[:120]))

        if meta_rows:
            story.append(_kv_table(meta_rows[:20], styles))
        story.append(Spacer(1, 5 * mm))

    # Verification note
    story.append(Paragraph("Verification Instructions", styles["heading"]))
    story.append(
        Paragraph(
            "To verify the integrity of the electronic record, compute the SHA-256 "
            "hash of the original file and compare it with the value listed above. "
            "On most operating systems:<br/><br/>"
            "<b>Windows (PowerShell):</b><br/>"
            f"<font face='Courier' size=8>Get-FileHash -Algorithm SHA256 \"{file_name}\"</font><br/><br/>"
            "<b>Linux / macOS:</b><br/>"
            f"<font face='Courier' size=8>sha256sum \"{file_name}\"</font>",
            styles["body"],
        )
    )
    story.append(Spacer(1, 5 * mm))

    # Timestamp
    now_str = fmt_datetime_seconds(datetime.now(timezone.utc))
    story.append(HRFlowable(width="100%", thickness=0.5, color=_LIGHT_GREY))
    story.append(Spacer(1, 2 * mm))
    story.append(
        Paragraph(
            f"Report generated on: <b>{now_str}</b>",
            styles["body"],
        )
    )
    story.append(Spacer(1, 2 * mm))
    story.append(Paragraph(f"<i>Disclaimer: {LEGAL_DISCLAIMER}</i>", styles["footer"]))

    story.append(Spacer(1, 3 * mm))

    # ── Where the hash was computed (P0-3) ──
    story.append(Paragraph("Computation", styles["heading"]))
    story.append(_kv_table([
        ("Computed on:", HASH_COMPUTED_WHERE),
        ("Report generated:", fmt_datetime_seconds(datetime.now(timezone.utc))),
        ("Tool:", f"{APP_NAME} v{APP_VERSION}"),
    ], styles))
    story.append(Spacer(1, 2 * mm))
    story.append(Paragraph(f"<i>{_esc(HASH_COMPUTED_NOTE)}</i>", styles["body"]))
    story.append(Spacer(1, 3 * mm))
    story.append(Paragraph(
        '<b><font color="#8A5A12">' + _esc(WEAK_ALGORITHM_WARNING) + "</font></b>",
        styles["body"],
    ))

    doc.build(story, onFirstPage=_add_page_border, onLaterPages=_add_page_border)
    return buf.getvalue()


# ══════════════════════════════════════════════
# 3. CHAIN OF CUSTODY REPORT PDF
# ══════════════════════════════════════════════

def generate_coc_report_pdf(
    evidence_id: str,
    file_name: str,
    case_number: Optional[str],
    case_name: Optional[str],
    coc_events: list,
) -> bytes:
    """
    Generate a standalone Chain of Custody Report PDF.
    """
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=22 * mm,
        rightMargin=22 * mm,
        topMargin=22 * mm,
        bottomMargin=28 * mm,
    )
    styles = _make_styles()
    story: list = []

    # Header
    story.append(Paragraph("CHAIN OF CUSTODY REPORT", styles["title"]))
    story.append(
        Paragraph(
            "Evidence Transfer & Lifecycle Log<br/>"
            f"Generated by {APP_NAME}",
            styles["subtitle"],
        )
    )
    story.append(HRFlowable(width="100%", thickness=1, color=_GOLD))
    story.append(Spacer(1, 4 * mm))

    # Evidence identification
    story.append(Paragraph("Evidence Identification", styles["heading"]))
    ev_info = [
        ("Evidence ID:", evidence_id),
        ("File Name:", file_name),
    ]
    if case_number:
        ev_info.append(("Case Number:", case_number))
    if case_name:
        ev_info.append(("Case Name:", case_name))
    story.append(_kv_table(ev_info, styles))
    story.append(Spacer(1, 5 * mm))

    # Events table
    story.append(Paragraph("Custody & Transfer Timeline", styles["heading"]))
    story.append(Spacer(1, 3 * mm))

    coc_data = [
        [
            Paragraph("<b>Date/Time</b>", styles["body"]),
            Paragraph("<b>Event Type</b>", styles["body"]),
            Paragraph("<b>Person Handling</b>", styles["body"]),
            Paragraph("<b>From</b>", styles["body"]),
            Paragraph("<b>To</b>", styles["body"]),
            Paragraph("<b>Storage</b>", styles["body"]),
        ]
    ]
    for ev in coc_events:
        ts = ev.timestamp.strftime("%d/%m/%Y %H:%M") if ev.timestamp else ""
        coc_data.append([
            Paragraph(f"<font size=7>{_esc(ts)}</font>", styles["body"]),
            Paragraph(f"<font size=7>{_esc(ev.event_type)}</font>", styles["body"]),
            Paragraph(f"<font size=7>{_esc(ev.person_handling or '')}</font>", styles["body"]),
            Paragraph(f"<font size=7>{_esc(ev.from_person or '')}</font>", styles["body"]),
            Paragraph(f"<font size=7>{_esc(ev.to_person or '')}</font>", styles["body"]),
            Paragraph(f"<font size=7>{_esc(ev.storage_location or '')}</font>", styles["body"]),
        ])

    coc_tbl = Table(coc_data, colWidths=[2.8*cm, 2.5*cm, 2.8*cm, 2.8*cm, 2.8*cm, 2.8*cm])
    coc_tbl.setStyle(
        TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), _NAVY),
            ("TEXTCOLOR", (0, 0), (-1, 0), _WHITE),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("ALIGN", (0, 0), (-1, -1), "LEFT"),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("GRID", (0, 0), (-1, -1), 0.5, _LIGHT_GREY),
            ("TOPPADDING", (0, 0), (-1, -1), 4),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [_WHITE, colors.HexColor("#F5F5F5")]),
        ])
    )
    story.append(coc_tbl)
    story.append(Spacer(1, 10 * mm))

    # Notes section
    notes_events = [e for e in coc_events if e.remarks]
    if notes_events:
        story.append(Paragraph("Additional Remarks", styles["heading"]))
        for e in notes_events:
            ts = e.timestamp.strftime("%d/%m/%Y %H:%M")
            story.append(Paragraph(f"<b>{_esc(ts)} ({_esc(e.event_type)}):</b> {_esc(e.remarks)}", styles["body"]))
            story.append(Spacer(1, 2 * mm))

    # Timestamp & Footer
    now_str = fmt_datetime_seconds(datetime.now(timezone.utc))
    story.append(Spacer(1, 5 * mm))
    story.append(HRFlowable(width="100%", thickness=0.5, color=_LIGHT_GREY))
    story.append(Spacer(1, 2 * mm))
    story.append(
        Paragraph(
            f"Report generated on: <b>{now_str}</b>",
            styles["body"],
        )
    )
    story.append(Spacer(1, 2 * mm))
    story.append(Paragraph(f"<i>Disclaimer: {LEGAL_DISCLAIMER}</i>", styles["footer"]))

    doc.build(story, onFirstPage=_add_page_border, onLaterPages=_add_page_border)
    return buf.getvalue()
