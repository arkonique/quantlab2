"""Native HiGHS linear allocation through the public SciPy interface.

No handwritten optimization fallback is used. The adapter and runtime versions
must accompany experiment receipts; this is not the standalone quantlab-core.exe.
"""
from __future__ import annotations

import hashlib
import importlib.metadata
import math
from pathlib import Path
import platform
import re

_SOURCE_BYTES = Path(__file__).read_bytes()
_SOURCE_HASH = hashlib.sha256(_SOURCE_BYTES).hexdigest()


def dependency_info():
    versions = {}
    for package in ("numpy","scipy"):
        try:
            versions[package+"_version"] = importlib.metadata.version(package)
        except importlib.metadata.PackageNotFoundError:
            versions[package+"_version"] = None
    result = {"available":all(versions.values()),"engine":"HiGHS native C++ via scipy.optimize.linprog", **versions,
              "adapter_sha256":_SOURCE_HASH,"highs_version":None,
              "native_runtime_sha256":None,"python_version":platform.python_version()}
    if result["available"]:
        try:
            from scipy.optimize import linprog  # also detect unavailable native runtime/DLLs
        except (ImportError, OSError) as exc:
            result["available"] = False
            result["load_error"] = str(exc)
            return result
        try:
            from scipy.optimize._highspy import _core
            result["highs_version"] = ".".join(str(getattr(_core,"HIGHS_VERSION_"+name)) for name in ("MAJOR","MINOR","PATCH"))
            result["native_runtime_sha256"] = hashlib.sha256(Path(_core.__file__).read_bytes()).hexdigest()
        except (ImportError,AttributeError):
            # Introspection is optional; solving uses only the public interface.
            pass
    return result


def _finite(value,label):
    if isinstance(value,bool) or not isinstance(value,(int,float)):
        raise ValueError(label+" must be finite numeric data")
    try:
        numeric=float(value)
    except (OverflowError,ValueError):
        raise ValueError(label+" must be finite numeric data") from None
    if not math.isfinite(numeric):
        raise ValueError(label+" must be finite numeric data")
    return numeric


def _vector(value,label,n=None,minimum=1,maximum=10000):
    if not isinstance(value,list) or not minimum <= len(value) <= maximum or (n is not None and len(value)!=n):
        raise ValueError(label+" has invalid length")
    return [_finite(v,label) for v in value]


