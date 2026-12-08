"""Persistent, explicitly simulated cash/share portfolios with native accounting.

No broker orders or network requests are made here. Observations are immutable
saved datasets or explicitly labelled manual paper scenarios. All balances,
fills, average-cost P&L, unitization and rebalance arithmetic run in C++.
"""
from __future__ import annotations

from copy import deepcopy
import base64
import binascii
from datetime import datetime, timezone, timedelta
import hashlib
import json
import math
from pathlib import Path
import re
import uuid

from . import native
from .store import canonical, digest, utcnow

_SOURCE_BYTES=Path(__file__).read_bytes()
_SOURCE_HASH=hashlib.sha256(_SOURCE_BYTES).hexdigest()
CURRENCIES=frozenset({"CAD","USD","EUR","GBP","JPY","CHF","AUD","NZD"})
_IDENTIFIER=re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:/-]{0,79}\Z")
_COMMON={"action","account_id","expected_revision","request_id","as_of","quotes","dataset_ids","instruments","latest_saved"}
_COSTS={"commission_bps","slippage_bps","fixed_fee","allow_fractional","lot_size"}
_LIMITS={"create":{"name","base_currency","initial_cash","policy"},"fund":{"amount"},
         "trade":{"instrument_id","side","quantity"}|_COSTS,"mark":set(),
         "corporate_action":{"event_type","instrument_id","amount","ratio","source_reference"},
         "rebalance_preview":{"target_weights","plan_id"}|_COSTS,"rebalance_commit":{"preview_id"}}
_HISTORY_SECTIONS=frozenset({"valuations","events","receipts"})
_CURSOR_FIELDS=frozenset({"v","account_id","section","limit","offset","snapshot_revision",
    "snapshot_receipt_id","snapshot_receipt_hash","snapshot_history_hash","receipt_rowid_ceiling",
    "receipt_ceiling_id","receipt_ceiling_hash","receipt_total"})


def _history_cursor(payload):
    """Opaque navigation metadata; authorization remains the authenticated API.

    The checksum detects damaged tokens. Sealed receipt/ledger identities are
    independently revalidated on every read, rather than trusting token fields.
    """
    return base64.urlsafe_b64encode(canonical({"page":payload,"checksum":digest(payload)})).decode().rstrip("=")


def _read_history_cursor(value,identifier,section,limit):
    if not isinstance(value,str) or not 1<=len(value)<=4096 or not re.fullmatch(r"[A-Za-z0-9_-]+",value):
        raise ValueError("Invalid paper history cursor")
    try:
        raw=base64.b64decode(value+"="*((-len(value))%4),altchars=b"-_",validate=True)
        envelope=json.loads(raw)
        payload=envelope["page"]
        if (not isinstance(envelope,dict) or set(envelope)!={"page","checksum"} or
                not isinstance(payload,dict) or set(payload)!=_CURSOR_FIELDS or
                envelope["checksum"]!=digest(payload)):
            raise ValueError
        if payload["v"]!=1 or type(payload["v"]) is not int:
            raise ValueError
        for key in ("limit","offset","snapshot_revision","receipt_rowid_ceiling","receipt_total"):
            if type(payload[key]) is not int or not 0<=payload[key]<=2**63-1:
                raise ValueError
        for key in ("snapshot_receipt_hash","snapshot_history_hash","receipt_ceiling_hash"):
            if not isinstance(payload[key],str) or not re.fullmatch(r"[0-9a-f]{64}",payload[key]):
                raise ValueError
        for key in ("account_id","snapshot_receipt_id","receipt_ceiling_id"):
            _id(payload[key])
        if payload["receipt_rowid_ceiling"]<1 or payload["receipt_total"]<1:
            raise ValueError
    except (KeyError,TypeError,ValueError,UnicodeError,binascii.Error,RecursionError):
        raise ValueError("Invalid paper history cursor") from None
    if (payload["account_id"]!=identifier or payload["section"]!=section or payload["limit"]!=limit):
        raise ValueError("Paper history cursor does not match this account, section or limit")
    return payload


def _instant(value,label="as_of"):
    if not isinstance(value,str) or len(value)>64:raise ValueError(label+" requires an ISO timestamp with a timezone")
    try:parsed=datetime.fromisoformat(value.replace("Z","+00:00"))
    except ValueError:raise ValueError(label+" requires an ISO timestamp with a timezone") from None
    if parsed.tzinfo is None:raise ValueError(label+" requires a timezone")
    return parsed.astimezone(timezone.utc)


def _stamp(value=None):
    instant=_instant(value or utcnow())
    if instant>datetime.now(timezone.utc)+timedelta(seconds=60):raise ValueError("Paper events cannot be booked in the future")
    return instant.isoformat().replace("+00:00","Z")


def _number(value,label,*,minimum=None,maximum=1e15):
    if type(value) not in (int,float) or not math.isfinite(value) or (minimum is not None and value<minimum) or abs(value)>maximum:
        raise ValueError(label+" must be finite and within its supported bounds")
    return value


def _id(value,label="identifier"):
    if not isinstance(value,str) or not _IDENTIFIER.fullmatch(value):raise ValueError("Invalid "+label)
    return value


def _request_symbol(metadata):
    """Read a retained provider identity, never infer it from today's ticker."""
    request=metadata.get("request",{});params=request.get("params",{})
    value=request.get("symbol") or params.get("symbol") or params.get("pair")
    if value is not None:return value
    patterns={"alpaca":r"https://data\.alpaca\.markets/v2/stocks/([^/]+)/bars",
              "tiingo":r"https://api\.tiingo\.com/tiingo/daily/([^/]+)/prices",
              "massive":r"https://api\.massive\.com/v2/aggs/ticker/([^/]+)/range/.*",
              "coinbase":r"https://api\.exchange\.coinbase\.com/products/([^/]+)/candles"}
    pattern=patterns.get(metadata["source_id"])
    match=re.fullmatch(pattern,request.get("url","")) if pattern else None
    return match.group(1) if match else None


def _row_symbol(row,metadata):return row.get("symbol") or row.get("ticker") or _request_symbol(metadata)


def _policy(value=None):
    value={} if value is None else value
    if not isinstance(value,dict) or set(value)-{"max_quote_age_days","commission_bps","slippage_bps","fixed_fee","allow_fractional","lot_size"}:
        raise ValueError("Paper policy fields: max_quote_age_days and explicit execution costs/lot policy")
    result={"max_quote_age_days":7,"commission_bps":0.,"slippage_bps":0.,"fixed_fee":0.,"allow_fractional":True,"lot_size":1.,**value}
    if type(result["max_quote_age_days"]) is not int or not 0<=result["max_quote_age_days"]<=365:raise ValueError("max_quote_age_days must be an integer in [0,365]")
    for key in ("commission_bps","slippage_bps"):_number(result[key],key,minimum=0,maximum=1000)
    _number(result["fixed_fee"],"fixed_fee",minimum=0,maximum=1e9)
    if type(result["allow_fractional"]) is not bool:raise ValueError("allow_fractional must be boolean")
    if _number(result["lot_size"],"lot_size",minimum=0,maximum=1e9)<=0:raise ValueError("lot_size must be positive")
    return result


