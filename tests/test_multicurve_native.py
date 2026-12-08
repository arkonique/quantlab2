"""Direct cashflow/product benchmarks for explicit fixing-aware curve methods."""
import copy
import math
import unittest

from quantlab import native


def curve(rate=.04):
    times=[.01,.1,.5,1,2,3]
    return {"times":times,"discount_factors":[math.exp(-rate*t) for t in times],"extrapolate":False}


def coupon(start,end,accrual=None,payment=None):
    return {"start_time":start,"end_time":end,"payment_time":end+.01 if payment is None else payment,"accrual":end-start if accrual is None else accrual}


def term_leg(index,maturity,tenor,direction,spread=0,rate=.05):
    coupons=[]
    for j in range(round(maturity/tenor)):
        start,end=j*tenor,(j+1)*tenor
        coupons.append(dict(coupon(start,end),rate_start_time=start,rate_end_time=end,rate_accrual=tenor,fixing_time=start,fixing_required=False))
    return {"kind":"term","index":index,"direction":direction,"spread":spread,"coupons":coupons}


def ois(maturity,fixed=0):
    base=coupon(0,maturity)
    return {"notional":1,"legs":[{"kind":"fixed","direction":"pay","rate":fixed,"coupons":[base]},
            {"kind":"overnight","direction":"receive","index":"SOFR","coupons":[dict(base,forecast_mode="telescopic_future",observation_shift_weighting="observation_period")]}]}


def calibration_fixture():
    discount=[{"kind":"zero","id":"short","pillar_time":.1,"end_time":.1,"quote":.04,"available_time":0}]
    for t in (.5,1,2):
        discount.append({"kind":"swap","id":f"OIS-{t}","pillar_time":t+.01,"quote":math.expm1(.04*t)/t,"available_time":0,"quote_leg":0,"instrument":ois(t)})
    term3=[{"kind":"deposit","id":f"3M-{t}","pillar_time":t,"start_time":0,"end_time":t,"accrual":t,"quote":math.expm1(.05*t)/t,"available_time":0} for t in (.25,.5,1,2)]
    term6=[{"kind":"deposit","id":"6M-short","pillar_time":.5,"start_time":0,"end_time":.5,"accrual":.5,"quote":math.expm1(.055*.5)/.5,"available_time":0}]
    for t in (1,2):
        ann3=sum(.25*math.exp(-.04*(j*.25+.01)) for j in range(1,round(t/.25)+1))
        ann6=sum(.5*math.exp(-.04*(j*.5+.01)) for j in range(1,round(t/.5)+1))
        spread=(math.expm1(.05*.25)/.25*ann3-math.expm1(.055*.5)/.5*ann6)/ann6
        basis={"notional":1,"legs":[term_leg("TERM3M",t,.25,"pay"),term_leg("TERM6M",t,.5,"receive")]}
        term6.append({"kind":"swap","id":f"basis-{t}","pillar_time":t,"quote":spread,"available_time":0,"quote_leg":1,"instrument":basis})
    return {"discount_quotes":discount,"discount_projection_indices":["SOFR"],"projection_groups":[{"index":"TERM3M","quotes":term3},{"index":"TERM6M","quotes":term6}],"repricing_tolerance":1e-9}


