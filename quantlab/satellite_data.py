"""Public scene discovery, bounded spectral AOIs and NASA imagery metadata."""
from __future__ import annotations

import base64
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import re
import struct
from urllib import parse
import xml.etree.ElementTree as ET

from .connectors import ConnectorError
from .free_geospatial_data import _bbox, _bytes_request, _day, _integer, _instant, _json_request, _keys, _text

SOURCE_IDS = {"planetary_computer", "nasa_cmr", "nasa_earthdata"}
PC = "https://planetarycomputer.microsoft.com/api/stac/v1"
RASTER = "https://planetarycomputer.microsoft.com/api/data/v1"
GIBS = "https://gibs.earthdata.nasa.gov/wms/epsg4326/best/wms.cgi"
CMR = "https://cmr.earthdata.nasa.gov/search"
MAX_BYTES = 8 * 1024 * 1024


def supports(source_id, params=None):
    return source_id in {"planetary_computer", "nasa_cmr"} or source_id == "nasa_earthdata" and (params or {}).get("mode") in {"gibs_layers", "gibs_image"}


def _result(source, url, query, rows, raw, *, scope, warnings=(), **provenance):
    stamp = datetime.now(timezone.utc).isoformat()
    for row in rows:
        row.update(source_id=source, retrieved_at=stamp, known_from=stamp, available_at=None)
        row.setdefault("event_time", None)
    return {"source_id": source, "fetched_at": stamp, "records": rows, "raw": raw,
            "request": {"url": url, "params": query, "method": "GET"},
            "warnings": ["Acquisition, composite-period and revision dates are not historical first-publication evidence.", *warnings],
            "provenance": {"scope": scope, "schema_validated": True, "validated_empty_response": not rows,
                           "provider_origin_verified": True, "complete_archive": False,
                           "module_hashes": {name: hashlib.sha256((Path(__file__).parent / name).read_bytes()).hexdigest() for name in ("satellite_data.py", "free_geospatial_data.py")}, **provenance}}


def _dates(params, maximum=366, required=False):
    start, end = params.get("start"), params.get("end")
    if start is None and end is None and not required:
        return None
    start, end = _day(start, "start"), _day(end, "end")
    if not 0 <= (datetime.fromisoformat(end) - datetime.fromisoformat(start)).days <= maximum:
        raise ConnectorError(f"Choose increasing dates within {maximum} days")
    return start + "T00:00:00Z", end + "T23:59:59Z"


def _xml(data):
    text = data.decode("utf-8-sig") if isinstance(data, bytes) else data
    if re.search(r"<!\s*(?:DOCTYPE|ENTITY)\b", text, re.I):
        raise ConnectorError("XML document declarations/entities are refused")
    return ET.fromstring(text)


