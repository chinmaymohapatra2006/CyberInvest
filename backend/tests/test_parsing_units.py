"""Unit tests for Prompt 6 readers, safety bounds, normalization, mapping, and validation."""

from __future__ import annotations

import io
import zipfile
from datetime import UTC, datetime
from decimal import Decimal

import openpyxl
import pytest
from pypdf import PdfWriter

from app.parsing.column_mapping import detect_headers_and_suggest_mapping
from app.parsing.contracts import (
    FormatParseError,
    FormatRequiresOcrError,
    ParseCancelledError,
    ParserLimits,
    PdfPageText,
    TabularRow,
    ValidationOutcome,
)
from app.parsing.extractors import (
    extract_bank_from_row,
    extract_caf_from_pdf,
    extract_cdr_from_row,
    extract_ipdr_from_row,
)
from app.parsing.format_validation import validate_format_before_parse
from app.parsing.normalization import (
    clean_identifier,
    normalize_datetime,
    normalize_decimal_amount,
    normalize_ip,
    normalize_phone,
)
from app.parsing.readers import (
    CsvFormatReader,
    PdfTextFormatReader,
    TextFormatReader,
    XlsFormatReader,
    XlsxFormatReader,
)
from app.parsing.registry import ParserRegistry
from app.schemas.evidence import EvidenceCategory, EvidenceClassification, SignatureStatus


def test_format_validation_blocks_zip_bombs_zip_slip_ocr_and_mismatches() -> None:
    limits = ParserLimits(max_xlsx_uncompressed_bytes=10_000, max_xlsx_compression_ratio=20)

    # Normal uncompressed size exceeding limit
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("xl/sheet1.xml", "A" * 20_000)
    with pytest.raises(FormatParseError, match="uncompressed"):
        validate_format_before_parse(
            buf,
            category=EvidenceCategory.XLSX,
            signature_status=SignatureStatus.MATCH,
            file_size_bytes=len(buf.getvalue()),
            max_file_size_bytes=10_000_000,
            limits=limits,
        )

    # Zip-slip archive path check
    slip_buf = io.BytesIO()
    with zipfile.ZipFile(slip_buf, "w") as zf:
        zf.writestr("../../evil.xml", "<x/>")
    with pytest.raises(FormatParseError, match="zip-slip"):
        validate_format_before_parse(
            slip_buf,
            category=EvidenceCategory.XLSX,
            signature_status=SignatureStatus.MATCH,
            file_size_bytes=len(slip_buf.getvalue()),
            max_file_size_bytes=10_000_000,
            limits=limits,
        )

    # Image always triggers OCR_REQUIRED without fabricating output
    with pytest.raises(FormatRequiresOcrError):
        validate_format_before_parse(
            io.BytesIO(b"\x89PNG\r\n\x1a\n"),
            category=EvidenceCategory.IMAGE,
            signature_status=SignatureStatus.MATCH,
            file_size_bytes=8,
            max_file_size_bytes=10_000_000,
            limits=limits,
        )

    # Signature mismatch on binary container blocked
    with pytest.raises(FormatParseError, match="signature"):
        validate_format_before_parse(
            io.BytesIO(b"MZ_NOT_XLSX"),
            category=EvidenceCategory.XLSX,
            signature_status=SignatureStatus.MISMATCH,
            file_size_bytes=11,
            max_file_size_bytes=10_000_000,
            limits=limits,
        )


