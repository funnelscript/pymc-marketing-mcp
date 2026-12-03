"""Contract tests verifying MCP discovery snapshot fidelity against baselines (UP-002)."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest

from marketing_mcp.app import Application
from marketing_mcp.config import Settings
from marketing_mcp.mcp.server import create_server

BASELINES_DIR = Path(__file__).resolve().parent.parent.parent / "migration" / "baselines"

# Preserve the migration baseline; these seven capabilities were explicitly
# added to the current 57-tool surface and are tested as an exact extension.
AUDITED_TOOL_EXTENSION = frozenset({
    "analyze_interrupted_time_series",
    "discover_tools",
    "fit_bass_model",
    "get_server_config",
    "get_server_instructions",
    "predict_bass_adoption",
    "predict_mmm",
    "create_viz_spec",
    "query_viz_spec",
    "read_viz_state",
})


@pytest.fixture
def mcp_server(tmp_path):
    app = Application(
        Settings(
            data_dir=tmp_path / "data",
            artifact_dir=tmp_path / "artifacts",
            metadata_db=tmp_path / "metadata.db",
            ingest_dir=tmp_path,
        )
    )
    return create_server(app)


def test_tools_snapshot_exact_match(mcp_server):
    with open(BASELINES_DIR / "mcp_tools_snapshot.json", encoding="utf-8") as f:
        snapshot = json.load(f)

    tools = asyncio.run(mcp_server.list_tools())
    baseline_names = {t["name"] for t in snapshot["tools"]}
    assert baseline_names.isdisjoint(AUDITED_TOOL_EXTENSION)
    assert len(tools) == snapshot["total"] + len(AUDITED_TOOL_EXTENSION)

    expected_tool_names = baseline_names | AUDITED_TOOL_EXTENSION
    actual_tool_names = {t.name for t in tools}
    assert actual_tool_names == expected_tool_names

    # Verify input_schema properties for key baseline tools
    tool_map = {t.name: t for t in tools}
    for name in expected_tool_names:
        tool = tool_map[name]
        actual_schema = getattr(tool, "input_schema", getattr(tool, "inputSchema", None))
        assert actual_schema is not None
        assert actual_schema.get("type") == "object"


def test_resources_snapshot_exact_match(mcp_server):
    with open(BASELINES_DIR / "mcp_resources_snapshot.json", encoding="utf-8") as f:
        snapshot = json.load(f)

    resources = asyncio.run(mcp_server.list_resource_templates())
    assert len(resources) == snapshot["total"]

    expected_uris = {r["uri_template"] for r in snapshot["resources"]}
    actual_uris = {str(r.uri_template) for r in resources}
    assert actual_uris == expected_uris
