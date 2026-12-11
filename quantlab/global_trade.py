"""Bounded official UN Comtrade previews, registered data and release evidence."""
from datetime import date, datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import re

from .agricultural_trade import _integer
from .connectors import ConnectorError, _request, _scrub


SOURCE_IDS = frozenset({"un_comtrade"})
BASE = "https://comtradeapi.un.org"
CLASSIFICATIONS = {"C": {"HS", "H0", "H1", "H2", "H3", "H4", "H5", "H6", "S1", "S2", "S3", "S4", "BE", "BE5"},
                   "S": {"EB", "EB02", "EB10", "EBS"}}
FLOWS = {"M", "X", "RX", "RM", "MIP", "XIP", "MOP", "XOP", "MIF", "XIF", "DX", "FM"}
REFERENCES = {"reporters": "Reporters.json", "units": "QuantityUnits.json"}


def _choice(value, allowed, label):
    if not isinstance(value, str) or value not in allowed:
        raise ConnectorError("Unsupported " + label)
    return value


def _finite(value):
    try:
        valid = type(value) in {int, float} and math.isfinite(value)
    except OverflowError:
        valid = False
    if not valid:
        raise ConnectorError("Comtrade returned an invalid numeric measurement")


def _period(value, frequency):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}" if frequency == "A" else r"[0-9]{6}", value):
        raise ConnectorError("Comtrade period must be YYYY for annual or YYYYMM for monthly")
    try:
        date(int(value[:4]), 1 if frequency == "A" else int(value[4:]), 1)
    except ValueError:
        raise ConnectorError("Comtrade period is invalid") from None
    return value


def _query(params, mode):
    common = {"mode", "limit", "type", "frequency", "classification", "reporter_code", "period"}
    if mode == "reference":
        if set(params) - {"mode", "resource", "limit", "offset"}:
            raise ConnectorError("Comtrade reference accepts resource, offset and limit only")
        resource = _choice(params.get("resource"), REFERENCES, "Comtrade reference resource")
        return "/files/v1/app/reference/" + REFERENCES[resource], {}, resource
    if set(params) - (common | ({"partner_code", "commodity_code", "flow"} if mode in {"preview", "data"} else set())):
        raise ConnectorError("Unsupported fields for this Comtrade mode")
    trade_type = _choice(params.get("type", "C"), CLASSIFICATIONS, "Comtrade type")
    frequency = _choice(params.get("frequency", "A"), {"A", "M"}, "Comtrade frequency")
    classification = _choice(params.get("classification", "HS" if trade_type == "C" else "EB"), CLASSIFICATIONS[trade_type], "Comtrade classification")
    query = {"reporterCode": _integer(params.get("reporter_code"), "reporter_code", 1, 999),
             "period": _period(params.get("period"), frequency)}
    if mode in {"preview", "data"}:
        query["partnerCode"] = _integer(params.get("partner_code", 0), "partner_code", 0, 999)
        code = params.get("commodity_code", "TOTAL")
        if not isinstance(code, str) or not re.fullmatch(r"TOTAL|[A-Z0-9][A-Z0-9.]{0,11}", code):
            raise ConnectorError("Use one literal Comtrade commodity/category code")
        query["cmdCode"] = code
        query["flowCode"] = _choice(params.get("flow", "M"), FLOWS, "Comtrade flow")
        query["maxRecords"] = _integer(params.get("limit", 100), "limit", 1, 500 if mode == "preview" else 10000)
        query["format"] = "JSON"
        prefix = "/public/v1/preview" if mode == "preview" else "/data/v1/get"
    else:
        prefix = "/public/v1/" + ("getDA" if mode == "availability" else "getMetadata")
    return f"{prefix}/{trade_type}/{frequency}/{classification}", query, (trade_type, frequency, classification)


def _row(row, mode, query, identity):
    if not isinstance(row, dict) or not row or len(row) > 150:
        raise ConnectorError("Comtrade returned an invalid record object")
    try:
        json.dumps(row, allow_nan=False)
    except (TypeError, ValueError, OverflowError, RecursionError):
        raise ConnectorError("Comtrade returned non-finite or invalid JSON") from None
    if mode == "reference":
        valid = (type(row.get("qtyCode")) is int and isinstance(row.get("qtyAbbr"), str)
                 and isinstance(row.get("qtyDescription"), str)) if identity == "units" else (
                     type(row.get("id")) in {str, int} and isinstance(row.get("text"), str))
        if not valid:
            raise ConnectorError("Comtrade reference record identity is invalid")
        return
    trade_type, frequency, classification = identity
    if (row.get("reporterCode") != query["reporterCode"] or type(row.get("reporterCode")) is not int
            or str(row.get("period")) != query["period"] or row.get("typeCode") != trade_type or row.get("freqCode") != frequency):
        raise ConnectorError("Comtrade returned a different reporter, period or trade type")
    # HS may resolve to the reporter's actual edition; preserve that edition, not a fabricated match.
    if mode != "metadata" and row.get("classificationSearchCode", row.get("classificationCode")) != classification:
        raise ConnectorError("Comtrade returned a different classification")
    if mode in {"preview", "data"}:
        if (row.get("partnerCode") != query["partnerCode"] or type(row.get("partnerCode")) is not int
                or row.get("flowCode") != query["flowCode"] or row.get("cmdCode") != query["cmdCode"]):
            raise ConnectorError("Comtrade returned a different partner, flow or commodity")
        for field in ("primaryValue", "fobvalue", "cifvalue", "qty", "altQty", "netWgt", "grossWgt"):
            if row.get(field) is not None:
                _finite(row[field])
        if "primaryValue" not in row:
            raise ConnectorError("Comtrade trade record lacks its value field")
    elif mode == "availability":
        if type(row.get("totalRecords")) is not int or row["totalRecords"] < 0:
            raise ConnectorError("Comtrade availability lacks its record count")
    elif not isinstance(row.get("notes"), list):
        raise ConnectorError("Comtrade metadata lacks its notes array")


