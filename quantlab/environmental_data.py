"""Bounded official environmental feeds with retained units and source clocks."""
from __future__ import annotations

import csv
from datetime import date, datetime, timedelta, timezone
import gzip
import hashlib
import io
import json
import math
from pathlib import Path
import re
from urllib.parse import urlencode
import xml.etree.ElementTree as ET

SOURCE_IDS = {"usgs_earthquakes", "usgs_water", "nasa_eonet", "noaa_ndbc", "noaa_nhc", "nws_alerts", "nasa_firms", "open_meteo"}
MAX_ROWS = 10000
MAX_BYTES = 8 * 1024 * 1024
WATER = "https://api.waterdata.usgs.gov/ogcapi/v1/collections"


def supports(source_id):
    return source_id in SOURCE_IDS


def _error(message):
    from .connectors import ConnectorError
    return ConnectorError(message)


def _get(url, query=None, *, headers=None, text=False):
    from .connectors import _request
    return _request(url, query, headers=headers, text=text, retry_429=False)


def _keys(params, allowed):
    if set(params) - set(allowed):
        raise _error("Unsupported environmental query parameter")


def _integer(value, name, low=1, high=MAX_ROWS):
    if type(value) is not int or not low <= value <= high:
        raise _error(f"{name} must be an integer in [{low}, {high}]")
    return value


def _number(value, name, low=None, high=None, *, nullable=False):
    if nullable and value in (None, "", "MM"):
        return None
    if isinstance(value, bool):
        raise _error("Invalid " + name)
    try:
        result = float(value)
    except (TypeError, ValueError, OverflowError):
        raise _error("Invalid " + name) from None
    if not math.isfinite(result) or low is not None and result < low or high is not None and result > high:
        raise _error("Invalid " + name)
    return result


def _text(value, name, pattern=None, maximum=200):
    if not isinstance(value, str) or not 1 <= len(value) <= maximum or any(ord(c) < 32 for c in value) or pattern and not re.fullmatch(pattern, value):
        raise _error("Invalid " + name)
    return value


def _instant(value, *, nullable=True):
    if value is None and nullable:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            raise ValueError()
        return parsed.astimezone(timezone.utc).isoformat()
    except (ValueError, TypeError, OverflowError):
        raise _error("Provider/query timestamp must include a timezone") from None


def _day(value):
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        raise _error("Dates must use YYYY-MM-DD")
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise _error("Invalid calendar date") from None


def _dates(params, maximum=366, required=False):
    start, end = params.get("start"), params.get("end")
    if start is None and end is None and not required:
        return None, None
    first, last = _day(start), _day(end)
    if not 0 <= (last - first).days <= maximum:
        raise _error(f"Date range must be increasing and at most {maximum} days")
    return first.isoformat(), last.isoformat()


def _bbox(value):
    if not isinstance(value, list) or len(value) != 4:
        raise _error("bbox must contain west, south, east, north")
    west, south, east, north = [_number(x, "bbox") for x in value]
    if not -180 <= west < east <= 180 or not -90 <= south < north <= 90:
        raise _error("bbox must increase within geographic bounds; split antimeridian requests")
    return [west, south, east, north]


def _inside(lon, lat, bounds):
    return bounds is None or lon is not None and lat is not None and bounds[0] <= lon <= bounds[2] and bounds[1] <= lat <= bounds[3]


def _geometry_bounds(geometry):
    points = []
    def visit(value, depth=0):
        if depth > 12 or not isinstance(value, list):
            return
        if len(value) >= 2 and all(type(x) in (int, float) and math.isfinite(x) for x in value[:2]):
            if -180 <= value[0] <= 180 and -90 <= value[1] <= 90:
                points.append(value[:2])
        else:
            for child in value:
                visit(child, depth + 1)
    if isinstance(geometry, dict):
        visit(geometry.get("coordinates"))
    return [min(p[0] for p in points), min(p[1] for p in points), max(p[0] for p in points), max(p[1] for p in points)] if points else None


def _redact(value, credentials):
    from .connectors import _scrub
    if isinstance(value, dict):
        return {_scrub(str(key), credentials): _redact(item, credentials) for key, item in value.items()}
    if isinstance(value, list):
        return [_redact(item, credentials) for item in value]
    return _scrub(value, credentials)


