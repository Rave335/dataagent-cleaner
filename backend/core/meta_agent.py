"""Workflow-aware meta agent for planning execution from YAML definitions."""

from __future__ import annotations

from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import yaml

from backend.core.graph_state import CleaningGraphState


class WorkflowConfigurationError(ValueError):
    """Raised when a workflow definition is invalid."""


@dataclass(slots=True, frozen=True)
class WorkflowNode:
    name: str
    next_nodes: tuple[str, ...]


@dataclass(slots=True, frozen=True)
class SemanticPolicy:
    enabled: bool = False
    insert_after: str = "rule_caller"
    semantic_node: str = "semantic_caller"
    fallback_next: str | None = None
    risk_levels: tuple[str, ...] = ()
    rule_errors_gte: int | None = None


@dataclass(slots=True, frozen=True)
class WorkflowDefinition:
    workflow_name: str
    description: str
    entry_point: str
    engine_policy: dict[str, Any]
    topology: tuple[WorkflowNode, ...]
    semantic_policy: SemanticPolicy

    @property
    def node_names(self) -> tuple[str, ...]:
        return tuple(node.name for node in self.topology)

    @property
    def node_lookup(self) -> dict[str, WorkflowNode]:
        return {node.name: node for node in self.topology}


class MetaAgent:
    """Loads workflow definitions and resolves runtime routing decisions."""

    def __init__(self, workflow_dir: str | Path | None = None) -> None:
        project_root = Path(__file__).resolve().parents[2]
        self.workflow_dir = Path(workflow_dir or project_root / "config" / "workflows")
        self._workflow_cache: dict[str, WorkflowDefinition] = {}

    def load_workflow(self, workflow_name: str = "default_clean_flow", refresh: bool = False) -> WorkflowDefinition:
        if not refresh and workflow_name in self._workflow_cache:
            return self._workflow_cache[workflow_name]

        workflow_path = self.workflow_dir / f"{workflow_name}.yaml"
        if not workflow_path.exists():
            raise WorkflowConfigurationError(f"Workflow YAML not found: {workflow_path}")

        raw_definition = yaml.safe_load(workflow_path.read_text(encoding="utf-8")) or {}
        workflow = self._parse_workflow(raw_definition, workflow_name)
        self._workflow_cache[workflow_name] = workflow
        return workflow

    def select_execution_engine(
        self,
        workflow: WorkflowDefinition,
        profile: dict[str, Any] | None = None,
        file_size_bytes: int | None = None,
    ) -> str:
        engine_policy = workflow.engine_policy or {}
        profile = profile or {}
        row_count = int(profile.get("row_count") or 0)
        spark_threshold = int(engine_policy.get("spark_threshold_rows") or 1_000_000)
        file_threshold_mb = engine_policy.get("spark_threshold_file_mb")
        file_threshold_bytes = int(file_threshold_mb * 1024 * 1024) if file_threshold_mb is not None else None
        if row_count >= spark_threshold:
            return str(engine_policy.get("large_data") or "spark")
        if file_size_bytes is not None and file_threshold_bytes is not None and file_size_bytes >= file_threshold_bytes:
            return str(engine_policy.get("large_data") or "spark")
        return str(engine_policy.get("small_data") or "pandas")

    def should_run_semantic(self, state: CleaningGraphState, workflow: WorkflowDefinition) -> bool:
        policy = workflow.semantic_policy
        if not policy.enabled:
            return False

        profile = state.get("profile") or {}
        quality = profile.get("quality") or {}
        current_risk = str(quality.get("risk_level") or "").lower()
        if current_risk and any(current_risk == level.lower() for level in policy.risk_levels):
            return True

        if policy.rule_errors_gte is not None:
            rule_result = state.get("rule_result") or {}
            summary = rule_result.get("summary") or {}
            errors = int(summary.get("errors") or 0)
            if errors >= policy.rule_errors_gte:
                return True

        return False

    def _parse_workflow(self, raw_definition: dict[str, Any], fallback_name: str) -> WorkflowDefinition:
        workflow_name = str(raw_definition.get("workflow_name") or fallback_name).strip()
        description = str(raw_definition.get("description") or "").strip()
        topology = self._parse_topology(raw_definition.get("topology"))
        if not topology:
            raise WorkflowConfigurationError(f"Workflow '{workflow_name}' has no topology.")

        entry_point = str(raw_definition.get("entry_point") or topology[0].name).strip()
        semantic_policy = self._parse_semantic_policy(raw_definition.get("semantic_policy"))
        workflow = WorkflowDefinition(
            workflow_name=workflow_name,
            description=description,
            entry_point=entry_point,
            engine_policy=dict(raw_definition.get("engine_policy") or {}),
            topology=topology,
            semantic_policy=semantic_policy,
        )
        return self._validate_workflow(workflow)

    @staticmethod
    def _parse_topology(raw_topology: Any) -> tuple[WorkflowNode, ...]:
        if not raw_topology:
            return ()
        if not isinstance(raw_topology, list):
            raise WorkflowConfigurationError("Workflow topology must be a list.")

        nodes: list[WorkflowNode] = []
        for item in raw_topology:
            if not isinstance(item, dict):
                raise WorkflowConfigurationError("Each topology entry must be a mapping.")
            name = str(item.get("node") or "").strip()
            if not name:
                raise WorkflowConfigurationError("Each topology entry must define a node name.")
            next_value = item.get("next") or []
            if isinstance(next_value, str):
                next_nodes = (next_value.strip(),) if next_value.strip() else ()
            elif isinstance(next_value, list):
                next_nodes = tuple(str(node).strip() for node in next_value if str(node).strip())
            else:
                raise WorkflowConfigurationError(f"Node '{name}' next must be a string or list.")
            nodes.append(WorkflowNode(name=name, next_nodes=next_nodes))
        return tuple(nodes)

    @staticmethod
    def _parse_semantic_policy(raw_policy: Any) -> SemanticPolicy:
        policy_data = raw_policy if isinstance(raw_policy, dict) else {}
        enable_when = policy_data.get("enable_when") if isinstance(policy_data.get("enable_when"), dict) else {}
        risk_levels_raw = enable_when.get("risk_level") or []
        if isinstance(risk_levels_raw, str):
            risk_levels = (risk_levels_raw.strip(),) if risk_levels_raw.strip() else ()
        elif isinstance(risk_levels_raw, list):
            risk_levels = tuple(str(level).strip() for level in risk_levels_raw if str(level).strip())
        else:
            raise WorkflowConfigurationError("semantic_policy.enable_when.risk_level must be a string or list.")

        rule_errors_value = enable_when.get("rule_errors_gte")
        rule_errors_gte = int(rule_errors_value) if rule_errors_value is not None else None

        fallback_next = policy_data.get("fallback_next")
        if fallback_next is not None:
            fallback_next = str(fallback_next).strip() or None

        return SemanticPolicy(
            enabled=bool(policy_data.get("enabled", False)),
            insert_after=str(policy_data.get("insert_after") or "rule_caller").strip(),
            semantic_node=str(policy_data.get("semantic_node") or "semantic_caller").strip(),
            fallback_next=fallback_next,
            risk_levels=risk_levels,
            rule_errors_gte=rule_errors_gte,
        )

    def _validate_workflow(self, workflow: WorkflowDefinition) -> WorkflowDefinition:
        names = workflow.node_names
        if len(set(names)) != len(names):
            raise WorkflowConfigurationError(f"Workflow '{workflow.workflow_name}' contains duplicate node names.")
        if workflow.entry_point not in names:
            raise WorkflowConfigurationError(
                f"Workflow '{workflow.workflow_name}' entry point '{workflow.entry_point}' is not in topology."
            )

        node_lookup = workflow.node_lookup
        for node in workflow.topology:
            if len(node.next_nodes) > 1:
                raise WorkflowConfigurationError(
                    f"Node '{node.name}' defines multiple next nodes without routing support."
                )
            for next_node in node.next_nodes:
                if next_node not in names:
                    raise WorkflowConfigurationError(
                        f"Node '{node.name}' points to unknown next node '{next_node}'."
                    )

        policy = workflow.semantic_policy
        if not policy.enabled:
            return workflow

        if policy.insert_after not in names:
            raise WorkflowConfigurationError(
                f"Semantic insert_after node '{policy.insert_after}' is not in workflow '{workflow.workflow_name}'."
            )
        if policy.semantic_node not in names:
            raise WorkflowConfigurationError(
                f"Semantic node '{policy.semantic_node}' is not in workflow '{workflow.workflow_name}'."
            )

        insert_node = node_lookup[policy.insert_after]
        fallback_next = policy.fallback_next or (insert_node.next_nodes[0] if insert_node.next_nodes else None)
        if not fallback_next:
            raise WorkflowConfigurationError(
                f"Workflow '{workflow.workflow_name}' has semantic routing but no fallback next node."
            )
        if fallback_next not in names:
            raise WorkflowConfigurationError(
                f"Semantic fallback node '{fallback_next}' is not in workflow '{workflow.workflow_name}'."
            )
        return replace(workflow, semantic_policy=replace(policy, fallback_next=fallback_next))
