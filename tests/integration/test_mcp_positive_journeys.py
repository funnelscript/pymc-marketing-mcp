"""Positive MCP journeys, exercising real handlers and persisted domain state."""
from __future__ import annotations

import asyncio
import hashlib
import json
import math
from pathlib import Path

import pytest

from marketing_mcp.app import Application
from marketing_mcp.capabilities import get_capability_inventory
from marketing_mcp.config import Settings
from marketing_mcp.mcp.context import ExecutionContext
from marketing_mcp.mcp.server import create_server
from marketing_mcp.security.policy import all_scopes
from marketing_mcp.security.principal import Principal

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "enterprise_stress" / "csv"


@pytest.fixture
def app(tmp_path):
    instance = Application(Settings(
        data_dir=tmp_path / "data", artifact_dir=tmp_path / "artifacts",
        metadata_db=tmp_path / "db", ingest_dir=tmp_path,
        auth_enabled=False, job_execution_mode="enqueue-only",
    ))
    yield instance
    instance.persistence.close()


def server_for(app, tenant="qa", owner="analyst"):
    principal = Principal(subject=owner, tenant_id=tenant, auth_type="api_key", scopes=all_scopes())
    return create_server(app, context_provider=lambda: ExecutionContext(principal=principal))


async def call(server, name, args=None):
    response = await server.call_tool(name, args or {})
    payload = json.loads(response.content[0].text)
    assert "error" not in payload, (name, payload)
    assert "summary" in payload, (name, payload)
    return payload


@pytest.mark.anyio
async def test_positive_discovery_and_insights(app):
    server = server_for(app)
    discovery = {tool.name for tool in await server.list_tools()}
    assert discovery == {cap.name for cap in get_capability_inventory() if cap.kind == "tool"}
    assert {"create_viz_spec", "query_viz_spec", "read_viz_state"} <= discovery
    config = await call(server, "get_server_config")
    assert config["summary"]["active_tool_count"] == len(discovery)
    instructions = await call(server, "get_server_instructions")
    assert "diagnose_mmm" in instructions["evidence"]["instructions"]
    skills = await call(server, "list_agentic_skills")
    assert skills["summary"]["total_skills"] == len(skills["evidence"]["skills"]) > 0
    skill = await call(server, "get_skill_guidance", {"skill_name": skills["evidence"]["skills"][0]["name"]})
    assert skill["evidence"]["guidance"]
    workflows = await call(server, "get_skill_workflow_map")
    assert workflows["summary"]["total_workflows"] == skills["summary"]["total_skills"]
    tools = await call(server, "discover_tools", {"query": "register_dataset"})
    assert tools["summary"]["returned"] > 0
    assert "register_dataset" in json.dumps(tools["evidence"])
    insight = await call(server, "record_agent_insight", {
        "category": "general_note", "summary": "QA observation",
        "details": "Plain text business evidence", "tags": ["qa"],
    })
    read = await call(server, "get_agent_insights", {"tag": "qa"})
    assert read["summary"]["count"] == 1
    assert read["summary"]["insights"][0]["insight_id"] == insight["summary"]["insight_id"]
    foreign = await call(server_for(app, "other"), "get_agent_insights", {"tag": "qa"})
    assert foreign["summary"]["count"] == 0


