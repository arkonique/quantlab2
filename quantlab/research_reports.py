"""Offline reports assembled from verified saved project evidence."""
import base64
import hashlib
from html import escape
import json
import math
from pathlib import Path
import struct

from . import plots, research_projects, research_scripts
from .store import canonical, digest

SCHEMA = "quantlab2.research-report.v1"
MAX_BYTES = 16 * 1024 * 1024
MAX_ARTIFACT_BYTES = 2 * 1024 * 1024
MAX_EMBEDDED_BYTES = 6 * 1024 * 1024
MAX_FIGURES = 8
MAX_DOWNLOADS = 16
MAX_VARIANTS = 20
MAX_SERIES = 8
MAX_ARTIFACTS = 256
POLICY = (
    "Saved project text, model settings and diagnostics are included; review before sharing.",
    "Raw provider rows, dataset bytes, source code and connection credentials are not added.",
    "Observation arrays in model parameters are represented by shape and content hashes.",
    "Plot definitions are included; arbitrary explorer views are not automatically rasterized.",
    "Only bounded verified PNG/JPEG outputs and static numeric result series are displayed. Other retained outputs are listed by identity.",
    "This is saved research evidence, not a rerun, statistical-significance finding or broker deployment.",
)


def _json(value):
    return escape(canonical(value).decode("utf-8"))


def _settings(value, depth=0):
    """Keep settings readable without copying model observation matrices."""
    if depth > 24:
        return {"omitted": True, "sha256": digest(value), "reason": "depth"}
    if isinstance(value, list):
        return {"omitted": True, "kind": "array", "length": len(value), "sha256": digest(value)}
    if isinstance(value, dict):
        return {key: _settings(child, depth + 1) for key, child in value.items()}
    return value


def _png_or_jpeg(data, media_type):
    if media_type == "image/png":
        if len(data) < 33 or not data.startswith(b"\x89PNG\r\n\x1a\n") or data[12:16] != b"IHDR":
            return False
        width, height = struct.unpack(">II", data[16:24])
        return 0 < width <= 16384 and 0 < height <= 16384 and width * height <= 64000000
    if media_type != "image/jpeg" or not data.startswith(b"\xff\xd8\xff"):
        return False
    offset = 2
    while offset + 4 <= len(data):
        if data[offset] != 255:
            return False
        while offset < len(data) and data[offset] == 255:
            offset += 1
        if offset >= len(data):
            return False
        marker = data[offset]
        offset += 1
        if marker in {0xD9, 0xDA}:
            return False
        if marker in {0x01, *range(0xD0, 0xD9)}:
            continue
        if offset + 2 > len(data):
            return False
        size = int.from_bytes(data[offset:offset + 2], "big")
        if size < 2 or offset + size > len(data):
            return False
        if marker in {0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF}:
            if size < 8:
                return False
            height, width = struct.unpack(">HH", data[offset + 3:offset + 7])
            return 0 < width <= 16384 and 0 < height <= 16384 and width * height <= 64000000
        offset += size
    return False


def _series(value, path=(), depth=0):
    if depth > 4:
        return
    if isinstance(value, list):
        if 2 <= len(value) <= 2000 and all(item is None or type(item) in {int, float} and math.isfinite(item) for item in value):
            if sum(item is not None for item in value) >= 2:
                yield path, value
    elif isinstance(value, dict):
        for key in sorted(value):
            yield from _series(value[key], path + (key,), depth + 1)


