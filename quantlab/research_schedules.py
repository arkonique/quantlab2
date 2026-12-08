"""Recurring research dispatch on the existing local durable job queue.

Intervals use UTC instants, not an inferred trading calendar. Missed slots are
skipped; a queued/running occurrence prevents overlap. No OS scheduler is used.
"""
from copy import deepcopy
from datetime import datetime, timezone
import json
import math
import re
import time
import uuid

from .jobs import Jobs
from .store import canonical, digest, utcnow


SCHEMA = "quantlab2.research-schedule.v1"
OPERATIONS = {"model": "run", "fetch": "fetch", "prepare": "prepare", "script": "run_research_script", "pipeline": "pipeline"}
FIELDS = {"name", "operation", "payload", "source", "interval_seconds", "start_at", "end_at", "project_id", "project_revision", "max_attempts"}
ERRORS = (ValueError, TypeError, KeyError, RuntimeError, OSError, OverflowError, RecursionError)
MAX_HISTORY = 500


def _tables(store):
    Jobs(store)
    with store.connect() as db:
        db.executescript("""
            CREATE TABLE IF NOT EXISTS research_schedules(
                id TEXT PRIMARY KEY, revision INTEGER NOT NULL, state TEXT NOT NULL,
                next_due REAL, receipt_hash TEXT NOT NULL, created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL, last_error TEXT);
            CREATE TABLE IF NOT EXISTS research_schedule_revisions(
                schedule_id TEXT NOT NULL, revision INTEGER NOT NULL, receipt TEXT NOT NULL,
                receipt_hash TEXT NOT NULL, PRIMARY KEY(schedule_id,revision));
            CREATE TABLE IF NOT EXISTS research_schedule_dispatches(
                id TEXT PRIMARY KEY, schedule_id TEXT NOT NULL, schedule_revision INTEGER NOT NULL,
                slot_key TEXT NOT NULL, due REAL NOT NULL, created_at TEXT NOT NULL,
                dispatch_kind TEXT NOT NULL, status TEXT NOT NULL, job_id TEXT,
                error TEXT, UNIQUE(schedule_id,slot_key));
        """)


def _id(value):
    if not isinstance(value, str) or not re.fullmatch(r"[a-f0-9]{32}", value):
        raise ValueError("Select an exact saved schedule or source ID")
    return value


def _clock(value):
    if not isinstance(value, str) or not 1 <= len(value) <= 64:
        raise ValueError("Schedule times must be timezone-bearing ISO timestamps")
    try:
        instant = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if instant.tzinfo is None:
            raise ValueError()
        number = instant.timestamp()
        if not math.isfinite(number) or number < 0:
            raise ValueError()
        return instant.astimezone(timezone.utc).isoformat(), number
    except (ValueError, OverflowError, OSError):
        raise ValueError("Schedule times must be valid timezone-bearing ISO timestamps after 1970") from None


def _iso(value):
    return datetime.fromtimestamp(value, timezone.utc).isoformat() if value is not None else None


def _now(value=None):
    number = time.time() if value is None else value
    if type(number) not in (int, float) or not math.isfinite(number) or number < 0:
        raise ValueError("Invalid schedule clock")
    return number


def _source(store, source):
    if not isinstance(source, dict) or set(source) != {"kind", "id"} or source["kind"] not in {"workflow", "script"}:
        raise ValueError("Schedule source requires kind workflow/script and an exact saved ID")
    identifier = _id(source["id"])
    if source["kind"] == "workflow":
        receipt = store.workflow(identifier)
        if receipt.get("schema") == "quantlab2.research-workflow.v1":
            from .research_workflows import get
            receipt = get(store, identifier)
        if receipt.get("status") != "completed":
            raise ValueError("Choose a completed saved workflow")
        operation, payload = "pipeline", deepcopy(receipt["specification"])
    else:
        from .research_scripts import load_receipt
        receipt = load_receipt(store, identifier)
        if receipt.get("kind") != "research_script" or receipt.get("status") not in {"draft", "succeeded"}:
            raise ValueError("Choose a saved research draft or successful run")
        original = store.read_blob(receipt["source_blob_hash"])
        payload = {key: deepcopy(value) for key, value in original.items() if key != "script"}
        payload.update(code=original["script"], parent_script_id=identifier)
        operation = "script"
    return operation, payload, {**source, "receipt_hash": receipt["receipt_hash"]}


