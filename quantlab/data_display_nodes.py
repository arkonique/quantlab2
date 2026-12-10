"""Typed Data/Variable nodes and Interactive Display/Viewer nodes for QuantLab2."""
from __future__ import annotations

import base64
import csv
import io
import json
import math
import re
from pathlib import Path
from typing import Any

from .node_types import normalize_port_type

DATA_VALUE_TYPES = ("number", "integer", "boolean", "string", "series", "table", "json", "image")
DEFAULT_LITERALS: dict[str, Any] = {
    "number": 10.0,
    "integer": 20,
    "boolean": True,
    "string": "hello",
    "series": [100.0, 101.4, 100.8, 102.9, 104.2, 103.5, 106.1],
    "table": [
        {"date": "2025-01-01", "value": 100.0, "volume": 1200},
        {"date": "2025-01-02", "value": 101.5, "volume": 1450},
        {"date": "2025-01-03", "value": 100.9, "volume": 1100},
        {"date": "2025-01-04", "value": 103.2, "volume": 1680},
        {"date": "2025-01-05", "value": 104.8, "volume": 1920},
    ],
    "json": {"label": "variable", "value": 1.0},
    "image": "",
}
MAX_DISPLAY_ROWS = 2000
MAX_FILE_BYTES = 16 * 1024 * 1024


def _coerce_number(val: Any) -> float:
    if isinstance(val, bool):
        return 1.0 if val else 0.0
    if isinstance(val, (int, float)):
        f = float(val)
        return f if math.isfinite(f) else 0.0
    if isinstance(val, dict):
        for k in ("last_value", "value", "final_value"):
            if k in val and val[k] is not None:
                return _coerce_number(val[k])
    if isinstance(val, str):
        s = val.strip()
        if not s:
            return 0.0
        f = float(s)
        return f if math.isfinite(f) else 0.0
    return float(val)


def _coerce_integer(val: Any) -> int:
    return int(round(_coerce_number(val)))


def _coerce_boolean(val: Any) -> bool:
    if isinstance(val, bool):
        return val
    if isinstance(val, (int, float)):
        return bool(val)
    if isinstance(val, dict):
        for k in ("last_value", "triggered", "value"):
            if k in val and val[k] is not None:
                return _coerce_boolean(val[k])
    if isinstance(val, str):
        s = val.strip().lower()
        if s in {"true", "1", "yes", "on", "y"}:
            return True
        if s in {"false", "0", "no", "off", "n", ""}:
            return False
    return bool(val)


def _coerce_series(val: Any) -> tuple[list[float], list[Any]]:
    if isinstance(val, dict):
        if isinstance(val.get("values"), list):
            vals = [_coerce_number(v) for v in val["values"] if v is not None]
            ts = list(val.get("timestamps") or list(range(len(vals))))[:len(vals)]
            return vals, ts
        if isinstance(val.get("close"), list):
            vals = [_coerce_number(v) for v in val["close"] if v is not None]
            ts = list(val.get("timestamps") or list(range(len(vals))))[:len(vals)]
            return vals, ts
        if isinstance(val.get("value"), list):
            vals = [_coerce_number(v) for v in val["value"] if v is not None]
            return vals, list(range(len(vals)))
    if isinstance(val, list):
        vals = [_coerce_number(v) for v in val if v is not None]
        return vals, list(range(len(vals)))
    if isinstance(val, str):
        s = val.strip()
        if not s:
            return [], []
        if s.startswith("["):
            parsed = json.loads(s)
            return _coerce_series(parsed)
        parts = [p.strip() for p in s.replace("\n", ",").split(",") if p.strip()]
        vals = [_coerce_number(p) for p in parts]
        return vals, list(range(len(vals)))
    if isinstance(val, (int, float)):
        return [float(val)], [0]
    return [], []


def _parse_csv_text(text: str, limit: int = 50000) -> list[dict[str, Any]]:
    reader = csv.DictReader(io.StringIO(text))
    rows: list[dict[str, Any]] = []
    for i, raw_row in enumerate(reader):
        if i >= limit:
            break
        row: dict[str, Any] = {}
        for k, v in raw_row.items():
            if k is None:
                continue
            key = str(k).strip()
            if v is None:
                row[key] = None
            else:
                sv = str(v).strip()
                try:
                    if sv != "" and sv.lower() not in {"nan", "inf", "-inf"}:
                        num = float(sv)
                        row[key] = int(num) if num.is_integer() and "." not in sv and "e" not in sv.lower() else num
                    else:
                        row[key] = sv
                except ValueError:
                    row[key] = sv
        rows.append(row)
    return rows


