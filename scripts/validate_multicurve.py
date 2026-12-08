"""Independent QuantLib and explicit-product evidence for dated multicurve rates.

No provider calls, credentials or live curve-fit claims. Dates, quotes and
historical fixing receipts used here are explicit synthetic validation fixtures.
Both observation-shift payment weightings are checked separately: QuantLib1.44
annualizes shifted factors by observation days and applies actual coupon accrual.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
from copy import deepcopy
from datetime import datetime,timezone
import hashlib
import json
import math
from pathlib import Path
import platform
import sys
import uuid

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
if (ROOT/".validation-deps").is_dir():sys.path.insert(0,str(ROOT/".validation-deps"))
from scripts.validate_convex_surfaces import Evidence

PRIMARY_SOURCES=[
    "https://www.newyorkfed.org/markets/reference-rates/additional-information-about-reference-rates",
    "https://www.newyorkfed.org/medialibrary/Microsites/arrc/files/2021/users-guide-to-sofr2021-update.pdf",
    "https://www.newyorkfed.org/markets/opolicy/operating_policy_260312a",
    "https://www.sifma.org/news/press-releases/sifma-fixed-income-market-close-recommendations-in-the-u-s-the-u-k-and-japan-for-good-friday-easter-monday-holidays-2026",
    "https://raw.githubusercontent.com/lballabio/QuantLib/v1.44/ql/cashflows/overnightindexedcouponpricer.cpp",
]


@contextmanager
def evaluation_date(value):
    import QuantLib as ql
    previous=ql.Settings.instance().evaluationDate
    ql.Settings.instance().evaluationDate=value
    try:yield
    finally:ql.Settings.instance().evaluationDate=previous


def year_time(valuation,day):
    import QuantLib as ql
    return ql.Actual365Fixed().yearFraction(valuation,day)


def curve_fixture(valuation,rate=.04,slope=.003):
    """Same input nodes, independent QuantLib log-linear discount interpolation."""
    import QuantLib as ql
    dates=[valuation]+[valuation+ql.Period(n,ql.Months) for n in (1,3,6,12,24,36,60)]
    times=[year_time(valuation,d) for d in dates]
    discounts=[math.exp(-(rate+slope*t)*t) for t in times]
    return ql.DiscountCurve(dates,discounts,ql.Actual365Fixed()),{"times":times[1:],"discount_factors":discounts[1:],"extrapolate":False}


def base_coupon(start,end,payment,valuation):
    import QuantLib as ql
    return {"start_time":year_time(valuation,start),"end_time":year_time(valuation,end),
            "payment_time":year_time(valuation,payment),"accrual":ql.Actual360().yearFraction(start,end)}


def ql_overnight_case(valuation,start,end,payment,*,lookback=0,shift=False,lockout=0,weighting="observation_period",fixings=None):
    """Build a native input from independently generated QuantLib daily dates."""
    import QuantLib as ql
    qcurve,ncurve=curve_fixture(valuation,.041,.009)
    index=ql.OvernightIndex("QLREF-ON-"+uuid.uuid4().hex,0,ql.USDCurrency(),ql.Sofr().fixingCalendar(),ql.Actual360(),ql.YieldTermStructureHandle(qcurve))
    for day,rate in (fixings or {}).items():index.addFixing(day,rate)
    coupon=ql.OvernightIndexedCoupon(payment,1e6,start,end,index,1.2,.001,ql.Date(),ql.Date(),ql.Actual360(),False,ql.RateAveraging.Compound,lookback,lockout,shift)
    unshifted=ql.OvernightIndexedCoupon(payment,1e6,start,end,index,1.2,.001,ql.Date(),ql.Date(),ql.Actual360(),False,ql.RateAveraging.Compound,0,0,False)
    interest=list(unshifted.valueDates());interest[0]=start;interest[-1]=end
    result=base_coupon(start,end,payment,valuation)
    result["observation_shift_weighting"]=weighting
    observations=[]
    for i,(fixing_day,applied) in enumerate(zip(coupon.fixingDates(),coupon.dt())):
        observed=index.valueDate(fixing_day);observed_end=index.maturityDate(observed)
        item={"value_start_time":year_time(valuation,interest[i]),"value_end_time":year_time(valuation,interest[i+1]),
              "observation_start_time":year_time(valuation,observed),"observation_end_time":year_time(valuation,observed_end),
              "rate_accrual":ql.Actual360().yearFraction(observed,observed_end),"applied_accrual":applied,
              "fixing_required":fixing_day<valuation,"id":fixing_day.ISO()}
        if fixing_day in (fixings or {}):item.update(fixing=fixings[fixing_day],fixing_available_time=min(0.,year_time(valuation,fixing_day+1)))
        observations.append(item)
    result["observations"]=observations
    # QuantLib annualizes shifted compounding over observation-period days.
    # Extract its unannualized index growth before choosing the payment variant.
    observation_tau=sum(coupon.dt());actual_tau=coupon.accrualPeriod()
    ql_amount=coupon.amount()
    if shift and weighting=="observation_period":
        expected=(ql_amount-1e6*.001*actual_tau)*observation_tau/actual_tau+1e6*.001*actual_tau
    else:expected=ql_amount
    rates=list(coupon.indexFixings())
    factor=math.prod(1+r*alpha for r,alpha in zip(rates,coupon.dt()))
    multiplier=actual_tau/observation_tau if weighting=="interest_period" else 1.
    direct=1e6*(1.2*(factor-1)*multiplier+.001*actual_tau)
    params={"coupon":result,"projection_curve":ncurve,"notional":1e6,"gearing":1.2,"spread":.001}
    return {"params":params,"quantlib_amount":expected,"direct_amount":direct,"raw_quantlib_amount":ql_amount,
            "actual_tau":actual_tau,"observed_tau":observation_tau,"rates":rates,"coupon":coupon,"index":index}


def coupon_from_ql(cashflow,valuation,kind):
    """Convert independent QL cashflow dates, not production schedules."""
    import QuantLib as ql
    cp=ql.as_coupon(cashflow)
    result={"start_time":year_time(valuation,cp.accrualStartDate()),"end_time":year_time(valuation,cp.accrualEndDate()),
            "payment_time":year_time(valuation,cp.date()),"accrual":cp.accrualPeriod()}
    if kind=="overnight":result["forecast_mode"]="telescopic_future"
    elif kind=="term":
        floating=ql.as_floating_rate_coupon(cashflow);index=ql.as_iborindex(floating.index())
        fixing_date=floating.fixingDate();start=index.valueDate(fixing_date);end=index.maturityDate(start)
        result.update(rate_start_time=year_time(valuation,start),rate_end_time=year_time(valuation,end),
                      rate_accrual=index.dayCounter().yearFraction(start,end),fixing_time=year_time(valuation,fixing_date),fixing_required=fixing_date<valuation)
    return result


def instrument_from_ql(swap,valuation,kinds,indices):
    import QuantLib as ql
    legs=[];notional=ql.as_coupon(swap.leg(0)[0]).nominal()
    for i,(kind,index) in enumerate(zip(kinds,indices)):
        leg={"kind":kind,"direction":"pay" if swap.payer(i) else "receive","coupons":[coupon_from_ql(cf,valuation,kind) for cf in swap.leg(i)]}
        cp=ql.as_fixed_rate_coupon(swap.leg(i)[0]) if kind=="fixed" else ql.as_floating_rate_coupon(swap.leg(i)[0])
        if kind=="fixed":leg["rate"]=cp.rate()
        else:leg.update(index=index,spread=cp.spread(),gearing=cp.gearing())
        legs.append(leg)
    return {"notional":notional,"legs":legs}


def ql_bootstrap_fixture():
    """Independent OIS, external-discount term swap and 3M/6M basis helpers."""
    import QuantLib as ql
    valuation=ql.Date(2,1,2026);cal=ql.WeekendsOnly();dc=ql.Actual365Fixed();ac=ql.Actual360()
    tenors=[ql.Period(6,ql.Months),ql.Period(1,ql.Years),ql.Period(2,ql.Years),ql.Period(3,ql.Years)]
    on=ql.OvernightIndex("QLREF-OIS-"+uuid.uuid4().hex,0,ql.USDCurrency(),cal,ac)
    qois=[ql.SimpleQuote(v) for v in (.025,.028,.031,.033)]
    ois=[ql.OISRateHelper(0,t,ql.QuoteHandle(q),on,paymentCalendar=cal,convention=ql.ModifiedFollowing) for t,q in zip(tenors,qois)]
    discount=ql.PiecewiseLogLinearDiscount(valuation,ois,dc);dh=ql.YieldTermStructureHandle(discount)
    three=ql.IborIndex("QLREF-3M-"+uuid.uuid4().hex,ql.Period(3,ql.Months),0,ql.USDCurrency(),cal,ql.ModifiedFollowing,False,ac)
    qthree=[ql.SimpleQuote(v) for v in (.034,.037,.04,.042)]
    helpers3=[ql.SwapRateHelper(ql.QuoteHandle(q),t,cal,ql.Annual,ql.ModifiedFollowing,ac,three,ql.QuoteHandle(),ql.Period(0,ql.Days),dh,0,ql.Pillar.LastRelevantDate,ql.Date(),False,True) for t,q in zip(tenors,qthree)]
    projection3=ql.PiecewiseLogLinearDiscount(valuation,helpers3,dc)
    index3=three.clone(ql.YieldTermStructureHandle(projection3))
    six=ql.IborIndex("QLREF-6M-"+uuid.uuid4().hex,ql.Period(6,ql.Months),0,ql.USDCurrency(),cal,ql.ModifiedFollowing,False,ac)
    qbasis=[ql.SimpleQuote(v) for v in (.0008,.001,.0013,.0015)]
    helpers6=[ql.IborIborBasisSwapRateHelper(ql.QuoteHandle(q),t,0,cal,ql.ModifiedFollowing,False,index3,six,dh,False,True) for t,q in zip(tenors,qbasis)]
    projection6=ql.PiecewiseLogLinearDiscount(valuation,helpers6,dc)
    # Force every lazy curve through its last bootstrap pillar.
    for curve,helpers in ((discount,ois),(projection3,helpers3),(projection6,helpers6)):curve.discount(helpers[-1].pillarDate())
    discount_quotes=[];projection_quotes=[];basis_quotes=[];quote_handles=[]
    for label,helpers,handles,kinds,indices,target in (
        ("OIS",ois,qois,("fixed","overnight"),(None,"USD-SOFR"),discount_quotes),
        ("TERM3M",helpers3,qthree,("fixed","term"),(None,"USD-TERM3M"),projection_quotes),
        ("BASIS6M",helpers6,qbasis,("term","term"),("USD-TERM3M","USD-TERM6M"),basis_quotes)):
        for i,(helper,handle) in enumerate(zip(helpers,handles)):
            identifier=f"{label}/{i}";instrument=instrument_from_ql(helper.swap(),valuation,kinds,indices)
            target.append({"kind":"swap","id":identifier,"pillar_time":year_time(valuation,helper.pillarDate()),
                           "quote":handle.value(),"quote_leg":0,"instrument":instrument,"available_time":0.})
            quote_handles.append((identifier,handle))
    calibration={"discount_quotes":discount_quotes,"discount_projection_indices":["USD-SOFR"],
                 "projection_groups":[{"index":"USD-TERM3M","quotes":projection_quotes},{"index":"USD-TERM6M","quotes":basis_quotes}],
                 "repricing_tolerance":1e-9,"max_iterations":200,"extrapolate":False}
    target=helpers3[-1].swap()
    index3=three.clone(ql.YieldTermStructureHandle(projection3))
    term=ql.VanillaSwap(ql.VanillaSwap.Payer,1e6,target.fixedSchedule(),.039,ac,target.floatingSchedule(),index3,0.,ac,ql.ModifiedFollowing,True)
    term.setPricingEngine(ql.DiscountingSwapEngine(dh))
    term_native=instrument_from_ql(term,valuation,("fixed","term"),(None,"USD-TERM3M"))
    basis=helpers6[-1].swap()
    basis_native=instrument_from_ql(basis,valuation,("term","term"),("USD-TERM3M","USD-TERM6M"))
    basis_native["notional"]=1e6;basis_native["legs"][0]["spread"]=.0004
    def basis_value():
        # Rate helpers intentionally link their own internal curves without
        # observing them, to avoid bootstrap notification loops. Force every
        # lazy dependent curve before valuing a helper's underlying swap.
        for curve in (discount,projection3,projection6):curve.discount(curve.maxDate())
        basis.recalculate()
        scale=1e6/ql.as_coupon(basis.leg(0)[0]).nominal()
        annuity=math.fsum(ql.as_coupon(cf).accrualPeriod()*discount.discount(cf.date()) for cf in basis.leg(0))
        return basis.NPV()*scale-1e6*.0004*annuity
    return {"valuation":valuation,"calibration":calibration,"curves":{"discount":discount,"USD-TERM3M":projection3,"USD-TERM6M":projection6},
            "quote_handles":quote_handles,"helpers":ois+helpers3+helpers6,"term_swap":term,"term_native":term_native,
            "basis_native":basis_native,"basis_value":basis_value}


def overnight_checks(evidence,binary=None):
    import QuantLib as ql
    from quantlab import native,rate_instruments as dated
    def run(params):return native.run("overnight_coupon",params,engine_path=binary)
    valuation=ql.Date(25,3,2026)
    with evaluation_date(valuation):
        cases=[(ql.Date(1,4,2026),ql.Date(7,4,2026)),(ql.Date(1,4,2026),ql.Date(10,4,2026)),
               (ql.Date(30,6,2026),ql.Date(8,7,2026)),(ql.Date(2,4,2026),ql.Date(5,4,2026))]
        for start,end in cases:
            payment=ql.UnitedStates(ql.UnitedStates.GovernmentBond).advance(end,2,ql.Days)
            for lookback,shift,lockout in ((0,False,0),(2,False,0),(2,True,0),(0,False,1),(2,True,1)):
                # Shifted partial boundaries are deliberately unsupported in the
                # dated production adapter; other cases exercise partial ends.
                if shift and not ql.Sofr().fixingCalendar().isBusinessDay(end):continue
                cursor=ql.Sofr().fixingCalendar().adjust(start,ql.Preceding);intervals=0
                while cursor<end:
                    intervals+=1;cursor=ql.Sofr().fixingCalendar().advance(cursor,1,ql.Days)
                if lockout>=intervals:continue
                for weighting in (("observation_period","interest_period") if shift else ("observation_period",)):
                    case=ql_overnight_case(valuation,start,end,payment,lookback=lookback,shift=shift,lockout=lockout,weighting=weighting)
                    row=run(case["params"]);label=f"{start.ISO()}/{end.ISO()}/{lookback}/{shift}/{lockout}/{weighting}"
                    evidence.check("overnight_quantlib_amount",label,row["amount"],case["quantlib_amount"],2e-7,2e-10)
                    evidence.check("overnight_direct_product",label,row["amount"],case["direct_amount"],2e-7,2e-10)
                    evidence.check("overnight_rates_and_weights",label,[o["rate"] for o in row["observations"]],case["rates"],2e-12,2e-10)
                    evidence.check("overnight_shift_scaling",label,row["interest_period_scaling"],case["actual_tau"]/case["observed_tau"] if weighting=="interest_period" else 1.,2e-12,2e-12)
                    # An independently dated production leg must match QL's
                    # actual observation dates and weight vectors too.
                    adapter=dated.overnight_leg(start.ISO(),end.ISO(),12,valuation_time="2026-03-25T15:00:00Z",index="USD-SOFR",spread=.001,gearing=1.2,
                                              lookback_days=lookback,observation_shift=shift,observation_shift_weighting=weighting,lockout_days=lockout,
                                              compress_future=False,adjust_accrual_dates=False,payment_lag=2,payment_lag_anchor="unadjusted_end")
                    cp=adapter["leg"]["coupons"][0]
                    fields=("value_start_time","value_end_time","observation_start_time","observation_end_time","rate_accrual","applied_accrual")
                    evidence.check("dated_observations_quantlib",label,[[o[k] for k in fields] for o in cp["observations"]],[[o[k] for k in fields] for o in case["params"]["coupon"]["observations"]],2e-13,2e-12)
                    evidence.check("dated_payment_lag_quantlib",label,cp["payment_time"],case["params"]["coupon"]["payment_time"],2e-13,2e-12)
                    evidence.check("dated_coupon_amount",label,run(dict(case["params"],coupon=cp))["amount"],case["quantlib_amount"],2e-7,2e-10)
        # Plain future compounding may telescope, even when its payment is later.
        case=ql_overnight_case(valuation,ql.Date(1,4,2026),ql.Date(10,4,2026),ql.Date(14,4,2026))
        compressed=deepcopy(case["params"]);compressed["coupon"].pop("observations");compressed["coupon"]["forecast_mode"]="telescopic_future"
        evidence.check("telescopic_future_special_case","plain exact projected factor",run(compressed)["amount"],run(case["params"])["amount"],2e-7,2e-10)
        # Missing/late fixes cannot be made into future forecasts by changing
        # fixing_required alone; observation time is independently checked.
        bad=deepcopy(case["params"]);bad["coupon"]["observations"][0].update(fixing=.03,fixing_available_time=.001)
        try:run(bad);rejected=False
        except ValueError:rejected=True
        evidence.check("fixing_guards","future knowledge rejected",rejected,True,0,0)
    valuation=ql.Date(7,4,2026)
    with evaluation_date(valuation):
        calendar=ql.Sofr().fixingCalendar();fixings={}
        for serial in range(ql.Date(18,3,2026).serialNumber(),valuation.serialNumber()):
            day=ql.Date(serial)
            if calendar.isBusinessDay(day):fixings[day]=.028+.00001*(serial%19)
        case=ql_overnight_case(valuation,ql.Date(1,4,2026),ql.Date(10,4,2026),ql.Date(14,4,2026),lookback=2,fixings=fixings)
        row=run(case["params"])
        evidence.check("partial_realized_coupon","mixed observed and forecast QL amount",row["amount"],case["quantlib_amount"],2e-7,2e-10)
        evidence.check("partial_realized_coupon","both portions present",[row["known_fixing_count"]>0,row["projected_observation_count"]>0],[True,True],0,0)
        bad=deepcopy(case["params"])
        first=bad["coupon"]["observations"][0]
        for key in ("fixing","fixing_available_time"):first.pop(key)
        first["fixing_required"]=False
        try:run(bad);rejected=False
        except ValueError:rejected=True
        evidence.check("fixing_guards","historical observation cannot forecast",rejected,True,0,0)


def calendar_and_availability_checks(evidence):
    import QuantLib as ql
    from quantlab import rate_instruments as dated,instruments
    from datetime import date,timedelta
    for name,reference in (("US_SOFR",ql.Sofr().fixingCalendar()),("US_GOVT_SECURITIES",ql.UnitedStates(ql.UnitedStates.GovernmentBond))):
        calendar=dated.rate_calendar(name);first=date(2018,1,1);last=date(2100,12,31)
        selected={first+timedelta(days=n) for n in range(0,(last-first).days+1,29)}
        selected.update(date(2026,1,1)+timedelta(days=n) for n in range(365))
        for day in sorted(selected):
            expected=reference.isBusinessDay(ql.Date(day.day,day.month,day.year))
            evidence.check("projected_calendar_quantlib_parity",name+"/"+day.isoformat(),instruments.is_business_day(day,calendar),expected,0,0)
    evidence.check("official_good_friday_2026","distinct SOFR and trading calendars",[instruments.is_business_day("2026-04-03",dated.rate_calendar("US_SOFR")),instruments.is_business_day("2026-04-03",dated.rate_calendar("US_GOVT_SECURITIES"))],[False,True],0,0)
    # Synthetic receipt identities; these are not claimed historical NYFed
    # original publication times. They test the cutoff algorithm explicitly.
    kwargs={"start":"2026-04-02","end":"2026-04-07","frequency_months":12,"valuation_time":"2026-04-07T15:00:00Z","adjust_accrual_dates":False,"compress_future":False}
    records=[{"index":"USD-SOFR","tenor":"ON","fixing_date":day,"value":value,"available_at":available,
              "source_id":"synthetic_reference","source_reference":"validation-fixture/"+day+"/"+available,"source_verified":True}
             for day,value,available in (("2026-04-02",.03,"2026-04-06T12:00:00Z"),("2026-04-02",.031,"2026-04-07T16:00:00Z"),("2026-04-06",.032,"2026-04-07T12:00:00Z"))]
    original=dated.overnight_leg(**kwargs,fixings=records)
    revised=dated.overnight_leg(**dict(kwargs,valuation_time="2026-04-07T17:00:00Z"),fixings=records)
    def observed(result,day):return next(r["value"] for r in result["fixing_manifest"] if r["fixing_date"]==day)
    evidence.check("dated_fixing_revisions","not backdated to earlier cutoff",[observed(original,"2026-04-02"),observed(revised,"2026-04-02")],[.03,.031],0,0)
    late=deepcopy(records);late[-1]["available_at"]="2026-04-07T16:00:00Z"
    try:dated.overnight_leg(**kwargs,fixings=late);rejected=False
    except ValueError:rejected=True
    evidence.check("dated_fixing_revisions","required late fixing rejected",rejected,True,0,0)
    try:dated.overnight_leg(**kwargs,fixings=[]);rejected=False
    except ValueError:rejected=True
    evidence.check("dated_fixing_revisions","missing required fixing rejected",rejected,True,0,0)


def bootstrap_checks(evidence,binary=None):
    import QuantLib as ql
    from quantlab import native
    def run(method,params):return native.run(method,params,engine_path=binary)
    with evaluation_date(ql.Date(2,1,2026)):
        fixture=ql_bootstrap_fixture();calibration=fixture["calibration"]
        fitted=run("multicurve_bootstrap",calibration)
        evidence.check("ois_term_basis_bootstrap","accepted and residual gate",[fitted["accepted"],fitted["converged"],fitted["max_quote_residual"]<=1e-9],[True]*3,0,0)
        for label,curve in fixture["curves"].items():
            actual=fitted["discount_curve"] if label=="discount" else fitted["projection_curves"][label]
            evidence.check("quantlib_curve_nodes",label,actual["discount_factors"],[curve.discount(t) for t in actual["times"]],7e-10,2e-10)
        evidence.check("ois_term_basis_bootstrap","all twelve scheduled market quotes",len(fitted["quote_repricing"]),12,0,0)
        for helper,row in zip(fixture["helpers"],fitted["quote_repricing"]):
            evidence.check("quantlib_quote_repricing",row["quote_id"],row["repriced_quote"],helper.impliedQuote(),2e-10,2e-9)
        risks={}
        for label,instrument,reference_value in (("term",fixture["term_native"],fixture["term_swap"].NPV),("basis",fixture["basis_native"],fixture["basis_value"])):
            params=dict(instrument,discount_curve=fitted["discount_curve"],projection_curves=fitted["projection_curves"],risk_bump=1e-4)
            priced=run("multicurve_swap",params)
            evidence.check("quantlib_multicurve_instrument_pv",label,priced["pv"],reference_value(),7e-5,2e-9)
            risk=run("multicurve_quote_risk",{"calibration":calibration,"instrument":instrument,"bump":1e-4});risks[label]=risk
            evidence.check("quote_refit_risk","accepted/"+label,[risk["accepted"],risk["converged"]],[True,True],0,0)
            for row,(identifier,handle) in zip(risk["buckets"],fixture["quote_handles"]):
                original=handle.value()
                try:
                    handle.setValue(original-1e-4);down=reference_value()
                    handle.setValue(original+1e-4);up=reference_value()
                finally:handle.setValue(original)
                evidence.check("quantlib_quote_bump_refits",label+"/"+identifier,[row["down_pv"],row["up_pv"],row["pv01_central"]],[down,up,(down-up)/2],1.2e-4,2e-8)
                evidence.check("quote_refit_residuals",label+"/"+identifier,[row["down_max_quote_residual"]<=1e-9,row["up_max_quote_residual"]<=1e-9],[True,True],0,0)
            originals=[h.value() for _,h in fixture["quote_handles"]]
            try:
                for (_,h),q in zip(fixture["quote_handles"],originals):h.setValue(q-1e-4)
                down=reference_value()
                for (_,h),q in zip(fixture["quote_handles"],originals):h.setValue(q+1e-4)
                up=reference_value()
            finally:
                for (_,h),q in zip(fixture["quote_handles"],originals):h.setValue(q)
            evidence.check("quantlib_parallel_quote_refits",label,risk["parallel_quote_pv01"],(down-up)/2,1.2e-4,2e-8)
            evidence.check("quote_refit_risk","bucket aggregation/"+label,risk["sum_bucket_pv01"],sum(row["pv01_central"] for row in risk["buckets"]),1e-10,2e-12)
        # Separate direct zero-curve shifts remain a different sensitivity from
        # recalibrating all discount/projection dependencies to bumped quotes.
        term=fixture["term_swap"];curve=fitted["discount_curve"]
        def shifted_curve(data,shift):
            dates=[fixture["valuation"]]+[fixture["valuation"]+round(365*t) for t in data["times"]]
            factors=[1.]+[df*math.exp(-shift*t) for t,df in zip(data["times"],data["discount_factors"])]
            return ql.DiscountCurve(dates,factors,ql.Actual365Fixed())
        def term_zero_value(discount_shift,projection_shift):
            dc=shifted_curve(fitted["discount_curve"],discount_shift);pc=shifted_curve(fitted["projection_curves"]["USD-TERM3M"],projection_shift)
            index=ql.IborIndex("QLREF-ZERO3M-"+uuid.uuid4().hex,ql.Period(3,ql.Months),0,ql.USDCurrency(),ql.WeekendsOnly(),ql.ModifiedFollowing,False,ql.Actual360(),ql.YieldTermStructureHandle(pc))
            swap=ql.VanillaSwap(ql.VanillaSwap.Payer,1e6,term.fixedSchedule(),.039,ql.Actual360(),term.floatingSchedule(),index,0.,ql.Actual360(),ql.ModifiedFollowing,True)
            swap.setPricingEngine(ql.DiscountingSwapEngine(ql.YieldTermStructureHandle(dc)))
            return swap.NPV()
        zero=run("multicurve_swap",dict(fixture["term_native"],discount_curve=fitted["discount_curve"],projection_curves=fitted["projection_curves"],risk_bump=1e-4))["zero_curve_risk"]
        evidence.check("quantlib_separate_zero_risk","discount",zero["discount_pv01"],(term_zero_value(-1e-4,0)-term_zero_value(1e-4,0))/2,3e-6,2e-8)
        evidence.check("quantlib_separate_zero_risk","projection3M",zero["projection_pv01"]["USD-TERM3M"],(term_zero_value(0,-1e-4)-term_zero_value(0,1e-4))/2,3e-6,2e-8)
        quoted_3m=sum(row["pv01_central"] for row in risks["term"]["buckets"] if row["curve"]=="USD-TERM3M")
        evidence.check("distinct_risk_coordinates","zero-shift is not quote-refit",abs(zero["projection_pv01"]["USD-TERM3M"]-quoted_3m)>1.,True,0,0)
        # Negative zero rates and simple deposits remain legitimate where all
        # discount factors and individual simple accrual factors stay positive.
        for kind in ("zero","deposit"):
            quotes=[]
            for i,(t,rate) in enumerate(zip((.25,1.,3.),(-.02,-.01,.005))):
                q={"kind":kind,"id":f"{kind}/{i}","pillar_time":t,"end_time":t,"quote":rate,"available_time":0.}
                if kind=="deposit":q.update(start_time=0.,accrual=t*365/360)
                quotes.append(q)
            result=run("multicurve_bootstrap",{"discount_quotes":quotes})
            expected=[math.exp(-q["quote"]*q["end_time"]) if kind=="zero" else 1/(1+q["quote"]*q["accrual"]) for q in quotes]
            evidence.check("negative_rates_and_deposits",kind,result["discount_curve"]["discount_factors"],expected,3e-10,2e-10)
        bad=deepcopy(calibration);bad["discount_quotes"][0]["available_time"]=.01
        try:run("multicurve_bootstrap",bad);rejected=False
        except ValueError:rejected=True
        evidence.check("quote_knowledge_guards","future quote unavailable",rejected,True,0,0)
        constrained=dict(calibration,max_iterations=20,repricing_tolerance=1e-12)
        limited=run("multicurve_bootstrap",constrained)
        evidence.check("calibration_budget_rejection","unfinished repricing never accepted",[limited["accepted"],limited["converged"],limited["max_quote_residual"]>limited["repricing_tolerance"]],[False,False,True],0,0)
        try:run("multicurve_quote_risk",{"calibration":constrained,"instrument":fixture["term_native"]});rejected=False
        except ValueError:rejected=True
        evidence.check("calibration_budget_rejection","risk rejects unfinished base refit",rejected,True,0,0)
    # A term rate fixed before valuation is distinct from an overnight history;
    # its full published tenor and availability stay explicit and need no curve.
    valuation=ql.Date(7,4,2026)
    with evaluation_date(valuation):
        calendar=ql.WeekendsOnly();start,end=ql.Date(1,4,2026),ql.Date(1,7,2026)
        schedule=ql.Schedule([start,end],calendar)
        index=ql.IborIndex("QLREF-HIST3M-"+uuid.uuid4().hex,ql.Period(3,ql.Months),2,ql.USDCurrency(),calendar,ql.ModifiedFollowing,False,ql.Actual360())
        index.addFixing(ql.Date(30,3,2026),.035)
        dc,native_curve=curve_fixture(valuation,.03,0.)
        swap=ql.VanillaSwap(ql.VanillaSwap.Payer,1e6,schedule,.02,ql.Actual360(),schedule,index,0.,ql.Actual360(),ql.Following,True)
        swap.setPricingEngine(ql.DiscountingSwapEngine(ql.YieldTermStructureHandle(dc)))
        instrument=instrument_from_ql(swap,valuation,("fixed","term"),(None,"USD-TERM3M"))
        instrument["legs"][1]["coupons"][0].update(fixing=.035,fixing_available_time=-.01)
        params=dict(instrument,discount_curve=native_curve,projection_curves={})
        result=run("multicurve_swap",params)
        evidence.check("historical_term_fixing","QL known tenor coupon without projection",result["pv"],swap.NPV(),3e-7,2e-10)
        bad=deepcopy(params);coupon=bad["legs"][1]["coupons"][0]
        coupon.pop("fixing");coupon.pop("fixing_available_time");coupon["fixing_required"]=False
        try:run("multicurve_swap",bad);rejected=False
        except ValueError:rejected=True
        evidence.check("historical_term_fixing","past fixing date cannot forecast",rejected,True,0,0)


def long_dated_checks(evidence,binary=None):
    import QuantLib as ql
    from quantlab import native,rate_instruments as dated
    valuation=ql.Date(7,12,2026);start=ql.Date(8,12,2026);end=ql.Date(8,12,2076)
    with evaluation_date(valuation):
        args={"valuation_time":"2026-12-07T15:00:00Z","payment_lag":2,"stub":"short_front"}
        floating=dated.overnight_leg(start.ISO(),end.ISO(),12,**args)
        fixed=dated.fixed_leg(start.ISO(),end.ISO(),12,rate=.04,**args)
        curve={"times":[1.,5.,10.,30.,60.],"discount_factors":[math.exp(-.04*t) for t in (1.,5.,10.,30.,60.)]}
        result=native.run("multicurve_swap",{"notional":1e6,"legs":[fixed["leg"],floating["leg"]],"discount_curve":curve,"projection_curves":{"USD-SOFR":"discount"}},engine_path=binary)
        calendar=ql.UnitedStates(ql.UnitedStates.GovernmentBond)
        schedule=ql.Schedule(start,end,ql.Period(1,ql.Years),calendar,ql.ModifiedFollowing,ql.ModifiedFollowing,ql.DateGeneration.Backward,False)
        handle=ql.YieldTermStructureHandle(ql.FlatForward(valuation,.04,ql.Actual365Fixed()))
        swap=ql.OvernightIndexedSwap(ql.OvernightIndexedSwap.Payer,1e6,schedule,.04,ql.Actual360(),ql.Sofr(handle),0.,2,ql.Following,calendar)
        swap.setPricingEngine(ql.DiscountingSwapEngine(handle))
        evidence.check("fifty_year_dated_ois","QL PV with actual two-day payment lag",result["pv"],swap.NPV(),2e-6,2e-10)
        evidence.check("fifty_year_dated_ois","future compression and explicit projection provenance",[len(floating["leg"]["coupons"])==50,all(c.get("forecast_mode")=="telescopic_future" for c in floating["leg"]["coupons"]),"projection" in floating["conventions"]["observation_calendar"]["basis"]],[True]*3,0,0)


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument("--engine",type=Path);args=parser.parse_args()
    import QuantLib as ql
    import numpy as np
    from quantlab import native,rate_instruments
    binary=(args.engine or native.executable()).resolve();evidence=Evidence()
    calendar_and_availability_checks(evidence);overnight_checks(evidence,binary);bootstrap_checks(evidence,binary);long_dated_checks(evidence,binary)
    report={"schema_version":1,"created_utc":datetime.now(timezone.utc).isoformat(),"status":"passed" if not evidence.failed else "failed",
            "checks":evidence.count,"failed":evidence.failed,"groups":evidence.groups,"versions":{"python":platform.python_version(),"quantlib":ql.__version__,"numpy":np.__version__},
            "engine_sha256":hashlib.sha256(binary.read_bytes()).hexdigest(),"reference_script_sha256":hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
            "dated_adapter_sha256":rate_instruments._SOURCE_HASH,"primary_sources":PRIMARY_SOURCES,
            "validation_helper_sha256":hashlib.sha256((ROOT/"scripts"/"validate_convex_surfaces.py").read_bytes()).hexdigest(),
            "limits":["Inputs are synthetic numerical fixtures, not market quotes or historical publication receipts.",
                      "Projected calendar parity with QuantLib is implementation cross-checking, not an official guarantee of future holidays.",
                      "Observation-period and interest-period weighting differ when shifted observation/accrual day counts differ; both are explicitly checked.",
                      "Risk uses deterministic curve refits with historical fixings unchanged; no counterparty, funding, option convexity or stochastic basis model is inferred."]}
    directory=ROOT/".quantlab"/"evidence"/(datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")+"-multicurve-reference-"+uuid.uuid4().hex[:8]);directory.mkdir(parents=True,exist_ok=False)
    path=directory/"multicurve-reference.json";path.write_text(json.dumps(report,indent=2,allow_nan=False)+"\n",encoding="utf-8")
    print(json.dumps({"status":report["status"],"checks":evidence.count,"failed":evidence.failed,"report":str(path)}))
    return 1 if evidence.failed else 0


if __name__=="__main__":raise SystemExit(main())
