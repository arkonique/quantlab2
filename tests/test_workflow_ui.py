"""Execute the shipped node editor helpers with Node, without a browser.

These tests cover typed request/state contracts. Browser layout, ReactFlow
interaction, native file pickers and actual rendering need separate UI checks.
"""
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
HARNESS = (ROOT / "ui/workflow/tests/helper-harness.mjs").read_text(encoding="utf-8")

FORMS_HARNESS = (ROOT / "ui/workflow/tests/forms-harness.mjs").read_text(encoding="utf-8")
ASSETS_HARNESS = (ROOT / "ui/workflow/tests/assets-harness.mjs").read_text(encoding="utf-8")


@unittest.skipUnless(shutil.which("node"), "Node is required for executable workflow UI helper checks")
class WorkflowUITests(unittest.TestCase):
    def run_case(self, name):
        result = subprocess.run(["node", "--input-type=module", "-e", HARNESS], input=json.dumps({"case": name}),
                                cwd=ROOT, encoding="utf-8", capture_output=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(json.loads(result.stdout), {"case": name, "passed": True})

    def test_scalar_inputs_keep_blank_null_zero_boolean_and_identifier_types(self): self.run_case("scalar")
    def test_saved_run_selection_commits_matching_workflow_and_wins_late_job_auto_open(self): self.run_case("run_selection")
    def test_project_payload_retains_exact_selected_workflow_and_labels_prior_outputs(self): self.run_case("project_context")
    def test_json_bounds_are_finite_utf8_and_cycle_safe(self): self.run_case("finite")
    def test_request_paths_are_immutable_and_cannot_pollute_prototypes(self): self.run_case("paths")
    def test_free_only_sources_keep_unknown_byo_without_claiming_paid_is_free(self): self.run_case("free_sources")
    def test_source_and_method_defaults_are_isolated_from_catalog_data(self): self.run_case("defaults")
    def test_real_dataset_binding_removes_only_hypothetical_observation_arrays(self): self.run_case("research")
    def test_existing_market_dataset_bindings_remove_arrays_without_losing_controls(self): self.run_case("market_binding")
    def test_node_deletion_removes_orphaned_positions_and_edges(self): self.run_case("remove_nodes")
    def test_native_curves_keep_gaps_sampling_and_explicit_clock_or_ordinal_axes(self): self.run_case("native_results")
    def test_reviewed_text_publication_cannot_receive_live_edges(self): self.run_case("review")
    def test_port_types_allow_only_declared_compatible_connections(self): self.run_case("types")
    def test_edges_reject_missing_duplicate_literal_incompatible_and_cyclic_inputs(self): self.run_case("edges")
    def test_composite_plot_wire_atomically_reserves_all_identity_inputs(self): self.run_case("composite")
    def test_model_result_wires_preserve_the_selected_bounded_path(self): self.run_case("result_path")
    def test_undo_redo_clones_state_bounds_history_and_discards_changed_branches(self): self.run_case("history")
    def test_async_generations_reject_stale_completion_and_disposed_requests(self): self.run_case("gate")
    def test_graph_import_accepts_incomplete_drafts_and_rejects_invalid_structure(self): self.run_case("documents")
    def test_node_creation_keeps_ids_layout_and_requests_immutable(self): self.run_case("nodes")
    def test_palette_nodes_avoid_collisions_across_types_and_measured_card_sizes(self): self.run_case("placement")
    def test_builtin_templates_have_causal_and_explicit_data_defaults(self): self.run_case("builtins")

    def test_real_project_reopens_with_selected_workflow_and_its_retained_dataset(self):
        from quantlab.service import Service
        from tests.test_research_graphs import node, recipe

        with tempfile.TemporaryDirectory(prefix="workflow-project-", dir=ROOT / "build") as temporary:
            service = Service(temporary)
            data = service.store.save_dataset({"source_id": "fixture", "simulated": True,
                "raw": {"fixture": True}, "records": [{"value": 1}]})
            saved = service.research_graphs(recipe([node("data", "dataset", dataset_id=data["id"])]))
            with patch.object(service, "fetch", side_effect=AssertionError("No provider calls")):
                executed = service.graph_run({"graph_id": saved["receipt"]["graph_id"], "revision": 1,
                    "expected_receipt_hash": saved["receipt"]["receipt_hash"]})
                run = {"receipt": service.graph_run_receipt(executed["id"]),
                    "workflow": service.workflow(executed["workflow_id"])}
                current = dict(saved["graph"], hypothesis="Edited after the selected run")
                code = "import fs from 'node:fs';import {projectDraft} from './ui/workflow/src/model.js';const x=JSON.parse(fs.readFileSync(0,'utf8'));console.log(JSON.stringify(projectDraft(x.graph,x.saved,x.run).body));"
                result = subprocess.run(["node", "--input-type=module", "-e", code],
                    input=json.dumps({"graph": current, "saved": saved, "run": run}), cwd=ROOT,
                    encoding="utf-8", capture_output=True, timeout=15)
                self.assertEqual(result.returncode, 0, result.stderr)
                created = service.projects(json.loads(result.stdout))
                reopened = service.project(created["project_id"])
            self.assertEqual(reopened["artifacts"][0]["kind"], "workflow")
            self.assertEqual(reopened["artifacts"][0]["id"], executed["workflow_id"])
            self.assertIn(("dataset", data["id"]), {(row["kind"], row["id"]) for row in reopened["artifact_graph"]})
            self.assertEqual(reopened["hypothesis"], current["hypothesis"])
            self.assertIn("have not been tested by these outputs", reopened["notes"])


@unittest.skipUnless(shutil.which("node") and (ROOT / "ui/workflow/node_modules/esbuild/lib/main.js").is_file(),
                     "Pinned frontend dependencies are needed for in-memory JSX/React SSR checks")
class WorkflowFormTests(unittest.TestCase):
    def run_case(self, name, harness=FORMS_HARNESS):
        result = subprocess.run(["node", "--input-type=module", "-e", harness], input=json.dumps({"case": name}),
                                cwd=ROOT, encoding="utf-8", capture_output=True, timeout=25)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(json.loads(result.stdout), {"case": name, "passed": True})

    def test_boolean_matrices_render_boolean_controls(self): self.run_case("boolean_matrix")
    def test_field_picker_selects_string_and_component_array_paths(self): self.run_case("field_paths")
    def test_aggregate_count_is_available_without_becoming_a_rolling_method(self): self.run_case("aggregate_count")
    def test_sort_direction_and_return_direction_keep_their_own_domains(self): self.run_case("directions")
    def test_optional_root_object_and_array_fields_have_removal_controls(self): self.run_case("remove_fields")
    def test_guided_and_source_controls_have_exact_names_distinct_from_advanced(self): self.run_case("accessible_names")
    def test_text_settings_collapse_after_preview_without_removing_editable_controls(self): self.run_case("text_review_settings")

    def test_csv_header_preview_preserves_quotes_names_and_bounds(self): self.run_case("csv_header", ASSETS_HARNESS)
    def test_file_option_headers_preserve_utf8_types_and_clock_policy(self): self.run_case("file_options", ASSETS_HARNESS)
    def test_import_dialog_defaults_to_unknown_publication_without_json(self): self.run_case("file_dialog", ASSETS_HARNESS)

    def test_result_path_picker_keeps_structures_and_bounds_discovery(self): self.run_case("result_paths", ASSETS_HARNESS)
