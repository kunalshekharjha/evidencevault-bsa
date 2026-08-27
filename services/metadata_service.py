"""
EvidenceVault BSA — File Metadata Extraction Service.

Extracts both generic OS-level metadata and format-specific
metadata (EXIF for images, PDF info, DOCX properties, etc.).
"""

import io
import json
import mimetypes
from datetime import datetime, timezone
from typing import Any, Dict, Optional


def extract_metadata(file_data: bytes, filename: str) -> Dict[str, Any]:
    """
    Extract metadata from a file.

    Parameters
    ----------
    file_data : bytes
        Raw file bytes.
    filename : str
        Original filename (used to infer MIME type).

    Returns
    -------
    dict
        Dictionary of extracted metadata fields.
    """
    mime_type, _ = mimetypes.guess_type(filename)
    mime_type = mime_type or "application/octet-stream"

    metadata: Dict[str, Any] = {
        "file_name": filename,
        "file_size_bytes": len(file_data),
        "file_size_human": _human_size(len(file_data)),
        "mime_type": mime_type,
        "extraction_timestamp": datetime.now(timezone.utc).isoformat(),
    }

    # Dispatch to format-specific extractors
    try:
        if mime_type.startswith("image/"):
            metadata.update(_extract_image_metadata(file_data))
        elif mime_type == "application/pdf":
            metadata.update(_extract_pdf_metadata(file_data))
        elif mime_type in (
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            "application/msword",
        ):
            metadata.update(_extract_docx_metadata(file_data))
        elif mime_type in (
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            "application/vnd.ms-excel",
        ):
            metadata.update(_extract_xlsx_metadata(file_data))
        elif mime_type.startswith("audio/") or mime_type.startswith("video/"):
            metadata.update(_extract_media_metadata(file_data, filename))
        elif mime_type == "message/rfc822" or filename.lower().endswith(".eml"):
            metadata.update(_extract_email_metadata(file_data))
    except Exception as exc:
        metadata["extraction_warning"] = f"Partial extraction: {exc}"

    return metadata


def metadata_to_json(metadata: Dict[str, Any]) -> str:
    """Serialise metadata dict to a JSON string."""
    return json.dumps(metadata, indent=2, default=str)


# ──────────────────────────────────────────────
# Format-specific extractors
# ──────────────────────────────────────────────


def _extract_image_metadata(file_data: bytes) -> Dict[str, Any]:
    """Extract EXIF / image properties using Pillow."""
    from PIL import Image
    from PIL.ExifTags import TAGS

    info: Dict[str, Any] = {}
    img = Image.open(io.BytesIO(file_data))
    info["image_format"] = img.format
    info["image_mode"] = img.mode
    info["image_width"] = img.width
    info["image_height"] = img.height

    exif_data = img.getexif()
    if exif_data:
        exif_readable: Dict[str, Any] = {}
        for tag_id, value in exif_data.items():
            tag_name = TAGS.get(tag_id, str(tag_id))
            # Only keep serialisable values
            if isinstance(value, (str, int, float)):
                exif_readable[tag_name] = value
            elif isinstance(value, bytes):
                exif_readable[tag_name] = value.hex()[:64] + "…"
            else:
                exif_readable[tag_name] = str(value)
        info["exif"] = exif_readable

        # GPS extraction if available
        try:
            from PIL.ExifTags import GPSTAGS
            exif = img.getexif()
            if hasattr(img, '_getexif') and img._getexif() is not None: # getexif() doesn't always load IFDs
                # More thorough extraction
                exif_dict = img._getexif()
                gps_info = {}
                for key, val in exif_dict.items():
                    tag = TAGS.get(key, key)
                    if tag == 'GPSInfo':
                        for t in val:
                            sub_tag = GPSTAGS.get(t, t)
                            gps_info[sub_tag] = str(val[t])
                if gps_info:
                    info["gps_info"] = gps_info
        except Exception:
            pass

    return info