def _tiff_info(data):
    """Read bounded TIFF directory metadata; do not infer a transform from a filename."""
    if len(data) < 8 or data[:2] not in (b"II", b"MM"):
        raise ConnectorError("Raster service did not return a TIFF")
    endian = "<" if data[:2] == b"II" else ">"
    def unpack(fmt, offset):
        size = struct.calcsize(endian + fmt)
        if not 0 <= offset <= len(data) - size:
            raise ConnectorError("TIFF metadata points outside its bounded file")
        return struct.unpack_from(endian + fmt, data, offset)
    if unpack("H", 2)[0] != 42:
        raise ConnectorError("Only bounded classic GeoTIFF output is supported")
    offset = unpack("I", 4)[0]
    count = unpack("H", offset)[0]
    if count > 512:
        raise ConnectorError("TIFF directory exceeds its metadata bound")
    formats = {1: ("B", 1), 2: ("B", 1), 3: ("H", 2), 4: ("I", 4), 5: ("I", 8), 6: ("b", 1), 7: ("B", 1), 8: ("h", 2), 9: ("i", 4), 10: ("i", 8), 11: ("f", 4), 12: ("d", 8)}
    retained = {256, 257, 258, 259, 262, 273, 277, 279, 284, 324, 325, 338, 339, 33550, 33922, 34264, 34735, 42113}
    tags = {}
    for index in range(count):
        position = offset + 2 + index * 12
        tag, kind, length, pointer = unpack("HHII", position)
        if tag not in retained:
            continue
        if kind not in formats or not 1 <= length <= 4096:
            raise ConnectorError("Unsupported/oversized TIFF metadata field")
        fmt, size = formats[kind]
        location = position + 8 if size * length <= 4 else pointer
        if kind == 2:
            values = bytes(unpack(str(length) + "B", location)).rstrip(b"\x00").decode("ascii")
        elif kind in (5, 10):
            values = list(unpack(str(length * 2) + fmt, location))
        else:
            values = list(unpack(str(length) + fmt, location))
        tags[tag] = values
    width, height = tags.get(256, [0])[0], tags.get(257, [0])[0]
    if not 1 <= width <= 1024 or not 1 <= height <= 1024:
        raise ConnectorError("TIFF dimensions exceed the requested bounded AOI")
    positions, lengths = (tags.get(324), tags.get(325)) if 324 in tags else (tags.get(273), tags.get(279))
    if not positions or not lengths or len(positions) != len(lengths) or any(not 0 < size <= len(data) or not 0 <= position <= len(data) - size for position, size in zip(positions, lengths)):
        raise ConnectorError("TIFF pixel blocks are missing or outside the returned file")
    directory = tags.get(34735, [])
    if len(directory) < 4 or len(directory) != 4 + 4 * directory[3]:
        raise ConnectorError("Raster service returned no valid GeoTIFF key directory")
    keys = {directory[i]: directory[i + 3] for i in range(4, len(directory), 4) if directory[i + 1] == 0 and directory[i + 2] == 1}
    if keys.get(2048) != 4326 or keys.get(1025) not in (1, 2):
        raise ConnectorError("AOI GeoTIFF is not in the explicitly requested WGS84 geographic grid")
    if 34264 in tags:
        matrix = tags[34264]
        if len(matrix) != 16 or matrix[12:] != [0, 0, 0, 1]:
            raise ConnectorError("TIFF transform is not a supported affine grid")
        transform = [matrix[3], matrix[0], matrix[1], matrix[7], matrix[4], matrix[5]]
    else:
        scale, ties = tags.get(33550, []), tags.get(33922, [])
        if len(scale) < 2 or len(ties) < 6 or len(ties) % 6 or scale[0] <= 0 or scale[1] <= 0:
            raise ConnectorError("AOI GeoTIFF has no valid scale/tiepoint transform")
        origin = [ties[3] - ties[0] * scale[0], ties[4] + ties[1] * scale[1]]
        for index in range(6, len(ties), 6):
            candidate = [ties[index + 3] - ties[index] * scale[0], ties[index + 4] + ties[index + 1] * scale[1]]
            if any(abs(a - b) > 1e-8 for a, b in zip(candidate, origin)):
                raise ConnectorError("TIFF tiepoints disagree on their affine grid")
        transform = [origin[0], scale[0], 0, origin[1], 0, -scale[1]]
    if not all(math.isfinite(value) for value in transform):
        raise ConnectorError("TIFF transform contains nonfinite coordinates")
    if keys[1025] == 2:
        transform[0] -= (transform[1] + transform[2]) / 2
        transform[3] -= (transform[4] + transform[5]) / 2
    corners = [(transform[0] + x * transform[1] + y * transform[2], transform[3] + x * transform[4] + y * transform[5]) for x, y in ((0, 0), (width, 0), (0, height), (width, height))]
    bbox = [min(p[0] for p in corners), min(p[1] for p in corners), max(p[0] for p in corners), max(p[1] for p in corners)]
    return {"width": width, "height": height, "samples_per_pixel": tags.get(277, [1])[0], "bits_per_sample": tags.get(258, [1]),
            "sample_format": tags.get(339, [1]), "extra_samples": tags.get(338, []), "nodata": tags.get(42113),
            "bbox": bbox, "georeferencing": {"crs": "EPSG:4326", "gdal_geotransform": transform, "pixel_origin": "outer upper-left edge", "basis": "returned GeoTIFF tags", "raster_type": "area" if keys[1025] == 1 else "point"}}


def _pc_item(collection, identifier):
    url = PC + "/collections/" + collection + "/items/" + parse.quote(identifier, safe="")
    item = _json_request(url)
    if not isinstance(item, dict) or item.get("type") != "Feature" or item.get("id") != identifier or item.get("collection") != collection or not isinstance(item.get("assets"), dict) or not isinstance(item.get("properties"), dict):
        raise ConnectorError("STAC returned a different or malformed scene identity")
    return item


