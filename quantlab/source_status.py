"""Dated provider checks and stored ingestion evidence, without uptime claims.

Explicit validation receipts remain immutable. A later successfully stored
download is a distinct observation; it does not rerun a validation query or
establish complete provider coverage. No request parameters or exception text
are copied into ingestion receipts.
"""
from __future__ import annotations

import ast
from datetime import datetime, timezone
from functools import lru_cache
import hashlib
import json
from pathlib import Path
import re
import uuid
import zipfile

from .store import ROOT, digest, utcnow

_SHA = re.compile(r"[0-9a-f]{64}\Z")
_SUCCESS = "data_ingested"


def instant(value):
    if not isinstance(value, str):
        raise RuntimeError("Source evidence has no timezone-bearing timestamp")
    try:
        result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise RuntimeError("Source evidence has an invalid timestamp") from None
    if result.tzinfo is None:
        raise RuntimeError("Source evidence has no timestamp timezone")
    return result.astimezone(timezone.utc)


def _read_receipt(path, kind=None):
    try:
        receipt = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(receipt, dict) or digest({k: v for k, v in receipt.items() if k != "receipt_hash"}) != receipt.get("receipt_hash"):
            raise ValueError("hash")
        if kind is not None and receipt.get("kind") != kind:
            raise ValueError("kind")
        return receipt
    except (OSError, ValueError, TypeError):
        raise RuntimeError("Source evidence receipt integrity failure") from None


def _write_receipt(store, item):
    receipt = {"id": uuid.uuid4().hex, "kind": "source-ingestion", **item}
    receipt["receipt_hash"] = digest(receipt)
    folder = store.home / "evidence" / receipt["id"]
    folder.mkdir(parents=True, exist_ok=False)
    with (folder / "source-ingestion.json").open("x", encoding="utf-8") as stream:
        stream.write(json.dumps(receipt, indent=2, allow_nan=False) + "\n")
    store.audit("source.ingestion_observed", {key: receipt[key] for key in ("id", "source_id", "status")})
    return receipt


def record_ingestion(store, metadata):
    """Record the completed Service.fetch/validation path, never Store imports."""
    saved = store.dataset(metadata["id"])
    actual = saved["dataset"]
    if digest(actual) != digest(metadata):
        raise RuntimeError("Stored ingestion metadata identity mismatch")
    raw = store.read_blob(actual["raw_hash"])
    records = saved["records"]
    if actual.get("simulated") or actual.get("provenance", {}).get("simulated") or actual.get("provenance", {}).get("synthetic"):
        return None
    request = actual.get("request", {})
    if (raw is None or not isinstance(request, dict) or request.get("method") not in {"GET", "POST"}
            or not isinstance(request.get("url"), str) or not request["url"].startswith("https://")):
        # Imported/mocked records without original transport metadata are not
        # promoted merely because they happen to use a provider source ID.
        return None
    if actual.get("count") != len(records):
        raise RuntimeError("Stored ingestion record count mismatch")
    return _write_receipt(store, {
        "source_id": actual["source_id"], "status": _SUCCESS if records else "ingestion_empty",
        "checked_at": utcnow(), "fetched_at": actual["fetched_at"],
        "dataset_id": actual["id"], "count": len(records),
        "raw_hash": actual["raw_hash"], "records_hash": actual["records_hash"],
        "metadata_hash": digest(actual), "request_hash": digest(actual.get("request", {})),
        "provenance_hash": digest(actual.get("provenance", {})),
        "basis": "completed_stored_ingestion", "provider_outage_established": False,
        "reason": "This source request produced stored observations." if records else "The ingestion returned a schema-accepted empty dataset; no observations are claimed.",
        "scope": "Successful storage is distinct from an explicit provider validation query, current uptime and complete coverage.",
    })


