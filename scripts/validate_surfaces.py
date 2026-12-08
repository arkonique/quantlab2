"""Independent finite SSVI checks; SciPy integration and optional QuantLib prices.

No market-data API or credentials are used. Numerical checks complement, rather
than replace, the global sufficient conditions of Gatheral and Jacquier.
"""
from __future__ import annotations

import argparse
import cmath
from datetime import datetime,timezone
import hashlib
import json
import math
from pathlib import Path
import platform
import sys
import uuid

ROOT=Path(__file__).resolve().parent.parent
sys.path.insert(0,str(ROOT))
if (ROOT/".validation-deps").is_dir():sys.path.insert(0,str(ROOT/".validation-deps"))
PRIMARY="https://arxiv.org/pdf/1204.0646"


def eta_cap(rho,gamma):
    if not -1<rho<1 or not 0<=gamma<=.5:raise ValueError("Require |rho|<1 and gamma in [0,.5]")
    a=1-2*gamma
    maximum=1. if a==0 else math.exp(a*math.log(a)-(1+a)*math.log1p(a))
    return min(4/(1+abs(rho)),2/math.sqrt((1+abs(rho))*maximum)),maximum


def modified_phi(theta,eta,gamma):
    if theta<=0 or eta<0 or not 0<=gamma<=.5:raise ValueError("Invalid modified SSVI inputs")
    return eta*math.exp(-gamma*math.log(theta)-(1-gamma)*math.log1p(theta))


def ssvi_reference(theta,k,rho,eta,gamma):
    """Analytic scalar reference; price/integral checks use independent paths."""
    phi=modified_phi(theta,eta,gamma)
    x=phi*k;s=math.hypot(x+rho,math.sqrt(1-rho*rho))
    h=1+rho*x+s
    wk=.5*theta*phi*(rho+(x+rho)/s)
    wkk=.5*theta*phi*phi*(1-rho*rho)/(s*s*s)
    w=.5*theta*h
    ratio=(1-gamma)/(1+theta)
    wtheta=.5*(1+(1+rho*x)/s+ratio*x*(rho+(x+rho)/s))
    g=(1-k*wk/(2*w))**2-.25*wk*wk*(1/w+.25)+.5*wkk
    return {"w":w,"wk":wk,"wkk":wkk,"wtheta":wtheta,"g":g,"phi":phi}


def complex_variance(theta,k,rho,eta,gamma):
    """Separate direct complex implementation for complex-step derivatives."""
    phi=eta/(theta**gamma*(1+theta)**(1-gamma))
    return theta/2*(1+rho*phi*k+cmath.sqrt((phi*k+rho)**2+1-rho*rho))


def theta_reference(maturities,variances,maturity,extrapolation="flat_forward_variance"):
    if len(maturities)!=len(variances) or not maturities or maturity<0:raise ValueError("Invalid ATM curve")
    if any(t<=0 for t in maturities) or any(v<=0 for v in variances) or any(a>=b for a,b in zip(maturities,maturities[1:])) or any(a>b for a,b in zip(variances,variances[1:])):
        raise ValueError("ATM total variance must be positive and nondecreasing on increasing maturities")
    if extrapolation not in {"none","flat_forward_variance"}:raise ValueError("Unknown extrapolation policy")
    points=[0.]+list(maturities);values=[0.]+list(variances)
    slopes=[(b-a)/(t-s) for s,t,a,b in zip(points,points[1:],values,values[1:])]
    tail=slopes[-1]
    if maturity>points[-1]:
        if extrapolation=="none":raise ValueError("Maturity exceeds declared curve support")
        return {"theta":values[-1]+tail*(maturity-points[-1]),"slope_left":tail,"slope_right":tail,"at_knot":False}
    for index,t in enumerate(points):
        if maturity==t:
            left=slopes[index-1] if index else None
            right=slopes[index] if index<len(slopes) else (tail if extrapolation=="flat_forward_variance" else None)
            return {"theta":values[index],"slope_left":left,"slope_right":right,"at_knot":True}
    for index,(a,b) in enumerate(zip(points,points[1:])):
        if a<maturity<b:
            slope=slopes[index]
            return {"theta":values[index]+slope*(maturity-a),"slope_left":slope,"slope_right":slope,"at_knot":False}
    raise AssertionError("Unreachable ATM curve case")


