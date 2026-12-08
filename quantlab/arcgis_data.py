"""Read-only, bounded queries against anonymous public ArcGIS services."""
from __future__ import annotations

from datetime import date, datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import re
from urllib.parse import unquote, urlsplit, urlunsplit

SOURCE_IDS = {"public_arcgis"}
PORTAL = "https://www.arcgis.com/sharing/rest/search"
MAX_LIMIT = 1000
MAX_IDS = 100000
MAX_RETAINED_BYTES = 24 * 1024 * 1024
FIELD = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,127}\Z")


def supports(source_id):
    return source_id in SOURCE_IDS


def _error(message):
    from .connectors import ConnectorError
    return ConnectorError(message)


def _integer(value, name, low=0, high=MAX_LIMIT):
    if type(value) is not int or not low <= value <= high:
        raise _error(f"{name} must be an integer in [{low}, {high}]")
    return value


def _text(value, name, maximum=500):
    if not isinstance(value, str) or not 1 <= len(value) <= maximum or any(ord(c) < 32 or ord(c) == 127 for c in value):
        raise _error("Invalid " + name)
    return value


def _keys(params, allowed):
    if set(params) - set(allowed):
        raise _error("Unsupported public ArcGIS parameter; raw SQL, tokens and custom headers are not accepted")


def _boolean(value, name):
    if type(value) is not bool:
        raise _error(name + " must be boolean")
    return value


def _choice(value, choices, name):
    if not isinstance(value, str) or value not in choices:
        raise _error("Unsupported " + name)
    return value


def _service_url(value, layer_id=None):
    from .connectors import _safe_public_url
    _text(value, "service_url", 2048)
    try:
        parsed = urlsplit(value)
        # Decode twice to reject encoded path traversal and authority delimiters.
        path = parsed.path
        for _ in range(2):
            decoded = unquote(path)
            if "\\" in decoded or any(ord(c) < 32 for c in decoded) or any(p in {".", ".."} for p in decoded.split("/")):
                raise ValueError()
            if decoded.count("/") != path.count("/"):
                raise ValueError()
            path = decoded
        if parsed.scheme != "https" or parsed.query or parsed.fragment or parsed.username or parsed.password or parsed.port not in (None, 443):
            raise ValueError()
        if not parsed.hostname or parsed.netloc.endswith(":") or "%" in parsed.netloc:
            raise ValueError()
        match = re.fullmatch(r"(.*/(?:FeatureServer|MapServer))(?:/([0-9]{1,6}))?/?", parsed.path)
        if not match:
            raise ValueError()
        suffix = int(match[2]) if match[2] is not None else None
        if layer_id is not None:
            layer_id = _integer(layer_id, "layer_id", high=999999)
        if suffix is not None and layer_id is not None and suffix != layer_id:
            raise _error("URL layer and layer_id disagree")
        service = urlunsplit((parsed.scheme, parsed.netloc, match[1], "", ""))
    except (ValueError, TypeError):
        raise _error("service_url must identify a public HTTPS FeatureServer or MapServer without query, credentials or traversal") from None
    return _safe_public_url(service), suffix if suffix is not None else layer_id


def _get(url, query):
    from .connectors import _request
    raw = _request(url, query, retry_429=False)
    if not isinstance(raw, dict):
        raise _error("ArcGIS returned an unexpected response object")
    if "error" in raw:
        code = raw["error"].get("code") if isinstance(raw["error"], dict) else None
        if type(code) is int and code in {401, 403, 498, 499}:
            raise _error("ArcGIS service is not anonymously accessible; tokens and private services are not supported")
        raise _error("ArcGIS rejected the public query; verify the service, layer and selected fields")
    return raw


def _receipt(mode, records, raw, requests, **scope):
    try:
        retained = json.dumps(raw, ensure_ascii=False, allow_nan=False)
    except (ValueError, TypeError, OverflowError):
        raise _error("ArcGIS returned nonfinite or unsupported data") from None
    if len(retained.encode("utf-8")) > MAX_RETAINED_BYTES:
        raise _error("Combined ArcGIS metadata and data exceed the retained limit; narrow the query")
    stamp = datetime.now(timezone.utc).isoformat()
    for row in records:
        row.update(source_id="public_arcgis", event_time=None, available_at=None, retrieved_at=stamp, known_from=stamp)
    return {"source_id": "public_arcgis", "fetched_at": stamp, "records": records, "raw": raw,
            "request": {"method": "GET", "url": requests[-1]["url"], "params": requests[-1]["params"], "steps": requests},
            "warnings": ["Public access does not establish redistribution rights; review the selected publisher's terms.",
                         "Portal edits, layer refresh times and observation dates are not inferred historical publication times.",
                         "Pages are bounded reads of a mutable service, not an atomic or complete historical archive."],
            "provenance": {"mode": mode, "module_hashes": {"arcgis_data.py": hashlib.sha256(Path(__file__).read_bytes()).hexdigest()},
                           "schema_validated": True, "validated_empty_response": not records,
                           "transport_origin_verified": True, "publisher_identity_verified": False,
                           "complete_archive": False, **scope}}


