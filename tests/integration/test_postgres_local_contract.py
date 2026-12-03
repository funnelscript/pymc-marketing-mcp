"""Opt-in, disposable PostgreSQL contract tests; never connect to an existing DB."""
from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier

import pytest
from psycopg.conninfo import make_conninfo

from marketing_mcp.errors import DomainError
from marketing_mcp.jobs.models import JobRecord, JobStatus
from marketing_mcp.jobs.service import JobService
from marketing_mcp.security.principal import Principal
from marketing_mcp.storage.postgres_backend import PostgresPersistenceBackend

pytestmark = pytest.mark.skipif(
    os.getenv("MARKETING_MCP_TEST_LOCAL_POSTGRES") != "1",
    reason="opt-in disposable local PostgreSQL cluster",
)


@pytest.fixture
def backends():
    initdb, pg_ctl = shutil.which("initdb"), shutil.which("pg_ctl")
    assert initdb and pg_ctl, "Set PATH to the local PostgreSQL binaries"
    env = {**os.environ, "LC_ALL": "C", "LANG": "C"}
    with tempfile.TemporaryDirectory(prefix="mcp-pg-", dir="/tmp") as tmp:
        root = Path(tmp)
        data, socket = root / "data", root / "socket"
        socket.mkdir(mode=0o700)
        subprocess.run([initdb, "-D", str(data), "-A", "trust", "-U", "mcp_test",
                        "--no-locale", "-E", "UTF8"], check=True, env=env, capture_output=True)
        instances = []
        try:
            subprocess.run([pg_ctl, "-D", str(data), "-l", str(root / "postgres.log"),
                            "-o", f"-c listen_addresses= -k {socket} -p 55439 -c shared_buffers=16MB -c max_connections=20",
                            "-w", "start"], check=True, env=env, capture_output=True)
            dsn = make_conninfo(dbname="postgres", user="mcp_test", host=str(socket), port=55439)
            for _ in range(8):
                instances.append(PostgresPersistenceBackend(dsn))
            yield instances
        finally:
            for instance in instances:
                instance.close()
            if (data / "postmaster.pid").exists():
                subprocess.run([pg_ctl, "-D", str(data), "-m", "fast", "-w", "stop"],
                               check=True, env=env, capture_output=True)


def test_real_postgres_shared_metadata_and_tenant_scoping(backends):
    a, b = backends[:2]
    a.probe()
    a.metadata.put_dataset({"dataset_id": "qa-a", "owner": "analyst", "tenant_id": "a"})
    assert b.metadata.get_dataset("qa-a", tenant_id="a")["owner"] == "analyst"
    with pytest.raises(DomainError) as error:
        b.metadata.get_dataset("qa-a", tenant_id="b")
    assert error.value.code == "DATASET_NOT_FOUND"


def test_real_postgres_concurrent_idempotency(backends):
    barrier = Barrier(len(backends), timeout=10)
    principal = Principal(subject="analyst", tenant_id="qa", auth_type="api_key")
    def submit(backend):
        barrier.wait()
        return JobService(backend.jobs).submit_job(
            "fit", {"dataset_id": "qa"}, principal=principal, idempotency_key="same"
        ).job_id
    with ThreadPoolExecutor(max_workers=len(backends)) as pool:
        ids = list(pool.map(submit, backends))
    assert len(set(ids)) == 1
    assert len(backends[0].jobs.list_jobs(tenant_id="qa")) == 1


