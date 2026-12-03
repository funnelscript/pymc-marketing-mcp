"""Regression tests for LIVE-QA-01 through LIVE-QA-08 from 2026-12-03 live MCP audit."""

from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from marketing_mcp.app import Application
from marketing_mcp.config import Settings
from marketing_mcp.errors import DomainError
from marketing_mcp.jobs.executor import AsyncioJobExecutor
from marketing_mcp.jobs.models import JobRecord, JobStatus
from marketing_mcp.mcp.discovery import search_tools
from marketing_mcp.mcp.inventory import ToolFilterConfig, ToolInventory
from marketing_mcp.mcp.serialization import DEFAULT_MAX_ANSWER_CHARS, compact_tool_result
from marketing_mcp.mcp.server import create_server
from marketing_mcp.schemas.models import (
    FitBassModelInput,
    MMMPredictionInput,
    ModelRecord,
    PredictBassAdoptionInput,
)
from marketing_mcp.scientific.transformations import (
    generate_transformation_plan,
    transform_long_form_export,
)
from marketing_mcp.services.forecasting_service import _fit_kwargs


def _make_app(tmp_path) -> Application:
    settings = Settings(
        data_dir=tmp_path / "data",
        artifact_dir=tmp_path / "artifacts",
        metadata_db=tmp_path / "metadata.db",
    )
    return Application(settings)


def test_live_qa_01_wide_dataset_inspection_stays_under_budget(tmp_path) -> None:
    app = _make_app(tmp_path)
    rng = np.random.default_rng(42)
    dates = pd.date_range("2023-01-02", periods=120, freq="W-MON")
    data: dict[str, object] = {
        "date": dates.strftime("%Y-%m-%d"),
        "revenue": rng.uniform(1000.0, 2500.0, 120),
    }
    for i in range(40):
        data[f"channel_{i:02d}_spend"] = rng.uniform(50.0 + i, 150.0 + i, 120)
    for j in range(12):
        data[f"control_{j:02d}"] = rng.uniform(1.0, 2.0, 120)
    df = pd.DataFrame(data)
    csv_path = tmp_path / "wide_54.csv"
    df.to_csv(csv_path, index=False)
    reg = app.datasets.register_file(csv_path)

    server = create_server(app)
    res = asyncio.run(server.call_tool("inspect_dataset", {"dataset_id": reg.dataset_id}))
    compacted = compact_tool_result(res, max_answer_chars=DEFAULT_MAX_ANSWER_CHARS, tool_name="inspect_dataset")
    text = compacted[0][0].text if isinstance(compacted, tuple) else compacted.content[0].text
    assert len(text) <= DEFAULT_MAX_ANSWER_CHARS
    payload = json.loads(text)
    assert payload.get("status") != "truncated"
    assert payload["summary"]["mmm_candidate"] is True
    assert "revenue" in payload["summary"]["possible_targets"]
    assert len(payload["summary"]["possible_channels"]) == 40

    # Also verify small cap keeps summary and omission_metadata intact
    server.tool_inventory = ToolInventory(ToolFilterConfig(max_answer_chars=8_000))
    res_small = asyncio.run(server.call_tool("inspect_dataset", {"dataset_id": reg.dataset_id}))
    compacted_small = compact_tool_result(res_small, max_answer_chars=8_000, tool_name="inspect_dataset")
    small_text = (
        compacted_small[0][0].text if isinstance(compacted_small, tuple) else compacted_small.content[0].text
    )
    assert len(small_text) <= 8_000
    small_payload = json.loads(small_text)
    assert small_payload.get("status") != "truncated"
    assert small_payload["evidence"]["omission_metadata"]["reason"] == "max_answer_chars_budget"


def test_live_qa_02_sampling_uses_spawn_mp_ctx() -> None:
    kwargs = _fit_kwargs("mcmc", draws=50, tune=50, chains=2, random_seed=42)
    assert kwargs["mp_ctx"] == "spawn"


def test_live_qa_03_bass_cumulative_anchored_to_observed_total(tmp_path) -> None:
    app = _make_app(tmp_path)
    t = np.arange(1, 61)
    p, q, m = 0.025, 0.19, 10000.0
    cdf = (1.0 - np.exp(-(p + q) * t)) / (1.0 + (q / p) * np.exp(-(p + q) * t))
    cdf_prev = np.concatenate([[0.0], cdf[:-1]])
    y = np.round(m * (cdf - cdf_prev))
    df = pd.DataFrame({"period": t, "adoptions": y})
    csv_path = tmp_path / "bass_60.csv"
    df.to_csv(csv_path, index=False)
    reg = app.datasets.register_file(csv_path)

    fit_res = app.forecasting.fit_bass(
        FitBassModelInput(dataset_id=reg.dataset_id, value_col="adoptions", time_col="period", method="map")
    )
    assert fit_res["observed_total"] == pytest.approx(10000.0)

    pred_res = app.forecasting.predict_bass(
        PredictBassAdoptionInput(model_id=fit_res["model_id"], horizon_periods=5)
    )
    assert pred_res["cumulative_baseline"] == "observed_total"
    assert pred_res["observed_total"] == pytest.approx(10000.0)
    first_cum = pred_res["periods"][0]["cumulative"]["mean"]
    first_inc = pred_res["periods"][0]["incremental"]["mean"]
    assert first_cum == pytest.approx(10000.0 + first_inc)
    warning_codes = {w["code"] for w in pred_res["warnings"]}
    assert "MARKET_POTENTIAL_BELOW_OBSERVED" in warning_codes


