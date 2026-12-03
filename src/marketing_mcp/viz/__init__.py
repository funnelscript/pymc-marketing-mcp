"""Declarative visualization & co-exploration spec language for PyMC Marketing MCP."""

from marketing_mcp.viz.engine import VizEngine
from marketing_mcp.viz.handles import VizHandleEntry, VizHandleStore
from marketing_mcp.viz.spec import (
    SPEC_VERSION,
    AxisRange,
    ClauseFilter,
    DashboardSpec,
    FigureSpec,
    GridItem,
    InteractionState,
    LayoutSpec,
    SelectionPredicate,
    SelectionState,
    TraceSelectionSpec,
    TraceSpec,
    decode_spec,
    encode_spec,
)

__all__ = [
    "SPEC_VERSION",
    "AxisRange",
    "ClauseFilter",
    "DashboardSpec",
    "FigureSpec",
    "GridItem",
    "InteractionState",
    "LayoutSpec",
    "SelectionPredicate",
    "SelectionState",
    "TraceSelectionSpec",
    "TraceSpec",
    "VizEngine",
    "VizHandleEntry",
    "VizHandleStore",
    "decode_spec",
    "encode_spec",
]
