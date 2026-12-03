"""Compact JSON serialization for MCP tool results.

MCPServer serializes non-string tool returns with ``indent=2``, spending
substantial LLM context tokens on whitespace. Re-serializing finished
``TextContent`` blocks at the server boundary keeps the fix decoupled from
SDK internals while preserving ``structured_content`` unchanged.
"""

from __future__ import annotations

import json
from typing import Any

from mcp.types import CallToolResult, ContentBlock, TextContent

from marketing_mcp.mcp.sanitize import sanitize_invisible_chars

DEFAULT_MAX_ANSWER_CHARS = 240_000  # ~60,000 tokens at ~4 chars/token


def compact_json_dumps(data: Any) -> str:
    """Serialize ``data`` as compact UTF-8 JSON without presentation whitespace."""
    return json.dumps(data, separators=(",", ":"), ensure_ascii=False)


def compact_json_text(text: str) -> str:
    """Strip ``indent=2`` pretty-printing from ``text`` when it is indented JSON."""
    if not text.startswith(("{\n", "[\n")):
        return text
    try:
        data = json.loads(text)
    except ValueError:
        return text
    return compact_json_dumps(data)


def limit_text_budget(text: str, max_answer_chars: int | None) -> str:
    """Bound oversized tool text payloads with a valid JSON truncation envelope."""
    if max_answer_chars is None or max_answer_chars <= 0 or len(text) <= max_answer_chars:
        return text

    preview_budget = max(0, min(800, max_answer_chars // 4))
    payload: dict[str, Any] = {
        "status": "truncated",
        "original_chars": len(text),
        "max_answer_chars": max_answer_chars,
        "guidance": (
            "Response exceeded max_answer_chars. Narrow query parameters or use "
            "export_artifact_to_sandbox for large outputs."
        ),
    }
    if preview_budget > 0:
        payload["preview"] = text[:preview_budget]

    encoded = compact_json_dumps(payload)
    if len(encoded) > max_answer_chars and "preview" in payload:
        payload.pop("preview")
        encoded = compact_json_dumps(payload)
    if len(encoded) > max_answer_chars:
        return compact_json_dumps({"status": "truncated", "original_chars": len(text)})
    return encoded


def _project_response_curve_text(text: str) -> str:
    """Drop redundant display fields from an oversized response-curve text envelope."""
    try:
        payload = json.loads(text)
    except ValueError:
        return text
    if not isinstance(payload, dict):
        return text
    summary = payload.get("summary")
    if not isinstance(summary, dict) or summary.get("method") != "sample_saturation_curve":
        return text
    channels = summary.get("channels")
    if not isinstance(channels, dict):
        return text

    omitted = set()
    for channel in channels.values():
        if not isinstance(channel, dict):
            continue
        for key in ("original_spend_grid", "transport_curve", "sparkline"):
            if key not in channel:
                continue
            if key == "original_spend_grid" and (
                channel[key] is not None and channel.get("original_spend_scale") is None
            ):
                continue
            channel.pop(key)
            omitted.add(key)
    if not omitted:
        return text

    summary["text_projection"] = {
        "omitted_channel_fields": sorted(omitted),
        "original_spend_guidance": (
            "When original_spend_scale is present, multiply model-scaled spend_grid by it "
            "to approximate the original channel spend coordinates."
        ),
    }
    return compact_json_dumps(payload)


def _compact_block(
    block: ContentBlock,
    *,
    max_answer_chars: int | None = None,
    tool_name: str | None = None,
) -> ContentBlock:
    if not isinstance(block, TextContent):
        return block
    sanitized = sanitize_invisible_chars(block.text)
    compacted = compact_json_text(sanitized)
    if tool_name == "get_response_curves" and max_answer_chars and 0 < max_answer_chars < len(compacted):
        projected = _project_response_curve_text(compacted)
        if len(projected) <= max_answer_chars:
            compacted = projected
    bounded = limit_text_budget(compacted, max_answer_chars)
    return block if bounded is block.text else block.model_copy(update={"text": bounded})


def compact_tool_result(
    result: Any,
    *,
    max_answer_chars: int | None = None,
    tool_name: str | None = None,
) -> Any:
    """Compact indented JSON and enforce optional character budgets on ``call_tool`` results."""
    if isinstance(result, CallToolResult):
        content = [
            _compact_block(block, max_answer_chars=max_answer_chars, tool_name=tool_name)
            for block in result.content
        ]
        return result.model_copy(update={"content": content})
    if isinstance(result, tuple) and len(result) == 2:
        unstructured, structured = result
        return (
            compact_tool_result(unstructured, max_answer_chars=max_answer_chars, tool_name=tool_name),
            structured,
        )
    if isinstance(result, list):
        return [_compact_block(block, max_answer_chars=max_answer_chars, tool_name=tool_name) for block in result]
    return result


__all__ = [
    "DEFAULT_MAX_ANSWER_CHARS",
    "compact_json_dumps",
    "compact_json_text",
    "compact_tool_result",
    "limit_text_budget",
]
