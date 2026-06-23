"""Minimal MCP client."""

from __future__ import annotations

import json
from typing import Any


class MCPClient:
    def __init__(self, server) -> None:
        self.server = server

    async def list_tools(self) -> dict[str, Any]:
        return await self.server.list_tools()

    async def call_tool(self, name: str, arguments: dict[str, Any] | None = None) -> dict[str, Any]:
        return await self.server.call_tool(name=name, arguments=arguments)


def format_tool_request(name: str, arguments: dict[str, Any] | None = None) -> str:
    return json.dumps({"tool": name, "arguments": arguments or {}}, ensure_ascii=False)
