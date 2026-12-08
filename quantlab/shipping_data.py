"""Bounded port-activity downloads and local NOAA AIS CSV imports."""
from __future__ import annotations

import csv
from datetime import date, datetime, time, timezone
import hashlib
import io
import json
import math
from pathlib import Path
import re

from .connectors import ConnectorError, _request, _scrub


PORTWATCH_URL = "https://services9.arcgis.com/weJ1QsnbMYJlCHdG/ArcGIS/rest/services/Daily_Ports_Data/FeatureServer/0/query"
NOAA_URL = "https://coast.noaa.gov/accessais/"
GFW_URL = "https://gateway.api.globalfishingwatch.org/v3/vessels/search"
GFW_DATASET = "public-global-vessel-identity:latest"
GFW_DATASETS = frozenset((GFW_DATASET, "public-global-vessel-identity:v4.0", "public-global-vessel-identity:v5.0"))
METRICS = {"portcalls", "portcalls_cargo", "portcalls_container", "portcalls_dry_bulk",
           "portcalls_tanker", "import", "export"}
MAX_AIS_BYTES = 4 * 1024 * 1024
MAX_AIS_ROWS = 10000


def _instant(value, label):
    try:
        result = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if result.tzinfo is None:
            raise ValueError()
        return result.astimezone(timezone.utc)
    except (TypeError, ValueError, OverflowError):
        raise ConnectorError(label + " must be a timezone-bearing timestamp") from None


def _day(value, label):
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        raise ConnectorError(label + " must be YYYY-MM-DD")
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise ConnectorError(label + " must be a valid date") from None


def _number(value, label, *, maximum=None, integer=False):
    if isinstance(value, bool):
        raise ConnectorError("Invalid " + label)
    try:
        result = float(value)
    except (TypeError, ValueError, OverflowError):
        raise ConnectorError("Invalid " + label) from None
    if not math.isfinite(result) or result < 0 or maximum is not None and result > maximum:
        raise ConnectorError("Invalid " + label)
    if integer and result != int(result):
        raise ConnectorError("Invalid " + label)
    return int(result) if integer else result


def _snapshot(source_id, params, records, raw, stamp, *, imported=False):
    for record in records:
        record.update(source_id=source_id, retrieved_at=stamp, known_from=stamp, available_at=None)
    return {"source_id": source_id, "fetched_at": stamp, "records": records, "raw": raw,
            "request": {"url": NOAA_URL if imported else PORTWATCH_URL,
                        "method": "IMPORT" if imported else "GET", "params": params},
            "warnings": ["Observation dates are not publication times. Fresh downloads cannot establish historical signal availability.",
                         "AIS-derived activity is not a cargo manifest, verified shipment quantity or complete global vessel coverage."],
            "provenance": {"module_hashes": {"shipping_data.py": hashlib.sha256(Path(__file__).read_bytes()).hexdigest()},
                           "transport": "user_supplied_csv" if imported else "official_arcgis_api",
                           "provider_download_verified": not imported,
                           "publication_clock": "unknown; known_from is this retrieval/import time",
                           "attribution": "NOAA Office for Coastal Management / US Coast Guard, AccessAIS" if imported
                           else "Source: International Monetary Fund, PortWatch. https://portwatch.imf.org/"}}


