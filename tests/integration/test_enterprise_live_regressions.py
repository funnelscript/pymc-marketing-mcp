"""T1: Enterprise Live Audit Reproduction & Regression Suite.

Reproduces the 2026-12-02 live MCP audit findings against the deterministic
corpus in tests/fixtures/enterprise_stress/.
"""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from marketing_mcp.app import Application
from marketing_mcp.config import Settings
from marketing_mcp.mcp.server import create_server
from marketing_mcp.schemas.models import ModelRecord

FIXTURE_CSV_DIR = Path(__file__).resolve().parents[1] / "fixtures" / "enterprise_stress" / "csv"


@pytest.fixture
def app_instance(tmp_path: Path) -> Application:
    settings = Settings(
        data_dir=tmp_path / "data",
        artifact_dir=tmp_path / "artifacts",
        metadata_db=tmp_path / "metadata.db",
        ingest_dir=FIXTURE_CSV_DIR,
        max_dataset_mb=10,
        auth_enabled=False,
    )
    return Application(settings)


def _call_mcp_tool(app: Application, tool_name: str, arguments: dict) -> dict:
    """Invoke a tool through the real FastMCP server tool registry."""
    server = create_server(app)

    async def _invoke():
        result = await server.call_tool(tool_name, arguments)
        content = getattr(result, "content", result)
        if isinstance(content, (list, tuple)) and content:
            text = getattr(content[0], "text", str(content[0]))
            return json.loads(text)
        return json.loads(str(content))

    return asyncio.run(_invoke())


def test_qa001_014_nonnumeric_control_rejected_via_mcp(app_instance: Application):
    reg = _call_mcp_tool(
        app_instance,
        "register_dataset",
        {"path": str(FIXTURE_CSV_DIR / "mut_unknown_control_text.csv")},
    )
    dataset_id = reg["summary"]["dataset_id"]

    val = _call_mcp_tool(
        app_instance,
        "validate_dataset",
        {
            "dataset_id": dataset_id,
            "date_column": "date",
            "target_column": "revenue",
            "channel_columns": ["meta", "google"],
            "control_columns": ["promo_flag"],
        },
    )
    assert val["summary"]["valid_for_modeling"] is False, (
        f"QA-001/014: non-numeric control 'bad' must block modeling, got: {val}"
    )


def test_qa002_015_long_form_roas_ctr_and_provenance_via_mcp(app_instance: Application):
    reg = _call_mcp_tool(
        app_instance,
        "register_dataset",
        {"path": str(FIXTURE_CSV_DIR / "long_form_repro.csv")},
    )
    dataset_id = reg["summary"]["dataset_id"]

    res = _call_mcp_tool(
        app_instance,
        "transform_ad_export",
        {
            "dataset_id": dataset_id,
            "date_column": "date",
            "channel_column": "platform",
            "spend_column": "spend",
            "target_columns": ["revenue", "clicks", "impressions", "ctr", "roas"],
            "dimension_columns": ["country"],
            "frequency": "D",
        },
    )
    assert "error" not in res, f"Unexpected error: {res}"
    out_id = res["summary"].get("transformed_dataset_id") or res["summary"].get("dataset_id")
    assert out_id, f"Missing output dataset_id in {res}"
    df = app_instance.datasets.load(out_id)
    day1 = df[df["date"] == "2025-01-01"].iloc[0]

    assert float(day1["roas"]) == pytest.approx(750.0 / 350.0, rel=1e-6), (
        f"QA-002: expected ROAS=750/350=2.142857, got {day1['roas']}"
    )
    assert float(day1["ctr"]) == pytest.approx(75.0 / 4500.0, rel=1e-6), (
        f"QA-002: expected CTR=75/4500=0.016667, got {day1['ctr']}"
    )

    plan = res.get("summary", {}).get("plan", {})
    agg_rules = plan.get("aggregation_rules", {})
    for ratio_col in ("ctr", "roas"):
        if ratio_col in agg_rules:
            assert str(agg_rules[ratio_col]).upper() != "SUM", (
                f"QA-015: {ratio_col} aggregation rule must not be SUM"
            )


