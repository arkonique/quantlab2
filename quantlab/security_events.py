"""Offline, evidence-bound security events with explicit local identity.

Artifact hashes and source-host policies validate bindings, not semantic truth.
Reviewed assertions require an independently supplied, claim-bound review record.
No ticker joins, permanent-ID creation, prices or realized cashflows are inferred.
"""
from __future__ import annotations

from collections import defaultdict, deque
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
import hashlib
from pathlib import Path
import re
from urllib.parse import urlsplit
import uuid

from .store import canonical, digest

_SOURCE_BYTES=Path(__file__).read_bytes()
_SOURCE_HASH=hashlib.sha256(_SOURCE_BYTES).hexdigest()
EVENT_TYPES={"symbol_change","alias_interval","delisting","trading_suspension","cash_merger","split","dividend"}
MAX_RAW_BYTES=32*1024*1024


def claim_hash(record):
    """Hash the exact asserted input, excluding its quality label/review pointer."""
    if not isinstance(record,dict):raise ValueError("A claim must be an object")
    return digest({key:value for key,value in record.items() if key not in {"evidence_status","verification_ref"}})


def _text(value,label,maximum=300):
    if not isinstance(value,str) or not value or value.strip()!=value or len(value)>maximum or any(ord(c)<32 for c in value):
        raise ValueError("Invalid "+label)
    return value


def _sha(value,label="hash"):
    if not isinstance(value,str) or not re.fullmatch(r"[0-9a-f]{64}",value):raise ValueError("Invalid "+label)
    return value


def _instant(value):
    if not isinstance(value,str):raise ValueError("A timezone-qualified timestamp is required")
    try:parsed=datetime.fromisoformat(value.replace("Z","+00:00"))
    except ValueError:raise ValueError("Invalid timestamp") from None
    if parsed.tzinfo is None:raise ValueError("Timestamp requires an explicit timezone")
    return parsed.astimezone(timezone.utc)


def _iso(value):return value.isoformat().replace("+00:00","Z")


def _day(value):
    if not isinstance(value,str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}",value):raise ValueError("An ISO calendar date is required")
    date.fromisoformat(value)
    return value


def _point(value):
    if not isinstance(value,dict) or set(value)!={"value","precision"}:raise ValueError("Timepoints require exactly value and precision")
    if value["precision"]=="date":return {"value":_day(value["value"]),"precision":"date"}
    if value["precision"]=="timestamp":return {"value":_iso(_instant(value["value"])),"precision":"timestamp"}
    raise ValueError("Timepoint precision must be date or timestamp")


def _bounds(point):
    if point["precision"]=="timestamp":
        instant=_instant(point["value"]);return instant,instant
    start=datetime.combine(date.fromisoformat(point["value"]),datetime.min.time(),timezone.utc)
    # These internal bounds order calendar labels only. A date never becomes a
    # published timestamp or an inferred exchange opening time in the output.
    end=datetime.max.replace(tzinfo=timezone.utc) if point["value"]=="9999-12-31" else start+timedelta(days=1)-timedelta(microseconds=1)
    return start,end


def _same_or_before(a,b):
    return a==b or _bounds(a)[1]<_bounds(b)[0]


def _overlap(a,b):
    return not (_same_or_before(a[1],b[0]) or _same_or_before(b[1],a[0]))


def _local(value,kind):
    prefix="qls:" if kind=="security" else "qli:"
    if not isinstance(value,str) or not value.startswith(prefix):raise ValueError("Explicit "+prefix+"UUID local identity is required")
    try:normalized=str(uuid.UUID(value[len(prefix):]))
    except (ValueError,AttributeError):raise ValueError("Invalid explicit local UUID") from None
    return prefix+normalized


def _cash(value):
    if not isinstance(value,str) or not re.fullmatch(r"\d+(?:\.\d{1,12})?",value):raise ValueError("Cash terms must be an explicit nonnegative decimal string")
    try:amount=Decimal(value)
    except InvalidOperation:raise ValueError("Invalid cash amount") from None
    if not amount.is_finite() or amount>Decimal("1000000000000"):raise ValueError("Cash amount outside supported range")
    return format(amount,"f")


