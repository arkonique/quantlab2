"""Synthetic adapter fixtures: identities, source units, exact dates and archives.

These fixtures are deliberately generated, not presented as provider snapshots.
Actual received-response verification is performed separately against private
development captures so licensed provider tables are not shipped with tests.
"""
import base64
from copy import deepcopy
from datetime import date,timedelta
import gzip
import hashlib
import io
import json
import math
import unittest
from unittest.mock import patch
import zipfile

from quantlab import curve_market_data as curves

RECEIVED="2026-12-06T23:10:00Z"
REQUEST={"url":"https://example.org/synthetic-curve-fixture","method":"GET"}
EUREX_URL="https://www.eurex.com/resource/blob/5810180/abc123/data/settlement-prices_20261204.csv"


def eurex_fixture(curve_id="CHF.SARON.1D",rate=-.001,offsets=(3,365)):
    basis=curves.EUREX_CURVES[curve_id][3]
    frequency=curves.EUREX_ZERO_FREQUENCIES.get(curve_id)
    rows=["Value DateTime,Curve ID,Maturity Offset,Maturity Date,Value Type,Value,Fact DateTime"]
    for offset in offsets:
        node=(date(2026,12,4)+timedelta(days=offset)).isoformat()
        df=math.exp(-frequency*math.log1p(rate/frequency)*offset/basis) if frequency else math.exp(-rate*offset/basis)
        for kind,value in (("S",df),("Z",rate)):
            rows.append(f"2026-12-04 23:59:00,{curve_id},{offset},{node} 00:00:00,{kind},{value:.15f},2026-12-04 23:59:00")
    return ("\n".join(rows)+"\n").encode()


