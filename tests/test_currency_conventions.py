"""Major-currency conventions and distinct local date/fixing contracts."""
from datetime import date
import math
import unittest

from quantlab import native, rate_conventions, rate_instruments as rates


def observation(day,value=.03,available=None,index="CAD-CORRA"):
    return {"fixing_date":day,"value":value,"available_at":available or day+"T16:00:00Z",
        "index":index,"tenor":"ON","source_id":"synthetic-verified-reference",
        "source_reference":"https://example.org/currency-reference","source_verified":True}


class CurrencyProfilesTests(unittest.TestCase):
    def test_eight_explicit_currency_templates_retain_day_count_and_local_calendar(self):
        expected={"USD":("USD-SOFR","ACT/360"),"EUR":("EUR-ESTR","ACT/360"),
            "GBP":("GBP-SONIA","ACT/365F"),"JPY":("JPY-TONA","ACT/365F"),
            "CHF":("CHF-SARON","ACT/360"),"CAD":("CAD-CORRA","ACT/365F"),
            "AUD":("AUD-AONIA","ACT/365F"),"NZD":("NZD-NZIONA","ACT/365F")}
        self.assertEqual(set(rate_conventions.SUPPORTED_CURRENCIES),set(expected))
        for currency,(index,day_count) in expected.items():
            with self.subTest(currency=currency):
                profile=rates.rate_profile(currency)
                self.assertEqual(profile["currency"],currency);self.assertEqual(profile["index"],index)
                self.assertEqual(profile["day_count"],day_count)
                self.assertIn("not a legal confirmation",profile["template_basis"])
                self.assertIn("source_references",profile)
        rates.rate_profile("CAD")["source_references"].append("mutation")
        self.assertNotIn("mutation",rates.rate_profile("CAD")["source_references"])

    def test_invalid_currency_and_conflicting_currency_or_benchmark_are_rejected(self):
        for bad in ("cad","CNY",False,None):
            with self.assertRaisesRegex(ValueError,"currency"):rates.rate_profile(bad)
        for index in ("USD-SOFR","DECLARED-USD-TERM3M","CAD-SONIA","CAD-JPY-BASIS"):
            with self.subTest(index=index),self.assertRaises(ValueError):
                rates.overnight_leg("2026-06-01","2026-06-08",currency="CAD",index=index,valuation_time="2026-05-29T16:00:00Z")

    def test_custom_declared_index_and_legacy_usd_term_identity_are_retained(self):
        self.assertEqual(rate_conventions.check_index_currency("DECLARED-USD-TERM3M","USD"),"DECLARED-USD-TERM3M")
        custom=rates.overnight_leg("2026-06-01","2026-06-08",currency="CAD",index="DECLARED-CUSTOM",valuation_time="2026-05-29T16:00:00Z")
        self.assertEqual(custom["leg"]["index"],"DECLARED-CUSTOM")
        self.assertEqual(custom["conventions"]["currency"],"CAD")

    def test_known_reference_compounding_basis_cannot_be_relabelled(self):
        args={"currency":"CAD","valuation_time":"2026-05-29T16:00:00Z","overnight_day_count":"ACT/360"}
        with self.assertRaisesRegex(ValueError,"reference-index definition"):
            rates.overnight_leg("2026-06-01","2026-06-08",**args)
        custom=rates.overnight_leg("2026-06-01","2026-06-08",index="DECLARED-CAD-OVERNIGHT",**args)
        self.assertEqual(custom["conventions"]["overnight_day_count"],"ACT/360")


