"""Typed, authorized exports and a small set of documented feed contracts.

Import contents stay local. A user-provided source URL records provenance; only
explicit feed/API modes send it to the shared public-HTTPS transport.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

from .free_market_data import _fail, _iso_date, _json, _key, _numeric, _provenance_url, _rss, _text, _timestamp

SOURCE_IDS = frozenset(("sedar_plus", "issuer_ir", "product_reviews", "google_trends", "crucix_live", "world_monitor", "osiris_ai"))
MAX_BYTES = 8 * 1024 * 1024
MAX_ROWS = 10000
DOCS = {
    "sedar_plus": "https://systems.securities-administrators.ca/onlinehelp/general-help/search-sedar/search-and-download-documents/",
    "issuer_ir": "https://www.rssboard.org/rss-specification",
    "product_reviews": "https://www.rfc-editor.org/rfc/rfc4180",
    "google_trends": "https://support.google.com/trends/answer/4365538",
    "crucix_live": "https://github.com/calesthio/Crucix/blob/master/apis/briefing.mjs",
    "world_monitor": "https://www.worldmonitor.app/docs/api-reference",
    "osiris_ai": "https://github.com/simplifaisoul/osiris/blob/master/src/app/api/earthquakes/route.ts",
}


def supports(source_id):
    return source_id in SOURCE_IDS


def _export_number(value, **options):
    # A decimal comma must not silently turn a 19,99 price into 1,999.
    if isinstance(value, str) and "," in value and not re.fullmatch(r"[+-]?\d{1,3}(?:,\d{3})+(?:\.\d+)?", value.strip()):
        _fail("Use a decimal point and groups of three for numeric thousands separators")
    return _numeric(value, **options)


def _table(text, aliases, mapping=None):
    """Map named columns to known fields; mappings never execute expressions."""
    matrix = list(csv.reader(io.StringIO(_text(text).lstrip("\ufeff"))))
    if not matrix or not matrix[0]:
        _fail("CSV is empty")
    headers = [name.strip() for name in matrix[0]]
    if len(headers) > 100 or len({_key(x) for x in headers}) != len(headers) or any(not x for x in headers):
        _fail("CSV headers must be nonempty, unique and at most 100 columns")
    mapping = {} if mapping is None else mapping
    if not isinstance(mapping, dict) or set(mapping) - set(aliases) or any(not isinstance(v, str) or v not in headers for v in mapping.values()):
        _fail("column_mapping must map known field names to exact CSV column headers")
    if len(set(mapping.values())) != len(mapping):
        _fail("Each mapped CSV column can be used once")
    columns = {}
    for field, options in aliases.items():
        if field in mapping:
            columns[field] = headers.index(mapping[field])
        else:
            matches = [index for index, header in enumerate(headers) if _key(header) in options]
            if len(matches) > 1:
                _fail("CSV has ambiguous field aliases; supply column_mapping")
            if matches:
                columns[field] = matches[0]
    if len(set(columns.values())) != len(columns):
        _fail("CSV mapping assigns one column to multiple fields")
    output = []
    for values in matrix[1:]:
        if not any(value.strip() for value in values):
            continue
        if len(values) != len(headers):
            _fail("CSV row has the wrong number of columns")
        output.append(({field: values[index].strip() for field, index in columns.items()}, dict(zip(headers, values))))
        if len(output) > MAX_ROWS:
            break
    return columns, output


def _sedar(text, params):
    aliases = {
        "issuer_name": {"issuer", "issuername", "profilename", "profile"},
        "profile_number": {"profilenumber", "profileno"},
        "document_type": {"documenttype", "documentname", "filingtype"},
        "submitted_at": {"submitteddate", "datesubmitted", "submittedat", "filingdate"},
        "filing_number": {"filingnumber", "filingno"},
        "document_url": {"documenturl", "url", "generatedurl", "documentlink"},
        "recipient": {"recipient", "recipientagency", "principalregulator"},
    }
    columns, rows = _table(text, aliases, params.get("column_mapping"))
    if not {"issuer_name", "document_type", "submitted_at"} <= columns.keys():
        _fail("SEDAR CSV requires issuer_name, document_type and submitted_at columns; use column_mapping for localized headers")
    output = []
    for row, original in rows:
        if not row["issuer_name"] or not row["document_type"]:
            _fail("SEDAR issuer and document type must be nonempty")
        submitted = row["submitted_at"]
        stamp = _timestamp(submitted)
        if stamp:
            day = stamp[:10]
        else:
            try:
                day = _iso_date(submitted)
            except ValueError:
                match = re.fullmatch(r"(\d{1,2} [A-Za-z]{3} \d{4})(?: \d{2}:\d{2}(?: [A-Z]{2,5})?)?", submitted)
                if not match:
                    _fail("SEDAR submitted date is unrecognized; preserve the exported date format or supply ISO date")
                day = datetime.strptime(match[1], "%d %b %Y").date().isoformat()
        link = _provenance_url(row["document_url"]) if row.get("document_url") else None
        output.append({"record_kind": "sedar_document", "event_time": day, "submitted_at": stamp, "submitted_at_raw": submitted, "issuer_name": row["issuer_name"], "document_type": row["document_type"], "profile_number": row.get("profile_number"), "filing_number": row.get("filing_number"), "document_url": link, "recipient": row.get("recipient"), "reported_fields": original})
    return output


def _reviews(text, params):
    aliases = {
        "date": {"date", "observationdate", "observedat", "snapshotdate"},
        "product": {"product", "productid", "sku", "asin"},
        "rating": {"rating", "averagerating", "starrating"},
        "review_count": {"reviewcount", "numberofreviews", "reviews"},
        "price": {"price", "productprice"},
        "currency": {"currency", "currencycode"},
        "source_url": {"sourceurl", "producturl", "url"},
    }
    columns, rows = _table(text, aliases, params.get("column_mapping"))
    if not {"date", "product"} <= columns.keys() or not {"rating", "review_count", "price"} & columns.keys():
        _fail("Review CSV requires date/product and at least one of rating, review_count or price")
    scale = _export_number(params.get("rating_max", 5), required=True)
    if not 0 < scale <= 100:
        _fail("rating_max must be greater than zero and at most 100")
    output = []
    for row, _ in rows:
        if not row["product"] or len(row["product"]) > 300:
            _fail("Product identifiers must be nonempty and at most 300 characters")
        rating = _export_number(row.get("rating"), nonnegative=True)
        if rating is not None and rating > scale:
            _fail("Rating exceeds rating_max")
        count = _export_number(row.get("review_count"), nonnegative=True)
        if count is not None and (not count.is_integer() or count > 9007199254740991):
            _fail("review_count must be an exact nonnegative integer")
        price = _export_number(row.get("price"), nonnegative=True)
        currency = row.get("currency") or params.get("currency")
        if currency is not None and not re.fullmatch(r"[A-Z]{3}", str(currency)):
            _fail("Currency must be an uppercase three-letter code")
        if price is not None and not currency:
            _fail("Provide a currency column or currency parameter for price observations")
        if rating is None and count is None and price is None:
            _fail("Review row contains no rating, review count or price observation")
        output.append({"record_kind": "product_review_observation", "event_time": _iso_date(row["date"]), "product": row["product"], "rating": rating, "rating_max": scale, "review_count": int(count) if count is not None else None, "price": price, "currency": currency, "source_url": _provenance_url(row["source_url"]) if row.get("source_url") else None})
    return output


def _interest(value):
    value = value.strip()
    if value in ("", "N/A", "NA", "—", "-"):
        return {"value": None, "missing": True, "censored_below_one": False}
    if value == "<1":
        return {"value": None, "missing": False, "censored_below_one": True, "value_lower_bound": 0, "value_upper_bound_exclusive": 1}
    number = _export_number(value, required=True)
    if not 0 <= number <= 100:
        _fail("Google Trends interest must be between 0 and 100, missing, or <1")
    return {"value": number, "missing": False, "censored_below_one": False}


def _trends(text, params):
    matrix = list(csv.reader(io.StringIO(_text(text).lstrip("\ufeff"))))
    dataset = params.get("dataset", "interest_over_time")
    if dataset in ("related_queries_top", "related_queries_rising"):
        query = params.get("query")
        if not isinstance(query, str) or not query.strip() or len(query) > 300:
            _fail("Provide the original search query for related-query imports")
        output, section = [], None
        for values in matrix:
            if not any(x.strip() for x in values):
                continue
            if len(values) == 1 and values[0].strip().upper() in ("TOP", "RISING"):
                section = values[0].strip().lower()
                continue
            if len(values) == 2 and _key(values[0]) in ("query", "relatedquery", "searchterm", "topic") and _key(values[1]) in ("value", "score", "interest", "growth"):
                section = "top" if dataset.endswith("top") else "rising"
                continue
            if section is None:
                continue
            if len(values) != 2 or not values[0].strip():
                _fail("Related-query CSV must contain query/value pairs under TOP or RISING")
            if section != ("top" if dataset.endswith("top") else "rising"):
                continue
            value = values[1].strip()
            record = {"record_kind": "trends_related_query", "query": query.strip(), "related_query": values[0].strip(), "ranking": section, "event_time": None, "reported_value": value, "breakout": value.lower() == "breakout", "attribution": "Google Trends"}
            if section == "top":
                record.update(_interest(value), unit="relative_interest_0_100")
            else:
                record["value"] = None if record["breakout"] else _export_number(value.rstrip("%"), required=True, nonnegative=True)
                record["unit"] = "growth_percent"
            output.append(record)
            if len(output) > MAX_ROWS:
                return output
        if not output:
            _fail("No matching TOP/RISING related-query section was found")
        return output
    if dataset not in ("interest_over_time", "interest_by_region"):
        _fail("Trends dataset must be interest_over_time, interest_by_region, related_queries_top or related_queries_rising")
    date_headers = {"day", "week", "month", "time", "date"}
    geo_headers = {"country", "region", "subregion", "city"}
    choices = date_headers if dataset == "interest_over_time" else geo_headers
    header_index = next((i for i, row in enumerate(matrix[:40]) if row and _key(row[0]) in choices and len(row) >= 2), None)
    if header_index is None:
        _fail("Google Trends CSV does not contain the documented date/region chart headers")
    headers = matrix[header_index]
    if len(headers) > 50 or len(set(headers)) != len(headers):
        _fail("Google Trends chart headers must be unique and at most 50 columns")
    partial_index = next((i for i, value in enumerate(headers) if _key(value) == "ispartial"), None)
    partial_last = params.get("partial_last_period")
    if partial_last is not None and type(partial_last) is not bool:
        _fail("partial_last_period must be boolean")
    data = [row for row in matrix[header_index + 1:] if any(x.strip() for x in row)]
    output = []
    for index, values in enumerate(data):
        if len(values) != len(headers):
            _fail("Google Trends row does not match its chart headers")
        label = values[0].strip()
        if dataset == "interest_over_time":
            if re.fullmatch(r"\d{4}-\d{2}", label):
                day = _iso_date(label + "-01")
                precision = "month"
            else:
                day = _iso_date(label)
                precision = "week" if _key(headers[0]) == "week" else "day"
            partial = partial_last if index == len(data) - 1 else False if partial_last is not None else None
            if partial_index is not None:
                flag = values[partial_index].strip().lower()
                if flag not in ("true", "false", "0", "1"):
                    _fail("Google Trends isPartial must be true/false or 0/1")
                partial = flag in ("true", "1")
        else:
            day, precision, partial = None, None, None
        for column, series in enumerate(headers[1:], 1):
            if column == partial_index:
                continue
            output.append({"record_kind": "trends_interest", "event_time": day, "period_label": label if day else None, "period_precision": precision, "geography": label if not day else params.get("geography"), "series": series, "partial_period": partial, "unit": "relative_interest_0_100", "attribution": "Google Trends", **_interest(values[column])})
            if len(output) > MAX_ROWS:
                return output
    return output


def _crucix(raw):
    document = _json(raw)
    if not isinstance(document, dict) or not isinstance(document.get("crucix"), dict) or not isinstance(document.get("sources"), dict):
        _fail("Import Crucix raw sweep JSON (crucix metadata + sources map), not dashboard HTML or synthesized /api/data")
    metadata, sources = document["crucix"], document["sources"]
    stamp = _timestamp(metadata.get("timestamp"))
    if not stamp or not isinstance(metadata.get("version"), str) or not 1 <= len(sources) <= 100:
        _fail("Crucix snapshot needs a timezone-qualified timestamp, version and 1–100 source sections")
    return [{"record_kind": "crucix_source_snapshot", "event_time": None, "snapshot_generated_at": stamp, "upstream_source": name, "crucix_version": metadata["version"], "reported_data": data, "upstream_errors": len(document.get("errors", [])), "source_status": "returned_by_sweep"} for name, data in sources.items()]


def _milliseconds(value):
    if type(value) not in (int, float) or value <= 0:
        _fail("Snapshot requires a positive Unix epoch millisecond timestamp")
    from .connectors import _epoch
    return _epoch(value, milliseconds=True)


def _world_monitor(raw):
    document = _json(raw)
    if not isinstance(document, dict) or document.get("upstreamUnavailable") or document.get("error"):
        _fail("World Monitor upstream is unavailable; no zero-risk observation was inferred")
    cii = document.get("cii")
    if not isinstance(cii, dict) or not re.fullmatch(r"[A-Z]{2}", str(document.get("countryCode", ""))):
        _fail("Expected World Monitor GetCountryRisk response with countryCode and cii")
    score = _numeric(cii.get("combinedScore"), required=True)
    if not 0 <= score <= 100:
        _fail("World Monitor combinedScore must be between 0 and 100")
    computed = _milliseconds(cii["computedAt"]) if cii.get("computedAt") else None
    fetched = _milliseconds(document["fetchedAt"]) if document.get("fetchedAt") else None
    return [{"record_kind": "world_monitor_country_instability", "event_time": computed, "country_code": document["countryCode"], "country_name": document.get("countryName"), "value": score, "unit": "third_party_instability_index_0_100", "advisory_level": document.get("advisoryLevel"), "components": cii.get("components"), "methodology_version": cii.get("methodologyVersion") or document.get("methodologyVersion") or document.get("methodology_version"), "snapshot_fetched_at": fetched, "reported_fields": document}]


def _osiris(raw):
    document = _json(raw)
    if not isinstance(document, dict) or document.get("error") or not isinstance(document.get("earthquakes"), list):
        _fail("Expected a successful Osiris /api/earthquakes JSON response")
    output = []
    for item in document["earthquakes"]:
        lat, lng = _numeric(item["lat"], required=True), _numeric(item["lng"], required=True)
        if not -90 <= lat <= 90 or not -180 <= lng <= 180:
            _fail("Osiris earthquake coordinates are outside latitude/longitude bounds")
        output.append({"record_kind": "osiris_earthquake", "event_time": _milliseconds(item["time"]), "id": item["id"], "latitude": lat, "longitude": lng, "depth_km": _numeric(item.get("depth")), "magnitude": _numeric(item.get("magnitude")), "place": item.get("place"), "url": _provenance_url(item["url"]) if item.get("url") else None, "tsunami": item.get("tsunami"), "alert": item.get("alert"), "upstream": "USGS via Osiris", "snapshot_generated_at": _timestamp(document.get("timestamp"))})
        if len(output) > MAX_ROWS:
            return output
    return output


def fetch(source_id, params=None, credentials=None):
    from .connectors import ConnectorError, _limit, _request, _safe_public_url, _scrub, _utc
    if not supports(source_id):
        _fail("Unsupported official-export source")
    params = {} if params is None else params
    credentials = {} if credentials is None else credentials
    if not isinstance(params, dict) or not isinstance(credentials, dict):
        _fail("Parameters and credentials must be objects")
    if any(not isinstance(value, str) or len(value) > 4096 or "\r" in value or "\n" in value for value in credentials.values()):
        _fail("Credentials must be strings without line breaks and at most 4096 characters")
    try:
        if len(json.dumps(params, allow_nan=False).encode()) > MAX_BYTES:
            _fail("Import parameters exceed 8 MiB")
    except (ValueError, TypeError):
        _fail("Parameters must be finite JSON values of at most 8 MiB")
    limit = _limit(params, MAX_ROWS, MAX_ROWS)
    mode = params.get("mode", "import")
    if mode not in ("import", "feed", "api"):
        _fail("mode must be import, feed or api")
    files = [key for key in ("csv_text", "xml_text", "json_text") if key in params]
    if len(files) > 1 or mode != "import" and files:
        _fail("Choose one imported file, or an explicit feed/API request")
    url, query, headers, warnings = DOCS[source_id], {}, {}, []
    try:
        if source_id in ("sedar_plus", "product_reviews", "google_trends"):
            if mode != "import" or files != ["csv_text"]:
                _fail("This source uses an authorized CSV export; select a CSV file")
            raw = _text(params["csv_text"])
            url = _provenance_url(params.get("source_url", DOCS[source_id]))
            parser = {"sedar_plus": _sedar, "product_reviews": _reviews, "google_trends": _trends}[source_id]
            rows = parser(raw, params)
            if source_id == "sedar_plus":
                warnings.append("SEDAR+ search-results CSV metadata only; no general public API, document-text extraction or insider ownership master. Submitted timestamps do not establish when a document became public.")
            elif source_id == "product_reviews":
                warnings.append("User-authorized product/review export only; no retailer scraping or assumed reuse rights. Ratings, counts, sampling and publication times are user/provider assertions, not audited sales measures.")
            else:
                warnings.append("Attribute Google Trends. Website exports are sampled relative interest, not absolute search counts; separate chart requests are independently normalized. <1, missing values and partial periods remain distinct. Related-query growth is not a 0–100 interest score. The separate API remains limited alpha and is not implemented here.")
        elif source_id == "issuer_ir":
            if mode == "feed":
                url = _safe_public_url(params.get("feed_url") or credentials.get("feed_url", ""))
                headers = {"Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml"}
                raw = _request(url, query, headers, text=True)
            elif mode == "import" and files == ["xml_text"]:
                raw = _text(params["xml_text"])
                url = _provenance_url(params.get("source_url"))
            else:
                _fail("Issuer IR uses mode feed + public HTTPS feed_url, or mode import + xml_text/source_url")
            rows = _rss(raw)
            warnings.append("Issuer RSS/Atom headlines and source links only; no website/article scraping. Feed publication times are unverified issuer assertions. Updated-only Atom items retain unknown first publication time; text markup must be escaped when displayed.")
        elif source_id in ("crucix_live", "world_monitor", "osiris_ai"):
            if mode == "import" and files == ["json_text"]:
                raw = _text(params["json_text"])
                url = _provenance_url(params.get("source_url", DOCS[source_id]))
            elif mode == "api" and source_id == "world_monitor":
                key = credentials.get("api_key", "")
                if len(key) < 3:
                    _fail("Hosted World Monitor REST access requires an entitled API key; use an authorized JSON snapshot for the free import path")
                country = params.get("country_code", "CA")
                if not isinstance(country, str) or not re.fullmatch(r"[A-Z]{2}", country):
                    _fail("country_code must be a two-letter uppercase country code")
                url = "https://api.worldmonitor.app/api/intelligence/v1/get-country-risk"
                query = {"country_code": country}
                headers = {"X-WorldMonitor-Key": key, "Accept": "application/json"}
                raw = _request(url, query, headers, text=True)
            elif mode == "api" and source_id == "osiris_ai":
                url = _safe_public_url(params.get("endpoint", ""))
                parsed = urlsplit(url)
                if parsed.path != "/api/earthquakes" or parsed.query:
                    _fail("Osiris endpoint must be the authorized instance's /api/earthquakes route without query parameters")
                raw = _request(url, {}, {"Accept": "application/json"}, text=True)
            else:
                _fail("Select the documented JSON snapshot; live modes support only entitled World Monitor country risk or an authorized public-HTTPS Osiris earthquakes route")
            rows = {"crucix_live": _crucix, "world_monitor": _world_monitor, "osiris_ai": _osiris}[source_id](raw)
            if source_id == "crucix_live":
                warnings.append("Crucix raw sweep import from npm run sweep or runs/latest.json; no public-demo API or hosted service assumed. Each source section is secondary context, not a certified normalized market feed. Snapshot generation time is not original observation/publication time; upstream errors remain in the raw file.")
            elif source_id == "world_monitor":
                warnings.append("World Monitor GetCountryRisk only. Hosted API keys currently require API Starter/Business entitlement; free path is an authorized self-hosted/API response snapshot import. CII is a third-party heuristic, not a calibrated loss model. Preserve methodology versions and missing/degraded data; snapshot timestamps do not prove publication.")
            else:
                warnings.append("Osiris /api/earthquakes response only, a secondary USGS feed. This adapter does not run Osiris or invoke its scanning/AI routes. Earthquake occurrence and snapshot generation are not publication times; missing history is not backfilled.")
    except ConnectorError:
        raise
    except (ValueError, TypeError, KeyError, IndexError, OverflowError, AttributeError, csv.Error):
        _fail("Export does not match the documented source schema; no observations were accepted")
    if len(rows) > limit:
        rows = rows[:limit]
        warnings.append(f"Normalized output truncated at {limit:,} records; the received raw file is retained. Narrow the export to process more rows.")
    fetched_at = _utc()
    for row in rows:
        row.setdefault("event_time", None)
        row.setdefault("available_at", None)
        row["retrieved_at"] = fetched_at
        row["source_id"] = source_id
    imported = mode == "import"
    return _scrub({"source_id": source_id, "fetched_at": fetched_at, "request": {"method": "IMPORT" if imported else "GET", "url": url, "params": query, "body": None}, "raw": raw, "records": rows, "warnings": warnings + ["Imported origin and historical availability are user assertions. Observation dates must not be substituted for publication times."], "provenance": {"schema_validated": True, "access_mode": "authorized_export_import" if imported else "documented_feed", "import_origin_verified": False if imported else None, "source_url": url, "contract_url": DOCS[source_id], "module_hashes": {"free_export_data.py": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(), "free_market_data.py": hashlib.sha256(Path(__file__).with_name('free_market_data.py').read_bytes()).hexdigest()}}}, credentials)
