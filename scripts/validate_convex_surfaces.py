"""Independent finite convex-call surface evidence, without provider requests.

The reference prices explicit planted atomic payoffs directly. It does not
recover atom probabilities from the production call-grid implementation.
Synthetic fit controls and rejected fits are numerical evidence, not empirical
approval of live quotes or unseen-expiry forecasting accuracy.
"""
from __future__ import annotations

import argparse
from copy import deepcopy
from datetime import datetime,timezone
import hashlib
import json
import math
from pathlib import Path
import platform
import sys
from types import SimpleNamespace
import uuid
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
if (ROOT/".validation-deps").is_dir():sys.path.insert(0,str(ROOT/".validation-deps"))
SUPPORT=(0.,.5,1.,2.)
BASE_MASSES=(.125,.25,.375,.25)
TIMES=(.25,1.,4.)
INTENSITIES=(.25,.5,.75)
GRID=(0.,.25,.5,.75,1.,1.25,1.5,2.,3.)


def intensity(maturity,*,times=TIMES,values=INTENSITIES):
    if maturity<0:raise ValueError("Negative maturity")
    if maturity==0:return 0.
    if maturity>=times[-1]:return values[-1]
    lo_t=lo_value=0.
    for hi_t,hi_value in zip(times,values):
        if maturity<=hi_t:
            weight=(math.sqrt(maturity)-math.sqrt(lo_t))/(math.sqrt(hi_t)-math.sqrt(lo_t))
            return (1-weight)*lo_value+weight*hi_value
        lo_t,lo_value=hi_t,hi_value
    raise AssertionError("Unreachable time interval")


def marginal(maturity,*,values=INTENSITIES):
    weight=intensity(maturity,values=values)
    return tuple(weight*p+(1-weight if x==1 else 0.) for x,p in zip(SUPPORT,BASE_MASSES))


def payoff(forward,strike,discount,maturity,option="call",*,values=INTENSITIES):
    sign=1 if option=="call" else -1
    return discount*math.fsum(p*max(sign*(forward*x-strike),0.) for x,p in zip(SUPPORT,marginal(maturity,values=values)))


def planted_surface(*,extrapolation="flat_call",values=INTENSITIES):
    return {"maturities":list(TIMES),"strike_ratios":list(GRID),
            "normalized_calls":[[payoff(1.,x,1.,t,values=values) for x in GRID] for t in TIMES],
            "time_interpolation":"sqrt_time","extrapolation":extrapolation}


def planted_quotes(*,whole_expiry=True,values=INTENSITIES):
    quotes=[]
    for t in list(TIMES)+([.5625] if whole_expiry else []):
        for j,x in enumerate((.4,.5,.625,.75,1.,1.125,1.25,1.5,1.625,1.75,1.9)):
            option="put" if x<1 else "call"
            value=payoff(100.,100*x,.97,t,option,values=values)
            quotes.append({"id":f"planted/{t}/{j}","maturity":t,"forward":100.,"discount_factor":.97,
                           "strike":100*x,"option":option,"bid":max(0.,value-.01),"ask":value+.01,
                           "holdout":x in (.625,1.125,1.625)})
    return quotes


def expected_greeks(forward,strike,discount,maturity,option="call"):
    ratio=strike/forward;probs=marginal(maturity)
    strict=math.fsum(p for x,p in zip(SUPPORT,probs) if x>ratio)
    greater_equal=math.fsum(p for x,p in zip(SUPPORT,probs) if x>=ratio)
    forward_left=discount*math.fsum(x*p for x,p in zip(SUPPORT,probs) if x>ratio)
    forward_right=discount*math.fsum(x*p for x,p in zip(SUPPORT,probs) if x>=ratio)
    shift=0. if option=="call" else 1.
    return {"strike_left":discount*(-greater_equal+shift),"strike_right":discount*(-strict+shift),
            "forward_left":forward_left-discount*shift,"forward_right":forward_right-discount*shift,
            "strict":strict,"greater_equal":greater_equal,
            "atom":math.fsum(p for x,p in zip(SUPPORT,probs) if x==ratio)}


