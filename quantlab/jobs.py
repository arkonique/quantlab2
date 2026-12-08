"""Bounded local jobs with durable leases and independently retained attempts.

Execution is at least once, never an order router. A lease loss can duplicate a
research calculation; its late result cannot complete a newer owner's job.
"""
import hashlib
import json
import threading
import time
import uuid
from datetime import datetime, timezone

from .store import canonical, digest, utcnow

ACTIONS = {"run", "fetch", "pipeline", "graph_run", "script", "prepare", "run_research_script", "save_research_script", "publish_research_artifact", "validate_sources", "universe", "paper", "monitoring", "monitor_tick", "fx", "planning"}
LEASE_SECONDS = 45
HEARTBEAT_SECONDS = 10
MAX_RESULT_BYTES = 8*1024*1024


def _failure(result):
    if not isinstance(result,dict):return "Job action did not return a receipt object"
    calculation=result.get("result",result)
    for node in (result,calculation):
        if not isinstance(node,dict):continue
        flags=[key for key,value in node.items() if value is False and
               (key in {"converged","accepted","feasible"} or key.endswith("_converged") or key.endswith("_accepted"))]
        if flags or node.get("status") in {"blocked","failed","infeasible","unbounded","solver_error","limit_reached","iteration_limit_or_numerical_acceptance_failure","timeout","output_limit","infrastructure_error","artifact_error","cleanup_failed"}:
            return "Job failed numerical or workflow acceptance"+(" ("+", ".join(flags)+")" if flags else "")+"; inspect retained evidence"
    return None


