"""USD dated calendars, adjusted accruals and no-lookahead fixing inputs."""
from copy import deepcopy
from datetime import date
import math
import unittest

from quantlab import native, rate_instruments as rates


def fixing(day="2026-07-02",value=.05,available="2026-07-06T13:00:00Z",index="USD-SOFR",tenor="ON"):
    return {"index":index,"tenor":tenor,"fixing_date":day,"value":value,"available_at":available,
            "source_id":"verified-fixture","source_reference":"https://example.org/explicit-test-fixture","source_verified":True}


class RateCalendarTests(unittest.TestCase):
    def business(self,calendar,day):return rates._Calendar(calendar).business(date.fromisoformat(day))

    def test_government_trading_and_sofr_value_calendars_differ_from_nyse(self):
        self.assertTrue(self.business("US_GOVT_SECURITIES","2026-04-03"))
        self.assertFalse(self.business("US_SOFR","2026-04-03"))
        self.assertFalse(self.business("US_GOVT_SECURITIES","2026-10-12"))
        self.assertFalse(self.business("US_SOFR","2026-11-11"))
        self.assertTrue(self.business("US_SOFR","2025-01-09"))
        self.assertFalse(self.business("US_SOFR","2018-12-05"))
        self.assertTrue(self.business("US_GOVT_SECURITIES","2027-12-31"))
        self.assertTrue(self.business("US_GOVT_SECURITIES","2023-11-10"))
        with self.assertRaisesRegex(ValueError,"not substitutions"):rates.rate_calendar("NYSE")

    def test_long_horizon_is_labelled_projected_and_custom_overrides_are_auditable(self):
        info=rates.rate_calendar()
        self.assertEqual(info["end"],"2100-12-31")
        self.assertEqual(info["verified_years"],[2026])
        self.assertIn("projection",info["basis"])
        custom=rates.rate_calendar(overrides={"add_holidays":["2056-03-01"],"source":"explicit reviewed test exception"})
        self.assertIn("2056-03-01",custom["holidays"])
        with self.assertRaises(ValueError):rates.rate_calendar(end="2101-01-01")
        with self.assertRaises(ValueError):rates.rate_calendar(overrides={"add_holidays":["2026-12-07"]})


class DatedScheduleTests(unittest.TestCase):
    def test_modified_following_eom_uses_adjusted_accruals_and_independent_payment_lag(self):
        schedule=rates.dated_schedule("2026-01-31","2027-01-31",6,valuation_time="2026-01-02T12:00:00Z",end_of_month=True)
        self.assertEqual(schedule["unadjusted_dates"],["2026-01-31","2026-07-31","2027-01-31"])
        self.assertEqual(schedule["adjusted_dates"],["2026-01-30","2026-07-31","2027-01-29"])
        self.assertEqual(schedule["periods"][0]["accrual"],182/360)
        paid=rates.dated_schedule("2026-04-02","2026-07-02",3,valuation_time="2026-03-30T00:00:00Z")
        self.assertEqual(paid["periods"][0]["payment_date"],"2026-07-07")
        self.assertGreater(paid["periods"][0]["payment_time"],paid["periods"][0]["end_time"])

    def test_front_back_short_long_stubs_and_no_stub_rejection(self):
        args={"valuation_time":"2026-01-02T00:00:00Z"}
        short=rates.dated_schedule("2026-02-15","2027-01-31",6,stub="short_front",**args)
        long=rates.dated_schedule("2026-02-15","2027-01-31",6,stub="long_front",**args)
        self.assertEqual(len(short["periods"]),2);self.assertEqual(len(long["periods"]),1)
        self.assertTrue(short["periods"][0]["stub"]);self.assertTrue(long["periods"][0]["stub"])
        short=rates.dated_schedule("2026-01-15","2026-12-31",6,stub="short_back",**args)
        long=rates.dated_schedule("2026-01-15","2026-12-31",6,stub="long_back",**args)
        self.assertTrue(short["periods"][-1]["stub"]);self.assertEqual(len(long["periods"]),1)
        with self.assertRaisesRegex(ValueError,"stub='none'"):
            rates.dated_schedule("2026-02-15","2027-01-31",6,stub="none",**args)
        anchored=rates.dated_schedule("2026-01-30","2026-07-30",1,stub="none",end_of_month=False,**args)
        self.assertEqual(anchored["unadjusted_dates"][1],"2026-02-28")
        self.assertFalse(any(p["stub"] for p in anchored["periods"]))

    def test_paid_coupons_are_separate_and_valuation_clock_is_not_silently_naive(self):
        result=rates.dated_schedule("2026-01-15","2027-01-15",3,valuation_time="2026-08-01T12:00:00Z")
        self.assertEqual(len(result["excluded_paid_periods"]),2)
        self.assertTrue(all(p["payment_time"]>=0 for p in result["periods"]))
        with self.assertRaisesRegex(ValueError,"timezone"):
            rates.dated_schedule("2026-01-15","2027-01-15",valuation_time="2026-08-01T12:00:00")

    def test_unadjusted_end_payment_lag_anchor_is_explicit(self):
        args={"valuation_time":"2026-03-30T12:00:00Z","adjust_accrual_dates":False}
        adjusted=rates.dated_schedule("2026-04-01","2026-04-05",payment_lag_anchor="adjusted_end",**args)
        unadjusted=rates.dated_schedule("2026-04-01","2026-04-05",payment_lag_anchor="unadjusted_end",**args)
        self.assertEqual(adjusted["periods"][0]["payment_date"],"2026-04-08")
        self.assertEqual(unadjusted["periods"][0]["payment_date"],"2026-04-07")


