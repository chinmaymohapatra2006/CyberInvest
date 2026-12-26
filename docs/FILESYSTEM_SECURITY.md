# Filesystem Security (`app/evidence/filesystem_guard.py`, `safe_file_access.py`)

## Enforced Path Controls

1. **Syntax & Namespace Validation:** Rejects empty paths, null bytes, relative root paths, `..` traversal segments, UNC/network paths (`\\server\share`), Windows remote mapped drives (`DRIVE_REMOTE`), device paths (`\\.\`), NTFS Alternate Data Streams (`:stream`), and reserved Windows device names (`CON`, `PRN`, `AUX`, `NUL`, `COM1..9`, `LPT1..9`).
2. **Symlink & Windows Junction Protection:** Walks every path component from root down rejecting symlinks (`is_symlink`) and Windows NTFS reparse points (`FILE_ATTRIBUTE_REPARSE_POINT`).
3. **Directory-Boundary Verification:** Confirms `resolved_target.is_relative_to(resolved_root)` and revalidates before every file open.
4. **Read-Only & TOCTOU Hardening:** `SafeFileAccessService.open_readonly()` opens descriptors strictly with `O_RDONLY | O_BINARY | O_NOFOLLOW` (where available), checks `stat.S_ISREG` before and after `os.open`, and compares `st_dev`/`st_ino` between `lstat` and `fstat`.

## Documented Limitations

- On Windows, user-space `lstat` + `fstat` checks reduce TOCTOU exposure but cannot prevent a separate local OS Administrator process from modifying files on disk outside CyberInvest AI.
- Read-only opening by CyberInvest AI does not apply OS-level NTFS ACL write-locks onto external evidence drives.
