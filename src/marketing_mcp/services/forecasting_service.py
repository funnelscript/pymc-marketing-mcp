"""Forecasting & Causal Impact service backed by PyMC-Marketing BassModel and MVITS."""

from __future__ import annotations

import uuid
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

import numpy as np
import pandas as pd

from marketing_mcp.errors import DomainError
from marketing_mcp.repositories.models import ArtifactRef
from marketing_mcp.schemas.models import (
    AnalyzeITSInput,
    FitBassModelInput,
    ModelRecord,
    PredictBassAdoptionInput,
)
from marketing_mcp.storage.artifacts import LocalArtifactStore


def _utc() -> str:
    return datetime.now(UTC).isoformat()


def _summarize_samples(arr: np.ndarray, hdi_prob: float, *, method: str = "mcmc") -> dict[str, Any]:
    flat = np.asarray(arr, dtype=float).ravel()
    if flat.size == 0 or not np.isfinite(flat).all():
        raise DomainError(
            "NON_FINITE_POSTERIOR",
            "Posterior or predictive samples contain missing or non-finite values",
            evidence={"sample_count": int(flat.size)},
        )
    mean_val = float(np.mean(flat))
    median_val = float(np.median(flat))
    if method == "map" or flat.size < 2:
        return {
            "mean": mean_val,
            "median": median_val,
            "hdi_low": None,
            "hdi_high": None,
            "interval_available": False,
            "interval_method": "unavailable_point_estimate_map",
            "effective_sample_count": int(flat.size),
        }
    alpha = (1.0 - hdi_prob) / 2.0
    interval_method = (
        "approximate_advi_equal_tailed_quantile" if method == "advi" else "mcmc_equal_tailed_quantile"
    )
    return {
        "mean": mean_val,
        "median": median_val,
        "hdi_low": float(np.quantile(flat, alpha)),
        "hdi_high": float(np.quantile(flat, 1.0 - alpha)),
        "interval_available": True,
        "interval_method": interval_method,
        "effective_sample_count": int(flat.size),
    }


def _fit_kwargs(method: str, draws: int, tune: int, chains: int, random_seed: int) -> dict[str, Any]:
    kwargs: dict[str, Any] = {
        "method": method,
        "progressbar": False,
        "random_seed": random_seed,
    }
    if method == "mcmc":
        kwargs.update({"draws": draws, "tune": tune, "chains": chains, "mp_ctx": "spawn"})
    return kwargs


def _package_provenance() -> dict[str, str]:
    import pymc
    import pymc_marketing

    return {
        "pymc": getattr(pymc, "__version__", "unknown"),
        "pymc_marketing": getattr(pymc_marketing, "__version__", "unknown"),
    }