def test_real_postgres_workers_claim_distinct_queued_jobs(backends):
    for i in range(len(backends)):
        backends[0].jobs.create_job(JobRecord(job_id=f"qa-{i}", job_type="fit"))
    barrier = Barrier(len(backends), timeout=10)
    def claim(item):
        index, backend = item
        barrier.wait()
        return backend.jobs.claim_next_job(worker_id=f"worker-{index}")
    with ThreadPoolExecutor(max_workers=len(backends)) as pool:
        claimed = list(pool.map(claim, enumerate(backends)))
    assert all(record is not None for record in claimed)
    assert len({record.job_id for record in claimed}) == len(backends)
    for i, record in enumerate(claimed):
        assert record.status is JobStatus.RUNNING
        assert record.lease_owner == f"worker-{i}"
        backends[i].jobs.finish_claim(record.job_id, worker_id=f"worker-{i}",
                                      fence_token=record.fence_token, status=JobStatus.SUCCEEDED,
                                      result={"verified": True})
    assert len(backends[0].jobs.list_jobs(status=JobStatus.SUCCEEDED)) == len(backends)


def test_postgres_recovery_skips_row_being_renewed(backends):
    """Recovery must not overwrite a lease refreshed by a concurrent worker."""
    from concurrent.futures import TimeoutError
    from datetime import UTC, datetime, timedelta

    first, recovery = backends[:2]
    first.jobs.create_job(JobRecord(job_id="qa-renewed", job_type="fit"))
    claim = first.jobs.claim_next_job(worker_id="worker")
    expired = (datetime.now(UTC) - timedelta(minutes=1)).isoformat()
    first._conn.execute("UPDATE jobs SET lease_expires_at = ? WHERE job_id = ?", (expired, claim.job_id))
    first._conn.commit()
    renewed = (datetime.now(UTC) + timedelta(minutes=5)).isoformat()
    # Hold the worker's renewal transaction open while recovery examines the row.
    first._conn.execute("UPDATE jobs SET lease_expires_at = ? WHERE job_id = ?", (renewed, claim.job_id))
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(recovery.jobs.recover_stale_running_jobs)
        try:
            count = future.result(timeout=2)
        except TimeoutError:
            first._conn.commit()
            future.result(timeout=10)
            pytest.fail("Recovery blocked on a worker-owned row instead of skipping it")
        finally:
            first._conn.commit()
    assert count == 0
    record = recovery.jobs.get_job(claim.job_id)
    assert record.status is JobStatus.RUNNING
    assert record.lease_expires_at == renewed


def test_postgres_lost_transaction_never_replays_remaining_statement(backends):
    """A disconnected transaction cannot report a partially persisted operation."""
    import psycopg

    writer, observer = backends[:2]
    backend_pid = writer._conn.execute("SELECT pg_backend_pid() AS pid").fetchone()["pid"]
    writer._conn.execute("INSERT INTO datasets (dataset_id, payload) VALUES (?, ?)", ("qa-first", "{}"))
    assert observer._conn.execute("SELECT pg_terminate_backend(?) AS killed", (backend_pid,)).fetchone()["killed"]
    observer._conn.commit()
    try:
        with pytest.raises((psycopg.OperationalError, DomainError)):
            writer._conn.execute("INSERT INTO datasets (dataset_id, payload) VALUES (?, ?)", ("qa-second", "{}"))
            writer._conn.commit()
    finally:
        writer._conn.rollback()
    rows = observer._conn.execute("SELECT dataset_id FROM datasets WHERE dataset_id LIKE 'qa-%'").fetchall()
    assert not rows, rows
    # An explicit later operation may reconnect after the failed transaction.
    writer.metadata.put_dataset({"dataset_id": "qa-retry", "owner": "analyst"})
    assert observer.metadata.get_dataset("qa-retry")["owner"] == "analyst"


