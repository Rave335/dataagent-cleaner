from __future__ import annotations

from typing import Any

from backend.knowledge.graph_rag import GraphRAG


class FakeGraphStore:
    def __init__(self) -> None:
        self.search_calls: list[dict[str, Any]] = []
        self.field_calls: list[dict[str, Any]] = []

    def search_context(
        self,
        keyword: str,
        *,
        owner_user_id: str,
        limit: int,
    ) -> list[dict[str, Any]]:
        self.search_calls.append(
            {
                "keyword": keyword,
                "owner_user_id": owner_user_id,
                "limit": limit,
            }
        )
        return []

    def upsert_field(self, **kwargs: Any) -> None:
        self.field_calls.append(kwargs)


class FakeVectorStore:
    def __init__(self) -> None:
        self.query_calls: list[dict[str, Any]] = []
        self.parent_calls: list[dict[str, Any]] = []

    def query_with_parents(self, **kwargs: Any) -> list[dict[str, Any]]:
        self.query_calls.append(kwargs)
        return []

    def add_parent_document(self, **kwargs: Any) -> list[str]:
        self.parent_calls.append(kwargs)
        return ["mock-chunk"]


def test_graph_rag_scopes_vector_and_graph_queries_to_owner() -> None:
    graph_store = FakeGraphStore()
    vector_store = FakeVectorStore()
    owner_user_id = "00000000-0000-0000-0000-000000000011"
    rag = GraphRAG(graph_store=graph_store, vector_store=vector_store)

    rag.retrieve(
        query="email normalization",
        owner_user_id=owner_user_id,
        limit=3,
        multi_query=False,
    )

    assert graph_store.search_calls == [
        {
            "keyword": "email normalization",
            "owner_user_id": owner_user_id,
            "limit": 3,
        }
    ]
    assert vector_store.query_calls[0]["where"] == {"owner_user_id": owner_user_id}


def test_graph_rag_writes_owner_metadata_to_knowledge_documents() -> None:
    graph_store = FakeGraphStore()
    vector_store = FakeVectorStore()
    owner_user_id = "00000000-0000-0000-0000-000000000011"
    rag = GraphRAG(graph_store=graph_store, vector_store=vector_store)

    rag.index_field(
        dataset_id="dataset-1",
        field_id="dataset-1:email",
        name="email",
        owner_user_id=owner_user_id,
    )

    assert graph_store.field_calls[0]["owner_user_id"] == owner_user_id
    assert vector_store.parent_calls[0]["metadata"]["owner_user_id"] == owner_user_id
