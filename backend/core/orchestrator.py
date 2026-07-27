"""LangGraph orchestrator for YAML-driven cleaning workflows."""

from __future__ import annotations

import time
from typing import Any

from langgraph.graph import END, StateGraph

from backend.agents import (
    AgentContext,
    EvolverAgent,
    ProfilerAgent,
    RuleCallerAgent,
    SanitizerAgent,
    SemanticCallerAgent,
    ValidatorAgent,
)
from backend.core.graph_state import (
    CleaningGraphState,
    append_error,
    append_history,
    initial_state,
    mark_node_running,
    write_node_progress,
)
from backend.common.logger import get_logger
from backend.core.meta_agent import MetaAgent, WorkflowConfigurationError, WorkflowDefinition
from backend.knowledge.memory import MemoryBlackboard

logger = get_logger("core.orchestrator")


class CleaningOrchestrator:
    def __init__(
        self,
        profiler: ProfilerAgent | None = None,
        sanitizer: SanitizerAgent | None = None,
        rule_caller: RuleCallerAgent | None = None,
        semantic_caller: SemanticCallerAgent | None = None,
        validator: ValidatorAgent | None = None,
        evolver: EvolverAgent | None = None,
        memory: MemoryBlackboard | None = None,
        meta_agent: MetaAgent | None = None,
        enable_knowledge_writeback: bool = True,
    ) -> None:
        self.memory = memory
        self.profiler = profiler or ProfilerAgent(memory=memory)
        self.sanitizer = sanitizer or SanitizerAgent(memory=memory)
        self.rule_caller = rule_caller or RuleCallerAgent(memory=memory)
        self.semantic_caller = semantic_caller or SemanticCallerAgent(memory=memory)
        self.validator = validator or ValidatorAgent(memory=memory)
        self.evolver = evolver or EvolverAgent(memory=memory, enable_remote_writeback=enable_knowledge_writeback)
        self.meta_agent = meta_agent or MetaAgent()
        self._node_handlers = {
            "profiler": self._profile_node,
            "rule_caller": self._rule_node,
            "semantic_caller": self._semantic_node,
            "sanitizer": self._sanitize_node,
            "validator": self._validate_node,
            "evolver": self._evolver_node,
        }
        self._graph_cache: dict[str, Any] = {}

    def _build_graph(self, workflow: WorkflowDefinition):
        graph = StateGraph(CleaningGraphState)
        for node_name in workflow.node_names:
            handler = self._node_handlers.get(node_name)
            if handler is None:
                raise WorkflowConfigurationError(
                    f"Workflow '{workflow.workflow_name}' references unsupported node '{node_name}'."
                )
            graph.add_node(node_name, handler)

        graph.set_entry_point(workflow.entry_point)
        for node in workflow.topology:
            if workflow.semantic_policy.enabled and node.name == workflow.semantic_policy.insert_after:
                graph.add_conditional_edges(
                    node.name,
                    self._build_semantic_router(workflow),
                    {
                        workflow.semantic_policy.semantic_node: workflow.semantic_policy.semantic_node,
                        workflow.semantic_policy.fallback_next: workflow.semantic_policy.fallback_next,
                    },
                )
                continue

            if not node.next_nodes:
                graph.add_edge(node.name, END)
                continue

            graph.add_edge(node.name, node.next_nodes[0])
        return graph.compile()

    def _get_graph(self, workflow_name: str):
        if workflow_name not in self._graph_cache:
            workflow = self.meta_agent.load_workflow(workflow_name)
            self._graph_cache[workflow_name] = self._build_graph(workflow)
        return self._graph_cache[workflow_name]

    async def run(
        self,
        task_id: str,
        dataframe: Any | None = None,
        input_path: str | None = None,
        output_path: str | None = None,
        file_type: str | None = None,
        execution_engine: str | None = None,
        workflow_name: str | None = "default_clean_flow",
        dataset_id: str | None = None,
        sanitizer_strategy: str | None = None,
        confirmed_rules: list[dict[str, Any]] | None = None,
        owner_user_id: str | None = None,
    ) -> CleaningGraphState:
        self._sanitizer_strategy = sanitizer_strategy or "none"
        selected_workflow = workflow_name or "default_clean_flow"
        state = initial_state(
            task_id=task_id,
            owner_user_id=owner_user_id,
            dataframe=dataframe,
            input_path=input_path,
            output_path=output_path,
            file_type=file_type,
            execution_engine=execution_engine,
            workflow_name=selected_workflow,
            dataset_id=dataset_id,
            confirmed_rules=confirmed_rules,
        )
        graph = self._get_graph(selected_workflow)
        started = time.perf_counter()
        result = await graph.ainvoke(state)
        elapsed = int((time.perf_counter() - started) * 1000)
        logger.info("Workflow %s completed in %d ms (task=%s)", selected_workflow, elapsed, task_id)
        return result

    def _context(self, state: CleaningGraphState) -> AgentContext:
        return AgentContext(
            task_id=state["task_id"],
            owner_user_id=state.get("owner_user_id"),
            dataset_id=state.get("dataset_id"),
            workflow_name=state.get("workflow_name"),
        )

    async def _profile_node(self, state: CleaningGraphState) -> CleaningGraphState:
        mark_node_running(state, "profiler")
        await write_node_progress(state["task_id"], state.get("node_history", []))
        payload = self._base_payload(state)
        result = await self.profiler.run(payload, self._context(state))
        logger.info("profiler done in %d ms", result.duration_ms)
        state["profile"] = result.output
        workflow = self.meta_agent.load_workflow(state.get("workflow_name") or "default_clean_flow")
        selected_engine = state.get("execution_engine") or self.meta_agent.select_execution_engine(workflow, result.output)
        state["execution_engine"] = selected_engine
        append_history(
            state,
            "profiler",
            result.status,
            {"duration_ms": result.duration_ms, "execution_engine": state.get("execution_engine")},
        )
        if not result.ok:
            append_error(state, "profiler", result.error or "unknown error")
        await write_node_progress(state["task_id"], state.get("node_history", []))
        return state

    async def _sanitize_node(self, state: CleaningGraphState) -> CleaningGraphState:
        mark_node_running(state, "sanitizer")
        await write_node_progress(state["task_id"], state.get("node_history", []))
        strategy = getattr(self, "_sanitizer_strategy", "none")
        if strategy == "none":
            state["sanitizer_result"] = {"detected_columns": {}, "report": [], "strategy": "none"}
            append_history(state, "sanitizer", "success", {"skipped": True})
            await write_node_progress(state["task_id"], state.get("node_history", []))
            return state

        rule_processed_columns = self._extract_rule_columns(state)
        payload = {
            **self._base_payload(state),
            "return_dataframe": True,
            "strategy": strategy,
            "exclude_columns": rule_processed_columns,
        }
        result = await self.sanitizer.run(payload, self._context(state))
        logger.info("sanitizer done in %d ms", result.duration_ms)
        state["sanitizer_result"] = self._without_dataframe(result.output)
        self._update_dataframe_from_output(state, result.output)
        append_history(state, "sanitizer", result.status, {"duration_ms": result.duration_ms})
        if not result.ok:
            append_error(state, "sanitizer", result.error or "unknown error")
        await write_node_progress(state["task_id"], state.get("node_history", []))
        return state

    async def _rule_node(self, state: CleaningGraphState) -> CleaningGraphState:
        mark_node_running(state, "rule_caller")
        await write_node_progress(state["task_id"], state.get("node_history", []))
        payload = {
            **self._base_payload(state),
            "return_dataframe": True,
            "workflow": state.get("workflow_name"),
        }
        confirmed_rules = state.get("confirmed_rules")
        if confirmed_rules:
            payload["rules"] = confirmed_rules
        result = await self.rule_caller.run(payload, self._context(state))
        logger.info("rule_caller done in %d ms", result.duration_ms)
        state["rule_result"] = self._without_dataframe(result.output)
        self._update_dataframe_from_output(state, result.output)
        append_history(state, "rule_caller", result.status, {"duration_ms": result.duration_ms})
        if not result.ok:
            append_error(state, "rule_caller", result.error or "unknown error")
        await write_node_progress(state["task_id"], state.get("node_history", []))
        return state

    async def _validate_node(self, state: CleaningGraphState) -> CleaningGraphState:
        mark_node_running(state, "validator")
        await write_node_progress(state["task_id"], state.get("node_history", []))
        payload = {
            **self._base_payload(state),
            "original_dataframe": state.get("original_dataframe"),
            "rule_results": state.get("rule_result", {}).get("results", []),
            "sanitizer_report": state.get("sanitizer_result", {}).get("report", []),
            "semantic_results": state.get("semantic_result", {}).get("results", []),
        }
        result = await self.validator.run(payload, self._context(state))
        logger.info("validator done in %d ms", result.duration_ms)
        state["quality_report"] = result.output
        append_history(state, "validator", result.status, {"duration_ms": result.duration_ms})
        if not result.ok:
            append_error(state, "validator", result.error or "unknown error")
        await write_node_progress(state["task_id"], state.get("node_history", []))
        return state

    async def _semantic_node(self, state: CleaningGraphState) -> CleaningGraphState:
        mark_node_running(state, "semantic_caller")
        await write_node_progress(state["task_id"], state.get("node_history", []))
        payload = {
            **self._base_payload(state),
            "query": self._semantic_query(state),
        }
        result = await self.semantic_caller.run(payload, self._context(state))
        logger.info("semantic_caller done in %d ms", result.duration_ms)
        state["semantic_result"] = result.output
        append_history(state, "semantic_caller", result.status, {"duration_ms": result.duration_ms})
        if not result.ok:
            append_error(state, "semantic_caller", result.error or "unknown error")
        await write_node_progress(state["task_id"], state.get("node_history", []))
        return state

    async def _evolver_node(self, state: CleaningGraphState) -> CleaningGraphState:
        mark_node_running(state, "evolver")
        await write_node_progress(state["task_id"], state.get("node_history", []))
        payload = {
            "dataset_id": state.get("dataset_id"),
            "profile": state.get("profile", {}),
            "rule_result": state.get("rule_result", {}),
            "sanitizer_result": state.get("sanitizer_result", {}),
            "semantic_result": state.get("semantic_result", {}),
            "quality_report": state.get("quality_report", {}),
            "dataframe": state.get("dataframe"),
            "output_path": state.get("output_path"),
        }
        result = await self.evolver.run(payload, self._context(state))
        logger.info("evolver done in %d ms (writeback=%s)", result.duration_ms, self.evolver.enable_remote_writeback)
        state["evolver_result"] = result.output
        append_history(state, "evolver", result.status, {"duration_ms": result.duration_ms})
        if not result.ok:
            append_error(state, "evolver", result.error or "unknown error")
        await write_node_progress(state["task_id"], state.get("node_history", []))
        return state

    @staticmethod
    def _base_payload(state: CleaningGraphState) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "dataframe": state.get("dataframe"),
            "input_path": state.get("input_path"),
            "file_type": state.get("file_type"),
        }
        return {key: value for key, value in payload.items() if value is not None}

    def _build_semantic_router(self, workflow: WorkflowDefinition):
        def route(state: CleaningGraphState) -> str:
            if self.meta_agent.should_run_semantic(state, workflow):
                return workflow.semantic_policy.semantic_node
            return str(workflow.semantic_policy.fallback_next)

        return route

    @staticmethod
    def _semantic_query(state: CleaningGraphState) -> str:
        profile = state.get("profile", {})
        columns = list((profile.get("columns") or {}).keys())[:10]
        return f"Provide semantic cleaning suggestions for columns: {', '.join(columns)}"

    @staticmethod
    def _extract_rule_columns(state: CleaningGraphState) -> list[str]:
        """Extract column names that were processed by rules to exclude from sanitizer."""
        columns: set[str] = set()
        rule_result = state.get("rule_result") or {}
        for entry in rule_result.get("results") or []:
            details = entry.get("details") or {}
            col = details.get("column")
            cols = details.get("columns")
            if col:
                columns.add(col)
            if cols:
                columns.update(cols)
        return list(columns)

    @staticmethod
    def _without_dataframe(output: dict[str, Any]) -> dict[str, Any]:
        return {key: value for key, value in output.items() if key != "dataframe"}

    @staticmethod
    def _update_dataframe_from_output(state: CleaningGraphState, output: dict[str, Any]) -> None:
        dataframe = output.get("dataframe")
        if dataframe is not None:
            state["dataframe"] = dataframe
