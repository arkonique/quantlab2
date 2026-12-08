"""Bounded public metadata, map imagery, municipal, patent and air-state adapters."""
from __future__ import annotations

import base64
from datetime import date, datetime, timezone
import hashlib
import ipaddress
import json
import math
from pathlib import Path
import re
import struct
from urllib import error, parse, request
import xml.etree.ElementTree as ET

SOURCE_IDS = {"copernicus", "landsat", "nasa_earthdata", "municipal_open_data", "uspto", "opensky"}
STAC = {"copernicus": "https://stac.dataspace.copernicus.eu/v1",
        "landsat": "https://earth-search.aws.element84.com/v1"}
GIBS = "https://gibs.earthdata.nasa.gov/wms/epsg4326/best/wms.cgi"
TORONTO = "https://ckan0.cf.opendata.inter.prod-toronto.ca"
USPTO = "https://api.uspto.gov/api/v1/patent/applications"
OPENSKY = "https://opensky-network.org/api/states/all"
OPENSKY_TOKEN = "https://auth.opensky-network.org/auth/realms/opensky-network/protocol/openid-connect/token"
MAX_BYTES = 8 * 1024 * 1024
_IMAGE_HOSTS = {"catalogue.dataspace.copernicus.eu", "datahub.creodias.eu", "download.dataspace.copernicus.eu",
                "sentinel-cogs.s3.us-west-2.amazonaws.com", "landsatlook.usgs.gov", "landsateuwest.blob.core.windows.net"}
PC = "https://planetarycomputer.microsoft.com/api/stac/v1"


def _error(message):
    from .connectors import ConnectorError
    return ConnectorError(message)


def _json_request(url, query=None, headers=None, body=None):
    from .connectors import _request
    return _request(url, query, headers, body, retry_429=False)


class _ImageRedirect(request.HTTPRedirectHandler):
    max_redirections = 3
    max_repeats = 1

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not _image_url(newurl):
            raise _error("Image redirect is outside the approved public asset hosts")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _bytes_request(url, query=None, *, form=None, maximum=MAX_BYTES, accept="application/json", image_redirects=False):
    from .connectors import _NoRedirect, _PublicHTTPSHandler
    if query:
        url += "?" + parse.urlencode(query)
    headers = {"User-Agent": "QuantLab2-public-data", "Accept": accept, "Accept-Encoding": "identity"}
    body = None
    if form is not None:
        body = parse.urlencode(form).encode("ascii")
        headers["Content-Type"] = "application/x-www-form-urlencoded"
    opener = request.build_opener(request.ProxyHandler({}), _PublicHTTPSHandler(), _ImageRedirect() if image_redirects else _NoRedirect())
    try:
        with opener.open(request.Request(url, data=body, headers=headers), timeout=20) as response:
            length = response.headers.get("Content-Length")
            if length is not None and (not length.isascii() or not length.isdigit() or int(length) > maximum):
                raise _error("Provider response exceeds its bounded size limit or has an invalid length")
            content = response.read(maximum + 1)
        if len(content) > maximum:
            raise _error("Provider response exceeds its bounded size limit")
        return content
    except error.HTTPError as exc:
        code = exc.code
        exc.close()
        raise _error("Provider returned HTTP " + str(code) + "; review access and query settings") from None
    except (error.URLError, OSError, TimeoutError):
        raise _error("Provider could not be reached; no observations were accepted") from None


def _keys(params, allowed):
    if set(params) - set(allowed):
        raise _error("Unsupported parameters for the selected provider mode")


def _integer(value, name, minimum=1, maximum=100):
    if type(value) is not int or not minimum <= value <= maximum:
        raise _error(name + " must be an integer between " + str(minimum) + " and " + str(maximum))
    return value


def _text(value, name, maximum=200, pattern=None):
    if not isinstance(value, str) or not 1 <= len(value) <= maximum or any(ord(c) < 32 for c in value):
        raise _error("Invalid " + name)
    if pattern and not re.fullmatch(pattern, value):
        raise _error("Invalid " + name)
    return value


def _numeric(value, name, lower=None, upper=None, nullable=False):
    if value is None and nullable:
        return None
    if type(value) not in (int, float) or not math.isfinite(value) or lower is not None and value < lower or upper is not None and value > upper:
        raise _error("Invalid " + name)
    return value


def _bbox(value):
    if not isinstance(value, list) or len(value) != 4:
        raise _error("bbox must contain west, south, east, north coordinates")
    west, south, east, north = [_numeric(x, "bbox coordinate") for x in value]
    if not -180 <= west < east <= 180 or not -90 <= south < north <= 90:
        raise _error("bbox must be increasing within longitude/latitude bounds; split antimeridian areas")
    return [west, south, east, north]


