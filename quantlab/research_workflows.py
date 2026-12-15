"""Bounded, saved fetch-to-model research workflows with frozen dependencies."""
from copy import deepcopy
import base64
import hashlib
from pathlib import Path
import re

from . import __version__
from .store import canonical, digest

SCHEMA = "quantlab2.research-workflow.v1"
MAX_SPEC_BYTES = 4 * 1024 * 1024
MAX_REQUEST_BYTES = 4 * 1024 * 1024
MAX_REQUEST_TOTAL = 16 * 1024 * 1024
_FIELDS = {
    "dataset": {"dataset_id"},
    "fetch": {"source_id", "params", "name"},
    "prepare": {"dataset_id", "name", "operations"},
    "script": {"name", "language", "code", "inputs", "dataset_ids", "asset_selections", "timeout_seconds", "parent_script_id"},
    "custom_node": {"definition", "inputs", "dataset_ids", "asset_selections", "timeout_seconds", "name"},
    "publish": {"script_id", "artifact_id", "name", "availability_policy", "column_types"},
    "document": {"dataset_id", "start_page", "max_pages"},
    "text_features": {"action", "dataset_ids", "text_fields", "identifier_field", "url_field", "event_time_field", "available_at_field",
                      "company_aliases", "terms", "positive_terms", "negative_terms", "preview_id", "preview_hash", "name", "numbers", "documents"},
    "raster_features": {"params"},
    "plot": {"spec", "name"},
    "signal_listener": {"dataset_id", "records", "documents", "rule", "mode", "text_fields", "positive_terms", "negative_terms",
                        "metric_field", "aggregation", "positive_threshold", "negative_threshold", "min_evidence",
                        "positive_label", "negative_label", "notify_windows", "name"},
    "logic": {"op", "inputs", "params", "dataset_id", "a", "b", "table", "name"},
    "control": {"op", "inputs", "params", "condition", "if_true", "if_false", "value", "selector", "items", "a", "b", "name"},
    "indicator": {"indicator", "params", "series", "secondary", "dataset_id", "name"},
    "data_op": {"op", "params", "table", "table_b", "dataset_id", "name"},
    "stats": {"op", "params", "inputs", "series", "series_b", "table", "dataset_id", "name"},
    "ml": {"op", "params", "inputs", "table", "model", "y_true", "y_pred", "dataset_id", "name"},
    "vision": {"op", "params", "inputs", "image", "image_b", "band_a", "band_b", "dataset_id", "name"},
    "nlp": {"op", "params", "inputs", "documents", "table", "text", "dataset_id", "name"},
    "listener_action": {"action", "params", "inputs", "condition", "bullish_condition", "bearish_condition", "value", "title", "message", "severity", "name"},
    "data_value": {"data_type", "value", "literal", "file_path", "inline_text", "data_uri", "params", "name"},
    "display": {"input", "dataset_id", "view_mode", "chart_type", "title", "options", "name"},
    "model": {"method", "params", "dataset_id", "symbols", "as_of", "hypothesis", "value_field", "calibration_expiry", "calibration_selection",
              "surface_selection", "surface_fit_id", "dated_trade", "rate_selection", "rate_curve_fit_id", "fixing_dataset_ids", "fx_selection", "planning_selection", "research_selection"},
}
_BLOB_OPERATIONS = {"logic", "control", "indicator", "data_op", "stats", "ml", "vision", "nlp", "listener_action", "data_value", "display"}
_SOURCE_HASH = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()


def _references(value, earlier, depth=0):
    if depth > 40:
        raise ValueError("Workflow reference nesting exceeds 40 levels")
    if isinstance(value, dict):
        if "$ref" in value:
            if set(value) != {"$ref"} or not isinstance(value["$ref"], str):
                raise ValueError("Reference objects contain only a string $ref")
            parts = value["$ref"].split(".")
            if not 1 <= len(parts) <= 20 or parts[0] not in earlier or any(not part for part in parts):
                raise ValueError("References must name an earlier step and an output path")
            return
        for item in value.values():
            _references(item, earlier, depth + 1)
    elif isinstance(value, list):
        for item in value:
            _references(item, earlier, depth + 1)


