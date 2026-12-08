"""Synthetic independent Decimal accounting/unitization and rebalance evidence.

No network, credentials, broker orders or performance claims. Each finite case
is checked against a separate high-precision cash/share arithmetic ledger.
"""
from __future__ import annotations
import argparse
from datetime import datetime,timezone
from decimal import Decimal,localcontext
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


def D(value):return Decimal(str(value))


def reference(params):
    """Independent accounting with 50-digit decimal currency/unit quantities."""
    with localcontext() as ctx:
        ctx.prec=50
        cash=D(params["initial_cash"]);initial=cash;units=cash;unit=D(1);peak=D(1);dd=D(0)
        quantities={};costs={};marks={};realized=D(0);income=D(0);fees=D(0);flows=D(0);history=[]
        def equity():return cash+sum((q*marks[name] for name,q in quantities.items()),D(0))
        def checkpoint():
            nonlocal unit,peak,dd
            if units:unit=equity()/units
            peak=max(peak,unit)
            dd=max(dd,D(1)-unit/peak)
            history.append((cash,equity(),units,unit,D(1)-unit/peak))
        checkpoint()
        for event in params["events"]:
            kind=event["type"]
            if kind=="mark":marks={name:D(price) for name,price in event["prices"].items()}
            elif kind=="fill":
                name=event["symbol"];q=D(event["quantity"]);price=D(event["price"]);fee=D(event.get("fee",0))
                old=quantities.get(name,D(0));basis=costs.get(name,D(0))
                if q<0:
                    removed=-q*basis/old;realized+=-q*price-removed;basis-=removed
                else:basis+=q*price
                quantities[name]=old+q;costs[name]=basis;cash-=q*price+fee;fees+=fee
                if not quantities[name]:costs[name]=D(0)
                marks.setdefault(name,price)
            elif kind=="external_flow":
                amount=D(event["amount"])
                if units:unit=equity()/units
                units+=amount/unit;cash+=amount;flows+=amount
            elif kind=="dividend":
                amount=D(event["amount"]);cash+=amount;income+=amount
            elif kind=="fee":
                amount=D(event["amount"]);cash-=amount;fees+=amount
            elif kind=="interest":
                amount=D(event["amount"]);cash+=amount;income+=amount
            elif kind=="split":
                name=event["symbol"];ratio=D(event["ratio"]);quantities[name]*=ratio;marks[name]/=ratio
            else:raise ValueError(kind)
            if kind!="mark" or event.get("record_history",True):checkpoint()
        marks={name:D(price) for name,price in params["marks"].items()};checkpoint()
        unrealized=sum((q*marks[name]-costs[name] for name,q in quantities.items()),D(0))
        return {"cash":cash,"equity":equity(),"realized_pnl":realized,"unrealized_pnl":unrealized,
            "income":income,"fees":fees,"external_flows":flows,"net_pnl":equity()-initial-flows,
            "units":units,"unit_nav":unit,"time_weighted_return":unit-1,"max_drawdown":dd,
            "positions":{name:{"quantity":q,"cost_basis":costs[name],"average_cost":costs[name]/q,
                "market_value":q*marks[name],"unrealized_pnl":q*marks[name]-costs[name]} for name,q in quantities.items() if q},
            "history":history}


def random_ledger(rng,case):
    names=["asset_A","asset_B","asset_C"]
    initial=100000;cash=D(initial);q={name:D(0) for name in names};prices={name:D(100+50*i) for i,name in enumerate(names)};events=[]
    def event(row):
        nonlocal cash
        kind=row["type"]
        if kind=="fill":
            quantity=D(row["quantity"]);q[row["symbol"]]+=quantity;cash-=quantity*D(row["price"])+D(row["fee"])
        elif kind in {"external_flow","interest","dividend"}:cash+=D(row["amount"])
        elif kind=="fee":cash-=D(row["amount"])
        elif kind=="split":q[row["symbol"]]*=D(row["ratio"]);prices[row["symbol"]]/=D(row["ratio"])
        events.append(row)
    for i in range(60):
        for name in names:prices[name]*=D(rng.randint(970,1030))/1000
        prices={name:D(float(value)) for name,value in prices.items()}
        events.append({"type":"mark","prices":{name:float(value) for name,value in prices.items()},"record_history":False})
        name=names[rng.randrange(len(names))];kind=(i+case)%10
        if kind in {0,1,2,3,4}:
            quantity=D(rng.randint(1,10))/2
            if kind==4 and q[name]:quantity=-min(quantity,q[name])
            fee=D(rng.randint(0,20))/10
            if cash-quantity*prices[name]-fee<0:continue
            event({"type":"fill","symbol":name,"quantity":float(quantity),"price":float(prices[name]),"fee":float(fee)})
        elif kind==5:event({"type":"external_flow","amount":float(D(rng.randint(-200,500))) or 1.})
        elif kind==6 and q[name]:event({"type":"split","symbol":name,"ratio":2 if i%2 else .5})
        elif kind==7 and q[name]:event({"type":"dividend","symbol":name,"amount":float(q[name]*D(".15"))})
        elif kind==8:event({"type":"fee","amount":float(D(rng.randint(1,20))/10)})
        else:event({"type":"interest","amount":float(D(rng.randint(-10,25))/10)})
    return {"base_currency":("CAD","USD","EUR","GBP","JPY","CHF","AUD","NZD")[case%8],
        "initial_cash":initial,"events":events,"marks":{name:float(value) for name,value in prices.items()}}


