"""Evidence-bound certification of a finite historical instrument-data scope.

This gate checks declared source attestations and local consistency. A URL,
artifact hash, successfully parsed CSV or arbitrary complete=True flag is never
an assertion that the whole market has been enumerated.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime
from decimal import Decimal,InvalidOperation
from pathlib import Path
import hashlib
import json
import math
import re

from .store import digest

_SOURCE_BYTES=Path(__file__).read_bytes()
_SOURCE_HASH=hashlib.sha256(_SOURCE_BYTES).hexdigest()
MAX_RECORDS=200000
MAX_BYTES=32*1024*1024
COMPONENTS={"identity":"securities","population":"reference_membership","membership":"membership", "aliases":"aliases", "actions":"events", "terminal_values":"terminal_values", "original_vintages":"vintages"}
BASES={"licensed_provider_assertion","reviewed_user_assertion","independent_reconciliation"}
TOP_FIELDS={"schema_version","source","securities","membership","reference_membership","aliases","events","terminal_values","vintages","coverage_declarations","event_reconciliation"}


def _date(value):
    if isinstance(value,dict):
        if value.get("precision")!="date":raise ValueError("date-precision boundary required")
        value=value.get("value")
    if not isinstance(value,str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}",value):raise ValueError("ISO date required")
    return date.fromisoformat(value).toordinal()


def _timestamp(value):
    if not isinstance(value,str):return False
    try:return datetime.fromisoformat(value.replace("Z","+00:00")).tzinfo is not None
    except ValueError:return False


def _hash(value):return isinstance(value,str) and re.fullmatch(r"[0-9a-fA-F]{64}",value) is not None


def _decimal(value):
    if isinstance(value,bool) or not isinstance(value,(int,float,str)):return None
    if isinstance(value,str) and (len(value)>100 or re.fullmatch(r"\d+(?:\.\d{1,12})?",value) is None):return None
    try:
        amount=Decimal(str(value))
        return amount if amount.is_finite() and 0<=amount<=Decimal("1000000000000") else None
    except (InvalidOperation,ValueError):return None


def _strings(values):
    return isinstance(values,list) and bool(values) and all(isinstance(v,str) and bool(v.strip()) for v in values) and len(values)==len(set(values))


def canonical_scope(scope):
    """Exact finite scope; no implicit all-market or original-vintage coverage."""
    fields={"scope_id","start","end","security_ids","asset_types","venues"}
    if not isinstance(scope,dict) or set(scope)!=fields:raise ValueError("scope requires exactly scope_id,start,end,security_ids,asset_types,venues")
    if not isinstance(scope["scope_id"],str) or not scope["scope_id"].strip():raise ValueError("scope_id is required")
    if _date(scope["start"])>=_date(scope["end"]):raise ValueError("scope interval must be nonempty; end is exclusive")
    for name in ("security_ids","asset_types","venues"):
        if not _strings(scope[name]):raise ValueError(name+" must be a nonempty unique string array")
    if len(scope["security_ids"])>MAX_RECORDS:raise ValueError("scope exceeds identifier limit")
    return {key:sorted(value) if isinstance(value,list) else value for key,value in scope.items()}


def scope_hash(scope):return digest(canonical_scope(scope))


def validate_import(bundle):
    """Validate bounded, vendor-neutral JSON; retain incomplete datasets.

    Structural acceptance is deliberately distinct from a coverage certificate.
    Callers store original files, this canonical bundle and its returned hash.
    """
    errors=[]
    if not isinstance(bundle,dict):return {"accepted":False,"errors":["bundle must be an object"],"bundle":None,"bundle_hash":None}
    try:payload=json.dumps(bundle,allow_nan=False,ensure_ascii=False)
    except (TypeError,ValueError):return {"accepted":False,"errors":["bundle must contain finite JSON values"],"bundle":None,"bundle_hash":None}
    if len(payload.encode("utf-8"))>MAX_BYTES:return {"accepted":False,"errors":["bundle exceeds 32 MiB"],"bundle":None,"bundle_hash":None}
    normalized=json.loads(payload)
    if set(normalized)-TOP_FIELDS:errors.append("unknown bundle fields: "+",".join(sorted(set(normalized)-TOP_FIELDS)))
    if normalized.get("schema_version")!=1:errors.append("schema_version must be 1")
    source=normalized.get("source")
    if not isinstance(source,dict) or not isinstance(source.get("source_id"),str) or source.get("basis") not in {"licensed_provider","user_import"}:
        errors.append("source requires source_id and basis licensed_provider or user_import")
    elif not isinstance(source.get("artifact_hashes"),list) or not source["artifact_hashes"] or not all(_hash(h) for h in source["artifact_hashes"]):errors.append("source artifact_hashes must bind original files")
    reconciliation=normalized.get("event_reconciliation",{})
    if not isinstance(reconciliation,dict):errors.append("event_reconciliation must be a normalized object");reconciliation={}
    for field in set(COMPONENTS.values())|{"coverage_declarations"}:
        if field not in normalized:normalized[field]=reconciliation.get(field,[]) if field in {"securities","aliases","events","coverage_declarations"} else []
        if not isinstance(normalized[field],list) or any(not isinstance(row,dict) for row in normalized[field]):errors.append(field+" must be an array of objects")
        elif field!="coverage_declarations":
            text_fields={"security_id","issuer_id","venue","symbol","asset_type","identity_scope","lifecycle_status","event_type","status","kind","currency","purpose","event_id","assertion_id","successor_security_id","revision_id"}
            for row in normalized[field]:
                if any(row.get(key) is not None and not isinstance(row[key],str) for key in text_fields):errors.append(field+" contains a non-text identity/type field");break
    bindings=reconciliation.get("document_bindings",[])
    if not isinstance(bindings,list) or any(not isinstance(d,dict) or not isinstance(d.get("document_id"),str) or not _hash(d.get("raw_hash")) for d in bindings):errors.append("invalid reconciliation document bindings")
    count=sum(len(normalized[field]) for field in set(COMPONENTS.values())|{"coverage_declarations"} if isinstance(normalized[field],list))
    if count>MAX_RECORDS:errors.append("aggregate import exceeds 200000 records; no truncation")
    return {"accepted":not errors,"errors":errors,"bundle":normalized,"bundle_hash":digest(normalized),
            "counts":{name:len(normalized[field]) if isinstance(normalized[field],list) else None for name,field in COMPONENTS.items()},
            "assurance":"Structural JSON validation only; no semantic coverage or licensing certification"}


def component_hashes(bundle):
    accepted=validate_import(bundle)
    if not accepted["accepted"]:raise ValueError("; ".join(accepted["errors"]))
    return {name:digest(accepted["bundle"][field]) for name,field in COMPONENTS.items()}


def _bounds(row):
    start=row.get("start",row.get("valid_from"))
    end=row.get("end",row.get("valid_to"))
    a,b=_date(start),_date(end)
    if a>=b:raise ValueError("bounded nonempty interval required")
    return a,b


def _union(intervals):
    out=[]
    for a,b in sorted(intervals):
        if out and a<=out[-1][1]:out[-1]=(out[-1][0],max(b,out[-1][1]))
        else:out.append((a,b))
    return out


def _covers(required,provided):
    covered=_union(provided)
    return all(any(c<=a and d>=b for c,d in covered) for a,b in _union(required))


def certify(scope,bundle,*,verification_registry=None,require_original_vintage=False):
    """Certify a declared finite roster against separate qualified attestations.

    Registry semantic claims remain vendor/user assertions. This function does
    not independently verify the truth of source documents or enumerate unknown
    market members. Official-document evidence alone cannot certify a master.
    """
    scope=canonical_scope(scope)
    if not isinstance(require_original_vintage,bool):raise ValueError("require_original_vintage must be boolean")
    registry={} if verification_registry is None else verification_registry
    if not isinstance(registry,dict) or any(not isinstance(k,str) or not isinstance(v,dict) for k,v in registry.items()):raise ValueError("verification_registry must be an external ID-to-verification object map")
    digest(registry)  # reject nonfinite/nonserializable policy before processing
    imported=validate_import(bundle)
    result={"kind":"historical-instrument-coverage-certificate","status":"blocked","scope":scope,"scope_hash":digest(scope),
            "bundle_hash":imported["bundle_hash"],"verification_registry_hash":digest(registry),"scope_complete":False,
            "original_vintage_complete":False,"global_complete":False,"require_original_vintage":require_original_vintage,
            "blockers":[],"vintage_blockers":[],"component_checks":{},"verification_basis":[],
            "engine":{"source_sha256":_SOURCE_HASH,"source_path":"quantlab/coverage.py"},
            "assurance":"Finite-scope declared-evidence and consistency gate; semantic truth remains a qualified vendor/user assertion, not an independent external audit",
            "limitations":["No all-market/global coverage inference from a finite roster.","No price-history, index-constituent, execution or return-series certification.","Source URLs/hashes and official event notices alone do not prove complete populations, alias history or realized settlements."]}
    def add(code,component,**detail):result["blockers"].append({"code":code,"component":component,**detail})
    def finish():
        result["blockers"].sort(key=lambda x:(x["component"],x["code"],str(x.get("security_id","")),str(x.get("record_id",""))))
        result["vintage_blockers"].sort(key=lambda x:(x.get("component",""),x["code"],str(x.get("security_id",""))))
        result["scope_complete"]=not result["blockers"]
        result["original_vintage_complete"]=not result["vintage_blockers"] and result["scope_complete"]
        result["status"]="certified" if result["scope_complete"] and (not require_original_vintage or result["original_vintage_complete"]) else "blocked"
        result["receipt_hash"]=digest(result)
        return result
    if not imported["accepted"]:
        add("invalid_import","schema",errors=imported["errors"])
        result["vintage_blockers"].append({"code":"invalid_import","component":"original_vintages"})
        return finish()
    data=imported["bundle"]
    hashes={name:digest(data[field]) for name,field in COMPONENTS.items()}
    artifacts=set(data["source"]["artifact_hashes"])
    documents={d.get("document_id"):d.get("raw_hash") for d in data.get("event_reconciliation",{}).get("document_bindings",[]) if isinstance(d,dict)}
    ids=set(scope["security_ids"]);venues=set(scope["venues"]);assets=set(scope["asset_types"])
    start,end=_date(scope["start"]),_date(scope["end"])
    def references(row):
        refs=row.get("evidence_refs")
        if not isinstance(refs,list) or not refs:return False
        for ref in refs:
            if isinstance(ref,dict):
                if set(ref)!={"document_id","locator"} or not isinstance(ref["document_id"],str) or not isinstance(ref["locator"],str) or not ref["locator"].strip() or documents.get(ref["document_id"]) not in artifacts:return False
            elif not isinstance(ref,str) or not ((ref in artifacts) or (documents.get(ref) in artifacts) or (ref in registry and registry[ref].get("status")=="verified")):return False
        return True
    def qualified(component,vintage=False):
        matching=[]
        for identifier,entry in registry.items():
            if entry.get("status")!="verified" or entry.get("role")!=("original_vintage_coverage" if vintage else "master_coverage"):continue
            if entry.get("basis") not in BASES or not isinstance(entry.get("verified_by"),str) or not entry["verified_by"].strip():continue
            claims=entry.get("component_hashes",{})
            if not isinstance(claims,dict) or entry.get("scope_hash")!=result["scope_hash"] or claims.get(component)!=hashes[component]:continue
            bound=entry.get("artifact_hashes")
            if not isinstance(bound,list) or not bound or not all(_hash(h) and h in artifacts for h in bound):continue
            referenced=set()
            for row in data[COMPONENTS[component]]:
                refs=row.get("evidence_refs",[])
                if not isinstance(refs,list):continue
                for ref in refs:
                    if isinstance(ref,dict):
                        if isinstance(ref.get("document_id"),str) and documents.get(ref["document_id"]):referenced.add(documents[ref["document_id"]])
                    elif isinstance(ref,str):
                        if ref in artifacts:referenced.add(ref)
                        elif documents.get(ref):referenced.add(documents[ref])
            if not referenced<=set(bound):continue
            matching.append(identifier)
            result["verification_basis"].append({"verification_id":identifier,"component":component,"basis":entry["basis"],"verified_by":entry["verified_by"]})
        return sorted(matching)
    for component in ("identity","population","membership","aliases","actions","terminal_values"):
        verification=qualified(component)
        result["component_checks"][component]={"records_hash":hashes[component],"count":len(data[COMPONENTS[component]]),"qualified_verifications":verification}
        if not verification:add("qualified_scope_attestation_missing",component)
    securities=defaultdict(list)
    for row in data["securities"]:securities[row.get("security_id")].append(row)
    for identifier in sorted(ids):
        records=securities[identifier]
        if len(records)!=1:add("missing_or_duplicate_security_identity","identity",security_id=identifier);continue
        security=records[0]
        if security.get("identity_scope")!="persistent_security":add("persistent_security_identity_unverified","identity",security_id=identifier)
        if security.get("asset_type") not in assets:add("asset_type_outside_scope","identity",security_id=identifier)
        if not references(security):add("identity_evidence_missing","identity",security_id=identifier)
    membership={};reference={};termination_exits=[]
    for name,target in (("membership",membership),("reference_membership",reference)):
        for index,row in enumerate(data[name]):
            identifier=row.get("security_id")
            if identifier not in ids:continue
            if row.get("venue") not in venues:add("venue_outside_scope",name,security_id=identifier);continue
            try:a,b=_bounds(row)
            except ValueError:add("invalid_membership_interval",name,security_id=identifier,record_id=index);continue
            a,b=max(a,start),min(b,end)
            if a>=b:continue
            if not references(row):add("membership_evidence_missing",name,security_id=identifier,record_id=index)
            if b<end and row.get("exit_reason") not in {"venue_transfer","termination","universe_exit"}:add("unclassified_membership_exit",name,security_id=identifier,record_id=index)
            if b<end and row.get("exit_reason")=="termination":termination_exits.append((identifier,b,name))
            target.setdefault((identifier,row["venue"]),[]).append((a,b))
    for identifier in sorted(ids):
        if not any(key[0]==identifier for key in reference):add("reference_member_missing","population",security_id=identifier)
    for key in sorted(set(membership)|set(reference)):
        if _union(membership.get(key,[]))!=_union(reference.get(key,[])):add("membership_reference_mismatch","membership",security_id=key[0],venue=key[1])
    aliases=defaultdict(list);alias_owners=defaultdict(list)
    for index,row in enumerate(data["aliases"]):
        identifier=row.get("security_id")
        if identifier not in ids:continue
        # Transition boundaries document an event, not an alias's unknown full
        # lifetime. Bounded reviewed intervals establish coverage independently.
        if row.get("boundary_only"):continue
        try:a,b=_bounds(row)
        except ValueError:add("unbounded_or_invalid_alias","aliases",security_id=identifier,record_id=index);continue
        a,b=max(a,start),min(b,end)
        if a>=b:continue
        if row.get("venue") not in venues or not isinstance(row.get("symbol"),str) or not row["symbol"].strip():add("invalid_alias_identity","aliases",security_id=identifier,record_id=index);continue
        if not references(row):add("alias_evidence_missing","aliases",security_id=identifier,record_id=index)
        aliases[(identifier,row["venue"])].append((a,b))
        alias_owners[(row["venue"],row["symbol"])].append((a,b,identifier))
    for key,intervals in membership.items():
        if not _covers(intervals,aliases.get(key,[])):add("alias_history_gap","aliases",security_id=key[0],venue=key[1])
    for key,intervals in alias_owners.items():
        # One bounded diagnostic per connected conflicting cluster, rather than
        # enumerating quadratically many pairs in a large nested alias input.
        owners=set();maximum_end=None;records=0
        def report_cluster():
            if len(owners)>1:
                sample=sorted(owners)[:16]
                add("overlapping_alias_ownership","aliases",security_id=sample[0],venue=key[0],symbol=key[1],
                    owner_count=len(owners),record_count=records,security_ids_sample=sample,details_omitted=max(0,len(owners)-len(sample)))
        for a,b,identifier in sorted(intervals):
            if maximum_end is not None and a>=maximum_end:
                report_cluster();owners=set();records=0;maximum_end=None
            owners.add(identifier);records+=1;maximum_end=b if maximum_end is None else max(maximum_end,b)
        report_cluster()
    scoped_events=[];event_ids=set()
    for index,event in enumerate(data["events"]):
        identifier=event.get("security_id")
        if identifier not in ids:continue
        try:when=_date(event.get("effective",event.get("effective_date")))
        except ValueError:add("unknown_event_effective_date","actions",security_id=identifier,record_id=index);continue
        if not start<=when<end:continue
        scoped_events.append(event)
        event_id=event.get("event_id",event.get("assertion_id"))
        if not isinstance(event_id,str) or not event_id or event_id in event_ids:add("missing_or_duplicate_event_identity","actions",security_id=identifier,record_id=index)
        event_ids.add(event_id)
        if not references(event):add("event_evidence_missing","actions",security_id=identifier,record_id=index)
        if event.get("verification_status") not in {None,"verified","claim_bound_review"}:add("unverified_event_assertion","actions",security_id=identifier,record_id=index)
        terms=event.get("terms",{});kind=event.get("event_type")
        if kind not in {"symbol_change","alias_interval","delisting","trading_suspension","cash_merger","split","dividend"}:add("unsupported_event_type","actions",security_id=identifier,record_id=index)
        if not isinstance(terms,dict):add("invalid_event_terms","actions",security_id=identifier,record_id=index);continue
        if kind=="split":
            ratio=_decimal(terms.get("ratio",terms.get("new_shares_per_old_share")))
            numerator,denominator=terms.get("new_shares"),terms.get("old_shares")
            explicit=type(numerator) is int and type(denominator) is int and 1<=numerator<=1000000000 and 1<=denominator<=1000000000
            supplied_pair="new_shares" in terms or "old_shares" in terms
            if (supplied_pair and not explicit) or (not explicit and (ratio is None or ratio<=0)):add("split_terms_missing","actions",security_id=identifier,record_id=index)
            if explicit and ratio is not None and ratio!=Decimal(numerator)/Decimal(denominator):add("conflicting_split_terms","actions",security_id=identifier,record_id=index)
        if kind in {"dividend","cash_merger"}:
            amount=_decimal(terms.get("cash_per_share",terms.get("amount")))
            if amount is None or not isinstance(terms.get("currency"),str) or re.fullmatch(r"[A-Z]{3}",terms["currency"]) is None:add("cash_entitlement_terms_missing","actions",security_id=identifier,record_id=index)
    outcomes=defaultdict(list)
    for index,row in enumerate(data["terminal_values"]):
        identifier=row.get("security_id")
        if identifier not in ids:continue
        valid=row.get("status")=="confirmed" and references(row)
        valid=valid and row.get("purpose") in {"terminal","event_payment"}
        value=_decimal(row.get("value"))
        valid=valid and value is not None and isinstance(row.get("currency"),str) and re.fullmatch(r"[A-Z]{3}",row["currency"]) is not None
        valid=valid and row.get("kind") in {"confirmed_cash","confirmed_recovery","verified_zero","confirmed_conversion","confirmed_payment"}
        try:_date(row.get("effective_date"))
        except ValueError:valid=False
        if row.get("kind")=="verified_zero" and value!=0:valid=False
        if row.get("kind")=="confirmed_conversion":
            ratio=_decimal(row.get("conversion_ratio"));successor=row.get("successor_security_id")
            identity=securities.get(successor,[])
            if len(identity)!=1 or identity[0].get("identity_scope")!="persistent_security" or not references(identity[0]) or ratio is None or ratio<=0:valid=False
        if not valid:add("unconfirmed_or_invalid_terminal_value","terminal_values",security_id=identifier,record_id=index)
        else:outcomes[identifier].append(row)
    for identifier in sorted(ids):
        rows=securities[identifier]
        if len(rows)!=1:continue
        security=rows[0]
        state=security.get("lifecycle_status")
        if state not in {"ongoing","terminated"}:add("lifecycle_status_unverified","identity",security_id=identifier);continue
        if state=="ongoing" and security.get("termination_date") is not None:add("contradictory_lifecycle_status","identity",security_id=identifier)
        if state=="terminated":
            try:terminated=_date(security.get("termination_date"))
            except ValueError:add("termination_date_missing","terminal_values",security_id=identifier);continue
            if start<=terminated<end and not any(r.get("purpose")=="terminal" and r.get("kind") in {"confirmed_cash","confirmed_recovery","verified_zero","confirmed_conversion"} and _date(r["effective_date"])>=terminated for r in outcomes[identifier]):add("terminal_outcome_missing","terminal_values",security_id=identifier)
        for (member_id,venue),intervals in membership.items():
            if member_id==identifier and state=="terminated" and any(b>terminated for a,b in intervals):add("membership_after_termination","membership",security_id=identifier,venue=venue)
    for identifier,exit_date,component in termination_exits:
        records=securities.get(identifier,[])
        try:consistent=len(records)==1 and records[0].get("lifecycle_status")=="terminated" and _date(records[0].get("termination_date"))==exit_date
        except ValueError:consistent=False
        if not consistent:add("termination_reference_lifecycle_mismatch",component,security_id=identifier)
    for event in scoped_events:
        if event.get("event_type") not in {"dividend","cash_merger"}:continue
        event_id=event.get("event_id",event.get("assertion_id"))
        terms=event.get("terms",{})
        try:due=_date(terms.get("payment_date",terms.get("payment_at",event.get("effective",event.get("effective_date")))))
        except (ValueError,AttributeError):due=end-1
        if due<end and not any(r.get("event_id")==event_id and event_id is not None for r in outcomes[event["security_id"]]):
            add("confirmed_cash_payment_missing","terminal_values",security_id=event["security_id"],record_id=event_id)
        for outcome in outcomes[event["security_id"]]:
            if outcome.get("event_id")==event_id and event_id is not None:
                amount=_decimal(terms.get("cash_per_share",terms.get("amount")))
                if outcome.get("currency")!=terms.get("currency") or (amount is not None and _decimal(outcome.get("value"))!=amount):add("payment_entitlement_mismatch","terminal_values",security_id=event["security_id"],record_id=event_id)
    reconciliation=data.get("event_reconciliation",{})
    if reconciliation.get("quarantined"):add("unresolved_event_quarantine","actions",count=len(reconciliation["quarantined"]))
    # Explicit no-event/no-termination attestations are still required above:
    # an empty event/outcome array has a hash, but conveys no completeness alone.
    vintage_checks=qualified("original_vintages",vintage=True)
    if not vintage_checks:result["vintage_blockers"].append({"code":"original_vintage_attestation_missing","component":"original_vintages"})
    if not data["vintages"]:result["vintage_blockers"].append({"code":"original_revision_ledger_missing","component":"original_vintages"})
    for name in ("securities","membership","reference_membership","aliases","events","terminal_values"):
        for row in data[name]:
            if row.get("security_id") in ids and (not _timestamp(row.get("available_at")) or row.get("publication_basis")!="verified_original_publication"):
                result["vintage_blockers"].append({"code":"original_publication_unverified","component":name,"security_id":row.get("security_id")})
    for index,row in enumerate(data["vintages"]):
        if not row.get("revision_id") or not _hash(row.get("record_hash")) or not _timestamp(row.get("published_at")) or not references(row):result["vintage_blockers"].append({"code":"invalid_revision_ledger","component":"original_vintages","record_id":index})
    ledger={};ledger_rows=defaultdict(list)
    current_record_hashes={digest(row) for name in ("securities","membership","reference_membership","aliases","events","terminal_values") for row in data[name] if row.get("security_id") in ids}
    for row in data["vintages"]:
        key=row.get("revision_id")
        if not isinstance(key,str) or not key:continue
        if key in ledger:result["vintage_blockers"].append({"code":"duplicate_revision_identity","component":"original_vintages"})
        ledger[key]=row
        if isinstance(row.get("record_hash"),str):ledger_rows[row["record_hash"]].append(row)
        if row.get("record_hash") not in current_record_hashes:
            historical=row.get("historical_record")
            if not isinstance(historical,dict) or digest(historical)!=row.get("record_hash"):result["vintage_blockers"].append({"code":"historical_revision_payload_missing","component":"original_vintages"})
    for name in ("securities","membership","reference_membership","aliases","events","terminal_values"):
        for row in data[name]:
            if row.get("security_id") not in ids:continue
            matches=ledger_rows[digest(row)]
            if not matches:result["vintage_blockers"].append({"code":"original_record_version_missing","component":name,"security_id":row.get("security_id")})
            elif _timestamp(row.get("available_at")) and not any(_timestamp(v.get("published_at")) and datetime.fromisoformat(v["published_at"].replace("Z","+00:00"))==datetime.fromisoformat(row["available_at"].replace("Z","+00:00")) for v in matches):
                result["vintage_blockers"].append({"code":"publication_revision_mismatch","component":name,"security_id":row.get("security_id")})
    done=set()
    for key in ledger:
        node=key;path=set()
        while node is not None and node not in done:
            if node in path:result["vintage_blockers"].append({"code":"revision_cycle","component":"original_vintages"});break
            if node not in ledger:result["vintage_blockers"].append({"code":"missing_revision_ancestor","component":"original_vintages"});break
            path.add(node);previous=ledger[node].get("supersedes")
            if previous is not None and not isinstance(previous,str):result["vintage_blockers"].append({"code":"invalid_revision_ancestor","component":"original_vintages"});break
            if previous in ledger and _timestamp(ledger[node].get("published_at")) and _timestamp(ledger[previous].get("published_at")) and datetime.fromisoformat(ledger[node]["published_at"].replace("Z","+00:00"))<datetime.fromisoformat(ledger[previous]["published_at"].replace("Z","+00:00")):
                result["vintage_blockers"].append({"code":"revision_predates_ancestor","component":"original_vintages"})
            node=previous
        done.update(path)
    result["verification_basis"].sort(key=lambda x:(x["component"],x["verification_id"]))
    return finish()