class Paper:
    def __init__(self,store):
        self.store=store
        with store.connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS paper_accounts(
                    id TEXT PRIMARY KEY, metadata TEXT NOT NULL, revision INTEGER NOT NULL,
                    head_hash TEXT NOT NULL, latest_receipt_id TEXT NOT NULL,
                    history_hash TEXT NOT NULL DEFAULT '');
                CREATE TABLE IF NOT EXISTS paper_events(
                    account_id TEXT NOT NULL, sequence INTEGER NOT NULL, revision INTEGER NOT NULL,
                    event TEXT NOT NULL, previous_hash TEXT NOT NULL, event_hash TEXT NOT NULL,
                    PRIMARY KEY(account_id,sequence));
                CREATE TABLE IF NOT EXISTS paper_receipts(
                    id TEXT PRIMARY KEY, account_id TEXT NOT NULL, revision INTEGER NOT NULL,
                    kind TEXT NOT NULL, as_of TEXT NOT NULL, receipt_hash TEXT NOT NULL,
                    payload_hash TEXT NOT NULL, created_at TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS paper_requests(
                    scope TEXT NOT NULL, request_id TEXT NOT NULL, body_hash TEXT NOT NULL,
                    receipt_id TEXT NOT NULL, PRIMARY KEY(scope,request_id));
                CREATE TABLE IF NOT EXISTS paper_valuations(
                    account_id TEXT NOT NULL, revision INTEGER NOT NULL, receipt_id TEXT NOT NULL UNIQUE,
                    summary TEXT NOT NULL, summary_hash TEXT NOT NULL, receipt_hash TEXT NOT NULL,
                    previous_hash TEXT NOT NULL, history_hash TEXT NOT NULL,
                    PRIMARY KEY(account_id,revision));
            """)
            if "history_hash" not in {row[1] for row in db.execute("PRAGMA table_info(paper_accounts)")}:
                db.execute("ALTER TABLE paper_accounts ADD COLUMN history_hash TEXT NOT NULL DEFAULT ''")

    @staticmethod
    def _summary(receipt):
        state=receipt["state"]
        return {**{k:receipt[k] for k in ("id","account_id","revision","kind","as_of","created_at")},
                **{k:state.get(k) for k in ("equity","cash","net_pnl","unit_nav","time_weighted_return","max_drawdown","external_flows")}}

    @staticmethod
    def _history_hash(summary,summary_hash,receipt_hash,previous_hash):
        return digest({"account_id":summary["account_id"],"revision":summary["revision"],"receipt_id":summary["id"],
                       "summary_hash":summary_hash,"receipt_hash":receipt_hash,"previous_hash":previous_hash})

    def _legacy_history(self,row,latest,events):
        """One-time migration for unreleased/legacy paper receipts.

        Historical payloads remain immutable. The complete old receipt/event
        identities are checked once, then the next new receipt seals this cache
        chain as its previous_history_hash.
        """
        if row["history_hash"]:return row["history_hash"]
        with self.store.connect() as db:
            ids=[r[0] for r in db.execute("SELECT id FROM paper_receipts WHERE account_id=? AND revision<=? ORDER BY revision,rowid",(row["id"],row["revision"]))]
        if len(ids)>20000:raise RuntimeError("Legacy paper history exceeds the bounded migration limit")
        heads={0:""};counts={0:0};native_prefix=[]
        for event in events:heads[event["revision"]]=event["event_hash"];counts[event["revision"]]=event["sequence"];native_prefix.append(event["native"])
        pending=[];previous=""
        for identifier in ids:
            receipt=self.receipt(identifier)
            if receipt["kind"]=="rebalance_preview" or receipt.get("unchanged"):continue
            revision=receipt["revision"]
            if receipt["head_hash"]!=heads.get(revision) or receipt["event_count"]!=counts.get(revision) or receipt["params"]["events"]!=native_prefix[:counts[revision]]:
                raise RuntimeError("Legacy paper receipt disagrees with its event chain")
            summary=self._summary(receipt);sha=digest(summary);head=self._history_hash(summary,sha,receipt["receipt_hash"],previous)
            pending.append((row["id"],revision,receipt["id"],canonical(summary).decode(),sha,receipt["receipt_hash"],previous,head));previous=head
        if not pending or pending[-1][2]!=latest["id"]:raise RuntimeError("Legacy paper history is incomplete")
        with self.store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            cached=db.execute("SELECT history_hash FROM paper_valuations WHERE account_id=? AND revision=?",(row["id"],row["revision"])).fetchone()
            current=self._row(row["id"],db)
            if cached:
                if not current["history_hash"]:raise RuntimeError("Legacy paper cache has no account anchor")
                return cached[0]
            if current["revision"]!=row["revision"] or current["history_hash"]:raise RuntimeError("Legacy paper history changed during migration; refresh the account")
            db.executemany("INSERT INTO paper_valuations VALUES(?,?,?,?,?,?,?,?)",pending)
            db.execute("UPDATE paper_accounts SET history_hash=? WHERE id=?",(previous,row["id"]))
        return previous

    def _history(self,row,limit=500,*,offset=0,newest_first=False):
        with self.store.connect() as db:
            rows=db.execute("""SELECT v.*,r.id AS source_id,r.account_id AS source_account_id,
                    r.revision AS source_revision,r.kind AS source_kind,r.as_of AS source_as_of,
                    r.created_at AS source_created_at,r.receipt_hash AS source_receipt_hash
                FROM paper_valuations v LEFT JOIN paper_receipts r ON r.id=v.receipt_id
                WHERE v.account_id=? AND v.revision<=? ORDER BY v.revision DESC LIMIT ?""",(row["id"],row["revision"],offset+limit)).fetchall()
        expected=row["history_hash"];revision=row["revision"];history=[]
        for index,entry in enumerate(rows):
            summary=json.loads(entry["summary"]);sha=digest(summary)
            if entry["revision"]!=revision or entry["summary_hash"]!=sha or entry["history_hash"]!=expected or self._history_hash(summary,sha,entry["receipt_hash"],entry["previous_hash"])!=expected:
                raise RuntimeError("Paper valuation summary or history-chain integrity failure")
            source={"id":entry["source_id"],"account_id":entry["source_account_id"],"revision":entry["source_revision"],"kind":entry["source_kind"],"as_of":entry["source_as_of"],"created_at":entry["source_created_at"]}
            if any(summary.get(k)!=v for k,v in source.items()) or entry["receipt_id"]!=summary.get("id") or entry["account_id"]!=summary.get("account_id") or entry["receipt_hash"]!=entry["source_receipt_hash"]:
                raise RuntimeError("Paper valuation summary source identity changed")
            if index>=offset:history.append({**summary,"receipt_hash":entry["receipt_hash"]})
            expected=entry["previous_hash"];revision-=1
        if not rows or (len(rows)<offset+limit and revision!=-1) or (revision==-1 and expected!=""):
            raise RuntimeError("Paper valuation history is incomplete")
        return history if newest_first else list(reversed(history))

    def receipt(self,identifier):
        with self.store.connect() as db:row=db.execute("SELECT * FROM paper_receipts WHERE id=?",(identifier,)).fetchone()
        if row is None:raise KeyError("Paper receipt not found")
        result=self.store.read_blob(row["payload_hash"])
        if digest({k:v for k,v in result.items() if k!="receipt_hash"})!=row["receipt_hash"] or result.get("receipt_hash")!=row["receipt_hash"]:
            raise RuntimeError("Paper receipt integrity failure")
        if any(result[key]!=row[key] for key in ("id","account_id","revision","kind","as_of")):raise RuntimeError("Paper receipt identity changed")
        return result

    def _row(self,identifier,db=None):
        _id(identifier,"paper account ID")
        if db is None:
            with self.store.connect() as connection:return self._row(identifier,connection)
        row=db.execute("SELECT * FROM paper_accounts WHERE id=?",(identifier,)).fetchone()
        if row is None:raise KeyError("Paper account not found")
        result=dict(row);result["account"]=json.loads(result.pop("metadata"));return result

    def _events(self,identifier,*,through=None):
        with self.store.connect() as db:
            rows=db.execute("SELECT * FROM paper_events WHERE account_id=? ORDER BY sequence",(identifier,)).fetchall()
        events=[];previous="";last=0;last_revision=0
        for row in rows:
            if through is not None and row["revision"]>through:break
            event=json.loads(row["event"])
            if event.get("revision")!=row["revision"] or row["revision"] not in (last_revision,last_revision+1) or row["revision"]<1:
                raise RuntimeError("Paper event revision integrity failure")
            expected=digest({"account_id":identifier,"sequence":row["sequence"],"previous_hash":previous,"event":event})
            if row["sequence"]!=last+1 or row["previous_hash"]!=previous or row["event_hash"]!=expected:raise RuntimeError("Paper event hash-chain integrity failure")
            events.append({"sequence":row["sequence"],"revision":row["revision"],**event,"event_hash":expected})
            previous=expected;last=row["sequence"];last_revision=row["revision"]
        return events,previous

    def _verify_account(self,row):
        events,head=self._events(row["id"],through=row["revision"])
        if head!=row["head_hash"]:raise RuntimeError("Paper account head does not match the immutable ledger")
        latest=self.receipt(row["latest_receipt_id"])
        if latest["revision"]!=row["revision"] or latest["head_hash"]!=head or digest(latest["account"])!=digest(row["account"]):
            raise RuntimeError("Paper account metadata or revision integrity failure")
        if latest["event_count"]!=len(events) or [e["native"] for e in events]!=latest["params"]["events"]:
            raise RuntimeError("Paper account receipt disagrees with its immutable event chain")
        if "history_summary_hash" in latest:
            summary=self._summary(latest)
            if digest(summary)!=latest["history_summary_hash"]:raise RuntimeError("Paper valuation summary does not match its sealed receipt")
            expected=self._history_hash(summary,latest["history_summary_hash"],latest["receipt_hash"],latest["previous_history_hash"])
            if row["history_hash"]!=expected:raise RuntimeError("Paper account valuation-history anchor changed")
        else:row["history_hash"]=self._legacy_history(row,latest,events)
        return events,latest

    def list_accounts(self):
        with self.store.connect() as db:ids=[r[0] for r in db.execute("SELECT id FROM paper_accounts ORDER BY rowid DESC LIMIT 100")]
        result=[]
        for identifier in ids:
            row=self._row(identifier);_,latest=self._verify_account(row)
            state={k:latest["state"].get(k) for k in ("cash","equity","market_value","net_pnl","realized_pnl","unrealized_pnl","income","fees","unit_nav","time_weighted_return","max_drawdown")}
            state["position_count"]=len(latest["state"]["positions"])
            result.append({**row["account"],"revision":row["revision"],"latest_receipt_id":latest["id"],"as_of":latest["as_of"],"state":state})
        return result

    def get(self,identifier):
        row=self._row(identifier);events,latest=self._verify_account(row)
        with self.store.connect() as db:
            receipts=[dict(r) for r in db.execute("SELECT id,account_id,revision,kind,as_of,receipt_hash,created_at FROM paper_receipts WHERE account_id=? AND revision<=? ORDER BY rowid DESC LIMIT 500",(identifier,row["revision"]))]
        history=self._history(row)
        return {"account":row["account"],"revision":row["revision"],"state":latest["state"],"positions":latest["state"]["positions"],
                "events":events[-1000:],"event_count":len(events),"history":history,"history_total":row["revision"]+1,"history_truncated":len(history)<row["revision"]+1,"receipts":receipts,
                "latest_receipt_id":latest["id"],"quotes":latest.get("quotes",{}),"as_of":latest["as_of"]}

    def history(self,identifier,section="valuations",limit=25,cursor=None):
        """Read a frozen newest-first page without truncating retained history.

        Every valuation page walks the hash chain from the current sealed head
        through omitted newer rows to its last displayed row. Events retain full
        ledger verification. Receipt metadata is returned only after reading and
        checking the corresponding immutable payload and its ledger binding.
        """
        _id(identifier,"paper account ID")
        if not isinstance(section,str) or section not in _HISTORY_SECTIONS:
            raise ValueError("Paper history section must be valuations, events or receipts")
        if type(limit) is not int or not 1<=limit<=100:
            raise ValueError("Paper history limit must be an integer in [1,100]")
        page=None if cursor is None else _read_history_cursor(cursor,identifier,section,limit)
        with self.store.connect() as db:
            # A read transaction captures account revision and preview-only
            # receipt insertions together. It is released before blob I/O.
            db.execute("BEGIN")
            row=self._row(identifier,db)
            if page is None:
                ceiling=db.execute("SELECT rowid AS receipt_rowid,* FROM paper_receipts WHERE account_id=? ORDER BY rowid DESC LIMIT 1",(identifier,)).fetchone()
                if ceiling is None:raise RuntimeError("Paper account receipt history is missing")
                total=db.execute("SELECT COUNT(*) FROM paper_receipts WHERE account_id=? AND rowid<=? AND revision<=?",(identifier,ceiling["receipt_rowid"],row["revision"])).fetchone()[0]
                page={"v":1,"account_id":identifier,"section":section,"limit":limit,"offset":0,
                    "snapshot_revision":row["revision"],"snapshot_receipt_id":row["latest_receipt_id"],
                    "snapshot_receipt_hash":"","snapshot_history_hash":"",
                    "receipt_rowid_ceiling":ceiling["receipt_rowid"],"receipt_ceiling_id":ceiling["id"],
                    "receipt_ceiling_hash":ceiling["receipt_hash"],"receipt_total":total}
            else:
                ceiling=db.execute("SELECT rowid AS receipt_rowid,* FROM paper_receipts WHERE account_id=? AND rowid=?",(identifier,page["receipt_rowid_ceiling"])).fetchone()
                total=db.execute("SELECT COUNT(*) FROM paper_receipts WHERE account_id=? AND rowid<=? AND revision<=?",(identifier,page["receipt_rowid_ceiling"],page["snapshot_revision"])).fetchone()[0]
        events,latest=self._verify_account(row)
        if page["snapshot_revision"]>row["revision"]:
            raise ValueError("Paper history cursor refers to an unavailable account revision")
        if (ceiling is None or ceiling["id"]!=page["receipt_ceiling_id"] or
                ceiling["receipt_hash"]!=page["receipt_ceiling_hash"] or
                ceiling["revision"]>page["snapshot_revision"] or total!=page["receipt_total"]):
            raise RuntimeError("Paper receipt snapshot ceiling or inventory changed")
        anchor=latest if page["snapshot_receipt_id"]==latest["id"] else self.receipt(page["snapshot_receipt_id"])
        if (anchor["account_id"]!=identifier or anchor["revision"]!=page["snapshot_revision"] or
                anchor["kind"]=="rebalance_preview" or anchor.get("unchanged")):
            raise ValueError("Paper history cursor has an invalid committed receipt anchor")
        if cursor is None:
            page["snapshot_receipt_hash"]=anchor["receipt_hash"]
            page["snapshot_history_hash"]=row["history_hash"]
        with self.store.connect() as db:
            cached=db.execute("SELECT receipt_id,receipt_hash,history_hash FROM paper_valuations WHERE account_id=? AND revision=?",(identifier,page["snapshot_revision"])).fetchone()
            anchor_index=db.execute("SELECT rowid FROM paper_receipts WHERE id=? AND account_id=?",(anchor["id"],identifier)).fetchone()
        if (anchor["receipt_hash"]!=page["snapshot_receipt_hash"] or cached is None or
                cached["receipt_id"]!=anchor["id"] or cached["receipt_hash"]!=anchor["receipt_hash"] or
                cached["history_hash"]!=page["snapshot_history_hash"] or anchor_index is None or
                anchor_index[0]>page["receipt_rowid_ceiling"]):
            raise RuntimeError("Paper history snapshot receipt or valuation anchor changed")
        count=anchor["event_count"]
        if (type(count) is not int or not 0<=count<=len(events) or
                (events[count-1]["event_hash"] if count else "")!=anchor["head_hash"] or
                [event["native"] for event in events[:count]]!=anchor["params"]["events"]):
            raise RuntimeError("Paper history snapshot disagrees with the immutable event chain")
        if "history_summary_hash" in anchor:
            summary=self._summary(anchor)
            if (digest(summary)!=anchor["history_summary_hash"] or self._history_hash(summary,
                    anchor["history_summary_hash"],anchor["receipt_hash"],anchor["previous_history_hash"])!=page["snapshot_history_hash"]):
                raise RuntimeError("Paper history snapshot differs from its sealed valuation receipt")
        total={"valuations":page["snapshot_revision"]+1,"events":count,"receipts":page["receipt_total"]}[section]
        offset=page["offset"]
        if offset%limit or (offset>=total and not (offset==0 and total==0)):
            raise ValueError("Paper history cursor has an invalid page offset")
        newer=row["revision"]-page["snapshot_revision"]
        if section=="valuations":
            items=self._history(row,limit=limit,offset=newer+offset,newest_first=True)
        else:
            # This verifies the committed cursor anchor against the current
            # sealed history, even when reading another section's older page.
            self._history(row,limit=newer+1,newest_first=True)
            if section=="events":
                items=list(reversed(events[:count]))[offset:offset+limit]
            else:
                with self.store.connect() as db:
                    rows=db.execute("SELECT rowid AS receipt_rowid,* FROM paper_receipts WHERE account_id=? AND revision<=? AND rowid<=? ORDER BY rowid DESC LIMIT ? OFFSET ?",
                        (identifier,page["snapshot_revision"],page["receipt_rowid_ceiling"],limit,offset)).fetchall()
                items=[]
                for item in rows:
                    self._history_receipt(dict(item),events[:count])
                    items.append({key:item[key] for key in ("id","account_id","revision","kind","as_of","receipt_hash","created_at")})
        # A preview-only ceiling need not be included on this section's page.
        # Verify it independently, so its identity cannot be invented metadata.
        self._history_receipt(dict(ceiling),events[:count])
        expected=min(limit,total-offset)
        if len(items)!=expected:raise RuntimeError("Paper history page is incomplete")
        return {"account_id":identifier,"section":section,"items":items,"total":total,"offset":offset,"limit":limit,
            "cursor":_history_cursor(page),"next_cursor":_history_cursor({**page,"offset":offset+limit}) if offset+limit<total else None,
            "snapshot_revision":page["snapshot_revision"],"snapshot_receipt_id":anchor["id"]}

    def _history_receipt(self,index,events):
        receipt=self.receipt(index["id"])
        if any(receipt.get(key)!=index[key] for key in ("id","account_id","revision","kind","as_of","receipt_hash","created_at")):
            raise RuntimeError("Paper receipt history metadata differs from its immutable payload")
        prefix=[event for event in events if event["revision"]<=receipt["revision"]]
        if (receipt["event_count"]!=len(prefix) or receipt["head_hash"]!=(prefix[-1]["event_hash"] if prefix else "")):
            raise RuntimeError("Paper receipt history disagrees with its immutable ledger")
        if receipt["kind"]!="rebalance_preview" and receipt["params"]["events"]!=[event["native"] for event in prefix]:
            raise RuntimeError("Paper receipt history event inputs changed")
        if receipt["kind"]!="rebalance_preview" and not receipt.get("unchanged"):
            with self.store.connect() as db:
                cached=db.execute("SELECT receipt_id,receipt_hash,summary_hash FROM paper_valuations WHERE account_id=? AND revision=?",(receipt["account_id"],receipt["revision"])).fetchone()
            if cached is None or cached["receipt_id"]!=receipt["id"] or cached["receipt_hash"]!=receipt["receipt_hash"] or cached["summary_hash"]!=digest(self._summary(receipt)):
                raise RuntimeError("Paper receipt history is not a retained committed valuation")
        return receipt

    def _existing_request(self,scope,request_id,body_hash,db=None):
        if db is None:
            with self.store.connect() as connection:return self._existing_request(scope,request_id,body_hash,connection)
        row=db.execute("SELECT * FROM paper_requests WHERE scope=? AND request_id=?",(scope,request_id)).fetchone()
        if row is None:return None
        if row["body_hash"]!=body_hash:raise ValueError("request_id already belongs to a different paper request")
        return row["receipt_id"]

    def _engine(self,method):
        path,sha=self.store.archive_engine(native.engine_path())
        contract=next((x for x in native.definitions() if x["id"]==method),None)
        if contract is None:raise RuntimeError("Rebuild the paper portfolio engine before using this workflow")
        _,module_sha=self.store.archive_engine(Path(__file__))
        if module_sha!=_SOURCE_HASH:raise RuntimeError("Paper workflow changed after startup; restart the service")
        return path,{"sha256":sha,"method_contract":contract,"method_contract_hash":digest(contract),"paper_module_sha256":module_sha}

    def _calculate(self,account,events,quotes):
        params={"base_currency":account["base_currency"],"initial_cash":account["initial_cash"],"events":[e["native"] for e in events],"marks":{k:v["price"] for k,v in quotes.items()}}
        path,engine=self._engine("paper_portfolio")
        result=native.run("paper_portfolio",params,engine_path=path,contract=engine["method_contract"])
        if result.get("accepted") is False or result.get("converged") is False:raise ValueError("Paper accounting failed numerical acceptance")
        state=deepcopy(result)
        for position in state.get("positions",[]):
            position["instrument_id"]=position["symbol"]
            position["display_symbol"]=account["instruments"].get(position["symbol"],{}).get("symbol",position["symbol"])
        return params,result,state,engine

    def _instruments(self,account,values):
        if values is None:return
        if isinstance(values,dict):values=[{"instrument_id":k,**v} for k,v in values.items()]
        if not isinstance(values,list) or len(values)>200:raise ValueError("instruments must be a bounded list or map")
        for item in values:
            if not isinstance(item,dict) or set(item)-{"instrument_id","symbol","currency","source_id","source_symbol","price_basis","asset_type"}:
                raise ValueError("Instrument identity requires instrument_id, symbol, currency and explicit price basis/source binding")
            identifier=_id(item.get("instrument_id"),"instrument ID");symbol=_id(item.get("symbol"),"display symbol")
            if item.get("currency")!=account["base_currency"]:raise ValueError("Paper instruments must use the account's base currency; FX conversion is not implicit")
            if item.get("price_basis")!="raw":raise ValueError("Cash/share paper accounts require explicit raw, unadjusted prices; adjusted prices would double-count corporate actions")
            source=_id(item.get("source_id","manual"),"source ID")
            identity={"instrument_id":identifier,"symbol":symbol,"currency":item["currency"],"source_id":source,
                      "source_symbol":_id(item.get("source_symbol",symbol),"source symbol"),"price_basis":"raw","asset_type":item.get("asset_type","equity")}
            if identity["asset_type"] not in {"equity","etf","fund","crypto","spot"}:raise ValueError("Paper cash/unit accounts support equity, ETF, fund and explicitly declared spot assets")
            existing=account["instruments"].get(identifier)
            if existing is not None and existing!=identity:raise ValueError("Instrument identity is frozen; use a distinct instrument_id for another listing or source")
            account["instruments"][identifier]=identity
        if len(account["instruments"])>200:raise ValueError("Paper accounts support at most 200 explicit instruments")

    @staticmethod
    def _quote_time(value,label):
        if isinstance(value,str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}",value):return _instant(value+"T00:00:00Z",label)
        return _instant(value,label)

    def _check_quote(self,quote,account,as_of):
        identifier=quote["instrument_id"];identity=account["instruments"].get(identifier)
        if identity is None or quote["currency"]!=account["base_currency"] or quote["symbol"]!=identity["symbol"]:raise ValueError("Price currency or instrument identity conflicts with the paper account")
        _number(quote["price"],"quote price",minimum=0)
        if quote["price"]<=0:raise ValueError("Quote prices must be positive")
        instant=_instant(as_of);event=self._quote_time(quote["event_time"],"quote event_time");available=_instant(quote["available_at"],"quote available_at")
        if event>instant or available>instant:raise ValueError("Future or unavailable quote at paper valuation cutoff")
        if available<event:raise ValueError("Quote availability cannot precede its price observation")
        if (instant-event).total_seconds()>account["policy"]["max_quote_age_days"]*86400:raise ValueError("Paper quote is stale under max_quote_age_days")
        if quote["price_basis"]!="raw":raise ValueError("Adjusted price input is incompatible with the raw-share corporate-action ledger")

    def _quote_order(self,quote):
        return (self._quote_time(quote["event_time"],"quote event_time"),_instant(quote["available_at"]),
                _instant(quote.get("dataset_identity",{}).get("fetched_at",quote["available_at"])))

    def _quotes(self,account,body,old_quotes,as_of,required):
        quotes=deepcopy(old_quotes);sources=[]
        self._instruments(account,body.get("instruments"))
        manual=body.get("quotes",[])
        if isinstance(manual,dict):manual=[{"instrument_id":k,**v} for k,v in manual.items()]
        if not isinstance(manual,list) or len(manual)>200:raise ValueError("quotes must be a bounded list or map")
        seen=set()
        for q in manual:
            if not isinstance(q,dict) or set(q)-{"instrument_id","symbol","currency","price","event_time","available_at","source_reference","price_basis","manual"}:
                raise ValueError("Manual quotes require explicit instrument, price, event/availability times, raw basis and manual=true")
            identifier=_id(q.get("instrument_id"),"quote instrument ID")
            if identifier in seen:raise ValueError("Repeated manual quote instrument")
            seen.add(identifier)
            if q.get("manual") is not True:raise ValueError("Explicit prices require manual=true; they are labelled paper scenarios")
            if not isinstance(q.get("source_reference"),str) or not 1<=len(q["source_reference"])<=500:raise ValueError("Declare the manual quote's source_reference")
            if identifier not in account["instruments"]:
                self._instruments(account,[{"instrument_id":identifier,"symbol":q.get("symbol"),"currency":q.get("currency"),"price_basis":q.get("price_basis"),"source_id":"manual"}])
            quote={**q,"as_of":q["event_time"],"source_kind":"manual_scenario","source_id":"manual","knowledge_basis":"User-declared paper scenario; no independent market or publication verification"}
            self._check_quote(quote,account,as_of);quotes[identifier]=quote
        dataset_ids=body.get("dataset_ids",[])
        if not isinstance(dataset_ids,list) or len(dataset_ids)>20 or any(not isinstance(x,str) for x in dataset_ids) or len(set(dataset_ids))!=len(dataset_ids):raise ValueError("dataset_ids must contain at most 20 unique saved IDs")
        dataset_ids=list(dataset_ids);explicit_ids=set(dataset_ids);automatic={}
        if body.get("latest_saved") is not None and type(body["latest_saved"]) is not bool:raise ValueError("latest_saved must be boolean")
        if body.get("latest_saved"):
            bound={k:v for k,v in account["instruments"].items() if v["source_id"]!="manual"}
            candidates=sorted((m for m in self.store.datasets() if m["source_id"] in {x["source_id"] for x in bound.values()} and _instant(m["fetched_at"])<=_instant(as_of)),key=lambda m:_instant(m["fetched_at"]),reverse=True)
            if len(candidates)>1000:raise ValueError("Latest-saved price search exceeds the local 1000-snapshot limit; select exact dataset_ids")
            best={};examined=0
            for metadata in candidates:
                identities=[(k,v) for k,v in bound.items() if v["source_id"]==metadata["source_id"] and _request_symbol(metadata) in (None,v["source_symbol"])]
                if not identities:continue
                snapshot=self.store.dataset(metadata["id"])
                examined+=len(snapshot["records"])
                if examined>2000000:raise ValueError("Latest-saved price search exceeds two million rows; select exact dataset_ids")
                for key,identity in identities:
                    for row in snapshot["records"]:
                        if _row_symbol(row,metadata)!=identity["source_symbol"] or row.get("close",row.get("price",row.get("last_price"))) is None or not row.get("event_time"):continue
                        availability=row.get("available_at") or metadata["fetched_at"]
                        try:
                            source_currency=row.get("currency") or metadata.get("provenance",{}).get("currency")
                            if metadata["source_id"]=="coinbase":source_currency=identity["source_symbol"].rsplit("-",1)[-1]
                            if source_currency is not None and source_currency!=identity["currency"]:continue
                            if row.get("adjusted") in (True,"true") or metadata.get("request",{}).get("adjusted") in (True,"true") or metadata.get("request",{}).get("params",{}).get("adjusted") in (True,"true"):continue
                            candidate={"instrument_id":key,"symbol":identity["symbol"],"currency":identity["currency"],"price":row.get("close",row.get("price",row.get("last_price"))),
                                "event_time":row["event_time"],"available_at":availability,"price_basis":row.get("price_basis",metadata.get("provenance",{}).get("price_basis",identity["price_basis"]))}
                            self._check_quote(candidate,account,as_of)
                            stamp=(self._quote_time(row["event_time"],"saved quote event_time"),_instant(availability),_instant(metadata["fetched_at"]))
                            if stamp[0]>stamp[2] or stamp[1]>stamp[2]:continue
                        except (ValueError,TypeError,KeyError):continue
                        previous=best.get(key)
                        if previous is None or stamp>previous["stamp"]:
                            best[key]={"stamp":stamp,"price":candidate["price"],"dataset_ids":{metadata["id"]},"conflict":False}
                        elif stamp==previous["stamp"]:
                            previous["dataset_ids"].add(metadata["id"])
                            previous["conflict"]|=candidate["price"]!=previous["price"]
            for key,choice in sorted(best.items()):
                if choice["conflict"]:raise ValueError("Conflicting same-time price snapshots; choose reconciled source evidence")
                # Keep every equal-price winner until the existing canonical
                # quote comparison below chooses a stable lineage. An older
                # conflict cannot invalidate a newer unambiguous observation.
                for identifier in sorted(choice["dataset_ids"]):
                    automatic.setdefault(identifier,set()).add(key);dataset_ids.append(identifier)
            dataset_ids=list(dict.fromkeys(dataset_ids))
        for identifier in dataset_ids:
            snapshot=self.store.dataset(identifier);metadata=snapshot["dataset"]
            self.store.read_blob(metadata["raw_hash"])
            if _instant(metadata["fetched_at"])>_instant(as_of):raise ValueError("Price snapshot was received after the paper valuation cutoff")
            bindings=[v for v in account["instruments"].values() if v["source_id"]==metadata["source_id"] and (identifier in explicit_ids or v["instrument_id"] in automatic.get(identifier,set()))]
            if not bindings:raise ValueError("Saved prices require an explicit instrument binding to that source_id")
            source_identity={k:metadata[k] for k in ("id","source_id","records_hash","raw_hash","fetched_at")}
            source_identity.update(provenance_hash=digest(metadata.get("provenance",{})),request_hash=digest(metadata.get("request",{})))
            sources.append(source_identity)
            for identity in bindings:
                candidates=[]
                for row in snapshot["records"]:
                    row_symbol=_row_symbol(row,metadata)
                    if row_symbol!=identity["source_symbol"]:continue
                    source_currency=row.get("currency") or metadata.get("provenance",{}).get("currency")
                    if metadata["source_id"]=="coinbase":source_currency=identity["source_symbol"].rsplit("-",1)[-1]
                    if source_currency is not None and source_currency!=identity["currency"]:raise ValueError("Saved quote currency conflicts with explicit instrument binding; no implicit FX or stablecoin substitution")
                    basis=row.get("price_basis",metadata.get("provenance",{}).get("price_basis",identity["price_basis"]))
                    if basis!="raw" or row.get("adjusted") in (True,"true") or metadata.get("request",{}).get("adjusted") in (True,"true") or metadata.get("request",{}).get("params",{}).get("adjusted") in (True,"true"):
                        raise ValueError("Adjusted saved prices cannot be used as raw-share paper fills")
                    price=row.get("close",row.get("price",row.get("last_price")));event=row.get("event_time");available=row.get("available_at") or metadata["fetched_at"]
                    if price is None or event is None:continue
                    event_instant=self._quote_time(event,"saved quote event_time");availability=_instant(available,"saved quote available_at")
                    if event_instant>_instant(metadata["fetched_at"]) or availability>_instant(metadata["fetched_at"]):raise ValueError("Saved price observation/publication cannot occur after its actual snapshot receipt")
                    if event_instant>_instant(as_of) or availability>_instant(as_of):continue
                    candidates.append((event_instant,availability,row,price,source_currency))
                if not candidates:continue
                candidates.sort(key=lambda item:(item[0],item[1]))
                last=candidates[-1]
                same=[x for x in candidates if x[:2]==last[:2]]
                if len({digest(x[2]) for x in same})>1:raise ValueError("Conflicting same-time price records; choose a reconciled snapshot")
                row=last[2]
                quote={"instrument_id":identity["instrument_id"],"symbol":identity["symbol"],"currency":identity["currency"],"price":last[3],
                    "event_time":row["event_time"],"as_of":row["event_time"],"available_at":row.get("available_at") or metadata["fetched_at"],"price_basis":"raw","source_id":metadata["source_id"],
                    "source_kind":"saved_snapshot","dataset_id":identifier,"source_reference":row.get("source_reference",metadata["source_id"]),
                    "dataset_identity":source_identity,"raw_basis":"Explicit account/source assertion; original provider adjustment semantics remain source-specific"}
                quote["currency_basis"]="Explicit provider row/metadata or product quote currency" if last[4] is not None else "Explicit account source-currency assertion; not independently encoded by this provider response"
                quote["availability_basis"]="Retained row availability assertion" if row.get("available_at") else "Actual completed snapshot receipt; original publication time remains unknown"
                quote["delayed"]=bool(row.get("delayed",False));quote["frozen"]=bool(row.get("frozen",False))
                quote["simulated"]=bool(metadata.get("simulated",False))
                quote["selection_policy"]="Newest eligible observation/availability for an explicit instrument binding; no implicit ticker, currency or adjustment substitution"
                self._check_quote(quote,account,as_of)
                existing=quotes.get(identity["instrument_id"])
                existing_stamp=self._quote_order(existing) if existing else None;candidate_stamp=self._quote_order(quote)
                if existing_stamp==candidate_stamp and any(existing[k]!=quote[k] for k in ("symbol","currency","price","price_basis")):
                    raise ValueError("Conflicting same-time price snapshots; choose reconciled source evidence")
                if existing_stamp is None or existing_stamp<candidate_stamp or (existing_stamp==candidate_stamp and digest(quote)<digest(existing)):
                    quotes[identity["instrument_id"]]=quote
        for identifier in required:
            if identifier not in quotes:raise ValueError("Missing raw quote for open or requested instrument "+identifier)
            self._check_quote(quotes[identifier],account,as_of)
        # Retain all last-known quotes as evidence, but only require currently
        # used prices to satisfy the live age policy; closed positions are inert.
        for identifier in list(quotes):
            if identifier not in required:
                try:self._check_quote(quotes[identifier],account,as_of)
                except ValueError:del quotes[identifier]
        for quote in quotes.values():
            if quote.get("dataset_identity"):self._verify_sources([quote["dataset_identity"]])
        return quotes,sources

    def _save(self,payload,body_hash,request_id,events,*,expected_revision=None,preview=False):
        payload={**payload,"action":payload["kind"],"id":uuid.uuid4().hex,"created_at":utcnow()}
        valued=not preview and not payload.get("unchanged")
        summary=None;history_hash=None
        if valued:
            previous="" if payload["kind"]=="create" else self._row(payload["account_id"])["history_hash"]
            summary=self._summary(payload)
            payload["previous_history_hash"]=previous;payload["history_summary_hash"]=digest(summary)
        payload["receipt_hash"]=digest(payload);blob=self.store.blob(payload)
        if valued:history_hash=self._history_hash(summary,payload["history_summary_hash"],payload["receipt_hash"],payload["previous_history_hash"])
        scope="create" if payload["kind"]=="create" else payload["account_id"]
        with self.store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            existing=self._existing_request(scope,request_id,body_hash,db)
            if existing:return self.receipt(existing)
            if payload["kind"]=="create":
                if db.execute("SELECT COUNT(*) FROM paper_accounts").fetchone()[0]>=100:raise ValueError("At most 100 local paper accounts are supported")
                db.execute("INSERT INTO paper_accounts(id,metadata,revision,head_hash,latest_receipt_id,history_hash) VALUES(?,?,?,?,?,?)",(payload["account_id"],canonical(payload["account"]).decode(),0,payload["head_hash"],payload["id"],history_hash))
            else:
                row=self._row(payload["account_id"],db)
                if row["revision"]!=expected_revision:raise ValueError("Paper account revision conflict; refresh before submitting")
                if not preview:
                    if row["history_hash"]!=payload["previous_history_hash"]:raise ValueError("Paper account history revision conflict; refresh before submitting")
                    for event in events:
                        db.execute("INSERT INTO paper_events VALUES(?,?,?,?,?,?)",(payload["account_id"],event["sequence"],payload["revision"],canonical(event["event"]).decode(),event["previous_hash"],event["event_hash"]))
                    db.execute("UPDATE paper_accounts SET metadata=?,revision=?,head_hash=?,latest_receipt_id=?,history_hash=? WHERE id=?",(canonical(payload["account"]).decode(),payload["revision"],payload["head_hash"],payload["id"],history_hash,payload["account_id"]))
            db.execute("INSERT INTO paper_receipts VALUES(?,?,?,?,?,?,?,?)",(payload["id"],payload["account_id"],payload["revision"],payload["kind"],payload["as_of"],payload["receipt_hash"],blob,payload["created_at"]))
            if valued:
                db.execute("INSERT INTO paper_valuations VALUES(?,?,?,?,?,?,?,?)",(payload["account_id"],payload["revision"],payload["id"],canonical(summary).decode(),payload["history_summary_hash"],payload["receipt_hash"],payload["previous_history_hash"],history_hash))
            db.execute("INSERT INTO paper_requests VALUES(?,?,?,?)",(scope,request_id,body_hash,payload["id"]))
            db.execute("INSERT INTO audit(created_at,action,detail) VALUES(?,?,?)",(payload["created_at"],"paper."+payload["kind"],json.dumps({"account_id":payload["account_id"],"receipt_id":payload["id"],"revision":payload["revision"],"receipt_hash":payload["receipt_hash"]})))
        return payload

    def dispatch(self,body):
        if not isinstance(body,dict):raise ValueError("Paper request must be an object")
        action=body.get("action")
        if not isinstance(action,str) or action not in _LIMITS or set(body)-(_COMMON|_LIMITS.get(action,set())):raise ValueError("Choose a supported paper action and its declared fields")
        request_id=_id(body.get("request_id"),"paper request_id")
        body_hash=digest(body);scope="create" if action=="create" else _id(body.get("account_id"),"paper account ID")
        old=self._existing_request(scope,request_id,body_hash)
        if old:return self.receipt(old)
        as_of=_stamp(body.get("as_of"))
        if action=="create":
            if set(body)-{"action","request_id","name","base_currency","initial_cash","as_of","policy"}:raise ValueError("Create accepts name, base_currency, initial_cash, as_of and policy")
            name=body.get("name")
            if not isinstance(name,str) or not 1<=len(name.strip())<=120:raise ValueError("Paper account name must contain 1 to 120 characters")
            currency=body.get("base_currency","CAD")
            if currency not in CURRENCIES:raise ValueError("Choose a supported major base currency")
            account={"id":uuid.uuid4().hex,"name":name.strip(),"base_currency":currency,"initial_cash":_number(body.get("initial_cash",100000),"initial_cash",minimum=0),
                     "created_at":utcnow(),"opened_at":as_of,"policy":_policy(body.get("policy")),"instruments":{},"mode":"paper_cash_shares","shorting":False,"broker_routing":False}
            params,result,state,engine=self._calculate(account,[],{})
            return self._save({"account_id":account["id"],"account":account,"revision":0,"kind":"create","as_of":as_of,"head_hash":"","event_count":0,
                "params":params,"result":result,"state":state,"engine":engine,"quotes":{},"source_bindings":[],"warnings":["Paper simulation only. No broker orders are submitted."]},body_hash,request_id,[])
        row=self._row(scope);old_events,latest=self._verify_account(row);account=deepcopy(row["account"])
        revision=body.get("expected_revision")
        if type(revision) is not int or revision!=row["revision"]:raise ValueError("Paper account revision conflict; refresh before submitting")
        if _instant(as_of)<_instant(latest["as_of"]):raise ValueError("Paper events must be chronological; a past event cannot rewrite the ledger")
        if len(old_events)>10000:raise ValueError("Paper ledger local event limit reached")
        required={p["symbol"] for p in latest["state"]["positions"] if p["quantity"]>0}
        if action=="trade":required.add(_id(body.get("instrument_id"),"trade instrument ID"))
        if action=="rebalance_preview" and "plan_id" in body:
            # The original request hash/idempotency lookup above precedes any
            # derivation. Planned previews consume exact frozen inputs rather
            # than selecting today's source revisions or overriding weights.
            from . import planning
            frozen=planning.preview_inputs(self.store,{**body,"as_of":as_of})
            params=frozen["params"];path,engine=self._engine("paper_rebalance")
            if engine["sha256"]!=frozen["engine_sha256"]:raise ValueError("Planning engine changed before preview; create and review a new plan")
            proposal=native.run("paper_rebalance",params,engine_path=path,contract=engine["method_contract"])
            if proposal.get("accepted") is not True or proposal.get("converged") is not True or digest(proposal)!=digest(frozen["expected_result"]):
                raise ValueError("Paper preview differs from the accepted plan's exact first-step fills or costs")
            proposal["events"]=[{k:order[k] for k in ("type","symbol","quantity","price","fee")} for order in proposal["orders"]]
            if digest(proposal)!=digest(frozen["expected_result"]):raise RuntimeError("Planned paper proposal event convention changed")
            return self._save({"account_id":scope,"account":frozen["account"],"revision":revision,"kind":action,"as_of":as_of,
                "head_hash":row["head_hash"],"event_count":len(old_events),"params":params,"result":proposal,"proposal":proposal,
                "state":latest["state"],"engine":engine,"quotes":frozen["quotes"],"source_bindings":frozen["source_bindings"],
                "plan_binding":frozen["plan_binding"],"warnings":["Frozen first step of an accepted dated plan; later planned trades and flows are not booked."]},
                body_hash,request_id,[],expected_revision=revision,preview=True)
        if action=="rebalance_preview":
            weights=body.get("target_weights")
            if not isinstance(weights,dict) or len(weights)>200:raise ValueError("target_weights must be an explicit bounded instrument-to-weight map")
            for identifier,weight in weights.items():_id(identifier,"target instrument ID");_number(weight,"target weight",minimum=0,maximum=1)
            required.update(weights)
        if action=="rebalance_commit":
            if set(body)-{"action","account_id","expected_revision","request_id","as_of","preview_id"}:raise ValueError("Commit uses a frozen preview; quotes, weights and costs cannot be overridden")
            preview=self.receipt(body.get("preview_id"))
            if preview["kind"]!="rebalance_preview" or preview["account_id"]!=scope or preview["revision"]!=revision or preview["head_hash"]!=row["head_hash"]:raise ValueError("Rebalance preview does not match this exact account revision")
            if preview.get("plan_binding"):
                from .planning import verify_preview
                verify_preview(self.store,preview,as_of)
            if _instant(as_of)<_instant(preview["as_of"]):raise ValueError("Rebalance preview was unavailable before its declared valuation time")
            account=deepcopy(preview["account"]);quotes=deepcopy(preview["quotes"]);source_bindings=preview["source_bindings"]
            for quote in quotes.values():self._check_quote(quote,account,as_of)
            self._verify_sources(source_bindings)
            if not self.replay(receipt_id=preview["id"])["matches"]:raise RuntimeError("Frozen rebalance proposal did not reproduce exactly")
            native_events=[{"type":"mark","prices":{k:v["price"] for k,v in quotes.items()},"record_history":False}]+preview["proposal"]["events"]
            declared={"preview_id":preview["id"],"preview_receipt_hash":preview["receipt_hash"]}
        else:
            quotes,source_bindings=self._quotes(account,body,latest.get("quotes",{}),as_of,required)
            if action=="mark" and body.get("latest_saved") and digest(quotes)==digest(latest.get("quotes",{})) and digest(account)==digest(row["account"]):
                return self._save({"account_id":scope,"account":account,"revision":revision,"kind":"mark","as_of":as_of,"head_hash":row["head_hash"],"event_count":len(old_events),
                    "params":latest["params"],"result":latest["result"],"state":latest["state"],"engine":latest["engine"],"quotes":quotes,"source_bindings":source_bindings,
                    "unchanged":True,"warnings":["Latest saved source observations are unchanged; no ledger event or account revision was added."]},body_hash,request_id,[],expected_revision=revision,preview=True)
            native_events=[{"type":"mark","prices":{k:v["price"] for k,v in quotes.items()},"record_history":action=="mark"}]
            declared={k:body[k] for k in body if k not in _COMMON}
            if action=="fund":native_events.append({"type":"external_flow","amount":_number(body.get("amount"),"amount")})
            elif action=="trade":
                side=body.get("side");quantity=_number(body.get("quantity"),"quantity",minimum=0)
                if side not in {"buy","sell"} or quantity<=0:raise ValueError("Trade needs buy/sell side and positive quantity")
                costs=_policy({**account["policy"],**{k:body[k] for k in _COSTS if k in body}})
                # One-instrument proposal with an explicit signed order is priced
                # in the native engine, using the same execution-cost formula.
                _,execution_engine=self._engine("paper_rebalance")
                fill_params={"base_currency":account["base_currency"],"cash":latest["state"]["cash"],"positions":{p["symbol"]:p["quantity"] for p in latest["state"]["positions"]},
                             "prices":{k:v["price"] for k,v in quotes.items()},"orders":[{"symbol":body["instrument_id"],"quantity":quantity if side=="buy" else -quantity}],
                             **{k:costs[k] for k in _COSTS}}
                path=self.store.archived_engine(execution_engine["sha256"])
                execution=native.run("paper_rebalance",fill_params,engine_path=path,contract=execution_engine["method_contract"])
                native_events.extend([{k:order[k] for k in ("type","symbol","quantity","price","fee")} for order in execution["orders"]])
                declared.update(execution_params=fill_params,execution_result=execution,execution_engine=execution_engine)
            elif action=="corporate_action":
                event_type=body.get("event_type")
                if event_type not in {"split","dividend","fee","interest"}:raise ValueError("Choose split, dividend, fee or interest")
                event={"type":event_type}
                if event_type in {"split","dividend"}:
                    identifier=_id(body.get("instrument_id"),"corporate-action instrument ID")
                    if identifier not in required:raise ValueError("Corporate action requires a currently held instrument")
                    if account["instruments"][identifier]["price_basis"]!="raw":raise ValueError("Corporate actions require raw prices to prevent adjusted-price double counting")
                    event["symbol"]=identifier
                if event_type=="split":event["ratio"]=_number(body.get("ratio"),"split ratio",minimum=0)
                else:event["amount"]=_number(body.get("amount"),"amount",minimum=0 if event_type in {"dividend","fee"} else None)
                if event_type=="split":
                    # A split changes shares and the carried quote together.
                    # Apply its new independently declared ex-split quote only
                    # after the split; otherwise an artificial drawdown appears.
                    supplied={q.get("instrument_id") for q in body.get("quotes",[]) if isinstance(q,dict)} if isinstance(body.get("quotes",[]),list) else set(body.get("quotes",{}))
                    if identifier not in supplied and not body.get("dataset_ids") and not body.get("latest_saved"):
                        raise ValueError("A split requires an explicit post-split raw quote or saved source snapshot")
                    if self._quote_time(quotes[identifier]["event_time"],"post-split quote")<_instant(latest["as_of"]):raise ValueError("Split quote predates the last account valuation")
                    native_events=[event,{"type":"mark","prices":{k:v["price"] for k,v in quotes.items()}}]
                else:native_events.append(event)
            elif action=="rebalance_preview":
                costs=_policy({**account["policy"],**{k:body[k] for k in _COSTS if k in body}})
                params={"base_currency":account["base_currency"],"cash":latest["state"]["cash"],"positions":{p["symbol"]:p["quantity"] for p in latest["state"]["positions"]},
                        "prices":{k:v["price"] for k,v in quotes.items()},"target_weights":body["target_weights"],**{k:costs[k] for k in _COSTS}}
                path,engine=self._engine("paper_rebalance");proposal=native.run("paper_rebalance",params,engine_path=path,contract=engine["method_contract"])
                if proposal.get("accepted") is False or proposal.get("converged") is False:raise ValueError("Paper rebalance proposal failed numerical acceptance")
                proposal["events"]=[{k:order[k] for k in ("type","symbol","quantity","price","fee")} for order in proposal["orders"]]
                return self._save({"account_id":scope,"account":account,"revision":revision,"kind":action,"as_of":as_of,"head_hash":row["head_hash"],"event_count":len(old_events),
                    "params":params,"result":proposal,"proposal":proposal,"state":latest["state"],"engine":engine,"quotes":quotes,"source_bindings":source_bindings,
                    "warnings":["Frozen simulated proposal; commit requires the unchanged account revision and still-valid quotes."]},body_hash,request_id,[],expected_revision=revision,preview=True)
        additions=[];chain=row["head_hash"];all_events=list(old_events)
        for item in native_events:
            event={"as_of":as_of,"revision":revision+1,"native":item,"kind":action,"declaration":declared if item is native_events[-1] else {}}
            sequence=len(all_events)+1;sha=digest({"account_id":scope,"sequence":sequence,"previous_hash":chain,"event":event})
            additions.append({"sequence":sequence,"event":event,"previous_hash":chain,"event_hash":sha})
            all_events.append({"sequence":sequence,"revision":revision+1,**event,"event_hash":sha});chain=sha
        params,result,state,engine=self._calculate(account,all_events,quotes)
        return self._save({"account_id":scope,"account":account,"revision":revision+1,"kind":action,"as_of":as_of,"head_hash":chain,"event_count":len(all_events),
            "params":params,"result":result,"state":state,"engine":engine,"quotes":quotes,"source_bindings":source_bindings,"previous_receipt_id":latest["id"],
            "warnings":["Paper cash/share simulation only; no shorting, leverage, implicit FX conversion or broker routing.","Manual quotes and explicit source adjustment/currency declarations are assertions; source availability and age checks remain enforced."]},body_hash,request_id,additions,expected_revision=revision)

    def _verify_sources(self,sources):
        for expected in sources:
            snapshot=self.store.dataset(expected["id"]);metadata=snapshot["dataset"]
            self.store.read_blob(expected["raw_hash"]);self.store.read_blob(expected["records_hash"])
            if any(metadata[k]!=expected[k] for k in ("id","source_id","records_hash","raw_hash","fetched_at")) or digest(metadata.get("provenance",{}))!=expected["provenance_hash"] or digest(metadata.get("request",{}))!=expected["request_hash"]:
                raise RuntimeError("Paper source identity or convention metadata changed")

    def _replay_calculation(self,method,params,engine,expected):
        path=self.store.archived_engine(engine["sha256"])
        if path is None:raise RuntimeError("Archived paper numerical engine is unavailable")
        module=self.store.home/"engines"/(engine["paper_module_sha256"]+".py")
        if not module.is_file() or hashlib.sha256(module.read_bytes()).hexdigest()!=engine["paper_module_sha256"]:raise RuntimeError("Archived paper workflow integrity failure")
        if digest(engine["method_contract"])!=engine["method_contract_hash"] or engine["method_contract"].get("id")!=method:raise RuntimeError("Archived paper method contract integrity failure")
        result=native.run(method,params,engine_path=path,contract=engine["method_contract"])
        return result,digest(result)==digest(expected)

    def replay(self,receipt_id=None,account_id=None):
        if receipt_id is None:
            if account_id is None:raise ValueError("Provide a paper receipt_id or account_id")
            receipt_id=self._row(account_id)["latest_receipt_id"]
        receipt=self.receipt(receipt_id);events,head=self._events(receipt["account_id"],through=receipt["revision"])
        if receipt["head_hash"]!=head or receipt["event_count"]!=len(events):raise RuntimeError("Paper replay ledger identity changed")
        if receipt["kind"]!="rebalance_preview" and [e["native"] for e in events]!=receipt["params"]["events"]:raise RuntimeError("Paper replay event inputs disagree with the immutable chain")
        if "history_summary_hash" in receipt:
            summary=self._summary(receipt)
            if digest(summary)!=receipt["history_summary_hash"]:raise RuntimeError("Paper replay valuation summary differs from its receipt")
            anchor=self._history_hash(summary,receipt["history_summary_hash"],receipt["receipt_hash"],receipt["previous_history_hash"])
            self._history({"id":receipt["account_id"],"revision":receipt["revision"],"history_hash":anchor},limit=1)
        self._verify_sources(receipt["source_bindings"])
        for quote in receipt.get("quotes",{}).values():
            if quote.get("dataset_identity"):self._verify_sources([quote["dataset_identity"]])
        engine=receipt["engine"]
        method="paper_rebalance" if receipt["kind"]=="rebalance_preview" else "paper_portfolio"
        result,matched=self._replay_calculation(method,receipt["params"],engine,receipt["result"])
        if receipt.get("plan_binding"):
            from .planning import verify_plan_preview
            verify_plan_preview(self.store,receipt)
        executions_verified=0;checked=set()
        for event in events:
            declaration=event.get("declaration",{})
            if "execution_engine" in declaration:
                identity=digest(declaration)
                if identity in checked:continue
                _,ok=self._replay_calculation("paper_rebalance",declaration["execution_params"],declaration["execution_engine"],declaration["execution_result"])
                if not ok:raise RuntimeError("Archived paper fill/cost model did not reproduce exactly")
                checked.add(identity);executions_verified+=1
            if "preview_id" in declaration:
                preview=self.receipt(declaration["preview_id"])
                if preview["receipt_hash"]!=declaration["preview_receipt_hash"] or preview["kind"]!="rebalance_preview" or preview["account_id"]!=receipt["account_id"]:raise RuntimeError("Paper rebalance proposal identity changed")
                if preview["id"] in checked:continue
                self._verify_sources(preview["source_bindings"])
                if preview.get("plan_binding"):
                    from .planning import verify_plan_preview
                    verify_plan_preview(self.store,preview)
                _,ok=self._replay_calculation("paper_rebalance",preview["params"],preview["engine"],preview["result"])
                if not ok:raise RuntimeError("Archived paper rebalance cost model did not reproduce exactly")
                checked.add(preview["id"]);executions_verified+=1
        return {"account_id":receipt["account_id"],"receipt_id":receipt_id,"revision":receipt["revision"],"matches":matched,
                "engine_sha256":engine["sha256"],"receipt_hash":receipt["receipt_hash"],"ledger_verified":True,"sources_verified":True,"execution_models_verified":executions_verified,"replay_engine":"archived"}


def dispatch(store,body):return Paper(store).dispatch(body)
def accounts(store):return Paper(store).list_accounts()
def account(store,identifier):return Paper(store).get(identifier)
def replay(store,body):
    if not isinstance(body,dict) or set(body)-{"receipt_id","account_id"}:raise ValueError("Replay accepts receipt_id or account_id")
    return Paper(store).replay(**body)