def _receipt(source, url, query, records, raw, *, credentials=None, warnings=(), has_more=False, scope=None):
    credentials = credentials or {}
    stamp = datetime.now(timezone.utc).isoformat()
    limited = len(records) > MAX_ROWS
    for record in records[:MAX_ROWS]:
        record.update(source_id=source, retrieved_at=stamp, known_from=stamp)
        record.setdefault("event_time", None)
        record.setdefault("available_at", None)
    safe_raw = _redact(raw, credentials)
    return {"source_id": source, "fetched_at": stamp, "records": _redact(records[:MAX_ROWS], credentials), "raw": safe_raw,
            "request": {"url": _redact(url, credentials), "params": _redact(query, credentials), "method": "GET"},
            "warnings": ["Observation, forecast-valid and revision times do not establish historical publication unless an explicit issuance field is retained.", *warnings,
                         *(["Output is bounded; narrow the query to retrieve additional rows."] if limited or has_more else [])],
            "provenance": {"module_hashes": {"environmental_data.py": hashlib.sha256(Path(__file__).read_bytes()).hexdigest()},
                           "scope": scope, "provider_origin_verified": True, "schema_validated": True, "validated_empty_response": not records,
                           "has_more": bool(has_more or limited), "complete_archive": False}}


def _features(raw):
    if not isinstance(raw, dict) or raw.get("type") != "FeatureCollection" or not isinstance(raw.get("features"), list):
        raise _error("Provider did not return a GeoJSON feature collection")
    return raw["features"]


def _geo_row(feature):
    properties = feature.get("properties")
    if not isinstance(properties, dict):
        raise _error("Provider feature has no properties")
    row = dict(properties)
    row.update(provider_id=feature.get("id"), geometry=feature.get("geometry"))
    geometry = row["geometry"]
    if isinstance(geometry, dict) and geometry.get("type") == "Point":
        coordinates = geometry.get("coordinates", [])
        if len(coordinates) >= 2:
            row.update(longitude=_number(coordinates[0], "longitude", -180, 180), latitude=_number(coordinates[1], "latitude", -90, 90))
            if len(coordinates) >= 3:
                row["coordinate_z"] = _number(coordinates[2], "coordinate Z", nullable=True)
    return row


def _earthquakes(params, credentials):
    _keys(params, {"bbox", "start", "end", "min_magnitude", "max_magnitude", "min_depth_km", "max_depth_km", "event_type", "order", "limit", "offset"})
    limit = _integer(params.get("limit", 100), "limit", high=1000)
    start, end = _dates(params, 366)
    query = {"format": "geojson", "limit": limit, "orderby": params.get("order", "time"), "offset": _integer(params.get("offset", 1), "offset", high=20000)}
    if query["orderby"] not in {"time", "time-asc", "magnitude", "magnitude-asc"}:
        raise _error("Unsupported earthquake order")
    if start:
        query.update(starttime=start, endtime=end)
    if "bbox" in params:
        west, south, east, north = _bbox(params["bbox"])
        query.update(minlongitude=west, minlatitude=south, maxlongitude=east, maxlatitude=north)
    for key, native, low, high in [("min_magnitude", "minmagnitude", -10, 15), ("max_magnitude", "maxmagnitude", -10, 15), ("min_depth_km", "mindepth", -100, 1000), ("max_depth_km", "maxdepth", -100, 1000)]:
        if key in params:
            query[native] = _number(params[key], key, low, high)
    if "event_type" in params:
        query["eventtype"] = _text(params["event_type"], "event type", r"[A-Za-z -]+")
    url = "https://earthquake.usgs.gov/fdsnws/event/1/query"
    raw = _get(url, query)
    rows = []
    for feature in _features(raw):
        row = _geo_row(feature)
        if "coordinate_z" in row:
            row["depth_km"] = row["coordinate_z"]
        row.update(event_time=datetime.fromtimestamp(_number(row["time"], "event time") / 1000, timezone.utc).isoformat(),
                   source_updated_at=datetime.fromtimestamp(_number(row["updated"], "updated time") / 1000, timezone.utc).isoformat(),
                   units={"mag": row.get("magType"), "depth_km": "km", "dmin": "degrees", "rms": "seconds"})
        rows.append(row)
    return _receipt("usgs_earthquakes", url, query, rows, raw, has_more=len(rows) >= limit,
                    warnings=["Current catalog magnitudes/locations may be revised; source_updated_at is not an immutable first-release timestamp."], scope="USGS ComCat event search")


