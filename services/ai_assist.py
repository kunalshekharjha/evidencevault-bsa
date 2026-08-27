"""
EvidenceVault BSA — Optional Generative AI Assist Layer.

This module is the ONLY place in the application that can send anything
to an external service. Everything else runs offline.

BEHAVIOUR
─────────
  • No API key configured  → this module reports itself unavailable and
    the caller keeps the deterministic draft. Behaviour is unchanged.
  • API key configured     → the deterministic draft is rewritten into
    fluent prose, and the model may flag compliance concerns the
    rule-based gap checker did not catch.
  • ANY failure            → silent fallback to the deterministic draft.
    Nothing raises out of ``enhance_part_b_draft``.

THE EGRESS BOUNDARY (the important part)
────────────────────────────────────────
The sanitized metadata produced by ``sanitize_evidence_metadata`` is
safe for local analysis, but it still contains case-identifying and
personal details — case number, case name, the names of the people who
handed over, uploaded, owned or operated the device, and the file name.
Those must not leave the machine.

So this module applies a SECOND, stricter filter on top of the sanitizer:

  1. Identifying values are never transmitted. They are replaced with
     placeholder tokens ({{CASE_NUMBER}}, {{DEVICE_OWNER}}, ...).
  2. The model writes prose containing those placeholders.
  3. The real values are substituted back in locally, after the
     response returns.

What actually crosses the network is therefore:
  • non-identifying structural facts (file type, size, device type/make)
  • a presence map — which statutory fields are filled in, not what
    they say
  • the compliance findings and the public legal text behind them
  • nothing else

Every call produces a ``TransmissionRecord`` capturing the exact bytes
sent and their SHA-256, and ``assert_no_identifying_data`` scans those
bytes for every real identifying value before the request is made. If
any is found the call is aborted and the deterministic draft is used.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
import os
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from config.settings import (
    AI_SUGGESTION_LABEL,
    AI_TRANSFER_COUNTRY,
    AI_TRANSFER_RECIPIENT,
    BASE_DIR,
)

# ── Configuration ──
# Checked in order; the first one set wins.
API_KEY_ENV_VARS = (
    "EVIDENCEVAULT_API_KEY",
    "ANTHROPIC_API_KEY",
    "API_KEY",
)

AI_MODEL = "claude-opus-5"
AI_MAX_TOKENS = 8000

# Append-only record of every outbound request.
TRANSMISSION_LOG_PATH = BASE_DIR / "data" / "ai_transmission_log.jsonl"


# ══════════════════════════════════════════════════════════════
# 1. THE EGRESS ALLOWLIST
# ══════════════════════════════════════════════════════════════

# Structural fields whose VALUES may be transmitted. None of these
# identifies a person, a case, or the content of the evidence.
_TRANSMITTABLE_VALUES = (
    "file_type",
    "file_size",
    "device_type",
    "device_make",
    "device_model",
)

# Fields whose PRESENCE may be transmitted but whose VALUES may not.
# The model is told whether each is filled in, never what it says.
_PRESENCE_ONLY = (
    "evidence_number",
    "file_name",
    "sha256_hash",
    "sha1_hash",
    "md5_hash",
    "description",
    "source_of_evidence",
    "date_received",
    "received_from",
    "device_colour",
    "device_serial",
    "device_imei",
    "device_uin",
    "device_uid",
    "device_mac_address",
    "device_cloud_identifier",
    "device_owned_by",
    "device_maintained_by",
    "device_managed_by",
    "device_operated_by",
    "device_location",
    "case_number",
    "case_name",
    "matter_type",
    "upload_timestamp",
)

# Placeholder tokens the model may use; substituted locally on return.
_PLACEHOLDERS = {
    "{{EVIDENCE_NUMBER}}": "evidence_number",
    "{{FILE_NAME}}": "file_name",
    "{{SHA256}}": "sha256_hash",
    "{{SHA1}}": "sha1_hash",
    "{{MD5}}": "md5_hash",
    "{{CASE_NUMBER}}": "case_number",
    "{{CASE_NAME}}": "case_name",
    "{{MATTER_TYPE}}": "matter_type",
    "{{DEVICE_SERIAL}}": "device_serial",
    "{{DEVICE_IMEI}}": "device_imei",
    "{{DEVICE_UID}}": "device_uid",
    "{{DEVICE_MAC}}": "device_mac_address",
    "{{DEVICE_OWNER}}": "device_owned_by",
    "{{DEVICE_OPERATOR}}": "device_operated_by",
    "{{DEVICE_LOCATION}}": "device_location",
    "{{SOURCE}}": "source_of_evidence",
    "{{RECEIVED_FROM}}": "received_from",
}

# Values shorter than this are not scanned for in the outbound payload —
# a two-character name would false-positive against ordinary prose.
_MIN_SCAN_LENGTH = 4


# ══════════════════════════════════════════════════════════════
# 2. TRANSMISSION RECORD — the boundary proof
# ══════════════════════════════════════════════════════════════


@dataclasses.dataclass(frozen=True)
class TransmissionRecord:
    """
    An exact account of what was sent to the external model.

    Written to the transmission log on every call, so the claim that no
    personal data crossed the boundary can be checked against a record
    rather than taken on trust.
    """

    timestamp: str
    model: str
    evidence_id_hash: str          # salted-free SHA-256 of the local id
    payload_sha256: str
    payload_bytes: int
    transmitted_value_fields: List[str]
    presence_only_fields: List[str]
    authorities_included: List[str]
    payload: Dict[str, Any]        # the literal object serialized and sent
    outcome: str = "sent"

    def to_dict(self) -> Dict[str, Any]:
        return dataclasses.asdict(self)

    def summary(self) -> str:
        """One-line human summary for the chain of custody."""
        return (
            f"Sent {self.payload_bytes} bytes to {self.model} "
            f"(payload SHA-256 {self.payload_sha256[:16]}…). "
            f"Values transmitted for: "
            f"{', '.join(self.transmitted_value_fields) or 'none'}. "
            f"Presence-only (no values): {len(self.presence_only_fields)} "
            f"field(s). No raw file, no file path, no metadata blob, no "
            f"personal or case-identifying values."
        )


@dataclasses.dataclass
class AIAssistResult:
    """Outcome of an assist attempt. Never raises; always usable."""

    narrative: str                              # prose, or the fallback draft
    used_ai: bool
    additional_findings: List[str] = dataclasses.field(default_factory=list)
    transmission: Optional[TransmissionRecord] = None
    failure_reason: Optional[str] = None


# ══════════════════════════════════════════════════════════════
# 3. AVAILABILITY
# ══════════════════════════════════════════════════════════════


def get_api_key() -> Optional[str]:
    """Return the configured API key, or None if the feature is off."""
    for name in API_KEY_ENV_VARS:
        value = os.environ.get(name, "").strip()
        if value:
            return value
    return None


def sdk_available() -> bool:
    """True if the anthropic SDK is importable."""
    try:
        import anthropic  # noqa: F401
        return True
    except Exception:
        return False


def ai_available() -> bool:
    """True only if both a key and the SDK are present."""
    return bool(get_api_key()) and sdk_available()


def availability_reason() -> str:
    """Human-readable explanation of the current AI status."""
    if not get_api_key():
        return (
            "No API key configured — running fully offline with the "
            "deterministic draft. Set "
            + " or ".join(API_KEY_ENV_VARS)
            + " to enable the optional AI rewrite."
        )
    if not sdk_available():
        return (
            "API key found but the 'anthropic' package is not installed "
            "— running fully offline. Install it with: pip install anthropic"
        )
    return f"AI assist enabled ({AI_MODEL})."


# ══════════════════════════════════════════════════════════════
# 4. BUILDING AND PROVING THE PAYLOAD
# ══════════════════════════════════════════════════════════════


def _is_empty(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, str) and not value.strip():
        return True
    return False


def build_egress_payload(
    metadata: Dict[str, Any],
    gap_report: Any,
) -> Dict[str, Any]:
    """
    Construct the object that will be serialized and transmitted.

    Only values from ``_TRANSMITTABLE_VALUES`` are included verbatim.
    Everything else is reduced to a present/absent boolean.
    """
    values = {
        field: metadata.get(field)
        for field in _TRANSMITTABLE_VALUES
        if not _is_empty(metadata.get(field))
    }

    presence = {
        field: (not _is_empty(metadata.get(field)))
        for field in _PRESENCE_ONLY
    }

    findings = []
    authorities: List[str] = []
    for item in getattr(gap_report, "items", []):
        findings.append({
            "severity": item.severity,
            "field": item.field,
            "description": item.description,
            "authority": item.authority_citation,
            "grounding_passages": list(item.grounding_passages),
        })
        if item.authority_citation and item.authority_citation not in authorities:
            authorities.append(item.authority_citation)

    return {
        "task": "part_b_narrative_rewrite",
        "structural_values": values,
        "field_presence": presence,
        "compliance_findings": findings,
        "overall_status": getattr(gap_report, "overall_status", "unknown"),
        "available_placeholders": sorted(_PLACEHOLDERS.keys()),
    }


def assert_no_identifying_data(
    payload: Dict[str, Any],
    metadata: Dict[str, Any],
) -> None:
    """
    Scan the serialized payload for every identifying value in the
    metadata. Raises ``ValueError`` if any of them appears.

    This is the runtime proof behind the privacy claim: rather than
    trusting that the payload builder was written correctly, we check
    the actual outbound bytes against the actual local values.
    """
    blob = json.dumps(payload, default=str).lower()

    for field in _PRESENCE_ONLY:
        value = metadata.get(field)
        if _is_empty(value):
            continue
        text = str(value).strip()
        if len(text) < _MIN_SCAN_LENGTH:
            continue
        if text.lower() in blob:
            raise ValueError(
                f"EGRESS BLOCKED: the value of '{field}' appears in the "
                f"outbound payload. Refusing to transmit."
            )

    # Belt and braces: these must never be reachable here at all.
    for banned in ("stored_path", "metadata_json"):
        if banned in blob:
            raise ValueError(
                f"EGRESS BLOCKED: '{banned}' appears in the outbound "
                f"payload. Refusing to transmit."
            )


def _record_transmission(
    payload: Dict[str, Any],
    evidence_id: str,
    outcome: str,
) -> TransmissionRecord:
    """Build the transmission record and append it to the audit log."""
    serialized = json.dumps(payload, sort_keys=True, default=str)

    record = TransmissionRecord(
        timestamp=datetime.now(timezone.utc).isoformat(),
        model=AI_MODEL,
        evidence_id_hash=hashlib.sha256(evidence_id.encode()).hexdigest(),
        payload_sha256=hashlib.sha256(serialized.encode()).hexdigest(),
        payload_bytes=len(serialized.encode()),
        transmitted_value_fields=sorted(payload.get("structural_values", {})),
        presence_only_fields=sorted(payload.get("field_presence", {})),
        authorities_included=sorted({
            f["authority"] for f in payload.get("compliance_findings", [])
            if f.get("authority")
        }),
        payload=payload,
        outcome=outcome,
    )

    try:
        TRANSMISSION_LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        with TRANSMISSION_LOG_PATH.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record.to_dict(), default=str) + "\n")
    except Exception:
        # An unwritable audit log must not break the workflow; the
        # record is still returned to the caller either way.
        pass

    return record


def rehydrate(text: str, metadata: Dict[str, Any]) -> str:
    """
    Substitute the real values back into the model's prose.

    Placeholders whose underlying field is empty are replaced with a
    visible marker so nothing silently reads as if it were documented.
    """
    for token, field in _PLACEHOLDERS.items():
        value = metadata.get(field)
        replacement = str(value) if not _is_empty(value) else "[NOT DOCUMENTED]"
        text = text.replace(token, replacement)
    return text


# ══════════════════════════════════════════════════════════════
# 5. THE ASSIST CALL
# ══════════════════════════════════════════════════════════════

_SYSTEM_PROMPT = """You assist an Indian advocate preparing a Part B \
expert verification narrative for a certificate under Section 63 of the \
Bharatiya Sakshya Adhiniyam 2023.

