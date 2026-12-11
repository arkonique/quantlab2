"""Official Canadian statistical series and bounded procurement snapshots."""
from __future__ import annotations

import csv
from datetime import datetime, timezone
import hashlib
import io
import json
import math
from pathlib import Path

from .connectors import ConnectorError, _date, _limit, _request


STATCAN = "https://www150.statcan.gc.ca/t1/wds/rest/getDataFromVectorsAndLatestNPeriods"
CANADABUYS = {
    "new_tenders": "https://canadabuys.canada.ca/opendata/pub/newTenderNotice-nouvelAvisAppelOffres.csv",
    "open_tenders": "https://canadabuys.canada.ca/opendata/pub/openTenderNotice-ouvertAvisAppelOffres.csv",
}


def _number(value):
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (ValueError, TypeError):
        raise ConnectorError("Official series contains an invalid numeric value") from None
    if not math.isfinite(number):
        raise ConnectorError("Official series contains a nonfinite value")
    return number


def _statcan(params):
    if set(params) - {"vector_ids", "latest_n"}:
        raise ConnectorError("StatCan accepts vector_ids and latest_n")
    ids = params.get("vector_ids", [41690973])
    if (not isinstance(ids, list) or not 1 <= len(ids) <= 20 or
            any(type(value) is not int or not 1 <= value <= 10**12 for value in ids) or len(ids) != len(set(ids))):
        raise ConnectorError("Select 1 to 20 distinct positive StatCan vector IDs")
    periods = _limit(params, default=12, maximum=120, name="latest_n")
    body = [{"vectorId": identifier, "latestN": periods} for identifier in ids]
    raw = _request(STATCAN, body=body)
    if not isinstance(raw, list) or len(raw) != len(ids):
        raise ConnectorError("StatCan did not return every selected vector")
    rows, seen = [], set()
    for response in raw:
        if not isinstance(response, dict):
            raise ConnectorError("StatCan returned an invalid vector response")
        item = response.get("object")
        if (response.get("status") != "SUCCESS" or not isinstance(item, dict) or
                item.get("responseStatusCode") != 0 or item.get("vectorId") not in ids):
            raise ConnectorError("StatCan rejected a selected vector")
        identifier = item["vectorId"]
        if identifier in seen:
            raise ConnectorError("StatCan returned a duplicate vector")
        seen.add(identifier)
        points = item.get("vectorDataPoint")
        if not isinstance(points, list) or len(points) > periods:
            raise ConnectorError("StatCan series exceeds the requested period bound")
        for point in points:
            if not isinstance(point, dict):
                raise ConnectorError("StatCan contains an invalid observation")
            reference = _date(point.get("refPer"), "StatCan reference period")
            rows.append({"record_type": "official_statistical_observation", "vector_id": identifier,
                         "product_id": item.get("productId"), "coordinate": item.get("coordinate"),
                         "date": reference, "event_time": reference + "T00:00:00Z",
                         "value": _number(point.get("value")),
                         "scalar_factor_code": point.get("scalarFactorCode"),
                         "decimals": point.get("decimals"), "status_code": point.get("statusCode"),
                         "symbol_code": point.get("symbolCode"), "frequency_code": point.get("frequencyCode"),
                         "provider_release_time": point.get("releaseTime"), "available_at": None})
    return STATCAN, body, raw, rows, []


def _canadabuys(params):
    if set(params) - {"dataset", "limit", "mode", "csv_text"}:
        raise ConnectorError("CanadaBuys accepts dataset, limit and optional CSV import")
    dataset = params.get("dataset", "new_tenders")
    if dataset not in CANADABUYS:
        raise ConnectorError("Choose new_tenders or open_tenders")
    limit = _limit(params, default=1000, maximum=10000)
    mode = params.get("mode", "fetch")
    if mode not in {"fetch", "csv_import"}:
        raise ConnectorError("CanadaBuys mode must be fetch or csv_import")
    if mode == "csv_import":
        raw = params.get("csv_text")
        if not isinstance(raw, str) or not raw or len(raw.encode("utf-8")) > 4 * 1024 * 1024:
            raise ConnectorError("Choose a nonempty CanadaBuys CSV export up to 4 MiB")
    else:
        raw = _request(CANADABUYS[dataset], text=True)
    reader = csv.DictReader(io.StringIO(raw.lstrip("\ufeff")))
    required = {"referenceNumber-numeroReference", "publicationDate-datePublication", "title-titre-eng"}
    names = reader.fieldnames or []
    if len(names) != len(set(name.strip().casefold() for name in names)):
        raise ConnectorError("CanadaBuys CSV contains ambiguous duplicate headers")
    if not required.issubset(reader.fieldnames or []):
        raise ConnectorError("CSV does not match the official CanadaBuys tender-notice schema")
    rows, total = [], 0
    for item in reader:
        if None in item or any(value is None for value in item.values()):
            raise ConnectorError("CanadaBuys CSV row width does not match its header")
        total += 1
        if total > 20000:
            raise ConnectorError("CanadaBuys snapshot exceeds 20,000 rows; use a smaller official export")
        if len(rows) >= limit:
            continue
        if not item.get("referenceNumber-numeroReference"):
            raise ConnectorError("CanadaBuys notice is missing its reference number")
        raw_pub = (item.get("publicationDate-datePublication") or "").strip()
        publication = _date(raw_pub, "notice publication date") if raw_pub else None
        rows.append({"record_type": "procurement_tender_notice", "date": publication,
                     "event_time": (publication + "T00:00:00Z") if publication else None, "available_at": None,
                     "reference_number": item["referenceNumber-numeroReference"],
                     "title": item["title-titre-eng"], "title_fr": item.get("title-titre-fra"),
                     "publication_date": publication, "amendment_number": item.get("amendmentNumber-numeroModification"),
                     "provider_closing_time": item.get("tenderClosingDate-appelOffresDateCloture"),
                     "status": item.get("tenderStatus-appelOffresStatut-eng"),
                     "source_fields": dict(item)})
    if not rows:
        raise ConnectorError("CanadaBuys export contains no tender notices")
    warnings = [] if total <= limit else ["Only the first requested number of provider-ordered rows were normalized; full downloaded CSV is retained."]
    return CANADABUYS[dataset], None, raw, rows, warnings


def fetch(source_id, params=None, credentials=None):
    params = {} if params is None else params
    if not isinstance(params, dict):
        raise ConnectorError("Source parameters must be an object")
    if source_id == "statcan":
        url, body, raw, rows, warnings = _statcan(params)
    elif source_id == "canadabuys":
        url, body, raw, rows, warnings = _canadabuys(params)
    else:
        raise ConnectorError("Unknown official public-data adapter")
    received = datetime.now(timezone.utc).isoformat()
    imported = params.get("mode") == "csv_import"
    for row in rows:
        row.update(source_id=source_id, retrieved_at=received, known_from=received)
    return {"source_id": source_id, "fetched_at": received, "records": rows, "raw": raw,
            "request": {"url": url, "method": "IMPORT" if imported else "POST" if body else "GET",
                        "params": {key: value for key, value in params.items() if key != "csv_text"}, "body": body},
            "warnings": warnings + ["Provider dates/local release clocks do not establish a timezone-bearing publication instant or historical vintage. Current snapshots are known from retrieval."],
            "provenance": {"schema_validated": True, "provider_download_verified": not imported,
                           "module_hashes": {"free_public_data.py": hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}}}
