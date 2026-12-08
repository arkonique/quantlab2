"""Worldwide shipping modes share the normal source and storage contracts."""
from copy import deepcopy
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from quantlab import connectors
from quantlab.service import Service


class ShippingRoutingTests(unittest.TestCase):
    def test_explicit_modes_route_without_replacing_legacy_requests(self):
        for source, mode, credentials in (
            ("imf_portwatch", "ports", {}),
            ("global_fishing_watch", "activity", {"api_key": "synthetic-token"}),
        ):
            with self.subTest(source=source):
                params = {"mode": mode}
                with patch("quantlab.global_shipping_data.fetch", return_value={"selected": mode}) as new:
                    self.assertEqual(connectors.fetch(source, params, credentials), {"selected": mode})
                new.assert_called_once_with(source, params, credentials)
                with patch("quantlab.shipping_data.fetch", return_value={"legacy": True}) as legacy:
                    self.assertEqual(connectors.fetch(source, {}, credentials), {"legacy": True})
                legacy.assert_called_once_with(source, {}, credentials)

    def test_unknown_mode_does_not_silently_fetch_a_legacy_sample(self):
        for source in ("imf_portwatch", "global_fishing_watch"):
            with self.subTest(source=source), patch("quantlab.shipping_data.fetch") as legacy:
                with self.assertRaisesRegex(connectors.ConnectorError, "documented global shipping mode"):
                    connectors.fetch(source, {"mode": "not-a-mode"}, {"api_key": "synthetic-token"})
                legacy.assert_not_called()

    def test_malformed_mode_values_fail_before_transport(self):
        for source in ("imf_portwatch", "global_fishing_watch", "caltrans"):
            for mode in ([], {}, True, 2):
                with self.subTest(source=source, mode=mode), \
                     patch("quantlab.connectors._request", side_effect=AssertionError("No transport")):
                    with self.assertRaises(connectors.ConnectorError):
                        connectors.fetch(source, {"mode": mode}, {"api_key": "synthetic-token"} if source == "global_fishing_watch" else {})

    def test_catalog_retains_credentials_and_worldwide_scope(self):
        sources = {row["id"]: row for row in connectors.catalog()}
        self.assertEqual(sources["imf_portwatch"]["sample_params"]["mode"], "ports")
        self.assertEqual(sources["global_fishing_watch"]["sample_params"]["mode"], "activity")
        self.assertTrue(any(field["name"] == "api_key" and field["required"]
                            for field in sources["global_fishing_watch"]["credential_fields"]))
        self.assertIn("not raw worldwide AIS", sources["imf_portwatch"]["coverage"])

    def test_empty_worldwide_queries_require_both_validation_flags(self):
        with tempfile.TemporaryDirectory() as folder:
            service = Service(Path(folder))
            for source in ("imf_portwatch", "global_fishing_watch"):
                credentials = {"api_key": "synthetic-token"} if source == "global_fishing_watch" else {}
                service.save_connection({"source_id": source, "credentials": credentials,
                    "entitlement": {"personal_use": True, "storage": True, "display": True, "redistribution": False}})
                fetched = {"source_id": source, "records": [], "raw": {"entries": []},
                    "provenance": {"schema_validated": True, "validated_empty_response": True}}
                with patch("quantlab.connectors.fetch", return_value=fetched):
                    self.assertEqual(service.fetch({"source_id": source, "params": {}})["count"], 0)
                for flag in ("schema_validated", "validated_empty_response"):
                    invalid = deepcopy(fetched)
                    invalid["provenance"][flag] = 1
                    with patch("quantlab.connectors.fetch", return_value=invalid), self.assertRaises(ValueError):
                        service.fetch({"source_id": source, "params": {}})


if __name__ == "__main__":
    unittest.main()