def test_postgres_worker_process_crash_reclaims_and_fences(backends):
    """Kill an actual process after a committed claim; reclaim on another connection."""
    import json
    import selectors
    import sys
    import time

    a, b = backends[:2]
    a.jobs.create_job(JobRecord(job_id="qa-crash", job_type="fit", max_attempts=2))
    code = """
import json, sys, time
from marketing_mcp.storage.postgres_backend import PostgresPersistenceBackend
backend = PostgresPersistenceBackend(sys.argv[1])
claim = backend.jobs.claim_next_job(worker_id="dead-worker", lease_seconds=2)
assert claim is not None
print(json.dumps(claim.to_dict()), flush=True)
time.sleep(60)
"""
    proc = subprocess.Popen(
        [sys.executable, "-c", code, a._conn._dsn],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    )
    try:
        with selectors.DefaultSelector() as selector:
            selector.register(proc.stdout, selectors.EVENT_READ)
            assert selector.select(timeout=20), "worker did not claim within deadline"
            claim = json.loads(proc.stdout.readline())
        assert claim["job_id"] == "qa-crash"
        assert b.jobs.get_job("qa-crash").lease_owner == "dead-worker"
        proc.kill()
        proc.wait(timeout=10)
        # Await expiry with a strict upper bound, using real database recovery.
        deadline = time.monotonic() + 6
        while time.monotonic() < deadline:
            if b.jobs.recover_stale_running_jobs() == 1:
                break
            time.sleep(0.1)
        else:
            pytest.fail("dead worker's lease was not recovered")
        reclaimed = b.jobs.claim_next_job(worker_id="replacement")
        assert reclaimed.job_id == "qa-crash"
        assert reclaimed.fence_token > claim["fence_token"]
        with pytest.raises(DomainError) as exc:
            a.jobs.finish_claim("qa-crash", worker_id="dead-worker", fence_token=claim["fence_token"],
                                status=JobStatus.SUCCEEDED, result={"stale": True})
        assert exc.value.code == "STALE_JOB_CLAIM"
        final = b.jobs.finish_claim("qa-crash", worker_id="replacement", fence_token=reclaimed.fence_token,
                                    status=JobStatus.SUCCEEDED, result={"recovered": True})
        assert final.result == {"recovered": True}
        assert final.attempts == 2
    finally:
        if proc.poll() is None:
            proc.kill()
        proc.communicate(timeout=10)


def test_postgres_bounded_multiworker_queue_smoke(backends):
    """Bounded local workload, not a production SLO or soak certification."""
    import statistics
    import time

    count = 128
    first = backends[0]
    for i in range(count):
        first.jobs.create_job(JobRecord(job_id=f"qa-load-{i}", job_type="fit", payload={"sequence": i}))
    barrier = Barrier(len(backends), timeout=10)
    def worker(item):
        index, backend = item
        worker_id = f"worker-{index}"
        ids, samples = [], []
        barrier.wait()
        while True:
            t0 = time.perf_counter()
            claim = backend.jobs.claim_next_job(worker_id=worker_id)
            if claim is None:
                return ids, samples
            finished = backend.jobs.finish_claim(claim.job_id, worker_id=worker_id,
                                                fence_token=claim.fence_token, status=JobStatus.SUCCEEDED,
                                                result={"sequence": claim.payload["sequence"]})
            assert finished.result == claim.payload
            ids.append(claim.job_id)
            samples.append((time.perf_counter() - t0) * 1000)
    started = time.perf_counter()
    with ThreadPoolExecutor(max_workers=len(backends)) as pool:
        outcomes = list(pool.map(worker, enumerate(backends)))
    elapsed = time.perf_counter() - started
    ids = [job_id for items, _ in outcomes for job_id in items]
    samples = sorted(sample for _, times in outcomes for sample in times)
    assert len(ids) == len(set(ids)) == count
    final = first.jobs.list_jobs(status=JobStatus.SUCCEEDED, limit=count + 1)
    assert len(final) == count
    assert {r.result["sequence"] for r in final} == set(range(count))
    print(f"POSTGRES_LOCAL_LOAD jobs={count} workers={len(backends)} elapsed_s={elapsed:.3f} "
          f"jobs_per_s={count/elapsed:.2f} p50_ms={statistics.median(samples):.3f} "
          f"p95_ms={samples[round(0.95*(len(samples)-1))]:.3f} "
          f"p99_ms={samples[round(0.99*(len(samples)-1))]:.3f}")