def _no_credentials(value):
    if isinstance(value, dict):
        for key, item in value.items():
            if isinstance(key, str) and key.lower().replace("-", "_") in {"api_key", "api_secret", "client_secret", "password", "access_token", "refresh_token", "authorization", "cookie", "cookies", "headers"}:
                raise ValueError("Configure provider credentials in Connections, not workflow fetch parameters")
            _no_credentials(item)
    elif isinstance(value, list):
        for item in value:
            _no_credentials(item)


def _validate(specification):
    if not isinstance(specification, dict) or set(specification) - {"name", "steps"}:
        raise ValueError("Research workflow accepts name and steps")
    try:
        size = len(canonical(specification))
    except (ValueError, TypeError, RecursionError, OverflowError) as error:
        raise ValueError("Workflow must contain finite bounded JSON") from error
    if size > MAX_SPEC_BYTES:
        raise ValueError("Workflow specification exceeds 4 MiB")
    steps = specification.get("steps")
    if not isinstance(steps, list) or not 1 <= len(steps) <= 100:
        raise ValueError("Research workflows need 1 to 100 sequential steps")
    name = specification.get("name", "Research workflow")
    if not isinstance(name, str) or not name.strip() or len(name) > 300 or any(ord(c) < 32 for c in name):
        raise ValueError("Workflow name must contain 1 to 300 printable characters")
    earlier = set()
    for step in steps:
        if not isinstance(step, dict) or not isinstance(step.get("id"), str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,63}", step["id"]) or step["id"] in earlier:
            raise ValueError("Each workflow step needs a unique simple identifier")
        operation = step.get("operation", "model")
        if not isinstance(operation, str) or operation not in _FIELDS or set(step) - (_FIELDS[operation] | {"id", "operation"}):
            raise ValueError("Unsupported workflow operation or request fields")
        _references(step, earlier)
        if operation == "fetch":
            _no_credentials(step.get("params", {}))
        if operation == "text_features" and step.get("action") == "publish":
            # Numeric reviews bind the preview the user actually inspected.
            # A recurring fetch must not turn candidate array positions into approval.
            if not isinstance(step.get("preview_id"), str) or not isinstance(step.get("preview_hash"), str):
                raise ValueError("Text publication must bind an already reviewed preview ID and hash; run a new preview before reviewing new text")
        earlier.add(step["id"])
    return deepcopy(specification)


def _resolve(value, completed):
    if isinstance(value, dict):
        if "$ref" in value:
            parts = value["$ref"].split(".")
            node = completed[parts[0]]
            native_test = (isinstance(node, dict) and isinstance(node.get("research_execution"), dict)
                           and node["research_execution"].get("schema") == "quantlab2.strategy-testing-execution.v1")
            for component in parts[1:]:
                if isinstance(node, dict) and component in node:
                    node = node[component]
                elif isinstance(node, list) and component.isascii() and component.isdecimal() and int(component) < len(node):
                    node = node[int(component)]
                else:
                    raise ValueError("Workflow reference does not exist: " + value["$ref"])
            if native_test and node is None and parts[1] in {"estimate", "p_value", "ci_lower", "ci_upper", "reject_null", "drawdown_probability", "ruin_probability"}:
                raise ValueError("Inference output " + value["$ref"] + " is unavailable; inspect inference_available and warnings before making a decision")
            return deepcopy(node)
        return {key: _resolve(item, completed) for key, item in value.items()}
    if isinstance(value, list):
        return [_resolve(item, completed) for item in value]
    return deepcopy(value)


def _dataset(store, identifier):
    snapshot = store.dataset_raw(identifier)
    metadata = snapshot["dataset"]
    return {"dataset_id": identifier, "source_id": metadata["source_id"], "raw_hash": metadata["raw_hash"],
            "records_hash": metadata["records_hash"], "metadata_hash": digest(metadata)}


