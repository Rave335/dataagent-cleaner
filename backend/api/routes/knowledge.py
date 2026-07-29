"""知识图谱搜索与浏览端点。"""

from __future__ import annotations

import asyncio
import os
import time
from typing import Any

from fastapi import APIRouter, Depends, Query

from backend.api.auth import AuthenticatedUser, get_authenticated_user_id, get_current_user
from backend.common.logger import get_logger
from backend.knowledge.graph_rag import GraphRAG
from backend.knowledge.graph_store import GraphStore
from backend.knowledge.vector_store import VectorStore
from backend.models.schemas import ApiResponse

logger = get_logger("api.knowledge")
router = APIRouter(prefix="/knowledge", tags=["knowledge"])

DEPENDENCY_TIMEOUT_SECONDS = max(float(os.getenv("KNOWLEDGE_CHECK_TIMEOUT_SECONDS", "5.0")), 0.1)
DEPENDENCY_BACKOFF_SECONDS = max(float(os.getenv("KNOWLEDGE_CHECK_BACKOFF_SECONDS", "30")), 1.0)
_dependency_unavailable_until: dict[str, float] = {"neo4j": 0.0, "chroma": 0.0}


def _dependency_unavailable(name: str) -> bool:
    return time.time() < _dependency_unavailable_until.get(name, 0.0)


def _mark_dependency_unavailable(name: str) -> None:
    _dependency_unavailable_until[name] = time.time() + DEPENDENCY_BACKOFF_SECONDS


async def _probe_dependency(name: str, probe: Any) -> str:
    if _dependency_unavailable(name):
        return "error"
    try:
        ok = await asyncio.wait_for(asyncio.to_thread(probe), timeout=DEPENDENCY_TIMEOUT_SECONDS)
        return "ok" if ok else "error"
    except Exception as exc:
        logger.warning("%s probe failed: %s", name, exc)
        _mark_dependency_unavailable(name)
        return "error"


async def _check_services() -> dict[str, str]:
    return {
        "neo4j": await _probe_dependency("neo4j", lambda: GraphStore.get_instance().ping()),
        "chroma": await _probe_dependency("chroma", lambda: VectorStore.get_instance().ping()),
    }


