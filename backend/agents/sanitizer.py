""".敏感字段识别和脱敏Agent"""

from __future__ import annotations

import hashlib
import re
import uuid
from pathlib import Path
from typing import Any

import pandas as pd

from backend.agents.base import AgentContext, BaseAgent
from backend.common.security import mask_sensitive
from backend.data_engine.pandas_processor import PandasProcessor
from backend.knowledge.memory import MemoryBlackboard


class SanitizerAgent(BaseAgent):
    name = "sanitizer"

    DEFAULT_PATTERNS = {
        "email": re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$"),
        "phone": re.compile(r"^(?:\+?86)?1[3-9]\d{9}$"),
        "id_card": re.compile(r"^\d{17}[\dXx]$"),
        "bank_card": re.compile(r"^\d{13,19}$"),
    }

    NAME_HINTS = {
        "email": ("email", "mail"),
        "phone": ("phone", "mobile", "tel"),
        "id_card": ("id_card", "identity", "idcard", "card_no", "ssn"),
        "bank_card": ("bank", "account", "card"),
    }

    def __init__(
        self,
        pandas_processor: PandasProcessor | None = None,
        memory: MemoryBlackboard | None = None,
    ) -> None:
        super().__init__(memory=memory)
        self.pandas_processor = pandas_processor or PandasProcessor()

    async def execute(self, payload: dict[str, Any], context: AgentContext) -> dict[str, Any]:
        dataframe = self._resolve_dataframe(payload)
        strategy = payload.get("strategy", "hash")
        explicit_columns = payload.get("columns")
        exclude_columns: list[str] = payload.get("exclude_columns") or []
        detection_threshold = float(payload.get("detection_threshold", 0.6))

        detected = self.detect_sensitive_columns(
            dataframe,
            explicit_columns=explicit_columns,
            detection_threshold=detection_threshold,
        )
        for col in exclude_columns:
            detected.pop(col, None)
        sanitized, report = self.sanitize_dataframe(dataframe, detected, strategy=strategy)

        output_path = payload.get("output_path")
        written_path: str | None = None
        if output_path:
            written_path = str(self.pandas_processor.write_file(sanitized, output_path))

        result = {
            "row_count": len(sanitized),
            "column_count": len(sanitized.columns),
            "strategy": strategy,
            "detected_columns": detected,
            "report": report,
            "output_path": written_path,
            "dataframe": sanitized if payload.get("return_dataframe", False) else None,
        }

        if self.memory is not None:
            await self.memory.set_json("sanitizer", context.task_id, {"detected_columns": detected, "report": report})

        return result

    def _resolve_dataframe(self, payload: dict[str, Any]) -> pd.DataFrame:
        dataframe = payload.get("dataframe")
        if isinstance(dataframe, pd.DataFrame):
            return dataframe.copy(deep=True)

        input_path = payload.get("input_path")
        if input_path:
            return self.pandas_processor.read_file(
                Path(input_path),
                file_type=payload.get("file_type"),
                **payload.get("read_options", {}),
            )

        raise ValueError("SanitizerAgent requires either 'dataframe' or 'input_path'.")

    def detect_sensitive_columns(
        self,
        dataframe: pd.DataFrame,
        explicit_columns: list[str] | None = None,
        detection_threshold: float = 0.6,
    ) -> dict[str, str]:
        if explicit_columns:
            return {column: self._type_from_name(column) for column in explicit_columns if column in dataframe.columns}

        detected: dict[str, str] = {}
        for column in dataframe.columns:
            if column.endswith("_invalid"):
                continue
            pii_type = self._type_from_name(column)
            if pii_type != "unknown":
                detected[column] = pii_type
                continue

            if not (pd.api.types.is_object_dtype(dataframe[column]) or pd.api.types.is_string_dtype(dataframe[column])):
                continue

            sample = dataframe[column].dropna().astype(str).head(200)
            if sample.empty:
                continue

            for candidate_type, pattern in self.DEFAULT_PATTERNS.items():
                ratio = sample.map(lambda value: bool(pattern.fullmatch(self._normalize_for_match(value)))).mean()
                if ratio >= detection_threshold:
                    detected[column] = candidate_type
                    break

        return detected

    def sanitize_dataframe(
        self,
        dataframe: pd.DataFrame,
        detected_columns: dict[str, str],
        strategy: str = "hash",
    ) -> tuple[pd.DataFrame, list[dict[str, Any]]]:
        df = dataframe.copy(deep=True)
        report: list[dict[str, Any]] = []

        for column, pii_type in detected_columns.items():
            if column not in df.columns:
                continue
            before = df[column].copy()
            df[column] = df[column].map(lambda value: self._sanitize_value(value, strategy=strategy))
            affected_rows = int((before.astype(str) != df[column].astype(str)).fillna(False).sum())
            report.append(
                {
                    "column": column,
                    "pii_type": pii_type,
                    "strategy": strategy,
                    "affected_rows": affected_rows,
                    "reversible": strategy == "tokenize",
                }
            )

        return df, report

    @classmethod
    def _type_from_name(cls, column: str) -> str:
        name = column.lower()
        for pii_type, hints in cls.NAME_HINTS.items():
            if any(hint in name for hint in hints):
                return pii_type
        return "unknown"

    @staticmethod
    def _normalize_for_match(value: str) -> str:
        text = value.strip()
        if "@" in text:
            return text
        return re.sub(r"[\s\-()]+", "", text)

    @staticmethod
    def _sanitize_value(value: Any, strategy: str) -> Any:
        if pd.isna(value):
            return value
        text = str(value)
        if strategy == "last4":
            return mask_sensitive(text, visible_chars=4)
        if strategy == "redact":
            return "[REDACTED]"
        if strategy == "tokenize":
            return f"tok_{uuid.uuid5(uuid.NAMESPACE_DNS, text).hex}"
        if strategy == "hash":
            return hashlib.sha256(text.encode("utf-8")).hexdigest()
        raise ValueError(f"Unsupported sanitizer strategy: {strategy}")
