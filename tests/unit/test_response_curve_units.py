"""Response curve units from upstream and through MCP decision orchestration."""

from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest
import xarray as xr

from marketing_mcp import accelerators
from marketing_mcp.adapters.pymc_marketing import PyMCMarketingAdapter
from marketing_mcp.services.decision_service import DecisionService


@pytest.fixture
def adapter():
    return PyMCMarketingAdapter()


def test_real_upstream_curve_exposes_original_spend_and_classifies_on_same_scale(adapter):
    model = adapter.MMM(
        date_column="date",
        channel_columns=["search"],
        adstock=adapter.GeometricAdstock(l_max=1),
        saturation=adapter.LogisticSaturation(),
    )
    model.X = pd.DataFrame({"search": np.linspace(10.0, 200.0, 20)})
    model.idata = xr.DataTree.from_dict(
        {
            "posterior": xr.Dataset(
                {
                    "saturation_lam": (("chain", "draw", "channel"), np.full((1, 2, 1), 2.0)),
                    "saturation_beta": (("chain", "draw", "channel"), np.full((1, 2, 1), 3.0)),
                },
                coords={"channel": ["search"]},
            ),
            "constant_data": xr.Dataset(
                {"channel_scale": (("channel",), [400.0]), "target_scale": xr.DataArray(100.0)},
                coords={"channel": ["search"]},
            ),
        }
    )

    curve = adapter.response_curves(model)["channels"]["search"]
    assert curve["spend_grid_units"] == "model_scaled"
    assert curve["spend_grid"][-1] == 1.0  # legacy normalized axis
    assert curve["original_spend_grid"][-1] == 400.0
    assert curve["original_spend_scale"] == 400.0
    assert curve["median_response"][-1] == pytest.approx(300 * np.tanh(1), abs=0.0001)
    assert curve["response_units"] == "original_target"
    assert curve["half_saturation_spend_original"] == pytest.approx(
        400 * curve["half_saturation_spend"], abs=0.025
    )
    assert curve["historical_spend_max"] == 200.0
    assert curve["support_class"] == "extrapolated"
    assert all(lo <= mid <= hi for lo, mid, hi in zip(
        curve["lower_94"], curve["median_response"], curve["upper_94"], strict=True
    ))


def test_panel_and_unknown_coordinates_never_claim_original_spend_or_comparable_support(adapter):
    grid = np.linspace(0, 1, 100)
    da = xr.DataArray(
        np.ones((100, 2, 1)),
        dims=("x", "region", "channel"),
        coords={"x": grid, "region": ["a", "b"], "channel": ["search"]},
    )
    scales = xr.DataArray(
        [[100.0], [400.0]], dims=("region", "channel"),
        coords={"region": ["a", "b"], "channel": ["search"]},
    )
    model = SimpleNamespace(
        sample_saturation_curve=lambda: da,
        X=pd.DataFrame({"search": np.linspace(10.0, 200.0, 20)}),
        data=SimpleNamespace(get_channel_scale=lambda: scales),
    )
    for points, reason in (
        (da, "panel_aggregate"),
        (da.sel(region="a", drop=True), "channel_scale_unavailable"),
    ):
        model.sample_saturation_curve = lambda: points
        curve = adapter.response_curves(model)["channels"]["search"]
        assert curve["original_spend_grid"] is None
        assert curve["original_spend_scale"] is None
        assert curve["half_saturation_spend_original"] is None
        assert curve["original_spend_unavailable_reason"] == reason
        assert curve["support_class"] == "not_comparable"


def test_service_compresses_channels_shape_and_declares_axis_units(adapter, monkeypatch):
    grid = np.linspace(0, 1, 100)
    shape = xr.DataArray(
        grid[:, None], dims=("x", "channel"), coords={"x": grid, "channel": ["search"]},
    )
    scales = xr.DataArray([400.0], dims=("channel",), coords={"channel": ["search"]})
    model = SimpleNamespace(
        sample_saturation_curve=lambda: shape,
        data=SimpleNamespace(get_channel_scale=lambda: scales),
    )
    record = SimpleNamespace(dataset_id="dataset", diagnostics=None, validation_state="not_diagnosed")
    modeling = SimpleNamespace(load_model=lambda _: (model, record), adapter_factory=lambda: adapter)
    calls = []
    lttb = accelerators.compress_curve_lttb

    def trace_lttb(xs, ys, max_points):
        calls.append((xs[-1], max_points))
        return lttb(xs, ys, max_points)
    monkeypatch.setattr(accelerators, "compress_curve_lttb", trace_lttb)

    point_data = DecisionService(None, modeling).response_curves("id")["channels"]["search"]
    compressed = point_data["transport_curve"]
    assert calls == [(400.0, 30)]
    assert compressed["spend_units"] == "original_channel"
    assert compressed["spend"][0] == 0
    assert compressed["spend"][-1] == 400
    assert 2 <= compressed["downsampled_points"] <= 30
    assert all(a < b for a, b in zip(compressed["spend"], compressed["spend"][1:]))
    assert point_data["sparkline"]
    assert len(point_data["median_response"]) > compressed["downsampled_points"]
