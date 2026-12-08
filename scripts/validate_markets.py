"""Fit real saved option quotes, preserve held-out contracts, and save evidence.

This script performs no key setup and no network requests. Fetch a current
deribit_options snapshot first through source setup or validate_live.py.
"""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import uuid

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from quantlab.market_data import calibration_inputs
from quantlab.service import Service
from quantlab.store import digest, utcnow


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset")
    parser.add_argument("--home")
    parser.add_argument("--sabr-expiries",type=int,default=3)
    args = parser.parse_args()
    if not 1 <= args.sabr_expiries <= 10:
        parser.error("Choose 1 to 10 SABR expiries")
    service = Service(args.home)
    identifier = args.dataset or next((item["id"] for item in service.store.datasets() if item["source_id"]=="deribit_options"),None)
    if identifier is None:
        raise ValueError("Fetch a Deribit options snapshot before calibration validation")
    snapshot = service.store.dataset(identifier)
    if snapshot["dataset"]["source_id"]!="deribit_options":
        raise ValueError("This validation expects the explicit Deribit inverse-option contract")
    sabr = calibration_inputs(snapshot,model="sabr",max_quotes=24)
    # Cover the available tenor range rather than favoring the best fit.
    if len(sabr) > args.sabr_expiries:
        sabr = [sabr[round(i*(len(sabr)-1)/max(1,args.sabr_expiries-1))] for i in range(args.sabr_expiries)]
    jobs = sabr + calibration_inputs(snapshot,model="heston",max_quotes=30)
    if not jobs or not sabr or not any(job["method"]=="heston_calibrate" for job in jobs):
        raise ValueError("Snapshot lacks eligible two-sided training and held-out quotes for both models")
    report = {"id":uuid.uuid4().hex,"created_at":utcnow(),"kind":"live-market-calibration",
              "dataset_id":identifier,"records_hash":snapshot["dataset"]["records_hash"],"runs":[],
              "selection_sha256":hashlib.sha256((ROOT/"quantlab/market_data.py").read_bytes()).hexdigest(),
              "limitations":["A current single-venue crypto snapshot is not historical OPRA or proof of execution quality.",
                             "Selection rules are fixed before fitting. Held-out quotes do not enter the optimizer.",
                             "A rejected market fit is retained as evidence; thresholds are not relaxed after observing its errors."]}
    failures = 0
    for job in jobs:
        print(json.dumps({"running":job["method"],"expiries":job["expiries"],"quotes":len(job["params"]["quotes"])}),flush=True)
        try:
            receipt = service.run({"method":job["method"],"params":{k:v for k,v in job["params"].items() if k!="quotes"},"dataset_id":identifier,"calibration_expiry":job["expiries"][0] if job["method"]=="sabr_calibrate" else None,"calibration_selection":{"max_quotes":24 if job["method"]=="sabr_calibrate" else 30},"hypothesis":"Real bid/ask calibration with preselected held-out strikes; snapshot " + identifier})
            replay = service.reproduce(receipt["id"])
            result = receipt["result"]
            flags = {key:value for key,value in result.items() if key in {"converged","accepted"} or key.endswith(("_converged","_accepted"))}
            accepted = bool(flags) and all(value is not False for value in flags.values()) and replay["matches"]
            report["runs"].append({"method":job["method"],"expiries":job["expiries"],"selection_quality":job["quality"],"experiment_id":receipt["id"],"receipt_hash":receipt["receipt_hash"],"engine":receipt["engine"],"accepted":accepted,"reproduced":replay["matches"],"result":result})
            print(json.dumps({"method":job["method"],"accepted":accepted,"reproduced":replay["matches"],"flags":flags}),flush=True)
            failures += not accepted
        except (ValueError,RuntimeError) as exc:
            failures += 1
            report["runs"].append({"method":job["method"],"expiries":job["expiries"],"accepted":False,"error":str(exc)})
    report.update(status="passed" if failures==0 else "failed",failed=failures,finished_at=utcnow())
    report["receipt_hash"] = digest(report)
    destination = service.store.home/"evidence"/report["id"]
    destination.mkdir(parents=True)
    path = destination/"market-calibration.json"
    path.write_text(json.dumps(report,indent=2,allow_nan=False),encoding="utf-8")
    service.store.set_setting("latest_market_calibration",{"id":report["id"],"status":report["status"],"runs":len(report["runs"]),"failed":failures,"path":str(path),"finished_at":report["finished_at"]})
    print(json.dumps({"status":report["status"],"runs":len(report["runs"]),"failed":failures,"path":str(path)}),flush=True)
    return int(failures>0)


if __name__ == "__main__":
    raise SystemExit(main())
