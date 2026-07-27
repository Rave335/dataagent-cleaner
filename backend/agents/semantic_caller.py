"""Semantic repair agent backed by GraphRAG and an OpenAI-compatible LLM."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import pandas as pd

from backend.agents.base import AgentContext, BaseAgent
from backend.common.tracing import trace_llm_call
from backend.data_engine.pandas_processor import PandasProcessor
from backend.knowledge.graph_rag import GraphRAG
from backend.knowledge.memory import MemoryBlackboard


class SemanticCallerAgent(BaseAgent):
    name = "semantic_caller"

    def __init__(
        self,
        graph_rag: GraphRAG | None = None,
        pandas_processor: PandasProcessor | None = None,
        memory: MemoryBlackboard | None = None,
        prompt_path: str | Path = "config/prompts/semantic_prompt.txt",
        enable_remote_rag: bool | None = None,
    ) -> None:
        super().__init__(memory=memory)
        self.graph_rag = graph_rag or GraphRAG()
        self.pandas_processor = pandas_processor or PandasProcessor()
        self.prompt_path = Path(prompt_path)
        self.enable_remote_rag = (
            enable_remote_rag
            if enable_remote_rag is not None
            else os.getenv("ENABLE_REMOTE_RAG", "false").lower() == "true"
        )

    async def execute(self, payload: dict[str, Any], context: AgentContext) -> dict[str, Any]:
        dataframe = self._resolve_dataframe(payload)
        max_rows = int(payload.get("max_rows", 20))
        target_columns = payload.get("target_columns")
        query = payload.get("query") or self._build_query(dataframe, target_columns)
        rag_result = self._retrieve_context(
            query=query,
            owner_user_id=context.owner_user_id,
            limit=int(payload.get("rag_limit", 5)),
        )
        prompt = self._build_prompt(query=query, rag_context=rag_result.to_prompt_context(), dataframe=dataframe, max_rows=max_rows)
        llm_response = await self._call_llm(prompt)
        suggestions = self._parse_llm_response(llm_response)

        result = {
            "query": query,
            "prompt": prompt if payload.get("return_prompt", False) else None,
            "rag_queries": rag_result.generated_queries,
            "rag_context": rag_result.to_prompt_context(),
            "results": suggestions,
            "raw_response": llm_response,
        }

        if self.memory is not None:
            await self.memory.set_json("semantic", context.task_id, {"query": query, "results": suggestions})

        return result

    def _retrieve_context(
        self,
        query: str,
        owner_user_id: str | None,
        limit: int,
    ):
        if not self.enable_remote_rag or not owner_user_id:
            from backend.knowledge.graph_rag import RetrievalResult

            return RetrievalResult(query=query, generated_queries=[query], graph_context=[], vector_context=[], reranked_context=[])
        return self.graph_rag.retrieve(
            query=query,
            owner_user_id=owner_user_id,
            limit=limit,
        )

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

        raise ValueError("SemanticCallerAgent requires either 'dataframe' or 'input_path'.")

    def _build_query(self, dataframe: pd.DataFrame, target_columns: list[str] | None) -> str:
        columns = target_columns or dataframe.columns.tolist()
        return f"How should these columns be semantically cleaned and normalized: {', '.join(columns[:10])}?"

    def _build_prompt(self, query: str, rag_context: str, dataframe: pd.DataFrame, max_rows: int) -> str:
        template = self._load_prompt_template()
        sample = dataframe.head(max_rows).to_dict(orient="records")
        return template.format(query=query, rag_context=rag_context, sample=json.dumps(sample, ensure_ascii=False))

    def _load_prompt_template(self) -> str:
        if self.prompt_path.exists():
            return self.prompt_path.read_text(encoding="utf-8")
        return (
            "You are a semantic data cleaning agent.\n"
            "User query:\n{query}\n\n"
            "Retrieved knowledge:\n{rag_context}\n\n"
            "Sample rows:\n{sample}\n\n"
            "Return a JSON array. Each item must contain: column, issue, suggestion, confidence, basis.\n"
        )

    @trace_llm_call(name="semantic_caller.llm_call", metadata={"agent": "semantic_caller"})
    async def _call_llm(self, prompt: str) -> str:
        api_key = os.getenv("DEEPSEEK_API_KEY", "")
        base_url = os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com")
        model = os.getenv("DEEPSEEK_MODEL", "deepseek-v4-flash")

        if not api_key or api_key == "sk-":
            return self._fallback_response(prompt)

        from openai import AsyncOpenAI

        client = AsyncOpenAI(api_key=api_key, base_url=base_url)
        try:
            response = await client.chat.completions.create(
                model=model,
                temperature=0.1,
                response_format={"type": "json_object"},
                messages=[
                    {"role": "system", "content": "You produce JSON only."},
                    {"role": "user", "content": prompt},
                ],
            )
        except Exception as exc:
            self.logger.warning("DeepSeek call failed, falling back to local semantic response: %s", exc)
            return self._fallback_response(prompt)
        return response.choices[0].message.content or "{}"

    @staticmethod
    def _fallback_response(prompt: str) -> str:
        del prompt
        return json.dumps(
            {
                "results": [
                    {
                        "column": "email",
                        "issue": "Potential semantic inconsistency",
                        "suggestion": "Normalize and validate values before downstream merge.",
                        "confidence": 0.55,
                        "basis": "Fallback mode without external LLM call.",
                    }
                ]
            },
            ensure_ascii=False,
        )

    @staticmethod
    def _parse_llm_response(response: str) -> list[dict[str, Any]]:
        try:
            payload = json.loads(response)
        except json.JSONDecodeError:
            return [
                {
                    "column": None,
                    "issue": "LLM response was not valid JSON",
                    "suggestion": response,
                    "confidence": 0.0,
                    "basis": "Parser fallback",
                    "status": "error",
                }
            ]

        if isinstance(payload, dict) and "results" in payload and isinstance(payload["results"], list):
            return payload["results"]
        if isinstance(payload, list):
            return payload
        return [payload]