def test_live_qa_04_channel_normalization_collision_detection_and_explicit_alias() -> None:
    df = pd.DataFrame(
        {
            "date": ["2025-01-06", "2025-01-06", "2025-01-13", "2025-01-13"],
            "channel": ["Meta Ads", "meta-ads", "Meta Ads", "meta-ads"],
            "spend": [250.0, 250.0, 250.0, 250.0],
            "revenue": [500.0, 500.0, 500.0, 500.0],
        }
    )
    with pytest.raises(DomainError) as exc_info:
        generate_transformation_plan(
            df,
            date_column="date",
            channel_column="channel",
            spend_column="spend",
            target_columns=["revenue"],
            frequency="W-MON",
        )
    assert exc_info.value.code == "CHANNEL_NORMALIZATION_COLLISION"

    plan = generate_transformation_plan(
        df,
        date_column="date",
        channel_column="channel",
        spend_column="spend",
        target_columns=["revenue"],
        frequency="W-MON",
        channel_aliases={"Meta Ads": "meta_ads", "meta-ads": "meta_ads"},
    )
    out_df, prov = transform_long_form_export(df, plan)
    assert prov.spend_reconciled is True
    assert float(out_df["meta_ads_spend"].sum()) == pytest.approx(1000.0)
    assert prov.source_to_output_mapping == {"Meta Ads": "meta_ads_spend", "meta-ads": "meta_ads_spend"}


def test_live_qa_05_skill_guidance_reflects_w_mon_aggregation(tmp_path) -> None:
    app = _make_app(tmp_path)
    skill = app.skillpack.get("pymc-dataset-readiness")
    assert skill is not None
    assert "does **not** aggregate daily rows into weeks" not in skill.markdown
    assert "drops rows" not in skill.markdown
    assert "conserving 100% of input spend" in skill.markdown


def test_live_qa_06_discover_tools_empty_query_returns_inventory(tmp_path) -> None:
    app = _make_app(tmp_path)
    server = create_server(app)
    tools = asyncio.run(server.list_tools())
    matches = search_tools(tools, "", max_results=100)
    assert len(matches) == len(tools)
    res = asyncio.run(server.call_tool("discover_tools", {"query": "", "max_results": 100}))
    payload = json.loads(res.content[0].text)
    assert payload["summary"]["returned"] == 20
    assert len(payload["evidence"]["matches"]) == 20


def test_live_qa_07_predict_mmm_rejects_cadence_gap(tmp_path) -> None:
    app = _make_app(tmp_path)
    import xarray as xr

    fit_dates = pd.date_range("2025-10-06", periods=12, freq="W-MON")
    fake_model = SimpleNamespace(
        date_column="date",
        channel_columns=["meta_spend"],
        control_columns=[],
        dims=(),
        idata=SimpleNamespace(fit_data=xr.Dataset(coords={"date": fit_dates})),
    )
    rec = ModelRecord(
        model_id="mmm_cadence",
        dataset_id="ds_1",
        dataset_fingerprint="fp_1",
        status="completed",
        config={"date_column": "date", "channel_columns": ["meta_spend"]},
        diagnostics={
            "decision_status": "approved",
            "decision_tools_enabled": True,
            "warnings": [],
            "failures": [],
        },
        created_at="2025-12-01T00:00:00Z",
        updated_at="2025-12-01T00:00:00Z",
    )
    app.metadata.put_model(rec.model_dump())
    app.models.load_model = lambda model_id: (fake_model, rec)

    with pytest.raises(DomainError) as exc_info:
        app.decisions.predict(
            MMMPredictionInput(
                model_id="mmm_cadence",
                future_periods=[
                    {"date": "2025-12-29", "meta_spend": 100.0},
                    {"date": "2026-01-12", "meta_spend": 100.0},
                ],
            )
        )
    assert exc_info.value.code == "INVALID_PREDICTION_INPUT"
    assert "cadence gap" in exc_info.value.message.lower()


def test_live_qa_08_job_error_redacts_stack_trace_and_classifies_infra(tmp_path) -> None:
    app = _make_app(tmp_path)
    executor = AsyncioJobExecutor(app.jobs.repo)
    job = app.jobs.repo.create_job(
        JobRecord(
            job_id="job-qa-08",
            job_type="fit_mmm",
            payload={},
            idempotency_key="qa-08-infra-error",
            owner="tester",
            tenant_id=None,
        )
    )

    async def failing_coro(_job, _cancel):
        raise DomainError(
            "INFRASTRUCTURE_ERROR",
            "PyMC-Marketing model fitting failed (RuntimeError)",
            evidence={"code": "INFRASTRUCTURE_ERROR", "error_type": "RuntimeError"},
            next_action="Retry the job or check worker/container runtime health (multiprocessing, filelock, memory).",
        )

    async def run_it():
        executor.submit(job, failing_coro)
        await asyncio.sleep(0.05)

    asyncio.run(run_it())
    stored = app.jobs.repo.get_job(job.job_id)
    assert stored.status == JobStatus.FAILED
    assert stored.error is not None
    assert "stack_trace" not in stored.error
    assert "cause_chain" not in stored.error
    assert stored.error["code"] == "INFRASTRUCTURE_ERROR"
    assert "filelock" in stored.error["suggested_action"].lower()
