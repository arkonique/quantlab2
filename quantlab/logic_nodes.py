"""Typed logic, comparison, crossover, arithmetic, and control-flow nodes.

All numerical and vectorized array computations execute natively in C++20/Eigen
via quantlab-core.exe (`logic_compute`). Zero Python numerical computation.
"""
from __future__ import annotations

import math
from typing import Any

from . import native


def _clean_float_list(values: list[Any]) -> list[float | None]:
    out: list[float | None] = []
    for v in values:
        if v is None:
            out.append(None)
        elif isinstance(v, bool):
            out.append(1.0 if v else 0.0)
        else:
            f = float(v)
            out.append(f if math.isfinite(f) else None)
    return out


def _make_series(values: list[Any], name: str = "series", timestamps: list[Any] | None = None) -> dict[str, Any]:
    return {
        "kind": "series",
        "name": name,
        "values": values,
        "timestamps": list(timestamps) if timestamps is not None else list(range(len(values))),
    }


def _to_series_values(val: Any) -> tuple[list[float | None] | None, float | None, list[Any] | None]:
    if isinstance(val, dict) and val.get("kind") == "series":
        return _clean_float_list(val.get("values", [])), None, val.get("timestamps")
    if isinstance(val, dict) and val.get("kind") == "ohlcv":
        return _clean_float_list(val.get("close", [])), None, val.get("timestamps")
    if isinstance(val, list):
        return _clean_float_list(val), None, None
    if isinstance(val, bool):
        return None, (1.0 if val else 0.0), None
    if isinstance(val, (int, float)) and math.isfinite(float(val)):
        return None, float(val), None
    raise ValueError(f"Unsupported logic input type: {type(val).__name__}")


def validate_scalar_compare(inputs, params=None, *, allow_refs=False):
    p = {} if params is None else params
    if not isinstance(inputs, dict) or set(inputs) - {"a", "b"} or not isinstance(p, dict) or set(p) - {"operator", "scalar"}:
        raise ValueError("Scalar comparison accepts numeric a/b and operator/scalar controls")
    if p.get("operator", "lt") not in {"gt", "gte", "lt", "lte", "eq", "neq"}:
        raise ValueError("Choose gt, gte, lt, lte, eq or neq")
    values = {"a": inputs.get("a"), "b": inputs.get("b") if inputs.get("b") is not None else p.get("scalar", .05)}
    for name, value in values.items():
        if allow_refs and isinstance(value, dict) and set(value) == {"$ref"} and isinstance(value["$ref"], str):
            continue
        if type(value) not in (int, float) or not math.isfinite(value):
            raise ValueError("Scalar comparison " + name + " must be finite; unavailable inference is not a decision")
    return values