class ForecastingService:
    """Orchestrates Bass diffusion adoption models and MVITS causal impact analyses."""

    def __init__(self, metadata, artifacts: LocalArtifactStore, datasets) -> None:
        self.metadata = metadata
        self.artifacts = artifacts
        self.datasets = datasets

    def _save_model_artifact(self, model: Any, model_id: str, owner: str, tenant_id: str | None) -> dict[str, Any]:
        with TemporaryDirectory(prefix="marketing-mcp-fc-") as directory:
            path = Path(directory) / f"{model_id}.nc"
            model.save(str(path))
            ref = self.artifacts.put_file(
                path,
                content_type="application/x-netcdf",
                owner=owner,
                tenant_id=tenant_id,
                acquire_lease=True,
            )
        return asdict(ref)

    def fit_bass(self, config: FitBassModelInput) -> dict[str, Any]:
        from pymc_marketing.bass.model import BassModel

        dataset = self.metadata.get_dataset(config.dataset_id)
        if not dataset:
            raise DomainError("DATASET_NOT_FOUND", f"Dataset '{config.dataset_id}' was not found")

        df = self.datasets.load(config.dataset_id)
        if config.value_col not in df.columns:
            raise DomainError(
                "INVALID_COLUMN",
                f"Column '{config.value_col}' not found in dataset '{config.dataset_id}'",
            )
        if config.time_col:
            if config.time_col not in df.columns:
                raise DomainError(
                    "INVALID_COLUMN",
                    f"Time column '{config.time_col}' not found in dataset '{config.dataset_id}'",
                )
            if df[config.time_col].isna().any():
                raise DomainError(
                    "INVALID_BASS_DATA",
                    f"Time column '{config.time_col}' contains missing values.",
                )
            if df[config.time_col].duplicated().any():
                raise DomainError(
                    "INVALID_BASS_DATA",
                    f"Time column '{config.time_col}' contains duplicate time indices.",
                )
            df = df.sort_values(config.time_col).reset_index(drop=True)

        numeric_vals = pd.to_numeric(df[config.value_col], errors="coerce")
        if numeric_vals.isna().any() or not np.isfinite(numeric_vals).all() or (numeric_vals < 0).any():
            raise DomainError(
                "INVALID_BASS_DATA",
                "Bass diffusion adoption series must be finite, numeric, non-negative, and free of nulls.",
            )
        series = pd.Series(numeric_vals.to_numpy(dtype=float), name=config.value_col)

        bm = BassModel()
        bm.fit(
            series,
            **_fit_kwargs(config.method, config.draws, config.tune, config.chains, config.random_seed),
        )

        posterior = bm.idata.posterior
        params: dict[str, Any] = {}
        for param_name in ("p", "q", "m", "peak"):
            if param_name in posterior:
                params[param_name] = _summarize_samples(
                    posterior[param_name].to_numpy(), 0.90, method=config.method
                )

        observed_total = float(series.sum())
        fit_warnings: list[dict[str, Any]] = []
        m_est = (params.get("m") or {}).get("mean")
        if m_est is not None and float(m_est) < observed_total:
            fit_warnings.append(
                {
                    "code": "MARKET_POTENTIAL_BELOW_OBSERVED",
                    "severity": "warning",
                    "message": (
                        f"Estimated market potential m ({float(m_est):.2f}) is below observed cumulative "
                        f"adoptions ({observed_total:.2f}). Consider method='mcmc' or informative priors."
                    ),
                }
            )

        model_id = f"bass_{uuid.uuid4().hex[:12]}"
        owner = dataset.get("owner") or "local"
        tenant_id = dataset.get("tenant_id")
        artifact_ref = self._save_model_artifact(bm, model_id, owner, tenant_id)
        now = _utc()
        prov = _package_provenance()

        record = ModelRecord(
            model_id=model_id,
            dataset_id=config.dataset_id,
            dataset_fingerprint=dataset.get("fingerprint", ""),
            model_type="bass",
            status="completed",
            artifact_ref=artifact_ref,
            config={
                "value_col": config.value_col,
                "time_col": config.time_col,
                "n_observations": int(len(series)),
                "observed_total": observed_total,
                "method": config.method,
            },
            requested_config=config.model_dump(),
            package_provenance=prov,
            created_at=now,
            updated_at=now,
            validation_state="experimental",
            owner=owner,
            tenant_id=tenant_id,
        )
        self.metadata.put_model(record.model_dump(), tenant_id=tenant_id)
        return {
            "model_id": model_id,
            "model_type": "bass",
            "n_observations": int(len(series)),
            "observed_total": observed_total,
            "parameters": params,
            "warnings": fit_warnings,
            "provenance": prov,
        }

    def predict_bass(self, config: PredictBassAdoptionInput) -> dict[str, Any]:
        from pymc_marketing.bass.model import BassModel

        record = self.metadata.get_model(config.model_id)
        if not record:
            raise DomainError("MODEL_NOT_FOUND", f"Model '{config.model_id}' was not found")
        if record.get("model_type") != "bass":
            raise DomainError(
                "INVALID_MODEL_TYPE",
                f"Model '{config.model_id}' has type '{record.get('model_type')}', expected 'bass'.",
            )
        artifact_ref = record.get("artifact_ref")
        if not artifact_ref:
            raise DomainError("ARTIFACT_NOT_FOUND", f"Model '{config.model_id}' has no artifact.")

        ref_obj = ArtifactRef(**artifact_ref) if isinstance(artifact_ref, dict) else artifact_ref
        with self.artifacts.materialize(
            ref_obj,
            owner=record.get("owner") or "local",
            tenant_id=record.get("tenant_id"),
        ) as path:
            bm = BassModel.load(str(path))

        model_cfg = record.get("config") or {}
        n_obs = int(model_cfg.get("n_observations", 0))
        total_periods = n_obs + config.horizon_periods
        future_t = np.arange(1, total_periods + 1)
        pp = bm.sample_posterior_predictive(future_t, extend_idata=False, combined=True)
        if hasattr(pp, "to_array"):
            pp = pp.to_array()
        if "chain" in pp.dims and "draw" in pp.dims:
            pp = pp.stack(sample=("chain", "draw"))
        sample_dim = "sample" if "sample" in pp.dims else pp.dims[-1]
        time_dim = next(d for d in pp.dims if d != sample_dim)
        arr = pp.transpose(time_dim, sample_dim).to_numpy()

        fit_method = str(model_cfg.get("method", "mcmc"))
        observed_total = model_cfg.get("observed_total")
        if observed_total is None and record.get("dataset_id") and model_cfg.get("value_col"):
            try:
                df_src = self.datasets.load(record["dataset_id"])
                if model_cfg["value_col"] in df_src.columns:
                    observed_total = float(pd.to_numeric(df_src[model_cfg["value_col"]], errors="coerce").sum())
            except Exception:
                observed_total = None

        # Anchor cumulative forecasts to actual observed adoptions rather than noisy
        # simulated historical draws, which can invent or exceed observed totals.
        horizon_arr = arr[n_obs:]
        if observed_total is not None and np.isfinite(observed_total):
            cum_arr = float(observed_total) + np.cumsum(horizon_arr, axis=0)
            cumulative_baseline = "observed_total"
        else:
            cum_arr = np.cumsum(arr, axis=0)[n_obs:]
            cumulative_baseline = "modeled_history_fallback"

        warnings: list[dict[str, Any]] = []
        m_est: float | None = None
        if hasattr(bm, "idata") and hasattr(bm.idata, "posterior") and "m" in bm.idata.posterior:
            m_est = float(np.mean(bm.idata.posterior["m"].to_numpy()))
        if m_est is not None and observed_total is not None and m_est < float(observed_total):
            warnings.append(
                {
                    "code": "MARKET_POTENTIAL_BELOW_OBSERVED",
                    "severity": "warning",
                    "message": (
                        f"Fitted market potential m ({m_est:.2f}) is lower than observed cumulative "
                        f"adoptions ({float(observed_total):.2f}); cumulative forecast is anchored to "
                        f"observed_total={float(observed_total):.2f}."
                    ),
                }
            )
        elif m_est is not None and cum_arr.size > 0 and float(np.mean(cum_arr[-1])) > m_est:
            warnings.append(
                {
                    "code": "CUMULATIVE_EXCEEDS_MARKET_POTENTIAL",
                    "severity": "warning",
                    "message": (
                        f"Forecast cumulative mean ({float(np.mean(cum_arr[-1])):.2f}) exceeds estimated "
                        f"market potential m ({m_est:.2f})."
                    ),
                }
            )

        periods = []
        for idx in range(horizon_arr.shape[0]):
            periods.append(
                {
                    "period": n_obs + idx + 1,
                    "incremental": _summarize_samples(horizon_arr[idx], config.hdi_prob, method=fit_method),
                    "cumulative": _summarize_samples(cum_arr[idx], config.hdi_prob, method=fit_method),
                }
            )

        return {
            "model_id": config.model_id,
            "hdi_prob": config.hdi_prob,
            "horizon_periods": config.horizon_periods,
            "cumulative_baseline": cumulative_baseline,
            "observed_total": float(observed_total) if observed_total is not None else None,
            "warnings": warnings,
            "periods": periods,
            "provenance": record.get("package_provenance") or _package_provenance(),
        }

    def analyze_its(self, config: AnalyzeITSInput) -> dict[str, Any]:
        from pymc_marketing.customer_choice.mv_its import MVITS

        dataset = self.metadata.get_dataset(config.dataset_id)
        if not dataset:
            raise DomainError("DATASET_NOT_FOUND", f"Dataset '{config.dataset_id}' was not found")

        df = self.datasets.load(config.dataset_id)
        required = [config.date_col, config.treated_col, *config.control_cols]
        missing = [c for c in required if c not in df.columns]
        if missing:
            raise DomainError(
                "INVALID_COLUMN",
                f"Dataset '{config.dataset_id}' is missing column(s): {', '.join(missing)}",
            )

        df = df.copy()
        parsed_dates = pd.to_datetime(df[config.date_col], errors="coerce")
        if parsed_dates.isna().any():
            raise DomainError(
                "INVALID_DATE",
                f"Date column '{config.date_col}' contains invalid or missing dates.",
            )
        if parsed_dates.duplicated().any():
            raise DomainError(
                "DUPLICATE_PERIOD",
                f"Date column '{config.date_col}' contains duplicate dates.",
            )
        df[config.date_col] = parsed_dates
        df = df.sort_values(config.date_col).reset_index(drop=True)

        intervention_dt = pd.to_datetime(config.intervention_date, errors="coerce")
        if pd.isna(intervention_dt):
            raise DomainError(
                "INVALID_INTERVENTION_DATE",
                f"Invalid intervention_date '{config.intervention_date}'. Expected ISO YYYY-MM-DD.",
            )
        post_mask = df[config.date_col] >= intervention_dt
        if not post_mask.any() or post_mask.all():
            raise DomainError(
                "INVALID_INTERVENTION_DATE",
                "intervention_date must split the dataset into non-empty pre and post periods.",
            )

        for col in [config.treated_col, *config.control_cols]:
            vals = pd.to_numeric(df[col], errors="coerce")
            if vals.isna().any() or not np.isfinite(vals).all() or (vals < 0).any():
                raise DomainError(
                    "INVALID_ITS_DATA",
                    f"Column '{col}' must contain finite, non-negative numeric values.",
                    evidence={"column": col},
                )
            df[col] = vals

        pre_treated = df.loc[~post_mask, config.treated_col]
        if (pre_treated.abs() > 1e-6).any():
            raise DomainError(
                "UNSUPPORTED_CAUSAL_ESTIMAND",
                "MVITS models new-product launch substitution where treated_col is zero prior to intervention_date; "
                "generic additive pre/post treatment on an already-active series is not supported.",
                evidence={
                    "treated_col": config.treated_col,
                    "pre_intervention_nonzero_count": int((pre_treated.abs() > 1e-6).sum()),
                },
                next_action="Use MVITS only when treated_col represents new-product sales that are 0 before launch.",
            )

        X = df[config.control_cols].set_axis(df[config.date_col])
        y = pd.Series(df[config.treated_col].to_numpy(dtype=float), index=df[config.date_col])

        mv = MVITS(
            existing_sales=list(config.control_cols),
            saturated_market=config.saturated_market,
        )
        mv.fit(
            X,
            y,
            **_fit_kwargs(config.method, config.draws, config.tune, config.chains, config.random_seed),
        )
        mv.sample_posterior_predictive(X, extend_idata=True, random_seed=config.random_seed)
        mv.calculate_counterfactual(random_seed=config.random_seed)
        impact = mv.causal_impact(variable="y")

        if "chain" in impact.dims and "draw" in impact.dims:
            impact = impact.stack(sample=("chain", "draw"))
        sample_dim = "sample" if "sample" in impact.dims else impact.dims[-1]
        other_dims = [d for d in impact.dims if d != sample_dim]
        if len(other_dims) > 1:
            # Collapse non-time product/channel dims if present
            time_dim = other_dims[0]
            extra_dims = other_dims[1:]
            impact = impact.sum(dim=extra_dims)
        else:
            time_dim = other_dims[0]

        arr = impact.transpose(time_dim, sample_dim).to_numpy()
        post_arr = arr[post_mask.to_numpy()]
        cumulative_post = np.sum(post_arr, axis=0)
        mean_per_period_post = np.mean(post_arr, axis=0)

        model_id = f"its_{uuid.uuid4().hex[:12]}"
        owner = dataset.get("owner") or "local"
        tenant_id = dataset.get("tenant_id")
        artifact_ref = self._save_model_artifact(mv, model_id, owner, tenant_id)
        now = _utc()
        prov = _package_provenance()

        record = ModelRecord(
            model_id=model_id,
            dataset_id=config.dataset_id,
            dataset_fingerprint=dataset.get("fingerprint", ""),
            model_type="mv_its",
            status="completed",
            artifact_ref=artifact_ref,
            config={
                "date_col": config.date_col,
                "treated_col": config.treated_col,
                "control_cols": config.control_cols,
                "intervention_date": config.intervention_date,
                "saturated_market": config.saturated_market,
            },
            requested_config=config.model_dump(),
            package_provenance=prov,
            created_at=now,
            updated_at=now,
            validation_state="experimental",
            owner=owner,
            tenant_id=tenant_id,
        )
        self.metadata.put_model(record.model_dump(), tenant_id=tenant_id)

        return {
            "model_id": model_id,
            "model_type": "mv_its",
            "estimand": "new_product_substitution_on_existing_sales",
            "fit_method": config.method,
            "intervention_date": config.intervention_date,
            "pre_periods": int((~post_mask).sum()),
            "post_periods": int(post_mask.sum()),
            "hdi_prob": config.hdi_prob,
            "cumulative_causal_impact": _summarize_samples(
                cumulative_post, config.hdi_prob, method=config.method
            ),
            "mean_period_causal_impact": _summarize_samples(
                mean_per_period_post, config.hdi_prob, method=config.method
            ),
            "provenance": prov,
        }


__all__ = ["ForecastingService"]