def run(method,params):
    if method == "convex_calibrate":
        return convex_calibrate(params)
    if method != "cvar_optimize":
        raise ValueError("Unknown HiGHS model: "+str(method))
    if not isinstance(params,dict):
        raise ValueError("params must be an object")
    allowed = {"scenarios","scenario_probabilities","expected_returns","confidence","risk_aversion","lower_bounds","upper_bounds","budget","gross_limit","prior_weights","turnover_limit","transaction_cost_bps","linear_matrix","linear_lower","linear_upper","target_return","time_limit"}
    if set(params)-allowed:
        raise ValueError("Unknown parameters for cvar_optimize: "+", ".join(sorted(set(params)-allowed)))
    runtime = dependency_info()
    if not runtime["available"]:
        raise RuntimeError("CVaR optimization requires the pinned NumPy/SciPy solver runtime; no approximate fallback is enabled")
    import numpy as np
    from scipy.optimize import linprog
    from scipy.sparse import lil_matrix

    raw = params.get("scenarios")
    if not isinstance(raw,list) or not 2 <= len(raw) <= 10000:
        raise ValueError("scenarios needs 2 to 10,000 aligned scenario rows")
    scenarios = [_vector(row,"scenario row",minimum=1,maximum=200) for row in raw]
    n, m = len(scenarios[0]),len(scenarios)
    if any(len(row)!=n for row in scenarios):
        raise ValueError("scenarios must be rectangular")
    if m*n > 1000000:
        raise ValueError("scenarios exceeds one million matrix entries")
    scenarios = np.asarray(scenarios,dtype=float)
    probabilities = np.asarray(_vector(params.get("scenario_probabilities",[1/m]*m),"scenario_probabilities",m),dtype=float)
    if np.any(probabilities<0) or abs(float(probabilities.sum())-1)>1e-10 or not np.any(probabilities>0):
        raise ValueError("Scenario probabilities must be nonnegative and sum to one")
    confidence = _finite(params.get("confidence",.95),"confidence")
    aversion = _finite(params.get("risk_aversion",1),"risk_aversion")
    if not 0<confidence<1 or not 0<aversion<=1e6:
        raise ValueError("confidence must lie in (0,1) and risk_aversion in (0,1e6]")
    expected = np.asarray(_vector(params.get("expected_returns",(probabilities@scenarios).tolist()),"expected_returns",n),dtype=float)
    lower = np.asarray(_vector(params.get("lower_bounds",[0]*n),"lower_bounds",n),dtype=float)
    upper = np.asarray(_vector(params.get("upper_bounds",[1]*n),"upper_bounds",n),dtype=float)
    if np.any(lower>upper) or np.any(np.abs(lower)>100) or np.any(np.abs(upper)>100):
        raise ValueError("Position bounds must be ordered and within [-100,100]")
    budget = _finite(params.get("budget",1),"budget")
    if abs(budget)>100:
        raise ValueError("budget must lie within [-100,100]")
    gross = params.get("gross_limit")
    gross = _finite(gross,"gross_limit") if gross is not None else None
    if gross is not None and not 0<=gross<=1000:
        raise ValueError("gross_limit must lie in [0,1000]")
    prior = params.get("prior_weights")
    prior = np.asarray(_vector(prior,"prior_weights",n),dtype=float) if prior is not None else None
    turnover = params.get("turnover_limit")
    turnover = _finite(turnover,"turnover_limit") if turnover is not None else None
    cost = _finite(params.get("transaction_cost_bps",0),"transaction_cost_bps")/10000
    if (turnover is not None and (turnover<0 or turnover>1000)) or not 0<=cost<=1:
        raise ValueError("turnover_limit must lie in [0,1000]; transaction costs must lie in [0,10000] bps")
    if (turnover is not None or cost>0) and prior is None:
        raise ValueError("Turnover limits/costs require prior_weights")
    if prior is not None and (np.any(np.abs(prior)>100) or abs(float(prior.sum())-budget)>1e-8):
        raise ValueError("prior_weights must have the specified net budget and bounded finite exposures")
    exposures = params.get("linear_matrix",[])
    if not isinstance(exposures,list) or len(exposures)>500:
        raise ValueError("linear_matrix needs at most 500 exposure rows")
    exposures = [_vector(row,"linear_matrix row",n) for row in exposures]
    def exposure_bounds(name,default):
        values=params.get(name,[None]*len(exposures))
        if not isinstance(values,list) or len(values)!=len(exposures):
            raise ValueError(name+" must match the exposure row count")
        return [default if v is None else _finite(v,name) for v in values]
    exposure_lower=exposure_bounds("linear_lower",-math.inf)
    exposure_upper=exposure_bounds("linear_upper",math.inf)
    if any(a>b for a,b in zip(exposure_lower,exposure_upper)):
        raise ValueError("Linear exposure bounds are reversed")
    target=params.get("target_return")
    target=_finite(target,"target_return") if target is not None else None
    time_limit=_finite(params.get("time_limit",20),"time_limit")
    if not .01<=time_limit<=60:
        raise ValueError("time_limit must lie in [.01,60] seconds")

    # x=[weights, abs(weights), abs(weights-prior), VaR threshold, excess losses].
    # Auxiliary blocks are present even when unconstrained for one stable layout.
    u0,t0,eta,z0 = n,2*n,3*n,3*n+1
    dimension=z0+m
    objective=np.zeros(dimension)
    objective[:n]=-expected
    objective[t0:t0+n]=cost
    objective[eta]=aversion
    objective[z0:]=aversion*probabilities/(1-confidence)
    rows=[]; rhs=[]
    def add(coeff,bound):
        rows.append(coeff); rhs.append(float(bound))
    for i in range(n):
        add({i:1,u0+i:-1},0); add({i:-1,u0+i:-1},0)
        prior_i=float(prior[i]) if prior is not None else 0.
        add({i:1,t0+i:-1},prior_i); add({i:-1,t0+i:-1},-prior_i)
    if gross is not None: add({u0+i:1 for i in range(n)},gross)
    if turnover is not None: add({t0+i:1 for i in range(n)},turnover)
    for values,lo,hi in zip(exposures,exposure_lower,exposure_upper):
        if math.isfinite(hi): add({i:v for i,v in enumerate(values) if v},hi)
        if math.isfinite(lo): add({i:-v for i,v in enumerate(values) if v},-lo)
    if target is not None: add({i:-float(v) for i,v in enumerate(expected) if v},-target)
    for j,scenario in enumerate(scenarios):
        coefficients={i:-float(v) for i,v in enumerate(scenario) if v}
        coefficients.update({eta:-1,z0+j:-1})
        add(coefficients,0)
    inequality=lil_matrix((len(rows),dimension),dtype=float)
    for index,coefficients in enumerate(rows):
        for column,value in coefficients.items(): inequality[index,column]=value
    inequality=inequality.tocsr()
    equality=lil_matrix((1,dimension),dtype=float)
    equality[0,:n]=1
    equality=equality.tocsr()
    bounds=list(zip(lower,upper))+[(0,None)]*(2*n)+[(None,None)]+[(0,None)]*m
    solved=linprog(objective,A_ub=inequality,b_ub=np.asarray(rhs),A_eq=equality,b_eq=[budget],bounds=bounds,
                   method="highs",options={"presolve":True,"time_limit":time_limit,
                                          "dual_feasibility_tolerance":1e-8,"primal_feasibility_tolerance":1e-8})
    status={0:"optimal",1:"limit_reached",2:"infeasible",3:"unbounded",4:"solver_error"}.get(solved.status,"unknown")
    # SciPy 1.18 also maps native HiGHS ModelError to scipy status 2. Preserve
    # its message and avoid describing an input/scaling failure as infeasibility.
    if solved.status==2 and not str(solved.message).startswith("The problem is infeasible."):
        status="solver_error"
    native_status=re.search(r"HiGHS Status (\d+)",str(solved.message))
    result={"solver":"HiGHS C++ via SciPy linprog","runtime":runtime,"status":status,"solver_status":int(solved.status),
            "highs_status":int(native_status.group(1)) if native_status else None,
            "message":str(solved.message),"converged":False,"weights":None,"iterations":int(solved.nit or 0),
            "confidence":confidence,"certificate_available":False,
            "limitations":["Scenario returns, means and costs share one horizon; statistical validity of scenarios is not inferred.",
                           "HiGHS status is reported; SciPy's public interface does not expose a Farkas infeasibility certificate here.",
                           "L1 turnover is sum(abs(new-old)); turnover is not divided by two. Risk-neutral cash/funding is not modeled."]}
    if solved.x is None:
        return result
    x=solved.x; weights=x[:n]
    losses=-scenarios@weights
    order=np.argsort(losses)
    sorted_losses=losses[order]; sorted_probabilities=probabilities[order]
    quantile=int(np.searchsorted(np.cumsum(sorted_probabilities),confidence,side="left"))
    quantile=min(quantile,m-1)
    var=float(sorted_losses[quantile])
    remaining=1-confidence; es=0.
    for j in range(m-1,-1,-1):
        take=min(remaining,float(sorted_probabilities[j])); es+=take*float(sorted_losses[j]); remaining-=take
        if remaining<=1e-14: break
    es/=1-confidence
    realized_gross=float(np.abs(weights).sum())
    realized_turnover=float(np.abs(weights-prior).sum()) if prior is not None else None
    matrix_residual=float(np.max(np.maximum(inequality@x-np.asarray(rhs),0),initial=0))
    equality_residual=abs(float(weights.sum())-budget)
    all_lower = np.asarray([a if a is not None else -np.inf for a,b in bounds])
    all_upper = np.asarray([b if b is not None else np.inf for a,b in bounds])
    bound_residual=max(float(np.max(np.maximum(all_lower-x,0),initial=0)),float(np.max(np.maximum(x-all_upper,0),initial=0)))
    primal=max(matrix_residual,equality_residual,bound_residual)
    # scipy marginals are derivatives w.r.t. RHS/bounds; these yield the LP
    # stationarity equation c-A' marginal_ub-E' marginal_eq-marginal_bounds=0.
    dual_residual = dual_sign_residual = complementarity = None
    marginals_available = all(getattr(getattr(solved,name,None),"marginals",None) is not None
                              for name in ("ineqlin","eqlin","lower","upper"))
    if marginals_available:
        stationarity=objective-inequality.T@solved.ineqlin.marginals-equality.T@solved.eqlin.marginals-solved.lower.marginals-solved.upper.marginals
        dual_residual=float(np.max(np.abs(stationarity),initial=0))
        dual_sign_residual=max(float(np.max(solved.ineqlin.marginals,initial=0)),
                               float(np.max(-solved.lower.marginals,initial=0)),
                               float(np.max(solved.upper.marginals,initial=0)))
        complementarity=float(np.max(np.abs(solved.ineqlin.residual*solved.ineqlin.marginals),initial=0))
        for residual,marginals in ((solved.lower.residual,solved.lower.marginals),(solved.upper.residual,solved.upper.marginals)):
            finite=np.isfinite(residual)
            if np.any(finite): complementarity=max(complementarity,float(np.max(np.abs(residual[finite]*marginals[finite]))))
    accepted=bool(solved.success and primal<=1e-7 and marginals_available and dual_residual<=1e-7
                  and dual_sign_residual<=1e-7 and complementarity<=1e-7)
    result.update({"weights":weights.tolist(),"converged":accepted,"feasible":primal<=1e-7,"objective":float(solved.fun),
                   "expected_return":float(expected@weights),"scenario_var":var,"scenario_cvar":es,"lp_var_threshold":float(x[eta]),
                   "gross_exposure":realized_gross,"l1_turnover":realized_turnover,
                   "transaction_cost":cost*realized_turnover if realized_turnover is not None else 0.,
                   "linear_exposures":[float(np.dot(row,weights)) for row in exposures],
                   "primal_residual":primal,"dual_stationarity_residual":dual_residual,"complementarity_residual":complementarity,
                   "dual_sign_residual":dual_sign_residual,
                   "bound_residual":bound_residual,"budget_residual":equality_residual})
    return result


