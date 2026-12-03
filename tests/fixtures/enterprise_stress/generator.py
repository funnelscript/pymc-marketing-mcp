"""Deterministic generator for the T1 enterprise stress-test reproduction corpus."""

from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
from typing import Any

import pandas as pd

GENERATOR_VERSION = "1.0.0"
DEFAULT_SEED = 20261202
OUT_DIR = Path(__file__).resolve().parent


def build_base_weekly_df(n: int = 110) -> pd.DataFrame:
    dates = pd.date_range("2023-01-02", periods=n, freq="W-MON")
    rows = []
    for i, d in enumerate(dates):
        rows.append(
            {
                "date": d.strftime("%Y-%m-%d"),
                "revenue": 10000 + (173 * i) % 4500,
                "meta": 1000 + (37 * i) % 500,
                "google": 1500 + (59 * i) % 700,
                "promo": i % 2,
            }
        )
    return pd.DataFrame(rows)


def build_long_form_repro_df() -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "date": "2025-01-01",
                "platform": "Meta",
                "spend": 100,
                "impressions": 1000,
                "clicks": 20,
                "conversions": 2,
                "revenue": 200,
                "ctr": 0.02,
                "roas": 2.0,
                "country": "EG",
            },
            {
                "date": "2025-01-01",
                "platform": "Meta",
                "spend": 200,
                "impressions": 3000,
                "clicks": 30,
                "conversions": 3,
                "revenue": 300,
                "ctr": 0.01,
                "roas": 1.5,
                "country": "EG",
            },
            {
                "date": "2025-01-01",
                "platform": "Google",
                "spend": 50,
                "impressions": 500,
                "clicks": 25,
                "conversions": 5,
                "revenue": 250,
                "ctr": 0.05,
                "roas": 5.0,
                "country": "EG",
            },
            {
                "date": "2025-01-03",
                "platform": "Meta",
                "spend": 100,
                "impressions": 1000,
                "clicks": 10,
                "conversions": 1,
                "revenue": 100,
                "ctr": 0.01,
                "roas": 1.0,
                "country": "EG",
            },
            {
                "date": "2025-01-03",
                "platform": "Google",
                "spend": 0,
                "impressions": 0,
                "clicks": 0,
                "conversions": 0,
                "revenue": 0,
                "ctr": 0.0,
                "roas": 0.0,
                "country": "EG",
            },
        ]
    )


def build_its_df(increment: float = 200.0) -> pd.DataFrame:
    dates = pd.date_range("2025-01-01", periods=60, freq="D")
    rows = []
    for i, d in enumerate(dates):
        control = 1000 + round(80 * math.sin(i / 3)) + 4 * i
        treated = round(0.8 * control + (increment if i >= 40 else 0.0) + (i % 5 - 2) * 3)
        rows.append(
            {
                "date": d.strftime("%Y-%m-%d"),
                "control": control,
                "treated": treated,
            }
        )
    return pd.DataFrame(rows)


