"""Saved node recipes compiled into the existing research workflow runner."""
from copy import deepcopy
import base64
import hashlib
import json
import math
from pathlib import Path
import re
import uuid

from .node_types import PORT_TYPES, types_compatible
from .store import canonical, digest, utcnow

SCHEMA = "quantlab2.research-graph.v1"
MAX_BYTES = 4 * 1024 * 1024
MAX_NODES = 100
MAX_EDGES = 500
MAX_REVISIONS = 1000
_SOURCE = Path(__file__).read_bytes()
_SOURCE_HASH = hashlib.sha256(_SOURCE).hexdigest()
_ID = re.compile(r"[0-9a-f]{32}")
_HASH = re.compile(r"[0-9a-f]{64}")
_NODE = re.compile(r"[A-Za-z][A-Za-z0-9_]{0,63}")
_PART = re.compile(r"[A-Za-z_][A-Za-z0-9_]*|0|[1-9][0-9]{0,5}")
_RESERVED = {"__proto__", "prototype", "constructor"}


def _id(value, label="Graph ID"):
    if not isinstance(value, str) or not _ID.fullmatch(value):
        raise ValueError(label + " must identify an exact saved object")
    return value


def _hash(value, label):
    if not isinstance(value, str) or not _HASH.fullmatch(value):
        raise ValueError(label + " must be a SHA-256 hash")
    return value


def _text(value, label, maximum, *, required=False):
    if (not isinstance(value, str) or len(value) > maximum or "\x00" in value
            or required and (not value.strip() or any(ord(c) < 32 for c in value))):
        raise ValueError(label + " must contain bounded " + ("printable " if required else "") + "text")
    return value


def _json(value, depth=0):
    if depth > 40:
        raise ValueError("Graph JSON nesting exceeds 40 levels")
    if isinstance(value, dict):
        if any(not isinstance(key, str) or key in _RESERVED for key in value):
            raise ValueError("Graph objects require safe string keys")
        if "$ref" in value:
            raise ValueError("Use graph edges instead of literal $ref objects")
        for item in value.values():
            _json(item, depth + 1)
    elif isinstance(value, list):
        for item in value:
            _json(item, depth + 1)


def _parts(value):
    if not isinstance(value, str) or not 1 <= len(value) <= 300:
        raise ValueError("Input ports must be bounded request field paths")
    parts = value.split(".")
    if not 1 <= len(parts) <= 20 or any(not _PART.fullmatch(p) or p in _RESERVED for p in parts):
        raise ValueError("Input port contains an unsupported path component")
    return parts


def _fetch_credentials(request):
    from .connectors import catalog
    from .research_workflows import _no_credentials
    parameters = request.get("params", {})
    _no_credentials(parameters)
    names = {"key", "apikey", "api_token", "token", "client_id", "secret", "subscription_key", "access_key"}
    source_id = request.get("source_id")
    if isinstance(source_id, str):
        source = next((item for item in catalog() if item["id"] == source_id), None)
        if source:
            names.update(field["name"].lower().replace("-", "_") for field in source["credential_fields"])
    def check(value):
        if isinstance(value, dict):
            for key, item in value.items():
                if key.lower().replace("-", "_") in names:
                    raise ValueError("Keep provider credential fields in Connections, not saved graph parameters")
                check(item)
        elif isinstance(value, list):
            for item in value:
                check(item)
    check(parameters)


def _outputs(node):
    operation, request = node["operation"], node["request"]
    if operation == "custom_node":
        from .custom_nodes import validate_definition
        definition = request.get("definition")
        result = {"result": {"type": "json", "path": ["outputs"]},
                  "script_id": {"type": "script_id", "path": ["script_id"]},
                  "artifact_id": {"type": "artifact_id", "path": ["artifact_id"]}}
        if definition is not None:
            definition = validate_definition(definition)
            result.update({"outputs." + item["name"]: {"type": "json", "path": ["outputs", item["name"]],
                                                       "value_type": item["type"]}
                           for item in definition["outputs"]})
            result.update({"artifacts." + item["name"]: {"type": "artifact_id", "path": ["output_artifacts", item["name"], "id"]}
                           for item in definition["outputs"]})
        return result
    dataset_path = ([] if operation in {"dataset", "fetch", "publish"} or
                    operation == "text_features" and request.get("action", "preview") == "publish" else ["dataset"])
    if operation in {"dataset", "fetch", "prepare", "publish", "document", "text_features", "raster_features"}:
        result = {"dataset": {"type": "dataset", "path": dataset_path}}
        for name, kind in (("dataset_id", "dataset_id"), ("records_hash", "sha256"), ("raw_hash", "sha256")):
            result[name] = {"type": kind, "path": dataset_path + ["id" if name == "dataset_id" else name]}
        if operation == "text_features" and request.get("action", "preview") == "preview":
            result.update(preview_id={"type": "preview_id", "path": ["preview_id"]},
                          preview_hash={"type": "sha256", "path": ["preview_hash"]})
        return result
    if operation == "script":
        return {"script_id": {"type": "script_id", "path": ["id"]},
                "artifact_id:N": {"type": "artifact_id", "path": ["artifacts", "N", "id"], "index_range": [0, 99]}}
    if operation == "model":
        return {"experiment_id": {"type": "experiment_id", "path": ["id"]}, "result": {"type": "json", "path": ["result"]}}
    if operation == "signal_listener":
        return {"signal": {"type": "signal", "path": ["signal"]}, "result": {"type": "json", "path": []}}
    if operation == "logic":
        op_name = str(request.get("op", "")).lower()
        if op_name == "scalar_compare":
            return {"boolean": {"type": "boolean", "path": ["last_value"]},
                    "result": {"type": "json", "path": []}}
        if op_name == "constant":
            dtype = str((request.get("params") or {}).get("data_type", "number"))
            return {"value": {"type": dtype, "path": ["value"]}, "result": {"type": dtype, "path": []}}
        if op_name == "ohlcv_extract":
            return {"ohlcv": {"type": "ohlcv", "path": []}, "series": {"type": "series", "path": []}}
        if op_name == "series_combine":
            return {"table": {"type": "table", "path": []}}
        if op_name in {"crossover", "crosses_above", "crosses_below"}:
            return {"signal": {"type": "signal", "path": []}, "boolean": {"type": "boolean", "path": ["triggered_last"]}, "series": {"type": "series", "path": []}}
        if op_name in {"boolean", "and", "or", "not", "xor", "nand", "any", "all", "compare", "gt", "gte", "lt", "lte", "eq", "neq"}:
            return {"boolean": {"type": "boolean", "path": ["last_value"]}, "series": {"type": "series", "path": []}, "signal": {"type": "signal", "path": []}}
        return {"series": {"type": "series", "path": []}, "value": {"type": "number", "path": ["last_value"]}, "result": {"type": "json", "path": []}}
    if operation == "control":
        op_name = str(request.get("op", "")).lower()
        if op_name == "for_each":
            return {"items": {"type": "array", "path": ["items"]}, "result": {"type": "json", "path": []}}
        if op_name == "while_loop":
            return {"series": {"type": "series", "path": []}, "value": {"type": "number", "path": ["final_value"]}}
        return {"output": {"type": "any", "path": ["output"]}, "result": {"type": "json", "path": []}}
    if operation == "indicator":
        return {"series": {"type": "series", "path": []}, "outputs": {"type": "json", "path": ["outputs"]}, "result": {"type": "json", "path": []}}
    if operation == "data_op":
        op_name = str(request.get("op", "")).lower()
        if op_name == "train_test_split":
            return {"train": {"type": "table", "path": ["train"]}, "test": {"type": "table", "path": ["test"]}, "result": {"type": "json", "path": []}}
        return {"table": {"type": "table", "path": []}, "result": {"type": "json", "path": []}}
    if operation == "stats":
        op_name = str(request.get("op", "")).lower()
        from .resampling_nodes import OPERATIONS
        if op_name in OPERATIONS:
            result = {"result": {"type": "json", "path": []}}
            if op_name == "multiple_testing":
                result.update({name: {"type": "array", "path": [name]}
                               for name in ("p_values", "adjusted_p_values", "hypothesis_ids", "rejected")})
                result.update(correction_table={"type": "table", "path": ["correction_table"]},
                              rejection_count={"type": "integer", "path": ["rejection_count"]})
                values = (request.get("inputs") or {}).get("p_values")
                ids = (request.get("params") or {}).get("hypothesis_ids")
                count = len(values) if isinstance(values, list) else len(ids) if isinstance(ids, list) else 0
                for index in range(min(count, 32)):
                    result["adjusted_p_values." + str(index)] = {"type": "number", "path": ["adjusted_p_values", str(index)]}
                    result["rejected." + str(index)] = {"type": "boolean", "path": ["rejected", str(index)]}
                return result
            result.update({name: {"type": kind, "path": [name]} for name, kind in
                           (("replicates", "series"), ("sample_rows", "table"), ("summary_rows", "table"),
                            ("inference_available", "boolean"))})
            scalars = ["estimate"]
            if op_name in {"permutation_test", "strategy_compare"}:
                scalars.append("p_value")
                result["reject_null"] = {"type": "boolean", "path": ["reject_null"], "nullable": True}
            if op_name in {"block_bootstrap", "strategy_compare", "monte_carlo_paths"}:
                scalars += ["ci_lower", "ci_upper"]
            if op_name == "monte_carlo_paths":
                scalars += ["drawdown_probability", "ruin_probability"]
                result.update({name: {"type": "series", "path": [name]} for name in ("terminal_wealths", "drawdowns")})
            result.update({name: {"type": "number", "path": [name], "nullable": True} for name in scalars})
            return result
        if op_name in {"arima", "sarima"}:
            return {"result": {"type": "json", "path": []},
                    "forecast": {"type": "series", "path": ["forecast"]},
                    "fitted": {"type": "series", "path": ["fitted"]}}
        return {"result": {"type": "json", "path": []}, "series": {"type": "series", "path": ["fitted"]}}
    if operation == "ml":
        op_name = str(request.get("op", "train")).lower()
        if op_name == "train":
            return {"model": {"type": "model", "path": []}, "predictions": {"type": "series", "path": ["predictions"]}, "result": {"type": "json", "path": []}}
        if op_name == "predict":
            return {"series": {"type": "series", "path": []}, "result": {"type": "json", "path": []}}
        return {"result": {"type": "json", "path": []}, "series": {"type": "series", "path": ["scores"]}}
    if operation == "vision":
        return {"image": {"type": "image", "path": []}, "detections": {"type": "array", "path": ["detections"]}, "result": {"type": "json", "path": []}}
    if operation == "nlp":
        return {"result": {"type": "json", "path": []}}
    if operation == "listener_action":
        return {
            "signal": {"type": "signal", "path": []},
            "triggered": {"type": "boolean", "path": ["triggered"]},
            "classification": {"type": "string", "path": ["classification"]},
            "result": {"type": "json", "path": []},
        }
    if operation == "data_value":
        from .node_types import normalize_port_type
        dtype = normalize_port_type(request.get("data_type") or (request.get("params") or {}).get("data_type") or "number")
        if dtype in {"series", "table", "image"}:
            return {"value": {"type": dtype, "path": []}, "result": {"type": "json", "path": []}}
        return {"value": {"type": dtype, "path": ["value"]}, "result": {"type": "json", "path": []}}
    if operation == "display":
        return {"display": {"type": "plot", "path": []}, "result": {"type": "json", "path": []}}
    return {"plot_id": {"type": "plot_id", "path": ["id"]}, "plot": {"type": "plot", "path": []}}


