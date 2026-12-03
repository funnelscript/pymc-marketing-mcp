"""Dirty RFM inputs fail before Bayesian sampling."""
from __future__ import annotations

import pandas as pd
import pytest

from marketing_mcp.adapters.clv_adapter import CLVAdapter
from marketing_mcp.errors import DomainError


@pytest.mark.parametrize(
    "model_type,column,value",
    [
        ("bg_nbd", "frequency", 1.5),
        ("bg_nbd", "frequency", float("nan")),
        ("bg_nbd", "frequency", "bad"),
        ("bg_nbd", "recency", float("inf")),
        ("bg_nbd", "recency", 40),
        ("bg_nbd", "T", 0),
        ("bg_nbd", "customer_id", None),
        ("bg_nbd", "customer_id", " "),
        ("gamma_gamma", "frequency", 2.5),
        ("gamma_gamma", "monetary_value", 0),
        ("gamma_gamma", "monetary_value", float("inf")),
        ("gamma_gamma", "monetary_value", float("nan")),
        ("shifted_beta_geo", "recency", -1),
        ("shifted_beta_geo", "recency", 31),
        ("shifted_beta_geo", "T", 0),
        ("shifted_beta_geo", "recency", 1.5),
        ("shifted_beta_geo", "cohort", None),
    ],
)
def test_dirty_rfm_rejected_with_typed_error(model_type, column, value):
    row = {"customer_id": "qa-customer", "frequency": 2, "recency": 10,
           "T": 30, "monetary_value": 25.0, "cohort": "qa"}
    row[column] = value
    with pytest.raises(DomainError) as exc:
        CLVAdapter().normalize_data(pd.DataFrame([row]), model_type, {})
    assert exc.value.code == "INVALID_RFM_DATA"


def test_repeat_purchase_zero_frequency_has_zero_recency():
    df = pd.DataFrame([{"customer_id": "qa", "frequency": 0, "recency": 4, "T": 10}])
    with pytest.raises(DomainError) as exc:
        CLVAdapter().normalize_data(df, "bg_nbd", {})
    assert exc.value.code == "INVALID_RFM_DATA"
