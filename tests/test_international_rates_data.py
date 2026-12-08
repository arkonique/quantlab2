"""Benchmark identities, decimal units, conservative clocks and bounded files."""
from copy import deepcopy
from datetime import date
import io
import json
import unittest
from unittest.mock import patch
import zipfile

from quantlab import international_rates_data as rates

RECEIVED="2026-12-06T20:00:00Z"
REQUEST={"url":"https://example.org/explicit-test-fixture","method":"GET"}


def boc(series="AVG.INTWO",values=None):
    return json.dumps({"seriesDetail":{series:{"label":"CORRA Compounded Index" if series!="AVG.INTWO" else "CORRA - Canadian Overnight Repo Rate Average (%)"}},
        "observations":values or [{"d":"2026-11-02",series:{"v":"2.4500"}},{"d":"2026-11-03",series:{"v":"2.4600"}}]})


def boj(**updates):
    values={"SURVEY_DATES":["20261102","20261103"],"VALUES":["0.507",None]}
    for field in ("SURVEY_DATES","VALUES"):
        if field in updates:values[field]=updates.pop(field)
    series={"SERIES_CODE":"STRDCLUCON","FREQUENCY":"DAILY","UNIT":"percent per annum","VALUES":values}
    series.update(updates)
    return json.dumps({"STATUS":200,"NEXTPOSITION":None,"RESULTSET":[series]})