def _output(node, endpoint):
    if not isinstance(endpoint, dict) or set(endpoint) - {"node", "port", "path"} or not {"node", "port"} <= set(endpoint):
        raise ValueError("Output endpoints require node and port, with an optional result path")
    port = endpoint["port"]
    if not isinstance(port, str):
        raise ValueError("Select a declared output port")
    outputs = _outputs(node)
    if node["operation"] == "script" and re.fullmatch(r"artifact_id:(?:0|[1-9][0-9]?)", port):
        result = {"type": "artifact_id", "path": ["artifacts", port.split(":")[1], "id"]}
    elif port in outputs and port != "artifact_id:N":
        result = deepcopy(outputs[port])
    else:
        raise ValueError("Output port is not available on this node")
    extra = endpoint.get("path", [])
    if not isinstance(extra, list) or len(extra) > 16 or extra and result["type"] != "json":
        raise ValueError("Only a JSON result port accepts a bounded additional path")
    for component in extra:
        if type(component) is int and 0 <= component <= 200000:
            continue
        if isinstance(component, str) and _PART.fullmatch(component) and component not in _RESERVED:
            continue
        raise ValueError("Unsupported output path component")
    result["path"] += [str(component) for component in extra]
    return result


def _input(node, port):
    parts = _parts(port)
    operation, request = node["operation"], node["request"]
    kind = None
    if operation == "custom_node" and len(parts) == 2 and parts[0] == "inputs":
        from .custom_nodes import validate_definition
        definition = validate_definition(request.get("definition"))
        parameter = next((item for item in definition["parameters"] if item["name"] == parts[1]), None)
        if parameter is not None:
            kind = "dataset_id" if parameter["type"] == "dataset" else "json"
    if operation == "plot" and port == "plot_data":
        return {"type": "dataset", "paths": [["spec", field] for field in ("dataset_id", "records_hash", "raw_hash")]}
    if operation in {"dataset", "prepare", "document", "model", "signal_listener"} and port == "dataset_id":
        kind = "dataset_id"
    elif operation == "prepare" and len(parts) == 3 and parts[0] == "operations" and parts[1].isdigit() and parts[2] == "dataset_id":
        kind = "dataset_id"
    elif operation in {"script", "custom_node", "text_features"} and len(parts) == 2 and parts[0] == "dataset_ids" and parts[1].isdigit():
        kind = "dataset_id"
    elif operation in {"script", "custom_node"} and len(parts) == 3 and parts[0] == "asset_selections" and parts[1].isdigit() and parts[2] == "dataset_id":
        kind = "dataset_id"
    elif (operation == "script" and port == "parent_script_id") or (operation == "publish" and port == "script_id"):
        kind = "script_id"
    elif operation == "publish" and port == "artifact_id":
        kind = "artifact_id"
    elif operation == "model" and port in {"surface_fit_id", "rate_curve_fit_id"}:
        kind = "experiment_id"
    elif operation == "model" and len(parts) == 2 and parts[0] == "fixing_dataset_ids" and parts[1].isdigit():
        kind = "dataset_id"
    elif operation == "raster_features" and port in {"params.dataset_id", "params.red_dataset_id", "params.nir_dataset_id", "params.scl_dataset_id"}:
        kind = "dataset_id"
    elif operation == "plot" and port in {"spec.dataset_id", "spec.records_hash", "spec.raw_hash"}:
        kind = "dataset_id" if port == "spec.dataset_id" else "sha256"
    elif operation == "model" and port == "research_selection.dataset_id":
        kind = "dataset_id"
    elif (operation == "model" and parts[0] in {"calibration_selection", "surface_selection", "rate_selection", "fx_selection", "planning_selection", "research_selection"}
          and (parts[-1].endswith("dataset_id") or len(parts) > 2 and parts[-2].endswith("dataset_ids") and parts[-1].isdigit())):
        kind = "dataset_id"
    elif operation == "model" and (parts[0] in {"params", "dated_trade"} or parts[0] in {"calibration_selection", "surface_selection", "rate_selection", "fx_selection", "planning_selection", "research_selection"} and len(parts) > 1):
        kind = "json"
    elif operation == "script" and parts[0] == "inputs":
        kind = "json"
    elif operation == "fetch" and len(parts) > 1 and parts[0] == "params":
        kind = "json"
    elif operation == "logic":
        op_name = str(request.get("op", "")).lower()
        if port in {"table", "dataset_id"}:
            kind = "table"
        elif port in {"a", "b"}:
            kind = "number" if op_name == "scalar_compare" else "boolean" if op_name in {"boolean", "and", "or", "not", "xor", "nand", "any", "all"} else "series"
        elif parts[0] == "inputs":
            kind = "number" if op_name == "scalar_compare" and len(parts) == 2 and parts[1] in {"a", "b"} else "series"
    elif operation == "control":
        if port == "condition":
            kind = "boolean"
        elif port == "items":
            kind = "array"
        elif port in {"if_true", "if_false", "value", "selector", "a", "b"} or parts[0] == "inputs":
            kind = "any"
    elif operation == "indicator":
        from .indicators import INDICATOR_META
        ind_id = str(request.get("indicator", "sma")).lower()
        req_in = INDICATOR_META.get(ind_id, {}).get("input_type", "series")
        if port == "series":
            kind = "ohlcv" if req_in == "ohlcv" else "series"
        elif port == "secondary":
            kind = "series"
    elif operation == "data_op":
        if port in {"table", "table_b", "dataset_id"}:
            kind = "table"
    elif operation == "stats":
        if request.get("op") == "multiple_testing" and port in {"inputs.p_values", "inputs.family_ids"}:
            kind = "array"
        elif request.get("op") == "multiple_testing" and len(parts) == 3 and parts[:2] == ["inputs", "p_values"] and parts[2].isdigit():
            kind = "number"
        elif port in {"series", "series_b"}:
            kind = "series"
        elif port in {"table", "dataset_id"}:
            kind = "table"
        elif parts[0] == "inputs":
            kind = "series"
    elif operation == "ml":
        if port in {"table", "dataset_id"}:
            kind = "table"
        elif port == "model":
            kind = "model"
        elif port in {"y_true", "y_pred"}:
            kind = "series"
    elif operation == "vision":
        if port in {"image", "image_b", "dataset_id"}:
            kind = "image"
        elif port in {"band_a", "band_b"}:
            kind = "series"
    elif operation == "nlp":
        if port in {"table", "dataset_id"}:
            kind = "table"
        elif port in {"documents", "text"}:
            kind = "string"
    elif operation == "listener_action":
        if port in {"condition", "bullish_condition", "bearish_condition"}:
            kind = "boolean"
        elif port == "value":
            kind = "any"
    elif operation == "data_value":
        if port == "value":
            from .node_types import normalize_port_type
            kind = normalize_port_type(request.get("data_type") or (request.get("params") or {}).get("data_type") or "number")
    elif operation == "display":
        if port in {"input", "viz", "data", "dataset_id"}:
            kind = "any"
    if kind is None and operation in {"indicator", "stats", "ml", "vision", "nlp", "data_op", "logic", "control", "listener_action"} and len(parts) == 2 and parts[0] == "params":
        int_keys = {"period", "fast", "slow", "signal", "window", "lag", "periods", "n_estimators", "max_depth",
                    "hidden_units", "max_iter", "n_neighbors", "n_clusters", "n_components", "nlags", "max_lag",
                    "p", "d", "q", "P", "D", "Q", "seasonal_period", "horizon", "n_boot", "limit", "max_iterations", "threshold1", "threshold2",
                    "min_area", "ksize", "iterations", "max_keypoints", "n_topics", "top_words", "max_features",
                    "top_k", "max_sentences", "min_periods", "hac_lags", "ma_window", "seed", "n_resamples", "n_paths", "block_length"}
        kind = "integer" if parts[1] in int_keys else "number"
        return {"type": kind, "paths": [parts], "override_default": True}
    if operation == "text_features" and request.get("action", "preview") == "publish":
        raise ValueError("Reviewed text publication uses literal retained preview/review fields, not live edges")
    if kind is None:
        raise ValueError("Input port is not supported on this node")
    return {"type": kind, "paths": [parts]}


