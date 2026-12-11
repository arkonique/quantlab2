"""Build Study 7: Crude Oil Realized Volatility, Physical Inventories, and Credit Stress.

Combines four real authenticated API datasets (EIA API v2 Weekly Petroleum Status Report,
FRED API OVXCLS & BAA10Y, Tiingo EOD USO adjusted OHLCV with C++20 TA-Lib indicators, and
CFTC Disaggregated WTI Crude COT) across 2010–2026 without network calls during install.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import hashlib
import json
import math
from pathlib import Path
import statistics

from quantlab import indicators

DIRECTORY = Path(__file__).resolve().parent / "oil_volatility"
INPUT_HASHES = {
    "eia-crude-inventories.json": "e71e03232593871365b139ec17ba685b0d44db813de3a6dade010510ad213c2b",
    "fred-oil-macro.json": "b5ba70e1dbaa5be9c38fd655109dafac181c3efeb3ae66b3d605ab2801195992",
    "tiingo-uso-ohlcv.json": "232ce6eeb3556d953f9f01e80f2595c2d7bcaa14495d8fc38ec2e580337d52f7",
    "cftc-wti-cot.json": "3c91e2592d9332f35f983331eb6c1098fc9e060f06e39d0632a5cb0d726cc997",
    "plan.json": "c8f2abdb9f3c334de8a2e8be1723181ac9b721187603c336c80ada2c075be856",
}
SOURCES = (
    ("uso_har_ta", "Tiingo · USO Daily HAR-RV & TA-Lib Volatility Panel", "tiingo-uso-ohlcv.json",
     ["uso_adj_close", "lrv1", "lrv5", "lrv21", "lpk5", "lnatr14", "lbbw20", "fwd_lrv21", "fwd_rv21", "fwd_ret5"],
     "https://www.tiingo.com/documentation/end-of-day"),
    ("eia_inventories", "EIA · U.S. Commercial & Cushing Crude Inventories", "eia-crude-inventories.json",
     ["us_commercial_crude_mbbl", "cushing_crude_mbbl", "abs_crude_anom", "abs_cush_anom", "crude_anom", "cush_anom"],
     "https://www.eia.gov/opendata/"),
    ("fred_oil_macro", "FRED · CBOE OVX & Moody's BAA10Y Credit Spread", "fred-oil-macro.json",
     ["ovx_level", "lovx", "baa10y"],
     "https://fred.stlouisfed.org/docs/api/fred/"),
    ("cftc_wti_positioning", "CFTC · NYMEX WTI Crude Disaggregated COT", "cftc-wti-cot.json",
     ["cftc_wti_crowding_z", "cftc_wti_mm_net_oi", "cftc_wti_open_interest"],
     "https://publicreporting.cftc.gov/"),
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


def _causal_5y_anomaly(series_dict, target_day):
    """Trailing 5-year same-week seasonal percentage deviation using strictly past years."""
    _, cur = _asof(series_dict, target_day, max_back=6)
    if cur is None:
        return None
    hist = []
    for years_back in range(1, 6):
        ref_day = target_day - timedelta(days=365 * years_back)
        _, val = _asof(series_dict, ref_day, max_back=6)
        if val is None:
            for fwd in range(1, 4):
                val = series_dict.get(ref_day + timedelta(days=fwd))
                if val is not None:
                    break
        if val is not None:
            hist.append(val)
    if len(hist) < 3:
        return None
    mean_5y = statistics.mean(hist)
    return (cur - mean_5y) / abs(mean_5y) if abs(mean_5y) > 1e-9 else None


def _validate_raw(uso, eia, fred, cftc):
    """Verify normalized records agree with retained provider payloads and unknown revision clocks."""
    expected_uso = [(r["date"][:10], float(r["adjClose"]), float(r["adjHigh"]), float(r["adjLow"])) for r in uso["raw"]]
    actual_uso = [(r["event_time"], r["adjClose"], r["adjHigh"], r["adjLow"]) for r in uso["records"]]
    if expected_uso != actual_uso:
        raise ValueError("Tiingo USO observations differ from retained provider response")

    expected_eia = [(r["period"][:10], r["series"], float(r["value"])) for r in eia["raw"]]
    actual_eia = [(r["event_time"], r["series"], r["value"]) for r in eia["records"]]
    if expected_eia != actual_eia:
        raise ValueError("EIA crude inventory observations differ from retained provider response")

    expected_fred = [(d[:10], sid, float(v)) for sid in ("OVXCLS", "BAA10Y") for d, v in fred["raw"][sid]]
    actual_fred = [(r["event_time"], r["series"], r["value"]) for r in fred["records"]]
    if expected_fred != actual_fred:
        raise ValueError("FRED macro observations differ from retained provider response")

    expected_cftc = [
        (r["report_date_as_yyyy_mm_dd"][:10], float(r["open_interest_all"]),
         float(r["m_money_positions_long_all"]), float(r["m_money_positions_short_all"]))
        for r in cftc["raw"]
    ]
    actual_cftc = [
        (r["event_time"], r["open_interest_all"], r["m_money_long"], r["m_money_short"])
        for r in cftc["records"]
    ]
    if expected_cftc != actual_cftc:
        raise ValueError("CFTC WTI COT observations differ from retained provider response")

    for src in (uso, eia, fred, cftc):
        if src.get("simulated") or any(r.get("available_at") is not None for r in src["records"]):
            raise ValueError("Retained study must preserve real observations and unknown publication clocks")


def _uso_ohlcv_snapshot(uso_raw_payload):
    recs = [
        {
            "event_time": f"{r['event_time']}T21:00:00Z",
            "session_date": r["event_time"],
            "symbol": "USO",
            "available_at": None,
            "known_from": uso_raw_payload["fetched_at"],
            "open": r["adjOpen"],
            "high": r["adjHigh"],
            "low": r["adjLow"],
            "close": r["adjClose"],
            "volume": r["adjVolume"],
        }
        for r in uso_raw_payload["records"]
        if r["event_time"] >= "2020-01-01"
    ]
    return {
        "source_id": "tiingo_eod",
        "simulated": False,
        "fetched_at": uso_raw_payload["fetched_at"],
        "request": uso_raw_payload["request"],
        "records": recs,
        "raw": {
            "symbol": "USO",
            "bars": len(recs),
            "original_input_sha256": INPUT_HASHES["tiingo-uso-ohlcv.json"],
        },
        "warnings": uso_raw_payload.get("warnings", []),
    }


def build_study(directory=None):
    """Return source-bound weekly multi-source crude volatility tables and prespecified controls."""
    directory = DIRECTORY if directory is None else Path(directory)
    plan = _load("plan.json", directory)
    uso, eia, fred, cftc = (_load(src[2], directory) for src in SOURCES)
    _validate_raw(uso, eia, fred, cftc)

    # 1. Tiingo USO daily OHLCV -> C++20 TA-Lib NATR(14), BBW(20), HAR-RV, Parkinson range vol
    uso_recs = sorted(uso["records"], key=lambda r: r["event_time"])
    dts = [_day(r["event_time"]) for r in uso_recs]
    o = [r["adjOpen"] for r in uso_recs]
    h = [r["adjHigh"] for r in uso_recs]
    l = [r["adjLow"] for r in uso_recs]
    c = [r["adjClose"] for r in uso_recs]
    v = [r["adjVolume"] for r in uso_recs]
    ts = [d.isoformat() for d in dts]
    ohlcv_in = {"kind": "ohlcv", "open": o, "high": h, "low": l, "close": c, "volume": v, "timestamps": ts}
    ser_in = {"kind": "series", "values": c, "timestamps": ts}
    natr14 = indicators.compute_indicator("natr", ohlcv_in, {"period": 14})["values"]
    bbw20 = indicators.compute_indicator("bollinger_bandwidth", ser_in, {"period": 20, "std_mult": 2.0})["values"]

    dret = [None] + [math.log(c[i] / c[i - 1]) if c[i] > 0 and c[i - 1] > 0 else None for i in range(1, len(c))]
    pk = [
        math.sqrt((math.log(h[i] / l[i]) ** 2) / (4.0 * math.log(2.0)) * 252.0)
        if h[i] > l[i] > 0 else None
        for i in range(len(c))
    ]
    uso_ta = {}
    for i, d in enumerate(dts):
        rv5 = (math.sqrt(sum(dret[j] ** 2 for j in range(i - 4, i + 1)) * 252.0 / 5.0)
               if i >= 5 and all(dret[j] is not None for j in range(i - 4, i + 1)) else None)
        rv21 = (math.sqrt(sum(dret[j] ** 2 for j in range(i - 20, i + 1)) * 252.0 / 21.0)
                if i >= 21 and all(dret[j] is not None for j in range(i - 20, i + 1)) else None)
        fwd_rv21 = (math.sqrt(sum(dret[j] ** 2 for j in range(i + 1, i + 22)) * 252.0 / 21.0)
                    if i + 21 < len(dts) and all(dret[j] is not None for j in range(i + 1, i + 22)) else None)
        fwd_end = dts[i + 21] if i + 21 < len(dts) else None
        fwd_ret5 = math.log(c[i + 5] / c[i]) if i + 5 < len(dts) and c[i] > 0 and c[i + 5] > 0 else None
        pk5 = (sum(pk[j] for j in range(i - 4, i + 1)) / 5.0
               if i >= 5 and all(pk[j] is not None for j in range(i - 4, i + 1)) else None)
        uso_ta[d] = {
            "close": c[i],
            "natr14": natr14[i],
            "bbw20": bbw20[i],
            "rv1": max(abs(dret[i]) * math.sqrt(252.0), 0.005) if dret[i] is not None else None,
            "rv5": rv5,
            "rv21": rv21,
            "fwd_rv21": fwd_rv21,
            "fwd_end": fwd_end,
            "fwd_ret5": fwd_ret5,
            "pk5": pk5,
        }

    # 2. EIA stocks shifted +5 calendar days from Friday report week-ending to Wednesday 10:30 ET release
    eia_by_series = {"WCESTUS1": {}, "W_EPC0_SAX_YCUOK_MBBL": {}}
    for r in eia["records"]:
        if r["series"] in eia_by_series:
            eia_by_series[r["series"]][_day(r["event_time"]) + timedelta(days=5)] = r["value"]

    # 3. FRED daily OVXCLS and BAA10Y
    fred_by_series = {"OVXCLS": {}, "BAA10Y": {}}
    for r in fred["records"]:
        if r["series"] in fred_by_series:
            fred_by_series[r["series"]][_day(r["event_time"])] = r["value"]

    # 4. CFTC WTI Disaggregated COT shifted +3 calendar days from Tuesday report to Friday 15:30 ET release
    cot_by_day = {}
    for r in cftc["records"]:
        d = _day(r["event_time"])
        oi = r["open_interest_all"]
        if oi > 0 and (d not in cot_by_day or oi > cot_by_day[d][0]):
            cot_by_day[d] = (oi, (r["m_money_long"] - r["m_money_short"]) / oi)
    cot_days = sorted(cot_by_day)
    cot_nets = [cot_by_day[d][1] for d in cot_days]
    cot_map = {}
    for i in range(52, len(cot_days)):
        window = cot_nets[i - 52:i]
        sd = statistics.stdev(window)
        if sd > 1e-12:
            cot_map[cot_days[i] + timedelta(days=3)] = {
                "crowding_z": (cot_nets[i] - statistics.mean(window)) / sd,
                "mm_net_oi": cot_nets[i],
                "open_interest": cot_by_day[cot_days[i]][0],
            }

    retrieved = max(datetime.fromisoformat(s["fetched_at"].replace("Z", "+00:00")) for s in (uso, eia, fred, cftc))
    stamp = retrieved.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")

    rows = []
    cursor = date.fromisoformat(plan["first_feature_date"])
    last_friday = date(2026, 2, 20)
    while cursor <= last_friday:
        d_px, ta = _asof(uso_ta, cursor, max_back=3)
        if (ta is not None
                and None not in (ta["rv1"], ta["rv5"], ta["rv21"], ta["fwd_rv21"], ta["fwd_end"],
                                 ta["pk5"], ta["natr14"], ta["bbw20"], ta["fwd_ret5"])
                and min(ta["rv1"], ta["rv5"], ta["rv21"], ta["fwd_rv21"], ta["pk5"], ta["natr14"], ta["bbw20"]) > 1e-8):
            _, ovx = _asof(fred_by_series["OVXCLS"], cursor, max_back=4)
            _, baa = _asof(fred_by_series["BAA10Y"], cursor, max_back=4)
            _, crude_lvl = _asof(eia_by_series["WCESTUS1"], cursor, max_back=6)
            _, cush_lvl = _asof(eia_by_series["W_EPC0_SAX_YCUOK_MBBL"], cursor, max_back=6)
            ca = _causal_5y_anomaly(eia_by_series["WCESTUS1"], cursor)
            cush = _causal_5y_anomaly(eia_by_series["W_EPC0_SAX_YCUOK_MBBL"], cursor)
            _, cot = _asof(cot_map, cursor, max_back=7)
            if None not in (ovx, baa, ca, cush, cot, crude_lvl, cush_lvl) and ovx > 0:
                rows.append({
                    "event_time": _clock(cursor),
                    "label_end": _clock(ta["fwd_end"]),
                    "decision_date": cursor.isoformat(),
                    "price_date": d_px.isoformat(),
                    "forward_end_date": ta["fwd_end"].isoformat(),
                    "available_at": None,
                    "source_available_at": None,
                    "retrieved_at": stamp,
                    "known_from": stamp,
                    "simulated": False,
                    "uso_adj_close": round(ta["close"], 6),
                    "lrv1": round(math.log(ta["rv1"]), 8),
                    "lrv5": round(math.log(ta["rv5"]), 8),
                    "lrv21": round(math.log(ta["rv21"]), 8),
                    "lpk5": round(math.log(ta["pk5"]), 8),
                    "lnatr14": round(math.log(ta["natr14"]), 8),
                    "lbbw20": round(math.log(ta["bbw20"]), 8),
                    "fwd_lrv21": round(math.log(ta["fwd_rv21"]), 8),
                    "fwd_rv21": round(ta["fwd_rv21"], 8),
                    "fwd_ret5": round(ta["fwd_ret5"], 8),
                    "us_commercial_crude_mbbl": round(crude_lvl / 1000.0, 6),
                    "cushing_crude_mbbl": round(cush_lvl / 1000.0, 6),
                    "abs_crude_anom": round(abs(ca), 8),
                    "abs_cush_anom": round(abs(cush), 8),
                    "crude_anom": round(ca, 8),
                    "cush_anom": round(cush, 8),
                    "ovx_level": round(ovx, 6),
                    "lovx": round(math.log(ovx / 100.0), 8),
                    "baa10y": round(baa, 6),
                    "cftc_wti_crowding_z": round(cot["crowding_z"], 8),
                    "cftc_wti_mm_net_oi": round(cot["mm_net_oi"], 8),
                    "cftc_wti_open_interest": round(cot["open_interest"], 2),
                })
        cursor += timedelta(days=7)

    if len(rows) < 570:
        raise ValueError("Expected at least 570 weekly oil volatility observations across 2015–2026")

    sources = []
    originals = (uso, eia, fred, cftc)
    for (key, name, filename, fields, documentation), original in zip(SOURCES, originals):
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
            "input_file": "oil_volatility/" + filename,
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
        raise ValueError("5-week oil volatility subsample unexpectedly contains overlapping 21-trading-day horizons")
    monthly_fields = ["lrv1", "lrv5", "lrv21", "lovx", "lpk5", "baa10y", "abs_crude_anom", "abs_cush_anom", "fwd_lrv21", "fwd_rv21", "cftc_wti_crowding_z"]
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
        "source_id": "oil_volatility_multisource",
        "simulated": False,
        "fetched_at": stamp,
        "request": {"panel": "strictly_non_overlapping_5w", "step_weeks": 5},
        "records": monthly_rows,
        "raw": {
            "step_weeks": 5,
            "observations": len(monthly_rows),
            "overlapping_pairs": 0,
            "plan_sha256": INPUT_HASHES["plan.json"],
        },
        "warnings": ["Strictly non-overlapping 5-week subsample (verified 0 overlapping 21-trading-day pairs)."],
    }

    return {
        "id": plan["id"],
        "name": plan["name"],
        "question": plan["question"],
        "scope": plan["scope"],
        "sources": sources,
        "monthly_panel": {
            "key": "oil_vol_monthly",
            "name": "Crude Oil Volatility · Strictly Non-Overlapping 5-Week Panel (2015–2026)",
            "fields": monthly_fields,
            "snapshot": monthly_snapshot,
        },
        "ohlcv_sample": {
            "key": "uso_ohlcv",
            "name": "USO · Daily Adjusted OHLCV (2020–2026)",
            "snapshot": _uso_ohlcv_snapshot(uso),
        },
        "records": rows,
        "features": plan["augmented_features"],
        "baseline_features": plan["baseline_features"],
        "ovx_baseline_features": plan["ovx_baseline_features"],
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
            "uso_adj_close": "USD per share (split-adjusted USO close)",
            "lrv1": "log annualized 1-day absolute USO log return",
            "lrv5": "log annualized 5-trading-day realized USO volatility",
            "lrv21": "log annualized 21-trading-day realized USO volatility",
            "lpk5": "log 5-day average annualized Parkinson high-low range volatility",
            "lnatr14": "log 14-day TA-Lib Normalized Average True Range (%)",
            "lbbw20": "log 20-day TA-Lib Bollinger Bandwidth",
            "fwd_lrv21": "log annualized forward 21-trading-day realized USO volatility (target)",
            "fwd_rv21": "annualized forward 21-trading-day realized USO volatility (decimal)",
            "fwd_ret5": "subsequent 5-trading-day USO log return",
            "us_commercial_crude_mbbl": "million barrels (EIA WCESTUS1 commercial crude ex-SPR)",
            "cushing_crude_mbbl": "million barrels (EIA W_EPC0_SAX_YCUOK_MBBL Cushing, OK stocks)",
            "abs_crude_anom": "absolute fractional deviation of US commercial crude stocks vs 5-year trailing seasonal mean",
            "abs_cush_anom": "absolute fractional deviation of Cushing hub crude stocks vs 5-year trailing seasonal mean",
            "ovx_level": "CBOE Crude Oil Volatility Index (annualized percentage points)",
            "lovx": "log(OVX / 100)",
            "baa10y": "Moody's Baa corporate yield spread over 10-year Treasury (percentage points)",
            "cftc_wti_crowding_z": "52-week causal z-score of NYMEX WTI Managed-Money net share of open interest",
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
