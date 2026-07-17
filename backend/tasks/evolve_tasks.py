"""Celery tasks for rule evolution and knowledge graph updates."""

from __future__ import annotations

import asyncio
import uuid
from typing import Any

from backend.agents import AgentContext, EvolverAgent
from backend.common.logger import get_logger
from backend.core import MetaAgent
from backend.knowledge.graph_rag import GraphRAG
from backend.tasks.celery_app import celery_app

logger = get_logger("tasks.evolve_tasks")

_graph_rag = GraphRAG()


async def _run_evolution_async() -> dict[str, Any]:
    meta_agent = MetaAgent()
    workflow = meta_agent.load_workflow("default_clean_flow")
    evolver = EvolverAgent(memory=None)
    context = AgentContext(
        task_id=f"bootstrap:{uuid.uuid4()}",
        dataset_id="bootstrap_dataset",
        workflow_name=workflow.workflow_name,
    )
    result = await evolver.run(
        payload={
            "dataset_id": "bootstrap_dataset",
            "profile": {
                "columns": {},
                "row_count": 0,
                "quality": {},
            },
            "rule_result": {"results": []},
            "sanitizer_result": {"report": []},
            "semantic_result": {"results": []},
            "quality_report": {},
        },
        context=context,
    )
    return {
        "workflow_name": workflow.workflow_name,
        "engine_policy": workflow.engine_policy,
        "semantic_policy": workflow.semantic_policy.__dict__,
        "evolver_result": result.output,
        "status": "ok",
    }


@celery_app.task(name="backend.tasks.evolve_tasks.run_evolution", autoretry_for=(Exception,), retry_backoff=True, max_retries=3)
def run_evolution() -> dict[str, Any]:
    try:
        return asyncio.run(_run_evolution_async())
    except Exception as exc:
        logger.exception("run_evolution failed")
        raise exc


@celery_app.task(name="backend.tasks.evolve_tasks.update_knowledge_graph", autoretry_for=(Exception,), retry_backoff=True, max_retries=3)
def update_knowledge_graph() -> dict[str, Any]:
    try:
        meta_agent = MetaAgent()
        workflow = meta_agent.load_workflow("default_clean_flow")
        graph_state = {
            "workflow_name": workflow.workflow_name,
            "node_names": list(workflow.node_names),
            "entry_point": workflow.entry_point,
        }
        try:
            _graph_rag.index_case(
                case_id=f"graph-update:{uuid.uuid4()}",
                task_id=f"graph-update:{uuid.uuid4()}",
                summary=f"Workflow snapshot: {graph_state}",
                metadata={"kind": "workflow_snapshot"},
            )
            return {"status": "ok", "graph_state": graph_state, "indexed": True}
        except Exception as exc:
            logger.warning("Knowledge graph update degraded: %s", exc)
            return {"status": "degraded", "graph_state": graph_state, "indexed": False, "warning": str(exc)}
    except Exception as exc:
        logger.exception("update_knowledge_graph failed")
        raise exc
