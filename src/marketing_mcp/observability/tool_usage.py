"""Thread-safe per-tool call and token usage analytics inspired by Serena."""

from __future__ import annotations

import json
import threading
from collections import defaultdict
from dataclasses import dataclass
from typing import Any

from mcp.types import CallToolResult, TextContent


def estimate_tokens(text: str) -> int:
    """Estimate token count using a zero-dependency 4-chars-per-token heuristic."""
    if not text:
        return 0
    return max(1, len(text) // 4)


def _extract_result_text(result: Any) -> str:
    if isinstance(result, CallToolResult):
        return "\n".join(b.text for b in result.content if isinstance(b, TextContent))
    if isinstance(result, tuple) and len(result) == 2:
        return _extract_result_text(result[0])
    if isinstance(result, list):
        return "\n".join(b.text for b in result if isinstance(b, TextContent))
    if isinstance(result, str):
        return result
    return ""


@dataclass
class ToolUsageEntry:
    """Aggregated call, error, token, and latency metrics for one tool."""

    calls: int = 0
    errors: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    total_duration_seconds: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        avg_ms = (self.total_duration_seconds / self.calls * 1000.0) if self.calls else 0.0
        return {
            "calls": self.calls,
            "errors": self.errors,
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "avg_duration_ms": round(avg_ms, 2),
        }


class ToolUsageTracker:
    """Tracks per-tool invocations and estimated token footprint."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._entries: dict[str, ToolUsageEntry] = defaultdict(ToolUsageEntry)

    def record(
        self,
        tool_name: str,
        arguments: dict[str, Any] | None,
        result: Any,
        *,
        duration_seconds: float,
        is_error: bool,
    ) -> None:
        """Record one completed tool invocation."""
        try:
            args_text = json.dumps(arguments or {}, separators=(",", ":"), default=str)
        except Exception:
            args_text = ""
        in_tok = estimate_tokens(args_text)
        out_tok = estimate_tokens(_extract_result_text(result))

        with self._lock:
            entry = self._entries[tool_name]
            entry.calls += 1
            if is_error:
                entry.errors += 1
            entry.input_tokens += in_tok
            entry.output_tokens += out_tok
            entry.total_duration_seconds += max(0.0, duration_seconds)

    def snapshot(self) -> dict[str, Any]:
        """Return a JSON-serializable summary of recorded tool usage."""
        with self._lock:
            by_tool = {
                name: entry.to_dict()
                for name, entry in sorted(self._entries.items())
            }
            totals = {
                "total_calls": sum(e.calls for e in self._entries.values()),
                "total_errors": sum(e.errors for e in self._entries.values()),
                "total_input_tokens": sum(e.input_tokens for e in self._entries.values()),
                "total_output_tokens": sum(e.output_tokens for e in self._entries.values()),
            }
        return {"totals": totals, "by_tool": by_tool}


__all__ = ["ToolUsageEntry", "ToolUsageTracker", "estimate_tokens"]
