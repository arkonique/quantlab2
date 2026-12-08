"""Opt-in reproducible cross-checks against separately installed reference libraries.

Run after building the C++ core. QuantLib may be installed in .validation-deps;
NumPy/SciPy must be installed in the selected Python environment. No packages are
downloaded and no prices, trading accounts, or credentials are accessed.
"""
from __future__ import annotations

import argparse
from datetime import date, datetime, timedelta, timezone
import hashlib
import json
import math
from pathlib import Path
import platform
import random
import sys
import uuid

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0,str(ROOT))
if (ROOT/".validation-deps").is_dir():
    sys.path.insert(0,str(ROOT/".validation-deps"))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--engine",type=Path,help="Explicit C++ engine to validate")
    args=parser.parse_args()
    try:
        import numpy as np
        import scipy
        from scipy.linalg import lstsq
        from scipy.optimize import minimize
        import QuantLib as ql
    except ImportError as exc:
        raise SystemExit("Reference validation needs optional QuantLib, NumPy and SciPy: "+str(exc))
    from quantlab import instruments as inst, native, solvers
    binary=(args.engine or native.executable()).resolve()
    if not binary.is_file(): raise SystemExit("Build the C++ core first")
    seed=20261205
    rng=random.Random(seed)
    nrng=np.random.default_rng(seed)
    groups={}
    def check(group,case,actual,reference,atol=1e-10,rtol=1e-10):
        a,b=np.asarray(actual,dtype=float),np.asarray(reference,dtype=float)
        if a.shape!=b.shape:
            raise ValueError("Reference shape mismatch: "+group+":"+case)
        error=float(np.max(np.abs(a-b),initial=0))
        allowed=atol+rtol*np.abs(b)
        normalized=float(np.max(np.abs(a-b)/np.maximum(allowed,np.finfo(float).tiny),initial=0))
        passed=bool(np.all(np.isfinite(a)) and np.all(np.isfinite(b)) and np.all(np.abs(a-b)<=allowed))
        record=groups.setdefault(group,{"checks":0,"failed":0,"maximum_absolute_error":0.,"maximum_tolerance_ratio":0.,"tolerances":[],"failures":[]})
        record["checks"]+=1
        record["maximum_absolute_error"]=max(record["maximum_absolute_error"],error)
        record["maximum_tolerance_ratio"]=max(record["maximum_tolerance_ratio"],normalized)
        tolerance={"absolute":atol,"relative":rtol}
        if tolerance not in record["tolerances"]:record["tolerances"].append(tolerance)
        if not passed:
            record["failed"]+=1
            if len(record["failures"])<20:
                record["failures"].append({"case":case,"actual":a.tolist(),"reference":b.tolist(),"maximum_absolute_error":error})
    def run(method,params):return native.run(method,params,engine_path=binary)
    def qdate(day):return ql.Date(day.day,day.month,day.year)
    today=ql.Date(2,1,2026)
    ql.Settings.instance().evaluationDate=today
    dc=ql.Actual365Fixed()

    # Independently implemented, named day counts; no ISMA/ICMA convention is inferred.
    counts={"ACT/360":ql.Actual360(),"ACT/365F":dc,"ACT/ACT ISDA":ql.ActualActual(ql.ActualActual.ISDA),
            "30/360 US":ql.Thirty360(ql.Thirty360.USA),"30E/360":ql.Thirty360(ql.Thirty360.European)}
    pairs=[(date(2024,2,29),date(2025,2,28)),(date(2023,2,28),date(2024,2,29)),(date(2026,1,31),date(2026,3,31))]
    for _ in range(1000):
        a=date(2000,1,1)+timedelta(days=rng.randrange(10000));pairs.append((a,a+timedelta(days=rng.randrange(2000))))
    for name,counter in counts.items():
        for i,(a,b) in enumerate(pairs):
            check("day_counts",name+":"+str(i),inst.year_fraction(a,b,name),counter.yearFraction(qdate(a),qdate(b)),1e-12,0)
    market=ql.UnitedStates(ql.UnitedStates.NYSE)
    for i in range((date(2029,1,1)-date(2026,1,1)).days):
        day=date(2026,1,1)+timedelta(days=i)
        check("nyse_full_day_calendar",day.isoformat(),inst.is_business_day(day,"NYSE"),market.isBusinessDay(qdate(day)),0,0)
    conventions={"following":ql.Following,"modified_following":ql.ModifiedFollowing,
                 "preceding":ql.Preceding,"modified_preceding":ql.ModifiedPreceding}
    for i in range(100):
        day=date(2026,1,8)+timedelta(days=rng.randrange(1070))
        for name,convention in conventions.items():
            expected=market.adjust(qdate(day),convention)
            check("business_day_adjustment",name+":"+str(i),date.fromisoformat(inst.adjust(day,name,"NYSE")).toordinal(),
                  date(expected.year(),expected.month(),expected.dayOfMonth()).toordinal(),0,0)
    for direction in ("forward","backward"):
        for eom in (False,True):
            a,b=date(2026,1,31),date(2028,10,31)
            own=inst.schedule(a,b,3,calendar="NYSE",end_of_month=eom,direction=direction)
            reference=ql.Schedule(qdate(a),qdate(b),ql.Period(3,ql.Months),ql.NullCalendar(),ql.Unadjusted,ql.Unadjusted,
                                  ql.DateGeneration.Forward if direction=="forward" else ql.DateGeneration.Backward,eom)
            ref=[date(d.year(),d.month(),d.dayOfMonth()).toordinal() for d in reference]
            check("coupon_schedule",direction+str(eom),[date.fromisoformat(d).toordinal() for d in own["unadjusted_dates"]],ref,0,0)

    # Actual365Fixed maturities match QuantLib dates exactly; no time rounding.
    for i in range(30):
        days=rng.randrange(30,1096);t=days/365
        p={"spot":rng.uniform(70,140),"strike":rng.uniform(70,140),"rate":rng.uniform(-.02,.08),
           "dividend":rng.uniform(0,.05),"volatility":rng.uniform(.1,.6),"maturity":t,"option":"call" if i%2 else "put"}
        handle=ql.YieldTermStructureHandle(ql.FlatForward(today,p["rate"],dc))
        dividends=ql.YieldTermStructureHandle(ql.FlatForward(today,p["dividend"],dc))
        volatility=ql.BlackVolTermStructureHandle(ql.BlackConstantVol(today,ql.NullCalendar(),p["volatility"],dc))
        process=ql.BlackScholesMertonProcess(ql.QuoteHandle(ql.SimpleQuote(p["spot"])),dividends,handle,volatility)
        option=ql.VanillaOption(ql.PlainVanillaPayoff(ql.Option.Call if p["option"]=="call" else ql.Option.Put,p["strike"]),ql.EuropeanExercise(today+days))
        option.setPricingEngine(ql.AnalyticEuropeanEngine(process))
        result=run("pricing",p)
        for field,reference in (("price",option.NPV()),("delta",option.delta()),("gamma",option.gamma()),
                                ("vega",option.vega()),("theta",option.theta()),("rho",option.rho())):
            check("black_scholes_prices_greeks",str(i)+":"+field,result[field],reference,1e-8,1e-9)
    for model in ("black76","bachelier"):
        for i in range(25):
            t=rng.uniform(.1,5);f=rng.uniform(.01,.1) if model=="black76" else rng.uniform(-.03,.03)
            k=f+rng.uniform(-.008,.008);vol=rng.uniform(.1,.6) if model=="black76" else rng.uniform(.003,.025)
            df=math.exp(-rng.uniform(-.01,.08)*t);put=i%2==0
            p={"model":model,"forward":f,"strike":k,"volatility":vol,"maturity":t,"discount_factor":df,"option":"put" if put else "call"}
            formula=ql.blackFormula if model=="black76" else ql.bachelierBlackFormula
            check("forward_option_prices",model+":"+str(i),run("option_models",p)["price"],formula(ql.Option.Put if put else ql.Option.Call,k,f,vol*math.sqrt(t),df),1e-12,1e-10)
    for i in range(20):
        f=rng.uniform(.015,.08);strikes=[.7*f,f,1.3*f];t=rng.uniform(.25,4)
        p={"forward":f,"strikes":strikes,"maturity":t,"alpha":rng.uniform(.01,.05),"beta":rng.uniform(.1,.9),"rho":rng.uniform(-.6,.6),"nu":rng.uniform(.1,.6)}
        ref=[ql.sabrVolatility(k,f,t,p["alpha"],p["beta"],p["nu"],p["rho"]) for k in strikes]
        check("sabr_volatility",str(i),run("sabr",p)["implied_black_volatilities"],ref,1e-10,1e-9)
    for i in range(6):
        days=365 if i<3 else 730;t=days/365;strike=[90,100,110][i%3]
        p={"spot":100,"strike":strike,"rate":.02,"dividend":.01,"maturity":t,"option":"call",
           "initial_variance":.04,"kappa":2,"theta":.04,"vol_of_vol":.3,"rho":-.7,"integration_steps":4096,"integration_limit":150,"tolerance":1e-6}
        handle=ql.YieldTermStructureHandle(ql.FlatForward(today,.02,dc));div=ql.YieldTermStructureHandle(ql.FlatForward(today,.01,dc))
        process=ql.HestonProcess(handle,div,ql.QuoteHandle(ql.SimpleQuote(100)),.04,2,.04,.3,-.7)
        option=ql.VanillaOption(ql.PlainVanillaPayoff(ql.Option.Call,strike),ql.EuropeanExercise(today+days))
        option.setPricingEngine(ql.AnalyticHestonEngine(ql.HestonModel(process),144))
        actual=run("heston",p)
        check("heston_price",str(i),actual["price"],option.NPV(),2e-5,1e-7)
        check("heston_convergence_flag",str(i),actual["converged"],True,0,0)

    # Matched explicit dates/accruals and log-discount interpolation. This checks
    # compatible cashflows, not an inferred standard bond/OIS/ISDA contract.
    offsets=[180,365,545,730,910,1095];times=[d/365 for d in offsets]
    for i,rate in enumerate((-.01,.01,.03,.07)):
        dates=[today]+[today+d for d in offsets]
        discounts=[1]+[math.exp(-rate*t) for t in times]
        curve=ql.DiscountCurve(dates,discounts,dc)
        handle=ql.YieldTermStructureHandle(curve)
        deposits=[{"maturity":t,"accrual":t,"rate":(1/curve.discount(t)-1)/t} for t in times[:2]]
        swaps=[]
        for stop in (4,6):
            pay=times[:stop];accrual=np.diff([0]+pay)
            par=(1-curve.discount(pay[-1]))/sum(a*curve.discount(t) for a,t in zip(accrual,pay))
            swaps.append({"maturity":pay[-1],"rate":par,"payment_times":pay,"accruals":accrual.tolist()})
        boot=run("rates_curve",{"deposits":deposits,"swaps":swaps,"query_times":times})
        check("curve_discount_interpolation",str(i),boot["query_discounts"],[curve.discount(t) for t in times],1e-10,1e-10)
        cash=[2.]*5+[102.];leg=ql.Leg([ql.SimpleCashFlow(v,today+d) for v,d in zip(cash,offsets)])
        bond=run("bond",{"cashflow_times":times,"cashflows":cash,"curve_times":times,"discount_factors":discounts[1:]})
        pv=ql.CashFlows.npv(leg,handle,False,today,today)
        ytm=ql.CashFlows.yieldRate(leg,pv,dc,ql.Compounded,ql.Semiannual,False,today,today,1e-12)
        check("bond_explicit_cashflows",str(i)+":pv",bond["dirty_price"],pv,1e-9,1e-10)
        check("bond_explicit_cashflows",str(i)+":yield",bond["yield_to_maturity"],ytm,1e-10,1e-9)
        check("bond_explicit_cashflows",str(i)+":duration",bond["modified_duration"],ql.CashFlows.duration(leg,ytm,dc,ql.Compounded,ql.Semiannual,ql.Duration.Modified,False,today,today),1e-9,1e-9)
        accrual=np.diff([0]+times);fixed=.04;notional=1000000
        floating=[curve.forwardRate(a,b,dc,ql.Simple).rate()*fraction*notional for a,b,fraction in zip([today]+dates[1:-1],dates[1:],accrual)]
        floating_leg=ql.Leg([ql.SimpleCashFlow(v,d) for v,d in zip(floating,dates[1:])])
        fixed_leg=ql.Leg([ql.SimpleCashFlow(notional*fixed*fraction,d) for fraction,d in zip(accrual,dates[1:])])
        swap=run("swap",{"payment_times":times,"accruals":accrual.tolist(),"curve_times":times,"discount_factors":discounts[1:],"fixed_rate":fixed,"notional":notional})
        ref=ql.CashFlows.npv(floating_leg,handle,False,today,today)-ql.CashFlows.npv(fixed_leg,handle,False,today,today)
        check("swap_explicit_cashflows",str(i),swap["pv"],ref,1e-7,1e-10)

    for i in range(8):
        data=nrng.normal(0,.02,size=(120,4));cov=np.cov(data,rowvar=False,ddof=1)
        result=run("covariance_model",{"returns":data.tolist(),"method":"sample"})
        check("sample_covariance_pca",str(i)+":covariance",result["covariance"],cov,1e-12,1e-10)
        check("sample_covariance_pca",str(i)+":eigenvalues",result["eigenvalues"],np.linalg.eigvalsh(cov)[::-1],1e-12,1e-10)
        factors=nrng.normal(size=(120,3));x=np.column_stack([np.ones(120),factors]);y=x@np.array([.01,.02,-.03,.005])+nrng.normal(0,.01,120)
        result=run("factor_model",{"factors":factors.tolist(),"y":y.tolist(),"hac_lags":3})
        beta=lstsq(x,y)[0];residual=y-x@beta;scores=x*residual[:,None];meat=scores.T@scores
        for lag in range(1,4):
            lagged=scores[lag:].T@scores[:-lag];meat+=(1-lag/4)*(lagged+lagged.T)
        bread=np.linalg.inv(x.T@x);hac=(120/116)*bread@meat@bread
        check("regression_lstsq_hac",str(i)+":beta",result["coefficients"],beta,1e-10,1e-9)
        check("regression_lstsq_hac",str(i)+":hac",result["covariance_hac"],hac,1e-12,1e-9)
        returns=data[:,0];losses=-returns;alpha=.95
        risk=run("risk",{"returns":returns.tolist(),"confidence":alpha})
        check("historical_risk",str(i)+":VaR",risk["historical_var"],np.quantile(losses,alpha,method="inverted_cdf"),1e-12,0)
        check("historical_risk",str(i)+":ES",risk["historical_expected_shortfall"],np.sort(losses)[-6:].mean(),1e-12,0)
        check("historical_risk",str(i)+":vol",risk["annualized_volatility"],returns.std(ddof=1)*math.sqrt(252),1e-12,0)
        mu=nrng.normal(0,.04,4);sigma=cov*100
        qp=run("constrained_portfolio",{"covariance":sigma.tolist(),"expected_returns":mu.tolist(),"risk_aversion":3,
                "linear_matrix":[[1,1,0,0]],"linear_lower":[.3],"linear_upper":[.7],"tolerance":1e-10})
        objective=lambda w:1.5*w@sigma@w-mu@w
        reference=minimize(objective,np.full(4,.25),jac=lambda w:3*sigma@w-mu,bounds=[(0,1)]*4,
            constraints=[{"type":"eq","fun":lambda w:w.sum()-1,"jac":lambda w:np.ones(4)},
                         {"type":"ineq","fun":lambda w:np.array([w[0]+w[1]-.3,.7-w[0]-w[1]])}],
            method="SLSQP",options={"ftol":1e-14,"maxiter":1000})
        check("constrained_qp_slsqp",str(i)+":converged",qp["converged"] and reference.success,True,0,0)
        check("constrained_qp_slsqp",str(i)+":objective",qp["objective"],reference.fun,1e-8,1e-8)
        check("constrained_qp_slsqp",str(i)+":weights",qp["weights"],reference.x,2e-6,1e-6)
        scenarios=nrng.normal(0,.03,size=(20,2));mu=scenarios.mean(axis=0)
        lp=solvers.run("cvar_optimize",{"scenarios":scenarios.tolist(),"confidence":.8,"prior_weights":[.5,.5],"turnover_limit":.4,"transaction_cost_bps":10})
        grid=np.linspace(.3,.7,20001);weights=np.vstack([grid,1-grid]);losses=-scenarios@weights
        tail=np.sort(losses,axis=0)[-4:].mean(axis=0)
        values=tail-mu@weights+.001*(2*np.abs(grid-.5))
        check("cvar_highs_independent_grid",str(i)+":converged",lp["converged"],True,0,0)
        check("cvar_highs_independent_grid",str(i)+":objective",lp["objective"],float(values.min()),2e-6,0)
        check("cvar_highs_independent_grid",str(i)+":constraints",max(lp["primal_residual"],lp["dual_stationarity_residual"],lp["dual_sign_residual"],lp["complementarity_residual"]),0,1e-7,0)

    failed=sum(g["failed"] for g in groups.values())
    evidence={"schema_version":1,"created_utc":datetime.now(timezone.utc).isoformat(),"seed":seed,
              "status":"passed" if not failed else "failed","checks":sum(g["checks"] for g in groups.values()),"failed":failed,
              "engine_sha256":hashlib.sha256(binary.read_bytes()).hexdigest(),"script_sha256":hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
              "versions":{"python":platform.python_version(),"quantlib":ql.__version__,"numpy":np.__version__,"scipy":scipy.__version__},
              "solver_runtime":solvers.dependency_info(),"groups":groups,
              "limits":["Cross-checks are numerical compatibility evidence, not independent external review or production certification.",
                        "Seeded finite cases do not cover every payoff, boundary, calibration, or market convention.",
                        "NYSE checks cover only published 2026-2028 regular-core full-day sessions; early closes are separately fixture-tested.",
                        "Curve/bond/swap references match explicit cashflows and conventions; no standard OIS/ISDA instrument claim is made.",
                        "HiGHS grid reference is a finite two-asset mesh; analytical and exact KKT tests complement it."]}
    identifier=datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")+"-reference-"+uuid.uuid4().hex[:8]
    destination=ROOT/".quantlab"/"evidence"/identifier
    destination.mkdir(parents=True,exist_ok=False)
    report=destination/"reference-validation.json"
    def json_safe(value):
        if isinstance(value,float) and not math.isfinite(value):return str(value)
        if isinstance(value,dict):return {key:json_safe(item) for key,item in value.items()}
        if isinstance(value,list):return [json_safe(item) for item in value]
        return value
    report.write_text(json.dumps(json_safe(evidence),indent=2,allow_nan=False)+"\n",encoding="utf-8")
    from quantlab.store import Store
    Store().set_setting("latest_reference_validation",{"id":identifier,"status":evidence["status"],"checks":evidence["checks"],"failed":failed,"engine_sha256":evidence["engine_sha256"],"path":str(report),"report_sha256":hashlib.sha256(report.read_bytes()).hexdigest(),"created_at":evidence["created_utc"]})
    print(json.dumps({"status":evidence["status"],"checks":evidence["checks"],"failed":failed,"report":str(report)}))
    return 1 if failed else 0


if __name__=="__main__":raise SystemExit(main())