def record_attempt_failure(store, source_id, exception):
    return _write_receipt(store, {
        "source_id": source_id, "status": "ingestion_attempt_failed", "checked_at": utcnow(),
        "failure_type": type(exception).__name__, "basis": "ingestion_attempt",
        "provider_outage_established": False,
        "reason": "An ingestion attempt failed. This may be a request, setup, access or storage failure; it does not establish a provider outage.",
    })


def persist_verified_retained_ingestion(store, dataset_id):
    """Explicitly retain an offline proof; summary reads never write receipts.

    The original provider-observation time is preserved. ``verified_at`` dates
    this offline verification, and is never presented as a fresh network check.
    Archiving the exact verified adapter makes the proof portable with the
    private state even when old release ZIPs are absent from a new install.
    """
    for path in (store.home / "evidence").glob("*/source-ingestion.json"):
        existing = _read_receipt(path, "source-ingestion")
        if existing.get("dataset_id") == dataset_id and existing.get("basis") == "verified_retained_ingestion":
            return _verify_ingestion(store, existing)
    metadata = store.dataset(dataset_id)["dataset"]
    verified = _legacy_alpha(store, metadata)
    if verified is None:
        raise ValueError("No independently verified retained ingestion is available for this dataset")
    artifact = _adapter_artifact("connectors.py", verified["proof"]["adapter_sha256"])
    payload = artifact[0]
    proof = {**verified["proof"], "adapter_blob_hash": store.blob(payload.decode("utf-8")),
             "normalizer_ast_sha256": hashlib.sha256(_normalizer_ast(payload).encode("utf-8")).hexdigest(),
             "verification_policy": "retained-alpha-daily-v1"}
    return _write_receipt(store, {**verified, "proof": proof, "verified_at": utcnow(),
                                "metadata_hash": digest(metadata),
                                "request_hash": digest(metadata.get("request", {})),
                                "provenance_hash": digest(metadata.get("provenance", {}))})


def _verify_retained_proof(store, receipt, metadata):
    proof = receipt.get("proof", {})
    provenance = metadata.get("provenance", {})
    if (receipt.get("source_id") != "alpha_vantage" or proof.get("verification_policy") != "retained-alpha-daily-v1"
            or receipt.get("checked_at") != metadata["fetched_at"]
            or proof.get("adapter_sha256") != provenance.get("normalizer_sha256")
            or provenance.get("module_hashes") != {"connectors.py": proof.get("adapter_sha256")}
            or proof.get("original_response_reproduces_records") is not True
            or proof.get("normalizer_contract_unchanged") is not True
            or proof.get("request_hash") != receipt.get("request_hash")
            or proof.get("provenance_hash") != receipt.get("provenance_hash")):
        raise RuntimeError("Retained ingestion proof identity mismatch")
    instant(receipt.get("verified_at"))
    payload = store.read_blob(proof.get("adapter_blob_hash", ""))
    if (not isinstance(payload, str) or hashlib.sha256(payload.encode("utf-8")).hexdigest() != proof["adapter_sha256"]
            or hashlib.sha256(_normalizer_ast(payload).encode("utf-8")).hexdigest() != proof.get("normalizer_ast_sha256")):
        raise RuntimeError("Retained ingestion adapter proof integrity failure")


def _verify_ingestion(store, receipt):
    instant(receipt.get("checked_at"))
    if receipt.get("status") == "ingestion_attempt_failed":
        return receipt
    if receipt.get("status") not in {_SUCCESS, "ingestion_empty"}:
        raise RuntimeError("Unsupported stored ingestion evidence status")
    saved = store.dataset(receipt["dataset_id"])
    metadata = saved["dataset"]
    store.read_blob(metadata["raw_hash"])
    expected = {"source_id": metadata["source_id"], "count": len(saved["records"]), "fetched_at": metadata["fetched_at"],
                "raw_hash": metadata["raw_hash"], "records_hash": metadata["records_hash"],
                "metadata_hash": digest(metadata), "request_hash": digest(metadata.get("request", {})),
                "provenance_hash": digest(metadata.get("provenance", {}))}
    if any(receipt.get(key) != value for key, value in expected.items()) or metadata.get("simulated"):
        raise RuntimeError("Stored ingestion evidence identity mismatch")
    if (receipt["status"] == _SUCCESS) != bool(saved["records"]):
        raise RuntimeError("Stored ingestion evidence observation count conflicts")
    if receipt.get("basis") == "verified_retained_ingestion":
        _verify_retained_proof(store, receipt, metadata)
    return receipt


