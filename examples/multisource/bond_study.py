"""Offline real TLT/rates/FX/Fed-statement study; no network or secret access.

The fixed inputs are observed snapshots, not manufactured historical release
clocks. Source-aware historical execution must reject their unknown clocks.
"""
from __future__ import annotations

from datetime import date, datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import statistics

DIRECTORY = Path(__file__).resolve().parent / "bonds"
INPUT_MANIFEST_SHA256 = "529b80a8e339bd66f348e99baf9e2446710254d53eef0452366ef49c3bc861a5"
TERMS = ["inflation", "restrictive", "increase", "reduce", "uncertainty"]
BASELINE = ["change_20y_pp", "change_curve_pp", "lag_tlt_return"]
NEWS = ["statement_flag", "inflation_count", "restrictive_count", "uncertainty_count"]


def _digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"),
                                    ensure_ascii=False, allow_nan=False).encode()).hexdigest()


def _load_inputs(directory):
    content = (directory / "input_manifest.json").read_bytes()
    if hashlib.sha256(content).hexdigest() != INPUT_MANIFEST_SHA256:
        raise ValueError("Retained bond-study input manifest changed")
    manifest = json.loads(content)
    result = {}
    for name, expected in manifest["files"].items():
        if Path(name).name != name:
            raise ValueError("Study input names must be simple local filenames")
        payload = (directory / name).read_bytes()
        if hashlib.sha256(payload).hexdigest() != expected:
            raise ValueError("Retained bond-study input changed: " + name)
        result[name] = json.loads(payload)
    return result, manifest


def _day(value):
    return date.fromisoformat(value[:10])


def _clock(day):
    return day.isoformat() + "T23:59:59Z"


def _index(rows):
    result = {}
    for row in rows:
        day = _day(row["event_time"])
        if day in result:
            raise ValueError("Ambiguous repeated study session")
        result[day] = row
    return result


def _finite(value):
    return type(value) in (int, float) and math.isfinite(value)


def _validate_originals(inputs):
    price = inputs["tiingo_tlt.json"]
    if [{key: row[key] for key in raw} for row, raw in zip(price["records"], price["raw"])] != price["raw"] or len(price["records"]) != len(price["raw"]):
        raise ValueError("TLT observations differ from retained provider response")
    for row in price["records"]:
        if (not all(_finite(row.get(field)) and row[field] > 0 for field in ("open", "high", "low", "close"))
                or row["high"] < max(row["open"], row["close"], row["low"])
                or row["low"] > min(row["open"], row["close"], row["high"])):
            raise ValueError("TLT raw OHLC values must be finite positive prices inside their reported high/low envelope")
    for series in ("dgs10", "dgs20", "dgs30"):
        snapshot = inputs["fred_" + series + ".json"]
        raw = json.loads(snapshot["raw"])["observations"]
        observed = [(row["date"], None if row["value"] == "." else float(row["value"])) for row in raw]
        if observed != [(row["event_time"], row["value"]) for row in snapshot["records"]]:
            raise ValueError("Treasury observations differ from retained provider response")
    fx = inputs["boc_usdcad.json"]
    if [(row["d"], float(row["FXUSDCAD"]["v"])) for row in fx["raw"]["observations"] if row.get("FXUSDCAD")] != [(row["event_time"], row["value"]) for row in fx["records"]]:
        raise ValueError("FX observations differ from retained provider response")
    for name, snapshot in inputs.items():
        if name in {"plan.json"}:
            continue
        if snapshot.get("simulated") or any(row.get("available_at") is not None for row in snapshot["records"]):
            raise ValueError("Study must retain real data and unknown source availability")