def _scene_row(item):
    return {"record_type": "satellite_scene", "item_id": item["id"], "collection": item.get("collection"), "event_time": _instant(item["properties"].get("datetime"), "acquisition time"),
            "bbox": item.get("bbox"), "geometry": item.get("geometry"), "properties": item["properties"], "assets": item["assets"],
            "catalog_updated_at": item["properties"].get("updated"), "cloud_cover_scene_percent": item["properties"].get("eo:cloud_cover")}


def _sentinel_calibration(item, asset):
    if item.get("collection") != "sentinel-2-l2a" or not re.fullmatch(r"B(?:0[1-9]|1[12]|8A)", asset):
        raise ConnectorError("Reflectance conversion currently requires a Sentinel-2 L2A spectral band")
    metadata = item["assets"].get("product-metadata", {})
    unsigned = metadata.get("href")
    if not isinstance(unsigned, str):
        raise ConnectorError("Scene has no product calibration metadata")
    original = parse.urlsplit(unsigned)
    if original.scheme != "https" or original.hostname != "sentinel2l2a01.blob.core.windows.net" or original.port not in (None, 443) or original.username or original.password or original.query or original.fragment or not original.path.startswith("/sentinel2-l2/") or not original.path.endswith("/MTD_MSIL2A.xml"):
        raise ConnectorError("Calibration metadata is outside the approved public Sentinel container")
    expected_product = item["properties"].get("s2:product_uri")
    if not isinstance(expected_product, str) or "/" + expected_product + "/" not in original.path:
        raise ConnectorError("Calibration metadata URL does not identify this exact Sentinel product")
    signed = _json_request("https://planetarycomputer.microsoft.com/api/sas/v1/sign", {"href": unsigned})
    href = signed.get("href") if isinstance(signed, dict) else None
    if not isinstance(href, str) or len(href) > 8192:
        raise ConnectorError("Public metadata signer returned an invalid response")
    target = parse.urlsplit(href)
    values = parse.parse_qs(target.query, strict_parsing=True)
    if target.scheme != original.scheme or target.netloc != original.netloc or target.path != original.path or target.fragment or not values.get("sig") or len(values.get("sp", [])) != 1 or set(values["sp"][0]) - {"r", "l"} or "r" not in values["sp"][0]:
        raise ConnectorError("Metadata signing changed source identity or requested non-read permissions")
    expiry = _instant(signed.get("msft:expiry"), "public token expiry", nullable=False)
    if datetime.fromisoformat(expiry) <= datetime.now(timezone.utc):
        raise ConnectorError("Public metadata token is expired")
    try:
        data = _bytes_request(href, maximum=2 * 1024 * 1024, accept="application/xml")
    except Exception:
        raise ConnectorError("Public scene calibration metadata could not be retrieved; no signed URL was retained") from None
    root = _xml(data)
    products = [(element.text or "").strip() for element in root.iter() if element.tag.rsplit("}", 1)[-1] in {"PRODUCT_URI", "PRODUCT_URI_2A"}]
    if expected_product not in products:
        raise ConnectorError("Calibration XML belongs to a different Sentinel product")
    quantification, offsets, physical = [], {}, {}
    for element in root.iter():
        tag = element.tag.rsplit("}", 1)[-1]
        if tag == "BOA_QUANTIFICATION_VALUE":
            quantification.append(float(element.text))
        elif tag == "BOA_ADD_OFFSET":
            offsets[element.attrib["band_id"]] = float(element.text)
        elif tag == "Spectral_Information":
            physical[element.attrib["physicalBand"].replace("B0", "B")] = element.attrib["bandId"]
    band = physical.get(asset.replace("B0", "B"))
    if len(quantification) != 1 or not math.isfinite(quantification[0]) or quantification[0] <= 0 or band not in offsets or not math.isfinite(offsets[band]):
        raise ConnectorError("Product XML does not establish this band's BOA calibration; no offset is guessed")
    calibration = {"kind": "bottom_of_atmosphere_reflectance", "unit": "1", "quantification_value": quantification[0], "add_offset_dn": offsets[band],
                   "scale": 1 / quantification[0], "offset": offsets[band] / quantification[0], "band_id": band,
                   "metadata_url": unsigned, "metadata_sha256": hashlib.sha256(data).hexdigest(), "formula": "(DN + add_offset_dn) / quantification_value"}
    return calibration, data.decode("utf-8-sig")