class Evidence:
    def __init__(self):self.groups={}
    def check(self,group,label,actual,expected,atol=1e-10,rtol=1e-9):
        import numpy as np
        a,b=np.asarray(actual,dtype=float),np.asarray(expected,dtype=float)
        if a.shape!=b.shape:raise ValueError("Mismatched evidence shapes: "+label)
        error=np.abs(a-b);allowed=atol+rtol*np.abs(b)
        passed=bool(np.all(np.isfinite(a)) and np.all(np.isfinite(b)) and np.all(error<=allowed))
        maximum=float(np.max(error,initial=0.));maximum=maximum if math.isfinite(maximum) else None
        record=self.groups.setdefault(group,{"checks":0,"failed":0,"maximum_absolute_error":0.,"tolerances":[],"failures":[]})
        record["checks"]+=1;record["failed"]+=not passed
        if maximum is not None:record["maximum_absolute_error"]=max(record["maximum_absolute_error"],maximum)
        tolerance={"absolute":atol,"relative":rtol}
        if tolerance not in record["tolerances"]:record["tolerances"].append(tolerance)
        def serializable(value):
            if isinstance(value,list):return [serializable(item) for item in value]
            if isinstance(value,float) and not math.isfinite(value):return str(value)
            return value
        if not passed and len(record["failures"])<20:record["failures"].append({"case":label,"actual":serializable(a.tolist()),"reference":serializable(b.tolist())})
    @property
    def failed(self):return sum(g["failed"] for g in self.groups.values())
    @property
    def count(self):return sum(g["checks"] for g in self.groups.values())