def build_bass_df(m: float = 10000.0, p: float = 0.025, q: float = 0.19, periods: int = 60) -> pd.DataFrame:
    dates = pd.date_range("2025-01-01", periods=periods, freq="W-MON")
    cum_prev = 0
    rows = []
    for t, d in enumerate(dates, start=1):
        exp_term = math.exp(-(p + q) * t)
        f_t = (1.0 - exp_term) / (1.0 + (q / p) * exp_term)
        cum_curr = round(m * f_t)
        inc = max(0, cum_curr - cum_prev)
        cum_prev = cum_curr
        rows.append(
            {
                "date": d.strftime("%Y-%m-%d"),
                "period": t,
                "adopters": inc,
                "cumulative_adopters": cum_curr,
            }
        )
    return pd.DataFrame(rows)


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def generate_all(out_dir: Path = OUT_DIR) -> dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    csv_dir = out_dir / "csv"
    csv_dir.mkdir(parents=True, exist_ok=True)

    base = build_base_weekly_df(110)
    files: dict[str, str] = {}

    def _write_df(name: str, df: pd.DataFrame, *, bom: bool = False) -> None:
        path = csv_dir / name
        encoding = "utf-8-sig" if bom else "utf-8"
        text = df.to_csv(index=False)
        data = text.encode(encoding)
        path.write_bytes(data)
        files[name] = _sha256_bytes(data)

    def _write_raw(name: str, raw: str) -> None:
        path = csv_dir / name
        data = raw.encode("utf-8")
        path.write_bytes(data)
        files[name] = _sha256_bytes(data)

    _write_df("mmm_base_110w.csv", base)

    # Mutations
    m_bad_date = base.copy()
    m_bad_date.loc[5, "date"] = "not-a-date"
    _write_df("mut_bad_date.csv", m_bad_date)

    m_dup_date = pd.concat([base.iloc[:10], base.iloc[[5]], base.iloc[10:]], ignore_index=True)
    _write_df("mut_duplicate_date.csv", m_dup_date)

    m_shuffled = base.sample(frac=1.0, random_state=DEFAULT_SEED).reset_index(drop=True)
    _write_df("mut_shuffled_date.csv", m_shuffled)

    m_missing_date = base.drop(index=[10, 25]).reset_index(drop=True)
    _write_df("mut_missing_date.csv", m_missing_date)

    m_neg_spend = base.copy()
    m_neg_spend.loc[3, "meta"] = -50.0
    _write_df("mut_negative_spend.csv", m_neg_spend)

    m_currency = base.copy()
    m_currency["meta"] = m_currency["meta"].astype(str)
    m_currency.loc[2, "meta"] = "$1,250.50"
    _write_df("mut_currency_string.csv", m_currency)

    m_missing_target = base.copy()
    m_missing_target.loc[4, "revenue"] = float("nan")
    _write_df("mut_missing_target.csv", m_missing_target)

    m_bad_control = base.copy()
    m_bad_control["promo_flag"] = m_bad_control["promo"].astype(str)
    m_bad_control.loc[7, "promo_flag"] = "bad"
    _write_df("mut_unknown_control_text.csv", m_bad_control)

    m_outlier = base.copy()
    m_outlier.loc[10, "revenue"] = 1e12
    _write_df("mut_outlier_1e12.csv", m_outlier)

    m_nan_inf = base.copy()
    m_nan_inf.loc[8, "google"] = float("inf")
    _write_df("mut_nan_inf.csv", m_nan_inf)

    m_constant = base.copy()
    m_constant["revenue"] = 5000.0
    m_constant["meta"] = 1000.0
    _write_df("mut_constant_target_spend.csv", m_constant)

    m_collinear = base.copy()
    m_collinear["google"] = m_collinear["meta"] * 2.0
    _write_df("mut_collinear_channels.csv", m_collinear)

    _write_df("mut_short_51w.csv", build_base_weekly_df(51))

    # Incomplete EG/SA panel
    eg = base.iloc[:20].copy()
    eg["country"] = "EG"
    sa = base.iloc[:15].copy()
    sa["country"] = "SA"
    _write_df("mut_incomplete_eg_sa_panel.csv", pd.concat([eg, sa], ignore_index=True))

    _write_df("mut_missing_media.csv", base.drop(columns=["google"]))

    # Duplicate headers & normalized channel collisions
    _write_raw(
        "mut_duplicate_headers.csv",
        "date,revenue,meta,meta,promo\n2023-01-02,10000,1000,1100,0\n2023-01-09,10173,1037,1137,1\n",
    )
    _write_raw(
        "mut_normalized_channel_collision.csv",
        "date,platform,spend,impressions,clicks,conversions,revenue,country\n"
        "2025-01-01,Meta,100,1000,20,2,200,EG\n"
        "2025-01-01,meta ,200,3000,30,3,300,EG\n",
    )

    _write_df("mut_bom_unicode.csv", base.head(10), bom=True)

    lf = build_long_form_repro_df()
    _write_df("long_form_repro.csv", lf)

    lf_zero_denom = lf.copy()
    lf_zero_denom.loc[0, "impressions"] = 0
    lf_zero_denom.loc[0, "spend"] = 0
    _write_df("long_form_zero_denom.csv", lf_zero_denom)

    _write_raw("mut_malformed.csv", 'date,revenue,meta\n2023-01-02,"unclosed,1000\n')

    # RFM invalid fixture
    rfm_invalid = pd.DataFrame(
        [
            {"customer_id": "c1", "frequency": 2, "recency": 10, "T": 20, "monetary_value": 50.0},
            {"customer_id": "c1", "frequency": 1, "recency": 5, "T": 20, "monetary_value": 25.0},
            {"customer_id": "c2", "frequency": -1, "recency": 5, "T": 20, "monetary_value": 10.0},
            {"customer_id": "c3", "frequency": 3, "recency": 25, "T": 20, "monetary_value": 30.0},
            {"customer_id": "c4", "frequency": 1, "recency": 5, "T": 0, "monetary_value": -5.0},
        ]
    )
    _write_df("rfm_invalid.csv", rfm_invalid)

    # ITS & Bass fixtures
    _write_df("its_repro_pos200.csv", build_its_df(200.0))
    _write_df("its_repro_null.csv", build_its_df(0.0))
    _write_df("its_repro_neg200.csv", build_its_df(-200.0))
    _write_df("bass_repro.csv", build_bass_df())

    manifest = {
        "generator_version": GENERATOR_VERSION,
        "seed": DEFAULT_SEED,
        "files": files,
        "cases": [
            {
                "id": "QA-001/014",
                "fixture": "mut_unknown_control_text.csv",
                "expected_invariants": ["nonnumeric control 'bad' must fail validation and fit admission"],
                "expected_error_or_value": "NON_NUMERIC_CONTROL / validation blocked",
            },
            {
                "id": "QA-002/015",
                "fixture": "long_form_repro.csv",
                "expected_invariants": [
                    "daily 2025-01-01 spend=350, revenue=750, clicks=75, impressions=4500",
                    "CTR=75/4500=0.0166666667, ROAS=750/350=2.1428571429",
                    "CTR/ROAS metadata must not say SUM",
                ],
                "expected_error_or_value": {"ctr_day1": 75 / 4500, "roas_day1": 750 / 350, "total_spend": 450},
            },
            {
                "id": "QA-003",
                "fixture": "long_form_repro.csv",
                "expected_invariants": [
                    "W-MON request either rejects incompatible frequency with no child dataset or bins sum to 450",
                    "no empty successful dataset",
                ],
                "expected_error_or_value": "reject or sum(spend)==450",
            },
            {
                "id": "QA-004",
                "fixture": "mmm_base_110w.csv",
                "expected_invariants": ["predict_mmm with spend=-500 must reject before predictive call"],
                "expected_error_or_value": "INVALID_PREDICTION_INPUT / non-INTERNAL error",
            },
            {
                "id": "QA-005",
                "fixture": "mmm_base_110w.csv",
                "expected_invariants": ["optimize_budget with total=100, min=200 must return typed domain error, not INTERNAL"],
                "expected_error_or_value": "INVALID_BUDGET",
            },
            {
                "id": "QA-006",
                "fixture": "mmm_base_110w.csv",
                "expected_invariants": ["predict_mmm must return original-scale units (thousands), not ~0.71564"],
                "expected_error_or_value": "original scale > 1000 with scale metadata",
            },
            {
                "id": "QA-007/008",
                "fixture": "its_repro_pos200.csv",
                "expected_invariants": [
                    "ITS positive increment ~200, cumulative ~4000",
                    "MAP fit must not report degenerate bounds labeled HDI or unconditional approved",
                ],
                "expected_error_or_value": {"increment": 200, "cumulative": 4000},
            },
            {
                "id": "QA-009",
                "fixture": "mmm_base_110w.csv",
                "expected_invariants": ["get_posterior_plots response must stay within serialized budget"],
                "expected_error_or_value": "resource URI or bounded response <= 120000 chars",
            },
            {
                "id": "QA-010",
                "fixture": "mmm_base_110w.csv",
                "expected_invariants": ["compare_models must reject duplicate model IDs consistently with select_best_model"],
                "expected_error_or_value": "INVALID_COMPARISON_INPUT / validation error",
            },
            {
                "id": "QA-011",
                "fixture": "bass_repro.csv",
                "expected_invariants": ["bad Bass/ITS inputs must return typed error, not INTERNAL"],
                "expected_error_or_value": "typed DomainError",
            },
            {
                "id": "QA-012",
                "fixture": "mmm_base_110w.csv",
                "expected_invariants": ["resume_job on completed job must return INVALID_STATE, not INTERNAL"],
                "expected_error_or_value": "INVALID_STATE",
            },
            {
                "id": "QA-013",
                "fixture": "mmm_base_110w.csv",
                "expected_invariants": ["calibrate_mmm with unknown channel must fail with explicit channel error before backend call"],
                "expected_error_or_value": "INVALID_COLUMN / typed validation error",
            },
        ],
    }

    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return manifest


if __name__ == "__main__":
    generate_all()
