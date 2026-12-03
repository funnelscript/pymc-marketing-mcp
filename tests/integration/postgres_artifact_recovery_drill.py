"""Opt-in recovery drill; invoke this file explicitly with pytest.

Uses real sampling, a disposable PostgreSQL cluster, and a separate blob root.
It is outside the default statistical shards, which require no skipped tests.
"""

import asyncio
import hashlib
import shutil
import subprocess

import pandas as pd
import psycopg
import pytest
import test_postgres_local_contract as postgres_contract
from psycopg.conninfo import make_conninfo
from test_mcp_positive_journeys import call, server_for

from marketing_mcp.app import Application
from marketing_mcp.config import Settings
from marketing_mcp.demo_data import generate_synthetic_mmm
from marketing_mcp.errors import DomainError
from marketing_mcp.jobs.models import JobCheckpoint, JobRecord, JobStatus
from marketing_mcp.repositories.models import ArtifactRef

pytestmark = [postgres_contract.pytestmark, pytest.mark.statistical]
pg_backends = postgres_contract.backends


def _application(root, dsn):
    return Application(Settings(
        data_dir=root / "data", artifact_dir=root / "blobs", metadata_db=root / "unused.sqlite",
        ingest_dir=root / "inbox", auth_enabled=False, job_execution_mode="enqueue-only",
        persistence_backend="shared-sql", shared_sql_url=dsn,
    ))