def _water(params, credentials):
    _keys(params, {"mode", "bbox", "start", "end", "limit", "offset", "monitoring_location_id", "parameter_code", "statistic_id", "state_code", "site_type_code", "time_series_id", "sortby"})
    mode = params.get("mode", "latest-continuous")
    if mode not in {"latest-continuous", "continuous", "daily", "monitoring-locations", "time-series-metadata"}:
        raise _error("Unsupported USGS water collection")
    query = {"f": "json", "limit": _integer(params.get("limit", 100), "limit", high=1000), "offset": _integer(params.get("offset", 0), "offset", low=0, high=100000)}
    start, end = _dates(params, 366)
    if start:
        query["datetime"] = start + "/" + end
    if "bbox" in params:
        query["bbox"] = ",".join(map(str, _bbox(params["bbox"])))
    for key in ("monitoring_location_id", "parameter_code", "statistic_id", "state_code", "site_type_code", "time_series_id"):
        if key in params:
            query[key] = _text(params[key], key, r"[A-Za-z0-9_,\-]+", 500)
    if "sortby" in params:
        query["sortby"] = _text(params["sortby"], "sortby", r"[+-]?[a-z_]+")
    headers = {"X-Api-Key": _text(credentials["api_key"], "API key", maximum=200)} if credentials.get("api_key") else None
    url = WATER + "/" + mode + "/items"
    raw = _get(url, query, headers=headers)
    rows = []
    for feature in _features(raw):
        row = _geo_row(feature)
        observed = row.get("time")
        if observed:
            row["event_time"] = observed if re.fullmatch(r"\d{4}-\d{2}-\d{2}", observed) else _instant(observed)
            if len(row["event_time"]) == 10:
                row.update(event_time_precision="date", event_time_label=observed)
        if "value" in row:
            row["raw_value"] = row["value"]
            row["value"] = _number(row["value"], "water value", nullable=True)
        row["units"] = {"value": row.get("unit_of_measure")}
        rows.append(row)
    more = any(link.get("rel") == "next" for link in raw.get("links", []) if isinstance(link, dict))
    return _receipt("usgs_water", url, query, rows, raw, credentials=credentials, has_more=more,
                    warnings=["Latest means latest value for each time series, including discontinued sensors; inspect the observation date. Approval/revision metadata is retained."], scope="Modern USGS Water OGC v1 " + mode)


def _eonet(params, credentials):
    _keys(params, {"bbox", "start", "end", "days", "status", "category", "source", "limit", "geometry"})
    limit = _integer(params.get("limit", 100), "limit", high=500)
    query = {"status": params.get("status", "open"), "limit": limit}
    if query["status"] not in {"open", "closed", "all"}:
        raise _error("EONET status must be open, closed or all")
    start, end = _dates(params, 366)
    if start:
        query.update(start=start, end=end)
    else:
        query["days"] = _integer(params.get("days", 30), "days", high=366)
    if "bbox" in params:
        west, south, east, north = _bbox(params["bbox"])
        query["bbox"] = f"{west},{north},{east},{south}"
    for key in ("category", "source"):
        if key in params:
            query[key] = _text(params[key], key, r"[A-Za-z0-9_,\-]+", 500)
    geometry_mode = params.get("geometry", "all")
    if geometry_mode not in {"all", "latest"}:
        raise _error("EONET geometry must be all or latest")
    url = "https://eonet.gsfc.nasa.gov/api/v3/events"
    raw = _get(url, query)
    if not isinstance(raw, dict) or not isinstance(raw.get("events"), list):
        raise _error("EONET did not return events")
    rows = []
    for event in raw["events"]:
        if not isinstance(event, dict) or not isinstance(event.get("id"), str) or not isinstance(event.get("geometry"), list) or not event["geometry"]:
            raise _error("EONET event identity/geometry does not match its schema")
        geometries = list(enumerate(event.get("geometry", [])))
        if geometry_mode == "latest" and geometries:
            geometries = [max(geometries, key=lambda item: item[1].get("date", ""))]
        for index, geometry in geometries:
            row = {key: value for key, value in event.items() if key != "geometry"}
            row.update(event_id=event.get("id"), geometry_index=index, geometry={"type": geometry.get("type"), "coordinates": geometry.get("coordinates")},
                       event_time=_instant(geometry.get("date")), magnitude_value=geometry.get("magnitudeValue"), magnitude_unit=geometry.get("magnitudeUnit"), magnitude_description=geometry.get("magnitudeDescription"))
            bounds = _geometry_bounds(row["geometry"])
            if bounds:
                row["geometry_bbox"] = bounds
            if geometry.get("type") == "Point":
                row.update(longitude=geometry["coordinates"][0], latitude=geometry["coordinates"][1])
            rows.append(row)
            if len(rows) > MAX_ROWS:
                break
        if len(rows) > MAX_ROWS:
            break
    return _receipt("nasa_eonet", url, query, rows, raw, has_more=len(raw["events"]) >= limit,
                    warnings=["EONET aggregates reported events; geometry timestamps can have only day-level source precision. No complete disaster catalog or publication chronology is implied."], scope="NASA EONET v3 event geometry history")


def _xml(text):
    if re.search(r"<!\s*(?:DOCTYPE|ENTITY)\b", text, re.I):
        raise _error("XML document declarations/entities are not accepted")
    try:
        return ET.fromstring(text)
    except ET.ParseError:
        raise _error("Provider returned malformed XML") from None


def _ndbc_stations(text):
    root = _xml(text)
    if root.tag != "stations":
        raise _error("NDBC did not return its station index")
    return {station.attrib["id"].lower(): dict(station.attrib) for station in root.findall("station")}


