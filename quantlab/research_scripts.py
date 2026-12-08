"""Retained research code, selected inputs and immutable output artifacts."""
import base64
import csv
from datetime import datetime
import hashlib
import io
import json
import math
from pathlib import Path
import re

from .store import canonical, digest, utcnow

MAX_CODE = 1024 * 1024
MAX_INPUT = 1024 * 1024
MAX_ARTIFACT = 64 * 1024 * 1024
MAX_TABLE = 16 * 1024 * 1024


def _id(value):
    if not isinstance(value, str) or not re.fullmatch(r"[a-f0-9]{32}", value):
        raise ValueError("Select an exact saved identifier")
    return value


def _request(body):
    allowed = {"name", "language", "code", "inputs", "dataset_ids", "asset_selections", "timeout_seconds", "parent_script_id"}
    if not isinstance(body, dict) or set(body) - allowed:
        raise ValueError("Unsupported research-script request fields")
    code = body.get("code")
    if not isinstance(code, str) or not 1 <= len(code.encode("utf-8")) <= MAX_CODE or "\x00" in code:
        raise ValueError("Research code must contain 1 byte to 1 MiB of UTF-8 text")
    language = body.get("language", "python")
    if language not in {"python", "cpp", "sql"}:
        raise ValueError("Research language must be python, cpp or sql")
    inputs = body.get("inputs")
    if len(canonical(inputs)) > MAX_INPUT:
        raise ValueError("Research input parameters exceed 1 MiB")
    timeout = body.get("timeout_seconds", 30)
    if type(timeout) is not int or not 1 <= timeout <= 300:
        raise ValueError("Research timeout must be an integer from 1 to 300 seconds")
    name = body.get("name", "Research code")
    if not isinstance(name, str) or not name.strip() or len(name) > 300:
        raise ValueError("Research code name must contain 1 to 300 characters")
    identifiers = body.get("dataset_ids", [])
    if not isinstance(identifiers, list) or len(identifiers) > 32 or len(set(map(str, identifiers))) != len(identifiers):
        raise ValueError("Select at most 32 distinct saved datasets")
    for identifier in identifiers:
        _id(identifier)
    assets = body.get("asset_selections", [])
    if not isinstance(assets, list) or len(assets) > 32:
        raise ValueError("Select at most 32 retained file assets")
    for asset in assets:
        if not isinstance(asset, dict) or set(asset) - {"dataset_id", "name"} or asset.get("dataset_id") not in identifiers:
            raise ValueError("Assets must identify a selected dataset and optional filename")
        if "name" in asset and (not isinstance(asset["name"], str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,119}", asset["name"])):
            raise ValueError("Asset names must be simple filenames")
        if "name" in asset and (asset["name"].endswith(".") or re.fullmatch(r"(?:CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\..*)?", asset["name"], re.I)):
            raise ValueError("Asset names must be portable filenames")
    if len({item["dataset_id"] for item in assets}) != len(assets):
        raise ValueError("Select each retained image asset once")
    result = {"name": name.strip(), "language": language, "script": code, "inputs": inputs,
              "dataset_ids": identifiers, "asset_selections": assets, "timeout_seconds": timeout}
    if body.get("parent_script_id") is not None:
        result["parent_script_id"] = _id(body["parent_script_id"])
    return result


def _inputs(store, source, *, retain_data):
    identities, datasets, assets = [], [], []
    selected = {item["dataset_id"]: item for item in source["asset_selections"]}
    total = 0
    for identifier in source["dataset_ids"]:
        snapshot = store.dataset(identifier)
        metadata, records = snapshot["dataset"], snapshot["records"]
        raw = store.read_blob(metadata["raw_hash"])
        identity = {key: metadata[key] for key in ("id", "source_id", "name", "raw_hash", "records_hash")}
        identity["simulated"] = metadata.get("simulated", False)
        identity["metadata_hash"] = digest(metadata)
        identities.append(identity)
        total += len(canonical(raw)) + len(canonical(records))
        if total > 512 * 1024 * 1024:
            raise ValueError("Selected research data exceeds 512 MiB")
        if retain_data:
            datasets.append({**{key: identity[key] for key in ("id", "raw_hash", "records_hash")}, "raw": raw, "records": records})
        if identifier not in selected:
            continue
        if metadata["source_id"] in {"research_file", "public_file"}:
            from .research_files import get, SUFFIXES
            info, data = get(store, identifier)
            total += len(data)
            if total > 512 * 1024 * 1024:
                raise ValueError("Selected research data and assets exceed 512 MiB")
            assets.append({"name": selected[identifier].get("name", identifier + SUFFIXES[info["format"]]), "data": data,
                           "media_type": info["media_type"], "sha256": info["sha256"], "dataset_id": identifier})
            continue
        if metadata["source_id"] in {"sec_archive", "issuer_ir"} and isinstance(raw, dict) and raw.get("schema") == "quantlab2.document.v1":
            from .document_data import asset
            info, data = asset(store, identifier)
            total += len(data)
            if total > 512 * 1024 * 1024:
                raise ValueError("Selected research data and assets exceed 512 MiB")
            suffix = ".pdf" if info["media_type"] == "application/pdf" else ".html" if info["media_type"] == "text/html" else ".txt"
            assets.append({"name": selected[identifier].get("name", identifier + suffix), "data": data,
                           "media_type": info["media_type"], "sha256": info["sha256"], "dataset_id": identifier})
            continue
        decoded = raw
        for _ in range(2):
            if not isinstance(decoded, str):
                break
            try:
                decoded = json.loads(decoded)
            except (ValueError, RecursionError):
                break
        encoded = decoded.get("image_base64") if isinstance(decoded, dict) else None
        if not isinstance(encoded, str) or len(encoded) > 90 * 1024 * 1024:
            raise ValueError("Selected dataset has no bounded retained image asset")
        try:
            data = base64.b64decode(encoded, validate=True)
        except (ValueError, TypeError):
            raise ValueError("Selected retained asset has invalid base64") from None
        media, suffix = (("image/png", ".png") if data[:8] == b"\x89PNG\r\n\x1a\n" else
                         ("image/jpeg", ".jpg") if data[:3] == b"\xff\xd8\xff" else
                         ("image/tiff", ".tif") if data[:4] in {b"II*\0", b"MM\0*", b"II+\0", b"MM\0+"} else (None, None))
        if media is None or len(data) > MAX_ARTIFACT:
            raise ValueError("Retained input asset must be a PNG, JPEG or TIFF up to 64 MiB")
        sha = hashlib.sha256(data).hexdigest()
        expected = {row["image_sha256"] for row in records if isinstance(row.get("image_sha256"), str)}
        if expected and sha not in expected:
            raise RuntimeError("Retained image identity differs from its source observations")
        total += len(data)
        if total > 512 * 1024 * 1024:
            raise ValueError("Selected research data and assets exceed 512 MiB")
        assets.append({"name": selected[identifier].get("name", identifier + suffix), "data": data,
                       "media_type": media, "sha256": sha, "dataset_id": identifier})
    if len({item["name"].casefold() for item in assets}) != len(assets):
        raise ValueError("Selected asset filenames must be distinct")
    return identities, datasets, assets


def _base(source, identities):
    return {"kind": "research_script", "name": source["name"], "language": source["language"],
            "script_sha256": hashlib.sha256(source["script"].encode()).hexdigest(),
            "input_sha256": hashlib.sha256(canonical(source["inputs"])).hexdigest(),
            "datasets": identities, "timeout_seconds": source["timeout_seconds"],
            **({"parent_script_id": source["parent_script_id"]} if "parent_script_id" in source else {})}


def _output_identities(outputs):
    return [{key: item.get(key, len(item["data"]) if key == "bytes" and "data" in item else "file" if key == "kind" else None)
             for key in ("name", "media_type", "sha256", "bytes", "kind", "schema")}
            for item in outputs]


def _runtime_binding(runtime, source, identities, assets, outputs):
    """Check the exact staged-data contract without writing staging files."""
    if runtime.get("schema") == "quantlab2.research-run.v1":
        required = {"schema", "language", "timeout_seconds", "policy", "status", "stdout", "stderr", "exit_code", "artifacts", "metrics",
                    "cleanup_complete", "runtime_sha256", "image_id", "recipe", "input_manifest", "input_hashes", "code_sha256", "elapsed_seconds", "receipt_hash"}
        if not required <= set(runtime) or not isinstance(runtime["artifacts"], list):
            raise RuntimeError("Research runtime evidence integrity failure: required fields are missing")
    if "artifacts" in runtime and canonical(_output_identities(runtime["artifacts"])) != canonical(_output_identities(outputs)):
        raise RuntimeError("Research runtime artifact binding integrity failure")
    if runtime.get("schema") is not None and runtime.get("schema") != "quantlab2.research-run.v1":
        raise RuntimeError("Unsupported retained research runtime schema")
    # Early QA receipts predate the full runtime input manifest. Production
    # research-run.v1 evidence always contains and verifies the complete binding.
    if runtime.get("schema") is None and not ({"input_manifest", "input_hashes", "code_sha256"} & set(runtime)):
        return
    try:
        extension = {"python": "py", "cpp": "cpp", "sql": "sql"}[source["language"]]
        recipe = runtime["recipe"]
        if not re.fullmatch(r"sha256:[0-9a-f]{64}", runtime["image_id"]) or not re.fullmatch(r"[0-9a-f]{64}", runtime["runtime_sha256"]):
            raise ValueError("runtime identity")
        if digest(recipe["files"]) != recipe["sha256"]:
            raise ValueError("recipe hash")
        runner_hash = recipe["files"]["sql_runner.py"]
        if not isinstance(runner_hash, str) or not re.fullmatch(r"[0-9a-f]{64}", runner_hash):
            raise ValueError("runner hash")
        manifest = {"schema": "quantlab2.research-input.v1", "parameters_path": "/data/input.json", "datasets": [], "assets": []}
        hashes = {"input.json": digest({} if source["inputs"] is None else source["inputs"]),
                  "script." + extension: hashlib.sha256(source["script"].encode()).hexdigest(), "sql_runner.py": runner_hash}
        for index, parent in enumerate(identities):
            entry = {"id": parent["id"], "sql_table": "dataset_" + str(index + 1)}
            for field in ("records", "raw"):
                name = "datasets/" + parent["id"] + "/" + field + ".json"
                entry[field + "_path"] = "/data/" + name
                entry[field + "_hash"] = parent[field + "_hash"]
                hashes[name] = parent[field + "_hash"]
            manifest["datasets"].append(entry)
        for asset in assets:
            name = "assets/" + asset["name"]
            manifest["assets"].append({"name": asset["name"], "path": "/data/" + name, "media_type": asset["media_type"],
                                       "sha256": asset["sha256"], "dataset_id": asset["dataset_id"], "bytes": len(asset["data"])})
            hashes[name] = asset["sha256"]
        hashes["manifest.json"] = digest(manifest)
        expected = {"language": source["language"], "timeout_seconds": source["timeout_seconds"],
                    "code_sha256": hashes["script." + extension], "input_manifest": manifest, "input_hashes": hashes}
        if any(key not in runtime for key in expected) or canonical({key: runtime[key] for key in expected}) != canonical(expected):
            raise ValueError("input binding")
    except (KeyError, TypeError, ValueError, OverflowError, RecursionError) as error:
        raise RuntimeError("Research runtime input binding integrity failure") from error


def save(store, body):
    source = _request(body)
    parent = load_receipt(store, source["parent_script_id"]) if "parent_script_id" in source else None
    identities, _, _ = _inputs(store, source, retain_data=False)
    receipt = {**_base(source, identities), "status": "draft", "stdout": "", "stderr": "", "artifacts": [],
               "source_blob_hash": store.blob(source)}
    if parent:
        receipt["parent_receipt_hash"] = parent["receipt_hash"]
    return store.save_script(receipt)


def run(store, body, *, _runtime=None, _runtime_home=None):
    source = _request(body)
    parent = load_receipt(store, source["parent_script_id"]) if "parent_script_id" in source else None
    identities, datasets, assets = _inputs(store, source, retain_data=True)
    from . import research_runtime
    runtime = research_runtime if _runtime is None else _runtime
    result = runtime.run_script(source["script"], language=source["language"], inputs=source["inputs"], datasets=datasets,
                               assets=assets, timeout_seconds=source["timeout_seconds"], runtime_home=store.home if _runtime_home is None else _runtime_home)
    runtime_receipt = result["receipt"]
    if digest({key: value for key, value in runtime_receipt.items() if key != "receipt_hash"}) != runtime_receipt.get("receipt_hash"):
        raise RuntimeError("Research runtime receipt integrity failure")
    _runtime_binding(runtime_receipt, source, identities, assets, result["artifacts"])
    if _runtime is None and runtime_receipt.get("schema") == "quantlab2.research-run.v1" and runtime_receipt.get("status") == "succeeded":
        from .runtime_archive import capture
        capture(store, runtime_receipt)
    receipt = {**result["receipt"], **_base(source, identities), "kind": "research_script",
               "source_blob_hash": store.blob(source), "artifacts": []}
    if "receipt_hash" in receipt:
        receipt["runtime_receipt_hash"] = receipt.pop("receipt_hash")
    receipt["runtime_receipt_blob_hash"] = store.blob(runtime_receipt)
    if parent:
        receipt["parent_receipt_hash"] = parent["receipt_hash"]
    import uuid
    total = 0
    for output in result["artifacts"]:
        data = output["data"]
        if not isinstance(data, bytes) or hashlib.sha256(data).hexdigest() != output["sha256"]:
            raise RuntimeError("Research output hash verification failed")
        total += len(data)
        if total > MAX_ARTIFACT or len(receipt["artifacts"]) >= 128:
            raise ValueError("Research output exceeds its artifact limit")
        payload = {"data_base64": base64.b64encode(data).decode("ascii"), "sha256": output["sha256"],
                   "media_type": output["media_type"], "bytes": len(data)}
        artifact = {"id": uuid.uuid4().hex, "name": output["name"], "media_type": output["media_type"],
                    "bytes": len(data), "sha256": output["sha256"], "kind": output.get("kind", "file"),
                    "blob_hash": store.blob(payload)}
        if "schema" in output:
            artifact["schema"] = output["schema"]
        receipt["artifacts"].append(artifact)
    return store.save_script(receipt)


def load_receipt(store, identifier, _ancestors=None):
    _id(identifier)
    ancestors = set() if _ancestors is None else set(_ancestors)
    if identifier in ancestors or len(ancestors) >= 100:
        raise RuntimeError("Research script ancestry is cyclic or exceeds 100 revisions")
    ancestors.add(identifier)
    with store.connect() as db:
        row = db.execute("SELECT receipt FROM scripts WHERE id=?", (identifier,)).fetchone()
    if row is None:
        raise KeyError("Research script not found")
    receipt = json.loads(row[0])
    if receipt.get("id") != identifier or digest({k: v for k, v in receipt.items() if k != "receipt_hash"}) != receipt.get("receipt_hash"):
        raise RuntimeError("Research script receipt integrity failure")
    source = store.read_blob(receipt["source_blob_hash"])
    if hashlib.sha256(source["script"].encode()).hexdigest() != receipt["script_sha256"] or hashlib.sha256(canonical(source.get("inputs"))).hexdigest() != receipt["input_sha256"]:
        raise RuntimeError("Research script code/input integrity failure")
    if [parent["id"] for parent in receipt.get("datasets", [])] != source.get("dataset_ids", []):
        raise RuntimeError("Research script dataset selection integrity failure")
    for field in ("name", "language", "timeout_seconds", "parent_script_id"):
        if receipt.get(field) != source.get(field):
            raise RuntimeError("Research script source metadata integrity failure")
    identities, _, assets = _inputs(store, source, retain_data=False)
    for parent, current in zip(receipt.get("datasets", []), identities):
        if (any(current[k] != parent[k] for k in ("raw_hash", "records_hash"))
                or (parent.get("metadata_hash") and current["metadata_hash"] != parent["metadata_hash"])):
            raise RuntimeError("Research script parent snapshot integrity failure")
    if (receipt.get("runtime_receipt_hash") or receipt.get("schema") == "quantlab2.research-run.v1") and not receipt.get("runtime_receipt_blob_hash"):
        raise RuntimeError("Retained research runtime receipt is missing")
    if receipt.get("runtime_receipt_blob_hash"):
        runtime = store.read_blob(receipt["runtime_receipt_blob_hash"])
        if (runtime.get("receipt_hash") != receipt.get("runtime_receipt_hash")
                or digest({key: value for key, value in runtime.items() if key != "receipt_hash"}) != runtime.get("receipt_hash")):
            raise RuntimeError("Retained research runtime receipt integrity failure")
        fields = {key for key in runtime if key not in {"receipt_hash", "artifacts"}}
        if not fields <= set(receipt) or canonical({key: receipt[key] for key in fields}) != canonical({key: runtime[key] for key in fields}):
            raise RuntimeError("Research runtime and script receipt binding integrity failure")
        _runtime_binding(runtime, source, identities, assets, receipt.get("artifacts", []))
    if receipt.get("parent_script_id"):
        parent = load_receipt(store, receipt["parent_script_id"], ancestors)
        if parent["receipt_hash"] != receipt.get("parent_receipt_hash"):
            raise RuntimeError("Research script parent receipt integrity failure")
    return receipt


def get(store, identifier):
    receipt = load_receipt(store, identifier)
    source = store.read_blob(receipt["source_blob_hash"])
    result = dict(receipt, code=source["script"], inputs=source.get("inputs"), dataset_ids=source.get("dataset_ids", []),
                  asset_selections=source.get("asset_selections", []))
    result["artifacts"] = [{**item, "download_url": "/api/research/artifacts/" + identifier + "/" + item["id"]} for item in receipt.get("artifacts", [])]
    return result


def artifact(store, script_id, artifact_id):
    receipt = load_receipt(store, script_id)
    _id(artifact_id)
    item = next((a for a in receipt.get("artifacts", []) if a["id"] == artifact_id), None)
    if item is None:
        raise KeyError("Research artifact not found")
    return item, _artifact_data(store, item)


def _artifact_data(store, item):
    payload = store.read_blob(item["blob_hash"])
    try:
        data = base64.b64decode(payload["data_base64"], validate=True)
    except (ValueError, TypeError, KeyError):
        raise RuntimeError("Research artifact encoding integrity failure") from None
    if len(data) != item["bytes"] or payload.get("bytes") != item["bytes"] or hashlib.sha256(data).hexdigest() != item["sha256"] or payload["sha256"] != item["sha256"] or payload["media_type"] != item["media_type"]:
        raise RuntimeError("Research artifact content integrity failure")
    return data


def list_scripts(store):
    fields = ("id", "name", "language", "status", "created_at", "receipt_hash", "script_sha256", "datasets", "metrics", "artifacts")
    return [{key: receipt[key] for key in fields if key in receipt}
            for receipt in store.scripts() if receipt.get("kind") == "research_script"]


def reproduce(store, identifier):
    original = load_receipt(store, identifier)
    if original.get("kind") != "research_script" or original.get("status") != "succeeded":
        raise ValueError("Select a successful research run to reproduce")
    for item in original.get("artifacts", []):
        _artifact_data(store, item)
    from . import research_runtime
    current = research_runtime.status(runtime_home=store.home)
    runtime = None
    runtime_home = None
    if (not current.get("ready") or current.get("image_id") != original.get("image_id") or current.get("recipe") != original.get("recipe")
            or hashlib.sha256(Path(research_runtime.__file__).read_bytes()).hexdigest() != original.get("runtime_sha256")):
        from .runtime_archive import instance
        runtime, runtime_home = instance(store, original)
        identity = runtime._identity(runtime_home)
        if identity["image_id"] != original["image_id"] or identity["recipe"] != original["recipe"]:
            raise RuntimeError("Retained research image or recipe does not match the original run")
    source = store.read_blob(original["source_blob_hash"])
    rerun = run(store, {**{key: value for key, value in source.items() if key != "script"},
                        "code": source["script"], "parent_script_id": original["id"]}, _runtime=runtime, _runtime_home=runtime_home)
    def outputs(receipt):
        return [{key: item.get(key) for key in ("name", "media_type", "sha256", "kind", "schema")}
                for item in receipt.get("artifacts", [])]
    outputs_match = outputs(original) == outputs(rerun)
    metrics_match = original.get("metrics", {}) == rerun.get("metrics", {})
    logs_match = all(original.get(key, "") == rerun.get(key, "") for key in ("stdout", "stderr"))
    return {"id": identifier, "rerun_id": rerun["id"], "matches": rerun["status"] == "succeeded" and outputs_match and metrics_match and logs_match,
            "outputs_match": outputs_match, "metrics_match": metrics_match, "logs_match": logs_match,
            "rerun_status": rerun["status"], "receipt": rerun}


def publish(store, body):
    if not isinstance(body, dict) or set(body) - {"script_id", "artifact_id", "name", "availability_policy", "column_types"}:
        raise ValueError("Publish using script_id, artifact_id and optional name, availability_policy and CSV column_types")
    if "name" in body and (not isinstance(body["name"], str) or not body["name"].strip() or len(body["name"]) > 300):
        raise ValueError("Published dataset name must contain 1 to 300 characters")
    script = load_receipt(store, body.get("script_id"))
    if script.get("status") != "succeeded":
        raise ValueError("Only successful research runs can publish output datasets")
    item, data = artifact(store, script["id"], body.get("artifact_id"))
    policy = body.get("availability_policy", "unknown")
    if policy not in {"unknown", "user_asserted"}:
        raise ValueError("Availability policy must be unknown or user_asserted")
    media = item["media_type"].split(";", 1)[0]
    column_types = body.get("column_types", {})
    if not isinstance(column_types, dict) or len(column_types) > 1024 or any(not isinstance(k, str) or v not in {"string", "number", "integer", "boolean"} for k, v in column_types.items()):
        raise ValueError("CSV column_types maps column names to string, number, integer or boolean")
    if column_types and media not in {"text/csv", "application/csv"}:
        raise ValueError("column_types applies only to CSV outputs; JSON already retains scalar types")
    now = utcnow()
    if media in {"image/png", "image/jpeg", "image/tiff"}:
        raw = {"image_base64": base64.b64encode(data).decode(), "mime_type": media}
        records = [{"record_type": "research_image", "image_sha256": item["sha256"], "media_type": media,
                    "bytes": len(data), "event_time": None, "available_at": None, "retrieved_at": now, "known_from": now}]
    else:
        if len(data) > MAX_TABLE:
            raise ValueError("Published JSON/CSV tables must be at most 16 MiB; larger artifacts remain downloadable")
        try:
            text = data.decode("utf-8-sig")
        except UnicodeError:
            raise ValueError("Publish supports UTF-8 JSON/CSV tables and retained PNG/JPEG/TIFF images") from None
        if media in {"application/json", "application/geo+json"}:
            try:
                raw = json.loads(text)
            except (ValueError, RecursionError):
                raise ValueError("Published JSON must be a valid bounded table") from None
            records = raw.get("records") if isinstance(raw, dict) else raw
        elif media in {"text/csv", "application/csv"}:
            raw = text
            reader = csv.DictReader(io.StringIO(text), strict=True)
            names = reader.fieldnames or []
            if not names or len(names) != len(set(names)) or any(not name for name in names):
                raise ValueError("Research CSV headers must be distinct and nonempty")
            if set(column_types) - set(names):
                raise ValueError("CSV column_types names a missing column")
            records = []
            try:
                for row in reader:
                    records.append(row)
                    if len(records) > 200000:
                        raise ValueError("Published research tables exceed 200,000 rows")
            except csv.Error:
                raise ValueError("Research CSV could not be parsed") from None
            if any(None in row or None in row.values() for row in records):
                raise ValueError("Research CSV row width does not match its header")
            for row in records:
                for key, kind in column_types.items():
                    value = row[key]
                    if kind == "string":
                        continue
                    if value == "":
                        row[key] = None
                        continue
                    try:
                        if kind == "number":
                            converted = float(value)
                            if not math.isfinite(converted):
                                raise ValueError()
                        elif kind == "integer":
                            if not re.fullmatch(r"[+-]?[0-9]{1,19}", value):
                                raise ValueError()
                            converted = int(value)
                            if not -(2**63) <= converted < 2**63:
                                raise ValueError()
                        else:
                            if value not in {"true", "false"}:
                                raise ValueError()
                            converted = value == "true"
                    except (ValueError, OverflowError):
                        raise ValueError("CSV column " + key + " contains an invalid " + kind + " value") from None
                    row[key] = converted
        else:
            raise ValueError("Publish supports JSON/CSV tables and PNG/JPEG/TIFF images; other formats remain downloadable artifacts")
        if not isinstance(records, list) or not 1 <= len(records) <= 200000 or any(not isinstance(row, dict) for row in records):
            raise ValueError("Published research tables require 1 to 200,000 object rows")
        copied = []
        for row in records:
            available = row.get("available_at") if policy == "user_asserted" else None
            if available == "":
                available = None
            if available is not None:
                if not isinstance(available, str):
                    raise ValueError("Asserted availability timestamps must be timezone-bearing ISO text")
                clock = datetime.fromisoformat(available.replace("Z", "+00:00"))
                if clock.tzinfo is None:
                    raise ValueError("Asserted availability timestamps must include a timezone")
            copied.append({**row, "event_time": row.get("event_time"), "available_at": available,
                           "retrieved_at": now, "known_from": now, "source_id": "research_script"})
        records = copied
    result = store.save_dataset({"source_id": "research_script", "fetched_at": now, "records": records, "raw": raw,
        "simulated": any(parent.get("simulated", False) for parent in script.get("datasets", [])),
        "warnings": ["User-authored code output; correctness and causal validity are not certified by successful execution.",
                     "Publication availability is unknown." if policy == "unknown" else "Output publication timestamps are user assertions, not provider-verified."],
        "provenance": {"producer_script_id": script["id"], "producer_receipt_hash": script["receipt_hash"],
                       "artifact_id": item["id"], "artifact_sha256": item["sha256"], "parents": script.get("datasets", []),
                       "availability_policy": policy, "column_types": column_types, "source_code_sha256": script["script_sha256"]}}, body.get("name", item["name"]))
    return result