@unittest.skipUnless(native.available(),"Build native engine first")
class OvernightCouponTests(unittest.TestCase):
    def known(self):
        a,b,c=-4/365,-1/365,0
        observations=[{"value_start_time":a,"value_end_time":b,"observation_start_time":a,"observation_end_time":b,"rate_accrual":3/360,"applied_accrual":3/360,"fixing_required":True,"fixing":.04,"fixing_available_time":-2/365},
                      {"value_start_time":b,"value_end_time":c,"observation_start_time":b,"observation_end_time":c,"rate_accrual":1/360,"applied_accrual":1/360,"fixing_required":True,"fixing":.05,"fixing_available_time":-.00001}]
        return dict(coupon(a,c,4/360,.01),observations=observations,observation_shift_weighting="observation_period")

    def test_known_weekend_weight_product_without_any_projection_curve(self):
        result=native.run("overnight_coupon",{"coupon":self.known(),"notional":1000000,"gearing":1.2,"spread":.001})
        factor=(1+.04*3/360)*(1+.05/360)
        self.assertAlmostEqual(result["compound_factor"],factor,places=14)
        self.assertAlmostEqual(result["amount"],1000000*(1.2*(factor-1)+.001*4/360),places=8)
        self.assertEqual(result["known_fixing_count"],2)
        self.assertEqual(result["projected_observation_count"],0)

    def test_future_lookback_weights_shift_rescaling_and_lockout(self):
        obs=[{"value_start_time":.1,"value_end_time":.105,"observation_start_time":.09,"observation_end_time":.093,"rate_accrual":3/360,"applied_accrual":3/360,"fixing_required":False},
             {"value_start_time":.105,"value_end_time":.11,"observation_start_time":.093,"observation_end_time":.1,"rate_accrual":7/360,"applied_accrual":7/360,"fixing_required":False}]
        base=dict(coupon(.1,.11,4/360),observations=obs,observation_shift_weighting="observation_period")
        r=native.run("overnight_coupon",{"coupon":base,"projection_curve":curve(.05)})
        expected=math.expm1(.05*(.1-.09))
        self.assertAlmostEqual(r["amount"],1e6*expected,places=8)
        shifted=copy.deepcopy(base);shifted["observation_shift_weighting"]="interest_period"
        q=native.run("overnight_coupon",{"coupon":shifted,"projection_curve":curve(.05)})
        self.assertAlmostEqual(q["amount"],r["amount"]*.4,places=9)
        self.assertAlmostEqual(q["interest_period_scaling"],.4)
        missing=copy.deepcopy(base);missing.pop("observation_shift_weighting")
        with self.assertRaisesRegex(ValueError,"must be explicit"):
            native.run("overnight_coupon",{"coupon":missing,"projection_curve":curve()})
        lock=copy.deepcopy(base);lock["observations"][1].update(observation_start_time=.09,observation_end_time=.093,rate_accrual=3/360)
        result=native.run("overnight_coupon",{"coupon":lock,"projection_curve":curve(.05)})
        rate=math.expm1(.05*.003)/(3/360)
        self.assertAlmostEqual(result["compound_return"],(1+rate*3/360)*(1+rate*7/360)-1,places=13)

    def test_partial_nonbusiness_end_uses_full_observation_rate_interval(self):
        obs={"value_start_time":.1,"value_end_time":.1+3/365,"observation_start_time":.1,"observation_end_time":.1+4/365,"rate_accrual":4/360,"applied_accrual":3/360,"fixing_required":False}
        c=dict(coupon(.1,.1+3/365,3/360),observations=[obs])
        result=native.run("overnight_coupon",{"coupon":c,"projection_curve":curve(.045)})
        self.assertAlmostEqual(result["amount"],1e6*math.expm1(.045*4/365)*.75,places=8)

    def test_telescopic_identity_payment_lag_and_negative_rates(self):
        c=dict(coupon(.1,.6),forecast_mode="telescopic_future")
        for rate in (.04,-.02):
            result=native.run("overnight_coupon",{"coupon":c,"projection_curve":curve(rate)})
            self.assertAlmostEqual(result["amount"],1e6*math.expm1(rate*.5),places=8)
        c["start_time"]=-.01
        with self.assertRaisesRegex(ValueError,"requires future start"):
            native.run("overnight_coupon",{"coupon":c,"projection_curve":curve()})

    def test_missing_late_fixing_required_flags_and_unknown_fields_fail_closed(self):
        for change in ("missing","late","past_unrequired","badbool","unknown"):
            c=self.known()
            if change in {"missing","past_unrequired"}:
                c["observations"][0].pop("fixing");c["observations"][0].pop("fixing_available_time")
                if change=="past_unrequired":c["observations"][0]["fixing_required"]=False
            elif change=="late":c["observations"][0]["fixing_available_time"]=.01
            elif change=="badbool":c["observations"][0]["fixing_required"]="false"
            else:c["observations"][0]["fixed_rate"]=.04
            with self.subTest(change=change),self.assertRaises(ValueError):
                native.run("overnight_coupon",{"coupon":c,"projection_curve":curve()})