def _ndbc_table(text, station, metadata, *, historical=False):
    lines = text.splitlines()
    if len(lines) < 2 or not lines[0].startswith("#YY") or not lines[1].startswith("#yr"):
        raise _error("NDBC standard meteorological table has an unexpected header")
    columns, units = lines[0].lstrip("#").split(), lines[1].lstrip("#").split()
    if len(columns) != len(units) or columns[:5] != ["YY", "MM", "DD", "hh", "mm"]:
        raise _error("NDBC time/measurement columns do not match")
    missing = {"WDIR": 999, "WSPD": 99, "GST": 99, "WVHT": 99, "DPD": 99, "APD": 99,
               "MWD": 999, "PRES": 9999, "ATMP": 999, "WTMP": 999, "DEWP": 999, "VIS": 99, "PTDY": 99, "TIDE": 99}
    rows = []
    latitude = _number(metadata.get("lat"), "station latitude", -90, 90, nullable=True)
    longitude = _number(metadata.get("lon"), "station longitude", -180, 180, nullable=True)
    for line in lines[2:]:
        if not line.strip() or line.startswith("#"):
            continue
        cells = line.split()
        if len(cells) != len(columns):
            raise _error("NDBC row width does not match its measurement header")
        year, month, day, hour, minute = map(int, cells[:5])
        if year < 100:
            year += 1900 if year >= 70 else 2000
        observed = datetime(year, month, day, hour, minute, tzinfo=timezone.utc).isoformat()
        row = {"station": station, "station_name": metadata.get("name"), "station_owner": metadata.get("owner"), "station_type": metadata.get("type"),
               "event_time": observed, "latitude": latitude, "longitude": longitude,
               "position_basis": "current_station_index_not_historical_position" if historical else "current_station_index",
               "units": dict(zip(columns[5:], units[5:]))}
        for field, cell in zip(columns[5:], cells[5:]):
            number = _number(cell, "NDBC " + field, nullable=True)
            row[field] = None if number == missing.get(field, object()) else number
        rows.append(row)
    return rows


def _ndbc(params, credentials):
    _keys(params, {"mode", "station", "stations", "year", "start", "end", "bbox", "limit"})
    mode = params.get("mode", "observations")
    if mode not in {"stations", "observations", "history"}:
        raise _error("NDBC mode must be stations, observations or history")
    limit = _integer(params.get("limit", 500), "limit")
    bounds = _bbox(params["bbox"]) if "bbox" in params else None
    if "station" in params and "stations" in params:
        raise _error("Choose station or stations, not both")
    selected = params.get("stations", [params.get("station", "44013")])
    if not isinstance(selected, list) or not 1 <= len(selected) <= 10:
        raise _error("Choose 1–10 explicit NDBC stations")
    selected = [_text(value, "station", r"[A-Za-z0-9]{3,7}").lower() for value in selected]
    start, end = _dates(params, 366)
    year = _integer(params.get("year", _day(start).year if start else date.today().year - 1), "year", 1900, date.today().year) if mode == "history" else None
    if start and mode == "history" and (_day(start).year != year or _day(end).year != year):
        raise _error("NDBC historical request must stay within its explicit year")
    index_url = "https://www.ndbc.noaa.gov/activestations.xml"
    index_text = _get(index_url, text=True)
    stations = _ndbc_stations(index_text)
    if mode == "stations":
        rows = []
        for identifier, metadata in stations.items():
            lat, lon = _number(metadata.get("lat"), "latitude", -90, 90, nullable=True), _number(metadata.get("lon"), "longitude", -180, 180, nullable=True)
            if _inside(lon, lat, bounds):
                rows.append({**metadata, "station": identifier, "latitude": lat, "longitude": lon, "elevation_m": _number(metadata.get("elev"), "elevation", nullable=True), "record_type": "station_metadata"})
        return _receipt("noaa_ndbc", index_url, params, rows[:limit], index_text, has_more=len(rows) > limit, scope="NDBC active station metadata")
    raw, rows = {"station_index": index_text, "tables": {}}, []
    for station in selected:
        metadata = stations.get(station, {})
        if bounds is not None and not _inside(_number(metadata.get("lon"), "longitude", nullable=True), _number(metadata.get("lat"), "latitude", nullable=True), bounds):
            continue
        if mode == "history":
            from .free_geospatial_data import _bytes_request
            url = f"https://www.ndbc.noaa.gov/data/historical/stdmet/{station}h{year}.txt.gz"
            compressed = _bytes_request(url, maximum=MAX_BYTES)
            with gzip.GzipFile(fileobj=io.BytesIO(compressed)) as stream:
                data = stream.read(MAX_BYTES + 1)
            if len(data) > MAX_BYTES:
                raise _error("Decompressed NDBC archive exceeds 8 MiB")
            text = data.decode("utf-8")
        else:
            url = f"https://www.ndbc.noaa.gov/data/realtime2/{station}.txt"
            text = _get(url, text=True)
        raw["tables"][station] = {"url": url, "text": text}
        observations = _ndbc_table(text, station, metadata, historical=mode == "history")
        rows.extend(row for row in observations if start is None or start <= row["event_time"][:10] <= end)
    rows.sort(key=lambda row: (row["event_time"], row["station"]), reverse=True)
    return _receipt("noaa_ndbc", index_url, params, rows[:limit], raw, has_more=len(rows) > limit,
                    warnings=["Realtime files cover roughly the last 45 days and are provisional. Historical station positions are not reconstructed; current station-index positions are explicitly labelled. Missing MM/field-specific sentinel values remain null."], scope="NDBC standard meteorological " + mode)


