"""Bounded queries over FHWA's public national 2024 HPMS road-section export."""
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import re

from .connectors import ConnectorError
from .free_geospatial_data import _bbox, _bytes_request


SOURCE_ID = "us_road_activity"
DATASET_ID = "42um-tgh5"
URL = "https://data.transportation.gov/resource/42um-tgh5.json"
METADATA_URL = "https://data.transportation.gov/api/views/42um-tgh5.json"
DOCUMENTATION_URL = "https://data.transportation.gov/Roadways-and-Bridges/HPMS-Spatial-All-Sections-2024/42um-tgh5"
FIELD_MANUAL = "https://www.fhwa.dot.gov/Policyinformation/hpms/fieldmanual/page05.cfm"
YEAR = 2024
STATES = frozenset("01 02 04 05 06 08 09 10 11 12 13 15 16 17 18 19 20 21 22 23 24 25 26 27 28 29 30 31 32 33 34 35 36 37 38 39 40 41 42 44 45 46 47 48 49 50 51 53 54 55 56 72".split())
MAX_BYTES = 8 * 1024 * 1024
MAX_COORDINATES = 250000
REQUIRED_COLUMNS = {"shapeid": "number", "stateid": "number", "year_record": "number", "aadt": "number", "line": "line"}


def _json(url, query=None):
    payload = _bytes_request(url, query, maximum=MAX_BYTES)
    try:
        return json.loads(payload.decode("utf-8-sig"), parse_constant=_reject_constant)
    except (UnicodeError, ValueError, RecursionError):
        raise ConnectorError("DOT road-activity response is not bounded valid JSON") from None


def _reject_constant(value):
    raise ValueError("Nonfinite JSON constant")


def _integer(value, label, minimum=0, maximum=2147483647, *, nullable=False):
    if value is None and nullable:
        return None
    if isinstance(value, str) and re.fullmatch(r"\d{1,16}(?:\.0+)?", value):
        value = int(value.split(".", 1)[0])
    if type(value) is not int or not minimum <= value <= maximum:
        raise ConnectorError(label + " must be an integer within its documented bounds")
    return value


def _state(value):
    if isinstance(value, str) and re.fullmatch(r"\d{1,2}", value):
        value = int(value)
    if type(value) is not int or f"{value:02d}" not in STATES:
        raise ConnectorError("Choose a US state/DC/Puerto Rico two-digit FIPS code")
    return f"{value:02d}"


def _number(value, label, *, minimum=None):
    if value is None:
        return None
    if type(value) not in {str, int, float}:
        raise ConnectorError("Invalid " + label)
    try:
        result = float(value)
    except (ValueError, OverflowError):
        raise ConnectorError("Invalid " + label) from None
    if not math.isfinite(result) or minimum is not None and result < minimum:
        raise ConnectorError("Invalid " + label)
    return result


def _text(value, label):
    if value is not None and (not isinstance(value, str) or len(value) > 1000 or "\x00" in value):
        raise ConnectorError("Invalid " + label)
    return value


def _selection(params):
    if not isinstance(params, dict) or set(params) - {"mode", "bbox", "state_fips", "limit", "offset"}:
        raise ConnectorError("Road activity accepts bbox/state_fips, limit and offset")
    if params.get("mode", "segments") != "segments":
        raise ConnectorError("Road-activity mode must be segments")
    state = _state(params["state_fips"]) if "state_fips" in params else None
    bbox = _bbox(params["bbox"]) if "bbox" in params else None
    if state is None and bbox is None:
        raise ConnectorError("Select an explicit bounding box or state_fips; national bulk downloads are not performed")
    if bbox and (bbox[2] - bbox[0]) * (bbox[3] - bbox[1]) > 100:
        raise ConnectorError("Road-activity bbox is limited to 100 square degrees; use a state or smaller region")
    limit, offset = params.get("limit", 100), params.get("offset", 0)
    if type(limit) is not int or type(offset) is not int:
        raise ConnectorError("limit and offset must be integers")
    limit = _integer(limit, "limit", 1, 1000)
    offset = _integer(offset, "offset", 0, 25000000)
    clauses = ["year_record = 2024"]
    if state:
        clauses.append("stateid = " + str(int(state)))
    if bbox:
        west, south, east, north = bbox
        points = [(west, south), (east, south), (east, north), (west, north), (west, south)]
        polygon = "POLYGON ((" + ",".join(format(x, ".12g") + " " + format(y, ".12g") for x, y in points) + "))"
        clauses.append("intersects(line, '" + polygon + "')")
    query = {"$where": " AND ".join(clauses), "$order": "shapeid ASC", "$limit": limit + 1, "$offset": offset}
    return state, bbox, limit, offset, query


