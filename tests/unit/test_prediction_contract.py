"""T5: Unit tests for predict_mmm admission, original-scale selection, and coordinate alignment."""

from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest
import xarray as xr

from marketing_mcp.adapters.pymc_marketing import PyMCMarketingAdapter
from marketing_mcp.app import Application
from marketing_mcp.config import Settings
from marketing_mcp.errors import DomainError
from marketing_mcp.schemas.models import MMMPredictionInput, ModelRecord


class _FakeMMM:
    def __init__(self, pp: xr.Dataset, *, controls: list[str] | None = None, dims: tuple[str, ...] = ()):
        self._pp = pp
        self.date_column = "date"
        self.channel_columns = ["meta", "google"]
        self.control_columns = controls or []
        self.dims = dims
        self.called = False

    def sample_posterior_predictive(self, **kwargs):
        self.called = True
        return self._pp


def _make_pp_dataset(include_original: bool = True, with_panel: bool = False) -> xr.Dataset:
    dates = pd.to_datetime(["2025-03-03", "2025-03-10"])
    if with_panel:
        coords = {"chain": [0, 1], "draw": [0, 1, 2], "date": dates, "geo": ["EG", "SA"]}
        dims = ("chain", "draw", "date", "geo")
        scaled = np.full((2, 3, 2, 2), 0.71564)
        orig = np.full((2, 3, 2, 2), 3500.0)
    else:
        coords = {"chain": [0, 1], "draw": [0, 1, 2], "date": dates}
        dims = ("chain", "draw", "date")
        scaled = np.full((2, 3, 2), 0.71564)
        orig = np.full((2, 3, 2), 7000.0)

    data_vars = {"y": (dims, scaled)}
    if include_original:
        data_vars["y_original_scale"] = (dims, orig)
    return xr.Dataset(data_vars, coords=coords)


def test_predict_mmm_selects_original_scale_over_scaled_y():
    pp = _make_pp_dataset(include_original=True, with_panel=False)
    fake_model = _FakeMMM(pp)
    future_df = pd.DataFrame(
        [
            {"date": pd.Timestamp("2025-03-03"), "meta": 100.0, "google": 200.0},
            {"date": pd.Timestamp("2025-03-10"), "meta": 110.0, "google": 210.0},
        ]
    )
    res = PyMCMarketingAdapter().predict_mmm(fake_model, future_df, hdi_prob=0.90)
    assert res["target_variable"] == "y_original_scale"
    assert res["scale"] == "original"
    assert res["periods"][0]["mean"] == pytest.approx(7000.0)
    assert res["total_forecast"]["mean"] == pytest.approx(14000.0)


def test_predict_mmm_fails_closed_when_original_scale_missing():
    pp = _make_pp_dataset(include_original=False, with_panel=False)
    fake_model = _FakeMMM(pp)
    future_df = pd.DataFrame(
        [
            {"date": pd.Timestamp("2025-03-03"), "meta": 100.0, "google": 200.0},
            {"date": pd.Timestamp("2025-03-10"), "meta": 110.0, "google": 210.0},
        ]
    )
    with pytest.raises(DomainError) as exc_info:
        PyMCMarketingAdapter().predict_mmm(fake_model, future_df, hdi_prob=0.90)
    assert exc_info.value.code == "MISSING_ORIGINAL_SCALE"


def test_predict_mmm_panel_sums_sample_wise():
    pp = _make_pp_dataset(include_original=True, with_panel=True)
    fake_model = _FakeMMM(pp, dims=("geo",))
    future_df = pd.DataFrame(
        [
            {"date": pd.Timestamp("2025-03-03"), "geo": "EG", "meta": 100.0, "google": 200.0},
            {"date": pd.Timestamp("2025-03-03"), "geo": "SA", "meta": 100.0, "google": 200.0},
            {"date": pd.Timestamp("2025-03-10"), "geo": "EG", "meta": 110.0, "google": 210.0},
            {"date": pd.Timestamp("2025-03-10"), "geo": "SA", "meta": 110.0, "google": 210.0},
        ]
    )
    res = PyMCMarketingAdapter().predict_mmm(fake_model, future_df, hdi_prob=0.90)
    assert res["periods"][0]["mean"] == pytest.approx(7000.0)
    assert res["total_forecast"]["mean"] == pytest.approx(14000.0)