def fetch(source_id, params=None, credentials=None):
    params = {} if params is None else params
    credentials = {} if credentials is None else credentials
    if source_id not in SOURCE_IDS or not isinstance(params, dict) or not isinstance(credentials, dict) or set(credentials) - {"api_key"}:
        raise ConnectorError("Choose UN Comtrade with object parameters and an optional api_key")
    mode = _choice(params.get("mode", "preview"), {"preview", "data", "availability", "metadata", "reference"}, "Comtrade mode")
    key = credentials.get("api_key")
    if key is not None and (not isinstance(key, str) or not 3 <= len(key) <= 4096 or any(ord(c) < 33 or ord(c) > 126 for c in key)):
        raise ConnectorError("Configure your own UN Comtrade API subscription key")
    if mode == "data" and not key:
        raise ConnectorError("Comtrade data mode requires a free registered API subscription key; preview remains keyless")
    path, query, identity = _query(params, mode)
    limit = _integer(params.get("limit", 100), "limit", 1, 10000 if mode == "data" else 500)
    offset = _integer(params.get("offset", 0), "offset", 0, 100000) if mode == "reference" else 0
    headers = {"Ocp-Apim-Subscription-Key": key} if mode == "data" else {}
    try:
        raw = _request(BASE + path, query or None, headers=headers, retry_429=False)
    except ConnectorError as exc:
        if mode == "data" and any(code in str(exc) for code in ("HTTP 401", "HTTP 403")):
            raise ConnectorError(
                f"{exc}. Note: UN Comtrade free subscription keys can require periodic renewal at https://comtrade.un.org/en/api-portal (My Comtrade -> My API portal); verify or regenerate your key in Setup."
            ) from None
        raise
    if not isinstance(raw, dict) or raw.get("error") or not isinstance(raw.get("results" if mode == "reference" else "data"), list):
        raise ConnectorError("Comtrade returned an error or invalid response schema")
    records = raw["results" if mode == "reference" else "data"]
    if len(records) > (limit if mode in {"preview", "data"} else 10000):
        raise ConnectorError("Comtrade response exceeds the requested/local row bound")
    for row in records:
        _row(row, mode, query, identity)
    stamp = datetime.now(timezone.utc).isoformat()
    rows = [{**row, "record_type": "comtrade_" + mode, "source_id": source_id,
             "provider_row_index": index, "event_time": None, "available_at": None,
             "retrieved_at": stamp, "known_from": stamp}
            for index, row in enumerate(records[offset:offset + limit], offset)]
    capped = mode in {"preview", "data"} and len(records) == limit
    return {"source_id": source_id, "fetched_at": stamp, "records": _scrub(rows, credentials), "raw": _scrub(raw, credentials),
            "request": {"url": BASE + path, "method": "GET", "params": query},
            "warnings": ["This is a bounded current trade-data query, not a complete reporter/product history or historical vintage archive.",
                         "Annual/monthly periods are reporting labels. Dataset release metadata is retained separately; no first-release clock is assigned to revised trade rows.",
                         "Reported US-dollar values, quantity unit codes and estimation/aggregation flags stay unchanged. Zero/missing quantities do not establish zero trade or a valid unit price.",
                         "Reporter/partner trade aggregates are not individual vessel cargo manifests. Comtrade attribution and usage terms apply."],
            "provenance": {"schema_validated": True, "validated_empty_response": not records, "provider_origin_verified": True,
                           "mode": mode, "attribution": "United Nations Statistics Division, UN Comtrade",
                           "publication_clock": "unknown for current trade row; dataset-level dates retained without timezone invention",
                           "selection": {"provider_rows": len(records), "returned_rows": len(rows), "offset": offset, "limit": limit,
                                         "cap_reached": capped, "complete_result_verified": False,
                                         "local_selection": mode not in {"preview", "data"},
                                         "next_offset": offset + limit if mode == "reference" and offset + limit < len(records) else None},
                           "module_hashes": {name: hashlib.sha256(Path(__file__).with_name(name).read_bytes()).hexdigest()
                                             for name in ("global_trade.py", "agricultural_trade.py")}}}
