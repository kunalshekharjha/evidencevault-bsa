"""
Tests for services.metadata_service
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from services.metadata_service import extract_metadata, metadata_to_json, _human_size


class TestExtractMetadata:
    """Test metadata extraction."""

    def test_basic_text_metadata(self, sample_text_bytes):
        meta = extract_metadata(sample_text_bytes, "test.txt")
        assert meta["file_name"] == "test.txt"
        assert meta["file_size_bytes"] == len(sample_text_bytes)
        assert "mime_type" in meta
        assert "extraction_timestamp" in meta

    def test_mime_type_detection(self):
        meta = extract_metadata(b"test", "document.pdf")
        assert meta["mime_type"] == "application/pdf"

    def test_unknown_extension(self):
        meta = extract_metadata(b"binary data", "file.xyz123")
        assert meta["mime_type"] == "application/octet-stream"

    def test_file_size_human(self):
        meta = extract_metadata(b"x" * 1500, "test.bin")
        assert "KB" in meta["file_size_human"]

    def test_metadata_to_json(self):
        meta = {"key": "value", "number": 42}
        json_str = metadata_to_json(meta)
        assert '"key": "value"' in json_str
        assert '"number": 42' in json_str


class TestHumanSize:
    """Test the human-readable file size helper."""

    def test_bytes(self):
        assert _human_size(500) == "500.0 B"

    def test_kilobytes(self):
        result = _human_size(2048)
        assert "KB" in result

    def test_megabytes(self):
        result = _human_size(5 * 1024 * 1024)
        assert "MB" in result

    def test_zero(self):
        assert _human_size(0) == "0.0 B"