def _identity(store, operation, result):
    if operation == "custom_node":
        from .custom_nodes import get_result
        retained = get_result(store, result["script_id"])
        fields = ("definition_sha256", "source_sha256", "signature_sha256", "outputs", "status")
        if any(result.get(key) != retained.get(key) for key in fields):
            raise RuntimeError("Custom-node outputs differ from their retained execution")
        script = _original_result(store, "script", {"script_id": result["script_id"]})
        return {"kind": "custom_node", "script_id": result["script_id"],
                **{key: retained[key] for key in fields if key != "outputs"},
                "outputs_hash": digest(retained["outputs"]), "execution": _identity(store, "script", script)}
    if operation == "plot":
        from .plots import get
        plot = get(store, result["id"])
        return {"kind": "plot", "plot_id": plot["id"], "receipt_hash": plot["receipt_hash"]}
    if operation == "signal_listener":
        return {"kind": "signal_listener", "signal": result["signal"], "triggered": bool(result["triggered"]),
                "value": result["value"], "evidence_count": int(result["evidence_count"]),
                "summary": result["summary"], "dataset_id": result.get("dataset_id")}
    if operation in _BLOB_OPERATIONS:
        blob_hash = store.blob(result)
        return {"kind": operation, "blob_hash": blob_hash, "result_kind": result.get("kind", operation),
                "engine": result.get("engine", "C++20")}
    if operation == "document":
        from .document_data import get_extraction
        extracted = get_extraction(store, result["dataset"]["id"])
        return {"kind": "document_extraction", **_dataset(store, extracted["dataset"]["id"]),
                "extraction_receipt_hash": extracted["extraction"]["receipt_hash"]}
    if operation == "text_features":
        from .text_features import get_preview
        if "preview_id" in result:
            metadata, preview = get_preview(store, result["preview_id"])
            return {"kind": "text_preview", **_dataset(store, metadata["id"]), "preview_hash": preview["preview_hash"]}
        snapshot = store.dataset_raw(result["id"])
        metadata, raw = snapshot["dataset"], snapshot["raw"]
        provenance = metadata.get("provenance", {})
        if metadata.get("source_id") != "text_features" or not isinstance(raw, dict):
            raise RuntimeError("Text publication is not a reviewed feature dataset")
        _, preview = get_preview(store, provenance.get("text_preview_id"))
        if (raw.get("preview_id") != provenance.get("text_preview_id") or raw.get("preview_hash") != preview["preview_hash"]
                or provenance.get("text_preview_hash") != preview["preview_hash"] or digest(raw.get("reviews")) != provenance.get("review_hash")):
            raise RuntimeError("Text publication review identity changed")
        return {"kind": "text_publication", **_dataset(store, metadata["id"]), "preview_id": provenance["text_preview_id"],
                "preview_hash": preview["preview_hash"], "review_hash": provenance["review_hash"]}
    if operation == "raster_features":
        from .raster_features import get
        extracted = get(store, result["dataset"]["id"])
        return {"kind": "raster_features", **_dataset(store, extracted["dataset"]["id"]),
                "extraction_receipt_hash": extracted["extraction"]["receipt_hash"]}
    if operation in {"dataset", "fetch", "publish"}:
        identity = {"kind": "publication" if operation == "publish" else "dataset", **_dataset(store, result["id"])}
        if operation == "publish":
            metadata = store.dataset(result["id"])["dataset"]
            provenance = metadata.get("provenance", {})
            from .research_scripts import artifact, load_receipt
            script = load_receipt(store, provenance["producer_script_id"])
            item, _ = artifact(store, script["id"], provenance["artifact_id"])
            if provenance["producer_receipt_hash"] != script["receipt_hash"] or provenance["artifact_sha256"] != item["sha256"]:
                raise RuntimeError("Published workflow dataset producer identity changed")
            identity.update(script_id=script["id"], producer_receipt_hash=script["receipt_hash"], artifact_id=item["id"],
                            artifact_sha256=item["sha256"], availability_policy=provenance["availability_policy"])
        return identity
    if operation == "prepare":
        from .research_data import get
        prepared = get(store, result["dataset"]["id"])
        return {"kind": "preparation", **_dataset(store, prepared["dataset"]["id"]),
                "preparation_receipt_hash": prepared["preparation"]["receipt_hash"], "code_hashes": prepared["preparation"]["code_hashes"]}
    if operation == "script":
        from .research_scripts import artifact, load_receipt
        script = load_receipt(store, result["id"])
        for item in script.get("artifacts", []):
            artifact(store, script["id"], item["id"])
        return {"kind": "research_script", "script_id": script["id"], "receipt_hash": script["receipt_hash"], "status": script["status"],
                "source_blob_hash": script["source_blob_hash"], "script_sha256": script["script_sha256"], "input_sha256": script["input_sha256"],
                "image_id": script.get("image_id"), "recipe": script.get("recipe"), "runtime_sha256": script.get("runtime_sha256"),
                "artifacts": deepcopy(script.get("artifacts", []))}
    experiment = store.experiment(result["id"])
    return {"kind": "experiment", "experiment_id": experiment["id"], "receipt_hash": experiment["receipt_hash"],
            "method": experiment["method"], "input_hash": experiment["input_hash"], "engine_sha256": experiment["engine"]["sha256"]}


