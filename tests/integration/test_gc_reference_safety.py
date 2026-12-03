"""Garbage collection must never delete live or another tenant's artifacts."""
from __future__ import annotations

import asyncio
import json
from dataclasses import asdict
from datetime import UTC, datetime, timedelta

import pytest

from marketing_mcp.app import Application
from marketing_mcp.config import Settings
from marketing_mcp.mcp.context import ExecutionContext
from marketing_mcp.mcp.server import create_server
from marketing_mcp.security.principal import Principal
from marketing_mcp.storage.gc import StorageGarbageCollector


@pytest.fixture
def app(tmp_path):
    instance = Application(Settings(
        data_dir=tmp_path / "data", artifact_dir=tmp_path / "artifacts",
        metadata_db=tmp_path / "db", ingest_dir=tmp_path,
        auth_enabled=False, job_execution_mode="enqueue-only",
    ))
    yield instance
    instance.persistence.close()


def blob(app, raw, owner="alice", tenant="a"):
    return app.artifacts.put_bytes(raw, content_type="application/octet-stream", owner=owner, tenant_id=tenant)


def lifecycle(app, ref, *, expired):
    now = datetime.now(UTC)
    expires = now + timedelta(hours=-1 if expired else 1)
    app.metadata.conn.execute(
        "INSERT INTO artifact_lifecycle (artifact_uri,status,size_bytes,sha256,created_at,expires_at) "
        "VALUES (?, 'exported', ?, ?, ?, ?)",
        (ref.uri, ref.size_bytes, ref.sha256, now.isoformat(), expires.isoformat()),
    )
    app.metadata.conn.commit()


def test_expired_export_preserves_referenced_and_other_namespace(app):
    own = blob(app, b"identical model bytes")
    other = blob(app, b"identical model bytes", owner="bob", tenant="b")
    app.metadata.put_model({"model_id": "qa-model", "tenant_id": "a", "artifact_ref": asdict(own)})
    app.metadata.put_clv_model({"model_id": "qa-clv", "tenant_id": "b", "artifact_ref": asdict(other)})
    lifecycle(app, own, expired=True)
    report = StorageGarbageCollector(app.artifacts, app.metadata.conn).cleanup(
        older_than_hours=0, clean_tmp=False
    )
    assert not report["errors"], report
    assert app.artifacts.object_path(own).is_file()
    assert app.artifacts.object_path(other).is_file()


def test_gc_preserves_plot_and_clv_and_active_download(app):
    plot = blob(app, b"plot")
    clv = blob(app, b"clv")
    active = blob(app, b"active export")
    orphan = blob(app, b"orphan")
    app.metadata.put_model({"model_id": "qa-model", "tenant_id": "a", "plot_refs": {"posterior.png": asdict(plot)}})
    app.metadata.put_clv_model({"model_id": "qa-clv", "tenant_id": "a", "artifact_ref": asdict(clv)})
    lifecycle(app, active, expired=False)
    gc = StorageGarbageCollector(app.artifacts, app.metadata.conn)
    report = gc.cleanup(older_than_hours=0, clean_tmp=False, dry_run=True)
    assert report["candidate_files_count"] == 1, report
    assert app.artifacts.object_path(orphan).exists()
    report = gc.cleanup(older_than_hours=0, clean_tmp=False)
    assert report["deleted_files_count"] == 1, report
    assert not app.artifacts.object_path(orphan).exists()
    for ref in (plot, clv, active):
        assert app.artifacts.object_path(ref).is_file()


