"""Optional, non-destructive image preprocessing on temporary working copies only."""

from __future__ import annotations

from PIL import Image, ImageFilter, ImageOps

from app.ocr.contracts import PreprocessingOptions


def preprocess_working_image(
    source_img: Image.Image,
    options: PreprocessingOptions,
) -> tuple[Image.Image, list[str]]:
    """Apply requested safe transformations to a copy; original file is untouched."""
    img = source_img.copy()
    applied: list[str] = []

    if options.rotate_degrees in (90, 180, 270):
        # Negative angle rotates clockwise matching standard UI expectations.
        img = img.rotate(-options.rotate_degrees, expand=True)
        applied.append(f"rotate_{options.rotate_degrees}")

    if options.grayscale or options.auto_contrast or options.denoise or options.binarize:
        if img.mode != "L":
            img = img.convert("L")
            applied.append("grayscale")
    elif img.mode not in {"RGB", "L"}:
        img = img.convert("RGB")

    if options.auto_contrast:
        img = ImageOps.autocontrast(img, cutoff=1)
        applied.append("auto_contrast")

    if options.denoise:
        img = img.filter(ImageFilter.MedianFilter(size=3))
        applied.append("median_denoise")

    if options.binarize:
        # Mild fixed luminance thresholding preserves thin Tamil diacritics better than harsh crop.
        img = img.point(lambda p: 255 if p > 155 else 0, mode="1").convert("L")
        applied.append("threshold_binarize")

    return img, applied
