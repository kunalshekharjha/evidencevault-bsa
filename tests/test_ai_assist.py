"""
EvidenceVault BSA — Tests for the optional AI assist layer.

The point of these tests is the egress boundary. They assert, against
the actual serialized payload, that no raw file content, file path,
metadata blob, hash, party name or case identifier can cross it.
"""

import json
import os

import pytest

from services.ai_assist import (
    _PLACEHOLDERS,
    _PRESENCE_ONLY,
    _TRANSMITTABLE_VALUES,
    AIAssistResult,
    ai_available,
    assert_no_identifying_data,
    build_egress_payload,
    enhance_part_b_draft,
    get_api_key,
    rehydrate,
)
from services.compliance_copilot import check_compliance_gaps


# Values a jury would consider identifying. None may appear in the payload.
SENSITIVE_METADATA = {
    "id": "ev-secret-0001",
    "evidence_number": "EV-2026-0042",
    "file_name": "meena_devi_whatsapp_export.txt",
    "file_size": 4096,
    "file_type": "text/plain",
    "sha256_hash": "f" * 64,
    "sha1_hash": "e" * 40,
    "md5_hash": "d" * 32,
    "description": "Messages showing harassment of the complainant",
    "source_of_evidence": "Complainant's personal handset",
    "received_from": "Meena Devi",
    "device_type": "Mobile Device",
    "device_make": "Apple",
    "device_model": "iPhone 15",
    "device_serial": "SERIAL-XYZ-99887",
    "device_imei": "987654321098765",
    "device_uid": "UID-PRIVATE-4471",
    "device_mac_address": "AA:BB:CC:DD:EE:FF",
    "device_owned_by": "Meena Devi",
    "device_operated_by": "Suresh Kumar",
    "device_location": "Koregaon Park, Pune",
    "case_number": "CASE-2026-0003",
    "case_name": "Domestic Violence — WhatsApp Evidence",
    "matter_type": "Family",
    "stored_path": "C:/evidence/uploads/secret/meena.txt",
    "metadata_json": '{"gps": "18.5204,73.8567"}',
}

# Every value above that must never be transmitted.
FORBIDDEN_VALUES = [
    "meena_devi_whatsapp_export.txt",
    "Meena Devi",
    "Suresh Kumar",
    "CASE-2026-0003",
    "Domestic Violence",
    "EV-2026-0042",
    "987654321098765",
    "SERIAL-XYZ-99887",
    "UID-PRIVATE-4471",
    "AA:BB:CC:DD:EE:FF",
    "Koregaon Park, Pune",
    "Messages showing harassment of the complainant",
    "Complainant's personal handset",
    "C:/evidence/uploads/secret/meena.txt",
    "18.5204,73.8567",
    "f" * 64,
    "e" * 40,
    "d" * 32,
]


@pytest.fixture()
def payload():
    report = check_compliance_gaps(SENSITIVE_METADATA)
    return build_egress_payload(SENSITIVE_METADATA, report)


class TestEgressBoundary:
    """Nothing identifying may appear in the transmitted bytes."""

    def test_no_forbidden_value_in_payload(self, payload):
        blob = json.dumps(payload, default=str)
        for value in FORBIDDEN_VALUES:
            assert value not in blob, f"LEAK: {value!r} is in the payload"

    def test_no_forbidden_value_case_insensitively(self, payload):
        blob = json.dumps(payload, default=str).lower()
        for value in FORBIDDEN_VALUES:
            assert value.lower() not in blob, f"LEAK: {value!r} in payload"

    def test_stored_path_and_metadata_blob_absent(self, payload):
        blob = json.dumps(payload, default=str)
        assert "stored_path" not in blob
        assert "metadata_json" not in blob

    def test_only_allowlisted_values_transmitted(self, payload):
        for field in payload["structural_values"]:
            assert field in _TRANSMITTABLE_VALUES

    def test_presence_map_carries_booleans_only(self, payload):
        for field, value in payload["field_presence"].items():
            assert field in _PRESENCE_ONLY
            assert isinstance(value, bool)

    def test_assertion_passes_on_clean_payload(self, payload):
        assert_no_identifying_data(payload, SENSITIVE_METADATA)

    def test_assertion_catches_an_injected_leak(self, payload):
        """The guard must actually fire when something slips through."""
        payload["structural_values"]["oops"] = "Meena Devi"
        with pytest.raises(ValueError, match="EGRESS BLOCKED"):
            assert_no_identifying_data(payload, SENSITIVE_METADATA)

    def test_assertion_catches_a_leaked_hash(self, payload):
        payload["compliance_findings"].append({"note": "f" * 64})
        with pytest.raises(ValueError, match="EGRESS BLOCKED"):
            assert_no_identifying_data(payload, SENSITIVE_METADATA)

    def test_payload_still_carries_useful_signal(self, payload):
        """Redaction must not make the payload useless."""
        assert payload["structural_values"]["device_make"] == "Apple"
        assert payload["field_presence"]["device_imei"] is True
        assert payload["field_presence"]["device_maintained_by"] is False
        assert len(payload["compliance_findings"]) > 0
        assert payload["compliance_findings"][0]["authority"]

    def test_public_legal_text_is_included(self, payload):
        blob = json.dumps(payload, default=str)
        assert "Bharatiya Sakshya Adhiniyam" in blob


