"""Renderer-agnostic declarative visualization spec language.

Captures figure structure, cross-filter predicates, viewport ranges, and
grid layout as pure JSON-serializable Pydantic models with bounded URL-safe
gzip compression.
"""

from __future__ import annotations

import base64
import gzip
import io
import json
from typing import Any, Literal
from uuid import uuid4

from pydantic import BaseModel, Field, field_validator, model_validator

SPEC_VERSION = "1.0"
_HEATMAP_TRACE_TYPES = frozenset({"histogram2d", "corr_heatmap"})
_SUPPORTED_TRACE_TYPES = frozenset(
    {
        "line",
        "histogram",
        "bar",
        "saturation_curve",
        "contribution_waterfall",
        "actual_vs_predicted",
        "histogram2d",
        "corr_heatmap",
    }
)


class AxisRange(BaseModel):
    """Inclusive min/max range for a single cartesian axis."""

    min: float | str
    max: float | str

    @model_validator(mode="after")
    def _validate_order(self) -> AxisRange:
        if isinstance(self.min, (int, float)) and isinstance(self.max, (int, float)):
            if self.min > self.max:
                raise ValueError("AxisRange min must be <= max")
        return self


class ClauseFilter(BaseModel):
    """Single-column filter clause; exactly one of ``range`` or ``values`` is set."""

    column: str = Field(min_length=1, max_length=128)
    range: tuple[Any, Any] | None = None
    values: list[Any] | None = None
    closed: Literal["both", "left"] = "both"

    @model_validator(mode="after")
    def _validate_clause(self) -> ClauseFilter:
        has_range = self.range is not None
        has_values = self.values is not None
        if has_range == has_values:
            raise ValueError("ClauseFilter requires exactly one of `range` or `values`")
        if has_values and self.closed != "both":
            raise ValueError("ClauseFilter `closed` is only valid with `range`")
        return self


class SelectionPredicate(BaseModel):
    """Conjunction (AND) of column clauses."""

    clauses: list[ClauseFilter] = Field(default_factory=list)


class SelectionState(BaseModel):
    """Per-figure cross-filter selection as a disjunction (OR) of predicates."""

    source_figure_uid: str | None = None
    predicates: list[SelectionPredicate] = Field(default_factory=list)


class TraceSelectionSpec(BaseModel):
    """Declarative cross-filter selection geometry for a trace."""

    kind: Literal["range", "categorical", "none"] = "none"
    axis_columns: dict[str, str] = Field(default_factory=dict)
    label_columns: list[str] = Field(default_factory=list)
    multi: Literal["replace", "or"] = "replace"


class TraceSpec(BaseModel):
    """Serializable specification of a single visualization trace."""

    uid: str = Field(default_factory=lambda: f"tr-{uuid4().hex[:8]}", min_length=1, max_length=64)
    trace_type: str
    axes: tuple[str, ...] | None = None
    data_ref: dict[str, str | list[str]] = Field(default_factory=dict)
    params: dict[str, Any] = Field(default_factory=dict)
    display: dict[str, Any] = Field(default_factory=dict)
    recompute_axes: tuple[str, ...] | None = None
    selection: TraceSelectionSpec = Field(default_factory=TraceSelectionSpec)

    @field_validator("trace_type")
    @classmethod
    def _check_trace_type(cls, value: str) -> str:
        if value not in _SUPPORTED_TRACE_TYPES:
            raise ValueError(
                f"Unsupported trace_type {value!r}; expected one of {sorted(_SUPPORTED_TRACE_TYPES)}"
            )
        return value


class FigureSpec(BaseModel):
    """Static figure specification referencing a dataset, model, or inline data."""

    uid: str = Field(
        default_factory=lambda: f"fig-{uuid4().hex[:8]}",
        pattern=r"^[^/]+$",
        min_length=1,
        max_length=64,
    )
    source: str | None = None
    source_kind: Literal["dataset", "model", "inline"] = "dataset"
    layout: dict[str, Any] = Field(default_factory=dict)
    traces: list[TraceSpec] = Field(default_factory=list)

    @model_validator(mode="after")
    def _validate_figure_traces(self) -> FigureSpec:
        bar_modes = {
            ts.display.get("bar_mode", "group")
            for ts in self.traces
            if ts.trace_type == "bar"
        }
        if len(bar_modes) > 1:
            raise ValueError("All bar traces in a figure must share the same bar_mode")
        if sum(ts.trace_type in _HEATMAP_TRACE_TYPES for ts in self.traces) > 1:
            raise ValueError("A figure can hold at most one heatmap-like trace")
        return self


