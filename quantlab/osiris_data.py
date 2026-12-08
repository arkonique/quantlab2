"""Anonymous snapshots from fixed observational Osiris routes, with quality labels."""
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import re
from urllib.parse import urlsplit

from .connectors import ConnectorError, _request


BASE = "https://osirisai.live"
SOURCE_COMMIT = "ad6ab87f2f91354e85913306d237d44a7d652c5b"
MAX_ROWS = 100000
DATASETS = {
    "earthquakes": ("earthquakes", ("earthquakes",), "USGS occurrence observations"),
    "weather": ("weather", ("events",), "NASA EONET / NWS / GDACS reported alerts"),
    "wind_times": ("wind", (), "NOAA GFS available forecast/reference times"),
    "wind_field": ("wind", (), "NOAA GFS model wind field, encoded tenths of m/s"),
    "space_weather": ("space-weather", ("kp", "alerts", "solar_flares"), "NOAA SWPC measurements and alerts; provider storm label is derived"),
    "satellites": ("satellites", ("satellites",), "Propagated TLE positions and keyword mission labels; not observed locations"),
    "flights": ("flights", ("commercial_flights", "private_flights", "private_jets", "military_flights", "gps_jamming"), "Hosted aircraft reports; categories can overlap; jamming is an inferred label"),
    "maritime": ("maritime", ("ports", "chokepoints", "ships"), "Curated port/chokepoint reference plus optional hosted vessel reports; congestion is not independently measured"),
    "news": ("news", ("news",), "Secondary reported news/text; editorial lean and keyword risk/location labels are not measurements"),
    "disasters": ("gdelt", ("events",), "GDACS disaster alerts; this route is not GDELT"),
    "gdelt_events": ("gdelt-events", ("events",), "GDELT coded news events and geocoded mentions, not verified incidents"),
    "markets": ("markets", ("indices", "stocks", "oil", "commodities", "crypto", "fx"), "Secondary Yahoo quotes; instrument units/contract identity are not inferred"),
    "crypto": ("crypto", ("prices",), "Secondary CoinGecko USD price snapshot; quote time may be undisclosed"),
    "cctv": ("cctv", ("cameras",), "Public camera inventory/URLs, not retained image pixels or a verified capture time"),
    "frontlines": ("frontlines", ("features",), "DeepState published territorial map; not independently verified conflict events"),
    "conflicts": ("conflicts", ("zones",), "Curated conflict zones/severity with headline enrichment; not measured risk"),
    "transit": ("transit", ("vehicles",), "Operator GTFS-Realtime vehicle reports in an explicit bounding box"),
    "infrastructure": ("infrastructure", ("infrastructure",), "Curated facility reference and heuristic seismic status; not measured operating availability"),
    "cyber_threats": ("cyber-threats", ("threats",), "CISA known-exploited vulnerabilities; Osiris assigns severity/aggregate threat labels"),
    "cyber_indicators": ("cyber-attacks", ("indicators",), "Published C2 indicators; not probes, active scans or confirmed attacks on named firms"),
    "fires": ("fires", ("fires",), "NASA FIRMS detections plus EONET volcano references; invented volcano measurements are suppressed"),
    "country_risk": ("country-risk", ("countries", "exchanges"), "Editorial baseline/heuristic risk and simplified exchange schedules, not calibrated probabilities or holiday calendars"),
    "rain_frames": ("rain", ("frames",), "RainViewer frame references; image tiles are not fetched"),
    "internet_outages": ("radar", ("outages",), "IODA inferred connectivity disruptions; not independently confirmed physical outages"),
}


def _integer(value, label, low=1, high=10000):
    if type(value) is not int or not low <= value <= high:
        raise ConnectorError(f"{label} must be an integer from {low} to {high}")
    return value


def _number(value, label, low=None, high=None):
    try:
        valid = type(value) in {int, float} and math.isfinite(value)
    except OverflowError:
        valid = False
    if not valid or low is not None and value < low or high is not None and value > high:
        raise ConnectorError("Invalid Osiris " + label)
    return value


