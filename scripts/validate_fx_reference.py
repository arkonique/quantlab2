"""Independent 50-digit Decimal cross-currency accounting evidence.

Synthetic frozen positions only: no network, credentials, account writes or
claims about market liquidity, predictive performance or executable FX prices.
"""
from __future__ import annotations
import argparse
from copy import deepcopy
from datetime import datetime, timezone
from decimal import Decimal, localcontext
import hashlib
import json
import math
from pathlib import Path
import random
import sys
import uuid

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from quantlab import native
from quantlab.store import digest

CURRENCIES=("CAD","USD","EUR","GBP","JPY","CHF","AUD","NZD")
def D(value):return Decimal(str(value))


def consolidation_reference(params):
    """Currency arithmetic independently accumulated before converting totals."""
    with localcontext() as context:
        context.prec=50
        fx={c:D(v) for c,v in params["fx_rates"].items()};denominator=fx[params.get("reporting_currency","CAD")]
        cash=D(0);position_value=D(0);accounts=[];positions=[];exposures={}
        for account in params["accounts"]:
            c=account["currency"];rate=fx[c]/denominator;local_cash=D(account["cash"])
            local_positions=sum((D(p["market_value"]) for p in account["positions"]),D(0))
            accounts.append({"cash_local":local_cash,"positions_local":local_positions,"equity_local":local_cash+local_positions,
                "fx_rate":rate,"cash_base":local_cash*rate,"positions_base":local_positions*rate,"equity_base":(local_cash+local_positions)*rate})
            cash+=local_cash*rate;position_value+=local_positions*rate
            for position in account["positions"]:
                positions.append({"market_value_local":D(position["market_value"]),"market_value_base":D(position["market_value"])*rate})
            e=exposures.setdefault(c,{"cash_local":D(0),"positions_local":D(0)})
            e["cash_local"]+=local_cash;e["positions_local"]+=local_positions
        equity=cash+position_value
        for c,e in exposures.items():
            e["fx_rate"]=fx[c]/denominator;e["equity_local"]=e["cash_local"]+e["positions_local"]
            e["equity_base"]=e["equity_local"]*e["fx_rate"]
            e["weight"]=e["equity_base"]/equity if equity else None
            e["fx_delta_base"]=D(0) if c==params.get("reporting_currency","CAD") else e["equity_base"]
        scenarios=[]
        for scenario in params.get("scenarios",[]):
            # Independent change-in-value equation rather than native stressed
            # endpoint subtraction; both must agree including zero scenarios.
            pnl=sum((e["equity_base"]*D(scenario["shocks"].get(c,0)) for c,e in exposures.items()),D(0))
            scenarios.append({"pnl":pnl,"equity":equity+pnl,"return":pnl/equity if equity else None})
        return {"cash":cash,"position_value":position_value,"equity":equity,
            "accounts":accounts,"positions":positions,"currency_exposures":exposures,"scenarios":scenarios}


def attribution_reference(params):
    """Endpoint values and explicit polynomial terms using decimal arithmetic."""
    with localcontext() as context:
        context.prec=50
        reporting=params.get("reporting_currency","CAD");start={c:D(v) for c,v in params["fx_start"].items()};end={c:D(v) for c,v in params["fx_end"].items()}
        fields=("equity_start","equity_end","total_pnl","asset_pnl","fx_pnl","interaction_pnl")
        totals={name:D(0) for name in fields};positions=[]
        for holding in params["holdings"]:
            c=holding["currency"];q=D(holding["quantity"]);p0=D(holding["price_start"]);p1=D(holding["price_end"])
            f0=start[c]/start[reporting];f1=end[c]/end[reporting]
            v0=q*p0*f0;v1=q*p1*f1
            # Expand local value first, preserving the independent decomposition
            # even for cash, zero initial marks or a complete local loss.
            local_change=q*p1-q*p0
            row={"quantity":q,"price_start":p0,"price_end":p1,"fx_start":f0,"fx_end":f1,
                "value_start":v0,"value_end":v1,"total_pnl":v1-v0,
                "asset_pnl":local_change*f0,"fx_pnl":q*p0*f1-q*p0*f0,
                "interaction_pnl":local_change*f1-local_change*f0}
            positions.append(row)
            totals["equity_start"]+=v0;totals["equity_end"]+=v1
            for name in fields[2:]:totals[name]+=row[name]
        return {**totals,"positions":positions}