def _day(value, name):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        raise _error(name + " must be YYYY-MM-DD")
    try:
        date.fromisoformat(value)
    except ValueError:
        raise _error("Invalid " + name) from None
    return value


def _instant(value, name, nullable=True):
    if value is None and nullable:
        return None
    try:
        if not isinstance(value, str) or len(value) > 64:
            raise ValueError()
        result = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if result.tzinfo is None:
            raise ValueError()
        return result.astimezone(timezone.utc).isoformat()
    except (ValueError, TypeError, OverflowError):
        raise _error("Invalid timezone-bearing " + name) from None


def _epoch(value, name, nullable=False):
    if value is None and nullable:
        return None
    _integer(value, name, 0, 4102444800)
    return datetime.fromtimestamp(value, timezone.utc).isoformat()


def _asset_url(value):
    if not isinstance(value, str) or len(value) > 4096:
        return None
    try:
        url = parse.urlsplit(value)
        if (url.scheme not in {"https", "s3"} or not url.hostname or url.username or url.password
                or url.fragment or url.query or url.port not in (None, 443) or url.hostname == "localhost"
                or url.hostname.endswith((".local", ".localhost"))):
            return None
        try:
            if not ipaddress.ip_address(url.hostname).is_global:
                return None
        except ValueError:
            pass
        return value
    except ValueError:
        return None


def _redact(value, credentials):
    from .connectors import _scrub
    if isinstance(value, dict):
        return {_scrub(str(key), credentials): _redact(item, credentials) for key, item in value.items()}
    if isinstance(value, list):
        return [_redact(item, credentials) for item in value]
    return _scrub(value, credentials)


def _image_url(value):
    if _asset_url(value) is None:
        return False
    parsed = parse.urlsplit(value)
    return parsed.scheme == "https" and parsed.hostname in _IMAGE_HOSTS


def _stac_endpoint(source, params):
    selected = params.get("catalog", "cdse" if source == "copernicus" else "earthsearch")
    if selected == "earthsearch":
        return STAC["landsat"], "sentinel-2-l2a" if source == "copernicus" else "landsat-c2-l2"
    if source == "copernicus" and selected == "cdse":
        return STAC[source], "sentinel-2-l2a"
    if source == "landsat" and selected == "usgs":
        return "https://landsatlook.usgs.gov/stac-server", "landsat-c2l2-sr"
    if source == "landsat" and selected == "planetary_computer":
        return PC, "landsat-c2-l2"
    raise _error("Unsupported catalog for this satellite source")


def _pc_preview(url, collection, identifier):
    if not isinstance(url, str) or len(url) > 4096:
        return False
    parsed = parse.urlsplit(url)
    values = parse.parse_qs(parsed.query, strict_parsing=True)
    return (parsed.scheme == "https" and parsed.hostname == "planetarycomputer.microsoft.com" and not parsed.username
            and not parsed.password and parsed.port in (None, 443) and not parsed.fragment
            and parsed.path == "/api/data/v1/item/preview.png"
            and values.get("collection") == [collection] and values.get("item") == [identifier]
            and set(values) <= {"collection", "item", "assets", "color_formula"}
            and 1 <= len(values.get("assets", [])) <= 3 and set(values.get("assets", [])) <= {"red", "green", "blue"}
            and all(len(value) <= 200 for entries in values.values() for value in entries))


def _pc_signed_url(unsigned):
    original = parse.urlsplit(unsigned)
    if original.hostname != "landsateuwest.blob.core.windows.net" or not original.path.startswith("/landsat-c2/") or original.query:
        raise _error("Only the documented public Landsat storage container can be signed")
    signed = _json_request("https://planetarycomputer.microsoft.com/api/sas/v1/sign", {"href": unsigned})
    href = signed.get("href") if isinstance(signed, dict) else None
    if not isinstance(href, str) or len(href) > 8192:
        raise _error("The public image signer returned an invalid response")
    parsed = parse.urlsplit(href)
    values = parse.parse_qs(parsed.query, strict_parsing=True)
    if (parsed.scheme != original.scheme or parsed.netloc != original.netloc or parsed.path != original.path
            or parsed.fragment or not values.get("sig") or len(values.get("sp", [])) != 1
            or "r" not in values["sp"][0] or set(values["sp"][0]) - {"r", "l"}):
        raise _error("The public image signer changed the asset identity or requested non-read permissions")
    expiry = _instant(signed.get("msft:expiry"), "public image token expiry", nullable=False)
    if datetime.fromisoformat(expiry) <= datetime.now(timezone.utc):
        raise _error("The public image access token is expired; retry later")
    return href


