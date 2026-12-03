"""Datasets MCP tools."""

from __future__ import annotations

import asyncio
import base64
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Annotated, Any

from pydantic import Field

from marketing_mcp.app import Application
from marketing_mcp.error_boundary import mcp_error_boundary
from marketing_mcp.errors import DomainError
from marketing_mcp.jobs.operation_guard import (
    ConcurrencyCancellationGuard,
    canonical_operation_identity,
)
from marketing_mcp.mcp.envelope import env
from marketing_mcp.mcp.serialization import DEFAULT_MAX_ANSWER_CHARS, compact_json_dumps
from marketing_mcp.security import safe_ingest_path
from marketing_mcp.security.ownership import authorize_dataset
from marketing_mcp.security.policy import require_scope, scopes_for_tool


def _compact_contract_entry(entry: Any) -> Any:
    if not isinstance(entry, dict):
        return entry
    return {
        k: entry[k]
        for k in ("column", "role", "semantic_type", "currency", "confidence")
        if k in entry
    }


def _bound_inspect_payload(payload: dict[str, Any], *, dataset_id: str, budget: int) -> dict[str, Any]:
    """Progressively bound wide dataset inspection payloads under max_answer_chars."""
    summary = payload.get("summary")
    evidence = payload.get("evidence")
    if not isinstance(summary, dict) or not isinstance(evidence, dict):
        return payload

    omitted: list[str] = []
    for key in ("semantic_contract", "transformation_plan", "clarification_requests"):
        if key in evidence and summary.get(key) == evidence[key]:
            summary.pop(key)

    if len(compact_json_dumps(payload)) <= budget:
        return payload

    sc = evidence.get("semantic_contract")
    total_columns = len(sc["columns"]) if isinstance(sc, dict) and isinstance(sc.get("columns"), dict) else None
    if isinstance(sc, dict):
        if isinstance(sc.get("columns"), dict):
            sc["columns"] = {k: _compact_contract_entry(v) for k, v in sc["columns"].items()}
            omitted.append("semantic_contract.columns[*].metadata")
        for list_key in ("channels", "controls", "dimensions"):
            if isinstance(sc.get(list_key), list):
                sc[list_key] = [_compact_contract_entry(item) for item in sc[list_key]]
                omitted.append(f"semantic_contract.{list_key}[*].metadata")

    evidence["omission_metadata"] = {
        "reason": "max_answer_chars_budget",
        "total_columns": total_columns,
        "omitted_fields": omitted,
        "full_dataset_resource": f"marketing://datasets/{dataset_id}",
    }

    if len(compact_json_dumps(payload)) <= budget:
        return payload

    if isinstance(sc, dict):
        for drop_key in ("columns", "channels", "controls", "issues"):
            if drop_key in sc:
                sc.pop(drop_key, None)
                omitted.append(f"semantic_contract.{drop_key}")
            if len(compact_json_dumps(payload)) <= budget:
                return payload

    for ev_key in ("transformation_plan", "clarification_requests", "semantic_contract"):
        if ev_key in evidence:
            evidence.pop(ev_key, None)
            omitted.append(ev_key)
        if len(compact_json_dumps(payload)) <= budget:
            return payload

    # Under very small caps, keep error/warning findings and truncate list previews in summary.
    warnings = payload.get("warnings")
    if isinstance(warnings, list):
        critical = [w for w in warnings if isinstance(w, dict) and w.get("severity") in ("error", "warning")]
        payload["warnings"] = critical[:20]
        if len(critical) > 20 or len(warnings) > len(payload["warnings"]):
            omitted.append("warnings[20:]")
    for list_key in ("possible_channels", "possible_controls", "issues"):
        if isinstance(summary.get(list_key), list) and len(summary[list_key]) > 25:
            summary[f"{list_key}_total"] = len(summary[list_key])
            summary[list_key] = summary[list_key][:25]
            omitted.append(f"summary.{list_key}[25:]")
        if len(compact_json_dumps(payload)) <= budget:
            return payload
    return payload