def test_postgres_logical_backup_restore_preserves_state(backends, tmp_path):
    """Restore a quiescent PostgreSQL dump and its dataset blobs into fresh storage."""
    import psycopg
    from psycopg.conninfo import conninfo_to_dict

    from marketing_mcp.repositories.models import ArtifactRef
    from marketing_mcp.services.dataset_service import DatasetService
    from marketing_mcp.storage.artifacts import LocalArtifactStore

    source = backends[0]
    principal = Principal(subject="analyst", tenant_id="qa", auth_type="api_key")
    csv = b"week,orders\n2026-01-05,100\n2026-01-12,115\n"
    src_blobs = LocalArtifactStore(tmp_path / "source-artifacts")
    datasets = DatasetService(source.metadata, src_blobs)
    dataset = datasets.register_bytes(csv, principal=principal)
    expected_frame = datasets.load(dataset.dataset_id, principal=principal)
    backup_blobs = tmp_path / "backup-artifacts"
    shutil.copytree(src_blobs.root, backup_blobs)
    source.jobs.create_job(JobRecord(job_id="qa-backup-job", job_type="fit", tenant_id="qa", payload={"verified": True}))
    claimed = source.jobs.claim_next_job(worker_id="qa-worker")
    source.jobs.finish_claim(claimed.job_id, worker_id="qa-worker", fence_token=claimed.fence_token,
                             status=JobStatus.SUCCEEDED, result={"persisted": True})
    source._conn.commit()
    dump = tmp_path / "backup.dump"
    dsn = source._conn._dsn
    subprocess.run([shutil.which("pg_dump"), "--format=custom", "--file", str(dump), "--dbname", dsn],
                   check=True, timeout=20, capture_output=True)
    params = conninfo_to_dict(dsn)
    params["dbname"] = "qa_restored"
    restored_dsn = make_conninfo(**params)
    with psycopg.connect(dsn, autocommit=True) as conn:
        conn.execute("CREATE DATABASE qa_restored")
    subprocess.run([shutil.which("pg_restore"), "--exit-on-error", "--dbname", restored_dsn, str(dump)],
                   check=True, timeout=20, capture_output=True)
    restored = PostgresPersistenceBackend(restored_dsn)
    restored_root = tmp_path / "restored-artifacts"
    shutil.copytree(backup_blobs, restored_root)
    restored_blobs = LocalArtifactStore(restored_root)
    restored_datasets = DatasetService(restored.metadata, restored_blobs)
    try:
        restored.probe()
        restored_record = restored.metadata.get_dataset(dataset.dataset_id, tenant_id="qa")
        assert restored_record["owner"] == "analyst"
        ref = ArtifactRef(**restored_record["blob"])
        assert ref == ArtifactRef(**dataset.blob)
        assert ref.size_bytes == len(csv)
        assert restored_blobs.read_bytes(ref, owner="analyst", tenant_id="qa") == csv
        assert restored_datasets.load(dataset.dataset_id, principal=principal).equals(expected_frame)
        final = restored.jobs.get_job("qa-backup-job", tenant_id="qa")
        assert final.status is JobStatus.SUCCEEDED
        assert final.result == {"persisted": True}
        assert final.fence_token == claimed.fence_token
        with pytest.raises(DomainError):
            restored.metadata.get_dataset(dataset.dataset_id, tenant_id="other")

        restored_path = restored_blobs.object_path(ref)
        restored_path.write_bytes(b"x" + csv[1:])
        with pytest.raises(DomainError) as corrupt:
            restored_datasets.load(dataset.dataset_id, principal=principal)
        assert corrupt.value.code == "BROKEN_ARTIFACT"
        restored_path.unlink()
        with pytest.raises(DomainError) as missing:
            restored_datasets.load(dataset.dataset_id, principal=principal)
        assert missing.value.code == "BROKEN_ARTIFACT"
        assert src_blobs.read_bytes(ref, owner="analyst", tenant_id="qa") == csv
    finally:
        restored.close()


