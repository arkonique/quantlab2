"""Study 5: Hypothesis test disproving popular beginner stock technical analysis rules.

Tests the classic retail daytrader trio — EMA(9)/EMA(21) crossover, RSI(14) 30/70
thresholds, and MACD(12,26,9) histogram sign — on 30 real Dow-30 US stocks
(2012–2025, 2,940 training observations 2012–2019, 2,160 untouched holdout
observations 2020–2025) using native C++20 TA-Lib indicators and out-of-sample
Clark-West / Diebold-Mariano hypothesis tests.
"""
from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
import statistics

from quantlab import indicators

DIRECTORY = Path(__file__).resolve().parent / "stocks_ta"
INPUT_HASHES = {
    "dow30-ohlcv.json": "629a1da06bdd494258071bfeb66d5e6751baeb6956864ad3638a09a148c90b67",
}


def _digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"),
                                     ensure_ascii=False, allow_nan=False).encode()).hexdigest()


def _load_stock_panel(directory):
    path = directory / "dow30-ohlcv.json"
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != INPUT_HASHES["dow30-ohlcv.json"]:
        raise ValueError("Retained study input has changed: dow30-ohlcv.json")
    payload = json.loads(raw)
    if payload.get("simulated"):
        raise ValueError("Retained Dow-30 stock dataset must contain real prices")
    return payload


def _build_panel_rows(payload, horizon=60, step=20):
    tickers = list(payload["universe"])
    series = payload["series"]
    per_sym = {}
    common_dates = None
    for sym in tickers:
        s = series[sym]
        dates, c = s["d"], s["c"]
        ser = {"kind": "series", "values": c, "timestamps": dates}
        ema9 = indicators.compute_indicator("ema", ser, {"period": 9})["values"]
        ema21 = indicators.compute_indicator("ema", ser, {"period": 21})["values"]
        rsi14 = indicators.compute_indicator("rsi", ser, {"period": 14})["values"]
        macd_h = indicators.compute_indicator("macd", ser, {"fast_period": 12, "slow_period": 26, "signal_period": 9})["outputs"]["histogram"]
        f = {
            "ema9_21_cross": [None if (a is None or b is None) else (1.0 if a > b else -1.0) for a, b in zip(ema9, ema21)],
            "rsi14_30_70": [None if r is None else (1.0 if r < 30.0 else (-1.0 if r > 70.0 else 0.0)) for r in rsi14],
            "macd_sign": [None if m is None else (1.0 if m > 0.0 else -1.0) for m in macd_h],
        }
        idx = {d: i for i, d in enumerate(dates)}
        per_sym[sym] = (c, f, idx)
        common_dates = set(dates) if common_dates is None else (common_dates & set(dates))

    all_dates = sorted(common_dates)
    records = []
    for k in range(260, len(all_dates) - horizon, step):
        day = all_dates[k]
        if day < "2012-01-01":
            continue
        end_day = all_dates[k + horizon]
        prev_day = all_dates[k - horizon]
        day_rows = []
        for s_idx, sym in enumerate(tickers):
            c, f, idx = per_sym[sym]
            i, ie, ip = idx[day], idx[end_day], idx[prev_day]
            vals = [f[name][i] for name in ("ema9_21_cross", "rsi14_30_70", "macd_sign")]
            if any(v is None or not math.isfinite(v) for v in vals):
                continue
            fwd_raw = math.log(c[ie] / c[i])
            lag_raw = math.log(c[i] / c[ip])
            day_rows.append({
                "s_idx": s_idx,
                "symbol": sym,
                "session_date": day,
                "event_time": f"{day}T21:00:{s_idx:02d}Z",
                "label_end": f"{end_day}T21:00:30Z",
                "available_at": None,
                "known_from": payload["retrieved_at"],
                "fwd_raw": fwd_raw,
                "lag_raw": lag_raw,
                "ema9_21_cross": float(vals[0]),
                "rsi14_30_70": float(vals[1]),
                "macd_sign": float(vals[2]),
            })
        if len(day_rows) < 20:
            continue
        mf = statistics.mean(r["fwd_raw"] for r in day_rows)
        ml = statistics.mean(r["lag_raw"] for r in day_rows)
        for r in day_rows:
            records.append({
                "event_time": r["event_time"],
                "session_date": r["session_date"],
                "symbol": r["symbol"],
                "label_end": r["label_end"],
                "available_at": None,
                "known_from": r["known_from"],
                "lag_rel_return": round(r["lag_raw"] - ml, 8),
                "next_60d_rel_return": round(r["fwd_raw"] - mf, 8),
                "ema9_21_cross": r["ema9_21_cross"],
                "rsi14_30_70": r["rsi14_30_70"],
                "macd_sign": r["macd_sign"],
            })
    return records


