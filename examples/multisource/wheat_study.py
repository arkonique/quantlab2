"""Build the retained real CFTC Wheat / Kansas weather / WEAT study without network requests.

This module transforms real observations without fabricating historical availability
clocks. Strict point-in-time binding must reject unknown publication clocks.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import hashlib
import json
import math
from pathlib import Path
import statistics


DIRECTORY = Path(__file__).resolve().parent / "wheat"
INPUT_HASHES = {
    "cftc-wheat-cot.json": "fb03d512bff3a316122052de9b5b7ecc4c1f6ecafb2bd365f2d48600e396a206",
    "kansas-weather.json": "ff7d32c2ab399fe088dc20925960e4246755e9cc6746cbd4854f0dea3b313eb3",
    "tiingo-weat.json": "5c5e875089f22e2d729c047e7b3bda0b55ba4c448f4f801df5e79b3b8fa17040",
    "plan.json": "7b42108dbecbd8379a460e0b5bc95eb542210334b91fcf195ef90b59be7a086f",
}
SOURCES = (
    ("positioning", "CFTC · CBOT SRW Wheat Disaggregated COT", "cftc-wheat-cot.json",
     ["managed_money_crowding_z", "managed_money_net_oi", "producer_net_oi", "open_interest_contracts"],
     "https://publicreporting.cftc.gov/"),
    ("plains_weather", "Open-Meteo / ECMWF ERA5 · Kansas Plains weather", "kansas-weather.json",
     ["plains_drought_anomaly", "water_balance_28d_100mm"],
     "https://open-meteo.com/en/docs/historical-weather-api"),
    ("wheat_prices", "Tiingo · WEAT (Teucrium Wheat Fund ETF)", "tiingo-weat.json",
     ["lag_weat_return", "next_4w_weat_return", "weat_adjusted_close"],
     "https://www.tiingo.com/documentation/end-of-day"),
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


def _finite(value):
    return type(value) in (int, float) and math.isfinite(value)


def _validate_raw(cot, weather, prices):
    """Verify normalized records agree with retained provider responses."""
    raw_cot = [
        (r["report_date_as_yyyy_mm_dd"][:10], float(r["open_interest_all"]),
         float(r["m_money_positions_long_all"]), float(r["m_money_positions_short_all"]))
        for r in cot["raw"]
        if r.get("open_interest_all") is not None and float(r["open_interest_all"]) > 0
    ]
    norm_cot = [
        (r["event_time"], r["open_interest_all"], r["m_money_long"], r["m_money_short"])
        for r in cot["records"]
    ]
    if raw_cot != norm_cot:
        raise ValueError("CFTC COT observations differ from retained provider response")
    raw_daily = weather["raw"]["daily"]
    expected_weather = [
        (t, None if tmax is None else float(tmax), None if pr is None else float(pr), None if et0 is None else float(et0))
        for t, tmax, pr, et0 in zip(
            raw_daily["time"], raw_daily["temperature_2m_max"],
            raw_daily["precipitation_sum"], raw_daily["et0_fao_evapotranspiration"]
        )
    ]
    actual_weather = [
        (r["event_time"], r["temperature_max_c"], r["precipitation_mm"], r["et0_mm"])
        for r in weather["records"]
    ]
    if expected_weather != actual_weather:
        raise ValueError("Kansas weather observations differ from retained provider response")
    expected_prices = [(r["date"][:10], float(r["adjClose"]), float(r["close"])) for r in prices["raw"]]
    actual_prices = [(r["event_time"], r["adjClose"], r["close"]) for r in prices["records"]]
    if expected_prices != actual_prices:
        raise ValueError("WEAT price observations differ from retained provider response")
    for source in (cot, weather, prices):
        if source.get("simulated") or any(r.get("available_at") is not None for r in source["records"]):
            raise ValueError("Retained study must preserve real observations and unknown publication clocks")


def _latest_on_or_before(indexed, target_day, max_lag=3):
    for lag in range(max_lag + 1):
        d = target_day - timedelta(days=lag)
        if d in indexed:
            return d, indexed[d]
    return None, None


def build_study(directory=None):
    """Return source-bound weekly tables and prespecified native model controls."""
    directory = DIRECTORY if directory is None else Path(directory)
    plan = _load("plan.json", directory)
    cot, weather, prices = (_load(source[2], directory) for source in SOURCES)
    _validate_raw(cot, weather, prices)

    # Deduplicate COT by report date keeping highest open interest if multiple listings exist.
    cot_by_date = {}
    for row in cot["records"]:
        d = _day(row["event_time"])
        if d not in cot_by_date or row["open_interest_all"] > cot_by_date[d]["open_interest_all"]:
            cot_by_date[d] = row
    cot_dates = sorted(cot_by_date)
    cot_series = []
    for d in cot_dates:
        row = cot_by_date[d]
        oi = row["open_interest_all"]
        mm_net = (row["m_money_long"] - row["m_money_short"]) / oi
        prod_net = (row["prod_merc_long"] - row["prod_merc_short"]) / oi
        cot_series.append((d, mm_net, prod_net, oi))

    wmap = {}
    for row in weather["records"]:
        if _finite(row["precipitation_mm"]) and _finite(row["et0_mm"]):
            wmap[_day(row["event_time"])] = (row["et0_mm"], row["precipitation_mm"])

    pmap = {}
    for row in prices["records"]:
        if _finite(row["adjClose"]) and row["adjClose"] > 0:
            pmap[_day(row["event_time"])] = row["adjClose"]

    def water_balance_28d(end_day):
        vals = [wmap[end_day - timedelta(days=k)] for k in range(28) if (end_day - timedelta(days=k)) in wmap]
        if len(vals) < 25:
            return None
        return sum(et0 - pr for et0, pr in vals) / 100.0

    retrieved = max(datetime.fromisoformat(s["fetched_at"].replace("Z", "+00:00")) for s in (cot, weather, prices))
    stamp = retrieved.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
    first_date = date.fromisoformat(plan["first_feature_date"])

    rows = []
    for i in range(52, len(cot_series)):
        report_day, mm_net, prod_net, oi = cot_series[i]
        if report_day < first_date or report_day.year > 2025:
            continue
        decision_day = report_day + timedelta(days=(4 - report_day.weekday()) % 7)  # Friday publication anchor (strict 7-day calendar spacing)
        mm_window = [cot_series[j][1] for j in range(i - 52, i)]
        mm_sd = statistics.stdev(mm_window)
        if mm_sd <= 1e-12:
            continue
        mm_z = (mm_net - statistics.mean(mm_window)) / mm_sd

        cur_wb = water_balance_28d(decision_day)
        past_wb = [x for x in (water_balance_28d(decision_day - timedelta(days=365 * yr)) for yr in range(1, 5)) if x is not None]
        if cur_wb is None or len(past_wb) < 2:
            continue
        drought_anom = cur_wb - statistics.mean(past_wb)

        d0, p0 = _latest_on_or_before(pmap, decision_day, 3)
        _, p_prev = _latest_on_or_before(pmap, decision_day - timedelta(days=7), 3)
        d_fut, p_fut = _latest_on_or_before(pmap, decision_day + timedelta(days=28), 3)
        if not all(_finite(v) and v > 0 for v in (p0, p_prev, p_fut)) or d_fut <= d0:
            continue

        rows.append({
            "event_time": _clock(decision_day),
            "label_end": _clock(d_fut),
            "cot_report_date": report_day.isoformat(),
            "decision_date": decision_day.isoformat(),
            "price_date": d0.isoformat(),
            "forward_price_date": d_fut.isoformat(),
            "available_at": None,
            "source_available_at": None,
            "retrieved_at": stamp,
            "known_from": stamp,
            "simulated": False,
            "managed_money_crowding_z": mm_z,
            "managed_money_net_oi": mm_net,
            "producer_net_oi": prod_net,
            "open_interest_contracts": oi,
            "water_balance_28d_100mm": cur_wb,
            "plains_drought_anomaly": drought_anom,
            "weat_adjusted_close": p0,
            "lag_weat_return": math.log(p0 / p_prev),
            "next_4w_weat_return": math.log(p_fut / p0),
            "managed_money_crowding_z_available_at": None,
            "plains_drought_anomaly_available_at": None,
            "lag_weat_return_available_at": None,
            "next_4w_weat_return_available_at": None,
        })

    if len(rows) < 550:
        raise ValueError("Expected at least 550 weekly CBOT Wheat observations across 2015-2025")

    sources = []
    for (key, name, filename, fields, documentation), original in zip(SOURCES, (cot, weather, prices)):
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
            "input_file": "wheat/" + filename,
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
                    "original_response": original["raw"],
                    "original_input_sha256": INPUT_HASHES[filename],
                    "plan_sha256": INPUT_HASHES["plan.json"],
                    "transformations": plan["transformations"],
                },
                "warnings": original.get("warnings", []) + [
                    "Weekly retrospective alignment; event_time is the Friday publication anchor, not an evidenced revision clock."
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

    return {
        "id": plan["id"],
        "name": plan["name"],
        "question": plan["question"],
        "scope": plan["scope"],
        "sources": sources,
        "records": rows,
        "features": plan["augmented_features"],
        "baseline_features": plan["baseline_features"],
        "target": plan["target"],
        "split": {"train_end": "2023-12-31T23:59:59Z", "holdout_start": "2024-01-01T00:00:00Z"},
        "model_params": plan["fit"],
        "forecast_comparison": plan["forecast_comparison"],
        "nested_controls": plan["nested_controls"],
        "directional_hypothesis": plan["directional_hypothesis"],
        "plan": plan,
        "plan_sha256": INPUT_HASHES["plan.json"],
        "limitations": plan["limitations"],
        "transformations": plan["transformations"],
        "units": {
            "managed_money_crowding_z": "52-week causal z-score of net Managed-Money share of Open Interest",
            "managed_money_net_oi": "fraction of total Open Interest",
            "producer_net_oi": "fraction of total Open Interest",
            "open_interest_contracts": "futures contracts",
            "plains_drought_anomaly": "100 mm excess evapotranspiration minus precipitation vs 4-year trailing norm",
            "weat_adjusted_close": "USD per share (split/distribution-adjusted)",
            "lag_weat_return": "1-week log return",
            "next_4w_weat_return": "subsequent 4-week log return",
        },
    }


def analyze_study(study=None):
    """Run native C++ factor_model, linear_prediction, forecast_comparison, and nested_research."""
    from quantlab import native
    study = build_study() if study is None else study
    rows = study["records"]
    training = [row for row in rows if row["label_end"] <= study["split"]["holdout_start"]]
    holdout = [row for row in rows if row["event_time"] >= study["split"]["holdout_start"]]
    fit_params = {k: v for k, v in study["model_params"].items() if k != "method"}
    y_tr = [row[study["target"]] for row in training]
    y_ho = [row[study["target"]] for row in holdout]

    fits, evals, nested = {}, {}, {}
    for name, feats in (("baseline", study["baseline_features"]), ("augmented", study["features"])):
        fit = native.run("factor_model", {**fit_params, "factors": [[row[f] for f in feats] for row in training], "y": y_tr})
        ev = native.run("linear_prediction", {"factors": [[row[f] for f in feats] for row in holdout], "y": y_ho, "coefficients": fit["coefficients"], "intercept": True, "baseline_value": 0})
        fits[name] = fit
        evals[name] = ev
        n = len(rows)
        nc = study["nested_controls"]
        nested[name] = native.run("nested_research", {
            **nc,
            "features": [[row[f] for f in feats] for row in rows],
            "targets": [row[study["target"]] for row in rows],
            "label_end": [min(n - 1, i + nc["gap"]) for i in range(n)],
            "feature_available_indices": list(range(n)),
        })

    comparison = native.run("forecast_comparison", {
        "baseline_predictions": evals["baseline"]["predictions"],
        "baseline_residuals": evals["baseline"]["residuals"],
        "augmented_predictions": evals["augmented"]["predictions"],
        "augmented_residuals": evals["augmented"]["residuals"],
        **study["forecast_comparison"],
    })
    return {
        "id": study["id"],
        "training_rows": len(training),
        "holdout_rows": len(holdout),
        "fits": fits,
        "holdout": {k: {m: v[m] for m in ("observations", "mse", "rmse", "mae", "r_squared_vs_baseline", "direction_accuracy")} for k, v in evals.items()},
        "forecast_comparison": comparison,
        "nested_cv_oos_mse": {k: v["out_of_sample_mse"] for k, v in nested.items()},
        "directional_hypothesis_supported": fits["augmented"]["coefficients"][2] < 0 and fits["augmented"]["p_values_normal"][2] < 0.05,
        "edge_supported": comparison["edge_supported"],
    }


if __name__ == "__main__":
    study = build_study()
    print(json.dumps({
        "id": study["id"],
        "sources": len(study["sources"]),
        "weekly_rows": len(study["records"]),
        "training_rows": sum(row["label_end"] <= study["split"]["holdout_start"] for row in study["records"]),
        "holdout_rows": sum(row["event_time"] >= study["split"]["holdout_start"] for row in study["records"]),
        "all_publication_times_unknown": all(row["available_at"] is None for row in study["records"]),
        "native_models_run": False,
    }))