def _validate_payload(operation, payload):
    if operation not in OPERATIONS or not isinstance(payload, dict) or len(canonical(payload)) > 2*1024*1024:
        raise ValueError("Choose a supported recurring operation and object payload up to 2 MiB")
    from .research_workflows import _no_credentials
    _no_credentials(payload)
    if operation == "pipeline":
        if set(payload)-{"name", "steps"} or not isinstance(payload.get("steps"), list) or not 1 <= len(payload["steps"]) <= 20:
            raise ValueError("Recurring pipelines need 1 to 20 explicit steps")
        if any(isinstance(step, dict) and "operation" in step for step in payload["steps"]):
            from .research_workflows import _validate
            _validate(payload)
    elif operation == "script":
        from .research_scripts import _request
        _request(payload)
    elif operation == "model":
        from .native import METHODS
        if payload.get("method") not in METHODS or not isinstance(payload.get("params", {}), dict):
            raise ValueError("A recurring model requires an implemented method and object controls")
    elif operation == "fetch":
        if set(payload)-{"source_id", "params", "name"} or not isinstance(payload.get("source_id"), str) or not isinstance(payload.get("params", {}), dict):
            raise ValueError("A recurring fetch requires its source ID and explicit parameters")
    elif operation == "prepare":
        if set(payload)-{"dataset_id", "name", "operations"} or not isinstance(payload.get("operations"), list) or not 1 <= len(payload["operations"]) <= 32:
            raise ValueError("A recurring preparation requires a saved dataset and explicit operations")
        _id(payload.get("dataset_id"))


def _dataset_inputs(store, payload):
    identifiers = set()
    def walk(value, depth=0):
        if depth > 40:
            raise ValueError("Scheduled input nesting exceeds 40 levels")
        if isinstance(value, dict):
            for key, child in value.items():
                if isinstance(key, str) and (key == "dataset_id" or key.endswith("_dataset_id")) and isinstance(child, str):
                    identifiers.add(_id(child))
                elif isinstance(key, str) and (key == "dataset_ids" or key.endswith("_dataset_ids")) and isinstance(child, list):
                    for identifier in child:
                        if isinstance(identifier, str): identifiers.add(_id(identifier))
                walk(child, depth+1)
        elif isinstance(value, list):
            for child in value: walk(child, depth+1)
    walk(payload)
    if len(identifiers) > 100:
        raise ValueError("A schedule can reference at most 100 frozen datasets")
    result = []
    for identifier in sorted(identifiers):
        snapshot = store.dataset_raw(identifier)
        metadata = snapshot["dataset"]
        result.append({"id": identifier, "raw_hash": metadata["raw_hash"], "records_hash": metadata["records_hash"], "metadata_hash": digest(metadata)})
    return result


