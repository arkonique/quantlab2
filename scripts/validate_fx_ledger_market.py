"""Check the ledger P&L bridge using saved official FX and synthetic paper books.

No provider requests, user holdings or credentials are involved. The retained
daily observations are retrospective indicative inputs, not execution prices.
"""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from decimal import Decimal, localcontext
from pathlib import Path
from unittest.mock import patch
import argparse
import hashlib
import json
import sys
import uuid

ROOT=Path(__file__).resolve().parents[1]; sys.path.insert(0,str(ROOT))
from quantlab import native, fx
from quantlab.service import Service
from quantlab.store import digest, utcnow


def validate(home,dataset_ids):
    source=Service(home); identifier=uuid.uuid4().hex
    isolated=source.store.home/"development"/("fx-ledger-market-"+identifier)
    service=Service(isolated); checks=[]; runs=[]; sources=[]; copied=[]; raw_rates={}
    report={"id":identifier,"kind":"saved-official-fx-synthetic-ledger-attribution-validation",
        "started_at":utcnow(),"engine_sha256":hashlib.sha256(native.engine_path().read_bytes()).hexdigest(),
        "validator_sha256":hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "checks":checks,"runs":runs,"sources":sources,
        "data_scope":"Actual saved Bank of Canada daily FX; all account capital, shares, local marks and ledger events are synthetic"}
    def check(label,actual,expected=True,tolerance="0"):
        if isinstance(actual,bool) or isinstance(expected,bool):
            passed=actual==expected; row={"case":label,"passed":passed}
        else:
            a,b=Decimal(str(actual)),Decimal(str(expected)); error=abs(a-b)
            passed=a.is_finite() and b.is_finite() and error<=Decimal(tolerance)
            row={"case":label,"passed":passed,"absolute_error":float(error),"absolute_tolerance":float(Decimal(tolerance))}
        checks.append(row)
        if not passed:raise AssertionError("Ledger FX validation failed: "+label)
    try:
        for dataset_id in dataset_ids:
            snapshot=source.store.dataset(dataset_id); metadata=snapshot["dataset"]
            rows=fx.observations(source.store,dataset_id)
            currency=rows[0]["currency"]
            check("Unique actual official source "+currency,currency not in raw_rates and not metadata.get("simulated",False))
            raw=source.store.read_blob(metadata["raw_hash"]); parsed=json.loads(raw) if isinstance(raw,str) else raw
            series=fx.SERIES[currency]
            raw_rates[currency]={r["d"]:Decimal(r[series]["v"]) for r in parsed["observations"] if r.get(series,{}).get("v") is not None}
            fields={k:deepcopy(metadata[k]) for k in ("source_id","request","fetched_at","provenance","warnings","simulated") if k in metadata}
            saved=service.store.save_dataset({**fields,"raw":raw,"records":snapshot["records"]},"Actual saved "+currency+"/CAD ledger validation")
            for field in ("raw_hash","records_hash","fetched_at"):
                check("Unchanged copied "+field+" "+currency,saved[field]==metadata[field])
            copied.append(saved["id"])
            sources.append({k:metadata[k] for k in ("id","source_id","raw_hash","records_hash","fetched_at","count")}|{"currency":currency,"copied_dataset_id":saved["id"]})
        check("Seven actual FX currencies",set(raw_rates)==set(fx.CURRENCIES)-{"CAD"})
        dates=sorted(set.intersection(*(set(rows) for rows in raw_rates.values())))
        check("Three actual common observed dates",len(dates)>=3)
        days=dates[-3:]; report["fx_observation_dates"]=days
        starts=[]; ends=[]; checkpoints={}; accounts=[]
        def at(day,minute=0):return days[day]+"T12:"+f"{minute:02d}"+":00Z"
        def quote(currency,day,minute,price):return [{"instrument_id":"SYNTH","symbol":"SYNTH","currency":currency,
            "price":price,"event_time":at(day,minute),"available_at":at(day,minute),"manual":True,
            "price_basis":"raw","source_reference":"Explicit synthetic local mark in saved-FX ledger proof"}]
        with patch.object(service,"fetch",side_effect=AssertionError("Saved ledger validation must not fetch providers")) as fetch:
            for currency in fx.CURRENCIES:
                initial=100000 if currency=="JPY" else 1000
                first=service.paper({"action":"create","name":"Synthetic ledger FX validation "+currency,"base_currency":currency,
                    "initial_cash":initial,"as_of":at(0),"request_id":"OPEN_"+currency})
                account=first["account_id"]; last=first; receipts=[first]
                def event(action,day,minute,**controls):
                    nonlocal last
                    last=service.paper({"action":action,"account_id":account,"expected_revision":last["revision"],
                        "request_id":f"{currency}_{day}_{minute}","as_of":at(day,minute),**controls})
                    receipts.append(last)
                event("trade",0,1,instrument_id="SYNTH",side="buy",quantity=10,quotes=quote(currency,0,1,10),commission_bps=100,slippage_bps=100)
                event("fund",1,1,amount=100,quotes=quote(currency,1,1,12))
                event("corporate_action",1,2,event_type="dividend",instrument_id="SYNTH",amount=5)
                event("corporate_action",1,3,event_type="fee",amount=2)
                event("corporate_action",1,4,event_type="interest",amount=3)
                event("corporate_action",1,5,event_type="split",instrument_id="SYNTH",ratio=2,quotes=quote(currency,1,5,6))
                event("trade",2,1,instrument_id="SYNTH",side="sell",quantity=5,quotes=quote(currency,2,1,7),commission_bps=100)
                event("fund",2,2,amount=-20)
                event("mark",2,3,quotes=quote(currency,2,3,8))
                starts.append(first["id"]); ends.append(last["id"]); accounts.append(account)
                checkpoints[account]=[r["id"] for r in receipts]
                check("Synthetic local endpoint "+currency,last["state"]["equity"],Decimal(initial)+Decimal("138.64"),"0.000001")
                check("Synthetic net external flow "+currency,last["state"]["external_flows"],80)
            before={a:service.paper_account(a)["revision"] for a in accounts}
            with localcontext() as context:
                context.prec=50
                for reporting in fx.CURRENCIES:
                    cross=[]
                    for day in days:
                        pivot={"CAD":Decimal(1),**{c:raw_rates[c][day] for c in raw_rates}}
                        cross.append({c:pivot[c]/pivot[reporting] for c in fx.CURRENCIES})
                    body={"method":"fx_ledger_attribution","reporting_currency":reporting,"as_of":utcnow(),
                        "start_receipt_ids":starts,"end_receipt_ids":ends,"dataset_ids":copied,
                        "max_account_age_days":3660,"max_age_days":3660,"max_fx_lag_days":0}
                    saved=service.fx(body); result=saved["result"]
                    check("Native accepted "+reporting,result["accepted"])
                    totals={key:Decimal(0) for key in ("equity_start","equity_end","net_external_flows","local_pnl","fx_pnl","interaction_pnl")}
                    categories={key:Decimal(0) for key in ("price_pnl","execution_pnl","fee_pnl","dividend_pnl","interest_pnl","split_roundoff_pnl","flow_roundoff_pnl")}
                    native_accounts={a["id"]:a for a in result["accounts"]}
                    for account,currency in zip(accounts,fx.CURRENCIES):
                        capital=Decimal(100000 if currency=="JPY" else 1000); f0,f1,f2=(rates[currency] for rates in cross)
                        expected={"equity_start":capital*f0,"equity_end":(capital+Decimal("138.64"))*f2,
                            "net_external_flows":100*f1-20*f2,
                            "local_pnl":Decimal("17.99")*f0+26*f1+Decimal("14.65")*f2,
                            "fx_pnl":(capital-Decimal("2.01"))*(f1-f0)+(capital+Decimal("123.99"))*(f2-f1),
                            "interaction_pnl":20*(f1-f0)+20*(f2-f1)}
                        for key,value in expected.items():
                            totals[key]+=value; check("Independent account "+currency+"/"+reporting+" "+key,native_accounts[account][key],value,"0.00001")
                        categories["price_pnl"]+=20*f0+20*f1+15*f2
                        categories["execution_pnl"]-=f0
                        categories["fee_pnl"]-=Decimal("1.01")*f0+2*f1+Decimal(".35")*f2
                        categories["dividend_pnl"]+=5*f1; categories["interest_pnl"]+=3*f1
                        check("Every committed revision retained "+currency+"/"+reporting,
                            [s["id"] for s in native_accounts[account]["stages"]]==checkpoints[account][1:])
                    for key,value in totals.items():check("Independent total "+reporting+" "+key,result[key],value,"0.00001")
                    for key,value in categories.items():check("Independent local category "+reporting+" "+key,result[key],value,"0.00001")
                    pnl=totals["equity_end"]-totals["equity_start"]-totals["net_external_flows"]
                    check("External flows excluded from P&L "+reporting,result["total_pnl"],pnl,"0.00001")
                    check("Converted wealth bridge "+reporting,result["gross_value_change"],pnl+totals["net_external_flows"],"0.00001")
                    check("Every stage reconciles "+reporting,all(s["reconciliation"]["passed"] for s in result["stages"]))
                    replay=service.fx({"action":"replay","id":saved["id"]}); check("Exact archived report replay "+reporting,replay["matches"])
                    runs.append({"id":saved["id"],"method":saved["method"],"reporting_currency":reporting,"receipt_hash":saved["receipt_hash"],"reproduced":True})
            check("Paper revisions unchanged by reporting",before=={a:service.paper_account(a)["revision"] for a in accounts})
            check("No provider requests",fetch.call_count==0)
            check("No isolated credential connections",not service.store.connections())
    except (ValueError,RuntimeError,KeyError,ArithmeticError,AssertionError,OSError,TypeError) as error:
        report["error"]={"type":type(error).__name__,"message":str(error)}
    report.update(finished_at=utcnow(),check_count=len(checks),failed_check_count=sum(not c["passed"] for c in checks),
        replay_count=len(runs),account_count=len(accounts) if "accounts" in locals() else 0,
        status="passed" if "error" not in report and all(c["passed"] for c in checks) else "failed",
        limitations=["All paper holdings, share prices, fills, flows and corporate actions are synthetic test assumptions.",
            "Actual daily average FX is retrospective current-vintage reporting data, not event-time observable or executable prices.",
            "This validates a defined additive money bridge, not linked percentage performance, forecasts, GIPS compliance or FX trading."])
    report["receipt_hash"]=digest(report); path=isolated/"fx-ledger-market.json"
    path.write_text(json.dumps(report,indent=2)+"\n",encoding="utf-8")
    summary={k:report[k] for k in ("id","status","finished_at","check_count","failed_check_count","replay_count","receipt_hash")}|{"path":str(path)}
    source.store.set_setting("latest_fx_ledger_validation",summary)
    if report["status"]=="passed":
        (ROOT/"docs/evidence/fx-ledger-market.json").write_text(json.dumps(report,indent=2)+"\n",encoding="utf-8")
        (ROOT/"docs/FX_LEDGER_VALIDATION.md").write_text("\n".join([
            "# Ledger FX attribution validation","",f"Passed {report['finished_at']}: {len(checks)} checks and {len(runs)} exact archived report replays.","",
            "Seven actual saved Bank of Canada daily series were copied unchanged to an isolated store, retaining raw/normalized hashes and actual receipt times. No credentials or provider requests were used.","",
            "Eight synthetic paper accounts exercise costed buys and sells, price changes, deposits, withdrawals, dividends, interest, fees and a split. Each committed revision is retained. Every supported reporting currency is checked against independent 50-digit Decimal equations for starting/ending equity, converted flows, local/FX/interaction P&L and local event categories. Money tolerance is 0.00001 reporting units.","",
            "The three FX dates are "+", ".join(days)+". Local marks and every account event are hypothetical. This is retrospective indicative daily reporting, not event-time availability, executable liquidity, investment performance or GIPS compliance.","",
            "Reproduce with `python scripts/validate_fx_ledger_market.py --datasets ID1,ID2,ID3,ID4,ID5,ID6,ID7`; `--home PATH` selects the private store.","",
            "[Aggregate evidence](evidence/fx-ledger-market.json), [workflow and limits](FX_LEDGER_ATTRIBUTION.md).",""]),encoding="utf-8")
    print(json.dumps(summary),flush=True); return report


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__); parser.add_argument("--home"); parser.add_argument("--datasets",required=True)
    args=parser.parse_args(); raise SystemExit(validate(args.home,args.datasets.split(","))["status"]!="passed")
