# OCR Language Support & Known Limitations (`OCR_LANGUAGE_SUPPORT.md`)

## Supported Language Configurations
- `eng`: English (`eng.traineddata`)
- `tam`: Tamil / தமிழ் (`tam.traineddata`)
- `eng+tam`: Mixed English primary + Tamil (`eng.traineddata` + `tam.traineddata`)
- `tam+eng`: Mixed Tamil primary + English (`tam.traineddata` + `eng.traineddata`)

## Supported Evidence Formats
- **Scanned PDFs**: Rendered one page at a time up to `ocr_max_pdf_pages` (`200`) at bounded DPI (`200`).
- **Raster Images**: `.png`, `.jpg`, `.jpeg`, `.tif`, `.tiff`.
- Unsupported image extensions (e.g., `.gif`, `.bmp`, `.webp`) and structured tables/text files are explicitly rejected from OCR execution without fabricating output.

## Observed Host Status Note
- On this development workstation, Tesseract `5.5.3.20260724` had **`eng` and `osd` installed**, while **`tam` (`tam.traineddata`) was absent**. The application detects and surfaces this clearly rather than substituting English when Tamil is requested.

## Known Recognition Limitations
- **Handwriting**: Standard printed Tesseract LSTM models do not reliably recognize cursive or handwritten notes. Handwriting recognition is NOT claimed.
- **Low-Resolution & Compression Artifacts**: Heavy JPEG compression or scans below 150 DPI degrade character segmentation, especially Tamil vowel markers/diacritics.
- **Skewed Pages, Rubber Stamps & Overlays**: Stamps, signatures, and tilted scans may overlap characters and depress confidence scores.
- **Dense Financial Tables**: Multi-column bank tables without clear gridlines may produce merged reading-order lines requiring IO inspection.
- **Poor Lighting & Faded Ink**: Thermal receipts and faded carbon copies require optional contrast/binarization and manual IO verification.
- **Mixed Script Switching**: Tight inline switching between Tamil and Latin tokens remains prone to script-boundary confusion.
