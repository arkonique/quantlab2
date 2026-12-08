"""Bounded user file intake; exact original bytes remain inert and addressable."""
import base64
import csv
from datetime import datetime, timezone
import hashlib
import io
import json
from pathlib import Path, PurePath
import re
import unicodedata

from .store import canonical, digest, utcnow

MAX_BYTES = 64 * 1024 * 1024
MAX_ROWS = 200000
MAX_COLUMNS = 1024
MAX_OPTIONS_BYTES = 16 * 1024
SCHEMA = "quantlab2.research-file.v1"
_MISSING = object()
TYPES = {"csv": "text/csv", "json": "application/json", "parquet": "application/vnd.apache.parquet",
         "png": "image/png", "jpeg": "image/jpeg", "tiff": "image/tiff", "text": "text/plain", "pdf": "application/pdf"}
SUFFIXES = {"csv": ".csv", "json": ".json", "parquet": ".parquet", "png": ".png", "jpeg": ".jpg", "tiff": ".tif", "text": ".txt", "pdf": ".pdf"}


def validate_filename(value):
    if (not isinstance(value, str) or not value or len(value.encode("utf-8")) > 240 or value != value.strip()
            or value in {".", ".."} or value.endswith(".") or any(c in value for c in '/\\:<>"|?*')
            or any(unicodedata.category(c).startswith("C") for c in value)
            or unicodedata.normalize("NFC", value) != value
            or re.fullmatch(r"(?:CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\..*)?", value, re.I)):
        raise ValueError("Use a simple original filename without paths, controls or Windows device names")
    return value


def _format(data, name, media_type):
    suffix = PurePath(name).suffix.lower()
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        kind = "png"
    elif data.startswith(b"\xff\xd8\xff"):
        kind = "jpeg"
    elif data.startswith((b"II*\0", b"MM\0*", b"II+\0", b"MM\0+")):
        kind = "tiff"
    elif data.startswith(b"%PDF-"):
        kind = "pdf"
    elif len(data) >= 12 and data.startswith(b"PAR1") and data.endswith(b"PAR1"):
        kind = "parquet"
    elif suffix == ".csv":
        kind = "csv"
    elif suffix in {".json", ".geojson"}:
        kind = "json"
    elif suffix in {".parquet", ".png", ".jpg", ".jpeg", ".tif", ".tiff", ".pdf"}:
        raise ValueError("The file signature does not match its binary format")
    else:
        kind = "text"
    if media_type is not None:
        aliases = {"application/csv": "text/csv", "application/geo+json": "application/json", "application/x-parquet": "application/vnd.apache.parquet"}
        if not isinstance(media_type, str):
            raise ValueError("media_type must be a supported media type")
        declared = aliases.get(media_type.split(";", 1)[0].strip().lower(), media_type.split(";", 1)[0].strip().lower())
        if declared not in {"application/octet-stream", TYPES[kind]}:
            raise ValueError("Declared media type conflicts with the detected file format")
    if kind in {"csv", "json", "text"}:
        try:
            text = data.decode("utf-8-sig")
        except UnicodeError as error:
            raise ValueError("Text, CSV and JSON files must use UTF-8") from error
        if "\x00" in text:
            raise ValueError("Text files must not contain NUL bytes")
    else:
        text = None
    return kind, text


def _column_types(value):
    if value is None:
        return {}
    if not isinstance(value, dict) or len(value) > MAX_COLUMNS or any(not isinstance(k, str) or not isinstance(v, str) or v not in {"string", "number", "integer", "boolean"} for k, v in value.items()):
        raise ValueError("column_types maps CSV columns to string, number, integer or boolean")
    return value


def _convert(value, kind):
    if kind == "string":
        return value
    if value == "":
        return None
    try:
        if kind == "number":
            number = float(value)
            canonical(number)
            return number
        if kind == "integer" and re.fullmatch(r"[+-]?[0-9]{1,19}", value):
            number = int(value)
            if -(2**63) <= number < 2**63:
                return number
        if kind == "boolean" and value in {"true", "false"}:
            return value == "true"
    except (ValueError, OverflowError):
        pass
    raise ValueError("A CSV cell does not match its explicit " + kind + " type")


