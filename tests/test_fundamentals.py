"""Offline SEC fact ledger tests; no API requests or credentials are loaded."""
import copy
import json
import unittest
from unittest.mock import patch

from quantlab.connectors import ConnectorError
from quantlab.data_engineering import asof_records
from quantlab.fundamentals import companyfacts, normalize_companyfacts, filing_day_view

NOW = "2026-12-05T12:00:00Z"
IDENTITY = "Fixture Research fixture@example.invalid"


def fixture():
    first = {"end":"2023-12-31","val":100,"accn":"0000320193-24-000001","fy":2023,"fp":"FY","form":"10-K","filed":"2024-02-01","frame":"CY2023Q4I"}
    amended = {**first,"val":110,"accn":"0000320193-24-000002","form":"10-K/A","filed":"2024-03-01"}
    comparative = {**first,"val":110,"accn":"0000320193-25-000001","fy":2024,"filed":"2025-02-01"}
    comparative.pop("frame")
    large = {**first,"end":"2024-12-31","val":9007199254740993,"filed":"2025-02-01","accn":"0000320193-25-000001","fy":2024}
    ytd = {"start":"2024-01-01","end":"2024-06-30","val":200,"accn":"0000320193-24-000010","fy":2024,"fp":"Q2","form":"10-Q","filed":"2024-08-01"}
    quarter = {**ytd,"start":"2024-04-01","val":110,"frame":"CY2024Q2"}
    return {"cik":320193,"entityName":"Fixture Issuer","facts":{"us-gaap":{
        "Assets":{"label":"Assets","description":"Fixture","units":{"USD":[first,amended,comparative,large],"EUR":[{**first,"val":90}]}},
        "Revenues":{"label":"Revenues","units":{"USD":[ytd,quarter]}},
        "EarningsPerShareDiluted":{"label":"Diluted EPS","units":{"USD/shares":[{**quarter,"val":1.25}]}},
    }}}