def _bbox(value, crs=4326):
    if not isinstance(value, list) or len(value) != 4 or any(type(v) not in (int, float) or not math.isfinite(v) for v in value):
        raise _error("bbox must contain four finite numeric coordinates")
    west, south, east, north = value
    if not west < east or not south < north:
        raise _error("bbox must increase; split antimeridian requests")
    if crs == 4326 and not (-180 <= west < east <= 180 and -90 <= south < north <= 90):
        raise _error("EPSG:4326 bbox is outside longitude/latitude bounds")
    return value


def _portal(params):
    _keys(params, {"mode", "query", "owner", "item_type", "bbox", "limit", "start", "sort", "sort_direction"})
    limit = _integer(params.get("limit", 20), "limit", 1, 100)
    item_type = _choice(params.get("item_type", "Feature Service"), {"Feature Service", "Map Service"}, "item_type")
    query_text = _text(params.get("query", "infrastructure"), "query", 300)
    # Search text is a literal phrase, not an expression that can remove public/type constraints.
    literal = query_text.replace("\\", "\\\\").replace('"', '\\"')
    query = {"f": "json", "q": f'"{literal}" AND type:"{item_type}" AND access:public', "num": limit,
             "start": _integer(params.get("start", 1), "start", 1, 10000)}
    if "owner" in params:
        owner = _text(params["owner"], "owner", 128)
        if not re.fullmatch(r"[A-Za-z0-9_.@-]+", owner):
            raise _error("Invalid owner")
        query["q"] += ' AND owner:"' + owner + '"'
    if "bbox" in params:
        query["bbox"] = ",".join(map(str, _bbox(params["bbox"])))
    if "sort" in params or "sort_direction" in params:
        sort = params.get("sort", "modified")
        direction = params.get("sort_direction", "desc")
        _choice(sort, {"title", "created", "modified", "numviews", "owner"}, "portal sort")
        _choice(direction, {"asc", "desc"}, "portal sort direction")
        query.update(sortField=sort, sortOrder=direction)
    raw = _get(PORTAL, query)
    if not isinstance(raw.get("results"), list) or type(raw.get("total")) is not int or type(raw.get("nextStart")) is not int:
        raise _error("ArcGIS portal search schema is invalid")
    if len(raw["results"]) > limit:
        raise _error("ArcGIS portal exceeded the requested result bound")
    records = []
    for item in raw["results"]:
        if not isinstance(item, dict) or not re.fullmatch(r"[0-9a-fA-F]{32}", str(item.get("id", ""))) or item.get("access") != "public" or item.get("type") != item_type:
            raise _error("ArcGIS search returned an unexpected or nonpublic item")
        records.append({"record_kind": "portal_item", "item_id": item["id"], "title": item.get("title"), "owner": item.get("owner"),
                        "service_url": item.get("url"), "item_type": item["type"], "extent": item.get("extent"), "tags": item.get("tags"),
                        "description": item.get("description"), "snippet": item.get("snippet"), "license_info": item.get("licenseInfo"),
                        "portal_created_ms": item.get("created"), "portal_modified_ms": item.get("modified"), "metadata": item})
    return _receipt("portal_search", records, raw, [{"url": PORTAL, "params": query}], total_matches=raw["total"],
                    next_start=raw["nextStart"] if raw["nextStart"] > 0 else None, has_more=raw["nextStart"] > 0,
                    returned_service_urls_followed=False)


