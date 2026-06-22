"""
EvidenceVault BSA — Cryptographic Hash Service.

Calculates SHA-256, SHA-1 and MD5 hashes using streaming reads
so that large files never need to reside entirely in memory.
"""

import hashlib
import io
from typing import BinaryIO, Dict, List, Optional


# Mapping from user-facing algorithm names to hashlib constructors.
_ALGO_MAP = {
    "SHA-256": hashlib.sha256,
    "SHA-1": hashlib.sha1,
    "MD5": hashlib.md5,
}

_DEFAULT_CHUNK = 8192  # 8 KB


def calculate_hashes(
    file_data: bytes | BinaryIO,
    algorithms: Optional[List[str]] = None,
    chunk_size: int = _DEFAULT_CHUNK,
) -> Dict[str, str]:
    """
    Return ``{algorithm_name: hex_digest}`` for the given file data.

    Parameters
    ----------
    file_data : bytes or file-like object
        The raw file content (or an open binary stream).
    algorithms : list[str], optional
        Algorithm names from ``SUPPORTED_HASH_ALGORITHMS``.
        Defaults to all three (SHA-256, SHA-1, MD5).
    chunk_size : int
        Read chunk size in bytes.

    Returns
    -------
    dict[str, str]
        Mapping of algorithm name → hex digest string.
    """
    if algorithms is None:
        algorithms = list(_ALGO_MAP.keys())

    hashers = {}
    for algo in algorithms:
        constructor = _ALGO_MAP.get(algo)
        if constructor is None:
            raise ValueError(
                f"Unsupported hash algorithm '{algo}'. "
                f"Supported: {list(_ALGO_MAP.keys())}"
            )
        hashers[algo] = constructor()

    # Normalise input to a readable stream
    if isinstance(file_data, bytes):
        stream: BinaryIO = io.BytesIO(file_data)
    else:
        stream = file_data
        stream.seek(0)

    while True:
        chunk = stream.read(chunk_size)
        if not chunk:
            break
        for h in hashers.values():
            h.update(chunk)

    return {name: h.hexdigest() for name, h in hashers.items()}


def verify_hash(
    file_data: bytes | BinaryIO,
    expected_hash: str,
    algorithm: str = "SHA-256",
) -> bool:
    """
    Verify that the file produces the expected hash value.

    Parameters
    ----------
    file_data : bytes or file-like object
    expected_hash : str
        Expected hex-digest string.
    algorithm : str
        Which algorithm to check (default SHA-256).

    Returns
    -------
    bool
        ``True`` if the computed hash matches the expected value.
    """
    computed = calculate_hashes(file_data, algorithms=[algorithm])
    return computed[algorithm].lower() == expected_hash.lower()
