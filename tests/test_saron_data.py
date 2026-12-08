"""Exact SNB SARON close identity, precision, availability and missing data."""
import hashlib
import json
import unittest
from unittest.mock import patch

from quantlab import saron_data as saron
from quantlab.connectors import ConnectorError

RECEIVED = "2026-12-06T23:02:58.132909+00:00"
REQUEST = {"url": saron.CSV_URL, "method": "GET"}


def csv_body(rows=None):
    rows = rows if rows is not None else [
        '"2026-11-10";"H0";"-0.038942"',
        '"2026-11-10";"H6";"-0.0387"',
        '"2026-11-11";"H0";"-0.03709"',
        '"2026-11-12";"H0";',
        '"2026-11-13";"H0";"-0.036638"',
    ]
    return '"CubeId";"zirepo"\n"PublishingDate";"2026-11-23 09:00"\n\n"Date";"D0";"Value"\n' + "\n".join(rows) + "\n"


class SaronDataTests(unittest.TestCase):
    def test_h0_close_only_preserves_full_percentage_precision_and_receipt(self):
        raw = csv_body()
        result = saron.normalize_snb(raw, fetched_at=RECEIVED, request=REQUEST)
        self.assertEqual(len(result["records"]), 3)
        first = result["records"][0]
        self.assertEqual((first["source_id"], first["record_type"], first["currency"], first["index"], first["tenor"], first["day_count"]),
            ("snb_saron", "fixing", "CHF", "CHF-SARON", "ON", "ACT/360"))
        self.assertEqual(first["value"], -0.00038942)
        self.assertEqual(result["records"][1]["value"], -0.0003709)
        self.assertEqual(first["provider_fields"]["provider_value_percent"], "-0.038942")
        self.assertEqual(first["available_at"], RECEIVED)
        self.assertEqual(first["retrieved_at"], RECEIVED)
        self.assertEqual(first["benchmark_isin"], "CH0049613687")
        self.assertEqual(first["provider_series"], "zirepo/D0(H0)")
        self.assertEqual(result["raw"], raw)
        self.assertEqual(result["provenance"]["snapshot_sha256"], hashlib.sha256(raw.encode()).hexdigest())
        self.assertFalse(result["provenance"]["original_vintage"])
        self.assertEqual(result["provenance"]["provider_publishing_date"], "2026-11-23 09:00")
        self.assertEqual(result["provenance"]["coverage"]["last_observation"], "2026-11-13")
        self.assertFalse(result["provenance"]["coverage"]["complete_history_asserted"])
        self.assertEqual(result["provenance"]["official_schema_proof"]["metadata"]["unit"], "In percent")
        self.assertEqual(result["provenance"]["official_schema_proof"]["dimensions"]["sha256"], "dbfbb58514b1b49aa7ab11314c06578e938d3d8db36949058b8527a07795db54")

    def test_official_metadata_integrity_and_exact_percentage_unit_are_checked(self):
        manifest = json.loads(saron._MANIFEST_BYTES)
        manifest["dimensions_proof"]["body_utf8"] += " "
        with self.assertRaisesRegex(ValueError, "hash"):
            saron._schema_proof(manifest)
        manifest = json.loads(saron._MANIFEST_BYTES)
        proof = manifest["series_metadata_proof"]
        proof["body_utf8"] = proof["body_utf8"].replace('"In percent"', '"Basis points"')
        proof["sha256"] = hashlib.sha256(proof["body_utf8"].encode()).hexdigest()
        with self.assertRaisesRegex(ValueError, "percentage"):
            saron._schema_proof(manifest)

    def test_missing_days_and_2019_corrections_are_diagnostics_never_synthetic(self):
        result = saron.normalize_snb(csv_body(), fetched_at=RECEIVED, request=REQUEST)
        self.assertEqual([r["fixing_date"] for r in result["records"]], ["2026-11-10", "2026-11-11", "2026-11-13"])
        self.assertIn("2012-10-31", result["provenance"]["coverage"]["missing_administrator_2019_correction_dates"])
        self.assertTrue(any("no missing rates are filled" in warning for warning in result["warnings"]))

    def test_preofficial_observations_are_excluded_without_rounding_legitimate_short_numbers(self):
        raw = csv_body(['"1999-06-21";"H0";"0.7"', '"1999-06-30";"H0";"2.5"'])
        result = saron.normalize_snb(raw, fetched_at=RECEIVED, request=REQUEST)
        self.assertEqual([r["fixing_date"] for r in result["records"]], ["1999-06-30"])
        self.assertEqual(result["records"][0]["value"], .025)
        self.assertEqual(result["provenance"]["excluded_preofficial_observations"], 1)

    def test_wrong_cube_schema_series_and_compound_substitution_reject(self):
        for raw in (
            csv_body().replace('"CubeId";"zirepo"', '"CubeId";"snbgwdzid"'),
            csv_body().replace('"Date";"D0";"Value"', '"Date";"D0";"Value";"Currency"'),
            csv_body(['"2026-11-10";"H9";"-0.038942"']),
            csv_body(['"2026-11-10";"H6";"-0.0387"']),
            csv_body(['"2026-11-10";"H0";']),
        ):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                saron.normalize_snb(raw, fetched_at=RECEIVED, request=REQUEST)

    def test_nonfinite_exponent_overprecision_and_malformed_rows_reject(self):
        for value in ("NaN", "Infinity", "-3.8942e-2", "-0.0389421", "-0,038942", "1001", "True"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                saron.normalize_snb(csv_body([f'"2026-11-10";"H0";"{value}"']), fetched_at=RECEIVED, request=REQUEST)
        with self.assertRaises(ValueError):
            saron.normalize_snb(csv_body(['"2026-11-10";"H0";"-0.038942";"extra"']), fetched_at=RECEIVED, request=REQUEST)

    def test_duplicate_invalid_weekend_and_future_close_dates_reject(self):
        repeated = ['"2026-11-10";"H0";"-0.038942"'] * 2
        for rows in (repeated, ['"2026-02-30";"H0";"-0.038942"'], ['"2026-11-14";"H0";"-0.038942"']):
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                saron.normalize_snb(csv_body(rows), fetched_at=RECEIVED, request=REQUEST)
        with self.assertRaisesRegex(ValueError, "earliest possible market close"):
            saron.normalize_snb(csv_body(['"2026-11-10";"H0";"-0.038942"']), fetched_at="2026-11-10T15:59:59Z", request=REQUEST)
        with self.assertRaises(ValueError):
            saron.normalize_snb(csv_body(), fetched_at="2026-12-06T23:02:58", request=REQUEST)

    def test_fetch_fixed_public_endpoint_filters_requested_window_and_uses_postreceipt_clock(self):
        with patch.object(saron.os, "name", "nt"), patch.object(saron.windows_http, "get_public_bytes", return_value=csv_body().encode()) as transport, patch.object(saron, "_request") as other_transport, patch.object(saron, "utcnow", return_value=RECEIVED):
            result = saron.fetch("snb_saron", {"start_date": "2026-11-11", "end_date": "2026-11-13"})
        self.assertEqual([r["fixing_date"] for r in result["records"]], ["2026-11-11", "2026-11-13"])
        self.assertEqual(transport.call_args.args, (saron.CSV_URL,))
        self.assertEqual(transport.call_args.kwargs, {"max_bytes": 8*1024*1024, "timeout": 30})
        other_transport.assert_not_called()
        self.assertEqual(result["records"][0]["available_at"], RECEIVED)
        self.assertNotIn("api_key", result["request"])

    def test_empty_recent_range_reports_source_last_date_and_rejects_unbounded_parameters(self):
        with patch.object(saron.os, "name", "posix"), patch.object(saron, "_request", return_value=csv_body()), patch.object(saron, "utcnow", return_value=RECEIVED):
            with self.assertRaisesRegex(ConnectorError, "2026-11-13"):
                saron.fetch("snb_saron", {"start_date": "2026-11-16", "end_date": "2026-11-20"})
        for params in ({"start_date": "1999-06-29", "end_date": "1999-06-30"}, {"url": "https://example.org"}, {"start_date": "2000-01-01", "end_date": "2026-11-13"}):
            with self.subTest(params=params), self.assertRaises(ValueError):
                saron.fetch("snb_saron", params)
        with self.assertRaises(ValueError):
            saron.fetch("saron_compound")


if __name__ == "__main__":
    unittest.main()
