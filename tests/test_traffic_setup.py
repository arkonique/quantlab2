"""Optional traffic setup reads only bundled metadata and retains normal API auth."""
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch
from urllib import error, request

from quantlab.server import api_token, make_server
from quantlab.service import Service


class TrafficSetupTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.home = Path(temporary.name)
        self.service = Service(self.home)

    def test_reading_setup_never_creates_connections_or_contacts_providers(self):
        with patch("quantlab.connectors._request", side_effect=AssertionError("No provider calls")), \
             patch.object(self.service, "connections", side_effect=AssertionError("No vault reads")):
            result = self.service.traffic_setup()
        providers = {row["source_id"]: row for row in result["providers"]}
        self.assertEqual(providers["wisconsin_511"]["state_codes"], ["WI"])
        self.assertEqual(providers["ontario_511"]["state_codes"], ["ON"])
        self.assertIn("DataFeedRequestForm", providers["penndot_traffic"]["registration_url"])
        self.assertEqual(len(result["coverage"]), 51)
        self.assertFalse(any(row["complete_traffic_or_camera_coverage"] for row in result["coverage"]))
        self.assertEqual(self.service.connections(), [])
        self.assertFalse('"credentials":' in json.dumps(result))

    def test_setup_endpoint_requires_auth_and_rejects_query_parameters(self):
        server, _ = make_server(0, self.home)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base = "http://127.0.0.1:" + str(server.server_port) + "/api/traffic/setup"
        try:
            with self.assertRaises(error.HTTPError) as denied:
                request.urlopen(base)
            self.assertIn(denied.exception.code, (401, 403))
            denied.exception.close()
            headers = {"Authorization": "Bearer " + api_token(self.service.store)}
            with request.urlopen(request.Request(base, headers=headers)) as response:
                result = json.load(response)
            self.assertEqual(len(result["coverage"]), 51)
            with self.assertRaises(error.HTTPError) as invalid:
                request.urlopen(request.Request(base + "?key=synthetic", headers=headers))
            self.assertIn(invalid.exception.code, (400, 422))
            invalid.exception.close()
        finally:
            server.shutdown()
            server.server_close()
            thread.join()


if __name__ == "__main__":
    unittest.main()