def native_checks(evidence,binary=None):
    import numpy as np
    from scipy.optimize import brentq
    from scipy.special import ndtr
    from quantlab import native
    try:import QuantLib as ql
    except ImportError:ql=None
    def run(surface,queries):return native.run("convex_surface",{"surface":surface,"queries":queries},engine_path=binary)
    surface=planted_surface()
    times=[0.,1e-10,.0625,.25,.5625,1.,2.25,4.,8.,1000.]
    ratios=[.01,.25,.4,.5,.75,1.,1.125,1.5,2.,2.5,3.,10.]
    queries=[{"maturity":t,"forward":128.,"discount_factor":.97,"strike":128*x,"option":option}
             for t in times for x in ratios for option in ("call","put")]
    result=run(surface,queries)
    evidence.check("global_certificate","scope",[result["certificate"]["passed"],result["certificate"]["all_nonnegative_strike_ratios"],result["certificate"]["all_positive_expiries"]],[True]*3,0,0)
    for query,row in zip(queries,result["evaluations"]):
        t=query["maturity"];x=row["strike_ratio"];f=query["forward"];d=query["discount_factor"];k=f*x;option=query["option"];label=f"{t}/{x}/{option}"
        evidence.check("atomic_payoff_prices",label,row["price"],payoff(f,k,d,t,option),3e-11,2e-12)
        evidence.check("probability_and_mean",label,[row["probability_sum"],row["normalized_first_moment"]],[1.,1.],2e-13,2e-13)
        actual={atom["strike_ratio"]:atom["probability"] for atom in row["atoms"]}
        expected=dict(zip(SUPPORT,marginal(t)))
        evidence.check("explicit_atoms",label,[actual.get(y,0.) for y in GRID],[expected.get(y,0.) for y in GRID],2e-13,2e-12)
        atom_price=d*math.fsum(atom["probability"]*max((atom["terminal_underlying"]-k)*(1 if option=="call" else -1),0.) for atom in row["atoms"])
        evidence.check("returned_atom_payoff_repricing",label,row["price"],atom_price,3e-11,2e-12)
        greek=expected_greeks(f,k,d,t,option)
        evidence.check("one_sided_payoff_greeks",label,[row["strike_delta_left"],row["strike_delta_right"],row["forward_delta_left_frozen_surface"],row["forward_delta_right_frozen_surface"]],
                       [greek[v] for v in ("strike_left","strike_right","forward_left","forward_right")],2e-12,2e-12)
        evidence.check("digital_probabilities",label,[row["digital_call_probability_strict"],row["digital_call_probability_greater_equal"]],[greek["strict"],greek["greater_equal"]],2e-12,2e-12)
        evidence.check("atomic_density_labels",label,[row["terminal_density"] is None,row["continuous_density"]==0,row["strike_gamma"] is None,row["forward_gamma_frozen_surface"] is None],
                       [True,True,greek["atom"]>0,greek["atom"]>0 and x>0],0,0)
        evidence.check("gamma_measure_masses",label,[row["discounted_strike_gamma_measure_mass"],row["forward_gamma_measure_mass"]],[d*greek["atom"],d*x*greek["atom"]],2e-12,2e-12)
        for atom in row["atoms"]:
            evidence.check("atom_measure_units",label+f"/{atom['strike_ratio']}",[atom["terminal_underlying"],atom["discounted_strike_gamma_measure_mass"]],[f*atom["strike_ratio"],d*atom["probability"]],2e-12,2e-12)
        if t==0:
            evidence.check("expiry_limits",label,[row["implied_volatility"] is None,row["price_maturity_derivative_left_frozen_carry"] is None,row["price_maturity_derivative_right_frozen_carry"] is None],[True]*3,0,0)
        elif .1<x<2. and t>=.0625:
            c=payoff(1,x,1,t);intrinsic=max(1-x,0.)
            if intrinsic+1e-8<c<1-1e-8:
                def black(sd):
                    if sd==0:return intrinsic
                    d1=-math.log(x)/sd+sd/2
                    return float(ndtr(d1))-x*float(ndtr(d1-sd))
                sd=brentq(lambda sd:black(sd)-c,1e-12,16,xtol=1e-13)
                evidence.check("implied_vol_scipy",label,row["implied_volatility"],sd/math.sqrt(t),2e-10,2e-10)
                if ql is not None:
                    qlsd=ql.blackFormulaImpliedStdDev(ql.Option.Call,k,f,d*f*c,d,0.,.3,1e-12,500)
                    evidence.check("implied_vol_quantlib",label,row["implied_volatility"],qlsd/math.sqrt(t),2e-9,2e-9)
    # Continuous-domain checks evaluate direct payoffs at random non-knot ratios,
    # rather than only repeating the native grid constraint assertions.
    rng=np.random.default_rng(74913)
    xs=np.unique(np.r_[np.geomspace(.001,20.,65),rng.uniform(.02,4.,40),GRID[1:]])
    for t in (.01,.25,.4,1.,3.,4.,25.):
        rows=run(surface,[{"maturity":t,"forward":1.,"discount_factor":1.,"strike":float(x)} for x in xs])["evaluations"]
        prices=np.asarray([row["price"] for row in rows]);slopes=np.diff(prices)/np.diff(xs)
        evidence.check("continuous_strike_shape",str(t),[bool(np.all(np.diff(prices)<=1e-12)),bool(np.all(slopes>=-1-1e-10)),bool(np.all(np.diff(slopes)>=-1e-9))],[True]*3,0,0)
    dense_times=np.unique(np.r_[0.,np.geomspace(1e-9,1000,80),TIMES])
    for x in (.1,.5,.8,1.,1.2,1.9,3.5):
        rows=run(surface,[{"maturity":float(t),"forward":1.,"discount_factor":1.,"strike":x} for t in dense_times])["evaluations"]
        evidence.check("continuous_calendar_shape",str(x),bool(np.all(np.diff([row["price"] for row in rows])>=-1e-12)),True,0,0)
    # Finite differences price the planted distribution; ordinary Greeks away
    # from atoms and the left/right jumps at actual atoms are distinct checks.
    for t in (.25,.5625,1.,3.):
        for x in (.4,.5,.8,1.,1.25,1.9,2.):
            for option in ("call","put"):
                f,k,d,h=100.,100*x,.96,.001
                row=run(surface,[{"maturity":t,"forward":f,"discount_factor":d,"strike":k,"option":option}])["evaluations"][0]
                p=payoff(f,k,d,t,option);pl=payoff(f,k-h,d,t,option);pr=payoff(f,k+h,d,t,option)
                fl=payoff(f-h,k,d,t,option);fr=payoff(f+h,k,d,t,option)
                evidence.check("finite_difference_sided_greeks",f"{t}/{x}/{option}",[row["strike_delta_left"],row["strike_delta_right"],row["forward_delta_left_frozen_surface"],row["forward_delta_right_frozen_surface"]],
                               [(p-pl)/h,(pr-p)/h,(p-fl)/h,(fr-p)/h],3e-8,2e-8)
                if x not in SUPPORT:
                    evidence.check("ordinary_gamma_off_atoms",f"{t}/{x}/{option}",[(pr-2*p+pl)/(h*h),(fr-2*p+fl)/(h*h),row["strike_gamma"],row["forward_gamma_frozen_surface"]],[0.]*4,4e-7,0)
    for t in (.1,.25,.5625,1.,3.,4.,8.):
        h=t*1e-6;f,k,d=100.,115.,.97
        row=run(surface,[{"maturity":t,"forward":f,"discount_factor":d,"strike":k}])["evaluations"][0]
        p=payoff(f,k,d,t)
        evidence.check("one_sided_time_derivatives",str(t),[row["price_maturity_derivative_left_frozen_carry"],row["price_maturity_derivative_right_frozen_carry"]],
                       [(p-payoff(f,k,d,t-h))/h,(payoff(f,k,d,t+h)-p)/h],2e-5,2e-5)
    def rejected(model,queries):
        try:run(model,queries)
        except ValueError:return True
        return False
    query=[{"maturity":.5,"forward":100.,"discount_factor":1.,"strike":100.}]
    bad=planted_surface();bad["normalized_calls"][0],bad["normalized_calls"][1]=bad["normalized_calls"][1],bad["normalized_calls"][0]
    evidence.check("invalid_surfaces_rejected","negative calendar",rejected(bad,query),True,0,0)
    bad=planted_surface();bad["normalized_calls"]=[[1.,.8,.6,.5,.4,.25,.15,0.,0.]]*3
    evidence.check("invalid_surfaces_rejected","negative atom",rejected(bad,query),True,0,0)
    bad=planted_surface();bad["normalized_calls"][0][0]=.999
    evidence.check("invalid_surfaces_rejected","wrong endpoint",rejected(bad,query),True,0,0)
    none=planted_surface(extrapolation="none")
    evidence.check("support_and_resource_limits","unsupported expiry",rejected(none,[dict(query[0],maturity=5.)]),True,0,0)
    evidence.check("support_and_resource_limits","output atom budget",rejected(surface,query*4096),True,0,0)
    last=run(none,[dict(query[0],maturity=4.)])["evaluations"][0]
    evidence.check("support_and_resource_limits","last one-sided derivative",last["price_maturity_derivative_right_frozen_carry"] is None,True,0,0)


