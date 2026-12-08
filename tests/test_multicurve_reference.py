"""Independent QuantLib checks of overnight conventions and curve dependencies."""
from copy import deepcopy
import importlib.util
import math
import unittest

from scripts import validate_multicurve as ref
from quantlab import native,rate_instruments as dated

QUANTLIB_AVAILABLE=importlib.util.find_spec("QuantLib") is not None
NATIVE_AVAILABLE=native.available() and any(item["id"]=="multicurve_bootstrap" for item in native.definitions())


@unittest.skipUnless(QUANTLIB_AVAILABLE,"Optional independent QuantLib runtime is unavailable")
class DatedIndependentReferenceTests(unittest.TestCase):
    def test_projected_calendars_and_actual_fixing_cutoffs(self):
        evidence=ref.Evidence();ref.calendar_and_availability_checks(evidence)
        self.assertEqual(evidence.failed,0,evidence.groups)
        self.assertGreater(evidence.count,2000)

    def test_official_good_friday_2026_calendars_are_distinct(self):
        import QuantLib as ql
        from quantlab import instruments
        day=ql.Date(3,4,2026)
        self.assertFalse(ql.Sofr().fixingCalendar().isBusinessDay(day))
        self.assertTrue(ql.UnitedStates(ql.UnitedStates.GovernmentBond).isBusinessDay(day))
        self.assertFalse(instruments.is_business_day(day.ISO(),dated.rate_calendar("US_SOFR")))
        self.assertTrue(instruments.is_business_day(day.ISO(),dated.rate_calendar("US_GOVT_SECURITIES")))


@unittest.skipUnless(QUANTLIB_AVAILABLE and NATIVE_AVAILABLE,"Build multicurve methods and install optional QuantLib runtime")
class OvernightIndependentReferenceTests(unittest.TestCase):
    def test_overnight_products_and_dated_observations_match_quantlib(self):
        evidence=ref.Evidence();ref.overnight_checks(evidence)
        self.assertEqual(evidence.failed,0,evidence.groups)
        self.assertIn("overnight_quantlib_amount",evidence.groups)
        self.assertIn("dated_payment_lag_quantlib",evidence.groups)

    def test_shift_weighting_variants_differ_when_day_counts_differ(self):
        import QuantLib as ql
        with ref.evaluation_date(ql.Date(25,3,2026)):
            raw=ref.ql_overnight_case(ql.Date(25,3,2026),ql.Date(1,4,2026),ql.Date(7,4,2026),ql.Date(9,4,2026),lookback=2,shift=True,weighting="observation_period")
            weighted=deepcopy(raw["params"]);weighted["coupon"]["observation_shift_weighting"]="interest_period"
            raw_result=native.run("overnight_coupon",raw["params"])
            weighted_result=native.run("overnight_coupon",weighted)
            self.assertAlmostEqual(raw["observed_tau"]*2,raw["actual_tau"])
            spread_amount=1e6*.001*raw["actual_tau"]
            self.assertAlmostEqual(weighted_result["amount"]-spread_amount,2*(raw_result["amount"]-spread_amount),places=7)
            self.assertAlmostEqual(weighted_result["amount"],raw["raw_quantlib_amount"],places=6)
            missing=deepcopy(raw["params"]);missing["coupon"].pop("observation_shift_weighting")
            with self.assertRaises(ValueError):native.run("overnight_coupon",missing)

    def test_lookback_no_shift_is_not_a_telescoping_observation_product(self):
        import QuantLib as ql
        with ref.evaluation_date(ql.Date(25,3,2026)):
            case=ref.ql_overnight_case(ql.Date(25,3,2026),ql.Date(1,4,2026),ql.Date(7,4,2026),ql.Date(9,4,2026),lookback=2)
            row=native.run("overnight_coupon",case["params"])
            shifted=deepcopy(case["params"])
            for o in shifted["coupon"]["observations"]:o["applied_accrual"]=o["rate_accrual"]
            changed=native.run("overnight_coupon",shifted)
            self.assertGreater(abs(row["amount"]-changed["amount"]),100.)

    def test_fully_fixed_coupon_needs_no_projection_curve(self):
        coupon={"start_time":-.02,"end_time":-.01,"payment_time":.01,"accrual":.01*365/360,
                "observations":[{"value_start_time":-.02,"value_end_time":-.01,"observation_start_time":-.02,"observation_end_time":-.01,
                                 "rate_accrual":.01*365/360,"applied_accrual":.01*365/360,"fixing_required":True,"fixing":.031,"fixing_available_time":-.005}]}
        result=native.run("overnight_coupon",{"coupon":coupon,"notional":1e6})
        self.assertAlmostEqual(result["amount"],1e6*.031*coupon["accrual"],places=7)
        self.assertEqual(result["known_fixing_count"],1)
        self.assertEqual(result["projected_observation_count"],0)
        missing=deepcopy(coupon);missing["observations"][0].pop("fixing");missing["observations"][0].pop("fixing_available_time")
        with self.assertRaises(ValueError):native.run("overnight_coupon",{"coupon":missing})

    def test_nonpositive_daily_growth_factor_rejects(self):
        coupon={"start_time":-.5,"end_time":0.,"payment_time":.01,"accrual":.5,"observation_shift_weighting":"observation_period",
                "observations":[{"value_start_time":-.5,"value_end_time":0.,"observation_start_time":-.5,"observation_end_time":0.,
                                 "rate_accrual":.5,"applied_accrual":.5,"fixing_required":True,"fixing":-3.,"fixing_available_time":-.4}]}
        with self.assertRaises(ValueError):native.run("overnight_coupon",{"coupon":coupon})


