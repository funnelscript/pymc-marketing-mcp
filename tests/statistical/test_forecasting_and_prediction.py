"""Real PyMC-Marketing statistical tests for predict_mmm, BassModel, and MVITS."""

from __future__ import annotations

import asyncio
import json

import numpy as np
import pandas as pd
import pytest

from marketing_mcp.app import Application
from marketing_mcp.config import Settings
from marketing_mcp.errors import DomainError
from marketing_mcp.mcp.server import create_server
from marketing_mcp.schemas.models import (
    AdstockConfig,
    AnalyzeITSInput,
    FitBassModelInput,
    FitMMMInput,
    MMMPredictionInput,
    PredictBassAdoptionInput,
    SamplerConfig,
    SaturationConfig,
)

pytestmark = pytest.mark.statistical


def _make_app(tmp_path) -> Application:
    return Application(
        Settings(
            data_dir=tmp_path / "data",
            artifact_dir=tmp_path / "artifacts",
            metadata_db=tmp_path / "metadata.db",
            ingest_dir=tmp_path,
        )
    )


def test_real_predict_mmm_requires_approval_and_forecasts(tmp_path) -> None:
    app = _make_app(tmp_path)
    rng = np.random.default_rng(7)
    n_weeks = 60
    dates = pd.date_range("2024-01-01", periods=n_weeks, freq="W-MON")
    meta = rng.uniform(100.0, 500.0, n_weeks)
    search = rng.uniform(80.0, 400.0, n_weeks)
    sales = 1200.0 + 1.8 * meta + 1.4 * search + rng.normal(0.0, 20.0, n_weeks)

    csv_path = tmp_path / "mmm_forecast.csv"
    pd.DataFrame({"date": dates.strftime("%Y-%m-%d"), "meta": meta, "search": search, "sales": sales}).to_csv(
        csv_path, index=False
    )
    ds = app.datasets.register_file(str(csv_path))
    fit = app.models.fit(
        FitMMMInput(
            dataset_id=ds.dataset_id,
            date_column="date",
            target_column="sales",
            channel_columns=["meta", "search"],
            adstock=AdstockConfig(type="none", l_max=1),
            saturation=SaturationConfig(type="none"),
            sampler=SamplerConfig(draws=400, tune=500, chains=2, target_accept=0.95, random_seed=7),
        )
    )
    model_id = fit.model_id

    future_periods = [
        {"date": (dates[-1] + pd.Timedelta(days=7)).strftime("%Y-%m-%d"), "meta": 300.0, "search": 250.0},
        {"date": (dates[-1] + pd.Timedelta(days=14)).strftime("%Y-%m-%d"), "meta": 320.0, "search": 260.0},
    ]

    with pytest.raises(DomainError) as exc_info:
        app.decisions.predict(MMMPredictionInput(model_id=model_id, future_periods=future_periods))
    assert exc_info.value.code == "MODEL_NOT_DIAGNOSED"

    # Admission must be earned by real diagnostics, never a metadata override.
    diag = app.diagnostics.diagnose(model_id)
    assert diag.decision_tools_enabled, diag.model_dump()
    assert diag.decision_status in {"approved", "approved_with_caution"}

    res = app.decisions.predict(MMMPredictionInput(model_id=model_id, future_periods=future_periods))
    assert len(res["periods"]) == 2
    for period in res["periods"]:
        assert period["hdi_low"] <= period["median"] <= period["hdi_high"]
    assert res["scale"] == "original"
    assert res["target_variable"] == "y_original_scale"
    assert res["interval_method"] == "equal_tailed_quantile"
    for period, row in zip(res["periods"], future_periods, strict=True):
        assert period["date"] == row["date"]
        generating_mean = 1200 + 1.8 * row["meta"] + 1.4 * row["search"]
        assert period["mean"] == pytest.approx(generating_mean, rel=0.15)
    assert res["total_forecast"]["mean"] == pytest.approx(sum(p["mean"] for p in res["periods"]))

    server = create_server(app)
    mcp_res = asyncio.run(
        server.call_tool(
            "predict_mmm",
            {"config": {"model_id": model_id, "future_periods": future_periods}},
        )
    )
    payload = json.loads(mcp_res.content[0].text)
    assert payload["summary"]["horizon_periods"] == 2