def _get(value, parts):
    for part in parts:
        if isinstance(value, dict) and part in value:
            value = value[part]
        elif isinstance(value, list) and part.isascii() and part.isdecimal() and int(part) < len(value):
            value = value[int(part)]
        else:
            raise ValueError("Connected output path is unavailable")
    return deepcopy(value)


def _put(value, parts, item, *, allow_override=False):
    for index, part in enumerate(parts):
        final = index == len(parts) - 1
        if isinstance(value, dict):
            if final:
                if value.get(part) is not None and not allow_override:
                    raise ValueError("A wire cannot overwrite a literal control; clear the input first")
                value[part] = deepcopy(item)
                return
            if part not in value or value[part] is None:
                if parts[index + 1].isdigit():
                    raise ValueError("Create explicit null array slots before connecting indexed inputs")
                value[part] = {}
            value = value[part]
        elif isinstance(value, list) and part.isascii() and part.isdecimal() and int(part) < len(value):
            position = int(part)
            if final:
                if value[position] is not None:
                    raise ValueError("A wire cannot overwrite a literal array input")
                value[position] = deepcopy(item)
                return
            value = value[position]
        else:
            raise ValueError("Connected input path does not identify a writable null field")


def _layout(value, identifiers):
    if not isinstance(value, dict) or set(value) - {"nodes", "viewport"}:
        raise ValueError("Graph layout contains node positions and viewport only")
    positions = value.get("nodes", {})
    if not isinstance(positions, dict) or set(positions) - identifiers:
        raise ValueError("Layout positions must name existing nodes")
    def point(item, viewport=False):
        fields = {"x", "y", "zoom"} if viewport else {"x", "y"}
        if not isinstance(item, dict) or set(item) != fields:
            raise ValueError("Graph positions require x/y and viewport also requires zoom")
        if any(type(item[key]) not in (int, float) or not math.isfinite(item[key]) or abs(item[key]) > 1000000 for key in ("x", "y")):
            raise ValueError("Graph positions must be finite bounded coordinates")
        if viewport and (type(item["zoom"]) not in (int, float) or not math.isfinite(item["zoom"]) or not .05 <= item["zoom"] <= 8):
            raise ValueError("Graph zoom must lie between 0.05 and 8")
        return deepcopy(item)
    return {"nodes": {key: point(positions[key]) for key in sorted(positions)},
            "viewport": point(value.get("viewport", {"x": 0, "y": 0, "zoom": 1}), True)}


