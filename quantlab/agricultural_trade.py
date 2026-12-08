"""USDA FAS PSD, weekly export sales and monthly/annual agricultural trade."""
from datetime import date, datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import re

from .connectors import ConnectorError, _request, _scrub


SOURCE_IDS = frozenset({"usda_fas"})
BASE = "https://api.fas.usda.gov"
MAX_ROWS = 100000
LOOKUPS = {
    "psd": {"regions": "regions", "countries": "countries", "commodities": "commodities",
            "units": "unitsOfMeasure", "attributes": "commodityAttributes"},
    "esr": {"regions": "regions", "countries": "countries", "commodities": "commodities", "units": "unitsOfMeasure"},
    "gats": {"regions": "regions", "countries": "countries", "commodities": "commodities",
             "hs6_commodities": "HS6Commodities", "units": "unitsOfMeasure", "customs_districts": "customsDistricts"},
}
ESR_VALUES = ("weeklyExports", "accumulatedExports", "outstandingSales", "grossNewSales",
              "currentMYNetSales", "currentMYTotalCommitment", "nextMYOutstandingSales", "nextMYNetSales")


def _integer(value, label, low=1, high=10000):
    if type(value) is not int or not low <= value <= high:
        raise ConnectorError(f"{label} must be an integer from {low} to {high}")
    return value


def _code(value, label, pattern):
    if not isinstance(value, str) or not re.fullmatch(pattern, value):
        raise ConnectorError("Invalid " + label + "; use the corresponding FAS lookup codes")
    return value


def _choice(value, allowed, label):
    if not isinstance(value, str) or value not in allowed:
        raise ConnectorError("Unsupported FAS " + label)
    return value


def _route(params):
    """Construct only routes published in the official FAS Swagger document."""
    common = {"mode", "limit", "offset"}
    mode = _choice(params.get("mode", "psd"), {"psd", "esr", "gats", "lookup", "releases"}, "mode")
    if mode == "lookup":
        allowed = common | {"system", "resource"}
        system = _choice(params.get("system"), LOOKUPS, "system")
        resource = _choice(params.get("resource"), LOOKUPS[system], "lookup resource")
        path = f"/api/{system}/" + LOOKUPS[system][resource]
    elif mode == "releases":
        system = _choice(params.get("system"), LOOKUPS, "system")
        allowed = common | {"system"}
        if system == "psd":
            allowed |= {"commodity_code"}
            code = _code(params.get("commodity_code"), "PSD commodity_code", r"[0-9]{7}")
            path = f"/api/psd/commodity/{code}/dataReleaseDates"
        elif system == "esr":
            path = "/api/esr/datareleasedates"
        else:
            allowed |= {"dataset", "direction"}
            dataset = _choice(params.get("dataset", "census"), {"census", "un_trade"}, "release dataset")
            direction = _choice(params.get("direction", "exports"), {"imports", "exports"}, "release direction")
            path = "/api/gats/" + ("census" if dataset == "census" else "UNTrade") + f"/data/{direction}/dataReleaseDates"
    elif mode == "psd":
        allowed = common | {"commodity_code", "country_code", "year", "scope"}
        commodity = _code(params.get("commodity_code"), "PSD commodity_code", r"[0-9]{7}")
        year = _integer(params.get("year"), "year", 1900, 2100)
        scope = _choice(params.get("scope", "country"), {"country", "all_countries", "world"}, "PSD scope")
        if scope == "country":
            country = _code(params.get("country_code"), "PSD country_code", r"[A-Z0-9]{2}")
            segment = "country/" + country
        else:
            allowed.remove("country_code")
            segment = "country/all" if scope == "all_countries" else "world"
        path = f"/api/psd/commodity/{commodity}/{segment}/year/{year}"
    elif mode == "esr":
        allowed = common | {"commodity_code", "country_code", "year", "scope"}
        commodity = _integer(params.get("commodity_code"), "ESR commodity_code", 1, 2**31 - 1)
        year = _integer(params.get("year"), "year", 1900, 2100)
        scope = _choice(params.get("scope", "country"), {"country", "all_countries"}, "ESR scope")
        if scope == "country":
            country = _integer(params.get("country_code"), "ESR country_code", 1, 2**31 - 1)
            segment = "countryCode/" + str(country)
        else:
            allowed.remove("country_code")
            segment = "allCountries"
        path = f"/api/esr/exports/commodityCode/{commodity}/{segment}/marketYear/{year}"
    else:
        allowed = common | {"dataset", "direction", "country_code", "year"}
        dataset = _choice(params.get("dataset", "census"), {"census", "customs_district", "un_trade"}, "trade dataset")
        direction = _choice(params.get("direction", "exports"), {"imports", "exports", "reexports"}, "trade direction")
        country = _code(params.get("country_code"), "GATS country_code", r"[A-Z0-9]{2}")
        year = _integer(params.get("year"), "year", 1900, 2100)
        suffix = {"imports": "Imports", "exports": "Exports", "reexports": "ReExports"}[direction]
        if dataset == "un_trade":
            path = f"/api/gats/UNTrade{suffix}/reporterCode/{country}/year/{year}"
        else:
            allowed.add("month")
            month = _integer(params.get("month"), "month", 1, 12)
            prefix = "census" if dataset == "census" else "customsDistrict"
            path = f"/api/gats/{prefix}{suffix}/partnerCode/{country}/year/{year}/month/{month}"
    if set(params) - allowed:
        raise ConnectorError("Unsupported fields for the selected FAS mode")
    return mode, path


