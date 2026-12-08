"""Administrator correction identity and native-fixing compatible normalization.

The document bytes used in offline transport tests are explicitly synthetic;
their mocked pin permits testing without redistributing the original PDF.
"""
import base64
from copy import deepcopy
from decimal import Decimal
import hashlib
import json
import unittest
from unittest.mock import MagicMock,patch
from urllib import error as http_error

from quantlab import saron_corrections as corrections
from quantlab.connectors import ConnectorError

RECEIVED="2026-12-07T07:00:00Z"
REQUEST={"url":corrections.DOCUMENT_URL,"method":"GET"}
SYNTHETIC_PDF=b"%PDF-1.4\nExplicit synthetic test document; no administrator content.\n%%EOF\n"
EXPECTED={
    "1999-07-06":"0.731828","1999-07-08":"0.75","1999-07-09":"0.75","1999-07-16":"0.611538",
    "1999-07-22":"0.45","1999-07-30":"0.65","1999-09-09":"0.571429","1999-09-14":"0.7",
    "1999-09-22":"0.999661","1999-12-31":"1.437788","2000-01-03":"1.437788","2001-12-31":"1.469348",
    "2011-09-27":"0.012741","2012-10-31":"-0.027541",
}


class SaronCorrectionTests(unittest.TestCase):
    def setUp(self):
        manifest=deepcopy(corrections._MANIFEST)
        manifest["document_sha256"]=hashlib.sha256(SYNTHETIC_PDF).hexdigest()
        manifest["document_bytes"]=len(SYNTHETIC_PDF)
        for name,value in (("DOCUMENT_SHA256",manifest["document_sha256"]),("DOCUMENT_BYTES",len(SYNTHETIC_PDF)),("_MANIFEST",manifest)):
            mock=patch.object(corrections,name,value);mock.start();self.addCleanup(mock.stop)

    def normalized(self,**changes):
        return corrections.normalize_pdf(changes.get("binary",SYNTHETIC_PDF),
            fetched_at=changes.get("fetched_at",RECEIVED),request=changes.get("request",REQUEST))

    def test_exact_fourteen_percent_values_preserve_decimal_conversion_and_identity(self):
        result=self.normalized(); rows=result["records"]
        self.assertEqual(len(rows),14)
        self.assertEqual({r["fixing_date"]:r["provider_fields"]["provider_value_percent"] for r in rows},EXPECTED)
        for row in rows:
            self.assertEqual(row["value"],float(Decimal(EXPECTED[row["fixing_date"]])/100))
            self.assertEqual((row["source_id"],row["record_type"],row["currency"],row["index"],row["tenor"],row["day_count"]),
                ("six_saron_corrections","fixing","CHF","CHF-SARON","ON","ACT/360"))
            self.assertEqual(row["benchmark_isin"],"CH0049613687")
            self.assertEqual(row["benchmark_fixing"],"SRFXON3")
            self.assertEqual(row["source_role"],"official_primary_administrator_correction")
            self.assertEqual(row["available_at"],RECEIVED)
            self.assertEqual(row["retrieved_at"],RECEIVED)
            self.assertEqual(row["available_at_basis"],"conservative_snapshot_receipt")
        self.assertAlmostEqual(rows[-1]["value"],-0.00027541)

    def test_raw_retains_exact_pdf_and_honest_reviewed_mapping_provenance(self):
        result=self.normalized(); raw=result["raw"]; provenance=result["provenance"]
        self.assertEqual(base64.b64decode(raw["document_base64"],validate=True),SYNTHETIC_PDF)
        self.assertEqual(raw["document_sha256"],hashlib.sha256(SYNTHETIC_PDF).hexdigest())
        self.assertEqual(raw["curated_table_sha256"],corrections._EXPECTED_TABLE_SHA256)
        self.assertEqual(provenance["notice_publication_date"],"2019-07-19")
        self.assertFalse(provenance["notice_publication_time_known"])
        self.assertFalse(provenance["original_vintage"])
        self.assertFalse(provenance["coverage"]["complete_history_asserted"])
        self.assertIn("not parsed from PDF at runtime",provenance["table_mapping_basis"])
        self.assertEqual(provenance["module_hashes"]["saron_corrections.json"],corrections._MANIFEST_HASH)
        self.assertTrue(any("SNB raw observations are retained unchanged" in warning for warning in result["warnings"]))

    def test_changed_document_and_wrong_binary_type_or_bound_reject(self):
        for binary in (SYNTHETIC_PDF+b"changed",b"<html>not a PDF</html>","%PDF-not-bytes",b"",b"%PDF-"+b"x"*corrections.MAX_BYTES):
            with self.subTest(binary_type=type(binary).__name__),self.assertRaises(ValueError):
                self.normalized(binary=binary)

    def test_wrong_fixed_source_and_unknown_publication_availability_reject(self):
        for request in ({"url":"https://example.org/notice.pdf","method":"GET"},
                        {"url":corrections.DOCUMENT_URL,"method":"POST"},None):
            with self.subTest(request=request),self.assertRaises(ValueError):self.normalized(request=request)
        for stamp in ("2019-07-18T23:00:00Z","2026-12-07T07:00:00",None):
            with self.subTest(stamp=stamp),self.assertRaises(ValueError):self.normalized(fetched_at=stamp)

    def test_manifest_wrong_series_unit_document_dates_or_values_reject(self):
        for key,value in (("benchmark_isin","CH0049613901"),("benchmark_symbol","SCRON"),
                          ("provider_unit","decimal"),("document_sha256","0"*64),
                          ("benchmark_fixing","SRFXON1"),("document_publication_time_known",True)):
            manifest=deepcopy(corrections._MANIFEST);manifest[key]=value
            with self.subTest(key=key),self.assertRaises(ValueError):corrections._verify_manifest(manifest)
        for edit in ("duplicate","omitted","wrong_value","overprecision","number","exponent","bool"):
            manifest=deepcopy(corrections._MANIFEST)
            if edit=="duplicate":manifest["corrections"][1]=manifest["corrections"][0]
            elif edit=="omitted":manifest["corrections"].pop()
            elif edit=="wrong_value":manifest["corrections"][0]["value_percent"]="0.731829"
            else:manifest["corrections"][0]["value_percent"]={"overprecision":"0.7318281","number":0.731828,"exponent":"7.31828e-1","bool":True}[edit]
            with self.subTest(edit=edit),self.assertRaises(ValueError):corrections._verify_manifest(manifest)

    def test_fetch_defaults_all_rows_and_filters_without_mutating_original_pdf_or_curated_table(self):
        with patch.object(corrections,"_download_document",return_value=SYNTHETIC_PDF) as download,patch.object(corrections,"utcnow",return_value=RECEIVED):
            all_rows=corrections.fetch("six_saron_corrections")
            chosen=corrections.fetch("six_saron_corrections",{"start_date":"2012-10-31","end_date":"2012-10-31"})
        self.assertEqual(len(all_rows["records"]),14)
        self.assertEqual([r["fixing_date"] for r in chosen["records"]],["2012-10-31"])
        self.assertEqual(chosen["raw"]["document_base64"],all_rows["raw"]["document_base64"])
        self.assertEqual(len(chosen["raw"]["curated_table"]),14)
        self.assertEqual(chosen["records"][0]["available_at"],RECEIVED)
        self.assertEqual(download.call_args.args,())
        self.assertEqual(chosen["request"]["url"],corrections.DOCUMENT_URL)

    def test_unknown_parameters_and_empty_range_fail_before_download(self):
        for params in ({"api_key":"not accepted"},{"url":"https://example.org"},{"start_date":"1999-06-29"},
                       {"start_date":"2013-01-01","end_date":"2013-01-31"},{"start_date":"2012-11-01","end_date":"2012-10-31"},
                       {"start_date":"2012-02-30"},[],{"start_date":True}):
            with self.subTest(params=params),patch.object(corrections,"_download_document") as download,self.assertRaises(ValueError):
                corrections.fetch("six_saron_corrections",params)
            download.assert_not_called()
        with self.assertRaises(ValueError):corrections.fetch("snb_saron")

    def test_fixed_download_uses_public_no_proxy_no_redirect_transport_and_read_bound(self):
        response=MagicMock();response.headers={"Content-Length":str(len(SYNTHETIC_PDF))};response.read.return_value=SYNTHETIC_PDF
        opener=MagicMock();opener.open.return_value.__enter__.return_value=response
        with patch.object(corrections.http_request,"build_opener",return_value=opener) as build:
            actual=corrections._download_document()
        self.assertEqual(actual,SYNTHETIC_PDF)
        req=opener.open.call_args.args[0]
        self.assertEqual(req.full_url,corrections.DOCUMENT_URL)
        self.assertEqual(opener.open.call_args.kwargs,{"timeout":25})
        self.assertEqual(response.read.call_args.args,(corrections.MAX_BYTES+1,))
        self.assertTrue(any(isinstance(h,corrections._NoRedirect) for h in build.call_args.args))
        proxy=next(h for h in build.call_args.args if isinstance(h,corrections.http_request.ProxyHandler))
        self.assertEqual(proxy.proxies,{})

    def test_transport_status_size_and_network_failures_are_safe(self):
        response=MagicMock();response.headers={"Content-Length":str(corrections.MAX_BYTES+1)}
        opener=MagicMock();opener.open.return_value.__enter__.return_value=response
        with patch.object(corrections.http_request,"build_opener",return_value=opener),self.assertRaises(ConnectorError):
            corrections._download_document()
        response.read.assert_not_called()
        response.headers={};response.read.return_value=b"x"*(corrections.MAX_BYTES+1)
        with patch.object(corrections.http_request,"build_opener",return_value=opener),self.assertRaises(ConnectorError):
            corrections._download_document()
        failure=http_error.HTTPError(corrections.DOCUMENT_URL,301,"moved",{},None)
        opener.open.side_effect=failure
        with patch.object(corrections.http_request,"build_opener",return_value=opener),self.assertRaisesRegex(ConnectorError,"HTTP 301"):
            corrections._download_document()
        opener.open.side_effect=http_error.URLError("network unavailable")
        with patch.object(corrections.http_request,"build_opener",return_value=opener),self.assertRaisesRegex(ConnectorError,"certificate verification enabled"):
            corrections._download_document()


if __name__=="__main__":unittest.main()
