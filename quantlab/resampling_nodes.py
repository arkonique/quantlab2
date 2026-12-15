"""Strict typed inputs and retained execution identity for native strategy tests."""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import math
from pathlib import Path
from typing import Any

from . import native
from .store import digest

OPERATIONS = frozenset({"permutation_test", "block_bootstrap", "strategy_compare", "monte_carlo_paths", "multiple_testing"})
SCHEMA = "quantlab2.strategy-testing-execution.v1"
_SOURCE_HASH = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
_DLLS = ("opencv_world4120.dll", "lib_lightgbm.dll", "onnxruntime.dll")
_METHODS = {"moving", "circular", "stationary", "iid"}
_ALTERNATIVES = {"two_sided", "greater", "less"}
_STATISTICS = {"mean", "median", "std", "sharpe", "total_return", "max_drawdown"}
_PARAMETERS = {
    "permutation_test": {"design", "statistic", "mode", "alternative", "n_resamples", "seed", "alpha"},
    "block_bootstrap": {"method", "statistic", "block_length", "n_resamples", "confidence", "seed", "periods_per_year"},
    "strategy_compare": {"method", "statistic", "block_length", "n_resamples", "confidence", "seed", "null_value", "alternative", "alpha"},
    "monte_carlo_paths": {"method", "block_length", "horizon", "n_paths", "initial_wealth", "drawdown_threshold", "ruin_threshold", "confidence", "seed"},
    "multiple_testing": {"method", "alpha", "hypothesis_ids", "family_id", "complete_family_declared"},
}


def _ref(value):
    return isinstance(value, dict) and set(value) == {"$ref"} and isinstance(value["$ref"], str)


def _number(value, label):
    if type(value) not in (int, float):
        raise ValueError(label + " must be a finite number, not a missing value or Boolean")
    try:
        number = float(value)
    except (ValueError, OverflowError):
        raise ValueError(label + " must be a finite number") from None
    if not math.isfinite(number):
        raise ValueError(label + " must be finite")
    return number


def _timestamp_keys(values):
    if not values:
        return []
    numeric = type(values[0]) in (int, float)
    keys = []
    aware = None
    for value in values:
        if numeric:
            keys.append(_number(value, "Timestamp"))
        elif isinstance(value, str):
            try:
                parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
            except ValueError:
                raise ValueError("Series timestamps must be finite ordinals or ISO dates/times") from None
            current_aware = parsed.utcoffset() is not None
            if aware is None:
                aware = current_aware
            if current_aware != aware:
                raise ValueError("Series timestamps must not mix local and timezone-aware times")
            keys.append(parsed.astimezone(timezone.utc) if current_aware else parsed)
        else:
            raise ValueError("Series timestamps must use one numeric or ISO date/time representation")
    if any(keys[i] <= keys[i - 1] for i in range(1, len(keys))):
        raise ValueError("Series timestamps must be unique and strictly increasing; sort and align upstream")
    return keys


def _series(value, label, allow_refs=False):
    if allow_refs and _ref(value):
        return None, None
    timestamps = None
    if isinstance(value, dict) and value.get("kind") == "series":
        timestamps = value.get("timestamps")
        value = value.get("values")
    elif isinstance(value, dict) and value.get("kind") == "ohlcv":
        timestamps = value.get("timestamps")
        value = value.get("close")
    if not isinstance(value, list) or not 2 <= len(value) <= 200000:
        raise ValueError(label + " needs 2 to 200000 finite observations")
    numbers = [_number(item, label + " observation " + str(i)) for i, item in enumerate(value)]
    if timestamps is not None:
        if not isinstance(timestamps, list) or len(timestamps) != len(value):
            raise ValueError(label + " timestamps must match every observation")
        _timestamp_keys(timestamps)
    return numbers, deepcopy(timestamps)


def _select(inputs, names):
    supplied = [name for name in names if inputs.get(name) is not None]
    if len(supplied) > 1:
        raise ValueError("Connect only one of " + ", ".join(names))
    return inputs.get(supplied[0]) if supplied else None


