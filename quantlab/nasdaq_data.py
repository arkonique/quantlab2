"""Bounded Nasdaq Data Link table queries with explicit product filters."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re

from .connectors import ConnectorError, _limit, _request, _scrub


def fetch(source_id, params=None, credentials=None):
    params, credentials = params or {}, credentials or {}
    if source_id != "nasdaq_data_link" or params.get("mode") != "table" or set(params) - {"mode", "table", "filters", "columns", "cursor_id", "limit"}:
        raise ConnectorError("Nasdaq table mode accepts table, filters, columns, cursor_id and limit")
    key = credentials.get("api_key")
    if set(credentials) != {"api_key"} or not isinstance(key, str) or not 3 <= len(key) <= 4096 or any(ord(c) < 33 or ord(c) > 126 for c in key):
        raise ConnectorError("Set up your Nasdaq Data Link API key")
    table = params.get("table")
    if not isinstance(table, str) or len(table) > 120 or not re.fullmatch(r"[A-Za-z0-9_]+/[A-Za-z0-9_]+", table):
        raise ConnectorError("Specify a Nasdaq table as DATABASE/TABLE")
    query = {"api_key": key, "qopts.per_page": _limit(params, 100, 1000)}
    filters = params.get("filters", {})
    if not isinstance(filters, dict) or len(filters) > 20:
        raise ConnectorError("Nasdaq filters must be an object with at most 20 field filters")
    for field, value in filters.items():
        if not isinstance(field, str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,79}(?:\.(?:gte|lte|gt|lt|eq|ne))?", field) or field == "api_key":
            raise ConnectorError("Invalid Nasdaq table filter name")
        values = value if isinstance(value, list) else [value]
        if not 1 <= len(values) <= 20 or any(type(v) not in {str, int, float} or len(str(v)) > 200 for v in values):
            raise ConnectorError("Nasdaq filter values must be short scalar values or lists")
        try:
            json.dumps(values, allow_nan=False)
        except (TypeError, ValueError, OverflowError):
            raise ConnectorError("Nasdaq filter values must be finite") from None
        query[field] = ",".join(str(v) for v in values)
    columns = params.get("columns")
    if columns is not None:
        if not isinstance(columns, list) or not 1 <= len(columns) <= 100 or any(not isinstance(c, str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,79}", c) for c in columns) or len(set(columns)) != len(columns):
            raise ConnectorError("Select distinct Nasdaq table column names")
        query["qopts.columns"] = ",".join(columns)
    if "cursor_id" in params:
        cursor = params["cursor_id"]
        if not isinstance(cursor, str) or not re.fullmatch(r"[A-Za-z0-9_.:-]{1,2000}", cursor):
            raise ConnectorError("Invalid Nasdaq pagination cursor")
        query["qopts.cursor_id"] = cursor
    url = "https://data.nasdaq.com/api/v3/datatables/" + table + ".json"
    raw = _request(url, query, retry_429=False)
    block = raw.get("datatable") if isinstance(raw, dict) else None
    if not isinstance(block, dict) or not isinstance(block.get("columns"), list) or not isinstance(block.get("data"), list):
        raise ConnectorError("Nasdaq returned an invalid table schema")
    names = [c.get("name") if isinstance(c, dict) else None for c in block["columns"]]
    if not 1 <= len(names) <= 500 or any(not isinstance(c, str) or not c or len(c) > 200 for c in names) or len(set(names)) != len(names):
        raise ConnectorError("Nasdaq column names are invalid or duplicated")
    if len(block["data"]) > query["qopts.per_page"]:
        raise ConnectorError("Nasdaq returned more rows than requested")
    stamp = datetime.now(timezone.utc).isoformat()
    rows = []
    for values in block["data"]:
        if not isinstance(values, list) or len(values) != len(names):
            raise ConnectorError("Nasdaq row width does not match its columns")
        row = dict(zip(names, values))
        rows.append({**row, "event_time": row.get("date"), "available_at": None,
                     "source_id": source_id, "retrieved_at": stamp, "known_from": stamp})
    meta = raw.get("meta", {})
    if not isinstance(meta, dict):
        raise ConnectorError("Nasdaq pagination metadata is invalid")
    cursor = meta.get("next_cursor_id")
    if cursor is not None and (not isinstance(cursor, str) or len(cursor) > 2000):
        raise ConnectorError("Nasdaq returned invalid pagination metadata")
    return {"source_id": source_id, "fetched_at": stamp, "records": _scrub(rows, credentials), "raw": _scrub(raw, credentials),
        "request": {"url": url, "params": _scrub(query, credentials), "method": "GET"},
        "warnings": ["A free account/key does not provide every dataset or full premium history. The catalog sample is a limited dated sample.",
                     "Observation dates and last-updated fields are not verified historical publication times."] +
                    (["More table rows exist; use the returned cursor_id to request the next page."] if cursor else []),
        "provenance": {"table": table, "column_schema": block["columns"], "next_cursor_id": cursor,
                       "page_complete": cursor is None, "provider_origin_verified": True,
                       "module_hashes": {"nasdaq_data.py": hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}}}
