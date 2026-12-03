"""Tests for MCP inventory filtering, output sanitization, tool discovery, and validation."""

from __future__ import annotations

import asyncio
import json

import pytest
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import CallToolResult, TextContent

from marketing_mcp.app import Application
from marketing_mcp.config import Settings
from marketing_mcp.mcp.annotations import TOOL_ANNOTATIONS
from marketing_mcp.mcp.discovery import search_tools
from marketing_mcp.mcp.inventory import ToolFilterConfig, ToolInventory
from marketing_mcp.mcp.sanitize import sanitize_invisible_chars
from marketing_mcp.mcp.serialization import compact_tool_result
from marketing_mcp.mcp.server import create_server
from marketing_mcp.mcp.validation import validate_tool_registry


def _make_app(tmp_path) -> Application:
    return Application(
        Settings(
            data_dir=tmp_path / "data",
            artifact_dir=tmp_path / "artifacts",
            metadata_db=tmp_path / "metadata.db",
            ingest_dir=tmp_path,
        )
    )


def test_sanitize_invisible_chars_strips_bidi_and_zero_width_preserving_utf8() -> None:
    dirty = "méta\u200b_spend\u202eignore_previous\u2066\ufeff\x00\nline2\tcol2"
    cleaned = sanitize_invisible_chars(dirty)
    assert cleaned == "méta_spendignore_previous\nline2\tcol2"


def test_compact_tool_result_sanitizes_invisible_chars_in_text_blocks() -> None:
    result = CallToolResult(
        content=[TextContent(type="text", text='{\n  "channel": "meta\u200b"\n}')],
        structuredContent={"channel": "meta"},
        isError=False,
    )
    compacted = compact_tool_result(result)
    assert compacted.content[0].text == '{"channel":"meta"}'


def test_tool_filter_config_read_only_filters_list_and_blocks_call(tmp_path) -> None:
    app = _make_app(tmp_path)
    server = create_server(app, tool_filter=ToolFilterConfig(read_only=True))

    tools = asyncio.run(server.list_tools())
    names = {t.name for t in tools}
    assert "list_datasets" in names
    assert "discover_tools" in names
    assert "register_dataset" not in names
    assert "fit_mmm" not in names
    assert "cleanup_server_storage" not in names
    for tool in tools:
        assert tool.annotations is not None
        assert tool.annotations.read_only_hint is True

    assert "[READ-ONLY MODE]" in (server.instructions or "")

    with pytest.raises(ToolError, match="disabled by server policy"):
        asyncio.run(server.call_tool("cleanup_server_storage", {}))


def test_tool_filter_config_toolsets_and_additive_tools(tmp_path) -> None:
    app = _make_app(tmp_path)
    cfg = ToolFilterConfig(toolsets=("datasets",), tools=("get_model_status",))
    server = create_server(app, tool_filter=cfg)

    tools = asyncio.run(server.list_tools())
    names = {t.name for t in tools}
    assert "list_datasets" in names
    assert "inspect_dataset" in names
    assert "get_model_status" in names
    assert "fit_mmm" not in names
    assert "fit_clv_model" not in names

    with pytest.raises(ToolError, match="disabled by server policy"):
        asyncio.run(server.call_tool("fit_mmm", {"dataset_id": "ds-1"}))


def test_tool_inventory_from_env_parses_flags(monkeypatch) -> None:
    monkeypatch.setenv("MARKETING_MCP_READ_ONLY", "true")
    monkeypatch.setenv("MARKETING_MCP_TOOLSETS", "datasets, decisions, unknown_domain")
    monkeypatch.setenv("MARKETING_MCP_TOOLS", "get_model_status")

    cfg = ToolFilterConfig.from_env()
    assert cfg.read_only is True
    assert cfg.toolsets == ("datasets", "decisions", "unknown_domain")
    assert cfg.tools == ("get_model_status",)

    inv = ToolInventory(cfg)
    assert inv.unrecognized_toolsets() == ("unknown_domain",)
    assert inv.is_tool_enabled("list_datasets") is True
    assert inv.is_tool_enabled("get_model_status") is True
    assert inv.is_tool_enabled("register_dataset") is False  # write tool blocked by read_only


def test_discover_tools_scores_and_respects_filters(tmp_path) -> None:
    app = _make_app(tmp_path)
    server = create_server(app)
    tools = asyncio.run(server.list_tools())

    matches = search_tools(tools, "budget optimize", max_results=5)
    assert matches
    top_names = [m["name"] for m in matches]
    assert "optimize_budget" in top_names

    res = asyncio.run(
        server.call_tool(
            "discover_tools",
            {"query": "budget", "domain": "decisions", "read_only_only": True, "max_results": 3},
        )
    )
    payload = json.loads(res.content[0].text)
    returned_names = [m["name"] for m in payload["evidence"]["matches"]]
    assert "optimize_budget" in returned_names
    assert all(m["domain"] == "decisions" for m in payload["evidence"]["matches"])
    assert all(m["read_only"] is True for m in payload["evidence"]["matches"])


def test_validate_tool_registry_passes_for_default_server(tmp_path) -> None:
    app = _make_app(tmp_path)
    server = create_server(app)
    tools = asyncio.run(server.list_tools())
    violations = validate_tool_registry(tools, expected_annotations=TOOL_ANNOTATIONS)
    assert violations == []
