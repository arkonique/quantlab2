"""Thin bridge to C++20/Eigen + Boost.Math Statistics & Econometrics engine."""
from __future__ import annotations

import math
from typing import Any

from . import native


def _finite_series(values: Any, name: str) -> dict[str, Any]:
    """Series port values are finite numbers. Leading null fitted points stay out of the plot."""
    kept: list[float] = []
    times: list[int] = []
    for index, value in enumerate(values or []):
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            continue
        number = float(value)
        if not math.isfinite(number):
            continue
        kept.append(number)
        times.append(index)
    return {"kind": "series", "name": name, "values": kept, "timestamps": times}


def _extract_numeric_list(val: Any) -> list[float]:
    if isinstance(val, dict) and val.get("kind") == "series":
        return [float(x) for x in val.get("values", []) if x is not None]
    if isinstance(val, dict) and val.get("kind") == "ohlcv":
        return [float(x) for x in val.get("close", []) if x is not None]
    if isinstance(val, list):
        return [float(x) for x in val if x is not None]
    raise ValueError("Expected a typed Series or numeric array")


def _extract_matrix(table: Any, columns: list[str] | None = None) -> tuple[list[list[float]], list[str]]:
    if isinstance(table, dict) and "rows" in table and isinstance(table["rows"], list):
        rows = table["rows"]
        if not rows:
            raise ValueError("Input table has no rows")
        cols = columns or [k for k, v in rows[0].items() if isinstance(v, (int, float)) and not isinstance(v, bool)]
        if not cols:
            raise ValueError("No numeric columns found in table")
        mat: list[list[float]] = []
        for row in rows:
            vals = []
            ok = True
            for c in cols:
                v = row.get(c)
                if v is None or isinstance(v, bool):
                    ok = False
                    break
                vals.append(float(v))
            if ok:
                mat.append(vals)
        return mat, cols
    if isinstance(table, list) and table and isinstance(table[0], list):
        return [[float(x) for x in r] for r in table], [f"x{i}" for i in range(len(table[0]))]
    raise ValueError("Expected a Table or 2D numeric matrix")


