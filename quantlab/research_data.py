"""Deterministic research tables and explicit, causal native-model bindings.

Preparation never contacts providers or evaluates user expressions. Publication
times remain source assertions; local retrieval is not substituted for them.
"""
from bisect import bisect_left
from collections import defaultdict
from copy import deepcopy
import base64
import hashlib
import math
from pathlib import Path
import re
import uuid

from . import data_engineering
from .store import canonical, digest, utcnow


SOURCE_ID = "research_prepared"
SCHEMA = "quantlab2.research-preparation.v1"
MAX_ROWS = 200000
MAX_STEPS = 32
MAX_BYTES = 32 * 1024 * 1024
ASSERTION_CLOCK = "_research_assertion_available_at"
CLOCKS = {"event_time", "available_at", "retrieved_at", "known_from", "event_time_precision", "event_time_label", ASSERTION_CLOCK}
LABEL_FIELDS = {"symbol", "entity_id", "feature", "feature_name", "unit"}
METHODS = {"factor", "factor_model", "linear_prediction", "nested_research", "purged_cv", "execution_backtest"}
_CODE_PATHS = {"research_data.py": Path(__file__), "data_engineering.py": Path(data_engineering.__file__)}
_CODE_HASHES = {name: hashlib.sha256(path.read_bytes()).hexdigest() for name, path in _CODE_PATHS.items()}
_MISSING = object()


def _keys(value, allowed, label):
    if not isinstance(value, dict) or set(value) - set(allowed):
        raise ValueError(label + " has unsupported fields")


def _integer(value, label, low=1, high=MAX_ROWS):
    if type(value) is not int or not low <= value <= high:
        raise ValueError(label + " must be an integer within its bounds")
    return value


def _name(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,99}", value):
        raise ValueError("Output fields must be simple names of at most 100 characters")
    return value


def _path(value):
    parts = value.split(".") if isinstance(value, str) else list(value) if isinstance(value, tuple) else value
    if not isinstance(parts, list) or not 1 <= len(parts) <= 12 or any(not isinstance(p, str) or not 1 <= len(p) <= 100 or any(ord(c) < 32 for c in p) for p in parts):
        raise ValueError("Fields must be bounded component arrays or dot-separated paths")
    return tuple(parts)


def _value(row, path, default=None):
    for part in _path(path):
        if not isinstance(row, dict) or part not in row:
            return default
        row = row[part]
    return row


def _paths(value, label, *, empty=False, maximum=64):
    if not isinstance(value, list) or not (0 if empty else 1) <= len(value) <= maximum:
        raise ValueError(label + " must be a bounded list of fields")
    paths = [_path(item) for item in value]
    if len(set(paths)) != len(paths):
        raise ValueError(label + " contains duplicate fields")
    return paths


def _number(value, label="Numeric dependency"):
    try:
        valid = type(value) in (int, float) and math.isfinite(value)
    except OverflowError:
        valid = False
    if not valid:
        raise ValueError(label + " must be finite numeric data; missing values are not zero")
    return float(value)


def _time(value, *, event=False):
    return data_engineering._timestamp(value, allow_date=event)[0]


def _max_clock(rows, field):
    values = [row.get(field) for row in rows]
    if any(value in (None, "") for value in values):
        return None
    return data_engineering._iso(max(_time(value) for value in values)) if values else None


def _specific_clock(row, field):
    parts = _path(field)
    if len(parts) == 1 and parts[0] + "_available_at" in row:
        return row[parts[0] + "_available_at"]
    if len(parts) > 1:
        parent = _value(row, list(parts[:-1]))
        if isinstance(parent, dict) and "available_at" in parent:
            return parent["available_at"]
    return _MISSING


def _dependency_clock(row, field):
    value = _specific_clock(row, field)
    clock = _availability(row, field, row.get("available_at") if value is _MISSING else value)
    return data_engineering._iso(clock) if clock else None


def _availability(row, field, declared):
    """An explicit mapping cannot erase a derived/nested field's own clock."""
    clocks = [declared]
    if ASSERTION_CLOCK in row:
        clocks.append(row[ASSERTION_CLOCK])
    own = _specific_clock(row, field)
    if own is not _MISSING:
        clocks.append(own)
    parts = _path(field)
    if len(parts) == 1 and parts[0] + "_label_end" in row:
        clocks.append(row[parts[0] + "_label_end"])
    if len(parts) > 1:
        parent = _value(row, list(parts[:-1]))
        if isinstance(parent, dict) and parent.get("event_time"):
            clocks.append(parent["event_time"])
        if isinstance(parent, dict) and ASSERTION_CLOCK in parent:
            clocks.append(parent[ASSERTION_CLOCK])
    if any(clock in (None, "") for clock in clocks):
        return None
    return max(_time(clock) for clock in clocks)


def _field_clock(rows, field):
    return _max_clock([{"available_at": _dependency_clock(row, field)} for row in rows], "available_at")