def _coerce_table(val: Any) -> list[dict[str, Any]]:
    if isinstance(val, dict):
        if isinstance(val.get("rows"), list):
            return [r if isinstance(r, dict) else {"value": r} for r in val["rows"]]
        if isinstance(val.get("records"), list):
            return [r if isinstance(r, dict) else {"value": r} for r in val["records"]]
        if isinstance(val.get("values"), list):
            ts = val.get("timestamps") or list(range(len(val["values"])))
            return [{"x": ts[i] if i < len(ts) else i, "value": v} for i, v in enumerate(val["values"])]
        return [val]
    if isinstance(val, list):
        return [r if isinstance(r, dict) else {"index": i, "value": r} for i, r in enumerate(val)]
    if isinstance(val, str):
        s = val.strip()
        if not s:
            return []
        if s.startswith("[") or s.startswith("{"):
            return _coerce_table(json.loads(s))
        return _parse_csv_text(s)
    return []


def _read_local_file_text(file_path: str) -> str:
    p = Path(file_path).expanduser()
    if not p.is_file():
        raise ValueError(f"File not found: {file_path}")
    if p.stat().st_size > MAX_FILE_BYTES:
        raise ValueError(f"File exceeds {MAX_FILE_BYTES // (1024 * 1024)} MiB limit: {file_path}")
    return p.read_text(encoding="utf-8", errors="replace")


def run_data_value_node(service, body: dict[str, Any]) -> dict[str, Any]:
    """Execute a typed Data/Variable node (inline literal, file input, or wired pass-through)."""
    raw_type = body.get("data_type") or (body.get("params") or {}).get("data_type") or "number"
    dtype = normalize_port_type(str(raw_type))
    if dtype not in DATA_VALUE_TYPES:
        dtype = "json"

    has_wire = body.get("value") is not None
    file_path = str(body.get("file_path") or "").strip()
    inline_text = body.get("inline_text")
    literal = body.get("literal")
    source_kind = "wire" if has_wire else ("file" if file_path else "literal")

    raw_input = body.get("value") if has_wire else (literal if literal is not None else DEFAULT_LITERALS.get(dtype))

    # Hydrate dataset dict / ID if wired into table or image
    if has_wire and dtype == "table":
        hydrated = service._hydrate_table(raw_input)
        rows = _coerce_table(hydrated)
        cols = list(rows[0].keys()) if rows and isinstance(rows[0], dict) else []
        return {
            "kind": "table",
            "data_type": "table",
            "source": source_kind,
            "rows": rows,
            "row_count": len(rows),
            "columns": cols,
            "value": {"kind": "table", "rows": rows, "columns": cols, "row_count": len(rows)},
            "engine": "QuantLab2 Typed Data",
        }

    if dtype == "number":
        num = _coerce_number(raw_input)
        return {"kind": "data_value", "data_type": "number", "source": source_kind,
                "value": num, "last_value": num, "engine": "QuantLab2 Typed Data"}

    if dtype == "integer":
        ival = _coerce_integer(raw_input)
        return {"kind": "data_value", "data_type": "integer", "source": source_kind,
                "value": ival, "last_value": ival, "engine": "QuantLab2 Typed Data"}

    if dtype == "boolean":
        bval = _coerce_boolean(raw_input)
        return {"kind": "data_value", "data_type": "boolean", "source": source_kind,
                "value": bval, "last_value": bval, "triggered": bval, "engine": "QuantLab2 Typed Data"}

    if dtype == "string":
        if not has_wire and file_path:
            sval = _read_local_file_text(file_path)
        else:
            sval = "" if raw_input is None else (json.dumps(raw_input) if isinstance(raw_input, (dict, list)) else str(raw_input))
        return {"kind": "data_value", "data_type": "string", "source": source_kind,
                "value": sval, "last_value": sval, "length": len(sval), "engine": "QuantLab2 Typed Data"}

    if dtype == "series":
        if not has_wire and file_path:
            txt = _read_local_file_text(file_path)
            vals, ts = _coerce_series(txt)
        else:
            vals, ts = _coerce_series(raw_input)
        last_val = vals[-1] if vals else None
        return {
            "kind": "series",
            "data_type": "series",
            "source": source_kind,
            "values": vals,
            "timestamps": ts,
            "count": len(vals),
            "value": vals,
            "last_value": last_val,
            "engine": "QuantLab2 Typed Data",
        }

    if dtype == "table":
        if not has_wire and file_path:
            txt = _read_local_file_text(file_path)
            rows = _coerce_table(txt)
        elif not has_wire and isinstance(inline_text, str) and inline_text.strip():
            rows = _coerce_table(inline_text)
        else:
            rows = _coerce_table(raw_input)
        cols = list(rows[0].keys()) if rows and isinstance(rows[0], dict) else []
        return {
            "kind": "table",
            "data_type": "table",
            "source": source_kind,
            "rows": rows,
            "row_count": len(rows),
            "columns": cols,
            "value": {"kind": "table", "rows": rows, "columns": cols, "row_count": len(rows)},
            "engine": "QuantLab2 Typed Data",
        }

    if dtype == "image":
        if has_wire:
            img_obj = raw_input if isinstance(raw_input, dict) else {"kind": "image", "image_path": str(raw_input)}
            img_path = str(img_obj.get("image_path") or img_obj.get("path") or img_obj.get("annotated_path") or "")
            data_uri = img_obj.get("data_uri") or ""
        else:
            img_path = file_path or (str(raw_input) if isinstance(raw_input, str) else "")
            data_uri = str(body.get("data_uri") or "")
        return {
            "kind": "image",
            "data_type": "image",
            "source": source_kind,
            "image_path": img_path,
            "data_uri": data_uri,
            "value": {"kind": "image", "image_path": img_path, "data_uri": data_uri},
            "engine": "QuantLab2 Typed Data",
        }

    # Generic JSON
    if not has_wire and file_path:
        parsed = json.loads(_read_local_file_text(file_path))
    elif isinstance(raw_input, str):
        s = raw_input.strip()
        parsed = json.loads(s) if s else {}
    else:
        parsed = raw_input
    return {
        "kind": "data_value",
        "data_type": "json",
        "source": source_kind,
        "value": parsed,
        "last_value": parsed,
        "engine": "QuantLab2 Typed Data",
    }