class CurrencyCalendarTests(unittest.TestCase):
    def business(self,name,day):return rates._Calendar(name).business(date.fromisoformat(day))

    def test_corra_uses_toronto_banking_not_tsx_or_us_holidays(self):
        for day in ("2026-02-16","2026-08-03","2026-09-30","2026-11-11"):
            self.assertFalse(self.business("CAD_TORONTO",day),day)
        self.assertTrue(self.business("CAD_TORONTO","2026-04-06"))
        self.assertTrue(self.business("CAD_TORONTO","2026-07-03"))
        self.assertFalse(self.business("US_SOFR","2026-07-03"))

    def test_target_has_no_substitute_boxing_day_and_closes_may_day(self):
        self.assertFalse(self.business("EUR_TARGET","2026-05-01"))
        self.assertTrue(self.business("EUR_TARGET","2026-12-28"))
        self.assertFalse(self.business("GBP_LONDON","2026-12-28"))

    def test_london_known_exception_dates_and_regional_scope(self):
        for day in ("2020-05-08","2022-06-02","2022-06-03","2022-09-19","2023-05-08"):
            self.assertFalse(self.business("GBP_LONDON",day),day)
        self.assertTrue(self.business("GBP_LONDON","2020-05-04"))
        self.assertTrue(self.business("GBP_LONDON","2022-05-30"))
        self.assertTrue(self.business("GBP_LONDON","2026-11-30"))

    def test_japan_golden_week_imperial_olympic_and_citizen_holidays(self):
        for day in ("2019-04-30","2019-05-01","2019-05-02","2019-10-22","2020-07-23","2020-07-24","2021-08-09","2026-05-06","2026-09-22"):
            self.assertFalse(self.business("JPY_TOKYO",day),day)
        self.assertTrue(self.business("JPY_TOKYO","2020-10-12"))
        self.assertTrue(self.business("JPY_TOKYO","2026-04-03"))

    def test_swiss_currency_holidays_have_no_monday_substitution(self):
        self.assertFalse(self.business("CHF_ZURICH","2026-05-14"))
        self.assertFalse(self.business("CHF_ZURICH","2026-05-25"))
        self.assertTrue(self.business("CHF_ZURICH","2026-08-03"))
        self.assertTrue(self.business("CHF_ZURICH","2026-12-28"))

    def test_sydney_declared_anzac_substitutes_are_year_specific(self):
        self.assertFalse(self.business("AUD_SYDNEY","2026-04-27"))
        self.assertFalse(self.business("AUD_SYDNEY","2027-04-26"))
        self.assertTrue(self.business("AUD_SYDNEY","2032-04-26"))
        self.assertFalse(self.business("AUD_SYDNEY","2026-08-03"))

    def test_nzbd_regime_removes_regional_anniversaries_and_keeps_matariki(self):
        self.assertEqual(rates.rate_profile("NZD")["calendar"],"NZD_NZFMA")
        for day in ("2026-01-19","2026-01-26"):
            self.assertTrue(self.business("NZD_NZFMA",day),day)
        for day in ("2025-01-20","2025-01-27"):
            self.assertFalse(self.business("NZD_NZFMA",day),day)
        self.assertFalse(self.business("NZD_WELLINGTON","2026-01-19"))
        self.assertFalse(self.business("NZD_NZFMA","2026-07-10"))
        self.assertEqual(rates.rate_calendar("NZD_NZFMA")["end"],"2052-12-31")
        with self.assertRaisesRegex(ValueError,"2052"):rates.rate_calendar("NZD_NZFMA",end="2053-01-01")

    def test_projected_calendar_and_sourced_overrides_are_explicit(self):
        info=rates.rate_calendar("CAD_TORONTO",overrides={"add_holidays":["2050-06-03"],"source":"explicit reviewed future exception"})
        self.assertIn("2050-06-03",info["holidays"])
        self.assertIn("projection",info["basis"])
        self.assertEqual(info["verified_years"],[])
        with self.assertRaisesRegex(ValueError,"source"):
            rates.rate_calendar("CAD_TORONTO",overrides={"add_holidays":["2050-06-03"]})

    def test_japan_century_projection_is_bounded_instead_of_invented(self):
        info=rates.rate_calendar("JPY_TOKYO")
        self.assertEqual(info["end"],"2099-12-31")
        with self.assertRaisesRegex(ValueError,"2099"):
            rates.rate_calendar("JPY_TOKYO",end="2100-01-01")


