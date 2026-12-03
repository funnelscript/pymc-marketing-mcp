"""T6: Unit tests for Bass/ITS input admission, estimand guard, and interval honesty."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from marketing_mcp.app import Application
from marketing_mcp.config import Settings
from marketing_mcp.errors import DomainError
from marketing_mcp.schemas.models import AnalyzeITSInput, FitBassModelInput
from marketing_mcp.services.forecasting_service import _summarize_samples


def _make_app(tmp_path: Path) -> Application:
    return Application(
        Settings(
            data_dir=tmp_path / "data",
            artifact_dir=tmp_path / "artifacts",
            metadata_db=tmp_path / "metadata.db",
            ingest_dir=tmp_path,
            auth_enabled=False,
        )
    )


def test_summarize_samples_map_reports_interval_unavailable():
    summary = _summarize_samples(np.array([123.4]), hdi_prob=0.90, method="map")
    assert summary["mean"] == pytest.approx(123.4)
    assert summary["interval_available"] is False
    assert summary["hdi_low"] is None
    assert summary["hdi_high"] is None
    assert summary["interval_method"] == "unavailable_point_estimate_map"


def test_summarize_samples_advi_and_mcmc_metadata():
    samples = np.array([10.0, 20.0, 30.0, 40.0])
    advi = _summarize_samples(samples, hdi_prob=0.90, method="advi")
    assert advi["interval_available"] is True
    assert "advi" in advi["interval_method"]
    assert advi["hdi_low"] <= advi["median"] <= advi["hdi_high"]

    mcmc = _summarize_samples(samples, hdi_prob=0.90, method="mcmc")
    assert mcmc["interval_available"] is True
    assert "mcmc" in mcmc["interval_method"]


def test_summarize_samples_rejects_nonfinite():
    with pytest.raises(DomainError) as exc_info:
        _summarize_samples(np.array([1.0, float("nan")]), hdi_prob=0.90, method="mcmc")
    assert exc_info.value.code == "NON_FINITE_POSTERIOR"


def test_fit_bass_rejects_nonnumeric_adoption_with_domain_error(tmp_path: Path):
    app = _make_app(tmp_path)
    csv_path = tmp_path / "bad_bass.csv"
    pd.DataFrame({"week": [1, 2, 3], "adopters": ["10", "bad", "30"]}).to_csv(csv_path, index=False)
    ds = app.datasets.register_file(str(csv_path))

    with pytest.raises(DomainError) as exc_info:
        app.forecasting.fit_bass(
            FitBassModelInput(dataset_id=ds.dataset_id, value_col="adopters", time_col="week", method="map")
        )
    assert exc_info.value.code == "INVALID_BASS_DATA"


def test_analyze_its_rejects_nonzero_pre_intervention_treated_series(tmp_path: Path):
    app = _make_app(tmp_path)
    csv_path = tmp_path / "generic_its.csv"
    dates = pd.date_range("2025-01-01", periods=30, freq="D")
    pd.DataFrame(
        {
            "date": dates.strftime("%Y-%m-%d"),
            "control": [1000.0] * 30,
            "treated": [800.0 if i < 20 else 1000.0 for i in range(30)],
        }
    ).to_csv(csv_path, index=False)
    ds = app.datasets.register_file(str(csv_path))

    with pytest.raises(DomainError) as exc_info:
        app.forecasting.analyze_its(
            AnalyzeITSInput(
                dataset_id=ds.dataset_id,
                date_col="date",
                treated_col="treated",
                control_cols=["control"],
                intervention_date="2025-01-21",
                method="map",
            )
        )
    assert exc_info.value.code == "UNSUPPORTED_CAUSAL_ESTIMAND"


def test_analyze_its_rejects_invalid_intervention_date_with_domain_error(tmp_path: Path):
    app = _make_app(tmp_path)
    csv_path = tmp_path / "bad_its_date.csv"
    dates = pd.date_range("2025-01-01", periods=10, freq="D")
    pd.DataFrame(
        {
            "date": dates.strftime("%Y-%m-%d"),
            "control": [100.0] * 10,
            "treated": [0.0] * 5 + [20.0] * 5,
        }
    ).to_csv(csv_path, index=False)
    ds = app.datasets.register_file(str(csv_path))

    with pytest.raises(DomainError) as exc_info:
        app.forecasting.analyze_its(
            AnalyzeITSInput(
                dataset_id=ds.dataset_id,
                date_col="date",
                treated_col="treated",
                control_cols=["control"],
                intervention_date="not-a-date",
                method="map",
            )
        )
    assert exc_info.value.code == "INVALID_INTERVENTION_DATE"
