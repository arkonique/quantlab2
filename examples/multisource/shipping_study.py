"""Build the retained real shipping/weather/oil study without network requests.

This module transforms observations, not publication history. Native estimation
and the frozen holdout are run by the example installer using the declared plan.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import hashlib
import json
import math
from pathlib import Path


DIRECTORY = Path(__file__).resolve().parent / "shipping"
INPUT_HASHES = {
    "panama-transits.json": "e791eceed0185d6e32c360dd51655e5d2948a2aeaea2bab1ca51f848918aa2b6",
    "gatun-weather.json": "2a049430aad845712945d4e8bfd7002ce4772e58627de2ad19ae13d63e1b289e",
    "brent-oil.json": "42073d01e194097feebc724038c4158bbaa9cbc46280ae0d514c29f767e06808",
    "plan.json": "62eeb99338c4d73772df607f7b06ca8497e99b345da484f0e04bba3ed302fb68",
}
SOURCES = (
    ("shipping", "IMF PortWatch · Panama Canal transits", "panama-transits.json",
     ["shipping_shock", "transit_calls"], "https://portwatch.imf.org/pages/data-and-methodology"),
    ("weather", "Open-Meteo / ECMWF ERA5 · Gatun-area precipitation", "gatun-weather.json",
     ["rainfall_100mm", "rainfall_mm"], "https://open-meteo.com/en/docs/historical-weather-api"),
    ("oil", "EIA / FRED · Europe Brent spot price", "brent-oil.json",
     ["brent_return", "next_brent_return", "brent_usd_per_barrel"], "https://fred.stlouisfed.org/series/DCOILBRENTEU"),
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
    return day.isoformat() + "T00:00:00Z"


def _number(value, label):
    if type(value) not in (int, float) or not math.isfinite(value):
        raise ValueError("Missing or nonfinite " + label)
    return value


def _index(records, field):
    indexed = {}
    for row in records:
        day = _day(row[field])
        if day in indexed:
            raise ValueError("Duplicate daily observation: " + day.isoformat())
        indexed[day] = row
    return indexed


def _validate_raw(shipping, weather, oil):
    """Check that each shipped normalized observation agrees with provider bytes."""
    ship_raw = [feature["attributes"] for part in shipping["raw"]
                for feature in json.loads(part["response_json"])["features"]]
    if [(r["date"], r["n_total"]) for r in ship_raw] != [(r["date"], r["n_total"]) for r in shipping["records"]]:
        raise ValueError("PortWatch observations differ from the retained response")
    if {r["portid"] for r in ship_raw} != {"chokepoint2"}:
        raise ValueError("This plan selects only the Panama Canal")
    raw_weather = weather["raw"]["daily"]
    if list(zip(raw_weather["time"], raw_weather["precipitation_sum"])) != [
            (r["event_time"], r["precipitation_mm"]) for r in weather["records"]]:
        raise ValueError("Weather observations differ from the retained response")
    raw_oil = json.loads(oil["raw"])["observations"]
    expected_oil = [(r["date"], None if r["value"] == "." else float(r["value"])) for r in raw_oil]
    if expected_oil != [(r["event_time"], r["value"]) for r in oil["records"]]:
        raise ValueError("Brent observations differ from the retained response")
    for source in (shipping, weather, oil):
        if source.get("simulated") or any(r.get("available_at") is not None for r in source["records"]):
            raise ValueError("This retained study must preserve real data and unknown publication")


def _weekly(shipping, weather, oil):
    ship = _index(shipping["records"], "date")
    rain = _index(weather["records"], "event_time")
    prices = _index(oil["records"], "event_time")
    weeks = []
    start = date(2022, 12, 19)
    while start <= date(2024, 12, 23):
        days = [start + timedelta(days=i) for i in range(7)]
        if any(d not in ship or d not in rain for d in days):
            raise ValueError("Incomplete daily shipping/weather week: " + start.isoformat())
        transit = sum(_number(ship[d]["n_total"], "daily transit calls") for d in days)
        rainfall = sum(_number(rain[d]["precipitation_mm"], "daily rainfall") for d in days)
        observed = [(d, _number(prices[d]["value"], "Brent price")) for d in days
                    if d in prices and prices[d]["value"] is not None]
        if transit <= 0 or rainfall < 0 or len(observed) < 3 or any(value <= 0 for _, value in observed):
            raise ValueError("Invalid transit/rainfall or insufficient positive oil prices: " + start.isoformat())
        weeks.append({"start": start, "transits": transit, "rainfall_mm": rainfall,
                      "brent": observed[-1][1], "brent_date": observed[-1][0].isoformat(),
                      "oil_observation_count": len(observed)})
        start += timedelta(days=7)
    return weeks


def build_study(directory=None):
    """Return source-bound weekly tables and prespecified native model controls."""
    directory = DIRECTORY if directory is None else Path(directory)
    plan = _load("plan.json", directory)
    originals = [_load(source[2], directory) for source in SOURCES]
    _validate_raw(*originals)
    weeks = _weekly(*originals)
    retrieved = max(datetime.fromisoformat(s["fetched_at"].replace("Z", "+00:00")) for s in originals)
    stamp = retrieved.astimezone(timezone.utc).isoformat()
    rows = []
    for previous, current, following in zip(weeks, weeks[1:], weeks[2:]):
        if current["start"] < date.fromisoformat(plan["first_feature_week"]):
            continue
        anchor = current["start"] + timedelta(days=7)
        rows.append({
            "event_time": _clock(anchor), "label_end": _clock(anchor + timedelta(days=7)),
            "feature_week_start": current["start"].isoformat(),
            "feature_week_end_exclusive": anchor.isoformat(),
            "available_at": None, "source_available_at": None,
            "retrieved_at": stamp, "known_from": stamp, "simulated": False,
            "transit_calls": current["transits"], "rainfall_mm": current["rainfall_mm"],
            "rainfall_100mm": current["rainfall_mm"] / 100,
            "brent_usd_per_barrel": current["brent"], "brent_price_date": current["brent_date"],
            "brent_observation_count": current["oil_observation_count"],
            "brent_return": math.log(current["brent"] / previous["brent"]),
            "shipping_shock": -math.log(current["transits"] / previous["transits"]),
            "next_brent_return": math.log(following["brent"] / current["brent"]),
            "brent_return_available_at": None, "shipping_shock_available_at": None,
            "rainfall_100mm_available_at": None, "next_brent_return_available_at": None,
        })
    if len(rows) != 103 or any(_day(b["event_time"]) - _day(a["event_time"]) != timedelta(days=7)
                               for a, b in zip(rows, rows[1:])):
        raise ValueError("The fixed retained study must contain 103 consecutive eligible calendar weeks")
    sources = []
    for (key, name, filename, fields, documentation), original in zip(SOURCES, originals):
        source_stamp = original["fetched_at"]
        selected = [{**{field: row[field] for field in fields},
                     "event_time": row["event_time"], "label_end": row["label_end"],
                     "feature_week_start": row["feature_week_start"],
                     "available_at": None, "known_from": source_stamp, "retrieved_at": source_stamp,
                     **{field + "_available_at": None for field in fields}} for row in rows]
        sources.append({"key": key, "name": name, "source_id": original["source_id"], "fields": fields,
                        "input_file": "shipping/" + filename, "input_sha256": INPUT_HASHES[filename],
                        "original_raw_sha256": _digest(original["raw"]), "documentation": documentation,
                        "snapshot": {"source_id": original["source_id"], "simulated": False,
                            "records": selected, "fetched_at": source_stamp,
                            "request": original.get("request", {"pages": original.get("requests", [])}),
                            "raw": {"original_response": original["raw"], "original_daily_records": original["records"],
                                    "original_input_sha256": INPUT_HASHES[filename], "plan_sha256": INPUT_HASHES["plan.json"],
                                    "transformations": plan["transformations"]},
                            "warnings": original.get("warnings", []) + ["Weekly retrospective transformation; event_time is a calendar anchor, not an evidenced publication time."],
                            "provenance": {"study_id": plan["id"], "original_raw_sha256": _digest(original["raw"]),
                                           "publication_clock": "unknown", "frequency": "weekly", "documentation": documentation}}})
    return {
        "id": plan["id"], "name": plan["name"], "question": plan["question"],
        "scope": plan["scope"], "sources": sources, "records": rows,
        "features": plan["augmented_features"], "baseline_features": plan["baseline_features"],
        "target": plan["target"],
        "split": {"train_end": "2023-12-31T23:59:59Z", "holdout_start": "2024-01-01T00:00:00Z"},
        "model_params": plan["fit"], "directional_hypothesis": plan["directional_hypothesis"],
        "plan": plan, "plan_sha256": INPUT_HASHES["plan.json"],
        "limitations": plan["limitations"], "transformations": plan["transformations"],
        "units": {"transit_calls": "AIS-derived transit calls per UTC week", "shipping_shock": "negative log change in weekly transit calls",
                  "rainfall_mm": "ERA5 precipitation mm per UTC week at one grid cell", "rainfall_100mm": "100 mm per UTC week",
                  "brent_usd_per_barrel": "USD per barrel", "brent_return": "weekly spot log change",
                  "next_brent_return": "subsequent weekly spot log change"},
    }


if __name__ == "__main__":
    study = build_study()
    print(json.dumps({"id": study["id"], "sources": len(study["sources"]), "weekly_rows": len(study["records"]),
                      "training_rows": sum(row["event_time"] <= study["split"]["train_end"] for row in study["records"]),
                      "holdout_rows": sum(row["event_time"] >= study["split"]["holdout_start"] for row in study["records"]),
                      "all_publication_times_unknown": all(row["available_at"] is None for row in study["records"]),
                      "native_models_run": False}))
