"""Tests for CloudBase-inspired RepeatErrorGuard and OpenConnector-inspired ToolPolicySnapshot."""

from __future__ import annotations

import asyncio
import json

import pytest
from mcp.server.mcpserver.exceptions import ToolError

from marketing_mcp.app import Application
from marketing_mcp.config import Settings
from marketing_mcp.mcp.inventory import ToolFilterConfig, ToolInventory
from marketing_mcp.mcp.policy_snapshot import PolicyRules, ToolPolicySnapshot
from marketing_mcp.mcp.protocol import PyMCMarketingMCPServer
from marketing_mcp.mcp.repeat_guard import (
    REPEAT_GUARD_THRESHOLD,
    RepeatErrorGuard,
    hash_principal_bucket,
)
from marketing_mcp.mcp.server import create_server


def _make_app(tmp_path) -> Application:
    return Application(
        Settings(
            data_dir=tmp_path / "data",
            artifact_dir=tmp_path / "artifacts",
            metadata_db=tmp_path / "metadata.db",
            ingest_dir=tmp_path,
        )
    )


def test_repeat_error_guard_triggers_at_threshold_and_resets_on_success() -> None:
    guard = RepeatErrorGuard(threshold=3, max_buckets=4)
    bucket = hash_principal_bucket("tenant-a:user-1")

    assert guard.record_error(bucket, "diagnose_mmm", "MODEL_NOT_FOUND", "missing m1") is None
    assert guard.record_error(bucket, "diagnose_mmm", "MODEL_NOT_FOUND", "missing m1") is None
    esc = guard.record_error(bucket, "diagnose_mmm", "MODEL_NOT_FOUND", "missing m1")
    assert esc is not None
    assert esc.code == "MODEL_NOT_FOUND"
    assert esc.consecutive_count == REPEAT_GUARD_THRESHOLD
    assert "[REPEAT_GUARD]" in esc.notice

    guard.record_success(bucket)
    assert guard.snapshot(bucket)["consecutive_count"] == 0
    assert guard.record_error(bucket, "diagnose_mmm", "MODEL_NOT_FOUND", "missing m1") is None


def test_repeat_error_guard_evicts_oldest_bucket() -> None:
    guard = RepeatErrorGuard(threshold=2, max_buckets=2)
    guard.record_error("b1", "t", "INTERNAL_ERROR", "boom")
    guard.record_error("b2", "t", "INTERNAL_ERROR", "boom")
    guard.record_error("b3", "t", "INTERNAL_ERROR", "boom")
    assert guard.snapshot("b1")["consecutive_count"] == 0
    assert guard.snapshot("b3")["consecutive_count"] == 1


def test_protocol_server_injects_repeat_guard_on_repeated_error_envelope(tmp_path) -> None:
    server = create_server(_make_app(tmp_path))

    async def _run() -> None:
        for attempt in range(1, 4):
            res = await server.call_tool("diagnose_mmm", {"model_id": "missing_model"})
            payload = json.loads(res.content[0].text)
            assert "error" in payload
            if attempt < 3:
                assert "repeat_guard" not in payload
            else:
                assert payload["repeat_guard"]["consecutive_count"] == 3
                assert payload["repeat_guard"]["code"] == "MODEL_NOT_FOUND"

    asyncio.run(_run())


def test_protocol_server_injects_repeat_guard_on_tool_error(tmp_path) -> None:
    server = PyMCMarketingMCPServer("test-server")

    @server.tool(name="always_fails")
    async def always_fails() -> dict[str, str]:
        raise ToolError("bad input")

    async def _run() -> None:
        for attempt in range(1, 4):
            with pytest.raises(ToolError) as exc_info:
                await server.call_tool("always_fails", {})
            if attempt < 3:
                assert "[REPEAT_GUARD]" not in str(exc_info.value)
            else:
                assert "[REPEAT_GUARD]" in str(exc_info.value)

    asyncio.run(_run())


def test_tool_policy_snapshot_layered_allow_and_block() -> None:
    snapshot = ToolPolicySnapshot(
        deployment=PolicyRules(allowed_tools=("get_*", "submit_*"), blocked_tools=("submit_fit_*",)),
        runtime=PolicyRules(blocked_tools=("get_posterior_plots",)),
        token=PolicyRules(allowed_tools=("get_model_status", "get_posterior_plots")),
    )

    allowed = snapshot.evaluate("get_model_status")
    assert allowed.allowed is True
    assert allowed.code == "tool_allowed"
    assert len(allowed.checks) == 2

    blocked_deploy = snapshot.evaluate("submit_fit_mmm_job")
    assert blocked_deploy.allowed is False
    assert blocked_deploy.code == "tool_blocked"

    blocked_runtime = snapshot.evaluate("get_posterior_plots")
    assert blocked_runtime.allowed is False
    assert blocked_runtime.code == "tool_blocked"

    denied_token = snapshot.evaluate("submit_budget_optimization_job")
    assert denied_token.allowed is False
    assert denied_token.code == "tool_not_allowed"


def test_tool_inventory_enforces_policy_snapshot_from_config() -> None:
    inv = ToolInventory(
        ToolFilterConfig(
            allowed_tools=("get_*", "list_*"),
            blocked_tools=("get_posterior_plots",),
        )
    )
    assert inv.is_tool_enabled("get_model_status") is True
    assert inv.is_tool_enabled("list_datasets") is True
    assert inv.is_tool_enabled("get_posterior_plots") is False
    assert inv.is_tool_enabled("fit_mmm") is False
    assert inv.evaluate_policy("get_posterior_plots").code == "tool_blocked"
