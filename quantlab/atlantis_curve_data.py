"""Bounded public CAD CORRA model-curve download, separate from market quotes.

This adapter retains the provider's exported grid and declarations for local
personal research. Provider observations are not bundled or redistributed.
"""
from __future__ import annotations

from datetime import date, datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import re

from .resources import bundle_root
from .connectors import ConnectorError, _request
from .store import utcnow

SOURCE_ID = "atlantis_cad_ois"
SOURCE_IDS = frozenset({SOURCE_ID})
URL = "https://atlantisdatasolutions.com/v1/swap-curves"
PAGE = "https://atlantisdatasolutions.com/swap-curves"
DOCS = "https://atlantisdatasolutions.com/api"
TERMS = "https://atlantisdatasolutions.com/terms-of-service"
CURVE_ID = "ATLANTIS.CAD.CORRA"
QUALITY_SCOPE = "vendor_derived_discount_curve"
MAX_BYTES = 1024 * 1024
GRID = (("3M", .25), ("6M", .5), *((str(i)+"Y", float(i)) for i in range(1, 31)))
_SOURCE_HASH = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
_MANIFEST_PATH = bundle_root() / "data" / "atlantis_source.json"
_MANIFEST_HASH = hashlib.sha256(_MANIFEST_PATH.read_bytes()).hexdigest()


def _day(value, label):
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        raise ValueError(label + " must be YYYY-MM-DD")
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise ValueError("Invalid " + label) from None


def _instant(value):
    if not isinstance(value, str):
        raise ValueError("fetched_at requires a timezone-bearing ISO instant")
    try:
        result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise ValueError("Invalid fetched_at") from None
    if result.tzinfo is None:
        raise ValueError("fetched_at requires a timezone")
    return result.astimezone(timezone.utc)


def _number(value, label):
    if type(value) not in (int, float) or not math.isfinite(value):
        raise ValueError(label + " must be finite numeric data")
    return value


def _pairs(values):
    result = {}
    for name, value in values:
        if name in result:
            raise ValueError("Duplicate Atlantis JSON key")
        result[name] = value
    return result


