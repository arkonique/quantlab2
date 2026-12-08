"""Conservative date-specific listing views over immutable provider snapshots.

Source episode IDs never become permanent security/issuer IDs. Historical vendor
responses are retrospective assertions, even when their economic dates are old.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, timezone
from pathlib import Path
import hashlib
import re

from .store import digest

SOURCES = {"alpha_listings", "nasdaq_symbols"}
# Bind the source actually loaded by this process. Later on-disk edits must not
# be archived as though a long-lived API process had executed the new module.
_SOURCE_BYTES = Path(__file__).read_bytes()
_SOURCE_HASH = hashlib.sha256(_SOURCE_BYTES).hexdigest()


def _day(value):
    if not isinstance(value,str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}",value):
        raise ValueError("effective_date must be an ISO date YYYY-MM-DD")
    date.fromisoformat(value)
    return value


def _time(value):
    if not isinstance(value,str):
        raise ValueError("A timezone-qualified receipt/knowledge timestamp is required")
    parsed = datetime.fromisoformat(value.replace("Z","+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("Receipt/knowledge timestamp must include a timezone")
    return parsed.astimezone(timezone.utc)


def _iso(value):
    return value.isoformat().replace("+00:00","Z")


def _info(metadata):
    request = metadata.get("request",{})
    params = request.get("params",{}) if isinstance(request,dict) else {}
    params = params if isinstance(params,dict) else {}
    provenance = metadata.get("provenance",{})
    provenance = provenance if isinstance(provenance,dict) else {}
    quarantine_count=metadata.get("quarantine_count",provenance.get("quarantine_count",0))
    quarantine_only=metadata.get("count")==0 and isinstance(quarantine_count,int) and quarantine_count>0 and provenance.get("schema_validated") is True
    requested_date = params.get("date",provenance.get("requested_date"))
    state = params.get("state",provenance.get("requested_state"))
    errors = []
    if requested_date is not None:
        try: _day(requested_date)
        except (TypeError,ValueError): errors.append("invalid_requested_date")
    if metadata["source_id"]=="alpha_listings" and state not in {"active","delisted"}:
        errors.append("missing_requested_state")
    if metadata["source_id"]=="alpha_listings" and provenance.get("schema_validated") is not True:
        errors.append("unvalidated_listing_snapshot")
    if provenance.get("requested_date") is not None and provenance["requested_date"] != requested_date:
        errors.append("conflicting_requested_date")
    if provenance.get("requested_state") is not None and provenance["requested_state"] != state:
        errors.append("conflicting_requested_state")
    try:
        receipt = _time(metadata.get("fetched_at"))
    except (TypeError,ValueError):
        receipt = None;errors.append("unknown_receipt_time")
    if metadata.get("simulated"):
        errors.append("simulated_source")
    if any(isinstance(v,bool) or not isinstance(v,int) or v<0 for v in (metadata.get("count"),quarantine_count)):
        errors.append("invalid_materialization_size")
    if requested_date and receipt and requested_date>receipt.date().isoformat():
        errors.append("query_date_after_receipt")
    if metadata["source_id"]=="alpha_listings" and metadata.get("count")==0:
        if quarantine_only:errors.append("quarantine_only_snapshot")
        elif not (provenance.get("schema_validated") is True and provenance.get("validated_empty_response") is True):errors.append("unverified_empty_response")
    return {"dataset_id":metadata["id"],"source_id":metadata["source_id"],"requested_date":requested_date,
            "requested_state":state,"received_at":_iso(receipt) if receipt else None,
            "count":metadata.get("count"),"raw_hash":metadata.get("raw_hash"),"records_hash":metadata.get("records_hash"),
            "provenance_hash":digest(provenance),"request_hash":digest(request),"reparsed_from_dataset":provenance.get("reparsed_from_dataset"),
            "quarantine_only":quarantine_only,"source_quarantine_count":quarantine_count,
            "source_snapshot_complete":provenance.get("snapshot_complete"),"quarantine_hash":metadata.get("quarantine_hash",provenance.get("quarantine_hash")),"errors":errors}


def inventory(store):
    """Describe observed snapshots and exact-date status pairs; no history fill."""
    snapshots = [_info(m) for m in store.datasets() if m.get("source_id") in SOURCES]
    snapshots.sort(key=lambda m:(m["source_id"],m["requested_date"] or "",m["requested_state"] or "",m["received_at"] or "",m["dataset_id"]))
    dates = defaultdict(set)
    for item in snapshots:
        if item["source_id"]=="alpha_listings" and item["requested_date"] and not item["errors"]:
            dates[item["requested_date"]].add(item["requested_state"])
    return {"snapshots":snapshots,"coverage":{"complete":False,"exact_dates":[
        {"effective_date":d,"states":sorted(states),"paired":states=={"active","delisted"}} for d,states in sorted(dates.items())],
        "snapshot_count":len(snapshots),"alpha_snapshot_count":sum(m["source_id"]=="alpha_listings" for m in snapshots),
        "exact_query_date_count":len(dates),"paired_date_count":sum(states=={"active","delisted"} for states in dates.values()),
        "nasdaq_observation_count":sum(m["source_id"]=="nasdaq_symbols" for m in snapshots),
        "original_point_in_time":False,"historical_aliases_verified":False,"history_inferred_from_current_directory":False}}


def build_view(store, effective_date, knowledge_as_of=None, policy="retrospective", symbols=None, *, max_snapshots=32, max_rows=250000):
    """Build active membership and separate delisted/ambiguous source episodes.

    Both policies require an explicitly requested, exact-date active/delisted
    pair. Any supplied knowledge cutoff gates all source evidence, including
    identity-conflict checks. Observed policy requires that cutoff explicitly.
    """
    effective_date = _day(effective_date)
    if policy not in {"retrospective","observed"}:
        raise ValueError("policy must be retrospective or observed")
    for name,value,maximum in (("max_snapshots",max_snapshots,128),("max_rows",max_rows,1000000)):
        if isinstance(value,bool) or not isinstance(value,int) or not 1<=value<=maximum:
            raise ValueError(name+" must be an integer from 1 to "+str(maximum))
    cutoff = _time(knowledge_as_of) if knowledge_as_of is not None else None
    if symbols is not None and (not isinstance(symbols,list) or not symbols or any(not isinstance(s,str) or not s or len(s)>100 for s in symbols)):
        raise ValueError("symbols must be a nonempty list of symbol strings")
    wanted = set(symbols) if symbols is not None else None
    source_bytes=_SOURCE_BYTES
    source_hash = _SOURCE_HASH
    out = {"kind":"security-master-view","status":"blocked","effective_date":effective_date,
           "knowledge_as_of":_iso(cutoff) if cutoff else None,"policy":policy,"requested_symbols":sorted(wanted) if wanted is not None else None,"universe":[],"delisted":[],
           "quarantined":[],"exceptions":[],"source_bindings":[],"nasdaq_observations":[],"normalization_lineage":[],
           "engine":{"source_sha256":source_hash,"source_path":"quantlab/security_master.py"},
           "coverage":{"complete":False,"original_point_in_time":False,"historical_vendor_assertion":True,
                       "historical_aliases_verified":False,
                       "materialization":{"snapshot_limit":max_snapshots,"row_limit":max_rows,"planned_snapshots":0,"planned_rows":0,"loaded_snapshots":0,"loaded_rows":0},
                       "permanent_identity_resolved":False,"paired_status_snapshots":False,"blocked_reasons":[]},
           "limitations":["Exact historical query results are vendor retrospective assertions, not original historical vintages.",
                          "Provider query aliases may be retrospectively renamed; returned symbols are not verified original tickers on the effective date.",
                          "Source episode IDs do not establish permanent security, issuer, CIK or ticker-change identity.",
                          "Current Nasdaq directories are receipt-time observations; they do not backfill historical membership.",
                          "Delisting is not a zero price or terminal return. No return, recovery or corporate-action cashflow is inferred."]}
    def finish():
        out["exceptions"].sort(key=lambda e:(e.get("symbol",""),e["code"],str(e.get("dataset_id",""))))
        out["source_bindings"].sort(key=lambda b:b["dataset_id"])
        for key in ("universe","delisted","quarantined"):
            out[key].sort(key=lambda r:(r.get("symbol") or "",r.get("exchange") or "",r.get("listing_id") or "",r.get("fact_id") or "",r.get("source_snapshot_id") or ""))
        out["engine"]["source_blob_hash"]=store.blob({"path":"quantlab/security_master.py","sha256":source_hash,"text":source_bytes.decode("utf-8")})
        out["view_hash"] = digest(out)
        return out
    def block(code,**detail):
        out["coverage"]["blocked_reasons"].append(code)
        out["exceptions"].append({"code":code,"severity":"coverage_error",**detail})
    if policy=="observed" and cutoff is None:
        block("knowledge_cutoff_required");return finish()
    all_info = inventory(store)["snapshots"]
    eligible = []
    for item in all_info:
        if cutoff is not None and (item["received_at"] is None or _time(item["received_at"])>cutoff):
            continue
        if set(item["errors"])-{"quarantine_only_snapshot"}:
            if item["source_id"]=="alpha_listings" and item["requested_date"]==effective_date:
                out["exceptions"].append({"code":"invalid_source_snapshot","severity":"coverage_error","dataset_id":item["dataset_id"],"details":item["errors"]})
            continue
        eligible.append(item)
    grouped = defaultdict(list)
    for item in eligible:
        if item["source_id"]=="alpha_listings" and item["requested_date"]:
            grouped[(item["requested_date"],item["requested_state"])].append(item)
    # A reparse supersedes only its explicitly named normalization ancestor,
    # never an unrelated observation that happens to have equal accepted rows.
    by_id={item["dataset_id"]:item for item in all_info}
    parents={};superseded=set();lineage=[]
    eligible_alpha=[item for item in eligible if item["source_id"]=="alpha_listings" and item["requested_date"]]
    for item in eligible_alpha:
        parent_id=item["reparsed_from_dataset"]
        if parent_id is None:continue
        parent=by_id.get(parent_id) if isinstance(parent_id,str) else None
        equal_fields=("source_id","requested_date","requested_state","received_at","raw_hash","request_hash")
        valid=parent is not None and parent_id!=item["dataset_id"] and bool(item["raw_hash"]) and item["received_at"] is not None and all(item[k]==parent[k] for k in equal_fields)
        if not valid:
            block("invalid_normalization_lineage",dataset_id=item["dataset_id"],ancestor_dataset_id=parent_id)
            out["source_bindings"].append({**item,"role":"invalid_normalization_revision","data_materialized":False})
            continue
        parents[item["dataset_id"]]=parent_id
        lineage.append({"dataset_id":item["dataset_id"],"ancestor_dataset_id":parent_id,"verified_equal_fields":list(equal_fields)})
    for child in parents:
        path=set();node=child
        while node in parents:
            if node in path:
                block("normalization_lineage_cycle",dataset_id=child);break
            path.add(node);node=parents[node]
    out["normalization_lineage"]=sorted(lineage,key=lambda edge:(edge["dataset_id"],edge["ancestor_dataset_id"]))
    bound_ids={item["dataset_id"] for item in out["source_bindings"]}
    for identifier in sorted(set(parents)|set(parents.values())):
        if identifier not in bound_ids:
            out["source_bindings"].append({**by_id[identifier],"role":"normalization_lineage_evidence","data_materialized":False})
            bound_ids.add(identifier)
    if out["coverage"]["blocked_reasons"]:return finish()
    superseded.update(parents.values())
    selected = {}
    for key,items in grouped.items():
        items=[i for i in items if i["dataset_id"] not in superseded]
        if not items:continue
        newest = max(_time(i["received_at"]) for i in items)
        tied = [i for i in items if _time(i["received_at"])==newest]
        evidence_fields=("raw_hash","records_hash","quarantine_hash","provenance_hash","request_hash","count","source_quarantine_count")
        if len({tuple(i[field] for field in evidence_fields) for i in tied})>1:
            block("ambiguous_snapshot_revision",requested_date=key[0],requested_state=key[1],dataset_ids=sorted(i["dataset_id"] for i in tied),evidence_fields=list(evidence_fields))
            out["source_bindings"].extend({**i,"role":"conflicting_revision","data_materialized":False} for i in tied)
            continue
        selected[key] = min(tied,key=lambda i:i["dataset_id"])
    pair = [selected.get((effective_date,state)) for state in ("active","delisted")]
    for state,item in zip(("active","delisted"),pair):
        if item is None:
            later = any(i["source_id"]=="alpha_listings" and i["requested_date"]==effective_date and i["requested_state"]==state and i["received_at"] and cutoff is not None and _time(i["received_at"])>cutoff for i in all_info)
            block("snapshot_after_knowledge_cutoff" if later else "missing_exact_date_status_snapshot",requested_state=state)
    if out["coverage"]["blocked_reasons"]: return finish()
    out["coverage"]["paired_status_snapshots"] = True
    plan={item["dataset_id"]:{**item,"role":"membership" if item in pair else "identity_evidence","data_materialized":False} for item in selected.values()}
    for item in list(plan.values()):
        node=item["dataset_id"]
        while node in parents:
            node=parents[node]
            plan.setdefault(node,{**by_id[node],"role":"normalization_ancestor","data_materialized":False})
    nasdaq=[i for i in eligible if i["source_id"]=="nasdaq_symbols"]
    latest_nasdaq=max(nasdaq,key=lambda i:(_time(i["received_at"]),i["dataset_id"])) if nasdaq else None
    if latest_nasdaq:plan[latest_nasdaq["dataset_id"]]={**latest_nasdaq,"role":"current_directory_observation","data_materialized":False}
    out["normalization_lineage"]=[edge for edge in out["normalization_lineage"] if edge["dataset_id"] in plan and edge["ancestor_dataset_id"] in plan]
    out["source_bindings"]=list(plan.values())
    budget=out["coverage"]["materialization"]
    budget["planned_snapshots"]=len(plan)
    for item in plan.values():
        if any(isinstance(v,bool) or not isinstance(v,int) or v<0 for v in (item["count"],item["source_quarantine_count"])):
            block("unknown_materialization_size",dataset_id=item["dataset_id"])
        else:budget["planned_rows"]+=item["count"]+item["source_quarantine_count"]
    if len(plan)>max_snapshots:block("materialization_snapshot_limit",planned=len(plan),limit=max_snapshots)
    if budget["planned_rows"]>max_rows:block("materialization_row_limit",planned=budget["planned_rows"],limit=max_rows)
    for item in pair:
        if item["quarantine_only"]:block("quarantine_only_required_snapshot",dataset_id=item["dataset_id"],requested_state=item["requested_state"],quarantine_count=item["source_quarantine_count"])
    if out["coverage"]["blocked_reasons"]:return finish()
    loaded = {};loaded_quarantine={}
    def load(item,role):
        if item["dataset_id"] not in loaded:
            snap = store.dataset(item["dataset_id"])
            rows = snap["records"]
            if digest(rows)!=item["records_hash"]:
                raise RuntimeError("Listing snapshot record hash mismatch")
            loaded[item["dataset_id"]] = rows
            excluded=snap.get("quarantined_records",[])
            if item["quarantine_hash"] and digest(excluded)!=item["quarantine_hash"]:
                raise RuntimeError("Listing quarantine artifact hash mismatch")
            if len(rows)!=item["count"] or (item["quarantine_hash"] and len(excluded)!=item["source_quarantine_count"]):
                block("materialization_metadata_count_mismatch",dataset_id=item["dataset_id"])
                return None
            loaded_quarantine[item["dataset_id"]]=excluded
            budget["loaded_snapshots"]+=1;budget["loaded_rows"]+=len(rows)+len(excluded)
            plan[item["dataset_id"]]["data_materialized"]=True
        return loaded[item["dataset_id"]]
    for item in plan.values():
        if item["role"] in {"normalization_ancestor","current_directory_observation"} and load(item,item["role"]) is None:return finish()
    # Use only eligible latest-per-date snapshots for ambiguity evidence. A
    # future receipt can never change an earlier observed view's universe.
    episodes,names = defaultdict(set),defaultdict(set)
    episode_rows=defaultdict(lambda:defaultdict(list))
    audit_rows = []
    for item in sorted(selected.values(),key=lambda i:i["dataset_id"]):
        rows = load(item,"membership" if item in pair else "identity_evidence")
        if rows is None:return finish()
        for row in rows:
            symbol = row.get("symbol")
            if not symbol or (wanted is not None and symbol not in wanted): continue
            timings = [row.get(k) for k in ("retrieved_at","known_from","available_at")]
            try:
                instants=[_time(v) for v in timings]
                if min(instants)<_time(item["received_at"]):
                    if item in pair:block("row_backdates_source_receipt",dataset_id=item["dataset_id"],symbol=symbol)
                    continue
                if cutoff is not None and max(instants)>cutoff:
                    if item in pair:block("row_after_or_missing_knowledge_cutoff",dataset_id=item["dataset_id"],symbol=symbol)
                    continue
            except (TypeError,ValueError):
                if item in pair:block("invalid_row_receipt_time",dataset_id=item["dataset_id"],symbol=symbol)
                continue
            if row.get("listing_id"): episodes[symbol].add(row["listing_id"])
            if row.get("listing_id"): episode_rows[symbol][row["listing_id"]].append(row)
            if row.get("name"): names[symbol].add(" ".join(row["name"].casefold().split()))
            audit_rows.append((item,row))
    if out["coverage"]["blocked_reasons"]: return finish()
    episode_reasons=defaultdict(lambda:defaultdict(set))
    for symbol,keys in episodes.items():
        if len(keys)<2:continue
        intervals=[]
        for key,records in episode_rows[symbol].items():
            starts={r.get("ipo_date") for r in records}
            ends={r["delisting_date"] for r in records if r.get("delisting_date")}
            if len(starts)!=1 or None in starts or len(ends)>1:
                episode_reasons[symbol][key].add("unresolved_episode_interval");continue
            intervals.append((next(iter(starts)),next(iter(ends)) if ends else None,key))
        # Venue remains part of the episode key. Explicitly order optional ends
        # rather than comparing None with text when two episodes share an IPO.
        intervals.sort(key=lambda interval:(interval[0],interval[1] or "9999-12-31",interval[2]))
        cluster=[];maximum_end=""
        def mark_cluster():
            if len(cluster)>1:
                for key in cluster:episode_reasons[symbol][key].add("overlapping_symbol_episodes")
        for start,end,key in intervals:
            upper=end or "9999-12-31"
            if cluster and start>maximum_end:
                mark_cluster();cluster=[];maximum_end=""
            # Prefix maximum retains long outer intervals when a shorter nested
            # interval ends first. Same-day touching is conservatively ambiguous.
            cluster.append(key);maximum_end=max(maximum_end,upper)
        mark_cluster()
    pair_ids = {i["dataset_id"] for i in pair}
    current = defaultdict(list)
    for item,row in audit_rows:
        if item["dataset_id"] in pair_ids: current[row["symbol"]].append((item,row))
    for symbol,items in sorted(current.items()):
        active_ids={row.get("listing_id") for item,row in items if item["requested_state"]=="active"}
        delisted_ids={row.get("listing_id") for item,row in items if item["requested_state"]=="delisted"}
        for key in active_ids & delisted_ids:episode_reasons[symbol][key].add("simultaneous_active_delisted_overlap")
        if len(active_ids)>1:
            for key in active_ids:episode_reasons[symbol][key].add("simultaneous_active_episode_overlap")
        facts = defaultdict(set)
        occurrences=defaultdict(int)
        for item,row in items:
            if row.get("listing_id"):
                facts[row["listing_id"]].add(row.get("fact_id"))
                occurrences[(item["dataset_id"],row["listing_id"])]+=1
        for key,ids in facts.items():
            if len(ids)>1:episode_reasons[symbol][key].add("conflicting_episode_facts")
        for (_,key),count in occurrences.items():
            if count>1:episode_reasons[symbol][key].add("duplicate_source_episode")
        for item,row in items:
            state=item["requested_state"]
            reason=list(episode_reasons[symbol].get(row.get("listing_id"),set()))
            ipo,delisting = row.get("ipo_date"),row.get("delisting_date")
            try:
                if ipo is not None: _day(ipo)
                if delisting is not None: _day(delisting)
                if ipo and delisting and delisting<ipo: reason.append("reversed_listing_interval")
                if ipo and ipo>effective_date: reason.append("ipo_after_effective_date")
                if state=="active" and not ipo: reason.append("unknown_ipo_date")
                if state=="active" and delisting and delisting<=effective_date: reason.append("active_after_or_on_delisting_date")
                if state=="delisted" and delisting and delisting>effective_date: reason.append("delisted_before_reported_terminal_date")
            except (TypeError,ValueError): reason.append("invalid_listing_interval")
            if not row.get("listing_id") or not row.get("fact_id"): reason.append("missing_source_episode_identity")
            if row.get("requested_date")!=effective_date: reason.append("row_query_date_mismatch")
            if row.get("source_id")!="alpha_listings": reason.append("row_source_mismatch")
            if row.get("status")!=state: reason.append("row_requested_status_mismatch")
            fields=("symbol","name","exchange","asset_type","ipo_date","delisting_date","listing_id","fact_id","provider_status","known_from","retrieved_at","available_at")
            result={key:row.get(key) for key in fields}
            result.update(source_id="alpha_listings",source_snapshot_id=item["dataset_id"],status=state,
                          active_on_effective_date=state=="active",security_id=None,issuer_id=None,
                          provider_symbol=symbol,alias_basis="provider_query_alias_may_be_retrospectively_renamed",
                          symbol_reuse_detected=len(episodes[symbol])>1,cross_episode_join_allowed=False,
                          reported_name_history=len(names[symbol])>1,
                          identity_scope="provider listing episode; permanent security identity unresolved")
            if reason:
                result["quarantine_reasons"]=sorted(set(reason));out["quarantined"].append(result)
                for code in sorted(set(reason)):out["exceptions"].append({"code":code,"severity":"quarantine","symbol":symbol,"dataset_id":item["dataset_id"]})
            elif state=="active": out["universe"].append(result)
            else: out["delisted"].append(result)
    reported=set(current)
    for item in pair:
        for excluded in loaded_quarantine[item["dataset_id"]]:
            original=excluded.get("original_fields",{})
            symbol=excluded.get("symbol") or original.get("symbol")
            if symbol:reported.add(symbol)
            if wanted is not None and symbol not in wanted:continue
            out["quarantined"].append({"symbol":symbol,"name":original.get("name"),"exchange":original.get("exchange"),
                "provider_symbol":symbol,"alias_basis":"provider_query_alias_may_be_retrospectively_renamed",
                "asset_type":original.get("assetType"),"listing_id":None,"fact_id":None,"security_id":None,"issuer_id":None,
                "source_id":"alpha_listings","source_snapshot_id":item["dataset_id"],"status":item["requested_state"],
                "active_on_effective_date":None,"quarantine_id":excluded.get("quarantine_id"),
                "quarantine_reasons":["upstream_invalid_economic_context"],"source_reason":excluded.get("reason"),
                "identity_scope":"Unresolved source row; no listing episode identity synthesized"})
            out["exceptions"].append({"code":"upstream_invalid_economic_context","severity":"quarantine","symbol":symbol,
                                       "dataset_id":item["dataset_id"],"reason":excluded.get("reason")})
    if wanted is not None:
        for symbol in sorted(wanted-reported):
            out["exceptions"].append({"code":"symbol_not_reported","severity":"coverage_warning","symbol":symbol})
    # Nasdaq contributes explicitly dated observations, never inferred history
    # or enrichment of an old Alpha membership row by today's directory name.
    if latest_nasdaq:
        out["nasdaq_observations"].append({"dataset_id":latest_nasdaq["dataset_id"],"observed_at":latest_nasdaq["received_at"],"count":latest_nasdaq["count"],"historical_membership_inferred":False,"joined_to_universe":False})
    out["status"]="ready"
    upstream_quarantine=sum(i["source_quarantine_count"] for i in pair)
    for item in pair:
        if item["source_quarantine_count"]:
            out["exceptions"].append({"code":"upstream_source_quarantine","severity":"coverage_warning","dataset_id":item["dataset_id"],"count":item["source_quarantine_count"],"quarantine_hash":item["quarantine_hash"]})
    out["coverage"].update(active_count=len(out["universe"]),delisted_count=len(out["delisted"]),quarantined_count=len(out["quarantined"]),
                           source_quarantine_count=upstream_quarantine,available_subset_only=bool(upstream_quarantine or out["quarantined"]),
                           exact_date=effective_date,knowledge_cutoff_enforced=cutoff is not None,
                           membership_basis="Exact-date active query with delisted counterpart; ambiguous identities excluded")
    return finish()