def test_tenant_admin_cleanup_cannot_touch_foreign_namespace(app, tmp_path, monkeypatch):
    # Redirect the legacy OS-temp sweep to disposable test storage before reproducing.
    monkeypatch.setattr("tempfile.gettempdir", lambda: str(tmp_path))
    own = blob(app, b"own orphan")
    other = blob(app, b"foreign orphan", owner="bob", tenant="b")
    principal = Principal(subject="alice", tenant_id="a", auth_type="api_key",
                          scopes=frozenset({"marketing:admin"}))
    server = create_server(app, context_provider=lambda: ExecutionContext(principal=principal))
    async def cleanup():
        response = await server.call_tool("cleanup_server_storage", {"older_than_hours": 0, "dry_run": False})
        return json.loads(response.content[0].text)
    payload = asyncio.run(cleanup())
    assert "error" not in payload, payload
    assert app.artifacts.object_path(other).exists()
    assert not app.artifacts.object_path(own).exists()
    assert other.sha256 not in json.dumps(payload)


def test_corrupt_reference_metadata_blocks_blob_deletion(app):
    orphan = blob(app, b"unclassified")
    app.metadata.conn.execute("INSERT INTO models (model_id, tenant_id, payload) VALUES (?, ?, ?)", ("broken", "a", "{bad"))
    app.metadata.conn.commit()
    report = StorageGarbageCollector(app.artifacts, app.metadata.conn).cleanup(older_than_hours=0, clean_tmp=False)
    assert report["errors"]
    assert app.artifacts.object_path(orphan).exists()


def test_cleanup_never_sweeps_shared_os_temporary_directory(app, tmp_path, monkeypatch):
    monkeypatch.setattr("tempfile.gettempdir", lambda: str(tmp_path))
    active_scratch = tmp_path / "marketing-mcp-fit-active"
    active_scratch.mkdir()
    (active_scratch / "model.nc").write_bytes(b"active writer")
    StorageGarbageCollector(app.artifacts, app.metadata.conn).cleanup(older_than_hours=0)
    assert (active_scratch / "model.nc").read_bytes() == b"active writer"


def test_gc_concurrent_writer_barrier_preserves_live_blob(app):
    """GC running between blob creation and metadata publication must not delete the blob."""
    ref = app.artifacts.put_bytes(
        b"in-flight model trace bytes",
        content_type="application/octet-stream",
        owner="alice",
        tenant_id="a",
        acquire_lease=True,
    )
    gc = StorageGarbageCollector(app.artifacts, app.metadata.conn)
    report = gc.cleanup(older_than_hours=0, clean_tmp=False)
    assert not report["errors"], report
    assert report["deleted_files_count"] == 0, report
    assert app.artifacts.object_path(ref).is_file()

    # Now writer finishes metadata publication
    app.metadata.put_model({"model_id": "qa-in-flight", "tenant_id": "a", "artifact_ref": asdict(ref)})
    report2 = gc.cleanup(older_than_hours=0, clean_tmp=False)
    assert report2["deleted_files_count"] == 0
    assert app.artifacts.object_path(ref).is_file()


def test_gc_reclaims_abandoned_publishing_lease_after_expiry(app):
    """An interrupted writer's unreferenced blob becomes reclaimable once its publishing lease expires."""
    ref = app.artifacts.put_bytes(
        b"crashed writer orphan bytes",
        content_type="application/octet-stream",
        owner="alice",
        tenant_id="a",
        acquire_lease=True,
    )
    gc = StorageGarbageCollector(app.artifacts, app.metadata.conn)
    # While lease is active, GC preserves the blob
    active_report = gc.cleanup(older_than_hours=0, clean_tmp=False)
    assert active_report["deleted_files_count"] == 0
    assert app.artifacts.object_path(ref).is_file()

    past = (datetime.now(UTC) - timedelta(minutes=10)).isoformat()
    app.metadata.conn.execute(
        "UPDATE artifact_lifecycle SET expires_at = ? WHERE artifact_uri = ? AND status = 'publishing'",
        (past, ref.uri),
    )
    app.metadata.conn.commit()
    report = gc.cleanup(older_than_hours=0, clean_tmp=False)
    assert not report["errors"], report
    assert report["deleted_files_count"] == 1, report
    assert not app.artifacts.object_path(ref).exists()