def reconcile_manifest(manifest,raw_artifacts,*,trusted_authorities,verification_registry=None,knowledge_as_of=None):
    """Normalize explicit claims and quarantine unresolved evidence, without IO.

    raw_artifacts uses canonical Store.blob hashes. Verification records are
    caller-trusted human/provider review assertions, not automatic certification.
    """
    if not isinstance(manifest,dict) or type(manifest.get("schema_version")) is not int or manifest.get("schema_version")!=1 or set(manifest)-{"schema_version","name","documents","issuers","securities","assertions","coverage_declarations"}:
        raise ValueError("Invalid security-event manifest schema")
    if not isinstance(raw_artifacts,dict) or not isinstance(trusted_authorities,dict):raise ValueError("Artifacts and authority policy must be mappings")
    reviews={} if verification_registry is None else verification_registry
    if not isinstance(reviews,dict):raise ValueError("verification_registry must be a mapping")
    sections={name:manifest.get(name,[]) for name in ("documents","issuers","securities","assertions","coverage_declarations")}
    if any(not isinstance(rows,list) for rows in sections.values()) or sum(map(len,sections.values()))>10000 or len(canonical(manifest))>8*1024*1024:
        raise ValueError("Manifest exceeds 10,000 records or 8 MiB")
    cutoff=_instant(knowledge_as_of) if knowledge_as_of is not None else None
    out={"schema_version":1,"kind":"security-event-reconciliation","name":str(manifest.get("name","Security event evidence"))[:300],
         "manifest_hash":digest(manifest),"trust_policy_hash":digest(trusted_authorities),"verification_registry_hash":digest(reviews),
         "knowledge_as_of":_iso(cutoff) if cutoff else None,"engine":{"source_sha256":_SOURCE_HASH,"source_path":"quantlab/security_events.py"},
         "documents":[],"document_bindings":[],"issuers":[],"securities":[],"events":[],"aliases":[],"coverage_declarations":[],
         "supersession_lineage":[],"quarantined":[],"limitations":[
             "Hash and trusted-host agreement validates artifact bindings, not whether text proves an asserted fact or where offline bytes originated.",
             "Reviewed assertions are claims by the named caller-trusted review authority, not automatic external certification.",
             "Local IDs are explicitly assigned labels; no permanent identity or ticker-only continuity is inferred.",
             "Event terms do not prove payment, settlement, terminal value, executable prices or realized returns."]}
    def quarantine(kind,record,reason,identifier=None):
        out["quarantined"].append({"kind":kind,"record_id":identifier,"reason":reason,"record":record,"record_hash":digest(record)})
    documents={};seen_artifacts=set();total_artifact_bytes=0
    doc_counts=defaultdict(int)
    for record in sections["documents"]:
        if isinstance(record,dict) and isinstance(record.get("document_id"),str):doc_counts[record["document_id"]]+=1
    for record in sections["documents"]:
        identifier=record.get("document_id") if isinstance(record,dict) else None
        try:
            if not isinstance(record,dict) or set(record)-{"document_id","authority_id","source_url","raw_hash","first_observed_at","published"}:raise ValueError("Invalid document fields")
            identifier=_text(identifier,"document ID",100)
            if doc_counts[identifier]!=1:raise ValueError("Duplicate document ID")
            authority_id=_text(record.get("authority_id"),"authority ID",100)
            authority=trusted_authorities.get(authority_id)
            if not isinstance(authority,dict) or authority.get("kind") not in {"exchange","regulator","issuer"} or not isinstance(authority.get("hosts"),list) or not authority["hosts"] or not authority.get("basis"):
                raise ValueError("Unknown or incomplete trusted-authority policy")
            url=_text(record.get("source_url"),"official source URL",4096);parsed=urlsplit(url)
            if parsed.scheme!="https" or parsed.username or parsed.password or parsed.fragment or parsed.port not in (None,443) or parsed.hostname not in authority["hosts"]:
                raise ValueError("Source URL is outside the exact trusted HTTPS authority hosts")
            sha=_sha(record.get("raw_hash"),"raw artifact hash")
            if sha not in raw_artifacts or digest(raw_artifacts[sha])!=sha:raise ValueError("Missing or changed archived raw artifact")
            if sha not in seen_artifacts:
                size=len(canonical(raw_artifacts[sha]))
                if total_artifact_bytes+size>MAX_RAW_BYTES:raise ValueError("Referenced raw artifacts exceed 32 MiB")
                total_artifact_bytes+=size;seen_artifacts.add(sha)
            observed=_instant(record.get("first_observed_at"))
            if cutoff and observed>cutoff:raise ValueError("Document first observed after knowledge cutoff")
            published=_point(record["published"]) if record.get("published") is not None else None
            if published and _bounds(published)[0]>observed:raise ValueError("Document publication is after first observation")
            normalized={**record,"first_observed_at":_iso(observed),"published":published,"authority_kind":authority["kind"],
                        "artifact_validation":"canonical_hash_verified_and_host_allowlisted","semantic_truth_certified":False}
            documents[identifier]=normalized;out["documents"].append(normalized)
            out["document_bindings"].append({key:normalized[key] for key in ("document_id","authority_id","source_url","raw_hash","first_observed_at","published")})
        except (ValueError,TypeError,KeyError) as exc:quarantine("document",record,str(exc),identifier)

    def evidence(record):
        refs=record.get("evidence_refs")
        if not isinstance(refs,list) or not 1<=len(refs)<=100:raise ValueError("Explicit document evidence references are required")
        bound=[]
        for ref in refs:
            if not isinstance(ref,dict) or set(ref)!={"document_id","locator"}:raise ValueError("Evidence references require document_id and locator")
            if ref["document_id"] not in documents:raise ValueError("Referenced document is missing, untrusted or ineligible")
            _text(ref["locator"],"evidence locator",1000);bound.append(dict(ref))
        refs=sorted(bound,key=lambda ref:(ref["document_id"],ref["locator"]))
        observed=max(_instant(documents[ref["document_id"]]["first_observed_at"]) for ref in refs)
        known=observed
        status=record.get("evidence_status","extracted_validated")
        if status not in {"extracted_validated","reviewed_assertion"}:raise ValueError("Unknown evidence status")
        review_ref=record.get("verification_ref");fingerprint=claim_hash(record)
        if status=="reviewed_assertion":
            review=reviews.get(review_ref)
            hashes={documents[ref["document_id"]]["raw_hash"] for ref in refs}
            if not isinstance(review,dict) or review.get("status")!="reviewed" or not review.get("reviewer") or review.get("claim_hash")!=fingerprint or not isinstance(review.get("raw_hashes"),list) or not hashes<=set(review["raw_hashes"]):
                raise ValueError("Missing or mismatched claim-bound verification record")
            reviewed=_instant(review.get("reviewed_at"))
            if reviewed<known:raise ValueError("Review predates its observed source evidence")
            known=max(known,reviewed)
        elif review_ref is not None:raise ValueError("Unreviewed extraction cannot carry an unvalidated verification pointer")
        if cutoff and known>cutoff:raise ValueError("Evidence/review became known after knowledge cutoff")
        return {"evidence_refs":refs,"evidence_status":status,"verification_ref":review_ref,
                "verification_status":"claim_bound_review" if status=="reviewed_assertion" else "structural_and_artifact_validation_only",
                "claim_hash":fingerprint,"first_observed_at":_iso(observed),"known_from":_iso(known)}

    def external_ids(record,kind):
        values=record.get("external_ids",[])
        if not isinstance(values,list) or len(values)>50:raise ValueError("external_ids must be a bounded list")
        result=[];allowed={"CIK","LEI"} if kind=="issuer" else {"CUSIP","ISIN","FIGI","SEDOL"}
        for value in values:
            if not isinstance(value,dict) or set(value)!={"scheme","value"} or value["scheme"] not in allowed:raise ValueError("Identifier scope differs from issuer/security identity")
            result.append({"scheme":value["scheme"],"value":_text(value["value"],"external identifier",100)})
        return sorted(result,key=lambda value:(value["scheme"],value["value"]))

    registries={"issuer":{},"security":{}}
    for kind,section,id_field in (("issuer","issuers","issuer_id"),("security","securities","security_id")):
        counts=defaultdict(int)
        for record in sections[section]:
            if isinstance(record,dict) and isinstance(record.get(id_field),str):
                try:counts[_local(record[id_field],kind)]+=1
                except ValueError:pass
        for record in sections[section]:
            identifier=record.get(id_field) if isinstance(record,dict) else None
            try:
                allowed={id_field,"external_ids","evidence_refs","evidence_status","verification_ref"}|({"name"} if kind=="issuer" else {"issuer_id","description","source_listing_ids"})
                if not isinstance(record,dict) or set(record)-allowed:raise ValueError("Unknown identity fields")
                identifier=_local(identifier,kind)
                if counts[identifier]!=1 or identifier in registries[kind]:raise ValueError("Duplicate explicit local identity")
                normalized={id_field:identifier,"external_ids":external_ids(record,kind),**evidence(record)}
                if kind=="issuer":normalized["name"]=_text(record.get("name"),"issuer name",1000)
                else:
                    issuer=_local(record["issuer_id"],"issuer") if record.get("issuer_id") is not None else None
                    if issuer is not None and issuer not in registries["issuer"]:raise ValueError("Security references an unresolved issuer")
                    normalized.update(issuer_id=issuer,description=_text(record.get("description"),"security/class description",1000))
                    bindings=record.get("source_listing_ids",[])
                    if not isinstance(bindings,list) or len(bindings)>1000:raise ValueError("source_listing_ids must be a bounded explicit list")
                    normalized["source_listing_ids"]=[];unique_bindings={}
                    for binding in bindings:
                        if not isinstance(binding,dict) or set(binding)!={"source_id","listing_id"}:raise ValueError("Listing bindings require source_id and listing_id, never ticker matching")
                        item={"source_id":_text(binding["source_id"],"source ID",100),"listing_id":_text(binding["listing_id"],"source listing ID",200)}
                        unique_bindings[(item["source_id"],item["listing_id"])]=item
                    normalized["source_listing_ids"]=[unique_bindings[key] for key in sorted(unique_bindings)]
                    normalized["source_listing_duplicate_bindings_removed"]=len(bindings)-len(unique_bindings)
                    if issuer:normalized["known_from"]=_iso(max(_instant(normalized["known_from"]),_instant(registries["issuer"][issuer]["known_from"])))
                registries[kind][identifier]=normalized
            except (ValueError,TypeError,KeyError) as exc:quarantine(kind,record,str(exc),identifier)
    bindings=defaultdict(set)
    for identifier,record in registries["security"].items():
        for binding in record["source_listing_ids"]:bindings[("listing",binding["source_id"],binding["listing_id"])].add(identifier)
        for external in record["external_ids"]:bindings[("external",external["scheme"],external["value"])].add(identifier)
    ambiguous={identifier for owners in bindings.values() if len(owners)>1 for identifier in owners}
    for identifier in sorted(ambiguous):
        quarantine("security",registries["security"].pop(identifier),"Conflicting explicit listing/external-ID ownership",identifier)
    out["issuers"]=sorted(registries["issuer"].values(),key=lambda record:record["issuer_id"])
    out["securities"]=sorted(registries["security"].values(),key=lambda record:record["security_id"])

    def terms_for(record):
        kind=record["event_type"];terms=record.get("terms")
        if not isinstance(terms,dict):raise ValueError("Event terms must be an object")
        allowed={"symbol_change":{"venue","from_symbol","to_symbol"},"alias_interval":{"venue","symbol","valid_from","valid_to"},
                 "delisting":{"venue","reason"},"trading_suspension":{"venue","end","reason"},
                 "cash_merger":{"cash_per_share","currency","acquirer_issuer_id","conditions","payment_at"},
                 "split":{"new_shares","old_shares"},"dividend":{"cash_per_share","currency","record_at","payment_at","conditions"}}[kind]
        if set(terms)-allowed:raise ValueError("Unknown terms for "+kind)
        result={}
        for name in ("venue","symbol","from_symbol","to_symbol","reason","conditions"):
            if name in terms:result[name]=_text(terms[name],name,2000 if name in {"reason","conditions"} else 100)
        if kind in {"symbol_change","alias_interval","delisting","trading_suspension"} and "venue" not in result:raise ValueError("Explicit venue is required")
        if kind=="symbol_change":
            if not {"from_symbol","to_symbol"}<=result.keys() or result["from_symbol"]==result["to_symbol"]:raise ValueError("Symbol change requires distinct explicit symbols")
        if kind=="alias_interval":
            if "symbol" not in result:raise ValueError("Alias interval requires a symbol")
            result.update(valid_from=_point(terms.get("valid_from")),valid_to=_point(terms.get("valid_to")))
            if not _bounds(result["valid_from"])[1]<_bounds(result["valid_to"])[0]:raise ValueError("Alias interval must have unambiguous increasing explicit bounds")
            if _point(record["effective"])!=result["valid_from"]:raise ValueError("Alias effective time must equal its explicit start")
        if kind=="trading_suspension" and terms.get("end") is not None:
            result["end"]=_point(terms["end"])
            if not _bounds(_point(record["effective"]))[1]<_bounds(result["end"])[0]:raise ValueError("Suspension end must be later than its start")
        if kind in {"cash_merger","dividend"}:
            result["cash_per_share"]=_cash(terms.get("cash_per_share"))
            currency=terms.get("currency")
            if not isinstance(currency,str) or not re.fullmatch(r"[A-Z]{3}",currency):raise ValueError("Explicit three-letter cash currency is required")
            result["currency"]=currency
            for field in ("payment_at","record_at"):
                if field in terms:result[field]=_point(terms[field])
            if terms.get("acquirer_issuer_id") is not None:
                issuer=_local(terms["acquirer_issuer_id"],"issuer")
                if issuer not in registries["issuer"]:raise ValueError("Acquirer issuer is unresolved")
                result["acquirer_issuer_id"]=issuer
        if kind=="split":
            for field in ("new_shares","old_shares"):
                value=terms.get(field)
                if type(value) is not int or not 1<=value<=1000000000:raise ValueError("Split numerator/denominator must be positive bounded integers")
                result[field]=value
        return result

    assertions={};raw_assertions={};counts=defaultdict(int)
    for record in sections["assertions"]:
        if isinstance(record,dict) and isinstance(record.get("assertion_id"),str):counts[record["assertion_id"]]+=1
    for record in sections["assertions"]:
        identifier=record.get("assertion_id") if isinstance(record,dict) else None
        try:
            if not isinstance(record,dict) or set(record)-{"assertion_id","event_key","event_type","security_id","effective","announced","terms","evidence_refs","evidence_status","verification_ref","supersedes"}:raise ValueError("Unknown assertion fields")
            identifier=_text(identifier,"assertion ID",100)
            if counts[identifier]!=1:raise ValueError("Duplicate assertion ID")
            event_key=_text(record.get("event_key"),"event key",200)
            kind=record.get("event_type")
            if kind not in EVENT_TYPES:raise ValueError("Unsupported security event type")
            security=_local(record.get("security_id"),"security")
            if security not in registries["security"]:raise ValueError("Assertion requires a resolved explicit security identity")
            quality=evidence(record);effective=_point(record.get("effective"));announced=_point(record["announced"]) if record.get("announced") is not None else None
            known=max(_instant(quality["known_from"]),_instant(registries["security"][security]["known_from"]))
            if announced and _bounds(announced)[0]>known:raise ValueError("Announcement follows first observation/review")
            supersedes=record.get("supersedes",[])
            if not isinstance(supersedes,list) or len(supersedes)>100 or any(not isinstance(value,str) or not value for value in supersedes):raise ValueError("supersedes must contain assertion IDs")
            terms=terms_for(record)
            normalized={"assertion_id":identifier,"event_key":event_key,"event_type":kind,"security_id":security,
                        "issuer_id":registries["security"][security]["issuer_id"],"effective":effective,"announced":announced,"terms":terms,
                        **quality,"known_from":_iso(known),"supersedes":sorted(set(supersedes)),
                        "available_at":announced["value"] if announced and announced["precision"]=="timestamp" and quality["evidence_status"]=="reviewed_assertion" else None,
                        "available_at_basis":"reviewed_asserted_announcement_timestamp" if announced and announced["precision"]=="timestamp" and quality["evidence_status"]=="reviewed_assertion" else "unknown_original_publication_time",
                        "original_vintage_verified":False,
                        "payment_confirmed":False,"realized_cashflow":None,"terminal_value":None}
            normalized["event_id"]=digest({key:normalized[key] for key in ("event_key","event_type","security_id","effective","announced","terms")})
            assertions[identifier]=normalized;raw_assertions[identifier]=record
        except (ValueError,TypeError,KeyError) as exc:quarantine("assertion",record,str(exc),identifier)
    invalid={};parents={}
    for identifier,record in assertions.items():
        for previous in record["supersedes"]:
            ancestor=assertions.get(previous)
            if ancestor is None or any(record[key]!=ancestor[key] for key in ("event_key","event_type","security_id")):
                invalid[identifier]="Missing or incompatible supersession ancestor";continue
            if _instant(record["known_from"])<_instant(ancestor["known_from"]):invalid[identifier]="Supersession predates its ancestor's knowledge"
            parents.setdefault(identifier,[]).append(previous)
            out["supersession_lineage"].append({"assertion_id":identifier,"supersedes":previous})
    # Linear iterative DFS avoids both recursion limits and exponential walks
    # through a correction DAG. Invalidity propagates to all dependent children.
    colors={};reverse=defaultdict(list)
    for child,ancestors in parents.items():
        for previous in ancestors:reverse[previous].append(child)
    for identifier in assertions:
        if colors.get(identifier):continue
        path=[identifier];positions={identifier:0};colors[identifier]=1
        stack=[(identifier,iter(parents.get(identifier,[])))]
        while stack:
            node,iterator=stack[-1]
            try:previous=next(iterator)
            except StopIteration:
                colors[node]=2;stack.pop();positions.pop(node,None);path.pop();continue
            if colors.get(previous)==1:
                for member in path[positions[previous]:]:invalid[member]="Cyclic supersession evidence"
            elif not colors.get(previous):
                colors[previous]=1;positions[previous]=len(path);path.append(previous)
                stack.append((previous,iter(parents.get(previous,[]))))
    queue=deque(invalid)
    while queue:
        previous=queue.popleft()
        for child in reverse[previous]:
            if child not in invalid:invalid[child]="Supersession depends on quarantined evidence";queue.append(child)
    superseded={previous for identifier,ancestors in parents.items() if identifier not in invalid for previous in ancestors}
    out["superseded_assertion_ids"]=sorted(superseded)
    grouped=defaultdict(list)
    for identifier,record in assertions.items():
        if identifier in invalid:quarantine("assertion",raw_assertions[identifier],invalid[identifier],identifier)
        elif identifier not in superseded:grouped[record["event_key"]].append(record)
    accepted=[]
    for key,records in grouped.items():
        if len({record["event_id"] for record in records})>1:
            for record in records:quarantine("assertion",raw_assertions[record["assertion_id"]],"Conflicting or forked surviving assertions for event_key",record["assertion_id"])
            continue
        chosen=dict(sorted(records,key=lambda record:(record["evidence_status"]!="reviewed_assertion",record["assertion_id"]))[0])
        chosen["supporting_assertion_ids"]=sorted(record["assertion_id"] for record in records)
        chosen["known_from"]=_iso(max(_instant(record["known_from"]) for record in records))
        accepted.append(chosen)
    semantic_conflicts=set()
    aliases=[record for record in accepted if record["event_type"]=="alias_interval"]
    changes=[record for record in accepted if record["event_type"]=="symbol_change"]
    if len(aliases)**2//2+len(changes)**2//2+len(aliases)*len(changes)>2000000:
        raise ValueError("Alias reconciliation operation budget exceeded; narrow the finite evidence scope")
    for index,left in enumerate(aliases):
        for right in aliases[index+1:]:
            a,b=left["terms"],right["terms"]
            same_security=left["security_id"]==right["security_id"] and a["venue"]==b["venue"]
            same_quote=a["venue"]==b["venue"] and a["symbol"]==b["symbol"]
            if (same_security or same_quote) and _overlap((a["valid_from"],a["valid_to"]),(b["valid_from"],b["valid_to"])):
                if left["security_id"]!=right["security_id"] or a["symbol"]!=b["symbol"]:
                    semantic_conflicts.update((left["assertion_id"],right["assertion_id"]))
    for index,left in enumerate(changes):
        for right in changes[index+1:]:
            if left["security_id"]==right["security_id"] and left["terms"]["venue"]==right["terms"]["venue"] and not (_bounds(left["effective"])[1]<_bounds(right["effective"])[0] or _bounds(right["effective"])[1]<_bounds(left["effective"])[0]):
                if left["terms"]!=right["terms"]:semantic_conflicts.update((left["assertion_id"],right["assertion_id"]))
        for interval in aliases:
            if interval["security_id"]!=left["security_id"] or interval["terms"]["venue"]!=left["terms"]["venue"]:continue
            terms=interval["terms"]
            if _same_or_before(terms["valid_from"],left["effective"]) and not _same_or_before(terms["valid_to"],left["effective"]) and terms["symbol"]!=left["terms"]["to_symbol"]:
                semantic_conflicts.update((left["assertion_id"],interval["assertion_id"]))
    for record in accepted:
        if record["assertion_id"] in semantic_conflicts:
            for identifier in record["supporting_assertion_ids"]:quarantine("assertion",raw_assertions[identifier],"Conflicting or overlapping alias/transition evidence",identifier)
            continue
        out["events"].append(record)
        if record["event_type"]=="alias_interval":
            terms=record["terms"]
            out["aliases"].append({"security_id":record["security_id"],"venue":terms["venue"],"symbol":terms["symbol"],"valid_from":terms["valid_from"],"valid_to":terms["valid_to"],
                                   "boundary_only":False,"assertion_id":record["assertion_id"],
                                   **{key:record[key] for key in ("evidence_refs","evidence_status","verification_ref","verification_status","claim_hash","known_from")}})
        elif record["event_type"]=="symbol_change":
            for symbol,start,end in ((record["terms"]["from_symbol"],None,record["effective"]),(record["terms"]["to_symbol"],record["effective"],None)):
                out["aliases"].append({"security_id":record["security_id"],"venue":record["terms"]["venue"],"symbol":symbol,"valid_from":start,"valid_to":end,
                                       "boundary_only":True,"assertion_id":record["assertion_id"],
                                       **{key:record[key] for key in ("evidence_refs","evidence_status","verification_ref","verification_status","claim_hash","known_from")}})
    declaration_counts=defaultdict(int)
    for record in sections["coverage_declarations"]:
        if isinstance(record,dict) and isinstance(record.get("declaration_id"),str):declaration_counts[record["declaration_id"]]+=1
    for record in sections["coverage_declarations"]:
        identifier=record.get("declaration_id") if isinstance(record,dict) else None
        try:
            if not isinstance(record,dict) or set(record)-{"declaration_id","security_id","start","end","event_types","completeness","statement","evidence_refs","evidence_status","verification_ref"}:raise ValueError("Unknown coverage declaration fields")
            identifier=_text(identifier,"declaration ID",100);security=_local(record.get("security_id"),"security")
            if declaration_counts[identifier]!=1:raise ValueError("Duplicate coverage declaration ID")
            if security not in registries["security"]:raise ValueError("Coverage declaration security is unresolved")
            start,end=_day(record.get("start")),_day(record.get("end"))
            if start>end:raise ValueError("Coverage interval is reversed")
            types=record.get("event_types")
            if not isinstance(types,list) or not types or any(kind not in EVENT_TYPES for kind in types):raise ValueError("Coverage event types must be explicit")
            if record.get("completeness") not in {"complete","partial","unknown"}:raise ValueError("Unknown declared completeness")
            normalized={"declaration_id":identifier,"security_id":security,"start":start,"end":end,"event_types":sorted(set(types)),
                        "completeness":record["completeness"],"statement":_text(record.get("statement"),"coverage statement",4000),**evidence(record),"certified_by_reconciler":False}
            normalized["known_from"]=_iso(max(_instant(normalized["known_from"]),_instant(registries["security"][security]["known_from"])))
            out["coverage_declarations"].append(normalized)
        except (ValueError,TypeError,KeyError) as exc:quarantine("coverage_declaration",record,str(exc),identifier)
    out["documents"].sort(key=lambda record:record["document_id"]);out["document_bindings"].sort(key=lambda record:record["document_id"])
    out["events"].sort(key=lambda record:(record["security_id"],record["effective"]["value"],record["event_type"],record["event_key"]))
    out["aliases"].sort(key=lambda record:(record["security_id"],record["venue"],record["symbol"],(record["valid_from"] or {}).get("value",""),record["assertion_id"]))
    out["coverage_declarations"].sort(key=lambda record:record["declaration_id"])
    out["quarantined"].sort(key=lambda record:(record["kind"],str(record["record_id"]),record["reason"],record["record_hash"]))
    out["supersession_lineage"].sort(key=lambda record:(record["assertion_id"],record["supersedes"]))
    out["coverage"]={"complete":False,"original_point_in_time":False,"permanent_ids_inferred":False,"ticker_only_joins":False,
                     "document_count":len(out["documents"]),"security_count":len(out["securities"]),"accepted_event_count":len(out["events"]),
                     "quarantine_count":len(out["quarantined"]),"reviewed_event_count":sum(record["evidence_status"]=="reviewed_assertion" for record in out["events"])}
    out["status"]="partial" if out["quarantined"] else "reconciled"
    out["reconciliation_hash"]=digest(out)
    return out