def _coordinate(value, latitude=False):
    if type(value) in (int, float):
        return _number(value, "coordinate", -90 if latitude else -180, 90 if latitude else 180)
    match = re.fullmatch(r"([0-9]+(?:\.[0-9]+)?)([NSEW])", str(value).strip())
    if not match:
        raise _error("Storm coordinate has an unexpected format")
    number = float(match[1]) * (-1 if match[2] in "SW" else 1)
    return _number(number, "coordinate", -90 if latitude else -180, 90 if latitude else 180)


def _hurdat(text):
    rows, storm, remaining = [], None, 0
    for line in text.splitlines():
        if not line.strip():
            continue
        cells = [cell.strip() for cell in line.split(",")]
        if re.fullmatch(r"[A-Z]{2}\d{6}", cells[0]):
            if remaining:
                raise _error("HURDAT storm record count did not match")
            storm, remaining = {"storm_id": cells[0], "storm_name": cells[1]}, int(cells[2])
            continue
        if storm is None or remaining <= 0 or len(cells) < 20:
            raise _error("HURDAT best-track row has an unexpected shape")
        observed = datetime.strptime(cells[0] + cells[1], "%Y%m%d%H%M").replace(tzinfo=timezone.utc).isoformat()
        row = {**storm, "event_time": observed, "record_identifier": cells[2], "status": cells[3],
               "latitude": _coordinate(cells[4], True), "longitude": _coordinate(cells[5]),
               "maximum_wind_kts": None if cells[6] == "-999" else _number(cells[6], "wind"),
               "minimum_pressure_hpa": None if cells[7] == "-999" else _number(cells[7], "pressure"), "raw_fields": cells,
               "units": {"maximum_wind_kts": "knots", "minimum_pressure_hpa": "hPa", "wind_radii": "nautical miles"}}
        for index, (speed, quadrant) in enumerate((speed, quadrant) for speed in (34, 50, 64) for quadrant in ("ne", "se", "sw", "nw")):
            value = cells[8 + index]
            row[f"wind_radius_{speed}kt_{quadrant}_nm"] = None if value == "-999" else _number(value, "wind radius")
        if len(cells) > 20 and cells[20]:
            row["maximum_wind_radius_nm"] = None if cells[20] == "-999" else _number(cells[20], "maximum wind radius")
        rows.append(row)
        remaining -= 1
    if remaining:
        raise _error("HURDAT response ended inside a storm")
    return rows


def _nhc(params, credentials):
    _keys(params, {"mode", "basin", "storm_id", "bbox", "start", "end", "limit"})
    mode = params.get("mode", "current")
    limit = _integer(params.get("limit", 100), "limit")
    bounds = _bbox(params["bbox"]) if "bbox" in params else None
    basin = params.get("basin", "all" if mode == "current" else "atlantic")
    if basin not in {"atlantic", "pacific", "all"}:
        raise _error("NHC basin must be atlantic, pacific or all")
    storm_id = _text(params["storm_id"], "storm ID", r"(?:[Aa][Ll]|[Ee][Pp]|[Cc][Pp])\d{6}").upper() if "storm_id" in params else None
    start, end = _dates(params, 366)
    if mode == "current":
        url = "https://www.nhc.noaa.gov/CurrentStorms.json"
        raw = _get(url)
        if not isinstance(raw, dict) or not isinstance(raw.get("activeStorms"), list):
            raise _error("NHC did not return its current storm inventory")
        rows = []
        for storm in raw["activeStorms"]:
            identifier = _text(storm.get("id"), "storm ID", r"[A-Za-z]{2}\d{6}").upper()
            if storm_id and identifier != storm_id or basin == "atlantic" and not identifier.startswith("AL") or basin == "pacific" and identifier.startswith("AL"):
                continue
            row = {**storm, "storm_id": identifier, "latitude": _coordinate(storm.get("latitudeNumeric", storm.get("latitude")), True),
                   "longitude": _coordinate(storm.get("longitudeNumeric", storm.get("longitude"))), "event_time": _instant(storm.get("lastUpdate")),
                   "maximum_wind_kts": _number(storm.get("intensity"), "intensity", nullable=True), "minimum_pressure_hpa": _number(storm.get("pressure"), "pressure", nullable=True),
                   "units": {"maximum_wind_kts": "knots", "minimum_pressure_hpa": "hPa", "movementSpeed": "knots"}}
            rows.append(row)
    elif mode == "history":
        if basin == "all":
            raise _error("Choose one HURDAT archive basin per request")
        start, end = _dates(params, 366, required=True)
        page_url = "https://www.nhc.noaa.gov/data/"
        page = _get(page_url, text=True)
        filenames = re.findall(r'href=["\x27](/data/hurdat/hurdat2-(?:nepac-)?\d{4}-\d{4}-\d{6}\.txt)["\x27]', page)
        filenames = [name for name in filenames if ("nepac-" in name) == (basin == "pacific")]
        if not filenames:
            raise _error("NHC did not publish the expected best-track archive link")
        url = "https://www.nhc.noaa.gov" + filenames[0]
        archive = _get(url, text=True)
        raw = {"archive_url": url, "archive": archive, "discovery_page": page_url}
        rows = [row for row in _hurdat(archive) if start <= row["event_time"][:10] <= end and (not storm_id or row["storm_id"] == storm_id)]
    else:
        raise _error("NHC mode must be current or history")
    selected = [row for row in rows if _inside(row.get("longitude"), row.get("latitude"), bounds) and (not start or start <= (row.get("event_time") or "")[:10] <= end)]
    return _receipt("noaa_nhc", url, params, selected[:limit], raw, has_more=len(selected) > limit,
                    warnings=["An empty current response means no active storms in scope. HURDAT is a retrospective revised best-track archive, not an as-issued historical forecast archive."], scope="NHC " + mode)