def _metadata(value):
    if (not isinstance(value, dict) or value.get("id") != DATASET_ID or value.get("licenseId") != "USGOV_WORKS"
            or not isinstance(value.get("columns"), list) or not 1 <= len(value["columns"]) <= 300):
        raise ConnectorError("DOT HPMS catalog identity/license/schema changed; no road activity accepted")
    columns = {}
    for column in value["columns"]:
        if not isinstance(column, dict) or not isinstance(column.get("fieldName"), str):
            raise ConnectorError("DOT HPMS catalog column schema is invalid")
        name = column["fieldName"]
        if name in columns:
            raise ConnectorError("DOT HPMS catalog contains duplicate field identities")
        columns[name] = column
    if any(columns.get(name, {}).get("dataTypeName") != kind for name, kind in REQUIRED_COLUMNS.items()):
        raise ConnectorError("DOT HPMS catalog is missing the expected national section fields")
    return columns


def _geometry(value, counter):
    if value is None:
        return None
    if not isinstance(value, dict) or not isinstance(value.get("type"), str) or value["type"] not in {"LineString", "MultiLineString"}:
        raise ConnectorError("HPMS road section must contain GeoJSON line geometry")
    coordinates = value.get("coordinates")
    paths = [coordinates] if value["type"] == "LineString" else coordinates
    if not isinstance(paths, list) or not paths:
        raise ConnectorError("HPMS road geometry is empty or malformed")
    for path in paths:
        if not isinstance(path, list) or len(path) < 2:
            raise ConnectorError("HPMS road lines need at least two positions")
        counter[0] += len(path)
        if counter[0] > MAX_COORDINATES:
            raise ConnectorError("Road geometry exceeds 250,000 positions; reduce the page limit or region")
        for point in path:
            if (not isinstance(point, list) or not 2 <= len(point) <= 3
                    or any(type(n) not in {int, float} or not math.isfinite(n) for n in point)
                    or not -180 <= point[0] <= 180 or not -90 <= point[1] <= 90):
                raise ConnectorError("HPMS geometry coordinates are not valid WGS84 positions")
    return value


def _within_bbox(geometry, bbox):
    """Check line/rectangle intersection, including lines crossing the boundary."""
    paths = [geometry["coordinates"]] if geometry["type"] == "LineString" else geometry["coordinates"]
    west, south, east, north = bbox
    for path in paths:
        for first, second in zip(path, path[1:]):
            x, y = first[:2]
            dx, dy = second[0] - x, second[1] - y
            lower, upper = 0.0, 1.0
            for p, q in ((-dx, x - west), (dx, east - x), (-dy, y - south), (dy, north - y)):
                if p == 0:
                    if q < 0:
                        break
                elif p < 0:
                    lower = max(lower, q / p)
                else:
                    upper = min(upper, q / p)
                if lower > upper:
                    break
            else:
                return True
    return False