def _structure(graph):
    from .research_workflows import _FIELDS
    if not isinstance(graph, dict) or set(graph) - {"schema", "name", "hypothesis", "project_id", "nodes", "edges", "layout"} or graph.get("schema") != SCHEMA:
        raise ValueError("Use a quantlab2.research-graph.v1 graph recipe")
    try:
        if len(canonical(graph)) > MAX_BYTES:
            raise ValueError("Graph recipes exceed the 2 MiB limit")
        _json(graph)
    except (TypeError, RecursionError, OverflowError):
        raise ValueError("Graph recipes must contain finite bounded JSON") from None
    name = _text(graph.get("name"), "Graph name", 300, required=True)
    hypothesis = _text(graph.get("hypothesis", ""), "Hypothesis", 16000)
    project_id = graph.get("project_id")
    if project_id is not None:
        _id(project_id, "Project ID")
    nodes, edges = graph.get("nodes"), graph.get("edges", [])
    if not isinstance(nodes, list) or len(nodes) > MAX_NODES or not isinstance(edges, list) or len(edges) > MAX_EDGES:
        raise ValueError(f"Graphs support at most {MAX_NODES} nodes and {MAX_EDGES} edges")
    by_id = {}
    for node in nodes:
        if not isinstance(node, dict) or set(node) - {"id", "operation", "request", "label"}:
            raise ValueError("Graph nodes contain id, operation, request and optional label")
        identifier, operation, request = node.get("id"), node.get("operation"), node.get("request", {})
        if not isinstance(identifier, str) or not _NODE.fullmatch(identifier) or identifier in _RESERVED or identifier in by_id:
            raise ValueError("Graph nodes need unique simple identifiers")
        if not isinstance(operation, str) or operation not in _FIELDS or not isinstance(request, dict) or set(request) - _FIELDS[operation]:
            raise ValueError("Unknown graph operation or request fields")
        if operation == "fetch":
            _fetch_credentials(request)
        item = {"id": identifier, "operation": operation, "request": deepcopy(request)}
        if "label" in node:
            item["label"] = _text(node["label"], "Node label", 200, required=True)
        by_id[identifier] = item
    requests = {key: deepcopy(node["request"]) for key, node in by_id.items()}
    incoming, outgoing, bindings, normalized_edges = {key: set() for key in by_id}, {key: set() for key in by_id}, [], []
    occupied = {}
    for edge in edges:
        if not isinstance(edge, dict) or set(edge) != {"from", "to"}:
            raise ValueError("Edges require from and to endpoints")
        before, after = edge["from"], edge["to"]
        if (not isinstance(before, dict) or not isinstance(after, dict) or set(after) != {"node", "port"}
                or not isinstance(before.get("node"), str) or not isinstance(after.get("node"), str)
                or before["node"] not in by_id or after["node"] not in by_id or before["node"] == after["node"]):
            raise ValueError("Each wire must join two distinct existing nodes")
        origin, target = _output(by_id[before["node"]], before), _input(by_id[after["node"]], after["port"])
        if not types_compatible(origin["type"], target["type"]):
            raise ValueError("Wire types disagree: " + origin["type"] + " cannot feed " + target["type"])
        for path in target["paths"]:
            previous = occupied.setdefault(after["node"], [])
            if any(path[:len(old)] == old or old[:len(path)] == path for old in previous):
                raise ValueError("Multiple wires cannot overlap the same input")
            previous.append(path)
            origin_path = origin["path"] + (["id"] if origin["type"] == "dataset" and target["type"] == "dataset_id" else [])
            if after["port"] == "plot_data":
                origin_path = origin["path"] + ["id" if path[-1] == "dataset_id" else path[-1]]
            reference = {"$ref": ".".join([before["node"], *origin_path])}
            _put(requests[after["node"]], path, reference, allow_override=bool(target.get("override_default")))
            bindings.append({"from_node": before["node"], "from_path": origin_path, "to_node": after["node"], "to_path": path,
                             "type": "dataset_id" if path[-1] == "dataset_id" else "sha256" if after["port"] == "plot_data" else target["type"]})
        incoming[after["node"]].add(before["node"])
        outgoing[before["node"]].add(after["node"])
        normalized_edges.append(deepcopy(edge))
    degrees = {key: len(values) for key, values in incoming.items()}
    ready, order = sorted(key for key, degree in degrees.items() if degree == 0), []
    while ready:
        identifier = ready.pop(0)
        order.append(identifier)
        for child in sorted(outgoing[identifier]):
            degrees[child] -= 1
            if degrees[child] == 0:
                ready.append(child)
                ready.sort()
    if len(order) != len(by_id):
        raise ValueError("Graph wires must form an acyclic dependency graph")
    normalized = {"schema": SCHEMA, "name": name, "hypothesis": hypothesis, "project_id": project_id,
                  "nodes": [by_id[key] for key in sorted(by_id)],
                  "edges": sorted(normalized_edges, key=lambda edge: (edge["to"]["node"], edge["to"]["port"], edge["from"]["node"], edge["from"]["port"])),
                  "layout": _layout(graph.get("layout", {}), set(by_id))}
    for identifier, request in requests.items():
        if by_id[identifier]["operation"] == "fetch":
            _fetch_credentials(request)
    bindings.sort(key=lambda item: (item["to_node"], item["to_path"], item["from_node"], item["from_path"]))
    return normalized, by_id, requests, order, incoming, bindings


def _issues(nodes, requests, order):
    issues = []
    if not order:
        return [{"node_id": None, "field": "nodes", "message": "Add at least one node before running"}]
    for identifier in order:
        node, request = nodes[identifier], requests[identifier]
        operation = node["operation"]
        required = {"dataset": ["dataset_id"], "fetch": ["source_id"], "prepare": ["dataset_id", "operations"],
                    "script": ["code"], "custom_node": ["definition"], "publish": ["script_id", "artifact_id"], "document": ["dataset_id"],
                    "model": ["method"], "plot": ["spec"], "raster_features": ["params"]}.get(operation, [])
        if operation == "text_features":
            action = request.get("action")
            if action == "preview":
                required = ["dataset_ids", "text_fields"]
            elif action == "publish":
                required = ["preview_id", "preview_hash"]
                if not request.get("numbers") and not request.get("documents"):
                    issues.append({"node_id": identifier, "field": "numbers", "message": "Select explicitly reviewed number or document features"})
            else:
                issues.append({"node_id": identifier, "field": "action", "message": "Choose preview or publish"})
        if operation == "raster_features" and isinstance(request.get("params"), dict):
            raster_operation = request["params"].get("operation")
            if raster_operation == "band_summary":
                required += ["params.dataset_id", "params.band"]
            elif raster_operation == "ndvi":
                required += ["params.red_dataset_id", "params.nir_dataset_id"]
            else:
                issues.append({"node_id": identifier, "field": "params.operation", "message": "Choose band_summary or ndvi"})
        if operation == "plot" and isinstance(request.get("spec"), dict):
            required += ["spec." + key for key in ("schema", "dataset_id", "records_hash", "collection", "collection_path", "type", "mappings", "options")]
            if request["spec"].get("collection") == "raw":
                required.append("spec.raw_hash")
        for field in required:
            try:
                value = _get(request, field.split("."))
            except ValueError:
                value = None
            if value is None or value == "" or isinstance(value, list) and not value and field not in {"spec.collection_path"}:
                issues.append({"node_id": identifier, "field": field, "message": "Choose or connect " + field})
        def issue(field, message):
            issues.append({"node_id": identifier, "field": field, "message": message})
        if operation == "fetch":
            if request.get("source_id") is not None and not isinstance(request["source_id"], str):
                issue("source_id", "Choose a source identifier")
            if not isinstance(request.get("params", {}), dict):
                issue("params", "Source parameters must be an object")
        if operation == "prepare" and request.get("operations") is not None:
            operations = request["operations"]
            if (not isinstance(operations, list) or len(operations) > 32
                    or any(not isinstance(item, dict) or not isinstance(item.get("op"), str) for item in operations)):
                issue("operations", "Choose at most 32 structured preparation operations")
        if operation == "model":
            if request.get("method") is not None and not isinstance(request["method"], str):
                issue("method", "Choose a native method identifier")
            if not isinstance(request.get("params", {}), dict):
                issue("params", "Native model parameters must be an object")
        if operation == "raster_features" and request.get("params") is not None and not isinstance(request["params"], dict):
            issue("params", "Raster controls must be an object")
        def null_slots(value, path=()):
            if isinstance(value, dict):
                for key, item in value.items():
                    yield from null_slots(item, (*path, key))
            elif isinstance(value, list):
                for index, item in enumerate(value):
                    if item is None:
                        yield ".".join((*path, str(index)))
                    else:
                        yield from null_slots(item, (*path, str(index)))
        for field in null_slots({key: request[key] for key in ("dataset_ids", "asset_selections", "fixing_dataset_ids") if key in request}):
            issues.append({"node_id": identifier, "field": field, "message": "Connect or remove the empty dataset slot"})
        if operation == "text_features" and request.get("action") == "publish":
            for field in ("preview_id", "preview_hash"):
                if request.get(field) is not None and not isinstance(request[field], str):
                    issues.append({"node_id": identifier, "field": field, "message": "Publication binds a literal already-reviewed preview"})
        # These validators only inspect values; substitutes preserve the declared
        # wire types without looking up data or executing a prerequisite node.
        def sample(value):
            if isinstance(value, dict):
                if set(value) == {"$ref"}:
                    last = value["$ref"].split(".")[-1]
                    return "f" * 64 if last.endswith("hash") else "f" * 32 if last == "id" else 0
                return {key: sample(item) for key, item in value.items()}
            return [sample(item) for item in value] if isinstance(value, list) else value
        if not any(row["node_id"] == identifier for row in issues):
            try:
                if operation == "script":
                    from .research_scripts import _request
                    _request(sample(request))
                elif operation == "custom_node":
                    from .custom_nodes import validate_request
                    validate_request(request, allow_refs=True)
                elif operation == "text_features" and request.get("action", "preview") == "preview":
                    from .text_features import _config
                    _config(sample(request))
                elif operation == "plot":
                    from .plots import validate
                    validate(sample(request["spec"]))
                elif operation == "stats":
                    from .resampling_nodes import OPERATIONS, validate_request
                    if request.get("op") in OPERATIONS:
                        inputs = deepcopy(request.get("inputs") or {})
                        for key in ("series", "series_b", "table"):
                            if request.get(key) is not None:
                                inputs[key] = request[key]
                        validate_request(request["op"], inputs, request.get("params"), allow_refs=True)
                elif operation == "logic" and request.get("op") == "scalar_compare":
                    from .logic_nodes import validate_scalar_compare
                    inputs = deepcopy(request.get("inputs") or {})
                    for key in ("a", "b"):
                        if request.get(key) is not None:
                            inputs[key] = request[key]
                    validate_scalar_compare(inputs, request.get("params"), allow_refs=True)
            except (ValueError, TypeError, KeyError, OverflowError, RecursionError) as error:
                issue("request", str(error)[:500])
    return issues


