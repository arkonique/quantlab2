"""Optional, bounded Sharadar table queries using the user's own entitlement.

No demonstration credentials, automatic page traversal, bulk redirects, inferred
historical publication times, or ticker-to-permaticker joins are performed here.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote, quote_plus

from .resources import bundle_root
from . import connectors

_SOURCE_BYTES = Path(__file__).read_bytes()
_SOURCE_HASH = hashlib.sha256(_SOURCE_BYTES).hexdigest()
ROOT = bundle_root()
TABLES = {
    "sharadar_tickers": "tickers",
    "sharadar_actions": "actions",
    "sharadar_stocks": "stocks",
    "sharadar_funds": "funds",
}
PRICE_FIELDS = {"ticker", "date", "open", "high", "low", "close", "volume", "closeadj", "closeunadj", "lastupdated"}
ACTION_FIELDS = {"date", "ticker", "action", "name", "value", "contraticker", "contraname"}
MASTER_FIELDS = {"table", "permaticker", "ticker", "name", "isdelisted"}
MASTER_TABLES = {"fundamentals", "stocks", "funds", "insiders", "holdings_investor"}


class SharadarError(connectors.ConnectorError):
    """Safe error with optional redacted response evidence for the host."""
    def __init__(self, message, *, raw_response=None, request=None, fetched_at=None):
        super().__init__(message)
        self.raw_response = raw_response
        self.request = request
        self.fetched_at = fetched_at
        self.adapter_sha256 = _SOURCE_HASH


def definitions():
    return json.loads((ROOT / "data" / "sharadar_sources.json").read_text(encoding="utf-8"))


def _utc():
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _redact(value, key):
    variants = {key, quote(key, safe=""), quote_plus(key, safe=""), json.dumps(key, ensure_ascii=False)[1:-1], json.dumps(key, ensure_ascii=True)[1:-1]}
    if isinstance(value, str):
        for variant in sorted(variants, key=len, reverse=True):
            value = value.replace(variant, "[REDACTED]")
        return value
    if isinstance(value, list):
        return [_redact(v, key) for v in value]
    if isinstance(value, dict):
        return {_redact(str(k), key): _redact(v, key) for k, v in value.items()}
    return value


def _integer(value, label, low, high):
    if isinstance(value, bool) or not isinstance(value, (str, int)) or not re.fullmatch(r"0|[1-9][0-9]*", str(value)):
        raise SharadarError(f"{label} must be an integer between {low} and {high}")
    n = int(value)
    if not low <= n <= high:
        raise SharadarError(f"{label} must be an integer between {low} and {high}")
    return n


def _date(value, label):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        raise SharadarError(f"{label} must be YYYY-MM-DD")
    try:
        datetime.strptime(value, "%Y-%m-%d")
    except ValueError:
        raise SharadarError(f"Invalid {label}") from None
    return value


def _symbols(value, label):
    if not isinstance(value, str) or len(value) > 1000:
        raise SharadarError(f"{label} must contain at most 25 comma-separated provider symbols")
    symbols = value.split(",")
    if not 1 <= len(symbols) <= 25 or any(not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.^-]{0,49}", s) for s in symbols):
        raise SharadarError(f"Invalid {label}; use provider symbols, not a URL or an inferred historical alias")
    return value


def _query(table, params, key):
    if not isinstance(params, dict):
        raise SharadarError("Sharadar parameters must be an object")
    allowed = {"ticker", "from", "to", "limit", "skip", "sort"}
    if table == "tickers":
        allowed |= {"table", "permaticker"}
    if table in {"tickers", "stocks", "funds"}:
        allowed |= {"lastupdated", "lastupdated.gte", "lastupdated.gt", "lastupdated.lte", "lastupdated.lt"}
    if table == "actions":
        allowed |= {"action", "contraticker"}
    if set(params) - allowed:
        raise SharadarError("Unsupported Sharadar parameter; endpoint, keys, fields, bulk and format overrides are not accepted")
    q = {"format": "json", "limit": _integer(params.get("limit", 1000), "limit", 1, 10000), "skip": _integer(params.get("skip", 0), "skip", 0, 100000000)}
    if table != "tickers" and ("from" not in params or "to" not in params):
        raise SharadarError("Explicit from and to dates are required for Sharadar price/action queries")
    for field in ("from", "to", "lastupdated", "lastupdated.gte", "lastupdated.gt", "lastupdated.lte", "lastupdated.lt"):
        if field in params:
            q[field] = _date(params[field], field)
    if "from" in q and "to" in q and q["from"] > q["to"]:
        raise SharadarError("from must not be later than to")
    for field in ("ticker", "contraticker"):
        if field in params:
            q[field] = _symbols(params[field], field)
    if "permaticker" in params:
        q["permaticker"] = str(_integer(params["permaticker"], "permaticker", 1, 10**18-1))
    if "table" in params:
        if params["table"] not in MASTER_TABLES:
            raise SharadarError("Choose a documented Sharadar master table filter")
        q["table"] = params["table"]
    if "action" in params:
        if not isinstance(params["action"], str) or not re.fullmatch(r"[a-z][a-z0-9_]{0,49}", params["action"]):
            raise SharadarError("action must be a documented provider action code")
        q["action"] = params["action"]
    if "sort" in params:
        fields = MASTER_FIELDS | {"firstpricedate", "lastpricedate", "lastupdated", "category", "exchange"} if table == "tickers" else (ACTION_FIELDS if table == "actions" else PRICE_FIELDS)
        sort = params["sort"]
        if not isinstance(sort, str) or not re.fullmatch(r"[a-z]+\.(asc|desc)", sort) or sort.split(".")[0] not in fields:
            raise SharadarError("sort must be one documented field followed by .asc or .desc")
        q["sort"] = sort
    else:
        q["sort"] = "ticker.asc" if table == "tickers" else "date.asc"
    q["api_key"] = key
    return q


def _no_duplicate_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key")
        result[key] = value
    return result


def _parse_rows(raw):
    try:
        body = json.loads(raw.lstrip("\ufeff"), object_pairs_hook=_no_duplicate_keys, parse_constant=lambda _: (_ for _ in ()).throw(ValueError("nonfinite JSON")))
    except (ValueError, AttributeError, RecursionError):
        raise SharadarError("Sharadar returned invalid JSON; no rows were accepted") from None
    # The public docs specify format=json without a normative envelope schema.
    # Support only an object-row array or a data-array envelope; reject status,
    # entitlement and bulk descriptors instead of mistaking them for records.
    if isinstance(body, dict):
        if any(k in body for k in ("error", "errors", "message", "detail")) or not isinstance(body.get("data"), list):
            raise SharadarError("Sharadar returned a provider error or unsupported JSON envelope; check key, entitlement and query")
        rows = body["data"]
        envelope = {k: v for k, v in body.items() if k != "data"}
    elif isinstance(body, list):
        rows, envelope = body, {}
    else:
        raise SharadarError("Sharadar response must be a JSON object-row array or data-array envelope")
    if any(not isinstance(row, dict) for row in rows):
        raise SharadarError("Sharadar returned a non-object record; no rows were accepted")
    return rows, envelope


def _finite(value, label, *, nullable=False):
    if value is None and nullable:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise SharadarError(f"Sharadar {label} must be a finite JSON number")
    return value


def _normalize(table, row, source_id, received_at):
    required = MASTER_FIELDS if table == "tickers" else (ACTION_FIELDS if table == "actions" else PRICE_FIELDS)
    if not required <= row.keys():
        raise SharadarError("Sharadar row is missing required table fields; no partial rows were accepted")
    if not isinstance(row["ticker"], str) or not row["ticker"]:
        raise SharadarError("Sharadar row has no valid provider ticker")
    result = dict(row)
    # Retain original fields even if a future provider schema uses our metadata
    # names. Metadata below never substitutes for a vendor fact.
    result["provider_record"] = dict(row)
    instrument_id = None
    warnings = []
    if table == "tickers":
        if row["table"] not in MASTER_TABLES or row["isdelisted"] not in ("Y", "N"):
            raise SharadarError("Sharadar master table or delisted flag is not recognized")
        permanent = _integer(row["permaticker"], "provider permaticker", 1, 10**18-1)
        if row["table"] != "holdings_investor":
            instrument_id = f"sharadar:permaticker:{permanent}"
        # firstpricedate, lastpricedate and firstadded are NOT IPO/listing dates.
        event_time = None
    else:
        event_time = _date(row["date"], "provider date")
        if table == "actions":
            if not isinstance(row["action"], str) or not row["action"]:
                raise SharadarError("Sharadar action code is missing")
            _finite(row["value"], "action value", nullable=True)
        else:
            for field in ("open", "high", "low", "close", "volume", "closeadj", "closeunadj"):
                _finite(row[field], field)
            _date(row["lastupdated"], "provider lastupdated")
            if row["volume"] < 0 or any(row[k] < 0 for k in ("open", "high", "low", "close", "closeadj", "closeunadj")):
                raise SharadarError("Sharadar price/volume fields cannot be negative")
            if row["low"] > min(row["open"], row["close"]) or row["high"] < max(row["open"], row["close"]) or row["low"] > row["high"]:
                warnings.append("ohlc_inconsistent")
            if any(row[k] == 0 for k in ("open", "high", "low", "close")):
                warnings.append("zero_price_requires_review")
            result["price_adjustment"] = "provider_split_adjusted; cash dividends/spinoffs excluded from OHLCV"
    result.update({"source_id": source_id, "provider": "sharadar", "provider_table": table, "instrument_id": instrument_id,
                   "identity_status": "provider_permanent_id" if instrument_id else ("not_an_instrument" if table == "tickers" else "unresolved_requires_reviewed_master_mapping"),
                   "event_time": event_time, "available_at": None, "retrieved_at": received_at, "known_from": received_at, "quality_flags": warnings})
    return result


def fetch(source_id, params=None, credentials=None):
    if source_id not in TABLES:
        raise SharadarError("Unknown Sharadar source")
    if not isinstance(credentials, dict) or set(credentials) != {"api_key"}:
        raise SharadarError("Configure your own Sharadar API key in connection setup")
    key = credentials["api_key"]
    if not isinstance(key, str) or not 3 <= len(key) <= 4096 or any(ch.isspace() or ord(ch) < 32 for ch in key):
        raise SharadarError("Sharadar API key must be a nonempty token of 3 to 4096 characters")
    if key.lower() in {"demo", "test-api-key"}:
        raise SharadarError("Use your own Sharadar entitlement key, not a provider demonstration key")
    table = TABLES[source_id]
    try:
        q = _query(table, {} if params is None else params, key)
    except SharadarError as exc:
        raise SharadarError(_redact(str(exc), key)) from None
    url = "https://api.sharadar.com/v1.0/data/" + table
    requested_at = _utc()
    safe_request = {"url": url, "method": "GET", "params": _redact(q, key), "automatic_retries": 0, "automatic_pages": 0}
    raw = None
    try:
        # Existing transport pins a public DNS address, verifies TLS hostname,
        # disables redirects/proxies and bounds response size/time. One attempt.
        raw = connectors._request(url, q, text=True, retry_429=False)
        received_at = _utc()
        rows, envelope = _parse_rows(raw)
        if len(rows) > q["limit"]:
            raise SharadarError("Sharadar exceeded the requested row limit; no rows were silently discarded")
        normalized = [_normalize(table, row, source_id, received_at) for row in rows]
        for row in rows:
            if table != "tickers" and not q["from"] <= row["date"] <= q["to"]:
                raise SharadarError("Sharadar returned a row outside the explicit date window")
            if "ticker" in q and row["ticker"] not in q["ticker"].split(","):
                raise SharadarError("Sharadar returned a ticker outside the requested provider-symbol filter")
            if table == "tickers" and "permaticker" in q and str(row["permaticker"]) != q["permaticker"]:
                raise SharadarError("Sharadar returned a different permanent identifier than requested")
            if table == "tickers" and "table" in q and row["table"] != q["table"]:
                raise SharadarError("Sharadar returned a master row outside the requested table filter")
    except (connectors.ConnectorError, ValueError, TypeError, OverflowError, RecursionError) as exc:
        message = str(exc) if isinstance(exc, connectors.ConnectorError) else "Sharadar response failed validation; no rows were accepted"
        raise SharadarError(_redact(message, key), raw_response=_redact(raw, key) if isinstance(raw, str) else None, request=safe_request, fetched_at=_utc()) from None
    at_limit = len(rows) == q["limit"]
    query_exhausted = len(rows) < q["limit"]
    # Preserve any envelope metadata but do not trust undocumented total counts
    # or a provider completeness flag as evidence of complete historical scope.
    has_more_hint = any(bool(envelope.get(k)) for k in ("has_more", "hasMore", "next", "next_cursor", "next_page"))
    coverage = {"scope": "requested_query_page", "complete": False, "query_result_complete": q["skip"] == 0 and query_exhausted and not has_more_hint,
                "returned_records": len(rows), "limit": q["limit"], "skip": q["skip"], "limit_reached": at_limit,
                "possible_more_pages": at_limit or has_more_hint, "provider_metadata": _redact(envelope, key),
                "next_skip": q["skip"] + len(rows) if (at_limit or has_more_hint) and rows else None,
                "identity_join_performed": False, "historical_publication_verified": False, "terminal_outcomes_verified": False}
    warnings = ["Optional BYO licensed data. Only the configured subscription scope and permitted use apply.",
                "This is one bounded query page, not certification of complete US listing history or survivorship-free returns.",
                "Publication time is unknown. lastupdated, firstadded and price dates do not establish original historical knowledge.",
                "No ticker-to-permaticker identity join or historical alias reconstruction is performed. Actions and prices require reviewed master linkage.",
                "No terminal return/recovery is inferred from the final price, delisting action or counterparty."]
    if at_limit or has_more_hint:
        warnings.append("Query may be truncated: fetch the next explicit skip page or use a licensed full export. No hidden page requests were made.")
    if q["skip"]:
        warnings.append("Nonzero skip omits earlier rows. This response cannot represent the full query result.")
    if table in {"stocks", "funds"}:
        warnings.append("Provider OHLCV fields are split-adjusted. closeunadj and closeadj are distinct source fields; no silent total-return conversion is made.")
    return {"source_id": source_id, "request": safe_request, "fetched_at": received_at, "records": _redact(normalized, key), "raw": _redact(raw, key),
            "warnings": warnings, "coverage": coverage, "provenance": {"requested_at": requested_at, "received_at": received_at,
                "live_validated": False, "adapter_validation": "offline fixtures only; provider-key validation pending",
                "adapter_sha256": _SOURCE_HASH, "module_hashes": {"sharadar.py": _SOURCE_HASH}, "provider": "sharadar", "table": table}}