def black_reference(forward,strike,discount,total_variance,option="call"):
    """Stable Black value using SciPy log-CDF and expm1, independent of C++."""
    from scipy.special import log_ndtr
    if min(forward,strike,discount)<=0 or total_variance<0 or option not in {"call","put"}:raise ValueError("Invalid forward option inputs")
    if total_variance==0:return discount*max((forward-strike)*(1 if option=="call" else -1),0.)
    root=math.sqrt(total_variance);k=math.log(strike/forward)
    d1=-k/root+root/2;d2=d1-root
    if option=="call":a=math.log(forward)+float(log_ndtr(d1));b=math.log(strike)+float(log_ndtr(d2))
    else:a=math.log(strike)+float(log_ndtr(-d2));b=math.log(forward)+float(log_ndtr(-d1))
    if a<-745:return 0.
    return discount*math.exp(a)*(-math.expm1(min(b-a,0.)))


def surface_price(forward,strike,discount,theta,rho,eta,gamma,option="call"):
    return black_reference(forward,strike,discount,ssvi_reference(theta,math.log(strike/forward),rho,eta,gamma)["w"],option)


def forward_greeks_reference(forward,strike,discount,theta,rho,eta,gamma,option="call"):
    from scipy.special import ndtr
    r=ssvi_reference(theta,math.log(strike/forward),rho,eta,gamma)
    root=math.sqrt(r["w"]);d1=-math.log(strike/forward)/root+root/2
    density=math.exp(-d1*d1/2)/math.sqrt(2*math.pi)
    black_delta=discount*(float(ndtr(d1))-(option=="put"))
    black_gamma=discount*density/(forward*root)
    return {"delta":black_delta-discount*density*r["wk"]/(2*root),"gamma":black_gamma*r["g"],
            "fixed_black_delta":black_delta,"fixed_black_gamma":black_gamma}


def log_density(k,theta,rho,eta,gamma):
    r=ssvi_reference(theta,k,rho,eta,gamma)
    if r["g"]<=0:raise ValueError("Reference density is nonpositive")
    d2=-k/math.sqrt(r["w"])-math.sqrt(r["w"])/2
    return math.log(r["g"])-.5*d2*d2-.5*math.log(2*math.pi*r["w"])


def density_integrals(theta,rho,eta,gamma,*,strike_ratio=1.):
    """Integrate risk-neutral log-density over the whole real line.

    A k/sqrt(theta) transform resolves short-expiry peaks. Payoff/log-moment
    evaluation stays in logs so deep integration wings do not overflow exp(k).
    """
    from scipy.integrate import quad
    scale=math.sqrt(theta)
    def kernel(z,moment=0):
        k=z*scale;value=log_density(k,theta,rho,eta,gamma)+moment*k+math.log(scale)
        return math.exp(value) if value>-745 else 0.
    mass,mass_error=quad(lambda z:kernel(z),-math.inf,math.inf,epsabs=2e-9,epsrel=2e-9,limit=350)
    moment,moment_error=quad(lambda z:kernel(z,1),-math.inf,math.inf,epsabs=2e-9,epsrel=2e-9,limit=350)
    log_strike=math.log(strike_ratio)
    def payoff(z):
        k=z*scale
        if k<=log_strike:return 0.
        log_payoff=k+math.log(-math.expm1(log_strike-k))
        value=log_density(k,theta,rho,eta,gamma)+log_payoff+math.log(scale)
        return math.exp(value) if value>-745 else 0.
    call,call_error=quad(payoff,log_strike/scale,math.inf,epsabs=2e-9,epsrel=2e-9,limit=350)
    return {"mass":mass,"first_moment":moment,"normalized_call":call,"quadrature_errors":[mass_error,moment_error,call_error]}