def validate_graph(graph):
    _, nodes, requests, order, _, _ = _structure(graph)
    issues = _issues(nodes, requests, order)
    return {"valid": True, "ready": not issues, "issues": issues, "node_order": order,
            "readiness_scope": "Required controls and typed wiring; provider access, source clocks and numerical contracts are checked by the existing operations when run."}


def compile_graph(graph, *, node_id=None):
    from .research_workflows import _validate
    normalized, nodes, requests, order, incoming, bindings = _structure(graph)
    selected = set(order)
    if node_id is not None:
        if not isinstance(node_id, str) or node_id not in nodes:
            raise ValueError("Select an existing target node")
        selected = set()
        def include(identifier):
            if identifier not in selected:
                selected.add(identifier)
                for parent in incoming[identifier]:
                    include(parent)
        include(node_id)
    order = [identifier for identifier in order if identifier in selected]
    issues = _issues(nodes, requests, order)
    if issues:
        raise ValueError("Graph is not ready: " + "; ".join((issue["node_id"] or "Graph") + ": " + issue["message"] for issue in issues[:10]))
    specification = _validate({"name": normalized["name"], "steps": [{"id": key, "operation": nodes[key]["operation"], **requests[key]} for key in order]})
    return {"specification": specification, "specification_hash": digest(specification), "graph_hash": digest(normalized),
            "node_order": order, "target_node_id": node_id, "bindings": [item for item in bindings if item["to_node"] in selected],
            "compiler_sha256": _SOURCE_HASH,
            "warnings": ["Fetch nodes contact configured providers only when run. Reopening or exporting this recipe does not fetch or execute.",
                         "Text publication uses literal reviewed previews; new candidates require a separate review."]}


