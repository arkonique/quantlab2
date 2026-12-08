"""Independent optimization and 50-digit cash replay for finite planning cases.

Uses optional SciPy only as a validation oracle, never as a shipping numerical
fallback. No providers, credentials, Store mutations or paper trades are used.
"""
from __future__ import annotations
import argparse
from datetime import datetime,timezone
from decimal import Decimal,localcontext
import hashlib
import itertools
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


def normalized(params):
    ids=params["asset_ids"];equity=params["cash"]+sum(params["positions"].get(k,0)*params["prices"][k] for k in ids)
    h=[params["positions"].get(k,0)*params["prices"][k]/equity for k in ids]
    c=params.get("commission_bps",0)/10000;s=params.get("slippage_bps",0)/10000
    return equity,h,params["cash"]/equity,s+c*(1+s),s+c*(1-s)


def qp_reference(params):
    """Independent full-variable smooth QP solved by SLSQP, not ADMM."""
    import numpy as np
    from scipy.optimize import Bounds,LinearConstraint,minimize
    equity,initial_h,initial_cash,kbuy,ksell=normalized(params)
    periods=params["periods"];n=len(initial_h);horizon=len(periods);nh=n*horizon;size=3*nh+horizon
    # Ordering differs from native: all holdings, all cash, all buys, all sells.
    h=lambda t,i:t*n+i
    cash=lambda t:nh+t
    buy=lambda t,i:nh+horizon+t*n+i
    sell=lambda t,i:2*nh+horizon+t*n+i
    q=np.zeros(size);matrix=np.zeros((size,size));lower=np.zeros(size);upper=np.full(size,np.inf)
    rows=[];lo=[];hi=[];risk=params.get("risk_aversion",3)
    def add(row,a,b):rows.append(row);lo.append(a);hi.append(b)
    initial=np.zeros(size);held=np.array(initial_h);cash_value=initial_cash
    for t,period in enumerate(periods):
        mean=np.array(period["expected_returns"]);cov=np.array(period["covariance"])
        matrix[t*n:(t+1)*n,t*n:(t+1)*n]=risk*cov
        lower[t*n:(t+1)*n]=period.get("lower_bounds",[0]*n)
        upper[t*n:(t+1)*n]=period.get("upper_bounds",[1]*n)
        lower[cash(t)]=period.get("cash_floor",0)/equity
        if t:
            held=held*(1+np.array(periods[t-1]["expected_returns"]))
            cash_value*=1+periods[t-1].get("cash_return",0)
        cash_value+=period.get("cash_flow",0)/equity
        initial[t*n:(t+1)*n]=held;initial[cash(t)]=cash_value
        for i in range(n):
            row=np.zeros(size);row[h(t,i)]=1;row[buy(t,i)]=-1;row[sell(t,i)]=1
            if t:row[h(t-1,i)]=-(1+periods[t-1]["expected_returns"][i]);rhs=0
            else:rhs=initial_h[i]
            add(row,rhs,rhs)
        row=np.zeros(size);row[cash(t)]=1
        for i in range(n):row[buy(t,i)]=1+kbuy;row[sell(t,i)]=-(1-ksell)
        if t:
            row[cash(t-1)]=-(1+periods[t-1].get("cash_return",0));rhs=period.get("cash_flow",0)/equity
            available=np.zeros(size);available[cash(t-1)]=1+periods[t-1].get("cash_return",0)
            add(available,-period.get("cash_flow",0)/equity,np.inf)
        else:rhs=initial_cash
        add(row,rhs,rhs)
        row=np.zeros(size)
        for i in range(n):row[buy(t,i)]=row[sell(t,i)]=1
        add(row,-np.inf,period.get("turnover_limit",2))
        for j,exposure in enumerate(period.get("linear_matrix",[])):
            row=np.zeros(size);row[t*n:(t+1)*n]=exposure
            lows=period.get("linear_lower",[None]*len(period["linear_matrix"]));highs=period.get("linear_upper",[None]*len(period["linear_matrix"]))
            add(row,-np.inf if lows[j] is None else lows[j],np.inf if highs[j] is None else highs[j])
    for i in range(n):q[h(horizon-1,i)]=-(1+periods[-1]["expected_returns"][i])
    q[cash(horizon-1)]=-(1+periods[-1].get("cash_return",0))
    rows=np.array(rows);lo=np.array(lo);hi=np.array(hi);equality=lo==hi
    constraints=[LinearConstraint(rows[equality],lo[equality],hi[equality]),LinearConstraint(rows[~equality],lo[~equality],hi[~equality])]
    reference=minimize(lambda x:.5*x@matrix@x+q@x,initial,jac=lambda x:matrix@x+q,
        bounds=Bounds(lower,upper),constraints=constraints,method="SLSQP",options={"ftol":1e-13,"maxiter":3000})
    if not reference.success:raise RuntimeError("Independent SLSQP reference failed: "+reference.message)
    violation=max(float(np.max(np.maximum(lo-rows@reference.x,0))),float(np.max(np.maximum(rows@reference.x-hi,0))))
    if violation>1e-7:raise RuntimeError("Independent QP reference is infeasible")
    return {"objective":reference.fun,"holdings":reference.x[:nh].reshape(horizon,n),"constraint_violation":violation}


