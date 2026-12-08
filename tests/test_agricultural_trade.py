"""FAS route identities, units/period evidence, local subsets and key privacy."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from quantlab import agricultural_trade as fas
from quantlab.connectors import ConnectorError


KEY = {"api_key": "synthetic-private-federal-key"}
PSD = {"mode": "psd", "scope": "world", "commodity_code": "0440000", "year": 2024}
ESR = {"mode": "esr", "commodity_code": 104, "country_code": 1220, "year": 2024}
GATS = {"mode": "gats", "dataset": "census", "country_code": "CA", "year": 2024, "month": 1}


def psd_row():
    return {"commodityCode": "0440000", "countryCode": "00", "marketYear": "2024",
            "calendarYear": "2026", "month": "11", "attributeId": 4, "unitId": 4, "value": 206631.0}


def esr_row():
    return {"commodityCode": 104, "countryCode": 1220, "unitId": 1,
            "weekEndingDate": "2023-06-01T00:00:00", **dict.fromkeys(fas.ESR_VALUES, -5)}


def gats_row(annual=False):
    identity = {"year": "2010", "reporterCountryCode": "IC", "partnerCountryCode": "CA", "hS6Code": "010121"} if annual else {
        "date": "202401", "countryCode": "CA", "hS10Code": "0101210000"}
    return {**identity, "censusUOMId1": 78, "censusUOMId2": 78, "fasConvertedUOMId": 78,
            "fasNonConvertedUOMId": 78, "quantity1": 40.0, "quantity2": 0.0, "value": 294153.0}


class AgriculturalTradeTests(unittest.TestCase):
    def fetch(self, params, raw):
        with patch.object(fas, "_request", return_value=raw) as request:
            result = fas.fetch("usda_fas", params, KEY)
        return result, request

    def test_psd_preserves_forecast_marketing_year_units_and_leading_zeros(self):
        raw = [psd_row()]
        result, request = self.fetch(PSD, raw)
        self.assertEqual(request.call_args.args, (fas.BASE + "/api/psd/commodity/0440000/world/year/2024",))
        self.assertEqual(request.call_args.kwargs["headers"], {"X-Api-Key": KEY["api_key"]})
        self.assertFalse(request.call_args.kwargs["retry_429"])
        row, = result["records"]
        self.assertEqual(row["marketYear"], "2024")
        self.assertEqual((row["calendarYear"], row["month"]), ("2026", "11"))
        self.assertEqual((row["attributeId"], row["unitId"], row["value"]), (4, 4, 206631.0))
        self.assertIsNone(row["event_time"])
        self.assertIsNone(row["available_at"])
        self.assertEqual(row["known_from"], result["fetched_at"])
        self.assertEqual(result["raw"], raw)
        self.assertNotIn(KEY["api_key"], json.dumps(result))

    def test_esr_week_is_a_calendar_label_not_marketing_year_or_publication(self):
        result, request = self.fetch(ESR, [esr_row()])
        self.assertIn("/commodityCode/104/countryCode/1220/marketYear/2024", request.call_args.args[0])
        row, = result["records"]
        self.assertEqual(row["event_time"], "2023-06-01")
        self.assertEqual(row["event_time_basis"], "week_ending_calendar_label")
        self.assertEqual(row["currentMYNetSales"], -5)
        self.assertIsNone(row["available_at"])

    def test_gats_monthly_retains_original_quantities_and_customs_district(self):
        for dataset, prefix in (("census", "census"), ("customs_district", "customsDistrict")):
            for direction, suffix in (("imports", "Imports"), ("exports", "Exports"), ("reexports", "ReExports")):
                with self.subTest(dataset=dataset, direction=direction):
                    row = gats_row()
                    if dataset == "customs_district":
                        row["customsDistrictId"] = 13
                    result, request = self.fetch({**GATS, "dataset": dataset, "direction": direction}, [row])
                    self.assertTrue(request.call_args.args[0].endswith(f"/{prefix}{suffix}/partnerCode/CA/year/2024/month/1"))
                    self.assertEqual(result["raw"], [row])
                    self.assertEqual(result["records"][0]["quantity1"], 40)
                    self.assertIsNone(result["records"][0]["event_time"])

    def test_annual_reporter_and_partner_are_distinct_and_no_month_invented(self):
        params = {"mode": "gats", "dataset": "un_trade", "country_code": "IC", "year": 2010}
        result, request = self.fetch(params, [gats_row(True)])
        self.assertTrue(request.call_args.args[0].endswith("/UNTradeExports/reporterCode/IC/year/2010"))
        self.assertEqual(result["records"][0]["reporterCountryCode"], "IC")
        self.assertEqual(result["records"][0]["partnerCountryCode"], "CA")
        self.assertIsNone(result["records"][0]["available_at"])

    def test_all_documented_lookup_routes_and_schemas(self):
        fields = {"regions": "regionCode", "countries": "countryCode", "commodities": "commodityCode",
                  "units": "unitId", "attributes": "attributeId", "hs6_commodities": "hS6Code", "customs_districts": "customsDistrictId"}
        for system, resources in fas.LOOKUPS.items():
            for resource, endpoint in resources.items():
                with self.subTest(system=system, resource=resource):
                    params = {"mode": "lookup", "system": system, "resource": resource}
                    result, request = self.fetch(params, [{fields[resource]: 1}])
                    self.assertTrue(request.call_args.args[0].endswith(f"/api/{system}/{endpoint}"))
                    self.assertIsNone(result["records"][0]["event_time"])
        with self.assertRaises(ConnectorError):
            self.fetch({"mode": "lookup", "system": "psd", "resource": "units"}, [{"error": "invalid key"}])
        result, _ = self.fetch({"mode": "lookup", "system": "esr", "resource": "regions"}, [{"regionId": 1, "regionName": "Western Europe"}])
        self.assertEqual(result["records"][0]["regionId"], 1)

    def test_release_metadata_does_not_backdate_observation_availability(self):
        cases = [({"mode": "releases", "system": "psd", "commodity_code": "0440000"},
                  {"commodityCode": "0440000", "countryCode": "BR", "marketYear": "2024", "releaseYear": "2026", "releaseMonth": "11"}),
                 ({"mode": "releases", "system": "esr"},
                  {"commodityCode": 104, "marketYear": 2024, "releaseTimeStamp": "2026-11-01T08:00:00"}),
                 ({"mode": "releases", "system": "gats", "dataset": "un_trade", "direction": "imports"},
                  {"statisticalYearMonth": "202401", "productType": "I", "reporterCode": "CA", "releaseTimeStamp": "2026-11-01T08:00:00"})]
        for params, row in cases:
            with self.subTest(params=params):
                result, _ = self.fetch(params, [row])
                self.assertIsNone(result["records"][0]["available_at"])
                self.assertEqual(result["raw"], [row])

    def test_country_all_routes_and_no_silent_extra_country(self):
        for params, raw, suffix in (({**PSD, "scope": "all_countries"}, [psd_row()], "/country/all/year/2024"),
                                    ({**ESR, "scope": "all_countries"}, [esr_row()], "/allCountries/marketYear/2024")):
            params.pop("country_code", None)
            _, request = self.fetch(params, raw)
            self.assertTrue(request.call_args.args[0].endswith(suffix))
        with self.assertRaises(ConnectorError):
            self.fetch({**PSD, "country_code": "CA"}, [])

    def test_local_selection_retains_whole_response_and_exact_row_identity(self):
        raw = [{**psd_row(), "attributeId": n} for n in range(4)]
        result, _ = self.fetch({**PSD, "offset": 1, "limit": 2}, raw)
        self.assertEqual([r["provider_row_index"] for r in result["records"]], [1, 2])
        self.assertEqual(result["raw"], raw)
        self.assertEqual(result["provenance"]["selection"], {"provider_rows": 4, "offset": 1, "limit": 2,
            "returned_rows": 2, "next_offset": 3, "local_selection": True, "provider_total_coverage_verified": False})
        self.assertNotIn("offset", result["request"]["url"])

    def test_empty_provider_is_distinct_from_offset_beyond_nonempty_data(self):
        empty, _ = self.fetch(PSD, [])
        selected, _ = self.fetch({**PSD, "offset": 1}, [psd_row()])
        self.assertTrue(empty["provenance"]["schema_validated"])
        self.assertTrue(empty["provenance"]["validated_empty_response"])
        self.assertFalse(selected["provenance"]["validated_empty_response"])
        self.assertEqual(selected["records"], [])

    def test_invalid_credentials_and_request_fields_never_reach_network(self):
        bad = [{**PSD, "url": "https://other.example"}, {**PSD, "commodity_code": "440000"},
               {**PSD, "commodity_code": "../secrets"}, {**PSD, "year": True}, {**PSD, "limit": 0},
               {**PSD, "offset": -1}, {**PSD, "limit": 1.0}, {**ESR, "country_code": "1220"},
               {**GATS, "month": 13}, {**GATS, "dataset": "un_trade"}]
        with patch.object(fas, "_request") as request:
            for params in bad:
                with self.subTest(params=params), self.assertRaises(ConnectorError):
                    fas.fetch("usda_fas", params, KEY)
            for credentials in ({}, {"api_key": "a\nb"}, {**KEY, "other": "x"}, {"api_key": 42}):
                with self.subTest(credentials=list(credentials)), self.assertRaises(ConnectorError):
                    fas.fetch("usda_fas", PSD, credentials)
        request.assert_not_called()

    def test_malformed_provider_identity_period_measurement_and_error_are_rejected(self):
        cases = [(PSD, {**psd_row(), "commodityCode": "1111111"}), (PSD, {**psd_row(), "marketYear": "2023"}),
                 (PSD, {**psd_row(), "countryCode": "CA"}), (PSD, {**psd_row(), "value": float("nan")}),
                 (PSD, {**psd_row(), "value": True}), (PSD, {**psd_row(), "value": 10**1000}),
                 (ESR, {**esr_row(), "countryCode": 999}), (ESR, {**esr_row(), "weekEndingDate": "2024-02-30"}),
                 (GATS, {**gats_row(), "date": "202402"}), (GATS, {**gats_row(), "hS10Code": 101210000}),
                 (GATS, {**gats_row(), "quantity1": None, "value": "42"})]
        for params, row in cases:
            with self.subTest(params=params, fields=list(row)), self.assertRaises(ConnectorError):
                self.fetch(params, [row])
        for raw in ({"error": "key rejected"}, [None], [{"error": "failed"}]):
            with self.subTest(raw=raw), self.assertRaises(ConnectorError):
                self.fetch(PSD, raw)

    def test_response_row_bound_and_credential_echo_scrubbing(self):
        with patch.object(fas, "MAX_ROWS", 1):
            with self.assertRaises(ConnectorError):
                self.fetch(PSD, [psd_row(), psd_row()])
        raw = [{**psd_row(), "echo": KEY["api_key"]}]
        result, _ = self.fetch(PSD, raw)
        self.assertNotIn(KEY["api_key"], json.dumps(result))
        self.assertEqual(result["raw"][0]["echo"], "[REDACTED]")

    def test_catalog_contract_is_usable_and_explains_measurement_controls(self):
        path = Path(__file__).resolve().parents[1] / "data/agricultural_trade_sources.json"
        source = next(row for row in json.loads(path.read_text()) if row["id"] == "usda_fas")
        self.assertEqual(source["id"], "usda_fas")
        self.assertTrue(source["free_tier"] and source["key_required"])
        for field in ("research_use", "measurement_clock", "measurement_units", "controls"):
            self.assertTrue(source[field])
        self.assertEqual(fas._route(source["sample_params"])[0], "psd")

    def test_service_preserves_raw_units_and_accepts_only_schema_valid_empty(self):
        from quantlab.service import Service
        with tempfile.TemporaryDirectory() as home:
            service = Service(home)
            service.save_connection({"source_id": "usda_fas", "credentials": KEY,
                                     "entitlement": {"personal_use": True, "storage": True, "display": True}})
            with patch.object(fas, "_request", return_value=[psd_row()]):
                metadata = service.fetch({"source_id": "usda_fas", "params": PSD})
            self.assertEqual(service.store.dataset_raw(metadata["id"])["raw"], [psd_row()])
            saved, = service.store.dataset(metadata["id"])["records"]
            self.assertEqual((saved["unitId"], saved["attributeId"]), (4, 4))
            self.assertIsNone(saved["available_at"])
            with patch.object(fas, "_request", return_value=[]):
                empty = service.fetch({"source_id": "usda_fas", "params": PSD})
            self.assertEqual(service.store.dataset(empty["id"])["records"], [])
            with patch.object(fas, "_request", return_value={"error": "failed"}):
                with self.assertRaises(ConnectorError):
                    service.fetch({"source_id": "usda_fas", "params": PSD})


if __name__ == "__main__":
    unittest.main()
