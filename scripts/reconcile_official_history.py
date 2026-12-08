"""Review specific archived official facts and exercise economic identity views.

The named implementation review is explicit and claim-bound. It is not an
external audit, a market-wide security master or historical publication proof.
"""
import json
from pathlib import Path
import sys
import uuid

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from quantlab.service import Service
from quantlab.store import digest,utcnow
from quantlab.security_events import claim_hash

META_LISTING="bd713976f9843c64003e1ed08394d77bca6349fb15bd32c50c72053b3d1764e3"
TWITTER_LISTING="1291648f64754684f021632db3194d7d4e4905a51568482069c162fb596d9009"

def local(kind,label):
    return kind+":"+str(uuid.uuid5(uuid.NAMESPACE_URL,"quantlab2:reviewed-official-case:"+label))

def main():
    service=Service();store=service.store
    documents=store.setting("official_history_documents",{})
    required=("nasdaq-meta-change-2022","sec-meta-history-2023","sec-twitter-removal-2022")
    if any(key not in documents or documents[key].get("validation")!="case_facts_validated" for key in required):
        raise ValueError("Archive and validate the official documents with collect_official_history.py first")
    docs=[{key:documents[name][key] for key in ("document_id","authority_id","source_url","raw_hash","first_observed_at")} for name in required]
    docs[0]["published"]={"value":"2022-06-03","precision":"date"}
    meta_issuer=local("qli","meta-platforms-issuer");meta=local("qls","meta-platforms-class-a-common")
    twitter_issuer=local("qli","twitter-issuer");twitter=local("qls","twitter-common")
    def refs(*names):return [{"document_id":name,"locator":"Source-specific case facts checked against archived full document"} for name in names]
    def point(day):return {"value":day,"precision":"date"}
    manifest={"schema_version":1,"name":"Reviewed Meta/Twitter official event cases; partial historical coverage",
        "documents":docs,"issuers":[
            {"issuer_id":meta_issuer,"name":"Meta Platforms Inc","external_ids":[{"scheme":"CIK","value":"0001326801"}],"evidence_refs":refs(required[0],required[1])},
            {"issuer_id":twitter_issuer,"name":"Twitter Inc","external_ids":[{"scheme":"CIK","value":"0000876661"}],"evidence_refs":refs(required[2])}],
        "securities":[
            {"security_id":meta,"issuer_id":meta_issuer,"description":"Meta Platforms Class A common stock","external_ids":[{"scheme":"CUSIP","value":"30303M102"}],"source_listing_ids":[{"source_id":"alpha_listings","listing_id":META_LISTING}],"evidence_refs":refs(required[0],required[1])},
            {"security_id":twitter,"issuer_id":twitter_issuer,"description":"Twitter common stock","external_ids":[],"source_listing_ids":[{"source_id":"alpha_listings","listing_id":TWITTER_LISTING}],"evidence_refs":refs(required[2])}],
        "assertions":[],"coverage_declarations":[]}
    def event(identifier,kind,security,day,terms,evidence,announced=None):
        value={"assertion_id":identifier,"event_key":identifier,"event_type":kind,"security_id":security,
               "effective":point(day),"terms":terms,"evidence_refs":refs(*evidence),"supersedes":[]}
        if announced:value["announced"]=point(announced)
        manifest["assertions"].append(value)
    event("meta-change-2022","symbol_change",meta,"2022-06-09",{"venue":"NASDAQ","from_symbol":"FB","to_symbol":"META"},[required[0]],"2022-05-31")
    # The later annual report explicitly says FB was used from the 2012 IPO.
    # Begin at 2013 rather than claiming an independently verified IPO day.
    event("meta-fb-2013-2022","alias_interval",meta,"2013-01-01",{"venue":"NASDAQ","symbol":"FB","valid_from":point("2013-01-01"),"valid_to":point("2022-06-09")},[required[0],required[1]])
    event("meta-alias-2022-2023","alias_interval",meta,"2022-06-09",{"venue":"NASDAQ","symbol":"META","valid_from":point("2022-06-09"),"valid_to":point("2024-01-01")},[required[0],required[1]])
    event("twitter-cash-merger-2022","cash_merger",twitter,"2022-10-27",{"cash_per_share":"54.20","currency":"USD","conditions":"Without interest and less applicable withholding taxes; payment/receipt time not established"},[required[2]])
    event("twitter-suspension-2022","trading_suspension",twitter,"2022-10-28",{"venue":"NYSE","reason":"Suspended before market open; exact timestamp not supplied by the archived notice"},[required[2]])
    event("twitter-legal-delisting-2022","delisting",twitter,"2022-11-08",{"venue":"NYSE","reason":"Legal removal at opening of business, separate from trading suspension and merger"},[required[2]])
    reviews=store.setting("security_event_reviews",{});reviewed_at=utcnow()
    for section in ("issuers","securities","assertions"):
        for record in manifest[section]:
            ref="official-case-review-"+claim_hash(record)
            record.update(evidence_status="reviewed_assertion",verification_ref=ref)
            reviews[ref]={"status":"reviewed","reviewer":"QuantLab2 implementation review of archived official case documents; not independent external certification",
                          "reviewed_at":reviewed_at,"claim_hash":claim_hash(record),
                          "raw_hashes":[documents[r["document_id"]]["raw_hash"] for r in record["evidence_refs"]]}
    store.set_setting("security_event_reviews",reviews)
    receipt=service.reconcile_events({"manifest":manifest})
    replay=service.reproduce_reference_report(receipt["id"])
    if receipt["counts"].get("quarantined",0) or not replay["matches"]:raise RuntimeError("Official case reconciliation or archived replay failed")
    result=store.reference_report(receipt["id"])["result"]
    outcomes=[]
    for day in ("2019-12-31","2022-06-08","2022-06-09","2022-11-09","2026-12-04"):
        view=service.universe({"effective_date":day,"symbols":["META","FB","TWTR","S"]})
        overlay=service.resolve_history({"view_id":view["id"],"events_id":receipt["id"]})
        rerun=service.reproduce_reference_report(overlay["id"])
        if not rerun["matches"]:raise RuntimeError("Resolved listing replay failed")
        outcomes.append({"date":day,"view":view,"resolved":overlay,"replay":rerun,"rows":service.reference_report(overlay["id"],"rows")["rows"]})
    identifier=uuid.uuid4().hex;folder=store.home/"evidence"/(identifier+"-official-reconciliation");folder.mkdir(parents=True)
    (folder/"event-import.json").write_text(json.dumps({"manifest":manifest},indent=2),encoding="utf-8")
    report={"id":identifier,"created_at":utcnow(),"event_report":receipt,"event_replay":replay,"outcomes":outcomes,
            "global_complete":False,"original_vintage_complete":False,"scope":"Specific Meta/Twitter source-linked event cases"}
    report["receipt_hash"]=digest(report)
    (folder/"official-reconciliation.json").write_text(json.dumps(report,indent=2),encoding="utf-8")
    store.set_setting("latest_official_history_validation",{"id":identifier,"events_id":receipt["id"],"path":str(folder/"official-reconciliation.json"),"event_import_path":str(folder/"event-import.json")})
    print(json.dumps({"event_report":receipt,"replay":replay["matches"],"resolved_views":len(outcomes),"path":str(folder/"official-reconciliation.json")}),flush=True)

if __name__=="__main__":main()