def sign_branch_reference(params):
    """Enumerate tiny trade-sign regions using holdings alone and actual costs.

    Cash and buys/sells are eliminated. Each sign region has affine cash/turnover
    and a convex quadratic objective, solved separately without native matrices.
    """
    import numpy as np
    from scipy.optimize import Bounds,LinearConstraint,minimize
    equity,initial_h,initial_cash,kbuy,ksell=normalized(params);periods=params["periods"]
    n=len(initial_h);horizon=len(periods);size=n*horizon
    if size>6:raise ValueError("Sign enumeration is restricted to six decisions")
    risk=params.get("risk_aversion",3);p=np.zeros((size,size));bounds_lo=[];bounds_hi=[]
    for t,period in enumerate(periods):
        p[t*n:(t+1)*n,t*n:(t+1)*n]=risk*np.asarray(period["covariance"])
        bounds_lo.extend(period.get("lower_bounds",[0]*n));bounds_hi.extend(period.get("upper_bounds",[1]*n))
    best=None;solved=0
    for signs in itertools.product((-1,1),repeat=size):
        signs=np.array(signs).reshape(horizon,n)
        def trajectory(x):
            holdings=np.asarray(x).reshape(horizon,n);cash=initial_cash;prior=np.array(initial_h);slacks=[]
            for t,period in enumerate(periods):
                if t:cash*=1+periods[t-1].get("cash_return",0);prior=holdings[t-1]*(1+np.array(periods[t-1]["expected_returns"]))
                cash+=period.get("cash_flow",0)/equity;slacks.append(cash)
                trade=holdings[t]-prior;magnitude=signs[t]*trade
                costs=np.where(signs[t]>0,kbuy,ksell)*magnitude
                cash-=float(trade.sum()+costs.sum());slacks.append(cash-period.get("cash_floor",0)/equity)
                slacks.append(period.get("turnover_limit",2)-float(magnitude.sum()));slacks.extend(magnitude)
                for j,row in enumerate(period.get("linear_matrix",[])):
                    value=float(np.dot(row,holdings[t]));low=period.get("linear_lower",[None]*len(period["linear_matrix"]))[j];high=period.get("linear_upper",[None]*len(period["linear_matrix"]))[j]
                    if low is not None:slacks.append(value-low)
                    if high is not None:slacks.append(high-value)
            terminal=cash*(1+periods[-1].get("cash_return",0))+float(np.dot(holdings[-1],1+np.array(periods[-1]["expected_returns"])))
            return terminal,np.array(slacks)
        origin=np.zeros(size);v0,g0=trajectory(origin);jac=np.empty((len(g0),size));terminal_gradient=np.empty(size)
        for i in range(size):
            unit=np.zeros(size);unit[i]=1;v,g=trajectory(unit);jac[:,i]=g-g0;terminal_gradient[i]=v-v0
        constraint=LinearConstraint(jac,-g0,np.full(len(g0),np.inf))
        initial=np.tile(initial_h,horizon)
        reference=minimize(lambda x:.5*x@p@x-v0-terminal_gradient@x,initial,jac=lambda x:p@x-terminal_gradient,
            bounds=Bounds(bounds_lo,bounds_hi),constraints=[constraint],method="SLSQP",options={"ftol":1e-13,"maxiter":1000})
        if not reference.success or min(trajectory(reference.x)[1]) < -1e-7:continue
        solved+=1
        if best is None or reference.fun<best["objective"]:best={"objective":reference.fun,"holdings":reference.x.reshape(horizon,n)}
    if best is None:raise RuntimeError("No feasible independent trade-sign branch")
    return {**best,"feasible_sign_regions":solved}