class OvernightConventionTests(unittest.TestCase):
    def test_weekend_holiday_weights_and_partial_good_friday_boundary(self):
        result=rates.overnight_leg("2026-07-02","2026-07-08",valuation_time="2026-07-01T12:00:00Z",compress_future=False)
        first=result["leg"]["coupons"][0]["observations"][0]
        self.assertEqual(first["rate_accrual"],4/360)
        self.assertEqual(first["applied_accrual"],4/360)
        partial=rates.overnight_leg("2026-04-03","2026-04-06",valuation_time="2026-03-30T12:00:00Z")
        coupon=partial["leg"]["coupons"][0]
        self.assertNotIn("forecast_mode",coupon)
        self.assertEqual(coupon["observations"][0]["rate_accrual"],4/360)
        self.assertEqual(coupon["observations"][0]["applied_accrual"],3/360)
        self.assertEqual(partial["dated_observations"][0]["observations"][0]["observation_start"],"2026-04-02")

    def test_lookback_keeps_value_weights_shift_changes_them_and_variants_are_explicit(self):
        args={"valuation_time":"2026-03-27T12:00:00Z","lookback_days":2,"compress_future":False}
        plain=rates.overnight_leg("2026-04-01","2026-04-07",**args)
        shifted=rates.overnight_leg("2026-04-01","2026-04-07",observation_shift=True,observation_shift_weighting="interest_period",**args)
        p=plain["leg"]["coupons"][0];s=shifted["leg"]["coupons"][0]
        self.assertAlmostEqual(sum(r["applied_accrual"] for r in p["observations"]),6/360)
        self.assertAlmostEqual(sum(r["applied_accrual"] for r in s["observations"]),3/360)
        self.assertEqual(s["observation_shift_weighting"],"interest_period")
        with self.assertRaisesRegex(ValueError,"explicit"):
            rates.overnight_leg("2026-04-01","2026-04-07",observation_shift=True,**args)
        with self.assertRaisesRegex(ValueError,"partial"):
            rates.overnight_leg("2026-04-03","2026-04-06",observation_shift=True,observation_shift_weighting="observation_period",**args)

    def test_lockout_reuses_prior_rate_without_reusing_value_accrual(self):
        result=rates.overnight_leg("2026-04-01","2026-04-09",valuation_time="2026-03-27T12:00:00Z",lockout_days=2)
        rows=result["leg"]["coupons"][0]["observations"]
        self.assertEqual(rows[-1]["id"],rows[-2]["id"])
        self.assertEqual(rows[-1]["id"],rows[-3]["id"])
        self.assertNotEqual(rows[-1]["value_start_time"],rows[-2]["value_start_time"])
        with self.assertRaisesRegex(ValueError,"preceding observation"):
            rates.overnight_leg("2026-04-01","2026-04-02",valuation_time="2026-03-27T12:00:00Z",lockout_days=1)

    def test_future_plain_compression_has_explicit_proof_and_modified_conventions_expand(self):
        compressed=rates.overnight_leg("2026-04-01","2026-04-07",valuation_time="2026-03-27T12:00:00Z")
        self.assertEqual(compressed["leg"]["coupons"][0]["forecast_mode"],"telescopic_future")
        self.assertIn("proof",compressed["dated_observations"][0])
        modified=rates.overnight_leg("2026-04-01","2026-04-07",valuation_time="2026-03-27T12:00:00Z",lookback_days=1)
        self.assertIn("observations",modified["leg"]["coupons"][0])


