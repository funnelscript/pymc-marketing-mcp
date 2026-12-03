"""Health and readiness probe handlers with bounded non-blocking status caching."""

from __future__ import annotations

import logging
import time
from typing import Any

from pydantic import BaseModel, Field
from starlette.requests import Request
from starlette.responses import JSONResponse

from marketing_mcp import __version__
from marketing_mcp.accelerators import get_engine_info
from marketing_mcp.app import Application

SERVICE_NAME = "pymc-marketing-mcp"
logger = logging.getLogger(__name__)


class DependencyStatus(BaseModel):
    """Last observed health of a single external dependency."""

    name: str
    healthy: bool | None = None
    detail: str = "pending"
    checked_at: float = 0.0


class ReadinessCache(BaseModel):
    """Time-bounded snapshot of dependency health so probes avoid repeated I/O."""

    ttl_seconds: float = 30.0
    statuses: dict[str, DependencyStatus] = Field(default_factory=dict)

    def snapshot(self) -> dict[str, DependencyStatus]:
        """Return a shallow copy of the current per-dependency statuses."""
        return dict(self.statuses)

    def update(
        self, name: str, healthy: bool, detail: str, *, now: float | None = None
    ) -> None:
        """Record the outcome of a dependency check."""
        self.statuses[name] = DependencyStatus(
            name=name,
            healthy=healthy,
            detail=detail,
            checked_at=time.monotonic() if now is None else now,
        )

    def is_stale(self, *, now: float | None = None) -> bool:
        """Return True when empty or any dependency check has reached ``ttl_seconds``."""
        if not self.statuses:
            return True
        current = time.monotonic() if now is None else now
        return any(
            current - status.checked_at >= self.ttl_seconds
            for status in self.statuses.values()
        )


def _dependency_check(checks: dict[str, Any], name: str, probe) -> bool:
    try:
        probe()
    except Exception:
        logger.exception("Readiness dependency failed: %s", name)
        checks[name] = {"status": "error", "code": "DEPENDENCY_UNAVAILABLE"}
        return False
    checks[name] = {"status": "ok"}
    return True


def check_readiness(app: Application) -> tuple[bool, dict[str, Any]]:
    """Probe configured backends without exposing implementation details."""
    checks: dict[str, Any] = {}
    database_ok = _dependency_check(checks, "database", app.persistence.probe)
    artifacts_ok = _dependency_check(checks, "artifact_storage", app.artifacts.probe)
    checks["interaction_engine"] = get_engine_info()
    return database_ok and artifacts_ok, checks


def _checks_from_cache(cache: ReadinessCache) -> tuple[bool, dict[str, Any]]:
    snap = cache.snapshot()
    checks: dict[str, Any] = {}
    all_ok = True
    for name in ("database", "artifact_storage"):
        entry = snap.get(name)
        if entry and entry.healthy:
            checks[name] = {"status": "ok"}
        else:
            checks[name] = {"status": "error", "code": "DEPENDENCY_UNAVAILABLE"}
            all_ok = False
    checks["interaction_engine"] = get_engine_info()
    return all_ok, checks


async def liveness_handler(_request: Request) -> JSONResponse:
    """Report process liveness independently from dependency readiness."""
    return JSONResponse(
        {
            "status": "alive",
            "service": SERVICE_NAME,
            "version": __version__,
        }
    )


def create_readiness_handler(
    application: Application,
    *,
    cache_ttl_seconds: float = 30.0,
):
    """Create the dependency-readiness endpoint with TTL-bounded caching."""
    cache = ReadinessCache(ttl_seconds=cache_ttl_seconds)

    async def readiness_handler(_request: Request) -> JSONResponse:
        if cache.is_stale():
            is_ready, checks = check_readiness(application)
            for dep in ("database", "artifact_storage"):
                ok = checks.get(dep, {}).get("status") == "ok"
                cache.update(dep, ok, "ok" if ok else "error")
        else:
            is_ready, checks = _checks_from_cache(cache)

        return JSONResponse(
            {
                "status": "ready" if is_ready else "unready",
                "service": SERVICE_NAME,
                "version": __version__,
                "checks": checks,
            },
            status_code=200 if is_ready else 503,
        )

    return readiness_handler