def _set_fields(rows, step):
    _keys(step, {"op", "fields", "assertion"}, "set_fields")
    fields, assertion = step.get("fields"), step.get("assertion")
    if not isinstance(fields, dict) or not fields or set(fields) - LABEL_FIELDS:
        raise ValueError("set_fields assigns only symbol, entity_id, feature, feature_name or unit labels")
    if any(not isinstance(value, str) or not value.strip() or not 1 <= len(value) <= 200 or any(ord(c) < 32 for c in value) for value in fields.values()):
        raise ValueError("Assigned labels must contain 1 to 200 printable characters")
    _keys(assertion, {"known_from", "available_at", "evidence"}, "Label assertion")
    if set(assertion) != {"known_from", "available_at", "evidence"}:
        raise ValueError("Label assertions require explicit known_from, available_at (or null) and evidence")
    known = _time(assertion["known_from"])
    available = _time(assertion["available_at"]) if assertion["available_at"] is not None else None
    note = assertion["evidence"]
    if not isinstance(note, str) or not note.strip() or len(note) > 4000 or "\x00" in note:
        raise ValueError("Label assertion evidence must contain a nonempty note of at most 4000 characters")
    if any(any(row.get(field) is not None and row[field] != value for field, value in fields.items()) for row in rows):
        raise ValueError("set_fields cannot change an existing non-null label; filter/select an explicit source before assigning it")
    result = deepcopy(rows)
    for row in result:
        guard = max(known, available) if available is not None else None
        if ASSERTION_CLOCK in row:
            guard = max(guard, _time(row[ASSERTION_CLOCK])) if guard is not None and row[ASSERTION_CLOCK] is not None else None
        row.update(fields)
        row[ASSERTION_CLOCK] = data_engineering._iso(guard) if guard is not None else None
    return result


def _ensure_rows(rows):
    if not isinstance(rows, list) or len(rows) > MAX_ROWS or any(not isinstance(row, dict) for row in rows):
        raise ValueError("Research tables require at most 200,000 record objects")
    if len(canonical(rows)) > MAX_BYTES:
        raise ValueError("Research table exceeds the 32 MiB preparation bound")
    return rows


def _parent(store, identifier):
    if not isinstance(identifier, str) or not re.fullmatch(r"[0-9a-f]{32}", identifier):
        raise ValueError("Select an exact saved dataset ID")
    snapshot = store.dataset(identifier)
    metadata = snapshot["dataset"]
    store.read_blob(metadata["raw_hash"])
    _ensure_rows(snapshot["records"])
    return snapshot, {"id": identifier, "raw_hash": metadata["raw_hash"], "records_hash": metadata["records_hash"], "metadata_hash": digest(metadata)}


def _grouped(rows, fields):
    groups = {}
    for index, row in enumerate(rows):
        values = [_value(row, path) for path in fields]
        if any(isinstance(value, (dict, list)) for value in values):
            raise ValueError("Grouping fields must be scalar values")
        key = canonical(values)
        groups.setdefault(key, (values, []))[1].append((index, row))
    return list(groups.values())


def _temporal(rows, step):
    op = step["op"]
    allowed = {"op", "field", "output", "group_by", "time_field"} | ({"periods", "direction"} if op == "returns" else {"window", "method", "min_periods", "lag"})
    _keys(step, allowed, op)
    field = step.get("field"); _path(field)
    output = _name(step.get("output"))
    generated = {output, output + "_available_at"} | ({output + "_label_end"} if op == "returns" and step.get("direction", "backward") == "forward" else set())
    if generated & CLOCKS or any(any(key in row for key in generated) for row in rows):
        raise ValueError("Derived output fields must not overwrite source fields or clocks")
    fields = _paths(step.get("group_by", []), "group_by", empty=True)
    time_field = step.get("time_field", "event_time"); _path(time_field)
    if op == "returns":
        periods = _integer(step.get("periods", 1), "periods", high=10000)
        direction = step.get("direction", "backward")
        if direction not in ("backward", "forward"):
            raise ValueError("Return direction must be backward or forward")
    else:
        window = _integer(step.get("window", 3), "window", high=10000)
        if len(rows) * min(window, len(rows)) > 20000000:
            raise ValueError("Rolling operation exceeds its 20 million dependency budget; reduce the window or table")
        minimum = _integer(step.get("min_periods", window), "min_periods", high=window)
        lag = _integer(step.get("lag", 1), "lag", low=0, high=10000)
        method = step.get("method", "mean")
        if method not in ("sum", "mean", "min", "max"):
            raise ValueError("Unsupported rolling method")
    result = deepcopy(rows)
    for _, entries in _grouped(rows, fields):
        ordered = sorted(entries, key=lambda pair: _time(_value(pair[1], time_field), event=True))
        times = [_time(_value(row, time_field), event=True) for _, row in ordered]
        if len(set(times)) != len(times):
            raise ValueError("Temporal transforms require unique event times within each group; select an explicit revision first")
        for position, (original, row) in enumerate(ordered):
            value = None; dependencies = []
            if op == "returns":
                other = position + periods if direction == "forward" else position - periods
                if 0 <= other < len(ordered):
                    before, after = (ordered[position][1], ordered[other][1]) if direction == "forward" else (ordered[other][1], row)
                    dependencies = [before, after]
                    a, b = _value(before, field), _value(after, field)
                    if a is not None and b is not None:
                        a, b = _number(a), _number(b)
                        if a == 0:
                            raise ValueError("A return cannot divide by a zero level")
                        value = b / a - 1
                if direction == "forward":
                    result[original][output + "_label_end"] = _value(ordered[other][1], time_field) if other < len(ordered) else None
            else:
                end = position - lag + 1
                dependencies = [item[1] for item in ordered[max(0, end-window):max(0, end)]]
                values = [_value(item, field) for item in dependencies]
                if len(values) >= minimum and all(item is not None for item in values):
                    values = [_number(item) for item in values]
                    value = {"sum": sum, "mean": lambda x: sum(x)/len(x), "min": min, "max": max}[method](values)
            result[original][output] = _number(value) if value is not None else None
            result[original][output + "_available_at"] = _field_clock(dependencies, field) if dependencies and value is not None else None
    return result


