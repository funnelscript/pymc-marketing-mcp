"""Tests for Serena-inspired MCP upgrades: schema compat, modes, response budgets, and usage telemetry."""

from __future__ import annotations

import asyncio
import json

import pytest
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import CallToolResult, TextContent

from marketing_mcp.app import Application
from marketing_mcp.config import Settings
from marketing_mcp.mcp.annotations import TOOL_ANNOTATIONS
from marketing_mcp.mcp.inventory import ToolFilterConfig, ToolInventory
from marketing_mcp.mcp.schema_compat import humanize_tool_name, sanitize_tool_schema
from marketing_mcp.mcp.serialization import compact_tool_result, limit_text_budget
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


def test_sanitize_tool_schema_collapses_nullable_and_openai_integers() -> None:
    raw = {
        "type": "object",
        "properties": {
            "query": {"anyOf": [{"type": "string"}, {"type": "null"}], "description": "Search"},
            "limit": {"anyOf": [{"type": "integer"}, {"type": "null"}], "default": 5},
            "level": {"type": "integer", "enum": [1, 2, 3]},
        },
    }
    strict = sanitize_tool_schema(raw, openai_compatible=False)
    assert strict["additionalProperties"] is False
    assert strict["properties"]["query"] == {"type": "string", "description": "Search"}
    assert strict["properties"]["limit"] == {"type": "integer", "default": 5}

    openai = sanitize_tool_schema(raw, openai_compatible=True)
    assert openai["properties"]["limit"] == {"type": "number", "multipleOf": 1, "default": 5}
    assert openai["properties"]["level"]["type"] == "number"
    assert openai["properties"]["level"]["multipleOf"] == 1


def test_humanize_tool_name_and_server_sets_titles(tmp_path) -> None:
    assert humanize_tool_name("optimize_budget") == "Optimize Budget"
    server = create_server(_make_app(tmp_path))
    tools = asyncio.run(server.list_tools())
    by_name = {t.name: t for t in tools}
    assert by_name["optimize_budget"].title == "Optimize Budget"
    assert by_name["get_server_instructions"].title == "Get Server Instructions"


def test_limit_text_budget_preserves_valid_json_and_blocks_oversized_payloads(tmp_path) -> None:
    oversized = "x" * 5000
    bounded = limit_text_budget(oversized, 400)
    assert len(bounded) <= 400
    parsed = json.loads(bounded)
    assert parsed["status"] == "truncated"
    assert parsed["original_chars"] == 5000

    res = CallToolResult(
        content=[TextContent(type="text", text=oversized)],
        isError=False,
    )
    compacted = compact_tool_result(res, max_answer_chars=300)
    assert len(compacted.content[0].text) <= 300
    assert json.loads(compacted.content[0].text)["status"] == "truncated"


def test_operating_modes_compose_domains_and_enforce_read_only(tmp_path) -> None:
    app = _make_app(tmp_path)
    server = create_server(app, tool_filter=ToolFilterConfig(modes=("explore",)))
    tools = asyncio.run(server.list_tools())
    names = {t.name for t in tools}

    assert "list_datasets" in names
    assert "diagnose_mmm" in names
    assert "get_server_instructions" in names
    assert "register_dataset" not in names
    assert "fit_mmm" not in names
    assert "[READ-ONLY MODE]" in (server.instructions or "")
    assert "Active modes: explore" in (server.instructions or "")

    with pytest.raises(ToolError, match="disabled by server policy"):
        asyncio.run(server.call_tool("fit_mmm", {"dataset_id": "ds-1"}))


def test_tool_inventory_from_env_parses_modes_openai_compat_and_max_chars(monkeypatch) -> None:
    monkeypatch.setenv("MARKETING_MCP_MODES", "modeling, clv, unknown_mode")
    monkeypatch.setenv("MARKETING_MCP_OPENAI_TOOL_COMPAT", "true")
    monkeypatch.setenv("MARKETING_MCP_MAX_ANSWER_CHARS", "42000")

    cfg = ToolFilterConfig.from_env()
    assert cfg.modes == ("modeling", "clv", "unknown_mode")
    assert cfg.openai_tool_compatible is True
    assert cfg.max_answer_chars == 42000

    inv = ToolInventory(cfg)
    assert inv.unrecognized_modes() == ("unknown_mode",)
    assert inv.effective_read_only is False
    assert inv.is_tool_enabled("fit_mmm") is True
    assert inv.is_tool_enabled("fit_clv_model") is True
    assert inv.is_tool_enabled("optimize_budget") is False


def test_get_server_instructions_returns_live_manual(tmp_path) -> None:
    app = _make_app(tmp_path)
    server = create_server(app, tool_filter=ToolFilterConfig(modes=("decision-review",)))
    res = asyncio.run(server.call_tool("get_server_instructions", {}))
    payload = json.loads(res.content[0].text)
    assert payload["summary"]["read_only"] is True
    assert payload["summary"]["active_modes"] == ["decision-review"]
    assert payload["summary"]["registered_skills"] == len(app.skillpack.names())
    assert "decision-review" in payload["evidence"]["instructions"]


def test_get_server_config_and_usage_tracker(tmp_path) -> None:
    app = _make_app(tmp_path)
    server = create_server(
        app,
        tool_filter=ToolFilterConfig(modes=("explore",), openai_tool_compatible=True, max_answer_chars=50_000),
    )
    asyncio.run(server.call_tool("list_datasets", {}))
    res = asyncio.run(server.call_tool("get_server_config", {}))
    payload = json.loads(res.content[0].text)

    cfg = payload["evidence"]["config"]
    assert cfg["active_modes"] == ["explore"]
    assert cfg["read_only"] is True
    assert cfg["openai_tool_compatible"] is True
    assert cfg["max_answer_chars"] == 50_000
    assert cfg["registered_skills"] == len(app.skillpack.names())

    usage = payload["evidence"]["tool_usage"]
    assert usage["totals"]["total_calls"] >= 1
    assert usage["by_tool"]["list_datasets"]["calls"] == 1
    assert usage["by_tool"]["list_datasets"]["output_tokens"] >= 1


def test_validate_tool_registry_passes_with_serena_upgrades(tmp_path) -> None:
    server = create_server(_make_app(tmp_path))
    tools = asyncio.run(server.list_tools())
    violations = validate_tool_registry(tools, expected_annotations=TOOL_ANNOTATIONS)
    assert violations == []
