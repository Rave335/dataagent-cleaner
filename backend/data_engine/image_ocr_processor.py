"""OCR image processing engine built on EasyOCR and OpenCV."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from backend.common.logger import get_logger

logger = get_logger("image_ocr_processor")

SUPPORTED_IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".tiff", ".tif", ".bmp", ".webp"}
SUPPORTED_PDF_SUFFIX = ".pdf"

_shared_reader = None  # type: ignore[assignment]


def prewarm_ocr_reader(lang: list[str] | None = None, gpu: bool = False) -> None:
    """Pre-load EasyOCR models at startup to avoid per-request memory spikes."""
    global _shared_reader
    import easyocr
    _shared_reader = easyocr.Reader(lang or ["ch_sim", "en"], gpu=gpu)
    logger.info("EasyOCR reader pre-warmed (lang=%s, gpu=%s)", lang or ["ch_sim", "en"], gpu)


class ImageOCRProcessor:
    """Reads images/PDFs via EasyOCR and returns a DataFrame of extracted text."""

    def __init__(self, lang: list[str] | None = None, gpu: bool = False) -> None:
        self.lang = lang or ["ch_sim", "en"]
        self.gpu = gpu
        self._reader = None

    @property
    def reader(self):
        if self._reader is not None:
            logger.info("Using instance reader")
            return self._reader
        if _shared_reader is not None:
            logger.info("Using shared reader (models pre-warmed)")
            return _shared_reader
        logger.warning("No shared reader available, loading models now")
        import easyocr
        self._reader = easyocr.Reader(self.lang, gpu=self.gpu)
        return self._reader

    @staticmethod
    def _preprocess(image: np.ndarray) -> np.ndarray:
        import cv2

        if len(image.shape) == 2:
            return image

        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
        enhanced = clahe.apply(gray)
        return enhanced

    @staticmethod
    def _load_image(path: str | Path, max_dim: int = 1280) -> np.ndarray:
        import cv2

        path_str = str(path)
        suffix = Path(path_str).suffix.lower()

        if suffix == SUPPORTED_PDF_SUFFIX:
            try:
                from pdf2image import convert_from_path
                images = convert_from_path(path_str, first_page=1, last_page=1)
                if not images:
                    raise ValueError("PDF contains no pages")
                image = cv2.cvtColor(np.array(images[0]), cv2.COLOR_RGB2BGR)
            except ImportError:
                raise ImportError("pdf2image is required to read PDF files. Install with: pip install pdf2image")
        else:
            image = cv2.imread(path_str)

        if image is None:
            raise ValueError(f"Failed to load image: {path_str}")

        h, w = image.shape[:2]
        if max(h, w) > max_dim:
            scale = max_dim / max(h, w)
            new_w, new_h = int(w * scale), int(h * scale)
            image = cv2.resize(image, (new_w, new_h), interpolation=cv2.INTER_AREA)
            logger.info("Resized image from %dx%d to %dx%d", w, h, new_w, new_h)

        return image

    def read_file(self, file_path: str | Path, **kwargs: Any) -> pd.DataFrame:
        path = Path(file_path)
        suffix = path.suffix.lower()
        if suffix not in SUPPORTED_IMAGE_SUFFIXES and suffix != SUPPORTED_PDF_SUFFIX:
            raise ValueError(
                f"Unsupported image format: {suffix}. Supported: {sorted(SUPPORTED_IMAGE_SUFFIXES | {SUPPORTED_PDF_SUFFIX})}"
            )

        logger.info("Loading image for OCR: %s", path)
        image = self._load_image(path)

        logger.info("Running EasyOCR on %s (lang=%s, gpu=%s)", path.name, self.lang, self.gpu)
        detections = self.reader.readtext(image, **kwargs)

        rows: list[dict[str, Any]] = []
        for idx, detection in enumerate(detections):
            bbox, text, confidence = detection
            x_coords = [point[0] for point in bbox]
            y_coords = [point[1] for point in bbox]
            conf_val = float(confidence)
            if conf_val != conf_val:  # NaN check
                conf_val = 0.0
            rows.append({
                "line_index": idx,
                "text": text.strip(),
                "confidence": round(conf_val, 4),
                "x_min": int(min(x_coords)),
                "y_min": int(min(y_coords)),
                "x_max": int(max(x_coords)),
                "y_max": int(max(y_coords)),
            })

        df = pd.DataFrame(rows)
        if df.empty:
            logger.warning("No text detected in image: %s", path)
            return pd.DataFrame(columns=["text"])

        df = self._aggregate_rows(df)
        logger.info("OCR complete: %d text lines extracted from %s", len(df), path.name)
        return df

    def _aggregate_rows(self, df: pd.DataFrame, row_tolerance: int = 10) -> pd.DataFrame:
        """Group OCR detections by row (y-coordinate proximity) into table-like structure."""
        if df.empty:
            return df

        df_sorted = df.sort_values(["y_min", "x_min"]).reset_index(drop=True)
        rows_grouped: list[list[dict[str, Any]]] = []
        current_row: list[dict[str, Any]] = []
        current_y = None

        for _, row_data in df_sorted.iterrows():
            y = row_data["y_min"]
            if current_y is None or abs(y - current_y) <= row_tolerance:
                current_row.append(row_data.to_dict())
            else:
                if current_row:
                    rows_grouped.append(current_row)
                current_row = [row_data.to_dict()]
            current_y = y

        if current_row:
            rows_grouped.append(current_row)

        max_cols = max(len(r) for r in rows_grouped) if rows_grouped else 1
        col_names = [f"col_{i + 1}" for i in range(max_cols)]

        table_rows: list[dict[str, Any]] = []
        for row_cells in rows_grouped:
            row_dict: dict[str, Any] = {}
            for i in range(max_cols):
                row_dict[col_names[i]] = ""
                row_dict[f"{col_names[i]}_confidence"] = 0.0
            for i, cell in enumerate(sorted(row_cells, key=lambda c: c["x_min"])):
                row_dict[col_names[i]] = cell["text"]
                row_dict[f"{col_names[i]}_confidence"] = float(cell["confidence"])
            table_rows.append(row_dict)

        return pd.DataFrame(table_rows)

    @staticmethod
    def write_file(df: pd.DataFrame, file_path: str | Path, file_type: str | None = None, **kwargs: Any) -> Path:
        path = Path(file_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        ext = file_type or path.suffix.lower().lstrip(".")

        writers = {
            "csv": lambda: df.to_csv(str(path), index=False, **kwargs),
            "excel": lambda: df.to_excel(str(path), index=False, **kwargs),
            "xlsx": lambda: df.to_excel(str(path), index=False, **kwargs),
            "json": lambda: df.to_json(str(path), orient="records", force_ascii=False, **kwargs),
            "txt": lambda: df.to_csv(str(path), sep="\t", index=False, **kwargs),
        }

        writer = writers.get(ext)
        if writer is None:
            raise ValueError(f"Unsupported output type: {ext}")

        writer()
        logger.info("Written %d rows to %s", len(df), path)
        return path
