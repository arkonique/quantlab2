import contextlib
import io
import json
from pathlib import Path
import tempfile
import threading
import unittest
from urllib import error, request

from quantlab.cli import execute, parser
from quantlab.sdk import APIClient, LocalClient
from quantlab.server import api_token, make_server
from quantlab.service import Service


class ProjectAPITests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        self.service = Service(self.home)
        server, _ = make_server(0, self.home)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(lambda: (server.shutdown(), server.server_close(), thread.join()))
        self.base = "http://127.0.0.1:" + str(server.server_port)
        self.api = APIClient(self.base, api_token(self.service.store))

    def test_api_sdk_and_cli_share_persistent_revisions_and_reject_stale_edits(self):
        created = self.api.create_project(name="Hypothesis", hypothesis="Test the research question", notes="First version")
        identifier = created["project_id"]
        revised = LocalClient(self.home).revise_project(identifier, 1, notes="Added the comparison plan")
        self.assertEqual(revised["revision"], 2)
        self.assertEqual(self.api.project(identifier, 1)["notes"], "First version")
        self.assertEqual(self.api.project(identifier)["notes"], "Added the comparison plan")
        self.assertEqual(self.api.projects()[0]["project_id"], identifier)
        with self.assertRaises(error.HTTPError) as rejected:
            self.api.revise_project(identifier, 1, notes="Stale overwrite")
        self.assertEqual(rejected.exception.code, 400)
        rejected.exception.close()
        captured = io.StringIO()
        with contextlib.redirect_stdout(captured):
            execute(parser().parse_args(["--home", str(self.home), "project", identifier, "--revision", "1"]))
        self.assertEqual(json.loads(captured.getvalue())["notes"], "First version")
        mappings = self.api.project_entities(identifier, "2026-12-08")
        self.assertEqual(mappings["mappings"], [])

    def test_project_api_is_authenticated_and_exact_routes_do_not_return_other_artifacts(self):
        project = self.api.create_project(name="Private research", hypothesis="A private local question")
        with self.assertRaises(error.HTTPError) as rejected:
            request.urlopen(self.base + "/api/projects/" + project["project_id"])
        self.assertEqual(rejected.exception.code, 401)
        rejected.exception.close()
        for path in ("/api/projects/" + project["project_id"] + "/extra", "/api/projects/" + project["project_id"] + "?revision=invalid"):
            with self.subTest(path=path), self.assertRaises(error.HTTPError) as rejected:
                self.api.request(path)
            self.assertEqual(rejected.exception.code, 400)
            rejected.exception.close()


if __name__ == "__main__":
    unittest.main()
