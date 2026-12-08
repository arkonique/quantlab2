"""Public aircraft positions, airport disruptions and aviation weather snapshots."""
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import hashlib
import math
from pathlib import Path
import re
import xml.etree.ElementTree as ET

from .connectors import ConnectorError, _date, _limit, _request, _scrub


ADSB = "https://api.adsb.lol/v2"
FAA = "https://nasstatus.faa.gov/api/airport-status-information"
AWC = "https://aviationweather.gov/api/data"
BTS = "https://data.bts.gov/resource/crem-w557.json"
BTS_METADATA = "https://data.bts.gov/api/views/crem-w557.json"
SOURCES = {"adsb_lol", "faa_nas_status", "aviation_weather", "bts_transportation"}


def _number(value, name, low=None, high=None, nullable=True):
    if value is None and nullable:
        return None
    if isinstance(value, bool):
        raise ConnectorError("Invalid " + name)
    try:
        number = float(value)
    except (ValueError, TypeError, OverflowError):
        raise ConnectorError("Invalid " + name) from None
    if not math.isfinite(number) or (low is not None and number < low) or (high is not None and number > high):
        raise ConnectorError("Invalid " + name)
    return number


def _epoch(value, name, *, milliseconds=False, nullable=True):
    number = _number(value, name, 0, 4102444800000 if milliseconds else 4102444800, nullable)
    return None if number is None else datetime.fromtimestamp(number / (1000 if milliseconds else 1), timezone.utc).isoformat()


def _instant(value, name, nullable=True):
    if value is None and nullable:
        return None
    try:
        if not isinstance(value, str) or len(value) > 100:
            raise ValueError()
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            raise ValueError()
        return parsed.astimezone(timezone.utc).isoformat()
    except (ValueError, TypeError, OverflowError):
        raise ConnectorError("Invalid " + name) from None


def _text(value, name, maximum=500, nullable=True):
    if value is None and nullable:
        return None
    if not isinstance(value, str) or len(value) > maximum or "\x00" in value:
        raise ConnectorError("Invalid " + name)
    return value.strip()


def _ids(value, *, maximum=20, pattern=r"[A-Z0-9]{4}"):
    if not isinstance(value, list) or not 1 <= len(value) <= maximum or any(not isinstance(x, str) or not re.fullmatch(pattern, x) for x in value) or len(set(value)) != len(value):
        raise ConnectorError("Select 1 to " + str(maximum) + " distinct valid airport/station identifiers")
    return value


def _fields(params, allowed):
    if set(params) - allowed:
        raise ConnectorError("Unsupported parameters for this flight-data mode")