def _setup_approved_decision_service(tmp_path, fake_model: _FakeMMM) -> tuple[Application, str]:
    settings = Settings(
        data_dir=tmp_path / "data",
        artifact_dir=tmp_path / "artifacts",
        metadata_db=tmp_path / "metadata.db",
        ingest_dir=tmp_path,
        auth_enabled=False,
    )
    app = Application(settings)
    now = datetime.now(UTC).isoformat()
    model_id = "mmm_pred_contract"
    rec = ModelRecord(
        model_id=model_id,
        dataset_id="ds_dummy",
        status="completed",
        validation_state="approved",
        diagnostics={"decision_status": "approved", "failures": [], "warnings": []},
        config={
            "date_column": "date",
            "target_column": "revenue",
            "channel_columns": ["meta", "google"],
            "control_columns": fake_model.control_columns,
            "dims": list(fake_model.dims),
        },
        created_at=now,
        updated_at=now,
    )
    app.metadata.put_model(rec.model_dump())
    app.models.load_model = lambda mid, principal=None: (fake_model, rec)
    app.models.adapter_factory = lambda: SimpleNamespace(predict_mmm=PyMCMarketingAdapter().predict_mmm)
    return app, model_id


@pytest.mark.parametrize(
    "bad_rows",
    [
        [{"date": "2025-03-03", "meta": -500.0, "google": 200.0}],
        [{"date": "2025-03-03", "meta": float("nan"), "google": 200.0}],
        [{"date": "2025-03-03", "meta": float("inf"), "google": 200.0}],
        [{"date": "not-a-date", "meta": 100.0, "google": 200.0}],
        [
            {"date": "2025-03-03", "meta": 100.0, "google": 200.0},
            {"date": "2025-03-03", "meta": 150.0, "google": 250.0},
        ],
    ],
)
def test_decision_predict_rejects_invalid_future_periods_before_sampler(tmp_path, bad_rows):
    pp = _make_pp_dataset(include_original=True)
    fake_model = _FakeMMM(pp)
    app, model_id = _setup_approved_decision_service(tmp_path, fake_model)

    with pytest.raises(DomainError) as exc_info:
        app.decisions.predict(MMMPredictionInput(model_id=model_id, future_periods=bad_rows))
    assert exc_info.value.code == "INVALID_PREDICTION_INPUT"
    assert fake_model.called is False


def test_decision_predict_rejects_missing_control_column(tmp_path):
    pp = _make_pp_dataset(include_original=True)
    fake_model = _FakeMMM(pp, controls=["promo"])
    app, model_id = _setup_approved_decision_service(tmp_path, fake_model)

    with pytest.raises(DomainError) as exc_info:
        app.decisions.predict(
            MMMPredictionInput(
                model_id=model_id,
                future_periods=[{"date": "2025-03-03", "meta": 100.0, "google": 200.0}],
            )
        )
    assert exc_info.value.code == "INVALID_PREDICTION_INPUT"
    assert fake_model.called is False


@pytest.mark.parametrize("defect", ["wrong_date", "nonfinite", "unexpected_dim", "missing_cell"])
def test_forecast_rejects_invalid_posterior_coordinates_and_samples(defect):
    pp = _make_pp_dataset(include_original=True, with_panel=defect == "missing_cell")
    if defect == "wrong_date":
        pp = pp.assign_coords(date=pd.to_datetime(["2025-03-03", "2025-03-17"]))
    elif defect == "nonfinite":
        pp["y_original_scale"].values[0, 0, 0] = np.nan
    elif defect == "unexpected_dim":
        pp = pp.expand_dims(unknown=[1, 2])
    dims = ("geo",) if defect == "missing_cell" else ()
    if defect == "missing_cell":
        pp = pp.sel(geo=["EG"])
    model = _FakeMMM(pp, dims=dims)
    rows = [
        {"date": pd.Timestamp(date), "meta": 100.0, "google": 200.0, **({"geo": geo} if geo else {})}
        for date in ("2025-03-03", "2025-03-10")
        for geo in (("EG", "SA") if dims else (None,))
    ]
    with pytest.raises(DomainError) as exc:
        PyMCMarketingAdapter().predict_mmm(model, pd.DataFrame(rows))
    assert exc.value.code in {"POSTERIOR_PREDICTIVE_FAILED", "NON_FINITE_POSTERIOR"}


def test_forecast_labels_coordinates_not_input_order():
    pp = _make_pp_dataset()
    pp["y_original_scale"].values[:, :, 1] = 9000
    pp = pp.isel(date=[1, 0])
    future_df = pd.DataFrame({"date": pd.to_datetime(["2025-03-03", "2025-03-10"]),
                              "meta": [100, 120], "google": [200, 230]})
    result = PyMCMarketingAdapter().predict_mmm(_FakeMMM(pp), future_df)
    assert [row["date"] for row in result["periods"]] == ["2025-03-03", "2025-03-10"]
    assert [row["mean"] for row in result["periods"]] == pytest.approx([7000, 9000])