def _news(inputs):
    from quantlab.text_features import _extract
    documents, features = [], {}
    for name in sorted(key for key in inputs if key.startswith("fed_")):
        snapshot = inputs[name]
        record = snapshot["records"][0]
        text = record["text"]
        if hashlib.sha256(text.encode()).hexdigest() != record["document_sha256"] or "Main Menu" in text:
            raise ValueError("Fed document body/hash is invalid")
        release = datetime.fromisoformat(record["announced_release_at"])
        clock_text = snapshot["provenance"]["release_clock_text"]
        if release.hour != (19 if "EST" in clock_text else 18):
            raise ValueError("Fed printed release clock does not match normalized UTC")
        document, candidates, skipped = _extract({**record, "id": record["document_id"]},
                                                 {"company_aliases": {}, "terms": TERMS})
        if skipped:
            raise ValueError("Fed numeric extraction skipped an out-of-bounds token")
        day = _day(record["event_time"])
        if day in features:
            raise ValueError("This fixed study requires one statement per release date")
        counts = document["features"]
        features[day] = {"statement_flag": 1, "statement_word_count": counts["word_count"],
                         "statement_number_count": counts["number_count"],
                         **{term + "_count": counts["term_" + str(i) + "_count"] for i, term in enumerate(TERMS)},
                         "document_id": record["document_id"], "document_sha256": record["document_sha256"],
                         "fed_text": text, "url": record["url"], "announced_release_at": record["announced_release_at"]}
        documents.append({**record, "features": counts, "numeric_candidates": candidates})
    if len(documents) != 24 or any(sum(_day(row["event_time"]).year == year for row in documents) != 8 for year in (2022, 2023, 2024)):
        raise ValueError("Expected eight actual original FOMC statements in each study year")
    return features, documents