def _configuration(store, body, previous=None):
    config = deepcopy(previous) if previous else {}
    for key in FIELDS & set(body):
        config[key] = deepcopy(body[key])
    if "source" in body and body["source"] is not None:
        if "operation" in body or "payload" in body:
            raise ValueError("Choose a saved source or explicit operation/payload, not both")
        operation, payload, source = _source(store, body["source"])
        config.update(operation=operation, payload=payload, source=source)
    elif "operation" in body or "payload" in body:
        config.pop("source", None)
    name = config.get("name", "Recurring research")
    if not isinstance(name, str) or not 1 <= len(name.strip()) <= 200 or any(ord(c) < 32 for c in name):
        raise ValueError("Schedule name must contain 1 to 200 printable characters")
    config["name"] = name.strip()
    interval = config.get("interval_seconds")
    if type(interval) is not int or not 60 <= interval <= 31536000:
        raise ValueError("Recurring interval must be an integer from 60 seconds to 365 days")
    config["start_at"], start = _clock(config.get("start_at"))
    if start > time.time()+366*86400:
        raise ValueError("Schedule start must be within one year from now")
    end = config.get("end_at")
    if end is not None:
        config["end_at"], end_value = _clock(end)
        if end_value <= start:
            raise ValueError("Schedule end must be later than start and is exclusive")
    else:
        config["end_at"] = None
    attempts = config.get("max_attempts", 1)
    if type(attempts) is not int or not 1 <= attempts <= 3:
        raise ValueError("Scheduled jobs allow 1 to 3 attempts")
    config["max_attempts"] = attempts
    _validate_payload(config.get("operation"), config.get("payload"))
    if previous is None or any(key in body for key in ("source", "operation", "payload")):
        config["input_datasets"] = _dataset_inputs(store, config["payload"])
    project_id, revision = config.get("project_id"), config.get("project_revision")
    if project_id is None:
        if revision is not None:
            raise ValueError("A project revision requires its project ID")
        config.pop("project_receipt_hash", None)
        config.update(project_id=None, project_revision=None)
    else:
        if type(revision) is not int or revision < 1:
            raise ValueError("Link an exact saved project revision")
        from .research_projects import get
        project = get(store, _id(project_id), revision=revision)
        config["project_receipt_hash"] = project["receipt_hash"]
    return config


def _load(store, identifier):
    _id(identifier)
    with store.connect() as db:
        head = db.execute("SELECT * FROM research_schedules WHERE id=?", (identifier,)).fetchone()
        rows = db.execute("SELECT revision,receipt,receipt_hash FROM research_schedule_revisions WHERE schedule_id=? ORDER BY revision LIMIT 1001", (identifier,)).fetchall()
    if head is None:
        raise KeyError("Research schedule not found")
    if not 1 <= len(rows) <= 1000 or len(rows) != head["revision"]:
        raise RuntimeError("Research schedule revision integrity failure")
    previous = None
    for number, row in enumerate(rows, 1):
        receipt = json.loads(row["receipt"])
        if receipt.get("id") != identifier or row["revision"] != number or receipt.get("revision") != number or receipt.get("previous_receipt_hash") != previous or receipt.get("receipt_hash") != row["receipt_hash"] or digest({key: value for key, value in receipt.items() if key != "receipt_hash"}) != row["receipt_hash"] or digest(receipt["config"]) != receipt.get("config_hash"):
            raise RuntimeError("Research schedule revision integrity failure")
        previous = receipt["receipt_hash"]
    if previous != head["receipt_hash"] or receipt["state"] != head["state"]:
        raise RuntimeError("Research schedule head integrity failure")
    return dict(head), receipt


def _next(config, now, *, current=False):
    start = _clock(config["start_at"])[1]
    interval = config["interval_seconds"]
    if now < start:
        return start
    slot = math.floor((now-start)/interval)
    return start + (slot if current else slot+1)*interval


def _history(store, identifier):
    with store.connect() as db:
        total = db.execute("SELECT count(*) FROM research_schedule_dispatches WHERE schedule_id=?", (identifier,)).fetchone()[0]
        rows = db.execute("""SELECT d.*,j.state AS job_state,j.run_at,j.attempts,j.max_attempts,j.error AS job_error,j.result_hash,j.updated_at AS job_updated_at
            FROM research_schedule_dispatches d LEFT JOIN (SELECT *,due AS run_at FROM jobs) j ON j.id=d.job_id
            WHERE d.schedule_id=? ORDER BY d.rowid DESC LIMIT 50""", (identifier,)).fetchall()
    result = []
    for row in rows:
        item = {key: row[key] for key in ("id", "schedule_revision", "created_at", "dispatch_kind", "job_id", "job_state", "attempts", "result_hash")}
        item.update(due_at=_iso(row["due"]), dispatch_status=row["status"], error=row["error"], job_error="Job failed; inspect its retained attempt." if row["job_error"] else None)
        result.append(item)
    return result, total