@pytest.mark.anyio
async def test_positive_dataset_jobs_and_artifacts(app):
    server = server_for(app)
    raw = (FIXTURES / "mmm_base_110w.csv").read_text()
    reg = await call(server, "register_dataset", {"content": raw, "filename": "base.csv"})
    ds = reg["summary"]["dataset_id"]
    assert reg["summary"]["fingerprint"] == hashlib.sha256(raw.encode()).hexdigest()
    listing = await call(server, "list_datasets")
    assert ds in {r["dataset_id"] for r in listing["evidence"]["registered_datasets"]}
    inspect = await call(server, "inspect_dataset", {"dataset_id": ds})
    assert inspect["summary"]["rows"] == 110
    fit_args = {"dataset_id": ds, "date_column": "date", "target_column": "revenue",
                "channel_columns": ["meta", "google"]}
    validation = await call(server, "validate_dataset", fit_args)
    assert validation["summary"]["valid_for_modeling"] is True
    registered = await call(server, "register_dataset", {"content": (FIXTURES / "long_form_repro.csv").read_text(), "filename": "long.csv"})
    transform_args = {"dataset_id": registered["summary"]["dataset_id"], "date_column": "date",
                      "channel_column": "platform", "spend_column": "spend", "target_columns": ["revenue"],
                      "dimension_columns": ["country"], "frequency": "D"}
    transformed = await call(server, "transform_ad_export", transform_args)
    assert transformed["summary"]["spend_reconciled"] is True
    job = await call(server, "submit_fit_mmm_job", {"config": fit_args, "idempotency_key": "qa-fit"})
    job_id = job["summary"]["job_id"]
    assert job["summary"]["status"] == "queued"
    same = await call(server, "submit_fit_mmm_job", {"config": fit_args, "idempotency_key": "qa-fit"})
    assert same["summary"]["job_id"] == job_id
    status = await call(server, "get_job_status", {"job_id": job_id})
    assert status["summary"]["status"] == "queued"
    async_job = await call(server, "submit_transform_ad_export_job", transform_args)
    assert async_job["summary"]["status"] == "queued"
    jobs = await call(server, "list_jobs", {"status": "queued"})
    assert {job_id, async_job["summary"]["job_id"]} <= {j["job_id"] for j in jobs["summary"]["jobs"]}
    cancelled = await call(server, "cancel_job", {"job_id": job_id})
    assert cancelled["summary"]["status"] == "cancelled"
    polled = await call(server, "poll_job_progress", {"job_id": job_id, "timeout_seconds": 1})
    assert polled["summary"]["is_terminal"]
    recovered = await call(server, "recover_execution_state", {"job_id_or_key": "qa-fit"})
    assert recovered["summary"]["job_id"] == job_id
    resumed = await call(server, "resume_job", {"job_id": job_id})
    assert resumed["summary"]["status"] == "queued"
    assert resumed["summary"]["job_id"] == job_id
    ref = reg["summary"]["blob"]
    exported = await call(server, "export_artifact_to_sandbox", {"artifact_uri": ref["uri"]})
    assert exported["summary"]["sha256"] == reg["summary"]["fingerprint"]
    assert exported["summary"]["size_bytes"] == len(raw.encode())
    cleanup = await call(server, "cleanup_server_storage", {"dry_run": True, "older_than_hours": 0})
    assert cleanup["summary"]["deleted_files_count"] == 0
    assert not cleanup["summary"]["errors"]


@pytest.mark.anyio
async def test_tenant_admin_list_datasets_is_tenant_scoped(app):
    a, b = server_for(app, "a"), server_for(app, "b")
    raw = "date,sales,spend\n2025-01-01,100,20\n2025-01-02,110,30\n"
    own = await call(a, "register_dataset", {"content": raw, "filename": "own.csv"})
    foreign = await call(b, "register_dataset", {"content": raw, "filename": "foreign.csv"})
    listed = await call(a, "list_datasets")
    ids = {r["dataset_id"] for r in listed["evidence"]["registered_datasets"]}
    assert own["summary"]["dataset_id"] in ids
    assert foreign["summary"]["dataset_id"] not in ids


@pytest.mark.anyio
async def test_http_principal_without_tenant_cannot_list_other_tenants(app):
    a = server_for(app, "a")
    remote = server_for(app, None)
    raw = "date,sales,spend\n2025-01-01,100,20\n2025-01-02,110,30\n"
    foreign = await call(a, "register_dataset", {"content": raw, "filename": "foreign.csv"})
    result = await call(remote, "list_datasets")
    ids = {r["dataset_id"] for r in result["evidence"]["registered_datasets"]}
    assert foreign["summary"]["dataset_id"] not in ids


@pytest.mark.anyio
async def test_plain_text_insight_does_not_disable_gc(app):
    server = server_for(app)
    await call(server, "record_agent_insight", {
        "category": "general_note", "summary": "QA observation",
        "details": "Plain text business evidence",
    })
    orphan = app.artifacts.put_bytes(b"orphan", content_type="application/octet-stream",
                                    owner="analyst", tenant_id="qa")
    result = await call(server, "cleanup_server_storage", {"dry_run": False, "older_than_hours": 0})
    assert not result["summary"]["errors"], result
    assert not app.artifacts.object_path(orphan).exists()


