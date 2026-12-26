# Local OCR Security Controls (`OCR_SECURITY.md`)

## Threat Mitigations
1. **Original Evidence Preservation & SHA-256 Baseline Check**: Source files are read strictly via `SafeFileAccessService.open_readonly` (`O_RDONLY`, symlink/junction/traversal/ADS blocked). Before queuing and retrying OCR, `IntegrityVerificationService` verifies SHA-256 against the intake baseline (`409 EVIDENCE_INTEGRITY_MISMATCH` on mismatch). Original files are never overwritten, re-encoded, or written into evidence directories.
2. **Untrusted Image & PDF Resource Bounds**:
   - `load_safe_image` temporarily bounds `PIL.Image.MAX_IMAGE_PIXELS` inside a `try/finally` block, calls `probe.verify()`, blocks `DecompressionBombError`, blocks pixel totals > `ocr_max_image_pixels` (40M pixels), and blocks signature mismatches.
   - `iter_pdf_page_images` rejects encrypted/corrupt PDFs, limits page counts (`ocr_max_pdf_pages = 200`), and streams one page pixmap at a time to bound RAM usage.
   - Each page recognition call enforces `ocr_page_timeout_seconds` (`30s`) and concurrency is limited (`ocr_max_concurrent_jobs = 1`).
3. **Restricted Temporary Workspace Cleanup**: Working copies are saved as `page_NNNNN.png` inside `OcrTempWorkspace` (`0o700`), unlinked immediately after each page finishes, and purged deterministically on context exit.
4. **Access Control & Case Isolation**:
   - Endpoints require IO role + active unlocked session + `Permission.EVIDENCE_PROCESS` (`ADMIN` receives `403`, foreign IOs receive uniform `404`).
   - Database tables enforce composite foreign keys `(job_id, case_id)` and `(evidence_file_id, case_id)`.
5. **Audit & Log Redaction**: `OCR_INITIATED`, `OCR_CONFIRMED`, `OCR_JOB_STARTED`, `OCR_JOB_COMPLETED`, `OCR_JOB_FAILED`, `OCR_JOB_CANCELLED`, `OCR_PAGE_FAILED`, `OCR_LOW_CONFIDENCE_DETECTED`, `OCR_PAGE_REVIEWED`, `OCR_PAGE_ACCEPTED`, `OCR_PAGE_REJECTED`, and `OCR_REVIEWED_VERSION_CREATED` log actor, case, file, job, page number, and score metadata only—never extracted document text.

## Residual Risks
- Local native libraries (`libmupdf` via PyMuPDF and `libtesseract` C++ core) parse untrusted binary streams in-process / child subprocess; memory-safety bugs in upstream native binaries remain a residual risk mitigated by strict pixel/page/timeout caps and keeping dependencies updated.
- No guarantee of zero vulnerabilities is claimed.
