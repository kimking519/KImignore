"""Offline local OCR engine powered by RapidOCR (ONNX Runtime) + HSV highlighter detection."""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

logger = logging.getLogger(__name__)


@dataclass
class OCRResult:
    full_text: str
    highlight_text: str
    line_count: int
    elapsed_ms: int


class LocalOCREngine:
    """Lazy-loaded CPU ONNX OCR engine with eBook highlighter region detection."""

    def __init__(self) -> None:
        self._engine = None

    def _get_engine(self):
        if self._engine is None:
            from rapidocr_onnxruntime import RapidOCR

            logger.info("Initializing RapidOCR (ONNX Runtime) engine...")
            self._engine = RapidOCR()
        return self._engine

    @staticmethod
    def _load_image_unicode(image_path: Path) -> np.ndarray:
        """Read image safely even when path contains non-ASCII characters on Windows."""
        raw = np.fromfile(str(image_path), dtype=np.uint8)
        img = cv2.imdecode(raw, cv2.IMREAD_COLOR)
        if img is None:
            raise ValueError(f"Failed to decode image: {image_path}")
        return img

    @staticmethod
    def _compute_highlight_mask(img_bgr: np.ndarray) -> np.ndarray:
        """Detect pastel/vivid eBook highlighter bands (yellow, green, blue, pink, orange)."""
        hsv = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2HSV)
        # Highlighter background typically has noticeable saturation and bright value
        # (excludes pure white/gray paper and dark text ink).
        sat = hsv[:, :, 1]
        val = hsv[:, :, 2]
        mask = (sat >= 42) & (val >= 155)
        return mask

    @staticmethod
    def _box_is_highlighted(
        box_points: list[list[float]],
        highlight_mask: np.ndarray,
        img_gray: np.ndarray,
    ) -> bool:
        pts = np.array(box_points, dtype=np.int32)
        h, w = highlight_mask.shape
        x1 = max(0, int(pts[:, 0].min()))
        y1 = max(0, int(pts[:, 1].min()))
        x2 = min(w, int(pts[:, 0].max()))
        y2 = min(h, int(pts[:, 1].max()))
        if x2 <= x1 or y2 <= y1:
            return False

        roi_hl = highlight_mask[y1:y2, x1:x2]
        roi_gray = img_gray[y1:y2, x1:x2]
        # Exclude dark ink pixels so text strokes don't dilute background highlight ratio
        bg_pixels = roi_gray >= 135
        bg_count = int(bg_pixels.sum())
        if bg_count < 10:
            return False
        hl_ratio = float((roi_hl & bg_pixels).sum()) / float(bg_count)
        return hl_ratio >= 0.32

    def extract(self, image_path: Path) -> OCRResult:
        t0 = time.perf_counter()
        img_bgr = self._load_image_unicode(image_path)
        engine = self._get_engine()

        result, _ = engine(img_bgr)
        if not result:
            elapsed = int((time.perf_counter() - t0) * 1000)
            return OCRResult(full_text="", highlight_text="", line_count=0, elapsed_ms=elapsed)

        highlight_mask = self._compute_highlight_mask(img_bgr)
        img_gray = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY)

        lines: list[str] = []
        highlighted_lines: list[str] = []

        for item in result:
            box, text, score = item[0], str(item[1]).strip(), float(item[2])
            if not text or score < 0.45:
                continue
            lines.append(text)
            if self._box_is_highlighted(box, highlight_mask, img_gray):
                highlighted_lines.append(text)

        elapsed = int((time.perf_counter() - t0) * 1000)
        return OCRResult(
            full_text="\n".join(lines),
            highlight_text="\n".join(highlighted_lines),
            line_count=len(lines),
            elapsed_ms=elapsed,
        )