def normalize(raw_text, *, fetched_at, request, evaluation_date=None):
    """Retain all 32 documented export coordinates, without invented dates.

    The provider's declared underlying range is retained as metadata only. The
    exported grid spans .25 through 30 ACT/365F years; queries must use that grid.
    No native fit knots, collateral convention or original publication is inferred.
    """
    instant = _instant(fetched_at)
    if not isinstance(raw_text, str) or len(raw_text.encode("utf-8")) > MAX_BYTES:
        raise ValueError("Atlantis CAD response must be bounded original JSON text")
    try:
        body = json.loads(raw_text.lstrip("\ufeff"), object_pairs_hook=_pairs,
                          parse_constant=lambda value: (_ for _ in ()).throw(ValueError("Non-finite Atlantis JSON")))
    except (json.JSONDecodeError, TypeError):
        raise ValueError("Malformed Atlantis CAD JSON") from None
    if not isinstance(body, dict):
        raise ValueError("Atlantis CAD response must be an object")
    required = {"benchmark_limitation", "convention", "currency", "curve", "curve_source", "date",
                "min_years", "max_years", "method", "points", "publication", "source", "status",
                "terms", "type", "unit", "url", "version"}
    if not required <= set(body):
        raise ValueError("Atlantis CAD response is missing required metadata")
    exact = {"currency":"CAD", "curve":"CAD-CORRA", "status":"available",
             "type":"discount", "unit":"discount_factor",
             "convention":"ACT/365F discount factor", "version":"ois-discount-v2-cad-dated",
             "source":"Atlantis Data Solutions", "url":PAGE}
    for name, expected in exact.items():
        if body.get(name) != expected:
            raise ValueError("Atlantis CAD " + name + " identity mismatch")
    curve_date = _day(body.get("date"), "Atlantis curve date")
    if curve_date > instant.date():
        raise ValueError("Atlantis curve date is after its actual receipt")
    if evaluation_date is not None and _day(evaluation_date, "requested date") != curve_date:
        raise ValueError("Atlantis response does not match the exact requested date")
    if body.get("publication") is not None:
        raise ValueError("Unexpected Atlantis publication schema; original availability is not verified")
    if body.get("benchmark_limitation") is not None:
        raise ValueError("Atlantis CAD response declares a benchmark limitation")
    method = body.get("method")
    terms = body.get("terms")
    if not isinstance(method, str) or not method.strip() or len(method) > 4096:
        raise ValueError("Atlantis source method declaration is required")
    if not isinstance(terms, str) or not terms.strip() or len(terms) > 4096:
        raise ValueError("Atlantis source terms declaration is required")
    identity = body.get("curve_source")
    if not isinstance(identity, dict) or set(identity) != {"object", "sha256"}:
        raise ValueError("Atlantis underlying source identity is required")
    sha = identity["sha256"]
    if not isinstance(sha, str) or not re.fullmatch(r"[0-9a-f]{64}", sha):
        raise ValueError("Invalid Atlantis underlying source hash")
    expected_object = "research/swap_trade_curves/v1/days/" + curve_date.isoformat() + "/" + sha + ".json.gz"
    if identity["object"] != expected_object:
        raise ValueError("Atlantis underlying source date or hash conflicts with its object")
    lower = _number(body.get("min_years"), "provider minimum years")
    upper = _number(body.get("max_years"), "provider maximum years")
    if not 0 < lower <= .25 or not 30 <= upper <= 200:
        raise ValueError("Atlantis underlying supported range does not contain the exported grid")
    points = body.get("points")
    if not isinstance(points, list) or len(points) != len(GRID):
        raise ValueError("Atlantis CAD requires its complete 32-point export grid")
    if (not isinstance(request, dict) or request.get("url") != URL
            or request.get("method") != "GET" or request.get("body") is not None):
        raise ValueError("Atlantis request must use the fixed public source URL")
    query = request.get("params", {})
    if not isinstance(query, dict) or set(query)-{"view", "currency", "type", "date"}:
        raise ValueError("Unexpected Atlantis request controls")
    if any(query.get(name) != value for name, value in (("view","rates"),("currency","CAD"),("type","discount"))):
        raise ValueError("Atlantis request must identify the CAD discount export")
    if query.get("date") is not None and _day(query["date"], "request date") != curve_date:
        raise ValueError("Atlantis returned another requested observation date")
    records = []
    for point, (tenor, years) in zip(points, GRID):
        if not isinstance(point, dict) or set(point) != {"tenor", "value", "years"}:
            raise ValueError("Unexpected Atlantis export point schema")
        horizon = _number(point["years"], "export year coordinate")
        if point["tenor"] != tenor or horizon != years:
            raise ValueError("Atlantis export tenor order or coordinate is incomplete or inconsistent")
        discount = _number(point["value"], "discount factor")
        if not 0 < discount < 1e100:
            raise ValueError("Atlantis discount factors must be positive and bounded")
        records.append({"record_type":"curve_node", "source_id":SOURCE_ID, "source_reference":URL,
            "currency":"CAD", "index":"CAD-CORRA", "curve_id":CURVE_ID, "curve_role":"discount",
            "curve_date":curve_date.isoformat(), "source_curve_timestamp":None, "source_curve_timezone":None,
            "source_publication_time":None, "node_date":None, "source_tenor":tenor,
            "node_time_years":horizon, "native_time_basis":"ACT/365F", "discount_factor":discount,
            "zero_rate":None, "rate_compounding":None, "quality_scope":QUALITY_SCOPE,
            "source_precision":{"discount_factor_text":str(point["value"])},
            "event_time":curve_date.isoformat(), "available_at":fetched_at, "retrieved_at":fetched_at})
    raw_hash = hashlib.sha256(raw_text.encode("utf-8")).hexdigest()
    return {"source_id":SOURCE_ID, "records":records, "raw":raw_text, "request":request, "fetched_at":fetched_at,
        "provenance":{"provider":"Atlantis Data Solutions", "currency":"CAD", "index":"CAD-CORRA",
            "curve_id":CURVE_ID, "curve_role":"discount", "curve_date":curve_date.isoformat(),
            "source_family":"vendor_derived_overnight_discount_curve", "quality_scope":QUALITY_SCOPE,
            "source_methodology":PAGE, "source_method":method, "source_version":body["version"],
            "underlying_curve_source":identity, "underlying_source_hash_verified":False,
            "original_json_sha256":raw_hash, "source_publication_time":None,
            "original_publication_vintage_verified":False,
            "availability_basis":"actual completed snapshot receipt; original publication is unknown",
            "provider_declared_underlying_range":{"min_years":lower,"max_years":upper},
            "exported_grid_range":{"min_years":.25,"max_years":30,"points":len(records)},
            "native_time_basis":"ACT/365F", "native_interpolation":"explicit log-linear discount factors over exported grid",
            "collateral_currency":"not separately encoded; no collateral convention is certified",
            "terms_url":TERMS, "source_response_terms":terms,
            "rights_scope":"Local personal research using the public no-key endpoint. Provider attribution and response terms are retained; no commercial redistribution licence is asserted.",
            "module_hashes":{"atlantis_curve_data.py":_SOURCE_HASH,"atlantis_source.json":_MANIFEST_HASH}},
        "warnings":[
            "Source: Atlantis Data Solutions. Vendor-modelled CORRA OIS discounts; not independently observed executable par quotes or market-fit approval.",
            "All 32 exported coordinates are preserved. The underlying curve's wider range is metadata, not permission to extrapolate beyond received nodes.",
            "The date is an observation label. Original publication time is unknown; actual receipt governs information availability.",
            "Collateral conventions and underlying transaction reconstruction are not independently verified.",
            "Personal research source. Keep downloaded observations local; attribution and the provider response terms are retained."]}


def fetch(source_id=SOURCE_ID, params=None, credentials=None):
    if source_id != SOURCE_ID:
        raise ValueError("Unknown Atlantis curve source")
    params = {} if params is None else params
    credentials = {} if credentials is None else credentials
    if not isinstance(params, dict) or set(params)-{"date", "currency"}:
        raise ValueError("Atlantis CAD controls: optional date and currency=CAD")
    if params.get("currency", "CAD") != "CAD":
        raise ValueError("This verified Atlantis source supports CAD CORRA only")
    if not isinstance(credentials, dict) or credentials:
        raise ValueError("The verified public Atlantis endpoint requires no credentials")
    query = {"view":"rates", "currency":"CAD", "type":"discount"}
    if params.get("date") is not None:
        query["date"] = _day(params["date"], "requested date").isoformat()
    started_at = utcnow()
    raw = _request(URL, query, text=True, retry_429=False)
    completed_at = utcnow()
    result = normalize(raw, fetched_at=completed_at, request={"url":URL, "params":query, "method":"GET", "body":None},
                       evaluation_date=query.get("date"))
    result["provenance"].update(request_started_at=started_at, snapshot_completed_at=completed_at)
    return result
