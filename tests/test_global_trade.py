"""Comtrade typed dimensions, unchanged measurements and public/keyed boundaries."""
import json
import tempfile
import unittest
from unittest.mock import patch

from quantlab import global_trade as trade
from quantlab.connectors import ConnectorError


PARAMS = {"mode": "preview", "reporter_code": 124, "period": "2024", "limit": 10}
KEY = {"api_key": "synthetic-private-comtrade-key"}


def row():
    return {"typeCode": "C", "freqCode": "A", "period": "2024", "reporterCode": 124,
            "partnerCode": 0, "partner2Code": 0, "flowCode": "M", "classificationCode": "H6",
            "classificationSearchCode": "HS", "cmdCode": "TOTAL", "qtyUnitCode": -1,
            "qty": 0.0, "netWgt": None, "grossWgt": 0.0, "primaryValue": 559984823566.62,
            "cifvalue": None, "fobvalue": 559984823566.62, "isAggregate": True, "isReported": False}


def response(records=None):
    records = [row()] if records is None else records
    return {"count": len(records), "data": records, "error": ""}


class GlobalTradeTests(unittest.TestCase):
    def fetch(self, params=PARAMS, raw=None, credentials=None):
        with patch.object(trade, "_request", return_value=response() if raw is None else raw) as request:
            result = trade.fetch("un_comtrade", params, credentials)
        return result, request

    def test_public_preview_is_keyless_even_with_saved_credentials(self):
        result, request = self.fetch(credentials=KEY)
        self.assertEqual(request.call_args.args[0], trade.BASE + "/public/v1/preview/C/A/HS")
        self.assertEqual(request.call_args.kwargs["headers"], {})
        self.assertEqual(request.call_args.args[1], {"reporterCode": 124, "period": "2024", "partnerCode": 0,
            "cmdCode": "TOTAL", "flowCode": "M", "maxRecords": 10, "format": "JSON"})
        self.assertNotIn(KEY["api_key"], json.dumps(result))
        observed, = result["records"]
        self.assertIsNone(observed["event_time"])
        self.assertIsNone(observed["available_at"])
        self.assertEqual(observed["known_from"], result["fetched_at"])
        self.assertEqual(observed["primaryValue"], row()["primaryValue"])

    def test_keyed_data_uses_fixed_header_and_never_query_or_premium_routes(self):
        result, request = self.fetch({**PARAMS, "mode": "data", "limit": 1000}, credentials=KEY)
        self.assertEqual(request.call_args.args[0], trade.BASE + "/data/v1/get/C/A/HS")
        self.assertEqual(request.call_args.kwargs["headers"], {"Ocp-Apim-Subscription-Key": KEY["api_key"]})
        self.assertFalse(request.call_args.kwargs["retry_429"])
        self.assertNotIn(KEY["api_key"], json.dumps(result))

    def test_weights_quantity_codes_zero_null_and_estimation_flags_stay_distinct(self):
        result, _ = self.fetch()
        actual, = result["records"]
        for name in ("qtyUnitCode", "qty", "netWgt", "grossWgt", "isAggregate", "isReported", "cifvalue", "fobvalue"):
            self.assertEqual(actual[name], row()[name])
        self.assertEqual(actual["classificationCode"], "H6")
        self.assertEqual(result["raw"], response())

    def test_monthly_services_keep_service_category_and_reporting_period(self):
        params = {**PARAMS, "type": "S", "frequency": "M", "classification": "EB10", "period": "202401", "commodity_code": "SA"}
        raw = response([{**row(), "typeCode": "S", "freqCode": "M", "period": 202401,
                         "classificationCode": "EB10", "classificationSearchCode": "EB10", "cmdCode": "SA"}])
        result, request = self.fetch(params, raw)
        self.assertTrue(request.call_args.args[0].endswith("/S/M/EB10"))
        self.assertIsNone(result["records"][0]["event_time"])

    def test_metadata_and_availability_preserve_dataset_release_clocks_only(self):
        for mode, record, suffix in (
            ("availability", {"typeCode": "C", "freqCode": "A", "period": 2024, "reporterCode": 124,
                              "classificationCode": "H6", "classificationSearchCode": "HS", "totalRecords": 5000,
                              "firstReleased": "2025-03-01T00:00:00", "lastReleased": "2026-01-01T00:00:00"}, "getDA"),
            ("metadata", {"typeCode": "C", "freqCode": "A", "period": 2024, "reporterCode": 124,
                          "notes": [{"publicationDate": "2025-03-01T00:00:00", "importValuation": "CIF"}]}, "getMetadata")):
            with self.subTest(mode=mode):
                result, request = self.fetch({**PARAMS, "mode": mode}, response([record]))
                self.assertTrue(request.call_args.args[0].endswith(f"/{suffix}/C/A/HS"))
                self.assertEqual(result["raw"]["data"], [record])
                self.assertIsNone(result["records"][0]["available_at"])

    def test_reference_table_is_bounded_local_selection_and_does_not_send_keys(self):
        raw = {"results": [{"qtyCode": n, "qtyAbbr": "kg", "qtyDescription": "kilograms"} for n in range(4)]}
        result, request = self.fetch({"mode": "reference", "resource": "units", "offset": 1, "limit": 2}, raw, KEY)
        self.assertEqual(request.call_args.args, (trade.BASE + "/files/v1/app/reference/QuantityUnits.json", None))
        self.assertEqual(request.call_args.kwargs["headers"], {})
        self.assertEqual([r["provider_row_index"] for r in result["records"]], [1, 2])
        self.assertEqual(result["provenance"]["selection"]["next_offset"], 3)
        self.assertEqual(result["raw"], raw)

    def test_invalid_requests_cannot_forward_urls_bad_keys_or_invent_paging(self):
        cases = [{**PARAMS, "mode": "bulk"}, {**PARAMS, "period": "2024,2025"}, {**PARAMS, "period": 2024},
                 {**PARAMS, "frequency": "M", "period": "202413"}, {**PARAMS, "reporter_code": True},
                 {**PARAMS, "url": "https://other.example"}, {**PARAMS, "limit": 501}, {**PARAMS, "offset": 1},
                 {**PARAMS, "commodity_code": "../keys"}, {**PARAMS, "commodity_code": "01,02"},
                 {**PARAMS, "type": "S", "classification": "HS"}, {**PARAMS, "mode": "data", "limit": 10001}]
        with patch.object(trade, "_request") as request:
            for params in cases:
                with self.subTest(params=params), self.assertRaises(ConnectorError):
                    trade.fetch("un_comtrade", params, KEY)
            for credentials in ({"api_key": "a\nb"}, {"username": "x"}, {"api_key": False}):
                with self.subTest(fields=list(credentials)), self.assertRaises(ConnectorError):
                    trade.fetch("un_comtrade", PARAMS, credentials)
            with self.assertRaisesRegex(ConnectorError, "requires"):
                trade.fetch("un_comtrade", {**PARAMS, "mode": "data"})
        request.assert_not_called()

    def test_provider_errors_wrong_dimensions_nonfinite_and_oversize_fail(self):
        bad = [response([{**row(), key: value}]) for key, value in (
            ("reporterCode", 36), ("partnerCode", 36), ("period", "2023"), ("cmdCode", "01"),
            ("flowCode", "X"), ("classificationSearchCode", "H5"), ("primaryValue", "500"),
            ("qty", float("nan")), ("netWgt", True))]
        bad += [{"error": "failed", "data": []}, {"data": None}, response([None]), response([row()] * 11)]
        for raw in bad:
            with self.subTest(raw_type=type(raw).__name__), self.assertRaises(ConnectorError):
                self.fetch(raw=raw)

    def test_empty_and_capped_responses_do_not_claim_complete_historical_coverage(self):
        empty, _ = self.fetch(raw=response([]))
        self.assertTrue(empty["provenance"]["validated_empty_response"])
        capped, _ = self.fetch({**PARAMS, "limit": 1})
        self.assertTrue(capped["provenance"]["selection"]["cap_reached"])
        self.assertFalse(capped["provenance"]["selection"]["complete_result_verified"])

    def test_provider_secret_echo_is_redacted_from_raw_and_normalized_records(self):
        raw = response([{**row(), "echo": KEY["api_key"]}])
        result, _ = self.fetch({**PARAMS, "mode": "data"}, raw, KEY)
        self.assertNotIn(KEY["api_key"], json.dumps(result))
        self.assertEqual(result["raw"]["data"][0]["echo"], "[REDACTED]")

    def test_service_keyless_preview_uses_real_catalog_dispatch_and_retains_raw(self):
        from quantlab.service import Service
        with tempfile.TemporaryDirectory() as home:
            service = Service(home)
            service.save_connection({"source_id": "un_comtrade", "credentials": {},
                                     "entitlement": {"personal_use": True, "storage": True, "display": True}})
            with patch.object(trade, "_request", return_value=response()):
                metadata = service.fetch({"source_id": "un_comtrade", "params": PARAMS})
            self.assertEqual(service.store.dataset_raw(metadata["id"])["raw"], response())
            actual, = service.store.dataset(metadata["id"])["records"]
            self.assertEqual(actual["qtyUnitCode"], -1)
            self.assertIsNone(actual["netWgt"])
            self.assertEqual(metadata["provenance"]["mode"], "preview")


if __name__ == "__main__":
    unittest.main()
