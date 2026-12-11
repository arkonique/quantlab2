import json
import unittest
from unittest.mock import patch

from quantlab import free_public_data as p
from quantlab.connectors import ConnectorError


class PublicDataTests(unittest.TestCase):
    def statcan(self, **changes):
        point = {"refPer": "2026-10-01", "value": 170.4, "releaseTime": "2026-11-16T08:30", "scalarFactorCode": 0}
        point.update(changes)
        return [{"status": "SUCCESS", "object": {"responseStatusCode": 0, "vectorId": 41690973,
                 "productId": 18100004, "vectorDataPoint": [point]}}]

    def test_statcan_release_clock_is_not_invented(self):
        with patch.object(p, "_request", return_value=self.statcan()) as request:
            result = p.fetch("statcan", {"latest_n": 1})
        self.assertEqual(request.call_args.kwargs["body"], [{"vectorId": 41690973, "latestN": 1}])
        row = result["records"][0]
        self.assertIsNone(row["available_at"])
        self.assertEqual(row["known_from"], row["retrieved_at"])
        self.assertEqual(row["provider_release_time"], "2026-11-16T08:30")
        self.assertEqual(row["value"], 170.4)
        self.assertIn("free_public_data.py", result["provenance"]["module_hashes"])

    def test_invalid_bounds_are_rejected_before_network(self):
        for params in ({"vector_ids": [True]}, {"vector_ids": [1, 1]}, {"latest_n": 121}, {"url": "https://example.com"}):
            with self.subTest(params=params), patch.object(p, "_request") as request, self.assertRaises(ConnectorError):
                p.fetch("statcan", params)
            request.assert_not_called()

    def test_failed_missing_and_nonfinite_vectors_are_rejected(self):
        for raw in ([], [None], [{"status": "FAILURE"}], self.statcan(value=float("nan"))):
            with self.subTest(raw=raw), patch.object(p, "_request", return_value=raw), self.assertRaises(ConnectorError):
                p.fetch("statcan", {"latest_n": 1})

    def test_canadabuys_import_preserves_raw_and_date_uncertainty(self):
        raw = "referenceNumber-numeroReference,publicationDate-datePublication,title-titre-eng\ncb-1,2026-12-07,Bridge tender\ncb-2,2026-12-07,Road tender\n"
        with patch.object(p, "_request") as request:
            result = p.fetch("canadabuys", {"mode": "csv_import", "csv_text": raw, "limit": 1})
        request.assert_not_called()
        self.assertEqual(len(result["records"]), 1)
        self.assertEqual(result["raw"], raw)
        self.assertEqual(result["request"]["method"], "IMPORT")
        self.assertNotIn("csv_text", result["request"]["params"])
        self.assertFalse(result["provenance"]["provider_download_verified"])
        self.assertIsNone(result["records"][0]["available_at"])
        self.assertTrue(result["warnings"])

    def test_canadabuys_uses_only_fixed_official_urls(self):
        raw = "referenceNumber-numeroReference,publicationDate-datePublication,title-titre-eng\ncb-1,2026-12-07,Bridge tender\n"
        with patch.object(p, "_request", return_value=raw) as request:
            result = p.fetch("canadabuys", {"dataset": "new_tenders"})
        self.assertEqual(request.call_args.args[0], p.CANADABUYS["new_tenders"])
        self.assertTrue(result["provenance"]["provider_download_verified"])
        with patch.object(p, "_request") as request, self.assertRaises(ConnectorError):
            p.fetch("canadabuys", {"dataset": "https://example.com"})
        request.assert_not_called()

    def test_wrong_or_empty_official_export_schema_is_rejected(self):
        for raw in ("date,value\n2026-01-01,3\n", "referenceNumber-numeroReference,publicationDate-datePublication,title-titre-eng\n"):
            with self.subTest(raw=raw), self.assertRaises(ConnectorError):
                p.fetch("canadabuys", {"mode": "csv_import", "csv_text": raw})

    def test_canadabuys_allows_blank_publication_date_but_rejects_malformed_date(self):
        raw = "referenceNumber-numeroReference,publicationDate-datePublication,title-titre-eng\ncb-1,,Draft notice\ncb-2,2026-12-07,Published notice\n"
        result = p.fetch("canadabuys", {"mode": "csv_import", "csv_text": raw})
        self.assertEqual(len(result["records"]), 2)
        self.assertIsNone(result["records"][0]["date"])
        self.assertIsNone(result["records"][0]["event_time"])
        self.assertEqual(result["records"][1]["date"], "2026-12-07")
        bad = "referenceNumber-numeroReference,publicationDate-datePublication,title-titre-eng\ncb-1,not-a-date,Broken\n"
        with self.assertRaises(ConnectorError):
            p.fetch("canadabuys", {"mode": "csv_import", "csv_text": bad})


if __name__ == "__main__":
    unittest.main()
