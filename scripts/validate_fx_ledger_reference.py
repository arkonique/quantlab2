"""Independent Decimal cash/share and FX wealth-bridge reference.

Synthetic inputs only. It does not fetch data or mutate account state. Accounting
and currency calculations here do not call the native paper or FX implementations.
"""
from __future__ import annotations
import argparse
from copy import deepcopy
from datetime import datetime, timezone
from decimal import Decimal, localcontext
import hashlib
import json
from pathlib import Path
import random
import sys
import uuid

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from quantlab import native
from quantlab.store import digest

CURRENCIES=("CAD","USD","EUR","GBP","JPY","CHF","AUD","NZD")
ANCHORS={"CAD":1,"USD":1.4,"EUR":1.5,"GBP":1.8,"JPY":.01,"CHF":1.6,"AUD":.9,"NZD":.8}
FIELDS=("equity_start","equity_end","gross_value_change","net_external_flows","total_pnl","local_pnl","fx_pnl","interaction_pnl",
        "price_pnl","execution_pnl","fee_pnl","dividend_pnl","interest_pnl","split_roundoff_pnl","flow_roundoff_pnl")
CATEGORIES=FIELDS[8:]

def D(value):return Decimal(str(value))
def zeros():return {name:D(0) for name in FIELDS}

def bridge_reference(params):
    """Replay inventory/cash independently, then expand the FX product identity."""
    with localcontext() as context:
        context.prec=50
        reporting=params.get("reporting_currency","CAD");result=zeros();account_rows=[];all_events=[];all_stages=[];groups={}
        for account in params["accounts"]:
            currency=account["currency"];cash=D(account["start"]["initial_cash"]);holdings={};prices={}
            def equity():return cash+sum((q*prices[symbol] for symbol,q in holdings.items()),D(0))
            def apply(event):
                nonlocal cash,prices
                kind=event["type"]
                if kind=="mark":prices={symbol:D(price) for symbol,price in event["prices"].items()}
                elif kind=="external_flow":cash+=D(event["amount"])
                elif kind=="fill":
                    symbol=event["symbol"];quantity=D(event["quantity"]);price=D(event["price"])
                    cash-=quantity*price+D(event.get("fee",0));holdings[symbol]=holdings.get(symbol,D(0))+quantity
                    prices.setdefault(symbol,price)
                elif kind in {"dividend","interest"}:cash+=D(event["amount"])
                elif kind=="fee":cash-=D(event["amount"])
                elif kind=="split":
                    symbol=event["symbol"];ratio=D(event["ratio"]);holdings[symbol]*=ratio;prices[symbol]/=ratio
                else:raise ValueError("Unsupported independent reference event")
            for event in account["start"]["events"]:apply(event)
            prices={symbol:D(price) for symbol,price in account["start"]["marks"].items()}
            fx=D(account["start_fx"][currency])/D(account["start_fx"][reporting]);initial=equity();totals=zeros();totals["equity_start"]=initial*fx;events=[];stages=[]
            original_index=len(account["start"]["events"])
            for stage_index,stage in enumerate(account["stages"]):
                next_fx=D(stage["fx_rates"][currency])/D(stage["fx_rates"][reporting]);stage_result=zeros();stage_result["equity_start"]=equity()*fx
                for event_index,event in enumerate([*stage["events"],{"type":"mark","prices":stage["marks"]}]):
                    boundary=event_index==len(stage["events"]);kind="boundary_mark" if boundary else event["type"]
                    before=equity();before_base=before*fx;apply(event);after=equity();flow=D(event["amount"]) if kind=="external_flow" else D(0)
                    local_change=after-before-flow;row=zeros();row["equity_start"]=before_base;row["equity_end"]=after*next_fx
                    row["gross_value_change"]=row["equity_end"]-row["equity_start"];row["net_external_flows"]=flow*next_fx
                    row["local_pnl"]=local_change*fx;row["fx_pnl"]=before*next_fx-before*fx
                    row["interaction_pnl"]=local_change*next_fx-local_change*fx;row["total_pnl"]=row["gross_value_change"]-row["net_external_flows"]
                    if kind=="fill":
                        fee=D(event.get("fee",0));row["execution_pnl"]=(local_change+fee)*fx;row["fee_pnl"]=-fee*fx
                    elif kind=="fee":row["fee_pnl"]=row["local_pnl"]
                    elif kind=="dividend":row["dividend_pnl"]=row["local_pnl"]
                    elif kind=="interest":row["interest_pnl"]=row["local_pnl"]
                    elif kind=="split":row["split_roundoff_pnl"]=row["local_pnl"]
                    elif kind=="external_flow":row["flow_roundoff_pnl"]=row["local_pnl"]
                    else:row["price_pnl"]=row["local_pnl"]
                    row.update(account_id=account["id"],stage_id=stage["id"],stage_index=stage_index,stage_event_index=None if boundary else event_index,
                               original_event_index=None if boundary else original_index,type=kind,boundary_mark=boundary,equity_before_local=before,equity_after_local=after,
                               external_flow_local=flow,local_effect_local=local_change,fx_start=fx,fx_end=next_fx)
                    if not boundary:original_index+=1
                    events.append(row);all_events.append(row);group=groups.setdefault(kind,zeros())
                    for name in FIELDS[2:]:stage_result[name]+=row[name];totals[name]+=row[name];group[name]+=row[name]
                    fx=next_fx
                stage_result["equity_end"]=equity()*fx;stage_result.update(id=stage["id"],account_id=account["id"],stage_index=stage_index)
                stages.append(stage_result);all_stages.append(stage_result)
            totals["equity_end"]=equity()*fx;totals.update(id=account["id"],currency=currency,equity_start_local=initial,equity_end_local=equity(),events=events,stages=stages)
            account_rows.append(totals)
            for name in FIELDS:result[name]+=totals[name]
        return {**result,"accounts":account_rows,"events":all_events,"stages":all_stages,"components_by_event_type":groups}