def _stac_asset(source, params, stamp, endpoint, default_collection):
    _keys(params, {"mode", "catalog", "collection", "item_id", "asset", "maximum_bytes"})
    collection = _text(params.get("collection", default_collection), "collection", pattern=r"[A-Za-z0-9_-]+")
    identifier = _text(params.get("item_id"), "item_id", 300, r"[A-Za-z0-9][A-Za-z0-9_.:+-]*")
    name = _text(params.get("asset", "thumbnail"), "asset", 100, r"[A-Za-z0-9_.-]+")
    maximum = _integer(params.get("maximum_bytes", 2 * 1024 * 1024), "maximum_bytes", 1024, MAX_BYTES)
    item_url = endpoint + "/collections/" + collection + "/items/" + parse.quote(identifier, safe="")
    item = _json_request(item_url)
    if not isinstance(item, dict) or item.get("type") != "Feature" or item.get("id") != identifier or item.get("collection") != collection:
        raise _error("The catalog returned a different satellite scene identity")
    assets, properties = item.get("assets"), item.get("properties")
    if not isinstance(assets, dict) or not isinstance(properties, dict) or not isinstance(assets.get(name), dict):
        raise _error("The requested scene asset is unavailable")
    asset = assets[name]
    url = asset.get("href")
    media = asset.get("type", "").split(";", 1)[0].strip().lower()
    preview_service = endpoint == PC and _pc_preview(url, collection, identifier)
    if (not (_image_url(url) or preview_service) or media not in {"image/jpeg", "image/png", "image/tiff", "image/vnd.stac.geotiff"}
            or asset.get("storage:requester_pays") is True or properties.get("storage:requester_pays") is True):
        raise _error("This asset needs a separate authorized download or is outside approved free image hosts; no paid/S3/authenticated request was sent")
    signing = endpoint == PC and parse.urlsplit(url).hostname == "landsateuwest.blob.core.windows.net"
    download_url = _pc_signed_url(url) if signing else url
    image = _bytes_request(download_url, maximum=maximum, accept=media, image_redirects=not (signing or preview_service))
    if image[:8] == b"\x89PNG\r\n\x1a\n" and len(image) >= 24:
        detected, dimensions = "image/png", list(struct.unpack(">II", image[16:24]))
    elif image[:3] == b"\xff\xd8\xff":
        detected, dimensions = "image/jpeg", None
    elif image[:4] in {b"II*\0", b"MM\0*", b"II+\0", b"MM\0+"}:
        detected, dimensions = "image/tiff", None
    else:
        raise _error("The asset response is not supported PNG, JPEG or TIFF image bytes")
    acquired = _instant(properties.get("datetime") or properties.get("start_datetime"), "scene acquisition time", nullable=False)
    roles = asset.get("roles", [])
    preview = "thumbnail" in roles or "overview" in roles
    record = {"record_type": "satellite_image", "item_id": identifier, "collection": collection, "asset": name,
              "event_time": acquired, "media_type": detected, "image_sha256": hashlib.sha256(image).hexdigest(),
              "bytes": len(image), "dimensions_if_in_header": dimensions, "preview": preview,
              "georeferencing": {"scene_bbox": item.get("bbox"), "scene_geometry": item.get("geometry"),
                                  "epsg": asset.get("proj:epsg", properties.get("proj:epsg")),
                                  "shape": asset.get("proj:shape", properties.get("proj:shape")),
                                  "transform": asset.get("proj:transform", properties.get("proj:transform")),
                                  "preview_pixel_transform_verified": False}}
    result = _receipt(source, url, {"catalog": endpoint, "collection": collection, "item_id": identifier, "asset": name},
                      [record], {"image_base64": base64.b64encode(image).decode("ascii"), "scene_metadata": item}, stamp,
                      scope="bounded public image asset bytes linked to scene metadata", warnings=[
                          "Previews can be downsampled or contrast-stretched. Scene footprints do not establish a preview's pixel-to-ground transform.",
                          "Full-resolution assets may require free registration or larger external downloads. No object detections or calibrated measurements are inferred."])
    result["provenance"]["scene_metadata_url"] = item_url
    if signing:
        result["provenance"]["authentication"] = "Public short-lived read SAS used in memory; signed URL/token not retained"
    return result


def _receipt(source, url, query, records, raw, stamp, *, credentials=None, method="GET", body=None, warnings=(), scope=None):
    credentials = credentials or {}
    if method != "IMPORT":
        stamp = datetime.now(timezone.utc).isoformat()
    for record in records:
        record.update(source_id=source, retrieved_at=stamp, known_from=stamp, available_at=None)
        record.setdefault("event_time", None)
    safe_raw = _redact(raw, credentials)
    return {"source_id": source, "fetched_at": stamp, "records": _redact(records, credentials),
            "request": {"url": url, "params": _redact(query, credentials), "method": method, "body": _redact(body, credentials)},
            "raw": json.dumps(safe_raw, ensure_ascii=False, allow_nan=False),
            "warnings": ["Retrieval time is known; observation/acquisition dates are not evidence of historical publication availability.", *warnings],
            "provenance": {"module_hashes": {"free_geospatial_data.py": hashlib.sha256(Path(__file__).read_bytes()).hexdigest()},
                           "scope": scope, "provider_origin_verified": method != "IMPORT", "historical_publication_clock": "unknown"}}