def _schema(raw, layer_id):
    if not isinstance(raw.get("fields"), list) or type(raw.get("id")) is not int or raw["id"] != layer_id:
        raise _error("ArcGIS layer does not expose a valid field schema")
    fields = {}
    for field in raw["fields"]:
        if not isinstance(field, dict) or not isinstance(field.get("name"), str) or not isinstance(field.get("type"), str) or field["name"] in fields:
            raise _error("ArcGIS layer field schema is invalid")
        fields[field["name"]] = field
    if not fields:
        raise _error("ArcGIS layer has no fields")
    if raw.get("advancedQueryCapabilities") is not None and not isinstance(raw["advancedQueryCapabilities"], dict):
        raise _error("ArcGIS query capabilities are invalid")
    if raw.get("dateFieldsTimeReference") is not None and not isinstance(raw["dateFieldsTimeReference"], dict):
        raise _error("ArcGIS date reference is invalid")
    capabilities = {x.strip().lower() for x in str(raw.get("capabilities", "")).split(",")}
    if not capabilities.intersection({"query", "data"}):
        raise _error("Selected ArcGIS layer does not advertise query access")
    return fields


def _field(name, fields):
    if not isinstance(name, str) or not FIELD.fullmatch(name) or name not in fields:
        raise _error("Selected field must be an exact, supported name from the layer schema")
    return name


def _date_literal(value, kind, layer):
    value = _text(value, "date filter", 50)
    try:
        if kind == "esriFieldTypeDateOnly":
            day = date.fromisoformat(value)
            return "DATE '" + day.isoformat() + "'"
        if kind != "esriFieldTypeDate":
            raise _error("This date subtype is not supported by structured filters")
        reference = layer.get("dateFieldsTimeReference") or {}
        if layer.get("datesInUnknownTimezone") or reference.get("timeZone", "UTC") not in {"UTC", "Etc/UTC"}:
            raise _error("Date filters require an explicitly UTC/default-UTC layer; local or unknown time zones are not guessed")
        instant = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if instant.tzinfo is None:
            raise _error("Date filters need timezone-aware, whole-second ISO timestamps")
        instant = instant.astimezone(timezone.utc)
        if instant.microsecond:
            raise _error("Date filters need timezone-aware, whole-second ISO timestamps")
        return "TIMESTAMP '" + instant.strftime("%Y-%m-%d %H:%M:%S") + "'"
    except (ValueError, OverflowError):
        raise _error("Invalid date filter") from None


def _literal(value, field, layer):
    kind = field["type"]
    if kind in {"esriFieldTypeString", "esriFieldTypeGUID", "esriFieldTypeGlobalID"}:
        return "'" + ("" if value == "" else _text(value, "text filter", 1000)).replace("'", "''") + "'"
    if kind in {"esriFieldTypeOID", "esriFieldTypeSmallInteger", "esriFieldTypeInteger", "esriFieldTypeBigInteger", "esriFieldTypeBigInt"}:
        if type(value) is not int or not -(2 ** 63) <= value < 2 ** 63:
            raise _error("Integer filters need a signed 64-bit integer")
        return str(value)
    if kind in {"esriFieldTypeDouble", "esriFieldTypeSingle"}:
        if type(value) not in (int, float) or not math.isfinite(value):
            raise _error("Numeric filters require a finite number")
        return str(value)
    if kind in {"esriFieldTypeDate", "esriFieldTypeDateOnly", "esriFieldTypeTimeOnly", "esriFieldTypeTimestampOffset"}:
        return _date_literal(value, kind, layer)
    raise _error("Structured filters do not support this field type")


def _where(filters, fields, layer):
    if not isinstance(filters, list) or len(filters) > 20:
        raise _error("filters must be a list of at most 20 predicates")
    clauses = []
    operators = {"eq": "=", "ne": "<>", "lt": "<", "lte": "<=", "gt": ">", "gte": ">="}
    for predicate in filters:
        if not isinstance(predicate, dict) or set(predicate) - {"field", "op", "value"}:
            raise _error("Invalid structured filter")
        field = _field(predicate.get("field"), fields)
        op = _choice(predicate.get("op"), {"eq", "ne", "lt", "lte", "gt", "gte", "in", "not_in", "is_null", "not_null"}, "filter operator")
        if op in {"is_null", "not_null"}:
            if "value" in predicate:
                raise _error("Null predicates do not accept a value")
            clauses.append(field + (" IS NULL" if op == "is_null" else " IS NOT NULL"))
        elif op in {"in", "not_in"}:
            values = predicate.get("value")
            if not isinstance(values, list) or not 1 <= len(values) <= 100:
                raise _error("Membership filters need 1..100 literal values")
            clauses.append(field + (" IN (" if op == "in" else " NOT IN (") + ",".join(_literal(v, fields[field], layer) for v in values) + ")")
        elif op in operators and "value" in predicate:
            clauses.append(field + " " + operators[op] + " " + _literal(predicate["value"], fields[field], layer))
        else:
            raise _error("Unsupported filter operator")
    return " AND ".join("(" + clause + ")" for clause in clauses) or "1=1"