def _image_to_data_uri(path_str: str) -> str:
    if not path_str:
        return ""
    p = Path(path_str).expanduser()
    if not p.is_file() or p.stat().st_size > 4 * 1024 * 1024:
        return ""
    ext = p.suffix.lower().lstrip(".")
    mime = {"png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg", "webp": "image/webp", "gif": "image/gif", "bmp": "image/bmp"}.get(ext)
    if not mime:
        return ""
    raw = p.read_bytes()
    return f"data:{mime};base64,{base64.b64encode(raw).decode('ascii')}"


def _detect_columns(rows: list[dict[str, Any]]) -> tuple[list[str], list[str]]:
    cols: list[str] = []
    seen = set()
    for row in rows[:200]:
        if isinstance(row, dict):
            for k in row.keys():
                if k not in seen:
                    seen.add(k)
                    cols.append(k)
    numeric_cols: list[str] = []
    for c in cols:
        nums = 0
        total = 0
        for row in rows[:100]:
            v = row.get(c) if isinstance(row, dict) else None
            if v is not None and v != "":
                total += 1
                if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(float(v)):
                    nums += 1
        if total > 0 and nums / total >= 0.6:
            numeric_cols.append(c)
    return cols, numeric_cols


_LIBRARY_PREFIX = re.compile(
    r"^(?:TA-?Lib|C\+\+\s*20|Eigen|Boost(?:\.Math)?|LightGBM|OpenCV|ONNX(?:\s+Runtime)?|HiGHS)\b[\s,·&/+-]*",
    re.IGNORECASE,
)


def chart_legend(value: Any) -> str:
    """Drop an implementation-library prefix from a chart title or series name."""
    label = re.sub(r"\s+", " ", str(value or "")).strip()
    for _ in range(8):
        nxt = _LIBRARY_PREFIX.sub("", label).strip()
        if nxt == label:
            break
        label = nxt
    return label or str(value or "").strip()