@pytest.mark.statistical
def test_all_nine_clv_tools_with_real_sampling(app):
    async def run():
        server = server_for(app)
        raw = "customer_id,frequency,recency,T,monetary_value\n" + "\n".join(
            f"c{i},{f},{r},30,{v}" for i,(f,r,v) in enumerate([
                (0,0,0), (2,10,25), (1,5,15), (4,25,50), (3,15,35), (0,0,0), (1,8,20), (5,22,45)
            ])
        )
        reg = await call(server, "register_dataset", {"content": raw, "filename": "rfm.csv"})
        ds = reg["summary"]["dataset_id"]
        sampler = {"draws": 50, "tune": 50, "chains": 2, "target_accept": 0.85, "random_seed": 42}
        purchase = await call(server, "fit_purchase_model", {"config": {"dataset_id": ds, "sampler": sampler}})
        value = await call(server, "fit_value_model", {"config": {"dataset_id": ds, "sampler": sampler}})
        assert purchase["summary"]["status"] == value["summary"]["status"] == "completed"
        pid, vid = purchase["summary"]["model_id"], value["summary"]["model_id"]
        for name, model, count, field in [
            ("predict_expected_purchases", pid, 8, "expected_purchases"),
            ("predict_probability_alive", pid, 8, "p_alive"),
            ("predict_expected_spend", vid, 6, "expected_spend"),
        ]:
            result = await call(server, name, {"config": {"model_id": model, "top_n": 3}})
            assert result["summary"]["total_customers"] == count
            assert result["summary"]["returned_customers"] == 3
            assert len(result["evidence"]["customers"]) == 3
            for customer in result["evidence"]["customers"]:
                assert math.isfinite(customer[field]) and customer[field] >= 0
                if field == "p_alive":
                    assert customer[field] <= 1
        clv = await call(server, "estimate_customer_lifetime_value", {"config": {
            "purchase_model_id": pid, "value_model_id": vid, "future_t": 12,
            "discount_rate": 0.01, "top_n": 3,
        }})
        assert clv["summary"]["total_customers"] == 6
        assert clv["summary"]["summary_stats"]["total_portfolio_clv"] > 0
        legacy = await call(server, "fit_clv_model", {"config": {"dataset_id": ds, "config": {
            "customer_id_column": "customer_id", "frequency_column": "frequency",
            "recency_column": "recency", "T_column": "T", "sampler": sampler,
        }}})
        lid = legacy["summary"]["model_id"]
        assert legacy["warnings"]
        prediction = await call(server, "predict_customer_clv", {"config": {"model_id": lid, "top_n_customers": 3}})
        assert prediction["summary"]["total_customers"] == 8
        assert len(prediction["evidence"]["customers"]) == 3
        cohort = await call(server, "get_churn_risk_cohorts", {"model_id": pid, "threshold_p_alive": 0.5})
        assert 0 <= cohort["summary"]["at_risk_count"] <= 8
        assert all(c["p_alive"] < 0.5 for c in cohort["evidence"]["at_risk_customers"])
    asyncio.run(run())