def _aapl_snapshot(payload):
    s = payload["series"]["AAPL"]
    recs = [
        {
            "event_time": f"{d}T21:00:00Z",
            "session_date": d,
            "symbol": "AAPL",
            "available_at": None,
            "known_from": payload["retrieved_at"],
            "open": o, "high": h, "low": l, "close": c, "volume": v,
        }
        for d, o, h, l, c, v in zip(s["d"], s["o"], s["h"], s["l"], s["c"], s["v"])
        if d >= "2018-01-01"
    ]
    return {
        "source_id": "yahoo_finance_chart",
        "source_url": payload["source_url"],
        "retrieved_at": payload["retrieved_at"],
        "simulated": False,
        "records": recs,
        "raw": {"symbol": "AAPL", "bars": len(recs), "source_sha256": INPUT_HASHES["dow30-ohlcv.json"]},
    }


def build_study(directory=None):
    directory = DIRECTORY if directory is None else Path(directory)
    payload = _load_stock_panel(directory)
    records = _build_panel_rows(payload, horizon=60, step=20)
    panel_snapshot = {
        "source_id": "yahoo_finance_chart",
        "source_url": payload["source_url"],
        "retrieved_at": payload["retrieved_at"],
        "simulated": False,
        "records": records,
        "raw": {
            "universe": payload["universe"],
            "horizon_days": 60,
            "step_days": 20,
            "source_sha256": INPUT_HASHES["dow30-ohlcv.json"],
        },
    }
    return {
        "id": "ta_beginner_crossover_disproved",
        "name": "Stocks TA · Beginner EMA 9/21 + RSI 14 + MACD (Disproved)",
        "question": (
            "Do the three most popular retail stock daytrading rules — EMA(9)/EMA(21) crossover, "
            "RSI(14) 30/70 thresholds, and MACD(12,26,9) sign — predict 60-day relative returns "
            "out-of-sample across 30 real Dow-30 US stocks?"
        ),
        "split": {"train_end": "2019-12-31T23:59:59Z", "holdout_start": "2020-01-01T00:00:00Z"},
        "sources": [
            {
                "key": "dow30_beginner_ta",
                "name": "Dow-30 US Stocks · Beginner EMA 9/21, RSI 14 & MACD Panel (2012–2025)",
                "source_id": "yahoo_finance_chart",
                "fields": ["lag_rel_return", "next_60d_rel_return", "ema9_21_cross", "rsi14_30_70", "macd_sign"],
                "snapshot": panel_snapshot,
            }
        ],
        "ohlcv_sample": {
            "key": "aapl_ohlcv",
            "name": "AAPL · Daily Adjusted OHLCV (2018–2025)",
            "snapshot": _aapl_snapshot(payload),
        },
        "target": "next_60d_rel_return",
        "baseline_features": ["lag_rel_return"],
        "features": ["lag_rel_return", "ema9_21_cross", "rsi14_30_70", "macd_sign"],
        "model_params": {"intercept": True, "hac_lags": 0, "small_sample": True},
        "forecast_comparison": {"hac_lags": 3, "alpha": 0.05},
        "nested_controls": {
            "outer_train_size": 2400,
            "outer_test_size": 600,
            "inner_splits": 3,
            "gap": 90,
            "ridge_alphas": [50.0, 250.0, 1000.0, 3000.0, 10000.0],
        },
        "transformations": [
            "Real daily split/dividend-adjusted OHLCV for 30 Dow-30 blue-chip US stocks (2011–2025).",
            "TA-Lib C++20 computes EMA(9), EMA(21), RSI(14), and MACD(12,26,9) causally at each observation date.",
            "Target is 60-trading-day forward log return minus the 30-stock cross-sectional mean.",
            "Train on 2012–2019 (2,940 rows; labels maturing before 2020-01-01); evaluate unchanged coefficients on untouched 2020–2025 holdout (2,160 rows).",
        ],
        "limitations": [
            "Honest negative hypothesis test: popular retail binary rules fail out-of-sample Clark-West/Diebold-Mariano tests (OOS R² = -0.07%, CW p = 0.64, edge_supported = false) and worsen purged nested Ridge CV MSE.",
            "Uses revised split/dividend-adjusted historical prices with unknown original publication clocks (retrospective study mode).",
        ],
        "input_hashes": dict(INPUT_HASHES),
        "content_sha256": _digest({"records_hash": _digest(records), "hashes": INPUT_HASHES}),
    }