def _portwatch(params, stamp):
    if set(params) - {"port_id", "start", "end", "metric"}:
        raise ConnectorError("PortWatch accepts port_id, start, end and metric only")
    port_id = params.get("port_id")
    if not isinstance(port_id, str) or not re.fullmatch(r"port[0-9]{1,8}", port_id):
        raise ConnectorError("port_id must be an IMF port identifier such as port1350")
    start, end = _day(params.get("start"), "start"), _day(params.get("end"), "end")
    if not 0 <= (end - start).days <= 365:
        raise ConnectorError("PortWatch requests must span at most 366 days in increasing order")
    metric = params.get("metric", "portcalls_cargo")
    if not isinstance(metric, str) or metric not in METRICS:
        raise ConnectorError("Unsupported PortWatch metric")
    query = {"f": "json", "where": f"portid='{port_id}' AND date >= DATE '{start}' AND date <= DATE '{end}'",
             "outFields": "date,portid,portname,country,ISO3," + metric,
             "returnGeometry": "false", "orderByFields": "date ASC", "resultRecordCount": 1000}
    raw = _request(PORTWATCH_URL, query)
    if not isinstance(raw, dict) or raw.get("error") or not isinstance(raw.get("features"), list):
        raise ConnectorError("PortWatch returned an error or an unexpected schema")
    if raw.get("exceededTransferLimit"):
        raise ConnectorError("PortWatch response is incomplete; narrow the date range")
    features = raw["features"]
    if len(features) > 1000:
        raise ConnectorError("PortWatch response exceeds the bounded request")
    records, seen = [], set()
    for feature in features:
        attributes = feature.get("attributes") if isinstance(feature, dict) else None
        if not isinstance(attributes, dict) or attributes.get("portid") != port_id:
            raise ConnectorError("PortWatch returned an unexpected port identity")
        observed = _day(attributes.get("date"), "PortWatch observation date")
        if not start <= observed <= end or observed in seen:
            raise ConnectorError("PortWatch dates are duplicated or outside the requested range")
        seen.add(observed)
        value = _number(attributes.get(metric), "PortWatch value", integer=metric.startswith("portcalls"))
        metadata = {key: attributes.get(key) for key in ("portid", "portname", "country", "ISO3")}
        if any(not isinstance(value, str) or len(value) > 256 for value in metadata.values()):
            raise ConnectorError("PortWatch returned invalid port metadata")
        records.append({**metadata, "record_type": "port_activity", "date": observed.isoformat(),
                        "event_time": observed.isoformat() + "T23:59:59Z", "metric": metric, "value": value,
                        "units": "port_calls" if metric.startswith("portcalls") else "estimated_metric_tonnes"})
    records.sort(key=lambda row: row["date"])
    result = _snapshot("imf_portwatch", query, records, json.dumps(raw, ensure_ascii=False, allow_nan=False), stamp)
    result["provenance"]["coverage"] = {"port_id": port_id, "start": str(start), "end": str(end),
                                         "returned_days": len(records), "missing_days_filled": False}
    if not records:
        result["warnings"].append("No observations matched the selected port and date range.")
    return result