def capabilities():
    from .research_workflows import _FIELDS
    operations = {}
    templates = {
        "dataset": {"dataset_id": None}, "fetch": {"source_id": None, "params": {}},
        "prepare": {"dataset_id": None, "operations": []},
        "script": {"language": "python", "code": "", "inputs": {}, "dataset_ids": [], "asset_selections": [], "timeout_seconds": 30},
        "custom_node": {"definition": None, "inputs": {}, "dataset_ids": [], "asset_selections": [], "timeout_seconds": 30},
        "publish": {"script_id": None, "artifact_id": None, "availability_policy": "unknown"},
        "document": {"dataset_id": None, "start_page": 1, "max_pages": 10},
        "text_features": {"action": "preview", "dataset_ids": [None], "text_fields": [], "company_aliases": {}, "terms": []},
        "raster_features": {"params": {"operation": "band_summary", "dataset_id": None, "band": None}},
        "model": {"method": None, "params": {}},
        "plot": {"spec": {"schema": "quantlab2.plot.v1", "dataset_id": None, "records_hash": None, "collection": "records",
                          "collection_path": [], "type": "table", "mappings": {}, "options": {}}},
        "signal_listener": {"dataset_id": None, "mode": "text_polarity", "text_fields": ["title", "headline", "summary", "body", "text"],
                            "metric_field": "net_polarity", "aggregation": "mean", "positive_threshold": 0.25,
                            "negative_threshold": -0.25, "min_evidence": 3, "notify_windows": True},
        "logic": {"op": "compare", "params": {"operator": "gt", "scalar": 0.0}},
        "control": {"op": "if_else", "params": {}},
        "indicator": {"indicator": "ema", "params": {"period": 20}},
        "data_op": {"op": "filter", "params": {"column": "", "operator": "gt", "value": 0}},
        "stats": {"op": "descriptive", "params": {}},
        "ml": {"op": "train", "params": {"algorithm": "lightgbm_regressor", "n_estimators": 80}},
        "vision": {"op": "object_detect", "params": {"backend": "salient_regions", "confidence": 0.35}},
        "nlp": {"op": "tfidf", "params": {"max_features": 200, "top_k": 5}},
        "listener_action": {"action": "notify", "params": {"title": "QuantLab2 Alert", "severity": "info"}},
        "data_value": {"data_type": "number", "literal": 10.0, "file_path": ""},
        "display": {"view_mode": "auto", "chart_type": "auto", "title": "Interactive Display", "options": {"show_trendline": False, "show_ma": False, "ma_window": 10, "show_bands": False, "show_points": False, "show_grid": True, "log_y": False, "save_to_disk": False}},
    }
    inputs = {
        "dataset": [("dataset_id", "dataset_id")], "fetch": [("params.FIELD", "json")],
        "prepare": [("dataset_id", "dataset_id"), ("operations.N.dataset_id", "dataset_id")],
        "script": [("dataset_ids.N", "dataset_id"), ("asset_selections.N.dataset_id", "dataset_id"), ("inputs.FIELD", "json"), ("parent_script_id", "script_id")],
        "custom_node": [("inputs.FIELD", "json"), ("inputs.DATASET", "dataset_id"), ("dataset_ids.N", "dataset_id"), ("asset_selections.N.dataset_id", "dataset_id")],
        "publish": [("script_id", "script_id"), ("artifact_id", "artifact_id")], "document": [("dataset_id", "dataset_id")],
        "text_features": [("dataset_ids.N", "dataset_id")],
        "raster_features": [("params." + field, "dataset_id") for field in ("dataset_id", "red_dataset_id", "nir_dataset_id", "scl_dataset_id")],
        "model": [("dataset_id", "dataset_id"), ("research_selection.dataset_id", "dataset_id"), ("params", "json"), ("params.FIELD", "json"),
                  ("surface_fit_id", "experiment_id"), ("rate_curve_fit_id", "experiment_id"), ("fixing_dataset_ids.N", "dataset_id"),
                  ("rate_selection.projection_dataset_ids.N", "dataset_id"), ("dated_trade.FIELD", "json"),
                  *[(field + ".FIELD", "json") for field in ("calibration_selection", "surface_selection", "rate_selection", "fx_selection", "planning_selection", "research_selection")]],
        "plot": [("plot_data", "dataset"), ("spec.dataset_id", "dataset_id"), ("spec.records_hash", "sha256"), ("spec.raw_hash", "sha256")],
        "signal_listener": [("dataset_id", "dataset_id")],
        "logic": [("a", "series"), ("b", "series"), ("table", "table")],
        "control": [("condition", "boolean"), ("if_true", "any"), ("if_false", "any"), ("value", "any"), ("items", "array")],
        "indicator": [("series", "series"), ("secondary", "series")],
        "data_op": [("table", "table"), ("table_b", "table")],
        "stats": [("series", "series"), ("series_b", "series"), ("table", "table")],
        "ml": [("table", "table"), ("model", "model"), ("y_true", "series"), ("y_pred", "series")],
        "vision": [("image", "image"), ("image_b", "image"), ("band_a", "series"), ("band_b", "series")],
        "nlp": [("table", "table"), ("documents", "string")],
        "listener_action": [("condition", "boolean"), ("bullish_condition", "boolean"), ("bearish_condition", "boolean"), ("value", "any")],
        "data_value": [("value", "number")],
        "display": [("input", "any")],
    }
    from .indicators import list_indicators
    for operation, fields in _FIELDS.items():
        node = {"operation": operation, "request": {"action": "preview"} if operation == "text_features" else {}}
        operations[operation] = {"request_fields": sorted(fields), "outputs": _outputs(node), "template": templates[operation],
            "inputs": [{"port": port, "type": kind, "accepts": ["dataset", "dataset_id", "table"] if kind in {"dataset_id", "table"} else [kind],
                        "paths": ["spec.dataset_id", "spec.records_hash", "spec.raw_hash"] if port == "plot_data" else [port]}
                       for port, kind in inputs[operation]]}
    return {"schema": SCHEMA, "max_nodes": MAX_NODES, "max_edges": MAX_EDGES, "max_bytes": MAX_BYTES,
            "port_types": PORT_TYPES, "indicators": list_indicators(),
            "operations": operations, "compiler_sha256": _SOURCE_HASH,
            "input_ports": {"dataset": ["dataset_id"], "fetch": ["params.FIELD"],
                "prepare": ["dataset_id", "operations.N.dataset_id"],
                "script": ["dataset_ids.N", "asset_selections.N.dataset_id", "inputs.FIELD", "parent_script_id"],
                "custom_node": ["inputs.FIELD (declared parameters only)", "dataset_ids.N", "asset_selections.N.dataset_id"],
                "publish": ["script_id", "artifact_id"], "document": ["dataset_id"],
                "text_features": ["dataset_ids.N (preview only; publication fields are literal reviewed evidence)"],
                "raster_features": ["params.dataset_id", "params.red_dataset_id", "params.nir_dataset_id", "params.scl_dataset_id"],
                "model": ["dataset_id", "research_selection.dataset_id", "params.FIELD", "SELECTION.FIELD"],
                "plot": ["plot_data", "spec.dataset_id", "spec.records_hash", "spec.raw_hash"],
                "signal_listener": ["dataset_id"]},
            "dataset_wire": "dataset feeds dataset-ID inputs by extracting id; plot_data binds id/records_hash/raw_hash atomically",
            "node_run_modes": ["ancestors", "saved_inputs"], "execution": "existing research_workflows runner and local Jobs queue"}


def _tables(store):
    with store.connect() as db:
        db.executescript("""
            CREATE TABLE IF NOT EXISTS research_graphs(id TEXT PRIMARY KEY,current_revision INTEGER NOT NULL,receipt_hash TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS research_graph_revisions(graph_id TEXT NOT NULL,revision INTEGER NOT NULL,receipt TEXT NOT NULL,receipt_hash TEXT NOT NULL,PRIMARY KEY(graph_id,revision));
            CREATE TABLE IF NOT EXISTS research_graph_runs(id TEXT PRIMARY KEY,graph_id TEXT NOT NULL,receipt TEXT NOT NULL);
        """)
        if "graph_id" not in {row[1] for row in db.execute("PRAGMA table_info(research_graph_runs)")}:
            db.execute("ALTER TABLE research_graph_runs ADD COLUMN graph_id TEXT")
            db.execute("UPDATE research_graph_runs SET graph_id=CASE WHEN json_valid(receipt) THEN json_extract(receipt,'$.graph_id') ELSE NULL END")
        db.execute("CREATE INDEX IF NOT EXISTS research_graph_runs_graph ON research_graph_runs(graph_id)")


def _chain(store, graph_id):
    _id(graph_id)
    _tables(store)
    with store.connect() as db:
        db.execute("BEGIN")
        head = db.execute("SELECT current_revision,receipt_hash FROM research_graphs WHERE id=?", (graph_id,)).fetchone()
        if head is None:
            raise KeyError("Research graph not found")
        rows = db.execute("SELECT revision,receipt,receipt_hash FROM research_graph_revisions WHERE graph_id=? ORDER BY revision LIMIT ?", (graph_id, MAX_REVISIONS + 1)).fetchall()
    if not 1 <= len(rows) <= MAX_REVISIONS or len(rows) != head[0]:
        raise RuntimeError("Research graph revision chain is incomplete")
    receipts, previous = [], None
    for number, row in enumerate(rows, 1):
        receipt = json.loads(row[1])
        if (not isinstance(receipt, dict) or row[0] != number or receipt.get("schema") != SCHEMA or receipt.get("graph_id") != graph_id or receipt.get("revision") != number
                or receipt.get("previous_revision_hash") != previous or receipt.get("receipt_hash") != row[2]
                or digest({key: value for key, value in receipt.items() if key != "receipt_hash"}) != row[2]):
            raise RuntimeError("Research graph revision chain integrity failure")
        receipts.append(receipt)
        previous = row[2]
    if previous != head[1]:
        raise RuntimeError("Research graph head integrity failure")
    return receipts


def _project(store, project_id):
    if project_id is None:
        return None
    from .research_projects import get as project
    saved = project(store, project_id)
    return {"project_id": project_id, "revision": saved["revision"], "receipt_hash": saved["receipt_hash"]}


def _receipt(store, graph, identifier, revision, previous, imported=None):
    result = {"schema": SCHEMA, "graph_id": identifier, "revision": revision, "previous_revision_hash": previous, "created_at": utcnow(),
              "name": graph["name"], "graph_blob_hash": store.blob(graph), "graph_hash": digest(graph), "project_binding": _project(store, graph["project_id"]),
              "compiler_sha256": _SOURCE_HASH, "compiler_blob_hash": store.blob({"source_base64": base64.b64encode(_SOURCE).decode("ascii")})}
    if imported is not None:
        result["import_provenance"] = imported
    result["receipt_hash"] = digest(result)
    return result


