"""GDELT's official bounded event files, distinct from DOC article search."""
from __future__ import annotations

import base64
import csv
from datetime import datetime, timezone
import hashlib
import io
import math
from pathlib import Path
import re
import stat
import zipfile

from .connectors import ConnectorError, _request
from .free_geospatial_data import _bytes_request, _receipt

INDEX = "https://data.gdeltproject.org/gdeltv2/lastupdate.txt"
BASE = "https://data.gdeltproject.org/gdeltv2/"
MAX_BYTES = 8 * 1024 * 1024


def _stamp(value, *, day=False):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{8}" if day else r"[0-9]{14}", value):
        raise ConnectorError("GDELT returned an invalid date or first-seen timestamp")
    try:
        return datetime.strptime(value, "%Y%m%d" if day else "%Y%m%d%H%M%S").replace(tzinfo=timezone.utc).isoformat()
    except ValueError:
        raise ConnectorError("GDELT returned an invalid calendar timestamp") from None


def _integer(value, label):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{1,18}", value):
        raise ConnectorError("GDELT returned an invalid " + label)
    return int(value)


def _number(value, label):
    try:
        result = float(value)
    except (ValueError, TypeError):
        raise ConnectorError("GDELT returned an invalid " + label) from None
    if not math.isfinite(result):
        raise ConnectorError("GDELT returned a nonfinite " + label)
    return result


def fetch(source_id, params=None, credentials=None):
    params = {} if params is None else params
    if source_id != "gdelt" or not isinstance(params, dict) or params.get("mode") != "bulk_events":
        raise ConnectorError("This GDELT adapter requires mode=bulk_events; DOC search remains a separate mode")
    if set(params) - {"mode", "limit", "batch"} or credentials:
        raise ConnectorError("GDELT bulk events accept mode, limit and optional UTC batch only; no API key is needed")
    limit = params.get("limit", 100)
    if type(limit) is not int or not 1 <= limit <= 10000:
        raise ConnectorError("GDELT bulk limit must be an integer between 1 and 10000")
    manifest = None
    expected_size = expected_md5 = None
    batch = params.get("batch")
    if batch is None:
        manifest = _request(INDEX, text=True, retry_429=False)
        if len(manifest.encode("utf-8")) > 4096:
            raise ConnectorError("GDELT update manifest is oversized")
        matches = []
        for line in manifest.splitlines():
            values = line.split()
            if len(values) == 3 and re.fullmatch(r"https?://data\.gdeltproject\.org/gdeltv2/[0-9]{14}\.export\.CSV\.zip", values[2]):
                matches.append(values)
        if len(matches) != 1 or not re.fullmatch(r"[0-9a-fA-F]{32}", matches[0][1]):
            raise ConnectorError("GDELT update manifest contains no unique official event archive")
        expected_size = _integer(matches[0][0], "archive size")
        expected_md5 = matches[0][1].lower()
        if not 1 <= expected_size <= MAX_BYTES:
            raise ConnectorError("GDELT event archive exceeds the bounded download size")
        batch = matches[0][2].rsplit("/", 1)[1].split(".", 1)[0]
    _stamp(batch)
    filename = batch + ".export.CSV"
    url = BASE + filename + ".zip"
    compressed = _bytes_request(url, maximum=MAX_BYTES, accept="application/zip")
    if expected_size is not None and (len(compressed) != expected_size or hashlib.md5(compressed).hexdigest() != expected_md5):
        raise ConnectorError("GDELT archive size/checksum differs from its official update manifest")
    try:
        with zipfile.ZipFile(io.BytesIO(compressed)) as archive:
            members = archive.infolist()
            if (len(members) != 1 or members[0].filename != filename or members[0].flag_bits & 1
                    or stat.S_ISLNK(members[0].external_attr >> 16) or members[0].file_size > MAX_BYTES
                    or members[0].file_size > max(members[0].compress_size, 1) * 300):
                raise ConnectorError("GDELT event ZIP has unexpected files or exceeds its extraction bound")
            text = archive.read(members[0]).decode("utf-8-sig")
    except (zipfile.BadZipFile, RuntimeError, UnicodeError):
        raise ConnectorError("GDELT returned an invalid event ZIP") from None
    records = []
    count = 0
    seen = set()
    for values in csv.reader(io.StringIO(text), delimiter="\t"):
        if not values:
            continue
        count += 1
        if count > 20000 or len(values) != 61:
            raise ConnectorError("GDELT event file exceeds its row bound or does not match the 61-column 2.0 schema")
        if len(records) >= limit:
            continue
        _integer(values[0], "global event identifier")
        if values[0] in seen:
            raise ConnectorError("GDELT returned duplicate event identities")
        seen.add(values[0])
        event, first_seen = _stamp(values[1], day=True), _stamp(values[59])
        if not re.fullmatch(r"[0-9]{2,4}", values[26]):
            raise ConnectorError("GDELT returned an invalid CAMEO event code")
        tone = _number(values[34], "average tone")
        if not -100 <= tone <= 100:
            raise ConnectorError("GDELT average tone is outside its documented range")
        records.append({"record_type": "gdelt_event", "global_event_id": values[0], "event_time": event,
                        "event_time_precision": "date", "provider_first_seen_at": first_seen,
                        "actor1_name": values[6] or None, "actor1_country": values[7] or None,
                        "actor2_name": values[16] or None, "actor2_country": values[17] or None,
                        "event_code": values[26], "goldstein_scale": _number(values[30], "Goldstein scale"),
                        "mentions": _integer(values[31], "mentions"), "sources": _integer(values[32], "source count"),
                        "articles": _integer(values[33], "article count"), "average_tone": tone,
                        "action_country": values[53] or None, "source_url": values[60] or None})
    stamp = datetime.now(timezone.utc).isoformat()
    result = _receipt("gdelt", url, {"mode": "bulk_events", "batch": batch, "limit": limit}, records,
                      {"update_manifest": manifest, "archive_base64": base64.b64encode(compressed).decode("ascii")}, stamp,
                      scope="one official 15-minute GDELT 2.0 event batch", warnings=[
                          "This is an explicit event-file mode, not keyword/full-text DOC search or a licensed full-news-text feed.",
                          "SQLDATE is an event-day label. DATEADDED is provider-asserted first-seen time, not independently verified article publication; available_at remains unknown.",
                          "Source: The GDELT Project, https://www.gdeltproject.org/ . Retain attribution and assess automated coding/coverage bias."])
    result["provenance"].update(module_hashes={
        "gdelt_data.py": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "free_geospatial_data.py": hashlib.sha256(Path(__file__).with_name("free_geospatial_data.py").read_bytes()).hexdigest()},
        archive_sha256=hashlib.sha256(compressed).hexdigest(), archive_manifest_md5_verified=expected_md5 is not None,
        file_rows=count, normalized_rows=len(records), truncated=count > len(records), complete_archive=False)
    return result
