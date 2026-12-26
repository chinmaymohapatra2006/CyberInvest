"""Filesystem boundary validation for read-only local evidence access.

Purpose:
    Enforces strict path safety against traversal, relative escapes, UNC/remote
    network paths, device paths, reserved device names, symlinks, Windows NTFS
    junctions/reparse points, and special non-regular files.

Platform Limitations (Documented):
    - Windows NTFS reparse-point checks (FILE_ATTRIBUTE_REPARSE_POINT) detect
      directory junctions and symlinks across every walked path component.
    - While pre-open and post-fstat checks reduce TOCTOU exposure, kernel-level
      mandatory locking against an external OS Administrator process is outside
      user-space Python guarantees.
"""

from __future__ import annotations

import ctypes
import os
import stat
from pathlib import Path, PurePath

from app.exceptions import AppError, ValidationAppError

FILE_ATTRIBUTE_REPARSE_POINT = 0x0400
DRIVE_REMOTE = 4

WINDOWS_RESERVED_NAMES = frozenset(
    {
        "CON",
        "PRN",
        "AUX",
        "NUL",
        *(f"COM{i}" for i in range(1, 10)),
        *(f"LPT{i}" for i in range(1, 10)),
    }
)


class PathSecurityError(AppError):
    """Raised when a path violates filesystem boundary or safety rules."""

    def __init__(self, error_code: str, message: str) -> None:
        super().__init__(error_code=error_code, message=message, status_code=400)


def _has_reparse_point(path: Path) -> bool:
    """Return True if path is a symlink or Windows NTFS reparse point/junction."""
    try:
        if path.is_symlink():
            return True
        st = os.lstat(path)
        attrs = getattr(st, "st_file_attributes", 0)
        return bool(attrs & FILE_ATTRIBUTE_REPARSE_POINT)
    except OSError:
        return True


def _check_windows_drive_not_remote(path: Path) -> None:
    """Reject Windows mapped network drives (DRIVE_REMOTE) where Win32 API is available."""
    if os.name != "nt":
        return
    drive = path.drive
    if not drive:
        return
    if drive.startswith("\\\\") or drive.startswith("//"):
        raise PathSecurityError(
            "NETWORK_PATH_REJECTED",
            "Network/UNC evidence paths are not permitted.",
        )
    try:
        root_drive = f"{drive}\\"
        drive_type = ctypes.windll.kernel32.GetDriveTypeW(root_drive)  # type: ignore[attr-defined]
        if drive_type == DRIVE_REMOTE:
            raise PathSecurityError(
                "REMOTE_DRIVE_REJECTED",
                "Remote network drives are not permitted for evidence storage.",
            )
    except PathSecurityError:
        raise
    except Exception:
        # Non-critical fallback if kernel32 call unavailable; UNC checks above still enforce.
        return


def _validate_raw_path_syntax(raw_path: str) -> None:
    if not raw_path or not raw_path.strip():
        raise ValidationAppError("Evidence path cannot be empty.")
    if "\x00" in raw_path:
        raise PathSecurityError("INVALID_PATH_NULL_BYTE", "Path contains invalid null bytes.")
    stripped = raw_path.strip()
    if stripped.startswith("\\\\") or stripped.startswith("//"):
        raise PathSecurityError(
            "NETWORK_OR_DEVICE_PATH_REJECTED",
            "UNC network paths and Windows device namespaces are not permitted.",
        )

    # Check NTFS Alternate Data Streams (any ':' outside Windows drive prefix e.g. C:\).
    check_ads = stripped[2:] if len(stripped) >= 2 and stripped[1] == ":" else stripped
    if ":" in check_ads:
        raise PathSecurityError(
            "ADS_PATH_REJECTED",
            "Alternate data stream syntax is not permitted.",
        )

    # Reject explicit '..' traversal segments before any resolution.
    parts = PurePath(stripped).parts
    if ".." in parts:
        raise PathSecurityError(
            "PATH_TRAVERSAL_REJECTED",
            "Relative traversal segments ('..') are not permitted.",
        )
    for part in parts:
        stem = part.split(".")[0].upper()
        if stem in WINDOWS_RESERVED_NAMES:
            raise PathSecurityError(
                "RESERVED_DEVICE_NAME",
                "Reserved operating-system device names are not permitted.",
            )