def register_datasets_tools(mcp, app: Application, context_provider: Any = None) -> None:
    from marketing_mcp.mcp.context import stdio_context_provider

    resolve_context = context_provider or stdio_context_provider

    @mcp.tool(
        name="register_dataset",
        description=(
            "Register a marketing dataset for MMM or CLV analysis and return a stable dataset reference. "
            "For chat sessions (Claude.ai, web clients), pass raw CSV text directly in 'content' with 'filename'. "
            "Supports binary/parquet in 'content_base64', remote download in 'url', or server paths in 'path'."
        ),
    )
    @mcp_error_boundary(operation="register_dataset", component="DatasetService", stage="ingestion")
    async def register_dataset(
        content: Annotated[
            str | None,
            Field(
                default=None,
                description="Direct CSV or tabular plain-text data. Recommended for Claude.ai, ChatGPT, and remote sessions.",
            ),
        ] = None,
        filename: Annotated[
            str | None,
            Field(
                default=None,
                description="Optional filename (e.g. 'campaigns.csv') to preserve file format and extension metadata.",
            ),
        ] = None,
        content_base64: Annotated[
            str | None,
            Field(
                default=None,
                description="Base64-encoded file bytes for binary, gzipped, or parquet datasets.",
            ),
        ] = None,
        url: Annotated[
            str | None,
            Field(
                default=None,
                description="Publicly accessible HTTP or HTTPS URL to download and ingest the dataset from.",
            ),
        ] = None,
        path: Annotated[
            str | None,
            Field(
                default=None,
                description="Path to a file on the server filesystem (server-side only; client sandbox paths are rejected).",
            ),
        ] = None,
    ):
        try:
            principal = resolve_context().principal
            require_scope(principal, scopes_for_tool("register_dataset")[0])

            # 1. Direct CSV text content
            if content is not None:
                raw = content.encode("utf-8")
                ext = (Path(filename).suffix.lower() if filename else ".csv") or ".csv"
                r = app.datasets.register_bytes(
                    raw, format=ext.lstrip("."), filename=filename, principal=principal
                )
                return env(
                    summary=r.model_dump(),
                    provenance={"fingerprint": r.fingerprint},
                    next_actions=["inspect_dataset", "validate_dataset"],
                )

            # 2. Base64-encoded bytes (Strict validation)
            if content_base64 is not None:
                try:
                    raw = base64.b64decode(content_base64, validate=True)
                    if not raw and content_base64.strip():
                        raise ValueError("Base64 content decoded to empty bytes")
                except Exception as exc:
                    raise DomainError(
                        "INVALID_BASE64",
                        f"Failed to decode base64 content: {exc}",
                        evidence={"details": str(exc)},
                        next_action="Provide valid base64-encoded file bytes",
                    ) from exc
                ext = (Path(filename).suffix.lower() if filename else ".csv") or ".csv"
                r = app.datasets.register_bytes(
                    raw, format=ext.lstrip("."), filename=filename, principal=principal
                )
                return env(
                    summary=r.model_dump(),
                    provenance={"fingerprint": r.fingerprint},
                    next_actions=["inspect_dataset", "validate_dataset"],
                )

            # 3. HTTP / HTTPS URL download with SSRF protection & streaming byte caps
            target_url = url or (
                path if (path and (path.startswith("http://") or path.startswith("https://"))) else None
            )
            if target_url is not None:
                max_allowed_bytes = app.settings.max_dataset_mb * 1024 * 1024
                from marketing_mcp.security.remote_fetch import safe_fetch_remote_dataset

                raw, content_type = safe_fetch_remote_dataset(
                    target_url,
                    max_bytes=max_allowed_bytes,
                )
                ct = (content_type or "").lower().split(";")[0].strip()
                if ct in {"text/html", "application/xhtml+xml", "application/json", "application/xml", "text/xml"}:
                    raise DomainError(
                        "INVALID_REMOTE_DATASET",
                        f"Remote URL returned Content-Type '{content_type}' instead of a tabular CSV or Parquet dataset",
                        evidence={"url": target_url, "content_type": content_type},
                        next_action="Provide a direct URL to a valid CSV or Parquet file",
                    )
                parsed_path = urllib.parse.urlparse(target_url).path
                ext = (
                    Path(parsed_path).suffix.lower()
                    or (Path(filename).suffix.lower() if filename else ".csv")
                    or ".csv"
                )
                fn = filename or Path(parsed_path).name or "downloaded_dataset.csv"
                r = app.datasets.register_bytes(
                    raw, format=ext.lstrip("."), filename=fn, principal=principal
                )
                return env(
                    summary=r.model_dump(),
                    provenance={"fingerprint": r.fingerprint},
                    next_actions=["inspect_dataset", "validate_dataset"],
                )

            # 4. Server filesystem path (local stdio only; remote clients cannot read shared server inbox)
            if path is not None:
                if principal is not None and principal.auth_type != "stdio":
                    raise DomainError(
                        "AUTH_FORBIDDEN",
                        "Server filesystem path ingestion is restricted to local stdio sessions",
                        next_action="Pass dataset content via 'content', 'content_base64', or a public HTTP(S) 'url'.",
                    )
                source = safe_ingest_path(
                    Path(path), app.settings.ingest_dir, app.settings.max_dataset_mb * 1024 * 1024
                )
                r = app.datasets.register_file(source, principal=principal)
                return env(
                    summary=r.model_dump(),
                    provenance={"fingerprint": r.fingerprint},
                    next_actions=["inspect_dataset", "validate_dataset"],
                )

            # 5. Missing all parameters
            raise DomainError(
                "MISSING_INPUT",
                "register_dataset requires at least one of 'content', 'content_base64', 'url', or 'path'",
                evidence=None,
                next_action="Pass CSV text in 'content', base64 data in 'content_base64', or a download URL in 'url'",
            )
        except DomainError as e:
            return e.to_dict()

    @mcp.tool(
        name="list_datasets",
        description="List datasets in the active tenant; trusted local stdio can also list server inbox files.",
    )
    @mcp_error_boundary(operation="list_datasets", component="DatasetService", stage="discovery")
    async def list_datasets():
        try:
            principal = resolve_context().principal
            require_scope(principal, scopes_for_tool("list_datasets")[0])
            # Tenant administration is not server-global authority.
            is_stdio = principal is not None and principal.auth_type == "stdio"
            registered = app.datasets.list(principal=principal)

            inbox_files = []
            if is_stdio:
                if app.settings.ingest_dir.exists():
                    for f in sorted(app.settings.ingest_dir.iterdir()):
                        if f.is_file() and f.suffix.lower() in {".csv", ".parquet"}:
                            inbox_files.append({"name": f.name, "size_bytes": f.stat().st_size})

            return env(
                summary={
                    "total_registered": len(registered),
                    "total_inbox_files": len(inbox_files),
                },
                evidence={
                    "registered_datasets": [
                        {
                            "dataset_id": d.get("dataset_id"),
                            "rows": d.get("rows"),
                            "format": d.get("format"),
                            "created_at": d.get("created_at"),
                            "fingerprint": str(d.get("fingerprint"))[:12] if d.get("fingerprint") is not None else None,
                        }
                        for d in registered
                    ],
                    "inbox_files": inbox_files,
                },
                next_actions=["inspect_dataset", "validate_dataset", "register_dataset"],
            )
        except DomainError as e:
            return e.to_dict()

    @mcp.tool(
        name="inspect_dataset",
        description=(
            "Inspect a registered dataset before MMM configuration. "
            "Returns candidate targets, channels, controls, frequency, and data issues."
        ),
    )
    @mcp_error_boundary(operation="inspect_dataset", component="DatasetService", stage="inspection")
    async def inspect_dataset(
        dataset_id: str,
        user_overrides: Annotated[
            dict[str, Any] | None,
            Field(
                default=None,
                description="Optional user semantic overrides (e.g. target_column, channels, roles)",
            ),
        ] = None,
    ):
        try:
            principal = resolve_context().principal
            require_scope(principal, scopes_for_tool("inspect_dataset")[0])
            t_id = principal.tenant_id if principal and principal.auth_type != "stdio" else None
            dataset = app.metadata.get_dataset(dataset_id, tenant_id=t_id)
            if not dataset:
                raise DomainError("DATASET_NOT_FOUND", f"Dataset '{dataset_id}' was not found")
            authorize_dataset(principal, dataset, action="read")

            r = app.datasets.inspect(dataset_id, principal=principal, user_overrides=user_overrides)
            evidence: dict[str, Any] = {}
            if r.semantic_contract:
                evidence["semantic_contract"] = r.semantic_contract
            if r.transformation_plan:
                evidence["transformation_plan"] = r.transformation_plan
            if r.clarification_requests:
                evidence["clarification_requests"] = r.clarification_requests

            payload = env(
                summary=r.model_dump(exclude=set(evidence.keys())),
                evidence=evidence,
                warnings=[x.model_dump() for x in r.issues],
                next_actions=["validate_dataset"] if r.mmm_candidate else ["register_dataset"],
            )
            inventory = getattr(mcp, "tool_inventory", None)
            budget = inventory.config.max_answer_chars if inventory is not None else DEFAULT_MAX_ANSWER_CHARS
            if budget > 0 and len(compact_json_dumps(payload)) > budget:
                payload = _bound_inspect_payload(payload, dataset_id=dataset_id, budget=budget)
            return payload
        except DomainError as e:
            return e.to_dict()

    @mcp.tool(
        name="validate_dataset",
        description=(
            "Run MMM-specific data quality, panel-shape, and identifiability checks. "
            "This must pass before fitting."
        ),
    )
    @mcp_error_boundary(operation="validate_dataset", component="DatasetService", stage="validation")
    async def validate_dataset(
        dataset_id: str,
        date_column: str,
        target_column: str,
        channel_columns: list[str],
        control_columns: list[str] | None = None,
        dims: list[str] | None = None,
        user_overrides: Annotated[
            dict[str, Any] | None,
            Field(
                default=None,
                description="Optional user overrides for semantic interpretation",
            ),
        ] = None,
    ):
        try:
            principal = resolve_context().principal
            require_scope(principal, scopes_for_tool("validate_dataset")[0])
            t_id = principal.tenant_id if principal and principal.auth_type != "stdio" else None
            dataset = app.metadata.get_dataset(dataset_id, tenant_id=t_id)
            if not dataset:
                raise DomainError("DATASET_NOT_FOUND", f"Dataset '{dataset_id}' was not found")
            authorize_dataset(principal, dataset, action="read")

            r = app.datasets.validate(
                dataset_id,
                date_column,
                target_column,
                channel_columns,
                control_columns or [],
                dims=dims,
                principal=principal,
                user_overrides=user_overrides,
            )
            summary = {"dataset_id": dataset_id, "valid_for_modeling": r.valid_for_modeling}
            evidence: dict[str, Any] = {"findings": [f.model_dump() for f in r.findings]}
            if r.temporal_summary:
                summary.update(r.temporal_summary)
                evidence["temporal_summary"] = r.temporal_summary
            if r.modeling_contract:
                evidence["modeling_contract"] = r.modeling_contract

            return env(
                summary=summary,
                evidence=evidence,
                next_actions=["fit_mmm"] if r.valid_for_modeling else ["register_dataset"],
            )
        except DomainError as e:
            return e.to_dict()

    @mcp.tool(
        name="transform_ad_export",
        description=(
            "Transform raw long-form advertising exports (e.g. from Google Ads, Meta Ads, LinkedIn) "
            "into a clean, wide-format modeling dataset. Pivots channel spend, enforces ratio non-summation "
            "invariants (CTR, CPA, ROAS recomputed from numerators/denominators), ensures calendar continuity, "
            "and generates cryptographic provenance with financial reconciliation."
        ),
    )
    @mcp_error_boundary(operation="transform_ad_export", component="DatasetService", stage="transformation")
    async def transform_ad_export(
        dataset_id: str,
        date_column: str,
        channel_column: str,
        spend_column: str,
        target_columns: list[str],
        dimension_columns: list[str] | None = None,
        frequency: str = "D",
        channel_aliases: dict[str, str] | None = None,
        merge_normalized_aliases: bool = False,
    ):
        try:
            principal = resolve_context().principal
            require_scope(principal, scopes_for_tool("transform_ad_export")[0])
            t_id = principal.tenant_id if principal and principal.auth_type != "stdio" else None
            dataset = app.metadata.get_dataset(dataset_id, tenant_id=t_id)
            if not dataset:
                raise DomainError("DATASET_NOT_FOUND", f"Dataset '{dataset_id}' was not found")
            authorize_dataset(principal, dataset, action="read")

            guard = getattr(app, "operation_guard", None)
            if isinstance(guard, ConcurrencyCancellationGuard):
                registered, provenance, plan = await guard.run_tracked_executor(
                    "transform_ad_export",
                    lambda cancel_ev: app.datasets.transform_long_form(
                        dataset_id=dataset_id,
                        date_column=date_column,
                        channel_column=channel_column,
                        spend_column=spend_column,
                        target_columns=target_columns,
                        dimension_columns=dimension_columns,
                        frequency=frequency,
                        channel_aliases=channel_aliases,
                        merge_normalized_aliases=merge_normalized_aliases,
                        principal=principal,
                        cancel_event=cancel_ev,
                    ),
                    principal=principal,
                    details={"dataset_id": dataset_id},
                    identity_key=canonical_operation_identity(
                        "transform_ad_export",
                        principal,
                        {
                            "dataset_id": dataset_id,
                            "date_column": date_column,
                            "channel_column": channel_column,
                            "spend_column": spend_column,
                            "target_columns": target_columns,
                            "dimension_columns": dimension_columns,
                            "frequency": frequency,
                        },
                    ),
                )
            else:
                loop = asyncio.get_running_loop()
                registered, provenance, plan = await loop.run_in_executor(
                    None,
                    lambda: app.datasets.transform_long_form(
                        dataset_id=dataset_id,
                        date_column=date_column,
                        channel_column=channel_column,
                        spend_column=spend_column,
                        target_columns=target_columns,
                        dimension_columns=dimension_columns,
                        frequency=frequency,
                        channel_aliases=channel_aliases,
                        merge_normalized_aliases=merge_normalized_aliases,
                        principal=principal,
                    ),
                )

            from dataclasses import asdict

            summary = {
                "transformed_dataset_id": registered.dataset_id,
                "input_dataset_id": dataset_id,
                "rows": registered.rows,
                "format": registered.format,
                "spend_reconciled": provenance.spend_reconciled,
                "spend_delta": provenance.spend_delta,
                "calendar_frequency": plan.frequency,
                "inserted_periods": provenance.inserted_periods,
            }
            evidence = {
                "provenance": asdict(provenance),
                "transformation_plan": asdict(plan),
            }
            warnings = list(provenance.warnings or [])
            if not provenance.spend_reconciled:
                warnings.append(
                    f"Spend reconciliation discrepancy: input spend={provenance.spend_before:.2f} vs output spend={provenance.spend_after:.2f}"
                )

            return env(
                summary=summary,
                evidence=evidence,
                warnings=warnings,
                next_actions=["inspect_dataset", "validate_dataset"],
            )
        except DomainError as e:
            return e.to_dict()
