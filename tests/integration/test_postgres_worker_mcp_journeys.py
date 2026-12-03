"""Real MCP submission and durable results across standalone PostgreSQL workers."""

from __future__ import annotations

import asyncio
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest
from psycopg.conninfo import make_conninfo

from marketing_mcp.app import Application
from marketing_mcp.config import Settings
from marketing_mcp.demo_data import generate_synthetic_mmm
from marketing_mcp.mcp.context import ExecutionContext
from marketing_mcp.mcp.server import create_server
from marketing_mcp.security.policy import all_scopes
from marketing_mcp.security.principal import Principal

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        os.getenv("MARKETING_MCP_TEST_LOCAL_POSTGRES") != "1",
        reason="opt-in disposable local PostgreSQL cluster",
    ),
]


def _run(command, *, env, timeout=30):
    done = subprocess.run(command, env=env, timeout=timeout, capture_output=True, text=True, check=False)
    assert done.returncode == 0, done.stdout + done.stderr
    return done


@pytest.fixture
def postgres_worker(tmp_path):
    initdb, pg_ctl = shutil.which("initdb"), shutil.which("pg_ctl")
    assert initdb and pg_ctl, "Set PATH to local PostgreSQL binaries"
    env = {
        key: os.environ[key]
        for key in ("HOME", "PATH", "PYTHONPATH", "PYTHONPYCACHEPREFIX", "TMPDIR")
        if key in os.environ
    }
    env.update(LC_ALL="C", LANG="C", OPENBLAS_NUM_THREADS="1", OMP_NUM_THREADS="1")
    data = tmp_path / "pg"
    with tempfile.TemporaryDirectory(prefix="mcp-worker-", dir="/tmp") as socket:
        _run([initdb, "-D", str(data), "-A", "trust", "-U", "mcp_test", "--no-locale", "-E", "UTF8"], env=env)
        try:
            _run([pg_ctl, "-D", str(data), "-l", str(tmp_path / "pg.log"),
                  "-o", f"-c listen_addresses= -k {socket} -p 55439 -c shared_buffers=16MB",
                  "-w", "start"], env=env)
            dsn = make_conninfo(dbname="postgres", user="mcp_test", host=socket, port=55439)
            settings = Settings(
                metadata_db=tmp_path / "must-not-open-sqlite.db",
                data_dir=tmp_path / "data",
                artifact_dir=tmp_path / "artifacts",
                ingest_dir=tmp_path,
                persistence_backend="shared-sql",
                shared_sql_url=dsn,
                job_execution_mode="enqueue-only",
                auth_enabled=False,
            )

            def run_once():
                _run(
                    [sys.executable, "-m", "marketing_mcp.jobs.worker_cli", "--once",
                     "--db", str(settings.metadata_db), "--data-dir", str(settings.data_dir),
                     "--artifact-dir", str(settings.artifact_dir)],
                    env={
                        **env,
                        "MARKETING_MCP_PERSISTENCE_BACKEND": "shared-sql",
                        "MARKETING_MCP_SHARED_SQL_URL": dsn,
                        "MARKETING_MCP_JOB_EXECUTION_MODE": "enqueue-only",
                        "MARKETING_MCP_INGEST_DIR": str(tmp_path),
                    },
                    timeout=150,
                )
                assert not settings.metadata_db.exists()

            yield settings, run_once
        finally:
            if (data / "postmaster.pid").exists():
                _run([pg_ctl, "-D", str(data), "-m", "fast", "-w", "stop"], env=env)