def test_qa003_long_form_wmon_temporal_conservation_via_mcp(app_instance: Application):
    reg = _call_mcp_tool(
        app_instance,
        "register_dataset",
        {"path": str(FIXTURE_CSV_DIR / "long_form_repro.csv")},
    )
    dataset_id = reg["summary"]["dataset_id"]

    before_count = len(app_instance.metadata.list_datasets())
    res = _call_mcp_tool(
        app_instance,
        "transform_ad_export",
        {
            "dataset_id": dataset_id,
            "date_column": "date",
            "channel_column": "platform",
            "spend_column": "spend",
            "target_columns": ["revenue"],
            "dimension_columns": ["country"],
            "frequency": "W-MON",
        },
    )
    if "error" in res:
        after_count = len(app_instance.metadata.list_datasets())
        assert after_count == before_count, "QA-003: failed transform must not register child dataset"
    else:
        out_id = res["summary"].get("transformed_dataset_id") or res["summary"].get("dataset_id")
        assert out_id, f"Missing output dataset_id in {res}"
        df = app_instance.datasets.load(out_id)
        assert len(df) > 0, "QA-003: successful transform must not be empty"
        spend_cols = [c for c in df.columns if c.endswith("_spend") or c in ("Meta", "Google")]
        total_spend = float(df[spend_cols].sum().sum())
        assert total_spend == pytest.approx(450.0, rel=1e-6), (
            f"QA-003: expected conserved total spend 450, got {total_spend}"
        )


def test_qa010_compare_models_rejects_duplicate_ids_via_mcp(app_instance: Application):
    res = _call_mcp_tool(
        app_instance,
        "compare_models",
        {"input": {"model_ids": ["mmm_fake_1", "mmm_fake_1"]}},
    )
    assert "error" in res
    assert res["error"]["code"] != "INTERNAL", f"QA-010: duplicate model_ids should return validation error, got {res}"
    assert "duplicate" in res["error"]["message"].lower() or res["error"]["code"] in (
        "VALIDATION_ERROR",
        "INVALID_COMPARISON_INPUT",
        "MODEL_NOT_FOUND",
    )


def test_qa011_bad_bass_and_its_inputs_return_typed_error_not_internal(app_instance: Application):
    reg = _call_mcp_tool(
        app_instance,
        "register_dataset",
        {"path": str(FIXTURE_CSV_DIR / "mut_unknown_control_text.csv")},
    )
    dataset_id = reg["summary"]["dataset_id"]

    res_bass = _call_mcp_tool(
        app_instance,
        "fit_bass_model",
        {
            "config": {
                "dataset_id": dataset_id,
                "value_col": "promo_flag",
                "time_col": "date",
                "method": "map",
            }
        },
    )
    assert "error" in res_bass
    assert res_bass["error"]["code"] != "INTERNAL", f"QA-011 Bass: got INTERNAL: {res_bass}"

    res_its = _call_mcp_tool(
        app_instance,
        "analyze_interrupted_time_series",
        {
            "config": {
                "dataset_id": dataset_id,
                "date_col": "date",
                "treated_col": "promo_flag",
                "control_cols": ["meta"],
                "intervention_date": "not-a-date",
                "method": "map",
            }
        },
    )
    assert "error" in res_its
    assert res_its["error"]["code"] != "INTERNAL", f"QA-011 ITS: got INTERNAL: {res_its}"


def test_qa012_resume_completed_job_returns_invalid_state_not_internal(app_instance: Application):
    from marketing_mcp.jobs.models import JobStatus

    job = app_instance.jobs.submit_job(
        job_type="fit_mmm",
        payload={"dataset_id": "ds_test"},
    )
    app_instance.job_repo.update_job(job.job_id, status=JobStatus.RUNNING)
    app_instance.job_repo.update_job(job.job_id, status=JobStatus.SUCCEEDED, result={"model_id": "m_test"})

    res = _call_mcp_tool(
        app_instance,
        "resume_job",
        {"job_id": job.job_id},
    )
    assert "error" in res
    assert res["error"]["code"] == "INVALID_STATE", (
        f"QA-012: expected INVALID_STATE for completed job resume, got {res['error']['code']}: {res}"
    )


def test_qa013_unknown_lift_channel_rejected_before_backend(app_instance: Application):
    now = datetime.now(UTC).isoformat()
    model = ModelRecord(
        model_id="mmm_qa013_test",
        dataset_id="ds_dummy",
        status="completed",
        validation_state="approved",
        config={
            "date_column": "date",
            "target_column": "revenue",
            "channel_columns": ["meta", "google"],
            "control_columns": [],
        },
        created_at=now,
        updated_at=now,
    )
    app_instance.metadata.put_model(model.model_dump())

    res = _call_mcp_tool(
        app_instance,
        "calibrate_mmm",
        {
            "input": {
                "model_id": "mmm_qa013_test",
                "lift_tests": [
                    {
                        "channel": "nonexistent_channel",
                        "x": 100.0,
                        "delta_x": 50.0,
                        "delta_y": 75.0,
                        "sigma": 10.0,
                    }
                ],
            }
        },
    )
    assert "error" in res
    assert res["error"]["code"] not in ("INTERNAL", "CALIBRATION_FAILED"), (
        f"QA-013: expected explicit channel validation error before backend call, got {res}"
    )