You are working from REDACTED input. You will never see case names, \
party names, file names, hash values or device identifiers. You are told \
only whether each field is present or absent, plus non-identifying \
structural facts and the compliance findings with their supporting legal \
text.

Where the narrative needs a specific value, emit the placeholder token \
exactly as given in available_placeholders (for example {{CASE_NUMBER}} \
or {{SHA256}}). The application substitutes the real values locally. \
Never invent a value and never invent a placeholder that was not offered.

Rules:
- Do not assert that the evidence is authentic, admissible, or legally valid.
- Do not state legal conclusions. Describe what is documented and what is missing.
- Cite only the authorities supplied to you. Never cite a case, section or \
paragraph that does not appear in the input.
- Write in formal Indian legal English, in the first person of the examining expert.

Respond with a single JSON object and nothing else:
{
  "narrative": "<the Part B prose, using placeholder tokens>",
  "additional_findings": ["<compliance concern the rule-based checker did not \
list, each one sentence>"]
}
If you see no additional concerns, return an empty list."""


def enhance_part_b_draft(
    metadata: Dict[str, Any],
    gap_report: Any,
    deterministic_draft: str,
    evidence_id: str = "",
    user_narrative: str = "",
) -> AIAssistResult:
    """
    Optionally rewrite the deterministic draft as fluent prose.

    This function never raises. On any failure — no key, no SDK, egress
    assertion tripped, network error, malformed response — it returns
    the deterministic draft with ``used_ai=False`` and a reason.

    Parameters
    ----------
    metadata : dict
        Sanitized metadata from ``sanitize_evidence_metadata()``.
    gap_report : ComplianceGapReport
    deterministic_draft : str
        The offline draft, used verbatim as the fallback.
    evidence_id : str
        Local id, hashed (never sent) for the transmission record.
    user_narrative : str
        The expert's own words. NOT transmitted — free text could
        contain anything, so it is appended locally after the rewrite.

    Returns
    -------
    AIAssistResult
    """
    fallback = AIAssistResult(
        narrative=deterministic_draft,
        used_ai=False,
    )

    api_key = get_api_key()
    if not api_key:
        fallback.failure_reason = "no API key configured"
        return fallback

    if not sdk_available():
        fallback.failure_reason = "anthropic SDK not installed"
        return fallback

    # ── Build and prove the payload before anything leaves ──
    try:
        payload = build_egress_payload(metadata, gap_report)
        assert_no_identifying_data(payload, metadata)
    except Exception as exc:
        _record_transmission(
            {"aborted": True}, evidence_id, outcome=f"blocked: {exc}"
        )
        fallback.failure_reason = f"egress check failed: {exc}"
        return fallback

    record = _record_transmission(payload, evidence_id, outcome="sent")

    # ── The one outbound call ──
    try:
        import anthropic

        client = anthropic.Anthropic(api_key=api_key)
        response = client.messages.create(
            model=AI_MODEL,
            max_tokens=AI_MAX_TOKENS,
            system=_SYSTEM_PROMPT,
            thinking={"type": "adaptive"},
            output_config={"effort": "medium"},
            messages=[{
                "role": "user",
                "content": json.dumps(payload, indent=2, default=str),
            }],
        )

        if getattr(response, "stop_reason", None) == "refusal":
            fallback.failure_reason = "model declined the request"
            fallback.transmission = record
            return fallback

        text = "".join(
            block.text for block in response.content
            if getattr(block, "type", None) == "text"
        ).strip()

        parsed = _parse_response(text)
        if parsed is None:
            fallback.failure_reason = "could not parse model response"
            fallback.transmission = record
            return fallback

        narrative = rehydrate(str(parsed.get("narrative", "")).strip(), metadata)
        if not narrative:
            fallback.failure_reason = "model returned an empty narrative"
            fallback.transmission = record
            return fallback

        extra = [
            str(f).strip()
            for f in parsed.get("additional_findings", [])
            if str(f).strip()
        ]

        return AIAssistResult(
            narrative=_wrap_narrative(narrative, extra, user_narrative),
            used_ai=True,
            additional_findings=extra,
            transmission=record,
        )

    except Exception as exc:
        # "Any failure whatsoever" — including import, network, auth,
        # rate limit, timeout, schema drift.
        fallback.failure_reason = f"{type(exc).__name__}: {exc}"
        fallback.transmission = record
        return fallback


def _parse_response(text: str) -> Optional[Dict[str, Any]]:
    """Parse the model's JSON, tolerating fenced code blocks."""
    if not text:
        return None

    candidate = text
    if "```" in candidate:
        chunks = candidate.split("```")
        for chunk in chunks:
            cleaned = chunk.strip()
            if cleaned.startswith("json"):
                cleaned = cleaned[4:].strip()
            if cleaned.startswith("{"):
                candidate = cleaned
                break

    start, end = candidate.find("{"), candidate.rfind("}")
    if start == -1 or end == -1 or end <= start:
        return None

    try:
        parsed = json.loads(candidate[start:end + 1])
    except json.JSONDecodeError:
        return None

    return parsed if isinstance(parsed, dict) else None


