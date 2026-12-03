import pandas as pd

from marketing_mcp.domain.datasets.validation import validate_mmm_dataset


def test_validation_flags_duplicate_periods_and_negative_spend():
    df = pd.DataFrame(
        {
            "date": ["2026-01-05", "2026-01-05", "2026-01-19"],
            "revenue": [10, 12, 13],
            "meta": [1, -2, 3],
        }
    )
    findings = validate_mmm_dataset(df, "date", "revenue", ["meta"], [])
    codes = {f.code for f in findings}
    assert "DUPLICATE_PERIOD" in codes
    assert "NEGATIVE_MEDIA" in codes


def test_validation_detects_high_channel_correlation():
    n = 60
    df = pd.DataFrame(
        {
            "date": pd.date_range("2025-01-06", periods=n, freq="W-MON"),
            "revenue": range(n),
            "meta": range(n),
            "tiktok": [x * 2 for x in range(n)],
        }
    )
    findings = validate_mmm_dataset(df, "date", "revenue", ["meta", "tiktok"], [])
    assert any(f.code == "HIGH_CHANNEL_CORRELATION" for f in findings)


def _valid_base_df(n: int = 60) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "date": pd.date_range("2025-01-06", periods=n, freq="W-MON"),
            "revenue": [1000.0 + i * 10 for i in range(n)],
            "meta": [100.0 + (i % 5) * 20 for i in range(n)],
            "promo_flag": [i % 2 for i in range(n)],
        }
    )


def test_validation_rejects_nonnumeric_control_and_mixed_text():
    df = _valid_base_df()
    df["promo_flag"] = df["promo_flag"].astype(object)
    df.loc[4, "promo_flag"] = "bad"
    df.loc[5, "promo_flag"] = "12abc"
    findings = validate_mmm_dataset(df, "date", "revenue", ["meta"], ["promo_flag"])
    errors = [f for f in findings if f.severity == "error"]
    assert any(f.code == "NON_NUMERIC_CONTROL" and f.evidence.get("column") == "promo_flag" for f in errors)
    err = next(f for f in errors if f.code == "NON_NUMERIC_CONTROL")
    assert err.evidence.get("count") == 2
    assert "bad" not in str(err.evidence)


def test_validation_rejects_nonfinite_values_in_target_media_and_control():
    for col in ("revenue", "meta", "promo_flag"):
        df = _valid_base_df()
        df[col] = df[col].astype(float)
        df.loc[3, col] = float("inf")
        findings = validate_mmm_dataset(df, "date", "revenue", ["meta"], ["promo_flag"])
        errors = [f for f in findings if f.severity == "error"]
        assert any(f.code == "NON_FINITE_VALUES" and f.evidence.get("column") == col for f in errors), (
            f"Expected NON_FINITE_VALUES for {col}, got {errors}"
        )


def test_validation_rejects_nonnumeric_target():
    df = _valid_base_df()
    df["revenue"] = df["revenue"].astype(object)
    df.loc[2, "revenue"] = "not_a_number"
    findings = validate_mmm_dataset(df, "date", "revenue", ["meta"], ["promo_flag"])
    errors = [f for f in findings if f.severity == "error"]
    assert any(f.code == "NON_NUMERIC_TARGET" and f.evidence.get("column") == "revenue" for f in errors)


def test_validation_allows_negative_numeric_controls_and_zero_spend():
    df = _valid_base_df()
    df["meta"] = [0.0 if i % 4 == 0 else 100.0 + i for i in range(len(df))]
    df["promo_flag"] = [(-1.5 if i % 2 == 0 else 2.5) for i in range(len(df))]
    findings = validate_mmm_dataset(df, "date", "revenue", ["meta"], ["promo_flag"])
    errors = [f for f in findings if f.severity == "error"]
    assert errors == [], f"Zero spend and negative numeric controls should be valid, got {errors}"