def convex_calibrate(params):
    """Fit an all-strike convex call grid using three fixed native HiGHS LPs.

    Prices, whole-expiry splitting, knot construction and every regularizer
    use training observations only. No held-out target chooses a stage or
    objective. All pricing gates are evaluated again after the explicitly
    reported floating-feasibility safety mix.
    """
    import bisect
    import time
    if not isinstance(params,dict):
        raise ValueError("params must be an object")
    allowed={"quotes","holdout_expiries","extrapolation","time_limit","price_floor",
             "max_train_spread_rmse","min_train_within_bid_ask_fraction",
             "max_holdout_spread_rmse","min_holdout_within_bid_ask_fraction"}
    if set(params)-allowed:
        raise ValueError("Unknown parameters for convex_calibrate: "+", ".join(sorted(set(params)-allowed)))
    runtime=dependency_info()
    if not runtime["available"]:
        raise RuntimeError("Convex calibration requires the pinned NumPy/SciPy HiGHS runtime; no approximate fallback is enabled")
    import numpy as np
    from scipy.optimize import linprog
    from scipy.sparse import coo_matrix,csr_matrix,vstack
    raw=params.get("quotes")
    if not isinstance(raw,list) or not 6<=len(raw)<=1000:
        raise ValueError("quotes requires 6 to 1000 explicit bid/ask observations")
    holds=_vector(params.get("holdout_expiries",[]),"holdout_expiries",minimum=0,maximum=32)
    if any(not 0<t<=100 for t in holds) or len(set(holds))!=len(holds):raise ValueError("holdout_expiries must be unique and lie in (0,100]")
    floor=_finite(params.get("price_floor",1e-5),"price_floor")
    budget=_finite(params.get("time_limit",20),"time_limit")
    if not 0<floor<=1e6 or not .01<=budget<=60:
        raise ValueError("price_floor must lie in (0,1e6]; total time_limit in [.01,60] seconds")
    extrap=params.get("extrapolation","none")
    if extrap not in {"none","flat_call"}:raise ValueError("extrapolation must be none or flat_call")
    thresholds={"max_train_spread_rmse":_finite(params.get("max_train_spread_rmse",1),"max_train_spread_rmse"),
                "min_train_within_bid_ask_fraction":_finite(params.get("min_train_within_bid_ask_fraction",.8),"min_train_within_bid_ask_fraction"),
                "max_holdout_spread_rmse":_finite(params.get("max_holdout_spread_rmse",params.get("max_train_spread_rmse",1)),"max_holdout_spread_rmse"),
                "min_holdout_within_bid_ask_fraction":_finite(params.get("min_holdout_within_bid_ask_fraction",params.get("min_train_within_bid_ask_fraction",.8)),"min_holdout_within_bid_ask_fraction")}
    if any(thresholds[k]<=0 for k in ("max_train_spread_rmse","max_holdout_spread_rmse")) or any(not 0<=thresholds[k]<=1 for k in ("min_train_within_bid_ask_fraction","min_holdout_within_bid_ask_fraction")):
        raise ValueError("RMSE thresholds must be positive and within-bid/ask fractions lie in [0,1]")
    quotes=[];carry={}
    for index,item in enumerate(raw):
        if not isinstance(item,dict) or set(item)-{"id","maturity","forward","discount_factor","strike","bid","ask","option","holdout"}:
            raise ValueError("Each quote needs the exact bid/ask quote schema")
        q={key:_finite(item.get(key),key) for key in ("maturity","forward","discount_factor","strike","bid","ask")}
        if min(q[k] for k in ("maturity","forward","discount_factor","strike"))<=0 or q["bid"]<0 or q["ask"]<q["bid"]:
            raise ValueError("Quote times, forwards, discount factors and strikes must be positive; 0<=bid<=ask")
        if q["maturity"]>100 or max(q["forward"],q["strike"])>1e12 or q["discount_factor"]>100 or q["ask"]<=0:
            raise ValueError("Quote maturity <=100, forward/strike <=1e12, discount_factor <=100 and ask>0 are required")
        option=item.get("option","call");hold=item.get("holdout",False)
        if option not in {"call","put"} or type(hold) is not bool:
            raise ValueError("option must be call/put and holdout a boolean")
        identifier=item.get("id",str(index))
        if not isinstance(identifier,str) or not identifier or len(identifier)>256:raise ValueError("Quote id must be a nonempty string of at most 256 characters")
        whole=any(abs(q["maturity"]-t)<=1e-10*max(1,abs(t)) for t in holds)
        q.update(input=dict(item),id=identifier,option=option,role="whole_expiry_holdout" if whole else "strike_holdout" if hold else "training")
        q["ratio"]=q["strike"]/q["forward"];q["mid"]=(q["bid"]+q["ask"])/2
        q["scale"]=max((q["ask"]-q["bid"])/2,floor)
        if not all(math.isfinite(q[k]) for k in ("ratio","mid","scale")) or not math.isfinite(q["forward"]*q["discount_factor"]):
            raise ValueError("Quote arithmetic overflows the supported numerical range")
        intrinsic=q["discount_factor"]*max((q["forward"]-q["strike"])*(1 if option=="call" else -1),0.)
        upper=q["discount_factor"]*(q["forward"] if option=="call" else q["strike"])
        if q["ask"]<intrinsic-1e-10 or q["bid"]>=upper or q["mid"]<intrinsic-1e-10 or q["mid"]>=upper:
            raise ValueError("Quote midpoint and bid/ask must intersect European no-arbitrage price bounds")
        if q["maturity"] in carry:
            f,df=carry[q["maturity"]]
            if abs(q["forward"]-f)>1e-10*max(1.,abs(f)) or abs(q["discount_factor"]-df)>1e-10*max(1.,abs(df)):
                raise ValueError("All quotes at an expiry need consistent explicit forward and discount_factor")
        else:carry[q["maturity"]]=(q["forward"],q["discount_factor"])
        quotes.append(q)
    if len({q["id"] for q in quotes})!=len(quotes):raise ValueError("Quote ids must be unique")
    if any(not any(abs(q["maturity"]-t)<=1e-10*max(1,abs(t)) for q in quotes) for t in holds):
        raise ValueError("A held-out expiry has no matching quote")
    training=[q for q in quotes if q["role"]=="training"]
    times=sorted({q["maturity"] for q in training})
    if not 3<=len(times)<=32 or len(training)<6:
        raise ValueError("At least three training expiries and six training quotes are required")
    if any(len({q["strike"] for q in training if q["maturity"]==t})<3 for t in times):
        raise ValueError("Each training expiry requires at least three distinct training strikes")
    if extrap=="none" and any(q["maturity"]>times[-1] for q in quotes):
        raise ValueError("An expiry above the training domain requires explicit flat_call extrapolation")
    ratios=sorted({q["ratio"] for q in training})
    if not ratios or ratios[0]<1e-4 or ratios[-1]>100:
        raise ValueError("Training strike/forward ratios must lie in [1e-4,100]")
    tail=max(2.,2*ratios[-1])
    grid=sorted(set([0.,1.,tail]+ratios))
    if len(grid)>256 or any(b-a<1e-7 for a,b in zip(grid,grid[1:])):
        raise ValueError("Training ratios exceed 256 knots or contain numerically indistinguishable knots (spacing <1e-7)")
    nt,nx=len(times),len(grid);nc=nt*nx
    for q in training:
        q["node"]=times.index(q["maturity"])*nx+grid.index(q["ratio"])
        denominator=q["discount_factor"]*q["forward"]
        q["target"]=q["mid"]/denominator+(1-q["ratio"] if q["option"]=="put" else 0)
        q["normalized_scale"]=q["scale"]/denominator
        if not 1e-12<=q["normalized_scale"]<=1e6 or not math.isfinite(q["target"]):
            raise ValueError("Normalized quote spread is outside supported LP scaling")
    z=nc;err0=z+1;smooth0=err0+len(training);nsmooth=nt*max(0,nx-3);dimension=smooth0+nsmooth
    rows=[];rhs=[]
    def add(coeff,bound):rows.append(coeff);rhs.append(float(bound))
    widths=np.diff(np.asarray(grid,dtype=float))
    for i in range(nt):
        start=i*nx
        for j,h in enumerate(widths):
            add({start+j+1:1,start+j:-1},0)
            add({start+j:1,start+j+1:-1},h)
        for j in range(1,nx-1):
            a,b=float(widths[j-1]),float(widths[j]);scale=max(a,b)
            add({start+j:(a+b)/scale,start+j-1:-b/scale,start+j+1:-a/scale},0)
        if i+1<nt:
            for j in range(1,nx-1):add({start+j:1,start+nx+j:-1},0)
    for index,q in enumerate(training):
        weight=1/q["normalized_scale"];target=q["target"]*weight;e=err0+index
        add({q["node"]:weight,e:-1},target)
        add({q["node"]:-weight,e:-1},-target)
        add({e:1,z:-1},0)
    def atom(start,j):
        a,b=float(widths[j-1]),float(widths[j])
        return {start+j-1:1/a,start+j:-(1/a+1/b),start+j+1:1/b}
    smooth_index=0
    for i in range(nt):
        start=i*nx
        for j in range(1,nx-2):
            hleft=(grid[j+1]-grid[j-1])/2;hright=(grid[j+2]-grid[j])/2
            coeff={}
            for key,value in atom(start,j).items():coeff[key]=coeff.get(key,0)+value*hright
            for key,value in atom(start,j+1).items():coeff[key]=coeff.get(key,0)-value*hleft
            aux=smooth0+smooth_index;smooth_index+=1
            add({**coeff,aux:-1},0);add({**{k:-v for k,v in coeff.items()},aux:-1},0)
    ridx=[];cidx=[];values=[]
    for i,row in enumerate(rows):
        for j,value in row.items():
            if value:ridx.append(i);cidx.append(j);values.append(value)
    matrix=coo_matrix((values,(ridx,cidx)),shape=(len(rows),dimension)).tocsr();bounds=[]
    for _ in times:
        bounds.extend([(1.,1.) if x==0 else (0.,0.) if x==tail else (max(1-x,0.),1.) for x in grid])
    bounds += [(0,None)]*(dimension-nc)
    objectives=[]
    first=np.zeros(dimension);first[z]=1;objectives.append(("minimax_spread",first))
    second=np.zeros(dimension);second[err0:smooth0]=1;objectives.append(("l1_spread",second))
    third=np.zeros(dimension);third[smooth0:]=1;objectives.append(("curvature_variation",third))
    attempts=[];start_clock=time.monotonic();solved=None;all_kkt=True;stage_limits=[]
    for stage,objective in objectives:
        remaining=budget-(time.monotonic()-start_clock)
        if remaining<=0:
            attempts.append({"stage":stage,"status":"total_time_limit","converged":False});break
        solved=linprog(objective,A_ub=matrix,b_ub=np.asarray(rhs),bounds=bounds,method="highs",
                       options={"presolve":True,"time_limit":max(.001,remaining),"primal_feasibility_tolerance":1e-9,"dual_feasibility_tolerance":1e-9})
        item={"stage":stage,"solver_status":int(solved.status),"message":str(solved.message),"iterations":int(solved.nit or 0),"converged":False}
        if not solved.success or solved.x is None:
            item["status"]="limit_reached" if solved.status==1 else "solver_error";attempts.append(item);break
        x=solved.x;slack=np.asarray(rhs)-matrix@x
        lo=np.asarray([-np.inf if a is None else a for a,b in bounds]);hi=np.asarray([np.inf if b is None else b for a,b in bounds])
        primal=max(float(np.max(-slack,initial=0)),float(np.max(lo-x,initial=0)),float(np.max(x-hi,initial=0)))
        available=all(getattr(getattr(solved,name,None),"marginals",None) is not None for name in ("ineqlin","lower","upper"))
        dual=sign=complementarity=None
        if available:
            dual=float(np.max(np.abs(objective-matrix.T@solved.ineqlin.marginals-solved.lower.marginals-solved.upper.marginals),initial=0))
            sign=max(float(np.max(solved.ineqlin.marginals,initial=0)),float(np.max(-solved.lower.marginals,initial=0)),float(np.max(solved.upper.marginals,initial=0)))
            complementarity=float(np.max(np.abs(slack*solved.ineqlin.marginals),initial=0))
            for block in (solved.lower,solved.upper):
                finite=np.isfinite(block.residual)
                if np.any(finite):complementarity=max(complementarity,float(np.max(np.abs(block.residual[finite]*block.marginals[finite]))))
        passed=bool(available and primal<=1e-7 and dual<=1e-7 and sign<=1e-7 and complementarity<=1e-7)
        item.update(status="optimal" if passed else "kkt_check_failed",objective=float(solved.fun),primal_residual=primal,
                    dual_stationarity_residual=dual,dual_sign_residual=sign,complementarity_residual=complementarity,converged=passed)
        attempts.append(item);all_kkt=all_kkt and passed
        if not passed:break
        tolerance=1e-8*(1+abs(float(solved.fun)));stage_limits.append({"stage":stage,"optimum":float(solved.fun),"tie_tolerance":tolerance})
        if stage!=objectives[-1][0]:
            matrix=vstack([matrix,csr_matrix(objective.reshape(1,-1))],format="csr");rhs.append(float(solved.fun)+tolerance)
    result={"model":"convex_normalized_call_grid","solver":"HiGHS native C++ through SciPy linprog","runtime":runtime,
            "accepted":False,"converged":False,"surface":None,"certificate":{"passed":False},"quote_fits":[],
            "fit":{"accepted":False,"converged":False,"attempts":attempts,"time_limit":budget,"hierarchy":stage_limits,
                   "training_only_construction":True,"thresholds":thresholds,
                   "loss":"Fixed hierarchy: minimax training spread residual; L1 training residual with numerical tie bound; weighted adjacent curvature-mass variation with numerical tie bound."},
            "warnings":["Finite-support piecewise-linear normalized calls represent atomic terminal distributions, not smooth density or smooth Greeks.",
                        "Calendar ordering is at fixed forward strike ratio; arbitrary caller-supplied forward/discount curves are outside the certificate.",
                        "Unseen expiry interpolation is the predeclared sqrt-time mixture, not an empirical forecast guarantee."]}
    if len(attempts)!=3 or not all_kkt or not all(a["converged"] for a in attempts):
        result["fit"]["reason"]="hierarchical_solver_stage_failed_or_total_limit";return result
    calls=np.asarray(solved.x[:nc]).reshape(nt,nx).copy();calls[:,0]=1.;calls[:,-1]=0.
    intrinsic=np.maximum(1-np.asarray(grid),0.)
    reference=np.asarray([(1-(.25+.5*(i+1)/(nt+1)))*intrinsic+(.25+.5*(i+1)/(nt+1))*np.power(1-np.asarray(grid)/tail,tail) for i in range(nt)])
    reference[:,0]=1.;reference[:,-1]=0.
    def margins(table):
        slopes=np.diff(table,axis=1)/widths
        return np.concatenate([(1+slopes).ravel(),(-slopes).ravel(),np.diff(slopes,axis=1).ravel(),np.diff(table[:,1:-1],axis=0).ravel()])
    initial_margin=margins(calls);ref_margin=margins(reference);alpha=0.
    for current,target in zip(initial_margin,ref_margin):
        safety=min(1e-11,max(0.,float(target))*.1)
        if current<safety:
            if target<=current:alpha=math.inf;break
            alpha=max(alpha,float((safety-current)/(target-current)))
    alpha=alpha*1.5+1e-14 if alpha else 0.
    repaired=calls.copy()
    for _ in range(16):
        if not math.isfinite(alpha) or alpha>1e-5:break
        repaired=(1-alpha)*calls+alpha*reference;repaired[:,0]=1.;repaired[:,-1]=0.
        if float(np.min(margins(repaired)))>=0:break
        alpha=max(1e-14,alpha*2)
    feasible=math.isfinite(alpha) and alpha<=1e-5 and float(np.min(margins(repaired)))>=0
    repair={"mixing_weight":alpha if math.isfinite(alpha) else None,"max_normalized_call_shift":float(np.max(np.abs(repaired-calls))),
            "initial_minimum_constraint_margin":float(np.min(initial_margin)),"maximum_mixing_weight":1e-5,
            "reference":"(1-a_i)*intrinsic+a_i*(1-x/X)^X; a_i=.25+.5*(i+1)/(nT+1); fixed training-only support X"}
    result["fit"]["floating_feasibility_mix"]=repair
    if not feasible:
        result["fit"]["reason"]="strict_floating_grid_constraints_failed";return result
    surface={"maturities":times,"strike_ratios":grid,"normalized_calls":repaired.tolist(),"time_interpolation":"sqrt_time","extrapolation":extrap}
    def call_at(t,ratio):
        if ratio>=tail:return 0.
        def row_value(row):
            j=min(nx-2,max(0,bisect.bisect_right(grid,ratio)-1));weight=(ratio-grid[j])/(grid[j+1]-grid[j])
            return (1-weight)*float(row[j])+weight*float(row[j+1])
        if t<times[0]:
            weight=math.sqrt(t/times[0]);return (1-weight)*max(1-ratio,0)+weight*row_value(repaired[0])
        if t>=times[-1]:return row_value(repaired[-1])
        i=bisect.bisect_right(times,t)-1;weight=(math.sqrt(t)-math.sqrt(times[i]))/(math.sqrt(times[i+1])-math.sqrt(times[i]))
        return (1-weight)*row_value(repaired[i])+weight*row_value(repaired[i+1])
    predictions=[]
    for q in quotes:
        normalized=call_at(q["maturity"],q["ratio"])
        model=q["forward"]*q["discount_factor"]*(normalized+(q["ratio"]-1 if q["option"]=="put" else 0))
        predictions.append({"input":q["input"],"id":q["id"],"role":q["role"],"model_price":model,"midpoint":q["mid"],
                            "spread_residual":(model-q["mid"])/q["scale"],"within_bid_ask":q["bid"]-1e-10<=model<=q["ask"]+1e-10})
    def metrics(role):
        selected=[(q,r) for q,r in zip(quotes,predictions) if q["role"]==role or role=="holdout" and q["role"]!="training"]
        n=len(selected)
        return {"count":n,"price_rmse":math.sqrt(math.fsum((r["model_price"]-q["mid"])**2 for q,r in selected)/n) if n else None,
                "spread_rmse":math.sqrt(math.fsum(r["spread_residual"]**2 for q,r in selected)/n) if n else None,
                "max_spread_residual":max((abs(r["spread_residual"]) for q,r in selected),default=None),
                "within_bid_ask_fraction":sum(r["within_bid_ask"] for q,r in selected)/n if n else None}
    scopes={role:metrics(role) for role in ("training","holdout","strike_holdout","whole_expiry_holdout")}
    def gate(scope,prefix):return scope["count"]==0 or scope["spread_rmse"]<=thresholds["max_"+prefix+"_spread_rmse"] and scope["within_bid_ask_fraction"]+1e-12>=thresholds["min_"+prefix+"_within_bid_ask_fraction"]
    trainpass=gate(scopes["training"],"train");holdpass=all(gate(scopes[role],"holdout") for role in ("holdout","strike_holdout","whole_expiry_holdout"))
    accepted=trainpass and holdpass
    slopes=np.diff(repaired,axis=1)/widths
    atoms=np.concatenate([1+slopes[:,:1],np.diff(slopes,axis=1),-slopes[:,-1:]],axis=1)
    certificate={"passed":True,"kind":"piecewise_linear_call_constraints","all_nonnegative_strike_ratios":True,
                 "all_supported_expiries":True,"all_positive_expiries":extrap=="flat_call","minimum_maturity":0.,"maximum_maturity":times[-1] if extrap=="none" else None,
                 "minimum_atom_probability":float(np.min(atoms)),"minimum_calendar_margin":float(np.min(np.diff(repaired[:,1:-1],axis=0))),
                 "maximum_mass_error":float(np.max(np.abs(atoms.sum(axis=1)-1))),"maximum_first_moment_error":float(np.max(np.abs(atoms@np.asarray(grid)-1))),
                 "terminal_support":[0.,tail],"tail_rule":"X=max(2,2*maximum training strike ratio); calls identically zero for x>=X",
                 "calendar_coordinates":"Pointwise normalized calls at the same K/F. Explicit F/DF curves supplied by users are not certified.",
                 "proof_scope":"Slope bounds and monotone slope jumps define nonnegative mean-one atomic distributions. Common-grid pointwise calendar order and positive sqrt-time mixtures preserve these constraints for every supported maturity and strike.",
                 "density_convention":"Atomic distribution: smooth density and gamma are undefined; knot probabilities and one-sided slopes are the native evaluator's outputs."}
    result.update(accepted=accepted,converged=True,surface=surface,certificate=certificate,quote_fits=predictions)
    result["fit"].update(scopes,accepted=accepted,converged=True,training_passed=trainpass,holdout_passed=holdpass,
                         reason="hierarchical_optimal_and_price_gates_passed" if accepted else "training_price_gate_failed" if not trainpass else "heldout_price_gate_failed",
                         construction={"training_expiries":times,"training_ratio_count":len(ratios),"grid_knots":nx,"tail":tail,"time_interpolation":"sqrt_time"})
    return result