def build_study(directory=None):
    """Return portable snapshots and deterministic real-derived daily records."""
    directory = Path(directory) if directory is not None else DIRECTORY
    inputs, manifest = _load_inputs(directory)
    _validate_originals(inputs)
    plan = inputs["plan.json"]
    prices = _index(inputs["tiingo_tlt.json"]["records"])
    yields = [_index(inputs["fred_" + series + ".json"]["records"]) for series in ("dgs10", "dgs20", "dgs30")]
    fx = _index(inputs["boc_usdcad.json"]["records"])
    news, documents = _news(inputs)
    dates = sorted(prices)
    stamp = max(item["fetched_at"] for name, item in inputs.items() if name != "plan.json")
    rows = []
    for i in range(2, len(dates) - 1):
        prior, current, following = dates[i-1:i+2]
        if not date(2022, 1, 1) <= current <= date(2024, 12, 31):
            continue
        if any(day not in source or not _finite(source[day]["value"]) for source in yields for day in (prior, current)):
            continue
        a, b, c = prices[prior], prices[current], prices[following]
        usd_return = b["adjClose"] / a["adjClose"] - 1
        raw_cash_return = (b["close"] * b["splitFactor"] + b["divCash"]) / a["close"] - 1
        lag_return = a["adjClose"] / prices[dates[i-2]]["adjClose"] - 1
        y10, y20, y30 = [source[current]["value"] for source in yields]
        p10, p20, p30 = [source[prior]["value"] for source in yields]
        fx_today = fx.get(current, {}).get("value")
        fx_prior = fx.get(prior, {}).get("value")
        fx_return = fx_today / fx_prior - 1 if fx_today is not None and fx_prior is not None else None
        cross = usd_return * fx_return if fx_return is not None else None
        cad_return = (1 + usd_return) * (1 + fx_return) - 1 if fx_return is not None else None
        event = news.get(current, {})
        row = {"event_time": _clock(current), "session_date": current.isoformat(),
               "label_end": _clock(following), "available_at": None, "known_from": stamp, "retrieved_at": stamp,
               "simulated": False, "symbol": "TLT", "previous_session": prior.isoformat(), "next_session": following.isoformat(),
               "tlt_open": b["open"], "tlt_high": b["high"], "tlt_low": b["low"], "tlt_close": b["close"],
               "tlt_adjusted_close": b["adjClose"], "div_cash": b["divCash"], "split_factor": b["splitFactor"],
               "tlt_total_return": usd_return, "raw_cash_total_return": raw_cash_return,
               "adjustment_return_difference": usd_return - raw_cash_return,
               "tlt_price_return": b["close"] / a["close"] - 1,
               "lag_tlt_return": lag_return, "next_tlt_total_return": c["adjClose"] / b["adjClose"] - 1,
               "treasury_10y": y10, "treasury_20y": y20, "treasury_30y": y30,
               "change_20y_pp": y20 - p20, "curve_30_10_pp": y30 - y10, "change_curve_pp": (y30-y10)-(p30-p10),
               "usdcad": fx_today, "fx_return": fx_return, "cad_fx_cross_term": cross, "tlt_cad_return": cad_return,
               "cad_decomposition_error": cad_return-usd_return-fx_return-cross if cad_return is not None else None,
               **{field: event.get(field, 0) for field in ["statement_flag", "statement_word_count", "statement_number_count", *[term + "_count" for term in TERMS]]},
               **{field: event.get(field) for field in ("document_id", "document_sha256", "fed_text", "url", "announced_release_at")}}
        rows.append(row)
    if len(rows) < 700 or sum(row["statement_flag"] for row in rows) != 24:
        raise ValueError("Retained daily intersection lost required study observations")
    sources = []
    source_definitions = [
        ("prices", "Tiingo · TLT prices, distributions and split factors", "tiingo", ["tiingo_tlt.json"],
         ["tlt_open", "tlt_high", "tlt_low", "tlt_close", "tlt_adjusted_close", "div_cash", "split_factor", "tlt_total_return", "raw_cash_total_return", "adjustment_return_difference", "tlt_price_return", "lag_tlt_return", "next_tlt_total_return"]),
        ("rates", "FRED / Federal Reserve · 10/20/30-year Treasury yields", "fred", ["fred_dgs10.json", "fred_dgs20.json", "fred_dgs30.json"],
         ["treasury_10y", "treasury_20y", "treasury_30y", "change_20y_pp", "curve_30_10_pp", "change_curve_pp"]),
        ("fx", "Bank of Canada · CAD per USD daily averages", "bank_of_canada", ["boc_usdcad.json"],
         ["usdcad", "fx_return", "cad_fx_cross_term", "tlt_cad_return", "cad_decomposition_error"]),
        ("news", "Federal Reserve · original FOMC statement text", "research_file", sorted(name for name in inputs if name.startswith("fed_")),
         ["statement_flag", "statement_word_count", "statement_number_count", *[term+"_count" for term in TERMS], "document_id", "document_sha256", "fed_text", "url", "announced_release_at"])]
    for key, name, source_id, filenames, fields in source_definitions:
        originals = [inputs[filename] for filename in filenames]
        selected = [{**{field: row[field] for field in fields},
                     **{field: row[field] for field in ("event_time", "session_date", "label_end", "available_at", "retrieved_at", "known_from")},
                     **{field + "_available_at": None for field in fields}} for row in rows]
        sources.append({"key": key, "name": name, "source_id": source_id, "fields": fields,
                        "input_files": {"bonds/"+name: manifest["files"][name] for name in filenames},
                        "snapshot": {"source_id": source_id, "simulated": False, "fetched_at": stamp, "records": selected,
                                     "request": {"retained_requests": [source["request"] for source in originals]},
                                     "raw": {"original_snapshots": originals, "input_sha256": {name: manifest["files"][name] for name in filenames}, "transformations": plan["transformations"]},
                                     "warnings": plan["limitations"],
                                     "provenance": {"study_id": plan["id"], "publication_policy": "unknown", "frequency": "eligible trading sessions", "source_snapshot_hashes": [_digest(source) for source in originals]}}})
    return {"id": plan["id"], "name": plan["name"], "question": plan["strong_question"] + " Separately: " + plan["uncertain_question"],
            "sources": sources, "records": rows, "features": BASELINE+NEWS, "baseline_features": BASELINE,
            "target": "next_tlt_total_return", "split": {"train_end": "2023-12-31T23:59:59Z", "holdout_start": "2024-01-01T00:00:00Z"},
            "model_params": {"intercept": True, "hac_lags": 0, "small_sample": True},
            "attribution_features": ["change_20y_pp", "change_curve_pp"], "attribution_target": "tlt_total_return",
            "directional_hypothesis": "The contemporaneous change_20y_pp coefficient is negative; incremental news prediction is uncertain.",
            "limitations": plan["limitations"], "transformations": plan["transformations"], "plan": plan,
            "plan_sha256": manifest["files"]["plan.json"],
            "news": {"documents": documents, "terms": TERMS, "extractor": "quantlab.text_features deterministic literal/number extraction",
                     "snapshot": {"source_id": "research_file", "simulated": False, "fetched_at": stamp,
                                  "records": [inputs[name]["records"][0] for name in sorted(inputs) if name.startswith("fed_")],
                                  "request": {"retained_requests": [inputs[name]["request"] for name in sorted(inputs) if name.startswith("fed_")]},
                                  "raw": {"original_snapshots": [inputs[name] for name in sorted(inputs) if name.startswith("fed_")]},
                                  "warnings": ["Provider-printed release time is retained separately from unknown availability of the current retained text version."],
                                  "provenance": {"provider": "Board of Governors of the Federal Reserve System", "study_id": plan["id"], "document_count": 24, "publication_policy": "unknown_current_text_vintage"}}},
            "units": {"returns": "fraction per eligible trading session", "Treasury yields and changes": "percentage points per annum", "usdcad": "CAD per USD daily average", "news features": "literal counts, not sentiment or consensus surprises"}}


