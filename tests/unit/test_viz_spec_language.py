"""Tests for the FlexViz-inspired declarative visualization & co-exploration language."""

from __future__ import annotations

import asyncio
import base64
import gzip
import json
from pathlib import Path

import pandas as pd
import pytest
from starlette.applications import Starlette
from starlette.testclient import TestClient

from marketing_mcp.app import Application
from marketing_mcp.config import Settings
from marketing_mcp.errors import DomainError
from marketing_mcp.http.viz import VizControlAPI
from marketing_mcp.mcp.server import create_server
from marketing_mcp.viz.handles import VizHandleStore
from marketing_mcp.viz.spec import (
    AxisRange,
    ClauseFilter,
    DashboardSpec,
    FigureSpec,
    GridItem,
    InteractionState,
    LayoutSpec,
    SelectionPredicate,
    SelectionState,
    TraceSpec,
    decode_spec,
    encode_spec,
)


def _make_app(tmp_path: Path) -> tuple[Application, str]:
    app = Application(
        Settings(
            data_dir=tmp_path / "data",
            artifact_dir=tmp_path / "artifacts",
            metadata_db=tmp_path / "metadata.db",
            ingest_dir=tmp_path,
        )
    )
    csv_path = tmp_path / "media.csv"
    df = pd.DataFrame(
        {
            "date": pd.date_range("2025-01-01", periods=10, freq="W").strftime("%Y-%m-%d"),
            "channel": ["search", "social"] * 5,
            "spend": [100.0, 200.0, 150.0, 250.0, 300.0, 120.0, 180.0, 220.0, 400.0, 500.0],
            "revenue": [500.0, 700.0, 600.0, 800.0, 900.0, 520.0, 680.0, 750.0, 1100.0, 1300.0],
        }
    )
    df.to_csv(csv_path, index=False)
    res = app.datasets.register_file(csv_path)
    return app, res.dataset_id


def test_spec_validation_rejects_illegal_states():
    with pytest.raises(ValueError, match="exactly one"):
        ClauseFilter(column="spend", range=(0, 10), values=["a"])

    with pytest.raises(ValueError, match="only valid with"):
        ClauseFilter(column="channel", values=["search"], closed="left")

    with pytest.raises(ValueError, match="min must be <= max"):
        AxisRange(min=100, max=10)

    with pytest.raises(ValueError, match="bar_mode"):
        FigureSpec(
            uid="f1",
            traces=[
                TraceSpec(uid="t1", trace_type="bar", display={"bar_mode": "group"}),
                TraceSpec(uid="t2", trace_type="bar", display={"bar_mode": "stack"}),
            ],
        )

    with pytest.raises(ValueError, match="heatmap"):
        FigureSpec(
            uid="f1",
            traces=[
                TraceSpec(uid="t1", trace_type="histogram2d"),
                TraceSpec(uid="t2", trace_type="corr_heatmap"),
            ],
        )

    with pytest.raises(ValueError, match="unknown figure"):
        DashboardSpec(
            figures=[FigureSpec(uid="f1")],
            state=InteractionState(viewport={"missing/x": AxisRange(min=0, max=1)}),
        )

    with pytest.raises(ValueError, match="unknown figure"):
        DashboardSpec(
            figures=[FigureSpec(uid="f1")],
            layout=LayoutSpec(grid_items=[GridItem(fig_uid="missing")]),
        )


def test_encode_decode_roundtrip_and_decompression_bomb_guard():
    spec = DashboardSpec(
        figures=[
            FigureSpec(
                uid="spend_line",
                source="ds_1",
                traces=[
                    TraceSpec(
                        uid="tr_1",
                        trace_type="line",
                        axes=("x", "y"),
                        data_ref={"x": "date", "y": "spend"},
                        recompute_axes=("x",),
                    )
                ],
            )
        ],
        state=InteractionState(
            selections=[
                SelectionState(
                    source_figure_uid="hist_1",
                    predicates=[SelectionPredicate(clauses=[ClauseFilter(column="spend", range=(100, 300))])],
                )
            ],
            cross_filter_mode="overlay",
            revision=2,
        ),
    )
    token = encode_spec(spec)
    decoded = decode_spec(token)
    assert decoded == spec

    # Oversized compressed payload must be rejected before unbounded memory growth
    oversized = gzip.compress(b"{" + b" " * 1024 + b"}")
    bomb_token = base64.urlsafe_b64encode(oversized).decode("ascii").rstrip("=")
    with pytest.raises(ValueError, match="byte budget"):
        decode_spec(bomb_token, max_decompressed_bytes=128)


def test_viz_handle_store_tenant_isolation(tmp_path: Path):
    store = VizHandleStore(tmp_path)
    spec = DashboardSpec(figures=[FigureSpec(uid="fig_a", source="ds_1")])

    entry = store.add(spec, owner="alice", tenant_id="tenant-a", note="initial")
    assert entry.handle == "viz:1"

    # Same tenant succeeds
    _, decoded = store.decode("viz:1", owner="alice", tenant_id="tenant-a")
    assert decoded.figures[0].uid == "fig_a"

    # Cross-tenant lookup fails closed
    with pytest.raises(DomainError) as exc_info:
        store.decode("viz:1", owner="bob", tenant_id="tenant-b")
    assert exc_info.value.code == "ARTIFACT_NOT_FOUND"