def _stac(source, params, stamp):
    mode = params.get("mode", "search")
    endpoint, default_collection = _stac_endpoint(source, params)
    if mode == "asset":
        return _stac_asset(source, params, stamp, endpoint, default_collection)
    limit = _integer(params.get("limit", 20), "limit")
    if mode == "collections":
        _keys(params, {"mode", "limit", "catalog"})
        url = endpoint + "/collections"
        raw = _json_request(url)
        values = raw.get("collections") if isinstance(raw, dict) else None
        if not isinstance(values, list) or len(values) > 1000 or any(not isinstance(item, dict) for item in values):
            raise _error("STAC collections response has an unexpected schema or size")
        records = [{"record_type": "stac_collection", "collection": _text(item.get("id"), "collection"),
                    "title": item.get("title"), "description": str(item.get("description", ""))[:2000],
                    "license": item.get("license"), "extent": item.get("extent")}
                   for item in values[:limit]]
        return _receipt(source, url, {}, records, raw, stamp, scope="collection metadata", warnings=["Collection metadata does not download or analyze image pixels."])
    if mode != "search":
        raise _error("STAC mode must be search, collections or asset")
    _keys(params, {"mode", "catalog", "collection", "bbox", "start", "end", "limit", "max_cloud_cover"})
    collection = _text(params.get("collection", default_collection), "collection", pattern=r"[A-Za-z0-9_-]+")
    bbox = _bbox(params.get("bbox"))
    start, end = _day(params.get("start"), "start"), _day(params.get("end"), "end")
    if end < start or (date.fromisoformat(end) - date.fromisoformat(start)).days > 366:
        raise _error("STAC search must span at most 367 days in increasing order")
    query = {"collections": collection, "bbox": ",".join(map(str, bbox)), "datetime": start + "T00:00:00Z/" + end + "T23:59:59Z", "limit": limit}
    if "max_cloud_cover" in params:
        maximum = _numeric(params["max_cloud_cover"], "max_cloud_cover", 0, 100)
        query["query"] = json.dumps({"eo:cloud_cover": {"lte": maximum}}, separators=(",", ":"))
    url = endpoint + "/search"
    raw = _json_request(url, query)
    features = raw.get("features") if isinstance(raw, dict) else None
    if not isinstance(raw, dict) or raw.get("type") != "FeatureCollection" or not isinstance(features, list) or len(features) > limit:
        raise _error("STAC returned an unexpected bounded FeatureCollection")
    records, seen = [], set()
    for item in features:
        if not isinstance(item, dict) or item.get("type") != "Feature" or item.get("collection") != collection:
            raise _error("STAC returned an unexpected item or collection")
        identifier = _text(item.get("id"), "STAC item id", 300)
        if identifier in seen:
            raise _error("STAC returned duplicate item identities")
        seen.add(identifier)
        properties, assets = item.get("properties"), item.get("assets", {})
        if not isinstance(properties, dict) or not isinstance(assets, dict) or len(assets) > 100:
            raise _error("STAC item metadata or assets are invalid")
        acquired = _instant(properties.get("datetime") or properties.get("start_datetime"), "STAC acquisition time", nullable=False)
        if not start <= acquired[:10] <= end:
            raise _error("STAC returned acquisition outside the requested dates")
        cloud = _numeric(properties.get("eo:cloud_cover"), "cloud cover", 0, 100, nullable=True)
        normalized_assets = []
        for name, asset in assets.items():
            if not isinstance(asset, dict):
                raise _error("STAC returned an invalid asset")
            roles = asset.get("roles", [])
            if not isinstance(roles, list) or len(roles) > 20 or any(not isinstance(role, str) or len(role) > 100 for role in roles):
                raise _error("STAC asset roles are invalid")
            href = _asset_url(asset.get("href"))
            normalized_assets.append({"name": _text(name, "asset name"), "href": href, "roles": roles,
                                      "media_type": asset.get("type"), "downloaded": False,
                                      "requires_access_review": href is None or parse.urlsplit(href).scheme != "https" or asset.get("storage:requester_pays") is True})
        records.append({"record_type": "stac_item", "item_id": identifier, "collection": collection, "event_time": acquired,
                        "bbox": item.get("bbox"), "cloud_cover_percent": cloud, "platform": properties.get("platform"),
                        "catalog_created_at": _instant(properties.get("created"), "catalog creation time"),
                        "catalog_updated_at": _instant(properties.get("updated"), "catalog update time"), "assets": normalized_assets})
    has_more = any(isinstance(link, dict) and link.get("rel") == "next" for link in raw.get("links", []))
    result = _receipt(source, url, query, records, raw, stamp, scope="bounded satellite scene metadata and asset references",
                      warnings=["Asset URLs are references; no raster pixels, vehicle counts, vegetation metrics or calibrated measurements were computed.",
                                "Some data assets require an account or requester-pays access; no paid asset is downloaded."])
    result["provenance"]["has_more"] = has_more
    result["provenance"]["complete_archive"] = False
    return result