def _wrap_narrative(
    narrative: str,
    additional_findings: List[str],
    user_narrative: str,
) -> str:
    """Assemble the final text, labelled and with the expert's own words."""
    parts = [
        "PART B — EXPERT VERIFICATION NARRATIVE",
        "Bharatiya Sakshya Adhiniyam 2023, Section 63 Certificate",
        "=" * 56,
        "[DRAFT — AI-ASSISTED — REQUIRES EXPERT REVIEW AND APPROVAL]",
        AI_SUGGESTION_LABEL,
        "=" * 56,
        "",
        narrative,
    ]

    if additional_findings:
        parts += [
            "",
            "ADDITIONAL CONCERNS RAISED BY THE AI ASSIST",
            "(not produced by the rule-based checker; each requires "
            "independent verification by the expert)",
        ]
        parts += [f"  {i}. {f}" for i, f in enumerate(additional_findings, 1)]

    if user_narrative.strip():
        parts += ["", "EXPERT NARRATIVE (as supplied, not modified)",
                  f"   {user_narrative.strip()}"]

    parts += [
        "",
        "=" * 56,
        "SIGNATURE: ________________________  DATE: ____________",
        "           (Expert Name & Designation)",
    ]
    return "\n".join(parts)


def read_transmission_log(limit: int = 50) -> List[Dict[str, Any]]:
    """Return the most recent transmission records, newest last."""
    if not TRANSMISSION_LOG_PATH.exists():
        return []
    try:
        lines = TRANSMISSION_LOG_PATH.read_text(encoding="utf-8").splitlines()
    except Exception:
        return []

    records = []
    for line in lines[-limit:]:
        try:
            records.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return records