def _csv(text, types):
    try:
        reader = csv.reader(io.StringIO(text, newline=""), strict=True)
        columns = next(reader)
        if (not 1 <= len(columns) <= MAX_COLUMNS or len(set(columns)) != len(columns)
                or any(not name or len(name) > 256 or any(ord(c) < 32 for c in name) for name in columns)):
            raise ValueError("CSV requires unique, nonempty bounded column names")
        if set(types) - set(columns):
            raise ValueError("column_types names a missing CSV column")
        rows = []
        for values in reader:
            if len(values) != len(columns) or any(len(value) > 1024 * 1024 for value in values):
                raise ValueError("CSV row width or cell size is invalid")
            rows.append({key: _convert(value, types.get(key, "string")) for key, value in zip(columns, values)})
            if len(rows) > MAX_ROWS:
                raise ValueError("Imported tables allow at most 200,000 rows")
        return rows, columns
    except (csv.Error, StopIteration) as error:
        raise ValueError("CSV must contain a valid UTF-8 header and rows") from error


def _json(text):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("Duplicate JSON keys")
            result[key] = value
        return result
    try:
        document = json.loads(text, object_pairs_hook=unique, parse_constant=lambda value: (_ for _ in ()).throw(ValueError("Nonfinite JSON")))
        canonical(document)
    except (ValueError, TypeError, RecursionError, OverflowError) as error:
        raise ValueError("JSON must contain finite bounded values") from error
    rows = document.get("records") if isinstance(document, dict) and isinstance(document.get("records"), list) else document
    if isinstance(rows, list) and all(isinstance(row, dict) for row in rows):
        if len(rows) > MAX_ROWS:
            raise ValueError("Imported tables allow at most 200,000 rows")
        columns = list(dict.fromkeys(key for row in rows for key in row))
        if len(columns) > MAX_COLUMNS or any(len(key) > 256 or any(ord(c) < 32 for c in key) for key in columns):
            raise ValueError("JSON table columns exceed their bounds")
        return document, rows, columns
    return document, [], []


def _clock_path(value):
    path = [value] if isinstance(value, str) else value
    if not isinstance(path, list) or not 1 <= len(path) <= 12 or any(not isinstance(part, str) or not part or len(part) > 256 for part in path):
        raise ValueError("Clock columns use exact column names or bounded nested component arrays")
    return path


def _value(row, path, default=None):
    for part in path:
        if not isinstance(row, dict) or part not in row:
            return default
        row = row[part]
    return row


def _time(value, *, date_allowed=False):
    if value in (None, ""):
        return None
    if not isinstance(value, str):
        raise ValueError("Mapped clocks must be ISO text, not inferred numeric epochs")
    if date_allowed and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        datetime.fromisoformat(value)
        return value
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as error:
        raise ValueError("Mapped clocks must use valid ISO timestamps") from error
    if parsed.tzinfo is None:
        raise ValueError("Publication timestamps and full event times require an explicit timezone")
    return parsed.astimezone(timezone.utc).isoformat()


