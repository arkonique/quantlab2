import math
import unittest

from quantlab import instruments as inst


class InstrumentTests(unittest.TestCase):
    def test_actual_daycounts_split_leap_years(self):
        self.assertAlmostEqual(inst.year_fraction("2023-12-31","2024-01-02","ACT/ACT ISDA"),1/365+1/366)
        self.assertAlmostEqual(inst.year_fraction("2024-01-01","2025-01-01","ACT/ACT ISDA"),1)
        self.assertAlmostEqual(inst.year_fraction("2024-01-01","2025-01-01","ACT/365F"),366/365)
        self.assertAlmostEqual(inst.year_fraction("2024-01-01","2024-07-01","ACT/360"),182/360)
        self.assertEqual(inst.year_fraction("2024-01-01","2024-01-01"),0)
        self.assertEqual(inst.year_fraction("2024-07-01","2024-01-01","ACT/360"),-182/360)

    def test_thirty360_named_february_conventions(self):
        self.assertAlmostEqual(inst.year_fraction("2024-02-29","2024-03-31","30/360 US"),30/360)
        self.assertAlmostEqual(inst.year_fraction("2024-02-29","2024-03-31","30E/360"),31/360)
        self.assertAlmostEqual(inst.year_fraction("2023-02-28","2024-02-29","30/360 US"),1)
        self.assertAlmostEqual(inst.year_fraction("2024-01-31","2024-02-29","30/360 US"),29/360)

    def test_us_federal_is_distinct_from_nyse(self):
        self.assertTrue(inst.is_business_day("2026-10-12","NYSE"))
        self.assertFalse(inst.is_business_day("2026-10-12","US_FEDERAL"))
        self.assertFalse(inst.is_business_day("2026-04-03","NYSE"))
        self.assertTrue(inst.is_business_day("2026-04-03","US_FEDERAL"))
        self.assertTrue(inst.is_business_day("2027-12-31","NYSE"))
        self.assertFalse(inst.is_business_day("2027-12-31","US_FEDERAL"))
        self.assertFalse(inst.is_business_day("2027-06-18","NYSE"))
        self.assertRaises(ValueError,inst.is_business_day,"2021-06-18","NYSE")

    def test_business_day_conventions_and_payment_lags(self):
        self.assertEqual(inst.adjust("2026-05-31","following","NYSE"),"2026-06-01")
        self.assertEqual(inst.adjust("2026-05-31","modified_following","NYSE"),"2026-05-29")
        self.assertEqual(inst.adjust("2026-08-01","modified_preceding","NYSE"),"2026-08-03")
        self.assertEqual(inst.advance_business_days("2026-07-02",1,"NYSE"),"2026-07-06")
        self.assertEqual(inst.advance_business_days("2026-07-06",-1,"NYSE"),"2026-07-02")
        self.assertEqual(inst.advance_business_days("2026-07-04",0,"NYSE"),"2026-07-04")

    def test_anchored_month_end_schedule_and_stub(self):
        result=inst.schedule("2026-01-31","2026-07-31",1,end_of_month=True,direction="forward",day_count="30E/360")
        self.assertEqual(result["unadjusted_dates"],["2026-01-31","2026-02-28","2026-03-31","2026-04-30","2026-05-31","2026-06-30","2026-07-31"])
        stub=inst.schedule("2026-02-15","2027-01-31",6,direction="backward",calendar="NYSE",day_count="ACT/360")
        self.assertEqual(stub["unadjusted_dates"],["2026-02-15","2026-07-31","2027-01-31"])
        self.assertAlmostEqual(stub["accruals"][0],166/360)
        self.assertEqual(stub["periods"][-1]["payment_date"],"2027-01-29")

    def test_explicit_custom_calendar_and_coverage(self):
        custom={"name":"User market","start":"2026-01-01","end":"2026-12-31","holidays":["2026-07-06"],"source":"user agreement"}
        self.assertFalse(inst.is_business_day("2026-07-06",custom))
        self.assertEqual(inst.adjust("2026-07-04","following",custom),"2026-07-07")
        with self.assertRaises(ValueError): inst.is_business_day("2027-01-01",custom)
        with self.assertRaises(ValueError): inst.calendar_info(dict(custom,holidays=["2027-01-01"]))

    def test_nyse_core_session_dst_and_official_early_closes(self):
        winter=inst.nyse_session("2026-01-02")
        summer=inst.nyse_session("2026-06-01")
        early=inst.nyse_session("2026-11-27")
        self.assertEqual(winter["open_utc"],"2026-01-02T14:30:00+00:00")
        self.assertEqual(summer["close_utc"],"2026-06-01T20:00:00+00:00")
        self.assertEqual(early["close_utc"],"2026-11-27T18:00:00+00:00")
        self.assertTrue(early["early_close"])
        self.assertFalse(inst.nyse_session("2026-12-25")["open"])

    def test_instrument_validation(self):
        for operation in [lambda:inst.year_fraction("2026-01-01","2026-02-01","ACT/ACT ISMA"),lambda:inst.schedule("2026-02-01","2026-01-01"),lambda:inst.schedule("2026-01-01","2027-01-01",True),lambda:inst.adjust("2026-01-01","bogus")]:
            with self.assertRaises(ValueError):operation()


if __name__=="__main__":unittest.main()
