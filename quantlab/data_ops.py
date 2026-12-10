"""General-purpose Data Engineering nodes for typed tables and series.

Numerical scaling and rolling/difference transforms delegate to C++20/Eigen
via quantlab-core.exe.
"""
from __future__ import annotations

import math
import random
from typing import Any

from . import native


def _rows_of(table: Any) -> list[dict[str, Any]]:
    if isinstance(table, dict) and isinstance(table.get("rows"), list):
        return [dict(r) for r in table["rows"] if isinstance(r, dict)]
    if isinstance(table, list):
        return [dict(r) for r in table if isinstance(r, dict)]
    raise ValueError("Data Engineering nodes require a Table input")


def _wrap_table(rows: list[dict[str, Any]], meta: dict[str, Any] | None = None) -> dict[str, Any]:
    cols = list(rows[0].keys()) if rows else []
    out: dict[str, Any] = {"kind": "table", "columns": cols, "rows": rows, "row_count": len(rows)}
    if meta:
        out.update(meta)
    return out


def run_data_op(operation: str, inputs: dict[str, Any], params: dict[str, Any] | None = None) -> dict[str, Any]:
    p = dict(params or {})
    op = str(operation or "filter").strip().lower()
    rows = _rows_of(inputs.get("table"))

    if op == "filter":
        col = str(p.get("column") or "")
        cmp_op = str(p.get("operator") or "gt")
        target = p.get("value")
        out = []
        for r in rows:
            val = r.get(col)
            if val is None:
                continue
            try:
                if cmp_op in ("gt", ">"): ok = float(val) > float(target)
                elif cmp_op in ("gte", ">="): ok = float(val) >= float(target)
                elif cmp_op in ("lt", "<"): ok = float(val) < float(target)
                elif cmp_op in ("lte", "<="): ok = float(val) <= float(target)
                elif cmp_op in ("eq", "=="): ok = str(val) == str(target) or float(val) == float(target)
                elif cmp_op in ("neq", "!="): ok = str(val) != str(target)
                elif cmp_op == "contains": ok = str(target).lower() in str(val).lower()
                else: ok = True
            except (TypeError, ValueError):
                ok = str(val) == str(target) if cmp_op in ("eq", "==") else (str(target).lower() in str(val).lower() if cmp_op == "contains" else False)
            if ok:
                out.append(r)
        return _wrap_table(out, {"filtered_from": len(rows)})

    if op == "select":
        cols = p.get("columns") or []
        drop = set(p.get("drop_columns") or [])
        if isinstance(cols, str):
            cols = [c.strip() for c in cols.split(",") if c.strip()]
        if cols:
            out = [{c: r.get(c) for c in cols if c not in drop} for r in rows]
        else:
            out = [{k: v for k, v in r.items() if k not in drop} for r in rows]
        return _wrap_table(out)

    if op == "sort":
        col = str(p.get("column") or "")
        desc = bool(p.get("descending", False))
        limit = int(p.get("limit", 0))
        out = sorted(rows, key=lambda r: (r.get(col) is None, r.get(col, 0)), reverse=desc)
        if limit > 0:
            out = out[:limit]
        return _wrap_table(out)

    if op == "deduplicate":
        key_cols = p.get("columns") or []
        if isinstance(key_cols, str):
            key_cols = [c.strip() for c in key_cols.split(",") if c.strip()]
        seen = set()
        out = []
        for r in rows:
            key = tuple(r.get(c) for c in (key_cols or sorted(r.keys())))
            if key not in seen:
                seen.add(key)
                out.append(r)
        return _wrap_table(out, {"removed": len(rows) - len(out)})

    if op == "impute":
        strategy = str(p.get("strategy", "mean"))
        cols = p.get("columns") or (list(rows[0].keys()) if rows else [])
        if isinstance(cols, str):
            cols = [c.strip() for c in cols.split(",") if c.strip()]
        fill_vals: dict[str, Any] = {}
        for c in cols:
            nums = [float(r[c]) for r in rows if isinstance(r.get(c), (int, float)) and not isinstance(r.get(c), bool) and math.isfinite(float(r[c]))]
            if not nums:
                fill_vals[c] = p.get("constant", 0.0)
            elif strategy == "median":
                s = sorted(nums)
                fill_vals[c] = s[len(s) // 2]
            elif strategy == "zero":
                fill_vals[c] = 0.0
            elif strategy == "constant":
                fill_vals[c] = p.get("constant", 0.0)
            else:
                fill_vals[c] = sum(nums) / len(nums)
        out = []
        prev: dict[str, Any] = {}
        for r in rows:
            nr = dict(r)
            for c in cols:
                v = nr.get(c)
                if v is None or (isinstance(v, float) and not math.isfinite(v)):
                    nr[c] = prev.get(c, fill_vals[c]) if strategy == "ffill" else fill_vals[c]
                else:
                    prev[c] = v
            out.append(nr)
        return _wrap_table(out, {"strategy": strategy})

    if op == "scale":
        method = str(p.get("method", "zscore"))
        cols = p.get("columns") or ([k for k, v in rows[0].items() if isinstance(v, (int, float)) and not isinstance(v, bool)] if rows else [])
        if isinstance(cols, str):
            cols = [c.strip() for c in cols.split(",") if c.strip()]
        out = [dict(r) for r in rows]
        fn = "minmax" if method == "minmax" else "zscore"
        for c in cols:
            vals = [None if r.get(c) is None else float(r[c]) for r in rows]
            res = native.run("logic_compute", {"operation": "math_transform", "function": fn, "a": vals})
            scaled = res.get("values", vals)
            for i, sv in enumerate(scaled):
                out[i][c] = sv
        return _wrap_table(out, {"method": method, "engine": "C++20/Eigen"})

    if op == "group_aggregate":
        group_col = str(p.get("group_by") or "")
        val_col = str(p.get("value_column") or "")
        agg = str(p.get("agg") or "mean")
        buckets: dict[Any, list[float]] = {}
        for r in rows:
            k = r.get(group_col)
            v = r.get(val_col)
            if v is not None and not isinstance(v, bool):
                buckets.setdefault(k, []).append(float(v))
        out = []
        for k, vals in buckets.items():
            if agg == "sum": res_v = sum(vals)
            elif agg == "min": res_v = min(vals)
            elif agg == "max": res_v = max(vals)
            elif agg == "count": res_v = len(vals)
            elif agg == "median":
                s = sorted(vals); res_v = s[len(s) // 2]
            else:
                res_v = sum(vals) / len(vals)
            out.append({group_col: k, f"{val_col}_{agg}": res_v, "count": len(vals)})
        return _wrap_table(out)

    if op == "join":
        right = _rows_of(inputs.get("table_b") or inputs.get("right"))
        key = str(p.get("on") or "date")
        how = str(p.get("how") or "inner")
        index: dict[Any, dict[str, Any]] = {r.get(key): r for r in right}
        out = []
        for lr in rows:
            k = lr.get(key)
            rr = index.get(k)
            if rr is None and how == "inner":
                continue
            merged = dict(lr)
            if rr:
                for rk, rv in rr.items():
                    if rk != key:
                        merged[rk if rk not in merged else f"{rk}_right"] = rv
            out.append(merged)
        return _wrap_table(out, {"join_key": key, "how": how})

    if op == "lag_diff":
        col = str(p.get("column") or "")
        mode = str(p.get("mode") or "pct_change")
        periods = int(p.get("periods", 1))
        vals = [None if r.get(col) is None else float(r[col]) for r in rows]
        res = native.run("logic_compute", {"operation": "math_transform", "function": mode, "a": vals, "periods": periods})
        new_col = f"{col}_{mode}_{periods}"
        out = [dict(r, **{new_col: v}) for r, v in zip(rows, res.get("values", vals))]
        return _wrap_table(out, {"added_column": new_col, "engine": "C++20/Eigen"})

    if op == "train_test_split":
        ratio = float(p.get("test_size", 0.2))
        shuffle = bool(p.get("shuffle", False))
        seed = int(p.get("seed", 42))
        items = list(rows)
        if shuffle:
            rng = random.Random(seed)
            rng.shuffle(items)
        cut = max(1, min(len(items) - 1, int(round(len(items) * (1.0 - ratio)))))
        return {
            "kind": "split",
            "train": _wrap_table(items[:cut]),
            "test": _wrap_table(items[cut:]),
            "train_count": cut,
            "test_count": len(items) - cut,
        }

    raise ValueError(f"Unsupported data engineering operation: {operation}")
