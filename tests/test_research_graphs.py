from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from quantlab import research_graphs as graphs
from quantlab import research_workflows
from quantlab.service import Service
from quantlab.store import Store, canonical, digest


def node(identifier, operation, **request):
    return {"id": identifier, "operation": operation, "request": request}


def wire(before, after, target="dataset_id", source="dataset"):
    return {"from": {"node": before, "port": source}, "to": {"node": after, "port": target}}


def recipe(nodes=None, edges=None):
    return {"schema": graphs.SCHEMA, "name": "A saved hypothesis", "hypothesis": "SIMULATED fixture; no investment claim",
            "project_id": None, "nodes": [] if nodes is None else nodes, "edges": [] if edges is None else edges,
            "layout": {"nodes": {}, "viewport": {"x": 10, "y": -5, "zoom": .75}}}


def plot_request():
    return deepcopy(graphs.capabilities()["operations"]["plot"]["template"])


class GraphCompilerTests(unittest.TestCase):
    def test_incomplete_drafts_are_valid_and_report_each_unwired_required_control(self):
        self.assertFalse(graphs.validate_graph(recipe())["ready"])
        draft = recipe([node("prepare", "prepare", dataset_id=None, operations=[]), node("model", "model", method=None)])
        status = graphs.validate_graph(draft)
        self.assertTrue(status["valid"])
        self.assertFalse(status["ready"])
        self.assertEqual({(row["node_id"], row["field"]) for row in status["issues"]},
                         {("prepare", "dataset_id"), ("prepare", "operations"), ("model", "method")})
        with self.assertRaisesRegex(ValueError, "not ready"):
            graphs.compile_graph(draft)

    def test_topology_is_deterministic_and_composite_plot_uses_one_data_wire(self):
        draft = recipe([node("z_source", "dataset", dataset_id="1" * 32), node("b_plot", "plot", **plot_request()),
                        node("a_prepare", "prepare", dataset_id=None, operations=[{"op": "select", "fields": ["value"]}])],
                       [wire("z_source", "a_prepare"), wire("a_prepare", "b_plot", "plot_data")])
        result = graphs.compile_graph(draft)
        self.assertEqual(result["node_order"], ["z_source", "a_prepare", "b_plot"])
        prepared, plotted = result["specification"]["steps"][1:]
        self.assertEqual(prepared["dataset_id"], {"$ref": "z_source.id"})
        self.assertEqual(plotted["spec"]["dataset_id"], {"$ref": "a_prepare.dataset.id"})
        self.assertEqual(plotted["spec"]["records_hash"], {"$ref": "a_prepare.dataset.records_hash"})
        self.assertEqual(plotted["spec"]["raw_hash"], {"$ref": "a_prepare.dataset.raw_hash"})
        changed = deepcopy(draft);changed["nodes"].reverse();changed["edges"].reverse()
        self.assertEqual(graphs.compile_graph(changed), result)
        moved = deepcopy(draft);moved["layout"]["nodes"] = {"a_prepare": {"x": 200, "y": 50}}
        self.assertEqual(graphs.compile_graph(moved)["specification_hash"], result["specification_hash"])
        self.assertNotEqual(graphs.compile_graph(moved)["graph_hash"], result["graph_hash"])

    def test_indexed_script_asset_and_artifact_ports_compile_existing_reference_paths(self):
        draft = recipe([node("data", "dataset", dataset_id="1" * 32),
                        node("code", "script", code="print('fixture')", dataset_ids=[None], asset_selections=[{"dataset_id": None}]),
                        node("publish", "publish", script_id=None, artifact_id=None)],
                       [wire("data", "code", "dataset_ids.0"), wire("data", "code", "asset_selections.0.dataset_id"),
                        wire("code", "publish", "script_id", "script_id"), wire("code", "publish", "artifact_id", "artifact_id:0")])
        result = graphs.compile_graph(draft)["specification"]["steps"]
        self.assertEqual(result[1]["dataset_ids"], [{"$ref": "data.id"}])
        self.assertEqual(result[1]["asset_selections"], [{"dataset_id": {"$ref": "data.id"}}])
        self.assertEqual(result[2]["artifact_id"], {"$ref": "code.artifacts.0.id"})
        self.assertEqual(result[2]["script_id"], {"$ref": "code.id"})

    def test_json_model_result_paths_feed_existing_native_parameters(self):
        draft = recipe([node("first", "model", method="normal", params={}), node("second", "model", method="normal", params={"mean": None})],
                       [{"from": {"node": "first", "port": "result", "path": ["mean"]}, "to": {"node": "second", "port": "params.mean"}}])
        steps = graphs.compile_graph(draft)["specification"]["steps"]
        self.assertEqual(steps[1]["params"]["mean"], {"$ref": "first.result.mean"})

    def test_existing_calibration_parent_and_fixing_selection_ports_remain_typed(self):
        draft = recipe([node("fit", "model", method="multicurve_bootstrap", params={}),
                        node("fixing", "dataset", dataset_id="1" * 32),
                        node("trade", "model", method="multicurve_swap", params={}, rate_curve_fit_id=None, fixing_dataset_ids=[None],
                             rate_selection={"projection_dataset_ids": [None]})],
                       [wire("fit", "trade", "rate_curve_fit_id", "experiment_id"),
                        wire("fixing", "trade", "fixing_dataset_ids.0"), wire("fixing", "trade", "rate_selection.projection_dataset_ids.0")])
        trade = graphs.compile_graph(draft)["specification"]["steps"][-1]
        self.assertEqual(trade["rate_curve_fit_id"], {"$ref": "fit.id"})
        self.assertEqual(trade["fixing_dataset_ids"], [{"$ref": "fixing.id"}])
        self.assertEqual(trade["rate_selection"]["projection_dataset_ids"], [{"$ref": "fixing.id"}])

    def test_selected_node_compiles_only_its_ancestors_not_unrelated_unfinished_branch(self):
        draft = recipe([node("data", "dataset", dataset_id="1" * 32), node("view", "plot", **plot_request()),
                        node("unfinished", "model")], [wire("data", "view", "plot_data")])
        self.assertFalse(graphs.validate_graph(draft)["ready"])
        compiled = graphs.compile_graph(draft, node_id="view")
        self.assertEqual(compiled["node_order"], ["data", "view"])

    def test_cycles_unknown_nodes_types_and_overlapping_wires_reject(self):
        examples = []
        nodes = [node("a", "dataset", dataset_id=None), node("b", "dataset", dataset_id=None)]
        examples.append(recipe(nodes, [wire("a", "b"), wire("b", "a")]))
        examples.append(recipe(nodes, [wire("missing", "b")]))
        examples.append(recipe(nodes, [wire("a", "a")]))
        examples.append(recipe([node("a", "script", code="pass"), node("b", "dataset")], [wire("a", "b", source="script_id")]))
        examples.append(recipe(nodes, [wire("a", "b"), wire("a", "b")]))
        examples.append(recipe([node("a", "dataset", dataset_id="1" * 32), node("b", "plot", **plot_request())],
                               [wire("a", "b", "plot_data"), wire("a", "b", "spec.records_hash", "records_hash")]))
        for graph in examples:
            with self.subTest(graph=graph), self.assertRaises(ValueError):
                graphs.validate_graph(graph)

    def test_wires_never_silently_overwrite_literals_or_create_unbounded_array_slots(self):
        for request, target in [({"dataset_id": "2" * 32}, "dataset_id"), ({"dataset_ids": []}, "dataset_ids.100000")]:
            operation = "dataset" if target == "dataset_id" else "script"
            draft = recipe([node("a", "dataset", dataset_id="1" * 32), node("b", operation, **request)], [wire("a", "b", target)])
            with self.assertRaises(ValueError):
                graphs.validate_graph(draft)

    def test_untrusted_shapes_bad_ports_nonfinite_and_oversize_are_rejected(self):
        base = recipe([node("a", "script", code="pass"), node("b", "publish")], [wire("a", "b", "artifact_id", "artifact_id:0")])
        bads = []
        bad = deepcopy(base);bad["edges"][0]["from"].pop("port");bads.append(bad)
        bad = deepcopy(base);bad["edges"][0]["from"]["port"] = "artifact_id:N";bads.append(bad)
        bad = deepcopy(base);bad["edges"][0]["from"]["path"] = ["__proto__"];bads.append(bad)
        bad = deepcopy(base);bad["layout"]["viewport"]["zoom"] = float("nan");bads.append(bad)
        bad = deepcopy(base);bad["nodes"] *= 11;bads.append(bad)
        bad = recipe([node("a", "script", code="x" * graphs.MAX_BYTES)]);bads.append(bad)
        bad = recipe([node("a", "dataset", dataset_id={"$ref": "secret.id"})]);bads.append(bad)
        bad = recipe([node("a", "fetch", source_id="custom_rest", params={"headers": {"Authorization": "forbidden"}})]);bads.append(bad)
        for graph in bads:
            with self.subTest(shape=str(graph)[:100]), self.assertRaises(ValueError):
                graphs.validate_graph(graph)

    def test_new_text_candidates_cannot_be_wired_into_reviewed_publication(self):
        draft = recipe([node("preview", "text_features", action="preview", dataset_ids=["1" * 32], text_fields=["text"]),
                        node("publish", "text_features", action="publish", preview_id=None, preview_hash="a" * 64, documents=[{"id": "d"}])],
                       [wire("preview", "publish", "preview_id", "preview_id")])
        with self.assertRaisesRegex(ValueError, "literal"):
            graphs.validate_graph(draft)
        draft["edges"] = []
        draft["nodes"][1]["request"]["preview_id"] = "2" * 32
        self.assertTrue(graphs.validate_graph(draft)["ready"])
        self.assertEqual(graphs.compile_graph(draft)["specification"]["steps"][1]["preview_id"], "2" * 32)

    def test_text_action_is_explicit_and_missing_action_is_not_falsely_ready(self):
        draft = recipe([node("text", "text_features", dataset_ids=["1" * 32], text_fields=["text"])])
        status = graphs.validate_graph(draft)
        self.assertFalse(status["ready"])
        self.assertEqual(status["issues"][0]["field"], "action")
        with self.assertRaisesRegex(ValueError, "preview or publish"):
            graphs.compile_graph(draft)
        draft["nodes"][0]["request"]["action"] = "preview"
        self.assertTrue(graphs.validate_graph(draft)["ready"])
        self.assertEqual(graphs.compile_graph(draft)["specification"]["steps"][0]["action"], "preview")

    def test_provider_specific_connection_fields_are_not_saved_in_fetch_drafts(self):
        for source, parameters in [(None, {"token": "not-a-real-token"}), ("sec_edgar", {"user_agent": "private-contact"}),
                                   ("barentswatch_ais", {"client_id": "private-client"})]:
            graph = recipe([node("source", "fetch", source_id=source, params=parameters)])
            with self.subTest(source=source), self.assertRaises(ValueError):
                graphs.validate_graph(graph)

    def test_capabilities_declare_composite_types_defaults_and_real_operation_fields(self):
        capabilities = graphs.capabilities()
        self.assertEqual(capabilities["max_nodes"], 100)
        self.assertEqual(set(capabilities["operations"]), set(research_workflows._FIELDS))
        plot = capabilities["operations"]["plot"]
        self.assertEqual(plot["inputs"][0]["port"], "plot_data")
        self.assertEqual(plot["inputs"][0]["paths"], ["spec.dataset_id", "spec.records_hash", "spec.raw_hash"])
        self.assertEqual(capabilities["operations"]["dataset"]["inputs"][0]["accepts"], ["dataset", "dataset_id", "table"])
        self.assertEqual(capabilities["operations"]["text_features"]["template"]["company_aliases"], {})


class GraphStateTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="graphs-", dir=Path("build"))
        self.addCleanup(self.temporary.cleanup)
        self.service = Service(self.temporary.name)
        self.store = self.service.store
        self.data = self.store.save_dataset({"source_id": "fixture", "simulated": True, "raw": {"fixture": True},
                                             "records": [{"value": 1, "group": "a"}, {"value": 2, "group": "b"}]})

    def graph(self):
        return recipe([node("data", "dataset", dataset_id=self.data["id"]),
                       node("prepare", "prepare", dataset_id=None, operations=[{"op": "select", "fields": ["value"]}]),
                       node("plot", "plot", **plot_request())], [wire("data", "prepare"), wire("prepare", "plot", "plot_data")])

    def test_incomplete_graph_save_restart_revise_and_export_never_execute_or_fetch(self):
        draft = recipe([node("code", "script", code="", inputs={"nested": {"safe": True}})])
        with patch.object(self.store, "credentials", side_effect=AssertionError("No vault access")), patch.object(self.service, "pipeline", side_effect=AssertionError("No execution")):
            saved = graphs.create(self.store, draft)
            receipt = saved["receipt"]
            revised = deepcopy(saved["graph"]);revised["layout"]["nodes"] = {"code": {"x": 20, "y": -5}}
            next_version = graphs.revise(self.store, receipt["graph_id"], revised, expected_revision=1, expected_receipt_hash=receipt["receipt_hash"])
            old = graphs.get(Store(self.temporary.name), receipt["graph_id"], revision=1)
            exported = graphs.export_graph(self.store, receipt["graph_id"])
        self.assertEqual(old["graph"], saved["graph"])
        self.assertFalse(next_version["validation"]["ready"])
        self.assertEqual(next_version["receipt"]["previous_revision_hash"], receipt["receipt_hash"])
        self.assertEqual(exported["graph"], revised)
        self.assertEqual(exported["export_hash"], digest({k: v for k, v in exported.items() if k != "export_hash"}))
        self.assertNotIn(self.temporary.name, json.dumps(exported))

    def test_concurrent_revisions_have_one_winner_without_silent_user_edit_loss(self):
        saved = graphs.create(self.store, self.graph());receipt = saved["receipt"]
        def save(label):
            changed = deepcopy(saved["graph"]);changed["name"] = label
            try:
                return graphs.revise(Store(self.temporary.name), receipt["graph_id"], changed, expected_revision=1,
                                     expected_receipt_hash=receipt["receipt_hash"])["receipt"]["revision"]
            except ValueError:
                return "conflict"
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(save, ["First editor", "Second editor"]))
        self.assertEqual(sorted(map(str, results)), ["2", "conflict"])
        self.assertEqual(len(graphs.get(self.store, receipt["graph_id"])["history"]), 2)

    def test_real_workflow_compiles_runs_reopens_and_reproduces_without_source_calls(self):
        saved = graphs.create(self.store, self.graph());receipt = saved["receipt"]
        with patch.object(self.service, "fetch", side_effect=AssertionError("Frozen data only")):
            result = graphs.run(self.service, {"graph_id": receipt["graph_id"], "revision": 1, "expected_receipt_hash": receipt["receipt_hash"]})
            reopened = graphs.get_run(Store(self.temporary.name), result["id"])
            replay = self.service.reproduce_pipeline(result["workflow_id"])
        self.assertEqual(result, reopened)
        self.assertEqual(result["status"], "completed")
        workflow = self.service.workflow(result["workflow_id"])
        self.assertEqual([step["step_id"] for step in workflow["steps"]], ["data", "prepare", "plot"])
        prepared = self.store.dataset(workflow["steps"][1]["dataset_id"])
        self.assertEqual([row["value"] for row in prepared["records"]], [1, 2])
        self.assertTrue(replay["matches"], replay)

    def test_real_bound_native_fit_retains_the_dataset_and_reproduces(self):
        def clock(day):
            return (datetime(2025, 1, 1, tzinfo=timezone.utc) + timedelta(days=day)).isoformat()
        rows = [{"feature": float(i), "target": 2. * i + 1, "event_time": clock(i), "available_at": clock(i),
                 "label_end": clock(i + 1), "known_from": clock(50), "retrieved_at": clock(50)} for i in range(8)]
        data = self.store.save_dataset({"source_id": "simulated_graph", "simulated": True, "records": rows, "raw": {"rows": rows}})
        draft = recipe([node("data", "dataset", dataset_id=data["id"]), node("fit", "model", method="factor", params={},
                             research_selection={"dataset_id": None, "feature_fields": ["feature"], "target_field": "target", "label_end_field": "label_end", "as_of": clock(20)})],
                       [wire("data", "fit", "research_selection.dataset_id")])
        saved = graphs.create(self.store, draft)
        result = graphs.run(self.service, {"graph_id": saved["receipt"]["graph_id"]})
        self.assertEqual(result["status"], "completed")
        workflow = self.service.workflow(result["workflow_id"])
        experiment = self.store.experiment(workflow["steps"][1]["experiment_id"])
        self.assertEqual(experiment["data_binding"]["dataset_id"], data["id"])
        with patch.object(self.service, "fetch", side_effect=AssertionError("No source requests")):
            self.assertTrue(self.service.reproduce_pipeline(result["workflow_id"])["matches"])

    def test_saved_inputs_runs_only_selected_node_with_verified_predecessor_snapshots(self):
        saved = graphs.create(self.store, self.graph());identifier = saved["receipt"]["graph_id"]
        original = graphs.run(self.service, {"graph_id": identifier})
        with patch.object(self.service, "fetch", side_effect=AssertionError("No source calls")), patch.object(self.service, "prepare", side_effect=AssertionError("Do not rerun upstream preparation")):
            selected = graphs.run(self.service, {"graph_id": identifier, "node_id": "plot", "dependency_mode": "saved_inputs", "previous_run_id": original["id"]})
        workflow = self.service.workflow(selected["workflow_id"])
        self.assertEqual(len(workflow["steps"]), 1)
        self.assertEqual(workflow["steps"][0]["step_id"], "plot")
        self.assertNotIn("$ref", json.dumps(workflow["specification"]))
        self.assertEqual(graphs.get_run(Store(self.temporary.name), selected["id"]), selected)

    def test_saved_inputs_rejects_other_revision_or_missing_completed_predecessor(self):
        saved = graphs.create(self.store, self.graph());identifier = saved["receipt"]["graph_id"]
        data_only = graphs.run(self.service, {"graph_id": identifier, "node_id": "data"})
        with patch.object(self.service, "pipeline") as execute, self.assertRaisesRegex(ValueError, "prerequisites"):
            graphs.run(self.service, {"graph_id": identifier, "node_id": "plot", "dependency_mode": "saved_inputs", "previous_run_id": data_only["id"]})
        execute.assert_not_called()
        graphs.revise(self.store, identifier, saved["graph"], expected_revision=1, expected_receipt_hash=saved["receipt"]["receipt_hash"])
        with self.assertRaisesRegex(ValueError, "different graph revision"):
            graphs.run(self.service, {"graph_id": identifier, "node_id": "prepare", "dependency_mode": "saved_inputs", "previous_run_id": data_only["id"]})

    def test_run_history_reopens_filters_and_isolates_one_unreadable_receipt(self):
        saved = graphs.create(self.store, self.graph());identifier = saved["receipt"]["graph_id"]
        first = graphs.run(self.service, {"graph_id": identifier})
        second = graphs.run(self.service, {"graph_id": identifier, "node_id": "data"})
        other = graphs.create(self.store, self.graph())
        foreign = graphs.run(self.service, {"graph_id": other["receipt"]["graph_id"], "node_id": "data"})
        reopened = Store(self.temporary.name)
        history = graphs.list_runs(reopened, identifier)
        self.assertEqual([row["id"] for row in history], [second["id"], first["id"]])
        self.assertTrue(all(row["integrity"] == "verified" for row in history))
        self.assertNotIn(foreign["id"], json.dumps(history))
        self.assertEqual(len(graphs.list_runs(reopened, identifier, limit=1)), 1)
        with reopened.connect() as db:
            db.execute("UPDATE research_graph_runs SET receipt=? WHERE id=?", ("{broken", second["id"]))
        history = graphs.list_runs(reopened, identifier)
        self.assertEqual(history[0]["id"], second["id"])
        self.assertEqual(history[0]["integrity"], "failed")
        self.assertEqual(history[1]["integrity"], "verified")
        for limit in (True, 0, 101, "1"):
            with self.subTest(limit=limit), self.assertRaises(ValueError):
                graphs.list_runs(reopened, identifier, limit=limit)

    def test_project_link_binds_historical_revision_and_import_clears_foreign_link(self):
        from quantlab import research_projects as projects
        project = projects.create(self.store, {"name": "Original project", "hypothesis": "fixture"})
        draft = self.graph();draft["project_id"] = project["project_id"]
        saved = graphs.create(self.store, draft)
        projects.revise(self.store, project["project_id"], {"expected_revision": 1, "hypothesis": "New hypothesis"})
        self.assertEqual(graphs.get(self.store, saved["receipt"]["graph_id"])["receipt"]["project_binding"]["revision"], 1)
        exported = graphs.export_graph(self.store, saved["receipt"]["graph_id"])
        with tempfile.TemporaryDirectory(prefix="graph-import-", dir=Path("build")) as elsewhere:
            imported = graphs.import_graph(Store(elsewhere), exported)
            failed = graphs.run(Service(elsewhere), {"graph_id": imported["receipt"]["graph_id"]})
            self.assertEqual(failed["status"], "failed")
            workflow = Service(elsewhere).workflow(failed["workflow_id"])
            self.assertEqual(workflow["failure"]["step_id"], "data")
        self.assertIsNone(imported["graph"]["project_id"])
        self.assertTrue(imported["warnings"])
        self.assertEqual(imported["receipt"]["import_provenance"]["export_hash"], exported["export_hash"])
        self.assertEqual(imported["graph"]["nodes"], saved["graph"]["nodes"])

    def test_import_checks_seal_before_writes_and_can_explicitly_bind_local_project(self):
        saved = graphs.create(self.store, self.graph());exported = graphs.export_graph(self.store, saved["receipt"]["graph_id"])
        modified = deepcopy(exported);modified["graph"]["name"] = "Tampered"
        count = len(graphs.list_graphs(self.store))
        with self.assertRaises(ValueError):
            graphs.import_graph(self.store, modified)
        self.assertEqual(len(graphs.list_graphs(self.store)), count)
        from quantlab.research_projects import create
        project = create(self.store, {"name": "Local project"})
        imported = graphs.import_graph(self.store, exported, project_id=project["project_id"])
        self.assertEqual(imported["receipt"]["project_binding"]["project_id"], project["project_id"])

    def test_hash_chain_blob_and_run_bindings_reject_tampering_and_list_isolates_failure(self):
        saved = graphs.create(self.store, self.graph());identifier = saved["receipt"]["graph_id"]
        run = graphs.run(self.service, {"graph_id": identifier})
        with self.store.connect() as db:
            original = db.execute("SELECT receipt FROM research_graph_runs WHERE id=?", (run["id"],)).fetchone()[0]
            altered = json.loads(original);altered["workflow_id"] = "f" * 32
            db.execute("UPDATE research_graph_runs SET receipt=? WHERE id=?", (json.dumps(altered), run["id"]))
        with self.assertRaises(RuntimeError):
            graphs.get_run(self.store, run["id"])
        with self.store.connect() as db:
            db.execute("UPDATE research_graph_runs SET receipt=? WHERE id=?", (original, run["id"]))
            db.execute("UPDATE research_graphs SET receipt_hash=? WHERE id=?", ("0" * 64, identifier))
        with self.assertRaises(RuntimeError):
            graphs.get(self.store, identifier)
        healthy = graphs.create(self.store, recipe())
        listed = graphs.list_graphs(self.store)
        self.assertEqual({row["graph_id"]: row["integrity"] for row in listed}, {identifier: "failed", healthy["receipt"]["graph_id"]: "verified"})


if __name__ == "__main__":
    unittest.main()
