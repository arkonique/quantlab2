"""Saved chart definitions tied to immutable source snapshots."""
import csv
import html
import json
import math
from pathlib import Path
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
           "x_scale", "y_scale", "bins", "raster_rgb", "raster_map", "save_to_disk", "export_filename"}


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
        if key in {"sort_x", "raster_rgb", "raster_map", "save_to_disk"} and type(value) is bool:
            continue
        if key == "export_filename" and isinstance(value, str) and len(value) <= 120 and not any(c in value for c in "\\/:*?\"<>|\x00"):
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


def _read_path(row, path):
    cur = row
    for part in path:
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        elif isinstance(cur, list) and isinstance(part, int) and 0 <= part < len(cur):
            cur = cur[part]
        else:
            return None
    return cur


def _render_standalone_svg(title_text, spec, rows):
    """Render a crisp, zero-dependency standalone SVG chart or table preview."""
    w, h = 860, 420
    pad_l, pad_r, pad_t, pad_b = 64, 24, 48, 48
    kind = spec.get("type", "line")
    esc = html.escape
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">',
        f'<rect width="{w}" height="{h}" fill="#ffffff"/>',
        f'<text x="{pad_l}" y="28" font-family="Segoe UI, Arial, sans-serif" font-size="15" font-weight="700" fill="#0f172a">{esc(title_text[:90])}</text>',
    ]
    if kind == "table" or not rows:
        cols = list(rows[0].keys())[:8] if rows and isinstance(rows[0], dict) else []
        y0 = 56
        col_w = max(80, (w - pad_l - pad_r) // max(len(cols), 1))
        parts.append(f'<rect x="{pad_l}" y="{y0}" width="{w - pad_l - pad_r}" height="24" fill="#0f172a"/>')
        for ci, col in enumerate(cols):
            parts.append(f'<text x="{pad_l + ci*col_w + 6}" y="{y0 + 16}" font-family="Consolas, monospace" font-size="10.5" fill="#ffffff">{esc(str(col)[:14])}</text>')
        for ri, row in enumerate(rows[:12]):
            ry = y0 + 24 + ri * 24
            bg = "#f8fafc" if ri % 2 else "#ffffff"
            parts.append(f'<rect x="{pad_l}" y="{ry}" width="{w - pad_l - pad_r}" height="24" fill="{bg}" stroke="#e2e8f0" stroke-width="0.6"/>')
            for ci, col in enumerate(cols):
                val = row.get(col, "") if isinstance(row, dict) else ""
                if isinstance(val, float):
                    val = f"{val:.4g}"
                parts.append(f'<text x="{pad_l + ci*col_w + 6}" y="{ry + 16}" font-family="Consolas, monospace" font-size="10" fill="#1e293b">{esc(str(val)[:15])}</text>')
        parts.append("</svg>")
        return "\n".join(parts)

    mappings = spec.get("mappings") or {}
    y_path = mappings.get("y") or mappings.get("close") or mappings.get("value")
    if not y_path and isinstance(rows[0], dict):
        num_k = next((k for k, v in rows[0].items() if isinstance(v, (int, float)) and not isinstance(v, bool)), None)
        if num_k:
            y_path = [num_k]
    ys = []
    if y_path:
        for r in rows[:2000]:
            v = _read_path(r, y_path)
            if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v):
                ys.append(float(v))
    pw, ph = w - pad_l - pad_r, h - pad_t - pad_b
    parts.append(f'<rect x="{pad_l}" y="{pad_t}" width="{pw}" height="{ph}" fill="#f8fafc" stroke="#cbd5e1"/>')
    if len(ys) >= 2:
        ymin, ymax = min(ys), max(ys)
        if ymin == ymax:
            ymin -= 1.0
            ymax += 1.0
        for gi in range(5):
            gy = pad_t + ph * gi / 4.0
            gv = ymax - (ymax - ymin) * gi / 4.0
            parts.append(f'<line x1="{pad_l}" y1="{gy:.1f}" x2="{pad_l + pw}" y2="{gy:.1f}" stroke="#e2e8f0" stroke-width="0.8"/>')
            parts.append(f'<text x="{pad_l - 8}" y="{gy + 4:.1f}" text-anchor="end" font-family="Consolas, monospace" font-size="9.5" fill="#475569">{gv:.4g}</text>')
        if kind in {"bar", "histogram", "waterfall"}:
            bw = max(2.0, pw / max(len(ys), 1) * 0.72)
            for idx, v in enumerate(ys[:120]):
                bx = pad_l + (idx + 0.14) * (pw / max(min(len(ys), 120), 1))
                by = pad_t + ph * (1.0 - (v - ymin) / (ymax - ymin))
                bh = max(1.0, (pad_t + ph) - by)
                parts.append(f'<rect x="{bx:.1f}" y="{by:.1f}" width="{bw:.1f}" height="{bh:.1f}" fill="#4f46e5" opacity="0.88"/>')
        elif kind == "scatter":
            for idx, v in enumerate(ys):
                cx = pad_l + (idx / max(len(ys) - 1, 1)) * pw
                cy = pad_t + ph * (1.0 - (v - ymin) / (ymax - ymin))
                parts.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="2.6" fill="#0d9488" opacity="0.8"/>')
        else:
            pts = " ".join(f"{pad_l + (i / max(len(ys) - 1, 1)) * pw:.1f},{pad_t + ph * (1.0 - (v - ymin) / (ymax - ymin)):.1f}" for i, v in enumerate(ys))
            parts.append(f'<polyline fill="none" stroke="#4f46e5" stroke-width="2.0" points="{pts}"/>')
    else:
        parts.append(f'<text x="{pad_l + 16}" y="{pad_t + 32}" font-family="Segoe UI, Arial" font-size="12" fill="#475569">Saved {esc(kind)} visualization ({len(rows)} rows)</text>')
    parts.append("</svg>")
    return "\n".join(parts)