class FundamentalTests(unittest.TestCase):
    def normalize(self, params=None, raw=None, timestamp=NOW):
        return normalize_companyfacts(raw or fixture(),params,fetched_at=timestamp)

    def test_accession_revisions_units_and_integer_precision_are_preserved(self):
        rows,warnings,metadata = self.normalize()
        self.assertEqual(len(rows),5)
        revised = [r for r in rows if r["unit"]=="USD" and r["end"]=="2023-12-31"]
        self.assertEqual([r["value"] for r in revised],[100,110,110])
        self.assertEqual(len({r["revision_group"] for r in revised}),1)
        self.assertEqual(len({r["record_id"] for r in revised}),3)
        self.assertEqual(len({r["filing_id"] for r in revised}),3)
        self.assertFalse(revised[0]["is_amendment"])
        self.assertTrue(revised[1]["is_amendment"])
        self.assertIsNone(revised[2]["frame"])
        self.assertEqual(next(r["value"] for r in rows if r["end"]=="2024-12-31"),9007199254740993)
        self.assertEqual(metadata["reported_units"],["EUR","USD"])
        self.assertTrue(all(r["dimensions"] == {} for r in rows))

    def test_filing_day_never_becomes_publication_and_asof_excludes_unknown(self):
        rows,_,_ = self.normalize()
        self.assertTrue(all(r["available_at"] is None for r in rows))
        self.assertTrue(all(r["retrieved_at"]==NOW for r in rows))
        self.assertEqual(asof_records(rows,"2026-12-05T12:00:00Z"),[])
        self.assertEqual(rows[0]["event_time"],"2023-12-31")
        self.assertEqual(rows[0]["event_time_precision"],"date")

    def test_duration_context_distinguishes_ytd_and_quarter(self):
        rows,_,_ = self.normalize({"concept":"Revenues","unit":"USD"})
        self.assertEqual({r["duration_days"] for r in rows},{91,182})
        self.assertEqual({r["fp"] for r in rows},{"Q2"})
        self.assertEqual(len({r["revision_group"] for r in rows}),2)
        self.assertEqual(len({r["series"] for r in rows}),2)
        self.assertTrue(all(r["period_kind"]=="duration" for r in rows))
        self.assertFalse(any("ttm" in r or "quarter_value" in r for r in rows))
        eps,_,_ = self.normalize({"concept":"EarningsPerShareDiluted"})
        self.assertEqual(eps[0]["unit"],"USD/shares")
        self.assertEqual(eps[0]["value"],1.25)

    def test_filters_are_explicit_and_limits_fail_before_truncating_revisions(self):
        rows,_,_ = self.normalize({"concept":"Assets","unit":"USD","start":"2023-01-01","end":"2023-12-31","filed_start":"2024-02-02","filed_end":"2024-12-31"})
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]["form"],"10-K/A")
        with self.assertRaisesRegex(ConnectorError,"preserve complete revision"):
            self.normalize({"limit":2})
        for params in ({"concept":"Missing"},{"unit":"JPY"}):
            with self.subTest(params=params),self.assertRaises(ConnectorError):self.normalize(params)

    def test_record_identity_is_retrieval_independent_and_exact_duplicates_only(self):
        first,_,_ = self.normalize()
        raw = fixture();raw["facts"]["us-gaap"]["Assets"]["label"] = "New label"
        units = raw["facts"]["us-gaap"]["Assets"]["units"]
        units["USD"].append(copy.deepcopy(units["USD"][0]))
        second,warnings,metadata = self.normalize(raw=raw,timestamp="2026-12-06T12:00:00Z")
        self.assertEqual({r["record_id"] for r in first},{r["record_id"] for r in second})
        self.assertEqual(len(second),len(first))
        self.assertEqual(metadata["exact_duplicates"],1)
        self.assertTrue(any("duplicate" in warning for warning in warnings))

    def test_day_view_requires_cutoff_and_preserves_intraday_unknown(self):
        rows,_,_ = self.normalize({"unit":"USD","end":"2023-12-31"})
        original = copy.deepcopy(rows)
        before = filing_day_view(rows,filed_before="2024-03-01")
        after = filing_day_view(rows,filed_before="2024-03-02")
        self.assertEqual(before[0]["value"],100)
        self.assertEqual(after[0]["value"],110)
        self.assertTrue(after[0]["is_amendment"])
        self.assertIsNone(after[0]["available_at"])
        self.assertEqual(rows,original)
        self.assertEqual(filing_day_view(rows,filed_before="2024-02-01"),[])
        with self.assertRaises(ConnectorError):filing_day_view(rows,filed_before="2024-03-01T12:00:00Z")

    def test_same_day_competing_filings_fail_only_if_selected_latest_day(self):
        raw = fixture();units=raw["facts"]["us-gaap"]["Assets"]["units"]
        conflict={**units["USD"][0],"val":105,"accn":"0000320193-24-000003"}
        units["USD"].append(conflict)
        rows,_,_ = self.normalize({"unit":"USD","end":"2023-12-31"},raw=raw)
        with self.assertRaisesRegex(ConnectorError,"same-day"):
            filing_day_view(rows,filed_before="2024-02-02")
        self.assertEqual(filing_day_view(list(reversed(rows)),filed_before="2024-03-02")[0]["value"],110)

    def test_transport_is_bounded_public_https_and_does_not_publish_identity(self):
        source_text = " " + json.dumps(fixture()) + "\n"
        with patch("quantlab.fundamentals._request",return_value=source_text) as request, patch("quantlab.fundamentals._utc",return_value=NOW):
            fetched=companyfacts({"cik":"320193","concept":"Assets","unit":"USD"},{"user_agent":IDENTITY})
        self.assertEqual(request.call_args.args[0],"https://data.sec.gov/api/xbrl/companyfacts/CIK0000320193.json")
        self.assertEqual(request.call_args.kwargs["headers"],{"User-Agent":IDENTITY})
        self.assertTrue(request.call_args.kwargs["text"])
        self.assertEqual(fetched["raw"],source_text)
        self.assertNotIn(IDENTITY,json.dumps(fetched))
        self.assertEqual(fetched["provenance"]["reported_units"],["USD"])

    def test_bad_parameters_and_identity_are_rejected_before_request(self):
        cases=[({"cik":"../bad"},{"user_agent":IDENTITY}),({"concept":"*"},{"user_agent":IDENTITY}),
               ({"limit":10001},{"user_agent":IDENTITY}),({"start":"2024-02-30"},{"user_agent":IDENTITY}),
               ({"ttm":True},{"user_agent":IDENTITY}),({},{}),({}, {"user_agent":"anonymous"}),
               ({},{"user_agent":IDENTITY+"\r\nHost: evil"}),({}, {"user_agent":IDENTITY,"api_key":"notneeded"})]
        with patch("quantlab.fundamentals._request") as request:
            for params,credentials in cases:
                with self.subTest(params=params),self.assertRaises(ConnectorError):companyfacts(params,credentials)
            request.assert_not_called()

    def test_malformed_numeric_period_and_issuer_data_fail_closed(self):
        raw=fixture();facts=raw["facts"]["us-gaap"]["Assets"]["units"]["USD"]
        facts.extend([{**facts[0],"val":True},{**facts[0],"val":float("nan")},{**facts[0],"end":"2024-02-30"}])
        rows,warnings,metadata=self.normalize(raw=raw)
        self.assertEqual(len(rows),5)
        self.assertEqual(metadata["excluded_invalid_facts"],3)
        with self.assertRaisesRegex(ConnectorError,"CIK"):
            self.normalize({"cik":"1"})
        with patch("quantlab.fundamentals._request",return_value="<html>blocked</html>"):
            with self.assertRaises(ConnectorError):companyfacts({}, {"user_agent":IDENTITY})


if __name__ == "__main__":
    unittest.main()