class GridItem(BaseModel):
    """12-column dashboard grid placement for one figure."""

    fig_uid: str
    x: int = Field(default=0, ge=0, le=11)
    y: int = Field(default=0, ge=0)
    w: int = Field(default=6, ge=1, le=12)
    h: int = Field(default=5, ge=1, le=24)


class LayoutSpec(BaseModel):
    """Multi-figure dashboard grid layout hints."""

    gap: str = "8px"
    cols: int = Field(default=2, ge=1, le=12)
    grid_items: list[GridItem] | None = None


class InteractionState(BaseModel):
    """Client-owned viewport and cross-filter selection state."""

    viewport: dict[str, AxisRange | None] = Field(default_factory=dict)
    selections: list[SelectionState] = Field(default_factory=list)
    cross_filter_mode: Literal["update", "overlay"] = "update"
    revision: int = Field(default=0, ge=0)


class DashboardSpec(BaseModel):
    """Root declarative visualization & co-exploration spec."""

    version: str = SPEC_VERSION
    figures: list[FigureSpec] = Field(default_factory=list)
    state: InteractionState = Field(default_factory=InteractionState)
    layout: LayoutSpec = Field(default_factory=LayoutSpec)

    @field_validator("version")
    @classmethod
    def _check_version(cls, value: str) -> str:
        if value != SPEC_VERSION:
            raise ValueError(f"Unsupported spec version {value!r}; expected {SPEC_VERSION!r}")
        return value

    @model_validator(mode="after")
    def _check_viewport_and_grid_refs(self) -> DashboardSpec:
        fig_uids = {fig.uid for fig in self.figures}
        for key in self.state.viewport:
            fig_uid, sep, axis_id = key.partition("/")
            if not sep or not fig_uid or not axis_id or "/" in axis_id:
                raise ValueError(f"Viewport key {key!r} must have form '<figure_uid>/<axis_id>'")
            if fig_uid not in fig_uids:
                raise ValueError(f"Viewport key {key!r} references unknown figure {fig_uid!r}")
        if self.layout.grid_items:
            for item in self.layout.grid_items:
                if item.fig_uid not in fig_uids:
                    raise ValueError(f"GridItem references unknown figure {item.fig_uid!r}")
        return self


def encode_spec(spec: DashboardSpec) -> str:
    """Serialize ``spec`` into a compact URL-safe gzip+base64url token."""
    raw = json.dumps(spec.model_dump(mode="json"), separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    compressed = gzip.compress(raw, compresslevel=6)
    return base64.urlsafe_b64encode(compressed).decode("ascii").rstrip("=")


def decode_spec(
    token: str,
    *,
    max_encoded_chars: int = 65_536,
    max_decompressed_bytes: int = 524_288,
) -> DashboardSpec:
    """Decode and validate a ``DashboardSpec`` token with bounded decompression."""
    if not token or len(token) > max_encoded_chars:
        raise ValueError("Encoded spec token is empty or exceeds size limit")

    padding = "=" * ((4 - len(token) % 4) % 4)
    try:
        compressed = base64.urlsafe_b64decode(token + padding)
    except Exception as exc:
        raise ValueError("Invalid base64url spec token") from exc

    buf = io.BytesIO(compressed)
    chunks: list[bytes] = []
    total = 0
    try:
        with gzip.GzipFile(fileobj=buf, mode="rb") as gz:
            while True:
                chunk = gz.read(16_384)
                if not chunk:
                    break
                total += len(chunk)
                if total > max_decompressed_bytes:
                    raise ValueError("Decompressed spec exceeds maximum allowed byte budget")
                chunks.append(chunk)
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError("Invalid gzip-compressed spec token") from exc

    try:
        payload = json.loads(b"".join(chunks).decode("utf-8"))
    except Exception as exc:
        raise ValueError("Decoded spec payload is not valid UTF-8 JSON") from exc

    return DashboardSpec.model_validate(payload)