def _nasa(params, stamp):
    mode = params.get("mode", "layers")
    if mode == "layers":
        _keys(params, {"mode", "query", "limit"})
        limit = _integer(params.get("limit", 20), "limit")
        query_text = params.get("query", "")
        if query_text:
            _text(query_text, "query", 100)
        query = {"SERVICE": "WMS", "REQUEST": "GetCapabilities", "VERSION": "1.3.0"}
        raw = _bytes_request(GIBS, query, accept="application/xml").decode("utf-8-sig")
        if "<!ENTITY" in raw.upper():
            raise _error("WMS entity declarations are refused")
        try:
            root = ET.fromstring(raw)
        except ET.ParseError:
            raise _error("GIBS returned invalid WMS XML") from None
        if root.tag.rsplit("}", 1)[-1] != "WMS_Capabilities":
            raise _error("GIBS returned an unexpected WMS capabilities document")
        records = []
        for layer in root.iter():
            if layer.tag.rsplit("}", 1)[-1] != "Layer":
                continue
            values = {child.tag.rsplit("}", 1)[-1]: child.text for child in layer}
            name = values.get("Name")
            if name and query_text.lower() in (name + " " + (values.get("Title") or "")).lower():
                records.append({"record_type": "gibs_layer", "layer": name, "title": values.get("Title"),
                                "abstract": (values.get("Abstract") or "")[:2000], "time_extent": values.get("Dimension")})
        matched = len(records)
        result = _receipt("nasa_earthdata", GIBS, query, records[:limit], {"capabilities_xml": raw}, stamp,
                          scope="GIBS WMS layer metadata", warnings=["GIBS browse imagery is not a substitute for calibrated source-granule measurements."])
        result["provenance"].update(matched_layers=matched, returned_layers=min(limit, matched))
        return result
    if mode != "image":
        raise _error("NASA GIBS mode must be layers or image")
    _keys(params, {"mode", "layer", "date", "bbox", "width", "height"})
    layer = _text(params.get("layer"), "layer", 200, r"[A-Za-z0-9_-]+")
    day, bbox = _day(params.get("date"), "date"), _bbox(params.get("bbox"))
    width = _integer(params.get("width", 256), "width", 16, 512)
    height = _integer(params.get("height", 256), "height", 16, 512)
    query = {"SERVICE": "WMS", "VERSION": "1.1.1", "REQUEST": "GetMap", "LAYERS": layer, "STYLES": "", "SRS": "EPSG:4326",
             "BBOX": ",".join(map(str, bbox)), "WIDTH": width, "HEIGHT": height, "TIME": day, "FORMAT": "image/png", "TRANSPARENT": "TRUE"}
    image = _bytes_request(GIBS, query, maximum=2 * 1024 * 1024, accept="image/png")
    if len(image) < 33 or image[:8] != b"\x89PNG\r\n\x1a\n" or image[12:16] != b"IHDR" or struct.unpack(">II", image[16:24]) != (width, height):
        raise _error("GIBS did not return a PNG with the requested dimensions")
    record = {"record_type": "gibs_browse_image", "layer": layer, "observation_date": day, "bbox": bbox,
              "width": width, "height": height, "media_type": "image/png", "image_sha256": hashlib.sha256(image).hexdigest(), "bytes": len(image)}
    record["georeferencing"] = {"crs": "EPSG:4326", "axis_order": "longitude,latitude", "pixel_origin": "outer upper-left edge",
                                "gdal_geotransform": [bbox[0], (bbox[2] - bbox[0]) / width, 0, bbox[3], 0, -(bbox[3] - bbox[1]) / height]}
    return _receipt("nasa_earthdata", GIBS, query, [record], {"image_base64": base64.b64encode(image).decode("ascii"), **record}, stamp,
                    scope="small rendered browse PNG", warnings=["Rendered map colors are not calibrated physical measurements; no raster-derived trading signal is inferred."])