def _mse(predictions, targets):
    return statistics.mean((a-b)**2 for a,b in zip(predictions,targets))


def analyze_study(study=None):
    """Run real native calculations; keep their retrospective scope explicit."""
    from quantlab import native
    study = build_study() if study is None else study
    rows = study["records"]
    training = [row for row in rows if row["label_end"] <= study["split"]["train_end"]]
    holdout = [row for row in rows if row["event_time"] >= study["split"]["holdout_start"]]
    attribution = native.run("factor_model", {**study["model_params"], "factors": [[row[f] for f in study["attribution_features"]] for row in rows], "y": [row[study["attribution_target"]] for row in rows]})
    fits, holdouts, nested = {}, {}, {}
    for name, features in (("baseline", study["baseline_features"]), ("news", study["features"])):
        params = {**study["model_params"], "factors": [[row[f] for f in features] for row in training], "y": [row[study["target"]] for row in training]}
        fit = native.run("factor_model", params)
        predictions = [fit["coefficients"][0] + sum(b*row[f] for b,f in zip(fit["coefficients"][1:],features)) for row in holdout]
        fits[name] = {"method": "factor_model", "params": params, "result": fit}
        holdouts[name] = {"observations": len(holdout), "mse": _mse(predictions,[row[study["target"]] for row in holdout]), "predictions": predictions}
        controls = study["plan"]["nested_controls"]
        nested[name] = native.run("nested_research", {**controls, "features": [[row[f] for f in features] for row in rows], "targets": [row[study["target"]] for row in rows], "label_end": [i+1 for i in range(len(rows))], "feature_available_indices": list(range(len(rows)))})
    mean_target = statistics.mean(row[study["target"]] for row in training)
    result = {"schema": "quantlab2.real-bond-study-analysis.v1", "id": study["id"], "scope": "Retrospective current-vintage arrays; index availability is numerical protocol input, not an assertion of historically known source data.",
              "training_rows": len(training), "holdout_rows": len(holdout), "attribution": attribution,
              "fixed_training_fits": fits, "holdout": holdouts, "nested": nested,
              "training_mean_holdout_mse": _mse([mean_target]*len(holdout), [row[study["target"]] for row in holdout]),
              "strong_direction_supported": attribution["coefficients"][1] < 0,
              "incremental_news_holdout_improved": holdouts["news"]["mse"] < holdouts["baseline"]["mse"],
              "source_rows_hash": _digest(rows), "plan_sha256": study["plan_sha256"]}
    result["receipt_hash"] = _digest(result)
    return result


if __name__ == "__main__":
    study = build_study()
    print(json.dumps({"id": study["id"], "sources": len(study["sources"]), "daily_rows": len(study["records"]),
                      "original_statements": len(study["news"]["documents"]), "all_source_availability_unknown": all(row["available_at"] is None for row in study["records"]), "native_models_run": False}))