def test_real_bass_diffusion_fit_and_predict(tmp_path) -> None:
    app = _make_app(tmp_path)
    sales = [10, 18, 30, 48, 70, 95, 115, 125, 120, 105, 85, 65, 48, 35, 25]
    csv_path = tmp_path / "bass_adoption.csv"
    pd.DataFrame({"week": list(range(1, len(sales) + 1)), "adopters": sales}).to_csv(csv_path, index=False)
    ds = app.datasets.register_file(str(csv_path))

    fitted = app.forecasting.fit_bass(
        FitBassModelInput(
            dataset_id=ds.dataset_id,
            value_col="adopters",
            time_col="week",
            method="advi",
            random_seed=42,
        )
    )
    assert fitted["model_type"] == "bass"
    assert "p" in fitted["parameters"]
    assert "q" in fitted["parameters"]
    assert "m" in fitted["parameters"]

    pred = app.forecasting.predict_bass(
        PredictBassAdoptionInput(model_id=fitted["model_id"], horizon_periods=5, hdi_prob=0.90)
    )
    assert len(pred["periods"]) == 5
    cum_means = [p["cumulative"]["mean"] for p in pred["periods"]]
    assert all(cum_means[i] <= cum_means[i + 1] + 1e-6 for i in range(len(cum_means) - 1))

    server = create_server(app)
    mcp_res = asyncio.run(
        server.call_tool(
            "predict_bass_adoption",
            {"config": {"model_id": fitted["model_id"], "horizon_periods": 3}},
        )
    )
    payload = json.loads(mcp_res.content[0].text)
    assert payload["summary"]["horizon_periods"] == 3


def test_real_mv_its_causal_impact(tmp_path) -> None:
    app = _make_app(tmp_path)
    rng = np.random.default_rng(42)
    n_pre, n_post = 20, 10
    dates = pd.date_range("2024-01-01", periods=n_pre + n_post, freq="W-MON")
    ctrl = 100.0 + rng.normal(0.0, 4.0, n_pre + n_post)
    existing = np.concatenate([ctrl[:n_pre], ctrl[n_pre:] - 12.0])
    treated = np.concatenate([np.zeros(n_pre), 25.0 + rng.normal(0.0, 2.0, n_post)])

    csv_path = tmp_path / "mv_its.csv"
    pd.DataFrame(
        {
            "date": dates.strftime("%Y-%m-%d"),
            "ctrl_sales": existing,
            "new_product_sales": treated,
        }
    ).to_csv(csv_path, index=False)
    ds = app.datasets.register_file(str(csv_path))

    res = app.forecasting.analyze_its(
        AnalyzeITSInput(
            dataset_id=ds.dataset_id,
            date_col="date",
            treated_col="new_product_sales",
            control_cols=["ctrl_sales"],
            intervention_date=dates[n_pre].strftime("%Y-%m-%d"),
            saturated_market=True,
            method="advi",
            random_seed=42,
        )
    )
    assert res["pre_periods"] == n_pre
    assert res["post_periods"] == n_post
    cum = res["cumulative_causal_impact"]
    assert cum["hdi_low"] <= cum["median"] <= cum["hdi_high"]
    assert np.isfinite(cum["mean"]) and cum["mean"] != 0.0

    server = create_server(app)
    mcp_res = asyncio.run(
        server.call_tool(
            "analyze_interrupted_time_series",
            {
                "config": {
                    "dataset_id": ds.dataset_id,
                    "date_col": "date",
                    "treated_col": "new_product_sales",
                    "control_cols": ["ctrl_sales"],
                    "intervention_date": dates[n_pre].strftime("%Y-%m-%d"),
                    "method": "advi",
                }
            },
        )
    )
    payload = json.loads(mcp_res.content[0].text)
    assert payload["summary"]["post_periods"] == n_post