def _nws(params, credentials):
    _keys(params, {"mode", "area", "point", "zone", "region", "event", "severity", "urgency", "certainty", "status", "message_type", "start", "end", "bbox", "limit"})
    mode = params.get("mode", "active")
    if mode not in {"active", "history"}:
        raise _error("NWS mode must be active or history")
    limit = _integer(params.get("limit", 100), "limit", high=500)
    query = {}
    for key in ("area", "zone", "region", "event", "severity", "urgency", "certainty", "status"):
        if key in params:
            query[key] = _text(params[key], key, maximum=500)
    if "message_type" in params:
        query["message_type"] = _text(params["message_type"], "message type")
    if "point" in params:
        value = params["point"]
        if not isinstance(value, list) or len(value) != 2:
            raise _error("point must contain latitude, longitude")
        query["point"] = f"{_number(value[0], 'latitude', -90, 90)},{_number(value[1], 'longitude', -180, 180)}"
    start, end = _dates(params, 7)
    if start:
        if mode != "history" or _day(start) < datetime.now(timezone.utc).date() - timedelta(days=7):
            raise _error("NWS API history is limited to the past seven days; dates apply to history mode")
        query.update(start=start + "T00:00:00Z", end=end + "T23:59:59Z")
    if mode == "history":
        query["limit"] = limit
    url = "https://api.weather.gov/alerts" + ("/active" if mode == "active" else "")
    headers = {"User-Agent": _text(credentials.get("user_agent", "QuantLab2 environmental research"), "User-Agent", maximum=300), "Accept": "application/geo+json"}
    raw = _get(url, query, headers=headers)
    bounds = _bbox(params["bbox"]) if "bbox" in params else None
    rows, unlocated = [], 0
    for feature in _features(raw):
        row = _geo_row(feature)
        footprint = _geometry_bounds(row.get("geometry"))
        if bounds is not None:
            if not footprint:
                unlocated += 1
                continue
            if footprint[2] < bounds[0] or footprint[0] > bounds[2] or footprint[3] < bounds[1] or footprint[1] > bounds[3]:
                continue
        row.update(event_time=_instant(row.get("onset") or row.get("effective") or row.get("sent")), available_at=_instant(row.get("sent")), publication_basis="CAP sent timestamp")
        rows.append(row)
    warnings = ["NWS alerts cover active/recent seven-day products, not a complete long-term alert archive. Refresh no more often than every 30 seconds."]
    if bounds:
        warnings.append(f"bbox is a local geometry filter on this response; {unlocated} alerts without geometry were excluded. Use native area/zone/point filters for regional alert coverage.")
    return _receipt("nws_alerts", url, query, rows[:limit], raw, credentials=credentials, has_more=len(rows) > limit or bool(raw.get("pagination", {}).get("next")), warnings=warnings, scope="NWS CAP alerts " + mode)


