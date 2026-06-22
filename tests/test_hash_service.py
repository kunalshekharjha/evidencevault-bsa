"""
Tests for services.hash_service
"""

import io
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from services.hash_service import calculate_hashes, verify_hash


class TestCalculateHashes:
    """Test hash calculation."""

    # Known hash values for "The quick brown fox jumps over the lazy dog."
    KNOWN_TEXT = b"The quick brown fox jumps over the lazy dog."
    KNOWN_SHA256 = (
        "ef537f25c895bfa782526529a9b63d97aa631564d5d789c2b765448c8635fb6c"
    )
    KNOWN_MD5 = "e4d909c290d0fb1ca068ffaddf22cbd0"

    def test_sha256_known_vector(self):
        result = calculate_hashes(self.KNOWN_TEXT, algorithms=["SHA-256"])
        assert result["SHA-256"] == self.KNOWN_SHA256

    def test_md5_known_vector(self):
        result = calculate_hashes(self.KNOWN_TEXT, algorithms=["MD5"])
        assert result["MD5"] == self.KNOWN_MD5

    def test_all_algorithms(self):
        result = calculate_hashes(self.KNOWN_TEXT)
        assert "SHA-256" in result
        assert "SHA-1" in result
        assert "MD5" in result
        assert len(result["SHA-256"]) == 64
        assert len(result["SHA-1"]) == 40
        assert len(result["MD5"]) == 32

    def test_from_stream(self):
        stream = io.BytesIO(self.KNOWN_TEXT)
        result = calculate_hashes(stream, algorithms=["SHA-256"])
        assert result["SHA-256"] == self.KNOWN_SHA256

    def test_empty_input(self):
        result = calculate_hashes(b"")
        # SHA-256 of empty string is well-known
        assert (
            result["SHA-256"]
            == "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
        )

    def test_unsupported_algorithm(self):
        import pytest

        with pytest.raises(ValueError, match="Unsupported"):
            calculate_hashes(b"test", algorithms=["SHA-512"])

    def test_large_data_streaming(self):
        """Ensure streaming works for data larger than chunk size."""
        large_data = b"A" * 100_000  # ~100 KB
        result = calculate_hashes(large_data)
        assert len(result["SHA-256"]) == 64


class TestVerifyHash:
    """Test hash verification."""

    TEXT = b"Hello, EvidenceVault!"

    def test_verify_correct_hash(self):
        hashes = calculate_hashes(self.TEXT, algorithms=["SHA-256"])
        assert verify_hash(self.TEXT, hashes["SHA-256"], "SHA-256") is True

    def test_verify_wrong_hash(self):
        assert verify_hash(self.TEXT, "0" * 64, "SHA-256") is False

    def test_verify_case_insensitive(self):
        hashes = calculate_hashes(self.TEXT, algorithms=["SHA-256"])
        upper_hash = hashes["SHA-256"].upper()
        assert verify_hash(self.TEXT, upper_hash, "SHA-256") is True
