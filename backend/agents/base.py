"""Base agent contract shared by all cleaning agents."""

from __future__ import annotations

import time
import uuid
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

from backend.common.logger import get_logger
from backend.knowledge.memory import MemoryBlackboard

logger = get_logger("agents.base")


@dataclass
class AgentContext:
    task_id: str
    dataset_id: str | None = None
    workflow_name: str | None = None
    owner_user_id: str | None = None
    trace_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class AgentResult:
    agent_name: str
    status: str
    output: dict[str, Any] = field(default_factory=dict)
    error: str | None = None
    duration_ms: int = 0

    @property
    def ok(self) -> bool:
        return self.status == "success"


class BaseAgent(ABC):
    name = "base_agent"

    def __init__(self, memory: MemoryBlackboard | None = None) -> None:
        self.memory = memory
        self.logger = get_logger(f"agents.{self.name}")

    async def run(self, payload: dict[str, Any], context: AgentContext) -> AgentResult:
        started = time.perf_counter()
        await self._emit_event(context, {"agent": self.name, "event": "started"})

        try:
            output = await self.execute(payload=payload, context=context)
            duration_ms = int((time.perf_counter() - started) * 1000)
            result = AgentResult(
                agent_name=self.name,
                status="success",
                output=output,
                duration_ms=duration_ms,
            )
            await self._emit_event(
                context,
                {"agent": self.name, "event": "completed", "duration_ms": duration_ms},
            )
            return result
        except Exception as exc:
            duration_ms = int((time.perf_counter() - started) * 1000)
            self.logger.exception("Agent %s failed", self.name)
            await self._emit_event(
                context,
                {"agent": self.name, "event": "failed", "duration_ms": duration_ms, "error": str(exc)},
            )
            return AgentResult(
                agent_name=self.name,
                status="error",
                error=str(exc),
                duration_ms=duration_ms,
            )

    @abstractmethod
    async def execute(self, payload: dict[str, Any], context: AgentContext) -> dict[str, Any]:
        raise NotImplementedError

    async def _emit_event(self, context: AgentContext, event: dict[str, Any]) -> None:
        if self.memory is None:
            return
        await self.memory.append_event(context.task_id, event)