@lru_cache(maxsize=64)
def _adapter_artifact(module, sha):
    if module != "connectors.py" or not isinstance(sha, str) or not _SHA.fullmatch(sha):
        return None
    path = ROOT / "quantlab" / module
    current = path.read_bytes()
    if hashlib.sha256(current).hexdigest() == sha:
        return current, "current_adapter"
    # Retained releases are immutable software artifacts. Read only the exact
    # adapter and manifest entry; never execute code taken from a data snapshot.
    for release in sorted((ROOT / "releases").glob("QuantLab2-*.zip"), reverse=True):
        try:
            with zipfile.ZipFile(release) as archive:
                manifest = json.loads(archive.read("QuantLab2/MANIFEST.sha256.json"))
                if manifest.get("quantlab/" + module) != sha:
                    continue
                payload = archive.read("QuantLab2/quantlab/" + module)
                if hashlib.sha256(payload).hexdigest() == sha:
                    return payload, "retained_release_adapter"
        except (OSError, KeyError, ValueError, zipfile.BadZipFile):
            continue
    return None


def _normalizer_ast(payload):
    tree = ast.parse(payload)
    node = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "_normalize")
    return ast.dump(node, include_attributes=False)


def _strict_pairs(values):
    result = {}
    for key, value in values:
        if key in result:
            raise ValueError("Duplicate original response key")
        result[key] = value
    return result


def _legacy_alpha(store, metadata):
    """Reconcile the specific pre-receipt Alpha path using independent artifacts.

    This intentionally does not bless arbitrary historical Store.save_dataset
    calls. The original complete response must reproduce the original records
    under the same retained normalization contract and source-bound request.
    """
    try:
        if metadata.get("source_id") != "alpha_vantage" or metadata.get("simulated") or not metadata.get("count"):
            return None
        provenance = metadata.get("provenance", {})
        if provenance.get("synthetic") or provenance.get("simulated") or provenance.get("validation_only"):
            return None
        if not all(provenance.get("entitlement_at_ingestion", {}).get(key) is True for key in ("personal_use", "storage", "display")):
            return None
        hashes = provenance.get("module_hashes", {})
        sha = provenance.get("normalizer_sha256")
        if hashes != {"connectors.py": sha}:
            return None
        artifact = _adapter_artifact("connectors.py", sha)
        if artifact is None or _normalizer_ast(artifact[0]) != _normalizer_ast((ROOT / "quantlab/connectors.py").read_bytes()):
            return None
        request = metadata.get("request", {})
        query = request.get("params", {})
        if (request.get("url") != "https://www.alphavantage.co/query" or request.get("method") != "GET"
                or request.get("body") is not None or not isinstance(query, dict)
                or set(query) != {"function", "symbol", "outputsize", "apikey"}
                or query.get("function") != "TIME_SERIES_DAILY" or query.get("outputsize") not in {"compact", "full"}
                or query.get("apikey") != "[REDACTED]" or not isinstance(query.get("symbol"), str)):
            return None
        raw = store.read_blob(metadata["raw_hash"])
        if not isinstance(raw, str):
            return None
        body = json.loads(raw.lstrip("\ufeff"), object_pairs_hook=_strict_pairs,
                          parse_constant=lambda value: (_ for _ in ()).throw(ValueError("Nonfinite JSON")))
        if not isinstance(body, dict) or body.get("Meta Data", {}).get("2. Symbol") != query["symbol"]:
            return None
        from .connectors import _normalize
        normalized, _ = _normalize("alpha_vantage", body, query)
        for row in normalized:
            row.setdefault("event_time", None)
            row.setdefault("available_at", None)
            row.update(retrieved_at=metadata["fetched_at"], source_id="alpha_vantage")
        saved = store.dataset(metadata["id"])
        if not normalized or metadata["count"] != len(normalized) or digest(normalized) != metadata["records_hash"] or normalized != saved["records"]:
            return None
        instant(metadata["fetched_at"])
        return {"source_id": "alpha_vantage", "status": _SUCCESS, "checked_at": metadata["fetched_at"],
                "fetched_at": metadata["fetched_at"], "dataset_id": metadata["id"], "count": len(normalized),
                "raw_hash": metadata["raw_hash"], "records_hash": metadata["records_hash"],
                "basis": "verified_retained_ingestion", "provider_outage_established": False,
                "proof": {"adapter_sha256": sha, "adapter_artifact": artifact[1],
                          "normalizer_contract_unchanged": True, "original_response_reproduces_records": True,
                          "request_hash": digest(request), "provenance_hash": digest(provenance)},
                "reason": "A later retained source-bound download was verified offline; no new provider request or validation query was performed.",
                "scope": "Dated stored ingestion only; current availability and complete coverage are not established."}
    except (KeyError, TypeError, ValueError, RuntimeError, StopIteration, SyntaxError):
        return None