def _rejected(result, path="result"):
    failures = []
    if isinstance(result, dict):
        for key, value in result.items():
            label = path + "." + key
            if (key in {"converged", "accepted", "feasible"} or key.endswith(("_converged", "_accepted"))) and value is False:
                failures.append(label)
            elif isinstance(value, (dict, list)):
                failures.extend(_rejected(value, label))
    elif isinstance(result, list):
        for index, value in enumerate(result):
            failures.extend(_rejected(value, path + "." + str(index)))
    return failures


def run(service, specification):
    specification = _validate(specification)
    completed = {}
    steps = []
    failure = None
    request_bytes = 0
    methods = {"dataset": lambda body: service.store.dataset(body["dataset_id"])["dataset"],
               "fetch": service.fetch, "prepare": service.prepare, "script": service.run_research_script,
               "custom_node": service.run_custom_node,
               "publish": service.publish_research_artifact, "model": service.run,
               "document": service.extract_document, "text_features": service.text_features,
               "raster_features": lambda body: service.raster_features(body["params"]), "plot": service.plots,
               "signal_listener": service.evaluate_signal_node,
               "logic": service.run_logic_step,
               "control": service.run_control_step,
               "indicator": service.run_indicator_step,
               "data_op": service.run_data_op_step,
               "stats": service.run_stats_step,
               "ml": service.run_ml_step,
               "vision": service.run_vision_step,
               "nlp": service.run_nlp_step,
               "listener_action": service.run_listener_action_step,
               "data_value": service.run_data_value_step,
               "display": service.run_display_step}
    for step in specification["steps"]:
        operation = step.get("operation", "model")
        evidence = {"step_id": step["id"], "operation": operation, "status": "failed"}
        steps.append(evidence)
        try:
            request = _resolve({key: value for key, value in step.items() if key not in {"id", "operation"}}, completed)
            request_size = len(canonical(request))
            request_bytes += request_size
            if request_size > MAX_REQUEST_BYTES or request_bytes > MAX_REQUEST_TOTAL:
                raise ValueError("Resolved workflow requests exceed their 4 MiB per-step or 16 MiB total bound")
            if operation == "fetch":
                _no_credentials(request.get("params", {}))
            evidence.update(request=request, request_hash=digest(request))
            result = methods[operation](request)
            identity = _identity(service.store, operation, result)
            evidence.update(output=identity, output_hash=digest(identity))
            for key in ("dataset_id", "script_id", "experiment_id", "plot_id"):
                if key in identity:
                    evidence[key] = identity[key]
            if operation in {"script", "custom_node"} and result.get("status") != "succeeded":
                raise RuntimeError("Research script did not succeed; downstream steps were not run")
            if operation == "model":
                rejected = _rejected(result.get("result"))
                if rejected:
                    raise RuntimeError("Numerical acceptance failed (" + ", ".join(rejected[:20]) + "); downstream steps were not run")
            evidence["status"] = "completed"
            completed[step["id"]] = result
        except (ValueError, RuntimeError, KeyError, TypeError, OSError, OverflowError, RecursionError) as error:
            message = "Source fetch failed; review its connection and ingestion status" if operation == "fetch" else str(error)[:1000]
            failure = {"step_id": step["id"], "operation": operation, "error": message, "error_type": type(error).__name__}
            evidence["error"] = message
            break
    source = Path(__file__).read_bytes()
    if hashlib.sha256(source).hexdigest() != _SOURCE_HASH:
        raise RuntimeError("Workflow implementation changed during execution; restart the application")
    return service.store.save_workflow({"schema": SCHEMA, "name": specification.get("name", "Research workflow").strip(),
        "specification": specification, "specification_hash": digest(specification), "status": "failed" if failure else "completed",
        "steps": steps, "failure": failure, "platform_version": __version__, "code_sha256": _SOURCE_HASH,
        "code_blob_hash": service.store.blob({"source_base64": base64.b64encode(source).decode("ascii")}),
        "reproduction_policy": "Verify frozen fetch/publication snapshots; rerun deterministic preparations, scripts and native models without provider calls. Compare actual outputs; changed or stochastic results are not forced to match."})