def _operate(rows, step, parents):
    if not isinstance(step, dict) or not isinstance(step.get("op"), str):
        raise ValueError("Each preparation operation requires an op")
    op = step["op"]
    if op == "set_fields":
        return _set_fields(rows, step)
    if op in ("returns", "rolling"):
        return _temporal(rows, step)
    if op == "select":
        _keys(step, {"op", "fields"}, op)
        fields = _paths(step.get("fields"), "fields")
        # Nested paths retain their source structure, avoiding leaf-name collisions.
        result = []
        for row in rows:
            selected = {key: deepcopy(value) for key, value in row.items() if key in CLOCKS}
            for path in fields:
                value = _value(row, list(path), _MISSING)
                if value is _MISSING:
                    continue
                target = selected
                source_parent = row
                for part in path[:-1]:
                    if part in target and not isinstance(target[part], dict):
                        raise ValueError("Selected field paths overlap")
                    target = target.setdefault(part, {})
                    source_parent = source_parent[part]
                    if isinstance(source_parent, dict):
                        for key in CLOCKS & set(source_parent):
                            target[key] = deepcopy(source_parent[key])
                target[path[-1]] = deepcopy(value)
                for suffix in ("_available_at", "_label_end"):
                    companion = path[-1] + suffix
                    if isinstance(source_parent, dict) and companion in source_parent:
                        target[companion] = deepcopy(source_parent[companion])
            result.append(selected)
        return result
    if op == "rename":
        _keys(step, {"op", "mapping"}, op)
        mapping = step.get("mapping")
        if not isinstance(mapping, dict) or not 1 <= len(mapping) <= 64:
            raise ValueError("rename.mapping must be a bounded object")
        for old, new in mapping.items():
            _name(old); _name(new)
        if len(set(mapping.values())) != len(mapping) or (set(mapping) | set(mapping.values())) & CLOCKS:
            raise ValueError("Rename cannot collide or change source clocks")
        if any(any(old != new and new in row and new not in mapping for old, new in mapping.items()) for row in rows):
            raise ValueError("Rename would overwrite a source field")
        for row in rows:
            for base in row:
                for suffix in ("_available_at", "_label_end"):
                    companion = base + suffix
                    if companion in row and mapping.get(companion, companion) != mapping.get(base, base) + suffix:
                        raise ValueError("Rename a derived field together with its companion clock fields")
        return [{mapping.get(key, key): deepcopy(value) for key, value in row.items()} for row in rows]
    if op == "filter":
        _keys(step, {"op", "field", "operator", "value"}, op)
        field = step.get("field"); _path(field)
        operator = step.get("operator"); comparison = step.get("value")
        if operator not in ("eq", "ne", "lt", "lte", "gt", "gte", "in", "not_null"):
            raise ValueError("Unsupported filter operator")
        if operator == "in" and (not isinstance(comparison, list) or len(comparison) > 1000):
            raise ValueError("Filter membership requires at most 1000 values")
        if operator not in ("in", "not_null") and isinstance(comparison, (dict, list)):
            raise ValueError("Filter comparisons require scalar values")
        def keep(row):
            value = _value(row, field)
            if operator == "not_null": return value is not None
            if operator == "eq": return type(value) is type(comparison) and value == comparison or type(value) in (int, float) and type(comparison) in (int, float) and value == comparison
            if operator == "ne": return not keep_equal(value, comparison)
            if operator == "in": return any(keep_equal(value, item) for item in comparison)
            if value is None or comparison is None:
                return False
            if not (type(value) is type(comparison) is str or type(value) in (int, float) and type(comparison) in (int, float)):
                raise ValueError("Ordered filters require matching text or numeric types")
            return {"lt": lambda: value < comparison, "lte": lambda: value <= comparison, "gt": lambda: value > comparison, "gte": lambda: value >= comparison}[operator]()
        return [deepcopy(row) for row in rows if keep(row)]
    if op == "aggregate":
        _keys(step, {"op", "group_by", "metrics"}, op)
        fields = _paths(step.get("group_by", []), "group_by", empty=True)
        if any(len(path) != 1 for path in fields):
            raise ValueError("Aggregate group_by uses top-level fields to preserve unambiguous output names")
        metrics = step.get("metrics")
        if not isinstance(metrics, dict) or not 1 <= len(metrics) <= 64:
            raise ValueError("aggregate.metrics must be a bounded object")
        for output, item in metrics.items():
            _name(output); _keys(item, {"field", "method"}, "aggregate metric"); _path(item.get("field"))
            if output in CLOCKS or output in [p[0] for p in fields] or item.get("method") not in ("sum", "mean", "min", "max", "count"):
                raise ValueError("Invalid aggregate output or method")
        if any(output + "_available_at" in metrics for output in metrics):
            raise ValueError("Aggregate outputs cannot collide with companion publication fields")
        result = []
        for values, entries in _grouped(rows, fields):
            members = [row for _, row in entries]
            item = {path[0]: value for path, value in zip(fields, values)}
            for output, metric in metrics.items():
                values = [_value(row, metric["field"]) for row in members]
                if metric["method"] == "count":
                    value = sum(v is not None for v in values)
                elif any(v is None for v in values):
                    value = None
                else:
                    values = [_number(v) for v in values]
                    value = {"sum": sum, "mean": lambda x: sum(x)/len(x), "min": min, "max": max}[metric["method"]](values)
                item[output] = value
                item[output + "_available_at"] = _field_clock(members, metric["field"])
            event_values = [row.get("event_time") for row in members]
            if "event_time" not in item:
                item["event_time"] = max(event_values, key=lambda value: _time(value, event=True)) if all(event_values) else None
            item.update(available_at=_max_clock(members, "available_at"), retrieved_at=_max_clock(members, "retrieved_at"), known_from=_max_clock(members, "known_from"))
            asserted = [row for row in members if ASSERTION_CLOCK in row]
            if asserted:
                item[ASSERTION_CLOCK] = _max_clock(asserted, ASSERTION_CLOCK)
            item["_research_group_count"] = len(members)
            result.append(item)
        return result
    if op == "observation_join":
        _keys(step, {"op", "dataset_id", "keys", "prefix", "how"}, op)
        keys = _paths(step.get("keys", ["event_time"]), "join keys", maximum=8)
        prefix = _name(step.get("prefix", "observations"))
        how = step.get("how", "inner")
        if prefix in CLOCKS or how not in {"inner", "left"} or any(prefix in row for row in rows):
            raise ValueError("Observation join needs a new namespace and inner or left matching")
        right = parents[step["dataset_id"]]["records"]
        index = {}
        for row in right:
            values = [_value(row, key, _MISSING) for key in keys]
            if any(value is _MISSING or value is None or isinstance(value, (dict, list)) for value in values):
                raise ValueError("Observation join keys must be present non-null scalar values")
            identity = canonical(values)
            if identity in index:
                raise ValueError("Observation join has ambiguous duplicate right-hand keys")
            index[identity] = row
        result = []
        for row in rows:
            values = [_value(row, key, _MISSING) for key in keys]
            if any(value is _MISSING or value is None or isinstance(value, (dict, list)) for value in values):
                raise ValueError("Observation join keys must be present non-null scalar values")
            match = index.get(canonical(values))
            if match is None and how == "inner":
                continue
            item = deepcopy(row)
            item[prefix] = deepcopy(match)
            dependencies = [row, match or {}]
            for field in ("available_at", "known_from", "retrieved_at"):
                item[field] = _max_clock(dependencies, field)
            result.append(item)
        return result
    if op == "asof_join":
        _keys(step, {"op", "dataset_id", "entity_key"}, op)
        entity = _name(step.get("entity_key", "symbol"))
        if any(row.get(entity) in (None, "") for row in rows + parents[step["dataset_id"]]["records"]):
            raise ValueError("As-of joins require explicit entity identities on both sides")
        if any("features" in row for row in rows):
            raise ValueError("As-of joins cannot overwrite an existing features field")
        names = defaultdict(set)
        for row in parents[step["dataset_id"]]["records"]:
            names[canonical(row.get(entity))].add(str(row.get("feature", row.get("feature_name", row.get("series", "value")))))
        if sum(len(names[canonical(row[entity])]) for row in rows) > 500000:
            raise ValueError("As-of join exceeds its 500,000 attached-feature budget; narrow the entities, features or observations")
        features = deepcopy(parents[step["dataset_id"]]["records"])
        for feature in features:
            if ASSERTION_CLOCK in feature or _specific_clock(feature, "value") is not _MISSING:
                # This copied feature's usable availability includes the label
                # assertion; preserve its source publication separately.
                feature.setdefault("_research_source_available_at", feature.get("available_at"))
                feature["available_at"] = _dependency_clock(feature, "value")
        return data_engineering.asof_join(rows, features, entity_key=entity)
    raise ValueError("Unsupported preparation operation")


