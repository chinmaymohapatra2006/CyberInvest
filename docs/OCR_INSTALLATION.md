# Local OCR Installation & Offline Configuration (`OCR_INSTALLATION.md`)

## Prerequisites (Offline Windows Deployment)
1. **Tesseract Binary**: Install Tesseract OCR (`>= 5.x`) locally, typically to `C:\Program Files\Tesseract-OCR\tesseract.exe`.
2. **Language Data (`tessdata`)**: Copy verified `.traineddata` language files offline into the `tessdata` directory (`C:\Program Files\Tesseract-OCR\tessdata\` or a configured `CYBERINVEST_OCR_TESSDATA_DIR`):
   - `eng.traineddata` (English)
   - `tam.traineddata` (Tamil / தமிழ்)
   - `osd.traineddata` (Orientation and script detection metadata)
3. **Python Dependencies**: Installed and pinned in `backend/pyproject.toml` (`pytesseract>=0.3.13,<0.4.0`, `Pillow>=12.1.0,<13.0.0`, `PyMuPDF>=1.27.0,<2.0.0`).

## Environment Variables (`CYBERINVEST_OCR_*`)
- `CYBERINVEST_OCR_ENABLED=true`
- `CYBERINVEST_OCR_ENGINE=tesseract`
- `CYBERINVEST_OCR_TESSERACT_CMD=` (optional explicit binary path; auto-detected if unset)
- `CYBERINVEST_OCR_TESSDATA_DIR=` (optional explicit tessdata path passed per invocation without mutating system environment variables)
- `CYBERINVEST_OCR_DEFAULT_LANGUAGES=eng`
- `CYBERINVEST_OCR_LOW_CONFIDENCE_THRESHOLD=65.0`
- `CYBERINVEST_OCR_PDF_RENDER_DPI=200`
- `CYBERINVEST_OCR_MAX_PDF_PAGES=200`
- `CYBERINVEST_OCR_MAX_IMAGE_PIXELS=40000000`
- `CYBERINVEST_OCR_PAGE_TIMEOUT_SECONDS=30`
- `CYBERINVEST_OCR_MAX_CONCURRENT_JOBS=1`
- `CYBERINVEST_OCR_TEMP_DIR=` (optional dedicated restricted working temp root)

## Missing Language Pack Behavior
CyberInvest AI checks `pytesseract.get_languages()` before starting any OCR job and never attempts online downloads or silent fallback to another language. If `tam` is requested while `tam.traineddata` is absent, the backend rejects the job (`422`) and the UI highlights `[MISSING PACK]` alongside local installation guidance.
