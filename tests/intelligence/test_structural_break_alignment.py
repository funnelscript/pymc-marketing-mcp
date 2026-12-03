"""Regression cases for correct temporal attribution of structural breaks."""
from __future__ import annotations

import numpy as np
import pandas as pd

from marketing_mcp.intelligence.statistical.break_detection import detect_structural_breaks


def test_break_date_follows_filtered_and_sorted_observations():
    dates = pd.date_range("2025-01-06", periods=40, freq="W-MON")
    df = pd.DataFrame({"date": dates, "revenue": [100.0] * 20 + [300.0] * 20})
    df.loc[2, "revenue"] = np.nan
    shuffled = df.sample(frac=1.0, random_state=42)
    issues = detect_structural_breaks(shuffled, "date", "revenue")
    assert len(issues) == 1
    assert pd.Timestamp(issues[0].evidence["break_date"]) == dates[20]
    assert issues[0].evidence["break_index"] == 19


def test_minimum_size_segments_include_final_valid_split():
    dates = pd.date_range("2025-01-06", periods=16, freq="W-MON")
    df = pd.DataFrame({"date": dates, "revenue": [100.0] * 8 + [300.0] * 8})
    issues = detect_structural_breaks(df, "date", "revenue", min_segment_size=8)
    assert len(issues) == 1
    assert pd.Timestamp(issues[0].evidence["break_date"]) == dates[8]
