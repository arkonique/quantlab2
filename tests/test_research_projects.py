import hashlib
import json
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from quantlab import plots, research_projects as projects
from quantlab.service import Service
from quantlab.store import Store, canonical, digest


class ResearchProjectTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="quantlab-project-")
        self.addCleanup(self.temporary.cleanup)
        self.home = Path(self.temporary.name)
        self.service = Service(self.home)
        self.store = self.service.store
        prices = [100, 105, 103, 110, 115, 109, 120, 125, 121, 130]
        records = [{"symbol": "EXAMPLE", "close": price, "event_time": f"2025-01-{index + 1:02d}T00:00:00Z",
                    "available_at": f"2025-01-{index + 1:02d}T00:00:00Z"} for index, price in enumerate(prices)]
        self.dataset = self.store.save_dataset({"source_id": "project_fixture", "raw": {"prices": prices}, "records": records})

    def experiment(self, fast=1):
        return self.service.run({"method": "backtest", "dataset_id": self.dataset["id"],
                                 "params": {"fast": fast, "slow": 3, "commission_bps": 2, "slippage_bps": 1},
                                 "hypothesis": "Fixture association, no investment claim"})

    def script(self):
        source = {"script": "print('fixture feature')\n", "inputs": {"dataset_id": self.dataset["id"]}}
        return self.store.save_script({"status": "succeeded", "stdout": "fixture feature\n", "stderr": "",
                                      "script_sha256": hashlib.sha256(source["script"].encode()).hexdigest(),
                                      "input_sha256": hashlib.sha256(canonical(source["inputs"])).hexdigest(),
                                      "source_blob_hash": self.store.blob(source)})

    def chart(self):
        return plots.save(self.store, {"name": "Closing prices", "spec": {"schema": "quantlab2.plot.v1",
            "dataset_id": self.dataset["id"], "records_hash": self.dataset["records_hash"], "collection": "records",
            "collection_path": [], "type": "line", "mappings": {"x": ["event_time"], "y": ["close"]}, "options": {}}})

    def project(self, **body):
        return projects.create(self.store, {"name": "Retail research", "hypothesis": "A user-authored question",
                                           "artifacts": [{"kind": "dataset", "id": self.dataset["id"]}], **body})

    def mapping(self, **fields):
        return {"id": "store-001", "entity_type": "site", "entity_id": "store:001", "entity_name": "Example store",
                "issuer_id": "CIK:0000000001", "effective_from": "2020-01-01", "effective_to": None,
                "evidence": [{"kind": "dataset", "id": self.dataset["id"]}], **fields}

    def change_receipt(self, table, identifier, mutate, *, reseal=False):
        with self.store.connect() as db:
            row = db.execute("SELECT receipt FROM " + table + " WHERE id=?", (identifier,)).fetchone()
            receipt = json.loads(row[0])
            mutate(receipt)
            if reseal:
                receipt["receipt_hash"] = digest({k: v for k, v in receipt.items() if k != "receipt_hash"})
            db.execute("UPDATE " + table + " SET receipt=? WHERE id=?", (json.dumps(receipt), identifier))

    def test_native_variants_script_workflow_plot_reopen_without_execution(self):
        first, second, script, chart = self.experiment(1), self.experiment(2), self.script(), self.chart()
        specification = {"name": "Two variants", "steps": [{"id": "baseline", "method": "backtest"}, {"id": "variant", "method": "backtest"}]}
        workflow = self.store.save_workflow({"status": "completed", "specification": specification,
            "specification_hash": digest(specification), "steps": [{"experiment_id": first["id"], "receipt_hash": first["receipt_hash"]},
                                                                   {"experiment_id": second["id"], "receipt_hash": second["receipt_hash"]}]})
        project = self.project(artifacts=[{"kind": "workflow", "id": workflow["id"]}, {"kind": "script", "id": script["id"]},
                                          {"kind": "plot", "id": chart["id"]}])
        reopened_store = Store(self.home)
        with patch("quantlab.native.run", side_effect=AssertionError("Project reads must not execute models")), \
                patch("quantlab.connectors._request", side_effect=AssertionError("Project reads must not fetch")):
            reopened = projects.get(reopened_store, project["project_id"])
            compared = projects.compare(reopened_store, project["project_id"], experiment_ids=[first["id"], second["id"]])
        self.assertEqual(reopened["receipt_hash"], project["receipt_hash"])
        self.assertEqual(len(reopened["artifact_graph"]), 6)
        self.assertEqual({node["kind"] for node in reopened["artifact_graph"]}, projects.KINDS)
        dataset_node = next(node for node in reopened["artifact_graph"] if node["kind"] == "dataset")
        self.assertEqual(dataset_node["hashes"]["raw_hash"], self.dataset["raw_hash"])
        self.assertEqual(dataset_node["hashes"]["records_hash"], self.dataset["records_hash"])
        script_node = next(node for node in reopened["artifact_graph"] if node["kind"] == "script")
        self.assertEqual(script_node["hashes"]["source_blob_hash"], script["source_blob_hash"])
        self.assertEqual(compared["differing_parameters"], [["fast"]])
        for variant, original in zip(compared["variants"], (first, second)):
            self.assertEqual(variant["params"], original["params"])
            metrics = {tuple(metric["path"]): metric["value"] for metric in variant["metrics"]}
            self.assertEqual(metrics[("final_equity",)], original["result"]["final_equity"])
            self.assertEqual(variant["result_hash"], digest(original["result"]))
        self.assertTrue(self.service.reproduce(first["id"])["matches"])

    def test_revisions_preserve_previous_content_and_exact_hash_chain(self):
        original = self.project(notes="First notes")
        changed = projects.revise(self.store, original["project_id"], {"expected_revision": 1, "hypothesis": "A revised question", "notes": "Second notes"})
        old = projects.get(Store(self.home), original["project_id"], revision=1)
        self.assertEqual(old["notes"], "First notes")
        self.assertEqual(old["receipt_hash"], original["receipt_hash"])
        self.assertEqual(changed["previous_revision_hash"], original["receipt_hash"])
        self.assertEqual(changed["revision"], 2)
        self.assertEqual(len(changed["history"]), 2)
        with self.assertRaisesRegex(ValueError, "changed"):
            projects.revise(self.store, original["project_id"], {"expected_revision": 1, "notes": "Lost update"})
        self.assertEqual(projects.list_projects(self.store)[0]["revision"], 2)

    def test_concurrent_revisions_only_one_writer_wins(self):
        project = self.project()
        def revise(note):
            try:
                return projects.revise(Store(self.home), project["project_id"], {"expected_revision": 1, "notes": note})["revision"]
            except ValueError:
                return "conflict"
        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes = list(pool.map(revise, ["One", "Two"]))
        self.assertCountEqual(outcomes, [2, "conflict"])
        self.assertEqual(len(projects.get(self.store, project["project_id"])["history"]), 2)

    def test_save_returns_its_own_revision_if_another_writer_appends_before_response(self):
        project = self.project()
        audit = self.store.audit
        def append_after_commit(action, detail):
            audit(action, detail)
            if action == "research_project.revised" and detail["revision"] == 2:
                projects.revise(self.store, project["project_id"], {"expected_revision": 2, "notes": "Another writer"})
        with patch.object(self.store, "audit", side_effect=append_after_commit):
            response = projects.revise(self.store, project["project_id"], {"expected_revision": 1, "notes": "This writer"})
        self.assertEqual(response["revision"], 2)
        self.assertEqual(response["notes"], "This writer")
        self.assertEqual(response["current_revision"], 3)
        self.assertEqual(projects.get(self.store, project["project_id"])["notes"], "Another writer")

    def test_omitted_middle_revision_tampering_is_detected(self):
        project = self.project()
        for number in (1, 2):
            projects.revise(self.store, project["project_id"], {"expected_revision": number, "notes": str(number)})
        with self.store.connect() as db:
            row = db.execute("SELECT receipt FROM research_project_revisions WHERE project_id=? AND revision=2", (project["project_id"],)).fetchone()
            altered = json.loads(row[0]); altered["notes"] = "tampered"
            db.execute("UPDATE research_project_revisions SET receipt=? WHERE project_id=? AND revision=2", (json.dumps(altered), project["project_id"]))
        with self.assertRaisesRegex(RuntimeError, "chain integrity"):
            projects.get(self.store, project["project_id"])

    def test_deleted_latest_revision_cannot_be_silently_reopened(self):
        project = self.project()
        projects.revise(self.store, project["project_id"], {"expected_revision": 1, "notes": "New"})
        with self.store.connect() as db:
            db.execute("DELETE FROM research_project_revisions WHERE project_id=? AND revision=2", (project["project_id"],))
        with self.assertRaisesRegex(RuntimeError, "chain integrity"):
            projects.get(self.store, project["project_id"])

    def test_dataset_raw_and_metadata_are_bound_even_when_only_experiment_is_linked(self):
        experiment = self.experiment()
        project = self.project(artifacts=[{"kind": "experiment", "id": experiment["id"]}])
        raw_path = self.home / "blobs" / (self.dataset["raw_hash"] + ".json")
        original = raw_path.read_bytes(); raw_path.write_text('{"altered":true}', encoding="utf-8")
        with self.assertRaisesRegex(RuntimeError, "integrity"):
            projects.get(self.store, project["project_id"])
        raw_path.write_bytes(original)
        with self.store.connect() as db:
            metadata = json.loads(db.execute("SELECT metadata FROM datasets WHERE id=?", (self.dataset["id"],)).fetchone()[0])
            metadata["source_id"] = "altered-source"
            db.execute("UPDATE datasets SET metadata=? WHERE id=?", (json.dumps(metadata), self.dataset["id"]))
        with self.assertRaisesRegex(RuntimeError, "linked artifact integrity"):
            projects.get(self.store, project["project_id"])

    def test_resealed_experiment_and_workflow_dependency_cannot_replace_saved_identity(self):
        experiment = self.experiment()
        specification = {"steps": []}
        workflow = self.store.save_workflow({"status": "completed", "specification": specification, "specification_hash": digest(specification),
                                            "steps": [{"experiment_id": experiment["id"], "receipt_hash": experiment["receipt_hash"]}]})
        project = self.project(artifacts=[{"kind": "workflow", "id": workflow["id"]}])
        self.change_receipt("experiments", experiment["id"], lambda row: row["result"].update(final_equity=-1), reseal=True)
        with self.assertRaisesRegex(RuntimeError, "dependency identity"):
            projects.get(self.store, project["project_id"])

    def test_script_requires_retained_source_and_rejects_content_mismatch(self):
        script = self.script()
        project = self.project(artifacts=[{"kind": "script", "id": script["id"]}])
        self.change_receipt("scripts", script["id"], lambda row: row.update(script_sha256="0" * 64), reseal=True)
        with self.assertRaisesRegex(RuntimeError, "source/input integrity"):
            projects.get(self.store, project["project_id"])
        missing = self.store.save_script({"status": "succeeded"})
        with self.assertRaisesRegex(ValueError, "retained source"):
            self.project(artifacts=[{"kind": "script", "id": missing["id"]}])

    def test_list_isolates_missing_script_blob_without_hiding_healthy_project(self):
        script = self.script()
        damaged = self.project(name="Retained damaged script project", artifacts=[{"kind": "script", "id": script["id"]}])
        healthy = self.project(name="Healthy research project")
        source_blob = self.home / "blobs" / (script["source_blob_hash"] + ".json")
        source_blob.unlink()
        with self.store.connect() as db:
            before = db.execute("SELECT project_id,revision,receipt,receipt_hash FROM research_project_revisions ORDER BY project_id,revision").fetchall()
        rows = {row["project_id"]: row for row in projects.list_projects(self.store)}
        self.assertEqual(set(rows), {damaged["project_id"], healthy["project_id"]})
        self.assertEqual(rows[healthy["project_id"]]["integrity"]["status"], "verified")
        self.assertEqual(rows[damaged["project_id"]]["integrity"], {"status": "failed", "chain_status": "verified"})
        self.assertEqual(rows[damaged["project_id"]]["name"], damaged["name"])
        self.assertNotIn(str(self.home), rows[damaged["project_id"]]["error"])
        self.assertNotIn(script["source_blob_hash"], rows[damaged["project_id"]]["error"])
        self.assertEqual(projects.get(self.store, healthy["project_id"])["receipt_hash"], healthy["receipt_hash"])
        with self.assertRaises(FileNotFoundError):
            projects.get(self.store, damaged["project_id"])
        with self.store.connect() as db:
            after = db.execute("SELECT project_id,revision,receipt,receipt_hash FROM research_project_revisions ORDER BY project_id,revision").fetchall()
        self.assertEqual(before, after)

    def test_list_uses_unreadable_name_for_invalid_revision_chain(self):
        damaged = self.project(name="Untrusted name after chain corruption")
        healthy = self.project(name="Independent healthy project")
        with self.store.connect() as db:
            db.execute("UPDATE research_project_revisions SET receipt=? WHERE project_id=?", ('{"name":"not verified"}', damaged["project_id"]))
        rows = {row["project_id"]: row for row in projects.list_projects(self.store)}
        self.assertEqual(rows[damaged["project_id"]]["name"], "Unreadable project")
        self.assertEqual(rows[damaged["project_id"]]["integrity"], {"status": "failed", "chain_status": "failed"})
        self.assertEqual(rows[healthy["project_id"]]["integrity"]["status"], "verified")
        with self.assertRaisesRegex(RuntimeError, "chain integrity"):
            projects.get(self.store, damaged["project_id"])

    def test_chart_tampering_is_not_hidden_by_project_receipt(self):
        chart = self.chart()
        project = self.project(artifacts=[{"kind": "plot", "id": chart["id"]}])
        self.change_receipt("plot_specs", chart["id"], lambda row: row["spec"]["options"].update(title="Altered"))
        with self.assertRaisesRegex(RuntimeError, "integrity"):
            projects.get(self.store, project["project_id"])

    def test_mapping_effective_dates_unknown_publication_and_no_security_master_writes(self):
        mapping = self.mapping(effective_to="2021-01-01")
        with self.store.connect() as db:
            before = db.execute("SELECT count(*) FROM security_views").fetchone()[0]
        project = self.project(entity_mappings=[mapping])
        current = projects.resolve_entities(self.store, project["project_id"], effective_date="2020-12-31")
        self.assertEqual(len(current["mappings"]), 1)
        self.assertIsNone(current["mappings"][0]["available_at"])
        self.assertEqual(current["mappings"][0]["availability_basis"], "unknown")
        self.assertEqual(projects.resolve_entities(self.store, project["project_id"], effective_date="2021-01-01")["mappings"], [])
        historical = projects.resolve_entities(self.store, project["project_id"], effective_date="2020-12-31", knowledge_as_of="2030-01-01T00:00:00Z")
        self.assertEqual(historical["mappings"], [])
        self.assertEqual(historical["excluded"]["unknown_availability"], 1)
        with self.store.connect() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM security_views").fetchone()[0], before)

    def test_mapping_curation_and_publication_clocks_are_separate_and_timezone_safe(self):
        with patch.object(projects, "utcnow", return_value="2025-01-02T00:00:00+00:00"):
            project = self.project(entity_mappings=[self.mapping(available_at="2025-01-01T19:00:00-05:00")])
        # The assertion was curated on Jan 2; Jan 1 evidence does not make the
        # later local mapping available to a pre-curation project knowledge view.
        early = projects.resolve_entities(self.store, project["project_id"], effective_date="2025-01-01", knowledge_as_of="2025-01-01T23:59:59Z")
        self.assertEqual(early["excluded"]["not_yet_recorded"], 1)
        timely = projects.resolve_entities(self.store, project["project_id"], effective_date="2025-01-01", knowledge_as_of="2025-01-02T00:00:00.000001Z")
        self.assertEqual(len(timely["mappings"]), 1)
        self.assertEqual(timely["mappings"][0]["available_at"], "2025-01-02T00:00:00.000000Z")
        revised = projects.revise(self.store, project["project_id"], {"expected_revision": 1, "notes": "Only notes changed"})
        self.assertEqual(revised["entity_mappings"][0]["known_from"], project["entity_mappings"][0]["known_from"])
        changed_input = projects._mapping_input(revised["entity_mappings"][0]); changed_input["issuer_id"] = "CIK:0000000002"
        changed = projects.revise(self.store, project["project_id"], {"expected_revision": 2, "entity_mappings": [changed_input]})
        self.assertNotEqual(changed["entity_mappings"][0]["known_from"], project["entity_mappings"][0]["known_from"])

    def test_conflicting_issuer_assertions_are_reported_not_silently_resolved(self):
        project = self.project(entity_mappings=[self.mapping(), self.mapping(id="competing", issuer_id="CIK:0000000002")])
        result = projects.resolve_entities(self.store, project["project_id"], effective_date="2025-01-01")
        self.assertEqual(len(result["mappings"]), 2)
        self.assertEqual(result["ambiguous_entities"][0]["mapping_ids"], ["store-001", "competing"])

    def test_invalid_inputs_and_missing_artifacts_do_not_create_projects(self):
        invalid = [None, {}, {"name": "   "}, {"name": "X", "unexpected": True}, {"name": "X", "entity_mappings": {}},
                   {"name": "X", "artifacts": [{"kind": "dataset", "id": "../../file"}]},
                   {"name": "X", "artifacts": [{"kind": "connection", "id": "a" * 32}]},
                   {"name": "X", "artifacts": [{"kind": "dataset", "id": self.dataset["id"]}] * 2},
                   {"name": "X", "notes": "a" * 64001}]
        for body in invalid:
            with self.subTest(body_type=type(body).__name__), self.assertRaises(ValueError):
                projects.create(self.store, body)
        with self.assertRaises(KeyError):
            self.project(artifacts=[{"kind": "dataset", "id": "a" * 32}])
        self.assertEqual(projects.list_projects(self.store), [])

    def test_invalid_mapping_evidence_dates_and_untrusted_recording_time_reject(self):
        invalid = [self.mapping(entity_type=[]), self.mapping(effective_to="2020-01-01"), self.mapping(effective_from="2020-02-30"),
                   self.mapping(available_at="2020-01-01"), self.mapping(known_from="2000-01-01T00:00:00Z"),
                   self.mapping(available_at="2020-01-01T00:00:00Z", evidence=[]),
                   self.mapping(evidence=[{"kind": "dataset", "id": "a" * 32}])]
        for mapping in invalid:
            with self.subTest(fields=sorted(mapping)), self.assertRaises(ValueError):
                self.project(entity_mappings=[mapping])

    def test_compare_rejects_unlinked_ids_and_bounded_query_types(self):
        first, unrelated = self.experiment(1), self.experiment(2)
        project = self.project(artifacts=[{"kind": "experiment", "id": first["id"]}])
        for ids in ([], [unrelated["id"]], [first["id"]] * 2, [{}], True):
            with self.subTest(value_type=type(ids).__name__), self.assertRaises(ValueError):
                projects.compare(self.store, project["project_id"], experiment_ids=ids)
        for value in (True, 0, 101, "2"):
            with self.assertRaises(ValueError):
                projects.list_projects(self.store, limit=value)
        for value in (True, 0, 2, "1"):
            with self.assertRaises(ValueError):
                projects.get(self.store, project["project_id"], revision=value)
        with self.assertRaises(ValueError):
            projects.resolve_entities(self.store, project["project_id"], effective_date="2025-01-01", knowledge_as_of="2025-01-01")


if __name__ == "__main__":
    unittest.main()
