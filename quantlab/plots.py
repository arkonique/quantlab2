"""Saved chart definitions tied to immutable source snapshots."""
import json
import math
import re
import uuid

from .store import canonical, digest, utcnow


TYPES = {"table", "line", "area", "bar", "candlestick", "ohlc", "scatter", "scatter3d",
         "bubble", "mesh3d", "histogram", "histogram2d", "box", "violin", "heatmap", "correlation", "contour",
         "surface", "pie", "donut", "treemap", "sunburst", "waterfall", "polar", "ternary", "sankey",
         "map", "globe", "tracks", "choropleth", "image", "raster"}
MAPPINGS = {"x", "y", "z", "color", "size", "group", "open", "high", "low", "close", "lat", "lon", "label",
            "geometry", "location", "value", "parent", "target", "a", "b", "c", "volume"}
OPTIONS = {"title", "limit", "sort_x", "aggregation", "projection", "band", "palette", "raster_min", "raster_max",
           "x_scale", "y_scale", "bins", "raster_rgb", "raster_map"}


def _table(store):
    with store.connect() as db:
        db.execute("CREATE TABLE IF NOT EXISTS plot_specs(id TEXT PRIMARY KEY, receipt TEXT NOT NULL)")


def _path(value):
    if not isinstance(value, list) or len(value) > 24:
        raise ValueError("Chart field paths must be arrays with at most 24 components")
    for part in value:
        if type(part) is int and 0 <= part <= 200000:
            continue
        if isinstance(part, str) and 0 < len(part) <= 256 and part not in {"__proto__", "constructor", "prototype"} and not any(ord(c) < 32 for c in part):
            continue
        raise ValueError("Invalid chart field path component")


def _hash(value):
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) is not None


def validate(spec):
    required = {"schema", "dataset_id", "records_hash", "collection", "collection_path", "type", "mappings", "options"}
    if not isinstance(spec, dict) or not required <= set(spec) or set(spec) - required - {"raw_hash", "renderer_versions"}:
        raise ValueError("Use a complete quantlab2.plot.v1 chart specification")
    if len(canonical(spec)) > 65536:
        raise ValueError("Chart specifications are limited to 64 KiB; source observations belong in datasets")
    if spec["schema"] != "quantlab2.plot.v1" or spec["type"] not in TYPES:
        raise ValueError("Unsupported chart schema or type")
    if not isinstance(spec["dataset_id"], str) or not re.fullmatch(r"[0-9a-f]{32}", spec["dataset_id"]):
        raise ValueError("Select an exact dataset ID")
    if not _hash(spec["records_hash"]) or ("raw_hash" in spec and not _hash(spec["raw_hash"])):
        raise ValueError("Chart source hashes must be SHA-256 values")
    if spec["collection"] not in {"records", "raw"}:
        raise ValueError("Chart collection must be records or raw")
    _path(spec["collection_path"])
    if not isinstance(spec["mappings"], dict) or set(spec["mappings"]) - MAPPINGS:
        raise ValueError("Unsupported chart field mapping")
    for path in spec["mappings"].values():
        _path(path)
    options = spec["options"]
    if not isinstance(options, dict) or set(options) - OPTIONS:
        raise ValueError("Unsupported chart option")
    for key, value in options.items():
        if key == "title" and isinstance(value, str) and len(value) <= 300:
            continue
        if key == "limit" and type(value) is int and 100 <= value <= 20000:
            continue
        if key in {"sort_x", "raster_rgb", "raster_map"} and type(value) is bool:
            continue
        if key == "bins" and type(value) is int and 2 <= value <= 200:
            continue
        if key == "band" and type(value) is int and 0 <= value <= 65535:
            continue
        if key in {"raster_min", "raster_max"} and (value is None or (type(value) in {int, float} and math.isfinite(value))):
            continue
        allowed = {"aggregation": {"none", "sum", "mean", "count"}, "projection": {"mercator", "globe"},
                   "palette": {"orange", "viridis"}, "x_scale": {"linear", "log"}, "y_scale": {"linear", "log"}}
        if key in allowed and isinstance(value, str) and value in allowed[key]:
            continue
        raise ValueError("Invalid chart option: " + key)
    if options.get("raster_min") is not None and options.get("raster_max") is not None and options["raster_min"] >= options["raster_max"]:
        raise ValueError("Raster minimum must be less than its maximum")
    versions = spec.get("renderer_versions", {})
    if not isinstance(versions, dict) or len(versions) > 8 or any(not isinstance(k, str) or len(k) > 80 or not isinstance(v, str) or len(v) > 80 for k, v in versions.items()):
        raise ValueError("Renderer versions must be a short name-to-version mapping")
    return json.loads(canonical(spec))


def _verify(receipt, identifier):
    if digest({key: value for key, value in receipt.items() if key != "receipt_hash"}) != receipt.get("receipt_hash") or digest(receipt["spec"]) != receipt.get("spec_hash"):
        raise RuntimeError("Saved chart integrity failure")
    spec = receipt["spec"]
    if (receipt.get("id") != identifier or spec.get("dataset_id") != receipt.get("dataset_id")
            or spec.get("records_hash") != receipt.get("records_hash")
            or ("raw_hash" in spec and spec["raw_hash"] != receipt.get("raw_hash"))):
        raise RuntimeError("Saved chart reference integrity failure")
    return receipt


def _metadata(receipt):
    return {key: value for key, value in receipt.items() if key != "spec"}


def list_plots(store):
    _table(store)
    with store.connect() as db:
        rows = db.execute("SELECT id,receipt FROM plot_specs ORDER BY rowid DESC").fetchall()
    return [_metadata(_verify(json.loads(row[1]), row[0])) for row in rows]


def get(store, identifier):
    _table(store)
    with store.connect() as db:
        row = db.execute("SELECT receipt FROM plot_specs WHERE id=?", (identifier,)).fetchone()
    if row is None:
        raise KeyError("Saved chart not found")
    receipt = _verify(json.loads(row[0]), identifier)
    source = store.dataset_raw(receipt["dataset_id"])["dataset"]
    if any(source[key] != receipt[key] for key in ("records_hash", "raw_hash")):
        raise RuntimeError("Saved chart source integrity failure")
    return receipt


def save(store, body):
    if not isinstance(body, dict) or set(body) - {"name", "spec"} or "spec" not in body:
        raise ValueError("Save a chart using spec and an optional name")
    spec = validate(body["spec"])
    source = store.dataset_raw(spec["dataset_id"])["dataset"]
    if spec["records_hash"] != source["records_hash"] or ("raw_hash" in spec and spec["raw_hash"] != source["raw_hash"]):
        raise ValueError("Chart hashes do not match the selected dataset snapshot")
    name = body.get("name", spec["options"].get("title") or source["name"] + " · " + spec["type"])
    if not isinstance(name, str) or not name.strip() or len(name) > 300:
        raise ValueError("Chart name must contain 1 to 300 characters")
    receipt = {"id": uuid.uuid4().hex, "name": name.strip(), "created_at": utcnow(),
               "dataset_id": source["id"], "records_hash": source["records_hash"], "raw_hash": source["raw_hash"],
               "spec": spec, "spec_hash": digest(spec)}
    receipt["receipt_hash"] = digest(receipt)
    _table(store)
    with store.connect() as db:
        db.execute("INSERT INTO plot_specs VALUES(?,?)", (receipt["id"], canonical(receipt).decode("utf-8")))
    store.audit("plot.saved", _metadata(receipt))
    return receipt