def _object_ids(values, maximum=MAX_LIMIT):
    if not isinstance(values, list) or not 1 <= len(values) <= maximum:
        raise _error(f"object_ids must contain 1..{maximum} integer identities")
    result, seen = [], set()
    for value in values:
        if type(value) is int:
            number = value
        elif isinstance(value, str) and re.fullmatch(r"-?(?:0|[1-9][0-9]{0,18})", value):
            number = int(value)
        else:
            raise _error("Invalid object ID")
        if not -(2 ** 63) <= number < 2 ** 63 or number in seen:
            raise _error("Object IDs must be unique signed 64-bit integers")
        result.append(number)
        seen.add(number)
    return result


def _query_output(params, caps, fields, oid, layer, output_crs):
    query = {}
    order = params.get("order_by")
    if order is not None:
        if caps.get("supportsOrderBy") is not True or not isinstance(order, list) or not 1 <= len(order) <= 5:
            raise _error("This layer needs advertised order support and 1..5 sort fields")
        sort = []
        for item in order:
            if not isinstance(item, dict) or set(item) - {"field", "direction"}:
                raise _error("Invalid order_by entry")
            direction = _choice(item.get("direction", "asc"), {"asc", "desc"}, "sort direction")
            sort.append(_field(item.get("field"), fields) + " " + direction.upper())
        if oid and all(item.get("field") != oid for item in order):
            sort.append(oid + " ASC")
        query["orderByFields"] = ",".join(sort)
    elif oid and caps.get("supportsOrderBy") is True:
        query["orderByFields"] = oid + " ASC"
    geometry_format = _choice(params.get("geometry_format", "auto"), {"auto", "geojson", "esri"}, "geometry_format")
    formats = {x.strip().lower() for x in str(layer.get("supportedQueryFormats", "JSON")).split(",")}
    use_geojson = output_crs == 4326 and "geojson" in formats and geometry_format != "esri"
    if geometry_format == "geojson" and not use_geojson:
        raise _error("GeoJSON requires layer support and out_crs=4326; use esri for native projected geometry")
    query.update(f="geojson" if use_geojson else "json", outSR=output_crs,
                 returnGeometry=str(_boolean(params.get("return_geometry", True), "return_geometry")).lower(), returnZ="false", returnM="false")
    return query, use_geojson