def _extract_pdf_metadata(file_data: bytes) -> Dict[str, Any]:
    """Extract PDF properties using pypdf."""
    # pypdf is the maintained successor to PyPDF2, which warns on
    # import. Prefer it, and fall back so an environment that only has
    # the old package keeps working until requirements are reinstalled.
    try:
        from pypdf import PdfReader
    except ImportError:  # pragma: no cover - depends on what is installed
        from PyPDF2 import PdfReader

    info: Dict[str, Any] = {}
    reader = PdfReader(io.BytesIO(file_data))
    info["pdf_pages"] = len(reader.pages)

    pdf_info = reader.metadata
    if pdf_info:
        for key in ("/Author", "/Creator", "/Producer", "/Title", "/Subject"):
            val = pdf_info.get(key)
            if val:
                info[f"pdf_{key.strip('/').lower()}"] = str(val)
        if pdf_info.creation_date:
            info["pdf_creation_date"] = str(pdf_info.creation_date)
        if pdf_info.modification_date:
            info["pdf_modification_date"] = str(pdf_info.modification_date)

    return info


def _extract_docx_metadata(file_data: bytes) -> Dict[str, Any]:
    """Extract DOCX core properties using python-docx."""
    from docx import Document

    info: Dict[str, Any] = {}
    doc = Document(io.BytesIO(file_data))
    props = doc.core_properties

    for attr in (
        "author",
        "title",
        "subject",
        "category",
        "comments",
        "last_modified_by",
        "revision",
    ):
        val = getattr(props, attr, None)
        if val:
            info[f"docx_{attr}"] = str(val)

    if props.created:
        info["docx_created"] = str(props.created)
    if props.modified:
        info["docx_modified"] = str(props.modified)

    # Word count approximation
    total_words = sum(len(p.text.split()) for p in doc.paragraphs)
    info["docx_word_count_approx"] = total_words

    return info


def _extract_xlsx_metadata(file_data: bytes) -> Dict[str, Any]:
    """Extract Excel workbook properties using openpyxl."""
    from openpyxl import load_workbook

    info: Dict[str, Any] = {}
    wb = load_workbook(io.BytesIO(file_data), read_only=True, data_only=True)
    info["xlsx_sheet_count"] = len(wb.sheetnames)
    info["xlsx_sheet_names"] = wb.sheetnames

    props = wb.properties
    if props:
        for attr in ("creator", "title", "subject", "description", "lastModifiedBy"):
            val = getattr(props, attr, None)
            if val:
                info[f"xlsx_{attr}"] = str(val)
        if props.created:
            info["xlsx_created"] = str(props.created)
        if props.modified:
            info["xlsx_modified"] = str(props.modified)

    wb.close()
    return info


def _extract_media_metadata(
    file_data: bytes, filename: str
) -> Dict[str, Any]:
    """Extract audio/video metadata using mutagen."""
    import tempfile
    import os
    from mutagen import File as MutagenFile

    info: Dict[str, Any] = {}

    # mutagen requires a file path, so write to a temp file
    suffix = "." + filename.rsplit(".", 1)[-1] if "." in filename else ""
    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
        tmp.write(file_data)
        tmp_path = tmp.name

    try:
        mf = MutagenFile(tmp_path)
        if mf is not None:
            if mf.info:
                if hasattr(mf.info, "length"):
                    info["media_duration_seconds"] = round(mf.info.length, 2)
                if hasattr(mf.info, "bitrate"):
                    info["media_bitrate"] = mf.info.bitrate
                if hasattr(mf.info, "sample_rate"):
                    info["media_sample_rate"] = mf.info.sample_rate
                if hasattr(mf.info, "channels"):
                    info["media_channels"] = mf.info.channels
            info["media_type"] = type(mf).__name__
    finally:
        os.unlink(tmp_path)

    return info


def _extract_email_metadata(file_data: bytes) -> Dict[str, Any]:
    """Extract email headers from .eml files."""
    import email
    from email import policy

    info: Dict[str, Any] = {}
    try:
        msg = email.message_from_bytes(file_data, policy=policy.default)
        info["email_subject"] = msg.get("Subject", "")
        info["email_from"] = msg.get("From", "")
        info["email_to"] = msg.get("To", "")
        info["email_date"] = msg.get("Date", "")
        info["email_message_id"] = msg.get("Message-ID", "")
        
        # Determine presence of attachments
        has_attachments = False
        for part in msg.iter_attachments():
            has_attachments = True
            break
        info["email_has_attachments"] = has_attachments
    except Exception:
        pass

    return info


# ──────────────────────────────────────────────
# Helpers
# ──────────────────────────────────────────────


def _human_size(size_bytes: int) -> str:
    """Convert bytes to human-readable string."""
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if abs(size_bytes) < 1024:
            return f"{size_bytes:.1f} {unit}"
        size_bytes /= 1024  # type: ignore[assignment]
    return f"{size_bytes:.1f} PB"