def test_failed_schema_script_rolls_back_and_connection_is_reusable(backends):
    import psycopg

    writer, observer = backends[:2]
    with pytest.raises(psycopg.errors.DuplicateTable):
        writer._conn.executescript(
            "CREATE TABLE phase2_schema_probe (id integer);"
            "CREATE TABLE phase2_schema_probe (id integer);"
        )

    with observer._conn:
        row = observer._conn.execute(
            "SELECT to_regclass('phase2_schema_probe') AS created_table"
        ).fetchone()
        assert row["created_table"] is None

    writer.metadata.put_dataset({"dataset_id": "qa-after-schema-error", "owner": "analyst"})
    assert observer.metadata.get_dataset("qa-after-schema-error")["owner"] == "analyst"


def test_stale_worker_cannot_publish_fenced_checkpoint(backends):
    """A worker with an expired/superseded fence cannot write a checkpoint."""
    from marketing_mcp.jobs.models import JobCheckpoint

    first, second = backends[:2]
    first.jobs.create_job(JobRecord(job_id="qa-cp-fence", job_type="fit", max_attempts=2))
    claim1 = first.jobs.claim_next_job(worker_id="worker-1", lease_seconds=1)
    assert claim1 is not None

    # Simulate worker-2 reclaiming after expiry (bump fence_token via DB)
    first._conn.execute(
        "UPDATE jobs SET lease_owner = ?, fence_token = ? WHERE job_id = ?",
        ("worker-2", claim1.fence_token + 1, claim1.job_id),
    )
    first._conn.commit()

    stale_cp = JobCheckpoint(
        checkpoint_id="cp-stale",
        job_id=claim1.job_id,
        stage="result_ready",
        progress_percent=100.0,
        state_data={"result": {"stale": True}},
    )
    with pytest.raises(DomainError) as exc:
        second.jobs.save_checkpoint(stale_cp, worker_id="worker-1", fence_token=claim1.fence_token)
    assert exc.value.code == "STALE_JOB_CLAIM"
    assert second.jobs.get_checkpoints(claim1.job_id) == []


def test_postgres_loss_before_write_and_rollback_recovery(backends):
    """Loss before write, between writes, and on rollback recovers cleanly with idempotency."""
    import psycopg

    writer, observer = backends[:2]
    # 1. Loss before first write (idle connection terminated)
    pid1 = writer._conn.execute("SELECT pg_backend_pid() AS pid").fetchone()["pid"]
    writer._conn.commit()
    assert observer._conn.execute("SELECT pg_terminate_backend(?) AS killed", (pid1,)).fetchone()["killed"]
    observer._conn.commit()
    with pytest.raises(psycopg.OperationalError):
        writer._conn.execute("SELECT 1")
    writer._conn.rollback()
    assert not writer._conn.in_transaction

    # 2. Loss between writes + rollback on dead socket still clears in_transaction
    pid2 = writer._conn.execute("SELECT pg_backend_pid() AS pid").fetchone()["pid"]
    writer._conn.execute("INSERT INTO datasets (dataset_id, payload) VALUES (?, ?)", ("qa-mid", "{}"))
    assert observer._conn.execute("SELECT pg_terminate_backend(?) AS killed", (pid2,)).fetchone()["killed"]
    observer._conn.commit()
    with pytest.raises(psycopg.OperationalError):
        writer._conn.execute("INSERT INTO datasets (dataset_id, payload) VALUES (?, ?)", ("qa-mid-2", "{}"))
    writer._conn.rollback()
    assert not writer._conn.in_transaction

    # 3. Reconcile via idempotency key after recovery
    principal = Principal(subject="analyst", tenant_id="qa", auth_type="api_key")
    svc = JobService(writer.jobs)
    submitted = svc.submit_job("fit", {"dataset_id": "qa"}, principal=principal, idempotency_key="recover-key")
    reconciled = svc.submit_job("fit", {"dataset_id": "qa"}, principal=principal, idempotency_key="recover-key")
    assert reconciled.job_id == submitted.job_id
    assert not observer._conn.execute("SELECT dataset_id FROM datasets WHERE dataset_id LIKE 'qa-mid%'").fetchall()