def solver_checks(evidence,binary=None):
    from quantlab import solvers,native
    params={"quotes":planted_quotes(),"holdout_expiries":[.5625],"extrapolation":"none"}
    first=solvers.run("convex_calibrate",params)
    evidence.check("planted_atomic_calibration","successful fit and holdout gates",[first["accepted"],first["converged"],first["fit"].get("training_passed"),first["fit"].get("holdout_passed")],[True]*4,0,0)
    evidence.check("planted_atomic_calibration","three solver stages",[a["converged"] for a in first["fit"]["attempts"]],[True]*3,0,0)
    if first["surface"] is None:raise ValueError("Planted positive calibration produced no surface")
    rows=native.run("convex_surface",{"surface":first["surface"],"queries":[{"maturity":q["maturity"],"forward":q["forward"],"discount_factor":q["discount_factor"],"strike":q["strike"],"option":q["option"]} for q in params["quotes"]]},engine_path=binary)["evaluations"]
    for q,row,prediction in zip(params["quotes"],rows,first["quote_fits"]):
        evidence.check("calibration_native_repricing",q["id"],row["price"],prediction["model_price"],3e-10,2e-10)
        evidence.check("planted_known_prices",q["id"],row["price"],payoff(q["forward"],q["strike"],q["discount_factor"],q["maturity"],q["option"]),3e-5,3e-6)
    # Change every held-out target; neither strike nor whole-expiry targets may
    # alter the fitted grid, hierarchy objectives, nodes or safety mix.
    changed=deepcopy(params)
    for q in changed["quotes"]:
        if q["holdout"] or q["maturity"]==.5625:q["bid"]+=2.;q["ask"]+=2.
    second=solvers.run("convex_calibrate",changed)
    evidence.check("heldout_price_nonleakage","identical fitted surface",first["surface"]==second["surface"],True,0,0)
    evidence.check("heldout_price_nonleakage","identical training hierarchy",first["fit"]["hierarchy"]==second["fit"]["hierarchy"],True,0,0)
    evidence.check("heldout_price_nonleakage","independent rejection gate",[second["accepted"],second["fit"].get("holdout_passed")],[False,False],0,0)
    changed=deepcopy(params);changed["holdout_expiries"]=[.64]
    for q in changed["quotes"]:
        if q["maturity"]==.5625:q["maturity"] =.64
        if q["holdout"]:q["strike"]*=1.003
    third=solvers.run("convex_calibrate",changed)
    evidence.check("heldout_covariate_nonleakage","identical fitted surface",first["surface"]==third["surface"],True,0,0)
    evidence.check("heldout_covariate_nonleakage","identical training hierarchy",first["fit"]["hierarchy"]==third["fit"]["hierarchy"],True,0,0)
    observed=solvers.run("convex_calibrate",dict(params,holdout_expiries=[]))
    evidence.check("observed_expiry_construction","all observed nodes train; strike holdouts remain",[observed["accepted"],observed["fit"]["strike_holdout"]["count"]>0,observed["fit"]["whole_expiry_holdout"]["count"]==0],[True]*3,0,0)
    evidence.check("observed_expiry_construction","explicit node domain",observed["surface"]["maturities"],sorted(list(TIMES)+[.5625]),0,0)
    bad={"quotes":planted_quotes(whole_expiry=False,values=(.8,.2,.4)),"extrapolation":"none"}
    failure=solvers.run("convex_calibrate",bad)
    evidence.check("inconsistent_training_not_approved","negative calendar target bands",failure["accepted"],False,0,0)
    # Fault injection validates fail-closed operational behavior deterministically;
    # it is labeled separately from mathematical and actual solved-LP checks.
    failed_stage=SimpleNamespace(success=False,x=None,status=1,message="Injected HiGHS resource limit",nit=0)
    with patch("scipy.optimize.linprog",return_value=failed_stage):limited=solvers.run("convex_calibrate",params)
    evidence.check("resource_failure_injection","solver limit has no approved surface",[limited["accepted"],limited["converged"],limited["surface"] is None],[False,False,True],0,0)
    with patch("time.monotonic",side_effect=[0.,100.]):timed=solvers.run("convex_calibrate",params)
    evidence.check("resource_failure_injection","whole hierarchy budget exhausted",[timed["accepted"],timed["converged"],timed["surface"] is None,timed["fit"]["attempts"][0]["status"]=="total_time_limit"],[False,False,True,True],0,0)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--engine",type=Path)
    parser.add_argument("--native-only",action="store_true",help="Skip optional SciPy-HiGHS calibration integration")
    args=parser.parse_args()
    import numpy as np
    import scipy
    from quantlab import native,solvers
    try:import QuantLib as ql
    except ImportError:ql=None
    binary=(args.engine or native.executable()).resolve();evidence=Evidence()
    native_checks(evidence,binary)
    if not args.native_only:solver_checks(evidence,binary)
    report={"schema_version":1,"created_utc":datetime.now(timezone.utc).isoformat(),"status":"passed" if not evidence.failed else "failed",
            "checks":evidence.count,"failed":evidence.failed,"groups":evidence.groups,"native_only":args.native_only,
            "engine_sha256":hashlib.sha256(binary.read_bytes()).hexdigest(),"reference_script_sha256":hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
            "versions":{"python":platform.python_version(),"numpy":np.__version__,"scipy":scipy.__version__,"quantlib":ql.__version__ if ql else None},
            "solver_runtime":solvers.dependency_info(),
            "basis":{"reference":"Explicit planted terminal atoms; payoff sums, independent one-sided payoff Greeks, numerical repricing and SciPy/QuantLib Black implied-volatility inversion.",
                     "global_argument":"Increasing segment slopes in [-1,0] and c(0)=1,c(X)=0 imply nonnegative atom probabilities with total mass and first moment one. Shared strike knots and positive time mixtures preserve convexity and pointwise normalized calendar order.",
                     "interpolation":"Fixed sqrt-time, intrinsic origin, explicit none/flat_call long-end policy.",
                     "nonleakage":"Changed held-out targets, held-out strikes and whole-expiry dates leave the training surface and hierarchy objectives exactly unchanged."},
            "limits":["Finite numerical checks supplement the algebraic static shape proof; they do not establish empirical market fit.",
                      "The marginal distribution is atomic with finite support; smooth density, local volatility and smooth gamma are not established.",
                      "Caller-supplied forward and discount curves require separate consistency checks.",
                      "Observed-expiry approval and unseen-expiry accuracy are distinct application scopes; this synthetic reference report grants neither to live data.",
                      "Operational solver/time-limit tests are explicit deterministic fault injections, not elapsed-time performance benchmarks."]}
    directory=ROOT/".quantlab"/"evidence"/(datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")+"-convex-reference-"+uuid.uuid4().hex[:8])
    directory.mkdir(parents=True,exist_ok=False);path=directory/"convex-reference.json"
    path.write_text(json.dumps(report,indent=2,allow_nan=False)+"\n",encoding="utf-8")
    print(json.dumps({"status":report["status"],"checks":evidence.count,"failed":evidence.failed,"report":str(path)}))
    return 1 if evidence.failed else 0


if __name__=="__main__":raise SystemExit(main())
