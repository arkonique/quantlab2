"""Exercise coverage blockers on the actual two-security official case bundle."""
import json
from pathlib import Path
import sys
import uuid

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from quantlab.service import Service
from quantlab.store import digest,utcnow

def main():
    service=Service();store=service.store
    latest=store.setting("latest_official_history_validation")
    if not latest:raise ValueError("Run reconcile_official_history.py first")
    event_report=store.reference_report(latest["events_id"])
    evidence=event_report["result"]
    securities=evidence["securities"]
    meta=next(s["security_id"] for s in securities if "Meta" in s["description"])
    twitter=next(s["security_id"] for s in securities if "Twitter" in s["description"])
    artifacts=event_report["artifact_hashes"]
    scope={"scope_id":"Two reviewed official event cases; not an all-market universe","start":"2022-06-08","end":"2022-11-10",
           "security_ids":[meta,twitter],"asset_types":["Stock"],"venues":["NASDAQ","NYSE"]}
    membership=[{"security_id":meta,"venue":"NASDAQ","start":scope["start"],"end":scope["end"],"evidence_refs":artifacts},
                {"security_id":twitter,"venue":"NYSE","start":scope["start"],"end":"2022-10-28","exit_reason":"termination","evidence_refs":artifacts}]
    bundle={"schema_version":1,"source":{"source_id":"reviewed-official-case-documents","basis":"user_import","artifact_hashes":artifacts},
            "securities":[{"security_id":s["security_id"],"asset_type":"Stock","identity_scope":"local_reviewed_security",
                           "lifecycle_status":"terminated" if s["security_id"]==twitter else "ongoing","evidence_refs":artifacts} for s in securities],
            "membership":membership,"reference_membership":[],"event_reconciliation":evidence,"terminal_values":[],"vintages":[]}
    body={"scope":scope,"bundle":bundle,"require_original_vintage":True}
    receipt=service.certify_coverage(body);replay=service.reproduce_reference_report(receipt["id"])
    result=store.reference_report(receipt["id"])["result"]
    if receipt["status"]!="blocked" or not replay["matches"]:raise RuntimeError("Incomplete official event evidence was incorrectly certified or failed replay")
    report={"created_at":utcnow(),"coverage_receipt":receipt,"replay":replay,"result":result,
            "note":"Known event terms are not a complete security master, population census, settlement confirmation or original-vintage ledger."}
    report["receipt_hash"]=digest(report)
    folder=store.home/"evidence"/(uuid.uuid4().hex+"-official-coverage");folder.mkdir(parents=True)
    (folder/"coverage-import.json").write_text(json.dumps(body,indent=2),encoding="utf-8")
    (folder/"official-coverage.json").write_text(json.dumps(report,indent=2),encoding="utf-8")
    store.set_setting("latest_official_coverage_validation",{"id":receipt["id"],"path":str(folder/"official-coverage.json"),"import_path":str(folder/"coverage-import.json")})
    print(json.dumps({"id":receipt["id"],"status":receipt["status"],"replay_matches":replay["matches"],
                      "blocker_codes":sorted({b["code"] for b in result["blockers"]}),"path":str(folder/"official-coverage.json")}),flush=True)

if __name__=="__main__":main()