def _parameters(operation, params, allow_refs=False):
    if not isinstance(params, dict) or set(params) - _PARAMETERS[operation]:
        raise ValueError("Unsupported " + operation + " parameters")
    p = deepcopy(params)
    for key, value in p.items():
        if allow_refs and _ref(value):
            continue
        if key in {"seed", "n_resamples", "n_paths", "block_length", "horizon"}:
            if type(value) is not int:
                raise ValueError(key + " must be an integer")
            if key == "seed" and not 0 <= value <= 2147483647:
                raise ValueError("seed must be between 0 and 2147483647")
            if key != "seed" and value < 1:
                raise ValueError(key + " must be positive")
            if key in {"n_resamples", "n_paths"} and value > 20000:
                raise ValueError(key + " exceeds 20000")
            if key == "horizon" and value > 200000:
                raise ValueError("horizon exceeds 200000 observations")
        elif key in {"alpha", "confidence", "periods_per_year", "null_value", "initial_wealth", "drawdown_threshold", "ruin_threshold"}:
            number = _number(value, key)
            if key in {"alpha", "confidence"} and not 0 < number < 1:
                raise ValueError(key + " must lie strictly between 0 and 1")
            if key in {"periods_per_year", "initial_wealth"} and number <= 0:
                raise ValueError(key + " must be positive")
            if key == "periods_per_year" and number > 1000000:
                raise ValueError("periods_per_year exceeds 1000000")
            if key == "drawdown_threshold" and not 0 < number <= 1:
                raise ValueError("drawdown_threshold must be a fraction in (0,1]")
            if key == "ruin_threshold" and not 0 <= number < 1:
                raise ValueError("ruin_threshold must be a fraction in [0,1)")
        elif key == "complete_family_declared" and type(value) is not bool:
            raise ValueError("complete_family_declared must be Boolean")
        elif key in {"design", "statistic", "mode", "alternative", "method", "family_id"} and not isinstance(value, str):
            raise ValueError(key + " must be text")
    choices = {"alternative": _ALTERNATIVES, "mode": {"monte_carlo", "exact"},
               "design": {"independent", "paired", "association", "circular"}}
    if operation == "multiple_testing":
        choices["method"] = {"bh", "by", "holm"}
    elif operation != "permutation_test":
        choices["method"] = _METHODS
    for key, allowed in choices.items():
        if key in p and not (allow_refs and _ref(p[key])) and p[key] not in allowed:
            raise ValueError("Unsupported " + key + ": " + str(p[key]))
    if operation == "block_bootstrap" and "statistic" in p and p["statistic"] not in _STATISTICS:
        raise ValueError("Unsupported bootstrap statistic")
    if operation == "strategy_compare" and p.get("statistic", "mean_difference") != "mean_difference":
        raise ValueError("Strategy comparison uses paired mean_difference")
    return p


def validate_request(operation, inputs, params=None, *, allow_refs=False):
    """Validate a new test without executing it; graph wires may remain unresolved."""
    if operation not in OPERATIONS:
        raise ValueError("Unsupported strategy-testing operation")
    if not isinstance(inputs, dict):
        raise ValueError("Test inputs must be an object")
    p = _parameters(operation, {} if params is None else params, allow_refs)
    if operation == "multiple_testing":
        if set(inputs) - {"p_values", "family_ids"}:
            raise ValueError("Multiple testing accepts p_values and optional family_ids")
        values = inputs.get("p_values")
        if allow_refs and _ref(values):
            return {"operation": operation, "params": p, "inputs": deepcopy(inputs)}
        if not isinstance(values, list) or not 1 <= len(values) <= 2000:
            raise ValueError("Supply 1 to 2000 p-values for the declared testing family")
        for value in values:
            if allow_refs and _ref(value):
                continue
            if not 0 <= _number(value, "p-value") <= 1:
                raise ValueError("p-values must lie in [0,1]")
        ids = inputs.get("family_ids", p.get("hypothesis_ids"))
        if not (allow_refs and _ref(ids)):
            if (not isinstance(ids, list) or len(ids) != len(values)
                    or any(not isinstance(item, str) or not item.strip() or len(item) > 120 for item in ids)
                    or len(set(ids)) != len(ids)):
                raise ValueError("Supply one distinct nonempty hypothesis ID for each p-value")
        family = p.get("family_id", "")
        if not isinstance(family, str) or len(family) > 200:
            raise ValueError("family_id must be bounded text")
        return {"operation": operation, "params": p, "inputs": deepcopy(inputs)}
    if set(inputs) - {"series", "x", "series_b", "y"}:
        raise ValueError("Test inputs must be Series X and optional Series Y")
    x, times_x = _series(_select(inputs, ("series", "x")), "Series X", allow_refs)
    paired = operation == "strategy_compare" or operation == "permutation_test" and p.get("design", "paired") != "independent"
    y = times_y = None
    if operation in {"permutation_test", "strategy_compare"}:
        y, times_y = _series(_select(inputs, ("series_b", "y")), "Series Y", allow_refs)
        if paired and x is not None and y is not None:
            if len(x) != len(y):
                raise ValueError("Paired inputs must have identical observation counts; align upstream")
            if (times_x is None) != (times_y is None) or times_x is not None and digest(times_x) != digest(times_y):
                raise ValueError("Paired inputs require identical timestamps; two plain arrays are positional")
    elif _select(inputs, ("series_b", "y")) is not None:
        raise ValueError(operation + " accepts one input series")
    if x is not None and type(p.get("block_length")) is int and p["block_length"] > len(x):
        raise ValueError("block_length must not exceed the input observation count")
    if operation in {"strategy_compare", "monte_carlo_paths"}:
        for name, values in (("Series X", x), ("Series Y", y)):
            if values is not None and any(value < -1 for value in values):
                raise ValueError(name + " must contain simple net returns greater than or equal to -1")
    return {"operation": operation, "params": p, "x": x, "y": y,
            "alignment": "timestamp_exact" if times_x is not None and paired else "separate_groups" if operation == "permutation_test" and not paired else "observation_order",
            "timestamps_sha256": digest(times_x) if times_x is not None else None}


