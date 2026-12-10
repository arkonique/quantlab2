"""General-purpose Data Engineering nodes for typed tables and series.

Numerical scaling and rolling/difference transforms delegate to C++20/Eigen
via quantlab-core.exe.
"""
from __future__ import annotations

from datetime import date, timedelta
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


def _optional_float(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    return number if math.isfinite(number) else None


def _cpp_math(function: str, values: list[float | None], **extra: Any) -> list[Any]:
    if not values:
        raise ValueError("C++ math transform requires at least one value")
    payload: dict[str, Any] = {"operation": "math_transform", "function": function, "a": values}
    payload.update(extra)
    result = native.run("logic_compute", payload)
    return list(result.get("values", values))


def _cpp_arith(operator: str, left: list[float | None], right: list[float | None] | None = None, scalar: float | None = None) -> list[Any]:
    payload: dict[str, Any] = {"operation": "arithmetic", "operator": operator, "a": left}
    if right is not None:
        payload["b"] = right
    else:
        payload["scalar"] = 0.0 if scalar is None else float(scalar)
    result = native.run("logic_compute", payload)
    return list(result.get("values", left))


def _cpp_compare(operator: str, left: list[float | None], right: list[float | None] | None = None, scalar: float | None = None) -> list[Any]:
    payload: dict[str, Any] = {"operation": "compare", "operator": operator, "a": left}
    if right is not None:
        payload["b"] = right
    else:
        payload["scalar"] = 0.0 if scalar is None else float(scalar)
    result = native.run("logic_compute", payload)
    return list(result.get("values", []))


def _as_number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    return number if math.isfinite(number) else None


def _flag(value: Any) -> bool | None:
    if value is None:
        return None
    if value is True or value == 1:
        return True
    if value is False or value == 0:
        return False
    return None


def _group_indexes(rows: list[dict[str, Any]], group_col: str) -> dict[Any, list[int]]:
    if not group_col:
        return {None: list(range(len(rows)))}
    groups: dict[Any, list[int]] = {}
    for index, row in enumerate(rows):
        groups.setdefault(row.get(group_col), []).append(index)
    return groups


def _ordered(rows: list[dict[str, Any]], indexes: list[int], time_col: str) -> list[int]:
    if not time_col:
        return list(indexes)
    return sorted(indexes, key=lambda index: (rows[index].get(time_col) is None, str(rows[index].get(time_col)), index))


def _iso_day(value: Any, column: str) -> date:
    text = str(value or "")[:10]
    try:
        return date.fromisoformat(text)
    except ValueError as error:
        raise ValueError("Calendar Sum needs ISO dates in " + column) from error


def _cpp_sum(values: list[float]) -> float:
    if not values:
        return 0.0
    if len(values) == 1:
        return float(values[0])
    rolled = _cpp_math("rolling_sum", values, window=len(values))
    total = _as_number(rolled[-1])
    if total is None:
        raise ValueError("C++ rolling sum did not return a total")
    return total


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

    if op == "group_scale":
        group_col = str(p.get("group_column") or "")
        if not group_col:
            raise ValueError("Group Standardize needs a group column")
        cols = p.get("columns") or []
        if isinstance(cols, str):
            cols = [c.strip() for c in cols.split(",") if c.strip()]
        if not cols:
            raise ValueError("Group Standardize needs at least one column")
        suffix = "_z" if p.get("suffix") is None else str(p.get("suffix"))
        groups: dict[Any, list[int]] = {}
        for index, row in enumerate(rows):
            groups.setdefault(row.get(group_col), []).append(index)
        out = [dict(row) for row in rows]
        for col in cols:
            dest = f"{col}{suffix}" if suffix else col
            for indexes in groups.values():
                vals: list[float | None] = []
                for index in indexes:
                    value = rows[index].get(col)
                    if isinstance(value, bool) or not isinstance(value, (int, float)):
                        vals.append(None)
                    else:
                        number = float(value)
                        vals.append(number if math.isfinite(number) else None)
                finite = [value for value in vals if value is not None]
                if len(finite) < 2:
                    for index in indexes:
                        out[index][dest] = None
                    continue
                res = native.run("logic_compute", {"operation": "math_transform", "function": "zscore", "a": vals})
                scaled = res.get("values", vals)
                for index, value in zip(indexes, scaled):
                    out[index][dest] = value
        return _wrap_table(out, {"method": "zscore", "group_column": group_col, "engine": "C++20/Eigen"})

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

    if op == "stack":
        right = _rows_of(inputs.get("table_b") or inputs.get("right"))
        return _wrap_table([*rows, *right], {"how": "append"})

    if op == "column_math":
        operator = str(p.get("operator") or "add")
        left_name = str(p.get("column_a") or "")
        right_name = str(p.get("column_b") or "")
        output = str(p.get("output") or "")
        if not left_name or not output:
            raise ValueError("Column Math needs column_a and output")
        left = [_optional_float(row.get(left_name)) for row in rows]
        if right_name:
            right = [_optional_float(row.get(right_name)) for row in rows]
            values = _cpp_arith(operator, left, right=right)
        else:
            values = _cpp_arith(operator, left, scalar=float(p.get("scalar", 0.0)))
        out = [dict(row) for row in rows]
        for row, value in zip(out, values):
            row[output] = _as_number(value)
        return _wrap_table(out, {"operator": operator, "engine": "C++20/Eigen"})

    if op == "group_demean":
        column = str(p.get("column") or "")
        group_col = str(p.get("group_column") or "")
        output = str(p.get("output") or (column + "_dm" if column else ""))
        if not column or not output:
            raise ValueError("Group Demean needs a column and an output")
        out = [dict(row) for row in rows]
        for indexes in _group_indexes(rows, group_col).values():
            values = [_optional_float(rows[index].get(column)) for index in indexes]
            finite = [value for value in values if value is not None]
            if not finite:
                for index in indexes:
                    out[index][output] = None
                continue
            if len(finite) == 1:
                mean = finite[0]
            else:
                mean = _as_number(_cpp_math("rolling_mean", finite, window=len(finite))[-1])
                if mean is None:
                    raise ValueError("C++ rolling mean did not return a group mean")
            adjusted = _cpp_arith("sub", values, scalar=mean)
            for index, value in zip(indexes, adjusted):
                out[index][output] = _as_number(value)
        return _wrap_table(out, {"method": "demean", "group_column": group_col, "engine": "C++20/Eigen"})

    if op == "lagged_zscore":
        column = str(p.get("column") or "")
        group_col = str(p.get("group_column") or "")
        time_col = str(p.get("time_column") or "")
        output = str(p.get("output") or (column + "_lagged_z" if column else ""))
        window = int(p.get("window", 52))
        lag = int(p.get("lag", 1))
        min_std = float(p.get("min_std", 1e-12))
        if not column or not output:
            raise ValueError("Lagged Window Standardize needs a column and an output")
        if window < 2 or lag < 0:
            raise ValueError("Lagged Window Standardize needs a window of at least 2 and a lag of at least 0")
        out = [dict(row) for row in rows]
        for indexes in _group_indexes(rows, group_col).values():
            ordered = _ordered(rows, indexes, time_col)
            values = [_optional_float(rows[index].get(column)) for index in ordered]
            shifted = _cpp_math("shift", values, periods=lag) if lag else list(values)
            means = _cpp_math("rolling_mean", shifted, window=window)
            stds = _cpp_math("rolling_std", shifted, window=window)
            safe_std: list[float | None] = []
            for value in stds:
                number = _as_number(value)
                safe_std.append(None if number is None or abs(number) <= min_std else number)
            centered = _cpp_arith("sub", values, right=[_as_number(value) for value in means])
            scored = _cpp_arith("div", centered, right=safe_std)
            for index, value in zip(ordered, scored):
                out[index][output] = _as_number(value)
        return _wrap_table(out, {"method": "lagged_zscore", "window": window, "lag": lag, "engine": "C++20/Eigen"})

    if op == "log_return":
        column = str(p.get("column") or "")
        group_col = str(p.get("group_column") or "")
        time_col = str(p.get("time_column") or "")
        periods = int(p.get("periods", 1))
        lag = int(p.get("lag", 0))
        output = str(p.get("output") or "")
        if not column or not output:
            raise ValueError("Log Return needs a column and an output")
        if periods < 1:
            raise ValueError("Log Return periods must be at least 1")
        out = [dict(row) for row in rows]
        for indexes in _group_indexes(rows, group_col).values():
            ordered = _ordered(rows, indexes, time_col)
            values = [_optional_float(rows[index].get(column)) for index in ordered]
            logged = _cpp_math("log", values)
            diffs = _cpp_math("diff", logged, periods=periods)
            if lag:
                diffs = _cpp_math("shift", diffs, periods=lag)
            for index, value in zip(ordered, diffs):
                out[index][output] = _as_number(value)
        return _wrap_table(out, {"method": "log_return", "periods": periods, "lag": lag, "engine": "C++20/Eigen"})

    if op == "threshold_code":
        column = str(p.get("column") or "")
        output = str(p.get("output") or "")
        rule = str(p.get("rule") or "sign")
        if not column or not output:
            raise ValueError("Threshold Code needs a column and an output")
        values = [_optional_float(row.get(column)) for row in rows]
        coded: list[float | None]
        if rule == "sign":
            flags = _cpp_compare("gt", values, scalar=float(p.get("level", 0.0)))
            coded = [None if _flag(flag) is None else (1.0 if _flag(flag) else -1.0) for flag in flags]
        elif rule == "bands":
            below = _cpp_compare("lt", values, scalar=float(p.get("low", 30.0)))
            above = _cpp_compare("gt", values, scalar=float(p.get("high", 70.0)))
            coded = []
            for low_flag, high_flag in zip(below, above):
                low_bit, high_bit = _flag(low_flag), _flag(high_flag)
                if low_bit is None or high_bit is None:
                    coded.append(None)
                elif low_bit:
                    coded.append(1.0)
                elif high_bit:
                    coded.append(-1.0)
                else:
                    coded.append(0.0)
        elif rule == "above":
            other = str(p.get("other_column") or "")
            if not other:
                raise ValueError("Threshold Code rule above needs other_column")
            flags = _cpp_compare("gt", values, right=[_optional_float(row.get(other)) for row in rows])
            coded = [None if _flag(flag) is None else (1.0 if _flag(flag) else -1.0) for flag in flags]
        else:
            raise ValueError("Threshold Code rule must be sign, bands, or above")
        out = [dict(row) for row in rows]
        for row, value in zip(out, coded):
            row[output] = value
        return _wrap_table(out, {"rule": rule, "engine": "C++20/Eigen"})

    if op == "calendar_sum":
        value_col = str(p.get("value_column") or "")
        time_col = str(p.get("time_column") or "")
        group_col = str(p.get("group_column") or "")
        output = str(p.get("output") or "")
        window_days = int(p.get("window_days", 28))
        if not value_col or not time_col or not output:
            raise ValueError("Calendar Sum needs a value column, a time column, and an output")
        if window_days < 1:
            raise ValueError("Calendar Sum window must be at least 1 day")
        out = [dict(row) for row in rows]
        for indexes in _group_indexes(rows, group_col).values():
            daily: dict[date, list[float]] = {}
            row_days: dict[int, date] = {}
            for index in indexes:
                day = _iso_day(rows[index].get(time_col), time_col)
                row_days[index] = day
                number = _optional_float(rows[index].get(value_col))
                if number is not None:
                    daily.setdefault(day, []).append(number)
            totals = {day: _cpp_sum(values) for day, values in daily.items()}
            window_sum: dict[date, float] = {}
            for day in set(row_days.values()):
                start = day - timedelta(days=window_days - 1)
                window_sum[day] = _cpp_sum([totals[item] for item in totals if start <= item <= day])
            for index, day in row_days.items():
                out[index][output] = window_sum[day]
        return _wrap_table(out, {"window_days": window_days, "engine": "C++20/Eigen"})

    if op == "sample_dates":
        time_col = str(p.get("time_column") or "")
        step = int(p.get("step", 20))
        offset = int(p.get("offset", 0))
        horizon = int(p.get("horizon", 0))
        if not time_col:
            raise ValueError("Sample Dates needs a time column")
        if step < 1 or offset < 0 or horizon < 0:
            raise ValueError("Sample Dates step must be at least 1 and offset and horizon must be at least 0")
        days = sorted({_iso_day(row.get(time_col), time_col) for row in rows})
        last = len(days) - horizon
        chosen = {days[index] for index in range(offset, last, step)}
        kept = [dict(row) for row in rows if _iso_day(row.get(time_col), time_col) in chosen]
        return _wrap_table(kept, {"step": step, "offset": offset, "horizon": horizon})

    if op == "group_indicator":
        from . import indicators

        indicator = str(p.get("indicator") or "").strip().lower()
        meta = indicators.INDICATOR_META.get(indicator)
        if meta is None:
            raise ValueError("Unknown technical indicator: " + indicator)
        group_col = str(p.get("group_column") or "")
        time_col = str(p.get("time_column") or "")
        value_col = str(p.get("value_column") or "close")
        output = str(p.get("output") or "")
        output_key = str(p.get("output_key") or "")
        if not output:
            raise ValueError("Grouped Indicator needs an output column")
        reserved = {"group_column", "time_column", "value_column", "output", "output_key", "indicator",
                    "open_column", "high_column", "low_column", "close_column", "volume_column"}
        ind_params = {key: value for key, value in p.items() if key not in reserved and value != ""}
        for source, dest in (("fast_period", "fast"), ("slow_period", "slow"), ("signal_period", "signal"), ("std_dev", "std_mult")):
            if source in ind_params and dest not in ind_params:
                ind_params[dest] = ind_params.pop(source)
        out = [dict(row) for row in rows]
        engine = "C++20/TA-Lib-0.6.4"
        for indexes in _group_indexes(rows, group_col).values():
            ordered = _ordered(rows, indexes, time_col)
            if meta["input_type"] == "ohlcv":
                close_col = str(p.get("close_column") or value_col or "close")
                primary = {
                    "kind": "ohlcv",
                    "open": [rows[index].get(str(p.get("open_column") or "open")) for index in ordered],
                    "high": [rows[index].get(str(p.get("high_column") or "high")) for index in ordered],
                    "low": [rows[index].get(str(p.get("low_column") or "low")) for index in ordered],
                    "close": [rows[index].get(close_col) for index in ordered],
                    "volume": [rows[index].get(str(p.get("volume_column") or "volume")) for index in ordered],
                    "timestamps": [rows[index].get(time_col) if time_col else index for index in ordered],
                }
            else:
                primary = {
                    "kind": "series",
                    "values": [rows[index].get(value_col) for index in ordered],
                    "timestamps": [rows[index].get(time_col) if time_col else index for index in ordered],
                }
            computed = indicators.compute_indicator(indicator, primary, ind_params)
            engine = str(computed.get("engine") or engine)
            series = computed["outputs"].get(output_key) if output_key else computed.get("values")
            if not isinstance(series, list) or len(series) != len(ordered):
                available = ", ".join(computed.get("outputs", {})) or "value"
                raise ValueError("Grouped Indicator output_key must name one returned series: " + available)
            for index, value in zip(ordered, series):
                out[index][output] = _as_number(value)
        return _wrap_table(out, {"indicator": indicator, "engine": engine})

    if op == "train_test_split":
        ratio = float(p.get("test_size", p.get("test_ratio", 0.2)))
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