class TestRehydration:
    """Placeholders come back as real values, locally."""

    def test_placeholders_substituted(self):
        text = "The record {{FILE_NAME}} in {{CASE_NUMBER}} hashes to {{SHA256}}."
        out = rehydrate(text, SENSITIVE_METADATA)
        assert "meena_devi_whatsapp_export.txt" in out
        assert "CASE-2026-0003" in out
        assert "f" * 64 in out
        assert "{{" not in out

    def test_missing_value_is_marked_not_invented(self):
        out = rehydrate("Serial: {{DEVICE_SERIAL}}", {"device_serial": None})
        assert "[NOT DOCUMENTED]" in out

    def test_every_placeholder_maps_to_a_known_field(self):
        for token, field in _PLACEHOLDERS.items():
            assert token.startswith("{{") and token.endswith("}}")
            assert field in _PRESENCE_ONLY or field in _TRANSMITTABLE_VALUES


class TestFallbackBehaviour:
    """Any failure must fall back silently to the deterministic draft."""

    def test_no_key_means_no_call_and_no_change(self, monkeypatch):
        for name in ("EVIDENCEVAULT_API_KEY", "ANTHROPIC_API_KEY", "API_KEY"):
            monkeypatch.delenv(name, raising=False)

        assert get_api_key() is None
        assert ai_available() is False

        report = check_compliance_gaps(SENSITIVE_METADATA)
        result = enhance_part_b_draft(
            SENSITIVE_METADATA, report, "DETERMINISTIC DRAFT", "ev-1"
        )
        assert isinstance(result, AIAssistResult)
        assert result.used_ai is False
        assert result.narrative == "DETERMINISTIC DRAFT"
        assert "no API key" in result.failure_reason

    def test_bad_key_falls_back_without_raising(self, monkeypatch):
        monkeypatch.setenv("EVIDENCEVAULT_API_KEY", "sk-ant-invalid-key")

        report = check_compliance_gaps(SENSITIVE_METADATA)
        result = enhance_part_b_draft(
            SENSITIVE_METADATA, report, "DETERMINISTIC DRAFT", "ev-1"
        )
        # Either the SDK is missing or the call fails — either way,
        # the deterministic draft survives and nothing propagates.
        assert result.used_ai is False
        assert result.narrative == "DETERMINISTIC DRAFT"
        assert result.failure_reason

    def test_egress_failure_aborts_the_call(self, monkeypatch):
        """If the boundary check trips, no request is made."""
        monkeypatch.setenv("EVIDENCEVAULT_API_KEY", "sk-ant-test")
        # Pretend the SDK is present so the egress check is the thing
        # under test rather than the availability short-circuit.
        monkeypatch.setattr("services.ai_assist.sdk_available", lambda: True)
        monkeypatch.setattr(
            "services.ai_assist.assert_no_identifying_data",
            lambda *a, **k: (_ for _ in ()).throw(ValueError("EGRESS BLOCKED: test")),
        )

        report = check_compliance_gaps(SENSITIVE_METADATA)
        result = enhance_part_b_draft(
            SENSITIVE_METADATA, report, "DETERMINISTIC DRAFT", "ev-1"
        )
        assert result.used_ai is False
        assert result.narrative == "DETERMINISTIC DRAFT"
        assert "egress check failed" in result.failure_reason

    def test_user_narrative_is_never_transmitted(self, payload):
        """
        Free text could contain anything, so it is appended locally
        rather than sent.
        """
        blob = json.dumps(payload, default=str)
        assert "user_narrative" not in blob