def validate(engine=None,output=None):
    executable=Path(engine) if engine else native.engine_path()
    checks=0;failed=[];max_errors={};rng=random.Random(9182704);started=datetime.now(timezone.utc).isoformat()
    def check(label,actual,expected,tol):
        nonlocal checks
        checks+=1;error=abs(float(actual)-float(expected));max_errors[label]=max(max_errors.get(label,0),error)
        if not math.isfinite(float(actual)) or error>tol:failed.append({"case":label,"actual":float(actual),"expected":float(expected),"error":error,"tolerance":tol})
    def run(method,params):return native.run(method,params,engine_path=executable)
    for case in range(150):
        params=random_ledger(rng,case);expected=reference(params);actual=run("paper_portfolio",params)
        for name in ("cash","equity","realized_pnl","unrealized_pnl","income","fees","external_flows","net_pnl"):
            check("Decimal accounting "+name,actual[name],expected[name],3e-7)
        for name in ("units","unit_nav","time_weighted_return","max_drawdown"):
            check("Decimal unitization "+name,actual[name],expected[name],2e-7 if name=="units" else 2e-11)
        positions={row["symbol"]:row for row in actual["positions"]}
        if set(positions)!=set(expected["positions"]):raise RuntimeError("Native open instrument identities disagree with reference")
        for name,position in expected["positions"].items():
            for field,value in position.items():check("Decimal position "+field,positions[name][field],value,3e-7)
        history=actual["unit_nav_history"]
        check("unit checkpoint count",len(history),len(expected["history"]),0)
        for row,ref in zip(history,expected["history"]):
            for field,value in zip(("cash","equity","units","unit_nav","drawdown"),ref):
                check("Decimal checkpoint "+field,row[field],value,3e-7 if field in {"cash","equity","units"} else 2e-11)
        check("P&L attribution residual",actual["reconciliation"]["residual"],0,3e-7)
    # Reference post-cost NAV comes from an independently solved monotone scalar
    # equation. This uses no native proposal internals or source-node selection.
    for case in range(200):
        cash=float(rng.randint(1000,20000));held={"A":float(rng.randint(0,50)),"B":float(rng.randint(0,50))}
        prices={"A":float(rng.randint(20,500)),"B":float(rng.randint(20,500))};weights={"A":rng.uniform(0,.6),"B":rng.uniform(0,.35)}
        c=rng.uniform(0,25)/10000;s=rng.uniform(0,50)/10000;initial=cash+sum(held[k]*prices[k] for k in held)
        def residual(eq):
            cost=sum(abs(weights[k]*eq-held[k]*prices[k])*(s+c*(1+(1 if weights[k]*eq>=held[k]*prices[k] else -1)*s)) for k in held)
            return eq+cost-initial
        lo,hi=0.,initial
        for _ in range(100):
            mid=(lo+hi)/2
            if residual(mid)>0:hi=mid
            else:lo=mid
        expected=(lo+hi)/2
        actual=run("paper_rebalance",{"cash":cash,"positions":held,"prices":prices,"target_weights":weights,"commission_bps":c*10000,"slippage_bps":s*10000})
        check("independent post-cost target equity",actual["equity_after"],expected,2e-7)
        check("post-cost cash feasibility",max(0,-actual["cash_after"]),0,1e-9)
        check("post-cost value conservation",actual["equity_after"]+actual["total_cost"],initial,2e-7)
        for name,w in weights.items():check("fractional target weight",actual["realized_weights"][name],w,2e-11)
        # Replay the proposed native fills through the distinct accounting method.
        events=[{"type":"mark","prices":prices}]
        initial_deposit=initial
        for name,q in held.items():
            if q:events.append({"type":"fill","symbol":name,"quantity":q,"price":prices[name]})
        events+=actual["events"]
        state=run("paper_portfolio",{"initial_cash":initial_deposit,"events":events,"marks":prices})
        check("proposal/accounting equity identity",state["equity"],actual["equity_after"],2e-7)
        check("proposal/accounting cash identity",state["cash"],actual["cash_after"],2e-7)
    report={"kind":"independent-paper-accounting-reference","status":"passed" if not failed else "failed",
        "started_at":started,"finished_at":datetime.now(timezone.utc).isoformat(),"checks":checks,"failed":len(failed),
        "engine_sha256":hashlib.sha256(executable.read_bytes()).hexdigest(),"validator_sha256":hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "ledger_cases":150,"rebalance_cases":200,"reference_decimal_precision":50,"seed":9182704,"max_absolute_errors":max_errors,"failures":failed[:100],
        "scope":["Synthetic finite cash/share accounting, average cost, explicit income/fees/splits, and marked cashflow-neutral unitization.",
            "Randomized proportional-cost rebalances compare a separate scalar root and ledger replay; fixed-fee/lot boundaries have focused regression cases.",
            "No model performance, source liquidity, tax, broker execution or unobserved intraperiod extrema claim."]}
    report["receipt_hash"]=digest(report)
    destination=Path(output) if output else ROOT/".quantlab/evidence"/(datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")+"-paper-reference-"+uuid.uuid4().hex[:8])/"paper-reference.json"
    destination.parent.mkdir(parents=True,exist_ok=True)
    with destination.open("x",encoding="utf-8") as stream:stream.write(json.dumps(report,indent=2,allow_nan=False)+"\n")
    print(json.dumps({"status":report["status"],"checks":checks,"failed":len(failed),"report":str(destination)}),flush=True)
    return report


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument("--engine");parser.add_argument("--output");args=parser.parse_args()
    raise SystemExit(validate(args.engine,args.output)["status"]!="passed")