def decimal_replay(params,result):
    with localcontext() as context:
        context.prec=50;D=lambda x:Decimal(str(x));ids=params["asset_ids"]
        cash=D(params["cash"]);holdings={key:D(params["positions"].get(key,0))*D(params["prices"][key]) for key in ids}
        c=D(params.get("commission_bps",0))/10000;s=D(params.get("slippage_bps",0))/10000;checks=[];total_cost=D(0);total_flow=D(0);total_return=D(0)
        for period,row in zip(params["periods"],result["periods"]):
            flow=D(period.get("cash_flow",0));cash+=flow;total_flow+=flow;cost=D(0);turnover=D(0)
            for key in ids:
                after=D(row["holdings"][key]);trade=after-holdings[key];magnitude=abs(trade);turnover+=magnitude
                cost+=magnitude*(s+c*(1+s if trade>=0 else 1-s));cash-=trade;holdings[key]=after
            cash-=cost;total_cost+=cost;checks.extend([("Decimal cash",row["cash_after"],cash),("Decimal cost",row["execution_cost"],cost),("Decimal turnover",row["turnover"],turnover)])
            before=cash+sum(holdings.values(),D(0));cash*=1+D(period.get("cash_return",0))
            for key,mean in zip(ids,period["expected_returns"]):holdings[key]*=1+D(mean)
            equity=cash+sum(holdings.values(),D(0));total_return+=equity-before
            checks.extend([("Decimal end cash",row["expected_end_cash"],cash),("Decimal end equity",row["expected_end_equity"],equity)])
        checks.extend([("Decimal terminal",result["forecast_terminal_equity"],cash+sum(holdings.values(),D(0))),
            ("Decimal total cost",result["forecast_total_cost"],total_cost),("Decimal total flows",result["forecast_total_cash_flows"],total_flow),
            ("Decimal return P&L",result["forecast_return_pnl"],total_return)])
        return checks


def random_case(rng,case,n=3,horizon=3):
    ids=["A"+str(i) for i in range(n)];prices={key:100/(i+1) for i,key in enumerate(ids)}
    positions={key:1000/prices[key] for key in ids};cash=10000-1000*n
    params={"asset_ids":ids,"positions":positions,"prices":prices,"cash":cash,
        "base_currency":("CAD","USD","EUR","GBP","JPY","CHF","AUD","NZD")[case%8],
        "risk_aversion":rng.uniform(1,5),"commission_bps":rng.uniform(1,20),"slippage_bps":rng.uniform(1,30),"tolerance":1e-10,"periods":[]}
    for t in range(horizon):
        raw=[[rng.uniform(-.04,.04) for _ in range(n)] for _ in range(n)]
        cov=[[sum(raw[k][i]*raw[k][j] for k in range(n))+(0.008 if i==j else 0) for j in range(n)] for i in range(n)]
        params["periods"].append({"date":f"2027-{t+1:02d}-01","expected_returns":[rng.uniform(.002,.035) for _ in ids],
            "covariance":cov,"cash_return":rng.uniform(0,.002),"cash_flow":0 if t==0 else (-500 if (case+t)%2 else 700),
            "cash_floor":100,"upper_bounds":[.7]*n,"turnover_limit":.8,
            "linear_matrix":[[1]*n],"linear_lower":[.1],"linear_upper":[.9]})
    params["terminal_date"]=f"2027-{horizon+1:02d}-01";return params


