"""MCP cleanup must default to review-only on shared SQL until publication is coordinated."""

from __future__ import annotations

import asyncio
import json
from unittest.mock import Mock

import pytest

from marketing_mcp.app import Application
from marketing_mcp.config import Settings
from marketing_mcp.mcp.context import ExecutionContext
from marketing_mcp.mcp.server import create_server
from marketing_mcp.persistence import SQLitePersistenceBackend
from marketing_mcp.security.principal import Principal


@pytest.mark.parametrize(
    ("backend", "dry_run", "allowed"),
    [
        ("shared-sql", False, False),
        ("shared-sql", True, True),
        ("sqlite", False, True),
        ("sqlite", True, True),
    ],
)
def test_cleanup_dispatch_respects_backend_and_mode(tmp_path, monkeypatch, backend, dry_run, allowed):
    settings = Settings(
        metadata_db=tmp_path / "metadata.db",
        data_dir=tmp_path / "data",
        artifact_dir=tmp_path / "artifacts",
        ingest_dir=tmp_path,
        job_execution_mode="enqueue-only",
        auth_enabled=False,
        persistence_backend=backend,
        shared_sql_url="postgresql://unused.invalid/contract" if backend == "shared-sql" else None,
    )
    # Exercise routing without opening remote connections or permitting deletions.
    persistence = SQLitePersistenceBackend(settings.metadata_db)
    app = Application(settings, persistence=persistence)
    principal = Principal(
        subject="analyst", tenant_id="local-test", auth_type="api_key", scopes=frozenset({"marketing:admin"}),
    )
    report = {"deleted_files_count": 0, "candidate_files_count": 0, "errors": []}
    cleanup = Mock(return_value=report)
    monkeypatch.setattr(app.artifacts, "cleanup_storage", cleanup)

    async def call_cleanup():
        server = create_server(app, context_provider=lambda: ExecutionContext(principal=principal))
        result = await server.call_tool("cleanup_server_storage", {"older_than_hours": 42, "dry_run": dry_run})
        return json.loads(result.content[0].text)

    try:
        payload = asyncio.run(call_cleanup())
        if not allowed:
            assert payload.get("error", {}).get("code") == "DEPENDENCY_UNAVAILABLE", payload
            assert payload["error"]["retryable"] is False
            assert "dry_run" in payload["error"]["next_action"]
            cleanup.assert_not_called()
        else:
            assert payload["summary"] == report
            cleanup.assert_called_once_with(
                older_than_hours=42,
                dry_run=dry_run,
                metadata_conn=app.metadata.conn,
                namespace=app.artifacts._namespace(principal.subject, principal.tenant_id),
            )
    finally:
        persistence.close()