def random_case(rng,reporting,case):
    anchors={"CAD":1,"USD":1.4,"EUR":1.5,"GBP":1.8,"JPY":.01,"CHF":1.6,"AUD":.9,"NZD":.8}
    start={c:(1 if c=="CAD" else anchors[c]*rng.uniform(.8,1.2)) for c in CURRENCIES}
    end={c:(1 if c=="CAD" else start[c]*rng.uniform(.75,1.25)) for c in CURRENCIES}
    accounts=[];holdings=[]
    for index,c in enumerate(CURRENCIES):
        cash=round(rng.uniform(0,20000),4);positions=[]
        holdings.append({"id":str(index)+":cash","currency":c,"quantity":cash,"price_start":1,"price_end":1})
        for j in range(4):
            quantity=round(rng.uniform(0,100),5);p0=round(rng.uniform(1,1000),5);p1=round(p0*rng.uniform(.6,1.4),5)
            if case%7==0 and j==0:p1=0
            if case%11==0 and j==1:p0=0
            if case%13==0 and j==2:quantity=0
            positions.append({"instrument_id":"s"+str(j),"market_value":quantity*p0})
            holdings.append({"id":str(index)+":s"+str(j),"currency":c,"quantity":quantity,"price_start":p0,"price_end":p1})
        accounts.append({"id":"a"+str(index),"currency":c,"cash":cash,"positions":positions})
    scenarios=[{"id":"none","shocks":{}},{"id":"joint","shocks":{c:rng.uniform(-.9,3) for c in CURRENCIES if c!=reporting}},
        {"id":"one","shocks":{next(c for c in CURRENCIES if c!=reporting):-.1}}]
    return ({"reporting_currency":reporting,"quote_currency":"CAD","fx_rates":start,"accounts":accounts,"scenarios":scenarios},
        {"reporting_currency":reporting,"quote_currency":"CAD","fx_start":start,"fx_end":end,"holdings":holdings})