def import_ais_csv(text, *, retrieved_at=None):
    """Validate a small AccessAIS CSV export; its provider origin is not verified."""
    if not isinstance(text, str) or len(text.encode("utf-8")) > MAX_AIS_BYTES:
        raise ConnectorError("AIS CSV must be UTF-8 text of at most 4 MiB")
    stamp = (_instant(retrieved_at, "retrieved_at") if retrieved_at is not None
             else datetime.now(timezone.utc)).isoformat()
    reader = csv.DictReader(io.StringIO(text.lstrip("\ufeff")))
    required = {"MMSI", "BaseDateTime", "LAT", "LON"}
    aliases = {"mmsi": "MMSI", "basedatetime": "BaseDateTime", "lat": "LAT", "latitude": "LAT",
               "lon": "LON", "longitude": "LON", "sog": "SOG", "speedoverground": "SOG"}
    columns = {}
    if not reader.fieldnames or len(set(reader.fieldnames)) != len(reader.fieldnames):
        raise ConnectorError("AIS CSV requires unique column names")
    for name in reader.fieldnames:
        canonical = aliases.get(re.sub(r"[_ ]", "", name.casefold()))
        if canonical:
            if canonical in columns:
                raise ConnectorError("AIS CSV has ambiguous duplicate coordinate/time columns")
            columns[canonical] = name
    if not required <= set(columns):
        raise ConnectorError("AIS CSV requires MMSI, BaseDateTime/base_date_time, LAT/latitude and LON/longitude")
    records, seen = [], set()
    try:
        for index, row in enumerate(reader, 1):
            if index > MAX_AIS_ROWS:
                raise ConnectorError("AIS CSV exceeds 10,000 rows; export a smaller area or time range")
            if None in row or any(value is None for value in row.values()):
                raise ConnectorError("AIS CSV row does not match its header")
            row = {canonical: row[name] for canonical, name in columns.items()}
            mmsi = row["MMSI"].strip()
            if not re.fullmatch(r"[0-9]{9}", mmsi):
                raise ConnectorError("AIS MMSI must contain nine digits")
            timestamp = row["BaseDateTime"].strip()
            # AccessAIS BaseDateTime is UTC; timezone-less values use that documented convention.
            if re.fullmatch(r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:\.\d+)?", timestamp):
                timestamp = timestamp.replace(" ", "T") + "Z"
            event = _instant(timestamp, "AIS BaseDateTime")
            if event > _instant(stamp, "retrieved_at"):
                raise ConnectorError("AIS event time cannot follow its import time")
            try:
                latitude, longitude = float(row["LAT"]), float(row["LON"])
            except (TypeError, ValueError):
                raise ConnectorError("AIS latitude/longitude must be numeric") from None
            if not math.isfinite(latitude) or not math.isfinite(longitude) or not -90 <= latitude <= 90 or not -180 <= longitude <= 180:
                raise ConnectorError("AIS latitude/longitude are outside valid bounds")
            identity = (mmsi, event.isoformat())
            if identity in seen:
                raise ConnectorError("AIS contains duplicate MMSI/timestamp records; review the input")
            seen.add(identity)
            raw_speed = row.get("SOG", "").strip()
            speed = _number(raw_speed, "AIS speed over ground", maximum=102.3) if raw_speed else None
            if speed == 102.3:
                speed = None
            records.append({"record_type": "ais_position", "mmsi": mmsi, "event_time": event.isoformat(),
                            "date": event.date().isoformat(), "latitude": latitude, "longitude": longitude,
                            "speed_over_ground_knots": speed, "speed_over_ground_raw": raw_speed or None})
    except csv.Error:
        raise ConnectorError("AIS CSV could not be parsed") from None
    if not records:
        raise ConnectorError("AIS CSV contains no observations")
    result = _snapshot("marine_cadastre", {"mode": "csv_import", "input_sha256": hashlib.sha256(text.encode()).hexdigest()},
                       records, text, stamp, imported=True)
    result["provenance"]["coverage"] = {"scope": "user-selected US-coastal AIS point export", "rows": len(records),
                                         "provider_origin_verified": False, "complete_vessel_tracks": False}
    return result


def _fishing_watch(params, credentials, stamp):
    if set(params) - {"query", "limit"}:
        raise ConnectorError("GFW vessel search accepts query and limit only")
    token = credentials.get("api_key")
    if set(credentials) != {"api_key"} or not isinstance(token, str) or not 3 <= len(token) <= 4096 or any(c.isspace() for c in token):
        raise ConnectorError("Enter your own GFW API access token in the masked api_key field")
    query = params.get("query")
    if not isinstance(query, str) or not 3 <= len(query) <= 120 or any(ord(c) < 32 for c in query):
        raise ConnectorError("GFW query must be a vessel name, MMSI or IMO of 3–120 characters")
    limit = params.get("limit", 20)
    if type(limit) is not int or not 1 <= limit <= 50:
        raise ConnectorError("GFW limit must be an integer between 1 and 50")
    request = {"query": query, "datasets[0]": GFW_DATASET, "limit": limit}
    raw = _request(GFW_URL, request, headers={"Authorization": "Bearer " + token})
    if not isinstance(raw, dict) or raw.get("error") or not isinstance(raw.get("entries"), list) or len(raw["entries"]) > limit:
        raise ConnectorError("GFW returned an unexpected bounded vessel-search response")
    safe = _scrub(raw, credentials)
    records = []
    for entry in safe["entries"]:
        if not isinstance(entry, dict) or entry.get("dataset") not in GFW_DATASETS:
            raise ConnectorError("GFW returned an unexpected vessel dataset")
        records.append({"record_type": "gfw_vessel_identity", "dataset": entry["dataset"],
                        "event_time": None, "vessel_record": entry})
    result = _snapshot("global_fishing_watch", _scrub(request, credentials), records,
                       json.dumps(safe, ensure_ascii=False, allow_nan=False), stamp)
    result["request"]["url"] = GFW_URL
    result["provenance"].update(attribution="Powered by Global Fishing Watch. https://globalfishingwatch.org/",
                                transport="official_gfw_api",
                                license_scope="CC BY-NC 4.0; eligible noncommercial research only; trading rights are not inferred",
                                coverage={"requested_dataset": GFW_DATASET,
                                          "returned_datasets": sorted({row["dataset"] for row in records}),
                                          "returned": len(records), "limit": limit,
                                          "complete_global_ais": False, "provider_total": safe.get("total")})
    result["warnings"].append("Bounded current vessel-identity search only. This is not raw AIS, complete fleet coverage or a historical point-in-time vessel master.")
    if raw.get("since") or raw.get("nextOffset") is not None or isinstance(raw.get("total"), int) and raw["total"] > len(records):
        result["warnings"].append("More vessel-search results may exist; this adapter retains one bounded page.")
    return result