def sample_case(reporting="CAD"):
    rates=dict(ANCHORS)
    return {"reporting_currency":reporting,"quote_currency":"CAD","accounts":[{"id":"usd","currency":"USD",
        "start":{"initial_cash":10000,"events":[{"type":"mark","prices":{"A":100}},{"type":"fill","symbol":"A","quantity":20,"price":100,"fee":2}],"marks":{"A":100}},
        "start_fx":rates,"stages":[
            {"id":"first","fx_rates":{**rates,"USD":1.5},"events":[{"type":"mark","prices":{"A":110},"record_history":False},
                {"type":"fill","symbol":"A","quantity":10,"price":111,"fee":1.11},{"type":"dividend","symbol":"A","amount":10},
                {"type":"fee","amount":3},{"type":"interest","amount":2},{"type":"external_flow","amount":1000},{"type":"split","symbol":"A","ratio":2}],"marks":{"A":55}},
            {"id":"second","fx_rates":{**rates,"USD":1.45},"events":[{"type":"mark","prices":{"A":56}},
                {"type":"fill","symbol":"A","quantity":-10,"price":55.5,"fee":.56},{"type":"external_flow","amount":-300}],"marks":{"A":57}}
        ]}]}

def random_case(rng,reporting,index):
    accounts=[]
    for account_index,currency in enumerate(CURRENCIES):
        initial=round(rng.uniform(10000,50000),4);a=round(rng.uniform(20,150),4);b=round(rng.uniform(20,150),4)
        rates={c:1 if c=="CAD" else round(anchor*rng.uniform(.8,1.2),8) for c,anchor in ANCHORS.items()}
        prefix=[{"type":"mark","prices":{"A":a,"B":b}},{"type":"fill","symbol":"A","quantity":10,"price":a,"fee":1.25},
                {"type":"fill","symbol":"B","quantity":8,"price":b,"fee":1.5}]
        current_a=a;current_b=b;stages=[]
        for stage_index in range(3):
            current_a=round(current_a*rng.uniform(.9,1.1),6);current_b=round(current_b*rng.uniform(.9,1.1),6)
            stage_rates={c:1 if c=="CAD" else round(rates[c]*rng.uniform(.9,1.1),8) for c in CURRENCIES}
            events=[{"type":"mark","prices":{"A":current_a,"B":current_b},"record_history":False},
                    {"type":"external_flow","amount":round(rng.uniform(20,500),4)*(1 if stage_index%2==0 else -1)},
                    {"type":"fill","symbol":"A","quantity":2 if stage_index%2==0 else -1,"price":round(current_a*(1.001 if stage_index%2==0 else .999),6),"fee":.75},
                    {"type":"dividend","symbol":"B","amount":round(rng.uniform(1,10),4)},
                    {"type":"interest","amount":round(rng.uniform(-2,3),4)},{"type":"fee","amount":round(rng.uniform(0,5),4)}]
            if stage_index==1:events.append({"type":"split","symbol":"A","ratio":2});current_a/=2
            final_a=round(current_a*rng.uniform(.99,1.01),6);final_b=round(current_b*rng.uniform(.99,1.01),6)
            stages.append({"id":f"s-{index}-{stage_index}","events":events,"marks":{"A":final_a,"B":final_b},"fx_rates":stage_rates})
            current_a,current_b=final_a,final_b;rates=stage_rates
        accounts.append({"id":f"account-{account_index}","currency":currency,"start":{"initial_cash":initial,"events":prefix,"marks":{"A":a,"B":b}},
                         "start_fx":{c:1 if c=="CAD" else round(ANCHORS[c]*rng.uniform(.8,1.2),8) for c in CURRENCIES},"stages":stages})
    return {"reporting_currency":reporting,"quote_currency":"CAD","accounts":accounts}