def _adsb(params, credentials):
    _fields(params, {"latitude", "longitude", "radius_nm", "limit"})
    latitude = _number(params.get("latitude", 40.7), "latitude", -90, 90, False)
    longitude = _number(params.get("longitude", -74.0), "longitude", -180, 180, False)
    radius = _number(params.get("radius_nm", 25), "radius_nm", 1, 250, False)
    limit = _limit(params, 100, 1000)
    url = ADSB + "/lat/" + format(latitude, ".8g") + "/lon/" + format(longitude, ".8g") + "/dist/" + format(radius, ".8g")
    raw = _request(url, headers={"x-api-key": credentials["api_key"]} if credentials.get("api_key") else {}, retry_429=False)
    if not isinstance(raw, dict) or raw.get("msg") not in {"No error", "No Error"} or not isinstance(raw.get("ac"), list) or len(raw["ac"]) > 10000:
        raise ConnectorError("ADS-B API returned an invalid or oversized aircraft response")
    now = _number(raw.get("now"), "ADS-B response milliseconds", 1000000000000, 4102444800000, False)
    response_time = _epoch(now, "response time", milliseconds=True, nullable=False)
    if type(raw.get("total")) is not int or raw["total"] != len(raw["ac"]):
        raise ConnectorError("ADS-B response count does not match its aircraft array")
    rows, seen = [], set()
    for item in raw["ac"]:
        if not isinstance(item, dict) or not isinstance(item.get("hex"), str) or not re.fullmatch(r"~?[0-9a-fA-F]{6}", item["hex"]):
            raise ConnectorError("ADS-B aircraft address is invalid")
        address = item["hex"].lower()
        if address in seen:
            raise ConnectorError("ADS-B response contains duplicate aircraft addresses")
        seen.add(address)
        lat = _number(item.get("lat"), "aircraft latitude", -90, 90)
        lon = _number(item.get("lon"), "aircraft longitude", -180, 180)
        if (lat is None) != (lon is None):
            raise ConnectorError("ADS-B position requires both latitude and longitude")
        if lat is not None:
            dlat, dlon = math.radians(lat - latitude), math.radians(lon - longitude)
            a = math.sin(dlat / 2)**2 + math.cos(math.radians(lat)) * math.cos(math.radians(latitude)) * math.sin(dlon / 2)**2
            distance = 6371008.8 * 2 * math.asin(math.sqrt(min(1, max(0, a)))) / 1852
            if distance > radius + 1:
                raise ConnectorError("ADS-B returned a position outside the requested radius")
        age = _number(item.get("seen_pos"), "position age seconds", 0, 86400)
        contact_age = _number(item.get("seen"), "message age seconds", 0, 86400)
        altitude = item.get("alt_baro")
        on_ground = None if altitude is None else altitude == "ground"
        altitude_ft = None if on_ground else _number(altitude, "barometric altitude feet", -2000, 100000)
        speed = _number(item.get("gs"), "ground speed knots", 0, 2000)
        rows.append({"record_type": "aircraft_state", "aircraft_address": address,
            "icao24": None if address.startswith("~") else address, "callsign": _text(item.get("flight"), "callsign", 32),
            "registration": _text(item.get("r"), "registration", 32), "aircraft_type": _text(item.get("t"), "aircraft type", 32),
            "latitude": lat, "longitude": lon, "on_ground": on_ground,
            "event_time": _epoch(now / 1000 - age, "position time") if lat is not None and age is not None else None,
            "last_contact": _epoch(now / 1000 - contact_age, "last contact") if contact_age is not None else None,
            "response_time": response_time, "position_age_seconds": age, "barometric_altitude_ft": altitude_ft,
            "barometric_altitude_m": altitude_ft * 0.3048 if altitude_ft is not None else None,
            "groundspeed_knots": speed, "velocity_m_per_s": speed * 1852 / 3600 if speed is not None else None,
            "true_track_degrees": _number(item.get("track"), "track", 0, 360),
            "vertical_rate_ft_per_minute": _number(item.get("baro_rate"), "vertical rate", -30000, 30000)})
    return url, {}, raw, rows[:limit], {"matching_aircraft": len(rows), "truncated": len(rows) > limit,
        "license": "ODbL-1.0", "attribution": "Aircraft data: adsb.lol / community receivers"}, [
        "Receiver coverage and aircraft transmissions are incomplete; snapshot counts are not total flights, passengers or freight.",
        "Position time is derived from the provider response clock and reported age; it is not a verified publication timestamp.",
        "ODbL attribution and database-sharing conditions apply to applicable reuse; free keys change quota, not data rights."]


