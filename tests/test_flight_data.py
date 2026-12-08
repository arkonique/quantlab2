import copy
import json
import unittest
from unittest.mock import patch

from quantlab import connectors, flight_data as flight


class FlightFeedTests(unittest.TestCase):
    def setUp(self):
        self.aircraft = {"ac": [{"hex": "abc123", "flight": "TEST12 ", "lat": 40.7, "lon": -74,
            "alt_baro": 10000, "gs": 200, "seen_pos": 2.5, "seen": 1, "track": 180}],
            "total": 1, "now": 1700000000000, "msg": "No error"}
        self.xml = '<AIRPORT_STATUS_INFORMATION><Update_Time>Tue Dec 8 07:50:30 2026 GMT</Update_Time><Delay_type><Name>Airport Closures</Name><Airport_Closure_List><Airport><ARPT>JFK</ARPT><Reason>Some operations restricted</Reason><Start>Dec 08 at 07:30 UTC.</Start><Reopen>Dec 12 at 14:15 UTC.</Reopen></Airport></Airport_Closure_List></Delay_type></AIRPORT_STATUS_INFORMATION>'
        self.metar = {"icaoId": "KJFK", "obsTime": 1700000000, "reportTime": "2023-11-14T22:13:20Z",
            "receiptTime": "2023-11-14T22:15:01Z", "temp": 12, "dewp": 5, "wspd": 10, "altim": 1010,
            "lat": 40.64, "lon": -73.78, "elev": 4, "rawOb": "SYNTHETIC"}

    def test_keyless_positions_have_explicit_units_and_distinct_clocks(self):
        with patch.object(flight, "_request", return_value=self.aircraft) as network:
            result = connectors.fetch("adsb_lol", {"latitude": 40.7, "longitude": -74, "radius_nm": 25}, {})
        self.assertEqual(network.call_args.kwargs["headers"], {})
        self.assertIn("/lat/40.7/lon/-74/dist/25", network.call_args.args[0])
        row = result["records"][0]
        self.assertAlmostEqual(row["barometric_altitude_m"], 3048)
        self.assertAlmostEqual(row["velocity_m_per_s"], 200 * 1852 / 3600)
        self.assertEqual(row["callsign"], "TEST12")
        self.assertNotEqual(row["event_time"], row["last_contact"])
        self.assertNotEqual(row["last_contact"], row["response_time"])
        self.assertIsNone(row["available_at"])
        self.assertEqual(result["provenance"]["license"], "ODbL-1.0")

    def test_optional_key_is_header_only_and_redacted_from_all_saved_output(self):
        self.aircraft["debug"] = "private-test-api-key"
        with patch.object(flight, "_request", return_value=self.aircraft) as network:
            result = flight.fetch("adsb_lol", {}, {"api_key": "private-test-api-key"})
        self.assertEqual(network.call_args.kwargs["headers"], {"x-api-key": "private-test-api-key"})
        self.assertNotIn("private-test-api-key", json.dumps(result))

    def test_position_schema_count_duplicates_extent_and_nonfinite_values_rejected(self):
        cases = []
        for field, value in (("hex", "nothex"), ("lat", float("nan")), ("lat", 80), ("seen_pos", -1), ("alt_baro", "wrong")):
            raw = copy.deepcopy(self.aircraft)
            raw["ac"][0][field] = value
            cases.append(raw)
        raw = copy.deepcopy(self.aircraft)
        raw["total"] = 2
        cases.append(raw)
        raw = copy.deepcopy(self.aircraft)
        raw["ac"] *= 2
        raw["total"] = 2
        cases.append(raw)
        for raw in cases:
            with self.subTest(raw=raw), patch.object(flight, "_request", return_value=raw), self.assertRaises(connectors.ConnectorError):
                flight.fetch("adsb_lol", {})

    def test_non_icao_and_ground_altitude_do_not_become_fake_icao_or_zero_altitude(self):
        self.aircraft["ac"][0].update(hex="~abc123", alt_baro="ground")
        with patch.object(flight, "_request", return_value=self.aircraft):
            row = flight.fetch("adsb_lol", {})["records"][0]
        self.assertIsNone(row["icao24"])
        self.assertTrue(row["on_ground"])
        self.assertIsNone(row["barometric_altitude_m"])
        self.aircraft["ac"][0].pop("alt_baro")
        with patch.object(flight, "_request", return_value=self.aircraft):
            row = flight.fetch("adsb_lol", {})["records"][0]
        self.assertIsNone(row["on_ground"])

    def test_faa_xml_keeps_restriction_text_and_does_not_invent_missing_years(self):
        with patch.object(flight, "_request", return_value=self.xml):
            result = connectors.fetch("faa_nas_status", {}, {})
        summary, row = result["records"]
        self.assertEqual(summary["active_event_count"], 1)
        self.assertEqual(row["airport_code"], "JFK")
        self.assertEqual(row["start_text"], "Dec 08 at 07:30 UTC.")
        self.assertIsNone(row["event_time"])
        self.assertIsNone(row["available_at"])
        self.assertEqual(result["raw"], self.xml)
        self.assertEqual(row["source_fields"]["Reason"], ["Some operations restricted"])

    def test_zero_matching_disruptions_save_a_zero_event_summary(self):
        with patch.object(flight, "_request", return_value=self.xml):
            result = flight.fetch("faa_nas_status", {"airports": ["YYZ"]})
        self.assertEqual(len(result["records"]), 1)
        self.assertEqual(result["records"][0]["active_event_count"], 0)
        self.assertIsNone(result["records"][0]["available_at"])

    def test_external_xml_entities_and_wrong_schema_are_rejected(self):
        for raw in ('<!DOCTYPE x [<!ENTITY e SYSTEM "file:///secret">]><AIRPORT_STATUS_INFORMATION>&e;</AIRPORT_STATUS_INFORMATION>',
                    '<wrong/>', '<AIRPORT_STATUS_INFORMATION><Update_Time>Dec 8</Update_Time></AIRPORT_STATUS_INFORMATION>'):
            with self.subTest(raw=raw), patch.object(flight, "_request", return_value=raw), self.assertRaises(connectors.ConnectorError):
                flight.fetch("faa_nas_status", {})

    def test_metar_observation_receipt_and_forecast_validity_stay_distinct(self):
        with patch.object(flight, "_request", return_value=[self.metar]) as network:
            result = flight.fetch("aviation_weather", {"mode": "metar", "stations": ["KJFK"], "hours": 2})
        self.assertEqual(network.call_args.args[1], {"ids": "KJFK", "format": "json", "hours": 2})
        row = result["records"][0]
        self.assertNotEqual(row["event_time"], row["provider_receipt_time"])
        self.assertIsNone(row["available_at"])
        taf = {"icaoId": "KJFK", "issueTime": "2023-11-14T22:00:00Z", "validTimeFrom": 1700000000,
            "validTimeTo": 1700003600, "fcsts": [{"wspd": 10}], "rawTAF": "SYNTHETIC FORECAST"}
        with patch.object(flight, "_request", return_value=[taf]):
            result = flight.fetch("aviation_weather", {"mode": "taf", "stations": ["KJFK"]})
        self.assertEqual(result["records"][0]["record_type"], "aviation_taf")
        self.assertNotEqual(result["records"][0]["event_time"], result["records"][0]["valid_from"])
        self.assertEqual(result["records"][0]["forecast_periods"], [{"wspd": 10}])

    def test_unrequested_stations_ambiguous_reports_and_reversed_forecasts_fail(self):
        for raw in ([{**self.metar, "icaoId": "CYVR"}], [self.metar, self.metar],
                    [{"icaoId": "KJFK", "issueTime": "2023-11-14T22:00:00Z", "validTimeFrom": 1700003600,
                      "validTimeTo": 1700000000, "fcsts": []}]):
            mode = "taf" if "issueTime" in raw[0] else "metar"
            with self.subTest(mode=mode), patch.object(flight, "_request", return_value=raw), self.assertRaises(connectors.ConnectorError):
                flight.fetch("aviation_weather", {"stations": ["KJFK"], "mode": mode})

    def test_bounded_requests_and_extra_credentials_fail_before_network(self):
        cases = [("adsb_lol", {"radius_nm": 251}, {}), ("adsb_lol", {"latitude": True}, {}),
                 ("aviation_weather", {"stations": ["KJFK", "KJFK"]}, {}), ("aviation_weather", {"mode": "taf", "hours": 1}, {}),
                 ("faa_nas_status", {}, {"api_key": "unneeded"}), ("adsb_lol", {}, {"api_key": "new\nline"})]
        with patch.object(flight, "_request") as network:
            for source, params, credentials in cases:
                with self.subTest(source=source, params=params), self.assertRaises(connectors.ConnectorError):
                    flight.fetch(source, params, credentials)
        network.assert_not_called()

    def test_bts_catalog_and_selected_series_keep_labels_missing_values_and_raw_metadata(self):
        metadata = {"id": "crem-w557", "columns": [{"fieldName": "date", "dataTypeName": "calendar_date"},
            {"fieldName": "test_air_traffic", "name": "Test traffic in source units", "description": "Fixture only", "dataTypeName": "number"}]}
        with patch.object(flight, "_request", return_value=metadata):
            catalog = flight.fetch("bts_transportation", {"mode": "series"})
        self.assertEqual(catalog["records"][0]["series"], "test_air_traffic")
        data = [{"date": "2025-01-01T00:00:00.000", "test_air_traffic": "12.5"}, {"date": "2025-02-01T00:00:00.000"}]
        with patch.object(flight, "_request", side_effect=[metadata, data]) as network:
            result = connectors.fetch("bts_transportation", {"series": ["test_air_traffic"], "start": "2025-01-01", "end": "2025-12-31", "limit": 12}, {})
        self.assertEqual(network.call_args.args[1]["$select"], "date,test_air_traffic")
        self.assertEqual(result["records"][0]["value"], 12.5)
        self.assertIsNone(result["records"][1]["value"])
        self.assertIsNone(result["records"][0]["available_at"])
        self.assertIsNone(result["records"][0]["unit"])
        self.assertEqual(result["raw"], {"metadata": metadata, "observations": data})

    def test_bts_rejects_unapproved_fields_truncation_and_ambiguous_periods(self):
        metadata = {"id": "crem-w557", "columns": [{"fieldName": "date", "dataTypeName": "calendar_date"},
            {"fieldName": "test_series", "name": "Fixture", "dataTypeName": "number"}]}
        with patch.object(flight, "_request", return_value=metadata) as network, self.assertRaises(connectors.ConnectorError):
            flight.fetch("bts_transportation", {"series": ["test_series,other"]})
        self.assertEqual(network.call_count, 1)
        params = {"series": ["test_series"], "start": "2025-01-01", "end": "2025-12-31", "limit": 2}
        for rows in ([{"date": "2025-01-01"}] * 3, [{"date": "2025-01-01"}] * 2,
                     [{"date": "2024-01-01"}], [{"date": "2025-01-01", "test_series": "NaN"}]):
            with self.subTest(rows=rows), patch.object(flight, "_request", side_effect=[metadata, rows]), self.assertRaises(connectors.ConnectorError):
                flight.fetch("bts_transportation", params)


if __name__ == "__main__":
    unittest.main()