def test_all_mcp_submit_tools_reach_durable_results_in_postgres(postgres_worker):
    settings, run_worker = postgres_worker
    principal = Principal(subject="async-analyst", tenant_id="async-test", auth_type="api_key", scopes=all_scopes())
    terminal = {}

    async def call(app, tool, args):
        server = create_server(app, context_provider=lambda: ExecutionContext(principal=principal))
        response = await server.call_tool(tool, args)
        content = json.loads(response.content[0].text)
        assert "error" not in content, (tool, content)
        return content

    async def execute(app, tool, args, kind):
        args = {**args, "idempotency_key": tool}
        queued = (await call(app, tool, args))["summary"]
        assert queued["status"] == "queued"
        assert queued["job_type"] == kind
        job_id = queued["job_id"]
        replay = (await call(app, tool, args))["summary"]
        assert replay["job_id"] == job_id
        await asyncio.to_thread(run_worker)
        polled = (await call(app, "poll_job_progress", {"job_id": job_id, "timeout_seconds": 1}))["summary"]
        assert polled["is_terminal"], (tool, polled)
        final = (await call(app, "get_job_status", {"job_id": job_id}))["summary"]
        assert final["status"] == "succeeded", (tool, final.get("error"))
        assert final["attempts"] == 1
        assert final["owner"] == principal.subject
        assert final["tenant_id"] == principal.tenant_id
        assert final["result"]
        terminal[job_id] = final["result"]
        return final["result"]

    async def run():
        app = Application(settings)
        try:
            fixture = Path(__file__).resolve().parents[1] / "fixtures/enterprise_stress/csv/long_form_repro.csv"
            uploaded = (await call(app, "register_dataset", {
                "content": fixture.read_text(), "filename": "long.csv",
            }))["summary"]
            transform = {
                "dataset_id": uploaded["dataset_id"], "date_column": "date",
                "channel_column": "platform", "spend_column": "spend",
                "target_columns": ["revenue"], "dimension_columns": ["country"], "frequency": "D",
            }
            sync_transform = (await call(app, "transform_ad_export", transform))["summary"]
            result = await execute(app, "submit_transform_ad_export_job", transform, "transform_ad_export")
            assert result["transformed_dataset_id"]
            assert result["input_dataset_id"] == uploaded["dataset_id"]
            assert result["spend_reconciled"] is sync_transform["spend_reconciled"] is True
            assert result["spend_delta"] == pytest.approx(0)

            observations = generate_synthetic_mmm(n=104, seed=42)
            channels = ["meta", "google", "tiktok", "youtube"]
            uploaded = (await call(app, "register_dataset", {
                "content": observations.to_csv(index=False), "filename": "mmm.csv",
            }))["summary"]
            config = {
                "dataset_id": uploaded["dataset_id"], "date_column": "date", "target_column": "revenue",
                "channel_columns": channels, "control_columns": ["discount"], "yearly_seasonality": 2,
                "sampler": {"draws": 400, "tune": 400, "chains": 2, "target_accept": 0.95, "random_seed": 42},
            }
            fitted = await execute(app, "submit_fit_mmm_job", {"config": config}, "fit_mmm")
            model_id = fitted["model_id"]
            assert fitted["artifact_ref"]["sha256"]
            model = (await call(app, "get_model_status", {"model_id": model_id}))["summary"]
            assert model["dataset_fingerprint"] == uploaded["fingerprint"]
            gate = (await call(app, "diagnose_mmm", {"model_id": model_id}))["summary"]
            assert gate["decision_tools_enabled"], gate

            budget = {"model_id": model_id, "budget": 200_000.0, "planning_periods": 4,
                      "constraints": {"meta": {"min": 30_000, "max": 70_000}}}
            allocation = await execute(app, "submit_budget_optimization_job", {"config": budget}, "budget_optimize")
            spend = allocation["recommended_allocation"]
            assert set(spend) == set(channels)
            assert sum(spend.values()) == pytest.approx(budget["budget"], rel=1e-3)
            assert 30_000 - 1e-3 <= spend["meta"] <= 70_000 + 1e-3
            synchronous = (await call(app, "optimize_budget", {"config": budget}))["summary"]
            assert spend == pytest.approx(synchronous["recommended_allocation"], rel=1e-3)

            flight = {"model_id": model_id, "total_budget": 1_200_000.0, "planning_weeks": 4,
                      "channel_constraints": [{"channel": ch, "min_weekly": 10_000, "max_weekly": 150_000}
                                              for ch in channels]}
            planned = await execute(app, "submit_flighting_optimization_job", {"config": flight}, "flighting_optimize")
            schedule = planned["weekly_schedule"]
            assert set(schedule) == set(channels)
            assert all(len(weeks) == flight["planning_weeks"] for weeks in schedule.values())
            assert sum(sum(weeks) for weeks in schedule.values()) == pytest.approx(flight["total_budget"], abs=5)
            assert all(9999.99 <= value <= 150000.01 for weeks in schedule.values() for value in weeks)

            cv = {"model_id": model_id, "n_init": 94, "forecast_horizon": 10, "step_size": 10,
                  "sampler": {"draws": 50, "tune": 50, "chains": 2, "random_seed": 42}}
            cross = await execute(app, "submit_cross_validate_mmm_job", {"input": cv}, "cross_validate_mmm")
            assert math.isfinite(cross["mean_out_of_sample_rmse"]) and cross["mean_out_of_sample_rmse"] > 0
            sensitivity = await execute(
                app, "submit_prior_sensitivity_job", {"input": {"model_id": model_id}}, "prior_sensitivity",
            )
            assert sensitivity["model_id"] == model_id
            assert sensitivity["prior_stability"] in {"robust", "sensitive"}
        finally:
            app.persistence.close()

        await asyncio.to_thread(run_worker)
        reopened = Application(settings)
        try:
            assert len(terminal) == 6
            for job_id, expected in terminal.items():
                after_restart = (await call(reopened, "get_job_status", {"job_id": job_id}))["summary"]
                assert after_restart["status"] == "succeeded"
                assert after_restart["attempts"] == 1
                assert after_restart["result"] == expected
        finally:
            reopened.persistence.close()

    asyncio.run(run())
