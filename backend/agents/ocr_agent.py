"""OCR agent that extracts text from images before the cleaning pipeline."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from backend.agents.base import AgentContext, AgentResult, BaseAgent
from backend.common.logger import get_logger
from backend.data_engine.image_ocr_processor import ImageOCRProcessor

logger = get_logger("agents.ocr_agent")


class OCRAgent(BaseAgent):
    name = "ocr_agent"

    def __init__(
        self,
        lang: list[str] | None = None,
        gpu: bool = False,
    ) -> None:
        super().__init__()
        self.lang = lang or ["ch_sim", "en"]
        self.gpu = gpu
        self.processor = ImageOCRProcessor(lang=self.lang, gpu=self.gpu)

    async def execute(self, payload: dict[str, Any], context: AgentContext) -> dict[str, Any]:
        image_path = payload.get("image_path")
        image_bytes = payload.get("image_bytes")

        if not image_path and not image_bytes:
            return {
                "success": False,
                "error": "No image_path or image_bytes provided",
                "text_lines": [],
                "dataframe_json": None,
            }

        if image_path:
            path = Path(image_path)
            if not path.exists():
                return {
                    "success": False,
                    "error": f"Image file not found: {image_path}",
                    "text_lines": [],
                    "dataframe_json": None,
                }
            df = self.processor.read_file(str(path))
        else:
            import tempfile
            suffix = payload.get("file_suffix", ".png")
            with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
                tmp.write(image_bytes)
                tmp_path = tmp.name
            try:
                df = self.processor.read_file(tmp_path)
            finally:
                Path(tmp_path).unlink(missing_ok=True)

        text_lines = df.to_dict(orient="records") if not df.empty else []
        return {
            "success": True,
            "text_lines": text_lines,
            "row_count": len(df),
            "column_count": len(df.columns),
            "dataframe_json": df.to_json(orient="records", force_ascii=False) if not df.empty else "[]",
        }