def prepare_file(data, *, filename, name=None, media_type=None, column_types=None, clock_columns=None, availability_policy="unknown", simulated=False, source_id="research_file", json_path=None):
    if source_id not in {"research_file", "public_file"}:
        raise ValueError("Unsupported file provenance kind")
    original = validate_filename(filename)
    if not isinstance(data, bytes) or not 1 <= len(data) <= MAX_BYTES:
        raise ValueError("A file must contain 1 byte to 64 MiB")
    if name is not None and (not isinstance(name, str) or not name.strip() or len(name) > 300 or any(ord(c) < 32 for c in name)):
        raise ValueError("Dataset name must contain 1 to 300 printable characters")
    if availability_policy not in {"unknown", "user_asserted"} or type(simulated) is not bool:
        raise ValueError("Choose unknown or user_asserted publication and an explicit simulated boolean")
    types = _column_types(column_types)
    clocks = {} if clock_columns is None else clock_columns
    if not isinstance(clocks, dict) or set(clocks) - {"event_time", "available_at"}:
        raise ValueError("Only event_time and available_at can map source columns; local receipt clocks remain local")
    paths = {key: _clock_path(value) for key, value in clocks.items()}
    if len(canonical({"column_types": types, "clock_columns": clocks})) > MAX_OPTIONS_BYTES:
        raise ValueError("File typing/clock options exceed 16 KiB")
    kind, text = _format(data, original, media_type)
    if types and kind != "csv":
        raise ValueError("column_types applies to CSV; JSON retains its own value types")
    rows, columns, document = [], [], None
    if kind == "csv":
        rows, columns = _csv(text, types)
    elif kind == "json":
        document, rows, columns = _json(text)
    if json_path is not None:
        if kind != "json":
            raise ValueError("json_path applies to JSON files only")
        selection_path = _clock_path(json_path)
        selected = _value(document, selection_path, _MISSING)
        if not isinstance(selected, list) or not selected or any(not isinstance(row, dict) for row in selected):
            raise ValueError("json_path must select a nonempty object-row array")
        _, rows, columns = _json(json.dumps(selected, ensure_ascii=False, allow_nan=False))
    if paths and not rows:
        raise ValueError("Clock mappings require a nonempty CSV or JSON table")
    for path in paths.values():
        if not any(_value(row, path, _MISSING) is not _MISSING for row in rows):
            raise ValueError("A mapped clock column does not exist")
    checksum = hashlib.sha256(data).hexdigest()
    now = utcnow()
    records = []
    for row in rows:
        event = _time(_value(row, paths.get("event_time", ["event_time"])), date_allowed=True)
        publication = _time(_value(row, paths.get("available_at", ["available_at"]))) if availability_policy == "user_asserted" else None
        record = {**row, "event_time": event, "available_at": publication, "retrieved_at": now, "known_from": now, "source_id": source_id}
        if event and len(event) == 10:
            record.update(event_time_precision="date", event_time_label=event)
        records.append(record)
    disposition = "table" if records else "image" if kind in {"png", "jpeg", "tiff"} else "opaque"
    info = {"schema": SCHEMA, "filename": original, "media_type": TYPES[kind], "bytes": len(data), "sha256": checksum,
            "format": kind, "kind": disposition, "parsed_rows": len(records), "columns": columns,
            "column_types": dict(types), "clock_columns": dict(clocks), "availability_policy": availability_policy}
    if json_path is not None:
        info["json_path"] = list(selection_path)
    encoded = base64.b64encode(data).decode("ascii")
    raw = {"schema": SCHEMA, "asset_base64": encoded, "asset_sha256": checksum, "filename": original,
           "mime_type": TYPES[kind], "bytes": len(data), "file_import": info}
    if kind == "json":
        raw["document"] = document
    if disposition == "image":
        raw["image_base64"] = encoded
    if not records:
        records = [{"record_type": "research_image" if disposition == "image" else "research_file", "filename": original,
                    "media_type": TYPES[kind], "asset_sha256": checksum, "bytes": len(data), "event_time": None,
                    "available_at": None, "retrieved_at": now, "known_from": now, "source_id": source_id,
                    **({"image_sha256": checksum} if disposition == "image" else {})}]
    return {"source_id": source_id, "raw": raw, "records": records, "fetched_at": now, "simulated": simulated,
        "provenance": {"file_import": info, "parser_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest()},
        "warnings": ["User-provided file; source identity, units, revisions and permitted use are user assertions.",
                     "Publication is unknown." if availability_policy == "unknown" else "Publication timestamps are user assertions, not provider-verified.",
                     "Opaque formats remain original bytes; select a separate extraction/processing operation to decode their contents." if disposition == "opaque" else "Original file bytes are retained separately from normalized rows."]}


def ingest(store, data, *, filename, name=None, media_type=None, column_types=None, clock_columns=None, availability_policy="unknown", simulated=False):
    fetched = prepare_file(data, filename=filename, name=name, media_type=media_type, column_types=column_types,
                           clock_columns=clock_columns, availability_policy=availability_policy, simulated=simulated)
    return store.save_dataset(fetched, name=name or filename)


def get(store, identifier):
    if not isinstance(identifier, str) or not re.fullmatch(r"[0-9a-f]{32}", identifier):
        raise ValueError("Select an exact imported file dataset ID")
    snapshot = store.dataset_raw(identifier)
    metadata, raw = snapshot["dataset"], snapshot["raw"]
    if metadata["source_id"] not in {"research_file", "public_file"} or not isinstance(raw, dict) or raw.get("schema") != SCHEMA:
        raise ValueError("Select a dataset created by file intake")
    info = metadata.get("provenance", {}).get("file_import")
    if not isinstance(info, dict) or info != raw.get("file_import") or info.get("filename") != raw.get("filename"):
        raise RuntimeError("Imported file metadata integrity failure")
    validate_filename(info["filename"])
    try:
        if not isinstance(raw["asset_base64"], str) or len(raw["asset_base64"]) > (MAX_BYTES + 2) // 3 * 4:
            raise ValueError()
        data = base64.b64decode(raw["asset_base64"], validate=True)
    except (ValueError, KeyError, TypeError) as error:
        raise RuntimeError("Imported file encoding integrity failure") from error
    if not 1 <= len(data) <= MAX_BYTES or len(data) != info["bytes"] or hashlib.sha256(data).hexdigest() != info["sha256"] or raw.get("asset_sha256") != info["sha256"] or raw.get("mime_type") != info["media_type"]:
        raise RuntimeError("Imported file content integrity failure")
    if info.get("kind") == "image" and raw.get("image_base64") != raw["asset_base64"]:
        raise RuntimeError("Imported image and original file identity disagree")
    return dict(info), data