def resolve_listing(rows,reconciliation,effective_date,knowledge_as_of=None):
    """Return explicit-ID/alias overlays while retaining untouched provider rows.

    Only reviewed identity bindings and reviewed, bounded alias intervals can
    resolve an economic symbol. Transition boundaries never backfill an alias.
    Trading eligibility remains separate and is never positively certified here.
    """
    day=_day(effective_date);cutoff=_instant(knowledge_as_of) if knowledge_as_of is not None else None
    if not isinstance(rows,list) or len(rows)>100000 or any(not isinstance(row,dict) for row in rows):raise ValueError("Listing resolution requires at most 100,000 row objects")
    if not isinstance(reconciliation,dict) or digest({key:value for key,value in reconciliation.items() if key!="reconciliation_hash"})!=reconciliation.get("reconciliation_hash"):
        raise ValueError("Security-event reconciliation integrity failure")
    def eligible(record):
        return record.get("evidence_status")=="reviewed_assertion" and (cutoff is None or _instant(record["known_from"])<=cutoff)
    binding_map=defaultdict(list)
    for security in reconciliation["securities"]:
        if eligible(security):
            for binding in security["source_listing_ids"]:binding_map[(binding["source_id"],binding["listing_id"])].append(security)
    point={"value":day,"precision":"date"};resolved=[]
    for row in rows:
        source,listing=row.get("source_id"),row.get("listing_id")
        result={"provider_row":dict(row),"provider_symbol":row.get("provider_symbol",row.get("symbol")),"provider_name":row.get("name"),
                "source_id":source,"listing_id":listing,"security_id":None,"issuer_id":None,"economic_symbol":None,
                "alias_resolution":"unresolved","reasons":[],"alias_assertion_ids":[],"trading_eligibility":{"eligible":None,"status":"not_certified","basis":[]}}
        matches=binding_map.get((source,listing),[]) if isinstance(source,str) and isinstance(listing,str) else []
        if len(matches)!=1:
            result["reasons"].append("missing_reviewed_explicit_listing_binding" if not matches else "conflicting_explicit_listing_bindings")
            if len(matches)>1:result["alias_resolution"]="conflict"
            resolved.append(result);continue
        security=matches[0];result.update(security_id=security["security_id"],issuer_id=security["issuer_id"])
        candidates=[]
        for alias in reconciliation["aliases"]:
            if alias["security_id"]!=security["security_id"] or alias["boundary_only"] or not eligible(alias):continue
            if _same_or_before(alias["valid_from"],point) and not _same_or_before(alias["valid_to"],point):candidates.append(alias)
        if len({(alias["venue"],alias["symbol"]) for alias in candidates})==1:
            result["economic_symbol"]=candidates[0]["symbol"];result["economic_venue"]=candidates[0]["venue"]
            result["alias_resolution"]="verified";result["alias_assertion_ids"]=sorted(alias["assertion_id"] for alias in candidates)
        elif candidates:result["alias_resolution"]="conflict";result["reasons"].append("ambiguous_reviewed_alias_intervals")
        else:result["reasons"].append("no_reviewed_bounded_alias_interval_for_date")
        signals=[]
        for event in reconciliation["events"]:
            if event["security_id"]!=security["security_id"] or not eligible(event) or event["event_type"] not in {"delisting","trading_suspension","cash_merger"}:continue
            effective=event["effective"]
            if effective["value"][:10]>day:continue
            kind=event["event_type"]
            venue=result.get("economic_venue",row.get("exchange"))
            if kind!="cash_merger" and event["terms"]["venue"]!=venue:continue
            if kind=="trading_suspension" and event["terms"].get("end") is not None and _same_or_before(event["terms"]["end"],point):continue
            if effective["value"][:10]==day:
                signals.append({"eligible":None,"status":"effective_day_intraday_unknown","assertion_id":event["assertion_id"],"event_type":kind})
            else:
                signals.append({"eligible":False,"status":"reported_"+kind,"assertion_id":event["assertion_id"],"event_type":kind,"later_resumption_or_relisting_not_certified":True})
        if signals:
            blocked=any(signal["eligible"] is False for signal in signals)
            result["trading_eligibility"]={"eligible":False if blocked else None,"status":"reported_restrictions" if blocked else "effective_day_intraday_unknown",
                                           "basis":sorted(signal["assertion_id"] for signal in signals),"signals":signals}
        resolved.append(result)
    out={"kind":"listing-event-resolution","effective_date":day,"knowledge_as_of":_iso(cutoff) if cutoff else None,
         "reconciliation_hash":reconciliation["reconciliation_hash"],"rows":resolved,"coverage_promoted":False,
         "engine":{"source_sha256":_SOURCE_HASH,"source_path":"quantlab/security_events.py"}}
    out["resolution_hash"]=digest(out)
    return out
