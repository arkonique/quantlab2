"""Public roadway camera metadata and bounded still images; no private CCTV."""
from __future__ import annotations

import base64
from datetime import datetime, timezone
import hashlib
from pathlib import Path
import re
import struct
from urllib.parse import urlsplit

from .connectors import ConnectorError, _request, _scrub
from .free_geospatial_data import _bbox, _bytes_request, _numeric, _receipt

SOURCE_IDS = {"tfl", "ontario_511"}
MODES = {"cameras", "camera_image"}
ENDPOINTS = {"tfl": "https://api.tfl.gov.uk/Place/Type/JamCam", "ontario_511": "https://511on.ca/api/v2/get/cameras"}


def _id(value, name):
    if type(value) is int and value > 0:
        return str(value)
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,99}", value):
        raise ConnectorError("Invalid " + name)
    return value


def _image_url(source, value, camera_id=None):
    if not isinstance(value, str) or len(value) > 1000:
        return None
    try:
        url = urlsplit(value)
        if url.scheme != "https" or url.username or url.password or url.port not in (None, 443) or url.query or url.fragment:
            return None
        if source == "tfl":
            if url.hostname != "s3-eu-west-1.amazonaws.com" or not re.fullmatch(r"/jamcams\.tfl\.gov\.uk/[0-9]{5}\.[0-9]{5}\.jpg", url.path):
                return None
            if camera_id and camera_id != "JamCams_" + url.path.rsplit("/", 1)[1][:-4]:
                return None
        elif url.hostname not in {"511on.ca", "www.511on.ca"} or not re.fullmatch(r"/map/Cctv/[0-9]{1,12}", url.path):
            return None
        return value
    except ValueError:
        return None


def _rows(source, raw):
    if not isinstance(raw, list) or len(raw) > 5000:
        raise ConnectorError("Camera API returned an unexpected or oversized metadata array")
    rows, seen = [], set()
    for item in raw:
        if not isinstance(item, dict):
            raise ConnectorError("Camera metadata must contain objects")
        if source == "tfl":
            identifier = _id(item.get("id"), "TfL camera id")
            if item.get("placeType") != "JamCam":
                raise ConnectorError("TfL returned a different place type")
            props = item.get("additionalProperties", [])
            if not isinstance(props, list) or len(props) > 100:
                raise ConnectorError("TfL camera properties are invalid")
            values = {prop.get("key"): prop.get("value") for prop in props if isinstance(prop, dict)}
            latitude, longitude = item.get("lat"), item.get("lon")
            url = _image_url(source, values.get("imageUrl"), identifier)
            views = [{"view_id": identifier, "image_url": url, "enabled": values.get("available") == "true", "description": values.get("view")}]
            name, direction, roadway = item.get("commonName"), values.get("view"), None
        else:
            identifier = _id(item.get("Id"), "Ontario camera id")
            latitude, longitude = item.get("Latitude"), item.get("Longitude")
            camera_views = item.get("Views")
            if not isinstance(camera_views, list) or len(camera_views) > 32:
                raise ConnectorError("Ontario camera Views must be a bounded array")
            views = []
            view_ids = set()
            for view in camera_views:
                if not isinstance(view, dict):
                    raise ConnectorError("Ontario camera view must be an object")
                view_id = _id(view.get("Id"), "Ontario camera view id")
                if view_id in view_ids:
                    raise ConnectorError("Ontario returned duplicate camera view identities")
                view_ids.add(view_id)
                image_url = _image_url(source, view.get("Url"))
                if image_url and image_url.rsplit("/", 1)[1] != view_id:
                    raise ConnectorError("Ontario camera view URL and view identity disagree")
                views.append({"view_id": view_id, "image_url": image_url,
                              "enabled": view.get("Status") == "Enabled", "description": view.get("Description")})
            name, direction, roadway = item.get("Location"), item.get("Direction"), item.get("Roadway")
        if identifier in seen:
            raise ConnectorError("Camera API returned duplicate camera identities")
        seen.add(identifier)
        latitude = _numeric(latitude, "camera latitude", -90, 90)
        longitude = _numeric(longitude, "camera longitude", -180, 180)
        rows.append({"record_type": "roadway_camera", "camera_id": identifier, "name": name,
                     "latitude": latitude, "longitude": longitude, "direction": direction, "roadway": roadway,
                     "views": views, "capture_time": None})
    return sorted(rows, key=lambda row: row["camera_id"])


