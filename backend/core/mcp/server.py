"""Minimal MCP server exposing cleaning utilities."""

from __future__ import annotations

import asyncio
import json
from typing import Any

from backend.core.meta_agent import MetaAgent
from backend.data_engine import RuleEngine


class MCPServer:
    def __init__(self) -> None:
        self.meta_agent = MetaAgent()
        self.rule_engine = RuleEngine()

    async def list_tools(self) -> dict[str, Any]:
        workflow = self.meta_agent.load_workflow("default_clean_flow")
        return {
            "tools": [
                {"name": "load_workflow", "description": "Load workflow definition from YAML."},
                {"name": "render_workflow", "description": "Render workflow nodes and policies."},
                {"name": "list_rules", "description": "List built-in rule names."},
            ],
            "workflow_name": workflow.workflow_name,
        }

    async def call_tool(self, name: str, arguments: dict[str, Any] | None = None) -> dict[str, Any]:
        arguments = arguments or {}
        if name == "load_workflow":
            workflow_name = str(arguments.get("workflow_name") or "default_clean_flow")
            workflow = self.meta_agent.load_workflow(workflow_name)
            return {
                "workflow_name": workflow.workflow_name,
                "entry_point": workflow.entry_point,
                "node_names": list(workflow.node_names),
                "semantic_enabled": workflow.semantic_policy.enabled,
            }
        if name == "render_workflow":
            workflow_name = str(arguments.get("workflow_name") or "default_clean_flow")
            workflow = self.meta_agent.load_workflow(workflow_name)
            return {
                "workflow_name": workflow.workflow_name,
                "topology": [
                    {"node": node.name, "next": list(node.next_nodes)} for node in workflow.topology
                ],
                "semantic_policy": workflow.semantic_policy.__dict__,
                "engine_policy": workflow.engine_policy,
            }
        if name == "list_rules":
            return {"rules": self.rule_engine.list_builtin_rules()}
        raise ValueError(f"Unsupported MCP tool: {name}")


async def serve_stdio() -> None:
    server = MCPServer()
    print(json.dumps(await server.list_tools(), ensure_ascii=False))
    while True:
        line = await asyncio.to_thread(input)
        if not line:
            continue
        request = json.loads(line)
        response = await server.call_tool(request.get("tool"), request.get("arguments"))
        print(json.dumps(response, ensure_ascii=False))