def get(store, identifier, *, now=None):
    _tables(store)
    head, receipt = _load(store, identifier)
    config = receipt["config"]
    instant = _now(now)
    state = head["state"]
    if state != "cancelled" and config["end_at"] and instant >= _clock(config["end_at"])[1]:
        state = "ended"
    history, total = _history(store, identifier)
    with store.connect() as db:
        last = db.execute("""SELECT j.id,j.state,j.due,j.attempts,j.max_attempts,j.error,j.result_hash,j.updated_at
            FROM research_schedule_dispatches d JOIN jobs j ON j.id=d.job_id
            WHERE d.schedule_id=? ORDER BY d.rowid DESC LIMIT 1""", (identifier,)).fetchone()
    last_job = {key: last[key] for key in ("id", "state", "attempts", "max_attempts", "result_hash", "updated_at")} if last else None
    if last_job:
        last_job.update(run_at=_iso(last["due"]), error="Job failed; inspect its retained attempt." if last["error"] else None)
    return {"id": identifier, "name": config["name"], "operation": config["operation"], "revision": receipt["revision"], "state": state,
            "config": config, "config_hash": receipt["config_hash"], "receipt_hash": receipt["receipt_hash"], "created_at": head["created_at"],
            "interval_seconds": config["interval_seconds"], "start_at": config["start_at"], "end_at": config["end_at"],
            "project_id": config.get("project_id"), "project_revision": config.get("project_revision"),
            "next_run_at": _iso(head["next_due"]) if state == "active" else None, "last_job": last_job, "last_error": head["last_error"],
            "history": history, "history_total": total, "history_retained_limit": MAX_HISTORY,
            "policy": "UTC elapsed intervals; skip missed slots; no overlapping queued/running occurrence. Pausing/cancelling affects future dispatch; existing jobs retain their own lifecycle."}


def list_schedules(store):
    _tables(store)
    with store.connect() as db:
        identifiers = [row[0] for row in db.execute("SELECT id FROM research_schedules ORDER BY rowid DESC LIMIT 100")]
    return {"schedules": [{key: value for key, value in get(store, identifier).items() if key not in {"config", "history", "policy"}} for identifier in identifiers], "limit": 100}


def operate(store, body):
    _tables(store)
    if not isinstance(body, dict) or body.get("action") not in {"create", "update", "pause", "resume", "cancel", "run_now"}:
        raise ValueError("Choose create, update, pause, resume, cancel or run_now")
    action = body["action"]
    allowed = {"action", "enabled"} | FIELDS if action == "create" else {"action", "id", "expected_revision"} | (FIELDS if action == "update" else {"request_id"} if action == "run_now" else set())
    if set(body)-allowed:
        raise ValueError("Unsupported recurring schedule controls")
    now = _now()
    if action == "create":
        if type(body.get("enabled", False)) is not bool:
            raise ValueError("enabled must be a boolean")
        config = _configuration(store, body)
        identifier, revision, previous = uuid.uuid4().hex, 1, None
        state = "active" if body.get("enabled", False) else "paused"
        next_due = _next(config, now, current=True) if state == "active" else None
    else:
        identifier = _id(body.get("id"))
        head, previous_receipt = _load(store, identifier)
        if type(body.get("expected_revision")) is not int or body["expected_revision"] != head["revision"]:
            raise ValueError("Schedule revision changed; reopen it before editing")
        if action == "run_now":
            request_id = body.get("request_id", uuid.uuid4().hex)
            if not isinstance(request_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,100}", request_id):
                raise ValueError("run_now request_id must be a simple token up to 100 characters")
            return _dispatch(store, identifier, now, manual=request_id, expected_revision=head["revision"])
        if head["state"] == "cancelled":
            raise ValueError("A cancelled schedule cannot be resumed or edited; create another schedule")
        config = _configuration(store, body, previous_receipt["config"]) if action == "update" else previous_receipt["config"]
        revision, previous = head["revision"]+1, head["receipt_hash"]
        if revision > 1000:
            raise ValueError("Schedule configuration history reached its 1,000 revision bound")
        state = {"pause": "paused", "resume": "active", "cancel": "cancelled"}.get(action, head["state"])
        next_due = _next(config, now) if state == "active" else None
    receipt = {"schema": SCHEMA, "id": identifier, "revision": revision, "created_at": utcnow(), "state": state,
               "config": config, "config_hash": digest(config), "previous_receipt_hash": previous}
    receipt["receipt_hash"] = digest(receipt)
    with store.connect() as db:
        db.execute("BEGIN IMMEDIATE")
        if action == "create":
            if db.execute("SELECT count(*) FROM research_schedules").fetchone()[0] >= 100:
                raise ValueError("The local recurring schedule limit is 100")
            db.execute("INSERT INTO research_schedules VALUES(?,?,?,?,?,?,?,?)", (identifier, revision, state, next_due, receipt["receipt_hash"], receipt["created_at"], receipt["created_at"], None))
        else:
            changed = db.execute("UPDATE research_schedules SET revision=?,state=?,next_due=?,receipt_hash=?,updated_at=?,last_error=NULL WHERE id=? AND revision=? AND receipt_hash=?",
                (revision, state, next_due, receipt["receipt_hash"], receipt["created_at"], identifier, revision-1, previous)).rowcount
            if changed != 1:
                raise ValueError("Schedule revision changed; reopen it before editing")
        db.execute("INSERT INTO research_schedule_revisions VALUES(?,?,?,?)", (identifier, revision, canonical(receipt).decode(), receipt["receipt_hash"]))
    store.audit("research_schedule."+action, {"id": identifier, "revision": revision, "config_hash": receipt["config_hash"]})
    return get(store, identifier)