def fetch(source_id, params=None, credentials=None):
    params = {} if params is None else params
    credentials = {} if credentials is None else credentials
    if source_id not in SOURCE_IDS or not isinstance(params, dict) or params.get("mode") not in MODES:
        raise ConnectorError("Choose tfl/ontario_511 mode cameras or camera_image; legacy road-event modes are separate")
    if not isinstance(credentials, dict) or set(credentials) - {"api_key"}:
        raise ConnectorError("Roadway APIs accept their existing api_key field only")
    key = credentials.get("api_key", "")
    if not isinstance(key, str) or len(key) > 4096 or any(ord(c) < 33 or ord(c) > 126 for c in key):
        raise ConnectorError("Invalid roadway API key")
    if source_id == "ontario_511" and not key:
        raise ConnectorError("Enter your free Ontario511 api_key before requesting its camera catalog")
    mode = params["mode"]
    if set(params) - {"mode", "limit", "bbox", "camera_id", "view_id"}:
        raise ConnectorError("Camera requests accept mode, limit, bbox and explicit camera/view identities only")
    limit = params.get("limit", 100)
    if type(limit) is not int or not 1 <= limit <= 1000:
        raise ConnectorError("Camera limit must be an integer between 1 and 1000")
    bbox = _bbox(params["bbox"]) if "bbox" in params else None
    camera_id = _id(params.get("camera_id"), "camera_id") if mode == "camera_image" else None
    view_id = _id(params["view_id"], "view_id") if "view_id" in params else None
    query = {"key": key, "format": "json"} if source_id == "ontario_511" else {"app_key": key} if key else {}
    raw = _request(ENDPOINTS[source_id], query, retry_429=False)
    # Keys are sent to the provider API only; never to an image CDN or receipts.
    safe_raw = _scrub(raw, credentials)
    rows = _rows(source_id, safe_raw)
    if bbox:
        rows = [row for row in rows if bbox[0] <= row["longitude"] <= bbox[2] and bbox[1] <= row["latitude"] <= bbox[3]]
    warnings = ["Public roadway views provide traffic context, not private store CCTV, verified footfall or a historical vehicle-count panel.",
                "Camera position is not an image geotransform. Capture time is unknown unless separately established; retrieval is not capture/publication time."]
    if mode == "cameras":
        stamp = datetime.now(timezone.utc).isoformat()
        result = _receipt(source_id, ENDPOINTS[source_id], {"mode": mode, "limit": limit, "bbox": bbox}, rows[:limit], safe_raw, stamp,
                          credentials=credentials, scope="bounded public roadway camera metadata", warnings=warnings)
        result["provenance"].update(matching_cameras=len(rows), truncated=len(rows) > limit)
    else:
        selected = next((row for row in rows if row["camera_id"] == camera_id), None)
        if selected is None:
            raise ConnectorError("The selected camera was not returned inside the requested area")
        views = [view for view in selected["views"] if view["enabled"] and view["image_url"] and (view_id is None or view["view_id"] == view_id)]
        if len(views) != 1:
            raise ConnectorError("Select one enabled supported camera view explicitly; this camera has no unique downloadable view")
        view = views[0]
        image = _bytes_request(view["image_url"], maximum=2 * 1024 * 1024, accept="image/jpeg,image/png")
        stamp = datetime.now(timezone.utc).isoformat()
        if len(image) >= 24 and image[:8] == b"\x89PNG\r\n\x1a\n" and image[12:16] == b"IHDR":
            media, dimensions = "image/png", list(struct.unpack(">II", image[16:24]))
        elif len(image) >= 4 and image[:3] == b"\xff\xd8\xff" and image[-2:] == b"\xff\xd9":
            media, dimensions = "image/jpeg", None
        else:
            raise ConnectorError("The camera did not return a supported JPEG/PNG still image; no browser/login verification was bypassed")
        record = {**selected, "record_type": "roadway_camera_image", "selected_view_id": view["view_id"],
                  "image_url": view["image_url"], "media_type": media, "dimensions_if_in_header": dimensions,
                  "image_sha256": hashlib.sha256(image).hexdigest(), "bytes": len(image)}
        provider_metadata = next(item for item in safe_raw if str(item["id" if source_id == "tfl" else "Id"]) == camera_id)
        result = _receipt(source_id, view["image_url"], {"mode": mode, "camera_id": camera_id, "view_id": view["view_id"]}, [record],
                          {"image_base64": base64.b64encode(image).decode("ascii"), "camera_metadata": provider_metadata}, stamp,
                          credentials=credentials, scope="one explicit public roadway still image", warnings=warnings)
        result["provenance"]["metadata_api_url"] = ENDPOINTS[source_id]
    result["provenance"]["module_hashes"].update({
        "transport_data.py": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "free_geospatial_data.py": hashlib.sha256(Path(__file__).with_name("free_geospatial_data.py").read_bytes()).hexdigest()})
    return result
