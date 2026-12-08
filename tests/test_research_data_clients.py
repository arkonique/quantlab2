import base64
from contextlib import redirect_stderr, redirect_stdout
import copy
from datetime import datetime, timedelta, timezone
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch
import urllib.error
import urllib.request
import uuid

from quantlab import cli, native, research_projects, research_scripts
from quantlab.sdk import APIClient, LocalClient
from quantlab.server import api_token, make_server
from quantlab.store import canonical, digest


def clock(index):
    return (datetime(2025, 1, 1, tzinfo=timezone.utc) + timedelta(days=index)).isoformat()


@unittest.skipUnless(native.available(), "Build existing C++ engine first")
class ResearchDataClientTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="quantlab-research-clients-")
        self.addCleanup(self.temporary.cleanup)
        self.home = Path(self.temporary.name)
        self.local = LocalClient(self.home)
        self.service = self.local.service
        self.rows = [{"symbol": "EXAMPLE", "event_time": clock(i), "available_at": clock(i),
                      "label_end": clock(i+2), "feature": float(i), "target": 2.0*i+1,
                      "close": 100+i, "volume": 1000, "target_weight": 1 if i == 0 else None} for i in range(55)]
        self.parent = self.service.store.save_dataset({"source_id": "fixture", "records": self.rows, "raw": {"source": self.rows}})
        self.spec = {"dataset_id": self.parent["id"], "name": "Frozen research table", "operations": [{"op": "select", "fields": ["symbol", "feature", "target", "label_end", "close", "volume", "target_weight"]}]}
        self.http = None

    def selection(self, identifier, **extra):
        return {"dataset_id": identifier, "feature_fields": [["feature"]], "target_field": ["target"], "label_end_field": ["label_end"], **extra}

    def api(self):
        if self.http is None:
            server, _ = make_server(0, self.home)
            thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": .01}, daemon=True)
            thread.start()
            self.addCleanup(lambda: (server.shutdown(), server.server_close(), thread.join(3)))
            self.base = "http://127.0.0.1:" + str(server.server_port)
            self.token = api_token(self.service.store)
            self.http = APIClient(self.base, self.token)
        return self.http

    def request(self, path, body=None, *, auth=True, cookie=False, client=False, origin=None):
        self.api()
        headers = {"Content-Type": "application/json"}
        if auth: headers["Authorization"] = "Bearer " + self.token
        if cookie: headers["Cookie"] = "quantlab_session=" + self.token
        if client: headers["X-QuantLab-Client"] = "dashboard"
        if origin: headers["Origin"] = origin
        request = urllib.request.Request(self.base + path, headers=headers, data=json.dumps(body).encode() if body is not None else None)
        with urllib.request.urlopen(request, timeout=15) as response:
            self.assertEqual(response.headers["Cache-Control"], "no-store")
            return json.load(response)

    def reject(self, status, path, body=None, **options):
        with self.assertRaises(urllib.error.HTTPError) as caught:
            self.request(path, body, **options)
        try: self.assertEqual(caught.exception.code, status, caught.exception.read().decode())
        finally: caught.exception.close()

    def command(self, *arguments):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            result = cli.main(["--home", str(self.home), *arguments])
        self.assertEqual(result, 0, err.getvalue())
        return json.loads(out.getvalue())

    def test_local_prepare_reopen_and_all_five_native_bindings_reproduce_offline(self):
        with patch("quantlab.connectors._request", side_effect=AssertionError("No provider fetch")):
            prepared = self.local.prepare(self.spec)
            identifier = prepared["dataset"]["id"]
            self.assertEqual(LocalClient(self.home).prepared(identifier), prepared)
            self.assertTrue(self.local.reproduce_prepared(identifier)["matches"])
            runs = [self.local.run("factor", research_selection=self.selection(identifier, as_of=clock(100))),
                    self.local.run("factor_model", {"hac_lags": 1}, research_selection=self.selection(identifier, as_of=clock(100))),
                    self.local.run("nested_research", {"outer_train_size": 30, "outer_test_size": 5}, research_selection=self.selection(identifier)),
                    self.local.run("purged_cv", {"n_splits": 3}, research_selection={"dataset_id": identifier, "label_end_field": "label_end"}),
                    self.local.run("execution_backtest", {"initial_cash": 1000}, research_selection={"dataset_id": identifier, "symbols": ["EXAMPLE"]})]
            for receipt in runs:
                self.assertEqual(receipt["dataset_id"], identifier)
                self.assertEqual(receipt["dataset_hash"], prepared["dataset"]["records_hash"])
                self.assertEqual(receipt["data_binding"]["kind"], "research_dataset")
                self.assertEqual(receipt["data_binding"]["native_inputs_hash"], digest(receipt["params"]))
                self.assertTrue(LocalClient(self.home).reproduce(receipt["id"])["matches"])

    def test_conflicting_bindings_reject_before_native_execution(self):
        selection = self.selection(self.parent["id"], as_of=clock(100))
        for fields in ({"dataset_id": self.parent["id"]}, {"planning_selection": {}}, {"fx_selection": {}}, {"surface_fit_id": "a"*32}, {"rate_selection": {"currency": "USD"}}, {"value_field": "other"}):
            with self.subTest(fields=fields), patch("quantlab.native.run", side_effect=AssertionError("No model should run")), self.assertRaises(ValueError):
                self.service.run({"method": "factor", "research_selection": selection, **fields})
        with self.assertRaises(ValueError): self.local.run("factor", {"x": [1, 2, 3]}, research_selection=selection)
        with self.assertRaises(ValueError): self.local.run("factor", research_selection=selection, as_of=clock(99))

    def test_http_sdk_prepare_get_reproduce_and_model_receipts_match_local_contract(self):
        remote = self.api()
        with patch("quantlab.connectors._request", side_effect=AssertionError("No provider fetch")):
            prepared = remote.prepare(self.spec)
            identifier = prepared["dataset"]["id"]
            self.assertEqual(remote.prepared(identifier), self.local.prepared(identifier))
            self.assertTrue(remote.reproduce_prepared(identifier)["matches"])
            receipt = remote.run("factor", research_selection=self.selection(identifier, as_of=clock(100)))
            self.assertAlmostEqual(receipt["result"]["beta"], 2)
            self.assertTrue(remote.reproduce(receipt["id"])["matches"])
            self.assertEqual(receipt["params"], self.local.run("factor", research_selection=self.selection(identifier, as_of=clock(100)))["params"])

    def test_auth_csrf_origin_and_exact_paths_reject_before_preparation(self):
        self.api()
        with patch("quantlab.research_data.prepare", side_effect=AssertionError("Rejected request must not prepare")):
            self.reject(401, "/api/research/data/" + self.parent["id"], auth=False)
            self.reject(401, "/api/research/data/prepare", self.spec, auth=False, client=True)
            self.reject(403, "/api/research/data/prepare", self.spec, auth=False, cookie=True)
            self.reject(403, "/api/research/data/prepare", self.spec, origin="https://foreign.example")
            self.reject(400, "/api/research/data/prepare?unexpected=1", self.spec)
        prepared = self.local.prepare(self.spec); identifier = prepared["dataset"]["id"]
        self.reject(400, "/api/research/data/" + identifier + "?as_of=" + clock(1))
        self.reject(400, "/api/research/data/" + identifier + "/extra")
        self.reject(400, "/api/research/data/" + identifier + "/reproduce", {"source_id": "fred"})
        self.reject(400, "/api/research/data/" + identifier + "/reproduce?x=1", {})
        self.reject(400, "/api/research/data/" + self.parent["id"])
        self.assertTrue(self.request("/api/research/data/" + identifier + "/reproduce", {}, auth=False, cookie=True, client=True)["matches"])

    def test_terminal_prepare_get_reproduce_and_fresh_python_model_run(self):
        path = self.home / "preparation.json"; path.write_text(json.dumps(self.spec), encoding="utf-8")
        prepared = self.command("research-prepare", "--file", str(path)); identifier = prepared["dataset"]["id"]
        self.assertEqual(self.command("research-get", identifier)["preparation"], prepared["preparation"])
        self.assertTrue(self.command("research-reproduce", identifier)["matches"])
        selection = self.home / "selection.json"; selection.write_text(json.dumps(self.selection(identifier, as_of=clock(100))), encoding="utf-8")
        result = subprocess.run([sys.executable, "-E", "-s", "-X", "utf8", "-B", "-m", "quantlab", "--home", str(self.home), "run", "factor", "--research-selection", str(selection)], cwd=Path(__file__).resolve().parents[1], capture_output=True, text=True, timeout=20)
        self.assertEqual(result.returncode, 0, result.stderr)
        receipt = json.loads(result.stdout)
        self.assertAlmostEqual(receipt["result"]["beta"], 2)
        self.assertTrue(self.command("reproduce", receipt["id"])["matches"])

    def test_replay_checks_frozen_params_binding_before_native_run(self):
        receipt = self.local.run("factor", research_selection=self.selection(self.parent["id"], as_of=clock(100)))
        receipt["params"]["x"][0] = 999
        receipt["receipt_hash"] = digest({key: value for key, value in receipt.items() if key != "receipt_hash"})
        with self.service.store.connect() as db:
            db.execute("UPDATE experiments SET receipt=? WHERE id=?", (json.dumps(receipt), receipt["id"]))
        with patch("quantlab.native.run", side_effect=AssertionError("Mismatch must fail before execution")), self.assertRaisesRegex(RuntimeError, "native inputs"):
            self.local.reproduce(receipt["id"])

    def script_artifact(self, dataset_id):
        draft = research_scripts.save(self.service.store, {"code": "print('retained fixture')\n", "dataset_ids": [dataset_id], "name": "Fixture producer"})
        payload = canonical([{"value": 42, "event_time": clock(0)}]); checksum = hashlib.sha256(payload).hexdigest()
        blob = self.service.store.blob({"data_base64": base64.b64encode(payload).decode(), "sha256": checksum, "bytes": len(payload), "media_type": "application/json"})
        item = {"id": uuid.uuid4().hex, "name": "features.json", "media_type": "application/json", "bytes": len(payload), "sha256": checksum,
                "kind": "feature_table", "blob_hash": blob, "schema": {"columns": ["value", "event_time"], "row_count": 1}}
        retained = {key: value for key, value in draft.items() if key not in {"id", "created_at", "receipt_hash"}}
        retained.update(status="succeeded", artifacts=[item], parent_script_id=draft["id"], parent_receipt_hash=draft["receipt_hash"])
        source = self.service.store.read_blob(draft["source_blob_hash"])
        source["parent_script_id"] = draft["id"]
        retained["source_blob_hash"] = self.service.store.blob(source)
        return self.service.store.save_script(retained), item

    def test_project_graph_links_preparation_script_revision_datasets_and_verified_artifact(self):
        prepared = self.local.prepare(self.spec)
        script, artifact = self.script_artifact(prepared["dataset"]["id"])
        project = research_projects.create(self.service.store, {"name": "Prepared scripted research", "artifacts": [{"kind": "script", "id": script["id"]}]})
        graph = research_projects.get(self.service.store, project["project_id"])["artifact_graph"]
        self.assertEqual({(node["kind"], node["id"]) for node in graph}, {("dataset", self.parent["id"]), ("dataset", prepared["dataset"]["id"]), ("script", script["id"]), ("script", script["parent_script_id"])})
        script_node = next(node for node in graph if node["id"] == script["id"])
        self.assertEqual(script_node["hashes"]["artifacts_hash"], digest(script["artifacts"]))
        published = research_scripts.publish(self.service.store, {"script_id": script["id"], "artifact_id": artifact["id"], "availability_policy": "unknown"})
        graph_project = research_projects.create(self.service.store, {"name": "Published artifact", "artifacts": [{"kind": "dataset", "id": published["id"]}]})
        self.assertEqual(len(graph_project["artifact_graph"]), 5)
        blob = self.service.store.home / "blobs" / (artifact["blob_hash"] + ".json")
        blob.write_text("{}", encoding="utf-8")
        with self.assertRaisesRegex(RuntimeError, "Snapshot integrity"):
            research_projects.get(self.service.store, graph_project["project_id"])

    def test_project_rejects_published_artifact_and_prepared_parent_identity_mismatch(self):
        prepared = self.local.prepare(self.spec)
        script, artifact = self.script_artifact(self.parent["id"])
        published = research_scripts.publish(self.service.store, {"script_id": script["id"], "artifact_id": artifact["id"], "availability_policy": "unknown"})
        with self.service.store.connect() as db:
            metadata = json.loads(db.execute("SELECT metadata FROM datasets WHERE id=?", (published["id"],)).fetchone()[0])
            metadata["provenance"]["artifact_sha256"] = "0"*64
            db.execute("UPDATE datasets SET metadata=? WHERE id=?", (json.dumps(metadata), published["id"]))
        with self.assertRaisesRegex(RuntimeError, "artifact identity"):
            self.local.create_project(name="Bad artifact", artifacts=[{"kind": "dataset", "id": published["id"]}])
        with self.service.store.connect() as db:
            metadata = json.loads(db.execute("SELECT metadata FROM datasets WHERE id=?", (self.parent["id"],)).fetchone()[0])
            metadata["name"] = "changed upstream metadata"
            db.execute("UPDATE datasets SET metadata=? WHERE id=?", (json.dumps(metadata), self.parent["id"]))
        with self.assertRaisesRegex(RuntimeError, "parent identity"):
            self.local.create_project(name="Bad parent", artifacts=[{"kind": "dataset", "id": prepared["dataset"]["id"]}])

    def test_typed_workflow_graph_verifies_requests_outputs_and_reads_without_execution(self):
        from quantlab import research_workflows
        spec = {"name": "Retained prepare-to-fit workflow", "steps": [
            {"id": "table", "operation": "prepare", **self.spec},
            {"id": "fit", "operation": "model", "method": "factor", "params": {},
             "research_selection": self.selection({"$ref": "table.dataset.id"}, as_of=clock(100))}]}
        workflow = research_workflows.run(self.service, spec)
        self.assertEqual(workflow["status"], "completed")
        with patch("quantlab.native.run", side_effect=AssertionError("Graph must not run models")), patch("quantlab.connectors._request", side_effect=AssertionError("Graph must not fetch")):
            project = self.local.create_project(name="Typed workflow project", artifacts=[{"kind": "workflow", "id": workflow["id"]}])
            reopened = self.local.project(project["project_id"])
        self.assertEqual({node["kind"] for node in reopened["artifact_graph"]}, {"workflow", "dataset", "experiment"})
        self.assertEqual(len(reopened["artifact_graph"]), 4)
        altered = copy.deepcopy(workflow)
        altered["steps"][0]["request"]["name"] = "tampered resolved request"
        altered["steps"][0]["request_hash"] = digest(altered["steps"][0]["request"])
        altered["receipt_hash"] = digest({key: value for key, value in altered.items() if key != "receipt_hash"})
        with self.service.store.connect() as db:
            db.execute("UPDATE workflows SET receipt=? WHERE id=?", (json.dumps(altered), workflow["id"]))
        with self.assertRaisesRegex(RuntimeError, "resolved.*request"):
            self.local.create_project(name="Changed workflow", artifacts=[{"kind": "workflow", "id": workflow["id"]}])


if __name__ == "__main__":
    unittest.main()
