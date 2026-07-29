"""Neo4j graph store for rules, lineage, and cleaning cases."""

from __future__ import annotations

import os
import uuid
from collections.abc import Iterable
from datetime import date, datetime, time
from typing import Any

from neo4j import GraphDatabase
from neo4j.exceptions import Neo4jError
from neo4j.time import Date as NeoDate, DateTime as NeoDateTime, Time as NeoTime

from backend.common.logger import get_logger

logger = get_logger("knowledge.graph_store")


class GraphStore:
    _instance: GraphStore | None = None

    def __init__(
        self,
        uri: str | None = None,
        user: str | None = None,
        password: str | None = None,
        database: str | None = None,
    ) -> None:
        self.uri = uri or os.getenv("NEO4J_URI", "bolt://localhost:7687")
        self.user = user or os.getenv("NEO4J_USER", "neo4j")
        self.password = password or os.getenv("NEO4J_PASSWORD", "neo4j123")
        self.database = database or os.getenv("NEO4J_DATABASE", "neo4j")
        self._driver = GraphDatabase.driver(self.uri, auth=(self.user, self.password))

    def close(self) -> None:
        self._driver.close()

    @classmethod
    def get_instance(cls) -> GraphStore:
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
            self._driver.verify_connectivity()
            return True
        except Exception as exc:
            logger.warning("Neo4j connectivity check failed: %s", exc)
            return False

    def run(self, query: str, parameters: dict[str, Any] | None = None) -> list[dict[str, Any]]:
        try:
            with self._driver.session(database=self.database) as session:
                result = session.run(query, parameters or {})
                return [_serialize_neo4j_value(record.data()) for record in result]
        except Neo4jError as exc:
            logger.error("Neo4j query failed: %s", exc)
            raise

    def ensure_constraints(self) -> None:
        statements = [
            "CREATE CONSTRAINT rule_id IF NOT EXISTS FOR (n:Rule) REQUIRE n.id IS UNIQUE",
            "CREATE CONSTRAINT field_id IF NOT EXISTS FOR (n:Field) REQUIRE n.id IS UNIQUE",
            "CREATE CONSTRAINT dataset_id IF NOT EXISTS FOR (n:Dataset) REQUIRE n.id IS UNIQUE",
            "CREATE CONSTRAINT case_id IF NOT EXISTS FOR (n:CleaningCase) REQUIRE n.id IS UNIQUE",
        ]
        for statement in statements:
            self.run(statement)

    def upsert_rule(
        self,
        *,
        owner_user_id: str,
        rule_id: str,
        name: str,
        rule_type: str,
        definition: dict[str, Any],
    ) -> None:
        owner = self._normalize_owner_user_id(owner_user_id)
        self.run(
            """
            MERGE (r:Rule {id: $id})
            SET r.owner_user_id = $owner_user_id,
                r.name = $name,
                r.type = $type,
                r.definition = $definition,
                r.updated_at = datetime()
            """,
            {
                "id": self._scoped_id(owner, rule_id),
                "owner_user_id": owner,
                "name": name,
                "type": rule_type,
                "definition": definition,
            },
        )

    def upsert_field(
        self,
        *,
        owner_user_id: str,
        field_id: str,
        dataset: str,
        name: str,
        semantic_type: str | None = None,
    ) -> None:
        owner = self._normalize_owner_user_id(owner_user_id)
        self.run(
            """
            MERGE (d:Dataset {id: $dataset_id})
            SET d.owner_user_id = $owner_user_id,
                d.name = $dataset
            MERGE (f:Field {id: $field_id})
            SET f.owner_user_id = $owner_user_id,
                f.name = $name,
                f.semantic_type = $semantic_type,
                f.updated_at = datetime()
            MERGE (d)-[:HAS_FIELD]->(f)
            """,
            {
                "owner_user_id": owner,
                "dataset_id": self._scoped_id(owner, dataset),
                "field_id": self._scoped_id(owner, field_id),
                "dataset": dataset,
                "name": name,
                "semantic_type": semantic_type,
            },
        )

    def link_rule_to_field(
        self,
        *,
        owner_user_id: str,
        rule_id: str,
        field_id: str,
        relation: str = "APPLIES_TO",
    ) -> None:
        if not relation.isidentifier():
            raise ValueError("Neo4j relation type must be an identifier.")
        owner = self._normalize_owner_user_id(owner_user_id)
        self.run(
            f"""
            MATCH (r:Rule {{id: $rule_id, owner_user_id: $owner_user_id}})
            MATCH (f:Field {{id: $field_id, owner_user_id: $owner_user_id}})
            MERGE (r)-[:{relation}]->(f)
            """,
            {
                "owner_user_id": owner,
                "rule_id": self._scoped_id(owner, rule_id),
                "field_id": self._scoped_id(owner, field_id),
            },
        )

    def record_cleaning_case(
        self,
        *,
        owner_user_id: str,
        case_id: str,
        task_id: str,
        summary: str,
        fields: Iterable[str] | None = None,
        rules: Iterable[str] | None = None,
    ) -> None:
        owner = self._normalize_owner_user_id(owner_user_id)
        scoped_case_id = self._scoped_id(owner, case_id)
        self.run(
            """
            MERGE (c:CleaningCase {id: $case_id})
            SET c.owner_user_id = $owner_user_id,
                c.task_id = $task_id,
                c.summary = $summary,
                c.updated_at = datetime()
            """,
            {
                "case_id": scoped_case_id,
                "owner_user_id": owner,
                "task_id": task_id,
                "summary": summary,
            },
        )
        for field_id in fields or []:
            self.run(
                """
                MATCH (c:CleaningCase {id: $case_id, owner_user_id: $owner_user_id})
                MATCH (f:Field {id: $field_id, owner_user_id: $owner_user_id})
                MERGE (c)-[:TOUCHED_FIELD]->(f)
                """,
                {
                    "case_id": scoped_case_id,
                    "field_id": self._scoped_id(owner, field_id),
                    "owner_user_id": owner,
                },
            )
        for rule_id in rules or []:
            self.run(
                """
                MATCH (c:CleaningCase {id: $case_id, owner_user_id: $owner_user_id})
                MATCH (r:Rule {id: $rule_id, owner_user_id: $owner_user_id})
                MERGE (c)-[:USED_RULE]->(r)
                """,
                {
                    "case_id": scoped_case_id,
                    "rule_id": self._scoped_id(owner, rule_id),
                    "owner_user_id": owner,
                },
            )

    def search_context(
        self,
        keyword: str,
        *,
        owner_user_id: str,
        limit: int = 10,
    ) -> list[dict[str, Any]]:
        owner = self._normalize_owner_user_id(owner_user_id)
        return self.run(
            """
            MATCH (n {owner_user_id: $owner_user_id})
            WHERE any(value IN [n.name, n.summary, n.type] WHERE value IS NOT NULL AND toLower(value) CONTAINS toLower($keyword))
            RETURN labels(n) AS labels, properties(n) AS properties
            LIMIT $limit
            """,
            {"owner_user_id": owner, "keyword": keyword, "limit": limit},
        )

    @staticmethod
    def _normalize_owner_user_id(owner_user_id: str) -> str:
        try:
            return str(uuid.UUID(str(owner_user_id)))
        except (TypeError, ValueError, AttributeError) as exc:
            raise ValueError("owner_user_id must be a valid UUID") from exc

    @staticmethod
    def _scoped_id(owner_user_id: str, resource_id: str) -> str:
        return f"{owner_user_id}:{resource_id}"


def _serialize_neo4j_value(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: _serialize_neo4j_value(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_serialize_neo4j_value(item) for item in value]
    if isinstance(value, NeoDateTime):
        return value.isoformat()
    if isinstance(value, NeoDate):
        return value.isoformat()
    if isinstance(value, NeoTime):
        return value.isoformat()
    return value