def _query(params, service, layer_id, layer, fields, requests):
    allowed = {"mode", "service_url", "layer_id", "fields", "filters", "order_by", "bbox", "bbox_crs", "out_crs", "object_ids",
               "limit", "offset", "include_count", "return_geometry", "geometry_format"}
    _keys(params, allowed)
    requested_limit = _integer(params.get("limit", 100), "limit", 1, MAX_LIMIT)
    maximum = layer.get("maxRecordCount", MAX_LIMIT)
    if type(maximum) is not int or maximum < 1:
        raise _error("ArcGIS layer has an invalid transfer limit")
    limit = min(requested_limit, maximum)
    offset = _integer(params.get("offset", 0), "offset", high=10000000)
    caps = layer.get("advancedQueryCapabilities") or {}
    pagination = caps.get("supportsPagination") is True
    if offset and not pagination:
        raise _error("This layer does not support offsets; query an explicit object_ids subset instead")
    oid = layer.get("objectIdField") or layer.get("objectIdFieldName")
    if oid is None:
        oid = next((name for name, field in fields.items() if field["type"] == "esriFieldTypeOID"), None)
    if oid is not None:
        _field(oid, fields)
    selected_fields = params.get("fields", ["*"])
    if not isinstance(selected_fields, list) or not 1 <= len(selected_fields) <= 100:
        raise _error("fields must be a list of 1..100 names, or ['*']")
    if selected_fields != ["*"]:
        selected_fields = [_field(name, fields) for name in selected_fields]
        if len(set(selected_fields)) != len(selected_fields):
            raise _error("Selected fields must be unique")
        if oid and oid not in selected_fields:
            selected_fields.append(oid)
    query = {"f": "json", "where": _where(params.get("filters", []), fields, layer)}
    input_crs = _integer(params.get("bbox_crs", 4326), "bbox_crs", 1, 999999)
    output_crs = _integer(params.get("out_crs", 4326), "out_crs", 1, 999999)
    if "bbox_crs" in params and "bbox" not in params:
        raise _error("bbox_crs requires bbox")
    if "bbox" in params:
        query.update(geometry=",".join(map(str, _bbox(params["bbox"], input_crs))), geometryType="esriGeometryEnvelope",
                     inSR=input_crs, spatialRel="esriSpatialRelIntersects")
    include_count = _boolean(params.get("include_count", False), "include_count")
    output, use_geojson = _query_output(params, caps, fields, oid, layer, output_crs)
    explicit_ids = _object_ids(params["object_ids"], limit) if "object_ids" in params else None
    if explicit_ids is not None:
        if offset:
            raise _error("object_ids subsets do not accept an offset")
        query["objectIds"] = ",".join(map(str, explicit_ids))
    url = service + "/" + str(layer_id) + "/query"
    retained = {"layer": layer}
    total = None
    if not pagination and explicit_ids is None:
        ids_query = {**query, "returnIdsOnly": "true"}
        identities = _get(url, ids_query)
        requests.append({"url": url, "params": ids_query})
        values = identities.get("objectIds")
        if not isinstance(values, list) or len(values) > MAX_IDS or identities.get("exceededTransferLimit") is True:
            raise _error("Object ID inventory is missing or too large; narrow filters/bbox or supply an explicit subset")
        if identities.get("objectIdFieldName") not in (None, oid):
            raise _error("ArcGIS object ID inventory does not match the selected layer")
        ids = _object_ids(values, MAX_IDS) if values else []
        total = len(ids)
        retained["object_ids"] = identities
        explicit_ids = sorted(ids)[:limit]
        if explicit_ids:
            query["objectIds"] = ",".join(map(str, explicit_ids))
        else:
            return _receipt("query", [], retained, requests, has_more=False, total_matches=0, supports_pagination=False,
                            requested_limit=requested_limit, effective_limit=limit, offset=0, next_offset=None,
                            service_url=service, layer_id=layer_id, schema_hash=_hash(layer))
    if include_count and total is None:
        count_query = {**query, "returnCountOnly": "true"}
        count = _get(url, count_query)
        requests.append({"url": url, "params": count_query})
        if type(count.get("count")) is not int or count["count"] < 0:
            raise _error("ArcGIS count response is invalid")
        total = count["count"]
        retained["count"] = count
    query.update(output, outFields=",".join(selected_fields))
    if pagination:
        query.update(resultOffset=offset, resultRecordCount=limit)
    raw = _get(url, query)
    requests.append({"url": url, "params": query})
    features = raw.get("features")
    if not isinstance(features, list) or len(features) > limit or use_geojson and raw.get("type") != "FeatureCollection":
        raise _error("ArcGIS feature response is invalid or exceeded the requested row bound")
    rows = []
    for feature in features:
        attributes = feature.get("properties" if use_geojson else "attributes") if isinstance(feature, dict) else None
        if not isinstance(attributes, dict) or any(name not in fields for name in attributes):
            raise _error("ArcGIS feature attributes do not match the layer schema")
        geometry = feature.get("geometry")
        if geometry is not None and not isinstance(geometry, dict):
            raise _error("ArcGIS feature geometry is invalid")
        identity = attributes.get(oid) if oid else feature.get("id")
        if oid and (type(identity) is not int or not -(2 ** 63) <= identity < 2 ** 63):
            raise _error("ArcGIS feature has an invalid object ID")
        if explicit_ids is not None and identity not in explicit_ids:
            raise _error("ArcGIS returned an object outside the requested subset")
        reserved = {"source_id", "event_time", "available_at", "retrieved_at", "known_from", "record_kind", "attributes", "provider_object_id",
                    "service_url", "layer_id", "layer_name", "geometry_format", "requested_out_crs", "geometry", "geometry_esri",
                    "geometry_reference_basis", "spatial_reference", "longitude", "latitude"}
        row = {**{k: v for k, v in attributes.items() if k not in reserved}, "record_kind": "feature", "attributes": attributes,
               "provider_object_id": str(identity) if identity is not None else None,
               "service_url": service, "layer_id": layer_id, "layer_name": layer.get("name"),
               "geometry_format": "geojson" if use_geojson else "esri", "requested_out_crs": output_crs}
        if use_geojson:
            row.update(geometry=geometry, spatial_reference={"wkid": 4326}, geometry_reference_basis="RFC7946 GeoJSON output contract")
            if geometry and geometry.get("type") == "Point":
                coordinates = geometry.get("coordinates")
                if not isinstance(coordinates, list) or len(coordinates) < 2 or any(type(c) not in (int, float) or not math.isfinite(c) for c in coordinates[:2]) or not -180 <= coordinates[0] <= 180 or not -90 <= coordinates[1] <= 90:
                    raise _error("ArcGIS returned an invalid geographic point")
                row.update(longitude=coordinates[0], latitude=coordinates[1])
        else:
            row.update(geometry_esri=geometry, spatial_reference=raw.get("spatialReference") or (geometry or {}).get("spatialReference"),
                       geometry_reference_basis="Returned native Esri geometry and spatial reference; no implicit CRS conversion")
        rows.append(row)
    exceeded = raw.get("exceededTransferLimit")
    if exceeded is not None and type(exceeded) is not bool:
        raise _error("ArcGIS transfer-limit indicator is invalid")
    has_more = exceeded if exceeded is not None else None
    if total is not None:
        has_more = (offset + len(rows) < total) or exceeded is True
    elif len(rows) < limit and exceeded is not True:
        has_more = False
    retained["query"] = raw
    return _receipt("query", rows, retained, requests, service_url=service, layer_id=layer_id, schema_hash=_hash(layer),
                    total_matches=total, requested_limit=requested_limit, effective_limit=limit, offset=offset,
                    has_more=has_more, next_offset=offset + limit if pagination and "object_ids" not in params and has_more is not False else None,
                    continuation_verified=has_more is not None, supports_pagination=pagination, exceeded_transfer_limit=exceeded,
                    object_id_field=oid, geometry_format="geojson" if use_geojson else "esri")