def _verify_inputs(store, config):
    if _dataset_inputs(store, config["payload"]) != config["input_datasets"]:
        raise RuntimeError("Frozen scheduled dataset identity changed")
    if config.get("project_id"):
        from .research_projects import get as project
        if project(store, config["project_id"], revision=config["project_revision"])["receipt_hash"] != config["project_receipt_hash"]:
            raise RuntimeError("Linked project revision changed")
    if config.get("source"):
        source = config["source"]
        operation, payload, identity = _source(store, {key: source[key] for key in ("kind", "id")})
        if identity != source or operation != config["operation"] or canonical(payload) != canonical(config["payload"]):
            raise RuntimeError("Saved schedule source changed")


def _dispatch(store, identifier, now, *, manual=None, expected_revision=None):
    head, receipt = _load(store, identifier)
    config = receipt["config"]
    if expected_revision is not None and expected_revision != head["revision"]:
        raise ValueError("Schedule revision changed; reopen it before dispatch")
    end = _clock(config["end_at"])[1] if config["end_at"] else None
    if head["state"] == "cancelled" or end is not None and now >= end:
        if manual:
            raise ValueError("Cancelled or ended schedules cannot dispatch")
        with store.connect() as db:
            db.execute("UPDATE research_schedules SET next_due=NULL WHERE id=? AND revision=? AND receipt_hash=?", (identifier, head["revision"], head["receipt_hash"]))
        return {"id": identifier, "dispatched": False, "reason": "ended"}
    if manual is None and (head["state"] != "active" or head["next_due"] is None or head["next_due"] > now):
        return {"id": identifier, "dispatched": False, "reason": "not_due"}
    due = now if manual else _next(config, now, current=True)
    slot = "manual:"+manual if manual else "interval:"+str(head["revision"])+":"+format(due, ".6f")
    failure = None
    try:
        _verify_inputs(store, config)
    except ERRORS:
        failure = "Scheduled source or project evidence could not be verified; inspect the saved inputs."
    identifier_job = None
    with store.connect() as db:
        db.execute("BEGIN IMMEDIATE")
        current = db.execute("SELECT revision,receipt_hash,state,next_due FROM research_schedules WHERE id=?", (identifier,)).fetchone()
        if current["revision"] != head["revision"] or current["receipt_hash"] != head["receipt_hash"]:
            return {"id": identifier, "dispatched": False, "reason": "changed"}
        previous = db.execute("SELECT job_id,status FROM research_schedule_dispatches WHERE schedule_id=? AND slot_key=?", (identifier, slot)).fetchone()
        if previous is not None:
            return {"id": identifier, "dispatched": False, "job_id": previous["job_id"], "reason": "already_dispatched", "dispatch_status": previous["status"]}
        if manual is None and (current["state"] != "active" or current["next_due"] is None or current["next_due"] > now):
            return {"id": identifier, "dispatched": False, "reason": "not_due"}
        overlap = db.execute("SELECT j.id FROM research_schedule_dispatches d JOIN jobs j ON j.id=d.job_id WHERE d.schedule_id=? AND j.state IN ('queued','running') LIMIT 1", (identifier,)).fetchone()
        status = "blocked_inputs" if failure else "skipped_overlap" if overlap else "dispatched"
        if status == "dispatched" and db.execute("SELECT count(*) FROM jobs WHERE state IN ('queued','running')").fetchone()[0] >= 100:
            status, failure = "blocked_capacity", "Local queue is full; this occurrence was not queued."
        stamp = utcnow()
        if status == "dispatched":
            identifier_job = uuid.uuid4().hex
            payload = canonical(config["payload"]).decode()
            db.execute("INSERT INTO jobs(id,created_at,updated_at,state,due,action,payload,payload_hash,attempts,max_attempts) VALUES(?,?,?,?,?,?,?,?,?,?)",
                       (identifier_job, stamp, stamp, "queued", now, OPERATIONS[config["operation"]], payload, digest(config["payload"]), 0, config["max_attempts"]))
        db.execute("INSERT INTO research_schedule_dispatches VALUES(?,?,?,?,?,?,?,?,?,?)",
                   (uuid.uuid4().hex, identifier, head["revision"], slot, due, stamp, "manual" if manual else "interval", status, identifier_job, failure))
        if manual is None:
            next_due = due+config["interval_seconds"]
            if end is not None and next_due >= end: next_due = None
            db.execute("UPDATE research_schedules SET next_due=?,updated_at=?,last_error=? WHERE id=?", (next_due, stamp, failure, identifier))
        elif failure:
            db.execute("UPDATE research_schedules SET last_error=?,updated_at=? WHERE id=?", (failure, stamp, identifier))
        db.execute("""DELETE FROM research_schedule_dispatches WHERE schedule_id=?
            AND id NOT IN (SELECT id FROM research_schedule_dispatches WHERE schedule_id=? ORDER BY rowid DESC LIMIT ?)
            AND (job_id IS NULL OR job_id NOT IN (SELECT id FROM jobs WHERE state IN ('queued','running')))""", (identifier, identifier, MAX_HISTORY))
        db.execute("INSERT INTO audit(created_at,action,detail) VALUES(?,?,?)", (stamp, "research_schedule.dispatch", json.dumps({"id": identifier, "revision": head["revision"], "status": status, "job_id": identifier_job})))
    return {"id": identifier, "dispatched": identifier_job is not None, "job_id": identifier_job or (overlap[0] if overlap else None), "dispatch_status": status,
            "schedule": get(store, identifier, now=now)}


def tick(store, *, now=None):
    """Queue at most one current occurrence per due schedule; never execute it here."""
    _tables(store)
    instant = _now(now)
    with store.connect() as db:
        identifiers = [row[0] for row in db.execute("SELECT id FROM research_schedules WHERE state='active' AND next_due IS NOT NULL AND next_due<=? ORDER BY next_due,id LIMIT 100", (instant,))]
    results = []
    for identifier in identifiers:
        try:
            results.append(_dispatch(store, identifier, instant))
        except ERRORS:
            with store.connect() as db:
                db.execute("UPDATE research_schedules SET last_error=? WHERE id=?", ("Schedule integrity verification failed; reopen the saved schedule.", identifier))
            results.append({"id": identifier, "dispatched": False, "reason": "integrity_failed"})
    return {"checked": len(results), "dispatched": sum(row["dispatched"] for row in results), "results": results}