def fetch(source_id, params=None, credentials=None):
    if not isinstance(params, dict) or credentials is not None and not isinstance(credentials, dict):
        raise ConnectorError("Shipping sources require parameter and credential objects")
    stamp = datetime.now(timezone.utc).isoformat()
    if source_id == "global_fishing_watch":
        return _fishing_watch(params, credentials or {}, stamp)
    if credentials:
        raise ConnectorError("NOAA AIS imports and IMF PortWatch require no API credentials")
    if source_id == "imf_portwatch":
        return _portwatch(params, stamp)
    if source_id == "marine_cadastre":
        if set(params) != {"mode", "csv_text"} or params.get("mode") != "csv_import":
            raise ConnectorError("Marine Cadastre accepts mode=csv_import and csv_text from a small AccessAIS export")
        return import_ais_csv(params["csv_text"], retrieved_at=stamp)
    raise ConnectorError("Unknown shipping source")


def causal_pairs(shipping, intervals):
    """Join only observations already known before each declared return interval."""
    candidates = []
    for row in shipping:
        observed = _day(row.get("date"), "shipping date")
        known = _instant(row.get("known_from"), "shipping known_from")
        if known <= datetime.combine(observed, time.max, timezone.utc):
            raise ConnectorError("Daily shipping totals cannot be known before their observation day has ended")
        value = _number(row.get("value"), "shipping value")
        candidates.append((known, observed, value))
    pairs = []
    previous_end = None
    for interval in intervals:
        decision = _instant(interval.get("decision_at"), "decision_at")
        start = _instant(interval.get("start_at"), "start_at")
        end = _instant(interval.get("end_at"), "end_at")
        if not decision <= start < end or previous_end is not None and start < previous_end:
            raise ConnectorError("Return intervals must follow their decisions and cannot overlap")
        previous_end = end
        eligible = [item for item in candidates if item[0] <= decision]
        if not eligible:
            raise ConnectorError("No shipping observation was known at a decision time; use archived vintages or prospective observations")
        known, observed, value = max(eligible, key=lambda item: (item[1], item[0]))
        first = _number(interval.get("start_price"), "start_price")
        last = _number(interval.get("end_price"), "end_price")
        if first == 0 or last == 0:
            raise ConnectorError("Return prices must be positive")
        pairs.append({"decision_at": decision.isoformat(), "shipping_date": observed.isoformat(),
                      "shipping_known_from": known.isoformat(), "return_start": start.isoformat(),
                      "return_end": end.isoformat(), "x": value, "y": last / first - 1})
    if not pairs:
        raise ConnectorError("At least one aligned shipping/return interval is required")
    return {"x": [row["x"] for row in pairs], "y": [row["y"] for row in pairs], "pairs": pairs}