@unittest.skipUnless(QUANTLIB_AVAILABLE and NATIVE_AVAILABLE,"Build multicurve methods and install optional QuantLib runtime")
class MulticurveIndependentReferenceTests(unittest.TestCase):
    def test_ois_term_basis_bootstraps_pv_and_all_quote_refits(self):
        evidence=ref.Evidence();ref.bootstrap_checks(evidence)
        self.assertEqual(evidence.failed,0,evidence.groups)
        self.assertIn("quantlib_quote_bump_refits",evidence.groups)
        self.assertIn("quantlib_separate_zero_risk",evidence.groups)

    def test_independent_term_quote_pillars_include_index_maturities(self):
        import QuantLib as ql
        with ref.evaluation_date(ql.Date(2,1,2026)):
            fixture=ref.ql_bootstrap_fixture()
            for group in fixture["calibration"]["projection_groups"]:
                for quote in group["quotes"]:
                    last=max(c.get("rate_end_time",c["end_time"]) for leg in quote["instrument"]["legs"] for c in leg["coupons"])
                    self.assertLessEqual(last,quote["pillar_time"]+1e-12)

    def test_fifty_year_dated_ois_matches_quantlib_with_payment_lag(self):
        import QuantLib as ql
        valuation=ql.Date(7,12,2026);start=ql.Date(8,12,2026);end=ql.Date(8,12,2076)
        with ref.evaluation_date(valuation):
            args={"valuation_time":"2026-12-07T15:00:00Z","payment_lag":2,"stub":"short_front"}
            floating=dated.overnight_leg(start.ISO(),end.ISO(),12,**args)
            fixed=dated.fixed_leg(start.ISO(),end.ISO(),12,rate=.04,**args)
            curve={"times":[1.,5.,10.,30.,60.],"discount_factors":[math.exp(-.04*t) for t in (1.,5.,10.,30.,60.)]}
            result=native.run("multicurve_swap",{"notional":1e6,"legs":[fixed["leg"],floating["leg"]],"discount_curve":curve,"projection_curves":{"USD-SOFR":"discount"}})
            calendar=ql.UnitedStates(ql.UnitedStates.GovernmentBond)
            schedule=ql.Schedule(start,end,ql.Period(1,ql.Years),calendar,ql.ModifiedFollowing,ql.ModifiedFollowing,ql.DateGeneration.Backward,False)
            handle=ql.YieldTermStructureHandle(ql.FlatForward(valuation,.04,ql.Actual365Fixed()))
            swap=ql.OvernightIndexedSwap(ql.OvernightIndexedSwap.Payer,1e6,schedule,.04,ql.Actual360(),ql.Sofr(handle),0.,2,ql.Following,calendar)
            swap.setPricingEngine(ql.DiscountingSwapEngine(handle))
            self.assertAlmostEqual(result["pv"],swap.NPV(),places=5)
            self.assertEqual(len(floating["leg"]["coupons"]),50)
            self.assertTrue(all(c.get("forecast_mode")=="telescopic_future" for c in floating["leg"]["coupons"]))
            self.assertIn("projection",floating["conventions"]["observation_calendar"]["basis"])

    def test_future_quote_and_stale_dependency_input_reject(self):
        import QuantLib as ql
        with ref.evaluation_date(ql.Date(2,1,2026)):
            fixture=ref.ql_bootstrap_fixture();bad=deepcopy(fixture["calibration"])
            bad["discount_quotes"][0]["available_time"]=1e-6
            with self.assertRaises(ValueError):native.run("multicurve_bootstrap",bad)
            bad=deepcopy(fixture["calibration"]);bad["projection_groups"].reverse()
            with self.assertRaises(ValueError):native.run("multicurve_bootstrap",bad)


if __name__=="__main__":unittest.main()
