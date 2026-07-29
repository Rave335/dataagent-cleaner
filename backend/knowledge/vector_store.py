"""Chroma vector store wrapper for semantic retrieval."""

from __future__ import annotations

import os
import json
import uuid
from pathlib import Path
from typing import Any

from backend.common.logger import get_logger

logger = get_logger("knowledge.vector_store")

_DEFAULT_SEPARATORS = [
    "\n## ",
    "\n### ",
    "\n#### ",
    "\n\n",
    "\n",
    ". ",
    " ",
    "",
]


class VectorStore:
    _instance: VectorStore | None = None

    def __init__(
        self,
        host: str | None = None,
        port: int | None = None,
        collection_name: str = "dataagent_cleaning",
        auth_token: str | None = None,
    ) -> None:
        self.host = host or os.getenv("CHROMA_HOST", "localhost")
        self.port = port or int(os.getenv("CHROMA_PORT", "8001"))
        self.collection_name = collection_name
        self.auth_token = auth_token or os.getenv("CHROMA_AUTH_TOKEN", "chroma123")
        self.persist_dir = Path(os.getenv("CHROMA_PERSIST_DIR", "./chroma_data"))
        self._client = None
        self._collection = None
        self._parent_documents: dict[str, dict[str, Any]] = {}
        self._parent_index_path = self.persist_dir / self.collection_name / "_parent_documents.json"

    def _build_client(self):
        import chromadb

        settings = None
        headers = None
        if self.auth_token:
            headers = {"Authorization": f"Bearer {self.auth_token}"}

        self.persist_dir.mkdir(parents=True, exist_ok=True)
        return chromadb.HttpClient(host=self.host, port=self.port, settings=settings, headers=headers)

    def _ensure_client(self):
        if self._client is None:
            self._client = self._build_client()
        return self._client

    def _ensure_collection(self):
        if self._collection is not None:
            return self._collection

        client = self._ensure_client()
        self._collection = client.get_or_create_collection(name=self.collection_name)
        self._load_parent_documents()
        return self._collection

    def close(self) -> None:
        if self._client is not None:
            client_close = getattr(self._client, "close", None)
            if callable(client_close):
                client_close()
        self._client = None
        self._collection = None

    @classmethod
    def get_instance(cls) -> VectorStore:
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    @classmethod
    def close_instance(cls) -> None:
        if cls._instance is not None:
            cls._instance.close()
            cls._instance = None

    def ping(self) -> bool:
        try:
            client = self._ensure_client()
            heartbeat = getattr(client, "heartbeat", None)
            if callable(heartbeat):
                heartbeat()
            else:
                client.list_collections(limit=1)
            return True
        except Exception as exc:
            logger.warning("Chroma connectivity check failed: %s", exc)
            return False

    def add_documents(
        self,
        documents: list[str],
        metadatas: list[dict[str, Any]] | None = None,
        ids: list[str] | None = None,
    ) -> list[str]:
        if not documents:
            return []

        collection = self._ensure_collection()
        doc_ids = ids or [str(uuid.uuid4()) for _ in documents]
        collection.add(documents=documents, metadatas=metadatas, ids=doc_ids)
        logger.info("Added %s documents to Chroma collection %s", len(documents), self.collection_name)
        return doc_ids

    def upsert_documents(
        self,
        documents: list[str],
        metadatas: list[dict[str, Any]] | None = None,
        ids: list[str] | None = None,
    ) -> list[str]:
        if not documents:
            return []

        collection = self._ensure_collection()
        doc_ids = ids or [str(uuid.uuid4()) for _ in documents]
        collection.upsert(documents=documents, metadatas=metadatas, ids=doc_ids)
        logger.info("Upserted %s documents to Chroma collection %s", len(documents), self.collection_name)
        return doc_ids

    def query(self, query_text: str, n_results: int = 5, where: dict[str, Any] | None = None) -> list[dict[str, Any]]:
        collection = self._ensure_collection()
        result = collection.query(query_texts=[query_text], n_results=n_results, where=where)

        documents = result.get("documents", [[]])[0]
        metadatas = result.get("metadatas", [[]])[0]
        ids = result.get("ids", [[]])[0]
        distances = result.get("distances", [[]])[0] if result.get("distances") else [None] * len(documents)

        return [
            {
                "id": doc_id,
                "document": document,
                "metadata": metadata,
                "distance": distance,
            }
            for doc_id, document, metadata, distance in zip(ids, documents, metadatas, distances, strict=False)
        ]

    def delete(self, ids: list[str] | None = None, where: dict[str, Any] | None = None) -> None:
        collection = self._ensure_collection()
        collection.delete(ids=ids, where=where)

    def add_parent_document(
        self,
        parent_id: str,
        document: str,
        metadata: dict[str, Any] | None = None,
        chunk_size: int = 800,
        chunk_overlap: int = 120,
    ) -> list[str]:
        chunks = self._split_text(document, chunk_size=chunk_size, chunk_overlap=chunk_overlap)
        chunk_ids = [f"{parent_id}:chunk:{index}" for index, _ in enumerate(chunks)]
        chunk_metadatas = [
            {
                "parent_id": parent_id,
                "chunk_index": index,
                **(metadata or {}),
            }
            for index, _ in enumerate(chunks)
        ]
        self._parent_documents[parent_id] = {"document": document, "metadata": metadata or {}}
        self._save_parent_documents()
        try:
            return self.upsert_documents(documents=chunks, metadatas=chunk_metadatas, ids=chunk_ids)
        except Exception as exc:
            logger.warning("Parent document persisted locally but Chroma upsert failed for %s: %s", parent_id, exc)
            return chunk_ids

    def query_with_parents(
        self,
        query_text: str,
        n_results: int = 5,
        where: dict[str, Any] | None = None,
        include_parent: bool = True,
    ) -> list[dict[str, Any]]:
        hits = self.query(query_text=query_text, n_results=n_results, where=where)
        if not include_parent:
            return hits

        enriched: list[dict[str, Any]] = []
        for hit in hits:
            metadata = hit.get("metadata") or {}
            parent_id = metadata.get("parent_id")
            parent = self._parent_documents.get(parent_id) if parent_id else None
            if parent:
                hit = {
                    **hit,
                    "parent_id": parent_id,
                    "parent_document": parent["document"],
                    "parent_metadata": parent["metadata"],
                }
            enriched.append(hit)
        return enriched

    def _save_parent_documents(self) -> None:
        self._parent_index_path.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(self._parent_documents, ensure_ascii=False, indent=2)
        self._parent_index_path.write_text(payload, encoding="utf-8")

    def _load_parent_documents(self) -> None:
        if self._parent_index_path.exists():
            try:
                self._parent_documents = json.loads(self._parent_index_path.read_text(encoding="utf-8"))
            except Exception as exc:
                logger.warning("Failed to load parent document index: %s", exc)

    @staticmethod
    def _split_text(
        text: str,
        chunk_size: int = 800,
        chunk_overlap: int = 120,
        *,
        separators: list[str] | None = None,
    ) -> list[str]:
        if chunk_size <= 0:
            raise ValueError("chunk_size must be positive.")
        if chunk_overlap < 0 or chunk_overlap >= chunk_size:
            raise ValueError("chunk_overlap must be non-negative and smaller than chunk_size.")

        normalized = text.strip()
        if not normalized:
            return []
        if len(normalized) <= chunk_size:
            return [normalized]

        seps = separators or _DEFAULT_SEPARATORS
        return VectorStore._recursive_split(normalized, seps, chunk_size, chunk_overlap)

    @staticmethod
    def _recursive_split(
        text: str,
        separators: list[str],
        chunk_size: int,
        chunk_overlap: int,
    ) -> list[str]:
        if not separators:
            return VectorStore._fixed_window_split(text, chunk_size, chunk_overlap)

        sep = separators[0]
        remaining_seps = separators[1:]

        if sep == "":
            return VectorStore._fixed_window_split(text, chunk_size, chunk_overlap)

        splits = text.split(sep)

        chunks: list[str] = []
        current: list[str] = []

        for split in splits:
            candidate = sep.join(current + [split]) if current else split
            if len(candidate) <= chunk_size:
                current.append(split)
            else:
                if current:
                    chunks.append(sep.join(current))
                    current = []
                if len(split) > chunk_size:
                    chunks.extend(
                        VectorStore._recursive_split(
                            split, remaining_seps, chunk_size, chunk_overlap
                        )
                    )
                else:
                    current = [split]

        if current:
            chunks.append(sep.join(current))

        if chunk_overlap > 0 and len(chunks) > 1:
            overlapped: list[str] = [chunks[0]]
            for i in range(1, len(chunks)):
                overlap_text = chunks[i - 1][-chunk_overlap:]
                overlapped.append(overlap_text + "\n" + chunks[i])
            return overlapped

        return chunks

    @staticmethod
    def _fixed_window_split(text: str, chunk_size: int, chunk_overlap: int) -> list[str]:
        if len(text) <= chunk_size:
            return [text]
        chunks = []
        start = 0
        while start < len(text):
            end = min(start + chunk_size, len(text))
            chunks.append(text[start:end])
            start += chunk_size - chunk_overlap
        return chunks
