"""Tests for MCP protocol hardening, compact JSON, ToolAnnotations, and ReadinessCache."""

from __future__ import annotations

import asyncio
import json
from unittest.mock import MagicMock

import pytest
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import CallToolResult, TextContent
from starlette.testclient import TestClient

from marketing_mcp import __version__
from marketing_mcp.app import Application
from marketing_mcp.config import Settings
from marketing_mcp.http.health import ReadinessCache, create_readiness_handler
from marketing_mcp.mcp.annotations import TOOL_ANNOTATIONS
from marketing_mcp.mcp.protocol import PyMCMarketingMCPServer
from marketing_mcp.mcp.serialization import (
    compact_json_dumps,
    compact_json_text,
    compact_tool_result,
)
from marketing_mcp.mcp.server import create_server
from marketing_mcp.observability.metrics import GLOBAL_METRICS


def test_compact_json_text_strips_indent_and_preserves_utf8() -> None:
    payload = {"channel": "méta", "items": [1, 2, 3]}
    indented = json.dumps(payload, indent=2)
    compacted = compact_json_text(indented)
    assert compacted == '{"channel":"méta","items":[1,2,3]}'
    assert len(compacted) < len(indented)


def test_compact_json_text_leaves_prose_and_compact_json_untouched() -> None:
    prose = "Model fit completed successfully.\nCheck diagnostics."
    assert compact_json_text(prose) is prose
    compact = '{"a":1}'
    assert compact_json_text(compact) is compact
    assert compact_json_dumps({"k": "v"}) == '{"k":"v"}'


def test_compact_tool_result_rewrites_call_tool_result() -> None:
    indented = json.dumps({"ok": True, "values": [1, 2]}, indent=2)
    result = CallToolResult(
        content=[TextContent(type="text", text=indented)],
        structuredContent={"ok": True, "values": [1, 2]},
        isError=False,
    )
    compacted = compact_tool_result(result)
    assert isinstance(compacted, CallToolResult)
    assert compacted.content[0].text == '{"ok":true,"values":[1,2]}'
    assert compacted.structured_content == {"ok": True, "values": [1, 2]}


def test_server_sets_version_and_strict_tool_schemas_and_annotations(tmp_path) -> None:
    app = Application(
        Settings(
            data_dir=tmp_path / "data",
            artifact_dir=tmp_path / "artifacts",
            metadata_db=tmp_path / "metadata.db",
            ingest_dir=tmp_path,
        )
    )
    server = create_server(app)
    assert isinstance(server, PyMCMarketingMCPServer)
    assert server.version == __version__

    tools = asyncio.run(server.list_tools())
    assert len(tools) == len(TOOL_ANNOTATIONS)
    for tool in tools:
        assert tool.annotations is not None, f"Missing ToolAnnotations for {tool.name}"
        schema = getattr(tool, "input_schema", None) or getattr(tool, "inputSchema", None)
        assert schema is not None
        assert schema.get("additionalProperties") is False, f"{tool.name} missing additionalProperties=False"


def test_server_rejects_unknown_arguments_and_compacts_results(tmp_path) -> None:
    app = Application(
        Settings(
            data_dir=tmp_path / "data",
            artifact_dir=tmp_path / "artifacts",
            metadata_db=tmp_path / "metadata.db",
            ingest_dir=tmp_path,
        )
    )
    server = create_server(app)

    with pytest.raises(ToolError, match="unknown argument\\(s\\) 'bogus_arg'"):
        asyncio.run(server.call_tool("list_datasets", {"bogus_arg": 123}))

    before_calls = GLOBAL_METRICS.counters.get('mcp_tool_calls_total{status="ok",tool="list_datasets"}', 0)
    res = asyncio.run(server.call_tool("list_datasets", {}))
    after_calls = GLOBAL_METRICS.counters.get('mcp_tool_calls_total{status="ok",tool="list_datasets"}', 0)
    assert after_calls == before_calls + 1
    assert isinstance(res, CallToolResult)
    text = res.content[0].text
    assert "\n" not in text
    assert json.loads(text)["evidence"]["registered_datasets"] == []


def test_server_unwraps_unexpected_tool_error_cause() -> None:
    server = PyMCMarketingMCPServer("test-server")

    @server.tool(name="boom_tool")
    async def boom_tool(x: int) -> str:
        raise ValueError("bad input value 42")

    with pytest.raises(ToolError, match="boom_tool failed: bad input value 42"):
        asyncio.run(server.call_tool("boom_tool", {"x": 1}))


def test_readiness_cache_and_handler_ttl(tmp_path) -> None:
    cache = ReadinessCache(ttl_seconds=10.0)
    assert cache.is_stale(now=100.0) is True
    cache.update("database", True, "ok", now=100.0)
    assert cache.is_stale(now=105.0) is False
    assert cache.is_stale(now=110.0) is True

    app = Application(
        Settings(
            data_dir=tmp_path / "data",
            artifact_dir=tmp_path / "artifacts",
            metadata_db=tmp_path / "metadata.db",
            ingest_dir=tmp_path,
        )
    )
    probe_spy = MagicMock(side_effect=app.persistence.probe)
    app.persistence.probe = probe_spy

    from starlette.applications import Starlette
    from starlette.routing import Route

    starlette_app = Starlette(
        routes=[Route("/health/ready", create_readiness_handler(app, cache_ttl_seconds=60.0))]
    )
    client = TestClient(starlette_app)
    r1 = client.get("/health/ready")
    r2 = client.get("/health/ready")
    assert r1.status_code == 200
    assert r2.status_code == 200
    assert probe_spy.call_count == 1
