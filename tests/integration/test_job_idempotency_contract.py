"""Real SQLite regression coverage for durable, tenant-scoped idempotency."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest

from marketing_mcp.errors import DomainError
from marketing_mcp.jobs.service import JobService
from marketing_mcp.persistence import SQLitePersistenceBackend
from marketing_mcp.security.principal import Principal


def _principal(tenant):
    return Principal(subject="analyst", auth_type="api_key", tenant_id=tenant,
                     scopes=frozenset({"marketing:model", "marketing:read"}))


def test_same_key_different_payload_or_job_type_is_a_conflict(tmp_path):
    backend = SQLitePersistenceBackend(tmp_path / "jobs.db")
    try:
        service = JobService(backend.jobs)
        principal = _principal("tenant-a")
        first = service.submit_job("fit", {"a": 1, "b": 2}, principal=principal, idempotency_key="same")
        assert service.submit_job("fit", {"b": 2, "a": 1}, principal=principal, idempotency_key="same").job_id == first.job_id
        for kind, payload in [("fit", {"a": 2, "b": 2}), ("optimize", {"a": 1, "b": 2})]:
            with pytest.raises(DomainError) as exc:
                service.submit_job(kind, payload, principal=principal, idempotency_key="same")
            assert exc.value.code == "IDEMPOTENCY_CONFLICT"
        assert len(backend.jobs.list_jobs(tenant_id="tenant-a")) == 1
    finally:
        backend.close()


def test_idempotency_isolated_by_tenant_including_default(tmp_path):
    backend = SQLitePersistenceBackend(tmp_path / "jobs.db")
    try:
        service = JobService(backend.jobs)
        ids = [service.submit_job("fit", {}, principal=_principal(tenant), idempotency_key="same").job_id
               for tenant in ("tenant-a", "tenant-b", None)]
        assert len(set(ids)) == 3
        assert service.submit_job("fit", {}, principal=_principal("default"), idempotency_key="same").job_id == ids[-1]
    finally:
        backend.close()


def test_concurrent_identical_submissions_use_one_durable_job(tmp_path, monkeypatch):
    # Separate connections emulate independent API instances; synchronize the
    # initial misses to prove that a check-then-insert race cannot create duplicates.
    backends = [SQLitePersistenceBackend(tmp_path / "jobs.db") for _ in range(8)]
    barrier = Barrier(len(backends), timeout=10)
    try:
        for backend in backends:
            original = backend.jobs.find_by_idempotency_key
            def synchronized(*args, _original=original, **kwargs):
                result = _original(*args, **kwargs)
                barrier.wait()
                return result
            monkeypatch.setattr(backend.jobs, "find_by_idempotency_key", synchronized)
        def submit(backend):
            return JobService(backend.jobs).submit_job("fit", {"x": 1}, principal=_principal("tenant-a"),
                                                       idempotency_key="race").job_id
        with ThreadPoolExecutor(max_workers=len(backends)) as pool:
            ids = list(pool.map(submit, backends))
        assert len(set(ids)) == 1
        assert len(backends[0].jobs.list_jobs(tenant_id="tenant-a")) == 1
    finally:
        for backend in backends:
            backend.close()