def _time(value, *, required=False):
    try:
        if not isinstance(value, str) or len(value) > 100:
            raise ValueError()
        result = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if result.tzinfo is None:
            raise ValueError()
        return result.astimezone(timezone.utc).isoformat()
    except (ValueError, OverflowError):
        if required:
            raise ConnectorError("Use a timezone-qualified ISO wind run/time from wind_times") from None
        return None


def _epoch(value, milliseconds=False):
    try:
        value = _number(value, "observation epoch")
        return datetime.fromtimestamp(value / (1000 if milliseconds else 1), timezone.utc).isoformat()
    except (ValueError, OverflowError, OSError):
        raise ConnectorError("Osiris observation epoch is outside supported bounds") from None


def _bbox(value):
    if value is None:
        return None
    if not isinstance(value, list) or len(value) != 4:
        raise ConnectorError("bbox must contain west, south, east, north")
    west, south, east, north = value
    for number, label, low, high in ((west,"west",-180,180),(east,"east",-180,180),(south,"south",-90,90),(north,"north",-90,90)):
        _number(number, label, low, high)
    if west >= east or south >= north:
        raise ConnectorError("bbox must have positive width/height without crossing the antimeridian")
    return value


def _object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON field")
        result[key] = value
    return result


def _decode(text):
    try:
        valid = isinstance(text, str) and len(text.encode("utf-8")) <= 8 * 1024 * 1024
    except UnicodeError:
        valid = False
    if not valid:
        raise ConnectorError("Osiris snapshots must be UTF-8 JSON of at most 8 MiB")
    try:
        def nonfinite(_):
            raise ValueError()
        result = json.loads(text, object_pairs_hook=_object, parse_constant=nonfinite)
        json.dumps(result, allow_nan=False)
    except (ValueError, UnicodeError, RecursionError):
        raise ConnectorError("Osiris returned invalid, duplicate-field or non-finite JSON") from None
    if isinstance(result, dict) and result.get("error"):
        raise ConnectorError("Osiris reported an upstream error; no observations accepted")
    return result


def _items(dataset, document):
    """Select source-declared collections; raw data retains all omitted metadata."""
    if dataset == "crypto":
        if not isinstance(document, list):
            raise ConnectorError("Osiris crypto must return a price array")
        return [("prices", item) for item in document]
    if not isinstance(document, dict):
        raise ConnectorError("Osiris dataset must return a JSON object")
    if dataset == "wind_times":
        if _time(document.get("run")) is None or not isinstance(document.get("times"), list) or not document["times"]:
            raise ConnectorError("Osiris wind run/time index is invalid")
        return [("times", {"run": document["run"], "valid_time": value}) for value in document["times"]]
    if dataset == "wind_field":
        ni = _integer(document.get("ni"), "wind ni", 1, 2000)
        nj = _integer(document.get("nj"), "wind nj", 1, 2000)
        if ni * nj > 1000000 or _time(document.get("refTime")) is None:
            raise ConnectorError("Osiris wind grid dimensions/reference time are invalid")
        for field in ("u", "v"):
            values = document.get(field)
            if not isinstance(values, list) or len(values) != ni * nj:
                raise ConnectorError("Osiris wind component shape is invalid")
            for value in values:
                _integer(value, "wind component in tenths of m/s", -100000, 100000)
        for field in ("la1", "lo1", "dx", "dy"):
            _number(document.get(field), "wind grid " + field)
        if document["dx"] <= 0 or document["dy"] <= 0:
            raise ConnectorError("Osiris wind grid spacing must be positive")
        return [("field", document)]
    if dataset == "frontlines":
        frontlines = document.get("frontlines")
        mapping = frontlines.get("map") if isinstance(frontlines, dict) else None
        if not isinstance(mapping, dict) or mapping.get("type") != "FeatureCollection" or not isinstance(mapping.get("features"), list):
            raise ConnectorError("Osiris frontline map must contain a GeoJSON FeatureCollection")
        return [("features", item) for item in mapping["features"]]
    if dataset == "markets":
        output = []
        for group in DATASETS[dataset][1]:
            quotes = document.get(group)
            if not isinstance(quotes, dict):
                raise ConnectorError("Osiris market quote groups are invalid")
            for name, quote in quotes.items():
                if not isinstance(quote, dict):
                    raise ConnectorError("Osiris market quote is invalid")
                output.append((group, {**quote, "group_label": name}))
        return output
    if dataset == "space_weather":
        if type(document.get("kp_available")) is not bool:
            raise ConnectorError("Osiris space weather lacks an explicit Kp availability flag")
        output = []
        if document["kp_available"]:
            _number(document.get("kp_index"), "Kp index", 0, 9)
            output.append(("kp", {key: document.get(key) for key in ("kp_index", "kp_timestamp", "storm_level")}))
        for field in ("alerts", "solar_flares"):
            if not isinstance(document.get(field), list):
                raise ConnectorError("Osiris space-weather alert/flare schema is invalid")
            output.extend((field, item) for item in document[field])
        return output
    output = []
    for field in DATASETS[dataset][1]:
        if not isinstance(document.get(field), list):
            raise ConnectorError("Osiris snapshot lacks its declared " + field + " array")
        output.extend((field, item) for item in document[field])
    return output