def _original_result(store, operation, identity):
    if operation == "custom_node":
        from .custom_nodes import get_result
        return get_result(store, identity["script_id"])
    if operation == "plot":
        from .plots import get
        return get(store, identity["plot_id"])
    if operation == "signal_listener":
        return deepcopy(identity)
    if operation in _BLOB_OPERATIONS:
        return store.read_blob(identity["blob_hash"])
    if operation == "document":
        from .document_data import get_extraction
        result = get_extraction(store, identity["dataset_id"])
        return {**result, "script_id": result["extraction"].get("script_id")}
    if operation == "text_features":
        if identity["kind"] == "text_publication":
            return store.dataset(identity["dataset_id"])["dataset"]
        from .text_features import get_preview
        metadata, preview = get_preview(store, identity["dataset_id"])
        return {"preview_id": metadata["id"], "preview_hash": preview["preview_hash"], "dataset": metadata,
                **{key: preview[key] for key in ("documents", "candidates", "feature_definitions", "warnings")}}
    if operation == "raster_features":
        from .raster_features import get
        result = get(store, identity["dataset_id"])
        return {**result, "script_id": result["extraction"].get("script_id")}
    if operation in {"dataset", "fetch", "publish"}:
        return store.dataset(identity["dataset_id"])["dataset"]
    if operation == "prepare":
        from .research_data import get
        return get(store, identity["dataset_id"])
    if operation == "script":
        from .research_scripts import load_receipt
        return load_receipt(store, identity["script_id"])
    return store.experiment(identity["experiment_id"])


def get(store, identifier):
    """Verify frozen workflow evidence without fetching or executing anything."""
    receipt = store.workflow(identifier)
    if receipt.get("schema") != SCHEMA:
        raise ValueError("Select a saved generalized research workflow")
    specification = _validate(receipt["specification"])
    if digest(specification) != receipt.get("specification_hash"):
        raise RuntimeError("Workflow specification integrity failure")
    source = store.read_blob(receipt["code_blob_hash"])
    try:
        source_bytes = base64.b64decode(source["source_base64"], validate=True)
    except (ValueError, TypeError, KeyError) as error:
        raise RuntimeError("Workflow code evidence integrity failure") from error
    if hashlib.sha256(source_bytes).hexdigest() != receipt["code_sha256"]:
        raise RuntimeError("Workflow code evidence hash mismatch")
    if not isinstance(receipt.get("steps"), list) or not 1 <= len(receipt["steps"]) <= len(specification["steps"]):
        raise RuntimeError("Workflow step count disagrees with its specification")
    completed = {}
    for index, step in enumerate(receipt["steps"]):
        expected = specification["steps"][index]
        operation = expected.get("operation", "model")
        if step.get("step_id") != expected["id"] or step.get("operation") != operation:
            raise RuntimeError("Workflow step identity disagrees with its specification")
        if "request" not in step:
            if step.get("status") != "failed" or index != len(receipt["steps"]) - 1 or "output" in step:
                raise RuntimeError("Only a final failed step may lack a resolved request")
            break
        request = _resolve({key: value for key, value in expected.items() if key not in {"id", "operation"}}, completed)
        if step.get("request") != request or step.get("request_hash") != digest(request):
            raise RuntimeError("Frozen resolved workflow request integrity failure")
        identity = step.get("output")
        if identity is None:
            if step.get("status") != "failed" or index != len(receipt["steps"]) - 1:
                raise RuntimeError("Only a final failed step may lack an output")
            break
        if digest(identity) != step.get("output_hash"):
            raise RuntimeError("Workflow output identity hash mismatch")
        original = _original_result(store, operation, identity)
        actual = _identity(store, operation, original)
        if actual != identity:
            raise RuntimeError("Frozen workflow output identity changed")
        if step["status"] == "failed":
            if index != len(receipt["steps"]) - 1:
                raise RuntimeError("Workflow contains steps after an unsuccessful operation")
            break
        if step["status"] != "completed":
            raise RuntimeError("Workflow step has an unsupported status")
        completed[step["step_id"]] = original
    if receipt["status"] == "completed":
        if len(completed) != len(specification["steps"]) or receipt.get("failure") is not None:
            raise RuntimeError("Completed workflow has missing or failed steps")
    elif receipt["status"] != "failed" or receipt["steps"][-1].get("status") != "failed" or not isinstance(receipt.get("failure"), dict) or receipt["failure"].get("step_id") != receipt["steps"][-1]["step_id"]:
        raise RuntimeError("Failed workflow acceptance state is inconsistent")
    return receipt