class CurrencyLegTests(unittest.TestCase):
    def test_cad_actual365_weights_and_holiday_payment_dates(self):
        args={"currency":"CAD","valuation_time":"2026-06-29T16:00:00Z","compress_future":False}
        result=rates.overnight_leg("2026-06-30","2026-07-02",**args)
        row=result["leg"]["coupons"][0]["observations"][0]
        self.assertEqual(row["rate_accrual"],2/365)
        self.assertEqual(result["leg"]["coupons"][0]["accrual"],2/365)
        self.assertEqual(result["leg"]["index"],"CAD-CORRA")
        self.assertEqual(result["schedule"]["periods"][0]["payment_date"],"2026-07-06")

    def test_all_currency_future_coupon_amounts_match_expanded_telescopic_identity(self):
        curve={"times":[.05,1,2],"discount_factors":[math.exp(-.03*t) for t in (.05,1,2)]}
        for currency in rate_conventions.SUPPORTED_CURRENCIES:
            with self.subTest(currency=currency):
                args={"currency":currency,"valuation_time":"2026-05-01T12:00:00Z","payment_lag":0,"business_day":"unadjusted"}
                # June2-June9 is business-bounded in every supported template.
                expanded=rates.overnight_leg("2026-06-02","2026-06-09",compress_future=False,**args)
                compressed=rates.overnight_leg("2026-06-02","2026-06-09",compress_future=True,**args)
                self.assertEqual(compressed["leg"]["coupons"][0]["forecast_mode"],"telescopic_future")
                results=[native.run("overnight_coupon",{"coupon":leg["leg"]["coupons"][0],"projection_curve":curve}) for leg in (expanded,compressed)]
                self.assertAlmostEqual(results[0]["amount"],results[1]["amount"],places=8)

    def test_realized_corra_weekend_amount_uses365_and_fixed_schedules_follow_profile(self):
        fixing=observation("2026-06-26",available="2026-06-29T14:00:00Z")
        result=rates.overnight_leg("2026-06-26","2026-06-29",currency="CAD",valuation_time="2026-06-30T16:00:00Z",fixings=[fixing],include_paid=True,payment_lag=0)
        coupon=result["leg"]["coupons"][0]
        native_result=native.run("overnight_coupon",{"coupon":coupon,"notional":1000000})
        self.assertAlmostEqual(native_result["amount"],1000000*.03*3/365,places=9)
        fixed=rates.fixed_leg("2026-06-26","2026-06-29",currency="CAD",valuation_time="2026-06-25T16:00:00Z",rate=.03)
        self.assertEqual(fixed["leg"]["coupons"][0]["accrual"],3/365)

    def test_term_rate_accrual_is_currency_specific_and_can_be_explicit(self):
        args={"currency":"CAD","index":"DECLARED-CAD-TERM","tenor_months":3,"valuation_time":"2026-05-01T12:00:00Z"}
        result=rates.term_leg("2026-06-02","2026-09-02",**args)
        self.assertEqual(result["leg"]["coupons"][0]["rate_accrual"],92/365)
        explicit=rates.term_leg("2026-06-02","2026-09-02",rate_day_count="ACT/360",**args)
        self.assertEqual(explicit["leg"]["coupons"][0]["rate_accrual"],92/360)

    def test_previous_utc_day_local_fixing_is_eligible_in_japan_and_new_zealand(self):
        for currency,index,availability in (("JPY","JPY-TONA","2026-12-06T23:00:00Z"),("NZD","NZD-NZIONA","2026-12-06T20:00:00Z")):
            with self.subTest(currency=currency):
                result=rates.overnight_leg("2026-12-07","2026-12-08",currency=currency,valuation_time="2026-12-09T12:00:00Z",fixings=[observation("2026-12-07",index=index,available=availability)],include_paid=True,payment_lag=0)
                manifest=result["fixing_manifest"][0]
                self.assertEqual(manifest["status"],"observed")
                self.assertEqual(manifest["available_at"],availability)
                self.assertEqual(manifest["availability_date_guard"]["market_timezone"],rates.rate_profile(currency)["market_timezone"])

    def test_impossibly_early_foreign_fixing_and_previous_usd_date_fail_closed(self):
        cases=(("NZD","NZD-NZIONA","2026-12-05T23:00:00Z"),("USD","USD-SOFR","2026-12-06T23:00:00Z"))
        for currency,index,availability in cases:
            with self.subTest(currency=currency),self.assertRaisesRegex(ValueError,"Missing verified fixing"):
                rates.overnight_leg("2026-12-07","2026-12-08",currency=currency,valuation_time="2026-12-09T12:00:00Z",fixings=[observation("2026-12-07",index=index,available=availability)],include_paid=True,payment_lag=0)


if __name__=="__main__":unittest.main()
