"""质量评分、错误统计、回滚建议Agent"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pandas as pd

from backend.agents.base import AgentContext, BaseAgent
from backend.data_engine.pandas_processor import PandasProcessor
from backend.knowledge.memory import MemoryBlackboard


class ValidatorAgent(BaseAgent):
    name = "validator"

    def __init__(
        self,
        pandas_processor: PandasProcessor | None = None,
        memory: MemoryBlackboard | None = None,
    ) -> None:
        super().__init__(memory=memory)
        self.pandas_processor = pandas_processor or PandasProcessor()

    async def execute(self, payload: dict[str, Any], context: AgentContext) -> dict[str, Any]:
        cleaned_df = self._resolve_dataframe(payload, key="dataframe", path_key="input_path")
        original_df = self._resolve_optional_dataframe(payload, key="original_dataframe", path_key="original_input_path")

        rule_results = payload.get("rule_results", [])
        sanitizer_report = payload.get("sanitizer_report", [])
        semantic_results = payload.get("semantic_results", [])

        report = self.validate(
            cleaned_df=cleaned_df,
            original_df=original_df,
            rule_results=rule_results,
            sanitizer_report=sanitizer_report,
            semantic_results=semantic_results,
        )

        if self.memory is not None:
            await self.memory.set_json("quality_report", context.task_id, report)

        return report

    def validate(
        self,
        cleaned_df: pd.DataFrame,
        original_df: pd.DataFrame | None = None,
        rule_results: list[dict[str, Any]] | None = None,
        sanitizer_report: list[dict[str, Any]] | None = None,
        semantic_results: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        rule_results = rule_results or []
        sanitizer_report = sanitizer_report or []
        semantic_results = semantic_results or []

        completeness_score = self._completeness_score(cleaned_df)
        consistency_score = self._consistency_score(cleaned_df, rule_results)
        accuracy_score = self._accuracy_score(cleaned_df, semantic_results)
        stability_score = self._stability_score(cleaned_df, original_df)
        compliance_score = self._compliance_score(sanitizer_report)

        overall_score = round(
            completeness_score * 0.25
            + consistency_score * 0.25
            + accuracy_score * 0.2
            + stability_score * 0.15
            + compliance_score * 0.15,
            2,
        )

        rollback_recommended = self._rollback_recommended(
            overall_score=overall_score,
            cleaned_df=cleaned_df,
            original_df=original_df,
            rule_results=rule_results,
        )

        return {
            "overall_score": overall_score,
            "completeness_score": completeness_score,
            "consistency_score": consistency_score,
            "accuracy_score": accuracy_score,
            "stability_score": stability_score,
            "compliance_score": compliance_score,
            "rollback_recommended": rollback_recommended,
            "details": {
                "row_count": len(cleaned_df),
                "column_count": len(cleaned_df.columns),
                "null_ratio": self._null_ratio(cleaned_df),
                "duplicate_ratio": self._duplicate_ratio(cleaned_df),
                "rule_errors": self._count_rule_errors(rule_results),
                "semantic_errors": self._count_semantic_errors(semantic_results),
                "sanitized_columns": [item.get("column") for item in sanitizer_report],
                "row_count_delta": self._row_count_delta(cleaned_df, original_df),
            },
        }

    def _resolve_dataframe(self, payload: dict[str, Any], key: str, path_key: str) -> pd.DataFrame:
        dataframe = payload.get(key)
        if isinstance(dataframe, pd.DataFrame):
            return dataframe

        input_path = payload.get(path_key)
        if input_path:
            return self.pandas_processor.read_file(
                Path(input_path),
                file_type=payload.get("file_type"),
                **payload.get("read_options", {}),
            )

        raise ValueError(f"ValidatorAgent requires either '{key}' or '{path_key}'.")

    def _resolve_optional_dataframe(self, payload: dict[str, Any], key: str, path_key: str) -> pd.DataFrame | None:
        dataframe = payload.get(key)
        if isinstance(dataframe, pd.DataFrame):
            return dataframe

        input_path = payload.get(path_key)
        if input_path:
            return self.pandas_processor.read_file(
                Path(input_path),
                file_type=payload.get("original_file_type") or payload.get("file_type"),
                **payload.get("original_read_options", {}),
            )
        return None

    @staticmethod
    def _null_ratio(df: pd.DataFrame) -> float:
        total_cells = len(df) * len(df.columns)
        if total_cells == 0:
            return 0.0
        return round(float(df.isna().sum().sum() / total_cells), 4)

    @staticmethod
    def _duplicate_ratio(df: pd.DataFrame) -> float:
        if len(df) == 0:
            return 0.0
        return round(float(df.duplicated().mean()), 4)

    def _completeness_score(self, df: pd.DataFrame) -> float:
        return round(max(0.0, 100.0 * (1.0 - self._null_ratio(df))), 2)

    def _consistency_score(self, df: pd.DataFrame, rule_results: list[dict[str, Any]]) -> float:
        duplicate_penalty = self._duplicate_ratio(df) * 100
        rule_error_penalty = min(self._count_rule_errors(rule_results) * 10, 50)
        return round(max(0.0, 100.0 - duplicate_penalty - rule_error_penalty), 2)

    def _accuracy_score(self, df: pd.DataFrame, semantic_results: list[dict[str, Any]]) -> float:
        semantic_errors = self._count_semantic_errors(semantic_results)
        invalid_columns = [column for column in df.columns if column.endswith("_invalid")]
        invalid_ratio = 0.0
        if invalid_columns and len(df) > 0:
            invalid_cells = sum(self._invalid_count(df[column]) for column in invalid_columns)
            invalid_ratio = invalid_cells / (len(df) * len(invalid_columns))
        return round(max(0.0, 100.0 - invalid_ratio * 100 - min(semantic_errors * 10, 50)), 2)

    @staticmethod
    def _invalid_count(series: pd.Series) -> int:
        normalized = series.fillna(False)
        if pd.api.types.is_bool_dtype(normalized):
            return int(normalized.sum())
        return int(normalized.astype(str).str.lower().isin({"true", "1", "yes"}).sum())

    @staticmethod
    def _stability_score(cleaned_df: pd.DataFrame, original_df: pd.DataFrame | None) -> float:
        if original_df is None or len(original_df) == 0:
            return 100.0
        delta_ratio = abs(len(original_df) - len(cleaned_df)) / len(original_df)
        return round(max(0.0, 100.0 - delta_ratio * 100), 2)

    @staticmethod
    def _compliance_score(sanitizer_report: list[dict[str, Any]]) -> float:
        if not sanitizer_report:
            return 85.0
        failed = sum(1 for item in sanitizer_report if item.get("affected_rows", 0) < 0)
        return round(max(0.0, 100.0 - failed * 20), 2)

    @staticmethod
    def _count_rule_errors(rule_results: list[dict[str, Any]]) -> int:
        return sum(1 for item in rule_results if item.get("status") == "error")

    @staticmethod
    def _count_semantic_errors(semantic_results: list[dict[str, Any]]) -> int:
        return sum(1 for item in semantic_results if item.get("status") == "error")

    @staticmethod
    def _row_count_delta(cleaned_df: pd.DataFrame, original_df: pd.DataFrame | None) -> int | None:
        if original_df is None:
            return None
        return len(cleaned_df) - len(original_df)

    def _rollback_recommended(
        self,
        overall_score: float,
        cleaned_df: pd.DataFrame,
        original_df: pd.DataFrame | None,
        rule_results: list[dict[str, Any]],
    ) -> bool:
        if overall_score < 60:
            return True
        if self._count_rule_errors(rule_results) >= 3:
            return True
        if original_df is not None and len(original_df) > 0:
            dropped_ratio = max(0, len(original_df) - len(cleaned_df)) / len(original_df)
            return dropped_ratio > 0.5
        return False
