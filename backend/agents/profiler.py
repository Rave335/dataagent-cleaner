"""用于数据集形状、质量和语义提示的分析agent/字段画像。列类型分析."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pandas as pd

from backend.agents.base import AgentContext, BaseAgent
from backend.data_engine.pandas_processor import PandasProcessor
from backend.knowledge.memory import MemoryBlackboard


class ProfilerAgent(BaseAgent):
    name = "profiler"

    def __init__(
        self,
        pandas_processor: PandasProcessor | None = None,
        memory: MemoryBlackboard | None = None,
    ) -> None:
        super().__init__(memory=memory)
        self.pandas_processor = pandas_processor or PandasProcessor()

    async def execute(self, payload: dict[str, Any], context: AgentContext) -> dict[str, Any]:
        dataframe = self._resolve_dataframe(payload)
        sample_size = int(payload.get("sample_size", min(len(dataframe), 1000)))
        sample = dataframe.head(sample_size)

        profile = self.pandas_processor.profile(dataframe)
        profile["sample_size"] = len(sample)
        profile["duplicate_rows"] = int(dataframe.duplicated().sum())
        profile["duplicate_ratio"] = round(float(dataframe.duplicated().mean()), 4) if len(dataframe) else 0.0
        profile["columns"] = self._enrich_columns(dataframe, profile["columns"])
        profile["quality"] = self._quality_summary(dataframe, profile)
        profile["engine_hint"] = self._engine_hint(profile["row_count"], profile["column_count"])

        await self._store_profile(context, profile)
        return profile

    def _resolve_dataframe(self, payload: dict[str, Any]) -> pd.DataFrame:
        dataframe = payload.get("dataframe")
        if isinstance(dataframe, pd.DataFrame):
            return dataframe

        input_path = payload.get("input_path")
        if input_path:
            return self.pandas_processor.read_file(
                Path(input_path),
                file_type=payload.get("file_type"),
                **payload.get("read_options", {}),
            )

        raise ValueError("ProfilerAgent requires either 'dataframe' or 'input_path'.")

    def _enrich_columns(self, df: pd.DataFrame, columns: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
        for col, info in columns.items():
            series = df[col]
            info["semantic_type"] = self._infer_semantic_type(col, series)
            info["dirty_hints"] = self._dirty_hints(series)
            if pd.api.types.is_object_dtype(series) or pd.api.types.is_string_dtype(series):
                info["avg_length"] = round(float(series.dropna().astype(str).str.len().mean()), 2) if series.notna().any() else 0
                info["top_values"] = self._top_values(series)
        return columns

    @staticmethod
    def _infer_semantic_type(column: str, series: pd.Series) -> str:
        name = column.lower()
        non_null = series.dropna().astype(str)

        if any(token in name for token in ("email", "mail")):
            return "email"
        if any(token in name for token in ("phone", "mobile", "tel")):
            return "phone"
        if any(token in name for token in ("id_card", "identity", "ssn")):
            return "identity"
        if any(token in name for token in ("date", "time", "created", "updated")):
            return "datetime"
        if any(token in name for token in ("amount", "price", "cost", "score", "rate")):
            return "numeric_metric"
        if pd.api.types.is_numeric_dtype(series):
            return "numeric"
        if pd.api.types.is_datetime64_any_dtype(series):
            return "datetime"

        if len(non_null) > 0:
            sample = non_null.head(100)
            if sample.map(lambda value: bool(re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", value))).mean() > 0.8:
                return "email"
            if sample.map(lambda value: len(re.sub(r"\D+", "", value)) >= 7).mean() > 0.8:
                return "phone_like"

        return "text"

    @staticmethod
    def _dirty_hints(series: pd.Series) -> list[str]:
        hints: list[str] = []
        if series.isna().any():
            hints.append("has_nulls")
        if series.duplicated().any():
            hints.append("has_duplicates")
        if pd.api.types.is_object_dtype(series) or pd.api.types.is_string_dtype(series):
            text = series.dropna().astype(str)
            if not text.empty and (text != text.str.strip()).any():
                hints.append("has_outer_whitespace")
            if not text.empty and text.str.contains(r"\s{2,}", regex=True).any():
                hints.append("has_repeated_spaces")
        return hints

    @staticmethod
    def _top_values(series: pd.Series, limit: int = 5) -> list[dict[str, Any]]:
        counts = series.value_counts(dropna=False).head(limit)
        return [{"value": str(index), "count": int(count)} for index, count in counts.items()]

    @staticmethod
    def _quality_summary(df: pd.DataFrame, profile: dict[str, Any]) -> dict[str, Any]:
        row_count = profile["row_count"]
        column_count = profile["column_count"]
        total_cells = row_count * column_count
        null_cells = sum(col["null_count"] for col in profile["columns"].values())
        null_ratio = round(null_cells / total_cells, 4) if total_cells else 0.0
        duplicate_ratio = profile["duplicate_ratio"]

        return {
            "null_cells": int(null_cells),
            "null_ratio": null_ratio,
            "duplicate_rows": profile["duplicate_rows"],
            "duplicate_ratio": duplicate_ratio,
            "risk_level": ProfilerAgent._risk_level(null_ratio=null_ratio, duplicate_ratio=duplicate_ratio),
        }

    @staticmethod
    def _risk_level(null_ratio: float, duplicate_ratio: float) -> str:
        if null_ratio >= 0.3 or duplicate_ratio >= 0.2:
            return "high"
        if null_ratio >= 0.1 or duplicate_ratio >= 0.05:
            return "medium"
        return "low"

    @staticmethod
    def _engine_hint(row_count: int, column_count: int) -> str:
        if row_count >= 1_000_000 or row_count * column_count >= 50_000_000:
            return "spark"
        return "pandas"

    async def _store_profile(self, context: AgentContext, profile: dict[str, Any]) -> None:
        if self.memory is None:
            return
        await self.memory.set_json("profile", context.task_id, profile)
