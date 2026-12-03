"""Tenant-scoped compact handle ledger for visualization specs.

Stores encoded ``DashboardSpec`` tokens in append-only JSONL files partitioned
by ``(owner, tenant_id)`` so agents can reference ``viz:1`` instead of repeating
multi-kilobyte specs in LLM context.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from marketing_mcp.errors import DomainError
from marketing_mcp.storage.artifacts import LocalArtifactStore
from marketing_mcp.viz.spec import (
    DashboardSpec,
    InteractionState,
    decode_spec,
    encode_spec,
)

_HANDLE_PATTERN = re.compile(r"^viz:([1-9][0-9]*)$")


@dataclass(frozen=True)
class VizHandleEntry:
    """One persisted visualization spec handle."""

    handle: str
    seq: int
    created_at: str
    actor: str
    note: str
    encoded_spec: str
    revision: int


def parse_viz_handle(handle: str) -> int:
    """Parse ``viz:<n>`` into its positive integer sequence number."""
    match = _HANDLE_PATTERN.match(handle.strip())
    if not match:
        raise DomainError(
            "INPUT_INVALID",
            f"Invalid visualization handle {handle!r}; expected 'viz:<n>'",
        )
    return int(match.group(1))


class VizHandleStore:
    """Tenant-isolated JSONL handle store under ``root/viz_handles``."""

    def __init__(self, root: Path):
        self.root = Path(root) / "viz_handles"
        self.root.mkdir(parents=True, exist_ok=True)

    def _ledger_path(self, *, owner: str, tenant_id: str | None) -> Path:
        namespace = LocalArtifactStore._namespace(owner, tenant_id)
        return self.root / f"{namespace}.jsonl"

    def _read_entries(self, path: Path) -> list[VizHandleEntry]:
        if not path.is_file():
            return []
        entries: list[VizHandleEntry] = []
        for idx, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            stripped = line.strip()
            if not stripped:
                continue
            try:
                raw = json.loads(stripped)
            except json.JSONDecodeError as exc:
                raise DomainError(
                    "INTERNAL_ERROR",
                    f"Corrupted viz handle ledger at line {idx}",
                ) from exc
            entries.append(
                VizHandleEntry(
                    handle=str(raw["handle"]),
                    seq=int(raw["seq"]),
                    created_at=str(raw["created_at"]),
                    actor=str(raw.get("actor", "agent")),
                    note=str(raw.get("note", "")),
                    encoded_spec=str(raw["encoded_spec"]),
                    revision=int(raw.get("revision", 0)),
                )
            )
        return entries

    def add(
        self,
        spec: DashboardSpec,
        *,
        owner: str,
        tenant_id: str | None,
        note: str = "",
        actor: str = "agent",
    ) -> VizHandleEntry:
        """Persist ``spec`` under the caller's namespace and return its compact handle."""
        path = self._ledger_path(owner=owner, tenant_id=tenant_id)
        existing = self._read_entries(path)
        seq = (existing[-1].seq + 1) if existing else 1
        handle = f"viz:{seq}"
        encoded = encode_spec(spec)
        entry = VizHandleEntry(
            handle=handle,
            seq=seq,
            created_at=datetime.now(UTC).isoformat(),
            actor=actor,
            note=note,
            encoded_spec=encoded,
            revision=spec.state.revision,
        )
        record = {
            "handle": entry.handle,
            "seq": entry.seq,
            "created_at": entry.created_at,
            "actor": entry.actor,
            "note": entry.note,
            "encoded_spec": entry.encoded_spec,
            "revision": entry.revision,
        }
        with path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, separators=(",", ":"), ensure_ascii=False) + "\n")
        return entry

    def get(
        self,
        handle: str,
        *,
        owner: str,
        tenant_id: str | None,
    ) -> VizHandleEntry:
        """Retrieve ``handle`` from the caller's namespace, or raise NOT_FOUND."""
        seq = parse_viz_handle(handle)
        path = self._ledger_path(owner=owner, tenant_id=tenant_id)
        for entry in self._read_entries(path):
            if entry.seq == seq:
                return entry
        raise DomainError(
            "ARTIFACT_NOT_FOUND",
            f"Visualization handle {handle!r} was not found for this caller",
        )

    def decode(
        self,
        handle: str,
        *,
        owner: str,
        tenant_id: str | None,
    ) -> tuple[VizHandleEntry, DashboardSpec]:
        """Fetch and decode the ``DashboardSpec`` for ``handle``."""
        entry = self.get(handle, owner=owner, tenant_id=tenant_id)
        spec = decode_spec(entry.encoded_spec)
        return entry, spec

    def update_interaction(
        self,
        handle: str,
        state: InteractionState,
        *,
        owner: str,
        tenant_id: str | None,
        note: str = "",
        actor: str = "human",
    ) -> VizHandleEntry:
        """Record a new handle carrying updated ``InteractionState`` and bumped revision."""
        _, base_spec = self.decode(handle, owner=owner, tenant_id=tenant_id)
        next_revision = max(state.revision, base_spec.state.revision + 1)
        updated_state = state.model_copy(update={"revision": next_revision})
        updated_spec = DashboardSpec.model_validate(
            {
                **base_spec.model_dump(mode="json"),
                "state": updated_state.model_dump(mode="json"),
            }
        )
        return self.add(updated_spec, owner=owner, tenant_id=tenant_id, note=note, actor=actor)

    def list_handles(
        self,
        *,
        owner: str,
        tenant_id: str | None,
        limit: int = 20,
    ) -> list[VizHandleEntry]:
        """List recent visualization handles for the caller, newest first."""
        path = self._ledger_path(owner=owner, tenant_id=tenant_id)
        entries = self._read_entries(path)
        if limit <= 0:
            return []
        return list(reversed(entries[-limit:]))
