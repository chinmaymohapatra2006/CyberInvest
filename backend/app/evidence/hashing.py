"""Streaming SHA-256 cryptographic hashing service over raw evidence bytes.

Purpose:
    Computes SHA-256 digests in bounded memory chunks without loading entire
    files into RAM or hashing derived/extracted text.
"""

from __future__ import annotations

import hashlib
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import BinaryIO

ALGORITHM_NAME = "SHA-256"


class HashCancelledError(RuntimeError):
    """Raised when a cooperative cancellation signal aborts hashing."""


class HashSizeLimitError(RuntimeError):
    """Raised when a file exceeds the configured maximum eligible size."""


@dataclass(frozen=True)
class HashComputationResult:
    """Measured SHA-256 digest and metadata from raw file byte streaming."""

    algorithm: str
    digest_hex: str
    total_bytes: int
    duration_ms: int


def compute_sha256_streaming(
    stream: BinaryIO,
    *,
    chunk_size: int = 1_048_576,
    max_bytes: int | None = None,
    cancel_check: Callable[[], bool] | None = None,
) -> HashComputationResult:
    """Compute SHA-256 over raw stream bytes using bounded chunks."""
    started = time.perf_counter()
    hasher = hashlib.sha256()
    total_bytes = 0

    while True:
        if cancel_check is not None and cancel_check():
            raise HashCancelledError("Hash calculation cancelled.")
        chunk = stream.read(chunk_size)
        if not chunk:
            break
        total_bytes += len(chunk)
        if max_bytes is not None and total_bytes > max_bytes:
            raise HashSizeLimitError(
                f"File exceeds configured maximum hash size ({max_bytes} bytes)."
            )
        hasher.update(chunk)

    duration_ms = max(0, int((time.perf_counter() - started) * 1000))
    return HashComputationResult(
        algorithm=ALGORITHM_NAME,
        digest_hex=hasher.hexdigest(),
        total_bytes=total_bytes,
        duration_ms=duration_ms,
    )