def sources(store):
    checks, ingestions = {}, {}
    for path in (store.home / "evidence").glob("*/live-sources.json"):
        receipt = _read_receipt(path)
        for row in receipt["sources"]:
            when = instant(row.get("checked_at"))
            source_id = row["source_id"]
            if source_id not in checks or when > instant(checks[source_id]["checked_at"]):
                checks[source_id] = {**row, "validation_id": receipt["id"]}
    for path in (store.home / "evidence").glob("*/source-ingestion.json"):
        row = _verify_ingestion(store, _read_receipt(path, "source-ingestion"))
        ingestions.setdefault(row["source_id"], []).append(row)
    # Reconcile only the evidenced older Alpha path, newest candidates first.
    latest_alpha = []
    for metadata in store.datasets():
        if metadata.get("source_id") != "alpha_vantage":
            continue
        try:
            when = instant(metadata.get("fetched_at"))
        except RuntimeError:
            # A direct import with an unproven date supplies no transport
            # evidence and must not invalidate unrelated provider receipts.
            continue
        latest_alpha.append((when, metadata))
    for when, metadata in sorted(latest_alpha, key=lambda pair: pair[0], reverse=True):
        known = [instant(row["checked_at"]) for row in ingestions.get("alpha_vantage", []) if row["status"] == _SUCCESS]
        if known and when <= max(known):
            break
        legacy = _legacy_alpha(store, metadata)
        if legacy is not None:
            ingestions.setdefault("alpha_vantage", []).append(legacy)
            break
    result = []
    for source_id in sorted(set(checks) | set(ingestions)):
        check = checks.get(source_id)
        observed = sorted(ingestions.get(source_id, []), key=lambda r: instant(r["checked_at"]))
        latest = observed[-1] if observed else None
        successes = [row for row in observed if row["status"] == _SUCCESS]
        use_ingestion = latest is not None and (check is None or instant(latest["checked_at"]) > instant(check["checked_at"]))
        selected = dict(latest if use_ingestion else check)
        selected["last_explicit_check"] = check
        selected["latest_ingestion"] = latest
        selected["latest_successful_ingestion"] = successes[-1] if successes else None
        selected["explicit_check_superseded"] = bool(check and use_ingestion)
        if not use_ingestion:
            selected["basis"] = "explicit_provider_check"
        if source_id == "ibkr_gateway" and store.setting("ibkr_enabled", True) is False:
            selected.update(status="disabled", enabled=False, basis="disabled_by_user")
        result.append(selected)
    return result