def keep_equal(a, b):
    return type(a) is type(b) and a == b or type(a) in (int, float) and type(b) in (int, float) and a == b


def _run(rows, operations, parents):
    result = deepcopy(rows)
    for step in operations:
        result = _ensure_rows(_operate(result, step, parents))
    if not result:
        raise ValueError("Preparation produced no rows; no derived dataset was saved")
    return result


def _code_check(expected=None):
    current = {name: hashlib.sha256(path.read_bytes()).hexdigest() for name, path in _CODE_PATHS.items()}
    if current != _CODE_HASHES or expected is not None and current != expected:
        raise RuntimeError("Preparation code version changed; frozen historical operation replay is unsupported by this runtime")
    return current


def prepare(store, body):
    """Save an immutable deterministic table with frozen parents and operation evidence."""
    _keys(body, {"dataset_id", "name", "operations"}, "Preparation")
    operations = body.get("operations")
    if not isinstance(operations, list) or not 1 <= len(operations) <= MAX_STEPS or len(canonical(operations)) > 128 * 1024:
        raise ValueError("Provide 1 to 32 bounded preparation operations")
    name = body.get("name", "Prepared research data")
    if not isinstance(name, str) or not 1 <= len(name.strip()) <= 200 or any(ord(c) < 32 for c in name):
        raise ValueError("Preparation name must be 1 to 200 printable characters")
    code_hashes = _code_check()
    primary, identity = _parent(store, body.get("dataset_id"))
    if primary["dataset"]["source_id"] == SOURCE_ID:
        get(store, identity["id"])
    parents = {identity["id"]: primary}; identities = [identity]
    for step in operations:
        if isinstance(step, dict) and step.get("op") in {"asof_join", "observation_join"}:
            right, right_identity = _parent(store, step.get("dataset_id"))
            if right["dataset"]["source_id"] == SOURCE_ID:
                get(store, right_identity["id"])
            if right_identity["id"] not in parents:
                parents[right_identity["id"]] = right; identities.append(right_identity)
    records = _run(primary["records"], operations, parents)
    quality = data_engineering.inspect_records(records)
    asserted = [row for row in records if ASSERTION_CLOCK in row]
    if asserted:
        quality.update(user_asserted_label_rows=len(asserted), unknown_label_assertion_clock=sum(row[ASSERTION_CLOCK] is None for row in asserted),
                       label_assertion_clock_after_event=sum(row[ASSERTION_CLOCK] is not None and row.get("event_time") is not None and _time(row[ASSERTION_CLOCK]) > _time(row["event_time"], event=True) for row in asserted))
    receipt = {"schema": SCHEMA, "id": uuid.uuid4().hex, "created_at": utcnow(), "parent_datasets": identities,
               "operations": deepcopy(operations), "spec_hash": digest({"dataset_id": identity["id"], "operations": operations}),
               "code_hashes": code_hashes, "code_blob_hashes": {name: store.blob({"source_base64": base64.b64encode(path.read_bytes()).decode("ascii")}) for name, path in _CODE_PATHS.items()},
               "quality": quality, "input_count": len(primary["records"]), "output_count": len(records), "output_records_hash": digest(records),
               "clock_policy": "Source publication remains unknown when any dependency is unknown; local receipt is not historical publication. Forward returns are labels, not decision-time features."}
    receipt["receipt_hash"] = digest(receipt)
    fetched = {"source_id": SOURCE_ID, "fetched_at": receipt["created_at"], "records": records, "raw": {"preparation": receipt},
               "simulated": any(parent["dataset"].get("simulated", False) for parent in parents.values()),
               "request": {"method": "LOCAL_TRANSFORM", "spec_hash": receipt["spec_hash"]},
               "warnings": [receipt["clock_policy"], "Preparation quality checks describe this frozen table; they do not establish source completeness or predictive validity."],
               "provenance": {"preparation_receipt_hash": receipt["receipt_hash"], "parent_datasets": identities, "code_hashes": code_hashes}}
    if any(step.get("op") == "observation_join" for step in operations):
        fetched["warnings"].append("RETROSPECTIVE observation-key join; matching economic dates does not establish decision-time availability. Use asof_join for information-time selection.")
    metadata = store.save_dataset(fetched, name=name.strip())
    return {"dataset": metadata, "records": records, "preparation": receipt}


