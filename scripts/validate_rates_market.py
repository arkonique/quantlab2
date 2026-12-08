"""Validate saved Eris/NYFed rates snapshots; never fetch or read credentials.

The frozen vendor curve epoch is rolled explicitly to its observed receipt date.
Provider cashflows are checked using the supplied daily discounts at every used
start/end/payment date; no independent executable-price claim is implied.
"""
from __future__ import annotations

import argparse
from copy import deepcopy
import csv
from datetime import date,datetime,timedelta,timezone
from decimal import Decimal
import hashlib
import io
import json
import math
from pathlib import Path
import sys
import uuid

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from quantlab import instruments,native,rate_instruments,rates_data,rates_workflow
from quantlab.service import Service
from quantlab.store import digest,utcnow

INDEX_PRECISION_SOURCE="https://www.newyorkfed.org/markets/opolicy/operating_policy_200212"
REQUIRED_SOURCES=("eris_sofr","nyfed_sofr_fixings","nyfed_sofr_index")


def _half_quantum(text):
    """Half the last explicitly printed decimal digit, preserving zeroes."""
    value=Decimal(str(text));return float(Decimal(10)**value.as_tuple().exponent/2)


def _raw_day(value):return datetime.strptime(value,"%m/%d/%Y").date().isoformat()


def _identity(snapshot):
    metadata=snapshot["dataset"]
    return {key:metadata[key] for key in ("id","source_id","raw_hash","records_hash","fetched_at")}


def _check(rows,group,label,actual,expected,tolerance):
    error=abs(actual-expected)
    rows.append({"group":group,"case":label,"actual":actual,"expected":expected,"absolute_error":error,"absolute_tolerance":tolerance,"passed":math.isfinite(actual) and math.isfinite(expected) and error<=tolerance})


def source_curve(snapshot,raw,prepared):
    """Source discounts at every required coupon node, normalized at valuation."""
    anchor=prepared["valuation_date"]
    dfs={r["date"]:r["discount_factor"] for r in snapshot["records"] if r.get("record_type")=="discount_factor"}
    required={day for r in snapshot["records"] if r.get("record_type")=="cashflow" for day in (r["start_date"],r["end_date"],r["payment_date"])}
    if anchor not in dfs or not required<=dfs.keys():raise ValueError("Source discounts are missing a required exact cashflow or valuation date")
    days=sorted(d for d in required if d>anchor)
    if any(d<anchor for d in required):raise ValueError("Source-curve check requires future provider cashflows after the rolled epoch")
    if len(days)>500:raise ValueError("Source curve has more than 500 required nodes; explicit batching is required")
    curve={"times":[instruments.year_fraction(anchor,d,"ACT/365F") for d in days],"discount_factors":[dfs[d]/dfs[anchor] for d in days],"extrapolate":False}
    raw_discounts={_raw_day(r["Date"]):r for r in csv.DictReader(io.StringIO(raw["DiscountFactors_SOFR"]))}
    return curve,dfs,raw_discounts


