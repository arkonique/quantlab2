"""Provider units, separate record types, receipt visibility and bounded queries."""
from copy import deepcopy
import json
import unittest
from unittest.mock import patch

from quantlab import rates_data

RECEIPT="2026-12-06T18:00:00Z"


def eris_fixture():
    return {
        "ParCouponCurve_SOFR":"Symbol,EvaluationDate,EffectiveDate,CashFlowAlignmentDate,MaturityDate,FairCoupon (%),Coupon (%),Nominal,Index\nSOFR1M,12/04/2026,12/08/2026,01/08/2027,01/12/2027,4.25,4.25,100,SOFRON Actual/360\n",
        "CurveSwapLegAnalysis_SOFR":"Symbol,Fixed/Floating/Overnight,PaymentDate,Amount,Nominal,AccrualStartDate,AccrualEndDate,DayCounter,AccrualPeriod (Years),Coupon (Decimal),DiscountFactor,PVCF,Index,FixingDays,Spread (Bps)\nSOFR1M,FIXED,01/12/2027,.3659722222,100,12/08/2026,01/08/2027,Actual/360,.0861111111,.0425,.99,.3623125,,,\nSOFR1M,OVERNIGHT,01/12/2027,.3659722222,100,12/08/2026,01/08/2027,Actual/360,.0861111111,.0425,.99,-.3623125,SOFRON Actual/360,0,0\n",
        "DiscountFactors_SOFR":"Date,DiscountFactor\n12/04/2026,1.00000000000000000\n12/08/2026,.9995\n01/12/2027,.99\n",
        "Holidays":"Calendar,Date\nERIS,12/25/2026\nSIFMA,12/25/2026\n"
    }