def _record(dataset, collection, item, document, index):
    if not isinstance(item, dict) or not item or len(item) > 200:
        raise ConnectorError("Osiris returned an invalid collection record")
    provider = dict(item)
    notes = []
    if dataset == "frontlines":
        geometry = item.get("geometry")
        if (item.get("type") != "Feature" or not isinstance(item.get("properties"), dict)
                or not isinstance(geometry, dict) or geometry.get("type") not in {"Point", "MultiPoint", "LineString", "MultiLineString", "Polygon", "MultiPolygon", "GeometryCollection"}
                or not isinstance(geometry.get("geometries" if geometry["type"] == "GeometryCollection" else "coordinates"), list)):
            raise ConnectorError("Osiris frontline feature lacks its GeoJSON geometry/properties")
    # These source-code constants are drawing/heuristic values, not observations.
    if dataset == "fires" and (item.get("type") == "volcano" or str(item.get("title", "")).startswith("[VOLCANO]")):
        for field in ("brightness", "frp", "confidence"):
            provider[field] = None
        notes.append("Provider's fixed volcano brightness/FRP/confidence are suppressed; original values remain only in raw JSON.")
    if dataset == "maritime" and collection in {"ports", "chokepoints"}:
        for field in ("congestion", "dwell_time", "risk"):
            if field in provider:
                provider[field] = None
        if not document.get("ships"):
            for field in ("ships_nearby", "ships_waiting"):
                if field in provider:
                    provider[field] = None
        if "volume" in provider:
            provider["volume"] = provider.get("throughput")
        if "traffic" in provider:
            provider["traffic"] = provider.get("share")
        notes.append("Curated reference; heuristic congestion/dwell/risk suppressed, absent vessel coverage is not zero activity.")
    if dataset == "cyber_threats":
        provider["severity"] = None
        notes.append("Provider's hard-coded CRITICAL severity is suppressed; CISA listing does not assign that measured severity.")
    if dataset == "infrastructure":
        provider["status"] = None
        notes.append("Provider's curated/heuristic facility status is suppressed; no operating status was measured.")
    lat, lon = item.get("lat"), item.get("lng")
    if lat is not None or lon is not None:
        lat = _number(lat, "latitude", -90, 90)
        lon = _number(lon, "longitude", -180, 180)
    if dataset == "weather" and lat == lon == 0:
        lat = lon = None
        provider["lat"] = provider["lng"] = None
        notes.append("Provider zero/zero fallback is not a verified alert location.")
    event = None
    if dataset == "earthquakes":
        if not isinstance(item.get("id"), str):
            raise ConnectorError("Osiris earthquake ID is invalid")
        event = _epoch(item.get("time"), milliseconds=True)
        _number(item.get("magnitude"), "earthquake magnitude")
    elif dataset == "transit":
        if item.get("t") is not None:
            event = _epoch(item["t"])
    elif dataset in {"markets", "rain_frames"} and item.get("time") is not None:
        event = _epoch(item["time"], milliseconds=dataset == "rain_frames")
    elif dataset == "space_weather" and collection == "kp":
        event = _time(item.get("kp_timestamp"))
    elif dataset == "news":
        event = _time(item.get("published"))
    elif dataset == "wind_times":
        event = _time(item.get("valid_time"), required=True)
    elif dataset == "wind_field":
        event = None
    if dataset in {"markets", "crypto"}:
        _number(item.get("price"), "quote price")
    row = {"record_type": "osiris_" + dataset, "collection": collection, "provider_row_index": index,
           "provider_record": provider, "latitude": lat, "longitude": lon, "event_time": event,
           "available_at": None, "data_basis": DATASETS[dataset][2], "quality_notes": notes}
    # Common text fields make saved news/docs usable by the guided text tools.
    for target, candidates in {"title": ("title", "name", "label", "place", "group_label"),
                               "text": ("description", "summary", "message"),
                               "url": ("url", "link", "sourceUrl", "reference"),
                               "identifier": ("id", "icao24", "noradId", "symbol", "code")}.items():
        row[target] = next((item[key] for key in candidates if type(item.get(key)) in {str, int}), None)
    if row["url"] is not None:
        try:
            reference = urlsplit(str(row["url"]))
            if reference.scheme not in {"http", "https"} or not reference.hostname or reference.username or reference.password or any(ord(c) < 32 for c in str(row["url"])):
                row["url"] = None
        except ValueError:
            row["url"] = None
    if dataset == "wind_field":
        row.update(component_units="0.1 m/s", component_scale_to_m_per_s=0.1, height_m=10,
                   model_reference_time=_time(document.get("refTime"), required=True),
                   grid_order="rows north to south; coordinates/spacing retained in provider_record")
    return row


