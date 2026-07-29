"""GraphRAG facade with multi-query recall, parent documents, reranking, and knowledge writeback."""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass, field
from typing import Any

from backend.common.logger import get_logger
from backend.knowledge.graph_store import GraphStore
from backend.knowledge.vector_store import VectorStore

logger = get_logger("knowledge.graph_rag")


@dataclass
class RetrievalResult:
    query: str
    generated_queries: list[str] = field(default_factory=list)
    graph_context: list[dict[str, Any]] = field(default_factory=list)
    vector_context: list[dict[str, Any]] = field(default_factory=list)
    reranked_context: list[dict[str, Any]] = field(default_factory=list)

    def to_prompt_context(self, max_chars: int = 6000) -> str:
        sections: list[str] = [f"Query: {self.query}"]
        if self.generated_queries:
            sections.append(f"Generated queries: {self.generated_queries}")

        if self.reranked_context:
            sections.append("Retrieved context:")
            for item in self.reranked_context:
                source = item.get("source")
                content = item.get("content", "")
                metadata = item.get("metadata") or {}
                sections.append(f"- source={source}; score={item.get('score')}; content={content}; metadata={metadata}")
        else:
            if self.graph_context:
                sections.append("Graph context:")
                for item in self.graph_context:
                    sections.append(f"- {item}")
            if self.vector_context:
                sections.append("Vector context:")
                for item in self.vector_context:
                    document = item.get("document", "")
                    metadata = item.get("metadata") or {}
                    sections.append(f"- {document} | metadata={metadata}")

        return "\n".join(sections)[:max_chars]


