"""Typed SEC companyfacts observations with explicit filing-revision identity.

This is a filing-fact ledger. It does not silently turn a cumulative fiscal YTD
disclosure into a quarter, or a filing day into an intraday publication timestamp.
"""
from __future__ import annotations

from datetime import date
import hashlib
import json
import math
import re

from .connectors import ConnectorError, _request, _utc

SOURCE = "sec_companyfacts"
MAX_RECORDS = 10000
ALLOWED = {"cik", "taxonomy", "concept", "unit", "start", "end", "filed_start", "filed_end", "limit"}


def _day(value, label, optional=False):
    if value is None and optional:
        return None
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        raise ConnectorError(label + " must be an ISO calendar date YYYY-MM-DD")
    try:
        date.fromisoformat(value)
    except ValueError:
        raise ConnectorError(label + " is not a valid calendar date") from None
    return value


def _identifier(value, pattern, label):
    if not isinstance(value, str) or not re.fullmatch(pattern, value):
        raise ConnectorError("Invalid " + label)
    return value


def _hash(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def _controls(params):
    if not isinstance(params, dict) or set(params)-ALLOWED:
        raise ConnectorError("Companyfacts parameters must be an object containing only " + ", ".join(sorted(ALLOWED)))
    cik = _identifier(str(params.get("cik", "0000320193")), r"[0-9]{1,10}", "CIK").zfill(10)
    taxonomy = _identifier(params.get("taxonomy", "us-gaap"), r"[A-Za-z][A-Za-z0-9_-]{0,63}", "taxonomy")
    concept = _identifier(params.get("concept", "Assets"), r"[A-Za-z_][A-Za-z0-9_.-]{0,255}", "concept")
    unit = params.get("unit")
    if unit is not None and (not isinstance(unit, str) or not 1 <= len(unit) <= 100 or any(ord(c)<32 for c in unit)):
        raise ConnectorError("unit must be a nonempty XBRL unit label of at most 100 characters")
    for field in ("start", "end", "filed_start", "filed_end"):
        if field in params:
            _day(params[field], field)
    if params.get("start", "0000") > params.get("end", "9999") or params.get("filed_start", "0000") > params.get("filed_end", "9999"):
        raise ConnectorError("Date filter start must not exceed end")
    limit = params.get("limit", MAX_RECORDS)
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= MAX_RECORDS:
        raise ConnectorError("limit must be an integer from 1 to 10000")
    return cik,taxonomy,concept,unit,limit


def normalize_companyfacts(raw, params=None, *, fetched_at=None):
    """Pure normalizer for replaying immutable response bodies without a request."""
    params = {} if params is None else params
    cik,taxonomy,concept,unit_filter,limit = _controls(params)
    if not isinstance(raw, dict) or not isinstance(raw.get("facts"), dict):
        raise ConnectorError("SEC response does not contain a companyfacts object")
    provider_cik = raw.get("cik")
    if provider_cik is None or not re.fullmatch(r"[0-9]{1,10}",str(provider_cik)) or str(provider_cik).zfill(10) != cik:
        raise ConnectorError("SEC companyfacts CIK does not match the requested issuer")
    tax = raw["facts"].get(taxonomy)
    node = tax.get(concept) if isinstance(tax, dict) else None
    if not isinstance(node,dict) or not isinstance(node.get("units"),dict):
        raise ConnectorError("Requested taxonomy/concept is absent; choose an exact reported XBRL tag")
    units = node["units"]
    if unit_filter is not None and unit_filter not in units:
        raise ConnectorError("Requested XBRL unit is absent for this concept")
    fetched_at = fetched_at or _utc()
    rows, seen, skipped = [], set(), 0
    duplicates = 0
    for unit, facts in units.items():
        if unit_filter is not None and unit != unit_filter:
            continue
        if not isinstance(unit,str) or not isinstance(facts,list):
            raise ConnectorError("SEC companyfacts units do not match the expected schema")
        for fact in facts:
            if not isinstance(fact,dict):
                skipped += 1; continue
            value = fact.get("val")
            if isinstance(value,bool) or not isinstance(value,(int,float)) or (isinstance(value,float) and not math.isfinite(value)):
                skipped += 1; continue
            try:
                period_end = _day(fact.get("end"),"fact end")
                period_start = _day(fact.get("start"),"fact start",optional=True)
                filed = _day(fact.get("filed"),"fact filed",optional=True)
                accession = _identifier(fact.get("accn"),r"[0-9]{10}-[0-9]{2}-[0-9]{6}","filing accession")
                if period_start is not None and period_start > period_end:
                    raise ConnectorError("Reversed fact period")
                if fact.get("fy") is not None and (isinstance(fact["fy"],bool) or not isinstance(fact["fy"],int)):
                    raise ConnectorError("Fiscal year must be an integer")
                for field in ("fp","form","frame"):
                    if fact.get(field) is not None and not isinstance(fact[field],str):
                        raise ConnectorError("Fiscal/form/frame metadata must be text")
            except ConnectorError:
                skipped += 1; continue
            if not params.get("start", "0000") <= period_end <= params.get("end", "9999"):
                continue
            if ("filed_start" in params or "filed_end" in params) and (filed is None or not params.get("filed_start","0000") <= filed <= params.get("filed_end","9999")):
                continue
            identity = {"cik":cik,"taxonomy":taxonomy,"concept":concept,"unit":unit,"fact":fact}
            record_id = "secxbrl:" + _hash(identity)
            if record_id in seen:
                duplicates += 1; continue
            seen.add(record_id)
            group = {"cik":cik,"taxonomy":taxonomy,"concept":concept,"unit":unit,"start":period_start,"end":period_end}
            duration = (date.fromisoformat(period_end)-date.fromisoformat(period_start)).days+1 if period_start else None
            row = {
                "source_id":SOURCE,"record_id":record_id,"revision_group":"secxbrl-period:"+_hash(group),
                "entity_id":"SEC:CIK:"+cik,"cik":cik,"issuer":raw.get("entityName"),
                # series separates units and start dates so overlapping annual,
                # quarterly and cumulative YTD disclosures never become aliases.
                "series":"SEC:"+cik+":"+taxonomy+":"+concept+":"+unit+":"+(period_start or "instant"),
                "taxonomy":taxonomy,"concept":concept,"label":node.get("label"),"unit":unit,
                "period_start":period_start,"period_end":period_end,"start":period_start,"end":period_end,
                "period_kind":"duration" if period_start else "instant","duration_days":duration,
                "fy":fact.get("fy"),"fp":fact.get("fp"),"form":fact.get("form"),
                "filed":filed,"filing_date":filed,"accn":accession,"accession":accession,
                "filing_id":"SEC:"+cik+":"+accession,"frame":fact.get("frame"),"value":value,
                "is_amendment":str(fact.get("form","")).endswith("/A"),
                "revision_status":"Reported observation; restatement or replacement is not inferred",
                "dimensions":{},"dimension_scope":"SEC standardized whole-entity facts; segment dimensions unavailable",
                "event_time":period_end,"event_time_precision":"date","available_at":None,
                "availability_basis":"Companyfacts supplies filing day only; verified publication timestamp unknown",
                "retrieved_at":fetched_at,"fetched_at":fetched_at,
            }
            rows.append(row)
    rows.sort(key=lambda r:(r["period_end"],r["period_start"] or "",r["unit"],r["filed"] or "",r["accn"],r["record_id"]))
    if len(rows)>limit:
        raise ConnectorError("Selected companyfacts exceed limit; narrow unit, period or filing-day filters to preserve complete revision groups")
    warnings = [
        "Filing day is not an intraday acceptance/publication timestamp. available_at remains unknown; generic point-in-time queries exclude these facts.",
        "Each accession and reported period/unit is preserved. Repeated comparatives, amendments and restatements are not silently merged or classified.",
        "Companyfacts covers standardized whole-entity facts; custom concepts and segment dimensions are outside this API's scope.",
        "Duration values can be annual, quarterly or cumulative YTD. fp/fy describe filing context and are not sufficient to infer standalone quarters or TTM.",
    ]
    if skipped: warnings.append(str(skipped)+" malformed/non-numeric facts were excluded; original response retained.")
    if duplicates: warnings.append(str(duplicates)+" exact duplicate source facts were deduplicated by immutable record identity.")
    return rows,warnings,{"cik":cik,"taxonomy":taxonomy,"concept":concept,"reported_units":sorted({r["unit"] for r in rows}),"excluded_invalid_facts":skipped,"exact_duplicates":duplicates}


def companyfacts(params=None, credentials=None):
    params = {} if params is None else params
    credentials = {} if credentials is None else credentials
    cik,taxonomy,concept,unit,limit = _controls(params)
    if not isinstance(credentials,dict) or set(credentials)-{"user_agent"}:
        raise ConnectorError("SEC companyfacts credentials contain only user_agent; no API key is required")
    identity = credentials.get("user_agent")
    if not isinstance(identity,str) or not 5 <= len(identity) <= 4096 or any(ord(c)<32 for c in identity) or not re.search(r"[^\s@]+@[^\s@]+\.[^\s@]+",identity):
        raise ConnectorError("Set up SEC: identifying User-Agent with your name/organization and contact email is required")
    url = "https://data.sec.gov/api/xbrl/companyfacts/CIK"+cik+".json"
    raw_text = _request(url, headers={"User-Agent":identity}, text=True)
    try:
        raw = json.loads(raw_text.lstrip("\ufeff"))
    except (TypeError,AttributeError,ValueError):
        raise ConnectorError("SEC returned malformed companyfacts JSON") from None
    fetched_at = _utc()
    rows,warnings,details = normalize_companyfacts(raw,params,fetched_at=fetched_at)
    if not rows:
        raise ConnectorError("SEC returned no matching numeric observations; adjust the exact concept/unit/date filters")
    return {"source_id":SOURCE,"fetched_at":fetched_at,"records":rows,"raw":raw_text,"warnings":warnings,
            "request":{"url":url,"method":"GET","params":dict(params),"header_names":["User-Agent"],"identity":"Configured locally; omitted from snapshot metadata"},
            "provenance":{**details,"endpoint":"SEC companyfacts","units":"Unconverted source XBRL units; no currency or share scaling",
                          "revision_policy":"Separate immutable records per accession, period, unit and source fact; exact duplicate payloads only are deduplicated",
                          "publication_timing":"Unknown; filed is a calendar-day label, not available_at",
                          "coverage":"Standardized whole-entity facts only","duration_derivations":False}}


def fetch(source_id=SOURCE, params=None, credentials=None):
    if source_id != SOURCE:
        raise ConnectorError("Unknown fundamentals source")
    return companyfacts(params,credentials)


def filing_day_view(records, *, filed_before):
    """Explicit day-level revision view, not an intraday point-in-time dataset.

    Choose latest filing day strictly before the cutoff date for each exact
    concept/unit/start/end group. Same-day competing filings fail closed because
    companyfacts has no ordering timestamp. Input records are never modified.
    """
    cutoff = _day(filed_before,"filed_before")
    if not isinstance(records,list) or any(not isinstance(r,dict) for r in records):
        raise ConnectorError("records must be an array of normalized fundamentals")
    chosen = {}
    for record in records:
        if record.get("source_id") != SOURCE or not record.get("revision_group") or not record.get("record_id"):
            raise ConnectorError("filing_day_view requires normalized SEC companyfacts records")
        filed = _day(record.get("filed"),"filed",optional=True)
        if filed is None or filed >= cutoff:
            continue
        key = record["revision_group"]
        previous = chosen.get(key)
        if previous is None or filed > previous[0]["filed"]:
            chosen[key] = [record]
        elif filed == previous[0]["filed"] and record["record_id"] not in {r["record_id"] for r in previous}:
            previous.append(record)
    if any(len(rows)>1 for rows in chosen.values()):
        # Earlier ambiguous dates do not matter when a later unique revision
        # exists. Only the actually selected latest filing day must be ordered.
        raise ConnectorError("Ambiguous same-day filing revisions; resolve by verified accession acceptance timestamps")
    return [dict(chosen[k][0]) for k in sorted(chosen)]