def _hash(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def fetch(source_id, params=None, credentials=None):
    if source_id not in SOURCE_IDS:
        raise _error("Unsupported public ArcGIS source")
    if params is not None and not isinstance(params, dict):
        raise _error("ArcGIS parameters must be an object")
    if credentials:
        raise _error("This adapter accepts anonymous public services only; do not supply tokens or credentials")
    params = dict(params or {})
    mode = _choice(params.get("mode", "portal_search"), {"portal_search", "service", "layer", "query"}, "ArcGIS mode")
    if mode == "portal_search":
        return _portal(params)
    if mode in {"service", "layer"}:
        _keys(params, {"mode", "service_url", "layer_id"})
    service, layer_id = _service_url(params.get("service_url"), params.get("layer_id"))
    if mode == "service":
        if layer_id is not None:
            raise _error("Service metadata needs a service root URL without layer_id")
        query = {"f": "json"}
        raw = _get(service, query)
        if not isinstance(raw.get("layers", []), list) or not isinstance(raw.get("tables", []), list) or not ("layers" in raw or "tables" in raw):
            raise _error("ArcGIS service metadata is invalid")
        records = []
        for kind, children in (("layer", raw.get("layers", [])), ("table", raw.get("tables", []))):
            if len(children) > MAX_LIMIT:
                raise _error("Service has too many layers; select an exact layer URL")
            for child in children:
                if not isinstance(child, dict) or type(child.get("id")) is not int:
                    raise _error("ArcGIS service child metadata is invalid")
                records.append({"record_kind": kind, "service_url": service, "layer_id": child["id"], "name": child.get("name"),
                                "geometry_type": child.get("geometryType"), "description": raw.get("serviceDescription"),
                                "copyright": raw.get("copyrightText"), "capabilities": raw.get("capabilities"), "metadata": child})
        return _receipt(mode, records, raw, [{"url": service, "params": query}], service_url=service, has_more=False)
    if layer_id is None:
        raise _error("Select a layer_id or use a layer URL ending in its numeric ID")
    url = service + "/" + str(layer_id)
    layer = _get(url, {"f": "json"})
    fields = _schema(layer, layer_id)
    requests = [{"url": url, "params": {"f": "json"}}]
    if mode == "layer":
        return _receipt(mode, [{"record_kind": "layer_schema", "service_url": service, "layer_id": layer_id, "name": layer.get("name"),
                               "fields": layer["fields"], "extent": layer.get("extent"), "geometry_type": layer.get("geometryType"),
                               "query_capabilities": layer.get("advancedQueryCapabilities"), "max_record_count": layer.get("maxRecordCount"),
                               "date_time_reference": layer.get("dateFieldsTimeReference"), "metadata": layer}], layer, requests,
                        service_url=service, layer_id=layer_id, schema_hash=_hash(layer), has_more=False)
    return _query(params, service, layer_id, layer, fields, requests)
