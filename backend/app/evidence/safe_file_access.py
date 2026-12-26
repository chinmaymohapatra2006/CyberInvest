"""Read-only, TOCTOU-hardened evidence file access service.

Purpose:
    Centralizes all file-opening calls on source evidence so no module ever opens
    evidence files for writing, follows symlinks/junctions, or opens special files.
"""

from __future__ import annotations

import os
import stat
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import BinaryIO

from app.evidence.filesystem_guard import (
    FILE_ATTRIBUTE_REPARSE_POINT,
    PathSecurityError,
    validate_relative_entry_within_root,
)


class SafeFileAccessService:
    """Opens validated evidence files strictly read-only after boundary & inode checks."""

    @contextmanager
    def open_readonly(
        self, approved_root: Path, relative_path: str
    ) -> Iterator[tuple[BinaryIO, int, float | None]]:
        """Validate boundary, open read-only binary stream, and yield (stream, size, mtime)."""
        target = validate_relative_entry_within_root(approved_root, relative_path)
        pre_stat = os.lstat(target)

        if getattr(pre_stat, "st_file_attributes", 0) & FILE_ATTRIBUTE_REPARSE_POINT:
            raise PathSecurityError(
                "REPARSE_OR_SYMLINK_REJECTED",
                "Reparse points cannot be opened as evidence files.",
            )
        if not stat.S_ISREG(pre_stat.st_mode):
            raise PathSecurityError(
                "SPECIAL_FILE_REJECTED",
                "Only regular files are permitted inside evidence folders.",
            )

        flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
        fd = os.open(str(target), flags)
        try:
            fd_stat = os.fstat(fd)
            if not stat.S_ISREG(fd_stat.st_mode):
                raise PathSecurityError(
                    "SPECIAL_FILE_REJECTED",
                    "Opened descriptor is not a regular file.",
                )
            # Detect file swap between lstat and open (where dev/ino are non-zero).
            if (
                pre_stat.st_ino
                and fd_stat.st_ino
                and (pre_stat.st_ino != fd_stat.st_ino or pre_stat.st_dev != fd_stat.st_dev)
            ):
                raise PathSecurityError(
                    "FILE_SWAP_DETECTED",
                    "File changed concurrently during open.",
                )
            stream = os.fdopen(fd, "rb")
        except Exception:
            os.close(fd)
            raise

        with stream:
            yield stream, int(fd_stat.st_size), float(fd_stat.st_mtime)
