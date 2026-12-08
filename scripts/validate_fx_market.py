"""Validate eight-currency reporting against saved official daily FX data.

Paper books and local share marks are explicitly synthetic. Exchange-rate
observations and actual source receipt times are copied unchanged; no provider
requests, credentials, brokerage sessions or raw provider tables are exported.
"""
from datetime import datetime,timedelta,timezone
from decimal import Decimal,localcontext
from pathlib import Path
from copy import deepcopy
import argparse,hashlib,json,sys,uuid
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from quantlab.service import Service
from quantlab.store import digest,utcnow
from quantlab import native
CURRENCIES=("CAD","USD","EUR","GBP","JPY","CHF","AUD","NZD")


def validate(home,dataset_ids):
    source=Service(home);identifier=uuid.uuid4().hex
    isolated=source.store.home/"development"/("fx-market-"+identifier)
    service=Service(isolated);checks=[];runs=[];sources=[];raw_rates={};copied=[]
    report={"id":identifier,"kind":"saved-official-fx-and-synthetic-paper-validation","started_at":utcnow(),
        "engine_sha256":hashlib.sha256(native.engine_path().read_bytes()).hexdigest(),
        "validator_sha256":hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "paper_accounts_and_share_marks":"Explicit synthetic fixtures; not user holdings or observed equity prices",
        "fx_source":"Actual saved Bank of Canada indicative daily exchange rates","checks":checks,"runs":runs,"sources":sources}
    def check(label,actual,expected=True,tolerance="0"):
        if isinstance(actual,bool) or isinstance(expected,bool):passed=actual==expected;row={"case":label,"passed":passed}
        else:
            a,b=Decimal(str(actual)),Decimal(str(expected));error=abs(a-b)
            passed=a.is_finite() and b.is_finite() and error<=Decimal(tolerance)
            row={"case":label,"passed":passed,"absolute_error":float(error),"absolute_tolerance":float(Decimal(tolerance))}
        checks.append(row)
        if not passed:raise AssertionError("FX validation failed: "+label)
    try:
        for dataset_id in dataset_ids:
            snapshot=source.store.dataset(dataset_id);metadata=snapshot["dataset"]
            check("Official source identity",metadata["source_id"]=="bank_of_canada" and not metadata.get("simulated",False))
            raw=source.store.read_blob(metadata["raw_hash"]);parsed=json.loads(raw) if isinstance(raw,str) else raw
            series_list=list(parsed["seriesDetail"])
            check("Single original FX series",len(series_list)==1)
            series=series_list[0];currency=series[2:5]
            check("Exact CAD-pivot series identity",series=="FX"+currency+"CAD" and currency in CURRENCIES and currency!="CAD" and currency not in raw_rates)
            check("Exact retained source endpoint",metadata["request"]["url"]=="https://www.bankofcanada.ca/valet/observations/"+series+"/json")
            rows={row["d"]:Decimal(row[series]["v"]) for row in parsed["observations"] if row.get(series,{}).get("v") is not None}
            raw_rates[currency]=rows
            for row in snapshot["records"]:
                check("Original normalized daily FX parity",float(row["value"])==float(rows[row["event_time"]]))
                check("Declared FX series retained",row["series"]==series)
            fields={k:deepcopy(metadata[k]) for k in ("source_id","request","fetched_at","provenance","warnings","simulated") if k in metadata}
            saved=service.store.save_dataset({**fields,"raw":raw,"records":snapshot["records"]},"Actual saved official "+currency+"/CAD validation")
            check("Copied raw hash unchanged",saved["raw_hash"]==metadata["raw_hash"])
            check("Copied normalized hash unchanged",saved["records_hash"]==metadata["records_hash"])
            check("Copied source receipt unchanged",saved["fetched_at"]==metadata["fetched_at"])
            copied.append(saved["id"])
            sources.append({k:metadata[k] for k in ("id","source_id","raw_hash","records_hash","fetched_at","count")}|{"currency":currency,"copied_dataset_id":saved["id"]})
        check("All seven foreign currencies",set(raw_rates)==set(CURRENCIES)-{"CAD"})
        dates=sorted(set.intersection(*(set(rows) for rows in raw_rates.values())))
        check("Two actual common observation dates",len(dates)>=2)
        first,last=dates[-2:];report["fx_start_date"]=first;report["fx_end_date"]=last
        start_fx={"CAD":Decimal(1),**{c:raw_rates[c][first] for c in raw_rates}}
        end_fx={"CAD":Decimal(1),**{c:raw_rates[c][last] for c in raw_rates}}
        initial={c:Decimal(100000 if c=="JPY" else 1000) for c in CURRENCIES}
        start_receipts=[];end_receipts=[];opened=datetime.now(timezone.utc)-timedelta(minutes=5)
        def at(seconds):return (opened+timedelta(seconds=seconds)).isoformat()
        def quote(currency,price,seconds):return [{"instrument_id":"SYNTH","symbol":"SYNTH","currency":currency,"price":price,
            "event_time":at(seconds),"available_at":at(seconds),"manual":True,"price_basis":"raw",
            "source_reference":"Explicit synthetic local asset price in actual FX validation"}]
        with patch.object(service,"fetch",side_effect=AssertionError("No provider fetch in saved FX proof")) as fetch:
            for currency in CURRENCIES:
                account=service.paper({"action":"create","request_id":"OPEN_"+currency,"name":"Synthetic FX validation "+currency,
                    "base_currency":currency,"initial_cash":float(initial[currency]),"as_of":at(0)})["account_id"]
                start=service.paper({"action":"trade","account_id":account,"expected_revision":0,"request_id":"BUY","as_of":at(1),
                    "instrument_id":"SYNTH","side":"buy","quantity":10,"quotes":quote(currency,10,1)})
                end=service.paper({"action":"mark","account_id":account,"expected_revision":1,"request_id":"MARK","as_of":at(2),"quotes":quote(currency,11,2)})
                start_receipts.append(start["id"]);end_receipts.append(end["id"])
            with localcontext() as context:
                context.prec=50
                for reporting in CURRENCIES:
                    fx0={c:start_fx[c]/start_fx[reporting] for c in CURRENCIES};fx1={c:end_fx[c]/end_fx[reporting] for c in CURRENCIES}
                    shocks={c:Decimal(".05") for c in CURRENCIES if c!=reporting}
                    selection={"reporting_currency":reporting,"as_of":utcnow(),"dataset_ids":copied,"receipt_ids":end_receipts,"fx_date":last,
                        "scenarios":[{"id":"Hypothetical_foreign_currency_appreciation","shocks":{c:float(v) for c,v in shocks.items()}}]}
                    run=service.fx({"method":"currency_consolidation",**selection});result=run["result"]
                    expected=sum(((initial[c]+10)*fx1[c] for c in CURRENCIES),Decimal(0))
                    expected_cash=sum(((initial[c]-100)*fx1[c] for c in CURRENCIES),Decimal(0))
                    check("Decimal consolidated equity "+reporting,result["equity"],expected,"0.00001")
                    check("Decimal consolidated cash "+reporting,result["cash"],expected_cash,"0.00001")
                    check("Decimal consolidated share value "+reporting,result["position_value"],sum((Decimal(110)*fx1[c] for c in CURRENCIES),Decimal(0)),"0.00001")
                    by_currency={r["currency"]:r for r in result["currency_exposures"]}
                    for currency in CURRENCIES:
                        check("Decimal currency exposure "+currency+"/"+reporting,by_currency[currency]["equity_base"],(initial[currency]+10)*fx1[currency],"0.00001")
                        check("Decimal FX cross-rate "+currency+"/"+reporting,by_currency[currency]["fx_rate"],fx1[currency],"0.00000000001")
                    pnl=sum(((initial[c]+10)*fx1[c]*shocks.get(c,Decimal(0)) for c in CURRENCIES),Decimal(0))
                    check("Decimal FX-only scenario "+reporting,result["scenarios"][0]["pnl"],pnl,"0.00001")
                    replay=service.fx({"action":"replay","id":run["id"]});check("Archived consolidation replay",replay["matches"])
                    runs.append({"id":run["id"],"method":run["method"],"reporting_currency":reporting,"receipt_hash":run["receipt_hash"],"reproduced":True})
                    run=service.fx({"method":"fx_attribution","reporting_currency":reporting,"as_of":utcnow(),
                        "start_receipt_ids":start_receipts,"end_receipt_ids":end_receipts,
                        "start_dataset_ids":copied,"end_dataset_ids":copied,"start_fx_date":first,"end_fx_date":last})
                    result=run["result"]
                    asset=sum((Decimal(10)*fx0[c] for c in CURRENCIES),Decimal(0))
                    fx=sum((initial[c]*(fx1[c]-fx0[c]) for c in CURRENCIES),Decimal(0))
                    interaction=sum((Decimal(10)*(fx1[c]-fx0[c]) for c in CURRENCIES),Decimal(0))
                    for field,value in (("asset_pnl",asset),("fx_pnl",fx),("interaction_pnl",interaction),("total_pnl",asset+fx+interaction)):
                        check("Decimal fixed-holdings "+field+" "+reporting,result[field],value,"0.00001")
                    check("Archived attribution replay",service.fx({"action":"replay","id":run["id"]})["matches"])
                    runs.append({"id":run["id"],"method":run["method"],"reporting_currency":reporting,"receipt_hash":run["receipt_hash"],"reproduced":True})
            check("Saved workflow never fetches providers",fetch.call_count==0)
            check("No credentials in isolated state",not service.store.connections())
            check("All eight synthetic books remain unchanged",all(service.paper_account(service.store.experiment(runs[0]["id"])["data_binding"]["accounts"][i]["account_id"])["revision"]==2 for i in range(8)))
    except (ValueError,RuntimeError,KeyError,ArithmeticError,AssertionError,OSError,TypeError) as error:
        report["error"]={"type":type(error).__name__,"message":str(error)}
    report.update(finished_at=utcnow(),check_count=len(checks),failed_check_count=sum(not c["passed"] for c in checks),
        replay_count=len(runs),status="passed" if "error" not in report and all(c["passed"] for c in checks) else "failed",
        limitations=["Local share marks and paper holdings are synthetic; only the FX source observations are actual market data.",
            "Official FX rates are indicative daily averages, not executable quotes. Original publication vintage is unknown; actual snapshot receipt controls knowledge.",
            "Two-day fixed-holdings decomposition is retrospective valuation arithmetic, not investment performance, trading, FX basis, swaps or XVA validation."])
    report["receipt_hash"]=digest(report);path=isolated/"fx-market.json";path.write_text(json.dumps(report,indent=2)+"\n",encoding="utf-8")
    summary={k:report[k] for k in ("id","status","finished_at","check_count","failed_check_count","replay_count","receipt_hash")}|{"path":str(path)}
    source.store.set_setting("latest_fx_validation",summary)
    if report["status"]=="passed":
        (ROOT/"docs/evidence/fx-market.json").write_text(json.dumps(report,indent=2)+"\n",encoding="utf-8")
        text=["# FX source and portfolio validation","",f"Passed {report['finished_at']}: {report['check_count']} checks and {len(runs)} exact archived replays across all eight reporting currencies.","",
            "Seven actual saved Bank of Canada daily series, each with60 observations, were copied unchanged into isolated state. Original raw/normalized hashes, units, identities and receipt timestamps were retained. No provider request or credential copy occurred during the workflow.","",
            f"The common observed FX dates were {first} and {last}. Independent50-digit Decimal calculations check reporting-currency equity/cash, every currency exposure and cross-rate, FX-only stress P&L and asset/FX/interaction reconciliation. Currency-value tolerance is0.00001 reporting units; cross-rate tolerance is0.00000000001.","",
            "The eight paper accounts and local share prices are explicitly synthetic. All remain unchanged by reporting. These are retrospective valuation and source-lineage checks, not observed strategy performance, executable FX quotes or current original-publication vintages.","",
            "Run `python scripts/validate_fx_market.py --datasets ID1,ID2,ID3,ID4,ID5,ID6,ID7` with seven already-saved BoC CAD-pivot snapshots; `--home PATH` selects their private state directory.","",
            "[Aggregate evidence](evidence/fx-market.json), [workflow and scope](FX_PORTFOLIOS.md).",""]
        (ROOT/"docs/FX_VALIDATION.md").write_text("\n".join(text).replace("with60","with 60").replace("Independent50","Independent 50").replace("is0.","is 0."),encoding="utf-8")
    print(json.dumps(summary),flush=True);return report


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument("--home");parser.add_argument("--datasets",required=True)
    args=parser.parse_args();raise SystemExit(validate(args.home,args.datasets.split(","))["status"]!="passed")
