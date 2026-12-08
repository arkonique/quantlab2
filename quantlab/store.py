"""Immutable data snapshots and local experiment registry."""
import hashlib
import json
import os
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def utcnow():
    return datetime.now(timezone.utc).isoformat()


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode("utf-8")


def digest(value):
    return hashlib.sha256(canonical(value)).hexdigest()


class Store:
    def __init__(self, home=None):
        self.home = Path(home or os.environ.get("QUANTLAB_HOME", ROOT / ".quantlab")).resolve()
        self.home.mkdir(parents=True, exist_ok=True)
        (self.home / "blobs").mkdir(exist_ok=True)
        (self.home / "engines").mkdir(exist_ok=True)
        with self.connect() as db:
            db.executescript("""
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS connections(source_id TEXT PRIMARY KEY, sealed TEXT NOT NULL, metadata TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS datasets(id TEXT PRIMARY KEY, metadata TEXT NOT NULL, raw_hash TEXT NOT NULL, records_hash TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS experiments(id TEXT PRIMARY KEY, receipt TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS workflows(id TEXT PRIMARY KEY, receipt TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS scripts(id TEXT PRIMARY KEY, receipt TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS security_views(id TEXT PRIMARY KEY, metadata TEXT NOT NULL, payload_hash TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS reference_reports(id TEXT PRIMARY KEY, metadata TEXT NOT NULL, payload_hash TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY AUTOINCREMENT, created_at TEXT NOT NULL, action TEXT NOT NULL, detail TEXT NOT NULL);
            """)

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.home / "registry.sqlite3", timeout=15)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    def audit(self, action, detail):
        with self.connect() as db:
            db.execute("INSERT INTO audit(created_at,action,detail) VALUES(?,?,?)", (utcnow(), action, json.dumps(detail)))

    def setting(self, key, default=None):
        with self.connect() as db:
            row = db.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
        return json.loads(row[0]) if row else default

    def set_setting(self, key, value):
        with self.connect() as db:
            db.execute("INSERT OR REPLACE INTO settings VALUES(?,?)", (key, json.dumps(value)))

    def save_connection(self, source_id, credentials, entitlement):
        from .vault import seal
        metadata = dict(source_id=source_id, configured=True, credential_names=sorted(credentials), entitlement=entitlement, updated_at=utcnow())
        encrypted = seal(credentials)
        with self.connect() as db:
            db.execute("INSERT OR REPLACE INTO connections VALUES(?,?,?)", (source_id, encrypted, json.dumps(metadata)))
        self.audit("connection.saved", {"source_id": source_id, "credential_names": sorted(credentials)})
        return metadata

    def connections(self):
        with self.connect() as db:
            return [json.loads(row[0]) for row in db.execute("SELECT metadata FROM connections ORDER BY source_id")]

    def credentials(self, source_id):
        from .vault import unseal
        with self.connect() as db:
            row = db.execute("SELECT sealed FROM connections WHERE source_id=?", (source_id,)).fetchone()
        return unseal(row[0]) if row else {}

    def remove_connection(self, source_id):
        with self.connect() as db:
            db.execute("DELETE FROM connections WHERE source_id=?", (source_id,))
        self.audit("connection.removed", {"source_id": source_id})

    def blob(self, value):
        payload = canonical(value)
        sha = hashlib.sha256(payload).hexdigest()
        target = self.home / "blobs" / (sha + ".json")
        temporary = self.home / "blobs" / (".tmp-" + uuid.uuid4().hex)
        try:
            with temporary.open("xb") as stream:
                stream.write(payload)
                stream.flush()
                os.fsync(stream.fileno())
            try:
                # Atomic no-overwrite publication: another reader never sees a
                # partially written snapshot. State storage requires hard-link support.
                os.link(temporary, target)
            except FileExistsError:
                if hashlib.sha256(target.read_bytes()).hexdigest() != sha:
                    raise RuntimeError("Snapshot integrity failure: " + sha)
        finally:
            temporary.unlink(missing_ok=True)
        return sha

    def read_blob(self, sha):
        if len(sha) != 64 or any(c not in "0123456789abcdef" for c in sha):
            raise ValueError("Invalid snapshot hash")
        payload = (self.home / "blobs" / (sha + ".json")).read_bytes()
        if hashlib.sha256(payload).hexdigest() != sha:
            raise RuntimeError("Snapshot integrity failure: " + sha)
        return json.loads(payload)

    def archive_engine(self, executable):
        """Keep the exact executable that a run will use, independent of later builds."""
        executable = Path(executable)
        payload = executable.read_bytes()
        sha = hashlib.sha256(payload).hexdigest()
        target = self.home / "engines" / (sha + executable.suffix)
        temporary = self.home / "engines" / (".tmp-" + uuid.uuid4().hex)
        try:
            with temporary.open("xb") as stream:
                stream.write(payload)
                stream.flush()
                os.fsync(stream.fileno())
            try:
                os.link(temporary, target)
            except FileExistsError:
                if hashlib.sha256(target.read_bytes()).hexdigest() != sha:
                    raise RuntimeError("Archived engine integrity failure")
        finally:
            temporary.unlink(missing_ok=True)
        return target, sha

    def archived_engine(self, sha):
        if not isinstance(sha, str) or len(sha) != 64 or any(c not in "0123456789abcdef" for c in sha):
            raise ValueError("Invalid engine hash")
        suffix = ".exe" if os.name == "nt" else ""
        path = self.home / "engines" / (sha + suffix)
        if not path.is_file():
            return None
        if hashlib.sha256(path.read_bytes()).hexdigest() != sha:
            raise RuntimeError("Archived engine integrity failure")
        return path

    def save_dataset(self, fetched, name=None, *, allow_empty=False):
        records = fetched["records"]
        listing_schema = (allow_empty is True and fetched.get("source_id")=="alpha_listings" and fetched.get("provenance",{}).get("schema_validated") is True)
        valid_empty = (allow_empty is True and fetched.get("provenance",{}).get("schema_validated") is True
                       and fetched.get("provenance",{}).get("validated_empty_response") is True)
        # A schema-valid response can contain only conflicting rows. Preserve
        # that raw/quarantine evidence without calling it an empty universe.
        quarantine_only = listing_schema and isinstance(fetched.get("quarantined_records"),list) and bool(fetched["quarantined_records"])
        if not isinstance(records, list) or (not records and not (valid_empty or quarantine_only)):
            raise ValueError("Provider returned no normalized observations; no dataset saved")
        if len(records) > 200000:
            raise ValueError("Snapshot exceeds 200,000 observation local limit")
        raw_hash = self.blob(fetched.get("raw"))
        records_hash = self.blob(records)
        missing_available = sum(not row.get("available_at") for row in records)
        warnings = list(fetched.get("warnings", []))
        if missing_available:
            warnings.append(f"{missing_available} observations lack a verified publication time; historical as-of queries exclude them.")
        metadata = dict(id=uuid.uuid4().hex, name=name or fetched["source_id"], source_id=fetched["source_id"], created_at=utcnow(), fetched_at=fetched.get("fetched_at", utcnow()), count=len(records), raw_hash=raw_hash, records_hash=records_hash, request=fetched.get("request", {}), warnings=warnings, simulated=bool(fetched.get("simulated", False)))
        metadata["provenance"] = fetched.get("provenance", {})
        if not records and quarantine_only:
            metadata["quarantine_only"] = True
        if "quarantined_records" in fetched:
            quarantined = fetched["quarantined_records"]
            if not isinstance(quarantined,list) or len(quarantined)>200000:
                raise ValueError("Quarantined observations must be a bounded list")
            metadata["quarantine_hash"] = self.blob(quarantined)
            metadata["quarantine_count"] = len(quarantined)
        with self.connect() as db:
            db.execute("INSERT INTO datasets VALUES(?,?,?,?)", (metadata["id"], json.dumps(metadata), raw_hash, records_hash))
        self.audit("dataset.saved", {"id": metadata["id"], "records_hash": records_hash})
        return metadata

    def datasets(self):
        with self.connect() as db:
            return [json.loads(row[0]) for row in db.execute("SELECT metadata FROM datasets ORDER BY rowid DESC")]

    def dataset(self, dataset_id, as_of=None):
        with self.connect() as db:
            row = db.execute("SELECT metadata,records_hash,raw_hash FROM datasets WHERE id=?", (dataset_id,)).fetchone()
        if row is None:
            raise KeyError("Dataset not found")
        metadata = json.loads(row[0])
        if metadata.get("id") != dataset_id or metadata.get("records_hash") != row[1] or metadata.get("raw_hash") != row[2]:
            raise RuntimeError("Dataset registry integrity failure")
        records = self.read_blob(row[1])
        if as_of:
            from .data_engineering import asof_records
            records = asof_records(records, as_of)
        result = {"dataset": metadata, "records": records}
        if metadata.get("quarantine_hash"):
            result["quarantined_records"] = self.read_blob(metadata["quarantine_hash"])
        return result

    def dataset_raw(self, dataset_id):
        snapshot = self.dataset(dataset_id)
        metadata = snapshot["dataset"]
        return {"dataset": metadata, "raw": self.read_blob(metadata["raw_hash"])}

    def save_experiment(self, receipt):
        receipt = dict(receipt)
        receipt.setdefault("id", uuid.uuid4().hex)
        receipt.setdefault("created_at", utcnow())
        receipt["receipt_hash"] = digest(receipt)
        with self.connect() as db:
            db.execute("INSERT INTO experiments VALUES(?,?)", (receipt["id"], json.dumps(receipt, allow_nan=False)))
        self.audit("experiment.saved", {"id": receipt["id"], "receipt_hash": receipt["receipt_hash"]})
        return receipt

    def experiments(self):
        with self.connect() as db:
            return [json.loads(row[0]) for row in db.execute("SELECT receipt FROM experiments ORDER BY rowid DESC")]

    def experiment(self, experiment_id):
        with self.connect() as db:
            row = db.execute("SELECT receipt FROM experiments WHERE id=?", (experiment_id,)).fetchone()
        if row is None:
            raise KeyError("Experiment not found")
        receipt = json.loads(row[0])
        unsigned = {key: value for key, value in receipt.items() if key != "receipt_hash"}
        if digest(unsigned) != receipt["receipt_hash"]:
            raise RuntimeError("Experiment receipt integrity failure")
        return receipt

    def save_workflow(self, receipt):
        receipt = dict(receipt, id=uuid.uuid4().hex, created_at=utcnow())
        receipt["receipt_hash"] = digest(receipt)
        with self.connect() as db:
            db.execute("INSERT INTO workflows VALUES(?,?)", (receipt["id"], json.dumps(receipt, allow_nan=False)))
        self.audit("workflow.saved", {"id": receipt["id"], "status": receipt["status"]})
        return receipt

    def save_script(self, receipt):
        receipt = dict(receipt, id=uuid.uuid4().hex, created_at=utcnow())
        receipt["receipt_hash"] = digest(receipt)
        with self.connect() as db:
            db.execute("INSERT INTO scripts VALUES(?,?)",(receipt["id"],json.dumps(receipt,allow_nan=False)))
        self.audit("script.saved" if receipt.get("status") == "draft" else "script.completed",{"id":receipt["id"],"status":receipt.get("status"),"receipt_hash":receipt["receipt_hash"]})
        return receipt

    def scripts(self):
        with self.connect() as db:
            return [json.loads(row[0]) for row in db.execute("SELECT receipt FROM scripts ORDER BY rowid DESC LIMIT 100")]

    def save_security_view(self, payload):
        view=payload["view"]
        metadata={"id":uuid.uuid4().hex,"created_at":utcnow(),"status":view["status"],"effective_date":view["effective_date"],"knowledge_as_of":view.get("knowledge_as_of"),"policy":view["policy"],"view_hash":view["view_hash"],"engine":view["engine"],"coverage":view["coverage"],"counts":{name:len(view[name]) for name in ("universe","delisted","quarantined","exceptions")},"payload_hash":self.blob(payload)}
        metadata["receipt_hash"]=digest(metadata)
        with self.connect() as db:
            db.execute("INSERT INTO security_views VALUES(?,?,?)",(metadata["id"],json.dumps(metadata,allow_nan=False),metadata["payload_hash"]))
        self.audit("security_view.saved",{"id":metadata["id"],"view_hash":metadata["view_hash"],"receipt_hash":metadata["receipt_hash"]})
        return metadata

    def security_views(self):
        with self.connect() as db:
            return [json.loads(row[0]) for row in db.execute("SELECT metadata FROM security_views ORDER BY rowid DESC LIMIT 100")]

    def security_view(self, identifier):
        with self.connect() as db:
            row=db.execute("SELECT metadata,payload_hash FROM security_views WHERE id=?",(identifier,)).fetchone()
        if row is None:raise KeyError("Security view not found")
        metadata=json.loads(row[0])
        if digest({k:v for k,v in metadata.items() if k!="receipt_hash"})!=metadata["receipt_hash"] or metadata["payload_hash"]!=row[1]:
            raise RuntimeError("Security view receipt integrity failure")
        payload=self.read_blob(row[1])
        view=payload["view"]
        if digest({k:v for k,v in view.items() if k!="view_hash"})!=view["view_hash"] or view["view_hash"]!=metadata["view_hash"]:
            raise RuntimeError("Security view content integrity failure")
        return {"receipt":metadata,**payload}

    def workflows(self):
        with self.connect() as db:
            return [json.loads(row[0]) for row in db.execute("SELECT receipt FROM workflows ORDER BY rowid DESC")]

    def save_reference_report(self,kind,payload):
        result=payload["result"]
        metadata={"id":uuid.uuid4().hex,"kind":kind,"created_at":utcnow(),
                  "status":result.get("status","partial" if result.get("quarantined") else "ready"),
                  "result_hash":digest(result),"counts":{key:len(value) for key,value in result.items() if isinstance(value,list)},
                  "payload_hash":self.blob(payload)}
        metadata["receipt_hash"]=digest(metadata)
        with self.connect() as db:
            db.execute("INSERT INTO reference_reports VALUES(?,?,?)",(metadata["id"],json.dumps(metadata,allow_nan=False),metadata["payload_hash"]))
        self.audit("reference_report.saved",{"id":metadata["id"],"kind":kind,"result_hash":metadata["result_hash"]})
        return metadata

    def reference_reports(self):
        with self.connect() as db:
            reports=[json.loads(row[0]) for row in db.execute("SELECT metadata FROM reference_reports ORDER BY rowid DESC LIMIT 100")]
        for report in reports:
            if digest({k:v for k,v in report.items() if k!="receipt_hash"})!=report.get("receipt_hash"):
                raise RuntimeError("Reference report receipt integrity failure")
        return reports

    def reference_report(self,identifier):
        with self.connect() as db:
            row=db.execute("SELECT metadata,payload_hash FROM reference_reports WHERE id=?",(identifier,)).fetchone()
        if row is None:raise KeyError("Reference report not found")
        metadata=json.loads(row[0])
        if digest({k:v for k,v in metadata.items() if k!="receipt_hash"})!=metadata["receipt_hash"] or metadata["payload_hash"]!=row[1]:
            raise RuntimeError("Reference report receipt integrity failure")
        payload=self.read_blob(row[1])
        if digest(payload["result"])!=metadata["result_hash"]:raise RuntimeError("Reference report result integrity failure")
        return {"receipt":metadata,**payload}

    def workflow(self, workflow_id):
        with self.connect() as db:
            row = db.execute("SELECT receipt FROM workflows WHERE id=?", (workflow_id,)).fetchone()
        if row is None:
            raise KeyError("Workflow not found")
        receipt = json.loads(row[0])
        if digest({key: value for key, value in receipt.items() if key != "receipt_hash"}) != receipt["receipt_hash"]:
            raise RuntimeError("Workflow receipt integrity failure")
        return receipt
