"""自迭代/规则与Prompt迭代Agent."""

from __future__ import annotations

import os
import uuid
from typing import Any

import pandas as pd

from backend.agents.base import AgentContext, BaseAgent
from backend.knowledge.graph_rag import GraphRAG
from backend.knowledge.memory import MemoryBlackboard


def _serialize_for_neo4j(value: Any) -> Any:
    """Convert nested dicts/lists to primitives for Neo4j property storage."""
    if isinstance(value, dict):
        return {k: _serialize_for_neo4j(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_serialize_for_neo4j(item) for item in value]
    if isinstance(value, (int, float, str, bool, type(None))):
        return value
    return str(value)


class EvolverAgent(BaseAgent):
    name = "evolver"

    def __init__(
        self,
        graph_rag: GraphRAG | None = None,
        memory: MemoryBlackboard | None = None,
        enable_remote_writeback: bool | None = None,
    ) -> None:
        super().__init__(memory=memory)
        self.graph_rag = graph_rag or GraphRAG()
        self.enable_remote_writeback = (
            enable_remote_writeback
            if enable_remote_writeback is not None
            else os.getenv("ENABLE_KNOWLEDGE_WRITEBACK", "false").lower() == "true"
        )

    async def execute(self, payload: dict[str, Any], context: AgentContext) -> dict[str, Any]:
        dataset_id = context.dataset_id or payload.get("dataset_id") or context.workflow_name or "default_dataset"
        profile = payload.get("profile") or {}
        rule_result = payload.get("rule_result") or {}
        sanitizer_result = payload.get("sanitizer_result") or {}
        semantic_result = payload.get("semantic_result") or {}
        quality_report = payload.get("quality_report") or {}

        fields = self._build_field_payloads(dataset_id=dataset_id, profile=profile)
        rules = self._build_rule_payloads(dataset_id=dataset_id, workflow_name=context.workflow_name, rule_result=rule_result)
        case_payload = self._build_case_payload(
            task_id=context.task_id,
            dataset_id=dataset_id,
            workflow_name=context.workflow_name,
            profile=profile,
            rule_result=rule_result,
            sanitizer_result=sanitizer_result,
            semantic_result=semantic_result,
            quality_report=quality_report,
            field_ids=[item["field_id"] for item in fields],
            rule_ids=[item["rule_id"] for item in rules],
        )

        persisted = {"fields": 0, "rules": 0, "case": False}
        warnings: list[str] = []
        owner_user_id = context.owner_user_id
        if self.enable_remote_writeback and not owner_user_id:
            warnings.append("knowledge_writeback_skipped: owner_user_id is required")
        elif self.enable_remote_writeback:
            try:
                self.graph_rag.graph_store.ensure_constraints()
                persisted = self._persist(
                    owner_user_id=owner_user_id,
                    fields=fields,
                    rules=rules,
                    case_payload=case_payload,
                )
            except Exception as exc:
                warnings.append(f"knowledge_writeback_failed: {exc}")
                self.logger.warning("Knowledge writeback failed for task %s: %s", context.task_id, exc)

        indexed_rows = 0
        if self.enable_remote_writeback and owner_user_id:
            dataframe = payload.get("dataframe")
            if isinstance(dataframe, pd.DataFrame) and len(dataframe) > 0:
                cols_meta = (
                    payload.get("profile", {}).get("columns", {})
                    if isinstance(payload.get("profile"), dict)
                    else {}
                )
                try:
                    indexed_rows = await self._index_cleaned_data(
                        owner_user_id=owner_user_id,
                        df=dataframe,
                        dataset_id=context.dataset_id or context.task_id,
                        task_id=context.task_id,
                        quality_report=payload.get("quality_report", {}),
                        column_metadata=cols_meta,
                    )
                except Exception as exc:
                    warnings.append(f"data_indexing_failed: {exc}")
                    self.logger.warning("Data indexing failed for task %s: %s", context.task_id, exc)

        result = {
            "writeback_enabled": self.enable_remote_writeback,
            "dataset_id": dataset_id,
            "field_count": len(fields),
            "rule_count": len(rules),
            "prepared_case_id": case_payload["case_id"],
            "persisted": persisted,
            "indexed_rows": indexed_rows,
            "warnings": warnings,
            "fields": fields,
            "rules": rules,
            "case": case_payload,
        }

        if self.memory is not None:
            await self.memory.set_json("evolver", context.task_id, result)

        return result

    async def _index_cleaned_data(
        self,
        owner_user_id: str,
        df: pd.DataFrame,
        dataset_id: str,
        task_id: str,
        quality_report: dict[str, Any],
        column_metadata: dict[str, Any],
        max_rows: int = 10_000,
    ) -> int:
        from backend.data_engine.text_serializer import TextSerializer

        max_rows_env = int(os.getenv("MAX_KB_ROWS", str(max_rows)))
        effective_max = max_rows_env if max_rows_env > 0 else max_rows

        markdown = TextSerializer.to_markdown(
            df,
            dataset_id=dataset_id,
            task_id=task_id,
            quality_report=quality_report,
            column_metadata=column_metadata,
            max_rows=effective_max,
        )

        parent_id = f"{owner_user_id}:data:{dataset_id}:{task_id}"
        self.graph_rag.vector_store.add_parent_document(
            parent_id=parent_id,
            document=markdown,
            metadata={
                "kind": "cleaned_data",
                "owner_user_id": owner_user_id,
                "dataset_id": dataset_id,
                "task_id": task_id,
                "row_count": len(df),
                "column_count": len(df.columns),
                "quality_score": str(quality_report.get("overall_score", "N/A")),
                "columns": ", ".join(df.columns),
            },
        )
        return min(len(df), effective_max)

    def _persist(
        self,
        owner_user_id: str,
        fields: list[dict[str, Any]],
        rules: list[dict[str, Any]],
        case_payload: dict[str, Any],
    ) -> dict[str, Any]:
        for field in fields:
            self.graph_rag.index_field(
                owner_user_id=owner_user_id,
                dataset_id=field["dataset_id"],
                field_id=field["field_id"],
                name=field["name"],
                semantic_type=field.get("semantic_type"),
                metadata=field.get("metadata"),
            )

        for rule in rules:
            self.graph_rag.index_rule(
                owner_user_id=owner_user_id,
                rule_id=rule["rule_id"],
                name=rule["name"],
                rule_type=rule["rule_type"],
                definition=rule["definition"],
                field_ids=rule.get("field_ids"),
            )

        self.graph_rag.index_case(
            owner_user_id=owner_user_id,
            case_id=case_payload["case_id"],
            task_id=case_payload["task_id"],
            summary=case_payload["summary"],
            metadata=case_payload["metadata"],
            fields=case_payload["field_ids"],
            rules=case_payload["rule_ids"],
        )
        return {"fields": len(fields), "rules": len(rules), "case": True}

    @staticmethod
    def _build_field_payloads(dataset_id: str, profile: dict[str, Any]) -> list[dict[str, Any]]:
        columns = profile.get("columns") or {}
        field_payloads: list[dict[str, Any]] = []
        for name, info in columns.items():
            field_id = f"{dataset_id}:{name}"
            field_payloads.append(
                {
                    "dataset_id": dataset_id,
                    "field_id": field_id,
                    "name": name,
                    "semantic_type": info.get("semantic_type"),
                    "metadata": {
                        "dtype": info.get("dtype"),
                        "null_ratio": info.get("null_ratio"),
                        "unique_count": info.get("unique_count"),
                        "dirty_hints": info.get("dirty_hints", []),
                    },
                }
            )
        return field_payloads

    def _build_rule_payloads(
        self,
        dataset_id: str,
        workflow_name: str | None,
        rule_result: dict[str, Any],
    ) -> list[dict[str, Any]]:
        results = rule_result.get("results") or []
        payloads: list[dict[str, Any]] = []
        for item in results:
            if item.get("status") != "success":
                continue
            name = str(item.get("name") or item.get("action") or "rule")
            action = str(item.get("action") or "unknown")
            details = item.get("details") or {}
            # Neo4j properties only accept primitives — serialize nested dicts
            serializable_details = _serialize_for_neo4j(details)
            touched_columns = self._extract_columns(details)
            field_ids = [f"{dataset_id}:{column}" for column in touched_columns]
            rule_id = str(uuid.uuid5(uuid.NAMESPACE_DNS, f"{workflow_name}:{name}:{action}"))
            payloads.append(
                {
                    "rule_id": rule_id,
                    "name": name,
                    "rule_type": action,
                    "field_ids": field_ids,
                    "definition": {
                        "workflow_name": workflow_name,
                        "status": item.get("status"),
                        "affected_rows": item.get("affected_rows"),
                        "details": serializable_details,
                    },
                }
            )
        return payloads

    @staticmethod
    def _extract_columns(details: dict[str, Any]) -> list[str]:
        columns: list[str] = []
        for key in ("column", "columns", "subset", "target_column"):
            value = details.get(key)
            if isinstance(value, str) and value.strip():
                columns.append(value.strip())
            elif isinstance(value, list):
                columns.extend(str(item).strip() for item in value if str(item).strip())
        deduped: list[str] = []
        seen: set[str] = set()
        for column in columns:
            if column in seen:
                continue
            seen.add(column)
            deduped.append(column)
        return deduped

    @staticmethod
    def _build_case_payload(
        task_id: str,
        dataset_id: str,
        workflow_name: str | None,
        profile: dict[str, Any],
        rule_result: dict[str, Any],
        sanitizer_result: dict[str, Any],
        semantic_result: dict[str, Any],
        quality_report: dict[str, Any],
        field_ids: list[str],
        rule_ids: list[str],
    ) -> dict[str, Any]:
        quality = profile.get("quality") or {}
        summary = (
            f"Task {task_id} cleaned dataset {dataset_id} with workflow {workflow_name}. "
            f"Rows={profile.get('row_count')}, duplicate_ratio={quality.get('duplicate_ratio')}, "
            f"null_ratio={quality.get('null_ratio')}, quality_score={quality_report.get('overall_score')}, "
            f"rules={len(rule_result.get('results') or [])}, semantic_suggestions={len(semantic_result.get('results') or [])}, "
            f"sanitized_columns={len(sanitizer_result.get('report') or [])}."
        )
        return {
            "case_id": f"case:{task_id}",
            "task_id": task_id,
            "summary": summary,
            "field_ids": field_ids,
            "rule_ids": rule_ids,
            "metadata": {
                "dataset_id": dataset_id,
                "workflow_name": workflow_name,
                "quality_score": quality_report.get("overall_score"),
                "rollback_recommended": quality_report.get("rollback_recommended"),
            },
        }
