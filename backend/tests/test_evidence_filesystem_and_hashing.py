"""Tests for filesystem boundary validation, symlink/junction escapes, SHA-256, and file types."""

from __future__ import annotations

import io
import os
import subprocess
import zipfile
from pathlib import Path

import pytest

from app.evidence.file_type_detector import detect_file_type
from app.evidence.filesystem_guard import (
    PathSecurityError,
    validate_evidence_root_folder,
    validate_relative_entry_within_root,
)
from app.evidence.hashing import HashSizeLimitError, compute_sha256_streaming
from app.schemas.evidence import EvidenceCategory, SignatureStatus


def test_filesystem_guard_rejects_traversal_network_ads_and_missing(tmp_path: Path) -> None:
    missing = tmp_path / "does_not_exist"
    with pytest.raises(PathSecurityError, match="does not exist"):
        validate_evidence_root_folder(str(missing))

    file_not_dir = tmp_path / "single.txt"
    file_not_dir.write_text("hi", encoding="utf-8")
    with pytest.raises(PathSecurityError, match="existing directory"):
        validate_evidence_root_folder(str(file_not_dir))

    for bad in (
        r"\\evil-server\share\evidence",
        r"C:\cases\..\windows\system32",
        "relative/folder/path",
        str(tmp_path) + "\x00bad",
        str(tmp_path / "CON"),
        str(tmp_path / "file.txt:hidden_stream"),
    ):
        with pytest.raises(PathSecurityError):
            validate_evidence_root_folder(bad)

    ev_root = tmp_path / "valid_root"
    ev_root.mkdir()
    resolved = validate_evidence_root_folder(str(ev_root))
    assert resolved == ev_root.resolve()

    with pytest.raises(PathSecurityError):
        validate_relative_entry_within_root(resolved, "../outside.txt")


def test_filesystem_guard_blocks_symlinks_and_windows_junctions(tmp_path: Path) -> None:
    outside = tmp_path / "outside_secret"
    outside.mkdir()
    (outside / "secret.txt").write_text("secret", encoding="utf-8")

    ev_root = tmp_path / "evidence_root"
    ev_root.mkdir()

    # Windows NTFS directory junction test (mklink /J) when running on Windows.
    if os.name == "nt":
        junction_path = ev_root / "junction_escape"
        proc = subprocess.run(
            ["cmd", "/c", "mklink", "/J", str(junction_path), str(outside)],
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode == 0 and junction_path.exists():
            with pytest.raises(PathSecurityError, match="junction|reparse|Symlinks"):
                validate_relative_entry_within_root(ev_root, "junction_escape/secret.txt")

    # Symlink escape check (gracefully skipped only if OS denies symlink privilege).
    sym_path = ev_root / "sym_escape"
    try:
        os.symlink(outside, sym_path, target_is_directory=True)
    except (OSError, NotImplementedError):
        pass
    else:
        with pytest.raises(PathSecurityError):
            validate_relative_entry_within_root(ev_root, "sym_escape/secret.txt")


def test_sha256_known_vectors_empty_streaming_and_limits() -> None:
    # NIST known vector for empty input
    empty_res = compute_sha256_streaming(io.BytesIO(b""))
    expected_empty = "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
    assert empty_res.digest_hex == expected_empty
    assert empty_res.total_bytes == 0

    # NIST known vector for "abc"
    abc_res = compute_sha256_streaming(io.BytesIO(b"abc"), chunk_size=1)
    assert abc_res.digest_hex == "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
    assert abc_res.total_bytes == 3

    with pytest.raises(HashSizeLimitError):
        compute_sha256_streaming(io.BytesIO(b"0123456789"), chunk_size=4, max_bytes=5)


def test_file_type_detector_categories_and_signature_mismatches() -> None:
    # Valid CSV & TEXT
    csv_res = detect_file_type(io.BytesIO(b"a,b,c\n1,2,3\n"), filename="cdr_log.csv", file_size=12)
    assert csv_res.detected_category == EvidenceCategory.CSV
    assert csv_res.signature_status == SignatureStatus.MATCH

    txt_res = detect_file_type(io.BytesIO(b"plain log line\n"), filename="notes.txt", file_size=15)
    assert txt_res.detected_category == EvidenceCategory.TEXT
    assert txt_res.signature_status == SignatureStatus.MATCH

    # Valid XLSX container (minimal OOXML zip)
    xlsx_buf = io.BytesIO()
    with zipfile.ZipFile(xlsx_buf, "w") as zf:
        zf.writestr("[Content_Types].xml", "<Types/>")
        zf.writestr("xl/workbook.xml", "<workbook/>")
    xlsx_bytes = xlsx_buf.getvalue()
    xlsx_res = detect_file_type(
        io.BytesIO(xlsx_bytes), filename="bank_stmt.xlsx", file_size=len(xlsx_bytes)
    )
    assert xlsx_res.detected_category == EvidenceCategory.XLSX
    assert xlsx_res.signature_status == SignatureStatus.MATCH

    # Valid OLE2 XLS magic
    xls_bytes = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 64
    xls_res = detect_file_type(
        io.BytesIO(xls_bytes), filename="legacy.xls", file_size=len(xls_bytes)
    )
    assert xls_res.detected_category == EvidenceCategory.XLS
    assert xls_res.signature_status == SignatureStatus.MATCH

    # PDF with font dictionary vs image-only PDF
    pdf_text = b"%PDF-1.4\n1 0 obj << /Type /Font >> endobj\n%%EOF"
    pdf_t_res = detect_file_type(io.BytesIO(pdf_text), filename="doc.pdf", file_size=len(pdf_text))
    assert pdf_t_res.detected_category == EvidenceCategory.PDF
    assert pdf_t_res.pdf_text_capability == "LIKELY_TEXT_BASED"

    pdf_img = b"%PDF-1.4\n1 0 obj << /Subtype /Image >> endobj\n%%EOF"
    pdf_i_res = detect_file_type(io.BytesIO(pdf_img), filename="scan.pdf", file_size=len(pdf_img))
    assert pdf_i_res.detected_category == EvidenceCategory.PDF
    assert pdf_i_res.pdf_text_capability == "LIKELY_SCANNED_OR_IMAGE"

    # PNG image
    png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
    png_res = detect_file_type(io.BytesIO(png), filename="photo.png", file_size=len(png))
    assert png_res.detected_category == EvidenceCategory.IMAGE
    assert png_res.signature_status == SignatureStatus.MATCH

    # Unsupported & Extension/Signature mismatch
    unsup = detect_file_type(io.BytesIO(b"MZ\x90\x00"), filename="tool.exe", file_size=4)
    assert unsup.detected_category == EvidenceCategory.UNSUPPORTED

    spoofed = detect_file_type(io.BytesIO(b"MZ\x90\x00" * 10), filename="fake.xlsx", file_size=40)
    assert spoofed.signature_status == SignatureStatus.MISMATCH
    assert spoofed.detected_category == EvidenceCategory.UNSUPPORTED