def _firms(params, credentials):
    _keys(params, {"source", "bbox", "day_range", "start", "limit", "min_frp", "confidence", "daynight"})
    key = credentials.get("map_key")
    if not key:
        raise _error("NASA FIRMS requires a free MAP_KEY configured in Connections")
    key = _text(key, "MAP_KEY", r"[A-Za-z0-9_-]{10,200}")
    source = params.get("source", "VIIRS_NOAA20_NRT")
    if source not in {"MODIS_NRT", "MODIS_SP", "VIIRS_SNPP_NRT", "VIIRS_SNPP_SP", "VIIRS_NOAA20_NRT", "VIIRS_NOAA20_SP", "VIIRS_NOAA21_NRT", "LANDSAT_NRT"}:
        raise _error("Choose a documented FIRMS sensor/product source")
    bounds = _bbox(params.get("bbox"))
    if (bounds[2] - bounds[0]) * (bounds[3] - bounds[1]) > 10000:
        raise _error("FIRMS bounding boxes are limited to 10,000 square degrees; split large areas")
    days = _integer(params.get("day_range", 1), "day_range", high=10)
    limit = _integer(params.get("limit", 1000), "limit")
    coordinates = ",".join(format(value, "g") for value in bounds)
    url = f"https://firms.modaps.eosdis.nasa.gov/api/area/csv/{key}/{source}/{coordinates}/{days}"
    if params.get("start") is not None:
        start = _day(params["start"])
        if start > datetime.now(timezone.utc).date():
            raise _error("FIRMS start cannot be in the future")
        url += "/" + start.isoformat()
    minimum_frp = _number(params.get("min_frp", 0), "minimum FRP", 0)
    confidence = params.get("confidence")
    if confidence is not None:
        confidence = _text(confidence, "confidence", r"[lnh](?:,[lnh])*")
    daynight = params.get("daynight")
    if daynight not in (None, "D", "N"):
        raise _error("daynight must be D or N")
    text = _get(url, text=True)
    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames or not {"latitude", "longitude", "acq_date", "acq_time"} <= set(reader.fieldnames):
        raise _error("FIRMS did not return fire-detection CSV; review key, product and available dates")
    numeric = {"latitude", "longitude", "brightness", "bright_t31", "bright_ti4", "bright_ti5", "scan", "track", "frp"}
    rows, matched = [], 0
    for item in reader:
        row = dict(item)
        for field in numeric & set(row):
            row[field] = _number(row[field], field, nullable=True)
        if not _inside(row.get("longitude"), row.get("latitude"), bounds) or row.get("frp") is not None and row["frp"] < minimum_frp or confidence and row.get("confidence") not in confidence.split(",") or daynight and row.get("daynight") != daynight:
            continue
        clock = _text(row["acq_time"], "acquisition time", r"\d{1,4}").zfill(4)
        row.update(event_time=datetime.combine(_day(row["acq_date"]), datetime.strptime(clock, "%H%M").time(), timezone.utc).isoformat(), product=source,
                   units={"frp": "MW", "brightness": "K", "bright_t31": "K", "bright_ti4": "K", "bright_ti5": "K", "scan": "km", "track": "km"})
        if str(row.get("confidence", "")).isdigit():
            row["confidence_score"] = int(row["confidence"])
        matched += 1
        if len(rows) < limit:
            rows.append(row)
    return _receipt("nasa_firms", url, params, rows, text, credentials=credentials, has_more=matched > limit,
                    warnings=["Hotspots are satellite fire detections, not surveyed fire perimeters or counts of distinct fires. NRT versus standard products and confidence flags differ. Acquisition is not publication time.", "Free MAP_KEY quota is 5,000 transaction units per ten minutes; large/date-range requests can consume multiple units."], scope="NASA FIRMS area CSV " + source)


def _variables(value, name):
    if not isinstance(value, list) or not 1 <= len(value) <= 40 or len(set(value)) != len(value):
        raise _error(name + " must contain 1–40 distinct documented variable names")
    return [_text(item, name, r"[a-z][a-z0-9_]*", 100) for item in value]