class Jobs:
    def __init__(self, store):
        self.store = store
        with store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("""CREATE TABLE IF NOT EXISTS jobs(
                id TEXT PRIMARY KEY, created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
                state TEXT NOT NULL, due REAL NOT NULL, action TEXT NOT NULL,
                payload TEXT NOT NULL, payload_hash TEXT NOT NULL,
                attempts INTEGER NOT NULL, max_attempts INTEGER NOT NULL,
                owner TEXT, lease REAL, result TEXT, error TEXT, result_hash TEXT)""")
            if "result_hash" not in {row[1] for row in db.execute("PRAGMA table_info(jobs)")}:
                db.execute("ALTER TABLE jobs ADD COLUMN result_hash TEXT")
            db.execute("""CREATE TABLE IF NOT EXISTS job_attempts(
                job_id TEXT NOT NULL, attempt INTEGER NOT NULL, owner TEXT NOT NULL,
                started_at TEXT NOT NULL, finished_at TEXT, state TEXT NOT NULL,
                result TEXT, result_hash TEXT, error TEXT, diagnostics TEXT NOT NULL,
                PRIMARY KEY(job_id,attempt))""")

    def enqueue(self, specification):
        if not isinstance(specification,dict) or set(specification)-{"action","payload","run_at","max_attempts"}:
            raise ValueError("Job fields: action, payload, optional run_at and max_attempts")
        action, payload = specification.get("action"), specification.get("payload")
        attempts = specification.get("max_attempts",1)
        if not isinstance(action,str) or action not in ACTIONS or not isinstance(payload,dict):
            raise ValueError("Choose a declared research, paper or monitoring job action with object payload")
        if action == "graph_run":
            from .research_graphs import get as get_graph
            if set(payload) - {"graph_id", "revision", "expected_receipt_hash", "node_id", "dependency_mode", "previous_run_id"}:
                raise ValueError("Queued graph runs accept saved graph controls, not parameters or credentials")
            if type(payload.get("revision")) is not int or not isinstance(payload.get("expected_receipt_hash"), str):
                raise ValueError("Queued graph runs require an exact saved revision and receipt hash")
            graph = get_graph(self.store, payload.get("graph_id"), revision=payload["revision"])
            if graph["receipt"]["receipt_hash"] != payload["expected_receipt_hash"]:
                raise ValueError("Queued graph revision identity changed; reopen the saved graph")
        encoded=canonical(payload)
        if type(attempts) is not int or not 1 <= attempts <= 3 or len(encoded) > 2*1024*1024:
            raise ValueError("Jobs allow 1 to 3 attempts and at most 2 MiB of input")
        due = time.time()
        if "run_at" in specification:
            run_at=specification["run_at"]
            if not isinstance(run_at,str) or len(run_at)>64:raise ValueError("run_at must be an ISO timestamp with timezone")
            try:parsed = datetime.fromisoformat(run_at.replace("Z","+00:00"))
            except ValueError:raise ValueError("run_at must be an ISO timestamp with timezone") from None
            if parsed.tzinfo is None:raise ValueError("run_at requires a timezone")
            due = parsed.timestamp()
            if not time.time()-60 <= due <= time.time()+366*86400:
                raise ValueError("run_at must lie between now and one year from now")
        identifier, now = uuid.uuid4().hex, utcnow()
        with self.store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT COUNT(*) FROM jobs WHERE state IN ('queued','running')").fetchone()[0] >= 100:
                raise ValueError("Local queue limit is 100 outstanding jobs")
            db.execute("INSERT INTO jobs(id,created_at,updated_at,state,due,action,payload,payload_hash,attempts,max_attempts) VALUES(?,?,?,?,?,?,?,?,?,?)",
                       (identifier,now,now,"queued",due,action,encoded.decode(),digest(payload),0,attempts))
        self.store.audit("job.queued",{"id":identifier,"action":action,"payload_hash":digest(payload)})
        return self.get(identifier)

    @staticmethod
    def _decode_result(row):
        encoded=row.get("result")
        row["result"]=json.loads(encoded) if encoded is not None else None
        if encoded is not None and row.get("result_hash") is not None:
            if digest(row["result"])!=row["result_hash"]:raise RuntimeError("Job result integrity failure")
            row["result_integrity"]="verified"
        elif encoded is not None:row["result_integrity"]="legacy_unverified"
        else:row["result_integrity"]=None
        return row

    def get(self, identifier):
        with self.store.connect() as db:
            db.execute("BEGIN")
            row = db.execute("SELECT * FROM jobs WHERE id=?",(identifier,)).fetchone()
            history = db.execute("SELECT * FROM job_attempts WHERE job_id=? ORDER BY attempt",(identifier,)).fetchall()
        if row is None:raise KeyError("Job not found")
        result = dict(row)
        result["payload"] = json.loads(result["payload"])
        if digest(result["payload"]) != result["payload_hash"]:raise RuntimeError("Job payload integrity failure")
        self._decode_result(result)
        result["run_at"] = datetime.fromtimestamp(result.pop("due"),timezone.utc).isoformat()
        result["attempt_history"]=[]
        for entry in history:
            entry=self._decode_result(dict(entry));entry["diagnostics"]=json.loads(entry["diagnostics"])
            result["attempt_history"].append(entry)
        return result

    def list(self):
        with self.store.connect() as db:
            rows = db.execute("SELECT id,created_at,updated_at,state,due,action,payload_hash,attempts,max_attempts,result_hash,substr(error,1,1000) AS error FROM jobs ORDER BY rowid DESC LIMIT 100").fetchall()
        summaries=[]
        for row in rows:
            item=dict(row)
            item["run_at"]=datetime.fromtimestamp(item.pop("due"),timezone.utc).isoformat()
            summaries.append(item)
        return summaries

    def cancel(self, identifier):
        with self.store.connect() as db:
            changed = db.execute("UPDATE jobs SET state='cancelled',updated_at=? WHERE id=? AND state='queued'",(utcnow(),identifier)).rowcount
        if not changed:raise ValueError("Only queued jobs can be cancelled; an executing model retains its receipt")
        self.store.audit("job.cancelled",{"id":identifier})
        return self.get(identifier)

    def claim(self, owner):
        if not isinstance(owner,str) or not 1<=len(owner)<=128:raise ValueError("Invalid worker owner")
        integrity_failure=False;identifier=None
        with self.store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            now,stamp=time.time(),utcnow()
            expired=db.execute("SELECT * FROM jobs WHERE state='running' AND lease<?",(now,)).fetchall()
            for previous in expired:
                error="Worker lease expired; previous attempt outcome is unknown"
                state="queued" if previous["attempts"]<previous["max_attempts"] else "failed"
                db.execute("UPDATE jobs SET state=?,owner=NULL,lease=NULL,error=?,updated_at=? WHERE id=?",(state,error,stamp,previous["id"]))
                db.execute("INSERT INTO job_attempts VALUES(?,?,?,?,?,?,?,?,?,?) ON CONFLICT(job_id,attempt) DO UPDATE SET state='outcome_unknown',finished_at=excluded.finished_at,error=excluded.error,diagnostics=excluded.diagnostics",
                           (previous["id"],previous["attempts"],previous["owner"] or "unknown",previous["updated_at"],stamp,"outcome_unknown",None,None,error,json.dumps({"lease_expired":True})))
            row = db.execute("SELECT * FROM jobs WHERE state='queued' AND attempts<max_attempts AND due<=? ORDER BY due,rowid LIMIT 1",(now,)).fetchone()
            if row is not None:
                identifier=row["id"]
                try:valid=digest(json.loads(row["payload"]))==row["payload_hash"]
                except (ValueError,TypeError):valid=False
                if not valid:
                    integrity_failure=True
                    db.execute("UPDATE jobs SET state='failed',updated_at=?,error='Job payload integrity failure' WHERE id=?",(stamp,identifier))
                else:
                    db.execute("UPDATE jobs SET state='running',attempts=attempts+1,owner=?,lease=?,updated_at=?,result=NULL,result_hash=NULL WHERE id=?",(owner,now+LEASE_SECONDS,stamp,identifier))
                    db.execute("INSERT INTO job_attempts VALUES(?,?,?,?,?,?,?,?,?,?)",(identifier,row["attempts"]+1,owner,stamp,None,"running",None,None,None,"{}"))
        if integrity_failure:raise RuntimeError("Job payload integrity failure; job quarantined as failed")
        return self.get(identifier) if identifier is not None else None

    def _renew(self, identifier, owner):
        with self.store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            now=time.time()
            return bool(db.execute("UPDATE jobs SET lease=? WHERE id=? AND owner=? AND state='running' AND lease>=?",(now+LEASE_SECONDS,identifier,owner,now)).rowcount)

    def run_next(self, service):
        from .research_schedules import tick
        tick(self.store)
        owner = uuid.uuid4().hex
        job = self.claim(owner)
        if job is None:return None
        stop,lease_lost=threading.Event(),threading.Event()
        renewal_errors=[]
        def renew():
            while not stop.wait(HEARTBEAT_SECONDS):
                try:
                    if not self._renew(job["id"],owner):lease_lost.set();return
                except Exception as exc:
                    renewal_errors.append({"error_type":type(exc).__name__,"at":utcnow()})
        heartbeat=threading.Thread(target=renew,name="quantlab-job-lease",daemon=True)
        encoded,result_hash,error=None,None,None
        diagnostics={};started=False
        try:
            heartbeat.start();started=True
            result = getattr(service,job["action"])(job["payload"])
            try:
                payload=canonical(result)
                if len(payload)>MAX_RESULT_BYTES:raise ValueError("Job result exceeds 8 MiB")
                encoded=payload.decode();result_hash=hashlib.sha256(payload).hexdigest()
            except (TypeError,ValueError,OverflowError) as exc:
                # Keep immutable receipt identity, never pretend an invalid or
                # oversized result was successfully persisted.
                summary={key:result[key] for key in ("id","receipt_hash","method") if isinstance(result,dict) and isinstance(result.get(key),str)}
                summary["result_not_persisted"]=type(exc).__name__
                encoded=canonical(summary).decode();result_hash=digest(summary)
                raise ValueError("Job result could not be persisted: "+str(exc)) from None
            error=_failure(result)
        except Exception as exc:
            error=str(exc) if isinstance(exc,(ValueError,RuntimeError,KeyError)) else type(exc).__name__
            diagnostics["exception_type"]=type(exc).__name__
        finally:
            stop.set()
            if started:heartbeat.join(timeout=2)
        if renewal_errors:diagnostics["lease_renewal_errors"]=renewal_errors
        if started and heartbeat.is_alive():diagnostics["heartbeat_still_stopping"]=True
        with self.store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            now,stamp=time.time(),utcnow()
            current=db.execute("SELECT owner,state,lease FROM jobs WHERE id=?",(job["id"],)).fetchone()
            owned=bool(current and current["owner"]==owner and current["state"]=="running" and current["lease"]>=now and not lease_lost.is_set())
            previous=db.execute("SELECT diagnostics FROM job_attempts WHERE job_id=? AND attempt=?",(job["id"],job["attempts"])).fetchone()
            diagnostics={**(json.loads(previous[0]) if previous else {}),**diagnostics}
            if owned:
                state="succeeded" if error is None else ("queued" if job["attempts"]<job["max_attempts"] else "failed")
                outcome="succeeded" if error is None else "failed"
                diagnostics["retry_scheduled"]=state=="queued"
                db.execute("UPDATE jobs SET state=?,due=?,updated_at=?,owner=NULL,lease=NULL,result=?,result_hash=?,error=? WHERE id=? AND owner=? AND state='running'",
                           (state,now+30*2**job["attempts"] if state=="queued" else now,stamp,encoded,result_hash,error,job["id"],owner))
            else:
                outcome="lease_lost";diagnostics["lease_lost"]=True
                error="Worker lost its lease; late result retained as diagnostic only"+(": "+error if error else "")
                if current and current["owner"]==owner and current["state"]=="running":
                    state="queued" if job["attempts"]<job["max_attempts"] else "failed"
                    db.execute("UPDATE jobs SET state=?,updated_at=?,owner=NULL,lease=NULL,error=? WHERE id=? AND owner=?",(state,stamp,error,job["id"],owner))
            diagnostics["accepted"]=owned and error is None
            db.execute("UPDATE job_attempts SET finished_at=?,state=?,result=?,result_hash=?,error=?,diagnostics=? WHERE job_id=? AND attempt=? AND owner=?",
                       (stamp,outcome,encoded,result_hash,error,json.dumps(diagnostics),job["id"],job["attempts"],owner))
            db.execute("INSERT INTO audit(created_at,action,detail) VALUES(?,?,?)",(stamp,"job.attempt",json.dumps({"id":job["id"],"attempt":job["attempts"],"state":outcome,"accepted":diagnostics["accepted"],"error":error})))
        result=self.get(job["id"])
        result["executed_attempt"]=job["attempts"];result["attempt_outcome"]=outcome;result["attempt_accepted"]=diagnostics["accepted"]
        return result


def start_worker(service):
    queue, stop = Jobs(service.store), threading.Event()
    def loop():
        while not stop.is_set():
            try:
                if queue.run_next(service) is not None:continue
            except Exception as exc:
                try:service.store.audit("worker.failure",{"error_type":type(exc).__name__})
                except Exception:pass  # an unavailable registry must not kill the loop
            stop.wait(1)
    thread = threading.Thread(target=loop,name="quantlab-jobs",daemon=True)
    thread.start()
    return stop