def get(store, identifier, *, _ancestors=(), _verified=None):
    _verified = {} if _verified is None else _verified
    if identifier in _ancestors or len(_ancestors) >= 64:
        raise RuntimeError("Preparation lineage is cyclic or exceeds 64 generations")
    if identifier in _verified:
        return _verified[identifier]
    if len(_verified) + len(_ancestors) >= 256:
        raise RuntimeError("Preparation lineage exceeds 256 datasets")
    snapshot, _ = _parent(store, identifier)
    metadata = snapshot["dataset"]
    if metadata["source_id"] != SOURCE_ID:
        raise ValueError("Select a dataset created by research preparation")
    raw = store.read_blob(metadata["raw_hash"])
    receipt = raw.get("preparation") if isinstance(raw, dict) else None
    if not isinstance(receipt, dict) or receipt.get("schema") != SCHEMA or receipt.get("receipt_hash") != digest({key: value for key, value in receipt.items() if key != "receipt_hash"}):
        raise RuntimeError("Preparation receipt integrity failure")
    if receipt["output_records_hash"] != metadata["records_hash"] or metadata.get("provenance", {}).get("preparation_receipt_hash") != receipt["receipt_hash"]:
        raise RuntimeError("Preparation dataset and receipt disagree")
    if receipt["spec_hash"] != digest({"dataset_id": receipt["parent_datasets"][0]["id"], "operations": receipt["operations"]}):
        raise RuntimeError("Preparation specification integrity failure")
    for name, code_blob in receipt["code_blob_hashes"].items():
        source = store.read_blob(code_blob)
        if hashlib.sha256(base64.b64decode(source["source_base64"], validate=True)).hexdigest() != receipt["code_hashes"][name]:
            raise RuntimeError("Preparation code evidence integrity failure")
    for identity in receipt["parent_datasets"]:
        parent, actual = _parent(store, identity["id"])
        if actual != identity:
            raise RuntimeError("Frozen preparation parent identity changed")
        if parent["dataset"]["source_id"] == SOURCE_ID:
            get(store, identity["id"], _ancestors=(*_ancestors, identifier), _verified=_verified)
    result = {**snapshot, "preparation": receipt}
    _verified[identifier] = result
    return result