def reproduce(service, identifier):
    receipt = get(service.store, identifier)
    if receipt["code_sha256"] != hashlib.sha256(Path(__file__).read_bytes()).hexdigest():
        raise RuntimeError("Workflow implementation changed; exact reproduction requires the original version")
    checks = []
    for step in receipt["steps"]:
        operation = step["operation"]
        identity = step.get("output")
        if identity is None or step["status"] != "completed":
            checks.append({"step_id": step["step_id"], "operation": operation, "matches": False, "identity_verified": identity is not None, "reason": "Original step failed or produced no output"})
            break
        if operation == "prepare":
            replay = service.reproduce_prepared(identity["dataset_id"])
        elif operation == "document":
            from .document_data import reproduce as reproduce_document
            replay = reproduce_document(service.store, identity["dataset_id"])
        elif operation == "raster_features":
            from .raster_features import reproduce as reproduce_raster
            replay = reproduce_raster(service.store, identity["dataset_id"])
        elif operation == "text_features" and identity["kind"] == "text_preview":
            from .text_features import get_preview
            _, original = get_preview(service.store, identity["dataset_id"])
            produced = service.text_features(step["request"])
            _, actual = get_preview(service.store, produced["preview_id"])
            fields = ("config", "parents", "documents", "candidates", "feature_definitions", "code_sha256")
            replay = {"matches": all(original[key] == actual[key] for key in fields), "preview_id": produced["preview_id"],
                      "comparison": "Actual deterministic extraction over the same frozen text and configuration"}
        elif operation in {"script", "custom_node"}:
            replay = service.reproduce_research_script(identity["script_id"])
            if operation == "custom_node" and replay.get("matches") is True:
                from .custom_nodes import get_result
                actual = get_result(service.store, replay["rerun_id"])
                replay["custom_outputs_match"] = digest(actual["outputs"]) == identity["outputs_hash"]
                replay["matches"] = replay["custom_outputs_match"]
        elif operation == "model":
            replay = service.reproduce(identity["experiment_id"])
        elif operation == "stats":
            from .resampling_nodes import OPERATIONS, reproduce as reproduce_test
            if step["request"].get("op") in OPERATIONS:
                replay = reproduce_test(service, step["request"], _original_result(service.store, operation, identity))
            else:
                replay = {"matches": True, "comparison": "Frozen statistics result identity; this legacy node is not rerun"}
        else:
            replay = {"matches": True, "comparison": "Frozen source/publication snapshot and producer identity; no fetch or publisher rerun"}
        check = {"step_id": step["step_id"], "operation": operation, "matches": replay.get("matches") is True, "identity_verified": True, "reproduction": replay}
        checks.append(check)
        if not check["matches"]:
            break
    matches = receipt["status"] == "completed" and len(checks) == len(receipt["specification"]["steps"]) and all(check["matches"] for check in checks)
    return {"id": identifier, "matches": matches, "original_status": receipt["status"], "workflow_receipt_hash": receipt["receipt_hash"],
            "specification_hash": receipt["specification_hash"], "steps": checks, "provider_requests": 0, "publisher_reruns": 0}