class GraphRAG:
    QUERY_SYNONYMS = {
        "手机号": ["手机", "联系电话", "phone", "mobile"],
        "邮箱": ["email", "mail", "电子邮件"],
        "身份证": ["identity", "id_card", "证件号"],
        "去重": ["duplicate", "deduplicate", "重复"],
        "脱敏": ["mask", "sanitize", "pii"],
        "日期": ["date", "datetime", "时间"],
    }

    def __init__(self, graph_store: GraphStore | None = None, vector_store: VectorStore | None = None) -> None:
        self.graph_store = graph_store or GraphStore()
        self.vector_store = vector_store or VectorStore()

    def retrieve(
        self,
        query: str,
        limit: int = 5,
        multi_query: bool = True,
        include_parent: bool = True,
        owner_user_id: str | None = None,
    ) -> RetrievalResult:
        owner = self._require_owner_user_id(owner_user_id)
        generated_queries = self.generate_queries(query) if multi_query else [query]
        graph_context = self._retrieve_graph(generated_queries, owner_user_id=owner, limit=limit)
        vector_context = self._retrieve_vector(
            generated_queries,
            owner_user_id=owner,
            limit=limit,
            include_parent=include_parent,
        )
        reranked_context = self._rerank(query=query, graph_context=graph_context, vector_context=vector_context)[:limit]

        return RetrievalResult(
            query=query,
            generated_queries=generated_queries,
            graph_context=graph_context,
            vector_context=vector_context,
            reranked_context=reranked_context,
        )

    def build_prompt_context(
        self,
        query: str,
        limit: int = 5,
        max_chars: int = 6000,
        owner_user_id: str | None = None,
    ) -> str:
        return self.retrieve(
            query=query,
            owner_user_id=owner_user_id,
            limit=limit,
        ).to_prompt_context(max_chars=max_chars)

    def generate_queries(self, query: str) -> list[str]:
        variants = [query]
        lowered = query.lower()
        for key, synonyms in self.QUERY_SYNONYMS.items():
            if key in query or any(synonym.lower() in lowered for synonym in synonyms):
                variants.extend(f"{query} {synonym}" for synonym in synonyms)

        tokens = re.findall(r"[\w\u4e00-\u9fff]+", query)
        if len(tokens) > 1:
            variants.extend(tokens)

        return self._unique_strings(variants)[:8]

    def index_field(
        self,
        dataset_id: str,
        field_id: str,
        name: str,
        semantic_type: str | None = None,
        metadata: dict[str, Any] | None = None,
        owner_user_id: str | None = None,
    ) -> None:
        owner = self._require_owner_user_id(owner_user_id)
        self.graph_store.upsert_field(
            owner_user_id=owner,
            field_id=field_id,
            dataset=dataset_id,
            name=name,
            semantic_type=semantic_type,
        )
        document = f"Field {name} in dataset {dataset_id}; semantic_type={semantic_type}; metadata={metadata or {}}"
        payload = {
            **(metadata or {}),
            "kind": "field",
            "owner_user_id": owner,
            "dataset_id": dataset_id,
            "field_id": field_id,
            "name": name,
        }
        self.vector_store.add_parent_document(
            parent_id=self._parent_document_id(owner, "field", field_id),
            document=document,
            metadata=payload,
        )

    def index_rule(
        self,
        rule_id: str,
        name: str,
        rule_type: str,
        definition: dict[str, Any],
        field_ids: list[str] | None = None,
        owner_user_id: str | None = None,
    ) -> None:
        owner = self._require_owner_user_id(owner_user_id)
        document = f"Rule {name} ({rule_type}): {definition}"
        metadata = {
            "kind": "rule",
            "owner_user_id": owner,
            "rule_id": rule_id,
            "rule_type": rule_type,
            "name": name,
        }
        self.graph_store.upsert_rule(
            owner_user_id=owner,
            rule_id=rule_id,
            name=name,
            rule_type=rule_type,
            definition=definition,
        )
        for field_id in field_ids or []:
            self.graph_store.link_rule_to_field(
                owner_user_id=owner,
                rule_id=rule_id,
                field_id=field_id,
            )
        self.vector_store.add_parent_document(
            parent_id=self._parent_document_id(owner, "rule", rule_id),
            document=document,
            metadata=metadata,
        )

    def index_case(
        self,
        case_id: str,
        task_id: str,
        summary: str,
        metadata: dict[str, Any] | None = None,
        fields: list[str] | None = None,
        rules: list[str] | None = None,
        owner_user_id: str | None = None,
    ) -> None:
        owner = self._require_owner_user_id(owner_user_id)
        payload = {
            **(metadata or {}),
            "kind": "case",
            "owner_user_id": owner,
            "case_id": case_id,
            "task_id": task_id,
            "field_count": len(fields or []),
            "rule_count": len(rules or []),
        }
        self.graph_store.record_cleaning_case(
            owner_user_id=owner,
            case_id=case_id,
            task_id=task_id,
            summary=summary,
            fields=fields or [],
            rules=rules or [],
        )
        self.vector_store.add_parent_document(
            parent_id=self._parent_document_id(owner, "case", case_id),
            document=summary,
            metadata=payload,
        )

    def close(self) -> None:
        self.graph_store.close()
        if self.vector_store is not None:
            self.vector_store.close()

    def _retrieve_graph(
        self,
        queries: list[str],
        *,
        owner_user_id: str,
        limit: int,
    ) -> list[dict[str, Any]]:
        results: list[dict[str, Any]] = []
        for query in queries:
            try:
                for item in self.graph_store.search_context(
                    query,
                    owner_user_id=owner_user_id,
                    limit=limit,
                ):
                    item["_query"] = query
                    results.append(item)
            except Exception as exc:
                logger.warning("Graph retrieval failed for query %s: %s", query, exc)
        return self._dedupe_graph(results)

    def _retrieve_vector(
        self,
        queries: list[str],
        *,
        owner_user_id: str,
        limit: int,
        include_parent: bool,
    ) -> list[dict[str, Any]]:
        results: list[dict[str, Any]] = []
        for query in queries:
            try:
                for item in self.vector_store.query_with_parents(
                    query_text=query,
                    n_results=limit,
                    where={"owner_user_id": owner_user_id},
                    include_parent=include_parent,
                ):
                    item["_query"] = query
                    results.append(item)
            except Exception as exc:
                logger.warning("Vector retrieval failed for query %s: %s", query, exc)
        return self._dedupe_vector(results)

    def _rerank(
        self,
        query: str,
        graph_context: list[dict[str, Any]],
        vector_context: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        query_terms = set(re.findall(r"[\w\u4e00-\u9fff]+", query.lower()))
        candidates: list[dict[str, Any]] = []

        for item in graph_context:
            content = str(item.get("properties", item))
            candidates.append(
                {
                    "source": "graph",
                    "content": content,
                    "metadata": {"labels": item.get("labels"), "query": item.get("_query")},
                    "score": self._lexical_score(content, query_terms) + 0.15,
                }
            )

        for item in vector_context:
            parent_document = item.get("parent_document")
            content = parent_document or item.get("document", "")
            distance = item.get("distance")
            vector_score = 1.0 / (1.0 + float(distance)) if distance is not None else 0.5
            candidates.append(
                {
                    "source": "vector",
                    "content": content,
                    "metadata": {
                        **(item.get("metadata") or {}),
                        "id": item.get("id"),
                        "parent_id": item.get("parent_id"),
                        "query": item.get("_query"),
                    },
                    "score": round(vector_score + self._lexical_score(content, query_terms), 4),
                }
            )

        return sorted(self._dedupe_candidates(candidates), key=lambda item: item["score"], reverse=True)

    @staticmethod
    def _lexical_score(content: str, query_terms: set[str]) -> float:
        if not query_terms:
            return 0.0
        lowered = content.lower()
        matched = sum(1 for term in query_terms if term and term.lower() in lowered)
        return round(matched / len(query_terms), 4)

    @staticmethod
    def _dedupe_graph(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
        seen: set[str] = set()
        deduped: list[dict[str, Any]] = []
        for item in items:
            key = str(item.get("properties", item))
            if key in seen:
                continue
            seen.add(key)
            deduped.append(item)
        return deduped

    @staticmethod
    def _dedupe_vector(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
        seen: set[str] = set()
        deduped: list[dict[str, Any]] = []
        for item in items:
            key = item.get("parent_id") or item.get("id") or item.get("document", "")
            if key in seen:
                continue
            seen.add(str(key))
            deduped.append(item)
        return deduped

    @staticmethod
    def _dedupe_candidates(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
        seen: set[str] = set()
        deduped: list[dict[str, Any]] = []
        for item in items:
            key = f"{item.get('source')}:{item.get('content')}"
            if key in seen:
                continue
            seen.add(key)
            deduped.append(item)
        return deduped

    @staticmethod
    def _unique_strings(values: list[str]) -> list[str]:
        seen: set[str] = set()
        unique: list[str] = []
        for value in values:
            normalized = value.strip()
            if not normalized or normalized in seen:
                continue
            seen.add(normalized)
            unique.append(normalized)
        return unique

    @staticmethod
    def _require_owner_user_id(owner_user_id: str | None) -> str:
        try:
            return str(uuid.UUID(str(owner_user_id)))
        except (TypeError, ValueError, AttributeError) as exc:
            raise ValueError("owner_user_id must be a valid UUID") from exc

    @staticmethod
    def _parent_document_id(owner_user_id: str, kind: str, resource_id: str) -> str:
        return f"{owner_user_id}:{kind}:{resource_id}"
