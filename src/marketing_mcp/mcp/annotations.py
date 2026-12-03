"""Canonical MCP ToolAnnotations registry for all exposed tools."""

from __future__ import annotations

from mcp.types import ToolAnnotations

_READ_ONLY = ToolAnnotations(
    read_only_hint=True,
    destructive_hint=False,
    idempotent_hint=True,
    open_world_hint=False,
)

_IDEMPOTENT_WRITE = ToolAnnotations(
    read_only_hint=False,
    destructive_hint=False,
    idempotent_hint=True,
    open_world_hint=False,
)

_MUTATING_COMPUTE = ToolAnnotations(
    read_only_hint=False,
    destructive_hint=False,
    idempotent_hint=False,
    open_world_hint=False,
)

_OPEN_WORLD_INGEST = ToolAnnotations(
    read_only_hint=False,
    destructive_hint=False,
    idempotent_hint=False,
    open_world_hint=True,
)

_DESTRUCTIVE_CLEANUP = ToolAnnotations(
    read_only_hint=False,
    destructive_hint=True,
    idempotent_hint=True,
    open_world_hint=False,
)

TOOL_ANNOTATIONS: dict[str, ToolAnnotations] = {
    # Datasets
    "register_dataset": _OPEN_WORLD_INGEST,
    "list_datasets": _READ_ONLY,
    "inspect_dataset": _READ_ONLY,
    "validate_dataset": _READ_ONLY,
    "transform_ad_export": _IDEMPOTENT_WRITE,
    # MMM Modeling & Diagnostics
    "fit_mmm": _MUTATING_COMPUTE,
    "get_model_status": _READ_ONLY,
    "diagnose_mmm": _READ_ONLY,
    "get_channel_contributions": _READ_ONLY,
    "get_incremental_roas": _READ_ONLY,
    "get_response_curves": _READ_ONLY,
    "cross_validate_mmm": _IDEMPOTENT_WRITE,
    "evaluate_prior_sensitivity": _IDEMPOTENT_WRITE,
    "calibrate_mmm": _IDEMPOTENT_WRITE,
    "compare_models": _READ_ONLY,
    "select_best_model": _READ_ONLY,
    "archive_model": _IDEMPOTENT_WRITE,
    "fit_bass_model": _MUTATING_COMPUTE,
    "analyze_interrupted_time_series": _MUTATING_COMPUTE,
    "get_posterior_plots": _READ_ONLY,
    "create_viz_spec": _MUTATING_COMPUTE,
    # The optional record_state mode persists a new revision.
    "query_viz_spec": _MUTATING_COMPUTE,
    "read_viz_state": _READ_ONLY,
    # Decisions
    "simulate_budget": _READ_ONLY,
    "optimize_budget": _READ_ONLY,
    "optimize_flighting": _READ_ONLY,
    "predict_mmm": _READ_ONLY,
    "predict_bass_adoption": _READ_ONLY,
    "recommend_next_measurement": _READ_ONLY,
    # CLV
    "fit_clv_model": _MUTATING_COMPUTE,
    "fit_purchase_model": _MUTATING_COMPUTE,
    "fit_value_model": _MUTATING_COMPUTE,
    "predict_customer_clv": _READ_ONLY,
    "predict_expected_purchases": _READ_ONLY,
    "predict_expected_spend": _READ_ONLY,
    "predict_probability_alive": _READ_ONLY,
    "estimate_customer_lifetime_value": _READ_ONLY,
    "get_churn_risk_cohorts": _READ_ONLY,
    # Async Jobs & Resilience
    "submit_fit_mmm_job": _IDEMPOTENT_WRITE,
    "submit_cross_validate_mmm_job": _IDEMPOTENT_WRITE,
    "submit_prior_sensitivity_job": _IDEMPOTENT_WRITE,
    "submit_budget_optimization_job": _IDEMPOTENT_WRITE,
    "submit_flighting_optimization_job": _IDEMPOTENT_WRITE,
    "submit_transform_ad_export_job": _IDEMPOTENT_WRITE,
    "get_job_status": _READ_ONLY,
    "list_jobs": _READ_ONLY,
    "cancel_job": _IDEMPOTENT_WRITE,
    "poll_job_progress": _READ_ONLY,
    "recover_execution_state": _READ_ONLY,
    "resume_job": _IDEMPOTENT_WRITE,
    # Artifacts & Storage
    "export_artifact_to_sandbox": _READ_ONLY,
    "cleanup_server_storage": _DESTRUCTIVE_CLEANUP,
    # Insights
    "record_agent_insight": _MUTATING_COMPUTE,
    "get_agent_insights": _READ_ONLY,
    # Skills
    "list_agentic_skills": _READ_ONLY,
    "get_skill_guidance": _READ_ONLY,
    "get_skill_workflow_map": _READ_ONLY,
    "discover_tools": _READ_ONLY,
    "get_server_instructions": _READ_ONLY,
    "get_server_config": _READ_ONLY,
}


def get_tool_annotations(tool_name: str | None) -> ToolAnnotations | None:
    """Return canonical ``ToolAnnotations`` for ``tool_name``, if registered."""
    if not tool_name:
        return None
    return TOOL_ANNOTATIONS.get(tool_name)


__all__ = [
    "TOOL_ANNOTATIONS",
    "get_tool_annotations",
]