class Checks:
    def __init__(self):self.groups={}
    def check(self,group,case,actual,expected,atol=1e-9,rtol=1e-8):
        import numpy as np
        a,b=np.asarray(actual,dtype=float),np.asarray(expected,dtype=float)
        if a.shape!=b.shape:raise ValueError("Reference shape mismatch: "+group+":"+case)
        absolute=float(np.max(np.abs(a-b),initial=0))
        allowed=atol+rtol*np.abs(b)
        ratio=float(np.max(np.abs(a-b)/np.maximum(allowed,np.finfo(float).tiny),initial=0))
        passed=bool(np.all(np.isfinite(a)) and np.all(np.isfinite(b)) and np.all(np.abs(a-b)<=allowed))
        record=self.groups.setdefault(group,{"checks":0,"failed":0,"maximum_absolute_error":0.,"maximum_tolerance_ratio":0.,"tolerances":[],"failures":[]})
        record["checks"]+=1;record["failed"]+=not passed
        record["maximum_absolute_error"]=max(record["maximum_absolute_error"],absolute)
        record["maximum_tolerance_ratio"]=max(record["maximum_tolerance_ratio"],ratio)
        tolerance={"absolute":atol,"relative":rtol}
        if tolerance not in record["tolerances"]:record["tolerances"].append(tolerance)
        if not passed and len(record["failures"])<30:record["failures"].append({"case":case,"actual":a.tolist(),"reference":b.tolist()})


def reference_checks(checks):
    import numpy as np
    from scipy.optimize import minimize_scalar
    from scipy.special import ndtr
    for gamma in (0.,.1,.25,.49,.5):
        for rho in (-.95,0.,.8):
            cap,maximum=eta_cap(rho,gamma);a=1-2*gamma
            found=minimize_scalar(lambda logtheta:-math.exp(a*logtheta-(1+a)*float(np.logaddexp(0,logtheta))),bounds=(-50,50),method="bounded")
            checks.check("global_supremum_derivation",f"{rho}/{gamma}",-found.fun,maximum,1e-10,1e-8)
            eta=.65*cap
            for theta in (.0001,.04,.8,10.):
                for k in (-3.,-.2,0.,.4,3.):
                    result=ssvi_reference(theta,k,rho,eta,gamma)
                    h=1e-25
                    checks.check("complex_step_variance_derivatives",f"wk/{rho}/{gamma}/{theta}/{k}",result["wk"],complex_variance(theta,k+1j*h,rho,eta,gamma).imag/h,2e-10,2e-8)
                    checks.check("complex_step_variance_derivatives",f"wtheta/{rho}/{gamma}/{theta}/{k}",result["wtheta"],complex_variance(theta+1j*h,k,rho,eta,gamma).imag/h,2e-9,2e-8)
                    checks.check("positive_density_calendar",f"{rho}/{gamma}/{theta}/{k}",[result["g"]>=-1e-12,result["wtheta"]>=-1e-12],[True,True],0,0)
    for index,(theta,rho,gamma) in enumerate(((.0001,-.5,.5),(.04,-.7,.25),(.8,0.,0.),(3.,.6,.5))):
        cap,_=eta_cap(rho,gamma);eta=.5*cap
        for strike_ratio in (.7,1.,1.4):
            integrated=density_integrals(theta,rho,eta,gamma,strike_ratio=strike_ratio)
            theoretical=surface_price(1,strike_ratio,1,theta,rho,eta,gamma)
            checks.check("density_full_line_integral",f"{index}/{strike_ratio}",[integrated["mass"],integrated["first_moment"],integrated["normalized_call"]],[1,1,theoretical],2e-7,2e-6)
        for k in (-.4,0.,.5):
            x=math.exp(k);r=ssvi_reference(theta,k,rho,eta,gamma)
            h=x*1e-4
            f=lambda strike:surface_price(1,strike,1,theta,rho,eta,gamma)
            density_fd=(f(x+h)-2*f(x)+f(x-h))/(h*h)
            density=math.exp(log_density(k,theta,rho,eta,gamma))/x
            checks.check("independent_strike_price_curvature",f"{index}/{k}",density_fd,density,2e-6,2e-4)
            root=math.sqrt(r["w"]);d2=-k/root-root/2
            cdf=1-float(ndtr(d2))+math.exp(-d2*d2/2)/math.sqrt(2*math.pi)*r["wk"]/(2*root)
            cdf_fd=1+(f(x+h)-f(x-h))/(2*h)
            checks.check("independent_numerical_cdf",f"{index}/{k}",cdf_fd,cdf,2e-7,2e-5)
    for rho,gamma in ((-.7,.25),(.4,.5)):
        eta=.6*eta_cap(rho,gamma)[0]
        for k in (-.4,0.,.5):
            theta=.06;forward=113.;strike=forward*math.exp(k);discount=.94;h=forward*2e-4
            f=lambda fwd:surface_price(fwd,strike,discount,theta,rho,eta,gamma)
            fm2,fm1,f0,fp1,fp2=[f(forward+offset*h) for offset in (-2,-1,0,1,2)]
            delta=(fm2-8*fm1+8*fp1-fp2)/(12*h)
            gamma_fd=(-fp2+16*fp1-30*f0+16*fm1-fm2)/(12*h*h)
            analytical=forward_greeks_reference(forward,strike,discount,theta,rho,eta,gamma)
            checks.check("smile_repricing_forward_greeks",f"{rho}/{gamma}/{k}",[delta,gamma_fd],[analytical["delta"],analytical["gamma"]],2e-7,3e-5)