def _pc(params):
    mode = params.get("mode", "search")
    if mode in {"collections", "search", "item"}:
        _keys(params, {"mode", "collection", "item_id", "bbox", "start", "end", "max_cloud_cover", "limit"})
        limit = _integer(params.get("limit", 20), "limit", 1, 100)
        if mode == "collections":
            _keys(params, {"mode", "limit"})
            url, query = PC + "/collections", {}
            raw = _json_request(url)
            if not isinstance(raw, dict) or not isinstance(raw.get("collections"), list):
                raise ConnectorError("STAC did not return collections")
            rows = [{"record_type": "satellite_collection", **item} for item in raw["collections"][:limit]]
            return _result("planetary_computer", url, query, rows, raw, scope="Public Planetary Computer collection metadata", has_more=len(raw["collections"]) > limit)
        collection = _text(params.get("collection", "sentinel-2-l2a"), "collection", pattern=r"[A-Za-z0-9_-]+")
        if mode == "item":
            _keys(params, {"mode", "collection", "item_id"})
            identifier = _text(params.get("item_id"), "item_id", 300, r"[A-Za-z0-9][A-Za-z0-9_.:+-]*")
            item = _pc_item(collection, identifier)
            return _result("planetary_computer", PC + "/collections/" + collection + "/items/" + identifier, params, [_scene_row(item)], item, scope="Exact public STAC scene identity")
        if "item_id" in params:
            raise ConnectorError("Use item mode for an exact scene ID")
        bounds, dates = _bbox(params.get("bbox")), _dates(params, required=True)
        query = {"collections": collection, "bbox": ",".join(map(str, bounds)), "datetime": "/".join(dates), "limit": limit}
        if "max_cloud_cover" in params:
            cloud = params["max_cloud_cover"]
            if type(cloud) not in (int, float) or not math.isfinite(cloud) or not 0 <= cloud <= 100:
                raise ConnectorError("max_cloud_cover must be within 0–100")
            query["query"] = json.dumps({"eo:cloud_cover": {"lte": cloud}}, separators=(",", ":"))
        url = PC + "/search"
        raw = _json_request(url, query)
        if not isinstance(raw, dict) or raw.get("type") != "FeatureCollection" or not isinstance(raw.get("features"), list) or len(raw["features"]) > limit:
            raise ConnectorError("STAC search did not return a feature collection")
        rows = [_scene_row(item) for item in raw["features"]]
        return _result("planetary_computer", url, query, rows, raw, scope="Bounded public STAC scene search", has_more=any(link.get("rel") == "next" for link in raw.get("links", [])))
    if mode != "aoi":
        raise ConnectorError("Planetary Computer mode must be collections, search, item or aoi")
    return _pc_aoi(params)


