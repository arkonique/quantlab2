"""Check saved official overnight receipts against native realized amounts.

No network requests, credentials, inferred forward curves or publication vintages.
CAD additionally compares an official compounded-index ratio when available.
"""
from __future__ import annotations

import argparse
from copy import deepcopy
from datetime import date,datetime,timedelta,timezone
import hashlib
import json
import math
from pathlib import Path
import sys
import uuid

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from quantlab import native,rate_conventions,rate_instruments,rates_workflow
from quantlab.service import Service
from quantlab.store import digest,utcnow

FIXING_SOURCES={"USD":("nyfed_sofr_fixings",),"CAD":("boc_corra",),"EUR":("ecb_estr",),"GBP":("boe_sonia",),
                "JPY":("boj_tona",),"CHF":("snb_saron",),"AUD":("rba_aonia","dbnomics_aonia"),"NZD":("rbnz_nziona","bis_nziona")}


def validate(home=None):
    service=Service(home);store=service.store
    report={"id":uuid.uuid4().hex,"kind":"received-major-currency-overnight-validation","started_at":utcnow(),
            "engine_sha256":hashlib.sha256(native.engine_path().read_bytes()).hexdigest(),
            "module_hashes":{name:hashlib.sha256((ROOT/"quantlab"/name).read_bytes()).hexdigest() for name in
                ("rate_conventions.py","rate_instruments.py","rates_workflow.py","international_rates_data.py")},
            "currencies":[],"checks":[],"experiments":[],
            "limits":["Realized official overnight observations do not validate a forward OIS, term or basis curve.",
                      "Snapshot receipt is knowledge time; no original historical publication vintage is inferred.",
                      "Source tables and full rate vectors remain in private local state; exported evidence is aggregate."]}
    latest={}
    for metadata in store.datasets():
        previous=latest.get(metadata["source_id"])
        if not previous or metadata["fetched_at"]>previous["fetched_at"]:latest[metadata["source_id"]]=metadata
    def check(currency,label,actual,expected,tolerance=0.):
        error=abs(actual-expected)
        report["checks"].append({"currency":currency,"case":label,"actual":actual,"expected":expected,
            "absolute_tolerance":tolerance,"absolute_error":error,"passed":math.isfinite(actual) and math.isfinite(expected) and error<=tolerance})
    for currency,candidates in FIXING_SOURCES.items():
        source_id=next((item for item in candidates if item in latest),candidates[0])
        metadata=latest.get(source_id)
        if not metadata:
            report["currencies"].append({"currency":currency,"source_id":source_id,"status":"no_saved_source"});continue
        identity={key:metadata[key] for key in ("id","source_id","records_hash","raw_hash","fetched_at")}
        entry={"currency":currency,"source":identity}
        try:
            snapshot=store.dataset(metadata["id"]);store.read_blob(metadata["raw_hash"])
            rows={r["fixing_date"]:r for r in snapshot["records"] if r.get("record_type")=="fixing"}
            profile=rate_instruments.rate_profile(currency)
            # Some official secondary policy-rate series report every calendar
            # day. NZIONA compounds on NZBD; extra observations are not extra
            # compounding dates. This case is explicit in source provenance.
            if source_id=="bis_nziona":
                calendar=rate_instruments._Calendar(profile["observation_calendar"])
                days=sorted(d for d in rows if calendar.business(date.fromisoformat(d)))[-12:]
            else:days=sorted(rows)[-12:]
            if len(days)<3:raise ValueError("At least three actual overnight observation dates are required")
            start,end=days[0],days[-1]
            for day in days:
                if rows[day]["index"]!=profile["index"] or rows[day].get("currency",currency)!=currency:
                    raise ValueError("Source benchmark/currency does not match the profile")
            # Use the source's actual succeeding observation dates for the
            # independent product; do not reuse the dated adapter's intervals.
            basis=360 if profile["overnight_day_count"]=="ACT/360" else 365
            expected=math.prod(1+rows[a]["value"]*(date.fromisoformat(b)-date.fromisoformat(a)).days/basis for a,b in zip(days,days[1:]))
            instants=[rate_instruments._utc(metadata["fetched_at"])]+[rate_instruments._utc(rows[d]["available_at"]) for d in days]
            index_metadata=latest.get("boc_corra_index") if currency=="CAD" else None
            if index_metadata:instants.append(rate_instruments._utc(index_metadata["fetched_at"]))
            instant=max(instants).isoformat()
            trade={"currency":currency,"valuation_time":instant,"notional":1000000,
                   "legs":[{"kind":"overnight","start":start,"end":end,"frequency_months":12,
                            "include_paid":True,"compress_future":False}]}
            receipt=service.run({"method":"overnight_coupon","dated_trade":trade,"fixing_dataset_ids":[metadata["id"]]})
            replay=service.reproduce(receipt["id"]);result=receipt["result"]
            report["experiments"].append({"id":receipt["id"],"currency":currency,"receipt_hash":receipt["receipt_hash"],"reproduced":replay["matches"]})
            check(currency,"native factor versus independent source-date product",result["compound_factor"],expected,5e-14)
            check(currency,"native amount versus independent source-date product",result["amount"],1e6*(expected-1),2e-7)
            check(currency,"all observations realized",result["projected_observation_count"],0)
            check(currency,"exact archived native replay",int(replay["matches"]),1)
            check(currency,"currency retained in binding",int(receipt["data_binding"]["currency"]==currency),1)
            if index_metadata:
                index_snapshot=store.dataset(index_metadata["id"]);store.read_blob(index_metadata["raw_hash"])
                levels={r["fixing_date"]:r["value"] for r in index_snapshot["records"] if r.get("record_type")=="corra_index"}
                if start not in levels or end not in levels:raise ValueError("Official CORRA index does not cover the realized comparison endpoints")
                # The administrator publishes eight decimal places. Bound
                # endpoint rounding explicitly instead of widening PV tolerance.
                half_quantum=.5e-8
                low=(levels[end]-half_quantum)/(levels[start]+half_quantum)
                high=(levels[end]+half_quantum)/(levels[start]-half_quantum)
                inside=low-5e-14<=result["compound_factor"]<=high+5e-14
                check(currency,"official CORRA index eight-decimal endpoint interval",int(inside),1)
                report["cad_compounded_index"]={"source":{key:index_metadata[key] for key in ("id","source_id","raw_hash","records_hash","fetched_at")},
                    "start":start,"end":end,"native_factor":result["compound_factor"],"factor_low":low,"factor_high":high,"rounding_check_passed":inside,
                    "methodology":"https://www.bankofcanada.ca/rates/interest-rates/corra/methodology-calculating-corra/"}
            if currency=="CAD":
                calendar=rate_instruments._Calendar(profile["observation_calendar"])
                cursor=date.fromisoformat(min(rows));last=date.fromisoformat(max(rows));mismatches=[];compared=0
                while cursor<=last:
                    if (cursor.isoformat() in rows)!=calendar.business(cursor):mismatches.append(cursor.isoformat())
                    cursor+=timedelta(days=1);compared+=1
                check(currency,"actual official observation dates match Toronto banking dates",len(mismatches),0)
                entry.update(source_calendar_dates_compared=compared,source_calendar_mismatches=mismatches)
                for day in ("2026-04-03","2026-04-06","2026-07-01","2026-09-30","2026-11-11"):
                    if min(rows)<=day<=max(rows):check(currency,"official Canadian holiday edge "+day,int(day in rows),int(calendar.business(date.fromisoformat(day))))
            required=next(r["fixing_date"] for r in receipt["data_binding"]["fixing_manifest"] if r["required"])
            for label,late in (("missing required fixing rejects",False),("late required fixing rejects",True)):
                modified=deepcopy(snapshot["records"])
                if late:
                    for row in modified:
                        if row["fixing_date"]==required:row["available_at"]="2099-12-31T23:59:59Z"
                else:modified=[r for r in modified if r["fixing_date"]!=required]
                try:rates_workflow.dated_trade_inputs(trade,modified);rejected=False
                except ValueError:rejected=True
                check(currency,label,int(rejected),1)
            entry.update(status="passed",index=profile["index"],day_count=profile["overnight_day_count"],start=start,end=end,
                         observed_dates=len(days),known_fixings=result["known_fixing_count"],native_factor=result["compound_factor"],
                         independent_factor=expected,experiment_id=receipt["id"])
        except (ValueError,RuntimeError,KeyError,ArithmeticError) as exc:
            entry.update(status="failed",error={"type":type(exc).__name__,"message":str(exc)})
        report["currencies"].append(entry)
    failed=[row for row in report["checks"] if not row["passed"]]
    report.update(finished_at=utcnow(),status="passed" if not failed and all(row["status"]=="passed" for row in report["currencies"]) else "incomplete",
        check_count=len(report["checks"]),failed_check_count=len(failed),failed_checks=failed,
        currency_count=sum(row["status"]=="passed" for row in report["currencies"]))
    report["receipt_hash"]=digest(report)
    directory=store.home/"evidence"/report["id"];directory.mkdir(parents=True,exist_ok=False)
    path=directory/"currency-market.json";path.write_text(json.dumps(report,indent=2,allow_nan=False)+"\n",encoding="utf-8")
    summary={key:report[key] for key in ("id","status","check_count","failed_check_count","currency_count","finished_at")}
    summary.update(path=str(path),experiment_count=len(report["experiments"]),all_reproduced=all(x["reproduced"] for x in report["experiments"]))
    store.set_setting("latest_currency_validation",summary)
    print(json.dumps(summary),flush=True)
    return report


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--home");args=p.parse_args()
    raise SystemExit(int(validate(args.home)["status"]!="passed"))
