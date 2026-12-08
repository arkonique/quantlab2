"""Versioned local research manifests and explicitly curated entity mappings.

Projects refer to saved artifacts; opening or comparing a project never runs code
or contacts a provider. Mapping effective intervals are [from, to). Publication
times are user assertions with linked evidence, not inferred from curation time.
"""
import hashlib
import json
import math
import re
import uuid
from datetime import date, datetime, timezone

from .store import canonical, digest, utcnow


KINDS = {"dataset", "experiment", "script", "workflow", "plot"}
MAX_ARTIFACTS = 100
MAX_GRAPH = 300
MAX_MAPPINGS = 1000
MAX_REVISIONS = 10000
MAX_MANIFEST_BYTES = 2 * 1024 * 1024
CONTENT_FIELDS = {"name", "hypothesis", "notes", "artifacts", "entity_mappings"}
MAPPING_FIELDS = {"id", "entity_type", "entity_id", "entity_name", "issuer_id", "issuer_name",
                  "effective_from", "effective_to", "available_at", "evidence", "notes"}


def _tables(store):
    with store.connect() as db:
        db.executescript("""
            CREATE TABLE IF NOT EXISTS research_projects(
                id TEXT PRIMARY KEY, current_revision INTEGER NOT NULL, receipt_hash TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS research_project_revisions(
                project_id TEXT NOT NULL, revision INTEGER NOT NULL, receipt TEXT NOT NULL,
                receipt_hash TEXT NOT NULL, PRIMARY KEY(project_id,revision));
        """)


def _identifier(value, label="artifact ID"):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{32}", value):
        raise ValueError(label + " must be an exact saved ID")
    return value


def _text(value, label, maximum, *, required=False):
    if not isinstance(value, str) or len(value) > maximum or "\x00" in value or (required and not value.strip()):
        raise ValueError(label + " must be " + ("nonempty " if required else "") + "text of at most " + str(maximum) + " characters")
    return value.strip() if required else value


def _day(value, label):
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        raise ValueError(label + " must be an ISO date")
    date.fromisoformat(value)
    return value