def _pc_aoi(params):
    _keys(params, {"mode", "collection", "item_id", "assets", "bbox", "width", "height", "calibration", "resampling"})
    collection = _text(params.get("collection", "sentinel-2-l2a"), "collection", pattern=r"[A-Za-z0-9_-]+")
    identifier = _text(params.get("item_id"), "item_id", 300, r"[A-Za-z0-9][A-Za-z0-9_.:+-]*")
    assets = params.get("assets")
    if not isinstance(assets, list) or not 1 <= len(assets) <= 4 or len(set(assets)) != len(assets):
        raise ConnectorError("Choose 1–4 explicit single-band data assets")
    assets = [_text(asset, "asset", 60, r"[A-Za-z][A-Za-z0-9_]*") for asset in assets]
    bounds = _bbox(params.get("bbox"))
    width, height = _integer(params.get("width", 256), "width", 16, 1024), _integer(params.get("height", 256), "height", 16, 1024)
    calibration_mode, resampling = params.get("calibration", "none"), params.get("resampling", "nearest")
    if calibration_mode not in {"none", "reflectance"} or resampling not in {"nearest", "bilinear", "average"}:
        raise ConnectorError("Choose calibration none|reflectance and resampling nearest|bilinear|average")
    if calibration_mode == "reflectance" and len(assets) != 1:
        raise ConnectorError("Calibrated AOIs use one spectral band per request; pair identical scene/grid requests explicitly")
    item = _pc_item(collection, identifier)
    for asset in assets:
        metadata = item["assets"].get(asset)
        if not isinstance(metadata, dict) or "data" not in metadata.get("roles", []) or "visual" in metadata.get("roles", []):
            raise ConnectorError("AOI asset must be a numeric data band, not a stretched preview")
    scene_bounds = item.get("bbox", [])
    if len(scene_bounds) != 4 or bounds[2] <= scene_bounds[0] or bounds[0] >= scene_bounds[2] or bounds[3] <= scene_bounds[1] or bounds[1] >= scene_bounds[3]:
        raise ConnectorError("Requested AOI does not intersect the selected scene")
    info = _json_request(RASTER + "/item/info", {"collection": collection, "item": identifier, "assets": assets})
    sizes = {"uint8": 1, "int8": 1, "uint16": 2, "int16": 2, "uint32": 4, "int32": 4, "float32": 4, "float64": 8}
    if not isinstance(info, dict) or any(not isinstance(info.get(asset), dict) or info[asset].get("count") != 1 or info[asset].get("dtype") not in sizes for asset in assets):
        raise ConnectorError("Raster metadata does not identify supported single-band source arrays")
    byte_size = 8 if calibration_mode == "reflectance" else max(sizes[info[asset]["dtype"]] for asset in assets)
    if width * height * (len(assets) + 1) * byte_size > 6 * 1024 * 1024:
        raise ConnectorError("Requested pixel/band shape exceeds the bounded output budget; reduce AOI dimensions or band count")
    query = [("collection", collection), ("item", identifier), ("coord_crs", "EPSG:4326"), ("dst_crs", "EPSG:4326"), ("return_mask", "true"), ("resampling", resampling), ("reproject", resampling)]
    calibration, calibration_xml = None, None
    if calibration_mode == "reflectance":
        calibration, calibration_xml = _sentinel_calibration(item, assets[0])
        expression = f"({assets[0]}+({calibration['add_offset_dn']:g}))/{calibration['quantification_value']:g}"
        query.extend([("expression", expression), ("asset_as_band", "true")])
    else:
        query.extend(("assets", asset) for asset in assets)
    url = RASTER + "/item/bbox/" + ",".join(format(x, ".12g") for x in bounds) + f"/{width}x{height}.tif"
    data = _bytes_request(url, query, maximum=MAX_BYTES, accept="image/tiff")
    image = _tiff_info(data)
    if (image["width"], image["height"]) != (width, height) or image["samples_per_pixel"] != len(assets) + 1 or not image["extra_samples"]:
        raise ConnectorError("Raster shape/bands/mask do not match the explicit AOI request")
    if any(abs(a - b) > 1e-7 for a, b in zip(bounds, image["bbox"])):
        raise ConnectorError("Returned GeoTIFF bounds do not match the requested AOI")
    row = {"record_type": "satellite_spectral_aoi", "collection": collection, "item_id": identifier, "assets": assets, "event_time": _instant(item["properties"].get("datetime"), "acquisition time"),
           "data_kind": "bottom_of_atmosphere_reflectance" if calibration else "stored_numeric_band_values", "units": "1" if calibration else "source storage units; inspect asset metadata",
           "calibration": calibration, "mask_band": len(assets) + 1, "resampling": resampling, "requested_bbox": bounds, **image,
           "media_type": "image/tiff", "image_sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data), "scene_cloud_cover_percent": item["properties"].get("eo:cloud_cover"),
           "source_band_metadata": {asset: item["assets"][asset] for asset in assets}, "raster_source_info": info}
    raw = {"image_base64": base64.b64encode(data).decode("ascii"), "mime_type": "image/tiff", **row, "scene": item, "calibration_xml": calibration_xml}
    retained_query = dict(query)
    if calibration_mode == "none":
        retained_query["assets"] = assets
    return _result("planetary_computer", url, retained_query, [row], raw, scope="Server-side bounded numeric GeoTIFF AOI; no full-scene download",
                   warnings=["The final band is an explicit validity mask, not another spectral measurement. Apply cloud/shadow/quality masks separately; scene cloud percentage is not AOI quality.", "Resolution is the requested resampled grid. No object/car counts or issuer ownership are inferred."])