@pytest.mark.statistical
def test_real_mmm_decisions_and_job_admission(app):
    import pandas as pd

    from marketing_mcp.demo_data import generate_synthetic_mmm

    async def run():
        server = server_for(app)
        df = generate_synthetic_mmm(n=104, seed=42)
        channels = ["meta", "google", "tiktok", "youtube"]
        reg = await call(server, "register_dataset", {"content": df.to_csv(index=False), "filename": "mmm.csv"})
        ds = reg["summary"]["dataset_id"]
        sampler = {"draws": 400, "tune": 400, "chains": 2, "target_accept": 0.95, "random_seed": 42}
        fit_args = {
            "dataset_id": ds, "date_column": "date", "target_column": "revenue",
            "channel_columns": channels, "control_columns": ["discount"],
            "yearly_seasonality": 2, "sampler": sampler,
        }
        fitted = await call(server, "fit_mmm", {"config": fit_args})
        mid = fitted["summary"]["model_id"]
        assert fitted["summary"]["status"] == "completed"
        assert fitted["summary"]["artifact_ref"]["sha256"]
        status = await call(server, "get_model_status", {"model_id": mid})
        assert status["summary"]["dataset_fingerprint"] == reg["summary"]["fingerprint"]
        gate = await call(server, "diagnose_mmm", {"model_id": mid})
        assert gate["summary"]["decision_tools_enabled"], gate
        assert gate["summary"]["decision_status"] in {"approved", "approved_with_caution"}

        contrib = await call(server, "get_channel_contributions", {"model_id": mid})
        assert {c["channel"] for c in contrib["summary"]["channels"]} == set(channels)
        for c in contrib["summary"]["channels"]:
            assert c["credible_interval"]["lower"] <= c["contribution_median"] <= c["credible_interval"]["upper"]
        roas = await call(server, "get_incremental_roas", {"model_id": mid})
        assert {c["channel"] for c in roas["summary"]["channels"]} == set(channels)
        for c in roas["summary"]["channels"]:
            for key in ("total_iroas", "marginal_iroas"):
                estimate = c[key]
                assert estimate["lower"] <= estimate["median"] <= estimate["upper"]
        curves = await call(server, "get_response_curves", {"model_id": mid})
        assert curves["summary"]["model_id"] == mid
        assert set(curves["summary"]["channels"]) == set(channels)
        for curve in curves["summary"]["channels"].values():
            assert len(curve["spend_grid"]) == len(curve["median_response"]) > 0
            assert all(lo <= med <= hi for lo, med, hi in zip(
                curve["lower_94"], curve["median_response"], curve["upper_94"], strict=True
            ))
        measurement = await call(server, "recommend_next_measurement", {"model_id": mid})
        assert measurement["summary"]["recommendations"]

        sim = await call(server, "simulate_budget", {"config": {
            "model_id": mid, "planning_periods": 4, "changes": {"meta": {"type": "relative", "value": 0.0}},
        }})
        assert sim["summary"]["baseline_response"]["median"] == pytest.approx(
            sim["summary"]["scenario_response"]["median"], rel=1e-6
        )
        budget = {"model_id": mid, "budget": 200_000.0, "planning_periods": 4,
                  "constraints": {"meta": {"min": 30_000, "max": 70_000}, "google": {"min": 40_000, "max": 90_000}}}
        allocation = await call(server, "optimize_budget", {"config": budget})
        assert allocation["summary"]["optimizer_success"]
        allocated = allocation["summary"]["recommended_allocation"]
        assert sum(allocated.values()) == pytest.approx(200_000, rel=1e-3)
        assert 30_000 - 1e-3 <= allocated["meta"] <= 70_000 + 1e-3

        flight = {"model_id": mid, "total_budget": 1_200_000.0, "planning_weeks": 4,
                  "channel_constraints": [{"channel": ch, "min_weekly": 10_000, "max_weekly": 150_000}
                                          for ch in channels]}
        flighting = await call(server, "optimize_flighting", {"config": flight})
        schedule = flighting["evidence"]["weekly_schedule"]
        assert set(schedule) == set(channels)
        assert all(len(weeks) == 4 for weeks in schedule.values())
        assert sum(sum(weeks) for weeks in schedule.values()) == pytest.approx(1_200_000, abs=5)
        assert all(9999.99 <= x <= 150000.01 for weeks in schedule.values() for x in weeks)

        future = [{"date": (df["date"].iloc[-1] + pd.Timedelta(weeks=i)).strftime("%Y-%m-%d"),
                   **{ch: float(df[ch].median()) for ch in channels}, "discount": 0.0} for i in (1,2)]
        forecast = await call(server, "predict_mmm", {"config": {"model_id": mid, "future_periods": future}})
        assert forecast["summary"]["scale"] == "original"
        assert forecast["summary"]["horizon_periods"] == 2
        for row, expected in zip(forecast["evidence"]["periods"], future, strict=True):
            assert row["date"] == expected["date"]
            assert math.isfinite(row["mean"])
            assert row["hdi_low"] <= row["median"] <= row["hdi_high"]

        plots = await call(server, "get_posterior_plots", {"config": {
            "model_id": mid, "plot_types": ["channel_contribution_share"],
        }})
        assert plots["summary"]["generated"] == ["channel_contribution_share"]
        info = plots["evidence"]["plots"]["channel_contribution_share"]
        raw = app.plots.get_cached_plot(mid, "channel_contribution_share", fmt="png")
        assert raw.startswith(b"\x89PNG")
        assert hashlib.sha256(raw).hexdigest() == info["sha256"]

        short = {"draws": 50, "tune": 50, "chains": 2, "random_seed": 42}
        cv = {"model_id": mid, "n_init": 94, "forecast_horizon": 10, "step_size": 10, "sampler": short}
        for name, args, kind in [
            ("submit_budget_optimization_job", {"config": budget}, "budget_optimize"),
            ("submit_flighting_optimization_job", {"config": flight}, "flighting_optimize"),
            ("submit_cross_validate_mmm_job", {"input": cv}, "cross_validate_mmm"),
            ("submit_prior_sensitivity_job", {"input": {"model_id": mid}}, "prior_sensitivity"),
        ]:
            result = await call(server, name, {**args, "idempotency_key": name})
            assert result["summary"]["status"] == "queued"
            assert result["summary"]["job_type"] == kind
            persisted = app.job_repo.get_job(result["summary"]["job_id"])
            assert persisted.payload["model_id"] == mid
        cross_val = await call(server, "cross_validate_mmm", {"input": cv})
        assert cross_val["summary"]["folds"] >= 1
        assert cross_val["summary"]["mean_out_of_sample_rmse"] > 0
        sensitivity = await call(server, "evaluate_prior_sensitivity", {"input": {"model_id": mid}})
        assert sensitivity["summary"]["prior_stability"] in {"robust", "sensitive"}

        second = await call(server, "fit_mmm", {"config": {**fit_args, "sampler": short, "yearly_seasonality": 1}})
        sid = second["summary"]["model_id"]
        comparison = await call(server, "compare_models", {"input": {"model_ids": [mid, sid]}})
        assert comparison["summary"]["model_count"] == 2
        selected = await call(server, "select_best_model", {"config": {"model_ids": [mid, sid]}})
        assert selected["summary"]["best_model_id"] in {mid, sid}
        calibrated = await call(server, "calibrate_mmm", {"input": {
            "model_id": mid, "sampler": short, "lift_tests": [
                {"channel": "meta", "x": 50_000, "delta_x": 15_000, "delta_y": 35_000, "sigma": 4_000},
                {"channel": "google", "x": 60_000, "delta_x": 20_000, "delta_y": 45_000, "sigma": 5_000},
            ],
        }})
        assert calibrated["summary"]["parent_model_id"] == mid
        assert calibrated["summary"]["lineage_stage"] == "calibrated"
        assert app.models.status(mid).status == "completed"
        archived = await call(server, "archive_model", {"input": {"model_id": sid}})
        assert archived["summary"]["status"] == "archived"
        assert app.models.status(sid).status == "cancelled"

    asyncio.run(run())


