"""Repeat-error circuit breaker for MCP tool calls.

Inspired by CloudBase-AI-Toolkit's repeat-error-guard: tracks consecutive
identical tool failures per principal bucket and injects an actionable
escalation notice once the streak hits ``REPEAT_GUARD_THRESHOLD``, breaking
headless LLM retry storms without mutating the underlying error code.
"""

from __future__ import annotations

import hashlib
import json
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass
from typing import Any

from mcp.types import CallToolResult, TextContent

from marketing_mcp.errors import get_error_definition
from marketing_mcp.mcp.serialization import compact_json_dumps

REPEAT_GUARD_THRESHOLD = 3
MAX_BUCKETS = 128
KEY_MAX_LEN = 200


@dataclass
class _Bucket:
    last_key: str | None = None
    consecutive_count: int = 0
    touched_at: float = 0.0


@dataclass(frozen=True)
class RepeatGuardEscalation:
    """Structured escalation metadata returned when the repeat threshold is reached."""

    code: str
    consecutive_count: int
    threshold: int
    next_step: str
    notice: str


def hash_principal_bucket(raw_identity: str | None) -> str:
    """Return a fixed-length opaque bucket key without retaining raw identifiers."""
    if not raw_identity:
        return "local"
    return hashlib.sha256(raw_identity.encode("utf-8")).hexdigest()[:24]


class RepeatErrorGuard:
    """Bounded, thread-safe per-principal consecutive error tracker."""

    def __init__(
        self,
        *,
        threshold: int = REPEAT_GUARD_THRESHOLD,
        max_buckets: int = MAX_BUCKETS,
    ) -> None:
        self._threshold = max(2, threshold)
        self._max_buckets = max(1, max_buckets)
        self._buckets: OrderedDict[str, _Bucket] = OrderedDict()
        self._lock = threading.Lock()

    def _get_bucket(self, bucket_key: str) -> _Bucket:
        bucket = self._buckets.get(bucket_key)
        if bucket is not None:
            self._buckets.move_to_end(bucket_key)
            bucket.touched_at = time.monotonic()
            return bucket
        while len(self._buckets) >= self._max_buckets:
            self._buckets.popitem(last=False)
        bucket = _Bucket(touched_at=time.monotonic())
        self._buckets[bucket_key] = bucket
        return bucket

    def record_success(self, bucket_key: str = "local") -> None:
        """Reset consecutive error streak after any successful tool call."""
        with self._lock:
            bucket = self._buckets.get(bucket_key)
            if bucket is not None:
                bucket.last_key = None
                bucket.consecutive_count = 0
                bucket.touched_at = time.monotonic()

    def record_error(
        self,
        bucket_key: str,
        tool_name: str,
        error_code: str,
        message: str,
    ) -> RepeatGuardEscalation | None:
        """Record a tool failure and return an escalation notice at threshold."""
        normalized_code = (error_code or "INTERNAL_ERROR").strip() or "INTERNAL_ERROR"
        dedup_key = f"{tool_name}|{normalized_code}|{(message or '')[:KEY_MAX_LEN]}"

        with self._lock:
            bucket = self._get_bucket(bucket_key)
            if bucket.last_key == dedup_key:
                bucket.consecutive_count += 1
            else:
                bucket.last_key = dedup_key
                bucket.consecutive_count = 1
            count = bucket.consecutive_count

        if count < self._threshold:
            return None

        definition = get_error_definition(normalized_code)
        next_step = (
            definition.suggested_action
            or "Inspect the tool arguments, prerequisite state, or authentication before retrying."
        )
        notice = (
            f"[REPEAT_GUARD] {tool_name} failed {count} consecutive times with "
            f"{normalized_code}. Repeating the identical call will not succeed. "
            f"Next step: {next_step}"
        )
        return RepeatGuardEscalation(
            code=normalized_code,
            consecutive_count=count,
            threshold=self._threshold,
            next_step=next_step,
            notice=notice,
        )

    def snapshot(self, bucket_key: str = "local") -> dict[str, int]:
        """Return non-sensitive streak count for observability and tests."""
        with self._lock:
            bucket = self._buckets.get(bucket_key)
            return {"consecutive_count": bucket.consecutive_count if bucket else 0}