def run_display_node(service, body: dict[str, Any]) -> dict[str, Any]:
    """Normalize any visualization or raw data input into an interactive in-workspace Display payload."""
    from . import plots as plots_mod

    inp = body.get("input")
    if inp is None and body.get("dataset_id"):
        inp = body.get("dataset_id")
    opts = dict(body.get("options") or {})
    req_mode = str(body.get("view_mode") or opts.get("view_mode") or "auto").lower()
    req_chart = str(body.get("chart_type") or opts.get("chart_type") or "auto").lower()
    title = str(body.get("title") or body.get("name") or "Interactive Display").strip() or "Interactive Display"
    max_rows = max(10, min(MAX_DISPLAY_ROWS, int(opts.get("max_rows", 1000) or 1000)))

    mode = "json"
    chart_type = "line"
    rows: list[dict[str, Any]] = []
    columns: list[str] = []
    numeric_columns: list[str] = []
    mappings: dict[str, Any] = {}
    spec: dict[str, Any] | None = None
    plot_id: str | None = None
    total_rows = 0
    image_uri = ""
    detections: list[dict[str, Any]] = []
    summary_metrics: list[dict[str, Any]] = []
    raw_preview: Any = None
    source_kind = "empty"

    # Case 1: Plot receipt dict or 32-hex plot_id
    if isinstance(inp, dict) and isinstance(inp.get("spec"), dict) and inp.get("dataset_id"):
        source_kind = "plot"
        plot_id = inp.get("id")
        spec = inp["spec"]
        title = body.get("title") or inp.get("name") or title
        loaded = service.store.dataset_raw(spec["dataset_id"])
        if spec.get("collection", "records") == "records":
            records = service.store.read_blob(loaded["dataset"]["records_hash"])
        else:
            records = loaded.get("raw")
        if isinstance(records, list):
            total_rows = len(records)
            rows = [r if isinstance(r, dict) else {"index": i, "value": r} for i, r in enumerate(records[:max_rows])]
        chart_type = str(spec.get("type") or "line").lower()
        mappings = dict(spec.get("mappings") or {})
        mode = "table" if chart_type == "table" else "chart"
    elif isinstance(inp, str) and len(inp) == 32:
        # Could be plot_id or dataset_id
        try:
            plot_rec = plots_mod.get(service.store, inp)
            return run_display_node(service, {**body, "input": plot_rec})
        except Exception:
            loaded = service.store.dataset(inp)
            ds_rows = loaded.get("records") or []
            source_kind = "dataset"
            title = body.get("title") or loaded.get("dataset", {}).get("name") or title
            total_rows = len(ds_rows)
            rows = [r if isinstance(r, dict) else {"index": i, "value": r} for i, r in enumerate(ds_rows[:max_rows])]
            mode = "table"
    elif isinstance(inp, dict) and inp.get("kind") == "image":
        source_kind = "image"
        mode = "image"
        image_uri = str(inp.get("data_uri") or "") or _image_to_data_uri(str(inp.get("annotated_path") or inp.get("image_path") or inp.get("path") or ""))
        detections = list(inp.get("detections") or [])
        raw_preview = {k: v for k, v in inp.items() if k != "data_uri"}
    elif isinstance(inp, dict) and inp.get("kind") == "ohlcv":
        source_kind = "ohlcv"
        mode = "chart"
        chart_type = "candlestick"
        o, h, l, c = inp.get("open") or [], inp.get("high") or [], inp.get("low") or [], inp.get("close") or []
        v = inp.get("volume") or []
        ts = inp.get("timestamps") or list(range(len(c)))
        total_rows = len(c)
        for i in range(min(len(c), max_rows)):
            rows.append({
                "x": ts[i] if i < len(ts) else i,
                "open": o[i] if i < len(o) else c[i],
                "high": h[i] if i < len(h) else c[i],
                "low": l[i] if i < len(l) else c[i],
                "close": c[i],
                "volume": v[i] if i < len(v) else None,
            })
        mappings = {"x": ["x"], "y": ["close"], "open": ["open"], "high": ["high"], "low": ["low"], "close": ["close"], "volume": ["volume"]}
    elif isinstance(inp, dict) and (inp.get("kind") == "series" or (isinstance(inp.get("values"), list) and not isinstance(inp.get("rows"), list))):
        source_kind = "series"
        mode = "chart"
        chart_type = "line"
        vals = inp.get("values") or []
        ts = inp.get("timestamps") or list(range(len(vals)))
        total_rows = len(vals)
        rows = [{"x": ts[i] if i < len(ts) else i, "value": vals[i]} for i in range(min(len(vals), max_rows))]
        mappings = {"x": ["x"], "y": ["value"]}
    elif isinstance(inp, dict) and (inp.get("kind") == "table" or isinstance(inp.get("rows"), list) or (inp.get("id") and inp.get("records_hash"))):
        source_kind = "table"
        mode = "table"
        if inp.get("id") and inp.get("records_hash"):
            loaded = service.store.dataset(inp["id"])
            raw_rows = loaded.get("records") or []
            title = body.get("title") or inp.get("name") or title
        else:
            raw_rows = inp.get("rows") or []
        total_rows = len(raw_rows)
        rows = [r if isinstance(r, dict) else {"index": i, "value": r} for i, r in enumerate(raw_rows[:max_rows])]
    elif isinstance(inp, list):
        total_rows = len(inp)
        if inp and isinstance(inp[0], dict):
            source_kind = "table"
            mode = "table"
            rows = inp[:max_rows]
        else:
            source_kind = "series"
            mode = "chart"
            chart_type = "line"
            rows = [{"x": i, "value": v} for i, v in enumerate(inp[:max_rows])]
            mappings = {"x": ["x"], "y": ["value"]}
    elif isinstance(inp, dict):
        source_kind = "object"
        # Check if dict wraps an image path
        if inp.get("annotated_path") or inp.get("image_path"):
            image_uri = _image_to_data_uri(str(inp.get("annotated_path") or inp.get("image_path")))
            detections = list(inp.get("detections") or [])
            if image_uri:
                mode = "image"
        # Check if dict has a primary tabular list or series
        if mode != "image":
            for key in ("rows", "records", "topics", "detections", "top_terms", "predictions", "scores", "fitted"):
                val = inp.get(key)
                if isinstance(val, list) and val:
                    if isinstance(val[0], dict):
                        rows = val[:max_rows]
                        total_rows = len(val)
                        mode = "table"
                        break
                    elif isinstance(val[0], (int, float)):
                        rows = [{"x": i, "value": v} for i, v in enumerate(val[:max_rows])]
                        total_rows = len(val)
                        mappings = {"x": ["x"], "y": ["value"]}
                        mode = "chart"
                        chart_type = "line"
                        break
        for k, v in inp.items():
            if isinstance(v, (int, float, bool, str)) and len(str(v)) <= 120:
                summary_metrics.append({"metric": k, "value": v})
        if not rows and summary_metrics and mode != "image":
            rows = summary_metrics[:max_rows]
            total_rows = len(summary_metrics)
            mode = "table"
        raw_preview = inp
    elif inp is not None:
        source_kind = "scalar"
        mode = "json"
        summary_metrics = [{"metric": "value", "value": inp}]
        rows = summary_metrics
        total_rows = 1
        raw_preview = {"value": inp}

    if rows:
        columns, numeric_columns = _detect_columns(rows)
        if not mappings and numeric_columns:
            x_col = next((c for c in columns if c not in numeric_columns), columns[0])
            y_col = numeric_columns[0] if numeric_columns[0] != x_col else (numeric_columns[1] if len(numeric_columns) > 1 else numeric_columns[0])
            mappings = {"x": [x_col], "y": [y_col]}

    if req_mode in {"table", "chart", "image", "json"}:
        mode = req_mode
    if req_chart not in {"", "auto"}:
        chart_type = req_chart

    result: dict[str, Any] = {
        "kind": "display",
        "source_kind": source_kind,
        "title": chart_legend(title) or "Interactive Display",
        "mode": mode,
        "chart_type": chart_type,
        "plot_id": plot_id,
        "columns": columns,
        "numeric_columns": numeric_columns,
        "mappings": mappings,
        "rows": rows,
        "row_count": len(rows),
        "total_rows": total_rows or len(rows),
        "image_uri": image_uri,
        "detections": detections,
        "summary_metrics": summary_metrics[:40],
        "raw_preview": raw_preview if mode == "json" else None,
        "options": {
            "show_trendline": bool(opts.get("show_trendline", False)),
            "show_ma": bool(opts.get("show_ma", False)),
            "ma_window": int(opts.get("ma_window", 10) or 10),
            "show_bands": bool(opts.get("show_bands", False)),
            "show_points": bool(opts.get("show_points", False)),
            "show_grid": bool(opts.get("show_grid", True)),
            "log_y": bool(opts.get("log_y", False)),
            "save_to_disk": bool(opts.get("save_to_disk", False)),
            "export_filename": str(opts.get("export_filename") or ""),
        },
        "engine": "QuantLab2 Interactive Display",
    }

    if opts.get("save_to_disk") and rows:
        export_spec = spec or {
            "type": "table" if mode == "table" else chart_type,
            "mappings": mappings,
            "options": {"export_filename": str(opts.get("export_filename") or "")},
        }
        pseudo_receipt = {"id": plot_id or "display", "name": title, "spec": export_spec}
        export_dir, exported_files = plots_mod._export_plot_to_user_folder(service.store, pseudo_receipt, {"records": rows})
        result["export_dir"] = export_dir
        result["exported_files"] = exported_files

    return result