def _walk_and_verify_no_reparse(root: Path) -> None:
    """Verify neither the folder nor any parent segment is a symlink or NTFS junction."""
    current = Path(root.anchor) if root.anchor else Path("/")
    for part in root.parts:
        if part == root.anchor:
            continue
        current = current / part
        if _has_reparse_point(current):
            raise PathSecurityError(
                "REPARSE_OR_SYMLINK_REJECTED",
                "Symlinks and Windows NTFS junctions/reparse points are not permitted.",
            )


def validate_evidence_root_folder(raw_folder_path: str) -> Path:
    """Validate and resolve an existing local directory for read-only evidence intake."""
    _validate_raw_path_syntax(raw_folder_path)
    candidate = Path(raw_folder_path.strip())
    if not candidate.is_absolute():
        raise PathSecurityError(
            "RELATIVE_ROOT_REJECTED",
            "Evidence folder path must be an absolute local path.",
        )

    _check_windows_drive_not_remote(candidate)

    if not candidate.exists():
        raise PathSecurityError(
            "EVIDENCE_FOLDER_NOT_FOUND",
            "Selected evidence folder does not exist. CyberInvest AI never auto-creates folders.",
        )

    _walk_and_verify_no_reparse(candidate)

    try:
        st = os.lstat(candidate)
    except PermissionError as exc:
        raise PathSecurityError(
            "EVIDENCE_FOLDER_PERMISSION_DENIED",
            "Insufficient permissions to read the selected evidence folder.",
        ) from exc
    except OSError as exc:
        raise PathSecurityError(
            "EVIDENCE_FOLDER_UNREADABLE",
            "Selected evidence folder could not be inspected.",
        ) from exc

    if not stat.S_ISDIR(st.st_mode):
        raise PathSecurityError(
            "NOT_A_DIRECTORY",
            "Selected evidence path must be an existing directory.",
        )

    resolved = candidate.resolve(strict=True)
    _walk_and_verify_no_reparse(resolved)
    return resolved


def validate_relative_entry_within_root(
    approved_root: Path, relative_path: str
) -> Path:
    """Resolve a stored relative path strictly inside approved_root with reparse checks."""
    if not relative_path or "\x00" in relative_path:
        raise PathSecurityError("INVALID_RELATIVE_PATH", "Invalid relative evidence path.")
    rel = Path(relative_path)
    if rel.is_absolute() or ".." in rel.parts:
        raise PathSecurityError(
            "PATH_TRAVERSAL_REJECTED",
            "Evidence entry escapes assigned root boundary.",
        )
    for part in rel.parts:
        stem = part.split(".")[0].upper()
        if stem in WINDOWS_RESERVED_NAMES:
            raise PathSecurityError(
                "RESERVED_DEVICE_NAME",
                "Reserved operating-system device names are not permitted.",
            )

    resolved_root = approved_root.resolve(strict=True)
    _walk_and_verify_no_reparse(resolved_root)

    current = resolved_root
    for part in rel.parts:
        current = current / part
        if not current.exists():
            raise FileNotFoundError("Evidence file is missing from assigned folder.")
        if _has_reparse_point(current):
            raise PathSecurityError(
                "REPARSE_OR_SYMLINK_REJECTED",
                "Symlinks and Windows junctions inside evidence folders are rejected.",
            )

    resolved_target = current.resolve(strict=True)
    if not resolved_target.is_relative_to(resolved_root):
        raise PathSecurityError(
            "BOUNDARY_ESCAPE_REJECTED",
            "Resolved evidence target escapes assigned directory.",
        )
    return resolved_target