def _faa(params):
    _fields(params, {"airports", "limit"})
    airports = _ids(params["airports"], pattern=r"[A-Z0-9]{3,4}") if "airports" in params else None
    limit = _limit(params, 100, 1000)
    raw = _request(FAA, text=True, retry_429=False)
    if not isinstance(raw, str) or re.search(r"<!\s*(DOCTYPE|ENTITY)\b", raw, re.I):
        raise ConnectorError("FAA status XML contains an unsupported document declaration")
    try:
        root = ET.fromstring(raw)
    except ET.ParseError:
        raise ConnectorError("FAA returned invalid airport status XML") from None
    if root.tag != "AIRPORT_STATUS_INFORMATION" or sum(1 for _ in root.iter()) > 50000:
        raise ConnectorError("FAA status XML has an unexpected schema or size")
    update_text = root.findtext("Update_Time")
    try:
        updated = parsedate_to_datetime(update_text)
        if updated.tzinfo is None:
            raise ValueError()
        updated = updated.astimezone(timezone.utc).isoformat()
    except (ValueError, TypeError, AttributeError, OverflowError):
        raise ConnectorError("FAA feed update time is invalid") from None
    rows = []
    for group in root.findall("Delay_type"):
        kind = _text(group.findtext("Name"), "FAA disruption type", 100, False)
        for airport in group.findall(".//Airport"):
            code = airport.findtext("ARPT")
            if not isinstance(code, str) or not re.fullmatch(r"[A-Z0-9]{3,4}", code):
                raise ConnectorError("FAA airport code is invalid")
            if airports is not None and code not in airports:
                continue
            fields = {}
            for node in airport.iter():
                if node is airport or len(node):
                    continue
                value = _text(node.text, "FAA field", 10000)
                fields.setdefault(node.tag, []).append(value)
            rows.append({"record_type": "airport_disruption", "airport_code": code, "disruption_type": kind,
                "reason": airport.findtext("Reason"), "start_text": airport.findtext("Start"), "reopen_text": airport.findtext("Reopen"),
                "provider_feed_updated_at": updated, "event_time": None, "source_fields": fields})
    total = len(rows)
    # A zero-event response is a meaningful status snapshot, not fabricated traffic.
    summary = {"record_type": "airport_disruption_summary", "active_event_count": total,
               "selected_airports": airports, "provider_feed_updated_at": updated, "event_time": updated}
    return FAA, {}, raw, [summary, *rows[:limit]], {"matching_events": total, "truncated": total > limit,
        "attribution": "Source: Federal Aviation Administration, National Airspace System status"}, [
        "Only reported disruptions appear. An absent airport is not proof that all its flights operated normally.",
        "Some closure notices restrict particular aircraft/operations rather than closing all commercial flights; preserve the reason text.",
        "Start/reopen strings can omit the year; they remain text and are not silently dated. Feed update time is not event publication."]