def synthetic_quotes(surface,maturities,*,spread=.02):
    quotes=[]
    for maturity in maturities:
        theta=theta_reference(surface["maturities"],surface["atm_total_variances"],maturity,surface["extrapolation"])["theta"]
        forward=100*math.exp(.02*maturity);discount=math.exp(-.03*maturity)
        for index,k in enumerate((-.25,-.12,0.,.12,.25)):
            strike=forward*math.exp(k);option="put" if k<0 else "call"
            price=surface_price(forward,strike,discount,theta,surface["rho"],surface["eta"],surface["gamma"],option)
            quotes.append({"id":f"{maturity}/{index}","maturity":maturity,"forward":forward,"discount_factor":discount,"strike":strike,
                           "option":option,"bid":max(0.,price-spread/2),"ask":price+spread/2})
    return quotes


def native_checks(checks,binary):
    import numpy as np
    from scipy.special import ndtr
    from quantlab import native
    try:
        import QuantLib as ql
    except ImportError:ql=None
    def run(method,params):return native.run(method,params,engine_path=binary)
    maturities=[.1,.5,2.,5.];variances=[.004,.028,.10,.30]
    query_times=[0.,1e-8,.05,.1,.3,.5,1.,2.,3.,5.,7.,30.,1000.]
    strikes=[-50.,-20.,-5.,-1.,-.2,0.,.3,1.,5.,20.,50.]
    for rho in (-.95,-.4,0.,.6,.95):
        for gamma in (0.,.25,.5):
            eta=.7*eta_cap(rho,gamma)[0]
            surface={"rho":rho,"eta":eta,"gamma":gamma,"maturities":maturities,"atm_total_variances":variances,"extrapolation":"flat_forward_variance"}
            queries=[{"maturity":t,"forward":113.,"discount_factor":.93,"log_moneyness":k,"option":option}
                     for t in query_times for k in strikes for option in ("call","put")]
            result=run("ssvi_surface",{"surface":surface,"queries":queries})
            certificate=result["certificate"]
            checks.check("native_global_certificate",f"{rho}/{gamma}",[certificate["passed"],certificate["all_real_log_moneyness"],certificate["all_positive_expiries"]],[True]*3,0,0)
            checks.check("native_global_certificate",f"M/{rho}/{gamma}",certificate["M_gamma"],eta_cap(rho,gamma)[1],1e-13,1e-12)
            for index,(query,row) in enumerate(zip(queries,result["evaluations"])):
                label=f"{rho}/{gamma}/{query['maturity']}/{query['log_moneyness']}/{query['option']}"
                t,k=query["maturity"],query["log_moneyness"];f,df=query["forward"],query["discount_factor"];strike=f*math.exp(k)
                if t==0:
                    checks.check("native_expiry_limit",label,row["price"],df*max((f-strike)*(1 if query["option"]=="call" else -1),0.),1e-9,1e-12)
                    checks.check("native_expiry_limit",label+"/undefined",[row["terminal_density"] is None,row["forward_gamma_frozen_surface"] is None],[True,True],0,0)
                    continue
                curve=theta_reference(maturities,variances,t)
                reference=ssvi_reference(curve["theta"],k,rho,eta,gamma)
                checks.check("native_variance_derivatives",label,[row["total_variance"],row["w_k"],row["w_kk"],row["w_theta"],row["g"]],
                             [reference[key] for key in ("w","wk","wkk","wtheta","g")],1e-9,2e-9)
                checks.check("native_black_prices_scipy",label,row["price"],black_reference(f,strike,df,reference["w"],query["option"]),1e-8,2e-12)
                if ql is not None and abs(k)<=5 and index%2==0:
                    value=ql.blackFormula(ql.Option.Call if query["option"]=="call" else ql.Option.Put,strike,f,math.sqrt(reference["w"]),df)
                    checks.check("native_black_prices_quantlib",label,row["price"],value,1e-9,2e-11)
                expected_density=math.exp(log_density(k,curve["theta"],rho,eta,gamma)) if log_density(k,curve["theta"],rho,eta,gamma)>-745 else 0.
                checks.check("native_density_units",label,[row["terminal_density"]*strike,row["normalized_density"]*math.exp(k),row["log_moneyness_density"],row["strike_gamma"]*strike/df],
                             [expected_density]*4,1e-8,2e-8)
                checks.check("native_density_calendar_signs",label,[row["g"]>=-1e-12,row["w_theta"]>=-1e-12,row["digital_call_probability"]>=-1e-12,row["digital_call_probability"]<=1+1e-12],[True]*4,0,0)
                slopes=[curve["slope_left"],curve["slope_right"]]
                checks.check("native_one_sided_time_derivatives",label,[row["w_maturity_derivative_left"],row["w_maturity_derivative_right"]],
                             [reference["wtheta"]*slope for slope in slopes],1e-8,2e-9)
                greek=forward_greeks_reference(f,strike,df,curve["theta"],rho,eta,gamma,query["option"])
                checks.check("native_labeled_forward_greeks",label,[row["forward_delta_frozen_surface"],row["forward_gamma_frozen_surface"],row["forward_delta_fixed_black_vol"],row["forward_gamma_fixed_black_vol"]],
                             [greek[key] for key in ("delta","gamma","fixed_black_delta","fixed_black_gamma")],1e-9,2e-8)
                lower=df*max((f-strike)*(1 if query["option"]=="call" else -1),0.);upper=df*(f if query["option"]=="call" else strike)
                checks.check("native_price_bounds",label,lower-1e-10*max(1.,upper)<=row["price"]<=upper+1e-10*max(1.,upper),True,0,0)
            # Paired call/put normalized parity is stable even for exp(50) puts.
            rows=result["evaluations"]
            for index in range(0,len(rows),2):
                call,put=rows[index:index+2];scale=.93*max(113.,call["strike"])
                checks.check("native_put_call_parity",str(index)+f"/{rho}/{gamma}",(call["price"]-put["price"]-.93*(113.-call["strike"]))/scale,0.,1e-12,0)
            # Dense normalized calendar monotonicity, including outside nodes.
            dense_t=np.unique(np.r_[np.geomspace(1e-7,1000,180),maturities])
            for k in (-4.,-.5,0.,.7,4.):
                w=[ssvi_reference(theta_reference(maturities,variances,float(t))["theta"],k,rho,eta,gamma)["w"] for t in dense_t]
                prices=[black_reference(1.,math.exp(k),1.,variance) for variance in w]
                checks.check("dense_calendar_normalized",f"{rho}/{gamma}/{k}",[bool(np.min(np.diff(w))>=-1e-11),bool(np.min(np.diff(prices))>=-1e-11)],[True,True],0,0)
    # Native Greeks are independently checked by repricing through SciPy, not by
    # comparing a second copy of the same analytic Greek formula alone.
    surface={"rho":-.65,"eta":.7,"gamma":.25,"maturities":maturities,"atm_total_variances":variances,"extrapolation":"flat_forward_variance"}
    for t in (.3,.75,3.):
        theta=theta_reference(maturities,variances,t)["theta"]
        for k in (-.4,0.,.5):
            f,df=97.,.95;strike=f*math.exp(k);h=f*2e-4
            query={"maturity":t,"forward":f,"discount_factor":df,"strike":strike}
            row=run("ssvi_surface",{"surface":surface,"queries":[query]})["evaluations"][0]
            values=[surface_price(f+offset*h,strike,df,theta,surface["rho"],surface["eta"],surface["gamma"]) for offset in (-2,-1,0,1,2)]
            a,b,c,d,e=values;delta=(a-8*b+8*d-e)/(12*h);gamma=(-e+16*d-30*c+16*b-a)/(12*h*h)
            checks.check("native_greeks_independent_repricing",f"{t}/{k}",[row["forward_delta_frozen_surface"],row["forward_gamma_frozen_surface"]],[delta,gamma],2e-7,3e-5)
    # Rejection tests are numerical contracts; no feasible projection is mistaken
    # for an accepted fit to contradictory market observations.
    bad_surface=dict(surface,maturities=[.5,1.],atm_total_variances=[.08,.0225])
    rejected=False
    try:run("ssvi_surface",{"surface":bad_surface,"queries":[{"maturity":.75,"forward":100.,"discount_factor":1.,"strike":100.}]})
    except ValueError:rejected=True
    checks.check("negative_calendar_rejected","explicit total-variance inversion",rejected,True,0,0)
    bad_quotes=[]
    for t,theta in ((.5,.08),(1.,.0225)):
        for i,k in enumerate((-.2,-.1,0.,.1,.2)):
            strike=100*math.exp(k);price=black_reference(100,strike,1,theta)
            bad_quotes.append({"id":f"bad/{t}/{i}","maturity":t,"forward":100.,"discount_factor":1.,"strike":strike,"bid":max(price-.001,0.),"ask":price+.001})
    failed=run("ssvi_calibrate",{"quotes":bad_quotes,"starts":2,"max_iterations":120,"extrapolation":"flat_forward_variance"})
    checks.check("negative_calendar_fit_not_accepted","incompatible quote bands",[failed["accepted"],failed["fit"]["training_passed"]],[False,False],0,0)
    training_surface={"rho":-.35,"eta":.6,"gamma":.25,"maturities":[.25,.5,2.],"atm_total_variances":[.015,.03,.12],"extrapolation":"flat_forward_variance"}
    quotes=synthetic_quotes(training_surface,[.25,.5,1.,2.])
    parameters={"quotes":quotes,"holdout_expiries":[1.],"extrapolation":"flat_forward_variance","starts":3,"max_iterations":180,"max_evaluations":20000}
    first=run("ssvi_calibrate",parameters)
    checks.check("positive_calibration_control","training and independent whole-expiry holdout",[first["accepted"],first["fit"]["converged"],first["fit"]["training_passed"],first["fit"]["holdout_passed"]],[True]*4,0,0)
    checks.check("positive_calibration_control","reported local training Jacobian",first["fit"]["conditioning"]["available"],True,0,0)
    changed=json.loads(json.dumps(quotes))
    for quote in changed:
        if quote["maturity"]==1.:
            price=black_reference(quote["forward"],quote["strike"],quote["discount_factor"],.12,quote["option"])
            quote["bid"]=max(0.,price-.01);quote["ask"]=price+.01
    second=run("ssvi_calibrate",dict(parameters,quotes=changed))
    checks.check("whole_expiry_holdout_no_leakage","training nodes",first["surface"]["maturities"],[.25,.5,2.],0,0)
    for field in ("rho","eta","gamma","atm_total_variances"):
        checks.check("whole_expiry_holdout_no_leakage",field,first["surface"][field],second["surface"][field],0,0)
    checks.check("whole_expiry_holdout_no_leakage","training objective",first["fit"]["objective"],second["fit"]["objective"],0,0)
    checks.check("whole_expiry_holdout_independent_gate","held-out changed prices",[second["accepted"],second["fit"]["holdout_passed"]],[False,False],0,0)
    checks.check("whole_expiry_holdout_role","all rows in held-out expiry",[row["role"]=="whole_expiry_holdout" for row in first["quote_fits"] if row["input"]["maturity"]==1.],[True]*5,0,0)
    # Boundary families are not covered by a single typical smile: flat Black
    # eta=0, maximum allowed gamma, near-wing/curvature caps and almost perfect
    # skew correlation all need finite, nonnegative density evaluations.
    for rho,gamma,fraction in ((0.,0.,0.),(-.999,.0,.999),(.999,.5,.999)):
        eta=fraction*eta_cap(rho,gamma)[0]
        boundary=dict(surface,rho=rho,eta=eta,gamma=gamma)
        queries=[{"maturity":t,"forward":100.,"discount_factor":.97,"log_moneyness":k}
                 for t in (1e-12,.1,2.,1000.) for k in (-50.,-5.,0.,5.,50.)]
        rows=run("ssvi_surface",{"surface":boundary,"queries":queries})["evaluations"]
        for query,row in zip(queries,rows):
            theta=theta_reference(maturities,variances,query["maturity"])["theta"]
            expected=ssvi_reference(theta,query["log_moneyness"],rho,eta,gamma)
            label=f"{rho}/{gamma}/{query['maturity']}/{query['log_moneyness']}"
            checks.check("native_boundary_families",label,[row["g"],row["w_theta"],row["total_variance"]],[expected["g"],expected["wtheta"],expected["w"]],2e-7,2e-7)
            checks.check("native_boundary_families",label+"/signs",[row["g"]>=-1e-10,row["w_theta"]>=-1e-10,row["terminal_density"]>=0],[True]*3,0,0)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reference-only",action="store_true",help="Run independent mathematics without the native integration sweep")
    parser.add_argument("--engine",type=Path)
    args=parser.parse_args()
    import numpy as np
    import scipy
    from quantlab import native
    try:
        import QuantLib as ql
    except ImportError:ql=None
    checks=Checks();reference_checks(checks)
    binary=(args.engine or native.executable()).resolve()
    if not args.reference_only:native_checks(checks,binary)
    failed=sum(record["failed"] for record in checks.groups.values())
    report={"schema_version":1,"created_utc":datetime.now(timezone.utc).isoformat(),"status":"passed" if not failed else "failed",
            "checks":sum(record["checks"] for record in checks.groups.values()),"failed":failed,"reference_only":args.reference_only,
            "versions":{"python":platform.python_version(),"numpy":np.__version__,"scipy":scipy.__version__,"quantlib":ql.__version__ if ql is not None else None},
            "engine_sha256":hashlib.sha256(binary.read_bytes()).hexdigest() if not args.reference_only else None,
            "reference_script_sha256":hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),"groups":checks.groups,
            "mathematical_basis":{"primary_url":PRIMARY,"sections":["2.1","2.2","4","5.3"],
                "parameterization":"phi=eta/(theta^gamma*(1+theta)^(1-gamma)); constant rho; gamma in [0,.5]",
                "calendar_ratio":"(theta*phi)'/phi=(1-gamma)/(1+theta)",
                "global_supremum":"a=1-2gamma; sup theta*phi^2=eta^2*a^a/(1+a)^(1+a), limit M=1 when a=0; sup theta*phi=eta",
                "sufficient_eta_cap":"min(4/(1+abs(rho)),2/sqrt((1+abs(rho))*M))",
                "scope":"Proportional dividends/deterministic forward normalization, same log-forward moneyness; not raw fixed-strike calls with changing forward/discount.",
                "time_smoothness":"Piecewise-linear monotone theta has derivative knots: left/right derivatives reported separately; monotonicity still holds.",
                "greek_dynamics":"Frozen SSVI parameters/ATM curve under forward changes; adjusted smile Greeks differ from fixed-Black-volatility Greeks and are not a calibrated hedge-dynamics model."},
            "limits":["Theorem-derived sufficient conditions support global model claims; finite numerical sweeps are compatibility checks, not a global numerical proof.",
                      "Quadrature truncation/error estimates and finite-difference tolerances are reported evidence, not exact mathematical certificates.",
                      "No live prices, API credentials or economic fit claims are established by synthetic reference fixtures."]}
    destination=ROOT/".quantlab"/"evidence"/(datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")+"-surface-reference-"+uuid.uuid4().hex[:8])
    destination.mkdir(parents=True,exist_ok=False)
    path=destination/"surface-reference.json"
    path.write_text(json.dumps(report,indent=2,allow_nan=False)+"\n",encoding="utf-8")
    print(json.dumps({"status":report["status"],"checks":report["checks"],"failed":failed,"report":str(path)}))
    return 1 if failed else 0


if __name__=="__main__":raise SystemExit(main())