class RateDataTests(unittest.TestCase):
    def test_eris_preserves_quotes_cashflows_discounts_and_calendar_types(self):
        raw=eris_fixture();original=deepcopy(raw)
        result=rates_data.normalize_eris(raw,"2026-12-04",fetched_at=RECEIPT)
        self.assertEqual(raw,original)
        self.assertEqual({row["record_type"] for row in result["records"]},{"par_quote","cashflow","discount_factor","holiday"})
        quote=result["records"][0]
        self.assertEqual(quote["par_rate"],.0425)
        self.assertEqual(quote["accrual_end_date"],"2027-01-08")
        self.assertEqual(quote["payment_date"],"2027-01-12")
        self.assertEqual(quote["available_at"],RECEIPT)
        cash=next(row for row in result["records"] if row["record_type"]=="cashflow")
        self.assertEqual(cash["accrual"],31/360)
        self.assertNotEqual(cash["accrual"],cash["reported_accrual"])
        self.assertEqual(result["raw"],raw)
        self.assertFalse(result["provenance"]["historical_original_vintage"])

    def test_eris_rejects_wrong_date_missing_leg_or_discount_anchor(self):
        for kind in ("date","leg","anchor","schema"):
            raw=eris_fixture()
            if kind=="date":raw["ParCouponCurve_SOFR"]=raw["ParCouponCurve_SOFR"].replace("12/04/2026","12/03/2026")
            elif kind=="leg":raw["CurveSwapLegAnalysis_SOFR"]="\n".join(raw["CurveSwapLegAnalysis_SOFR"].splitlines()[:2])+"\n"
            elif kind=="anchor":raw["DiscountFactors_SOFR"]=raw["DiscountFactors_SOFR"].replace("1.00000000000000000",".999")
            else:raw["Holidays"]="provider error\n"
            with self.subTest(kind=kind),self.assertRaises(ValueError):
                rates_data.normalize_eris(raw,"2026-12-04",fetched_at=RECEIPT)

    def test_sofr_fixings_use_decimals_and_actual_receipt_not_effective_date(self):
        raw=json.dumps({"refRates":[{"type":"SOFR","effectiveDate":"2026-12-03","percentRate":3.93,"revisionIndicator":"*"}]})
        result=rates_data.normalize_nyfed(raw,"nyfed_sofr_fixings",fetched_at=RECEIPT,request={"url":"https://markets.newyorkfed.org/example"})
        row=result["records"][0]
        self.assertAlmostEqual(row["value"],.0393)
        self.assertEqual(row["available_at"],RECEIPT)
        self.assertEqual(row["fixing_date"],"2026-12-03")
        self.assertEqual(row["tenor"],"ON")
        self.assertEqual(row["revision_indicator"],"*")
        self.assertIs(row["source_verified"],True)
        self.assertFalse(result["provenance"]["original_vintage"])

    def test_cashflow_contract_changes_and_mixed_bundles_fail_closed(self):
        import csv,io
        cases=(("Index","NOT_SOFR Other/365"),("FixingDays","3"),("Spread (Bps)","250"),
               ("Nominal","200"),("Amount",".9"),("DiscountFactor",".95"),("PVCF","-.9"),
               ("AccrualStartDate","12/09/2026"))
        for field,value in cases:
            raw=eris_fixture();reader=csv.DictReader(io.StringIO(raw["CurveSwapLegAnalysis_SOFR"]));rows=list(reader)
            rows[1][field]=value;out=io.StringIO();writer=csv.DictWriter(out,fieldnames=reader.fieldnames);writer.writeheader();writer.writerows(rows)
            raw["CurveSwapLegAnalysis_SOFR"]=out.getvalue()
            with self.subTest(field=field),self.assertRaises(ValueError):
                rates_data.normalize_eris(raw,"2026-12-04",fetched_at=RECEIPT)

    def test_index_is_unscaled_but_average_rates_are_scaled(self):
        raw=json.dumps({"refRates":[{"type":"SOFRAI","effectiveDate":"2026-12-04","index":1.25,"average30day":4.,"average90day":3.9,"average180day":3.8}]})
        row=rates_data.normalize_nyfed(raw,"nyfed_sofr_index",fetched_at=RECEIPT,request={"url":"https://markets.newyorkfed.org/example"})["records"][0]
        self.assertEqual(row["value"],1.25)
        self.assertEqual(row["average30day"],.04)
        self.assertEqual(row["record_type"],"sofr_index")

    def test_official_schema_dates_and_finite_values_are_required(self):
        for item in ({"type":"SOFR","effectiveDate":"2026-12-03","percentRate":True},
                     {"type":"SOFR","effectiveDate":"2026-12-03","percentRate":"nan"},
                     {"type":"EFFR","effectiveDate":"2026-12-03","percentRate":4},
                     {"type":"SOFR","effectiveDate":"2026-99-03","percentRate":4}):
            with self.subTest(item=item),self.assertRaises(ValueError):
                rates_data.normalize_nyfed(json.dumps({"refRates":[item]}),"nyfed_sofr_fixings",fetched_at=RECEIPT,request={"url":"x"})

    def test_query_validation_precedes_network_and_leap_day_default_is_valid(self):
        with patch("quantlab.rates_data._request") as request:
            for params in ({"unknown":1},{"start_date":"2010-01-01"},{"date":"2026-12-04"},{"start_date":"2026-12-05","end_date":"2026-12-04"}):
                with self.assertRaises(ValueError):rates_data.fetch_nyfed("nyfed_sofr_fixings",params)
            request.assert_not_called()
        response=json.dumps({"refRates":[{"type":"SOFR","effectiveDate":"2024-02-28","percentRate":4}]})
        with patch("quantlab.rates_data._request",return_value=response) as request:
            rates_data.fetch_nyfed("nyfed_sofr_fixings",{"end_date":"2024-02-29"})
        self.assertEqual(request.call_args.args[1]["startDate"],"2023-03-01")

    def test_latest_eris_date_comes_from_observed_directory_and_exact_urls(self):
        raw=eris_fixture()
        listing='<a href="Eris_20261203_EOD_ParCouponCurve_SOFR.csv">old</a><a href="Eris_20261204_EOD_ParCouponCurve_SOFR.csv">new</a>'
        with patch("quantlab.rates_data._request",side_effect=[listing]+[raw[kind] for kind in rates_data.ERIS_KINDS]) as request:
            result=rates_data.fetch_eris({})
        self.assertEqual(result["provenance"]["evaluation_date"],"2026-12-04")
        self.assertEqual(request.call_count,5)
        self.assertTrue(all("20261204" in call.args[0] for call in request.call_args_list[1:]))


if __name__=="__main__":unittest.main()
