"""All exposed MCP tools must reject unknown arguments and unauthorized callers."""
from __future__ import annotations

import json

import pytest
from mcp.server.mcpserver.exceptions import ToolError

from marketing_mcp.app import Application
from marketing_mcp.capabilities import get_capability_inventory
from marketing_mcp.config import Settings
from marketing_mcp.mcp.context import ExecutionContext
from marketing_mcp.mcp.schema_compat import generate_example_from_schema
from marketing_mcp.mcp.server import create_server
from marketing_mcp.security.policy import TOOL_SCOPES
from marketing_mcp.security.principal import Principal

TOOLS = sorted(c.name for c in get_capability_inventory() if c.kind == "tool")


@pytest.fixture
def server(tmp_path):
    app = Application(Settings(
        data_dir=tmp_path / "data", artifact_dir=tmp_path / "artifacts",
        metadata_db=tmp_path / "db", ingest_dir=tmp_path,
        auth_enabled=False, job_execution_mode="enqueue-only",
    ))
    principal = Principal(subject="qa-no-scope", tenant_id="qa", auth_type="api_key")
    yield create_server(app, context_provider=lambda: ExecutionContext(principal=principal))
    app.persistence.close()


@pytest.mark.anyio
async def test_matrix_matches_discovery_and_scope_registry(server):
    assert {tool.name for tool in await server.list_tools()} == set(TOOLS)
    assert set(TOOLS) == set(TOOL_SCOPES)


@pytest.mark.anyio
@pytest.mark.parametrize("tool_name", TOOLS)
async def test_tool_denies_missing_scope(server, tool_name):
    tool = next(tool for tool in await server.list_tools() if tool.name == tool_name)
    args = generate_example_from_schema(tool.input_schema)
    if tool_name in {"compare_models", "select_best_model"}:
        args["input" if tool_name == "compare_models" else "config"]["model_ids"] = ["qa-a", "qa-b"]
    response = await server.call_tool(tool_name, args)
    payload = json.loads(response.content[0].text)
    assert payload["error"]["code"] == "AUTH_FORBIDDEN", payload


@pytest.mark.anyio
@pytest.mark.parametrize("tool_name", TOOLS)
async def test_tool_rejects_unknown_top_level_argument(server, tool_name):
    with pytest.raises(ToolError, match="qa_unknown_argument"):
        await server.call_tool(tool_name, {"qa_unknown_argument": True})
