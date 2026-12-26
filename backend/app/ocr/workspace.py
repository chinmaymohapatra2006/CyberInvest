"""Restricted temporary working directory with guaranteed deterministic cleanup."""

from __future__ import annotations

import os
import shutil
import tempfile
from pathlib import Path


class OcrTempWorkspace:
    """Context-managed temporary directory isolated for a single OCR job."""

    def __init__(self, *, base_dir: str | None = None) -> None:
        self._base_dir = base_dir
        self._path: Path | None = None

    def __enter__(self) -> OcrTempWorkspace:
        if self._base_dir:
            root = Path(self._base_dir)
            root.mkdir(parents=True, exist_ok=True)
            created = tempfile.mkdtemp(prefix="cyberinvest_ocr_", dir=str(root))
        else:
            created = tempfile.mkdtemp(prefix="cyberinvest_ocr_")
        self._path = Path(created)
        try:
            os.chmod(self._path, 0o700)
        except OSError:
            pass
        return self

    @property
    def root(self) -> Path:
        if self._path is None:
            raise RuntimeError("OcrTempWorkspace must be entered before accessing root.")
        return self._path

    def make_temp_image_path(self, page_index: int) -> Path:
        """Create a safe bounded filename inside the restricted temporary directory."""
        safe_name = f"page_{int(page_index):05d}.png"
        candidate = (self.root / safe_name).resolve()
        if candidate.parent != self.root.resolve():
            raise ValueError("Temporary image path escaped workspace boundary.")
        return candidate

    def cleanup(self) -> None:
        if self._path is not None and self._path.exists():
            shutil.rmtree(self._path, ignore_errors=False)

    def __exit__(self, exc_type: object, exc: object, tb: object) -> None:
        self.cleanup()