def test_csv_xlsx_xls_pdf_and_text_readers() -> None:
    limits = ParserLimits(max_rows=50, max_columns=20)

    # CSV UTF-8 BOM + limit enforcement + cancellation
    csv_bytes = "\ufeffa_party,b_party\n9876543210,9123456780\n".encode()
    rows = list(CsvFormatReader().iter_rows(io.BytesIO(csv_bytes), limits=limits))
    assert rows[0] == TabularRow(row_number=1, cells=("a_party", "b_party"))
    assert rows[1] == TabularRow(row_number=2, cells=("9876543210", "9123456780"))

    large_cancel_csv = ("a_party,b_party\n" + ("9876543210,9123456780\n" * 600)).encode("utf-8")
    with pytest.raises(ParseCancelledError):
        list(
            CsvFormatReader().iter_rows(
                io.BytesIO(large_cancel_csv),
                limits=ParserLimits(max_rows=1000, max_columns=20),
                cancel_check=lambda: True,
            )
        )

    wide_csv = (",".join([f"c{i}" for i in range(25)]) + "\n").encode("utf-8")
    with pytest.raises(FormatParseError, match="exceeds limit"):
        list(CsvFormatReader().iter_rows(io.BytesIO(wide_csv), limits=limits))

    # XLSX reads literal values with data_only=True without evaluating injected formulas
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["calling_number", "called_number"])
    ws.append(["9876543210", "=CMD|' /C calc'!A0"])
    xlsx_stream = io.BytesIO()
    wb.save(xlsx_stream)
    xlsx_stream.seek(0)
    xrows = list(XlsxFormatReader().iter_rows(xlsx_stream, limits=limits))
    assert xrows[1].cells[0] == "9876543210"
    assert xrows[1].cells[1] == ""

    # Malformed XLS rejected safely
    with pytest.raises(FormatParseError, match="XLS"):
        list(XlsFormatReader().iter_rows(io.BytesIO(b"not-a-biff-workbook"), limits=limits))

    # Blank/scanned PDF raises FormatRequiresOcrError without invoking OCR
    writer = PdfWriter()
    writer.add_blank_page(width=200, height=200)
    blank_pdf = io.BytesIO()
    writer.write(blank_pdf)
    blank_pdf.seek(0)
    with pytest.raises(FormatRequiresOcrError):
        list(PdfTextFormatReader().iter_pages(blank_pdf))

    # Plain text reader yields 1-based line numbers
    txt_lines = list(
        TextFormatReader().iter_lines(io.BytesIO(b"line one\nline two\n"), limits=limits)
    )
    assert [(line.line_number, line.text) for line in txt_lines] == [
        (1, "line one"),
        (2, "line two"),
    ]


def test_normalization_rules_preserve_provenance_and_avoid_guessing() -> None:
    # Phone normalization without inventing country codes
    p1 = normalize_phone("+91 98765-43210")
    assert p1.valid and p1.normalized == "+919876543210" and p1.raw == "+91 98765-43210"
    p_local = normalize_phone("09876543210")
    assert p_local.valid and p_local.normalized == "09876543210"
    p_bad = normalize_phone("unknown-ext")
    assert not p_bad.valid and p_bad.normalized is None

    # Dates & ambiguity detection
    dt_iso = normalize_datetime("2026-03-14 15:30:00")
    assert dt_iso.normalized_utc == datetime(2026, 3, 14, 15, 30, tzinfo=UTC)
    dt_unambig = normalize_datetime("25/02/2026 09:15:00")
    assert not dt_unambig.ambiguous
    assert dt_unambig.normalized_utc == datetime(2026, 2, 25, 9, 15, tzinfo=UTC)
    dt_ambig = normalize_datetime("05/06/2026 09:15:00")
    assert dt_ambig.ambiguous and dt_ambig.normalized_utc is None

    # IP validation & public/private scope
    ip_priv = normalize_ip("192.168.10.5")
    assert ip_priv.valid and ip_priv.scope == "PRIVATE"
    ip_pub = normalize_ip("8.8.4.4")
    assert ip_pub.valid and ip_pub.scope == "PUBLIC"
    ip_v6 = normalize_ip("2001:0db8::1")
    assert ip_v6.valid and ip_v6.normalized == "2001:db8::1"
    ip_bad = normalize_ip("999.999.1.1")
    assert not ip_bad.valid

    # Decimal arithmetic (no float) & leading-zero identifiers
    d_cr = normalize_decimal_amount("INR 1,250.75 CR")
    assert d_cr.valid and d_cr.value == Decimal("1250.75") and d_cr.dr_cr_hint == "CR"
    d_paren = normalize_decimal_amount("(400.50)")
    assert d_paren.valid and d_paren.value == Decimal("-400.50")
    assert clean_identifier("000089123400") == "000089123400"