def _weather(params):
    _fields(params, {"mode", "stations", "hours", "limit"})
    mode = params.get("mode", "metar")
    if mode not in {"metar", "taf"}:
        raise ConnectorError("Aviation weather mode must be metar or taf")
    stations = _ids(params.get("stations", ["KJFK", "CYYZ"]))
    query = {"ids": ",".join(stations), "format": "json"}
    if "hours" in params:
        if mode != "metar":
            raise ConnectorError("hours applies to METAR observations only")
        query["hours"] = _limit(params, 1, 72, name="hours")
    limit = _limit(params, 100, 400)
    url = AWC + "/" + mode
    raw = _request(url, query, retry_429=False)
    if not isinstance(raw, list) or len(raw) > 400:
        raise ConnectorError("Aviation weather returned an unexpected or oversized report array")
    rows, seen = [], set()
    for item in raw:
        if not isinstance(item, dict) or item.get("icaoId") not in stations:
            raise ConnectorError("Aviation weather returned an unrequested or invalid station")
        station = item["icaoId"]
        lat, lon = _number(item.get("lat"), "station latitude", -90, 90), _number(item.get("lon"), "station longitude", -180, 180)
        common = {"station_id": station, "latitude": lat, "longitude": lon, "station_name": item.get("name"),
                  "elevation_m": _number(item.get("elev"), "station elevation", -1000, 10000)}
        if mode == "metar":
            event = _epoch(item.get("obsTime"), "METAR observation time", nullable=False)
            row = {**common, "record_type": "aviation_metar", "event_time": event,
                "provider_report_time": _instant(item.get("reportTime"), "METAR report time"),
                "provider_receipt_time": _instant(item.get("receiptTime"), "METAR receipt time"),
                "temperature_c": _number(item.get("temp"), "temperature", -100, 70),
                "dewpoint_c": _number(item.get("dewp"), "dewpoint", -120, 70),
                "wind_direction_degrees_or_variable": item.get("wdir"),
                "wind_speed_knots": _number(item.get("wspd"), "wind speed", 0, 300),
                "wind_gust_knots": _number(item.get("wgst"), "wind gust", 0, 300),
                "visibility_statute_miles_or_lower_bound": item.get("visib"),
                "altimeter_hpa": _number(item.get("altim"), "altimeter", 800, 1200),
                "flight_category": item.get("fltCat"), "clouds": item.get("clouds", []), "raw_report": item.get("rawOb")}
        else:
            event = _instant(item.get("issueTime"), "TAF issue time", False)
            start = _epoch(item.get("validTimeFrom"), "TAF validity start", nullable=False)
            end = _epoch(item.get("validTimeTo"), "TAF validity end", nullable=False)
            if end <= start:
                raise ConnectorError("TAF forecast validity interval is reversed")
            forecasts = item.get("fcsts")
            if not isinstance(forecasts, list) or len(forecasts) > 100 or any(not isinstance(f, dict) for f in forecasts):
                raise ConnectorError("TAF forecast periods are invalid")
            row = {**common, "record_type": "aviation_taf", "event_time": event, "provider_issue_time": event,
                "provider_database_time": _instant(item.get("dbPopTime"), "TAF database time"),
                "valid_from": start, "valid_to": end, "forecast_periods": forecasts, "raw_report": item.get("rawTAF")}
        identity = (station, event)
        if identity in seen:
            raise ConnectorError("Aviation weather returned duplicate station/report identities")
        seen.add(identity)
        rows.append(row)
    return url, query, raw, rows[:limit], {"matching_reports": len(rows), "truncated": len(rows) > limit,
        "attribution": "Source: NOAA/NWS Aviation Weather Center"}, [
        "METAR observations and TAF forecasts are distinct products; forecast validity is not observed weather.",
        "Provider issue, report and receipt clocks are retained separately; public historical availability remains unknown.",
        "The API is scoped to selected stations and bounded history; it is not an airline timetable or passenger/cargo dataset."]