def _open_meteo(params, credentials):
    _keys(params, {"mode", "latitude", "longitude", "locations", "bbox", "grid_size", "start", "end", "forecast_days", "past_days", "hourly", "daily", "models", "limit"})
    mode = params.get("mode", "forecast")
    if mode not in {"forecast", "archive"}:
        raise _error("Open-Meteo mode must be forecast or archive")
    modes = sum(bool(condition) for condition in ("bbox" in params, "locations" in params, "latitude" in params or "longitude" in params))
    if modes != 1:
        raise _error("Choose one location method: latitude/longitude, locations, or bbox grid")
    points = []
    if "bbox" in params:
        west, south, east, north = _bbox(params["bbox"])
        size = _integer(params.get("grid_size", 2), "grid_size", 2, 3)
        points = [[south + (north - south) * y / (size - 1), west + (east - west) * x / (size - 1)] for y in range(size) for x in range(size)]
    elif "locations" in params:
        if not isinstance(params["locations"], list) or not 1 <= len(params["locations"]) <= 10:
            raise _error("locations must contain 1–10 latitude/longitude pairs")
        points = [list(point) if isinstance(point, list) else point for point in params["locations"]]
    else:
        points = [[params.get("latitude"), params.get("longitude")]]
    for point in points:
        if not isinstance(point, list) or len(point) != 2:
            raise _error("Each location must contain latitude, longitude")
        point[0], point[1] = _number(point[0], "latitude", -90, 90), _number(point[1], "longitude", -180, 180)
    query = {"latitude": ",".join(str(point[0]) for point in points), "longitude": ",".join(str(point[1]) for point in points), "timezone": "UTC", "timeformat": "iso8601"}
    hourly = _variables(params.get("hourly", ["temperature_2m", "relative_humidity_2m", "precipitation", "cloud_cover", "wind_speed_10m", "wind_direction_10m", "surface_pressure", "shortwave_radiation"]), "hourly")
    query["hourly"] = ",".join(hourly)
    if "daily" in params:
        query["daily"] = ",".join(_variables(params["daily"], "daily"))
    if "models" in params:
        query["models"] = _text(params["models"], "model", r"[a-z][a-z0-9_,]*", 300)
    start, end = _dates(params, 366, required=mode == "archive")
    if start:
        query.update(start_date=start, end_date=end)
    elif mode == "forecast":
        query.update(forecast_days=_integer(params.get("forecast_days", 7), "forecast_days", high=16), past_days=_integer(params.get("past_days", 0), "past_days", 0, 92))
    url = "https://archive-api.open-meteo.com/v1/archive" if mode == "archive" else "https://api.open-meteo.com/v1/forecast"
    raw = _get(url, query)
    responses = raw if isinstance(raw, list) else [raw]
    rows, count = [], 0
    limit = _integer(params.get("limit", MAX_ROWS), "limit")
    for response_index, response in enumerate(responses):
        if not isinstance(response, dict) or response.get("error"):
            raise _error("Open-Meteo rejected the selected coordinates, variables or dates")
        if not isinstance(response.get("hourly"), dict):
            raise _error("Open-Meteo did not return the requested hourly values")
        metadata = {key: value for key, value in response.items() if key not in {"hourly", "daily", "hourly_units", "daily_units"}}
        if response.get("utc_offset_seconds") != 0:
            raise _error("Open-Meteo did not return the requested UTC clock")
        for frequency in ("hourly", "daily"):
            values = response.get(frequency)
            if values is None:
                continue
            if not isinstance(values, dict) or not isinstance(values.get("time"), list) or any(not isinstance(value, list) or len(value) != len(values["time"]) for value in values.values()):
                raise _error("Open-Meteo parallel time/value arrays do not match")
            for index, observed in enumerate(values["time"]):
                count += 1
                if len(rows) >= limit:
                    continue
                row = {key: value[index] for key, value in values.items() if key != "time"}
                row.update(metadata, frequency=frequency, weather_kind="reanalysis" if mode == "archive" else "forecast", units=response.get(frequency + "_units", {}),
                           requested_location=points[min(response_index, len(points) - 1)], event_time=observed if frequency == "daily" else _instant(observed + "Z"))
                if frequency == "daily":
                    row.update(event_time_precision="date", event_time_label=observed)
                rows.append(row)
    return _receipt("open_meteo", url, query, rows, raw, has_more=count > limit,
                    warnings=["Free hosted API is for personal/non-commercial use; advertised quotas and fair-use terms apply.", "Archive values are weather reanalysis, not station observations. Forecast valid times are not realized observations or historical issue times.", *(["bbox requests sample an explicit 2×2 or 3×3 grid; they do not retrieve a complete regional raster."] if "bbox" in params else [])], scope="Open-Meteo " + mode)


def fetch(source_id, params=None, credentials=None):
    if source_id not in SOURCE_IDS:
        raise _error("Unsupported environmental source")
    params = {} if params is None else params
    credentials = {} if credentials is None else credentials
    if not isinstance(params, dict) or not isinstance(credentials, dict):
        raise _error("Environmental query and credentials must be objects")
    try:
        if len(json.dumps(params, allow_nan=False)) > 16384:
            raise _error("Environmental parameters exceed 16 KiB")
        result = {"usgs_earthquakes": _earthquakes, "usgs_water": _water, "nasa_eonet": _eonet, "noaa_ndbc": _ndbc,
                  "noaa_nhc": _nhc, "nws_alerts": _nws, "nasa_firms": _firms, "open_meteo": _open_meteo}[source_id](params, credentials)
        if len(json.dumps(result["raw"], allow_nan=False).encode("utf-8")) > 32 * 1024 * 1024:
            raise _error("Combined retained environmental response exceeds 32 MiB; narrow the request")
        json.dumps(result["records"], allow_nan=False)
        return result
    except Exception as exc:
        from .connectors import ConnectorError
        if isinstance(exc, ConnectorError):
            raise _error(_redact(str(exc), credentials)) from None
        if isinstance(exc, (ValueError, TypeError, KeyError, IndexError, OverflowError, UnicodeError, gzip.BadGzipFile, ET.ParseError)):
            raise _error("Environmental provider response did not match its documented schema; no observations were accepted") from None
        raise _error("Environmental request failed; no observations were accepted") from None
