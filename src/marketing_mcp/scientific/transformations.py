"""Scientific long-form marketing export transformation engine.

Separates understanding and mutation:
1. Classifies aggregation semantics (additive vs ratio/rate vs identifier).
2. Generates an explicit, reviewable TransformationPlan.
3. Executes temporal bucketing, long-to-wide pivots, continuous calendar grids,
   and exact per-group ratio recomputation.
4. Returns complete cryptographic provenance and audit lineage.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from enum import Enum

import numpy as np
import pandas as pd

from marketing_mcp.errors import DomainError


class AggregationSemantic(str, Enum):
    SUM = "sum"
    RATIO_RECOMPUTE = "ratio_recompute"
    MEAN = "mean"
    EXCLUDE = "exclude"


# Canonical ratio recipe registry: ratio_name -> (numerator, denominator, scale)
# "<spend>" resolves to plan.spend_column.
RATIO_RECIPES: dict[str, tuple[str, str, float]] = {
    "ctr": ("clicks", "impressions", 1.0),
    "roas": ("revenue", "<spend>", 1.0),
    "cpc": ("<spend>", "clicks", 1.0),
    "cpa": ("<spend>", "conversions", 1.0),
    "cpm": ("<spend>", "impressions", 1000.0),
    "cvr": ("conversions", "clicks", 1.0),
}


def classify_metric_aggregation(column_name: str) -> AggregationSemantic:
    """Classify column aggregation behavior with strict non-summation invariants for ratios."""
    cl = column_name.lower().strip()
    if any(r in cl for r in ["ctr", "roas", "cpc", "cpa", "cpm", "cvr", "rate", "ratio", "percentage", "margin"]):
        return AggregationSemantic.RATIO_RECOMPUTE
    if any(a in cl for a in ["spend", "cost", "budget", "investment", "revenue", "sales", "order", "conversion", "lead", "click", "impression", "view"]):
        return AggregationSemantic.SUM
    return AggregationSemantic.SUM


@dataclass
class TransformationPlan:
    date_column: str
    channel_column: str
    spend_column: str
    target_columns: list[str]
    dimension_columns: list[str] = field(default_factory=list)
    frequency: str = "D"
    aggregation_rules: dict[str, str] = field(default_factory=dict)
    pivot_channels: list[str] = field(default_factory=list)
    channel_mapping: dict[str, str] = field(default_factory=dict)
    channel_collisions_merged: dict[str, list[str]] = field(default_factory=dict)
    reason: str = "Pivot ad-level granular transaction export to continuous MMM panel format"


@dataclass
class TransformationProvenance:
    rows_before: int
    rows_after: int
    inserted_periods: int
    excluded_rows: int
    channel_columns_created: list[str]
    source_fingerprint: str
    transformed_fingerprint: str
    aggregation_rules_applied: dict[str, str]
    spend_before: float = 0.0
    spend_after: float = 0.0
    spend_delta: float = 0.0
    spend_reconciled: bool = True
    source_to_output_mapping: dict[str, str] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)


def _clean_token(name: str) -> str:
    cleaned = re.sub(r"[^\w]+", "_", name.lower().strip()).strip("_")
    return cleaned or "channel"


def _resolve_recipe_components(
    ratio_col: str,
    spend_column: str,
    available_cols: set[str] | dict[str, str],
) -> tuple[str, str, float] | None:
    """Resolve numerator, denominator, and scale for a known ratio column."""
    recipe = RATIO_RECIPES.get(ratio_col.lower().strip())
    if recipe is None:
        return None
    num_key, den_key, scale = recipe
    col_lookup = {c.lower(): c for c in available_cols}
    num_col = spend_column if num_key == "<spend>" else col_lookup.get(num_key)
    den_col = spend_column if den_key == "<spend>" else col_lookup.get(den_key)
    if num_col is None or den_col is None:
        return None
    return num_col, den_col, scale


def _bucket_dates(dates: pd.Series, frequency: str) -> pd.Series:
    """Bucket timestamps onto canonical period labels for the requested frequency."""
    try:
        offset = pd.tseries.frequencies.to_offset(frequency)
    except ValueError as exc:
        raise DomainError(
            "INVALID_FREQUENCY",
            f"Unsupported target frequency '{frequency}'",
            evidence={"frequency": frequency},
            next_action="Use a valid frequency such as 'D', 'W-MON', 'W-SUN', 'ME', or 'MS'",
        ) from exc

    freq_upper = frequency.upper().strip()
    if freq_upper == "D":
        return dates.dt.normalize()
    if freq_upper.startswith(("MS", "QS", "YS", "AS")):
        return pd.PeriodIndex(dates, freq=offset).to_timestamp(how="start").normalize()
    return pd.PeriodIndex(dates, freq=offset).to_timestamp(how="end").normalize()


def _resolve_channel_mapping(
    unique_channels: list[str],
    *,
    channel_aliases: dict[str, str] | None = None,
    merge_normalized_aliases: bool = False,
) -> tuple[dict[str, str], dict[str, list[str]]]:
    """Map raw channel labels to *_spend columns and fail closed on unintended collisions."""
    aliases = channel_aliases or {}
    mapping: dict[str, str] = {}
    sources_by_target: dict[str, list[str]] = {}
    for raw in unique_channels:
        target_label = aliases[raw] if raw in aliases else raw
        target_col = f"{_clean_token(target_label)}_spend"
        mapping[raw] = target_col
        sources_by_target.setdefault(target_col, []).append(raw)

    collisions: dict[str, list[str]] = {}
    merged: dict[str, list[str]] = {}
    for target_col, sources in sources_by_target.items():
        if len(sources) <= 1:
            continue
        all_explicitly_aliased = all(src in aliases for src in sources)
        if not all_explicitly_aliased and not merge_normalized_aliases:
            collisions[target_col] = sources
        else:
            merged[target_col] = sources

    if collisions:
        raise DomainError(
            "CHANNEL_NORMALIZATION_COLLISION",
            (
                "Distinct channel labels normalize to the same output column(s): "
                + ", ".join(f"{col} <- {srcs}" for col, srcs in sorted(collisions.items()))
            ),
            evidence={"collisions": collisions},
            next_action=(
                "Pass explicit 'channel_aliases' (e.g. {\"meta-ads\": \"meta_ads\"}) to map intentional "
                "aliases, or set 'merge_normalized_aliases=True' to confirm merging colliding labels."
            ),
        )
    return mapping, merged


def generate_transformation_plan(
    df: pd.DataFrame,
    date_column: str,
    channel_column: str,
    spend_column: str,
    target_columns: list[str],
    dimension_columns: list[str] | None = None,
    frequency: str = "D",
    channel_aliases: dict[str, str] | None = None,
    merge_normalized_aliases: bool = False,
) -> TransformationPlan:
    """Generate an inspectable, explicit transformation plan before mutating any data."""
    dims = dimension_columns or []
    unique_channels = sorted([str(c) for c in df[channel_column].dropna().unique()])
    channel_mapping, merged_aliases = _resolve_channel_mapping(
        unique_channels,
        channel_aliases=channel_aliases,
        merge_normalized_aliases=merge_normalized_aliases,
    )
    pivoted_names = sorted(set(channel_mapping.values()))

    rules: dict[str, str] = {
        spend_column: "sum",
    }
    available = set(df.columns)
    for t in target_columns:
        semantic = classify_metric_aggregation(t)
        if semantic == AggregationSemantic.RATIO_RECOMPUTE:
            resolved = _resolve_recipe_components(t, spend_column, available)
            if resolved is None:
                raise DomainError(
                    "INVALID_TRANSFORMATION_REQUEST",
                    f"Cannot recompute requested ratio column '{t}': missing explicit numerator/denominator components",
                    evidence={"column": t, "available_columns": list(df.columns)},
                    next_action="Include the underlying numerator and denominator columns or omit the ratio column",
                )
            rules[t] = "recompute_ratio"
        else:
            rules[t] = "sum"

    for c in df.columns:
        if c not in [date_column, channel_column, spend_column] + target_columns + dims:
            semantic = classify_metric_aggregation(c)
            if semantic == AggregationSemantic.RATIO_RECOMPUTE:
                rules[c] = "recompute_or_drop"
            elif pd.api.types.is_numeric_dtype(df[c]):
                rules[c] = "sum"
            else:
                rules[c] = "first"

    return TransformationPlan(
        date_column=date_column,
        channel_column=channel_column,
        spend_column=spend_column,
        target_columns=target_columns,
        dimension_columns=dims,
        frequency=frequency,
        aggregation_rules=rules,
        pivot_channels=pivoted_names,
        channel_mapping=channel_mapping,
        channel_collisions_merged=merged_aliases,
    )


def transform_long_form_export(
    df: pd.DataFrame,
    plan: TransformationPlan,
) -> tuple[pd.DataFrame, TransformationProvenance]:
    """Execute temporal bucketing, long-to-wide pivot, and ratio recomputation."""
    raw_csv = df.to_csv(index=False).encode("utf-8")
    source_fp = hashlib.sha256(raw_csv).hexdigest()
    rows_before = len(df)
    warnings: list[str] = []

    df_work = df.copy()
    df_work[plan.date_column] = pd.to_datetime(df_work[plan.date_column], errors="coerce")
    valid_mask = df_work[plan.date_column].notna()
    excluded_rows = int((~valid_mask).sum())
    df_work = df_work[valid_mask].copy()

    if df_work.empty:
        raise DomainError(
            "TRANSFORMATION_FAILED",
            "No valid rows remain after date parsing",
            evidence={"rows_before": rows_before, "excluded_rows": excluded_rows},
        )

    spend_numeric = pd.to_numeric(df_work[plan.spend_column], errors="coerce")
    if spend_numeric.isna().any() or not np.isfinite(spend_numeric).all():
        raise DomainError(
            "NON_FINITE_VALUES",
            f"Spend column '{plan.spend_column}' contains missing, non-numeric, or non-finite values",
            evidence={"column": plan.spend_column},
        )
    df_work[plan.spend_column] = spend_numeric

    # Bucket dates to target frequency BEFORE grouping so coarsening conserves all rows
    df_work[plan.date_column] = _bucket_dates(df_work[plan.date_column], plan.frequency)
    index_cols = [plan.date_column] + plan.dimension_columns

    # Pivot channel spend into wide columns using explicit/validated mapping
    channel_mapping = dict(plan.channel_mapping)
    if not channel_mapping:
        unique_channels = sorted([str(c) for c in df_work[plan.channel_column].dropna().unique()])
        channel_mapping, _ = _resolve_channel_mapping(unique_channels)
    for target_col, sources in sorted(plan.channel_collisions_merged.items()):
        warnings.append(
            f"Merged channel labels {sources} into '{target_col}' by explicit caller configuration"
        )
    df_work["_channel_col_clean"] = df_work[plan.channel_column].astype(str).map(
        lambda x: channel_mapping.get(x, f"{_clean_token(x)}_spend")
    )
    pivoted_spend = df_work.pivot_table(
        index=index_cols,
        columns="_channel_col_clean",
        values=plan.spend_column,
        aggfunc="sum",
        fill_value=0.0,
    ).reset_index()
    channel_cols_created = [c for c in pivoted_spend.columns if c.endswith("_spend")]

    # Collect additive targets and ratio components (never sum ratio columns!)
    ratio_targets: list[str] = []
    additive_targets: list[str] = []
    agg_dict: dict[str, str] = {}

    for t in plan.target_columns:
        if plan.aggregation_rules.get(t) == "recompute_ratio" or classify_metric_aggregation(t) == AggregationSemantic.RATIO_RECOMPUTE:
            ratio_targets.append(t)
        elif t in df_work.columns:
            additive_targets.append(t)
            agg_dict[t] = "sum"

    # Optional ratio columns present in df_work with recompute_or_drop
    optional_ratios = [
        c
        for c, rule in plan.aggregation_rules.items()
        if rule == "recompute_or_drop" and c not in ratio_targets and c in df_work.columns
    ]

    for comp in ["clicks", "impressions", "link_clicks", "views", "revenue", "conversions"]:
        if comp in df_work.columns:
            agg_dict[comp] = "sum"

    # Always include total spend in a temporary column for ratio denominators like ROAS/CPC/CPA/CPM
    agg_dict[plan.spend_column] = "sum"
    for col_name in list(agg_dict.keys()):
        df_work[col_name] = pd.to_numeric(df_work[col_name], errors="coerce")

    aggregated_targets = df_work.groupby(index_cols, as_index=False)[list(agg_dict.keys())].agg(agg_dict)
    merged = pd.merge(pivoted_spend, aggregated_targets, on=index_cols, how="outer")

    # Recompute requested and optional ratio metrics from exact per-group totals
    available_merged = set(merged.columns)
    for r_col in ratio_targets + optional_ratios:
        resolved = _resolve_recipe_components(r_col, plan.spend_column, available_merged)
        if resolved is None:
            continue
        num_col, den_col, scale = resolved
        denom = merged[den_col]
        zero_or_na = denom.isna() | (denom == 0)
        if zero_or_na.any():
            warnings.append(
                f"Ratio '{r_col}' is undefined (null) for {int(zero_or_na.sum())} group(s) with zero denominator '{den_col}'"
            )
        safe_denom = denom.where(~zero_or_na, np.nan)
        merged[r_col] = (merged[num_col] * scale) / safe_denom

    # Drop temporary total spend column unless it was explicitly requested as a target
    if plan.spend_column not in plan.target_columns and plan.spend_column in merged.columns:
        merged = merged.drop(columns=[plan.spend_column])

    # Ensure continuous date calendar
    min_date = merged[plan.date_column].min()
    max_date = merged[plan.date_column].max()
    full_dates = pd.date_range(min_date, max_date, freq=plan.frequency)
    if len(full_dates) == 0:
        raise DomainError(
            "TRANSFORMATION_FAILED",
            f"Target frequency '{plan.frequency}' produced an empty date grid",
            evidence={"min_date": str(min_date), "max_date": str(max_date), "frequency": plan.frequency},
        )

    if plan.dimension_columns:
        unique_dims = [df_work[d].unique() for d in plan.dimension_columns]
        mesh = pd.MultiIndex.from_product([full_dates] + unique_dims, names=index_cols).to_frame().reset_index(drop=True)
        final_df = pd.merge(mesh, merged, on=index_cols, how="left")
    else:
        grid = pd.DataFrame({plan.date_column: full_dates})
        final_df = pd.merge(grid, merged, on=[plan.date_column], how="left")

    inserted_periods = max(0, len(final_df) - len(merged))

    # Zero-fill channel spend and additive targets ONLY; keep undefined ratios as null/NaN
    for c in channel_cols_created:
        final_df[c] = final_df[c].fillna(0.0)
    for t in additive_targets:
        if t in final_df.columns:
            final_df[t] = final_df[t].fillna(0.0)

    final_df[plan.date_column] = final_df[plan.date_column].dt.strftime("%Y-%m-%d")
    final_df = final_df.sort_values(by=index_cols).reset_index(drop=True)

    spend_before = float(df_work[plan.spend_column].sum())
    spend_after = float(final_df[channel_cols_created].sum().sum()) if channel_cols_created else 0.0
    spend_delta = float(abs(spend_after - spend_before))
    spend_reconciled = len(final_df) > 0 and spend_delta < 1e-4

    transformed_csv = final_df.to_csv(index=False).encode("utf-8")
    transformed_fp = hashlib.sha256(transformed_csv).hexdigest()

    provenance = TransformationProvenance(
        rows_before=rows_before,
        rows_after=len(final_df),
        inserted_periods=inserted_periods,
        excluded_rows=excluded_rows,
        channel_columns_created=channel_cols_created,
        source_fingerprint=source_fp,
        transformed_fingerprint=transformed_fp,
        aggregation_rules_applied=plan.aggregation_rules,
        spend_before=spend_before,
        spend_after=spend_after,
        spend_delta=spend_delta,
        spend_reconciled=spend_reconciled,
        source_to_output_mapping=channel_mapping,
        warnings=warnings,
    )

    return final_df, provenance
