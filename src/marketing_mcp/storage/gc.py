from __future__ import annotations

import json
import re
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from marketing_mcp.errors import DomainError
from marketing_mcp.storage.artifacts import LocalArtifactStore

_BLOB_URI = re.compile(r"blob://([0-9a-f]{24})/([0-9a-f]{64})")
_DIGEST = re.compile(r"[0-9a-f]{64}")
_NAMESPACE = re.compile(r"[0-9a-f]{24}")

_REFERENCE_QUERIES = (
    "SELECT payload FROM datasets",
    "SELECT payload FROM models",
    "SELECT payload FROM clv_models",
    "SELECT payload FROM scenarios",
    "SELECT payload FROM jobs WHERE payload IS NOT NULL",
    "SELECT result FROM jobs WHERE result IS NOT NULL",
    "SELECT state_data FROM job_checkpoints WHERE state_data IS NOT NULL",
    "SELECT payload FROM experiments",
)


def _collect_references(value: Any, uris: set[str], digests: set[str]) -> None:
    """Preserve nested artifact references and conservative legacy digests."""
    if isinstance(value, dict):
        uri = value.get("uri")
        if not isinstance(uri, str) or not _BLOB_URI.fullmatch(uri):
            for key in ("fingerprint", "sha256"):
                digest = value.get(key)
                if isinstance(digest, str) and _DIGEST.fullmatch(digest):
                    digests.add(digest)
        for nested in value.values():
            _collect_references(nested, uris, digests)
    elif isinstance(value, list):
        for nested in value:
            _collect_references(nested, uris, digests)
    elif isinstance(value, str) and _BLOB_URI.fullmatch(value):
        uris.add(value)


class StorageGarbageCollector:
    """Collect aged unreferenced blobs without sweeping shared process scratch."""

    def __init__(self, artifacts: LocalArtifactStore, metadata_conn=None):
        self.artifacts = artifacts
        self.metadata_conn = metadata_conn

    def cleanup(
        self,
        older_than_hours: int = 24,
        dry_run: bool = False,
        clean_tmp: bool = True,
        force_unreferenced: bool = True,
        namespace: str | None = None,
    ) -> dict[str, Any]:
        if older_than_hours < 0:
            raise DomainError("INPUT_INVALID", "older_than_hours must be nonnegative")
        if namespace is not None and not _NAMESPACE.fullmatch(namespace):
            raise DomainError("INPUT_INVALID", "Invalid artifact namespace")

        # Shared OS temporary directories may contain live workers or other
        # installations. They are never candidates for this collector.
        del clean_tmp
        cutoff_epoch = time.time() - older_than_hours * 3600
        now_iso = datetime.now(UTC).isoformat()
        candidates: list[tuple[Path, int]] = []
        deleted_count = freed_bytes = 0
        errors: list[str] = []
        protected_uris: set[str] = set()
        protected_digests: set[str] = set()
        expired_uris: list[str] = []
        root = self.artifacts._blob_root

        def in_scope(uri: str) -> bool:
            match = _BLOB_URI.fullmatch(uri)
            return namespace is None or bool(match and match.group(1) == namespace)

        def iter_blobs():
            # No globbing by digest, no symlink traversal, and no foreign
            # namespace enumeration for remote callers.
            dirs = [root / namespace] if namespace else root.iterdir()
            for directory in dirs:
                if directory.is_symlink() or not directory.is_dir() or not _NAMESPACE.fullmatch(directory.name):
                    continue
                for path in directory.iterdir():
                    if not path.is_symlink() and path.is_file() and _DIGEST.fullmatch(path.name):
                        yield path

        def collect_protected(current_iso: str) -> tuple[set[str], set[str], list[str]]:
            assert self.metadata_conn is not None
            uris: set[str] = set()
            digests: set[str] = set()
            expired: list[str] = []
            rows = self.metadata_conn.execute(
                "SELECT artifact_uri, status, expires_at FROM artifact_lifecycle"
            ).fetchall()
            for row in rows:
                uri, status, expires = row[0], row[1], row[2]
                if status in ("exported", "publishing") and expires is not None and expires <= current_iso:
                    if in_scope(uri):
                        expired.append(uri)
                else:
                    uris.add(uri)

            if force_unreferenced:
                for query in _REFERENCE_QUERIES:
                    for row in self.metadata_conn.execute(query).fetchall():
                        _collect_references(json.loads(row[0]), uris, digests)
                # Insight details are free text, not a JSON persistence contract.
                # Preserve any explicit artifact URI without parsing prose as JSON.
                for row in self.metadata_conn.execute(
                    "SELECT details FROM agent_insights WHERE details IS NOT NULL"
                ).fetchall():
                    uris.update(m.group(0) for m in _BLOB_URI.finditer(row[0]))
            return uris, digests, expired

        if self.metadata_conn is not None:
            try:
                protected_uris, protected_digests, expired_uris = collect_protected(now_iso)
                if force_unreferenced:
                    for path in iter_blobs():
                        uri = f"blob://{path.parent.name}/{path.name}"
                        if uri not in protected_uris and path.name not in protected_digests:
                            stat = path.stat()
                            if stat.st_mtime <= cutoff_epoch:
                                candidates.append((path, stat.st_size))
            except Exception:
                # An incomplete reference inventory cannot prove an orphan.
                candidates.clear()
                expired_uris.clear()
                errors.append("Artifact reference inventory unavailable; deletion blocked")

        if not dry_run and not errors:
            if self.metadata_conn is not None and candidates:
                try:
                    recheck_uris, recheck_digests, _ = collect_protected(datetime.now(UTC).isoformat())
                    candidates = [
                        (path, size)
                        for path, size in candidates
                        if f"blob://{path.parent.name}/{path.name}" not in recheck_uris
                        and path.name not in recheck_digests
                    ]
                except Exception:
                    candidates.clear()
                    errors.append("Artifact reference recheck failed; deletion blocked")

            for path, size in candidates:
                try:
                    path.unlink()
                    deleted_count += 1
                    freed_bytes += size
                except FileNotFoundError:
                    # Another concurrent collector already removed this orphan.
                    continue
                except OSError:
                    errors.append("An eligible artifact could not be removed")
            if self.metadata_conn is not None and not errors:
                try:
                    for uri in expired_uris:
                        # Expiration removes the lease, not a newly referenced blob.
                        self.metadata_conn.execute(
                            "DELETE FROM artifact_lifecycle WHERE artifact_uri = ? "
                            "AND status IN ('exported', 'publishing') AND expires_at <= ?",
                            (uri, now_iso),
                        )
                    self.metadata_conn.commit()
                except Exception:
                    errors.append("Expired export lease cleanup failed")

        remaining = list(iter_blobs())
        total_remaining_bytes = sum(path.stat().st_size for path in remaining)
        eligible_bytes = sum(size for _, size in candidates)
        return {
            "dry_run": dry_run,
            "older_than_hours": older_than_hours,
            "candidate_files_count": len(candidates),
            "eligible_bytes": eligible_bytes,
            "eligible_mb": round(eligible_bytes / (1024 * 1024), 2),
            "deleted_files_count": deleted_count,
            "freed_bytes": freed_bytes,
            "freed_mb": round(freed_bytes / (1024 * 1024), 2),
            "remaining_blobs_count": len(remaining),
            "remaining_storage_mb": round(total_remaining_bytes / (1024 * 1024), 2),
            "cleaned_paths": [str(path.relative_to(root)) for path, _ in candidates[:50]],
            "errors": errors,
            "scratch_cleanup": "disabled; shared scratch is not safe to sweep",
        }
