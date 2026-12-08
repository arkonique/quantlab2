import json
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

from quantlab import connectors, sharadar


KEY = "fixture-key-87420"
DATES = {"from": "2019-01-01", "to": "2019-01-07"}


def price(ticker="AAPL", day="2019-01-02"):
    return {"ticker": ticker, "date": day, "open": 30.0, "high": 32.0, "low": 29.0, "close": 31.0, "volume": 1000,
            "closeadj": 29.5, "closeunadj": 124.0, "lastupdated": "2026-12-01"}


def master(permanent="194817", ticker="META", table="stocks"):
    return {"table": table, "permaticker": permanent, "ticker": ticker, "name": "Example issuer", "isdelisted": "N",
            "firstpricedate": "2012-05-18", "lastpricedate": "2026-12-04", "firstadded": "2014-09-26", "lastupdated": "2026-12-05",
            "relatedtickers": "FB", "exchange": "NASDAQ", "category": "Domestic Common Stock"}


def action():
    return {"date": "2022-06-09", "ticker": "META", "action": "tickerchangefrom", "name": "Example issuer", "value": None,
            "contraticker": "FB", "contraname": "Example issuer"}


class SharadarTests(unittest.TestCase):
    def fetch(self, table, rows, params=None, envelope=False):
        params = params if params is not None else ({} if table == "tickers" else ({"from": "2022-06-01", "to": "2022-06-30"} if table == "actions" else dict(DATES)))
        raw = json.dumps({"data": rows} if envelope else rows)
        with patch.object(connectors, "_request", return_value=raw) as transport:
            result = sharadar.fetch("sharadar_" + table, params, {"api_key": KEY})
        return result, transport

    def test_source_definitions_are_explicitly_optional_paid_and_keyed(self):
        definitions = sharadar.definitions()
        self.assertEqual({s["id"] for s in definitions}, set(sharadar.TABLES))
        for source in definitions:
            self.assertFalse(source["free_tier"])
            self.assertFalse(source["validation"]["live_verified"])
            self.assertEqual(source["credential_fields"], [{"name": "api_key", "label": "Your Sharadar API key (licensed scope)", "required": True, "secret": True}])

    def test_own_key_required_and_sample_keys_rejected_before_network(self):
        cases = (None, {}, {"api_key": ""}, {"api_key": "xy"}, {"api_key": "demo"}, {"api_key": "test-api-key"},
                 {"api_key": "abc\r\nx"}, {"api_key": "abc def"}, {"api_key": KEY, "endpoint": "https://private"})
        with patch.object(connectors, "_request") as transport:
            for credentials in cases:
                with self.subTest(credentials=bool(credentials)), self.assertRaises(sharadar.SharadarError):
                    sharadar.fetch("sharadar_tickers", {}, credentials)
            transport.assert_not_called()

    def test_fixed_endpoint_explicit_window_and_single_attempt(self):
        result, transport = self.fetch("stocks", [price()], {**DATES, "ticker": "AAPL", "limit": 10, "skip": 0})
        args, kwargs = transport.call_args
        self.assertEqual(args[0], "https://api.sharadar.com/v1.0/data/stocks")
        self.assertEqual(args[1]["format"], "json")
        self.assertEqual(args[1]["api_key"], KEY)
        self.assertFalse(kwargs["retry_429"])
        self.assertTrue(kwargs["text"])
        transport.assert_called_once()
        self.assertNotIn(KEY, json.dumps(result))
        self.assertEqual(result["request"]["automatic_pages"], 0)

    def test_provider_fields_preserved_and_adjustment_distinction(self):
        original = price()
        original["new_vendor_field"] = {"unit": "USD"}
        raw = "  " + json.dumps([original]) + "\n"
        with patch.object(connectors, "_request", return_value=raw):
            result = sharadar.fetch("sharadar_stocks", DATES, {"api_key": KEY})
        row = result["records"][0]
        self.assertEqual(row["provider_record"], original)
        self.assertEqual(row["closeunadj"], 124)
        self.assertEqual(row["closeadj"], 29.5)
        self.assertEqual(row["close"], 31)
        self.assertEqual(result["raw"], raw)
        self.assertIn("split_adjusted", row["price_adjustment"])

    def test_ids_are_namespaced_shareclass_ids_not_tickers(self):
        result, _ = self.fetch("tickers", [master(), master("194818", "META.B"), master("194819", "META", "holdings_investor")])
        a, b, investor = result["records"]
        self.assertEqual(a["instrument_id"], "sharadar:permaticker:194817")
        self.assertNotEqual(a["instrument_id"], b["instrument_id"])
        self.assertIsNone(investor["instrument_id"])
        self.assertEqual(investor["identity_status"], "not_an_instrument")
        self.assertIsNone(a["event_time"])
        self.assertIsNone(a["available_at"])
        self.assertEqual(a["known_from"], result["fetched_at"])

    def test_actions_and_prices_do_not_guess_identity_or_publication(self):
        for table, row in (("actions", action()), ("stocks", price()), ("funds", price("SPY"))):
            result, _ = self.fetch(table, [row], envelope=True)
            normalized = result["records"][0]
            self.assertIsNone(normalized["instrument_id"])
            self.assertIsNone(normalized["available_at"])
            self.assertEqual(normalized["event_time"], row["date"])
            self.assertFalse(result["coverage"]["identity_join_performed"])
            self.assertFalse(result["coverage"]["terminal_outcomes_verified"])

    def test_limits_and_skip_never_claim_complete_universe(self):
        result, _ = self.fetch("stocks", [price()], {**DATES, "limit": 1})
        self.assertTrue(result["coverage"]["limit_reached"])
        self.assertFalse(result["coverage"]["query_result_complete"])
        self.assertEqual(result["coverage"]["next_skip"], 1)
        result, _ = self.fetch("stocks", [], {**DATES, "limit": 5, "skip": 10})
        self.assertFalse(result["coverage"]["query_result_complete"])
        result, _ = self.fetch("stocks", [], {**DATES, "limit": 5})
        self.assertTrue(result["coverage"]["query_result_complete"])
        self.assertFalse(result["coverage"]["complete"])
        with patch.object(connectors, "_request", return_value=json.dumps([price(), price(day="2019-01-03")])):
            with self.assertRaisesRegex(sharadar.SharadarError, "limit"):
                sharadar.fetch("sharadar_stocks", {**DATES, "limit": 1}, {"api_key": KEY})

    def test_envelope_more_hint_disables_exhausted_claim(self):
        with patch.object(connectors, "_request", return_value=json.dumps({"data": [], "has_more": True})):
            result = sharadar.fetch("sharadar_stocks", DATES, {"api_key": KEY})
        self.assertFalse(result["coverage"]["query_result_complete"])
        self.assertTrue(result["coverage"]["possible_more_pages"])

    def test_query_rejections_make_no_requests(self):
        cases = [("stocks", {}), ("actions", {"from": "2019-01-01"}), ("funds", {**DATES, "permaticker": 1}),
                 ("stocks", {**DATES, "years": "full"}), ("stocks", {**DATES, "fields": "close"}), ("stocks", {**DATES, "endpoint": "https://localhost"}),
                 ("stocks", {**DATES, "format": "csv"}), ("stocks", {**DATES, "limit": 10001}), ("stocks", {**DATES, "skip": -1}),
                 ("stocks", {**DATES, "sort": "date.asc;DROP"}), ("tickers", {"table": "arbitrary"}), ("tickers", {"permaticker": True}),
                 ("stocks", {"from": "2019-02-30", "to": "2020-01-01"}), ("stocks", {"from": "2020-01-01", "to": "2019-01-01"})]
        with patch.object(connectors, "_request") as transport:
            for table, params in cases:
                with self.subTest(table=table, params=params), self.assertRaises(sharadar.SharadarError):
                    sharadar.fetch("sharadar_"+table, params, {"api_key": KEY})
            transport.assert_not_called()

    def test_provider_response_must_respect_explicit_filters(self):
        cases = [("stocks", [price(day="2020-01-01")], DATES),
                 ("stocks", [price("MSFT")], {**DATES, "ticker": "AAPL"}),
                 ("tickers", [master()], {"permaticker": "194818"}),
                 ("tickers", [master()], {"table": "funds"})]
        for table, rows, params in cases:
            with self.subTest(table=table), self.assertRaises(sharadar.SharadarError):
                self.fetch(table, rows, params)

    def test_bad_schema_and_provider_errors_rejected_with_safe_raw_evidence(self):
        cases = ("<html>login</html>", "null", "{}", '{"error":"'+KEY+' quota"}', '[{"ticker":"AAPL"}]',
                 '[1]', '{"data":[],"data":[]}', '[{"x":NaN}]', '{"table":"stocks","files":[]}')
        for raw in cases:
            with self.subTest(raw=raw[:20]), patch.object(connectors, "_request", return_value=raw):
                with self.assertRaises(sharadar.SharadarError) as failure:
                    sharadar.fetch("sharadar_stocks", DATES, {"api_key": KEY})
                self.assertNotIn(KEY, str(failure.exception))
                self.assertNotIn(KEY, failure.exception.raw_response)
                self.assertNotIn(KEY, json.dumps(failure.exception.request))

    def test_429_is_single_attempt_and_key_safe(self):
        failure = connectors.ConnectorError("HTTP429 https://api.sharadar.com/?api_key="+KEY)
        with patch.object(connectors, "_request", side_effect=failure) as transport:
            with self.assertRaises(sharadar.SharadarError) as captured:
                sharadar.fetch("sharadar_stocks", DATES, {"api_key": KEY})
            self.assertFalse(transport.call_args.kwargs["retry_429"])
            transport.assert_called_once()
        self.assertNotIn(KEY, str(captured.exception))

    def test_credentials_echo_redacted_in_raw_fields_and_envelope(self):
        row = master()
        row["provider_record"] = KEY
        row["available_at"] = "provider-unverified"
        row["note"] = KEY
        raw = json.dumps({"data": [row], "request_echo": KEY})
        with patch.object(connectors, "_request", return_value=raw):
            result = sharadar.fetch("sharadar_tickers", {}, {"api_key": KEY})
        self.assertNotIn(KEY, json.dumps(result))
        self.assertIsNone(result["records"][0]["available_at"])
        self.assertEqual(result["records"][0]["provider_record"]["available_at"], "provider-unverified")

    def test_json_escaped_keys_redacted_and_loaded_source_hash_used(self):
        key = 'fixture-ñ-"\\8742'
        row = master()
        row["note"] = key
        for raw in (json.dumps([row], ensure_ascii=True), json.dumps([row], ensure_ascii=False)):
            with patch.object(connectors, "_request", return_value=raw), patch.object(sharadar.Path, "read_bytes", side_effect=AssertionError("must use loaded adapter identity")):
                result = sharadar.fetch("sharadar_tickers", {}, {"api_key": key})
            self.assertEqual(json.loads(result["raw"])[0]["note"], "[REDACTED]")
            self.assertEqual(result["provenance"]["adapter_sha256"], sharadar._SOURCE_HASH)
            self.assertEqual(result["provenance"]["module_hashes"]["sharadar.py"], sharadar._SOURCE_HASH)
        with patch.object(connectors, "_request", return_value=json.dumps({"error": key}, ensure_ascii=True)):
            with self.assertRaises(sharadar.SharadarError) as failure:
                sharadar.fetch("sharadar_tickers", {}, {"api_key": key})
        self.assertEqual(json.loads(failure.exception.raw_response)["error"], "[REDACTED]")
        self.assertEqual(failure.exception.adapter_sha256, sharadar._SOURCE_HASH)


if __name__ == "__main__":
    unittest.main()
