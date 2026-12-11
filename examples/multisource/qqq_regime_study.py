"""Build Study 8: Nasdaq-100 (QQQ) Risk Regimes, Implied-Volatility Term Structure, and Cash-Account Defense.

Uses 100% cash-account-eligible retail ETFs (QQQ and SHY, buyable on Questrade / IBKR without margin)
paired with FRED CBOE implied-volatility term structure (VXNCLS, VIXCLS, VXVCLS) across 2009–2026.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import hashlib
import json
import math
from pathlib import Path

from quantlab import indicators

DIRECTORY = Path(__file__).resolve().parent / "qqq_regime"
INPUT_HASHES = {
    "tiingo-qqq-shy.json": "e223023e10501e56610ff54dc155745d51ce03e01d806c26aa10177fc6b5a8b9",
    "fred-equity-vol-term.json": "e7b98e67e2a3eda84cbf1938f8a169854e3660a0604ecfcb8c7f233067debdde",
    "plan.json": "b3c3c9da48b2c5239d3179abdabebf67bdf92211d2946a4d3ff33979a6b45e07",
}
SOURCES = (
    ("qqq_har_ta", "Tiingo · QQQ & SHY Retail Cash-Account HAR-RV & TA-Lib Panel", "tiingo-qqq-shy.json",
     ["qqq_adj_close", "shy_adj_close", "lrv1", "lrv5", "lrv21", "lpk5", "lnatr14", "lbbw20",
      "ema50_200_spread", "fwd_lrv21", "fwd_rv21", "qqq_fwd_ret5", "shy_fwd_ret5"],
     "https://www.tiingo.com/documentation/end-of-day"),
    ("fred_vol_term", "FRED · CBOE VXN, VIX & VIX3M Implied-Volatility Term Structure", "fred-equity-vol-term.json",
     ["vxn_level", "vix_level", "vxv_level", "lvxn", "vts", "vxn_vix"],
     "https://fred.stlouisfed.org/docs/api/fred/"),
)


def _digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"),
                                     ensure_ascii=False, allow_nan=False).encode()).hexdigest()


def _load(filename, directory):
    content = (directory / filename).read_bytes()
    if hashlib.sha256(content).hexdigest() != INPUT_HASHES[filename]:
        raise ValueError("Retained study input has changed: " + filename)
    return json.loads(content)


def _day(value):
    return date.fromisoformat(value[:10])


def _clock(day):
    return day.isoformat() + "T21:00:00Z"


def _asof(dmap, target_day, max_back=5):
    for lag in range(max_back + 1):
        d = target_day - timedelta(days=lag)
        if d in dmap:
            return d, dmap[d]
    return None, None


def _validate_raw(etf_data, fred_data):
    expected_etf = [
        (r["date"][:10], sym, float(r["adjClose"]), float(r["adjHigh"]), float(r["adjLow"]))
        for sym in ("QQQ", "SHY")
        for r in etf_data["raw"][sym]
    ]
    actual_etf = [(r["event_time"], r["symbol"], r["adjClose"], r["adjHigh"], r["adjLow"]) for r in etf_data["records"]]
    if expected_etf != actual_etf:
        raise ValueError("Tiingo QQQ/SHY observations differ from retained provider response")

    expected_fred = [
        (d[:10], sid, float(v))
        for sid in ("VXNCLS", "VIXCLS", "VXVCLS")
        for d, v in fred_data["raw"][sid]
    ]
    actual_fred = [(r["event_time"], r["series"], r["value"]) for r in fred_data["records"]]
    if expected_fred != actual_fred:
        raise ValueError("FRED volatility term-structure observations differ from retained provider response")

    for src in (etf_data, fred_data):
        if src.get("simulated") or any(r.get("available_at") is not None for r in src["records"]):
            raise ValueError("Retained study must preserve real observations and unknown publication clocks")


def _qqq_ohlcv_snapshot(etf_data):
    recs = [
        {
            "event_time": f"{r['date'][:10]}T21:00:00Z",
            "session_date": r["date"][:10],
            "symbol": "QQQ",
            "available_at": None,
            "known_from": etf_data["fetched_at"],
            "open": float(r["adjOpen"]),
            "high": float(r["adjHigh"]),
            "low": float(r["adjLow"]),
            "close": float(r["adjClose"]),
            "volume": float(r["adjVolume"]),
        }
        for r in etf_data["raw"]["QQQ"]
        if r["date"][:10] >= "2020-01-01"
    ]
    return {
        "source_id": "tiingo_eod",
        "simulated": False,
        "fetched_at": etf_data["fetched_at"],
        "request": etf_data["request"],
        "records": recs,
        "raw": {"symbol": "QQQ", "bars": len(recs), "original_input_sha256": INPUT_HASHES["tiingo-qqq-shy.json"]},
        "warnings": etf_data.get("warnings", []),
    }


def _build_etf_metrics(raw_rows, compute_ta=True):
    rows = sorted(raw_rows, key=lambda r: r["date"][:10])
    dts = [_day(r["date"]) for r in rows]
    o = [float(r["adjOpen"]) for r in rows]
    h = [float(r["adjHigh"]) for r in rows]
    l = [float(r["adjLow"]) for r in rows]
    c = [float(r["adjClose"]) for r in rows]
    v = [float(r["adjVolume"]) for r in rows]
    ts = [d.isoformat() for d in dts]
    if compute_ta:
        ser = {"kind": "series", "values": c, "timestamps": ts}
        ohlcv = {"kind": "ohlcv", "open": o, "high": h, "low": l, "close": c, "volume": v, "timestamps": ts}
        ema50 = indicators.compute_indicator("ema", ser, {"period": 50})["values"]
        ema200 = indicators.compute_indicator("ema", ser, {"period": 200})["values"]
        natr14 = indicators.compute_indicator("natr", ohlcv, {"period": 14})["values"]
        bbw20 = indicators.compute_indicator("bollinger_bandwidth", ser, {"period": 20, "std_mult": 2.0})["values"]
    else:
        ema50 = ema200 = natr14 = bbw20 = [None] * len(c)

    dret = [None] + [math.log(c[i] / c[i - 1]) if c[i] > 0 and c[i - 1] > 0 else None for i in range(1, len(c))]
    pk = [math.sqrt((math.log(h[i] / l[i]) ** 2) / (4.0 * math.log(2.0)) * 252.0) if h[i] > l[i] > 0 else None for i in range(len(c))]

    out = {}
    for i, d in enumerate(dts):
        rv1 = max(abs(dret[i]) * math.sqrt(252.0), 0.005) if dret[i] is not None else None
        rv5 = (math.sqrt(sum(dret[j] ** 2 for j in range(i - 4, i + 1)) * 252.0 / 5.0)
               if i >= 5 and all(dret[j] is not None for j in range(i - 4, i + 1)) else None)
        rv21 = (math.sqrt(sum(dret[j] ** 2 for j in range(i - 20, i + 1)) * 252.0 / 21.0)
                if i >= 21 and all(dret[j] is not None for j in range(i - 20, i + 1)) else None)
        fwd_rv21 = (math.sqrt(sum(dret[j] ** 2 for j in range(i + 1, i + 22)) * 252.0 / 21.0)
                    if i + 21 < len(dts) and all(dret[j] is not None for j in range(i + 1, i + 22)) else None)
        pk5 = (sum(pk[j] for j in range(i - 4, i + 1)) / 5.0
               if i >= 5 and all(pk[j] is not None for j in range(i - 4, i + 1)) else None)
        fwd_ret5 = math.log(c[i + 5] / c[i]) if i + 5 < len(dts) and c[i] > 0 and c[i + 5] > 0 else None
        out[d] = {
            "close": c[i], "rv1": rv1, "rv5": rv5, "rv21": rv21, "fwd_rv21": fwd_rv21,
            "fwd_end": dts[i + 21] if i + 21 < len(dts) else None,
            "pk5": pk5, "natr14": natr14[i], "bbw20": bbw20[i],
            "ema50": ema50[i], "ema200": ema200[i], "fwd_ret5": fwd_ret5,
        }
    return out


def build_study(directory=None):
    directory = DIRECTORY if directory is None else Path(directory)
    plan = _load("plan.json", directory)
    etf_data = _load("tiingo-qqq-shy.json", directory)
    fred_data = _load("fred-equity-vol-term.json", directory)
    _validate_raw(etf_data, fred_data)

    qqq_m = _build_etf_metrics(etf_data["raw"]["QQQ"], compute_ta=True)
    shy_m = _build_etf_metrics(etf_data["raw"]["SHY"], compute_ta=False)
    fred_m = {sid: {_day(d): float(v) for d, v in fred_data["raw"][sid]} for sid in ("VXNCLS", "VIXCLS", "VXVCLS")}

    retrieved = max(datetime.fromisoformat(s["fetched_at"].replace("Z", "+00:00")) for s in (etf_data, fred_data))
    stamp = retrieved.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")

    rows = []
    cursor = date.fromisoformat(plan["first_feature_date"])
    last_friday = date(2026, 10, 30)
    while cursor <= last_friday:
        d_px, q = _asof(qqq_m, cursor, max_back=3)
        _, sh = _asof(shy_m, cursor, max_back=3)
        _, vxn = _asof(fred_m["VXNCLS"], cursor, max_back=4)
        _, vix = _asof(fred_m["VIXCLS"], cursor, max_back=4)
        _, vxv = _asof(fred_m["VXVCLS"], cursor, max_back=4)
        if (q is not None and sh is not None and None not in (vxn, vix, vxv)
                and None not in (q["rv1"], q["rv5"], q["rv21"], q["fwd_rv21"], q["fwd_end"],
                                 q["pk5"], q["natr14"], q["bbw20"], q["ema50"], q["ema200"],
                                 q["fwd_ret5"], sh["fwd_ret5"])
                and min(q["rv1"], q["rv5"], q["rv21"], q["fwd_rv21"], q["pk5"], q["natr14"], q["bbw20"], q["ema200"], vxn, vix, vxv) > 1e-8):
            rows.append({
                "event_time": _clock(cursor),
                "label_end": _clock(q["fwd_end"]),
                "decision_date": cursor.isoformat(),
                "price_date": d_px.isoformat(),
                "forward_end_date": q["fwd_end"].isoformat(),
                "available_at": None,
                "source_available_at": None,
                "retrieved_at": stamp,
                "known_from": stamp,
                "simulated": False,
                "qqq_adj_close": round(q["close"], 6),
                "shy_adj_close": round(sh["close"], 6),
                "lrv1": round(math.log(q["rv1"]), 8),
                "lrv5": round(math.log(q["rv5"]), 8),
                "lrv21": round(math.log(q["rv21"]), 8),
                "lpk5": round(math.log(q["pk5"]), 8),
                "lnatr14": round(math.log(q["natr14"]), 8),
                "lbbw20": round(math.log(q["bbw20"]), 8),
                "ema50_200_spread": round((q["ema50"] - q["ema200"]) / q["ema200"], 8),
                "fwd_lrv21": round(math.log(q["fwd_rv21"]), 8),
                "fwd_rv21": round(q["fwd_rv21"], 8),
                "qqq_fwd_ret5": round(q["fwd_ret5"], 8),
                "shy_fwd_ret5": round(sh["fwd_ret5"], 8),
                "vxn_level": round(vxn, 6),
                "vix_level": round(vix, 6),
                "vxv_level": round(vxv, 6),
                "lvxn": round(math.log(vxn / 100.0), 8),
                "vts": round(math.log(vix / vxv), 8),
                "vxn_vix": round(math.log(vxn / vix), 8),
            })
        cursor += timedelta(days=7)

    if len(rows) < 920:
        raise ValueError("Expected at least 920 weekly QQQ risk-regime observations across 2009–2026")

    sources = []
    for (key, name, filename, fields, documentation), original in zip(SOURCES, (etf_data, fred_data)):
        source_stamp = original["fetched_at"]
        selected = [{
            **{field: row[field] for field in fields},
            "event_time": row["event_time"],
            "label_end": row["label_end"],
            "decision_date": row["decision_date"],
            "available_at": None,
            "known_from": source_stamp,
            "retrieved_at": source_stamp,
            **{field + "_available_at": None for field in fields},
        } for row in rows]
        sources.append({
            "key": key,
            "name": name,
            "source_id": original["source_id"],
            "fields": fields,
            "input_file": "qqq_regime/" + filename,
            "input_sha256": INPUT_HASHES[filename],
            "original_raw_sha256": _digest(original["raw"]),
            "documentation": documentation,
            "snapshot": {
                "source_id": original["source_id"],
                "simulated": False,
                "records": selected,
                "fetched_at": source_stamp,
                "request": original["request"],
                "raw": {
                    "original_input_sha256": INPUT_HASHES[filename],
                    "original_raw_sha256": _digest(original["raw"]),
                    "plan_sha256": INPUT_HASHES["plan.json"],
                    "raw_observations": len(original["records"]),
                    "transformations": plan["transformations"],
                },
                "warnings": original.get("warnings", []) + [
                    "Weekly retrospective alignment; event_time is the Friday decision anchor, not an evidenced revision clock."
                ],
                "provenance": {
                    "study_id": plan["id"],
                    "original_raw_sha256": _digest(original["raw"]),
                    "publication_clock": "unknown",
                    "frequency": "weekly",
                    "documentation": documentation,
                },
            },
        })

    # Strictly non-overlapping 5-week panel (step=5 weeks = 35 calendar days >= 21 trading days even with holidays -> 0 overlapping pairs)
    step5_src = rows[::5]
    if any(a["forward_end_date"] > b["price_date"] for a, b in zip(step5_src, step5_src[1:])):
        raise ValueError("5-week QQQ volatility subsample unexpectedly contains overlapping 21-trading-day horizons")
    monthly_fields = ["lrv1", "lrv5", "lrv21", "lvxn", "vts", "vxn_vix", "lpk5", "ema50_200_spread", "fwd_lrv21", "fwd_rv21"]
    monthly_rows = [{
        **{field: row[field] for field in monthly_fields},
        "event_time": row["event_time"],
        "label_end": row["label_end"],
        "decision_date": row["decision_date"],
        "price_date": row["price_date"],
        "forward_end_date": row["forward_end_date"],
        "available_at": None,
        "known_from": stamp,
        "retrieved_at": stamp,
        **{field + "_available_at": None for field in monthly_fields},
    } for row in step5_src]
    monthly_snapshot = {
        "source_id": "qqq_cash_regime",
        "simulated": False,
        "fetched_at": stamp,
        "request": {"panel": "strictly_non_overlapping_5w", "step_weeks": 5},
        "records": monthly_rows,
        "raw": {"step_weeks": 5, "observations": len(monthly_rows), "overlapping_pairs": 0, "plan_sha256": INPUT_HASHES["plan.json"]},
        "warnings": ["Strictly non-overlapping 5-week subsample (verified 0 overlapping 21-trading-day pairs)."],
    }

    return {
        "id": plan["id"],
        "name": plan["name"],
        "question": plan["question"],
        "scope": plan["scope"],
        "sources": sources,
        "monthly_panel": {
            "key": "qqq_vol_monthly",
            "name": "QQQ Volatility · Strictly Non-Overlapping 5-Week Panel (2009–2026)",
            "fields": monthly_fields,
            "snapshot": monthly_snapshot,
        },
        "ohlcv_sample": {
            "key": "qqq_ohlcv",
            "name": "QQQ · Daily Adjusted OHLCV (2020–2026)",
            "snapshot": _qqq_ohlcv_snapshot(etf_data),
        },
        "records": rows,
        "features": plan["augmented_features"],
        "baseline_features": plan["baseline_features"],
        "vxn_baseline_features": plan["vxn_baseline_features"],
        "target": plan["target"],
        "split": {"train_end": "2021-12-31T23:59:59Z", "holdout_start": "2022-01-01T00:00:00Z"},
        "model_params": plan["fit"],
        "forecast_comparison": plan["forecast_comparison"],
        "nested_controls": plan["nested_controls"],
        "directional_hypothesis": plan["directional_hypothesis"],
        "plan": plan,
        "plan_sha256": INPUT_HASHES["plan.json"],
        "limitations": plan["limitations"],
        "transformations": plan["transformations"],
        "units": {
            "qqq_adj_close": "USD per share (split/dividend-adjusted QQQ)",
            "shy_adj_close": "USD per share (split/dividend-adjusted SHY 1–3Y T-Bill ETF)",
            "lrv1": "log annualized 1-day QQQ volatility (0.5% floor)",
            "lrv5": "log annualized 5-trading-day QQQ realized volatility",
            "lrv21": "log annualized 21-trading-day QQQ realized volatility",
            "lpk5": "log 5-day average annualized Parkinson high-low range volatility",
            "ema50_200_spread": "(EMA50 - EMA200) / EMA200 trend spread",
            "fwd_lrv21": "log annualized forward 21-trading-day QQQ realized volatility (target)",
            "lvxn": "log(CBOE VXN / 100)",
            "vts": "log(VIX / VXV) S&P 500 implied volatility term-structure slope",
            "vxn_vix": "log(VXN / VIX) Nasdaq-100 vs S&P 500 implied volatility spread",
        },
        "input_hashes": dict(INPUT_HASHES),
        "content_sha256": _digest({"records_hash": _digest(rows), "monthly_hash": _digest(monthly_rows), "hashes": INPUT_HASHES}),
    }


if __name__ == "__main__":
    study = build_study()
    print(json.dumps({
        "id": study["id"],
        "sources": len(study["sources"]),
        "weekly_rows": len(study["records"]),
        "monthly_rows": len(study["monthly_panel"]["snapshot"]["records"]),
        "training_rows": sum(row["label_end"] <= study["split"]["holdout_start"] for row in study["records"]),
        "holdout_rows": sum(row["event_time"] >= study["split"]["holdout_start"] for row in study["records"]),
        "all_publication_times_unknown": all(row["available_at"] is None for row in study["records"]),
    }))