def _portal_url(value):
    from .connectors import _safe_public_url
    value = _text(value, "portal_url", 500)
    parsed = parse.urlsplit(value)
    if parsed.path not in ("", "/") or parsed.query:
        raise _error("portal_url must be a public HTTPS origin without a path or query")
    return _safe_public_url(value.rstrip("/"))


def _municipal(params, stamp):
    _keys(params, {"mode", "platform", "portal_url", "query", "limit", "offset", "package_id", "resource_id"})
    platform = params.get("platform", "ckan")
    mode = params.get("mode", "search")
    limit = _integer(params.get("limit", 20), "limit")
    offset = _integer(params.get("offset", 0), "offset", 0, 100000)
    portal = params.get("portal_url", TORONTO)
    query_text = params.get("query", "")
    if query_text:
        _text(query_text, "query", 200)
    if platform == "socrata":
        if mode != "rows":
            raise _error("Socrata mode must be rows with an explicit resource_id")
        resource = _text(params.get("resource_id"), "Socrata resource_id", 9, r"[a-z0-9]{4}-[a-z0-9]{4}")
        url = _portal_url(portal) + "/resource/" + resource + ".json"
        query = {"$limit": limit, "$offset": offset, "$order": ":id"}
        if query_text:
            query["$q"] = query_text
        raw = _json_request(url, query)
        if not isinstance(raw, list) or len(raw) > limit or any(not isinstance(row, dict) for row in raw):
            raise _error("Socrata returned an unexpected bounded row array")
        records = [{"record_type": "municipal_row", "platform": platform, "resource_id": resource, "row": row} for row in raw]
    elif platform == "ckan":
        if mode == "search":
            action, query = "package_search", {"q": query_text, "rows": limit, "start": offset}
        elif mode == "package":
            action, query = "package_show", {"id": _text(params.get("package_id"), "package_id", pattern=r"[A-Za-z0-9_-]+")}
        elif mode == "rows":
            action, query = "datastore_search", {"resource_id": _text(params.get("resource_id"), "resource_id", pattern=r"[A-Za-z0-9_-]+"), "limit": limit, "offset": offset}
            if query_text:
                query["q"] = query_text
        else:
            raise _error("CKAN mode must be search, package or rows")
        url = _portal_url(portal) + "/api/3/action/" + action
        raw = _json_request(url, query)
        if not isinstance(raw, dict) or raw.get("success") is not True or not isinstance(raw.get("result"), dict):
            raise _error("CKAN returned an unsuccessful or invalid action response")
        result = raw["result"]
        if mode == "rows":
            rows = result.get("records")
            if not isinstance(rows, list) or len(rows) > limit or any(not isinstance(row, dict) for row in rows):
                raise _error("CKAN returned an unexpected bounded row array")
            records = [{"record_type": "municipal_row", "platform": platform, "resource_id": query["resource_id"], "row": row} for row in rows]
        else:
            datasets = [result] if mode == "package" else result.get("results")
            if not isinstance(datasets, list) or len(datasets) > limit or any(not isinstance(item, dict) for item in datasets):
                raise _error("CKAN returned unexpected dataset metadata")
            records = []
            for item in datasets:
                resources = item.get("resources", [])
                if not isinstance(resources, list) or len(resources) > 500:
                    raise _error("CKAN dataset resource list is invalid")
                records.append({"record_type": "municipal_dataset", "dataset_id": _text(item.get("id"), "dataset id"),
                                "name": item.get("name"), "title": item.get("title"), "license": item.get("license_id"),
                                "catalog_modified_at": item.get("metadata_modified"),
                                "resources": [{"id": resource.get("id"), "format": resource.get("format"), "url": _asset_url(resource.get("url"))}
                                              for resource in resources if isinstance(resource, dict)]})
    else:
        raise _error("Municipal platform must be ckan or socrata")
    return _receipt("municipal_open_data", url, query, records, raw, stamp, scope="bounded public municipal dataset metadata or rows",
                    warnings=["Each dataset has its own license, schema and revision policy. Catalog-modified timestamps are not row publication timestamps.",
                              "A single bounded page is retained; no claim of complete portal coverage or a frozen multi-page snapshot is made."])


def _patent_records(raw, limit):
    rows = raw.get("patentFileWrapperDataBag") if isinstance(raw, dict) else None
    if not isinstance(rows, list) or len(rows) > limit:
        raise _error("USPTO returned an unexpected bounded PatentDataResponse")
    records, seen = [], set()
    for row in rows:
        metadata = row.get("applicationMetaData") if isinstance(row, dict) else None
        number = row.get("applicationNumberText") if isinstance(row, dict) else None
        if not isinstance(metadata, dict):
            raise _error("USPTO application metadata is missing")
        if number is None:
            number = metadata.get("applicationNumberText")
        number = _text(number, "patent application number", 20, r"[0-9]{8,20}")
        if number in seen:
            raise _error("USPTO returned duplicate patent application identities")
        seen.add(number)
        records.append({"record_type": "patent_application", "application_number": number,
                        "title": metadata.get("inventionTitle"), "filing_date": metadata.get("filingDate"),
                        "publication_date": metadata.get("publicationDate"), "patent_number": metadata.get("patentNumber"),
                        "application_status": metadata.get("applicationStatusDescriptionText"),
                        "application_status_date": metadata.get("applicationStatusDate"), "metadata": metadata})
    return records