def create(store, graph, *, _imported=None):
    graph = _structure(graph)[0]
    identifier = uuid.uuid4().hex
    receipt = _receipt(store, graph, identifier, 1, None, _imported)
    _tables(store)
    with store.connect() as db:
        db.execute("INSERT INTO research_graphs VALUES(?,?,?)", (identifier, 1, receipt["receipt_hash"]))
        db.execute("INSERT INTO research_graph_revisions VALUES(?,?,?,?)", (identifier, 1, canonical(receipt).decode(), receipt["receipt_hash"]))
    store.audit("research_graph.created", {"graph_id": identifier, "revision": 1, "receipt_hash": receipt["receipt_hash"]})
    return get(store, identifier)


def revise(store, graph_id, graph, *, expected_revision, expected_receipt_hash):
    if type(expected_revision) is not int or not 1 <= expected_revision < MAX_REVISIONS:
        raise ValueError("expected_revision must be an existing integer below 1000")
    _hash(expected_receipt_hash, "Expected graph receipt hash")
    previous = get(store, graph_id)["receipt"]
    if previous["revision"] != expected_revision or previous["receipt_hash"] != expected_receipt_hash:
        raise ValueError("Graph changed; reopen it before saving")
    graph = _structure(graph)[0]
    receipt = _receipt(store, graph, graph_id, expected_revision + 1, previous["receipt_hash"])
    with store.connect() as db:
        changed = db.execute("UPDATE research_graphs SET current_revision=?,receipt_hash=? WHERE id=? AND current_revision=? AND receipt_hash=?",
                             (receipt["revision"], receipt["receipt_hash"], graph_id, expected_revision, expected_receipt_hash)).rowcount
        if changed != 1:
            raise ValueError("Graph changed; reopen it before saving")
        db.execute("INSERT INTO research_graph_revisions VALUES(?,?,?,?)", (graph_id, receipt["revision"], canonical(receipt).decode(), receipt["receipt_hash"]))
    store.audit("research_graph.revised", {"graph_id": graph_id, "revision": receipt["revision"], "receipt_hash": receipt["receipt_hash"]})
    return get(store, graph_id)


def get(store, graph_id, *, revision=None):
    chain = _chain(store, graph_id)
    if revision is None:
        revision = len(chain)
    if type(revision) is not int or not 1 <= revision <= len(chain):
        raise ValueError("Select an existing integer graph revision")
    receipt = chain[revision - 1]
    graph = store.read_blob(receipt["graph_blob_hash"])
    normalized = _structure(graph)[0]
    source = store.read_blob(receipt["compiler_blob_hash"])
    try:
        source_hash = hashlib.sha256(base64.b64decode(source["source_base64"], validate=True)).hexdigest()
    except (ValueError, KeyError, TypeError):
        raise RuntimeError("Graph compiler evidence is invalid") from None
    if digest(normalized) != receipt["graph_hash"] or normalized != graph or receipt["name"] != graph["name"] or source_hash != receipt["compiler_sha256"]:
        raise RuntimeError("Graph recipe or compiler evidence integrity failure")
    binding = receipt.get("project_binding")
    if graph["project_id"] is not None:
        from .research_projects import get as project
        if not isinstance(binding, dict) or binding.get("project_id") != graph["project_id"]:
            raise RuntimeError("Graph project binding integrity failure")
        saved = project(store, binding["project_id"], revision=binding["revision"])
        if saved["receipt_hash"] != binding.get("receipt_hash"):
            raise RuntimeError("Graph linked project revision changed")
    elif binding is not None:
        raise RuntimeError("Unlinked graph contains an unexpected project binding")
    return {"receipt": receipt, "graph": graph, "current_revision": len(chain),
            "history": [{key: row[key] for key in ("revision", "created_at", "receipt_hash", "previous_revision_hash")} for row in chain],
            "validation": validate_graph(graph)}


def list_graphs(store, *, limit=50):
    if type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError("Graph list limit must be an integer from 1 to 100")
    _tables(store)
    with store.connect() as db:
        identifiers = [row[0] for row in db.execute("SELECT id FROM research_graphs ORDER BY rowid DESC LIMIT ?", (limit,))]
    result = []
    for identifier in identifiers:
        try:
            saved = get(store, identifier)
            receipt = saved["receipt"]
            result.append({key: receipt[key] for key in ("graph_id", "name", "revision", "created_at", "receipt_hash", "graph_hash")} |
                          {"ready": saved["validation"]["ready"], "integrity": "verified", "node_count": len(saved["graph"]["nodes"])})
        except (ValueError, KeyError, RuntimeError, OSError, TypeError, RecursionError, OverflowError, IndexError, AttributeError):
            result.append({"graph_id": identifier, "name": "Unreadable graph", "integrity": "failed", "ready": False,
                           "error": "The graph or linked evidence failed integrity verification"})
    return result


def export_graph(store, graph_id, *, revision=None):
    saved = get(store, graph_id, revision=revision)
    receipt = saved["receipt"]
    result = {"schema": "quantlab2.research-graph-export.v1", "graph": saved["graph"], "graph_hash": receipt["graph_hash"],
              "origin": {key: receipt[key] for key in ("graph_id", "revision", "receipt_hash")}}
    result["export_hash"] = digest(result)
    return result


def import_graph(store, document, *, project_id=None):
    if (not isinstance(document, dict) or set(document) != {"schema", "graph", "graph_hash", "origin", "export_hash"}
            or document.get("schema") != "quantlab2.research-graph-export.v1"):
        raise ValueError("Import an exact quantlab2.research-graph-export.v1 document")
    try:
        if len(canonical(document)) > MAX_BYTES + 4096:
            raise ValueError("Graph export exceeds its size limit")
        if digest({key: value for key, value in document.items() if key != "export_hash"}) != document["export_hash"]:
            raise ValueError("Graph export hash does not match its contents")
    except (TypeError, RecursionError, OverflowError):
        raise ValueError("Graph export must contain finite bounded JSON") from None
    origin = document["origin"]
    if not isinstance(origin, dict) or set(origin) != {"graph_id", "revision", "receipt_hash"}:
        raise ValueError("Graph export origin is malformed")
    _id(origin["graph_id"])
    _hash(origin["receipt_hash"], "Original graph receipt hash")
    if type(origin["revision"]) is not int or not 1 <= origin["revision"] <= MAX_REVISIONS:
        raise ValueError("Original graph revision is malformed")
    graph = _structure(document["graph"])[0]
    if graph != document["graph"] or digest(graph) != document["graph_hash"]:
        raise ValueError("Exported graph recipe hash does not match")
    old_project = graph["project_id"]
    if project_id is not None:
        _id(project_id, "Local project ID")
    graph["project_id"] = project_id
    result = create(store, graph, _imported={"origin": origin, "export_hash": document["export_hash"], "graph_hash": document["graph_hash"]})
    result["warnings"] = (["The original project link was cleared; choose a local project to link this imported recipe."] if old_project is not None and project_id is None else [])
    result["warnings"].append("Saved input IDs still refer to their original state. Select local retained datasets before running when those inputs are absent.")
    return result


