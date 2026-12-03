"""Regression for QA-009: bounded, format-specific posterior plot delivery."""
from __future__ import annotations

import hashlib
import json

import pytest
from pydantic import AnyUrl

from marketing_mcp.app import Application
from marketing_mcp.config import Settings
from marketing_mcp.mcp.inventory import ToolFilterConfig
from marketing_mcp.mcp.server import create_server


@pytest.mark.asyncio
async def test_large_plot_response_keeps_resource_and_digest(tmp_path, monkeypatch):
    app = Application(Settings(data_dir=tmp_path / "data", artifact_dir=tmp_path / "artifacts",
                               metadata_db=tmp_path / "metadata.db", ingest_dir=tmp_path,
                               auth_enabled=False))
    model_id = "mmm_plot_qa"
    app.metadata.put_model({"model_id": model_id, "dataset_id": "qa", "owner": "local",
                            "status": "completed", "validation_state": "approved",
                            "artifact_path": "synthetic-test-model"})
    monkeypatch.setattr(app.models, "load_model", lambda *a, **k: (object(), {}))
    # Stub only rendering; exercise actual storage, tool encoding, and resource retrieval.
    png = b"\x89PNG\r\n\x1a\n" + b"x" * 154000
    svg = b"<svg xmlns='http://www.w3.org/2000/svg'></svg>"
    monkeypatch.setattr(app.plots, "_render_actual_vs_predicted",
                        lambda model, fmt: png if fmt == "png" else svg)
    server = create_server(app, tool_filter=ToolFilterConfig(max_answer_chars=120000))
    for fmt, payload in (("png", png), ("svg", svg)):
        result = await server.call_tool("get_posterior_plots",
            {"config": {"model_id": model_id, "plot_types": ["actual_vs_predicted"], "format": fmt}})
        content = getattr(result, "content", result)
        data = json.loads(content[0].text)
        assert data.get("status") != "truncated", data
        assert len(content[0].text) <= 120000
        entry = data["evidence"]["plots"]["actual_vs_predicted"]
        assert entry["success"] is True
        assert entry["sha256"] == hashlib.sha256(payload).hexdigest()
        assert entry["size_bytes"] == len(payload)
        assert entry["format"] == fmt
        assert "data_b64" not in entry
        resource = await server.read_resource(AnyUrl(entry["uri"]))
        assert resource[0].content == payload
    assert app.plots.get_cached_plot(model_id, "actual_vs_predicted", "png") == png
    assert app.plots.get_cached_plot(model_id, "actual_vs_predicted", "svg") == svg


@pytest.mark.asyncio
async def test_inline_opt_in_obeys_response_budget(tmp_path, monkeypatch):
    app = Application(Settings(data_dir=tmp_path / "data", artifact_dir=tmp_path / "artifacts",
                               metadata_db=tmp_path / "metadata.db", ingest_dir=tmp_path,
                               auth_enabled=False))
    model_id = "mmm_plot_inline"
    app.metadata.put_model({"model_id": model_id, "dataset_id": "qa", "owner": "local",
                            "status": "completed", "validation_state": "approved",
                            "artifact_path": "synthetic-test-model"})
    monkeypatch.setattr(app.models, "load_model", lambda *a, **k: (object(), {}))
    png = b"\x89PNG\r\n\x1a\n" + b"x" * 154000
    svg = b"<svg xmlns='http://www.w3.org/2000/svg'></svg>"
    monkeypatch.setattr(app.plots, "_render_actual_vs_predicted",
                        lambda model, fmt: png if fmt == "png" else svg)
    server = create_server(app, tool_filter=ToolFilterConfig(max_answer_chars=120000))
    import base64

    for fmt, payload in (("svg", svg), ("png", png)):
        result = await server.call_tool("get_posterior_plots",
            {"config": {"model_id": model_id, "plot_types": ["actual_vs_predicted"],
                        "format": fmt, "include_inline": True}})
        content = getattr(result, "content", result)
        data = json.loads(content[0].text)
        assert data.get("status") != "truncated"
        assert len(content[0].text) <= 120000
        entry = data["evidence"]["plots"]["actual_vs_predicted"]
        assert entry["artifact_uri"].startswith("blob://")
        if fmt == "svg":
            assert base64.b64decode(entry["data_b64"]) == payload
        else:
            assert "data_b64" not in entry
            assert any(w.get("code") == "PLOT_INLINE_OMITTED" for w in data["warnings"])
        resource = await server.read_resource(AnyUrl(entry["uri"]))
        assert resource[0].content == payload