def _call_tool(mcp, name: str, arguments: dict) -> dict:
    response = asyncio.run(mcp.call_tool(name, arguments))
    return json.loads(response.content[0].text)


def test_create_and_query_viz_spec_cross_filter(tmp_path: Path):
    app, dataset_id = _make_app(tmp_path)
    mcp = create_server(app)

    figures = [
        {
            "uid": "spend_trend",
            "source": dataset_id,
            "source_kind": "dataset",
            "traces": [
                {
                    "uid": "t_line",
                    "trace_type": "line",
                    "axes": ["x", "y"],
                    "data_ref": {"x": "date", "y": "spend"},
                    "params": {"n_points": 10},
                    "recompute_axes": ["x"],
                }
            ],
        },
        {
            "uid": "channel_bar",
            "source": dataset_id,
            "source_kind": "dataset",
            "traces": [
                {
                    "uid": "t_bar",
                    "trace_type": "bar",
                    "axes": ["x", "y"],
                    "data_ref": {"x": "channel", "y": "revenue"},
                    "params": {"agg": "sum"},
                }
            ],
        },
    ]

    created = _call_tool(mcp, "create_viz_spec", {"figures": figures, "note": "initial view"})
    assert "error" not in created
    handle = created["summary"]["handle"]
    assert handle == "viz:1"
    rendered = created["summary"]["rendered"]
    assert len(rendered["figures"]) == 2
    assert rendered["figures"][0]["total_rows"] == 10
    assert len(rendered["figures"][0]["traces"][0]["sparkline"]) > 0

    # Cross-filter spend_trend by brushing channel == "search" on channel_bar in overlay mode
    queried = _call_tool(
        mcp,
        "query_viz_spec",
        {
            "handle": handle,
            "selections": [
                {
                    "source_figure_uid": "channel_bar",
                    "predicates": [{"clauses": [{"column": "channel", "values": ["search"]}]}],
                }
            ],
            "cross_filter_mode": "overlay",
            "record_state": True,
            "note": "brushed search",
            "actor": "human",
        },
    )
    assert "error" not in queried
    assert queried["summary"]["handle"] == "viz:2"
    q_rendered = queried["summary"]["rendered"]
    assert q_rendered["revision"] == 1
    spend_fig = q_rendered["figures"][0]
    assert spend_fig["filtered_rows"] == 5
    assert "baseline" in spend_fig["traces"][0]
    # Source figure does not filter itself
    assert q_rendered["figures"][1]["filtered_rows"] == 10


def test_read_viz_state_roundtrip(tmp_path: Path):
    app, dataset_id = _make_app(tmp_path)
    mcp = create_server(app)

    created = _call_tool(
        mcp,
        "create_viz_spec",
        {
            "figures": [
                {
                    "uid": "rev_hist",
                    "source": dataset_id,
                    "source_kind": "dataset",
                    "traces": [
                        {
                            "uid": "t_hist",
                            "trace_type": "histogram",
                            "axes": ["x"],
                            "data_ref": {"x": "revenue"},
                            "params": {"bins": 5},
                            "recompute_axes": ["x"],
                        }
                    ],
                }
            ],
            "state": {
                "viewport": {"rev_hist/x": {"min": 500, "max": 900}},
                "selections": [
                    {
                        "source_figure_uid": "other",
                        "predicates": [{"clauses": [{"column": "spend", "range": [100, 300], "closed": "both"}]}],
                    }
                ],
                "revision": 3,
            },
        },
    )
    assert "error" not in created
    read_back = _call_tool(mcp, "read_viz_state", {"handle": created["summary"]["handle"]})
    assert "error" not in read_back
    st = read_back["summary"]["state"]
    assert st["revision"] == 3
    assert st["viewport"]["rev_hist/x"] == {"min": 500.0, "max": 900.0}
    assert st["slices"][0]["total_rows"] == 10
    assert st["slices"][0]["filtered_rows"] == 8


def test_http_viz_routes_fail_closed_when_auth_enabled(tmp_path: Path):
    app, dataset_id = _make_app(tmp_path)
    spec = DashboardSpec(
        figures=[
            FigureSpec(
                uid="f1",
                source=dataset_id,
                traces=[TraceSpec(uid="t1", trace_type="histogram", data_ref={"x": "spend"})],
            )
        ]
    )
    app.viz_handles.add(spec, owner="local", tenant_id=None)

    protected_api = VizControlAPI(app, auth_enabled=True)
    protected_app = Starlette(routes=protected_api.routes())
    client = TestClient(protected_app)
    assert client.get("/viz/h/1").status_code == 401
    assert client.post("/viz/query", json={"spec": spec.model_dump(mode="json")}).status_code == 401

    open_api = VizControlAPI(app, auth_enabled=False)
    open_app = Starlette(routes=open_api.routes())
    open_client = TestClient(open_app)
    resp = open_client.get("/viz/h/1")
    assert resp.status_code == 200
    assert resp.json()["handle"] == "viz:1"
    q_resp = open_client.post("/viz/query", json={"encoded_spec": encode_spec(spec)})
    assert q_resp.status_code == 200
    assert q_resp.json()["figures"][0]["total_rows"] == 10
