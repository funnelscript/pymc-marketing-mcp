"""Stateless visualization query & cross-filter evaluation engine.

Evaluates ``DashboardSpec`` figures against registered datasets and fitted MMM
artifacts, applying viewport re-aggregation, cross-filter predicates, and LTTB
downsampling with Unicode sparklines.
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from marketing_mcp.accelerators import compress_curve_lttb, generate_sparkline
from marketing_mcp.errors import DomainError
from marketing_mcp.security.ownership import authorize_dataset, authorize_model
from marketing_mcp.viz.spec import (
    AxisRange,
    ClauseFilter,
    DashboardSpec,
    FigureSpec,
    InteractionState,
    SelectionPredicate,
    SelectionState,
    TraceSpec,
)

_DEFAULT_LINE_POINTS = 120
_DEFAULT_HIST_BINS = 30


def _coerce_bound(series: pd.Series, value: Any) -> Any:
    if pd.api.types.is_datetime64_any_dtype(series):
        return pd.to_datetime(value)
    return value


def _clause_mask(df: pd.DataFrame, clause: ClauseFilter) -> pd.Series:
    if clause.column not in df.columns:
        raise DomainError(
            "INPUT_INVALID",
            f"Filter column {clause.column!r} does not exist in dataset",
        )
    col = df[clause.column]
    if clause.range is not None:
        lo, hi = clause.range
        lo_val = _coerce_bound(col, lo)
        hi_val = _coerce_bound(col, hi)
        if clause.closed == "left":
            return (col >= lo_val) & (col < hi_val)
        return (col >= lo_val) & (col <= hi_val)
    return col.isin(clause.values or [])


def _predicate_mask(df: pd.DataFrame, predicate: SelectionPredicate) -> pd.Series:
    if not predicate.clauses:
        return pd.Series(True, index=df.index)
    mask = pd.Series(True, index=df.index)
    for clause in predicate.clauses:
        mask = mask & _clause_mask(df, clause)
    return mask


def _selection_mask(df: pd.DataFrame, selection: SelectionState) -> pd.Series:
    if not selection.predicates:
        return pd.Series(True, index=df.index)
    mask = pd.Series(False, index=df.index)
    for predicate in selection.predicates:
        mask = mask | _predicate_mask(df, predicate)
    return mask


def compute_cross_filter_mask(
    df: pd.DataFrame,
    target_figure_uid: str,
    selections: list[SelectionState],
) -> pd.Series:
    """Combine selections from all *other* figures as an AND of per-figure ORs."""
    mask = pd.Series(True, index=df.index)
    for sel in selections:
        if sel.source_figure_uid == target_figure_uid or not sel.predicates:
            continue
        mask = mask & _selection_mask(df, sel)
    return mask


def _apply_viewport(
    df: pd.DataFrame,
    figure: FigureSpec,
    trace: TraceSpec,
    viewport: dict[str, AxisRange | None],
) -> pd.DataFrame:
    if not trace.recompute_axes:
        return df
    out = df
    axes = trace.axes or ()
    roles = ("x", "y")
    for axis_id, role in zip(axes, roles):
        if axis_id not in trace.recompute_axes:
            continue
        rng = viewport.get(f"{figure.uid}/{axis_id}")
        if rng is None:
            continue
        col_name = trace.data_ref.get(role)
        if not isinstance(col_name, str) or col_name not in out.columns:
            continue
        lo = _coerce_bound(out[col_name], rng.min)
        hi = _coerce_bound(out[col_name], rng.max)
        out = out[(out[col_name] >= lo) & (out[col_name] <= hi)]
    return out


def _eval_line_trace(df: pd.DataFrame, trace: TraceSpec) -> dict[str, Any]:
    x_col = trace.data_ref.get("x")
    y_col = trace.data_ref.get("y")
    if not isinstance(x_col, str) or not isinstance(y_col, str):
        raise DomainError("INPUT_INVALID", f"Line trace {trace.uid!r} requires 'x' and 'y' data_ref")
    if x_col not in df.columns or y_col not in df.columns:
        raise DomainError("INPUT_INVALID", f"Columns ({x_col!r}, {y_col!r}) not found in dataset")

    sub = df[[x_col, y_col]].dropna()
    n_rows = len(sub)
    if n_rows == 0:
        return {"uid": trace.uid, "trace_type": "line", "x": [], "y": [], "sparkline": "", "row_count": 0}

    is_datetime = pd.api.types.is_datetime64_any_dtype(sub[x_col]) or pd.api.types.is_object_dtype(sub[x_col])
    if is_datetime:
        parsed_x = pd.to_datetime(sub[x_col], errors="coerce")
        if parsed_x.notna().all():
            sub = sub.assign(_x_num=parsed_x.astype("int64") / 1e9, _x_orig=parsed_x.astype(str))
            sub = sub.sort_values("_x_num")
            xs_num = sub["_x_num"].astype(float).tolist()
            ys_num = sub[y_col].astype(float).tolist()
            max_pts = int(trace.params.get("n_points", _DEFAULT_LINE_POINTS))
            ds_x, ds_y = compress_curve_lttb(xs_num, ys_num, max_points=max(3, max_pts))
            ts_labels = [pd.to_datetime(int(v * 1e9)).isoformat() for v in ds_x]
            return {
                "uid": trace.uid,
                "trace_type": "line",
                "x": ts_labels,
                "y": [round(v, 6) for v in ds_y],
                "sparkline": generate_sparkline(ds_y),
                "row_count": n_rows,
            }

    sub = sub.sort_values(x_col)
    xs = sub[x_col].astype(float).tolist()
    ys = sub[y_col].astype(float).tolist()
    max_pts = int(trace.params.get("n_points", _DEFAULT_LINE_POINTS))
    ds_x, ds_y = compress_curve_lttb(xs, ys, max_points=max(3, max_pts))
    return {
        "uid": trace.uid,
        "trace_type": "line",
        "x": [round(v, 6) for v in ds_x],
        "y": [round(v, 6) for v in ds_y],
        "sparkline": generate_sparkline(ds_y),
        "row_count": n_rows,
    }


def _eval_histogram_trace(
    df: pd.DataFrame,
    figure: FigureSpec,
    trace: TraceSpec,
    viewport: dict[str, AxisRange | None],
) -> dict[str, Any]:
    x_col = trace.data_ref.get("x")
    if not isinstance(x_col, str) or x_col not in df.columns:
        raise DomainError("INPUT_INVALID", f"Histogram trace {trace.uid!r} requires valid 'x' column")

    vals = pd.to_numeric(df[x_col], errors="coerce").dropna().to_numpy(dtype=float)
    bins = max(2, min(200, int(trace.params.get("bins", _DEFAULT_HIST_BINS))))
    if len(vals) == 0:
        return {"uid": trace.uid, "trace_type": "histogram", "edges": [], "counts": [], "sparkline": "", "row_count": 0}

    rng_spec = viewport.get(f"{figure.uid}/x") if (trace.recompute_axes and "x" in trace.recompute_axes) else None
    hist_range = None
    if rng_spec is not None and isinstance(rng_spec.min, (int, float)) and isinstance(rng_spec.max, (int, float)):
        hist_range = (float(rng_spec.min), float(rng_spec.max))
    counts, edges = np.histogram(vals, bins=bins, range=hist_range)
    count_list = [int(c) for c in counts.tolist()]
    return {
        "uid": trace.uid,
        "trace_type": "histogram",
        "edges": [round(float(e), 6) for e in edges.tolist()],
        "counts": count_list,
        "sparkline": generate_sparkline([float(c) for c in count_list]),
        "row_count": int(len(vals)),
    }


def _eval_bar_trace(df: pd.DataFrame, trace: TraceSpec) -> dict[str, Any]:
    x_col = trace.data_ref.get("x")
    y_col = trace.data_ref.get("y")
    if not isinstance(x_col, str) or x_col not in df.columns:
        raise DomainError("INPUT_INVALID", f"Bar trace {trace.uid!r} requires valid 'x' column")
    agg = str(trace.params.get("agg", "sum"))
    if isinstance(y_col, str) and y_col in df.columns:
        grouped = df.groupby(x_col, dropna=False)[y_col]
        agg_fn = {"sum": grouped.sum, "mean": grouped.mean, "count": grouped.count}.get(agg, grouped.sum)
        res = agg_fn().reset_index()
        cats = [str(v) for v in res[x_col].tolist()]
        vals = [round(float(v), 6) for v in res[y_col].tolist()]
    else:
        counts = df[x_col].value_counts(dropna=False)
        cats = [str(v) for v in counts.index.tolist()]
        vals = [int(v) for v in counts.values.tolist()]
    return {
        "uid": trace.uid,
        "trace_type": "bar",
        "x": cats,
        "y": vals,
        "sparkline": generate_sparkline([float(v) for v in vals]),
        "row_count": len(df),
    }


class VizEngine:
    """Evaluates declarative ``DashboardSpec`` objects against app datasets and models."""

    def __init__(self, app: Any):
        self.app = app

    def _load_dataset(self, dataset_id: str, principal: Any) -> pd.DataFrame:
        tenant_id = principal.tenant_id if principal and principal.auth_type != "stdio" else None
        record = self.app.metadata.get_dataset(dataset_id, tenant_id=tenant_id)
        if not record:
            raise DomainError("DATASET_NOT_FOUND", f"Dataset {dataset_id!r} was not found")
        if principal is not None:
            authorize_dataset(principal, record, action="read")
        return self.app.datasets.load(dataset_id, principal=principal)

    def _load_model(self, model_id: str, principal: Any) -> Any:
        record = self.app.metadata.get_model(model_id)
        if not record:
            raise DomainError("MODEL_NOT_FOUND", f"Model {model_id!r} was not found")
        if principal is not None:
            authorize_model(principal, record, action="read")
        model, _ = self.app.models.load_model(model_id)
        return model

    def _eval_model_trace(
        self,
        model: Any,
        trace: TraceSpec,
        viewport: dict[str, AxisRange | None],
        figure_uid: str,
    ) -> dict[str, Any]:
        if trace.trace_type == "saturation_curve":
            if not hasattr(model, "sample_saturation_curve"):
                raise DomainError("MODEL_CAPABILITY_MISSING", "Model does not support sample_saturation_curve")
            da = model.sample_saturation_curve(original_scale=bool(trace.params.get("original_scale", False)))
            channels = list(da.coords.get("channel", []).values) if "channel" in da.coords else ["total"]
            max_pts = int(trace.params.get("n_points", 50))
            series: dict[str, Any] = {}
            x_coords = da.coords.get("x")
            xs = [float(v) for v in x_coords.values] if x_coords is not None else list(range(da.shape[-1]))
            rng = viewport.get(f"{figure_uid}/x")
            for ch in channels:
                sub_da = da.sel(channel=ch) if "channel" in da.dims else da
                mean_vals = [float(v) for v in sub_da.mean(dim=[d for d in sub_da.dims if d != "x"]).values]
                pair = [(x, y) for x, y in zip(xs, mean_vals) if rng is None or (float(rng.min) <= x <= float(rng.max))]
                if not pair:
                    series[str(ch)] = {"x": [], "y": [], "sparkline": ""}
                    continue
                fx, fy = [p[0] for p in pair], [p[1] for p in pair]
                ds_x, ds_y = compress_curve_lttb(fx, fy, max_points=max(3, max_pts))
                series[str(ch)] = {
                    "x": [round(v, 6) for v in ds_x],
                    "y": [round(v, 6) for v in ds_y],
                    "sparkline": generate_sparkline(ds_y),
                }
            return {"uid": trace.uid, "trace_type": "saturation_curve", "channels": series}

        if trace.trace_type == "contribution_waterfall":
            if not hasattr(model, "idata") or not hasattr(model.idata, "posterior"):
                raise DomainError("MODEL_NOT_FITTED", "Model has no posterior samples")
            contrib = model.idata.posterior.get("channel_contribution")
            if contrib is None:
                raise DomainError("MODEL_CAPABILITY_MISSING", "Posterior has no channel_contribution variable")
            channels = [str(c) for c in contrib.coords["channel"].values]
            means = [round(float(contrib.sel(channel=c).sum(dim="date").mean().values), 6) for c in channels]
            return {
                "uid": trace.uid,
                "trace_type": "contribution_waterfall",
                "x": channels,
                "y": means,
                "sparkline": generate_sparkline(means),
            }

        raise DomainError("INPUT_INVALID", f"Trace type {trace.trace_type!r} is not supported for model sources")

    def _eval_dataset_figure(
        self,
        fig: FigureSpec,
        state: InteractionState,
        principal: Any,
    ) -> dict[str, Any]:
        if not fig.source:
            raise DomainError("INPUT_INVALID", f"Dataset figure {fig.uid!r} requires a source dataset_id")
        df = self._load_dataset(fig.source, principal)
        cf_mask = compute_cross_filter_mask(df, fig.uid, state.selections)
        filtered_df = df[cf_mask]
        has_cross_filter = bool(not cf_mask.all())

        rendered_traces: list[dict[str, Any]] = []
        for trace in fig.traces:
            scoped_df = _apply_viewport(filtered_df, fig, trace, state.viewport)
            payload = self._eval_single_dataset_trace(scoped_df, fig, trace, state.viewport)
            if state.cross_filter_mode == "overlay" and has_cross_filter:
                base_scoped = _apply_viewport(df, fig, trace, state.viewport)
                payload["baseline"] = self._eval_single_dataset_trace(base_scoped, fig, trace, state.viewport)
            rendered_traces.append(payload)

        return {
            "uid": fig.uid,
            "source": fig.source,
            "source_kind": fig.source_kind,
            "total_rows": len(df),
            "filtered_rows": len(filtered_df),
            "traces": rendered_traces,
        }

    @staticmethod
    def _eval_single_dataset_trace(
        df: pd.DataFrame,
        fig: FigureSpec,
        trace: TraceSpec,
        viewport: dict[str, AxisRange | None],
    ) -> dict[str, Any]:
        if trace.trace_type == "line":
            return _eval_line_trace(df, trace)
        if trace.trace_type == "histogram":
            return _eval_histogram_trace(df, fig, trace, viewport)
        if trace.trace_type == "bar":
            return _eval_bar_trace(df, trace)
        raise DomainError("INPUT_INVALID", f"Trace type {trace.trace_type!r} requires a model source")

    def evaluate_dashboard(
        self,
        spec: DashboardSpec,
        principal: Any = None,
    ) -> dict[str, Any]:
        """Evaluate all figures in ``spec`` under its current ``InteractionState``."""
        figures_out: list[dict[str, Any]] = []
        for fig in spec.figures:
            if fig.source_kind == "dataset":
                figures_out.append(self._eval_dataset_figure(fig, spec.state, principal))
            elif fig.source_kind == "model":
                if not fig.source:
                    raise DomainError("INPUT_INVALID", f"Model figure {fig.uid!r} requires a source model_id")
                model = self._load_model(fig.source, principal)
                traces_out = [self._eval_model_trace(model, tr, spec.state.viewport, fig.uid) for tr in fig.traces]
                figures_out.append(
                    {
                        "uid": fig.uid,
                        "source": fig.source,
                        "source_kind": fig.source_kind,
                        "traces": traces_out,
                    }
                )
            else:
                figures_out.append({"uid": fig.uid, "source_kind": "inline", "traces": []})

        return {
            "version": spec.version,
            "revision": spec.state.revision,
            "cross_filter_mode": spec.state.cross_filter_mode,
            "figures": figures_out,
        }

    def summarize_interaction_slice(
        self,
        spec: DashboardSpec,
        principal: Any = None,
    ) -> dict[str, Any]:
        """Summarize active viewports, selections, and filtered row counts for agent readback."""
        slice_summaries: list[dict[str, Any]] = []
        for fig in spec.figures:
            if fig.source_kind != "dataset" or not fig.source:
                continue
            df = self._load_dataset(fig.source, principal)
            mask = compute_cross_filter_mask(df, fig.uid, spec.state.selections)
            slice_summaries.append(
                {
                    "figure_uid": fig.uid,
                    "dataset_id": fig.source,
                    "total_rows": len(df),
                    "filtered_rows": int(mask.sum()),
                }
            )
        return {
            "revision": spec.state.revision,
            "cross_filter_mode": spec.state.cross_filter_mode,
            "viewport": {
                k: (v.model_dump() if v is not None else None)
                for k, v in spec.state.viewport.items()
            },
            "selections": [s.model_dump() for s in spec.state.selections],
            "slices": slice_summaries,
        }