def validate(engine=None,output=None):
    executable=Path(engine) if engine else native.engine_path();rng=random.Random(4071291)
    checks=0;failed=[];max_errors={};started=datetime.now(timezone.utc).isoformat()
    def check(label,actual,expected,scale=1):
        nonlocal checks
        checks+=1
        if expected is None:
            if actual is not None:failed.append({"case":label,"actual":actual,"expected":None})
            return
        expected=float(expected);actual=float(actual);error=abs(actual-expected)
        tol=128*sys.float_info.epsilon*max(1,abs(expected),abs(float(scale)))
        max_errors[label]=max(max_errors.get(label,0),error)
        if not math.isfinite(actual) or error>tol:
            failed.append({"case":label,"actual":actual,"expected":expected,"error":error,"tolerance":tol})
    def run(method,params):return native.run(method,params,engine_path=executable)
    for reporting in CURRENCIES:
        for case in range(20):
            cp,ap=random_case(rng,reporting,case)
            expected=consolidation_reference(cp);actual=run("currency_consolidation",cp)
            scale=expected["equity"]
            for name in ("cash","position_value","equity"):check("Decimal consolidation "+name,actual[name],expected[name],scale)
            for category in ("accounts","positions","scenarios"):
                for row,reference in zip(actual[category],expected[category]):
                    for name,value in reference.items():check("Decimal "+category+" "+name,row[name],value,scale if name in {"pnl","equity"} else 1)
            for row in actual["currency_exposures"]:
                for name,value in expected["currency_exposures"][row["currency"]].items():check("Decimal exposure "+name,row[name],value)
            check("consolidation reconciliation",actual["reconciliation"]["residual"],0,scale)
            # Input permutation must not change economic accounting results.
            permutation=deepcopy(cp);permutation["accounts"].reverse()
            for account in permutation["accounts"]:account["positions"].reverse()
            reordered=run("currency_consolidation",permutation)
            for name in ("equity","cash","position_value"):check("account permutation "+name,reordered[name],actual[name],scale)
            # Cross-rate triangle: value_CAD / quote_CAD(reporting) = value_reporting.
            cad=run("currency_consolidation",{**cp,"reporting_currency":"CAD","scenarios":[]})
            check("reporting triangle",actual["equity"],D(cad["equity"])/D(cp["fx_rates"][reporting]),scale)
            attributed=run("fx_attribution",ap);reference=attribution_reference(ap)
            attribution_scale=max(reference["equity_start"],reference["equity_end"])
            for name in ("equity_start","equity_end","total_pnl","asset_pnl","fx_pnl","interaction_pnl"):
                check("Decimal attribution "+name,attributed[name],reference[name],attribution_scale)
            for row,ref in zip(attributed["positions"],reference["positions"]):
                value_scale=max(ref["value_start"],ref["value_end"])
                for name,value in ref.items():check("Decimal holding "+name,row[name],value,value_scale if name.endswith("pnl") else 1)
            check("fixed-holdings P&L identity",attributed["total_pnl"],D(attributed["equity_end"])-D(attributed["equity_start"]),attribution_scale)
            check("attribution polynomial identity",attributed["total_pnl"],sum(D(attributed[name]) for name in ("asset_pnl","fx_pnl","interaction_pnl")),attribution_scale)
            ap["holdings"].reverse();reordered=run("fx_attribution",ap)
            for name in ("equity_start","equity_end","total_pnl","asset_pnl","fx_pnl","interaction_pnl"):
                check("holding permutation "+name,reordered[name],attributed[name],attribution_scale)
    # Single-currency invariance, cash-only and zero equity are defined, rather
    # than excluded from the random reference distribution.
    for reporting in CURRENCIES:
        fx={"CAD":1,reporting:1 if reporting=="CAD" else 1.234}
        cp={"reporting_currency":reporting,"quote_currency":"CAD","fx_rates":fx,
            "accounts":[{"id":"cash","currency":reporting,"cash":100,"positions":[]}],"scenarios":[{"id":"zero","shocks":{}}]}
        actual=run("currency_consolidation",cp);check("single currency equity",actual["equity"],100)
        check("single currency delta",actual["currency_exposures"][0]["fx_delta_base"],0)
        cp["accounts"][0]["cash"]=0;actual=run("currency_consolidation",cp)
        check("zero exposure weight",actual["currency_exposures"][0]["weight"],None)
        check("zero scenario return",actual["scenarios"][0]["return"],None)
        ap={"reporting_currency":reporting,"quote_currency":"CAD","fx_start":fx,"fx_end":fx,
            "holdings":[{"id":"cash","currency":reporting,"quantity":100,"price_start":1,"price_end":1}]}
        actual=run("fx_attribution",ap)
        for name in ("total_pnl","asset_pnl","fx_pnl","interaction_pnl"):check("unchanged reporting cash "+name,actual[name],0)
    report={"kind":"independent-fx-accounting-reference","status":"passed" if not failed else "failed",
        "started_at":started,"finished_at":datetime.now(timezone.utc).isoformat(),"checks":checks,"failed":len(failed),
        "engine_sha256":hashlib.sha256(executable.read_bytes()).hexdigest(),"validator_sha256":hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "reference_decimal_precision":50,"seed":4071291,"randomized_cases":160,"reporting_currencies":list(CURRENCIES),
        "max_absolute_errors":max_errors,"failures":failed[:100],
        "scope":["Synthetic marked account conversion, reporting-rate triangles, explicit FX shocks, zero/cash and input permutation identities.",
            "Frozen-quantity endpoint P&L independently decomposed into local asset, FX and interaction terms with 50-digit Decimal arithmetic.",
            "No source availability, executable pricing, currency derivatives, hedge performance or live trading claim."]}
    report["receipt_hash"]=digest(report)
    destination=Path(output) if output else ROOT/".quantlab/evidence"/(datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")+"-fx-reference-"+uuid.uuid4().hex[:8])/"fx-reference.json"
    destination.parent.mkdir(parents=True,exist_ok=True)
    with destination.open("x",encoding="utf-8") as stream:stream.write(json.dumps(report,indent=2,allow_nan=False)+"\n")
    print(json.dumps({"status":report["status"],"checks":checks,"failed":len(failed),"report":str(destination)}),flush=True)
    return report


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument("--engine");parser.add_argument("--output");args=parser.parse_args()
    raise SystemExit(validate(args.engine,args.output)["status"]!="passed")
