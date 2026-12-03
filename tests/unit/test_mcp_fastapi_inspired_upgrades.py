"""Tests for FastAPI-MCP-inspired upgrades: exclusion filters, $ref inlining, naming guard, and OAuthMetadata."""

from __future__ import annotations

import asyncio
import json

import pytest
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import Tool as MCPTool
from mcp.types import ToolAnnotations
from pydantic import ValidationError

from marketing_mcp.app import Application
from marketing_mcp.config import Settings
from marketing_mcp.http.oauth import OAuthMetadata
from marketing_mcp.mcp.discovery import search_tools
from marketing_mcp.mcp.inventory import ToolFilterConfig, ToolInventory
from marketing_mcp.mcp.schema_compat import (
    generate_example_from_schema,
    resolve_schema_refs,
    sanitize_tool_schema,
)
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


def test_tool_filter_config_rejects_conflicting_include_and_exclude() -> None:
    with pytest.raises(ValueError, match="Cannot specify both toolsets and exclude_toolsets"):
        ToolFilterConfig(toolsets=("datasets",), exclude_toolsets=("clv",))

    with pytest.raises(ValueError, match="cannot be in both tools and exclude_tools"):
        ToolFilterConfig(tools=("fit_mmm",), exclude_tools=("fit_mmm",))


def test_tool_filter_exclude_toolsets_and_tools_blocks_list_and_call(tmp_path) -> None:
    app = _make_app(tmp_path)
    cfg = ToolFilterConfig(
        exclude_toolsets=("clv", "unknown_domain"),
        exclude_tools=("cleanup_server_storage",),
    )
    inv = ToolInventory(cfg)
    assert inv.unrecognized_exclude_toolsets() == ("unknown_domain",)

    server = create_server(app, tool_filter=cfg)
    names = {t.name for t in asyncio.run(server.list_tools())}
    assert "list_datasets" in names
    assert "fit_clv_model" not in names
    assert "cleanup_server_storage" not in names

    with pytest.raises(ToolError, match="disabled by server policy"):
        asyncio.run(server.call_tool("cleanup_server_storage", {}))
    with pytest.raises(ToolError, match="disabled by server policy"):
        asyncio.run(server.call_tool("fit_clv_model", {}))

    cfg_res = asyncio.run(server.call_tool("get_server_config", {}))
    cfg_payload = json.loads(cfg_res.content[0].text)["evidence"]["config"]
    assert cfg_payload["excluded_toolsets"] == ["clv", "unknown_domain"]
    assert cfg_payload["excluded_tools"] == ["cleanup_server_storage"]
    assert cfg_payload["unrecognized_exclude_toolsets"] == ["unknown_domain"]


def test_tool_filter_from_env_parses_exclude_tokens(monkeypatch) -> None:
    monkeypatch.setenv("MARKETING_MCP_EXCLUDE_TOOLSETS", "clv, insights")
    monkeypatch.setenv("MARKETING_MCP_EXCLUDE_TOOLS", "cleanup_server_storage, archive_model")
    cfg = ToolFilterConfig.from_env()
    assert cfg.exclude_toolsets == ("clv", "insights")
    assert cfg.exclude_tools == ("cleanup_server_storage", "archive_model")


def test_sanitize_tool_schema_inlines_defs_and_handles_cycles() -> None:
    raw = {
        "type": "object",
        "$defs": {
            "ChannelPrior": {
                "type": "object",
                "properties": {
                    "mean": {"type": "number"},
                    "sigma": {"anyOf": [{"type": "number"}, {"type": "null"}]},
                },
                "required": ["mean"],
            }
        },
        "properties": {
            "prior": {"$ref": "#/$defs/ChannelPrior", "description": "Prior override"},
        },
    }
    cleaned = sanitize_tool_schema(raw, openai_compatible=True)
    assert "$defs" not in cleaned
    assert cleaned["additionalProperties"] is False
    assert cleaned["properties"]["prior"]["description"] == "Prior override"
    assert cleaned["properties"]["prior"]["properties"]["sigma"] == {"type": "number"}

    cyclic = {
        "type": "object",
        "$defs": {"Node": {"type": "object", "properties": {"next": {"$ref": "#/$defs/Node"}}}},
        "properties": {"root": {"$ref": "#/$defs/Node"}},
    }
    resolved = resolve_schema_refs(cyclic, cyclic)
    assert resolved["properties"]["root"]["type"] == "object"


def test_generate_example_from_schema_and_discover_tools_include_example(tmp_path) -> None:
    schema = {
        "type": "object",
        "properties": {
            "dataset_id": {"type": "string", "title": "ds_id"},
            "start_date": {"type": "string", "format": "date"},
            "draws": {"type": "integer", "default": 500},
            "channels": {"type": "array", "items": {"type": "string"}},
        },
    }
    example = generate_example_from_schema(schema)
    assert example == {
        "dataset_id": "ds_id",
        "start_date": "2025-01-01",
        "draws": 500,
        "channels": ["string"],
    }

    server = create_server(_make_app(tmp_path))
    tools = asyncio.run(server.list_tools())
    matches = search_tools(tools, "list_datasets", max_results=2, include_example=True)
    assert matches and "example_input" in matches[0]


def test_validate_tool_registry_rejects_invalid_tool_names() -> None:
    bad_tool = MCPTool(
        name="bad-hyphen-name",
        description="Invalid tool name with hyphen",
        inputSchema={"type": "object", "properties": {}, "additionalProperties": False},
        annotations=ToolAnnotations(read_only_hint=True, destructive_hint=False),
    )
    violations = validate_tool_registry(
        [bad_tool],
        expected_annotations={"bad-hyphen-name": bad_tool.annotations},
        check_capability_parity=False,
    )
    assert any("invalid MCP tool name" in v for v in violations)


def test_oauth_metadata_validates_lists_and_suppresses_nulls() -> None:
    meta = OAuthMetadata(
        issuer="https://mcp.example.com",
        authorization_endpoint="https://mcp.example.com/oauth/authorize",
        token_endpoint="https://mcp.example.com/oauth/token",
        registration_endpoint=None,
    )
    dumped = meta.model_dump(exclude_none=True)
    assert "registration_endpoint" not in dumped
    assert dumped["code_challenge_methods_supported"] == ["S256"]

    with pytest.raises(ValidationError):
        OAuthMetadata(
            issuer="https://mcp.example.com",
            authorization_endpoint=None,
            token_endpoint="https://mcp.example.com/oauth/token",
            grant_types_supported=["authorization_code"],
        )

    with pytest.raises(ValidationError):
        OAuthMetadata(
            issuer="https://mcp.example.com",
            authorization_endpoint="https://mcp.example.com/oauth/authorize",
            token_endpoint="https://mcp.example.com/oauth/token",
            scopes_supported=[],
        )