def _saved_compile(store, saved, node_id, previous_run_id, *, _ancestors=None):
    from .research_workflows import _original_result, _resolve, _validate, get as workflow
    graph, receipt = saved["graph"], saved["receipt"]
    _, nodes, _, _, _, bindings = _structure(graph)
    if not isinstance(node_id, str) or node_id not in nodes:
        raise ValueError("saved_inputs requires one existing target node")
    selected = [item for item in bindings if item["to_node"] == node_id]
    request = deepcopy(nodes[node_id]["request"])
    if selected or previous_run_id is not None:
        previous = get_run(store, _id(previous_run_id, "Previous graph run ID"), _ancestors)
        if any(previous[field] != receipt[target] for field, target in (("graph_id", "graph_id"), ("graph_revision", "revision"), ("graph_receipt_hash", "receipt_hash"))):
            raise ValueError("Saved inputs belong to a different graph revision")
        prior = workflow(store, previous["workflow_id"])
        steps = {step["step_id"]: step for step in prior["steps"] if step["status"] == "completed"}
        for binding in selected:
            step = steps.get(binding["from_node"])
            if step is None:
                raise ValueError("Run prerequisites first; no verified completed output is saved for " + binding["from_node"])
            original = _original_result(store, step["operation"], step["output"])
            reference = {"$ref": ".".join(["saved", *binding["from_path"]])}
            _put(request, binding["to_path"], _resolve(reference, {"saved": original}))
    issues = _issues(nodes, {node_id: request}, [node_id])
    if issues:
        raise ValueError("Selected node is not ready: " + "; ".join(issue["message"] for issue in issues[:10]))
    specification = _validate({"name": graph["name"], "steps": [{"id": node_id, "operation": nodes[node_id]["operation"], **request}]})
    return {"specification": specification, "specification_hash": digest(specification), "graph_hash": receipt["graph_hash"],
            "node_order": [node_id], "target_node_id": node_id, "bindings": selected, "compiler_sha256": _SOURCE_HASH}


def run(service, body):
    if not isinstance(body, dict) or set(body) - {"graph_id", "revision", "expected_receipt_hash", "node_id", "dependency_mode", "previous_run_id"}:
        raise ValueError("Run a saved graph revision and optional selected node/dependency mode")
    saved = get(service.store, body.get("graph_id"), revision=body.get("revision"))
    receipt = saved["receipt"]
    if body.get("expected_receipt_hash") is not None and _hash(body["expected_receipt_hash"], "Expected graph receipt hash") != receipt["receipt_hash"]:
        raise ValueError("Graph revision changed; reopen it before running")
    mode, node_id = body.get("dependency_mode", "ancestors"), body.get("node_id")
    if not isinstance(mode, str) or mode not in {"ancestors", "saved_inputs"} or mode == "ancestors" and body.get("previous_run_id") is not None:
        raise ValueError("Choose ancestors, or saved_inputs with a verified previous graph run")
    compiled = (_saved_compile(service.store, saved, node_id, body.get("previous_run_id")) if mode == "saved_inputs"
                else compile_graph(saved["graph"], node_id=node_id))
    workflow = service.pipeline(compiled["specification"])
    from .research_workflows import get as get_workflow
    verified = get_workflow(service.store, workflow["id"])
    if verified["specification_hash"] != compiled["specification_hash"]:
        raise RuntimeError("Graph execution returned a different workflow specification")
    result = {"schema": "quantlab2.research-graph-run.v1", "id": uuid.uuid4().hex, "created_at": utcnow(),
              "graph_id": receipt["graph_id"], "graph_revision": receipt["revision"], "graph_receipt_hash": receipt["receipt_hash"],
              "graph_hash": receipt["graph_hash"], "compiler_sha256": _SOURCE_HASH,
              "compiler_blob_hash": service.store.blob({"source_base64": base64.b64encode(_SOURCE).decode("ascii")}),
              "compiled_blob_hash": service.store.blob(compiled), "compiled_specification_hash": compiled["specification_hash"],
              "workflow_id": verified["id"], "workflow_receipt_hash": verified["receipt_hash"], "status": verified["status"],
              "node_id": node_id, "dependency_mode": mode, "previous_run_id": body.get("previous_run_id")}
    result["receipt_hash"] = digest(result)
    _tables(service.store)
    with service.store.connect() as db:
        db.execute("INSERT INTO research_graph_runs(id,graph_id,receipt) VALUES(?,?,?)", (result["id"], result["graph_id"], canonical(result).decode()))
    service.store.audit("research_graph.run", {"id": result["id"], "graph_id": receipt["graph_id"], "revision": receipt["revision"], "workflow_id": verified["id"]})
    return get_run(service.store, result["id"])


def get_run(store, run_id, _ancestors=None):
    from .research_workflows import get as workflow
    _id(run_id, "Graph run ID")
    ancestors = set() if _ancestors is None else set(_ancestors)
    if run_id in ancestors or len(ancestors) >= 100:
        raise RuntimeError("Graph run ancestry is cyclic or exceeds 100 runs")
    ancestors.add(run_id)
    _tables(store)
    with store.connect() as db:
        row = db.execute("SELECT graph_id,receipt FROM research_graph_runs WHERE id=?", (run_id,)).fetchone()
    if row is None:
        raise KeyError("Graph run not found")
    result = json.loads(row[1])
    if (not isinstance(result, dict) or result.get("schema") != "quantlab2.research-graph-run.v1" or result.get("id") != run_id
            or result.get("graph_id") != row[0]
            or digest({key: value for key, value in result.items() if key != "receipt_hash"}) != result.get("receipt_hash")):
        raise RuntimeError("Graph run receipt integrity failure")
    saved = get(store, result["graph_id"], revision=result["graph_revision"])
    if result["graph_receipt_hash"] != saved["receipt"]["receipt_hash"] or result["graph_hash"] != saved["receipt"]["graph_hash"]:
        raise RuntimeError("Graph run revision binding changed")
    compiled = store.read_blob(result["compiled_blob_hash"])
    if result["dependency_mode"] == "saved_inputs":
        expected = _saved_compile(store, saved, result["node_id"], result.get("previous_run_id"), _ancestors=ancestors)
    elif result["dependency_mode"] == "ancestors":
        expected = compile_graph(saved["graph"], node_id=result["node_id"])
    else:
        raise RuntimeError("Graph run dependency mode changed")
    source = store.read_blob(result["compiler_blob_hash"])
    try:
        source_hash = hashlib.sha256(base64.b64decode(source["source_base64"], validate=True)).hexdigest()
    except (ValueError, KeyError, TypeError):
        raise RuntimeError("Graph run compiler source evidence is invalid") from None
    expected["compiler_sha256"] = result["compiler_sha256"]
    if (compiled != expected or compiled["specification_hash"] != result["compiled_specification_hash"]
            or compiled["compiler_sha256"] != result["compiler_sha256"] or source_hash != result["compiler_sha256"]):
        raise RuntimeError("Graph run compiler or resolved input binding changed")
    executed = workflow(store, result["workflow_id"])
    if executed["receipt_hash"] != result["workflow_receipt_hash"] or executed["specification"] != compiled["specification"] or executed["status"] != result["status"]:
        raise RuntimeError("Graph run workflow binding changed")
    return result


def list_runs(store, graph_id, *, limit=50):
    if type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError("Graph run list limit must be an integer from 1 to 100")
    _chain(store, graph_id)
    with store.connect() as db:
        identifiers = [row[0] for row in db.execute("SELECT id FROM research_graph_runs WHERE graph_id=? ORDER BY rowid DESC LIMIT ?", (graph_id, limit))]
    result = []
    for identifier in identifiers:
        try:
            saved = get_run(store, identifier)
            result.append({key: saved[key] for key in ("id", "graph_revision", "created_at", "status", "workflow_id")} | {"integrity": "verified"})
        except (ValueError, KeyError, RuntimeError, OSError, TypeError, RecursionError, OverflowError, IndexError, AttributeError):
            result.append({"id": identifier, "graph_revision": None, "created_at": None, "status": "unreadable", "workflow_id": None,
                           "integrity": "failed", "error": "The graph run or its linked evidence failed integrity verification"})
    return result
