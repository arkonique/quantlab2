"""Explicit Crucix public-dashboard JSON extraction, without executing its code."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re

from .connectors import ConnectorError, _request
from .store import canonical

URL = "https://www.crucix.live/"
MAX_BYTES = 2 * 1024 * 1024
INTERPRETATIONS = {"tSignals", "nukeSignals", "ideas", "ideasSource", "delta"}


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate public snapshot field")
        result[key] = value
    return result


def _extract(text):
    if not isinstance(text, str) or len(text.encode("utf-8")) > MAX_BYTES:
        raise ConnectorError("Crucix public dashboard exceeds its 2 MiB response bound")
    anchors = list(re.finditer(r"(?:^|\n)[ \t]*let D[ \t]*=[ \t]*", text))
    if len(anchors) != 1:
        raise ConnectorError("Crucix public dashboard no longer exposes the expected single JSON snapshot")
    decoder = json.JSONDecoder(object_pairs_hook=_unique,
        parse_constant=lambda value: (_ for _ in ()).throw(ValueError("Nonfinite public snapshot")))
    try:
        data, end = decoder.raw_decode(text[anchors[0].end():])
        if not text[anchors[0].end() + end:].lstrip().startswith(";"):
            raise ValueError("Public snapshot is not a standalone JSON value")
        canonical(data)
    except (ValueError, TypeError, OverflowError, RecursionError):
        raise ConnectorError("Crucix public dashboard contains an invalid JSON snapshot; JavaScript is never executed") from None
    meta = data.get("meta") if isinstance(data, dict) else None
    if (not isinstance(meta, dict) or not isinstance(meta.get("version"), str) or len(meta["version"]) > 100
            or not 1 <= len(data) <= 100 or any(not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,63}", key) for key in data)):
        raise ConnectorError("Crucix public snapshot metadata or group names are invalid")
    try:
        stamp = datetime.fromisoformat(meta["timestamp"].replace("Z", "+00:00"))
        if stamp.tzinfo is None:
            raise ValueError()
        stamp = stamp.astimezone(timezone.utc).isoformat()
    except (KeyError, ValueError, TypeError, AttributeError, OverflowError):
        raise ConnectorError("Crucix public snapshot requires a timezone-qualified generated timestamp") from None
    for field in ("sourcesQueried", "sourcesOk", "sourcesFailed"):
        if field in meta and (type(meta[field]) is not int or not 0 <= meta[field] <= 10000):
            raise ConnectorError("Crucix provider-reported sweep counts are invalid")
    return data, stamp


def fetch(source_id, params=None, credentials=None):
    params = {} if params is None else params
    credentials = {} if credentials is None else credentials
    if source_id != "crucix_live" or not isinstance(params, dict) or params.get("mode") != "public_dashboard":
        raise ConnectorError("This adapter supports Crucix public_dashboard only; raw-sweep imports remain separate")
    if set(params) - {"mode", "groups", "limit"} or not isinstance(credentials, dict) or credentials:
        raise ConnectorError("Crucix public dashboard accepts groups/limit and no credentials or custom URL")
    limit = params.get("limit", 100)
    if type(limit) is not int or not 1 <= limit <= 100:
        raise ConnectorError("Crucix group limit must be an integer from 1 to 100")
    groups = params.get("groups")
    if groups is not None and (not isinstance(groups, list) or not 1 <= len(groups) <= 100
            or any(not isinstance(group, str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,63}", group) or group == "meta" for group in groups)
            or len(set(groups)) != len(groups)):
        raise ConnectorError("Choose distinct public data group names; meta remains snapshot provenance")
    text = _request(URL, headers={"Accept": "text/html"}, text=True, retry_429=False)
    data, generated = _extract(text)
    selected = sorted(key for key in data if key != "meta") if groups is None else groups
    if any(group not in data for group in selected):
        raise ConnectorError("A selected Crucix group is absent from the public snapshot")
    stamp = datetime.now(timezone.utc).isoformat()
    rows = [{"record_kind": "crucix_public_group", "upstream_group": group, "reported_data": data[group],
             "group_scope": "upstream_interpretation" if group in INTERPRETATIONS else "upstream_reference" if group == "chokepoints" else "upstream_payload_unverified",
             "snapshot_generated_at": generated, "crucix_version": data["meta"]["version"],
             "event_time": None, "available_at": stamp, "known_from": stamp, "retrieved_at": stamp,
             "availability_basis": "public_payload_observed_at_retrieval", "source_id": source_id}
            for group in selected[:limit]]
    return {"source_id": source_id, "fetched_at": stamp, "records": rows,
            "request": {"url": URL, "params": params, "method": "GET"},
            "raw": {"public_dashboard_html": text, "public_payload": data},
            "warnings": ["This is the public dashboard's secondary payload, not the raw sweep export or a hosted API response.",
                         "Source counts, claims, derived signals and timestamps are Crucix assertions, not independently verified upstream observations.",
                         "Generated time is not original event/publication availability. Current payload is known prospectively at local retrieval.",
                         "Public access and the application code license do not grant blanket rights to underlying provider content."],
            "provenance": {"scope": "Explicit published inline JSON value, no JavaScript execution or linked upstream requests",
                           "provider_origin_verified": True, "underlying_provider_origin_verified": False,
                           "historical_publication_clock": "unknown", "source_generated_at": generated,
                           "source_html_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
                           "available_groups": sorted(key for key in data if key != "meta"), "selected_groups": selected[:limit],
                           "output_truncated": len(selected) > limit, "provider_reported_sweep": data["meta"],
                           "module_hashes": {"crucix_data.py": hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}}}