class FixingAvailabilityTests(unittest.TestCase):
    def overnight(self,records,asof="2026-07-06T14:00:00Z"):
        return rates.overnight_leg("2026-07-02","2026-07-08",valuation_time=asof,fixings=records)

    def test_historical_missing_unverified_unknown_or_late_fixings_fail_closed(self):
        for records in ([],[fixing(available="2026-07-06T15:00:00Z")],[{**fixing(),"source_verified":False}],[{**fixing(),"available_at":None}],[fixing(tenor="3M")]):
            with self.subTest(records=records),self.assertRaisesRegex(ValueError,"Missing verified fixing"):
                self.overnight(records)
        with self.assertRaisesRegex(ValueError,"Missing verified fixing"):
            self.overnight([fixing()],"2026-07-06T12:00:00Z")

    def test_latest_available_revision_selected_without_future_revision_leakage(self):
        records=[fixing(),fixing(value=.051,available="2026-07-06T13:30:00Z"),fixing(value=.099,available="2026-07-06T15:00:00Z")]
        original=deepcopy(records);result=self.overnight(records)
        row=result["leg"]["coupons"][0]["observations"][0]
        self.assertEqual(row["fixing"],.051);self.assertTrue(row["fixing_required"])
        self.assertLess(row["fixing_available_time"],0)
        self.assertEqual(records,original)
        self.assertEqual(result["fixing_manifest"][0]["available_at"],"2026-07-06T13:30:00Z")
        with self.assertRaisesRegex(ValueError,"Ambiguous"):
            self.overnight([fixing(),fixing(value=.051)])

    def test_term_fixings_are_tenor_specific_and_fixing_lag_is_separate_from_payment(self):
        args={"valuation_time":"2026-04-02T14:00:00Z","index":"USD-TERM3M","tenor_months":3,"stub":"none"}
        known=fixing("2026-03-30",.04,"2026-03-30T12:00:00Z",index="USD-TERM3M",tenor="3M")
        result=rates.term_leg("2026-04-01","2026-07-01",fixings=[known],**args)
        coupon=result["leg"]["coupons"][0]
        self.assertEqual(coupon["fixing"],.04)
        self.assertEqual(result["dated_rate_periods"][0]["fixing_date"],"2026-03-30")
        self.assertGreater(coupon["payment_time"],coupon["rate_end_time"])
        with self.assertRaisesRegex(ValueError,"Missing verified fixing"):
            rates.term_leg("2026-04-01","2026-07-01",fixings=[{**known,"tenor":"1M"}],**args)

    def test_term_tenor_preserves_business_end_of_month_after_weekend_adjustment(self):
        result=rates.term_leg("2026-02-28","2026-03-31",1,valuation_time="2026-02-26T12:00:00Z",index="USD-TERM1M",tenor_months=1,fixing_lag=0,end_of_month=True,stub="none")
        period=result["dated_rate_periods"][0]
        self.assertEqual(period["rate_start"],"2026-02-27")
        self.assertEqual(period["rate_end"],"2026-03-31")
        self.assertTrue(period["business_end_of_month_applied"])


@unittest.skipUnless(native.available(),"Native rates engine unavailable")
class DatedNativeIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.curve={"times":[.1,50],"discount_factors":[math.exp(-.04*.1),math.exp(-.04*50)]}
    def price(self,result):
        return native.run("overnight_coupon",{"coupon":result["leg"]["coupons"][0],"projection_curve":self.curve,"notional":1000000})

    def test_plain_future_telescope_matches_expanded_holiday_coupon(self):
        args={"valuation_time":"2026-03-27T12:00:00Z"}
        fast=self.price(rates.overnight_leg("2026-04-01","2026-04-07",**args))
        expanded=self.price(rates.overnight_leg("2026-04-01","2026-04-07",compress_future=False,**args))
        expected=1e6*math.expm1(.04*6/365)
        self.assertAlmostEqual(fast["amount"],expected,places=7)
        self.assertAlmostEqual(fast["amount"],expanded["amount"],places=7)

    def test_both_shift_weighting_variants_match_independent_three_day_product(self):
        args={"valuation_time":"2026-03-27T12:00:00Z","lookback_days":2,"observation_shift":True}
        raw=self.price(rates.overnight_leg("2026-04-01","2026-04-07",observation_shift_weighting="observation_period",**args))
        weighted=self.price(rates.overnight_leg("2026-04-01","2026-04-07",observation_shift_weighting="interest_period",**args))
        self.assertAlmostEqual(raw["amount"],1e6*math.expm1(.04*3/365),places=7)
        self.assertAlmostEqual(weighted["amount"],2*raw["amount"],places=7)

    def test_partial_nonbusiness_boundary_uses_full_fixing_interval_rate(self):
        result=self.price(rates.overnight_leg("2026-04-03","2026-04-06",valuation_time="2026-03-27T12:00:00Z"))
        self.assertAlmostEqual(result["amount"],1e6*math.expm1(.04*4/365)*3/4,places=7)

    def test_partly_realized_holiday_coupon_preserves_known_fixing_then_projects(self):
        result=self.price(rates.overnight_leg("2026-07-02","2026-07-08",valuation_time="2026-07-06T14:00:00Z",fixings=[fixing()]))
        expected=1e6*((1+.05*4/360)*math.exp(.04*2/365)-1)
        self.assertAlmostEqual(result["amount"],expected,places=7)
        self.assertEqual(result["known_fixing_count"],1)


if __name__=="__main__":unittest.main()