def test_column_mapping_preamble_detection_and_extractors() -> None:
    # Telecom preamble rows skipped cleanly before CDR header
    preamble_rows = [
        TabularRow(1, ("TELCO CDR EXPORT", "CONFIDENTIAL")),
        TabularRow(2, ("Generated Date: 2026-02-01",)),
        TabularRow(3, ("A_PARTY", "B_PARTY", "CALL_DATE", "CALL_TIME", "DUR", "CUSTOM_COL")),
        TabularRow(4, ("9876543210", "9123456789", "2026-02-01", "10:15:00", "45", "val_x")),
        TabularRow(5, ("", "9123456789", "2026-02-01", "10:20:00", "-3", "bad_dur")),
    ]
    suggestion = detect_headers_and_suggest_mapping(
        preamble_rows, category=EvidenceClassification.CDR
    )
    assert suggestion.header_row_index == 3
    assert suggestion.suggested_mappings["calling_number"] == "A_PARTY"
    assert suggestion.suggested_mappings["called_number"] == "B_PARTY"

    headers = suggestion.detected_headers
    cdr_ok = extract_cdr_from_row(
        preamble_rows[3], headers=headers, column_map=suggestion.suggested_mappings
    )
    cdr_bad = extract_cdr_from_row(
        preamble_rows[4], headers=headers, column_map=suggestion.suggested_mappings
    )
    assert cdr_ok is not None and cdr_ok.outcome == ValidationOutcome.ACCEPTED
    assert cdr_ok.source_row_number == 4
    assert cdr_ok.extra_fields == {"CUSTOM_COL": "val_x"}
    assert cdr_bad is not None and cdr_bad.outcome == ValidationOutcome.REJECTED
    assert cdr_bad.validation_rule == "CDR_DURATION_NON_NEGATIVE"

    # IPDR port validation & private/public classification
    ipdr_rows = [
        TabularRow(1, ("src_ip", "dst_ip", "src_port", "dst_port", "protocol", "start_time")),
        TabularRow(2, ("10.1.2.3", "8.8.8.8", "54321", "443", "TCP", "2026-02-01 10:00:00")),
        TabularRow(3, ("10.1.2.3", "8.8.8.8", "70000", "443", "TCP", "2026-02-01 10:00:00")),
    ]
    ipdr_map = detect_headers_and_suggest_mapping(
        ipdr_rows, category=EvidenceClassification.IPDR
    )
    ipdr_ok = extract_ipdr_from_row(
        ipdr_rows[1], headers=ipdr_map.detected_headers, column_map=ipdr_map.suggested_mappings
    )
    ipdr_bad = extract_ipdr_from_row(
        ipdr_rows[2], headers=ipdr_map.detected_headers, column_map=ipdr_map.suggested_mappings
    )
    assert ipdr_ok is not None and ipdr_ok.outcome == ValidationOutcome.ACCEPTED
    assert ipdr_ok.normalized_fields["source_ip_scope"] == "PRIVATE"
    assert ipdr_bad is not None and ipdr_bad.outcome == ValidationOutcome.REJECTED
    assert ipdr_bad.validation_rule == "IPDR_PORT_RANGE"

    # CAF PDF text extraction preserves leading zeros & page reference
    caf_pdf_out = extract_caf_from_pdf(
        PdfPageText(
            page_number=2,
            text=(
                "Subscriber Name: A. Sharma\n"
                "Mobile Number: 9811122233\n"
                "ICCID: 00899100012345"
            ),
        )
    )
    assert len(caf_pdf_out) == 1
    assert caf_pdf_out[0].source_page_number == 2
    assert caf_pdf_out[0].normalized_fields["iccid"] == "00899100012345"

    # Bank single amount column without DR/CR flagged NEEDS_REVIEW (never guessed)
    bank_rows = [
        TabularRow(1, ("txn_date", "narration", "amount", "balance")),
        TabularRow(2, ("2026-02-03", "UPI/REF123", "1500.00", "45000.00")),
    ]
    bank_map = detect_headers_and_suggest_mapping(
        bank_rows, category=EvidenceClassification.BANK
    )
    assert "dr_cr_interpretation" in bank_map.ambiguous_fields
    bank_out = extract_bank_from_row(
        bank_rows[1], headers=bank_map.detected_headers, column_map=bank_map.suggested_mappings
    )
    assert bank_out is not None and bank_out.outcome == ValidationOutcome.NEEDS_REVIEW
    assert bank_out.validation_rule == "BANK_DR_CR_AMBIGUOUS"

    # ParserRegistry routing
    binding = ParserRegistry().select_parser(
        file_category=EvidenceCategory.CSV, classification=EvidenceClassification.CDR
    )
    assert binding.parser_name == "csv_cdr_parser"