def import_uspto_json(text, *, retrieved_at=None):
    """Read a small authorized ODP JSON export without claiming verified origin."""
    if not isinstance(text, str) or len(text.encode("utf-8")) > MAX_BYTES:
        raise _error("USPTO JSON export must contain at most 8 MiB of UTF-8 text")
    try:
        raw = json.loads(text)
    except (ValueError, RecursionError):
        raise _error("Invalid USPTO JSON export") from None
    stamp = _instant(retrieved_at, "retrieved_at", False) if retrieved_at else datetime.now(timezone.utc).isoformat()
    records = _patent_records(raw, 100)
    return _receipt("uspto", "https://data.uspto.gov/", {"input_sha256": hashlib.sha256(text.encode()).hexdigest()}, records, raw, stamp,
                    method="IMPORT", scope="user-authorized ODP JSON export", warnings=["File origin and completeness are user supplied; the provider download was not independently verified."])


def _uspto(params, credentials, stamp):
    mode = params.get("mode", "search")
    if mode == "import":
        _keys(params, {"mode", "json_text"})
        if set(credentials) - {"api_key"}:
            raise _error("USPTO credentials accept api_key only")
        return _redact(import_uspto_json(params.get("json_text")), credentials)
    _keys(params, {"mode", "query", "application_number", "limit", "offset"})
    key = credentials.get("api_key")
    if set(credentials) != {"api_key"} or not isinstance(key, str) or not 3 <= len(key) <= 4096 or any(ord(c) < 33 or ord(c) > 126 for c in key):
        raise _error("Set up your own free USPTO ODP api_key before fetching patent metadata")
    headers = {"X-API-KEY": key}
    if mode == "application":
        number = _text(params.get("application_number"), "application_number", 20, r"[0-9]{8,20}")
        url, query, body = USPTO + "/" + number + "/meta-data", {}, None
        limit = 1
    elif mode == "search":
        limit = _integer(params.get("limit", 20), "limit")
        offset = _integer(params.get("offset", 0), "offset", 0, 100000)
        q = _text(params.get("query"), "query", 500)
        url, query = USPTO + "/search", {}
        body = {"q": q, "pagination": {"offset": offset, "limit": limit}}
    else:
        raise _error("USPTO mode must be search, application or import")
    raw = _json_request(url, query, headers, body)
    records = _patent_records(_redact(raw, credentials), limit)
    return _receipt("uspto", url, query, records, raw, stamp, credentials=credentials, method="POST" if body else "GET", body=body,
                    scope="bounded ODP patent application metadata", warnings=["A free personalized ODP key and eligible USPTO.gov account are required; filing/status dates do not establish historical public availability."])


