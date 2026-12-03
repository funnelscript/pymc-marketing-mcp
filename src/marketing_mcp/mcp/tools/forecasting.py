"""Forecasting and causal impact MCP tools (Bass diffusion and MVITS)."""

from __future__ import annotations

from typing import Any

from marketing_mcp.app import Application
from marketing_mcp.error_boundary import mcp_error_boundary
from marketing_mcp.errors import DomainError
from marketing_mcp.mcp.envelope import env
from marketing_mcp.schemas.models import (
    AnalyzeITSInput,
    FitBassModelInput,
    PredictBassAdoptionInput,
)
from marketing_mcp.security.ownership import authorize_dataset, authorize_model
from marketing_mcp.security.policy import require_scope, scopes_for_tool


def register_forecasting_tools(mcp, app: Application, context_provider: Any = None) -> None:
    from marketing_mcp.mcp.context import stdio_context_provider

    resolve_context = context_provider or stdio_context_provider

    @mcp.tool(
        name="fit_bass_model",
        description=(
            "Fit a Bayesian Bass diffusion model on product adoption/sales counts over time "
            "to estimate innovation (p), imitation (q), market potential (m), and peak adoption."
        ),
    )
    @mcp_error_boundary("fit_bass_model", "modeling", "training")
    async def fit_bass_model(config: FitBassModelInput):
        principal = resolve_context().principal
        require_scope(principal, scopes_for_tool("fit_bass_model")[0])
        dataset = app.metadata.get_dataset(config.dataset_id)
        if not dataset:
            raise DomainError("DATASET_NOT_FOUND", f"Dataset '{config.dataset_id}' was not found")
        authorize_dataset(principal, dataset, action="read")

        r = app.forecasting.fit_bass(config)
        return env(
            summary=r,
            warnings=r.get("warnings", []),
            provenance=r.get("provenance", {}),
            next_actions=["predict_bass_adoption"],
        )

    @mcp.tool(
        name="predict_bass_adoption",
        description=(
            "Forecast incremental and cumulative product adoption over a future horizon "
            "from a fitted Bass diffusion model."
        ),
    )
    @mcp_error_boundary("predict_bass_adoption", "decisions", "inference")
    async def predict_bass_adoption(config: PredictBassAdoptionInput):
        principal = resolve_context().principal
        require_scope(principal, scopes_for_tool("predict_bass_adoption")[0])
        model_rec = app.metadata.get_model(config.model_id)
        if not model_rec:
            raise DomainError("MODEL_NOT_FOUND", f"Model '{config.model_id}' was not found")
        authorize_model(principal, model_rec, action="read")

        r = app.forecasting.predict_bass(config)
        return env(
            summary={
                "model_id": r["model_id"],
                "horizon_periods": r["horizon_periods"],
                "hdi_prob": r["hdi_prob"],
                "cumulative_baseline": r.get("cumulative_baseline"),
                "observed_total": r.get("observed_total"),
            },
            evidence={"periods": r["periods"]},
            warnings=r.get("warnings", []),
            provenance=r.get("provenance", {}),
        )

    @mcp.tool(
        name="analyze_interrupted_time_series",
        description=(
            "Estimate Bayesian Multivariate Interrupted Time Series (MVITS) causal impact "
            "and counterfactuals for a product launch, campaign, or pricing intervention."
        ),
    )
    @mcp_error_boundary("analyze_interrupted_time_series", "modeling", "training")
    async def analyze_interrupted_time_series(config: AnalyzeITSInput):
        principal = resolve_context().principal
        require_scope(principal, scopes_for_tool("analyze_interrupted_time_series")[0])
        dataset = app.metadata.get_dataset(config.dataset_id)
        if not dataset:
            raise DomainError("DATASET_NOT_FOUND", f"Dataset '{config.dataset_id}' was not found")
        authorize_dataset(principal, dataset, action="read")

        r = app.forecasting.analyze_its(config)
        return env(
            summary={
                "model_id": r["model_id"],
                "intervention_date": r["intervention_date"],
                "pre_periods": r["pre_periods"],
                "post_periods": r["post_periods"],
                "cumulative_causal_impact": r["cumulative_causal_impact"],
                "mean_period_causal_impact": r["mean_period_causal_impact"],
            },
            provenance=r.get("provenance", {}),
        )