def reproduce(store, identifier):
    snapshot = get(store, identifier); receipt = snapshot["preparation"]
    _code_check(receipt["code_hashes"])
    parents = {item["id"]: store.dataset(item["id"]) for item in receipt["parent_datasets"]}
    result = _run(parents[receipt["parent_datasets"][0]["id"]]["records"], receipt["operations"], parents)
    actual = digest(result)
    return {"dataset_id": identifier, "matches": actual == receipt["output_records_hash"], "expected_records_hash": receipt["output_records_hash"],
            "actual_records_hash": actual, "parent_dataset_ids": list(parents), "preparation_receipt_hash": receipt["receipt_hash"],
            "code_hashes": receipt["code_hashes"], "row_count": len(result), "comparison": "Exact deterministic records; no fresh provider fetch or retrieval-clock substitution"}


def _binding_source(store, selection):
    snapshot, identity = _parent(store, selection.get("dataset_id"))
    if snapshot["dataset"]["source_id"] == SOURCE_ID:
        snapshot = get(store, identity["id"])
    return snapshot, identity


def bind(store, method, params, selection):
    """Map saved rows to existing native arrays, preserving information eligibility."""
    if method not in METHODS or not isinstance(params, dict):
        raise ValueError("Dataset research binding supports factor, factor_model, nested_research, purged_cv and execution_backtest")
    _keys(selection, {"dataset_id", "feature_fields", "target_field", "decision_time_field", "feature_available_field", "feature_available_fields", "analysis_mode",
                      "target_available_field", "label_end_field", "as_of", "entity_field", "entity_value", "symbol_field", "symbols", "price_field", "volume_field",
                      "signal_available_field", "split_ratio_field", "dividend_field", "tradable_field", "quote_age_field"}, "Research selection")
    _code_check()
    mode = selection.get("analysis_mode", "strict")
    if not isinstance(mode, str) or mode not in {"strict", "retrospective"}:
        raise ValueError("analysis_mode must be strict or retrospective")
    if mode == "retrospective":
        return _bind_retrospective(store, method, params, selection)
    snapshot, identity = _binding_source(store, selection)
    rows = snapshot["records"]
    entity_field = selection.get("entity_field")
    if entity_field is not None:
        if "entity_value" not in selection:
            raise ValueError("An entity filter requires entity_value")
        rows = [row for row in rows if keep_equal(_value(row, entity_field), selection["entity_value"])]
    if not rows:
        raise ValueError("No research rows match the selected entity")
    decision_field = selection.get("decision_time_field", "event_time"); _path(decision_field)
    params = deepcopy(params)
    binding = {"kind": "research_dataset", "method": method, "dataset_id": identity["id"], "records_hash": identity["records_hash"], "raw_hash": identity["raw_hash"],
               "metadata_hash": identity["metadata_hash"], "selection": deepcopy(selection), "code_hashes": dict(_CODE_HASHES), "input_count": len(rows),
               "preparation_receipt_hash": snapshot.get("preparation", {}).get("receipt_hash"),
               "warnings": ["Decision/publication/label clocks are explicit source or author assertions, not inferred release history."]}
    if method == "execution_backtest":
        return _bind_execution(rows, decision_field, params, selection, binding)
    rows = sorted(rows, key=lambda row: _time(_value(row, decision_field)))
    times = [_time(_value(row, decision_field)) for row in rows]
    if len(set(times)) != len(times):
        raise ValueError("Research binding needs one unambiguous row per decision time; select an entity or explicit revision")
    n = len(rows)
    label_field = selection.get("label_end_field"); _path(label_field)
    label_times = [_time(_value(row, label_field)) for row in rows]
    if any(end < start for start, end in zip(times, label_times)):
        raise ValueError("A label cannot mature before its observation decision")
    target_available = selection.get("target_available_field", "available_at"); _path(target_available)
    label_indices = []
    for index, row in enumerate(rows):
        publication = _availability(row, selection.get("target_field", target_available), _value(row, target_available))
        label_indices.append(max(index, bisect_left(times, max(label_times[index], publication))) if publication else n)
    if method == "purged_cv":
        if {"label_start", "label_end"} & set(params):
            raise ValueError("Bound label intervals cannot also be explicit arrays")
        params.update(label_start=list(range(n)), label_end=label_indices)
        binding.update(decision_times=[data_engineering._iso(t) for t in times], label_end=label_indices, output_count=n)
        binding["native_inputs_hash"] = digest(params)
        return params, binding
    features = _paths(selection.get("feature_fields"), "feature_fields", maximum=32 if method == "factor_model" else 16)
    target = selection.get("target_field"); _path(target)
    availability = selection.get("feature_available_fields")
    if availability is not None:
        if not isinstance(availability, list):
            raise ValueError("feature_available_fields must be a list of paths")
        availability = [_path(field) for field in availability]
        if len(availability) != len(features):
            raise ValueError("Provide one feature publication field per feature")
    else:
        availability = [_path(selection.get("feature_available_field", "available_at"))] * len(features)
    feature_indices = []
    matrix, targets = [], []
    for i, row in enumerate(rows):
        matrix.append([_number(_value(row, list(field)), "Feature") for field in features])
        targets.append(_number(_value(row, target), "Target"))
        clocks = [_availability(row, list(feature), _value(row, list(field))) for feature, field in zip(features, availability)]
        feature_indices.append(max(i, bisect_left(times, max(clocks))) if all(clocks) else n)
    reserved = {"x", "y", "features", "factors", "targets", "label_end", "feature_available_indices"}
    if reserved & set(params):
        raise ValueError("Provide a saved dataset binding or explicit research arrays, not both")
    if method == "nested_research":
        if selection.get("as_of") is not None:
            raise ValueError("Nested research uses its observed decision timeline; pre-filter a saved table for a cutoff")
        params.update(features=matrix, targets=targets, label_end=label_indices, feature_available_indices=feature_indices)
        binding["warnings"].append("Native inner/outer folds fit transformations only on eligible training rows and purge labels by their true maturity/publication indices. Unknown feature publication skips the row; unknown label publication prevents training/scoring.")
        selected = list(range(n))
    else:
        if "as_of" not in selection:
            raise ValueError("Exploratory factor fits require an explicit as_of scoring cutoff")
        cutoff = _time(selection["as_of"])
        selected = []
        for i in range(n):
            publication = _availability(rows[i], target, _value(rows[i], target_available))
            if times[i] <= cutoff and feature_indices[i] <= i and publication and max(label_times[i], publication) <= cutoff:
                selected.append(i)
        if method == "factor":
            if len(features) != 1:
                raise ValueError("factor requires exactly one feature; use factor_model for several")
            params.update(x=[matrix[i][0] for i in selected], y=[targets[i] for i in selected])
        else:
            selected_times = [times[i] for i in selected]
            if len(selected_times) > 2 and len({b-a for a, b in zip(selected_times, selected_times[1:])}) != 1:
                raise ValueError("factor_model requires equally spaced selected observations for its HAC contract")
            params.update(factors=[matrix[i] for i in selected], y=[targets[i] for i in selected])
        if len(selected) < 3:
            raise ValueError("At least three mature, decision-available rows are required for exploratory factor fitting")
        binding["warnings"].append("This factor fit is exploratory in-sample association, not held-out predictive validation; use nested_research for train/holdout evaluation.")
    binding.update(decision_times=[data_engineering._iso(t) for t in times], selected_row_indices=selected, feature_available_indices=feature_indices,
                   label_end=label_indices, output_count=len(selected), excluded_count=n-len(selected), native_inputs_hash=digest(params))
    return params, binding