def _extract_error_payload(data: Any) -> tuple[str, str] | None:
    if not isinstance(data, dict):
        return None
    err = data.get("error")
    if isinstance(err, dict):
        code = str(err.get("code") or "INTERNAL_ERROR")
        msg = str(err.get("message") or "")
        return code, msg
    if data.get("status") == "error":
        return str(data.get("code") or "INTERNAL_ERROR"), str(data.get("message") or "")
    return None


def _inject_escalation(payload: dict[str, Any], esc: RepeatGuardEscalation) -> dict[str, Any]:
    updated = dict(payload)
    updated["repeat_guard"] = {
        "code": esc.code,
        "consecutive_count": esc.consecutive_count,
        "threshold": esc.threshold,
        "next_step": esc.next_step,
        "notice": esc.notice,
    }
    return updated


def apply_repeat_guard_to_result(
    guard: RepeatErrorGuard,
    bucket_key: str,
    tool_name: str,
    result: Any,
) -> tuple[Any, bool]:
    """Apply repeat-error circuit breaker to a ``call_tool`` result.

    Returns ``(updated_result, is_error)`` so callers can update telemetry
    accurately even when ``@mcp_error_boundary`` returns an error dict.
    """
    if isinstance(result, dict):
        err_info = _extract_error_payload(result)
        if err_info is None:
            guard.record_success(bucket_key)
            return result, False
        esc = guard.record_error(bucket_key, tool_name, err_info[0], err_info[1])
        return (_inject_escalation(result, esc) if esc else result), True

    if isinstance(result, CallToolResult):
        structured = result.structured_content
        err_info = _extract_error_payload(structured) if isinstance(structured, dict) else None
        if err_info is None and result.content and isinstance(result.content[0], TextContent):
            try:
                parsed = json.loads(result.content[0].text)
            except ValueError:
                parsed = None
            err_info = _extract_error_payload(parsed)
        else:
            parsed = structured

        if err_info is None and not result.is_error:
            guard.record_success(bucket_key)
            return result, False

        code, msg = err_info or ("TOOL_ERROR", result.content[0].text if result.content and isinstance(result.content[0], TextContent) else "")
        esc = guard.record_error(bucket_key, tool_name, code, msg)
        if esc is None:
            return result, True

        new_structured = _inject_escalation(structured, esc) if isinstance(structured, dict) else structured
        new_content = list(result.content)
        if new_content and isinstance(new_content[0], TextContent):
            if isinstance(parsed, dict):
                new_content[0] = new_content[0].model_copy(
                    update={"text": compact_json_dumps(_inject_escalation(parsed, esc))}
                )
            else:
                new_content[0] = new_content[0].model_copy(
                    update={"text": f"{new_content[0].text}\n\n{esc.notice}"}
                )
        return result.model_copy(update={"content": new_content, "structured_content": new_structured}), True

    if isinstance(result, tuple) and len(result) == 2 and isinstance(result[1], dict):
        unstructured, structured = result
        err_info = _extract_error_payload(structured)
        if err_info is None:
            guard.record_success(bucket_key)
            return result, False
        esc = guard.record_error(bucket_key, tool_name, err_info[0], err_info[1])
        if esc is None:
            return result, True
        new_structured = _inject_escalation(structured, esc)
        if isinstance(unstructured, list) and unstructured and isinstance(unstructured[0], TextContent):
            try:
                parsed = json.loads(unstructured[0].text)
                if isinstance(parsed, dict):
                    unstructured = [
                        unstructured[0].model_copy(
                            update={"text": compact_json_dumps(_inject_escalation(parsed, esc))}
                        ),
                        *unstructured[1:],
                    ]
            except ValueError:
                pass
        return (unstructured, new_structured), True

    guard.record_success(bucket_key)
    return result, False


__all__ = [
    "REPEAT_GUARD_THRESHOLD",
    "RepeatErrorGuard",
    "RepeatGuardEscalation",
    "apply_repeat_guard_to_result",
    "hash_principal_bucket",
]