def validate(engine=None,output=None):
    import numpy as np
    import scipy
    executable=Path(engine) if engine else native.engine_path();rng=random.Random(1990781)
    checks=0;failures=[];max_errors={};started=datetime.now(timezone.utc).isoformat();sign_regions=0
    def check(label,actual,expected,tolerance):
        nonlocal checks
        checks+=1;actual=float(actual);expected=float(expected);error=abs(actual-expected);max_errors[label]=max(max_errors.get(label,0),error)
        if not math.isfinite(actual) or error>tolerance:failures.append({"case":label,"actual":actual,"expected":expected,"error":error,"tolerance":tolerance})
    def run(params):
        result=native.run("multi_period_portfolio",params,engine_path=executable)
        if not result["accepted"]:raise RuntimeError("Synthetic native reference case rejected: "+json.dumps(result))
        return result
    for case in range(40):
        params=random_case(rng,case);actual=run(params);reference=qp_reference(params);equity=actual["initial_equity"]
        check("SLSQP objective",actual["objective"],reference["objective"],2e-8)
        for t,row in enumerate(actual["periods"]):
            for i,key in enumerate(params["asset_ids"]):check("SLSQP holding",row["holdings"][key]/equity,reference["holdings"][t,i],3e-5)
        for label,value,expected in decimal_replay(params,actual):check(label,value,expected,512*sys.float_info.epsilon*equity)
        check("cost epigraph tightness",actual["normalized_cost_slack"],0,1e-8)
        check("canonical primal",actual["reconciliation"]["canonical_primal_residual"],0,1e-8)
        check("canonical stationarity",actual["reconciliation"]["canonical_stationarity_residual"],0,1e-8)
        check("wealth reconciliation",actual["reconciliation"]["residual"],0,512*sys.float_info.epsilon*equity)
        # Different native method and accounting replay verify executable fills.
        first=actual["first_step"];rebalanced=native.run("paper_rebalance",first["rebalance_params"],engine_path=executable)
        check("native first-step exact cash",rebalanced["cash_after"],first["rebalance_result"]["cash_after"],0)
        events=[{"type":"fill","symbol":key,"quantity":params["positions"].get(key,0),"price":params["prices"][key]} for key in params["asset_ids"] if params["positions"].get(key,0)]
        events+=rebalanced["events"]
        state=native.run("paper_portfolio",{"base_currency":params["base_currency"],"initial_cash":equity,"events":events,"marks":params["prices"]},engine_path=executable)
        check("paper first-step accounting cash",state["cash"],rebalanced["cash_after"],512*sys.float_info.epsilon*equity)
        check("paper first-step accounting equity",state["equity"],rebalanced["equity_after"],512*sys.float_info.epsilon*equity)
    for case in range(8):
        params=random_case(rng,case,n=2,horizon=2);actual=run(params);reference=sign_branch_reference(params);sign_regions+=reference["feasible_sign_regions"]
        check("net-trade sign enumeration objective",actual["objective"],reference["objective"],2e-8)
        for t,row in enumerate(actual["periods"]):
            for i,key in enumerate(params["asset_ids"]):check("net-trade sign enumeration holding",row["holdings"][key]/actual["initial_equity"],reference["holdings"][t,i],3e-5)
        for label,value,expected in decimal_replay(params,actual):check(label,value,expected,512*sys.float_info.epsilon*actual["initial_equity"])
    # Closed-form one-date buy, hold and sell regimes; no numerical oracle needed.
    for prior,mean in ((0,.02),(.5,.02),(.8,.01)):
        c=.001;s=.002;kb=s+c*(1+s);ks=s+c*(1-s);candidate=(mean-kb)/.04
        if candidate<prior:candidate=min(prior,(mean+ks)/.04)
        candidate=min(max(0,candidate),prior+(1-prior)/(1+kb))
        params={"asset_ids":["A"],"positions":{"A":prior*10},"prices":{"A":100},"cash":1000*(1-prior),
            "risk_aversion":1,"commission_bps":10,"slippage_bps":20,"tolerance":1e-10,
            "periods":[{"date":"2027-01-01","expected_returns":[mean],"covariance":[[.04]]}],"terminal_date":"2027-02-01"}
        actual=run(params);check("analytical one-date holding",actual["periods"][0]["holdings"]["A"],candidate*1000,2e-5)
    report={"kind":"independent-multi-period-planning-reference","status":"passed" if not failures else "failed",
        "started_at":started,"finished_at":datetime.now(timezone.utc).isoformat(),"checks":checks,"failed":len(failures),
        "engine_sha256":hashlib.sha256(executable.read_bytes()).hexdigest(),"validator_sha256":hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "reference_decimal_precision":50,"seed":1990781,"full_qp_cases":40,"sign_enumeration_cases":8,"feasible_sign_regions":sign_regions,
        "analytical_cases":3,"scipy_version":scipy.__version__,"numpy_version":np.__version__,"max_absolute_errors":max_errors,"failures":failures[:100],
        "scope":["Independent SLSQP smooth QP, tiny holdings-only trade-sign enumeration, analytical proportional-cost regimes and 50-digit Decimal cash/wealth replay.",
            "Native first-step fills cross-check the separate paper rebalance/accounting methods, with frozen synthetic finite inputs only.",
            "No forecast accuracy, stochastic recourse, terminal variance, source availability, liquidity or live execution claim."]}
    report["receipt_hash"]=digest(report)
    destination=Path(output) if output else ROOT/".quantlab/evidence"/(datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")+"-planning-reference-"+uuid.uuid4().hex[:8])/"planning-reference.json"
    destination.parent.mkdir(parents=True,exist_ok=True)
    with destination.open("x",encoding="utf-8") as stream:stream.write(json.dumps(report,indent=2,allow_nan=False)+"\n")
    print(json.dumps({"status":report["status"],"checks":checks,"failed":len(failures),"report":str(destination)}),flush=True)
    return report


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument("--engine");parser.add_argument("--output");args=parser.parse_args()
    raise SystemExit(validate(args.engine,args.output)["status"]!="passed")
