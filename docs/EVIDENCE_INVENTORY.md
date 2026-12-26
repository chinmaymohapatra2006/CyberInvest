# Evidence Inventory & Type Detection (`app/evidence/inventory.py`, `file_type_detector.py`)

## Supported Categories

Without parsing contents, executing macros, or running OCR, `detect_file_type()` inspects bounded header/footer bytes and ZIP central-directory entries to classify files into:

- `CSV` (`.csv` with verified printable text bytes)
- `XLSX` (OOXML ZIP container with `[Content_Types].xml` and `xl/` entries)
- `XLS` (OLE2 compound binary magic `\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1`)
- `PDF` (`%PDF-` signature + structural `/Font` vs `/Subtype /Image` hint yielding `LIKELY_TEXT_BASED`, `LIKELY_SCANNED_OR_IMAGE`, or `UNKNOWN`)
- `IMAGE` (PNG, JPEG, GIF, BMP, TIFF, WEBP signatures)
- `TEXT` (`.txt`, `.log`, `.json`, `.xml` with verified text bytes)
- `UNSUPPORTED` (all other formats, or spoofed/corrupt files)

Extension vs signature mismatches (e.g., an executable renamed `.xlsx`) are flagged with `signature_status = MISMATCH` and `inventory_status = WARNING`.

## Iterative Scan & Resource Bounds

`FileInventoryService` walks directories iteratively via `collections.deque` (no call-stack recursion) and enforces configurable limits:
- `evidence_max_file_size_bytes` (default 512 MiB)
- `evidence_max_total_scan_bytes` (default 4 GiB)
- `evidence_max_files_per_scan` (default 10,000)
- `evidence_max_recursion_depth` (default 16)
- `evidence_max_scan_duration_seconds` (default 300s)