def _opensky(params, credentials, stamp):
    _keys(params, {"bbox", "time", "limit"})
    if (credentials and set(credentials) != {"client_id", "client_secret"}) or any(not isinstance(value, str) or not 3 <= len(value) <= 4096 or any(ord(c) < 33 or ord(c) > 126 for c in value) for value in credentials.values()):
        raise _error("Use anonymous current states or a complete OpenSky OAuth client_id/client_secret pair; website passwords and legacy API keys are not accepted")
    west, south, east, north = _bbox(params.get("bbox"))
    if (east - west) * (north - south) > 100:
        raise _error("OpenSky bbox area must be at most 100 square degrees; split larger requests")
    limit = _integer(params.get("limit", 100), "limit", 1, 1000)
    query = {"lamin": south, "lomin": west, "lamax": north, "lomax": east}
    if "time" in params:
        if not credentials:
            raise _error("Anonymous OpenSky access supports current states only; add an OAuth client pair to request a recent past time")
        _epoch(params["time"], "time")
        query["time"] = params["time"]
    secrets, headers = dict(credentials), {}
    if credentials:
        token_raw = _bytes_request(OPENSKY_TOKEN, form={"grant_type": "client_credentials", **credentials}, maximum=65536)
        try:
            token = json.loads(token_raw)
        except (UnicodeError, ValueError, RecursionError):
            raise _error("OpenSky returned an invalid OAuth token response") from None
        access = token.get("access_token") if isinstance(token, dict) else None
        if not isinstance(access, str) or not 3 <= len(access) <= 16384 or any(ord(c) < 33 or ord(c) > 126 for c in access) or str(token.get("token_type", "bearer")).lower() != "bearer":
            raise _error("OpenSky did not issue a usable bearer token")
        secrets["access_token"] = access
        headers["Authorization"] = "Bearer " + access
    raw = _redact(_json_request(OPENSKY, query, headers), secrets)
    states = raw.get("states") if isinstance(raw, dict) else None
    if states is None and isinstance(raw, dict):
        states = []
    if not isinstance(states, list) or len(states) > 10000:
        raise _error("OpenSky returned an invalid or oversized state-vector response")
    response_time = _epoch(raw.get("time"), "OpenSky response time")
    records, seen = [], set()
    for state in states:
        if not isinstance(state, list) or not 17 <= len(state) <= 18:
            raise _error("OpenSky state-vector schema is invalid")
        icao = _text(state[0], "ICAO24", 6, r"[0-9a-fA-F]{6}").lower()
        if icao in seen:
            raise _error("OpenSky returned duplicate aircraft state identities")
        seen.add(icao)
        position_time, contact = _epoch(state[3], "position time", True), _epoch(state[4], "last contact", True)
        if any(value is not None and value > raw["time"] + 1 for value in (state[3], state[4])):
            raise _error("OpenSky position/contact time follows its response clock")
        longitude = _numeric(state[5], "longitude", -180, 180, True)
        latitude = _numeric(state[6], "latitude", -90, 90, True)
        if longitude is not None and latitude is not None and not (west <= longitude <= east and south <= latitude <= north):
            raise _error("OpenSky returned a position outside the requested area")
        if type(state[8]) is not bool or type(state[15]) is not bool:
            raise _error("OpenSky state flags must be booleans")
        records.append({"record_type": "aircraft_state", "icao24": icao, "callsign": state[1].strip() if isinstance(state[1], str) else None,
                        "origin_country": state[2], "event_time": position_time, "last_contact": contact, "response_time": response_time,
                        "longitude": longitude, "latitude": latitude, "barometric_altitude_m": _numeric(state[7], "barometric altitude", nullable=True),
                        "on_ground": state[8], "velocity_m_per_s": _numeric(state[9], "velocity", 0, nullable=True),
                        "true_track_degrees": _numeric(state[10], "track", 0, 360, True),
                        "vertical_rate_m_per_s": _numeric(state[11], "vertical rate", nullable=True),
                        "geometric_altitude_m": _numeric(state[13], "geometric altitude", nullable=True), "position_source": _integer(state[16], "position_source", 0, 3)})
    result = _receipt("opensky", OPENSKY, query, records[:limit], raw, stamp, credentials=secrets,
                      scope="bounded state-vector snapshot, not flight/cargo demand", warnings=[
                          "OpenSky requires a written agreement for operational REST API integration and any commercial/for-profit use; free research access does not authorize automated financial use.",
                          "ADS-B coverage is incomplete. Position/contact/response clocks are distinct and are not publication timestamps."])
    result["provenance"].update(returned_states=min(len(records), limit), matching_states=len(records), truncated=len(records) > limit,
                                authentication="oauth_client_credentials" if credentials else "anonymous_current_states")
    if len(records) > limit:
        result["warnings"].append("Normalized states were limited by the requested output limit; the bounded raw snapshot is retained.")
    return result


def fetch(source_id, params=None, credentials=None):
    params = {} if params is None else params
    credentials = {} if credentials is None else credentials
    if not isinstance(source_id, str) or source_id not in SOURCE_IDS:
        raise _error("Unknown free geospatial/public-data source")
    if not isinstance(params, dict) or not isinstance(credentials, dict):
        raise _error("Parameters and credentials must be objects")
    try:
        if len(json.dumps(params, allow_nan=False)) > 16384:
            raise _error("Query parameters exceed their size limit")
        if source_id not in {"uspto", "opensky"} and credentials:
            raise _error("This public metadata endpoint requires no credentials")
        stamp = datetime.now(timezone.utc).isoformat()
        if source_id in STAC:
            return _stac(source_id, params, stamp)
        if source_id == "nasa_earthdata":
            return _nasa(params, stamp)
        if source_id == "municipal_open_data":
            return _municipal(params, stamp)
        if source_id == "uspto":
            return _uspto(params, credentials, stamp)
        return _opensky(params, credentials, stamp)
    except (KeyError, TypeError, AttributeError, OverflowError, RecursionError, ET.ParseError, UnicodeError):
        raise _error("Provider response did not match the expected schema; no observations were accepted") from None
    except ValueError as exc:
        from .connectors import ConnectorError
        if isinstance(exc, ConnectorError):
            raise
        raise _error("Provider response or query contained invalid values; no observations were accepted") from None