def fetch(source_id, params=None, credentials=None):
    if source_id != SOURCE_ID:
        raise ConnectorError("Unknown US road-activity source")
    params = {} if params is None else params
    credentials = {} if credentials is None else credentials
    if not isinstance(credentials, dict) or credentials:
        raise ConnectorError("The official public HPMS endpoint requires no credentials")
    state, bbox, limit, offset, query = _selection(params)
    metadata = _json(METADATA_URL)
    columns = _metadata(metadata)
    raw = _json(URL, query)
    if not isinstance(raw, list) or len(raw) > limit + 1:
        raise ConnectorError("DOT HPMS returned an invalid or oversized road-section page")
    rows, previous, counter = [], -1, [0]
    for item in raw:
        if not isinstance(item, dict) or set(item) - set(columns):
            raise ConnectorError("DOT HPMS road attributes do not match the retained source catalog")
        identifier = _integer(item.get("shapeid"), "HPMS shape ID", maximum=9007199254740991)
        year = _integer(item.get("year_record"), "HPMS reported year", YEAR, YEAR)
        reported_state = _state(item.get("stateid"))
        if identifier <= previous:
            raise ConnectorError("HPMS source section identities are duplicated or not in requested numeric order")
        previous = identifier
        if state and state != reported_state:
            raise ConnectorError("HPMS returned a section outside the requested state")
        geometry = _geometry(item.get("line"), counter)
        if bbox and (geometry is None or not _within_bbox(geometry, bbox)):
            raise ConnectorError("HPMS returned a road section outside the requested map region")
        begin, end = _number(item.get("begin_point"), "begin milepoint"), _number(item.get("end_point"), "end milepoint")
        if begin is not None and end is not None and end < begin:
            raise ConnectorError("HPMS road-section milepoints are reversed")
        rows.append({"record_type": "annual_road_activity", "source_section_id": str(identifier), "reported_year": year,
            "state_fips": reported_state, "route_id": _text(item.get("route_id"), "route ID"),
            "route_name": _text(item.get("routename"), "road name"), "begin_milepoint": begin, "end_milepoint": end,
            "section_length_miles": _number(item.get("sectionlength"), "section length", minimum=0),
            "aadt_vehicles_per_day": _integer(item.get("aadt"), "AADT", nullable=True),
            "single_unit_truck_and_bus_aadt_per_day": _integer(item.get("aadt_single_unit"), "single-unit truck/bus AADT", nullable=True),
            "combination_truck_aadt_per_day": _integer(item.get("aadt_combination"), "combination truck AADT", nullable=True),
            "unit": "vehicles/day", "metric": "annual average daily traffic",
            "aadt_collection_date_source": item.get("aadt_d"), "period_start": "2024-01-01", "period_end_exclusive": "2025-01-01",
            "event_time": None, "geometry": geometry, "source_attributes": item})
    more = len(rows) > limit
    rows = rows[:limit]
    stamp = datetime.now(timezone.utc).isoformat()
    for row in rows:
        row.update(source_id=SOURCE_ID, retrieved_at=stamp, known_from=stamp, available_at=None)
    warnings = [
        "2024 annual averages, not live traffic, hourly counts, camera coverage or distinct vehicle movements. Collection counts can be adjusted/grown from earlier monitoring cycles.",
        "National FHWA source; reporting extent and attribute availability vary. Missing counts remain null; reported zeros are not independently verified absence of traffic.",
        "Single-unit class includes buses; these are not freight tons or cargo demand. Preserve section direction/facility conventions from source attributes.",
        "Full-join segmentation can repeat the same AADT along adjacent sections. Do not sum section AADTs as a regional vehicle total or infer vehicle-miles without a suitable documented method.",
        "Latest retained export, not archived publication vintages. Reported year and collection date do not establish historical public availability.",
        "Pages are ordered by source ShapeId; provider revisions between requests can alter pagination. Retain each immutable response and its metadata."]
    if more:
        warnings.append("Additional matching sections exist; continue using next_offset with the same region/selection. No whole-state or national download was attempted.")
    return {"source_id": SOURCE_ID, "fetched_at": stamp, "records": rows,
        "raw": {"catalog_metadata": metadata, "observations": raw},
        "request": {"url": URL, "params": query, "method": "GET", "metadata_url": METADATA_URL,
                    "selection": {"state_fips": state, "bbox": bbox, "limit": limit, "offset": offset}},
        "warnings": warnings, "provenance": {"provider_origin_verified": True, "source_dataset_id": DATASET_ID,
            "source_dataset_year": YEAR, "publisher": "Federal Highway Administration, Office of Highway Policy Information",
            "attribution": "U.S. Department of Transportation / Federal Highway Administration, HPMS Spatial All Sections 2024",
            "license": "Public domain U.S. Government work; cite source", "documentation_url": DOCUMENTATION_URL,
            "field_manual_url": FIELD_MANUAL, "scope": "National annual road-section data queried within an explicit state/region; incomplete field coverage",
            "returned_sections": len(rows), "has_more": more, "truncated": more, "offset": offset,
            "next_offset": offset + len(rows) if more else None, "total_matching_sections": None,
            "historical_publication_clock": "unknown", "time_basis": "reported year only; no observation instant inferred",
            "module_hashes": {"us_road_activity.py": hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}}}
