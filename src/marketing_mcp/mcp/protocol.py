"""Hardened MCPServer subclass for PyMC Marketing MCP.

Enforces strict tool input schema boundaries, compact JSON serialization,
meaningful error propagation, canonical ToolAnnotations, and low-cardinality
tool telemetry at the MCP protocol boundary.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any

from mcp.server.mcpserver import Context, MCPServer
from mcp.server.mcpserver.exceptions import ToolError, UnexpectedToolError
from mcp.types import CallToolResult, ToolAnnotations
from mcp.types import Tool as MCPTool

from marketing_mcp import __version__
from marketing_mcp.errors import DomainError
from marketing_mcp.mcp.annotations import get_tool_annotations
from marketing_mcp.mcp.context import stdio_context_provider as resolve_context
from marketing_mcp.mcp.inventory import ToolInventory
from marketing_mcp.mcp.repeat_guard import (
    RepeatErrorGuard,
    apply_repeat_guard_to_result,
    hash_principal_bucket,
)
from marketing_mcp.mcp.schema_compat import humanize_tool_name, sanitize_tool_schema
from marketing_mcp.mcp.serialization import DEFAULT_MAX_ANSWER_CHARS, compact_tool_result
from marketing_mcp.observability.metrics import GLOBAL_METRICS
from marketing_mcp.observability.tool_usage import ToolUsageTracker


def _cause_message(exc: BaseException, tool_name: str) -> str:
    """Extract the underlying cause message that ``UnexpectedToolError`` wraps."""
    cause = exc.__cause__
    if cause is None:
        return str(exc)
    text = str(cause).strip() or cause.__class__.__name__
    return f"{tool_name} failed: {text}"


class PyMCMarketingMCPServer(MCPServer):
    """``MCPServer`` with strict schema validation, compact JSON, and tool telemetry."""

    def __init__(
        self,
        *args: Any,
        tool_inventory: ToolInventory | None = None,
        repeat_guard: RepeatErrorGuard | None = None,
        **kwargs: Any,
    ) -> None:
        kwargs.setdefault("version", __version__)
        self.tool_inventory = tool_inventory
        self.usage_tracker = ToolUsageTracker()
        self.repeat_guard = repeat_guard or RepeatErrorGuard()
        super().__init__(*args, **kwargs)

    def tool(
        self,
        name: str | None = None,
        title: str | None = None,
        description: str | None = None,
        annotations: ToolAnnotations | None = None,
        icons: list[Any] | None = None,
        meta: dict[str, Any] | None = None,
        structured_output: bool | None = None,
    ) -> Callable[[Any], Any]:
        resolved_annotations = annotations or get_tool_annotations(name)
        resolved_title = title or (humanize_tool_name(name) if name else None)
        return super().tool(
            name=name,
            title=resolved_title,
            description=description,
            annotations=resolved_annotations,
            icons=icons,
            meta=meta,
            structured_output=structured_output,
        )

    async def list_tools(self) -> list[MCPTool]:
        tools = await super().list_tools()
        openai_compat = bool(
            self.tool_inventory and self.tool_inventory.config.openai_tool_compatible
        )
        filtered: list[MCPTool] = []
        for tool in tools:
            if self.tool_inventory is not None and not self.tool_inventory.is_tool_enabled(tool.name):
                continue
            if tool.annotations is None:
                ann = get_tool_annotations(tool.name)
                if ann is not None:
                    tool.annotations = ann
            if not tool.title:
                tool.title = humanize_tool_name(tool.name)
            schema = getattr(tool, "input_schema", None)
            if isinstance(schema, dict):
                tool.input_schema = sanitize_tool_schema(schema, openai_compatible=openai_compat)
            filtered.append(tool)
        return filtered

    def _reject_unknown_arguments(self, name: str, arguments: dict[str, Any]) -> None:
        """Fail fast on undeclared tool arguments instead of silently dropping them."""
        if not arguments:
            return
        tool = self._tool_manager.get_tool(name)
        if tool is None:
            return
        valid = tool.parameters.get("properties", {})
        unknown = sorted(arguments.keys() - valid.keys())
        if unknown:
            raise ToolError(
                f"{name}: unknown argument(s) {', '.join(map(repr, unknown))}; "
                f"valid: {', '.join(valid) or '(none)'}"
            )

    def _principal_bucket_key(self) -> str:
        try:
            principal = resolve_context().principal
            if principal is not None:
                return hash_principal_bucket(f"{principal.tenant_id}:{principal.subject}")
        except DomainError:
            return "local"
        return "local"

    async def call_tool(
        self,
        name: str,
        arguments: dict[str, Any],
        context: Context[Any, Any] | None = None,
    ) -> CallToolResult | Any:
        if self.tool_inventory is not None and not self.tool_inventory.is_tool_enabled(name):
            raise ToolError(f"{name}: disabled by server policy (read-only or toolset filter)")
        self._reject_unknown_arguments(name, arguments)
        max_chars = (
            self.tool_inventory.config.max_answer_chars
            if self.tool_inventory is not None
            else DEFAULT_MAX_ANSWER_CHARS
        )
        bucket_key = self._principal_bucket_key()
        started = time.monotonic()
        status = "ok"
        compacted_result: Any = None
        try:
            result = await super().call_tool(name, arguments, context)
            compacted_result = compact_tool_result(result, max_answer_chars=max_chars, tool_name=name)
            compacted_result, is_err = apply_repeat_guard_to_result(
                self.repeat_guard, bucket_key, name, compacted_result
            )
            if is_err:
                status = "error"
            return compacted_result
        except UnexpectedToolError as exc:
            status = "error"
            msg = _cause_message(exc, name)
            code = str(getattr(exc.__cause__, "code", None) or "INTERNAL_ERROR")
            esc = self.repeat_guard.record_error(bucket_key, name, code, msg)
            if esc is not None:
                msg = f"{msg}\n\n{esc.notice}"
            raise ToolError(msg) from exc
        except ToolError as exc:
            status = "error"
            msg = str(exc)
            esc = self.repeat_guard.record_error(bucket_key, name, "TOOL_ERROR", msg)
            if esc is not None:
                raise ToolError(f"{msg}\n\n{esc.notice}") from exc
            raise
        except Exception:
            status = "error"
            raise
        finally:
            elapsed = time.monotonic() - started
            self.usage_tracker.record(
                name,
                arguments,
                compacted_result,
                duration_seconds=elapsed,
                is_error=(status == "error"),
            )
            GLOBAL_METRICS.increment_counter(
                "mcp_tool_calls_total",
                labels={"tool": name, "status": status},
            )
            GLOBAL_METRICS.observe_duration(
                "mcp_tool_duration_seconds",
                elapsed,
                labels={"tool": name},
            )


__all__ = ["PyMCMarketingMCPServer"]