def _bts(params):
    _fields(params, {"mode", "series", "start", "end", "limit"})
    mode = params.get("mode", "observations")
    if mode not in {"series", "observations"}:
        raise ConnectorError("BTS mode must be series or observations")
    metadata = _request(BTS_METADATA, retry_429=False)
    if not isinstance(metadata, dict) or metadata.get("id") != "crem-w557" or not isinstance(metadata.get("columns"), list) or len(metadata["columns"]) > 500:
        raise ConnectorError("BTS monthly series metadata has an unexpected schema")
    columns = {}
    for column in metadata["columns"]:
        if not isinstance(column, dict):
            raise ConnectorError("BTS series metadata contains an invalid column")
        field = column.get("fieldName")
        if column.get("dataTypeName") == "number":
            if not isinstance(field, str) or not re.fullmatch(r"[a-z][a-z0-9_]{0,199}", field) or field in columns:
                raise ConnectorError("BTS series field identity is invalid or duplicated")
            columns[field] = {"series": field, "series_label": _text(column.get("name"), "BTS series label", 1000, False),
                              "series_description": _text(column.get("description"), "BTS series description", 10000)}
    if not columns or not any(c.get("fieldName") == "date" and c.get("dataTypeName") in {"calendar_date", "floating_timestamp"} for c in metadata["columns"]):
        raise ConnectorError("BTS metadata is missing its period field or numeric series")
    if mode == "series":
        if set(params) - {"mode"}:
            raise ConnectorError("BTS series discovery accepts only mode")
        return BTS_METADATA, {}, metadata, [{"record_type": "transport_series", "event_time": None, **value} for value in columns.values()], {
            "attribution": "Source: Bureau of Transportation Statistics / series-specific publishers"}, [
            "Series labels and descriptions are preserved; do not combine unlike units or seasonal-adjustment conventions."]
    series = params.get("series", ["u_s_airline_traffic_total_non_seasonally_adjusted",
        "u_s_air_carrier_cargo_millions_of_revenue_ton_miles_domestic",
        "u_s_air_carrier_cargo_millions_of_revenue_ton_miles_international"])
    if not isinstance(series, list) or not 1 <= len(series) <= 10 or any(not isinstance(x, str) or x not in columns for x in series) or len(set(series)) != len(series):
        raise ConnectorError("Select 1 to 10 distinct numeric fields from BTS mode=series")
    start, end = _date(params.get("start", "2024-01-01")), _date(params.get("end", datetime.now(timezone.utc).date().isoformat()))
    if start > end:
        raise ConnectorError("BTS start must not follow end")
    limit = _limit(params, 120, 1000)
    query = {"$select": ",".join(["date", *series]), "$where": "date >= '" + start + "T00:00:00' AND date <= '" + end + "T23:59:59'",
             "$order": "date ASC", "$limit": limit + 1}
    data = _request(BTS, query, retry_429=False)
    if not isinstance(data, list) or len(data) > limit:
        raise ConnectorError("BTS period request exceeds the selected limit or returned an invalid response; narrow the dates or raise limit")
    rows, seen = [], set()
    for item in data:
        if not isinstance(item, dict) or set(item) - {"date", *series} or not isinstance(item.get("date"), str):
            raise ConnectorError("BTS observations do not match the requested columns")
        period = _date(item["date"][:10], "BTS period")
        if period in seen or not start <= period <= end:
            raise ConnectorError("BTS returned duplicate or out-of-range periods")
        seen.add(period)
        for field in series:
            rows.append({"record_type": "transport_statistical_observation", **columns[field], "period": period,
                "event_time": period + "T00:00:00Z", "value": _number(item.get(field), "BTS series value"),
                "unit": None, "unit_note": "Use the retained source label and methodology; no undocumented scale is inferred.",
                "source_period": item["date"]})
    return BTS, query, {"metadata": metadata, "observations": data}, rows, {"metadata_url": BTS_METADATA,
        "period_count": len(data), "series_count": len(series), "attribution": "Source: Bureau of Transportation Statistics / series-specific publishers"}, [
        "Latest revised statistical series, not archived release vintages. Period dates are period markers, not publication times.",
        "Missing values remain missing; unreleased future/lagged periods are not filled with zeros.",
        "The collection includes monthly and quarterly series from different publishers; preserve each label, unit/scale and seasonal convention.",
        "National passenger and cargo aggregates are not per-flight manifests or airport-level cargo counts."]


def fetch(source_id, params=None, credentials=None):
    params = {} if params is None else params
    credentials = {} if credentials is None else credentials
    if source_id not in SOURCES or not isinstance(params, dict) or not isinstance(credentials, dict):
        raise ConnectorError("Choose a supported flight-data source and object parameters")
    allowed = {"api_key"} if source_id == "adsb_lol" else set()
    if set(credentials) - allowed or any(not isinstance(v, str) or not 3 <= len(v) <= 4096 or any(ord(c) < 33 or ord(c) > 126 for c in v) for v in credentials.values()):
        raise ConnectorError("Unsupported flight-feed credentials")
    result = (_adsb(params, credentials) if source_id == "adsb_lol" else _faa(params) if source_id == "faa_nas_status"
              else _bts(params) if source_id == "bts_transportation" else _weather(params))
    url, query, raw, rows, provenance, warnings = result
    stamp = datetime.now(timezone.utc).isoformat()
    for row in rows:
        row.update(source_id=source_id, retrieved_at=stamp, known_from=stamp, available_at=None)
    return {"source_id": source_id, "fetched_at": stamp, "records": _scrub(rows, credentials), "raw": _scrub(raw, credentials),
        "request": {"url": url, "params": query, "method": "GET"}, "warnings": warnings,
        "provenance": {**provenance, "provider_origin_verified": True, "historical_publication_clock": "unknown",
                       "module_hashes": {"flight_data.py": hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}}}
