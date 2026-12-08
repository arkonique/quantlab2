"""Shipping contracts, bounded imports and conservative information clocks."""
import json
import unittest
from unittest.mock import patch

from quantlab import shipping_data as shipping
from quantlab.connectors import ConnectorError


QUERY = {"port_id": "port1350", "start": "2026-11-20", "end": "2026-11-22"}
STAMP = "2026-12-07T20:00:00+00:00"
CSV = "MMSI,BaseDateTime,LAT,LON,SOG\n123456789,2026-11-20T12:00:00,49.3,-123.2,4.2\n"
GFW_TOKEN = "synthetic-gfw-private-token"


def port_row(day="2026-11-20", value=6):
    return {"attributes": {"date": day, "portid": "port1350", "portname": "Vancouver",
                           "country": "Canada", "ISO3": "CAN", "portcalls_cargo": value}}


class ShippingTests(unittest.TestCase):
    def test_portwatch_fixed_bounded_query_and_unknown_publication_clock(self):
        with patch.object(shipping, "_request", return_value={"features": [port_row()]}) as request:
            result = shipping.fetch("imf_portwatch", QUERY)
        url, query = request.call_args.args
        self.assertEqual(url, shipping.PORTWATCH_URL)
        self.assertEqual(query["resultRecordCount"], 1000)
        self.assertEqual(query["returnGeometry"], "false")
        self.assertIn("portid='port1350'", query["where"])
        row, = result["records"]
        self.assertEqual((row["value"], row["units"]), (6, "port_calls"))
        self.assertIsNone(row["available_at"])
        self.assertEqual(row["known_from"], result["fetched_at"])
        self.assertEqual(result["request"]["method"], "GET")
        self.assertTrue(result["provenance"]["provider_download_verified"])

    def test_portwatch_parameters_cannot_select_hosts_sql_or_unbounded_ranges(self):
        cases = [{**QUERY, "port_id": "port1' OR 1=1"}, {**QUERY, "url": "https://other.example"},
                 {**QUERY, "start": "2026-11-23"}, {**QUERY, "start": "2020-01-01"},
                 {**QUERY, "metric": "arbitrary_sql"}, {**QUERY, "end": "not-a-date"}]
        with patch.object(shipping, "_request") as request:
            for params in cases:
                with self.subTest(params=params), self.assertRaises(ConnectorError):
                    shipping.fetch("imf_portwatch", params)
        request.assert_not_called()

    def test_portwatch_rejects_provider_errors_and_partial_responses(self):
        for response in ({"error": {"code": 400}}, {"features": [], "exceededTransferLimit": True},
                         {"features": None}):
            with self.subTest(response=response), patch.object(shipping, "_request", return_value=response):
                with self.assertRaises(ConnectorError):
                    shipping.fetch("imf_portwatch", QUERY)

    def test_portwatch_rejects_ambiguous_out_of_scope_or_invalid_observations(self):
        wrong_port = port_row()
        wrong_port["attributes"]["portid"] = "port42"
        responses = [[wrong_port], [port_row("2026-11-19")], [port_row(), port_row()],
                     [port_row(value=-1)], [port_row(value=1.5)], [port_row(value=None)],
                     [port_row(value=float("nan"))]]
        for rows in responses:
            with self.subTest(rows=rows), patch.object(shipping, "_request", return_value={"features": rows}):
                with self.assertRaises(ConnectorError):
                    shipping.fetch("imf_portwatch", QUERY)

    def test_noaa_csv_preserves_event_time_without_claiming_provider_download(self):
        result = shipping.import_ais_csv(CSV, retrieved_at=STAMP)
        row, = result["records"]
        self.assertEqual(row["mmsi"], "123456789")
        self.assertEqual(row["event_time"], "2026-11-20T12:00:00+00:00")
        self.assertEqual(row["longitude"], -123.2)
        self.assertIsNone(row["available_at"])
        self.assertEqual(row["known_from"], STAMP)
        self.assertEqual(result["request"]["method"], "IMPORT")
        self.assertFalse(result["provenance"]["provider_download_verified"])
        self.assertFalse(result["provenance"]["coverage"]["complete_vessel_tracks"])

    def test_noaa_rejects_oversize_malformed_future_or_duplicate_rows(self):
        cases = ["x" * (shipping.MAX_AIS_BYTES + 1), "MMSI,LAT,LON\n123456789,1,2\n",
                 CSV.replace("49.3", "91"), CSV.replace("123456789", "123"),
                 CSV.replace("2026-11-20", "2027-01-01"), CSV + CSV.splitlines()[1] + "\n",
                 CSV.replace(",4.2", ",-1"), CSV + "123456788,2026-11-20T12:00:00,1\n"]
        for text in cases:
            with self.subTest(prefix=text[:65]), self.assertRaises(ConnectorError):
                shipping.import_ais_csv(text, retrieved_at=STAMP)

    def test_accessais_header_aliases_and_unknown_speed_sentinel(self):
        text = "mmsi,base_date_time,latitude,longitude,sog\n123456789,2026-11-20 12:00:00,49.3,-123.2,102.3\n"
        row, = shipping.import_ais_csv(text, retrieved_at=STAMP)["records"]
        self.assertIsNone(row["speed_over_ground_knots"])
        self.assertEqual(row["speed_over_ground_raw"], "102.3")
        self.assertEqual(row["event_time"], "2026-11-20T12:00:00+00:00")
        with self.assertRaisesRegex(ConnectorError, "ambiguous"):
            shipping.import_ais_csv(text.replace("latitude,", "LAT,latitude,"), retrieved_at=STAMP)

    def test_noaa_row_limit_rejects_whole_input_without_silent_truncation(self):
        with patch.object(shipping, "MAX_AIS_ROWS", 1):
            with self.assertRaisesRegex(ConnectorError, "exceeds"):
                shipping.import_ais_csv(CSV + "123456788,2026-11-20T13:00:00,49.3,-123.2,3\n", retrieved_at=STAMP)

    def test_gfw_key_and_valid_parameters_are_required_before_any_request(self):
        with patch.object(shipping, "_request") as request:
            for params, credentials in (({"query": "7831410"}, {}),
                                        ({"query": "7831410", "url": "https://other.example"}, {"api_key": GFW_TOKEN})):
                with self.subTest(params=params), self.assertRaises(ConnectorError):
                    shipping.fetch("global_fishing_watch", params, credentials)
        request.assert_not_called()

    def test_gfw_uses_fixed_bearer_endpoint_and_scrubs_saved_outputs(self):
        response = {"entries": [{"dataset": shipping.GFW_DATASET, "selfReportedInfo": [{"id": "example"}],
                                  "echo": GFW_TOKEN}], "limit": 1, "total": 2, "since": "more-results"}
        params = {"query": "7831410", "limit": 1}
        with patch.object(shipping, "_request", return_value=response) as request:
            result = shipping.fetch("global_fishing_watch", params, {"api_key": GFW_TOKEN})
        self.assertEqual(request.call_args.args[0], shipping.GFW_URL)
        self.assertEqual(request.call_args.args[1]["datasets[0]"], shipping.GFW_DATASET)
        self.assertEqual(request.call_args.kwargs["headers"]["Authorization"], "Bearer " + GFW_TOKEN)
        self.assertNotIn(GFW_TOKEN, json.dumps(result))
        self.assertIsNone(result["records"][0]["available_at"])
        self.assertFalse(result["provenance"]["coverage"]["complete_global_ais"])
        self.assertTrue(any("bounded page" in warning for warning in result["warnings"]))

    def test_gfw_rejects_oversize_pages_or_unexpected_dataset(self):
        params = {"query": "7831410", "limit": 1}
        for response in ({"entries": [{"dataset": "wrong"}]}, {"entries": [{}, {}]}, {"error": "bad"}):
            with self.subTest(response=response), patch.object(shipping, "_request", return_value=response):
                with self.assertRaises(ConnectorError):
                    shipping.fetch("global_fishing_watch", params, {"api_key": GFW_TOKEN})

    def test_gfw_latest_alias_can_resolve_to_documented_supported_versions(self):
        for version in ("v4.0", "v5.0"):
            dataset = "public-global-vessel-identity:" + version
            response = {"entries": [{"dataset": dataset, "registryInfo": [], "selfReportedInfo": []}], "total": 1}
            with self.subTest(version=version), patch.object(shipping, "_request", return_value=response):
                result = shipping.fetch("global_fishing_watch", {"query": "7831410", "limit": 3}, {"api_key": GFW_TOKEN})
            self.assertEqual(result["records"][0]["dataset"], dataset)
            self.assertEqual(result["provenance"]["coverage"]["requested_dataset"], shipping.GFW_DATASET)
            self.assertEqual(result["provenance"]["coverage"]["returned_datasets"], [dataset])

    def test_gfw_does_not_accept_other_families_or_unreviewed_dataset_versions(self):
        for dataset in ("public-global-fishing-events:v5.0", "private-global-vessel-identity:v5.0",
                        "public-global-vessel-identity:v999.0"):
            with self.subTest(dataset=dataset), patch.object(shipping, "_request", return_value={"entries": [{"dataset": dataset}]}):
                with self.assertRaisesRegex(ConnectorError, "unexpected vessel dataset"):
                    shipping.fetch("global_fishing_watch", {"query": "7831410"}, {"api_key": GFW_TOKEN})

    def test_alignment_uses_only_information_known_at_each_decision(self):
        vintage = {"date": "2026-01-01", "known_from": "2026-01-02T10:00:00Z", "value": 5}
        revised = {**vintage, "known_from": "2026-01-05T10:00:00Z", "value": 99}
        interval = {"decision_at": "2026-01-02T15:00:00Z", "start_at": "2026-01-02T15:30:00Z",
                    "end_at": "2026-01-03T15:30:00Z", "start_price": 100, "end_price": 102}
        result = shipping.causal_pairs([vintage, revised], [interval])
        self.assertEqual(result["x"], [5])
        self.assertAlmostEqual(result["y"][0], .02)
        with self.assertRaisesRegex(ConnectorError, "No shipping observation was known"):
            shipping.causal_pairs([revised], [interval])

    def test_alignment_rejects_impossible_publication_and_trade_clocks(self):
        vintage = {"date": "2026-01-01", "known_from": "2026-01-02T10:00:00Z", "value": 5}
        interval = {"decision_at": "2026-01-02T15:00:00Z", "start_at": "2026-01-02T15:30:00Z",
                    "end_at": "2026-01-03T15:30:00Z", "start_price": 100, "end_price": 102}
        cases = [([{**vintage, "known_from": "2026-01-01T10:00:00Z"}], [interval]),
                 ([vintage], [{**interval, "start_at": "2026-01-02T14:00:00Z"}]),
                 ([vintage], [interval, interval]), ([vintage], [{**interval, "start_price": 0}])]
        for rows, intervals in cases:
            with self.subTest(rows=rows, intervals=intervals), self.assertRaises(ConnectorError):
                shipping.causal_pairs(rows, intervals)


if __name__ == "__main__":
    unittest.main()
