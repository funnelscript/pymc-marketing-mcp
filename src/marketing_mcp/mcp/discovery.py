"""Weighted tool discovery and search across the active MCP tool surface."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from mcp.types import Tool as MCPTool

from marketing_mcp.capabilities import get_capability_inventory
from marketing_mcp.mcp.schema_compat import generate_example_from_schema

_WEIGHT_NAME_SUBSTRING = 5.0
_WEIGHT_NAME_TOKENS = 2.5
_WEIGHT_DESCRIPTION = 2.0
_WEIGHT_COMPACT_NAME = 1.5
_WEIGHT_PARAM_NAME = 1.0
_MIN_SCORE = 1.0


def _split_tokens(text: str) -> set[str]:
    normalized = text.replace("_", " ").replace("-", " ").lower()
    return {tok for tok in normalized.split() if tok}


def _schema_property_names(tool: MCPTool) -> list[str]:
    schema = getattr(tool, "input_schema", None) or getattr(tool, "inputSchema", None)
    if not isinstance(schema, dict):
        return []
    props = schema.get("properties")
    if not isinstance(props, dict):
        return []
    return [str(k).lower() for k in props.keys()]


def score_tool(
    tool: MCPTool,
    query_lower: str,
    query_tokens: set[str],
    compact_query: str,
) -> tuple[float, list[str]]:
    """Compute relevance score and matched signal tags for ``tool``."""
    name_lower = tool.name.lower()
    desc_lower = (tool.description or "").lower()
    name_tokens = _split_tokens(name_lower)
    desc_tokens = _split_tokens(desc_lower)
    prop_names = _schema_property_names(tool)

    score = 0.0
    matched_in: list[str] = []

    if query_lower in name_lower:
        score += _WEIGHT_NAME_SUBSTRING
        matched_in.append("name:substring")

    if query_tokens:
        overlap = len(query_tokens & name_tokens) / len(query_tokens)
        if overlap > 0:
            score += _WEIGHT_NAME_TOKENS * overlap
            matched_in.append("name:tokens")

    if query_lower in desc_lower:
        score += _WEIGHT_DESCRIPTION
        matched_in.append("description:substring")
    elif query_tokens:
        desc_overlap = len(query_tokens & desc_tokens) / len(query_tokens)
        if desc_overlap > 0:
            score += _WEIGHT_DESCRIPTION * 0.8 * desc_overlap
            matched_in.append("description:tokens")

    compact_name = name_lower.replace("_", "")
    if compact_query and compact_query in compact_name:
        score += _WEIGHT_COMPACT_NAME
        matched_in.append("name:compact")

    if any(
        query_lower in prop or any(tok in prop for tok in query_tokens)
        for prop in prop_names
    ):
        score += _WEIGHT_PARAM_NAME
        matched_in.append("parameter")

    return round(score, 3), matched_in


def search_tools(
    tools: Sequence[MCPTool],
    query: str,
    *,
    domain: str | None = None,
    read_only_only: bool = False,
    max_results: int = 5,
    domain_map: dict[str, str] | None = None,
    include_example: bool = False,
) -> list[dict[str, Any]]:
    """Rank ``tools`` for ``query`` using weighted name, description, and parameter signals."""
    cleaned = query.strip()
    if max_results <= 0:
        return []

    resolved_domains = domain_map or {
        cap.name: cap.domain
        for cap in get_capability_inventory()
        if cap.kind == "tool"
    }
    query_lower = cleaned.lower()
    query_tokens = _split_tokens(query_lower)
    compact_query = query_lower.replace(" ", "").replace("_", "")

    scored: list[dict[str, Any]] = []
    for tool in tools:
        tool_domain = resolved_domains.get(tool.name, "unknown")
        if domain and tool_domain != domain:
            continue
        is_read_only = bool(tool.annotations and tool.annotations.read_only_hint is True)
        if read_only_only and not is_read_only:
            continue

        if not cleaned:
            score, matched_in = 1.0, ["inventory"]
        else:
            score, matched_in = score_tool(tool, query_lower, query_tokens, compact_query)
            if score <= _MIN_SCORE:
                continue

        entry: dict[str, Any] = {
            "name": tool.name,
            "domain": tool_domain,
            "read_only": is_read_only,
            "score": score,
            "matched_in": matched_in,
            "description": tool.description or "",
        }
        if include_example:
            schema = getattr(tool, "input_schema", None) or getattr(tool, "inputSchema", None)
            if isinstance(schema, dict):
                example = generate_example_from_schema(schema)
                if example is not None:
                    entry["example_input"] = example
        scored.append(entry)

    scored.sort(key=lambda item: (-item["score"], item["name"]))
    return scored[:max_results]


__all__ = ["score_tool", "search_tools"]
