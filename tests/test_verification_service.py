"""
EvidenceVault BSA — Integrity verification tests.

The hash is only worth something if it can be checked again. These
tests cover the checking: that an untouched file passes, that a changed
file fails, that a partially-consistent record is called out rather than
quietly treated as a mismatch, and that every check reaches the custody
log whether it passed or not.
"""

import pytest

from config.settings import (
    COC_EVENT_VERIFICATION,
    COC_EVENT_VERIFICATION_FAILED,
)
from database.models import ChainOfCustodyEvent, EvidenceRecord
from services.hash_service import calculate_hashes
from services.verification_service import (
    identify_file,
    verify_all_stored,
    verify_bytes,
    verify_stored_file,
)

CONTENT = b"Chat export: the quick brown fox jumps over the lazy dog.\n"
OTHER = b"A different file entirely.\n"


@pytest.fixture()
def stored_evidence(session, tmp_path):
    """An evidence record whose file genuinely exists on disk."""
    path = tmp_path / "chat.txt"
    path.write_bytes(CONTENT)
    hashes = calculate_hashes(CONTENT)

    record = EvidenceRecord(
        id="verify-ev-1",
        evidence_number="EV-VERIFY-0001",
        file_name="chat.txt",
        file_size=len(CONTENT),
        file_type="text/plain",
        sha256_hash=hashes["SHA-256"],
        sha1_hash=hashes["SHA-1"],
        md5_hash=hashes["MD5"],
        device_type="Mobile Device",
        stored_path=str(path),
        status="active",
    )
    session.add(record)
    session.flush()
    return record


def _events(session, evidence_id):
    return (
        session.query(ChainOfCustodyEvent)
        .filter_by(evidence_id=evidence_id)
        .all()
    )


class TestVerifyBytes:
    """Comparing content against a record."""

    def test_identical_content_matches(self, stored_evidence):
        result = verify_bytes(CONTENT, stored_evidence)
        assert result.matched
        assert result.verdict == "match"

    def test_all_three_algorithms_are_checked(self, stored_evidence):
        result = verify_bytes(CONTENT, stored_evidence)
        assert set(result.comparisons) == {"SHA-256", "SHA-1", "MD5"}

    def test_changed_content_fails(self, stored_evidence):
        result = verify_bytes(CONTENT + b"tampered", stored_evidence)
        assert not result.matched
        assert result.verdict == "mismatch"
        assert len(result.mismatched_algorithms) == 3

    def test_single_byte_change_is_caught(self, stored_evidence):
        altered = bytearray(CONTENT)
        altered[0] = altered[0] ^ 0x01
        result = verify_bytes(bytes(altered), stored_evidence)
        assert not result.matched

    def test_comparison_reports_expected_and_actual(self, stored_evidence):
        result = verify_bytes(OTHER, stored_evidence)
        expected, actual, ok = result.comparisons["SHA-256"]
        assert expected == stored_evidence.sha256_hash
        assert actual == calculate_hashes(OTHER)["SHA-256"]
        assert ok is False

    def test_hash_case_does_not_affect_the_result(self, session, stored_evidence):
        stored_evidence.sha256_hash = stored_evidence.sha256_hash.upper()
        session.flush()
        assert verify_bytes(CONTENT, stored_evidence).matched


class TestInconsistentRecord:
    """
    A record where some algorithms agree and others do not cannot come
    from an honest file. It must be reported differently from a plain
    mismatch, because the thing at fault is the record.
    """

    def test_partial_match_is_flagged_as_inconsistent(
        self, session, stored_evidence
    ):
        stored_evidence.md5_hash = "0" * 32
        session.flush()

        result = verify_bytes(CONTENT, stored_evidence)
        assert result.partial is True
        assert result.matched is False
        assert result.verdict == "inconsistent"
        assert result.mismatched_algorithms == ["MD5"]

    def test_inconsistent_summary_says_so(self, session, stored_evidence):
        stored_evidence.sha1_hash = "0" * 40
        session.flush()
        assert "INCONSISTENT" in verify_bytes(CONTENT, stored_evidence).summary

    def test_total_mismatch_is_not_reported_as_partial(self, stored_evidence):
        assert verify_bytes(OTHER, stored_evidence).partial is False