def _instant(value, label):
    if not isinstance(value, str) or len(value) > 64:
        raise ValueError(label + " must include a timezone")
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError(label + " must include a timezone")
    return parsed.astimezone(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")


def _reference(value, *, label=False):
    allowed = {"kind", "id", "label"} if label else {"kind", "id"}
    if not isinstance(value, dict) or set(value) - allowed or not {"kind", "id"} <= set(value):
        raise ValueError("Artifact links require kind and id" + (", with an optional label" if label else ""))
    if not isinstance(value["kind"], str) or value["kind"] not in KINDS:
        raise ValueError("Unsupported research artifact kind")
    result = {"kind": value["kind"], "id": _identifier(value["id"])}
    if "label" in value:
        result["label"] = _text(value["label"], "Artifact label", 300)
    return result


def _signed(receipt, identifier, label):
    if (not isinstance(receipt, dict) or receipt.get("id") != identifier
            or digest({k: v for k, v in receipt.items() if k != "receipt_hash"}) != receipt.get("receipt_hash")):
        raise RuntimeError(label + " receipt integrity failure")
    return receipt


class _Graph:
    def __init__(self, store):
        self.store, self.nodes, self.pending = store, {}, set()

    def resolve(self, kind, identifier):
        _identifier(identifier)
        key = (kind, identifier)
        if key in self.nodes:
            return self.nodes[key]
        if key in self.pending or len(self.pending) >= 20:
            raise ValueError("Research artifact dependencies contain a cycle or exceed 20 levels")
        if len(self.nodes) + len(self.pending) >= MAX_GRAPH:
            raise ValueError("Research project dependencies exceed 300 artifacts")
        self.pending.add(key)
        try:
            node = self._load(kind, identifier)
            node["binding_hash"] = digest(node)
            self.nodes[key] = node
            return node
        finally:
            self.pending.remove(key)

    def _load(self, kind, identifier):
        store, dependencies = self.store, {}

        def link(child_kind, child_id, expected=None):
            child = self.resolve(child_kind, child_id)
            for name, value in (expected or {}).items():
                if value is not None and child["hashes"].get(name) != value:
                    raise RuntimeError("Research artifact dependency identity changed")
            dependencies[(child_kind, child_id)] = {"kind": child_kind, "id": child_id, "binding_hash": child["binding_hash"]}

        if kind == "dataset":
            with store.connect() as db:
                row = db.execute("SELECT metadata,raw_hash,records_hash FROM datasets WHERE id=?", (identifier,)).fetchone()
            if row is None:
                raise KeyError("Dataset not found")
            receipt = json.loads(row[0])
            if receipt.get("id") != identifier or receipt.get("raw_hash") != row[1] or receipt.get("records_hash") != row[2]:
                raise RuntimeError("Research dataset metadata integrity failure")
            for name in ("raw_hash", "records_hash", "quarantine_hash"):
                if receipt.get(name):
                    store.read_blob(receipt[name])
            hashes = {name: receipt[name] for name in ("raw_hash", "records_hash", "quarantine_hash") if receipt.get(name)}
            hashes["metadata_hash"] = digest(receipt)
            summary = {k: receipt[k] for k in ("name", "source_id", "count", "fetched_at", "simulated") if k in receipt}
            provenance = receipt.get("provenance", {})
            if receipt.get("source_id") == "research_prepared":
                from .research_data import get as prepared
                preparation = prepared(store, identifier)["preparation"]
                hashes["preparation_receipt_hash"] = preparation["receipt_hash"]
                for parent in preparation["parent_datasets"]:
                    link("dataset", parent["id"], {key: parent[key] for key in ("raw_hash", "records_hash", "metadata_hash")})
            if receipt.get("source_id") == "document_text":
                from .document_data import get_extraction
                extraction = get_extraction(store, identifier)["extraction"]
                hashes["document_extraction_receipt_hash"] = extraction["receipt_hash"]
                parent = extraction["parent"]
                link("dataset", parent["id"], {key: parent[key] for key in ("raw_hash", "records_hash", "metadata_hash")})
                if extraction.get("script_id"):
                    link("script", extraction["script_id"], {"receipt_hash": extraction["script_receipt_hash"]})
            if receipt.get("source_id") == "raster_features":
                from .raster_features import get as raster_features
                extraction = raster_features(store, identifier)["extraction"]
                hashes["raster_extraction_receipt_hash"] = extraction["receipt_hash"]
                for parent in extraction["parents"]:
                    link("dataset", parent["id"], {key: parent[key] for key in ("raw_hash", "records_hash", "metadata_hash")})
                link("script", extraction["script_id"], {"receipt_hash": extraction["script_receipt_hash"]})
            if receipt.get("source_id") in {"text_feature_preview", "text_features"}:
                from .text_features import get_preview
                preview_id = identifier if receipt["source_id"] == "text_feature_preview" else provenance.get("text_preview_id")
                preview_metadata, preview_receipt = get_preview(store, preview_id)
                if provenance.get("text_preview_hash") != preview_receipt["preview_hash"]:
                    raise RuntimeError("Text feature preview identity changed")
                hashes["text_preview_hash"] = preview_receipt["preview_hash"]
                parents = preview_receipt["parents"]
                if receipt["source_id"] == "text_features":
                    raw = store.read_blob(receipt["raw_hash"])
                    if (not isinstance(raw, dict) or raw.get("preview_id") != preview_id
                            or raw.get("preview_hash") != preview_receipt["preview_hash"]
                            or digest(raw.get("reviews")) != provenance.get("review_hash")):
                        raise RuntimeError("Text feature review identity changed")
                    parents = provenance.get("parents", [])
                    if not any(parent.get("id") == preview_metadata["id"] for parent in parents):
                        raise RuntimeError("Text feature preview dependency is missing")
                for parent in parents:
                    link("dataset", parent["id"], {key: parent[key] for key in ("raw_hash", "records_hash", "metadata_hash")})
            if provenance.get("producer_script_id"):
                link("script", provenance["producer_script_id"], {"receipt_hash": provenance.get("producer_receipt_hash")})
                if receipt.get("source_id") == "research_script":
                    from .research_scripts import artifact
                    produced, _ = artifact(store, provenance["producer_script_id"], provenance.get("artifact_id"))
                    if produced["sha256"] != provenance.get("artifact_sha256"):
                        raise RuntimeError("Published research dataset artifact identity changed")
                    hashes["producer_artifact_sha256"] = produced["sha256"]
        elif kind in {"experiment", "workflow", "script"}:
            if kind == "experiment":
                receipt = store.experiment(identifier)
            elif kind == "workflow":
                receipt = store.workflow(identifier)
            else:
                with store.connect() as db:
                    row = db.execute("SELECT receipt FROM scripts WHERE id=?", (identifier,)).fetchone()
                if row is None:
                    raise KeyError("Script not found")
                receipt = json.loads(row[0])
            _signed(receipt, identifier, kind.capitalize())
            hashes = {"receipt_hash": receipt["receipt_hash"]}
            summary = {k: receipt[k] for k in ("method", "name", "status", "created_at", "as_of") if k in receipt}
            if kind == "experiment":
                hashes.update(params_hash=digest(receipt.get("params")), result_hash=digest(receipt.get("result")))
                if receipt.get("dataset_id"):
                    link("dataset", receipt["dataset_id"], {"records_hash": receipt.get("dataset_hash")})
                binding = receipt.get("data_binding") or {}
                if isinstance(binding, dict):
                    if binding.get("fit_id"):
                        link("experiment", binding["fit_id"], {"receipt_hash": binding.get("fit_receipt_hash")})
                    if binding.get("source_dataset_id"):
                        link("dataset", binding["source_dataset_id"], {"records_hash": binding.get("source_dataset_hash")})
                    curve = binding.get("curve_fit")
                    if isinstance(curve, dict) and curve.get("id"):
                        link("experiment", curve["id"], {"receipt_hash": curve.get("receipt_hash")})
                    # Existing rates/FX/planning bindings embed exact dataset identities.
                    def sources(value, depth=0):
                        if depth > 30:
                            raise ValueError("Research data bindings exceed 30 levels")
                        if isinstance(value, dict):
                            if {"id", "raw_hash", "records_hash"} <= set(value):
                                link("dataset", value["id"], {k: value[k] for k in ("raw_hash", "records_hash")})
                            for child in value.values():
                                sources(child, depth + 1)
                        elif isinstance(value, list):
                            for child in value:
                                sources(child, depth + 1)
                    sources(binding)
            elif kind == "workflow":
                if digest(receipt.get("specification")) != receipt.get("specification_hash"):
                    raise RuntimeError("Research workflow specification integrity failure")
                if receipt.get("schema") == "quantlab2.research-workflow.v1":
                    from . import research_workflows as workflows
                    verified = workflows.get(store, identifier)
                    for step in verified["steps"]:
                        output = step.get("output")
                        if output is None:
                            continue
                        if output["kind"] in {"dataset", "preparation", "publication", "document_extraction", "text_preview", "text_publication", "raster_features"}:
                            link("dataset", output["dataset_id"], {key: output[key] for key in ("raw_hash", "records_hash", "metadata_hash")})
                        elif output["kind"] == "research_script":
                            link("script", output["script_id"], {"receipt_hash": output["receipt_hash"]})
                        elif output["kind"] == "plot":
                            link("plot", output["plot_id"], {"receipt_hash": output["receipt_hash"]})
                        else:
                            link("experiment", output["experiment_id"], {"receipt_hash": output["receipt_hash"]})
                    hashes.update(code_blob_hash=receipt["code_blob_hash"], code_sha256=receipt["code_sha256"])
                    summary["step_count"] = len(verified["steps"])
                else:
                    for step in receipt.get("steps", []):
                        link("experiment", step["experiment_id"], {"receipt_hash": step["receipt_hash"]})
            else:
                source_hash = receipt.get("source_blob_hash")
                if not source_hash:
                    raise ValueError("Link a script receipt with retained source and inputs")
                source = store.read_blob(source_hash)
                if (not isinstance(source, dict) or not isinstance(source.get("script"), str)
                        or hashlib.sha256(source["script"].encode("utf-8")).hexdigest() != receipt.get("script_sha256")
                        or hashlib.sha256(canonical(source.get("inputs"))).hexdigest() != receipt.get("input_sha256")):
                    raise RuntimeError("Research script source/input integrity failure")
                hashes.update(source_blob_hash=source_hash, script_sha256=receipt["script_sha256"], input_sha256=receipt["input_sha256"])
                if receipt.get("kind") == "research_script":
                    from .research_scripts import load_receipt, artifact
                    verified = load_receipt(store, identifier)
                    if verified["receipt_hash"] != receipt["receipt_hash"]:
                        raise RuntimeError("Research script identity changed during project resolution")
                    for parent in receipt.get("datasets", []):
                        link("dataset", parent["id"], {key: parent[key] for key in ("raw_hash", "records_hash")})
                    if receipt.get("parent_script_id"):
                        link("script", receipt["parent_script_id"], {"receipt_hash": receipt.get("parent_receipt_hash")})
                    for item in receipt.get("artifacts", []):
                        artifact(store, identifier, item["id"])
                    hashes["artifacts_hash"] = digest(receipt.get("artifacts", []))
                    summary.update(language=receipt.get("language"), artifact_count=len(receipt.get("artifacts", [])))
        elif kind == "plot":
            from . import plots
            receipt = _signed(plots.get(store, identifier), identifier, "Chart")
            hashes = {k: receipt[k] for k in ("receipt_hash", "spec_hash", "raw_hash", "records_hash")}
            summary = {"name": receipt["name"], "created_at": receipt["created_at"]}
            link("dataset", receipt["dataset_id"], {k: receipt[k] for k in ("raw_hash", "records_hash")})
        else:
            raise ValueError("Unsupported research artifact kind")
        return {"kind": kind, "id": identifier, "hashes": hashes, "summary": summary,
                "dependencies": [dependencies[key] for key in sorted(dependencies)]}

    def manifest(self):
        return [self.nodes[key] for key in sorted(self.nodes)]


def _mapping_input(mapping):
    return {k: v for k, v in mapping.items() if k in MAPPING_FIELDS}


def _mappings(values, references, now, previous):
    if not isinstance(values, list) or len(values) > MAX_MAPPINGS:
        raise ValueError("A research project supports at most 1000 entity mappings")
    prior = {m["id"]: m for m in previous}
    result, seen, episodes = [], set(), set()
    for value in values:
        if not isinstance(value, dict) or set(value) - MAPPING_FIELDS:
            raise ValueError("Unknown research entity mapping field")
        item = {"id": value.get("id", uuid.uuid4().hex)}
        for key in ("id", "entity_id", "issuer_id"):
            raw = item["id"] if key == "id" else value.get(key)
            if not isinstance(raw, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,199}", raw):
                raise ValueError("Mapping " + key + " must be a bounded stable research identifier")
            item[key] = raw
        if item["id"] in seen:
            raise ValueError("Duplicate research mapping ID")
        seen.add(item["id"])
        if not isinstance(value.get("entity_type"), str) or value["entity_type"] not in {"brand", "site", "facility", "asset"}:
            raise ValueError("Mapping entity_type must be brand, site, facility or asset")
        item["entity_type"] = value["entity_type"]
        for key in ("entity_name", "issuer_name", "notes"):
            item[key] = _text(value.get(key, ""), "Mapping " + key, 4000 if key == "notes" else 300)
        item["effective_from"] = _day(value.get("effective_from"), "effective_from")
        end = value.get("effective_to")
        item["effective_to"] = _day(end, "effective_to") if end is not None else None
        if item["effective_to"] is not None and item["effective_to"] <= item["effective_from"]:
            raise ValueError("effective_to is exclusive and must follow effective_from")
        available = value.get("available_at")
        item["available_at"] = _instant(available, "available_at") if available is not None else None
        evidence = value.get("evidence", [])
        if not isinstance(evidence, list) or len(evidence) > 20:
            raise ValueError("Mapping evidence must contain at most 20 project artifact links")
        item["evidence"] = [_reference(ref) for ref in evidence]
        keys = [(ref["kind"], ref["id"]) for ref in item["evidence"]]
        if len(keys) != len(set(keys)) or any(key not in references for key in keys):
            raise ValueError("Mapping evidence must uniquely reference artifacts linked in this project")
        if item["available_at"] is not None and not evidence:
            raise ValueError("A claimed mapping publication time requires linked evidence")
        episode = tuple(item[k] for k in ("entity_type", "entity_id", "issuer_id", "effective_from", "effective_to"))
        if episode in episodes:
            raise ValueError("Duplicate research mapping episode")
        episodes.add(episode)
        old = prior.get(item["id"])
        item["recorded_at"] = old["recorded_at"] if old and _mapping_input(old) == item else now
        item["known_from"] = item["recorded_at"]
        item["availability_basis"] = "user_asserted_with_linked_evidence" if available is not None else "unknown"
        result.append(item)
    return result


def _prepare(store, body, previous=None):
    if not isinstance(body, dict) or set(body) - CONTENT_FIELDS:
        raise ValueError("Research project fields are name, hypothesis, notes, artifacts and entity_mappings")
    previous = previous or {}
    content = {key: body.get(key, previous.get(key, [] if key in {"artifacts", "entity_mappings"} else "")) for key in CONTENT_FIELDS}
    content["name"] = _text(content["name"], "Project name", 300, required=True)
    content["hypothesis"] = _text(content["hypothesis"], "Hypothesis", 16000)
    content["notes"] = _text(content["notes"], "Notes", 64000)
    refs = content["artifacts"]
    if not isinstance(refs, list) or len(refs) > MAX_ARTIFACTS:
        raise ValueError("A project supports at most 100 explicit artifact links")
    refs = [_reference(value, label=True) for value in refs]
    keys = [(ref["kind"], ref["id"]) for ref in refs]
    if len(keys) != len(set(keys)):
        raise ValueError("Duplicate research artifact link")
    graph = _Graph(store)
    for kind, identifier in keys:
        graph.resolve(kind, identifier)
    content["artifacts"] = refs
    content["artifact_graph"] = graph.manifest()
    content["artifact_graph_hash"] = digest(content["artifact_graph"])
    now = utcnow()
    mappings = body.get("entity_mappings") if "entity_mappings" in body else [_mapping_input(m) for m in previous.get("entity_mappings", [])]
    content["entity_mappings"] = _mappings(mappings, set(keys), now, previous.get("entity_mappings", []))
    if len(canonical(content)) > MAX_MANIFEST_BYTES:
        raise ValueError("Research project manifest exceeds 2 MiB")
    return content, now


def _chain(store, identifier):
    _identifier(identifier, "Project ID")
    _tables(store)
    with store.connect() as db:
        db.execute("BEGIN")
        head = db.execute("SELECT current_revision,receipt_hash FROM research_projects WHERE id=?", (identifier,)).fetchone()
        if head is None:
            raise KeyError("Research project not found")
        rows = db.execute("SELECT revision,receipt,receipt_hash FROM research_project_revisions WHERE project_id=? ORDER BY revision LIMIT ?",
                          (identifier, MAX_REVISIONS + 1)).fetchall()
    if not 1 <= len(rows) <= MAX_REVISIONS or len(rows) != head[0]:
        raise RuntimeError("Research project revision chain integrity failure")
    result, parent = [], None
    for number, row in enumerate(rows, 1):
        receipt = json.loads(row[1])
        if (row[0] != number or receipt.get("project_id") != identifier or receipt.get("revision") != number
                or receipt.get("previous_revision_hash") != parent or receipt.get("receipt_hash") != row[2]
                or digest({k: v for k, v in receipt.items() if k != "receipt_hash"}) != row[2]):
            raise RuntimeError("Research project revision chain integrity failure")
        result.append(receipt)
        parent = row[2]
    if parent != head[1]:
        raise RuntimeError("Research project head integrity failure")
    return result


def create(store, body):
    content, now = _prepare(store, body)
    identifier = uuid.uuid4().hex
    receipt = {"schema": "quantlab2.research-project.v1", "project_id": identifier, "revision": 1,
               "previous_revision_hash": None, "created_at": now, **content}
    receipt["receipt_hash"] = digest(receipt)
    _tables(store)
    with store.connect() as db:
        db.execute("INSERT INTO research_projects VALUES(?,?,?)", (identifier, 1, receipt["receipt_hash"]))
        db.execute("INSERT INTO research_project_revisions VALUES(?,?,?,?)", (identifier, 1, canonical(receipt).decode("utf-8"), receipt["receipt_hash"]))
    store.audit("research_project.created", {"project_id": identifier, "revision": 1, "receipt_hash": receipt["receipt_hash"]})
    return get(store, identifier, revision=1)


def revise(store, project_id, body):
    if not isinstance(body, dict) or set(body) - CONTENT_FIELDS - {"expected_revision"}:
        raise ValueError("Research revisions require expected_revision and project content fields")
    expected = body.get("expected_revision")
    if type(expected) is not int or not 1 <= expected < MAX_REVISIONS:
        raise ValueError("expected_revision must be an integer from 1 to 9999")
    previous = get(store, project_id)
    if previous["revision"] != expected:
        raise ValueError("Research project changed; reopen it before saving a revision")
    content, now = _prepare(store, {k: v for k, v in body.items() if k != "expected_revision"}, previous)
    receipt = {"schema": previous["schema"], "project_id": project_id, "revision": expected + 1,
               "previous_revision_hash": previous["receipt_hash"], "created_at": now, **content}
    receipt["receipt_hash"] = digest(receipt)
    with store.connect() as db:
        changed = db.execute("UPDATE research_projects SET current_revision=?,receipt_hash=? WHERE id=? AND current_revision=? AND receipt_hash=?",
                             (expected + 1, receipt["receipt_hash"], project_id, expected, previous["receipt_hash"])).rowcount
        if changed != 1:
            raise ValueError("Research project changed; reopen it before saving a revision")
        db.execute("INSERT INTO research_project_revisions VALUES(?,?,?,?)", (project_id, expected + 1, canonical(receipt).decode("utf-8"), receipt["receipt_hash"]))
    store.audit("research_project.revised", {"project_id": project_id, "revision": expected + 1, "receipt_hash": receipt["receipt_hash"]})
    return get(store, project_id, revision=expected + 1)


def get(store, project_id, *, revision=None):
    receipts = _chain(store, project_id)
    if revision is None:
        revision = len(receipts)
    if type(revision) is not int or not 1 <= revision <= len(receipts):
        raise ValueError("Select an existing integer project revision")
    receipt = receipts[revision - 1]
    graph = _Graph(store)
    for ref in receipt["artifacts"]:
        graph.resolve(ref["kind"], ref["id"])
    actual = graph.manifest()
    if (digest(actual) != receipt["artifact_graph_hash"] or actual != receipt["artifact_graph"]):
        raise RuntimeError("Research project linked artifact integrity failure")
    return {**receipt, "current_revision": len(receipts),
            "history": [{k: row[k] for k in ("revision", "created_at", "receipt_hash", "previous_revision_hash")} for row in receipts],
            "integrity": {"status": "verified", "revision_count": len(receipts), "artifact_count": len(actual),
                          "scope": "Content hashes, retained source blobs and declared artifact dependencies; no rerun or provider query."},
            "mapping_policy": {"effective_to": "exclusive", "ownership": "project-curated research mappings; security master unchanged",
                               "publication": "Unknown unless explicitly asserted with linked evidence; curation time is not publication time."}}


def list_projects(store, *, limit=50):
    if type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError("Project list limit must be an integer from 1 to 100")
    _tables(store)
    with store.connect() as db:
        ids = [row[0] for row in db.execute("SELECT id FROM research_projects ORDER BY rowid DESC LIMIT ?", (limit,))]
    result = []
    for identifier in ids:
        try:
            project = get(store, identifier)
            result.append({k: project[k] for k in ("project_id", "name", "hypothesis", "revision", "created_at", "receipt_hash", "integrity")} |
                          {"artifact_count": len(project["artifacts"]), "entity_mapping_count": len(project["entity_mappings"])})
        except (ValueError, TypeError, KeyError, RuntimeError, OSError, OverflowError, RecursionError, AttributeError, IndexError):
            # Keep failures visible without exposing artifact paths or exception data.
            chain = None
            try:
                chain = _chain(store, identifier)[-1]
            except (ValueError, TypeError, KeyError, RuntimeError, OSError, OverflowError, RecursionError, AttributeError, IndexError):
                pass
            item = {"project_id": identifier, "name": "Unreadable project", "hypothesis": "", "revision": None,
                    "created_at": None, "receipt_hash": None, "artifact_count": 0, "entity_mapping_count": 0,
                    "integrity": {"status": "failed", "chain_status": "verified" if chain is not None else "failed"},
                    "error": "Project or linked evidence failed integrity verification. Open the project to inspect the failure."}
            if chain is not None:
                if isinstance(chain.get("name"), str):
                    item["name"] = chain["name"]
                for key in ("revision", "created_at", "receipt_hash"):
                    item[key] = chain.get(key)
                for source, target in (("artifacts", "artifact_count"), ("entity_mappings", "entity_mapping_count")):
                    if isinstance(chain.get(source), list):
                        item[target] = len(chain[source])
            result.append(item)
    return result


def _leaves(value, path=()):
    if isinstance(value, dict):
        for key in sorted(value):
            yield from _leaves(value[key], path + (key,))
    else:
        yield path, value


def compare(store, project_id, *, experiment_ids=None, revision=None):
    project = get(store, project_id, revision=revision)
    allowed = {node["id"] for node in project["artifact_graph"] if node["kind"] == "experiment"}
    identifiers = sorted(allowed) if experiment_ids is None else experiment_ids
    if (not isinstance(identifiers, list) or not 1 <= len(identifiers) <= 20
            or any(not isinstance(identifier, str) for identifier in identifiers) or len(set(identifiers)) != len(identifiers)):
        raise ValueError("Select 1 to 20 distinct linked experiments to compare")
    if any(not isinstance(identifier, str) or identifier not in allowed for identifier in identifiers):
        raise ValueError("Comparisons can use only experiments linked to this project revision")
    variants, parameter_values = [], []
    for identifier in identifiers:
        receipt = store.experiment(identifier)
        params = receipt.get("params", {})
        metrics, diagnostics = [], []
        for path, value in _leaves(receipt.get("result", {})):
            if len(metrics) + len(diagnostics) >= 1000:
                raise ValueError("Comparison exceeds 1000 scalar outputs per experiment")
            if type(value) in {int, float} and math.isfinite(value):
                metrics.append({"path": list(path), "value": value})
            elif value is None or type(value) is bool or isinstance(value, str):
                diagnostics.append({"path": list(path), "value": value})
        variants.append({"experiment_id": identifier, "receipt_hash": receipt["receipt_hash"], "method": receipt.get("method"),
                         "hypothesis": receipt.get("hypothesis", ""), "created_at": receipt.get("created_at"),
                         "params": params, "params_hash": digest(params), "result_hash": digest(receipt.get("result")),
                         "metrics": metrics, "diagnostics": diagnostics, "warnings": receipt.get("warnings", []),
                         "dataset_id": receipt.get("dataset_id"), "dataset_hash": receipt.get("dataset_hash"),
                         "model_contract_hash": receipt.get("model_contract_hash"), "engine": receipt.get("engine")})
        parameter_values.append(dict(_leaves(params)))
    paths = sorted(set().union(*(values.keys() for values in parameter_values)))
    differing = [list(path) for path in paths if len({digest({"present": path in values, "value": values.get(path)}) for values in parameter_values}) > 1]
    return {"project_id": project_id, "revision": project["revision"], "project_receipt_hash": project["receipt_hash"],
            "variants": variants, "differing_parameters": differing,
            "scope": "Saved model parameters and scalar outputs; arrays remain in the original experiment. No rerun, ranking or statistical-significance claim."}


def resolve_entities(store, project_id, *, effective_date, knowledge_as_of=None, revision=None):
    day = _day(effective_date, "effective_date")
    knowledge = _instant(knowledge_as_of, "knowledge_as_of") if knowledge_as_of is not None else None
    project = get(store, project_id, revision=revision)
    selected, excluded = [], {"unknown_availability": 0, "not_yet_recorded": 0, "not_yet_available": 0}
    for mapping in project["entity_mappings"]:
        if mapping["effective_from"] > day or (mapping["effective_to"] is not None and day >= mapping["effective_to"]):
            continue
        if knowledge is not None:
            if mapping["available_at"] is None:
                excluded["unknown_availability"] += 1
                continue
            if _instant(mapping["known_from"], "known_from") > knowledge:
                excluded["not_yet_recorded"] += 1
                continue
            if mapping["available_at"] > knowledge:
                excluded["not_yet_available"] += 1
                continue
        selected.append(mapping)
    by_entity = {}
    for mapping in selected:
        by_entity.setdefault((mapping["entity_type"], mapping["entity_id"]), []).append(mapping)
    ambiguous = [{"entity_type": key[0], "entity_id": key[1], "mapping_ids": [item["id"] for item in rows]}
                 for key, rows in sorted(by_entity.items()) if len({item["issuer_id"] for item in rows}) > 1]
    return {"project_id": project_id, "revision": project["revision"], "project_receipt_hash": project["receipt_hash"],
            "effective_date": day, "knowledge_as_of": knowledge, "mappings": selected, "ambiguous_entities": ambiguous,
            "excluded": excluded, "effective_to": "exclusive", "security_master_modified": False,
            "availability_scope": "Selected project revision, with user-curated assertions and linked evidence; unknown publication excluded. Earlier curation states require their project revision."}
