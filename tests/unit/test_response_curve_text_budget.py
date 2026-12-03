"""Keep large response-curve text useful without mutating MCP structured output."""

import asyncio
import json
from typing import Any

from mcp.types import CallToolResult, TextContent

from marketing_mcp.mcp.envelope import env
from marketing_mcp.mcp.protocol import PyMCMarketingMCPServer
from marketing_mcp.mcp.serialization import (
    DEFAULT_MAX_ANSWER_CHARS,
    compact_json_dumps,
    compact_tool_result,
)


def _curve_response(count: int) -> dict[str, Any]:
    grid = [round(i / 50, 4) for i in range(51)]
    med = [round(432.1234 * i / (i + 15), 4) for i in range(51)]
    scale = 917.562527071903
    original = [x * scale for x in grid]
    return env(summary={"method": "sample_saturation_curve", "channels": {
        f"media_{i:02d}": {
            "spend_grid": grid,
            "spend_grid_units": "model_scaled",
            "response_units": "original_target",
            "original_spend_scale": scale,
            "original_spend_grid": original,
            "lower_94": [round(x * 0.8, 4) for x in med],
            "median_response": med,
            "upper_94": [round(x * 1.2, 4) for x in med],
            "historical_spend_max": 800.0,
            "transport_curve": {"spend": original[::2], "median_response": med[::2]},
            "sparkline": "▁▂▃▄▅▆▇█",
        }
        for i in range(count)
    }})


def test_protocol_presents_bounded_text_only_for_large_response_curves():
    raw = _curve_response(75)
    raw_text = compact_json_dumps(raw)
    assert len(raw_text) > DEFAULT_MAX_ANSWER_CHARS
    server = PyMCMarketingMCPServer("curve-test")

    @server.tool(name="get_response_curves")
    async def get_response_curves(model_id: str) -> dict[str, Any]:
        return raw if model_id == "large" else _curve_response(1)

    @server.tool(name="other")
    async def other() -> dict[str, Any]:
        return raw

    result = asyncio.run(server.call_tool("get_response_curves", {"model_id": "large"}))
    assert isinstance(result, CallToolResult)
    assert result.structured_content == raw
    projected = json.loads(result.content[0].text)
    assert len(result.content[0].text) <= DEFAULT_MAX_ANSWER_CHARS
    assert set(projected["summary"]["text_projection"]["omitted_channel_fields"]) == {
        "original_spend_grid", "transport_curve", "sparkline"
    }
    assert len(projected["summary"]["channels"]) == 75
    for channel, item in projected["summary"]["channels"].items():
        original = raw["summary"]["channels"][channel]
        for key in ("spend_grid", "spend_grid_units", "original_spend_scale", "response_units",
                    "lower_94", "median_response", "upper_94", "historical_spend_max"):
            assert item[key] == original[key]
        for key in ("original_spend_grid", "transport_curve", "sparkline"):
            assert key not in item

    small = asyncio.run(server.call_tool("get_response_curves", {"model_id": "small"}))
    assert json.loads(small.content[0].text) == small.structured_content == _curve_response(1)
    unrelated = asyncio.run(server.call_tool("other", {}))
    assert json.loads(unrelated.content[0].text)["status"] == "truncated"
    assert unrelated.structured_content == raw


def test_response_curve_projection_falls_back_to_original_truncation_envelope():
    raw = _curve_response(40)
    raw_text = compact_json_dumps(raw)
    dto = CallToolResult(
        content=[TextContent(type="text", text=raw_text)],
        structuredContent=raw,
        isError=False,
    )
    result = compact_tool_result(dto, max_answer_chars=800, tool_name="get_response_curves")
    text = json.loads(result.content[0].text)
    assert text["status"] == "truncated"
    assert text["original_chars"] == len(raw_text)
    assert result.structured_content == raw