def run_logic_node(operation: str, inputs: dict[str, Any], params: dict[str, Any] | None = None) -> dict[str, Any]:
    """Execute boolean, comparison, crossover, arithmetic, math, or constant operations."""
    p = dict(params or {})
    op = str(operation or "").strip().lower()

    if op == "scalar_compare":
        values = validate_scalar_compare(inputs, p)
        result = native.run("logic_compute", {"operation": "compare", "operator": p.get("operator", "lt"),
                                              "a": [values["a"]], "scalar": values["b"]})
        value = bool(result["last_value"])
        return {"kind": "boolean", "value": value, "last_value": value, "engine": result.get("engine"),
                "operator": p.get("operator", "lt"), "a": values["a"], "b": values["b"]}

    if op == "constant":
        kind = str(p.get("data_type", "number"))
        raw = p.get("value", 0)
        if kind == "boolean":
            val = raw if isinstance(raw, bool) else str(raw).strip().lower() in {"1", "true", "yes"}
            return {"kind": "boolean", "value": val}
        if kind == "integer":
            return {"kind": "integer", "value": int(raw)}
        if kind == "string":
            return {"kind": "string", "value": str(raw)}
        return {"kind": "number", "value": float(raw)}

    if op == "series_extract":
        table = inputs.get("table")
        if not isinstance(table, dict) or not isinstance(table.get("rows"), list):
            raise ValueError("Series Extract requires a Table input")
        rows = table["rows"]
        col = str(p.get("column") or "")
        if not col and rows:
            col = next((k for k, v in rows[0].items() if isinstance(v, (int, float)) and not isinstance(v, bool)), "")
        ts_col = str(p.get("timestamp_column") or "date")
        vals = [None if r.get(col) is None else float(r[col]) for r in rows]
        ts = [r.get(ts_col, i) for i, r in enumerate(rows)]
        return _make_series(vals, name=col or "series", timestamps=ts)

    if op == "ohlcv_extract":
        table = inputs.get("table")
        if not isinstance(table, dict) or not isinstance(table.get("rows"), list):
            raise ValueError("OHLCV Extract requires a Table input")
        rows = table["rows"]
        def pick(key, aliases):
            c = str(p.get(key) or "")
            if c:
                return c
            if rows:
                low = {k.lower(): k for k in rows[0].keys()}
                for a in aliases:
                    if a in low:
                        return low[a]
            return ""
        c_col = pick("close", ("close", "adj_close", "price", "value"))
        o_col = pick("open", ("open",)) or c_col
        h_col = pick("high", ("high",)) or c_col
        l_col = pick("low", ("low",)) or c_col
        v_col = pick("volume", ("volume", "vol"))
        t_col = pick("timestamp", ("date", "timestamp", "time", "datetime"))
        return {
            "kind": "ohlcv",
            "timestamps": [r.get(t_col, i) for i, r in enumerate(rows)],
            "open": _clean_float_list([r.get(o_col) for r in rows]),
            "high": _clean_float_list([r.get(h_col) for r in rows]),
            "low": _clean_float_list([r.get(l_col) for r in rows]),
            "close": _clean_float_list([r.get(c_col) for r in rows]),
            "volume": _clean_float_list([r.get(v_col, 0.0) if v_col else 0.0 for r in rows]),
        }

    if op == "series_combine":
        series_map: dict[str, list[Any]] = {}
        timestamps: list[Any] | None = None
        for k, v in inputs.items():
            if isinstance(v, dict) and v.get("kind") == "series":
                series_map[v.get("name") or k] = v.get("values", [])
                if timestamps is None:
                    timestamps = v.get("timestamps")
        if not series_map:
            raise ValueError("Series Combine requires at least one Series input")
        n = min(len(v) for v in series_map.values())
        rows = []
        for i in range(n):
            row = {"timestamp": timestamps[i] if timestamps and i < len(timestamps) else i}
            for name, vals in series_map.items():
                row[name] = vals[i]
            rows.append(row)
        return {"kind": "table", "columns": list(rows[0].keys()) if rows else [], "rows": rows}

    if op in ("compare", "gt", "gte", "lt", "lte", "eq", "neq"):
        cmp_op = str(p.get("operator", op if op != "compare" else "gt"))
        a_arr, a_sc, ts = _to_series_values(inputs.get("a"))
        b_in = inputs.get("b")
        if a_arr is None and b_in is not None:
            b_arr, b_sc, ts = _to_series_values(b_in)
            if b_arr is None:
                # Scalar compare
                a_arr = [a_sc]
                res = native.run("logic_compute", {"operation": "compare", "operator": cmp_op, "a": a_arr, "scalar": b_sc})
                val = bool(res.get("last_value", False))
                return {"kind": "boolean", "value": val, "last_value": val, "engine": res.get("engine")}
        payload: dict[str, Any] = {"operation": "compare", "operator": cmp_op, "a": a_arr}
        if b_in is not None:
            b_arr, b_sc, _ = _to_series_values(b_in)
            if b_arr is not None:
                payload["b"] = b_arr
            else:
                payload["scalar"] = b_sc
        else:
            payload["scalar"] = float(p.get("scalar", 0.0))
        res = native.run("logic_compute", payload)
        res["kind"] = "series"
        res["name"] = f"compare_{cmp_op}"
        res["timestamps"] = ts or list(range(len(res.get("values", []))))
        return res

    if op in ("crossover", "crosses_above", "crosses_below"):
        direction = "above" if op == "crosses_above" else ("below" if op == "crosses_below" else str(p.get("direction", "above")))
        a_arr, _, ts = _to_series_values(inputs.get("a"))
        if a_arr is None:
            raise ValueError("Crossover requires a Series input on port a")
        payload = {"operation": "crossover", "direction": direction, "a": a_arr}
        b_in = inputs.get("b")
        if b_in is not None:
            b_arr, b_sc, _ = _to_series_values(b_in)
            if b_arr is not None:
                payload["b"] = b_arr
            else:
                payload["scalar"] = b_sc
        else:
            payload["scalar"] = float(p.get("scalar", 0.0))
        res = native.run("logic_compute", payload)
        res["kind"] = "signal"
        res["timestamps"] = ts or list(range(len(res.get("values", []))))
        return res

    if op in ("boolean", "and", "or", "not", "xor", "nand", "any", "all"):
        bop = str(p.get("operator", op if op != "boolean" else "and"))
        a_arr, a_sc, ts = _to_series_values(inputs.get("a"))
        if a_arr is None:
            a_arr = [a_sc]
            scalar_mode = True
        else:
            scalar_mode = False
        payload = {"operation": "boolean", "operator": bop, "a": a_arr}
        if bop not in {"not", "any", "all"}:
            b_arr, b_sc, _ = _to_series_values(inputs.get("b"))
            payload["b"] = b_arr if b_arr is not None else [b_sc] * len(a_arr)
        res = native.run("logic_compute", payload)
        if bop in {"any", "all"} or scalar_mode:
            val = res.get("result") if bop in {"any", "all"} else res.get("last_value")
            bval = bool(val)
            return {"kind": "boolean", "value": bval, "last_value": bval, "true_count": res.get("true_count", 0), "engine": res.get("engine")}
        res["kind"] = "series"
        res["name"] = f"bool_{bop}"
        res["timestamps"] = ts or list(range(len(res.get("values", []))))
        return res

    if op in ("arithmetic", "add", "sub", "mul", "div", "pow", "min", "max", "ratio_pct"):
        aop = str(p.get("operator", op if op != "arithmetic" else "add"))
        a_arr, a_sc, ts = _to_series_values(inputs.get("a"))
        scalar_mode = a_arr is None
        if a_arr is None:
            a_arr = [a_sc]
        payload = {"operation": "arithmetic", "operator": aop, "a": a_arr}
        b_in = inputs.get("b")
        if b_in is not None:
            b_arr, b_sc, _ = _to_series_values(b_in)
            if b_arr is not None:
                payload["b"] = b_arr
                scalar_mode = False
            else:
                payload["scalar"] = b_sc
        else:
            payload["scalar"] = float(p.get("scalar", 0.0))
        res = native.run("logic_compute", payload)
        if scalar_mode:
            return {"kind": "number", "value": res.get("last_value"), "last_value": res.get("last_value"), "engine": res.get("engine")}
        res["kind"] = "series"
        res["name"] = f"arith_{aop}"
        res["timestamps"] = ts or list(range(len(res.get("values", []))))
        return res

    if op in ("math_transform", "shift", "diff", "pct_change", "zscore", "minmax", "rolling_mean", "rolling_std", "clip", "abs", "log", "exp", "sqrt"):
        fn = str(p.get("function", op if op != "math_transform" else "abs"))
        a_arr, _, ts = _to_series_values(inputs.get("a") or inputs.get("series"))
        if a_arr is None:
            raise ValueError("Math Transform requires a Series input")
        payload = {k: v for k, v in p.items() if k not in {"operation"}}
        payload.update({"operation": "math_transform", "function": fn, "a": a_arr})
        res = native.run("logic_compute", payload)
        res["kind"] = "series"
        res["name"] = fn
        res["timestamps"] = ts or list(range(len(res.get("values", []))))
        return res

    # Control-flow routing nodes
    if op == "if_else":
        cond = inputs.get("condition")
        flag = _eval_truthy(cond)
        chosen = inputs.get("if_true") if flag else inputs.get("if_false")
        return {"kind": "control_result", "branch": "if_true" if flag else "if_false", "condition": flag, "output": chosen}

    if op == "gate":
        flag = _eval_truthy(inputs.get("condition"))
        return {"kind": "control_result", "passed": flag, "output": inputs.get("value") if flag else None}

    if op == "switch":
        key = str(inputs.get("selector", p.get("selector", "")))
        cases = p.get("cases") or {}
        chosen = inputs.get(f"case_{key}", cases.get(key, inputs.get("default")))
        return {"kind": "control_result", "selected": key, "output": chosen}

    if op == "merge":
        for k in ("a", "b", "c", "primary", "fallback"):
            if inputs.get(k) is not None:
                return inputs[k] if isinstance(inputs[k], dict) else {"kind": "json", "value": inputs[k]}
        return {"kind": "json", "value": None}

    if op == "for_each":
        items = inputs.get("items") or p.get("items") or []
        if isinstance(items, dict) and "rows" in items:
            items = items["rows"]
        max_iter = min(int(p.get("max_iterations", 100)), 1000)
        sliced = list(items)[:max_iter]
        return {"kind": "array", "items": sliced, "count": len(sliced)}

    if op == "while_loop":
        start = float(p.get("initial", 0.0))
        step = float(p.get("step", 1.0))
        limit = float(p.get("limit", 10.0))
        max_iter = min(int(p.get("max_iterations", 100)), 1000)
        trace = []
        val = start
        for _ in range(max_iter):
            if (step > 0 and val >= limit) or (step < 0 and val <= limit) or step == 0:
                break
            trace.append(val)
            val += step
        return {"kind": "series", "name": "while_trace", "values": trace, "iterations": len(trace), "final_value": val}

    raise ValueError(f"Unsupported logic/control operation: {operation}")


def _eval_truthy(val: Any) -> bool:
    if isinstance(val, bool):
        return val
    if isinstance(val, dict):
        if "triggered_last" in val:
            return bool(val["triggered_last"])
        if "last_value" in val and val["last_value"] is not None:
            return bool(val["last_value"])
        if "value" in val:
            return bool(val["value"])
        if "result" in val:
            return bool(val["result"])
    return bool(val)
