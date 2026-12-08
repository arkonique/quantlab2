"""Persistent, local-only paper/data/model health checks and alert lifecycle."""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import re
import threading
import time
import uuid

from .store import canonical, digest, utcnow

_SOURCE_BYTES=Path(__file__).read_bytes()
_SOURCE_HASH=hashlib.sha256(_SOURCE_BYTES).hexdigest()


def _instant(value):
    if not isinstance(value,str) or len(value)>64:raise ValueError("Use an ISO timestamp with timezone")
    try:result=datetime.fromisoformat(value.replace("Z","+00:00"))
    except ValueError:raise ValueError("Use an ISO timestamp with timezone") from None
    if result.tzinfo is None:raise ValueError("Timestamp requires a timezone")
    return result.astimezone(timezone.utc)


def _number(value,lo,hi,name):
    if type(value) not in (float,int) or not math.isfinite(value) or not lo<=value<=hi:raise ValueError(name+" outside supported bounds")
    return value


class Monitoring:
    def __init__(self,service):
        self.service=service;self.store=service.store
        with self.store.connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS monitor_rules(id TEXT PRIMARY KEY, kind TEXT NOT NULL, body TEXT NOT NULL, body_hash TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL, next_due REAL NOT NULL, owner TEXT, lease REAL);
                CREATE TABLE IF NOT EXISTS monitor_evaluations(id TEXT PRIMARY KEY, rule_id TEXT NOT NULL, created_at TEXT NOT NULL, payload_hash TEXT NOT NULL, receipt_hash TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS monitor_alerts(id TEXT PRIMARY KEY, rule_id TEXT NOT NULL, fingerprint TEXT NOT NULL UNIQUE, code TEXT NOT NULL, severity TEXT NOT NULL, message TEXT NOT NULL, detail TEXT NOT NULL, first_seen TEXT NOT NULL, last_seen TEXT NOT NULL, acknowledged_at TEXT, resolved_at TEXT, evaluation_id TEXT NOT NULL);
            """)

    @staticmethod
    def _decode(row):
        body=json.loads(row["body"])
        if digest(body)!=row["body_hash"]:raise RuntimeError("Monitoring rule integrity failure")
        return {"id":row["id"],"kind":row["kind"],"created_at":row["created_at"],"updated_at":row["updated_at"],**body}

    def rules(self):
        with self.store.connect() as db:rows=db.execute("SELECT * FROM monitor_rules ORDER BY created_at,id").fetchall()
        return [self._decode(row) for row in rows]

    def _save(self,identifier,kind,body):
        stamp=utcnow()
        with self.store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            prior=db.execute("SELECT kind FROM monitor_rules WHERE id=?",(identifier,)).fetchone()
            if prior and prior[0]!=kind:raise ValueError("Monitoring rule kind cannot change")
            if not prior and db.execute("SELECT COUNT(*) FROM monitor_rules").fetchone()[0]>=50:raise ValueError("At most50 local monitoring rules")
            db.execute("INSERT INTO monitor_rules VALUES(?,?,?,?,?,?,?,NULL,NULL) ON CONFLICT(id) DO UPDATE SET body=excluded.body,body_hash=excluded.body_hash,updated_at=excluded.updated_at,next_due=excluded.next_due",
                       (identifier,kind,canonical(body).decode(),digest(body),stamp,stamp,time.time()))
        self.store.audit("monitor.rule_saved",{"id":identifier,"kind":kind,"body_hash":digest(body)})
        return next(rule for rule in self.rules() if rule["id"]==identifier)

    def save_account(self,body):
        allowed={"action","account_id","enabled","interval_seconds","drawdown_limit","concentration_limit","max_quote_age_seconds","auto_mark"}
        if set(body)-allowed:raise ValueError("Unexpected account monitor controls")
        from .paper import account
        detail=account(self.store,body.get("account_id"))
        default_age=max(1,detail["account"].get("policy",{}).get("max_quote_age_days",7)*86400)
        values={"account_id":body["account_id"],"enabled":body.get("enabled",True),"auto_mark":body.get("auto_mark",True),
                "interval_seconds":body.get("interval_seconds",60),"drawdown_limit":body.get("drawdown_limit",.2),
                "concentration_limit":body.get("concentration_limit",.6),"max_quote_age_seconds":body.get("max_quote_age_seconds",default_age)}
        if type(values["enabled"]) is not bool or type(values["auto_mark"]) is not bool:raise ValueError("enabled/auto_mark must be boolean")
        if type(values["interval_seconds"]) is not int:raise ValueError("Interval must be integer seconds")
        _number(values["interval_seconds"],30,86400,"interval_seconds")
        _number(values["drawdown_limit"],.000001,1,"drawdown_limit");_number(values["concentration_limit"],.000001,1,"concentration_limit")
        _number(values["max_quote_age_seconds"],1,3660*86400,"max_quote_age_seconds")
        return self._save("account-"+body["account_id"],"account",values)

    def save_model(self,body):
        allowed={"action","rule_id","name","method","reference_dataset_id","current_source_id","field","psi_threshold","min_samples","interval_seconds","enabled","max_data_age_seconds"}
        if set(body)-allowed:raise ValueError("Unexpected model monitor controls")
        from .native import METHODS
        values={k:body.get(k) for k in ("name","method","reference_dataset_id","current_source_id")}
        if not isinstance(values["name"],str) or not 1<=len(values["name"].strip())<=100:raise ValueError("Give the model monitor a name of at most100 characters")
        if values["method"] not in METHODS:raise ValueError("Choose a registered model method")
        self.store.dataset(values["reference_dataset_id"])
        if not isinstance(values["current_source_id"],str) or not 1<=len(values["current_source_id"])<=100:raise ValueError("Choose a current dataset source identity")
        values.update(field=body.get("field","close"),psi_threshold=body.get("psi_threshold",.2),min_samples=body.get("min_samples",20),interval_seconds=body.get("interval_seconds",300),enabled=body.get("enabled",True),max_data_age_seconds=body.get("max_data_age_seconds",259200))
        if not isinstance(values["field"],str) or not 1<=len(values["field"])<=100:raise ValueError("Choose an explicit numeric field")
        if type(values["enabled"]) is not bool or type(values["min_samples"]) is not int or type(values["interval_seconds"]) is not int:raise ValueError("Invalid monitor flag/sample/interval type")
        _number(values["psi_threshold"],.000001,100,"psi_threshold");_number(values["min_samples"],2,10000,"min_samples");_number(values["interval_seconds"],30,86400,"interval_seconds")
        _number(values["max_data_age_seconds"],1,3660*86400,"max_data_age_seconds")
        identifier=body.get("rule_id") or uuid.uuid4().hex
        if not isinstance(identifier,str) or not 1<=len(identifier)<=100:raise ValueError("Invalid monitor identifier")
        return self._save(identifier,"model",values)

    def summary(self):
        rules=self.rules()
        with self.store.connect() as db:
            alerts=[]
            for row in db.execute("SELECT * FROM monitor_alerts ORDER BY resolved_at IS NOT NULL, last_seen DESC LIMIT 200"):
                item=dict(row);item["detail"]=json.loads(item["detail"]);item["acknowledged"]=item["acknowledged_at"] is not None
                rule=next((r for r in rules if r["id"]==item["rule_id"]),{})
                item["account_id"]=rule.get("account_id");alerts.append(item)
            evaluations=[dict(row) for row in db.execute("SELECT * FROM monitor_evaluations ORDER BY created_at DESC LIMIT 50")]
        return {"rules":rules,"alerts":alerts,"evaluations":evaluations,"worker":{**self.store.setting("monitor_worker",{}),"local_only":True,"requires_running_service":True}}

    def dispatch(self,body):
        if not isinstance(body,dict):raise ValueError("Monitoring request must be an object")
        action=body.get("action")
        if action=="save_account_rule":return self.save_account(body)
        if action=="save_model_rule":return self.save_model(body)
        if action=="evaluate":
            if set(body)-{"action","account_id"}:raise ValueError("Evaluate accepts optional account_id")
            return {"evaluations":[self.evaluate(r) for r in self.rules() if r["enabled"] and (not body.get("account_id") or r.get("account_id")==body["account_id"])]}
        if action=="acknowledge":
            if set(body)-{"action","alert_id"}:raise ValueError("Acknowledge accepts alert_id")
            with self.store.connect() as db:
                if not db.execute("UPDATE monitor_alerts SET acknowledged_at=COALESCE(acknowledged_at,?) WHERE id=?",(utcnow(),body.get("alert_id"))).rowcount:raise KeyError("Alert not found")
            self.store.audit("monitor.alert_acknowledged",{"id":body["alert_id"]});return {"acknowledged":True,"alert_id":body["alert_id"]}
        if action=="disable_rule":
            if set(body)-{"action","rule_id"}:raise ValueError("Disable accepts rule_id")
            rule=next((r for r in self.rules() if r["id"]==body.get("rule_id")),None)
            if not rule:raise KeyError("Monitor rule not found")
            values={k:v for k,v in rule.items() if k not in {"id","kind","created_at","updated_at"}};values["enabled"]=False
            result=self._save(rule["id"],rule["kind"],values)
            with self.store.connect() as db:db.execute("UPDATE monitor_alerts SET resolved_at=? WHERE rule_id=? AND resolved_at IS NULL",(utcnow(),rule["id"]))
            return result
        if action=="replay":return self.replay(body.get("evaluation_id"))
        raise ValueError("Monitoring action: save_account_rule, save_model_rule, evaluate, acknowledge, disable_rule or replay")

    def _account_inputs(self,rule,instant):
        from . import paper
        detail=paper.account(self.store,rule["account_id"]);auto_error=None
        if rule["auto_mark"]:
            # Unchanged observations need no new paper receipt. A fresh local
            # source snapshot can advance valuations; this never fetches data.
            instruments=detail["account"].get("instruments",{})
            quotes=detail.get("quotes",{});changed=False
            open_ids={p.get("instrument_id",p.get("symbol")) for p in detail["positions"]}
            snapshots=self.store.datasets()
            for key,item in instruments.items():
                if key not in open_ids:continue
                if item["source_id"]=="manual":continue
                previous=quotes.get(item["instrument_id"],{}).get("dataset_identity",{}).get("fetched_at")
                for metadata in snapshots:
                    if metadata["source_id"]!=item["source_id"] or _instant(metadata["fetched_at"])>instant:continue
                    if previous and _instant(metadata["fetched_at"])<=_instant(previous):continue
                    if paper._request_symbol(metadata) in (None,item["source_symbol"]):changed=True;break
                if changed:break
            if changed:
                try:
                    paper.dispatch(self.store,{"action":"mark","account_id":rule["account_id"],"expected_revision":detail["revision"],"request_id":"monitor-"+uuid.uuid4().hex,"latest_saved":True,"as_of":instant.isoformat()})
                    detail=paper.account(self.store,rule["account_id"])
                except (ValueError,RuntimeError,KeyError) as exc:auto_error=str(exc)
        state=detail["state"];positions=detail.get("positions",state.get("positions",[]))
        if isinstance(positions,dict):positions=[{"symbol":key,**value} for key,value in positions.items()]
        nav=[row["unit_nav"] for row in state.get("unit_nav_history",[]) if row.get("unit_nav") is not None] or [1,state.get("unit_nav",1)]
        ages={};quotes=detail.get("quotes",{})
        for position in positions:
            key=position.get("instrument_id",position.get("symbol"));quote=quotes.get(key,{})
            if quote.get("as_of"):
                stamp=quote["as_of"]
                # Daily source bars retain a date-only observation, without
                # inventing an exchange close or original publication time.
                observed=datetime.fromisoformat(stamp).replace(tzinfo=timezone.utc) if len(stamp)==10 else _instant(stamp)
                ages[key]=max(0,(instant-observed).total_seconds())
        params={"unit_nav_history":nav,"position_values":{p.get("instrument_id",p.get("symbol")):p["market_value"] for p in positions},"equity":state["equity"],"quote_ages":ages,
                **{key:rule[key] for key in ("drawdown_limit","concentration_limit","max_quote_age_seconds")}}
        inputs={"account_id":rule["account_id"],"revision":detail["revision"],"latest_receipt_id":detail.get("latest_receipt_id"),"quotes_hash":digest(quotes),"automatic_mark_error":auto_error}
        extras=[]
        if auto_error:extras.append({"code":"automatic_mark_unavailable","severity":"warning","message":"Automatic valuation could not use a newer eligible saved snapshot: "+auto_error})
        for position in positions:
            key=position.get("instrument_id",position.get("symbol"));quote=quotes.get(key,{})
            if key not in ages:extras.append({"code":"missing_quote_time","symbol":key,"severity":"critical","message":"Position lacks a verified price-observation timestamp"})
            if quote.get("manual") or quote.get("source_kind")=="manual":extras.append({"code":"manual_price","symbol":key,"severity":"warning","message":"Valuation uses an explicitly declared manual price"})
            for flag in ("simulated","delayed","frozen"):
                if quote.get(flag):extras.append({"code":flag+"_price","symbol":key,"severity":"warning","message":"Source identifies this price as "+flag})
            if "not independently encoded" in quote.get("currency_basis",""):extras.append({"code":"currency_assertion","symbol":key,"severity":"warning","message":"Price currency is an account source assertion; the source response does not independently identify it"})
        return params,inputs,extras

    def _model_inputs(self,rule,instant):
        reference=self.store.dataset(rule["reference_dataset_id"]);self.store.read_blob(reference["dataset"]["raw_hash"])
        def identity(snapshot):
            metadata=snapshot["dataset"];request=metadata.get("request",{})
            changing={"date","start","end","from","to","start_date","end_date","fromDate","toDate","limit","offset","outputsize","apikey","api_key","token","access_token","apiKey"}
            params=request.get("params",{})
            population={key:value for key,value in params.items() if key not in changing} if isinstance(params,dict) else {}
            for key in ("symbol","series","series_id","conid","pair","currency","index"):
                if key in request:population[key]=request[key]
            labels={}
            for key in ("symbol","ticker","instrument_id","series","index","currency","unit","indicator","conid","pair","chain","price_basis","frequency","adjustment"):
                values={str(row[key]) for row in snapshot["records"] if row.get(key) is not None}
                if len(values)>1:raise ValueError("Input monitoring requires one explicit instrument/series/unit population per snapshot")
                if values:labels[key]=next(iter(values))
            url=re.sub(r"\d{4}[-_]\d{2}[-_]\d{2}","{date}",str(request.get("url","")))
            provenance=metadata.get("provenance",{})
            semantics={key:provenance[key] for key in ("currency","unit","frequency","price_basis","adjustment") if key in provenance}
            return {"source_id":metadata["source_id"],"request_population":population,"row_population":labels,"source_semantics":semantics,"source_url":url}
        population=identity(reference)
        if reference["dataset"]["source_id"]!=rule["current_source_id"]:raise ValueError("Baseline and current data must use the same declared source population")
        choices=sorted((m for m in self.store.datasets() if m["source_id"]==rule["current_source_id"] and _instant(m["fetched_at"])<=instant),key=lambda r:_instant(r["fetched_at"]),reverse=True)
        if len(choices)>1000:raise ValueError("Current monitor source search exceeds1000 snapshots")
        current=None
        for metadata in choices:
            candidate=self.store.dataset(metadata["id"])
            try:matching=identity(candidate)==population
            except ValueError:continue
            if matching:current=candidate;break
        if current is None:raise ValueError("No current saved snapshot matches the frozen baseline's instrument/series/unit population")
        self.store.read_blob(current["dataset"]["raw_hash"])
        def rows(snapshot):
            metadata=snapshot["dataset"]
            if _instant(metadata["fetched_at"])>instant:raise ValueError("Monitor source was received after evaluation")
            result=[]
            for row in snapshot["records"]:
                value=row.get(rule["field"]);stamp=row.get("event_time")
                if type(value) not in (float,int) or not math.isfinite(value) or not isinstance(stamp,str):continue
                if len(stamp)==10:day=datetime.fromisoformat(stamp).replace(tzinfo=timezone.utc)
                else:day=_instant(stamp)
                if day>instant or _instant(row.get("available_at") or metadata["fetched_at"])>instant:continue
                result.append((day.isoformat(),value))
            return sorted(result)[-100000:]
        baseline=rows(reference)
        if not baseline:raise ValueError("Baseline has no visible finite values with event timestamps")
        visible=rows(current);observations=[r for r in visible if r[0]>baseline[-1][0]]
        params={"reference_values":[r[1] for r in baseline],"current_values":[r[1] for r in observations],"psi_threshold":rule["psi_threshold"],"min_samples":rule["min_samples"],
                "quote_ages":{"model_input":max(0,(instant-_instant(visible[-1][0])).total_seconds())} if visible else {},"max_quote_age_seconds":rule["max_data_age_seconds"]}
        bindings=[]
        for snapshot in (reference,current):
            m=snapshot["dataset"];bindings.append({key:m[key] for key in ("id","source_id","raw_hash","records_hash","fetched_at")}|{"provenance_hash":digest(m.get("provenance",{})),"request_hash":digest(m.get("request",{}))})
        extras=[];experiments=[r for r in self.store.experiments() if r["method"]==rule["method"]]
        model=None
        if experiments:
            model=self.store.experiment(experiments[0]["id"]);result=model["result"]
            if result.get("accepted") is False or result.get("converged") is False or any(v is False for k,v in result.items() if k.endswith("_converged")):
                extras.append({"code":"model_rejected","severity":"critical","message":"The latest saved model run failed its numerical or fit acceptance gate"})
        else:extras.append({"code":"model_not_run","severity":"warning","message":"No saved run exists for this monitored model method"})
        return params,{"datasets":bindings,"baseline_end":baseline[-1][0],"population":population,"availability_policy":"Declared publication time when available; otherwise actual snapshot receipt. Current observations must be strictly after the frozen baseline.","model_experiment_id":model["id"] if model else None,"model_receipt_hash":model["receipt_hash"] if model else None},extras

    def evaluate(self,rule):
        now=datetime.now(timezone.utc);identifier=uuid.uuid4().hex;run=None
        try:
            params,inputs,extras=self._account_inputs(rule,now) if rule["kind"]=="account" else self._model_inputs(rule,now)
            run=self.service.run({"method":"paper_monitor","params":params,"hypothesis":"Local monitor "+rule["id"]})
            alerts=run["result"]["alerts"]+extras;status="alerting" if alerts else "healthy"
            payload={"id":identifier,"rule":rule,"evaluated_at":now.isoformat(),"status":status,"inputs":inputs,"experiment_id":run["id"],"experiment_receipt_hash":run["receipt_hash"],"diagnostics":run["result"],"alerts":alerts,"monitor_source_sha256":_SOURCE_HASH}
        except (ValueError,RuntimeError,KeyError) as exc:
            alerts=[{"code":"evaluation_unavailable","severity":"critical","message":str(exc)}]
            payload={"id":identifier,"rule":rule,"evaluated_at":now.isoformat(),"status":"error","alerts":alerts,"monitor_source_sha256":_SOURCE_HASH}
        payload["receipt_hash"]=digest(payload);sha=self.store.blob(payload)
        with self.store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("INSERT INTO monitor_evaluations VALUES(?,?,?,?,?)",(identifier,rule["id"],now.isoformat(),sha,payload["receipt_hash"]))
            current_rule=db.execute("SELECT body_hash FROM monitor_rules WHERE id=?",(rule["id"],)).fetchone()
            latest=db.execute("SELECT id FROM monitor_evaluations WHERE rule_id=? ORDER BY created_at DESC,id DESC LIMIT 1",(rule["id"],)).fetchone()
            body={key:value for key,value in rule.items() if key not in {"id","kind","created_at","updated_at"}}
            if current_rule is None or current_rule[0]!=digest(body) or latest[0]!=identifier:
                return {"id":identifier,"evaluated_at":now.isoformat(),"status":"superseded","rule_id":rule["id"],"alerts":[],"receipt_hash":payload["receipt_hash"]}
            active=[]
            for item in alerts:
                fingerprint=digest({"rule_id":rule["id"],"code":item["code"],"symbol":item.get("symbol")});active.append(fingerprint)
                db.execute("""INSERT INTO monitor_alerts VALUES(?,?,?,?,?,?,?,?,?,NULL,NULL,?)
                    ON CONFLICT(fingerprint) DO UPDATE SET severity=excluded.severity,message=excluded.message,detail=excluded.detail,last_seen=excluded.last_seen,
                    acknowledged_at=CASE WHEN monitor_alerts.resolved_at IS NOT NULL THEN NULL ELSE monitor_alerts.acknowledged_at END,resolved_at=NULL,evaluation_id=excluded.evaluation_id""",
                    (uuid.uuid4().hex,rule["id"],fingerprint,item["code"],item.get("severity","warning"),item["message"],canonical(item).decode(),now.isoformat(),now.isoformat(),identifier))
            if payload["status"]!="error":
                old=db.execute("SELECT id,fingerprint FROM monitor_alerts WHERE rule_id=? AND resolved_at IS NULL",(rule["id"],)).fetchall()
                for entry in old:
                    if entry["fingerprint"] not in active:db.execute("UPDATE monitor_alerts SET resolved_at=? WHERE id=?",(now.isoformat(),entry["id"]))
        return {key:payload[key] for key in ("id","evaluated_at","status","alerts","receipt_hash")}|{"rule_id":rule["id"],"experiment_id":run["id"] if run else None}

    def replay(self,identifier):
        with self.store.connect() as db:row=db.execute("SELECT * FROM monitor_evaluations WHERE id=?",(identifier,)).fetchone()
        if row is None:raise KeyError("Monitor evaluation not found")
        payload=self.store.read_blob(row["payload_hash"])
        if digest({k:v for k,v in payload.items() if k!="receipt_hash"})!=row["receipt_hash"]:raise RuntimeError("Monitoring evaluation integrity failure")
        inputs=payload.get("inputs",{})
        if inputs.get("latest_receipt_id"):
            from .paper import replay
            if not replay(self.store,{"receipt_id":inputs["latest_receipt_id"]})["matches"]:raise RuntimeError("Monitored paper ledger replay mismatch")
        for binding in inputs.get("datasets",[]):
            current=self.store.dataset(binding["id"])["dataset"];self.store.read_blob(binding["raw_hash"])
            computed={**current,"provenance_hash":digest(current.get("provenance",{})),"request_hash":digest(current.get("request",{}))}
            if any(computed[k]!=v for k,v in binding.items()):raise RuntimeError("Monitoring source identity changed")
        if inputs.get("model_experiment_id") and self.store.experiment(inputs["model_experiment_id"])["receipt_hash"]!=inputs["model_receipt_hash"]:
            raise RuntimeError("Monitored model receipt identity changed")
        if payload.get("experiment_id"):
            experiment=self.store.experiment(payload["experiment_id"])
            if experiment["receipt_hash"]!=payload["experiment_receipt_hash"]:raise RuntimeError("Monitoring experiment identity changed")
            result=self.service.reproduce(payload["experiment_id"])
            if not result["matches"]:raise RuntimeError("Monitoring native replay mismatch")
        return {"id":identifier,"matches":True,"status":payload["status"],"receipt_hash":payload["receipt_hash"]}

    def tick(self):
        now=time.time();owner=uuid.uuid4().hex;claimed=[]
        with self.store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            for row in db.execute("SELECT * FROM monitor_rules WHERE next_due<=? AND (lease IS NULL OR lease<?) ORDER BY next_due",(now,now)).fetchall():
                rule=self._decode(row)
                if not rule["enabled"]:continue
                if len(claimed)>=10:break
                db.execute("UPDATE monitor_rules SET owner=?,lease=?,next_due=? WHERE id=?",(owner,now+180,now+rule["interval_seconds"],rule["id"]));claimed.append(rule)
        results=[]
        for rule in claimed:
            try:results.append(self.evaluate(rule))
            finally:
                with self.store.connect() as db:db.execute("UPDATE monitor_rules SET owner=NULL,lease=NULL WHERE id=? AND owner=?",(rule["id"],owner))
        self.store.set_setting("monitor_worker",{"last_tick":utcnow(),"checked_rules":len(results),"state":"running"})
        return {"evaluations":results}


def start_worker(service):
    manager=Monitoring(service);stop=threading.Event()
    def loop():
        while not stop.is_set():
            try:manager.tick()
            except Exception as exc:
                try:service.store.set_setting("monitor_worker",{"last_tick":utcnow(),"state":"error","error_type":type(exc).__name__})
                except Exception:pass
            stop.wait(5)
    threading.Thread(target=loop,name="quantlab-monitor",daemon=True).start()
    return stop