@unittest.skipUnless(native.available(),"Build native engine first")
class MultiCurveTests(unittest.TestCase):
    def test_payment_lag_dual_curve_valuation_and_term_known_fixing(self):
        fixed=coupon(.1,.35,.25,.4)
        floating=dict(fixed,rate_start_time=.1,rate_end_time=.35,rate_accrual=.25,fixing_time=-.01,fixing_required=True,fixing=.047,fixing_available_time=-.005)
        p={"notional":1e6,"discount_curve":curve(.04),"projection_curves":{"TERM3M":curve(.08)},"legs":[{"kind":"fixed","direction":"pay","rate":.04,"coupons":[fixed]},{"kind":"term","direction":"receive","index":"TERM3M","spread":.001,"coupons":[floating]}],"risk_bump":.0001}
        result=native.run("multicurve_swap",p)
        self.assertAlmostEqual(result["pv"],1e6*(.048-.04)*.25*math.exp(-.04*.4),places=8)
        self.assertEqual(result["zero_curve_risk"]["projection_pv01"]["TERM3M"],0)
        missing=copy.deepcopy(p);missing["legs"][1]["coupons"][0].pop("fixing");missing["legs"][1]["coupons"][0].pop("fixing_available_time")
        with self.assertRaisesRegex(ValueError,"historical term fixing"):
            native.run("multicurve_swap",missing)

    def test_settled_cashflows_and_time_zero_policy(self):
        fixed=coupon(-.1,0,.1,0)
        floating=dict(fixed,rate_start_time=-.1,rate_end_time=0,rate_accrual=.1,fixing_time=-.1,fixing_required=True,fixing=.05,fixing_available_time=-.09)
        p={"notional":100,"discount_curve":curve(),"legs":[{"kind":"fixed","direction":"pay","rate":.04,"coupons":[fixed]},{"kind":"term","direction":"receive","index":"TERM","coupons":[floating]}]}
        self.assertEqual(native.run("multicurve_swap",p)["pv"],0)
        self.assertAlmostEqual(native.run("multicurve_swap",dict(p,include_todays_cashflows=True))["pv"],.1)

    def test_discount_term_and_basis_bootstrap_recovers_independent_flat_curves(self):
        c=calibration_fixture();result=native.run("multicurve_bootstrap",c)
        self.assertTrue(result["converged"])
        self.assertTrue(result["accepted"])
        self.assertLess(result["max_quote_residual"],1e-9)
        for output,rate in ((result["discount_curve"],.04),(result["projection_curves"]["TERM3M"],.05),(result["projection_curves"]["TERM6M"],.055)):
            for time,df in zip(output["times"],output["discount_factors"]):
                self.assertAlmostEqual(df,math.exp(-rate*time),places=8)
        self.assertEqual(result["projection_curves"]["SOFR"],result["discount_curve"])
        self.assertTrue(all(abs(q["residual"])<=1e-9 for q in result["quote_repricing"]))
        self.assertTrue(all(abs(q["quote_sensitivity_to_log_discount"])>1e-10 for q in result["quote_repricing"]))

    def test_full_quote_refit_risk_buckets_and_parallel_consistency(self):
        calibration=calibration_fixture()
        instrument={"notional":1e6,"legs":[term_leg("TERM3M",1.5,.25,"pay"),term_leg("TERM6M",1.5,.5,"receive",spread=.001)]}
        result=native.run("multicurve_quote_risk",{"calibration":calibration,"instrument":instrument,"bump":.0001})
        self.assertTrue(result["accepted"])
        self.assertEqual(len(result["buckets"]),11)
        self.assertEqual({r["curve"] for r in result["buckets"]},{"discount","TERM3M","TERM6M"})
        for row in result["buckets"]:
            self.assertAlmostEqual(row["pv01_central"],(row["down_pv"]-row["up_pv"])/2,places=12)
            self.assertLessEqual(row["down_max_quote_residual"],1e-9)
            self.assertLessEqual(row["up_max_quote_residual"],1e-9)
        self.assertAlmostEqual(result["sum_bucket_pv01"],result["parallel_quote_pv01"],delta=.001)

    def test_unavailable_quote_and_unidentified_pillar_rejected(self):
        c=calibration_fixture();c["discount_quotes"][0]["available_time"]=.01
        with self.assertRaisesRegex(ValueError,"unavailable"):
            native.run("multicurve_bootstrap",c)
        fixed=coupon(.1,.2,.1,.21)
        term=dict(fixed,rate_start_time=.1,rate_end_time=.2,rate_accrual=.1,fixing_time=-.1,fixing_required=True,fixing=.04,fixing_available_time=-.05)
        trade={"notional":1,"legs":[{"kind":"fixed","direction":"pay","rate":0,"coupons":[fixed]},{"kind":"term","direction":"receive","index":"known","coupons":[term]}]}
        c={"discount_quotes":[{"kind":"swap","id":"unidentified","pillar_time":.21,"quote":.04,"quote_leg":0,"instrument":trade,"available_time":0}]}
        with self.assertRaisesRegex(ValueError,"does not identify"):
            native.run("multicurve_bootstrap",c)


if __name__=="__main__":
    unittest.main()