def boe_fixture(*,whole_title="UK OIS spot curve",duplicate=False,missing=False):
    def cell(ref,value,numeric=False):
        return f'<c r="{ref}"><v>{value}</v></c>' if numeric else f'<c r="{ref}" t="inlineStr"><is><t>{value}</t></is></c>'
    def worksheet(title,first="4.00",second="4.20"):
        serial=(date(2026,12,3)-date(1899,12,30)).days
        rows=[cell("B1",title),cell("A2","years:")+cell("B2","0.5",True)+cell("C2","1",True),
            cell("A3",serial,True)+cell("B3","NA" if missing else first,True)+cell("C3",second,True)]
        if duplicate:rows.append(cell("A4",serial,True)+cell("B4",first,True))
        return '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'+''.join('<row>'+row+'</row>' for row in rows)+'</sheetData></worksheet>'
    workbook=io.BytesIO()
    with zipfile.ZipFile(workbook,"w",zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("xl/workbook.xml",'<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><workbookPr/></workbook>')
        archive.writestr("xl/worksheets/sheet1.xml",worksheet("UK instantaneous OIS forward curve",first="90"))
        archive.writestr("xl/worksheets/sheet2.xml",worksheet(whole_title))
        archive.writestr("xl/worksheets/sheet3.xml",worksheet("UK OIS spot curve, short end",first="4.01"))
    bundle=io.BytesIO()
    with zipfile.ZipFile(bundle,"w",zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("OIS daily data current month.xlsx",workbook.getvalue())
        archive.writestr("GLC Nominal daily data current month.xlsx",b"synthetic unrelated government workbook")
    return bundle.getvalue()


def bluegamma_fixture(index="CORRA",**updates):
    data={"index":index,"start_date":"2026-12-04","end_date":"2027-12-04", "valuation_time":"2026-12-04T20:30:00",
        "timestamp":"2026-12-04T20:29:59","is_end_of_month":False,"frequency":"1Y",
        "curve":[{"date":"2026-12-04","discount_factor":1.0},{"date":"2027-12-04","discount_factor":.97}]}
    data.update(updates)
    return json.dumps(data)


class EurexCurveTests(unittest.TestCase):
    def normalize(self,binary=None,**kwargs):
        return curves.normalize_eurex(binary or eurex_fixture(),fetched_at=RECEIVED,request=REQUEST,**kwargs)

    def test_negative_saron_and_exact_day_count_conversion(self):
        result=self.normalize(currency="CHF");row=result["records"][0]
        self.assertEqual((row["currency"],row["index"],row["curve_role"]),("CHF","CHF-SARON","discount"))
        self.assertEqual(row["node_date"],"2026-12-07")
        self.assertEqual(row["node_time_years"],3/365)
        self.assertGreater(row["discount_factor"],1)
        self.assertAlmostEqual(row["source_zero_rate"],-.001)
        self.assertAlmostEqual(row["zero_rate"],-.001*365/360,places=11)
        self.assertEqual(row["source_zero_day_count"],"ACT/360")
        self.assertEqual(row["available_at"],RECEIVED)
        self.assertIsNone(row["source_curve_timezone"])

    def test_exact_archive_round_trip_and_hash(self):
        original=eurex_fixture();result=self.normalize(original,currency="CHF")
        archived=gzip.decompress(base64.b64decode(result["raw"]["payload"]))
        self.assertEqual(archived,original)
        self.assertEqual(result["raw"]["uncompressed_sha256"],hashlib.sha256(original).hexdigest())
        self.assertEqual(result["raw"]["uncompressed_bytes"],len(original))
        self.assertEqual(result["provenance"]["module_hashes"]["curve_market_data.py"],curves._SOURCE_HASH)

    def test_all_primary_identities_retain_distinct_basis(self):
        for currency,identifier in curves.EUREX_DISCOUNT.items():
            with self.subTest(currency=currency):
                result=self.normalize(eurex_fixture(identifier,rate=.03),currency=currency)
                self.assertEqual(result["provenance"]["curve_id"],identifier)
                self.assertAlmostEqual(result["records"][1]["discount_factor"],math.exp(-.03*365/curves.EUREX_CURVES[identifier][3]))

    def test_euribor_is_explicit_projection_curve(self):
        result=self.normalize(eurex_fixture("EUR.EURIBOR.3M"),currency="EUR",curve_id="EUR.EURIBOR.3M")
        self.assertEqual((result["provenance"]["index"],result["provenance"]["curve_role"]),("EUR-EURIBOR-3M","projection"))
        self.assertEqual((result["records"][0]["source_zero_compounding"],result["records"][0]["source_zero_compounding_frequency"]),("periodic",4))
        with self.assertRaises(ValueError):self.normalize(eurex_fixture("EUR.EURIBOR.3M"),currency="EUR")

    def test_unsupported_currency_and_cross_currency_identity_fail(self):
        for currency in ("CAD","AUD","NZD",[],None):
            with self.subTest(currency=currency),self.assertRaises(ValueError):self.normalize(currency=currency)
        for identifier in ("EUR.ESTR.1D",[],"CHF.SARON.3M"):
            with self.subTest(identifier=identifier),self.assertRaises(ValueError):self.normalize(currency="CHF",curve_id=identifier)

    def test_wrong_units_or_wrong_day_count_reject(self):
        raw=eurex_fixture(rate=.03)
        for changed in (raw.replace(b",Z,0.030000000000000,",b",Z,3.000000000000000,"),raw.replace(b",S,0.999750031247396,",b",S,0.999753455,")):
            with self.assertRaisesRegex(ValueError,"identity"):self.normalize(changed,currency="CHF")

    def test_missing_pair_duplicate_and_date_mismatch_reject(self):
        raw=eurex_fixture();lines=raw.splitlines(keepends=True)
        for changed in (b"".join(lines[:-1]),raw+lines[1],raw.replace(b",3,2026-12-07",b",4,2026-12-07")):
            with self.assertRaises(ValueError):self.normalize(changed,currency="CHF")
        with self.assertRaisesRegex(ValueError,"snapshot"):self.normalize(currency="CHF",evaluation_date="2026-12-03")
        with self.assertRaises(ValueError):curves.normalize_eurex(raw,currency="CHF",fetched_at="2026-12-03T00:00:00Z",request=REQUEST)

    def test_provider_rounding_tolerance_is_not_a_flat_fudge_factor(self):
        raw=eurex_fixture(rate=.03).replace(b"0.030000000000000",b"0.03")
        self.assertEqual(len(self.normalize(raw,currency="CHF")["records"]),2)
        with self.assertRaises(ValueError):self.normalize(raw.replace(b",Z,0.03,",b",Z,0.3,"),currency="CHF")


class BoeCurveTests(unittest.TestCase):
    def normalize(self,binary=None,**kwargs):
        return curves.normalize_boe(binary or boe_fixture(),fetched_at=RECEIVED,request=REQUEST,**kwargs)

    def test_official_spot_units_and_published_coordinates(self):
        original=boe_fixture();result=self.normalize(original);first=result["records"][0]
        self.assertEqual((first["index"],first["zero_rate"],first["node_time_years"]),("GBP-SONIA",.04,.5))
        self.assertAlmostEqual(first["discount_factor"],math.exp(-.02))
        self.assertIsNone(first["node_date"])
        self.assertEqual(first["available_at"],RECEIVED)
        self.assertEqual(result["provenance"]["curve_date"],"2026-12-03")
        self.assertEqual(base64.b64decode(result["raw"]["payload"]),original)

    def test_overlapping_whole_short_segments_do_not_merge(self):
        whole=self.normalize();short=self.normalize(segment="short")
        self.assertEqual(len(whole["records"]),2)
        self.assertEqual(len(short["records"]),2)
        self.assertNotEqual(whole["provenance"]["curve_id"],short["provenance"]["curve_id"])
        self.assertNotEqual(whole["records"][0]["discount_factor"],short["records"][0]["discount_factor"])

    def test_forward_or_gilt_sheet_is_not_a_spot_substitute(self):
        with self.assertRaisesRegex(ValueError,"spot worksheet"):self.normalize(boe_fixture(whole_title="UK GLC nominal spot curve"))
        with self.assertRaises(ValueError):self.normalize(segment="forward")

    def test_exact_date_missing_and_duplicate_source_date_fail(self):
        with self.assertRaisesRegex(ValueError,"absent"):self.normalize(evaluation_date="2026-12-04")
        with self.assertRaisesRegex(ValueError,"Duplicate"):self.normalize(boe_fixture(duplicate=True))
        result=self.normalize(boe_fixture(missing=True))
        self.assertEqual(len(result["records"]),1)
        self.assertEqual(result["records"][0]["node_time_years"],1)


class BlueGammaCurveTests(unittest.TestCase):
    def normalize(self,text=None,**kwargs):
        return curves.normalize_bluegamma(text or bluegamma_fixture(),fetched_at=RECEIVED,request=deepcopy(REQUEST),**kwargs)

    def test_synthetic_corra_schedule_utc_declaration_and_receipt(self):
        result=self.normalize();first,second=result["records"]
        self.assertEqual((first["index"],first["source_index"],first["currency"]),("CAD-CORRA","CORRA","CAD"))
        self.assertEqual(first["discount_factor"],1)
        self.assertIsNone(first["zero_rate"])
        self.assertAlmostEqual(second["zero_rate"],-math.log(.97))
        self.assertEqual(first["source_market_timestamp"],"2026-12-04T20:29:59")
        self.assertEqual(first["available_at"],RECEIVED)
        self.assertIn("UTC",first["source_curve_timezone"])
        self.assertEqual(result["raw"],bluegamma_fixture())

    def test_all_supported_identities_and_nzd_benchmark_distinction(self):
        for name,(currency,index) in curves.BLUEGAMMA_INDICES.items():
            with self.subTest(index=name):
                result=self.normalize(bluegamma_fixture(name),currency=currency,index=name)
                self.assertEqual(result["provenance"]["index"],index)
        ocr=self.normalize(bluegamma_fixture("OCR"),currency="NZD")
        self.assertEqual(ocr["provenance"]["index"],"NZD-NZIONA")
        with self.assertRaises(ValueError):self.normalize(bluegamma_fixture("NZONIA"),currency="NZD")
        with self.assertRaises(ValueError):self.normalize(currency="AUD",index="CORRA")

    def test_negative_rates_do_not_force_monotone_decreasing_discount_factors(self):
        result=self.normalize(bluegamma_fixture(curve=[{"date":"2026-12-04","discount_factor":1},{"date":"2027-12-04","discount_factor":1.02}]))
        self.assertLess(result["records"][1]["zero_rate"],0)

    def test_wrong_identity_unanchored_df_duplicate_date_and_nonfinite_fail(self):
        changes=[{"index":"AONIA"},{"curve":[{"date":"2026-12-04","discount_factor":.99},{"date":"2027-12-04","discount_factor":.97}]},
            {"curve":[{"date":"2026-12-04","discount_factor":1},{"date":"2026-12-04","discount_factor":1}]},
            {"curve":[{"date":"2026-12-04","discount_factor":1},{"date":"2027-12-04","discount_factor":float("nan")}]},
            {"is_end_of_month":True},{"end_date":"2027-12-03"},{"valuation_time":"2026-12-07T20:30:00Z"}]
        for update in changes:
            with self.subTest(update=update),self.assertRaises(ValueError):self.normalize(bluegamma_fixture(**update))

    def test_exact_request_date_and_duplicate_json_fields_fail(self):
        with self.assertRaisesRegex(ValueError,"exact requested"):self.normalize(evaluation_date="2026-12-03")
        with self.assertRaisesRegex(ValueError,"Repeated"):self.normalize(bluegamma_fixture().replace('"index": "CORRA"','"index":"CORRA","index":"CORRA"'))
        request={**REQUEST,"params":{"index":"CORRA","frequency":"6M","is_end_of_month":False}}
        with self.assertRaisesRegex(ValueError,"frequency"):curves.normalize_bluegamma(bluegamma_fixture(),fetched_at=RECEIVED,request=request)


class CurveFetchTests(unittest.TestCase):
    def test_observed_eurex_url_discovery_and_exact_requested_date(self):
        page=f'<a href="{EUREX_URL}">curve file</a><a href="https://example.org/settlement-prices_20261204.csv">untrusted</a>'
        with patch.object(curves,"_request",return_value=page),patch.object(curves,"_download",return_value=eurex_fixture()) as download:
            result=curves.fetch("eurex_curves",{"currency":"CHF","date":"2026-12-04"})
            self.assertEqual(result["request"]["url"],EUREX_URL)
            download.assert_called_once_with(EUREX_URL,curves.MAX_EUREX_BYTES)
        with patch.object(curves,"_request",return_value=page),patch.object(curves,"_download") as download:
            with self.assertRaisesRegex(ValueError,"No unique observed"):curves.fetch("eurex_curves",{"currency":"CHF","date":"2026-12-03"})
            download.assert_not_called()

    def test_boe_binary_request_and_same_date_enforcement(self):
        with patch.object(curves,"_download",return_value=boe_fixture()) as download:
            result=curves.fetch("boe_ois_curve",{"date":"2026-12-03","segment":"short"})
            self.assertEqual(result["provenance"]["source_segment"],"short")
            download.assert_called_once_with(curves.BOE_LATEST,curves.MAX_BINARY_BYTES)

    def test_bluegamma_key_only_in_header_and_absent_from_archive(self):
        secret="synthetic-secret-API-key"
        with patch.object(curves,"_request",return_value=bluegamma_fixture()) as call:
            result=curves.fetch("bluegamma_curves",{"currency":"CAD","end_date":"1Y","frequency":"1Y","date":"2026-12-04"},{"api_key":secret})
            self.assertEqual(call.call_args.kwargs["headers"],{"x-api-key":secret})
            self.assertNotIn(secret,json.dumps(result))
            self.assertNotIn("api_key",call.call_args.kwargs["query"])
            self.assertEqual(call.call_args.kwargs["query"]["is_end_of_month"],"false")
        with patch.object(curves,"_request") as call:
            with self.assertRaisesRegex(ValueError,"masked Connections"):curves.fetch("bluegamma_curves",{}, {})
            call.assert_not_called()
        with patch.object(curves,"_request",return_value=bluegamma_fixture()+secret):
            with self.assertRaisesRegex(ValueError,"credential material"):curves.fetch("bluegamma_curves",{}, {"api_key":secret})

    def test_bad_params_reject_before_any_network(self):
        for source,params in (("eurex_curves",{"currency":"CAD"}),("boe_ois_curve",{"currency":"EUR"}),
                ("bluegamma_curves",{"index":"CORRA","currency":"AUD"}), ("bluegamma_curves",{"is_end_of_month":True})):
            with self.subTest(source=source,params=params),patch.object(curves,"_request") as request,patch.object(curves,"_download") as download:
                with self.assertRaises(ValueError):curves.fetch(source,params,{"api_key":"synthetic-token"})
                request.assert_not_called();download.assert_not_called()


if __name__=="__main__":unittest.main()