def _bind_retrospective(store, method, params, selection):
    """Study revised observations without asserting they were known at the time."""
    if method not in {"factor", "factor_model", "linear_prediction", "nested_research"}:
        raise ValueError("Retrospective analysis is limited to association and prediction evaluation")
    if selection.get("as_of") is not None:
        raise ValueError("Retrospective analysis cannot assert an as_of information cutoff")
    if set(params) & {"x", "y", "features", "factors", "targets", "label_end", "feature_available_indices"}:
        raise ValueError("Provide a saved dataset binding or explicit research arrays, not both")
    snapshot, identity = _binding_source(store, selection)
    rows = snapshot["records"]
    if selection.get("entity_field") is not None:
        if "entity_value" not in selection:
            raise ValueError("An entity filter requires entity_value")
        rows = [row for row in rows if keep_equal(_value(row, selection["entity_field"]), selection["entity_value"])]
    time_field = selection.get("decision_time_field", "event_time")
    rows = sorted(rows, key=lambda row: _time(_value(row, time_field)))
    times = [_time(_value(row, time_field)) for row in rows]
    if len(rows) < 3 or len(set(times)) != len(times):
        raise ValueError("Retrospective analysis needs at least three unique observation times")
    features = _paths(selection.get("feature_fields"), "feature_fields", maximum=32)
    target = selection.get("target_field"); _path(target)
    matrix = [[_number(_value(row, list(field)), "Feature") for field in features] for row in rows]
    targets = [_number(_value(row, target), "Target") for row in rows]
    output = deepcopy(params)
    if method == "factor":
        if len(features) != 1:
            raise ValueError("factor requires exactly one feature")
        output.update(x=[row[0] for row in matrix], y=targets)
    elif method in {"factor_model", "linear_prediction"}:
        if method == "factor_model":
            lags = _integer(output.get("hac_lags", 0), "hac_lags", low=0, high=min(len(rows)-1, 1000))
            if lags > 0 and len({b-a for a,b in zip(times,times[1:])}) != 1:
                raise ValueError("Positive HAC lags require equally spaced observations; use hac_lags=0 for irregular sessions")
        output.update(factors=matrix, y=targets)
    else:
        label_field = selection.get("label_end_field"); _path(label_field)
        ends = [_time(_value(row, label_field)) for row in rows]
        if any(end < start for start,end in zip(times, ends)):
            raise ValueError("A label cannot end before its observation")
        output.update(features=matrix, targets=targets,
                      label_end=[max(i, bisect_left(times, end)) for i,end in enumerate(ends)],
                      feature_available_indices=list(range(len(rows))))
    binding = {"kind": "research_dataset", "method": method, "analysis_mode": "retrospective",
        "historically_tradable": False, "dataset_id": identity["id"], "records_hash": identity["records_hash"],
        "raw_hash": identity["raw_hash"], "metadata_hash": identity["metadata_hash"], "selection": deepcopy(selection),
        "code_hashes": dict(_CODE_HASHES), "preparation_receipt_hash": snapshot.get("preparation", {}).get("receipt_hash"),
        "input_count": len(rows), "output_count": len(rows), "excluded_count": 0,
        "decision_times": [data_engineering._iso(value) for value in times],
        "selected_row_indices": list(range(len(rows))), "native_inputs_hash": digest(output),
        "warnings": ["RETROSPECTIVE revised-data analysis: observation order is not historical information availability. Unknown publication times remain unknown. These results do not establish an executable historical strategy."]}
    return output, binding