# ══════════════════════════════════════════════════════════════
# 6. THE TRANSFER REGISTER — s. 16 DPDP ACT 2023
# ══════════════════════════════════════════════════════════════
# s. 16 permits transfer of personal data outside India except to a
# country the Central Government restricts by notification. The
# obligation that follows is evidential: be able to show what went
# where, when, and how much.
#
# The transmission log written on every call already is that register.
# What follows presents it as one, so it can be produced on demand
# rather than reconstructed from JSONL after the fact.


def transfer_register(limit: int = 200) -> List[Dict[str, Any]]:
    """
    Return the cross-border transfer register, newest first.

    One row per outbound attempt, including attempts that were blocked
    before anything left. A blocked row is as much a part of the record
    as a sent one — it shows the boundary held.
    """
    rows: List[Dict[str, Any]] = []

    for record in read_transmission_log(limit=limit):
        outcome = str(record.get("outcome", "unknown"))
        sent = outcome == "sent"
        rows.append({
            "timestamp": record.get("timestamp", ""),
            "recipient": AI_TRANSFER_RECIPIENT,
            "country": AI_TRANSFER_COUNTRY,
            "model": record.get("model", ""),
            "outcome": outcome,
            "transferred": sent,
            "bytes": record.get("payload_bytes", 0) if sent else 0,
            "payload_sha256": record.get("payload_sha256", ""),
            "value_fields": record.get("transmitted_value_fields", []) or [],
            "presence_only_count": len(
                record.get("presence_only_fields", []) or []
            ),
            "evidence_ref": str(record.get("evidence_id_hash", ""))[:16],
        })

    rows.sort(key=lambda r: r["timestamp"], reverse=True)
    return rows


def transfer_summary() -> Dict[str, Any]:
    """Headline figures for the register, for display and for the ROPA."""
    rows = transfer_register()
    sent = [r for r in rows if r["transferred"]]
    blocked = [r for r in rows if not r["transferred"]]

    value_fields: List[str] = []
    for row in sent:
        for field in row["value_fields"]:
            if field not in value_fields:
                value_fields.append(field)

    return {
        "any_transfer": bool(sent),
        "total_attempts": len(rows),
        "transferred": len(sent),
        "blocked": len(blocked),
        "total_bytes": sum(r["bytes"] for r in sent),
        "recipient": AI_TRANSFER_RECIPIENT,
        "country": AI_TRANSFER_COUNTRY,
        "value_fields_ever_sent": sorted(value_fields),
        "first": sent[-1]["timestamp"] if sent else None,
        "last": sent[0]["timestamp"] if sent else None,
    }