def eris_source_checks(snapshot,raw,prepared,run):
    """Pure validation computation; run(method,params,label) may archive results."""
    curve,dfs,raw_discounts=source_curve(snapshot,raw,prepared)
    anchor_df=dfs[prepared["valuation_date"]]
    raw_quotes={r["Symbol"]:r for r in csv.DictReader(io.StringIO(raw["ParCouponCurve_SOFR"]))}
    raw_cashflows={}
    for row in csv.DictReader(io.StringIO(raw["CurveSwapLegAnalysis_SOFR"])):
        key=(row["Symbol"],row["Fixed/Floating/Overnight"].lower(),_raw_day(row["AccrualStartDate"]),_raw_day(row["AccrualEndDate"]),_raw_day(row["PaymentDate"]))
        raw_cashflows[key]=row
    rows={}
    for row in snapshot["records"]:
        if row.get("record_type")=="cashflow":rows.setdefault((row["symbol"],row["leg_kind"]),[]).append(row)
    checks=[];instruments_checked=[];cashflows_checked=0
    for quote in prepared["params"]["discount_quotes"]:
        if quote["kind"]!="swap":continue
        symbol=quote["id"];instrument=quote["instrument"]
        result=run("multicurve_swap",dict(instrument,discount_curve=curve,projection_curves={"USD-SOFR":"discount"}),"provider-DF cashflow repricing "+symbol)
        pv_bound=0.
        for leg,values in zip(instrument["legs"],result["legs"]):
            kind=leg["kind"];sources=sorted(rows[(symbol,kind)],key=lambda r:(r["payment_date"],r["start_date"]))
            if len(sources)!=len(values["coupons"]):raise ValueError("Native/provider cashflow count differs")
            for source,actual in zip(sources,values["coupons"]):
                key=(symbol,kind,source["start_date"],source["end_date"],source["payment_date"]);printed=raw_cashflows[key]
                label="/".join(key);nominal=source["nominal"];accrual=source["accrual"]
                amount_round=_half_quantum(printed["Amount"])
                numerical=64*sys.float_info.epsilon*max(1.,nominal,abs(actual["amount"]))
                if kind=="fixed":
                    quote_round=_half_quantum(raw_quotes[symbol]["FairCoupon (%)"])/100
                    parameter_bound=nominal*accrual*quote_round
                else:
                    a,b=source["start_date"],source["end_date"]
                    da,db=dfs[a],dfs[b];ua=_half_quantum(raw_discounts[a]["DiscountFactor"]);ub=_half_quantum(raw_discounts[b]["DiscountFactor"])
                    low=(da-ua)/(db+ub)-1;high=(da+ua)/(db-ub)-1
                    mid=da/db-1;parameter_bound=nominal*max(abs(high-mid),abs(mid-low))
                amount_bound=amount_round+parameter_bound+numerical
                _check(checks,"vendor_coupon_amount",label,actual["amount"],source["model_amount"],amount_bound)
                df=dfs[source["payment_date"]]/anchor_df
                pv_round=_half_quantum(printed["PVCF"])/anchor_df
                # Vendor receives fixed/pays overnight; validation trade pays
                # fixed/receives overnight. Compare unsigned coupon PVs here.
                bound=amount_bound*df+pv_round+numerical
                _check(checks,"vendor_coupon_present_value",label,actual["pv"],abs(source["model_present_value"])/anchor_df,bound)
                _check(checks,"vendor_payment_discount",label,actual["discount_factor"],source["discount_factor"]/anchor_df,64*sys.float_info.epsilon*max(1.,df))
                _check(checks,"vendor_actual360_accrual",label,accrual,source["reported_accrual"],_half_quantum(printed["AccrualPeriod (Years)"])+8*sys.float_info.epsilon)
                pv_bound+=bound;cashflows_checked+=1
        vendor_npv=float(raw_quotes[symbol]["NPV (A)"])
        _check(checks,"vendor_instrument_present_value",symbol,result["pv"],-vendor_npv/anchor_df,pv_bound+_half_quantum(raw_quotes[symbol]["NPV (A)"])/anchor_df)
        instruments_checked.append({"symbol":symbol,"pv":result["pv"],"source_npv":vendor_npv,"absolute_tolerance":pv_bound})
    if cashflows_checked!=sum(r.get("record_type")=="cashflow" for r in snapshot["records"]):raise ValueError("Source validation did not cover every provider cashflow")
    return {"source_curve_hash":digest(curve),"exact_source_discount_nodes":len(curve["times"]),"instruments":instruments_checked,
            "instrument_count":len(instruments_checked),"cashflow_count":cashflows_checked,"checks":checks,
            "rounding_policy":"Bounds from original CSV half-last-printed-digit precision, quote/discount propagation and64 binary64 eps arithmetic allowance; no residual-derived tolerance.",
            "sign_convention":"Provider fixed-receiver/overnight-payer PVCFs are compared unsigned; native validation instruments use fixed payer/overnight receiver."}