class TestVerifyStoredFile:
    """Reading the file back off disk."""

    def test_untouched_stored_file_verifies(self, stored_evidence):
        assert verify_stored_file(stored_evidence).matched

    def test_tampering_on_disk_is_detected(self, stored_evidence, tmp_path):
        (tmp_path / "chat.txt").write_bytes(CONTENT + b"edited")
        result = verify_stored_file(stored_evidence)
        assert not result.matched
        assert result.verdict == "mismatch"

    def test_deleted_file_reports_missing_not_mismatch(
        self, stored_evidence, tmp_path
    ):
        (tmp_path / "chat.txt").unlink()
        result = verify_stored_file(stored_evidence)
        assert result.verdict == "missing"
        assert result.file_found is False
        assert "missing from disk" in result.summary

    def test_record_without_a_stored_path_reports_missing(
        self, session, stored_evidence
    ):
        stored_evidence.stored_path = None
        session.flush()
        assert verify_stored_file(stored_evidence).verdict == "missing"


class TestCustodyLogging:
    """A verification nobody recorded is only a reassurance."""

    def test_passing_check_is_logged(self, session, stored_evidence):
        verify_stored_file(stored_evidence, session, "Adv. Rao")

        events = _events(session, stored_evidence.id)
        assert len(events) == 1
        assert events[0].event_type == COC_EVENT_VERIFICATION
        assert events[0].person_handling == "Adv. Rao"
        assert "MATCH" in events[0].remarks

    def test_failing_check_is_logged_too(
        self, session, stored_evidence, tmp_path
    ):
        """The failure is the entry that matters most."""
        (tmp_path / "chat.txt").write_bytes(b"replaced")
        verify_stored_file(stored_evidence, session, "Adv. Rao")

        events = _events(session, stored_evidence.id)
        assert len(events) == 1
        assert events[0].event_type == COC_EVENT_VERIFICATION_FAILED
        assert "MISMATCH" in events[0].remarks

    def test_missing_file_is_logged(self, session, stored_evidence, tmp_path):
        (tmp_path / "chat.txt").unlink()
        verify_stored_file(stored_evidence, session, "Adv. Rao")

        events = _events(session, stored_evidence.id)
        assert events[0].event_type == COC_EVENT_VERIFICATION_FAILED
        assert "MISSING" in events[0].remarks

    def test_nothing_is_logged_without_a_session(self, session, stored_evidence):
        verify_stored_file(stored_evidence)
        assert _events(session, stored_evidence.id) == []


class TestIdentifyFile:
    """Answering 'do we already hold this?' without knowing the record."""

    def test_known_file_is_found(self, session, stored_evidence):
        matches = identify_file(CONTENT, session)
        assert len(matches) == 1
        assert matches[0].evidence_number == "EV-VERIFY-0001"
        assert matches[0].matched

    def test_unknown_file_returns_nothing(self, session, stored_evidence):
        assert identify_file(OTHER, session) == []

    def test_match_is_by_hash_not_by_name(self, session, stored_evidence):
        """
        The registered name may differ from the name on the copy handed
        over. The hash is what identifies the record.
        """
        stored_evidence.file_name = "renamed_by_someone_else.txt"
        session.flush()
        assert len(identify_file(CONTENT, session)) == 1

    def test_duplicate_content_finds_every_record(self, session, stored_evidence):
        hashes = calculate_hashes(CONTENT)
        session.add(EvidenceRecord(
            id="verify-ev-2",
            evidence_number="EV-VERIFY-0002",
            file_name="same_content_different_matter.txt",
            file_size=len(CONTENT),
            file_type="text/plain",
            sha256_hash=hashes["SHA-256"],
            sha1_hash=hashes["SHA-1"],
            md5_hash=hashes["MD5"],
            device_type="Computer / Storage Media",
            status="active",
        ))
        session.flush()

        matches = identify_file(CONTENT, session)
        assert {m.evidence_number for m in matches} == {
            "EV-VERIFY-0001", "EV-VERIFY-0002",
        }


class TestVaultSweep:
    """The bulk check."""

    def test_sweep_covers_every_record(self, session, stored_evidence):
        session.add(EvidenceRecord(
            id="verify-ev-3",
            evidence_number="EV-VERIFY-0003",
            file_name="no_file_on_disk.txt",
            file_size=1,
            file_type="text/plain",
            sha256_hash="a" * 64,
            sha1_hash="b" * 40,
            md5_hash="c" * 32,
            device_type="Other",
            status="active",
        ))
        session.flush()

        results = verify_all_stored(session)
        assert len(results) == 2
        assert {r.verdict for r in results} == {"match", "missing"}

    def test_sweep_writes_nothing_to_the_custody_log(
        self, session, stored_evidence
    ):
        """A bulk sweep would flood the log of every item."""
        verify_all_stored(session)
        assert _events(session, stored_evidence.id) == []