def _sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def engine_identity(engine_path=None):
    engine = Path(engine_path) if engine_path is not None else native.executable()
    if not engine.is_file():
        raise RuntimeError("Build the C++ core before running strategy tests")
    dependencies = {}
    for name in _DLLS:
        candidate = engine.parent / name
        if not candidate.is_file():
            candidate = native.executable().parent / name
        dependencies[name] = _sha(candidate) if candidate.is_file() else None
    return {"executable_sha256": _sha(engine), "runtime_dll_sha256": dependencies}


def _code_identity():
    if _sha(Path(__file__)) != _SOURCE_HASH:
        raise RuntimeError("Strategy-testing implementation changed; restart the application")
    return {name: _sha(Path(__file__).with_name(name)) for name in ("resampling_nodes.py", "stats_nodes.py", "native.py")}


def _series_output(values, name, timestamps=None):
    if not isinstance(values, list):
        raise RuntimeError("Native test did not return a distribution array")
    numbers = [_number(value, "Native distribution") for value in values]
    return {"kind": "series", "name": name, "values": numbers,
            "timestamps": list(range(len(numbers))) if timestamps is None else timestamps}


def _table(rows, name):
    if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
        raise RuntimeError("Native test did not return its sample/summary table")
    return {"kind": "table", "name": name, "rows": rows,
            "columns": list(dict.fromkeys(key for row in rows for key in row))}


def run(operation, inputs, params=None, *, engine_path=None):
    validated = validate_request(operation, inputs, params)
    engine = Path(engine_path) if engine_path is not None else native.executable()
    identity, code = engine_identity(engine), _code_identity()
    p = validated["params"]
    if operation == "multiple_testing":
        payload = {"p_values": inputs["p_values"], "method": p.get("method", "holm"), "alpha": p.get("alpha", .05)}
        result = native.run("multiple_testing", payload, engine_path=engine)
        ids = inputs.get("family_ids", p.get("hypothesis_ids"))
        adjusted, rejected = result.get("adjusted_p_values"), result.get("rejected")
        if not isinstance(adjusted, list) or not isinstance(rejected, list) or len(adjusted) != len(ids) or len(rejected) != len(ids):
            raise RuntimeError("Native multiple-testing result has inconsistent family dimensions")
        result["correction_table"] = _table([{"hypothesis_id": identifier, "p_value": inputs["p_values"][i],
            "adjusted_p_value": adjusted[i], "rejected": rejected[i]} for i, identifier in enumerate(ids)], "Testing family")
        result.update(p_values=deepcopy(inputs["p_values"]), hypothesis_ids=ids,
                      family_id=p.get("family_id", ""), complete_family_declared=p.get("complete_family_declared", False))
        result["family_scope"] = "Correction covers supplied p-values only. Family completeness is the user's declaration, not verified search-history coverage."
    else:
        payload = {"operation": operation, "x": validated["x"], **p}
        if validated["y"] is not None:
            payload["y"] = validated["y"]
        result = native.run("stats_compute", payload, engine_path=engine)
        rows = result.get("sample_rows")
        value_key = "terminal_wealth" if operation == "monte_carlo_paths" else "statistic"
        if not isinstance(rows, list):
            raise RuntimeError("Native test did not retain draw-level results")
        draw_ids = [row["replicate"] for row in rows if row.get(value_key) is not None]
        if len(draw_ids) != len(result.get("replicates", [])):
            raise RuntimeError("Native distribution does not match retained draw identifiers")
        result["replicates"] = _series_output(result["replicates"], operation + " distribution", draw_ids)
        result["sample_rows"] = _table(rows, "Resampling draws")
        result["summary_rows"] = _table(result.get("summary_rows"), "Test summary")
        for field in ("terminal_wealths", "drawdowns"):
            if isinstance(result.get(field), list):
                result[field] = _series_output(result[field], field)
        result["input_alignment"] = {key: validated[key] for key in ("alignment", "timestamps_sha256")}
    if identity != engine_identity(engine) or code != _code_identity():
        raise RuntimeError("Strategy-testing engine or adapter changed during execution; result was not retained")
    result["kind"] = "strategy_test"
    result["research_execution"] = {"schema": SCHEMA, "operation": operation, "engine": identity,
        "adapter_sha256": code, "input_sha256": digest(inputs), "params_sha256": digest({} if params is None else params),
        "replay_policy": "Rerun with unchanged C++ binary, runtime DLLs and adapter; fail explicitly if any identity differs."}
    return result


def reproduce(service, request, original):
    execution = original.get("research_execution")
    if not isinstance(execution, dict) or execution.get("schema") != SCHEMA:
        raise ValueError("Select a retained native strategy-testing result")
    if execution.get("engine") != engine_identity() or execution.get("adapter_sha256") != _code_identity():
        raise RuntimeError("Exact strategy-test reproduction needs the original C++ binary, runtime DLLs and adapter; the current installation differs")
    actual = service.run_stats_step(request)
    return {"matches": digest(actual) == digest(original), "comparison": "Actual native rerun over the frozen request and seed",
            "original_result_sha256": digest(original), "rerun_result_sha256": digest(actual), "engine_verified": True}