def _cmr(params):
    _keys(params, {"mode", "keyword", "short_name", "version", "provider", "collection_concept_id", "concept_id", "granule_ur", "platform", "instrument", "processing_level_id", "bbox", "start", "end", "limit", "page", "cloud_cover", "day_night_flag"})
    mode = params.get("mode", "collections")
    if mode not in {"collections", "granules"}:
        raise ConnectorError("CMR mode must be collections or granules")
    query = {"page_size": _integer(params.get("limit", 20), "limit", 1, 100), "page_num": _integer(params.get("page", 1), "page", 1, 1000)}
    for key in ("keyword", "short_name", "version", "provider", "collection_concept_id", "concept_id", "granule_ur", "platform", "instrument", "processing_level_id"):
        if key in params:
            query[key] = _text(params[key], key, 300)
    if mode == "granules" and not any(key in params for key in ("collection_concept_id", "short_name", "concept_id", "provider")):
        raise ConnectorError("Constrain granule searches by collection, short name, concept or provider")
    if mode == "collections" and set(params) & {"collection_concept_id", "granule_ur", "cloud_cover", "day_night_flag"}:
        raise ConnectorError("Granule-specific filters require granules mode")
    dates = _dates(params, 366 if mode == "granules" else 36600)
    if dates:
        query["temporal"] = ",".join(dates)
    if "bbox" in params:
        query["bounding_box"] = ",".join(map(str, _bbox(params["bbox"])))
    if "cloud_cover" in params:
        values = params["cloud_cover"]
        if not isinstance(values, list) or len(values) != 2 or any(type(value) not in (int, float) or not math.isfinite(value) for value in values) or not 0 <= values[0] <= values[1] <= 100:
            raise ConnectorError("cloud_cover must be increasing minimum/maximum percentages")
        query["cloud_cover"] = ",".join(map(str, values))
    if "day_night_flag" in params:
        query["day_night_flag"] = _text(params["day_night_flag"], "day/night", pattern=r"DAY|NIGHT|BOTH|UNSPECIFIED")
    url = CMR + "/" + mode + ".umm_json"
    raw = _json_request(url, query)
    if not isinstance(raw, dict) or type(raw.get("hits")) is not int or raw["hits"] < 0 or not isinstance(raw.get("items"), list) or len(raw["items"]) > query["page_size"]:
        raise ConnectorError("CMR did not return the expected bounded UMM response")
    rows = []
    for item in raw["items"]:
        meta, umm = item.get("meta"), item.get("umm")
        if not isinstance(meta, dict) or not isinstance(umm, dict) or not isinstance(meta.get("concept-id"), str):
            raise ConnectorError("CMR result is missing its concept identity or UMM metadata")
        temporal = umm.get("TemporalExtent", {}) if mode == "granules" else {}
        interval = temporal.get("RangeDateTime", {})
        event = temporal.get("SingleDateTime") or interval.get("BeginningDateTime")
        rectangles = umm.get("SpatialExtent", {}).get("HorizontalSpatialDomain", {}).get("Geometry", {}).get("BoundingRectangles", [])
        bboxes = [[value.get("WestBoundingCoordinate"), value.get("SouthBoundingCoordinate"), value.get("EastBoundingCoordinate"), value.get("NorthBoundingCoordinate")] for value in rectangles]
        links = [{key: value for key, value in link.items()} for link in umm.get("RelatedUrls", []) if isinstance(link, dict)]
        row = {"record_type": "cmr_" + mode, "concept_id": meta["concept-id"], "provider_id": meta.get("provider-id"), "revision_id": meta.get("revision-id"),
               "provider_revision_at": meta.get("revision-date"), "native_id": meta.get("native-id"), "title": umm.get("EntryTitle") or umm.get("GranuleUR"),
               "short_name": umm.get("ShortName") or umm.get("CollectionReference", {}).get("ShortName"), "version": umm.get("Version") or umm.get("CollectionReference", {}).get("Version"),
               "event_time": _instant(event, "granule acquisition time") if event else None, "coverage_end": interval.get("EndingDateTime"),
               "spatial_bboxes": bboxes, "related_urls": links, "metadata": umm, "provider_metadata": meta}
        if len(bboxes) == 1 and all(type(value) in (int, float) and math.isfinite(value) for value in bboxes[0]):
            west, south, east, north = bboxes[0]
            if -180 <= west < east <= 180 and -90 <= south < north <= 90:
                row.update(bbox=bboxes[0], geometry={"type": "Polygon", "coordinates": [[[west, south], [east, south], [east, north], [west, north], [west, south]]]})
        rows.append(row)
    has_more = query["page_num"] * query["page_size"] < raw["hits"]
    return _result("nasa_cmr", url, query, rows, raw, scope="NASA CMR structured UMM metadata and exact file references", total_results=raw["hits"], has_more=has_more,
                   warnings=["Metadata access is public; related science-file links may require free Earthdata Login or provider-specific access. No referenced granule is downloaded or assumed calibrated.", "Granule time may identify a multi-day composite period. Collection extent is not a single observation and CMR revision time is not first publication."])