def _bind_execution(rows, decision_field, params, selection, binding):
    reserved = {"prices", "volumes", "target_weights", "availability_indices", "split_ratios", "dividends", "tradable", "quote_age"}
    if reserved & set(params):
        raise ValueError("Execution arrays come from the selected dataset; do not also provide explicit arrays")
    symbol_field = selection.get("symbol_field", "symbol"); _path(symbol_field)
    symbols = selection.get("symbols")
    if not isinstance(symbols, list) or not 1 <= len(symbols) <= 50 or any(not isinstance(s, str) or not 1 <= len(s) <= 100 for s in symbols) or len(set(symbols)) != len(symbols):
        raise ValueError("Execution binding requires an explicit unique list of 1 to 50 symbols")
    fields = {"prices": selection.get("price_field", "close"), "volumes": selection.get("volume_field", "volume"), "target_weights": selection.get("target_field", "target_weight")}
    clock_field = selection.get("signal_available_field", "available_at"); _path(clock_field)
    for path in fields.values(): _path(path)
    grid = {}
    for row in rows:
        symbol = _value(row, symbol_field)
        if symbol not in symbols: continue
        time = _time(_value(row, decision_field))
        if symbol in grid.setdefault(time, {}):
            raise ValueError("Execution binding requires one unambiguous row per symbol/decision time")
        grid[time][symbol] = row
    times = sorted(grid)
    if len(times) < 3 or len(times)*len(symbols) > MAX_ROWS or any(set(grid[t]) != set(symbols) for t in times):
        raise ValueError("Execution needs at least three complete exact-time symbol rows; no fill or silent intersection is applied")
    prices, volumes, targets, available = [], [], [], []
    optional = {"split_ratios": "split_ratio_field", "dividends": "dividend_field", "tradable": "tradable_field", "quote_age": "quote_age_field"}
    extra = {name: [] for name, key in optional.items() if key in selection}
    for index, time in enumerate(times):
        group = [grid[time][symbol] for symbol in symbols]
        prices.append([_number(_value(row, fields["prices"]), "Execution price") for row in group])
        volumes.append([_number(_value(row, fields["volumes"]), "Execution volume") for row in group])
        target = [_value(row, fields["target_weights"]) for row in group]
        if any(value is None for value in target) and not all(value is None for value in target):
            raise ValueError("A target vector must be complete or wholly null; missing weights are not zero")
        targets.append([_number(value, "Target weight") for value in target] if all(value is not None for value in target) else None)
        clocks = [_availability(row, fields["target_weights"], _value(row, clock_field)) for row in group]
        available.append(max(index, bisect_left(times, max(clocks))) if all(clocks) else len(times))
        for name in extra:
            values = [_value(row, selection[optional[name]]) for row in group]
            if name == "tradable":
                if any(type(value) is not bool for value in values): raise ValueError("Tradable masks require explicit booleans")
            else: values = [_number(value, name) for value in values]
            extra[name].append(values)
    params.update(prices=prices, volumes=volumes, target_weights=targets, availability_indices=available, **extra)
    binding.update(symbols=symbols, decision_times=[data_engineering._iso(t) for t in times], availability_indices=available,
                   output_count=len(times), unavailable_signal_count=sum(target is not None and when >= len(times) for target, when in zip(targets, available)), native_inputs_hash=digest(params))
    binding["warnings"].append("Price/volume are retrospective bar marks and capacity. Only explicit target publication activates a signal; unknown publication never executes in this input window. Native execution_lag remains at least one bar.")
    return params, binding


def verify_binding(store, binding, params=None):
    """Validate a saved model binding without fetching sources or rerunning a model."""
    if not isinstance(binding, dict) or binding.get("kind") != "research_dataset":
        raise ValueError("Not a research dataset binding")
    _code_check(binding.get("code_hashes"))
    _, identity = _parent(store, binding.get("dataset_id"))
    if any(binding.get(field) != identity[key] for field, key in (("records_hash", "records_hash"), ("raw_hash", "raw_hash"), ("metadata_hash", "metadata_hash"))):
        raise RuntimeError("Research binding source identity changed")
    if binding.get("preparation_receipt_hash"):
        if get(store, identity["id"])["preparation"]["receipt_hash"] != binding["preparation_receipt_hash"]:
            raise RuntimeError("Research preparation identity changed")
    if params is not None and binding.get("native_inputs_hash") != digest(params):
        raise RuntimeError("Research native inputs differ from their saved binding")
    return True