def main(argv=None):
    parser=argparse.ArgumentParser();parser.add_argument("--output",type=Path);parser.add_argument("--cases",type=int,default=40);args=parser.parse_args(argv)
    if not 1<=args.cases<=1000:parser.error("--cases must lie in [1,1000]")
    identifier=datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")+"-fx-ledger-reference-"+uuid.uuid4().hex[:8]
    output=args.output or ROOT/".quantlab/evidence"/identifier/"fx-ledger-reference.json";output.parent.mkdir(parents=True,exist_ok=True)
    checks=0;failures=[];max_error=0.;rng=random.Random(903114)
    def close(actual,expected,label):
        nonlocal checks,max_error
        checks+=1;error=abs(float(D(actual)-expected));max_error=max(max_error,error);tolerance=2e-7+2e-11*abs(float(expected))
        if error>tolerance:failures.append({"case":label,"absolute_error":error,"absolute_tolerance":tolerance})
    def compare(params,label):
        actual=native.run("fx_ledger_attribution",params);expected=bridge_reference(params)
        for name in FIELDS:close(actual[name],expected[name],label+":"+name)
        for scope in ("accounts","stages","events"):
            if len(actual[scope])!=len(expected[scope]):raise AssertionError("Reference length differs: "+scope)
            for index,(a,b) in enumerate(zip(actual[scope],expected[scope])):
                for name in FIELDS:close(a[name],b[name],f"{label}:{scope}:{index}:{name}")
                if scope=="events":
                    for name in ("equity_before_local","equity_after_local","external_flow_local","local_effect_local","fx_start","fx_end"):
                        close(a[name],b[name],f"{label}:event:{index}:{name}")
        for group in actual["components_by_event_type"]:
            for name in FIELDS[2:]:close(group[name],expected["components_by_event_type"][group["type"]][name],label+":type:"+group["type"]+":"+name)
        return actual
    for reporting in CURRENCIES:compare(sample_case(reporting),"all-events-"+reporting)
    for index in range(args.cases):
        params=random_case(rng,CURRENCIES[index%8],index);first=compare(params,"random-"+str(index))
        if index%5==0:
            shuffled=deepcopy(params);rng.shuffle(shuffled["accounts"]);second=compare(shuffled,"permutation-"+str(index))
            for name in FIELDS:close(second[name],D(first[name]),"permutation-invariance:"+name)
    for initial,flows in ((0,[100,-100,50]),(100,[-100,100]),(0,[])):
        account={"id":"zero","currency":"USD","start":{"initial_cash":initial,"events":[],"marks":{}},"start_fx":{"CAD":1,"USD":1.4},"stages":[]}
        for index,flow in enumerate(flows):account["stages"].append({"id":str(index),"events":[{"type":"external_flow","amount":flow}],"marks":{},"fx_rates":{"CAD":1,"USD":round(1.4+.1*index,2)}})
        compare({"accounts":[account]},"zero-and-reseed-"+str(initial)+"-"+str(len(flows)))
    # Splitting an event group at the same FX and unchanged boundary marks is an
    # additive regrouping. Use a cash-only case to isolate that invariant.
    cash={"accounts":[{"id":"cash","currency":"USD","start":{"initial_cash":1000,"events":[],"marks":{}},"start_fx":{"CAD":1,"USD":1.4},
        "stages":[{"id":"all","events":[{"type":"external_flow","amount":100},{"type":"fee","amount":2}],"marks":{},"fx_rates":{"CAD":1,"USD":1.5}}]}]}
    original=compare(cash,"stage-whole");grouped=deepcopy(cash);grouped["accounts"][0]["stages"]=[
        {"id":"flow","events":[{"type":"external_flow","amount":100}],"marks":{},"fx_rates":{"CAD":1,"USD":1.5}},
        {"id":"fee","events":[{"type":"fee","amount":2}],"marks":{},"fx_rates":{"CAD":1,"USD":1.5}}]
    regrouped=compare(grouped,"stage-split")
    for name in FIELDS:close(regrouped[name],D(original[name]),"stage-regrouping:"+name)
    report={"kind":"independent-decimal-cash-share-and-fx-ledger-reference","checked_at":datetime.now(timezone.utc).isoformat(),"status":"passed" if not failures else "failed",
        "checks":checks,"failed":len(failures),"max_absolute_error":max_error,"decimal_precision":50,"random_cases":args.cases,"reporting_currencies":list(CURRENCIES),
        "engine_sha256":hashlib.sha256(native.engine_path().read_bytes()).hexdigest(),"validator_sha256":hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "reference_scope":"Independent Decimal inventory/cash replay, local event categories, cross-rate conversion and event/stage/account wealth identities; synthetic data, no investment-performance claim.","failures":failures[:20]}
    report["receipt_hash"]=digest(report);output.write_text(json.dumps(report,indent=2)+"\n",encoding="utf-8")
    print(json.dumps({"status":report["status"],"checks":checks,"failed":len(failures),"output":str(output),"engine_sha256":report["engine_sha256"]}))
    return 0 if not failures else 1

if __name__=="__main__":raise SystemExit(main())