def _gibs_layers():
    data = _bytes_request(GIBS, {"SERVICE": "WMS", "REQUEST": "GetCapabilities", "VERSION": "1.3.0"}, maximum=MAX_BYTES, accept="application/xml")
    root = _xml(data)
    if root.tag.rsplit("}", 1)[-1] != "WMS_Capabilities":
        raise ConnectorError("GIBS did not return WMS capabilities")
    rows = []
    for layer in root.iter():
        if layer.tag.rsplit("}", 1)[-1] != "Layer":
            continue
        fields = {child.tag.rsplit("}", 1)[-1]: child.text for child in layer}
        if not fields.get("Name"):
            continue
        dimensions, styles, crs = [], [], []
        for child in layer:
            tag = child.tag.rsplit("}", 1)[-1]
            if tag == "Dimension":
                dimensions.append({**child.attrib, "values": child.text or ""})
            elif tag == "Style":
                style = {node.tag.rsplit("}", 1)[-1]: node.text for node in child if node.tag.rsplit("}", 1)[-1] != "LegendURL"}
                style["legends"] = [{"width": node.attrib.get("width"), "height": node.attrib.get("height"), "url": next((item.attrib.get("{http://www.w3.org/1999/xlink}href") for item in node.iter() if item.tag.rsplit("}", 1)[-1] == "OnlineResource"), None)} for node in child if node.tag.rsplit("}", 1)[-1] == "LegendURL"]
                styles.append(style)
            elif tag == "CRS":
                crs.append(child.text)
        rows.append({"record_type": "gibs_layer", "layer": fields["Name"], "title": fields.get("Title"), "abstract": fields.get("Abstract"), "dimensions": dimensions, "styles": styles, "declared_crs": crs})
    return rows, data.decode("utf-8-sig")


def _gibs_date_allowed(day, values):
    requested = datetime.fromisoformat(day).date()
    for span in values.split(","):
        parts = span.strip().split("/")
        if len(parts) == 1 and parts[0][:10] == day:
            return True
        if len(parts) != 3:
            continue
        try:
            first, last = datetime.fromisoformat(parts[0][:10]).date(), datetime.fromisoformat(parts[1][:10]).date()
        except ValueError:
            continue
        period = re.fullmatch(r"P([1-9][0-9]*)([DMY])", parts[2])
        if not first <= requested <= last or not period:
            continue
        count, unit = int(period[1]), period[2]
        if unit == "D" and (requested - first).days % count == 0:
            return True
        if unit == "M" and requested.day == first.day and ((requested.year - first.year) * 12 + requested.month - first.month) % count == 0:
            return True
        if unit == "Y" and (requested.month, requested.day) == (first.month, first.day) and (requested.year - first.year) % count == 0:
            return True
    return False


