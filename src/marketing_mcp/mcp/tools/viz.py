"""MCP tools for the declarative visualization & co-exploration spec language."""

from __future__ import annotations

from typing import Any

from marketing_mcp.app import Application
from marketing_mcp.error_boundary import mcp_error_boundary
from marketing_mcp.errors import DomainError
from marketing_mcp.mcp.envelope import env
from marketing_mcp.security.policy import require_scope, scopes_for_tool
from marketing_mcp.viz.spec import (
    DashboardSpec,
    InteractionState,
    decode_spec,
    encode_spec,
)


def _caller_identity(principal: Any) -> tuple[str, str | None]:
    owner = principal.subject if principal else "local"
    tenant_id = principal.tenant_id if principal and principal.auth_type != "stdio" else None
    return owner, tenant_id


def _resolve_spec(
    app: Application,
    *,
    handle: str | None,
    encoded_spec: str | None,
    owner: str,
    tenant_id: str | None,
) -> DashboardSpec:
    if handle:
        _, spec = app.viz_handles.decode(handle, owner=owner, tenant_id=tenant_id)
        return spec
    if encoded_spec:
        try:
            return decode_spec(encoded_spec)
        except ValueError as exc:
            raise DomainError("INPUT_INVALID", f"Invalid encoded_spec: {exc}") from exc
    raise DomainError("INPUT_INVALID", "Provide either 'handle' (e.g. 'viz:1') or 'encoded_spec'")


def register_viz_tools(mcp, app: Application, context_provider: Any = None) -> None:
    from marketing_mcp.mcp.context import stdio_context_provider

    resolve_context = context_provider or stdio_context_provider

    @mcp.tool(
        name="create_viz_spec",
        description=(
            "Create and validate a declarative, renderer-agnostic visualization dashboard spec "
            "referencing registered datasets or fitted MMM models. Persists a compact handle "
            "(e.g. 'viz:1') and returns LTTB-downsampled series and Unicode sparklines."
        ),
    )
    @mcp_error_boundary("create_viz_spec", "viz", "create")
    async def create_viz_spec(
        figures: list[dict[str, Any]],
        layout: dict[str, Any] | None = None,
        state: dict[str, Any] | None = None,
        note: str = "",
        actor: str = "agent",
    ):
        principal = resolve_context().principal
        require_scope(principal, scopes_for_tool("create_viz_spec")[0])
        owner, tenant_id = _caller_identity(principal)

        try:
            spec = DashboardSpec.model_validate(
                {
                    "figures": figures,
                    **({"layout": layout} if layout is not None else {}),
                    **({"state": state} if state is not None else {}),
                }
            )
        except Exception as exc:
            raise DomainError(
                "INPUT_INVALID",
                f"Invalid visualization spec: {exc}",
                next_action="Verify figures, traces, viewport keys, and grid_items",
            ) from exc

        rendered = app.viz.evaluate_dashboard(spec, principal=principal)
        entry = app.viz_handles.add(spec, owner=owner, tenant_id=tenant_id, note=note, actor=actor)
        return env(
            summary={
                "handle": entry.handle,
                "revision": entry.revision,
                "encoded_spec": entry.encoded_spec,
                "rendered": rendered,
            },
            next_actions=["query_viz_spec", "read_viz_state"],
        )

    @mcp.tool(
        name="query_viz_spec",
        description=(
            "Evaluate a visualization spec ('viz:<n>' handle or encoded_spec) with optional "
            "viewport zoom ranges and cross-filter SelectionState predicates. Supports 'update' "
            "and 'overlay' cross-filter modes and optionally records a new handle revision."
        ),
    )
    @mcp_error_boundary("query_viz_spec", "viz", "query")
    async def query_viz_spec(
        handle: str | None = None,
        encoded_spec: str | None = None,
        viewport: dict[str, Any] | None = None,
        selections: list[dict[str, Any]] | None = None,
        cross_filter_mode: str | None = None,
        record_state: bool = False,
        note: str = "",
        actor: str = "agent",
    ):
        principal = resolve_context().principal
        require_scope(principal, scopes_for_tool("query_viz_spec")[0])
        owner, tenant_id = _caller_identity(principal)

        base_spec = _resolve_spec(
            app, handle=handle, encoded_spec=encoded_spec, owner=owner, tenant_id=tenant_id
        )
        state_payload = base_spec.state.model_dump(mode="json")
        if viewport is not None:
            state_payload["viewport"] = viewport
        if selections is not None:
            state_payload["selections"] = selections
        if cross_filter_mode is not None:
            state_payload["cross_filter_mode"] = cross_filter_mode

        try:
            new_state = InteractionState.model_validate(state_payload)
            updated_spec = DashboardSpec.model_validate(
                {
                    **base_spec.model_dump(mode="json"),
                    "state": new_state.model_dump(mode="json"),
                }
            )
        except Exception as exc:
            raise DomainError("INPUT_INVALID", f"Invalid interaction state: {exc}") from exc

        rendered = app.viz.evaluate_dashboard(updated_spec, principal=principal)
        out_handle = handle
        out_encoded = encode_spec(updated_spec)
        if record_state and handle:
            entry = app.viz_handles.update_interaction(
                handle, new_state, owner=owner, tenant_id=tenant_id, note=note, actor=actor
            )
            out_handle = entry.handle
            out_encoded = entry.encoded_spec
            rendered["revision"] = entry.revision

        return env(
            summary={
                "handle": out_handle,
                "encoded_spec": out_encoded,
                "rendered": rendered,
            },
            next_actions=["read_viz_state", "query_viz_spec"],
        )

    @mcp.tool(
        name="read_viz_state",
        description=(
            "Read back the active InteractionState (zoomed viewports, brushed ClauseFilter "
            "predicates, cross_filter_mode, revision) and filtered row counts for a 'viz:<n>' "
            "handle or encoded_spec without transferring raw dataset rows or screenshots."
        ),
    )
    @mcp_error_boundary("read_viz_state", "viz", "read")
    async def read_viz_state(
        handle: str | None = None,
        encoded_spec: str | None = None,
    ):
        principal = resolve_context().principal
        require_scope(principal, scopes_for_tool("read_viz_state")[0])
        owner, tenant_id = _caller_identity(principal)

        spec = _resolve_spec(
            app, handle=handle, encoded_spec=encoded_spec, owner=owner, tenant_id=tenant_id
        )
        state_summary = app.viz.summarize_interaction_slice(spec, principal=principal)
        return env(
            summary={
                "handle": handle,
                "state": state_summary,
            },
            next_actions=["query_viz_spec", "create_viz_spec"],
        )