def _finite(value):
    try:
        valid = type(value) in {int, float} and math.isfinite(value)
    except OverflowError:
        valid = False
    if not valid:
        raise ConnectorError("FAS returned an invalid numeric measurement")
    return value


def _digits(value, label, pattern):
    if type(value) not in {str, int} or not re.fullmatch(pattern, str(value)):
        raise ConnectorError("FAS returned invalid " + label)
    return str(value)


def _validate_row(row, mode, params):
    if not isinstance(row, dict) or not row or len(row) > 100:
        raise ConnectorError("FAS returned an invalid row object")
    try:
        json.dumps(row, allow_nan=False)
    except (TypeError, ValueError, OverflowError, RecursionError):
        raise ConnectorError("FAS returned non-finite or invalid JSON values") from None
    # Original fields remain untouched; these checks prevent error payloads becoming observations.
    if mode == "psd":
        if _digits(row.get("commodityCode"), "commodity code", r"[0-9]{7}") != params["commodity_code"]:
            raise ConnectorError("FAS PSD returned a different commodity")
        if int(_digits(row.get("marketYear"), "marketing year", r"[0-9]{4}")) != params["year"]:
            raise ConnectorError("FAS PSD returned a different marketing year")
        country = _digits(row.get("countryCode"), "country code", r"[A-Z0-9]{2}")
        if params.get("scope", "country") == "country" and country != params["country_code"]:
            raise ConnectorError("FAS PSD returned a different country")
        if params.get("scope") == "world" and country != "00":
            raise ConnectorError("FAS PSD world aggregate identity is invalid")
        _integer(row.get("attributeId"), "provider attributeId", 0, 2**31 - 1)
        _integer(row.get("unitId"), "provider unitId", 0, 2**31 - 1)
        _finite(row.get("value"))
    elif mode == "esr":
        if row.get("commodityCode") != params["commodity_code"] or type(row.get("commodityCode")) is not int:
            raise ConnectorError("FAS ESR returned a different commodity")
        _integer(row.get("countryCode"), "provider countryCode", 0, 2**31 - 1)
        if params.get("scope", "country") == "country" and row["countryCode"] != params["country_code"]:
            raise ConnectorError("FAS ESR returned a different country")
        _integer(row.get("unitId"), "provider unitId", 0, 2**31 - 1)
        for key in ESR_VALUES:
            _finite(row.get(key))
        value = row.get("weekEndingDate")
        if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}(?:T00:00:00)?", value):
            raise ConnectorError("FAS ESR weekEndingDate is invalid")
        try:
            date.fromisoformat(value[:10])
        except ValueError:
            raise ConnectorError("FAS ESR weekEndingDate is invalid") from None
    elif mode == "gats":
        annual = params.get("dataset") == "un_trade"
        country = row.get("reporterCountryCode") if annual else row.get("countryCode")
        if country != params["country_code"]:
            raise ConnectorError("FAS trade response has an unexpected partner/reporter")
        _finite(row.get("value"))
        for key in ("quantity1", "quantity2", "quantity"):
            if key in row and row[key] is not None:
                _finite(row[key])
        period = _digits(row.get("date", row.get("year")), "trade period", r"[0-9]{4}" if annual else r"[0-9]{6}")
        expected = str(params["year"]) if annual else f"{params['year']}{params['month']:02d}"
        if period != expected:
            raise ConnectorError("FAS trade response has a different reporting period")
        code = row.get("hS6Code") if annual else row.get("hS10Code")
        _digits(code, "HS commodity code", r"[0-9]{6}" if annual else r"[0-9]{10}")
        if annual:
            _digits(row.get("partnerCountryCode"), "trade partner code", r"[A-Z0-9]{2}")
        if params.get("dataset") == "customs_district":
            _integer(row.get("customsDistrictId"), "provider customsDistrictId", 0, 2**31 - 1)
    elif mode == "lookup":
        expected = {"regions": ("regionCode", "regionId"), "countries": ("countryCode",),
                    "commodities": ("commodityCode", "hS10Code"), "units": ("unitId", "unitOfMeasureId"),
                    "attributes": ("attributeId",), "hs6_commodities": ("hS6Code",),
                    "customs_districts": ("customsDistrictId", "customsDistrictCode")}[params["resource"]]
        if not any(type(row.get(field)) in {str, int} and str(row[field]) for field in expected):
            raise ConnectorError("FAS lookup row lacks its documented code identity")
    else:
        system = params["system"]
        required = {"psd": {"commodityCode", "countryCode", "marketYear", "releaseYear", "releaseMonth"},
                    "esr": {"commodityCode", "marketYear", "releaseTimeStamp"},
                    "gats": {"statisticalYearMonth", "productType", "reporterCode", "releaseTimeStamp"}}[system]
        if not required <= set(row) or any(type(row[key]) not in {str, int} or not str(row[key]) for key in required):
            raise ConnectorError("FAS returned invalid latest-release metadata")