async def _safe_graph_query(store: GraphStore, cypher: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
    if _dependency_unavailable("neo4j"):
        return {"code": 0, "message": "Neo4j unavailable, returning empty data", "data": []}
    try:
        results = await asyncio.wait_for(
            asyncio.to_thread(store.run, cypher, params),
            timeout=DEPENDENCY_TIMEOUT_SECONDS,
        )
        return {"code": 0, "message": "ok", "data": results}
    except Exception as exc:
        logger.warning("Graph query failed: %s", exc)
        _mark_dependency_unavailable("neo4j")
        return {"code": 0, "message": "Neo4j unavailable, returning empty data", "data": []}


@router.get("/search", response_model=ApiResponse)
async def search_knowledge(
    q: str = Query(..., min_length=1, description="搜索关键字"),
    limit: int = Query(5, ge=1, le=20),
    user: AuthenticatedUser = Depends(get_current_user),
) -> dict[str, Any]:
    owner_user_id = str(get_authenticated_user_id(user))
    services = await _check_services()
    degraded = services["neo4j"] == "error" and services["chroma"] == "error"

    if degraded:
        return {
            "code": 0,
            "message": "Neo4j/Chroma unavailable, returning empty context",
            "data": {
                "query": q,
                "generated_queries": [q],
                "reranked_context": [],
                "prompt_context": f"Query: {q}",
                "graph_context": [],
                "vector_context": [],
                "services": services,
                "degraded": True,
            },
        }

    rag = GraphRAG()
    try:
        result = await asyncio.wait_for(
            asyncio.to_thread(rag.retrieve, query=q, owner_user_id=owner_user_id, limit=limit),
            timeout=DEPENDENCY_TIMEOUT_SECONDS * 4,
        )
    except Exception as exc:
        logger.warning("GraphRAG retrieval failed: %s", exc)
        return {
            "code": 0,
            "message": "GraphRAG retrieval degraded",
            "data": {
                "query": q,
                "generated_queries": [q],
                "reranked_context": [],
                "prompt_context": f"Query: {q}",
                "graph_context": [],
                "vector_context": [],
                "services": services,
                "degraded": True,
            },
        }

    return {
        "code": 0,
        "message": "ok",
        "data": {
            "query": result.query,
            "generated_queries": result.generated_queries,
            "reranked_context": result.reranked_context,
            "prompt_context": result.to_prompt_context(),
            "graph_context": result.graph_context,
            "vector_context": result.vector_context,
            "services": services,
            "degraded": degraded,
        },
    }


@router.get("/graph/fields", response_model=ApiResponse)
async def list_graph_fields(
    keyword: str = Query("", description="按名称过滤字段"),
    limit: int = Query(20, ge=1, le=100),
    user: AuthenticatedUser = Depends(get_current_user),
) -> dict[str, Any]:
    owner_user_id = str(get_authenticated_user_id(user))
    store = GraphStore.get_instance()
    if keyword.strip():
        try:
            results = await asyncio.wait_for(
                asyncio.to_thread(
                    store.search_context,
                    keyword,
                    owner_user_id=owner_user_id,
                    limit=limit,
                ),
                timeout=DEPENDENCY_TIMEOUT_SECONDS,
            )
        except Exception as exc:
            logger.warning("Graph search failed: %s", exc)
            _mark_dependency_unavailable("neo4j")
            results = []
        return {"code": 0, "message": "ok", "data": results}

    return await _safe_graph_query(
        store,
        """
        MATCH (d:Dataset {owner_user_id: $owner_user_id})-[:HAS_FIELD]->(f:Field {owner_user_id: $owner_user_id})
        RETURN labels(f) AS labels, properties(f) AS properties
        LIMIT $limit
        """,
        {"owner_user_id": owner_user_id, "limit": limit},
    )


@router.get("/graph/rules", response_model=ApiResponse)
async def list_graph_rules(
    keyword: str = Query("", description="按名称或类型过滤规则"),
    limit: int = Query(20, ge=1, le=100),
    user: AuthenticatedUser = Depends(get_current_user),
) -> dict[str, Any]:
    owner_user_id = str(get_authenticated_user_id(user))
    store = GraphStore.get_instance()
    if keyword.strip():
        try:
            results = await asyncio.wait_for(
                asyncio.to_thread(
                    store.search_context,
                    keyword,
                    owner_user_id=owner_user_id,
                    limit=limit,
                ),
                timeout=DEPENDENCY_TIMEOUT_SECONDS,
            )
        except Exception as exc:
            logger.warning("Graph search failed: %s", exc)
            _mark_dependency_unavailable("neo4j")
            results = []
        return {"code": 0, "message": "ok", "data": results}

    return await _safe_graph_query(
        store,
        """
        MATCH (r:Rule {owner_user_id: $owner_user_id})
        RETURN labels(r) AS labels, properties(r) AS properties
        LIMIT $limit
        """,
        {"owner_user_id": owner_user_id, "limit": limit},
    )


@router.get("/graph/cases", response_model=ApiResponse)
async def list_graph_cases(
    keyword: str = Query("", description="按摘要过滤清洗案例"),
    limit: int = Query(20, ge=1, le=100),
    user: AuthenticatedUser = Depends(get_current_user),
) -> dict[str, Any]:
    owner_user_id = str(get_authenticated_user_id(user))
    store = GraphStore.get_instance()
    if keyword.strip():
        try:
            results = await asyncio.wait_for(
                asyncio.to_thread(
                    store.search_context,
                    keyword,
                    owner_user_id=owner_user_id,
                    limit=limit,
                ),
                timeout=DEPENDENCY_TIMEOUT_SECONDS,
            )
        except Exception as exc:
            logger.warning("Graph search failed: %s", exc)
            _mark_dependency_unavailable("neo4j")
            results = []
        return {"code": 0, "message": "ok", "data": results}

    return await _safe_graph_query(
        store,
        """
        MATCH (c:CleaningCase {owner_user_id: $owner_user_id})
        RETURN labels(c) AS labels, properties(c) AS properties
        LIMIT $limit
        """,
        {"owner_user_id": owner_user_id, "limit": limit},
    )


@router.get("/graph/lineage/{field_id}", response_model=ApiResponse)
async def get_field_lineage(
    field_id: str,
    user: AuthenticatedUser = Depends(get_current_user),
) -> dict[str, Any]:
    owner_user_id = str(get_authenticated_user_id(user))
    store = GraphStore.get_instance()
    return await _safe_graph_query(
        store,
        """
        MATCH (f:Field {id: $field_id, owner_user_id: $owner_user_id})
        OPTIONAL MATCH (f)<-[:APPLIES_TO]-(r:Rule {owner_user_id: $owner_user_id})
        OPTIONAL MATCH (f)<-[:TOUCHED_FIELD]-(c:CleaningCase {owner_user_id: $owner_user_id})
        OPTIONAL MATCH (d:Dataset {owner_user_id: $owner_user_id})-[:HAS_FIELD]->(f)
        RETURN properties(f) AS field,
               collect(DISTINCT properties(r)) AS rules,
               collect(DISTINCT properties(c)) AS cases,
               collect(DISTINCT properties(d)) AS datasets
        """,
        {"field_id": field_id, "owner_user_id": owner_user_id},
    )
