"""Bounded listing validation; saved evidence precedes explicit new requests."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import time
import uuid

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from quantlab import listings
from quantlab.service import Service
from quantlab.store import digest,utcnow

DEFAULT_DATES="2019-12-31,2022-06-08,2022-06-09,2022-10-27,2022-11-09,2026-12-04"
REQUEST_PAUSE_SECONDS=12.5


def _matches(metadata,params):
    request=metadata.get("request",{})
    query=request.get("params",{}) if isinstance(request,dict) else {}
    return (metadata.get("source_id")=="alpha_listings" and isinstance(query,dict)
            and query.get("date")==params["date"] and query.get("state")==params["state"])


def _replay(service,params,previous,rejected,code_hash,item):
    """Replay source text locally, preserving its original receipt timestamp."""
    if previous is not None:
        item.update(evidence_source="saved_snapshot",input_dataset_id=previous["id"],input_raw_hash=previous["raw_hash"])
        fetched=listings.normalize_listing_csv(service.store.read_blob(previous["raw_hash"]),params,
                                               fetched_at=previous["fetched_at"])
        original=service.store.dataset(previous["id"])
        old_provenance=previous.get("provenance",{})
        unchanged=(old_provenance.get("module_hashes",{}).get("listings.py")==code_hash
                   and digest(original["records"])==previous["records_hash"]==digest(fetched["records"])
                   and digest(original.get("quarantined_records",[]))==digest(fetched.get("quarantined_records",[]))
                   and previous["count"]==len(fetched["records"])
                   and previous.get("quarantine_count",0)==len(fetched.get("quarantined_records",[])))
        if unchanged:
            item["cached"]=True
            return previous
        fetched["provenance"]={**old_provenance,**fetched["provenance"],
            "module_hashes":{**old_provenance.get("module_hashes",{}),"listings.py":code_hash},
            "reparsed_from_dataset":previous["id"]}
        item["reparsed"]=True
    else:
        item.update(evidence_source="rejected_response",input_raw_hash=rejected.get("raw_hash"),
                    original_adapter_sha256=rejected.get("adapter_sha256"))
        if not rejected.get("raw_hash"):
            raise ValueError("Retained rejected response has no replayable body: "+str(rejected.get("raw_omitted_reason") or "body unavailable"))
        fetched=listings.normalize_listing_csv(service.store.read_blob(rejected["raw_hash"]),params,
                                               fetched_at=rejected["fetched_at"])
        fetched["provenance"].update(module_hashes={"listings.py":code_hash},
            reparsed_from_rejected_raw=rejected["raw_hash"],original_adapter_sha256=rejected.get("adapter_sha256"))
        item["reparsed"]=True
    return service.store.save_dataset(fetched,"Revalidated listings "+params["date"]+" "+params["state"],allow_empty=True)


def validate(service,dates,*,fetch=False,max_requests=12,retry_rejected=False,include_views=True):
    """Record every outcome; an attempt reserves one no-retry Service.fetch call."""
    if type(max_requests) is not int or not 0<=max_requests<=20:
        raise ValueError("max_requests must lie in [0,20]")
    if not isinstance(dates,list) or not 1<=len(dates)<=10:
        raise ValueError("Choose 1 to 10 exact historical dates")
    observed_day=datetime.now(timezone.utc).date()
    for day in dates:listings._controls({"date":day,"state":"active"},observed_day)
    dates=list(dict.fromkeys(dates))
    code_hash=listings._SOURCE_HASH
    report={"id":uuid.uuid4().hex,"created_at":utcnow(),"kind":"historical-instrument-validation",
        "adapter_sha256":code_hash,"queries":[],"views":[],"network_requests":0,"network_attempts":0,
        "fetch_enabled":bool(fetch),"retry_rejected":bool(retry_rejected),"max_network_attempts":max_requests,
        "pacing_seconds":REQUEST_PAUSE_SECONDS,"network_circuit_open":False,"view_building_enabled":bool(include_views),
        "attempt_count_basis":"Reserved Service.fetch calls; listing transport does not retry. Preflight errors may make fewer HTTP requests."}
    snapshots=service.store.datasets()
    rejected_responses=service.store.setting("listing_rejections",[])
    for day in dates:
        for state in ("active","delisted"):
            params={"date":day,"state":state}
            previous=next((m for m in snapshots if _matches(m,params)),None)
            rejected=next((r for r in reversed(rejected_responses) if r.get("params")==params),None)
            item={"date":day,"state":state}
            metadata=None
            try:
                if previous is not None or rejected is not None:
                    try:
                        metadata=_replay(service,params,previous,rejected,code_hash,item)
                    except Exception as exc:
                        item["replay_error"]=str(exc)
                        if not (fetch and retry_rejected):
                            raise ValueError("Saved exact-query evidence failed local validation; a fresh request requires --fetch --retry-rejected. "+str(exc)) from None
                        item["retry_rejected_authorized"]=True
                if metadata is None:
                    if not fetch:
                        raise ValueError("No accepted saved exact-date query; network fetching is disabled")
                    if report["network_circuit_open"]:
                        raise ValueError("Network circuit is open after a provider fetch error; cached evidence remains eligible for local replay")
                    if report["network_attempts"]>=max_requests:
                        raise ValueError("This run reached its explicit network-attempt budget")
                    report["network_attempts"]+=1
                    report["network_requests"]=report["network_attempts"]
                    item.update(network_attempted=True,network_attempt_number=report["network_attempts"])
                    try:
                        metadata=service.fetch({"source_id":"alpha_listings","params":params,
                                                "name":"Historical listings "+day+" "+state})
                        if not isinstance(metadata,dict) or any(key not in metadata for key in ("id","count","raw_hash","records_hash")):
                            raise RuntimeError("Provider fetch returned no valid saved-snapshot receipt")
                    except Exception as exc:
                        report["network_circuit_open"]=True
                        report["network_circuit_reason"]=str(exc)
                        raise
                    finally:
                        # Errors must not turn a batch into an unpaced burst.
                        time.sleep(REQUEST_PAUSE_SECONDS)
                item.update(status="passed",dataset_id=metadata["id"],count=metadata["count"],
                    quarantine_count=metadata.get("quarantine_count",0),raw_hash=metadata["raw_hash"],records_hash=metadata["records_hash"])
            except Exception as exc:
                item.update(status="failed",error=str(exc))
            report["queries"].append(item)
            print(json.dumps(item,allow_nan=False),flush=True)
    if include_views:
        from quantlab.security_master import build_view
        for day in dates:
            try:
                view=build_view(service.store,day)
                selected=[{key:row.get(key) for key in ("symbol","provider_symbol","alias_basis","name","exchange","ipo_date","delisting_date","listing_id","identity_flags")} for row in view["universe"]+view["delisted"] if row.get("symbol") in {"FB","META","TWTR","S","GM"}]
                item={"effective_date":day,"status":view["status"],"active_count":len(view["universe"]),
                    "delisted_count":len(view["delisted"]),"quarantined_count":len(view["quarantined"]),
                    "exceptions_count":len(view["exceptions"]),"coverage":view["coverage"],"view_hash":view["view_hash"],"selected_cases":selected}
            except Exception as exc:
                item={"effective_date":day,"status":"failed","error":str(exc)}
            report["views"].append(item)
            print(json.dumps({"view_date":day,**item},allow_nan=False),flush=True)
    report["finished_at"]=utcnow()
    report["status"]="passed" if all(q["status"]=="passed" for q in report["queries"]) and all(v["status"]=="ready" for v in report["views"]) else "failed"
    report["receipt_hash"]=digest(report)
    return report


def save_report(service,report):
    folder=service.store.home/"evidence"/report["id"]
    folder.mkdir(parents=True)
    path=folder/"security-master-validation.json"
    path.write_text(json.dumps(report,indent=2,allow_nan=False),encoding="utf-8")
    service.store.set_setting("latest_security_master_validation",{"id":report["id"],"status":report["status"],
        "queries":len(report["queries"]),"network_requests":report["network_requests"],
        "network_attempts":report["network_attempts"],"network_circuit_open":report["network_circuit_open"],
        "finished_at":report["finished_at"],"path":str(path)})
    return path


def main(argv=None):
    parser=argparse.ArgumentParser()
    parser.add_argument("--home")
    parser.add_argument("--dates",default=DEFAULT_DATES)
    parser.add_argument("--fetch",action="store_true",help="Explicitly permit bounded new provider requests")
    parser.add_argument("--retry-rejected",action="store_true",help="With --fetch, permit a new request after retained evidence fails local replay")
    parser.add_argument("--max-requests",type=int,default=12,help="Maximum provider fetch attempts; listing transport does not retry")
    parser.add_argument("--no-views",action="store_true")
    args=parser.parse_args(argv)
    if not 0<=args.max_requests<=20:parser.error("max-requests must lie in [0,20]")
    if args.retry_rejected and not args.fetch:parser.error("--retry-rejected also requires --fetch")
    dates=list(dict.fromkeys(day.strip() for day in args.dates.split(",")))
    if not 1<=len(dates)<=10:parser.error("Choose 1 to 10 exact historical dates")
    try:
        observed_day=datetime.now(timezone.utc).date()
        for day in dates:listings._controls({"date":day,"state":"active"},observed_day)
    except (ValueError,TypeError) as exc:parser.error(str(exc))
    service=Service(args.home)
    report=validate(service,dates,fetch=args.fetch,max_requests=args.max_requests,
                    retry_rejected=args.retry_rejected,include_views=not args.no_views)
    path=save_report(service,report)
    print(json.dumps({"status":report["status"],"network_requests":report["network_requests"],
                      "network_attempts":report["network_attempts"],"path":str(path)}),flush=True)
    return int(report["status"]!="passed")


if __name__=="__main__":raise SystemExit(main())
