"""Generated Atlantis-shaped fixtures, not redistributed provider observations."""
from copy import deepcopy
import hashlib
import json
import math
import unittest
from unittest.mock import patch

from quantlab import atlantis_curve_data as data

RECEIVED="2026-12-07T06:00:00Z"
REQUEST={"url":data.URL,"params":{"view":"rates","currency":"CAD","type":"discount"},"method":"GET","body":None}


def fixture():
    sha="a"*64
    return {"benchmark_limitation":None,"convention":"ACT/365F discount factor","currency":"CAD","curve":"CAD-CORRA",
        "curve_source":{"object":"research/swap_trade_curves/v1/days/2026-12-04/"+sha+".json.gz","sha256":sha},
        "date":"2026-12-04","min_years":.1,"max_years":30.1,"method":"Explicit synthetic model fixture",
        "points":[{"tenor":tenor,"years":years,"value":math.exp(-.03*years)} for tenor,years in data.GRID],
        "publication":None,"source":"Atlantis Data Solutions","status":"available","terms":"Explicit synthetic terms fixture",
        "type":"discount","unit":"discount_factor","url":data.PAGE,"version":"ois-discount-v2-cad-dated"}


class AtlantisCurveDataTests(unittest.TestCase):
    def normalize(self,body=None,**extra):
        return data.normalize(json.dumps(body or fixture()),fetched_at=RECEIVED,request=deepcopy(REQUEST),**extra)

    def test_preserves_complete_export_grid_raw_bytes_and_actual_availability(self):
        body=fixture(); raw=json.dumps(body,indent=2)
        result=data.normalize(raw,fetched_at=RECEIVED,request=REQUEST)
        self.assertEqual(result["raw"],raw)
        self.assertEqual(result["provenance"]["original_json_sha256"],hashlib.sha256(raw.encode()).hexdigest())
        self.assertEqual(len(result["records"]),32)
        for row,point in zip(result["records"],body["points"]):
            self.assertEqual((row["source_tenor"],row["node_time_years"],row["discount_factor"]),(point["tenor"],point["years"],point["value"]))
            self.assertEqual(row["available_at"],RECEIVED); self.assertIsNone(row["node_date"])
            self.assertIsNone(row["source_publication_time"])
        self.assertEqual(result["provenance"]["exported_grid_range"],{"min_years":.25,"max_years":30,"points":32})
        self.assertFalse(result["provenance"]["underlying_source_hash_verified"])
        self.assertIn("Local personal research",result["provenance"]["rights_scope"])

    def test_exact_currency_role_units_source_and_version_are_required(self):
        for key,value in {"currency":"AUD","curve":"CAD-CDOR","status":"stale","type":"zero","unit":"percent",
            "convention":"ACT/360 discount factor","version":"other","source":"Other","url":"https://other.example"}.items():
            with self.subTest(key=key):
                body=fixture(); body[key]=value
                with self.assertRaisesRegex(ValueError,"identity mismatch"):self.normalize(body)

    def test_dates_future_receipts_original_publication_and_limitations_fail_closed(self):
        for change in ({"date":"2026-12-08"},{"date":"2026-02-30"},{"publication":"2026-12-04T20:00:00Z"},{"benchmark_limitation":"Not a discount curve"}):
            with self.subTest(change=change),self.assertRaises(ValueError):self.normalize(fixture()|change)
        with self.assertRaisesRegex(ValueError,"exact requested date"):self.normalize(evaluation_date="2026-12-03")
        with self.assertRaisesRegex(ValueError,"timezone"):
            data.normalize(json.dumps(fixture()),fetched_at="2026-12-07T06:00:00",request=REQUEST)

    def test_missing_reversed_duplicate_unknown_and_conflicting_grid_reject(self):
        cases=[]
        body=fixture();body["points"].pop();cases.append(body)
        body=fixture();body["points"].reverse();cases.append(body)
        body=fixture();body["points"][1]=deepcopy(body["points"][0]);cases.append(body)
        body=fixture();body["points"][0]["unknown"]=1;cases.append(body)
        body=fixture();body["points"][0]["years"]=.251;cases.append(body)
        for value in (False,".9",0,-1,float("nan"),float("inf"),1e100):
            body=fixture();body["points"][0]["value"]=value;cases.append(body)
        for body in cases:
            with self.subTest(point=body["points"][0]),self.assertRaises(ValueError):self.normalize(body)

    def test_underlying_object_hash_date_and_export_range_require_consistency(self):
        cases=[]
        for key,value in (("sha256","bad"),("object","research/other.json.gz")):
            body=fixture();body["curve_source"][key]=value;cases.append(body)
        for key,value in (("min_years",.5),("max_years",29),("max_years",float("inf")),("min_years",False)):
            body=fixture();body[key]=value;cases.append(body)
        for body in cases:
            with self.subTest(body=body),self.assertRaises(ValueError):self.normalize(body)

    def test_duplicate_json_html_empty_metadata_and_bounded_size_reject(self):
        raw=json.dumps(fixture()).replace('"currency": "CAD"','"currency": "CAD", "currency":"CAD"')
        for text in (raw,"<html>error</html>","[]","x"*(data.MAX_BYTES+1)):
            with self.subTest(prefix=text[:20]),self.assertRaises(ValueError):
                data.normalize(text,fetched_at=RECEIVED,request=REQUEST)
        for key in ("method","terms","curve_source","publication","benchmark_limitation","date","points"):
            body=fixture();body.pop(key)
            with self.assertRaises(ValueError):self.normalize(body)

    def test_request_identity_and_date_conflicts_reject(self):
        for change in ({"url":"https://other.example"},{"method":"POST"},{"body":{}},{"params":{}},{"params":REQUEST["params"]|{"date":"2026-12-03"}},
                       {"params":REQUEST["params"]|{"api_key":"unsupported"}}):
            with self.subTest(change=change),self.assertRaises(ValueError):
                data.normalize(json.dumps(fixture()),fetched_at=RECEIVED,request=REQUEST|change)

    def test_fetch_is_single_fixed_public_request_with_no_credential_or_retry(self):
        with patch.object(data,"utcnow",side_effect=["2026-12-07T05:59:59Z",RECEIVED]),patch.object(data,"_request",return_value=json.dumps(fixture())) as fetch:
            result=data.fetch(params={"date":"2026-12-04","currency":"CAD"})
        fetch.assert_called_once_with(data.URL,{"view":"rates","currency":"CAD","type":"discount","date":"2026-12-04"},text=True,retry_429=False)
        self.assertEqual(result["fetched_at"],RECEIVED)
        self.assertEqual(result["provenance"]["request_started_at"],"2026-12-07T05:59:59Z")

    def test_bad_source_controls_credentials_and_dates_never_fetch(self):
        calls=[{"source_id":"other"},{"params":{"currency":"AUD"}},{"params":{"limit":2}},
               {"params":{"date":"2026-02-30"}},{"params":[]},{"credentials":{"api_key":"not-used"}}]
        with patch.object(data,"_request") as fetch:
            for kwargs in calls:
                with self.subTest(kwargs=kwargs),self.assertRaises(ValueError):data.fetch(**kwargs)
            fetch.assert_not_called()


if __name__=="__main__":unittest.main()