def _series_svg(values):
    finite = [float(value) for value in values if value is not None]
    scale = max(abs(value) for value in finite) or 1
    normalized = [value / scale for value in finite]
    low, high = min(normalized), max(normalized)
    paths, segment = [], []
    for index, value in enumerate(values):
        if value is None:
            if segment:
                paths.append(" ".join(segment)); segment = []
            continue
        x = 36 + index / (len(values) - 1) * 684
        y = 110 if high == low else 180 - (float(value) / scale - low) / (high - low) * 140
        segment.append(("M" if not segment else "L") + f"{x:.3f},{y:.3f}")
    if segment:
        paths.append(" ".join(segment))
    drawing = "".join('<path d="' + path + '"/>' for path in paths)
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 760 220" role="img" aria-label="Saved numeric result series by array index">'
            '<rect x="36" y="40" width="684" height="140" fill="none" stroke="#aaa"/>'
            '<g fill="none" stroke="#c45200" stroke-width="2">' + drawing + '</g>'
            '<text x="36" y="25">' + escape(format(max(finite), ".6g")) + '</text>'
            '<text x="36" y="201">' + escape(format(min(finite), ".6g")) + '</text>'
            '<text x="600" y="217">array index</text></svg>')


def export_report(store, project_id, *, revision=None):
    project = research_projects.get(store, project_id, revision=revision)
    nodes = project["artifact_graph"]
    experiment_ids = sorted(node["id"] for node in nodes if node["kind"] == "experiment")
    comparison = research_projects.compare(store, project_id, experiment_ids=experiment_ids[:MAX_VARIANTS], revision=project["revision"]) if experiment_ids else None
    if comparison:
        if comparison["project_receipt_hash"] != project["receipt_hash"]:
            raise RuntimeError("Research report project identity changed")
        for variant in comparison["variants"]:
            variant["params"] = _settings(variant["params"])
    plot_specs = []
    for node in nodes:
        if node["kind"] == "plot":
            plot = plots.get(store, node["id"])
            if any(plot[key] != expected for key, expected in node["hashes"].items()):
                raise RuntimeError("Research report plot identity changed")
            plot_specs.append(plot)
    artifacts, downloads, figures, series = [], [], [], []
    embedded_bytes = 0
    omitted_artifacts = 0
    for node in nodes:
        if node["kind"] != "script":
            continue
        with store.connect() as db:
            row = db.execute("SELECT receipt FROM scripts WHERE id=?", (node["id"],)).fetchone()
        # Legacy standard-library scripts have no downloadable research artifacts.
        receipt = json.loads(row[0])
        if receipt.get("kind") != "research_script":
            continue
        receipt = research_scripts.load_receipt(store, node["id"])
        if receipt["receipt_hash"] != node["hashes"]["receipt_hash"]:
            raise RuntimeError("Research report script identity changed")
        for item in receipt.get("artifacts", []):
            if len(artifacts) >= MAX_ARTIFACTS:
                omitted_artifacts += 1
                continue
            entry = {key: item[key] for key in ("id", "name", "media_type", "bytes", "sha256", "kind") if key in item}
            entry.update(script_id=receipt["id"], script_receipt_hash=receipt["receipt_hash"], embedded=False)
            artifacts.append(entry)
            if len(downloads) >= MAX_DOWNLOADS or item["bytes"] > MAX_ARTIFACT_BYTES or embedded_bytes + item["bytes"] > MAX_EMBEDDED_BYTES:
                continue
            if item["media_type"] not in {"image/png", "image/jpeg", "text/plain", "text/csv", "application/json", "application/vnd.apache.parquet"}:
                continue
            verified, data = research_scripts.artifact(store, receipt["id"], item["id"])
            if verified != item:
                raise RuntimeError("Research report artifact identity changed")
            encoded = base64.b64encode(data).decode("ascii")
            downloads.append((entry, encoded))
            entry["embedded"] = True
            embedded_bytes += len(data)
            if len(figures) < MAX_FIGURES and _png_or_jpeg(data, item["media_type"]):
                figures.append((entry, encoded))
    for identifier in experiment_ids[:MAX_VARIANTS]:
        receipt = store.experiment(identifier)
        expected = next(node for node in nodes if node["kind"] == "experiment" and node["id"] == identifier)
        if receipt["receipt_hash"] != expected["hashes"]["receipt_hash"]:
            raise RuntimeError("Research report experiment identity changed")
        for path, values in _series(receipt.get("result", {})):
            if len(series) >= MAX_SERIES:
                break
            series.append(({"experiment_id": identifier, "path": list(path), "sha256": digest(values), "points": len(values),
                            "numeric_points": sum(value is not None for value in values)}, _series_svg(values)))
    manifest = {
        "schema": SCHEMA,
        "project": {key: project[key] for key in ("project_id", "revision", "name", "hypothesis", "notes", "created_at", "receipt_hash", "previous_revision_hash", "artifacts", "entity_mappings", "artifact_graph_hash")},
        "artifact_graph": nodes,
        "comparison": comparison,
        "plots": plot_specs,
        "artifacts": artifacts,
        "numeric_series": [item for item, drawing in series],
        "coverage": {"linked_experiments": len(experiment_ids), "included_variants": min(len(experiment_ids), MAX_VARIANTS),
                     "listed_artifacts": len(artifacts), "unlisted_artifacts": omitted_artifacts,
                     "embedded_downloads": len(downloads), "embedded_figures": len(figures), "embedded_bytes": embedded_bytes},
        "policy": list(POLICY),
        "renderer": {"schema": "quantlab2.offline-report.v1", "source_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                     "chart_scope": "Finite numeric result arrays with 2–2000 points, by array index; no inferred dates or units."},
    }
    manifest["manifest_sha256"] = digest(manifest)
    manifest_json = canonical(manifest).decode("utf-8")
    if len(manifest_json.encode("utf-8")) > 8 * 1024 * 1024:
        raise ValueError("Project report evidence exceeds 8 MiB; export a smaller saved project revision")
    filename = f"project-{project_id[:12]}-r{project['revision']}.html"
    manifest_filename = filename[:-5] + ".manifest.json"
    parts = ['<!doctype html><html lang="en"><head><meta charset="utf-8">',
             '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; img-src data:; style-src \'unsafe-inline\'; base-uri \'none\'; form-action \'none\'">',
             '<meta name="referrer" content="no-referrer"><meta name="viewport" content="width=device-width,initial-scale=1">',
             '<title>' + escape(project["name"]) + ' · QuantLab2 report</title>',
             '<style>body{font:15px/1.5 system-ui,sans-serif;color:#171717;background:white;max-width:1100px;margin:40px auto;padding:0 24px}h1,h2,h3{font-family:Georgia,serif}h1{border-bottom:4px solid #ed7600}h2{margin-top:2em}pre{white-space:pre-wrap;overflow-wrap:anywhere;background:#f5f5f5;padding:12px;font-size:12px}table{border-collapse:collapse;width:100%;font-size:13px}td,th{border:1px solid #bbb;padding:6px;text-align:left;vertical-align:top;overflow-wrap:anywhere}img,svg{max-width:100%;height:auto}figure{margin:20px 0;break-inside:avoid}small{overflow-wrap:anywhere}a{color:#9e4300}.text{white-space:pre-wrap}details{margin:12px 0}@media print{body{margin:0;max-width:none;font-size:11px}pre{font-size:9px}h2{break-after:avoid}details>summary{display:none}}</style></head><body>',
             '<h1>' + escape(project["name"]) + '</h1>',
             '<p>Saved revision ' + str(project["revision"]) + ' · ' + escape(project["created_at"]) + '</p>',
             '<small>Project ' + escape(project_id) + '<br>Receipt SHA-256 ' + escape(project["receipt_hash"]) + '<br>Evidence manifest SHA-256 ' + manifest["manifest_sha256"] + '</small>',
             '<h2>Hypothesis</h2><p class="text">' + escape(project["hypothesis"]) + '</p>',
             '<h2>Notes and assumptions</h2><p class="text">' + escape(project["notes"]) + '</p>',
             '<h2>Scope and sharing</h2><ul>' + ''.join('<li>' + escape(note) + '</li>' for note in POLICY) + '</ul>',
             '<h2>Experiment comparison</h2>']
    if comparison:
        parts.append('<p>' + str(len(comparison["variants"])) + ' of ' + str(len(experiment_ids)) + ' linked experiments. Arrays in settings are hashed summaries; full retained receipts remain in the workspace.</p>')
        parts.append('<h3>Changed parameter paths</h3><pre>' + _json(comparison["differing_parameters"]) + '</pre>')
        for variant in comparison["variants"]:
            parts.extend(['<h3>' + escape(str(variant["method"])) + ' · ' + variant["experiment_id"][:12] + '</h3>',
                          '<p class="text">' + escape(str(variant.get("hypothesis", ""))) + '</p>',
                          '<small>Receipt ' + variant["receipt_hash"] + '<br>Parameters ' + variant["params_hash"] + '<br>Result ' + variant["result_hash"] + '</small>',
                          '<h4>Scalar results</h4><table><thead><tr><th>Metric path</th><th>Value</th></tr></thead><tbody>' + ''.join('<tr><td>' + escape('.'.join(map(str, metric["path"]))) + '</td><td>' + escape(str(metric["value"])) + '</td></tr>' for metric in variant["metrics"]) + '</tbody></table>',
                          '<h4>Parameters</h4><pre>' + _json(variant["params"]) + '</pre>',
                          '<h4>Diagnostics and warnings</h4><pre>' + _json({"diagnostics": variant["diagnostics"], "warnings": variant["warnings"]}) + '</pre>'])
    else:
        parts.append('<p>No experiment is linked to this saved revision.</p>')
    parts.append('<h2>Saved figures and result series</h2>')
    for item, encoded in figures:
        parts.append('<figure><img alt="' + escape(item["name"], quote=True) + '" src="data:' + item["media_type"] + ';base64,' + encoded + '"><figcaption>' + escape(item["name"]) + ' · SHA-256 ' + item["sha256"] + '</figcaption></figure>')
    for item, drawing in series:
        parts.append('<figure>' + drawing + '<figcaption>' + escape('.'.join(item["path"])) + ' · ' + item["experiment_id"][:12] + ' · array index, original units unspecified · SHA-256 ' + item["sha256"] + '</figcaption></figure>')
    if not figures and not series:
        parts.append('<p>No eligible saved image or numeric result series. Linked plot definitions remain below.</p>')
    parts.append('<h2>Linked plot definitions</h2><pre>' + _json(plot_specs) + '</pre>')
    parts.append('<h2>Retained output downloads</h2><p>Bounded inert copies are included where listed as embedded. Other outputs remain in their original verified workspace receipt.</p><ul>')
    for item, encoded in downloads:
        parts.append('<li><a download="' + escape(item["name"], quote=True) + '" href="data:application/octet-stream;base64,' + encoded + '">' + escape(item["name"]) + '</a> · ' + str(item["bytes"]) + ' bytes · ' + item["sha256"] + '</li>')
    parts.extend(['</ul><pre>' + _json(artifacts) + '</pre>', '<h2>Entity mappings</h2><pre>' + _json(project["entity_mappings"]) + '</pre>',
                  '<h2>Verified evidence graph</h2><pre>' + _json(nodes) + '</pre>',
                  '<h2>Canonical evidence manifest</h2><p><a download="' + manifest_filename + '" href="data:application/json;base64,' + base64.b64encode(manifest_json.encode("utf-8")).decode("ascii") + '">Download evidence manifest</a></p>',
                  '<pre id="evidence-manifest">' + escape(manifest_json) + '</pre></body></html>'])
    content = '\n'.join(parts) + '\n'
    size = len(content.encode("utf-8"))
    if size > MAX_BYTES:
        raise ValueError("Project report exceeds 16 MiB; export a smaller saved project revision")
    return {"filename": filename, "media_type": "text/html", "content": content,
            "sha256": hashlib.sha256(content.encode("utf-8")).hexdigest(), "manifest_filename": manifest_filename,
            "manifest": manifest, "manifest_json": manifest_json,
            "metadata": {"bytes": size, "manifest_sha256": manifest["manifest_sha256"], "project_id": project_id, "revision": project["revision"],
                         "coverage": manifest["coverage"], "warnings": list(POLICY), "validation_scope": "Verified saved identities and bounded static report assembly; no rerun or provider query."}}