@pytest.mark.statistical
def test_real_forecasting_tools(app):
    import numpy as np
    import pandas as pd

    async def run():
        server = server_for(app)
        sales = [10,18,30,48,70,95,115,125,120,105,85,65,48,35,25]
        frame = pd.DataFrame({"week": list(range(1, len(sales)+1)), "adopters": sales})
        reg = await call(server, "register_dataset", {"content": frame.to_csv(index=False), "filename": "bass.csv"})
        fitted = await call(server, "fit_bass_model", {"config": {
            "dataset_id": reg["summary"]["dataset_id"], "value_col": "adopters",
            "time_col": "week", "method": "advi", "random_seed": 42,
        }})
        assert fitted["summary"]["model_type"] == "bass"
        assert {"p", "q", "m"} <= set(fitted["summary"]["parameters"])
        pred = await call(server, "predict_bass_adoption", {"config": {
            "model_id": fitted["summary"]["model_id"], "horizon_periods": 5,
        }})
        assert pred["summary"]["horizon_periods"] == 5
        means = [p["cumulative"]["mean"] for p in pred["evidence"]["periods"]]
        assert len(means) == 5
        assert all(a <= b + 1e-6 for a, b in zip(means[:-1], means[1:], strict=True))

        rng = np.random.default_rng(42)
        dates = pd.date_range("2024-01-01", periods=30, freq="W-MON")
        ctrl = 100.0 + rng.normal(0.0, 4.0, 30)
        existing = np.concatenate([ctrl[:20], ctrl[20:] - 12.0])
        treated = np.concatenate([np.zeros(20), 25.0 + rng.normal(0.0, 2.0, 10)])
        frame = pd.DataFrame({"date": dates.strftime("%Y-%m-%d"), "ctrl_sales": existing, "new_product_sales": treated})
        reg = await call(server, "register_dataset", {"content": frame.to_csv(index=False), "filename": "its.csv"})
        its = await call(server, "analyze_interrupted_time_series", {"config": {
            "dataset_id": reg["summary"]["dataset_id"], "date_col": "date",
            "treated_col": "new_product_sales", "control_cols": ["ctrl_sales"],
            "intervention_date": dates[20].strftime("%Y-%m-%d"), "method": "advi",
            "saturated_market": True, "random_seed": 42,
        }})
        assert its["summary"]["pre_periods"] == 20
        assert its["summary"]["post_periods"] == 10
        estimate = its["summary"]["cumulative_causal_impact"]
        assert estimate["hdi_low"] <= estimate["median"] <= estimate["hdi_high"]
        assert math.isfinite(estimate["mean"])
    asyncio.run(run())