def fetch(source_id, params=None, credentials=None):
    params = {} if params is None else params
    credentials = {} if credentials is None else credentials
    if source_id not in SOURCE_IDS or not isinstance(params, dict) or not isinstance(credentials, dict):
        raise ConnectorError("Choose USDA FAS with object parameters and credentials")
    key = credentials.get("api_key")
    if set(credentials) != {"api_key"} or not isinstance(key, str) or not 3 <= len(key) <= 4096 or any(ord(c) < 33 or ord(c) > 126 for c in key):
        raise ConnectorError("Configure your free api.data.gov key for USDA FAS")
    mode, path = _route(params)
    limit = _integer(params.get("limit", 1000), "limit")
    offset = _integer(params.get("offset", 0), "offset", 0, MAX_ROWS)
    raw = _request(BASE + path, headers={"X-Api-Key": key}, retry_429=False)
    if not isinstance(raw, list) or len(raw) > MAX_ROWS:
        raise ConnectorError("FAS returned an error, invalid list or over 100,000 rows; narrow the request")
    for row in raw:
        _validate_row(row, mode, params)
    stamp = datetime.now(timezone.utc).isoformat()
    rows = []
    for index, original in enumerate(raw[offset:offset + limit], offset):
        event = original["weekEndingDate"][:10] if mode == "esr" else None
        rows.append({**original, "record_type": "agricultural_" + mode, "provider_row_index": index,
                     "system": params.get("system", mode), "event_time": event,
                     "event_time_basis": "week_ending_calendar_label" if event else "unknown; retain provider period fields",
                     "available_at": None, "retrieved_at": stamp, "known_from": stamp, "source_id": source_id})
    more = offset + limit < len(raw)
    return {"source_id": source_id, "fetched_at": stamp, "records": _scrub(rows, credentials), "raw": _scrub(raw, credentials),
            "request": {"url": BASE + path, "method": "GET", "params": _scrub(params, credentials)},
            "warnings": ["Current revised observations/forecasts are not historical as-issued releases. available_at is unknown; known_from is this retrieval.",
                         "PSD marketing years vary by commodity/country. ESR week endings and GATS reporting periods are labels, not publication timestamps.",
                         "Measurement and currency units are not inferred. Join the matching system's commodity/attribute/unit dictionaries before comparing values.",
                         "The API has no documented server pagination for these routes; offset/limit select this retained response locally within the 8 MiB transport bound."],
            "provenance": {"provider_origin_verified": True, "schema_validated": True,
                           "validated_empty_response": not raw, "system": params.get("system", mode), "mode": mode,
                           "publication_clock": "unknown; release-date endpoints report latest release metadata, not immutable row vintages",
                           "selection": {"provider_rows": len(raw), "offset": offset, "limit": limit, "returned_rows": len(rows),
                                         "next_offset": offset + limit if more else None, "local_selection": True,
                                         "provider_total_coverage_verified": False},
                           "module_hashes": {"agricultural_trade.py": hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}}}