def run_stats_node(operation: str, inputs: dict[str, Any], params: dict[str, Any] | None = None) -> dict[str, Any]:
    """Execute statistical or econometric analysis in C++20 (Eigen + Boost.Math)."""
    p = dict(params or {})
    op = str(operation or "descriptive").strip().lower()

    from .resampling_nodes import OPERATIONS, run as run_resampling
    if op in OPERATIONS:
        return run_resampling(op, inputs, p)

    if op == "descriptive":
        x = _extract_numeric_list(inputs.get("series") or inputs.get("x"))
        return native.run("stats_compute", {"operation": "descriptive", "x": x})

    if op == "hypothesis_test":
        test = str(p.get("test", "ttest_2sample"))
        payload: dict[str, Any] = {"operation": "hypothesis_test", "test": test, "alpha": float(p.get("alpha", 0.05))}
        if test == "anova_oneway":
            groups = inputs.get("groups") or p.get("groups")
            if isinstance(groups, list):
                payload["groups"] = [_extract_numeric_list(g) for g in groups]
            else:
                mat, _ = _extract_matrix(inputs.get("table"))
                payload["groups"] = [[row[j] for row in mat] for j in range(len(mat[0]))]
        elif test == "chi_square":
            mat, _ = _extract_matrix(inputs.get("table") or p.get("table"))
            payload["table"] = mat
        else:
            payload["x"] = _extract_numeric_list(inputs.get("x") or inputs.get("series"))
            if test != "ttest_1sample":
                payload["y"] = _extract_numeric_list(inputs.get("y") or inputs.get("series_b"))
            else:
                payload["popmean"] = float(p.get("popmean", 0.0))
            if "equal_var" in p:
                payload["equal_var"] = bool(p["equal_var"])
        return native.run("stats_compute", payload)

    if op == "correlation":
        mat, cols = _extract_matrix(inputs.get("table") or inputs.get("data"), p.get("columns"))
        res = native.run("stats_compute", {"operation": "correlation", "data": mat, "method": str(p.get("method", "pearson"))})
        res["columns"] = cols
        return res

    if op in ("regression", "ols", "ridge"):
        table = inputs.get("table")
        if table is not None and isinstance(table, dict) and "rows" in table:
            target_col = str(p.get("target") or "")
            feature_cols = p.get("features")
            rows = table["rows"]
            if not target_col:
                num_cols = [k for k, v in rows[0].items() if isinstance(v, (int, float)) and not isinstance(v, bool)]
                target_col = num_cols[-1]
            if not feature_cols:
                feature_cols = [k for k, v in rows[0].items() if k != target_col and isinstance(v, (int, float)) and not isinstance(v, bool)]
            X, y = [], []
            for r in rows:
                if r.get(target_col) is None:
                    continue
                vals = [r.get(c) for c in feature_cols]
                if any(v is None for v in vals):
                    continue
                X.append([float(v) for v in vals])
                y.append(float(r[target_col]))
            res = native.run("stats_compute", {
                "operation": "ols", "X": X, "y": y,
                "intercept": bool(p.get("intercept", True)),
                "alpha": float(p.get("alpha", 0.0)),
            })
            res["feature_names"] = (["intercept"] if p.get("intercept", True) else []) + list(feature_cols)
            res["target"] = target_col
            return res
        X, cols = _extract_matrix(inputs.get("X"))
        y = _extract_numeric_list(inputs.get("y"))
        return native.run("stats_compute", {
            "operation": "ols", "X": X, "y": y,
            "intercept": bool(p.get("intercept", True)),
            "alpha": float(p.get("alpha", 0.0)),
        })

    if op == "acf_pacf":
        x = _extract_numeric_list(inputs.get("series") or inputs.get("x"))
        return native.run("stats_compute", {"operation": "acf_pacf", "x": x, "nlags": int(p.get("nlags", min(20, max(1, len(x) // 2))))})

    if op == "granger":
        x = _extract_numeric_list(inputs.get("x") or inputs.get("series"))
        y = _extract_numeric_list(inputs.get("y") or inputs.get("series_b"))
        return native.run("stats_compute", {"operation": "granger", "x": x, "y": y, "max_lag": int(p.get("max_lag", 2))})

    if op in ("arima", "sarima"):
        x = _extract_numeric_list(inputs.get("series") or inputs.get("x"))
        seasonal = op == "sarima"
        payload = {
            "operation": op, "x": x,
            "p": int(p.get("p", 1 if seasonal else 2)),
            "d": int(p.get("d", 1)),
            "q": int(p.get("q", 1 if seasonal else 0)),
            "horizon": int(p.get("horizon", 10)),
            "intercept": bool(p.get("intercept", True)),
        }
        if seasonal:
            payload.update({
                "P": int(p.get("P", 1)), "D": int(p.get("D", 0)), "Q": int(p.get("Q", 1)),
                "seasonal_period": int(p.get("seasonal_period", 5)),
            })
        result = native.run("stats_compute", payload)
        label = "SARIMA" if seasonal else "ARIMA"
        result["forecast"] = _finite_series(result.get("forecast"), label + " forecast")
        result["fitted"] = _finite_series(result.get("fitted"), label + " fitted")
        return result

    if op == "bootstrap":
        x = _extract_numeric_list(inputs.get("series") or inputs.get("x"))
        return native.run("stats_compute", {
            "operation": "bootstrap", "x": x,
            "n_boot": int(p.get("n_boot", 2000)),
            "confidence": float(p.get("confidence", 0.95)),
            "statistic": str(p.get("statistic", "mean")),
            "seed": int(p.get("seed", 42)),
        })

    raise ValueError(f"Unsupported statistics operation: {operation}")
