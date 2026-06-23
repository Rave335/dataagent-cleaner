"""调用规则引擎做确定性清洗Agent."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pandas as pd

from backend.agents.base import AgentContext, BaseAgent
from backend.data_engine.pandas_processor import PandasProcessor
from backend.data_engine.rule_engine import RuleEngine, RuleResult
from backend.knowledge.memory import MemoryBlackboard


class RuleCallerAgent(BaseAgent):
    name = "rule_caller"

    def __init__(
        self,
        rule_engine: RuleEngine | None = None,
        pandas_processor: PandasProcessor | None = None,
        memory: MemoryBlackboard | None = None,
    ) -> None:
        super().__init__(memory=memory)
        self.rule_engine = rule_engine or RuleEngine()
        self.pandas_processor = pandas_processor or PandasProcessor()

    async def execute(self, payload: dict[str, Any], context: AgentContext) -> dict[str, Any]:
        dataframe = self._resolve_dataframe(payload)
        rules = payload.get("rules")
        workflow = payload.get("workflow") or context.workflow_name

        execution = self.rule_engine.execute(dataframe=dataframe, rules=rules, workflow=workflow)
        output_path = payload.get("output_path")
        written_path: str | None = None

        if output_path:
            written_path = str(self.pandas_processor.write_file(execution.dataframe, output_path))

        summary = self._summarize_results(execution.results)
        return {
            "row_count": len(execution.dataframe),
            "column_count": len(execution.dataframe.columns),
            "output_path": written_path,
            "has_errors": execution.has_errors,
            "summary": summary,
            "results": [self._result_to_dict(result) for result in execution.results],
            "dataframe": execution.dataframe if payload.get("return_dataframe", False) else None,
        }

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

        raise ValueError("RuleCallerAgent requires either 'dataframe' or 'input_path'.")

    @staticmethod
    def _result_to_dict(result: RuleResult) -> dict[str, Any]:
        return {
            "name": result.name,
            "action": result.action,
            "status": result.status,
            "affected_rows": result.affected_rows,
            "details": result.details,
            "error": result.error,
        }

    @staticmethod
    def _summarize_results(results: list[RuleResult]) -> dict[str, Any]:
        return {
            "total_rules": len(results),
            "success": sum(1 for result in results if result.status == "success"),
            "skipped": sum(1 for result in results if result.status == "skipped"),
            "errors": sum(1 for result in results if result.status == "error"),
            "affected_rows": sum(result.affected_rows for result in results),
        }