def test_restore_real_mmm_plot_checkpoint_clv_and_insight(pg_backends, tmp_path):
    source_dsn = pg_backends[0]._conn._dsn
    restored_dsn = make_conninfo(source_dsn, dbname="artifact_restore")
    source_root = tmp_path / "source"
    restored_root = tmp_path / "restored"
    backup_root = tmp_path / "backup"
    backup_root.mkdir()

    async def run():
        source = _application(source_root, source_dsn)
        try:
            server = server_for(source)
            frame = generate_synthetic_mmm(n=104, seed=42)
            channels = ["meta", "google", "tiktok", "youtube"]
            reg = await call(server, "register_dataset", {
                "content": frame.to_csv(index=False), "filename": "mmm.csv",
            })
            ds = reg["summary"]["dataset_id"]
            fit = await call(server, "fit_mmm", {"config": {
                "dataset_id": ds, "date_column": "date", "target_column": "revenue",
                "channel_columns": channels, "control_columns": ["discount"], "yearly_seasonality": 2,
                "sampler": {"draws": 400, "tune": 400, "chains": 2, "target_accept": 0.95, "random_seed": 42},
            }})
            mid = fit["summary"]["model_id"]
            gate = await call(server, "diagnose_mmm", {"model_id": mid})
            assert gate["summary"]["decision_tools_enabled"], gate
            model_ref = ArtifactRef(**fit["summary"]["artifact_ref"])
            future = [
                {"date": (frame["date"].iloc[-1] + pd.Timedelta(weeks=i)).strftime("%Y-%m-%d"),
                 **{channel: float(frame[channel].median()) for channel in channels}, "discount": 0.0}
                for i in (1, 2)
            ]
            prediction_args = {"config": {"model_id": mid, "future_periods": future}}
            forecast = await call(server, "predict_mmm", prediction_args)
            assert len(forecast["evidence"]["periods"]) == 2

            plot_type = "channel_contribution_share"
            generated = await call(server, "get_posterior_plots", {"config": {
                "model_id": mid, "plot_types": [plot_type],
            }})
            plot = source.plots.get_cached_plot(mid, plot_type, fmt="png")
            assert plot and plot.startswith(b"\x89PNG")
            assert hashlib.sha256(plot).hexdigest() == generated["evidence"]["plots"][plot_type]["sha256"]

            rfm = await call(server, "register_dataset", {
                "filename": "rfm.csv",
                "content": "customer_id,frequency,recency,T,monetary_value\n"
                           "c0,0,0,30,0\nc1,2,10,30,25\nc2,1,5,30,15\nc3,4,25,30,50\n"
                           "c4,3,15,30,35\nc5,0,0,30,0\nc6,1,8,30,20\nc7,5,22,30,45\n",
            })
            purchase = await call(server, "fit_purchase_model", {"config": {
                "dataset_id": rfm["summary"]["dataset_id"],
                "sampler": {"draws": 50, "tune": 50, "chains": 2, "random_seed": 42},
            }})
            clv_args = {"config": {"model_id": purchase["summary"]["model_id"], "top_n": 3}}
            clv = await call(server, "predict_expected_purchases", clv_args)
            assert len(clv["evidence"]["customers"]) == 3

            note = await call(server, "record_agent_insight", {
                "category": "general_note", "summary": "Recovery fixture",
                "details": "Synthetic model and plot recovery", "tags": ["restore"],
            })
            job = JobRecord(job_id="restore-job", job_type="fit_mmm", owner="analyst", tenant_id="qa",
                            payload={"dataset_id": ds})
            source.job_repo.create_job(job)
            claim = source.job_repo.claim_next_job(worker_id="restore-worker")
            assert claim and claim.job_id == job.job_id
            source.job_repo.save_checkpoint(JobCheckpoint(
                checkpoint_id="restore-initial", job_id=job.job_id, stage="dataset_validated",
                created_at="2026-12-02T00:00:00+00:00",
            ))
            checkpoint = JobCheckpoint(
                checkpoint_id="restore-latest", job_id=job.job_id, stage="posterior_saved",
                step=1, progress_percent=100, state_data={"model_id": mid, "sha256": model_ref.sha256},
                created_at="2026-12-02T00:00:01+00:00",
            )
            source.job_repo.save_checkpoint(checkpoint)
            source.job_repo.finish_claim(job.job_id, worker_id="restore-worker", fence_token=claim.fence_token,
                                         status=JobStatus.SUCCEEDED, result={"model_id": mid})
        finally:
            source.persistence.close()

        dump = backup_root / "metadata.dump"
        subprocess.run(["pg_dump", "--format=custom", "--file", str(dump), "--dbname", source_dsn],
                       check=True, timeout=25, capture_output=True)
        shutil.copytree(source_root / "blobs", backup_root / "blobs")
        with psycopg.connect(source_dsn, autocommit=True) as connection:
            connection.execute("CREATE DATABASE artifact_restore")
        subprocess.run(["pg_restore", "--exit-on-error", "--dbname", restored_dsn, str(dump)],
                       check=True, timeout=25, capture_output=True)
        shutil.copytree(backup_root / "blobs", restored_root / "blobs")

        restored = _application(restored_root, restored_dsn)
        try:
            server = server_for(restored)
            restored_bytes = restored.artifacts.read_bytes(model_ref, owner="analyst", tenant_id="qa")
            assert hashlib.sha256(restored_bytes).hexdigest() == model_ref.sha256
            assert restored.plots.get_cached_plot(mid, plot_type, fmt="png") == plot
            after = await call(server, "predict_mmm", prediction_args)
            for before_row, after_row in zip(forecast["evidence"]["periods"], after["evidence"]["periods"], strict=True):
                assert before_row["date"] == after_row["date"]
                for field in ("mean", "median", "hdi_low", "hdi_high"):
                    assert after_row[field] == pytest.approx(before_row[field], rel=1e-9, abs=1e-9)
            assert (await call(server, "predict_expected_purchases", clv_args))["evidence"]["customers"] == clv["evidence"]["customers"]
            notes = await call(server, "get_agent_insights", {"tag": "restore"})
            assert [item["insight_id"] for item in notes["summary"]["insights"]] == [note["summary"]["insight_id"]]
            latest = restored.job_repo.get_latest_checkpoint(job.job_id)
            assert latest == checkpoint
            record = restored.job_repo.get_job(job.job_id, tenant_id="qa")
            assert record.status is JobStatus.SUCCEEDED
            assert record.fence_token == claim.fence_token
            assert record.result == {"model_id": mid}

            restored_path = restored.artifacts.object_path(model_ref)
            restored_path.write_bytes(bytes([restored_bytes[0] ^ 1]) + restored_bytes[1:])
            with pytest.raises(DomainError) as corrupt:
                restored.models.load_model(mid)
            assert corrupt.value.code == "BROKEN_ARTIFACT"
            restored_path.unlink()
            with pytest.raises(DomainError) as missing:
                restored.models.load_model(mid)
            assert missing.value.code == "BROKEN_ARTIFACT"
        finally:
            restored.persistence.close()

    asyncio.run(run())
