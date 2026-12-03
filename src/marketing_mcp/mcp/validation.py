"""Static and runtime validation guards for MCP tool registrations."""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence

from mcp.types import Tool as MCPTool
from mcp.types import ToolAnnotations

from marketing_mcp.capabilities import get_capability_inventory
from marketing_mcp.mcp.annotations import TOOL_ANNOTATIONS

_TOOL_NAME_RE = re.compile(r"^[a-zA-Z][a-zA-Z0-9_]{0,63}$")


def validate_tool_registry(
    tools: Sequence[MCPTool],
    *,
    expected_annotations: Mapping[str, ToolAnnotations] = TOOL_ANNOTATIONS,
    check_capability_parity: bool = True,
) -> list[str]:
    """Return validation violations across exposed MCP tools, annotations, and capabilities."""
    violations: list[str] = []
    tool_names = {tool.name for tool in tools}

    if check_capability_parity:
        declared_tools = {
            cap.name for cap in get_capability_inventory() if cap.kind == "tool"
        }
        missing_in_caps = sorted(tool_names - declared_tools)
        extra_in_caps = sorted(declared_tools - tool_names)
        if missing_in_caps:
            violations.append(f"Tools missing from capabilities.py: {', '.join(missing_in_caps)}")
        if extra_in_caps:
            violations.append(f"Capabilities missing from MCP server: {', '.join(extra_in_caps)}")

    missing_ann = sorted(tool_names - set(expected_annotations.keys()))
    extra_ann = sorted(set(expected_annotations.keys()) - tool_names)
    if missing_ann:
        violations.append(f"Tools missing from TOOL_ANNOTATIONS: {', '.join(missing_ann)}")
    if extra_ann:
        violations.append(f"TOOL_ANNOTATIONS entries not exposed: {', '.join(extra_ann)}")

    for tool in tools:
        if not _TOOL_NAME_RE.match(tool.name):
            violations.append(
                f"{tool.name}: invalid MCP tool name (must match ^[a-zA-Z][a-zA-Z0-9_]{{0,63}}$)"
            )
        if not (tool.description or "").strip():
            violations.append(f"{tool.name}: missing description")
        if tool.annotations is None:
            violations.append(f"{tool.name}: missing ToolAnnotations")
        else:
            if not isinstance(tool.annotations.read_only_hint, bool):
                violations.append(f"{tool.name}: read_only_hint must be an explicit bool")
            if not isinstance(tool.annotations.destructive_hint, bool):
                violations.append(f"{tool.name}: destructive_hint must be an explicit bool")
        schema = getattr(tool, "input_schema", None) or getattr(tool, "inputSchema", None)
        if not isinstance(schema, dict) or schema.get("additionalProperties") is not False:
            violations.append(f"{tool.name}: input_schema must set additionalProperties=False")

    return violations


__all__ = ["validate_tool_registry"]
