import json
import unittest
from unittest.mock import patch

from quantlab import connectors, nasdaq_data


class NasdaqTableTests(unittest.TestCase):
    def setUp(self):
        self.raw = {"datatable": {"columns": [{"name": "ticker", "type": "String"}, {"name": "date", "type": "Date"}, {"name": "close", "type": "double"}],
                                   "data": [["AAPL", "2018-09-04", 57.09]]}, "meta": {"next_cursor_id": None}}
        self.params = {"mode": "table", "table": "SHARADAR/SEP", "filters": {"ticker": "AAPL", "date": "2018-09-04"}, "limit": 5}

    def test_documented_sample_normalizes_with_schema_and_redacted_key(self):
        with patch.object(nasdaq_data, "_request", return_value=self.raw) as network:
            result = connectors.fetch("nasdaq_data_link", self.params, {"api_key": "private-nasdaq-key"})
        self.assertEqual(network.call_args.args[1]["api_key"], "private-nasdaq-key")
        self.assertNotIn("private-nasdaq-key", json.dumps(result))
        self.assertEqual(result["records"][0]["event_time"], "2018-09-04")
        self.assertIsNone(result["records"][0]["available_at"])
        self.assertEqual(result["provenance"]["column_schema"], self.raw["datatable"]["columns"])
        self.assertTrue(result["provenance"]["page_complete"])

    def test_implicit_defaults_match_the_catalog_and_never_select_another_dataset(self):
        for params,limit in (({},5),({'limit':1},1)):
            with patch.object(nasdaq_data,'_request',return_value=self.raw) as network:
                result=connectors.fetch('nasdaq_data_link',params,{'api_key':'private-nasdaq-key'})
            self.assertIn('/datatables/SHARADAR/SEP.json',network.call_args.args[0])
            query=network.call_args.args[1]
            self.assertEqual((query['ticker'],query['date'],query['qopts.per_page']),('AAPL','2018-09-04',limit))
            self.assertEqual(result['provenance']['table'],'SHARADAR/SEP')
        for params in ({'mode':'unknown'},{'start':'2024-01-01'}):
            with patch.object(connectors,'_request') as legacy,patch.object(nasdaq_data,'_request') as table,self.assertRaises(connectors.ConnectorError):
                connectors.fetch('nasdaq_data_link',params,{'api_key':'private-nasdaq-key'})
            legacy.assert_not_called();table.assert_not_called()

    def test_pagination_is_explicit_and_never_claims_a_partial_page_complete(self):
        self.raw["meta"]["next_cursor_id"] = "next-page-123"
        with patch.object(nasdaq_data, "_request", return_value=self.raw):
            result = nasdaq_data.fetch("nasdaq_data_link", self.params, {"api_key": "test-key"})
        self.assertFalse(result["provenance"]["page_complete"])
        self.assertTrue(any("More table rows" in warning for warning in result["warnings"]))

    def test_malformed_columns_and_row_width_are_rejected(self):
        variants = []
        for columns, data in (([{"name": "a"}, {"name": "a"}], [[1, 2]]), ([{"name": "a"}], [[1, 2]]), ([], [])):
            variants.append({"datatable": {"columns": columns, "data": data}})
        for raw in variants:
            with self.subTest(raw=raw), patch.object(nasdaq_data, "_request", return_value=raw), self.assertRaises(connectors.ConnectorError):
                nasdaq_data.fetch("nasdaq_data_link", self.params, {"api_key": "test-key"})

    def test_filter_identity_and_credentials_are_validated_before_network(self):
        variants = [{**self.params, "table": "../../x"}, {**self.params, "filters": {"api_key": "override"}},
                    {**self.params, "filters": {"qopts.columns": "other"}}, {**self.params, "filters": {"close.gte": float("nan")}},
                    {**self.params, "columns": ["close", "close"]}]
        with patch.object(nasdaq_data, "_request") as network:
            for params in variants:
                with self.subTest(params=params), self.assertRaises(connectors.ConnectorError):
                    nasdaq_data.fetch("nasdaq_data_link", params, {"api_key": "test-key"})
        network.assert_not_called()


if __name__ == "__main__":
    unittest.main()