def _gibs(params):
    mode = params.get("mode")
    if mode == "gibs_layers":
        _keys(params, {"mode", "query", "limit", "offset"})
        query = params.get("query", "")
        if query:
            _text(query, "layer query", 100)
        limit, offset = _integer(params.get("limit", 25), "limit", 1, 250), _integer(params.get("offset", 0), "offset", 0, 10000)
        layers, xml = _gibs_layers()
        matching = [row for row in layers if query.casefold() in (row["layer"] + " " + (row["title"] or "") + " " + (row["abstract"] or "")).casefold()]
        return _result("nasa_earthdata", GIBS, {"mode": mode, "query": query, "offset": offset}, matching[offset:offset + limit], {"capabilities_xml": xml},
                       scope="NASA GIBS declared layers/styles/time dimensions", matching_layers=len(matching), has_more=offset + limit < len(matching), warnings=["GIBS map pixels are rendered browse imagery, not source-band physical measurements."])
    _keys(params, {"mode", "layer", "date", "bbox", "width", "height", "style"})
    layer_name = _text(params.get("layer"), "layer", 200, r"[A-Za-z0-9_-]+")
    bounds = _bbox(params.get("bbox"))
    width, height = _integer(params.get("width", 512), "width", 16, 1024), _integer(params.get("height", 512), "height", 16, 1024)
    layers, xml = _gibs_layers()
    selected = next((row for row in layers if row["layer"] == layer_name), None)
    if selected is None:
        raise ConnectorError("Requested GIBS layer is not declared in the current official capabilities")
    time = next((value for value in selected["dimensions"] if value.get("name") == "time"), None)
    day = _day(params["date"], "date") if params.get("date") is not None else None
    if time and (day is None or not _gibs_date_allowed(day, time["values"])):
        raise ConnectorError("Choose an explicit date declared in this layer's time dimension; no nearest date is guessed")
    if not time and day:
        raise ConnectorError("This static layer has no time dimension; omit date")
    style = params.get("style", "")
    if style and style not in {value.get("Name") for value in selected["styles"]}:
        raise ConnectorError("Choose a style declared for this GIBS layer")
    query = {"SERVICE": "WMS", "VERSION": "1.1.1", "REQUEST": "GetMap", "LAYERS": layer_name, "STYLES": style, "SRS": "EPSG:4326", "BBOX": ",".join(map(str, bounds)), "WIDTH": width, "HEIGHT": height, "FORMAT": "image/png", "TRANSPARENT": "TRUE"}
    if day:
        query["TIME"] = day
    data = _bytes_request(GIBS, query, maximum=MAX_BYTES, accept="image/png")
    if len(data) < 33 or data[:8] != b"\x89PNG\r\n\x1a\n" or data[12:16] != b"IHDR" or struct.unpack(">II", data[16:24]) != (width, height):
        raise ConnectorError("GIBS did not return a PNG of the requested dimensions")
    row = {"record_type": "gibs_rendered_aoi", "layer": layer_name, "requested_date": day, "event_time": None, "bbox": bounds, "width": width, "height": height,
           "media_type": "image/png", "bytes": len(data), "image_sha256": hashlib.sha256(data).hexdigest(), "data_kind": "rendered_browse_colors_not_physical_band_values",
           "layer_metadata": selected, "georeferencing": {"crs": "EPSG:4326", "gdal_geotransform": [bounds[0], (bounds[2] - bounds[0]) / width, 0, bounds[3], 0, -(bounds[3] - bounds[1]) / height], "pixel_origin": "outer upper-left edge", "basis": "explicit WMS GetMap output-grid contract; not native granule transform"}}
    return _result("nasa_earthdata", GIBS, query, [row], {"image_base64": base64.b64encode(data).decode("ascii"), "mime_type": "image/png", **row, "capabilities_xml": xml},
                   scope="NASA GIBS bounded declared-layer/time/AOI rendered image", warnings=["Requested WMS date is not proof of each contributing acquisition; layers can be composites. Colors are display products and must not be interpreted as calibrated radiance/reflectance or vehicle detections."])


def fetch(source_id, params=None, credentials=None):
    params = {} if params is None else params
    if not isinstance(params, dict) or not supports(source_id, params) or credentials:
        raise ConnectorError("Unsupported public satellite request; these interfaces require no user credentials")
    try:
        if len(json.dumps(params, allow_nan=False)) > 16384:
            raise ConnectorError("Satellite query exceeds 16 KiB")
        result = _pc(params) if source_id == "planetary_computer" else _cmr(params) if source_id == "nasa_cmr" else _gibs(params)
        json.dumps(result, allow_nan=False)
        return result
    except ConnectorError:
        raise
    except Exception:
        raise ConnectorError("Satellite response did not match its documented schema; no data was accepted") from None
