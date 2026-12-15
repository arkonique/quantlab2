import base64
import json
from pathlib import Path
import tempfile
import threading
import unittest
from urllib import error, request
from unittest.mock import patch

from quantlab import manual_pdfs
from quantlab.sdk import APIClient, LocalClient
from quantlab.server import api_token, make_server
from quantlab.service import Service


class DatasetAssetTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.home = Path(temporary.name)
        self.service = Service(self.home)
        self.raw = {"image_base64": base64.b64encode(b"synthetic-image-bytes").decode(),
                    "mime_type": "image/png", "scene_id": "synthetic-scene"}
        self.metadata = self.service.store.save_dataset({"source_id": "synthetic_asset",
            "fetched_at": "2026-12-08T00:00:00Z", "raw": self.raw,
            "records": [{"event_time": "2026-12-07T00:00:00Z", "available_at": None, "asset_id": "sample"}],
            "provenance": {"synthetic": True}})

    def server(self):
        server, _ = make_server(0, self.home)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(lambda: (server.shutdown(), server.server_close(), thread.join()))
        return "http://127.0.0.1:" + str(server.server_port)

    def test_raw_assets_remain_hash_bound_and_accessible_to_trusted_local_sdk(self):
        result = LocalClient(self.home).dataset_raw(self.metadata["id"])
        self.assertEqual(result["dataset"]["raw_hash"], self.metadata["raw_hash"])
        self.assertEqual(result["raw"], self.raw)
        self.assertEqual(base64.b64decode(result["raw"]["image_base64"]), b"synthetic-image-bytes")
        self.assertNotIn("raw", LocalClient(self.home).dataset(self.metadata["id"]))

    def test_authenticated_remote_sdk_can_retrieve_raw_assets(self):
        base = self.server()
        client = APIClient(base, api_token(self.service.store))
        self.assertEqual(client.dataset_raw(self.metadata["id"])["raw"], self.raw)
        self.assertEqual(client.dataset(self.metadata["id"])["dataset"]["id"], self.metadata["id"])
        with self.assertRaises(error.HTTPError) as rejected:
            request.urlopen(base + "/api/datasets/" + self.metadata["id"] + "/raw")
        self.assertEqual(rejected.exception.code, 401)
        rejected.exception.close()

    def test_pdf_download_registry_is_authenticated_and_path_bounded(self):
        folder = self.home / "pdfs"
        folder.mkdir()
        sample = b"%PDF-1.4\nsynthetic transport fixture\n"
        (folder / "USER_MANUAL.pdf").write_bytes(sample)
        base = self.server()
        headers = {"Authorization": "Bearer " + api_token(self.service.store)}
        with patch.object(manual_pdfs, "_path", side_effect=lambda filename: folder / filename):
            with request.urlopen(request.Request(base + "/api/manual-pdfs", headers=headers)) as response:
                inventory = json.load(response)
            self.assertEqual({item['id'] for item in inventory}, {'user', 'research', 'reference', 'limitations', 'tutorials', 'case_studies', 'custom_nodes', 'strategy_testing'})
            self.assertTrue(next(row for row in inventory if row["id"] == "user")["available"])
            with request.urlopen(request.Request(base + "/api/manual-pdfs/user", headers=headers)) as response:
                self.assertEqual(response.headers.get_content_type(), "application/pdf")
                self.assertEqual(response.read(), sample)
            with self.assertRaises(error.HTTPError) as rejected:
                request.urlopen(request.Request(base + "/api/manual-pdfs/../../.env", headers=headers))
            self.assertEqual(rejected.exception.code, 404)
            rejected.exception.close()
        with self.assertRaises(error.HTTPError) as rejected:
            request.urlopen(base + "/api/manual-pdfs/user")
        self.assertEqual(rejected.exception.code, 401)
        rejected.exception.close()


if __name__ == "__main__":
    unittest.main()