def realized_sofr_inputs(fixing_snapshot,index_snapshot,start=None,end=None):
    rows=index_snapshot["records"];indices={r["fixing_date"]:r for r in rows}
    start=start or min(indices);end=end or max(indices)
    if not start<end or start not in indices or end not in indices:raise ValueError("Choose increasing observed SOFR index dates")
    valuation=max(rate_instruments._utc(fixing_snapshot["dataset"]["fetched_at"]),rate_instruments._utc(index_snapshot["dataset"]["fetched_at"]))
    if date.fromisoformat(end)>valuation.date():raise ValueError("Realized SOFR period ends after receipt valuation")
    trade={"valuation_time":valuation.isoformat().replace("+00:00","Z"),"valuation_date":valuation.date().isoformat(),"notional":1e6,
           "legs":[{"kind":"overnight","start":start,"end":end,"frequency_months":12,"payment_lag":0,"payment_lag_anchor":"unadjusted_end",
                    "business_day":"unadjusted","adjust_accrual_dates":False,"include_paid":True,"compress_future":False,"index":"USD-SOFR","spread":0.,"gearing":1.}]}
    lo,hi=indices[start]["value"],indices[end]["value"];u=.5e-8
    factor_low=(hi-u)/(lo+u);factor_high=(hi+u)/(lo-u)
    return {"trade":trade,"start":start,"end":end,"start_index":lo,"end_index":hi,"factor_low":factor_low,"factor_high":factor_high,
            "index_half_quantum":u,"index_precision_reference":INDEX_PRECISION_SOURCE,"index_observed_ratio":hi/lo,
            "availability_policy":"All fixing and index records are known only from their saved observed receipts; this is a retrospective realized-coupon calculation, not a historical original-vintage valuation."}