def fetch(source_id, params=None, credentials=None):
    params = {} if params is None else params
    if source_id != "osiris_ai" or not isinstance(params, dict) or credentials not in (None, {}):
        raise ConnectorError("Osiris public snapshots accept object parameters and no credentials")
    if params.get("mode") != "public_snapshot":
        raise ConnectorError("Use explicit mode public_snapshot; legacy imports/authorized-instance APIs remain separate")
    dataset = params.get("dataset", "earthquakes")
    if not isinstance(dataset, str) or dataset not in DATASETS:
        raise ConnectorError("Select a documented observational Osiris dataset")
    allowed = {"mode", "dataset", "collection", "limit", "offset", "bbox"}
    query = {}
    if dataset == "cctv":
        allowed.add("region")
        region = params.get("region")
        if not isinstance(region, str) or not re.fullmatch(r"[a-z][a-z0-9-]{0,49}", region) or region == "all":
            raise ConnectorError("Select one explicit Osiris CCTV region, such as uk; global/all retrieval is not automatic")
        query["region"] = region
    elif dataset == "wind_field":
        allowed |= {"run", "time"}
        query = {"run": _time(params.get("run"), required=True), "t": _time(params.get("time"), required=True)}
    elif dataset == "gdelt_events":
        allowed |= {"quad", "min_articles", "provider_limit"}
        query = {"limit": _integer(params.get("provider_limit", 600), "provider_limit", 1, 2000)}
        if "quad" in params:
            values = params["quad"]
            if not isinstance(values, list) or not values or any(type(value) is not int or value not in {1,2,3,4} for value in values) or len(set(values)) != len(values):
                raise ConnectorError("quad must be distinct GDELT classes from 1 through4")
            query["quad"] = ",".join(map(str, values))
        if "min_articles" in params:
            query["min_articles"] = _integer(params["min_articles"], "min_articles", 1, 1000000)
    if set(params) - allowed:
        raise ConnectorError("Unsupported fields for this Osiris public dataset")
    box = _bbox(params.get("bbox"))
    if dataset in {"wind_times", "wind_field", "frontlines"} and box is not None:
        raise ConnectorError("This dataset retains its grid/geometry; bbox filtering is not implemented for it")
    if dataset == "transit":
        if box is None:
            raise ConnectorError("Osiris transit requires an explicit bbox")
        query["bbox"] = ",".join(map(str, box))
    limit = _integer(params.get("limit", 1000), "limit")
    offset = _integer(params.get("offset", 0), "offset", 0, MAX_ROWS)
    collection = params.get("collection")
    collections = DATASETS[dataset][1] or (("times",) if dataset == "wind_times" else ("field",))
    if collection is not None and (not isinstance(collection, str) or collection not in collections):
        raise ConnectorError("Select one of this dataset's declared collections")
    url = BASE + "/api/" + DATASETS[dataset][0]
    raw = _request(url, query or None, headers={"Accept": "application/json"}, text=True, retry_429=False)
    document = _decode(raw)
    items = _items(dataset, document)
    if len(items) > MAX_ROWS:
        raise ConnectorError("Osiris snapshot exceeds 100,000 collection rows")
    if dataset == "cctv" and (not isinstance(document.get("regions"), list) or query["region"] not in document["regions"]):
        raise ConnectorError("Osiris did not confirm the requested CCTV region")
    stamp = datetime.now(timezone.utc).isoformat()
    rows, matching = [], 0
    for index, (kind, item) in enumerate(items):
        row = _record(dataset, kind, item, document, index)
        if dataset == "wind_field":
            row.update(event_time=query["t"], requested_valid_time=query["t"], requested_run=query["run"])
        if collection is not None and kind != collection:
            continue
        if box is not None and (row["longitude"] is None or row["latitude"] is None
                               or not box[0] <= row["longitude"] <= box[2] or not box[1] <= row["latitude"] <= box[3]):
            continue
        matching += 1
        if offset < matching <= offset + limit:
            rows.append({**row, "source_id": source_id, "retrieved_at": stamp, "known_from": stamp})
    if not items:
        raise ConnectorError("Osiris returned no usable records; an empty hosted response does not establish zero real-world activity")
    return {"source_id": source_id, "fetched_at": stamp, "records": rows, "raw": raw,
            "request": {"url": url, "method": "GET", "params": query},
            "warnings": ["Secondary hosted snapshot. Source availability, coverage, upstream rights and reported/derived labels require review; no provider data entitlement is inferred from the source-code MIT licence.",
                         "Snapshot generation is not original observation or publication. available_at stays unknown; known_from is this retrieval.",
                         "URLs/HTML are inert retained references. No linked article, camera image, stream, tile, active scan, AI action or account endpoint is fetched.",
                         DATASETS[dataset][2]],
            "provenance": {"provider_origin_verified": True, "upstream_observations_independently_verified": False,
                           "schema_validated": True, "validated_empty_response": False, "transport": "anonymous_fixed_host_public_snapshot",
                           "dataset": dataset, "data_basis": DATASETS[dataset][2], "hosted_code_version_verified": False,
                           "reference_source_commit": SOURCE_COMMIT, "reference_source_route": "src/app/api/" + DATASETS[dataset][0] + "/route.ts",
                           "snapshot_timestamp_reported": document.get("timestamp") if isinstance(document, dict) else None,
                           "provider_status": {key: document[key] for key in ("source", "sources", "providers", "feeds", "pendingRegions", "methodology", "window", "fetched_at", "kp_available")
                                               if isinstance(document, dict) and key in document},
                           "selection": {"provider_collection_rows": len(items), "matching_rows": matching, "offset": offset, "limit": limit,
                                         "returned_rows": len(rows), "local_selection": True, "bbox": box,
                                         "next_offset": offset + limit if offset + limit < matching else None,
                                         "complete_provider_coverage_verified": False},
                           "module_hashes": {"osiris_data.py": hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}}}