def workbook(series="INM.DP1.N",duplicate=False,bad_value=None):
    def cell(ref,value,kind="inlineStr"):
        return f'<c r="{ref}" t="{kind}">'+(f'<is><t>{value}</t></is>' if kind=="inlineStr" else f'<v>{value}</v>')+'</c>'
    serial=(date(2026,11,2)-date(1899,12,30)).days
    rows=[cell("A1","B2 daily wholesale interest rates")+cell("B1","Official Cash Rate (OCR)"),cell("A2","Series ID")+cell("B2",series),cell("A3",serial,"n")+cell("B3",bad_value or "2.75","n")]
    if duplicate:rows.append(cell("A4",serial,"n")+cell("B4","2.75","n"))
    xml='<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'+''.join(f'<row r="{i+1}">{row}</row>' for i,row in enumerate(rows))+'</sheetData></worksheet>'
    output=io.BytesIO()
    with zipfile.ZipFile(output,"w",zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("xl/workbook.xml",'<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><workbookPr/></workbook>')
        archive.writestr("xl/worksheets/sheet1.xml",xml)
    return output.getvalue()


def rba_workbook(series="FIRMMCRID"):
    serial=(date(2026,11,2)-date(1899,12,30)).days
    xml=f'''<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>
    <row><c r="A1" t="inlineStr"><is><t>F1 daily actual cash rate</t></is></c></row>
    <row><c r="A2" t="inlineStr"><is><t>Units</t></is></c><c r="B2" t="inlineStr"><is><t>Per cent</t></is></c></row>
    <row><c r="A3" t="inlineStr"><is><t>Series ID</t></is></c><c r="B3" t="inlineStr"><is><t>{series}</t></is></c></row>
    <row><c r="A4"><v>{serial}</v></c><c r="B4"><v>3.41</v></c></row>
    </sheetData></worksheet>'''
    output=io.BytesIO()
    with zipfile.ZipFile(output,"w",zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("xl/workbook.xml",'<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><workbookPr/></workbook>')
        archive.writestr("xl/worksheets/sheet1.xml",xml)
    return output.getvalue()


def bis_xml(area="NZ",unit="368",multiple="0",day="2026-11-02"):
    return f'''<message:GenericData xmlns:message="http://www.sdmx.org/resources/sdmxml/schemas/v2_1/message" xmlns:generic="http://www.sdmx.org/resources/sdmxml/schemas/v2_1/data/generic"><message:DataSet>
    <generic:Attributes><generic:Value id="UNIT_MEASURE" value="{unit}"/><generic:Value id="UNIT_MULT" value="{multiple}"/></generic:Attributes>
    <generic:Series><generic:SeriesKey><generic:Value id="FREQ" value="D"/><generic:Value id="REF_AREA" value="{area}"/></generic:SeriesKey>
    <generic:Obs><generic:ObsDimension value="{day}"/><generic:ObsValue value="2.75"/></generic:Obs>
    <generic:Obs><generic:ObsDimension value="2026-11-07"/><generic:ObsValue value="2.75"/></generic:Obs>
    </generic:Series></message:DataSet></message:GenericData>'''


def dbnomics(**updates):
    doc={"provider_code":"RBA","dataset_code":"F1","series_code":"FIRMMCRID","series_name":"Interbank Overnight Cash Rate",
        "@frequency":"daily","dimensions":{"FREQ":"daily","units":"Per cent"},"period":["2026-11-02","2026-11-03","2026-11-04"],"value":[3.41,"NA",3.42]}
    doc.update(updates)
    return json.dumps({"series":{"num_found":1,"docs":[doc]},"dataset":{"code":"F1"}})


class InternationalRateNormalizationTests(unittest.TestCase):
    def test_corra_decimal_identity_and_receipt_availability(self):
        result=rates.normalize_boc(boc(),fetched_at=RECEIVED,request=REQUEST)
        row=result["records"][0]
        self.assertEqual((row["currency"],row["index"],row["tenor"],row["day_count"]),("CAD","CAD-CORRA","ON","ACT/365F"))
        self.assertEqual(row["value"],.0245)
        self.assertEqual(row["available_at"],RECEIVED)
        self.assertTrue(row["source_verified"])
        self.assertIs(result["provenance"]["original_vintage"],False)

    def test_corra_index_is_positive_unscaled_and_not_a_fixing_source(self):
        series="CORRA.COMPOUNDED.INDEX"
        raw=boc(series,[{"d":"2026-11-02",series:{"v":"117.12345678"}}])
        row=rates.normalize_boc(raw,"boc_corra_index",fetched_at=RECEIVED,request=REQUEST)["records"][0]
        self.assertEqual((row["record_type"],row["value"]),("corra_index",117.12345678))
        self.assertNotIn("tenor",row)
        self.assertNotIn("boc_corra_index",rates.FIXING_SOURCE_IDS)
        with self.assertRaises(ValueError):rates.normalize_boc(boc(series,[{"d":"2026-11-02",series:{"v":"0"}}]),"boc_corra_index",fetched_at=RECEIVED,request=REQUEST)

    def test_valet_wrong_series_metadata_and_duplicate_dates_reject(self):
        with self.assertRaises(ValueError):rates.normalize_boc(boc("FXUSDCAD"),fetched_at=RECEIVED,request=REQUEST)
        values=[{"d":"2026-11-02","AVG.INTWO":{"v":"2.4"}}]*2
        with self.assertRaisesRegex(ValueError,"Repeated"):rates.normalize_boc(boc(values=values),fetched_at=RECEIVED,request=REQUEST)

    def test_ecb_exact_overnight_mean_identity_and_negative_rates(self):
        raw="KEY,TIME_PERIOD,OBS_VALUE,UNIT,OBS_STATUS\nEST.B.EU000A2X2A25.WT,2026-11-02,-0.5,PCPA,A\n"
        row=rates.normalize_ecb(raw,fetched_at=RECEIVED,request=REQUEST)["records"][0]
        self.assertEqual((row["index"],row["value"],row["day_count"]),("EUR-ESTR",-.005,"ACT/360"))
        with self.assertRaises(ValueError):rates.normalize_ecb(raw.replace(".WT,",".TT,"),fetched_at=RECEIVED,request=REQUEST)
        with self.assertRaises(ValueError):rates.normalize_ecb(raw.replace("PCPA","USD"),fetched_at=RECEIVED,request=REQUEST)

    def test_sonia_daily_percent_and_delayed_database_warning(self):
        result=rates.normalize_boe("DATE,IUDSOIA\n02 Nov 2026,3.7309\n03 Nov 2026,..\n",fetched_at=RECEIVED,request=REQUEST)
        self.assertEqual(result["records"][0]["value"],.037309)
        self.assertEqual(result["records"][0]["fixing_date"],"2026-11-02")
        self.assertTrue(any("delays" in warning for warning in result["warnings"]))
        with self.assertRaises(ValueError):rates.normalize_boe("DATE,IUDBEDR\n02 Nov 2026,4.0\n",fetched_at=RECEIVED,request=REQUEST)

    def test_boj_daily_average_only_and_missing_values_are_omitted(self):
        row=rates.normalize_boj(boj(),fetched_at=RECEIVED,request=REQUEST)["records"][0]
        self.assertAlmostEqual(row["value"],.00507)
        self.assertEqual(row["index"],"JPY-TONA")
        for updates in ({"SERIES_CODE":"STRDCLUCONH"},{"FREQUENCY":"MONTHLY"},{"UNIT":"basis points"},{"VALUES":[]}):
            with self.subTest(updates=updates),self.assertRaises(ValueError):rates.normalize_boj(boj(**updates),fetched_at=RECEIVED,request=REQUEST)

    def test_boj_api_error_and_truncated_payloads_reject(self):
        for field,value in (("STATUS",400),("NEXTPOSITION",5)):
            raw=json.loads(boj());raw[field]=value
            with self.assertRaises(ValueError):rates.normalize_boj(json.dumps(raw),fetched_at=RECEIVED,request=REQUEST)

    def test_rba_actual_cash_rate_is_distinct_from_target(self):
        raw="F1 INTEREST RATES\nUnits,Per cent,Per cent\nSeries ID,FIRMMCRT,FIRMMCRID\n02-Nov-2026,3.5,3.41\n"
        row=rates.normalize_rba(raw,fetched_at=RECEIVED,request=REQUEST)["records"][0]
        self.assertEqual((row["index"],row["value"]),("AUD-AONIA",.0341))
        with self.assertRaises(ValueError):rates.normalize_rba(raw.replace("FIRMMCRID","TARGET"),fetched_at=RECEIVED,request=REQUEST)
        with self.assertRaises(ValueError):rates.normalize_rba(raw.replace("Per cent","USD"),fetched_at=RECEIVED,request=REQUEST)

    def test_rbnz_daily_ocr_workbook_identity_units_raw_and_definition(self):
        result=rates.normalize_rbnz(workbook(),fetched_at=RECEIVED,request=REQUEST)
        row=result["records"][0]
        self.assertEqual((row["index"],row["fixing_date"],row["value"]),("NZD-NZIONA","2026-11-02",.0275))
        self.assertEqual(result["raw"]["format"],"xlsx")
        self.assertIn("Official Cash Rate",result["provenance"]["benchmark_definition"])
        with self.assertRaises(ValueError):rates.normalize_rbnz(workbook("INM.DN.NZK"),fetched_at=RECEIVED,request=REQUEST)
        with self.assertRaises(ValueError):rates.normalize_rbnz(workbook(duplicate=True),fetched_at=RECEIVED,request=REQUEST)
        with self.assertRaises(ValueError):rates.normalize_rbnz(workbook(bad_value="NaN"),fetched_at=RECEIVED,request=REQUEST)

    def test_official_xlsx_aonia_keeps_actual_cash_rate_and_original_workbook(self):
        result=rates.normalize_rba_xlsx(rba_workbook(),fetched_at=RECEIVED,request=REQUEST)
        row=result["records"][0]
        self.assertEqual((row["index"],row["fixing_date"],row["value"]),("AUD-AONIA","2026-11-02",.0341))
        self.assertEqual(result["raw"]["format"],"xlsx")
        with self.assertRaises(ValueError):rates.normalize_rba_xlsx(rba_workbook("FIRMMCRTD"),fetched_at=RECEIVED,request=REQUEST)

    def test_asian_pacific_receipt_can_precede_utc_midnight_of_local_fixing_date(self):
        result=rates.normalize_boj(boj(),fetched_at="2026-11-01T16:00:00Z",request=REQUEST)
        self.assertEqual(result["records"][0]["fixing_date"],"2026-11-02")
        self.assertEqual(result["provenance"]["effective_date_guard"]["maximum_seasonal_utc_offset_hours"],9)
        with self.assertRaisesRegex(ValueError,"market-timezone boundary"):
            rates.normalize_boj(boj(),fetched_at="2026-11-01T14:59:59Z",request=REQUEST)
        result=rates.normalize_rbnz(workbook(),fetched_at="2026-11-01T12:00:00Z",request=REQUEST)
        self.assertEqual(result["records"][0]["available_at"],"2026-11-01T12:00:00Z")
        self.assertEqual(result["provenance"]["effective_date_guard"]["maximum_seasonal_utc_offset_hours"],13)
        with self.assertRaises(ValueError):rates.normalize_rbnz(workbook(),fetched_at="2026-10-31T23:00:00Z",request=REQUEST)

    def test_rba_published_workbook_is_explicit_without_retrying_denied_csv(self):
        with patch.object(rates,"_request_xlsx",return_value=rba_workbook()) as binary,patch.object(rates,"_request") as text,patch.object(rates,"utcnow",return_value=RECEIVED):
            result=rates.fetch("rba_aonia",{"start_date":"2026-11-02","end_date":"2026-11-02"})
        self.assertEqual(len(result["records"]),1)
        self.assertEqual(binary.call_args.args[0],"https://www.rba.gov.au/statistics/tables/xls/f01d.xlsx")
        text.assert_not_called()

    def test_rbnz_uses_exact_canonical_link_published_in_its_data_file_index(self):
        with patch.object(rates,"_request_xlsx",return_value=workbook()) as binary,patch.object(rates,"utcnow",return_value=RECEIVED):
            result=rates.fetch("rbnz_nziona",{"start_date":"2026-11-02","end_date":"2026-11-02"})
        self.assertEqual(len(result["records"]),1)
        self.assertEqual(binary.call_args.args[0],"https://www.rbnz.govt.nz/-/media/project/sites/rbnz/files/statistics/series/b/b2/hb2-daily-close.xlsx")

    def test_bis_secondary_ocr_preserves_origin_weekend_period_and_received_clock(self):
        result=rates.normalize_bis_nziona(bis_xml(),fetched_at=RECEIVED,request=REQUEST)
        self.assertEqual([row["value"] for row in result["records"]],[.0275,.0275])
        self.assertEqual(result["records"][1]["fixing_date"],"2026-11-07")
        self.assertEqual(result["records"][0]["source_id"],"bis_nziona")
        self.assertEqual(result["provenance"]["original_publisher"],"Reserve Bank of New Zealand")
        self.assertIn("mid-week",result["provenance"]["publication_frequency"])
        self.assertIn("weekends",result["provenance"]["calendar_basis"])
        self.assertEqual(result["provenance"]["unit_definition"]["label"],"Per cent per year")
        self.assertEqual(result["provenance"]["unit_definition"]["codelist"],"CL_BIS_UNIT")

    def test_bis_wrong_area_scale_units_and_pre_ocr_series_reject(self):
        for kwargs in ({"area":"AU"},{"unit":"USD"},{"unit":"369"},{"multiple":"2"},{"day":"1999-03-16"}):
            with self.subTest(kwargs=kwargs),self.assertRaises(ValueError):rates.normalize_bis_nziona(bis_xml(**kwargs),fetched_at=RECEIVED,request=REQUEST)
        raw="FREQ,REF_AREA,TIME_PERIOD,OBS_VALUE,UNIT_MEASURE,UNIT_MULT\nD,NZ,2026-11-02,2.75,PC_PA,0\n"
        self.assertEqual(rates.normalize_bis_nziona(raw,fetched_at=RECEIVED,request=REQUEST)["records"][0]["value"],.0275)
        with self.assertRaises(ValueError):rates.normalize_bis_nziona(raw.replace("2.75","NaN"),fetched_at=RECEIVED,request=REQUEST)

    def test_bis_explicit_missing_status_omits_nan_without_filling_weekends(self):
        raw=bis_xml().replace('<generic:ObsDimension value="2026-11-07"/><generic:ObsValue value="2.75"/>',
            '<generic:ObsDimension value="2026-11-07"/><generic:ObsValue value="NaN"/><generic:Attributes><generic:Value id="OBS_STATUS" value="M"/></generic:Attributes>')
        result=rates.normalize_bis_nziona(raw,fetched_at=RECEIVED,request=REQUEST)
        self.assertEqual([row["fixing_date"] for row in result["records"]],["2026-11-02"])
        with self.assertRaises(ValueError):rates.normalize_bis_nziona(raw.replace('value="M"','value="A"'),fetched_at=RECEIVED,request=REQUEST)
        with self.assertRaises(ValueError):rates.normalize_bis_nziona(raw.replace('value="NaN"','value="2.75"'),fetched_at=RECEIVED,request=REQUEST)

    def test_dbnomics_actual_cash_rate_is_explicitly_redistributed_without_gap_fill(self):
        result=rates.normalize_dbnomics_aonia(dbnomics(),fetched_at=RECEIVED,request=REQUEST)
        self.assertEqual([row["fixing_date"] for row in result["records"]],["2026-11-02","2026-11-04"])
        row=result["records"][0]
        self.assertEqual((row["source_id"],row["value"],row["source_role"]),("dbnomics_aonia",.0341,"redistributor"))
        self.assertEqual(row["original_publisher"],"Reserve Bank of Australia")
        self.assertEqual(row["available_at"],RECEIVED)

    def test_dbnomics_wrong_target_monthly_units_resampling_and_bad_values_reject(self):
        for kwargs in ({"series_code":"FIRMMCRTD"},{"dataset_code":"F1.1"},{"provider_code":"WRONG"},{"@frequency":"monthly"},
            {"dimensions":{"FREQ":"daily","units":"Index"}},{"original_period":["2026-11","2026-11","2026-11"]},{"value":[float("nan"),1,2]}):
            with self.subTest(kwargs=kwargs),self.assertRaises(ValueError):rates.normalize_dbnomics_aonia(dbnomics(**kwargs),fetched_at=RECEIVED,request=REQUEST)

    def test_secondary_providers_have_distinct_single_request_dispatch(self):
        for source,raw,url in (("bis_nziona",bis_xml(),"https://stats.bis.org/api/v1/data/WS_CBPOL/D.NZ/all"),
            ("dbnomics_aonia",dbnomics(),"https://api.db.nomics.world/v22/series/RBA/F1/FIRMMCRID")):
            with self.subTest(source=source),patch.object(rates,"_request",return_value=raw) as call,patch.object(rates,"utcnow",return_value=RECEIVED):
                result=rates.fetch(source,{"start_date":"2026-11-02","end_date":"2026-11-04"})
            self.assertEqual(call.call_count,1)
            self.assertEqual(call.call_args.args[0],url)
            self.assertTrue(all(row["source_id"]==source for row in result["records"]))

    def test_provenance_uses_loaded_adapter_and_convention_hashes(self):
        adapter="a"*64;conventions="b"*64
        with patch.object(rates,"_SOURCE_HASH",adapter),patch.object(rates.rate_conventions,"_SOURCE_HASH",conventions):
            result=rates.normalize_boc(boc(),fetched_at=RECEIVED,request=REQUEST)
        self.assertEqual(result["provenance"]["module_hashes"],{"international_rates_data.py":adapter,"rate_conventions.py":conventions})
        self.assertEqual(result["provenance"]["effective_date_guard"]["convention_source_sha256"],conventions)

    def test_naive_receipts_future_observations_and_nonfinite_rates_reject(self):
        with self.assertRaises(ValueError):rates.normalize_boc(boc(),fetched_at="2026-12-06",request=REQUEST)
        for day,value in (("2026-12-07","2.4"),("2026-11-02","NaN"),("2026-11-02",True)):
            with self.subTest(day=day,value=value),self.assertRaises(ValueError):rates.normalize_boc(boc(values=[{"d":day,"AVG.INTWO":{"v":value}}]),fetched_at=RECEIVED,request=REQUEST)

    def test_fetch_has_fixed_series_and_filters_approved_month_level_responses(self):
        raw=boj(SURVEY_DATES=["20261102","20261103"],VALUES=["0.5","0.51"])
        with patch.object(rates,"_request",return_value=raw) as call,patch.object(rates,"utcnow",return_value=RECEIVED):
            result=rates.fetch("boj_tona",{"start_date":"2026-11-03","end_date":"2026-11-03"})
        self.assertEqual([row["fixing_date"] for row in result["records"]],["2026-11-03"])
        self.assertEqual(call.call_args.args[1]["code"],"STRDCLUCON")
        self.assertEqual(call.call_args.args[1]["startDate"],"202611")

    def test_invalid_source_parameters_and_unimplemented_exact_saron_fail_closed(self):
        for params in (False,{"series":"WRONG"},{"start_date":"2026-12-04","end_date":"2026-11-01"},{"start_date":"1990-01-01","end_date":"2026-01-01"}):
            with self.subTest(params=params),self.assertRaises(ValueError):rates.fetch("boc_corra",params)
        with self.assertRaises(rates.ConnectorError):rates.fetch("snb_saron",{})


if __name__=="__main__":unittest.main()