def _export_plot_to_user_folder(store, receipt, source_payload):
    export_dir = Path(store.home) / "exports" / "plots"
    export_dir.mkdir(parents=True, exist_ok=True)
    spec = receipt["spec"]
    raw_prefix = (spec.get("options") or {}).get("export_filename") or receipt["name"]
    safe_stem = re.sub(r"[^A-Za-z0-9._-]+", "_", str(raw_prefix).strip()).strip("._")[:64] or "plot"
    stem = f"{safe_stem}_{receipt['id'][:8]}"

    records = source_payload.get("records")
    if records is None and isinstance(source_payload.get("dataset"), dict) and source_payload["dataset"].get("records_hash"):
        records = store.read_blob(source_payload["dataset"]["records_hash"])
    records = records or []
    if spec.get("collection") == "raw" and spec.get("collection_path"):
        extracted = _read_path(source_payload.get("raw"), spec["collection_path"])
        if isinstance(extracted, list):
            records = extracted
    limit = int((spec.get("options") or {}).get("limit", 5000))
    bounded = records[:limit]

    written = []
    json_path = export_dir / f"{stem}.json"
    json_path.write_text(json.dumps({"receipt": receipt, "row_count": len(bounded)}, indent=2, ensure_ascii=False), encoding="utf-8")
    written.append(str(json_path))

    if bounded and isinstance(bounded[0], dict):
        csv_path = export_dir / f"{stem}.csv"
        cols = list(bounded[0].keys())
        with csv_path.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=cols, extrasaction="ignore")
            writer.writeheader()
            for r in bounded:
                writer.writerow({k: (json.dumps(v) if isinstance(v, (dict, list)) else v) for k, v in r.items()})
        written.append(str(csv_path))

    svg_path = export_dir / f"{stem}.svg"
    svg_path.write_text(_render_standalone_svg(receipt["name"], spec, bounded), encoding="utf-8")
    written.append(str(svg_path))
    return str(export_dir), written


def save(store, body):
    if not isinstance(body, dict) or set(body) - {"name", "spec"} or "spec" not in body:
        raise ValueError("Save a chart using spec and an optional name")
    spec = validate(body["spec"])
    loaded = store.dataset_raw(spec["dataset_id"])
    source = loaded["dataset"]
    if spec["records_hash"] != source["records_hash"] or ("raw_hash" in spec and spec["raw_hash"] != source["raw_hash"]):
        raise ValueError("Chart hashes do not match the selected dataset snapshot")
    name = body.get("name") or spec["options"].get("title") or (str(source.get("name") or "Plot") + " · " + spec["type"])
    if not isinstance(name, str) or not name.strip() or len(name) > 300:
        raise ValueError("Chart name must contain 1 to 300 characters")
    receipt = {"id": uuid.uuid4().hex, "name": name.strip(), "created_at": utcnow(),
               "dataset_id": source["id"], "records_hash": source["records_hash"], "raw_hash": source["raw_hash"],
               "spec": spec, "spec_hash": digest(spec)}
    if spec["options"].get("save_to_disk"):
        export_dir, exported_files = _export_plot_to_user_folder(store, receipt, loaded)
        receipt["export_dir"] = export_dir
        receipt["exported_files"] = exported_files
    receipt["receipt_hash"] = digest(receipt)
    _table(store)
    with store.connect() as db:
        db.execute("INSERT INTO plot_specs VALUES(?,?)", (receipt["id"], canonical(receipt).decode("utf-8")))
    store.audit("plot.saved", _metadata(receipt))
    return receipt
