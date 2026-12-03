"""Standalone workers must use the configured backend for both job connections."""

from __future__ import annotations

from marketing_mcp.config import Settings
from marketing_mcp.jobs import worker_cli


def test_worker_cli_binds_an_independent_heartbeat_to_configured_backend(tmp_path, monkeypatch):
    settings = Settings(
        persistence_backend="shared-sql",
        shared_sql_url="postgresql://unused.test/local",
        metadata_db=tmp_path / "unused.db",
        data_dir=tmp_path / "data",
        artifact_dir=tmp_path / "artifact",
    )
    monkeypatch.setattr(Settings, "from_env", lambda: settings)

    class Backend:
        jobs = object()
        closed = False

        def close(self):
            self.closed = True

    main = Backend()
    heartbeat = Backend()
    heartbeat.jobs = object()

    class App:
        persistence = main
        metadata = main
        job_repo = main.jobs

        def __init__(self, configured):
            assert configured is settings
            self.settings = configured

    def open_backend(configured):
        assert configured is settings
        return heartbeat

    class Worker:
        def __init__(self, repository, *, handlers, heartbeat_repository):
            assert repository is main.jobs
            assert heartbeat_repository is heartbeat.jobs
            assert heartbeat_repository is not repository

        def execute_next_job(self):
            return False

    monkeypatch.setattr(worker_cli, "Application", App)
    monkeypatch.setattr(worker_cli, "build_persistence", open_backend, raising=False)
    monkeypatch.setattr(worker_cli, "ProcessJobWorker", Worker)
    monkeypatch.setattr(worker_cli, "build_default_handlers", lambda app: {})
    assert worker_cli.main(["--once"]) == 0
    assert main.closed and heartbeat.closed
    assert not settings.metadata_db.exists()