def validate(home=None,dataset_ids=None,*,start=None,end=None):
    service=Service(home);store=service.store
    identifiers=dataset_ids or store.setting("rates_live_inputs",{})
    if not isinstance(identifiers,dict) or any(not identifiers.get(source) for source in REQUIRED_SOURCES):raise ValueError("Save Eris/SOFR fixing/index snapshots first or provide all three dataset IDs")
    snapshots={source:store.dataset(identifiers[source]) for source in REQUIRED_SOURCES}
    if any(snapshot["dataset"]["source_id"]!=source for source,snapshot in snapshots.items()):raise ValueError("Rate dataset IDs do not match their required sources")
    raw={source:store.read_blob(snapshot["dataset"]["raw_hash"]) for source,snapshot in snapshots.items()}
    report={"schema_version":1,"id":uuid.uuid4().hex,"created_at":utcnow(),"kind":"saved-public-market-rates-validation","status":"running","checks":[],"experiments":[],
            "sources":{source:_identity(snapshot) for source,snapshot in snapshots.items()},"script_sha256":hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
            "adapter_hashes":{"rates_workflow":rates_workflow._SOURCE_HASH,"rate_instruments":rate_instruments._SOURCE_HASH,"rates_data":rates_data._SOURCE_HASH,"instruments":instruments._SOURCE_HASH},
            "limitations":["Eris end-of-day par quotes, cashflows and discount factors are vendor models, not independent executable prices.",
                          "A frozen EOD curve rolled to its observed receipt date is not a newly observed weekend or intraday market curve.",
                          "Source receipts establish present knowledge of retrospective fixings; no original publication timestamp or historical revision-vintage claim is made.",
                          "This live-data validation covers SOFR discounting only. Independent term/basis curve comparisons are synthetic QuantLib evidence elsewhere."]}
    def execute(method,params,label,**body):
        receipt=service.run({"method":method,"params":params,"hypothesis":label,**body})
        replay=service.reproduce(receipt["id"])
        report["experiments"].append({"id":receipt["id"],"method":method,"label":label,"receipt_hash":receipt["receipt_hash"],"engine":receipt["engine"],"reproduced":replay["matches"]})
        _check(report["checks"],"archived_replay",receipt["id"],int(replay["matches"]),1.,0.)
        print(json.dumps({"method":method,"label":label,"reproduced":replay["matches"]}),flush=True)
        return receipt
    try:
        prepared=rates_workflow.eris_calibration_inputs(snapshots["eris_sofr"])
        report["curve_epoch"]={key:prepared[key] for key in ("valuation_time","valuation_date","source_evaluation_date","curve_epoch_policy","roll_anchor_discount_factor")}
        def price(method,params,label):return execute(method,params,label)["result"]
        report["vendor_cashflows"]=eris_source_checks(snapshots["eris_sofr"],raw["eris_sofr"],prepared,price)
        calibration=execute("multicurve_bootstrap",{},"All received Eris SOFR par instruments plus explicitly provider-DF-implied short anchor",dataset_id=identifiers["eris_sofr"])
        fitted=calibration["result"]
        _check(report["checks"],"full_curve_calibration","accepted",int(fitted["accepted"]),1.,0.)
        _check(report["checks"],"full_curve_calibration","maximum quote residual",fitted["max_quote_residual"],0.,fitted["repricing_tolerance"])
        _check(report["checks"],"full_curve_calibration","all prepared input quotes retained",len(fitted["quote_repricing"]),len(prepared["params"]["discount_quotes"]),0.)
        report["calibration"]={"experiment_id":calibration["id"],"accepted":fitted["accepted"],"max_quote_residual":fitted["max_quote_residual"],"quote_count":len(fitted["quote_repricing"]),"source_inputs":prepared["selected_inputs"]}
        swaps=[q for q in prepared["params"]["discount_quotes"] if q["kind"]=="swap"]
        chosen=next((q for q in swaps if q["id"]=="SOFR5Y"),swaps[len(swaps)//2]);instrument=deepcopy(chosen["instrument"]);instrument["notional"]=1e6
        risk=execute("multicurve_quote_risk",{"instrument":instrument,"bump":1e-4},"Full received-quote refit PV01 on predeclared5Y par instrument",dataset_id=identifiers["eris_sofr"])
        r=risk["result"]
        _check(report["checks"],"quote_refit_risk","accepted",int(r["accepted"]),1.,0.)
        _check(report["checks"],"quote_refit_risk","all calibration quote buckets",len(r["buckets"]),len(prepared["params"]["discount_quotes"]),0.)
        report["quote_risk"]={"experiment_id":risk["id"],"trade_symbol":chosen["id"],"notional":1e6,"bump":r["bump"],"base_pv":r["base_pv"],"buckets":r["buckets"],"parallel_quote_pv01":r["parallel_quote_pv01"]}
        # Independently call the public bootstrap and valuation methods on the
        # selected bucket and all-quote parallel scenarios; hold fixings fixed.
        target=next(row for row in r["buckets"] if row["quote_id"]==chosen["id"])
        for scope in ("single_quote","parallel_quotes"):
            pvs=[]
            for sign in (-1,1):
                scenario=deepcopy(prepared["params"])
                for q in scenario["discount_quotes"]:
                    if scope=="parallel_quotes" or q["id"]==chosen["id"]:q["quote"]+=sign*1e-4
                c=execute("multicurve_bootstrap",scenario,f"Scenario {scope}: quote shift {sign}bp")
                if not c["result"]["accepted"]:raise ValueError("Independent bumped calibration failed")
                p=execute("multicurve_swap",dict(instrument,discount_curve=c["result"]["discount_curve"],projection_curves=c["result"]["projection_curves"]),f"Scenario {scope}: PV after {sign}bp complete refit")
                pvs.append(p["result"]["pv"])
            expected=target["pv01_central"] if scope=="single_quote" else r["parallel_quote_pv01"]
            _check(report["checks"],"separate_finite_bump_refit",scope,(pvs[0]-pvs[1])/2,expected,1e-7)
        realized=realized_sofr_inputs(snapshots["nyfed_sofr_fixings"],snapshots["nyfed_sofr_index"],start,end)
        coupon=execute("overnight_coupon",{},"Realized received SOFR daily fixing product versus received official index ratio",dated_trade=realized["trade"],fixing_dataset_ids=[identifiers["nyfed_sofr_fixings"]])
        result=coupon["result"];factor=result["compound_factor"]
        numerical=64*sys.float_info.epsilon*max(1.,abs(factor));inside=realized["factor_low"]-numerical<=factor<=realized["factor_high"]+numerical
        _check(report["checks"],"official_sofr_index","factor lies within eight-decimal endpoint rounding bounds",int(inside),1.,0.)
        _check(report["checks"],"official_sofr_index","all coupon rates are observed",result["projected_observation_count"],0.,0.)
        report["realized_sofr"]={key:value for key,value in realized.items() if key!="trade"}|{"experiment_id":coupon["id"],"native_factor":factor,"native_amount":result["amount"],"known_fixing_count":result["known_fixing_count"],"factor_rounding_test_passed":inside,"numerical_factor_allowance":numerical,
            "failure_control_policy":"In-memory copies remove one required observation or move its receipt one second past valuation; saved source snapshots remain intact."}
        records=snapshots["nyfed_sofr_fixings"]["records"]
        required=next(row["fixing_date"] for row in coupon["data_binding"]["fixing_manifest"] if row["required"])
        late=deepcopy(records)
        for row in late:
            if row["fixing_date"]==required:row["available_at"]=(rate_instruments._utc(realized["trade"]["valuation_time"])+timedelta(seconds=1)).isoformat()
        for label,observations in (("missing_required",[row for row in records if row["fixing_date"]!=required]),("late_required",late)):
            rejected=False
            try:rates_workflow.dated_trade_inputs(realized["trade"],observations)
            except ValueError:rejected=True
            _check(report["checks"],"real_fixing_failure_controls",label,int(rejected),1.,0.)
    except (ValueError,RuntimeError,KeyError,ArithmeticError) as exc:
        report["error"]={"type":type(exc).__name__,"message":str(exc)}
    all_checks=report["checks"]+report.get("vendor_cashflows",{}).get("checks",[])
    failures=[row for row in all_checks if not row["passed"]]
    report.update(finished_at=utcnow(),check_count=len(all_checks),failed_check_count=len(failures),failed_checks=failures[:50],status="passed" if not failures and "error" not in report else "failed")
    report["receipt_hash"]=digest(report)
    directory=store.home/"evidence"/report["id"];directory.mkdir(parents=True,exist_ok=False);path=directory/"rates-market.json"
    path.write_text(json.dumps(report,indent=2,allow_nan=False)+"\n",encoding="utf-8")
    summary={key:report[key] for key in ("id","status","check_count","failed_check_count","finished_at")}
    summary.update(path=str(path),experiment_count=len(report["experiments"]),all_reproduced=bool(report["experiments"]) and all(row["reproduced"] for row in report["experiments"]))
    store.set_setting("latest_rates_validation",summary)
    print(json.dumps(summary),flush=True)
    return report


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument("--home");parser.add_argument("--eris");parser.add_argument("--fixings");parser.add_argument("--index")
    parser.add_argument("--start-date");parser.add_argument("--end-date");args=parser.parse_args()
    ids={"eris_sofr":args.eris,"nyfed_sofr_fixings":args.fixings,"nyfed_sofr_index":args.index} if any((args.eris,args.fixings,args.index)) else None
    report=validate(args.home,ids,start=args.start_date,end=args.end_date)
    return int(report["status"]!="passed")


if __name__=="__main__":raise SystemExit(main())
