"""Build the retained real Guardian macro-news polarity / FRED DGS20 / TLT study offline.

Uses quantlab.text_features deterministic segregated positive/negative lexicon extraction
on 4,400 real dated Guardian business articles (2015-2025) and retains an explicit
unsegregated keyword-count control to demonstrate why directional segregation matters.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import hashlib
import json
import math
from pathlib import Path


DIRECTORY = Path(__file__).resolve().parent / "news_polarity"
INPUT_HASHES = {
    "guardian-macro-news.json": "606fbae5f11321b6d6e1ab98b73db077ebd6a1861efa25ce628daecbb6798cc8",
    "fred-dgs20.json": "a1fb8304ffacac8cfb5c7c3cc056354edba8804d77a76d0880e1b42cafe994d5",
    "tiingo-tlt.json": "04a6f37ab6b15161c098dee39c16193cd398e5dc89118cf448935f707e02d8f6",
    "plan.json": "3e446eac028b44ffffba763a15507d245997954397ced3af34ea76b4d1d7fd89",
}
SOURCES = (
    ("macro_news", "The Guardian · business press segregated polarity", "guardian-macro-news.json",
     ["news_polarity_28d", "unsegregated_term_rate_28d", "positive_hits_28d", "negative_hits_28d", "articles_28d"],
     "https://open-platform.theguardian.com/documentation/"),
    ("treasury_rates", "FRED / Federal Reserve · 20-year Treasury yield (DGS20)", "fred-dgs20.json",
     ["treasury_20y", "change_20y_pp"],
     "https://fred.stlouisfed.org/series/DGS20"),
    ("tlt_prices", "Tiingo · TLT (iShares 20+ Year Treasury Bond ETF)", "tiingo-tlt.json",
     ["lag_tlt_return", "next_2w_tlt_return", "tlt_adjusted_close"],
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


def _validate_raw(news, rates, prices):
    """Verify normalized records match retained provider payloads."""
    raw_news = [(a["id"], a["webPublicationDate"][:10], a["webTitle"], a["trailText"]) for a in news["raw"]]
    norm_news = [(r["document_id"], r["event_time"], r["headline"], r["trail_text"]) for r in news["records"]]
    if raw_news != norm_news:
        raise ValueError("Guardian article observations differ from retained provider response")
    raw_rates = [(o["date"], None if o["value"] == "." else float(o["value"])) for o in json.loads(rates["raw"])["observations"]]
    norm_rates = [(r["event_time"], r["value"]) for r in rates["records"]]
    if raw_rates != norm_rates:
        raise ValueError("FRED DGS20 observations differ from retained provider response")
    raw_prices = [(r["date"][:10], float(r["adjClose"]), float(r["close"])) for r in prices["raw"]]
    norm_prices = [(r["event_time"], r["adjClose"], r["close"]) for r in prices["records"]]
    if raw_prices != norm_prices:
        raise ValueError("TLT price observations differ from retained provider response")
    for source in (news, rates, prices):
        if source.get("simulated") or any(r.get("available_at") is not None for r in source["records"]):
            raise ValueError("Retained study must preserve real observations and unknown publication clocks")


def _latest_on_or_before(indexed, target_day, max_lag=3):
    for lag in range(max_lag + 1):
        d = target_day - timedelta(days=lag)
        if d in indexed:
            return d, indexed[d]
    return None, None


def _score_articles(records, positive_terms, negative_terms):
    """Score every retained Guardian article using quantlab.text_features deterministic polarity."""
    from quantlab.text_features import _extract
    config = {
        "company_aliases": {},
        "terms": [],
        "positive_terms": positive_terms,
        "negative_terms": negative_terms,
    }
    by_day = {}
    sample_documents = []
    # Retain 200 representative articles from the 2024-2025 holdout for interactive text_features review.
    holdout_candidates = [r for r in records if r["event_time"] >= "2024-01-01"]
    step = max(1, len(holdout_candidates) // 200)
    review_ids = {r["document_id"] for r in holdout_candidates[::step][:200]}

    for record in records:
        doc_hash = hashlib.sha256(record["text"].encode("utf-8")).hexdigest()
        doc_result, _, _ = _extract({**record, "id": record["document_id"], "document_sha256": doc_hash}, config)
        feats = doc_result["features"]
        pos_hits = feats["positive_hits"]
        neg_hits = feats["negative_hits"]
        day = _day(record["event_time"])
        bucket = by_day.setdefault(day, [0, 0, 0])
        bucket[0] += pos_hits
        bucket[1] += neg_hits
        bucket[2] += 1
        if record["document_id"] in review_ids:
            sample_documents.append({
                "document_id": record["document_id"],
                "event_time": record["event_time"],
                "announced_release_at": record["announced_release_at"],
                "available_at": None,
                "url": record["url"],
                "headline": record["headline"],
                "text": record["text"],
            })
    return by_day, sample_documents


def build_study(directory=None):
    """Return source-bound weekly tables, segregated polarity controls, and review documents."""
    directory = DIRECTORY if directory is None else Path(directory)
    plan = _load("plan.json", directory)
    news, rates, prices = (_load(source[2], directory) for source in SOURCES)
    _validate_raw(news, rates, prices)

    positive_terms = plan["positive_terms"]
    negative_terms = plan["negative_terms"]
    by_day, review_docs = _score_articles(news["records"], positive_terms, negative_terms)

    rmap = {_day(r["event_time"]): r["value"] for r in rates["records"] if _finite(r["value"])}
    pmap = {_day(r["event_time"]): r["adjClose"] for r in prices["records"] if _finite(r["adjClose"]) and r["adjClose"] > 0}

    retrieved = max(datetime.fromisoformat(s["fetched_at"].replace("Z", "+00:00")) for s in (news, rates, prices))
    stamp = retrieved.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")

    rows = []
    cur = date.fromisoformat(plan["first_feature_date"])
    end_anchor = date(2025, 11, 1)
    while cur <= end_anchor:
        pos_28 = sum(by_day.get(cur - timedelta(days=k), [0, 0, 0])[0] for k in range(28))
        neg_28 = sum(by_day.get(cur - timedelta(days=k), [0, 0, 0])[1] for k in range(28))
        art_28 = sum(by_day.get(cur - timedelta(days=k), [0, 0, 0])[2] for k in range(28))
        polarity_28 = (pos_28 - neg_28) / (pos_28 + neg_28 + 1.0)
        unseg_rate_28 = (pos_28 + neg_28) / (art_28 + 1.0)

        d0, p0 = _latest_on_or_before(pmap, cur, 3)
        _, p_prev = _latest_on_or_before(pmap, cur - timedelta(days=7), 3)
        d_fut, p_fut = _latest_on_or_before(pmap, cur + timedelta(days=14), 3)
        _, y20 = _latest_on_or_before(rmap, cur, 3)
        _, y20_prev = _latest_on_or_before(rmap, cur - timedelta(days=7), 3)

        if all(_finite(v) and v > 0 for v in (p0, p_prev, p_fut)) and all(_finite(v) for v in (y20, y20_prev)) and d_fut > d0:
            rows.append({
                "event_time": _clock(cur),
                "label_end": _clock(d_fut),
                "decision_date": cur.isoformat(),
                "price_date": d0.isoformat(),
                "forward_price_date": d_fut.isoformat(),
                "available_at": None,
                "source_available_at": None,
                "retrieved_at": stamp,
                "known_from": stamp,
                "simulated": False,
                "news_polarity_28d": polarity_28,
                "unsegregated_term_rate_28d": unseg_rate_28,
                "positive_hits_28d": pos_28,
                "negative_hits_28d": neg_28,
                "articles_28d": art_28,
                "treasury_20y": y20,
                "change_20y_pp": y20 - y20_prev,
                "tlt_adjusted_close": p0,
                "lag_tlt_return": math.log(p0 / p_prev),
                "next_2w_tlt_return": math.log(p_fut / p0),
                "news_polarity_28d_available_at": None,
                "unsegregated_term_rate_28d_available_at": None,
                "change_20y_pp_available_at": None,
                "lag_tlt_return_available_at": None,
                "next_2w_tlt_return_available_at": None,
            })
        cur += timedelta(days=7)

    if len(rows) < 520:
        raise ValueError("Expected at least 520 weekly Guardian/TLT observations across 2015-2025")

    sources = []
    for (key, name, filename, fields, documentation), original in zip(SOURCES, (news, rates, prices)):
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
            "input_file": "news_polarity/" + filename,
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
                    "record_count": len(original["records"]),
                    "plan_sha256": INPUT_HASHES["plan.json"],
                    "transformations": plan["transformations"],
                },
                "warnings": original.get("warnings", []) + [
                    "Weekly retrospective alignment; event_time is the Friday decision anchor, not an evidenced text-revision clock."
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
        "unsegregated_features": plan["unsegregated_features"],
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
        "news": {
            "documents_label": "Retained Guardian holdout articles (200-article review sample)",
            "workflow_name": "Guardian · review segregated macro-news polarity",
            "positive_terms": positive_terms,
            "negative_terms": negative_terms,
            "terms": [],
            "extractor": "quantlab.text_features deterministic segregated positive/negative polarity extraction",
            "snapshot": {
                "source_id": "guardian",
                "simulated": False,
                "fetched_at": stamp,
                "records": review_docs,
                "request": news["request"],
                "raw": {
                    "sample_count": len(review_docs),
                    "total_scored_articles": len(news["records"]),
                    "guardian_input_sha256": INPUT_HASHES["guardian-macro-news.json"],
                },
                "warnings": ["Guardian webPublicationDate is retained separately from unknown historical revision availability (available_at is null)."],
                "provenance": {
                    "provider": "Guardian News & Media (Content API)",
                    "study_id": plan["id"],
                    "document_count": len(review_docs),
                    "total_scored_articles": len(news["records"]),
                    "publication_policy": "unknown_current_text_vintage",
                },
            },
        },
        "units": {
            "news_polarity_28d": "(positive_hits - negative_hits) / (positive_hits + negative_hits + 1) over trailing 28 days",
            "unsegregated_term_rate_28d": "(positive_hits + negative_hits) / (articles + 1) over trailing 28 days",
            "treasury_20y": "percent per annum",
            "change_20y_pp": "1-week percentage-point yield change",
            "tlt_adjusted_close": "USD per share (split/distribution-adjusted)",
            "lag_tlt_return": "1-week log return",
            "next_2w_tlt_return": "subsequent 2-week log return",
        },
    }


def analyze_study(study=None):
    """Run native C++ fits and forecast_comparison for both segregated polarity and unsegregated control."""
    from quantlab import native
    study = build_study() if study is None else study
    rows = study["records"]
    training = [row for row in rows if row["label_end"] <= study["split"]["holdout_start"]]
    holdout = [row for row in rows if row["event_time"] >= study["split"]["holdout_start"]]
    fit_params = {k: v for k, v in study["model_params"].items() if k != "method"}
    y_tr = [row[study["target"]] for row in training]
    y_ho = [row[study["target"]] for row in holdout]

    fits, evals = {}, {}
    for name, feats in (
        ("baseline", study["baseline_features"]),
        ("segregated_polarity", study["features"]),
        ("unsegregated_control", study["unsegregated_features"]),
    ):
        fit = native.run("factor_model", {**fit_params, "factors": [[row[f] for f in feats] for row in training], "y": y_tr})
        ev = native.run("linear_prediction", {"factors": [[row[f] for f in feats] for row in holdout], "y": y_ho, "coefficients": fit["coefficients"], "intercept": True, "baseline_value": 0})
        fits[name] = fit
        evals[name] = ev

    comparisons = {}
    for name in ("segregated_polarity", "unsegregated_control"):
        comparisons[name] = native.run("forecast_comparison", {
            "baseline_predictions": evals["baseline"]["predictions"],
            "baseline_residuals": evals["baseline"]["residuals"],
            "augmented_predictions": evals[name]["predictions"],
            "augmented_residuals": evals[name]["residuals"],
            **study["forecast_comparison"],
        })
    return {
        "id": study["id"],
        "training_rows": len(training),
        "holdout_rows": len(holdout),
        "fits": fits,
        "holdout": {k: {m: v[m] for m in ("observations", "mse", "rmse", "mae", "r_squared_vs_baseline", "direction_accuracy")} for k, v in evals.items()},
        "forecast_comparison": comparisons,
        "segregated_edge_supported": comparisons["segregated_polarity"]["edge_supported"],
        "unsegregated_edge_supported": comparisons["unsegregated_control"]["edge_supported"],
    }


if __name__ == "__main__":
    study = build_study()
    print(json.dumps({
        "id": study["id"],
        "sources": len(study["sources"]),
        "weekly_rows": len(study["records"]),
        "training_rows": sum(row["label_end"] <= study["split"]["holdout_start"] for row in study["records"]),
        "holdout_rows": sum(row["event_time"] >= study["split"]["holdout_start"] for row in study["records"]),
        "review_documents": len(study["news"]["snapshot"]["records"]),
        "all_publication_times_unknown": all(row["available_at"] is None for row in study["records"]),
        "native_models_run": False,
    }))
