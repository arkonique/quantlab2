"""Typed resampling inputs, hypothesis wiring and frozen native execution."""
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from quantlab import logic_nodes, research_graphs as graphs, research_workflows, resampling_nodes as nodes, stats_nodes
from quantlab.store import digest


def series(values=(.01, -.02, .03), times=None):
    return {"kind": "series", "values": list(values), "timestamps": list(range(len(values))) if times is None else times}


def native_result():
    return {"operation": "strategy_compare", "estimate": .01, "p_value": .7, "reject_null": False,
            "inference_available": True, "ci_lower": -.1, "ci_upper": .1, "replicates": [1., 3.],
            "sample_rows": [{"replicate": 0, "statistic": 1.}, {"replicate": 1, "statistic": None}, {"replicate": 2, "statistic": 3.}],
            "summary_rows": [{"metric": "estimate", "value": .01}], "engine": "C++20 fixture"}


ENGINE = {"executable_sha256": "1" * 64, "runtime_dll_sha256": {}}
CODE = {"resampling_nodes.py": "2" * 64}


class ResamplingInputTests(unittest.TestCase):
    def test_missing_nonfinite_boolean_observations_are_not_dropped_or_coerced(self):
        with patch.object(nodes.native, "run") as calculate:
            for invalid in (None, True, "0.01", float("nan"), float("inf")):
                with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                    nodes.run("block_bootstrap", {"series": series([.01, invalid, .02])})
            calculate.assert_not_called()

    def test_paired_inputs_require_matching_lengths_and_exact_timestamp_identity(self):
        cases = [(series(), series([1, 2])), (series(), series(times=[1, 2, 3])),
                 (series(), [.01, -.02, .03]), (series(times=[0, 1, 2]), series(times=[0., 1., 2.]))]
        for x, y in cases:
            with self.subTest(x=x, y=y), self.assertRaises(ValueError):
                nodes.validate_request("strategy_compare", {"series": x, "series_b": y})
        explicit = nodes.validate_request("strategy_compare", {"series": [.01, -.02], "series_b": [.0, .01]})
        self.assertEqual(explicit["alignment"], "observation_order")

    def test_clock_gaps_are_retained_without_compressing_or_filling_them(self):
        x = series(times=["2025-01-03", "2025-01-06", "2025-01-07"])
        validated = nodes.validate_request("strategy_compare", {"series": x, "series_b": x})
        self.assertEqual(validated["timestamps_sha256"], digest(x["timestamps"]))
        self.assertEqual(validated["alignment"], "timestamp_exact")

    def test_duplicate_unsorted_mixed_and_missing_timestamps_reject(self):
        for times in ([0, 0, 1], [0, 2, 1], [0, None, 2], ["2025-01-01", 2, "2025-01-03"], [0, 1],
                      ["2025-01-01T00:00:00Z", "2025-01-02", "2025-01-03"]):
            with self.subTest(times=times), self.assertRaises(ValueError):
                nodes.validate_request("block_bootstrap", {"series": series(times=times)})

    def test_independent_permutation_groups_do_not_require_equal_lengths_or_clocks(self):
        validated = nodes.validate_request("permutation_test", {"series": series([1, 2]), "series_b": series([1, 2, 3])}, {"design": "independent"})
        self.assertEqual(validated["alignment"], "separate_groups")

    def test_parameters_are_strict_and_graph_refs_are_only_deferred_not_coerced(self):
        for p in ({"n_resamples": 2.5}, {"seed": True}, {"confidence": 1}, {"n_resamples": 20001}, {"unknown": 1}):
            with self.subTest(p=p), self.assertRaises(ValueError):
                nodes.validate_request("block_bootstrap", {"series": series()}, p)
        ready = nodes.validate_request("block_bootstrap", {"series": {"$ref": "source.value"}},
                                       {"n_resamples": {"$ref": "count.value"}}, allow_refs=True)
        self.assertIsNone(ready["x"])
        with self.assertRaises(ValueError):
            nodes.validate_request("block_bootstrap", {"series": {"$ref": "source.value"}})

    def test_path_risk_threshold_endpoints_are_rejected_at_graph_preflight(self):
        for parameter, invalid, valid in (("drawdown_threshold", 0, 1), ("ruin_threshold", 1, 0)):
            with self.subTest(parameter=parameter):
                request = {"op": "monte_carlo_paths", "series": series(), "params": {parameter: invalid}}
                with self.assertRaisesRegex(ValueError, parameter):
                    nodes.validate_request(request["op"], {"series": request["series"]}, request["params"])
                recipe = graph([{"id": "paths", "operation": "stats", "request": request}])
                self.assertFalse(graphs.validate_graph(recipe)["ready"])
                request["params"][parameter] = valid
                self.assertTrue(graphs.validate_graph(recipe)["ready"])

    def test_multiple_testing_requires_matching_distinct_ids_and_bounded_valid_pvalues(self):
        cases = [({"p_values": [.1, .2]}, {"hypothesis_ids": ["same", "same"]}),
                 ({"p_values": [.1, None]}, {"hypothesis_ids": ["a", "b"]}),
                 ({"p_values": [.1]}, {"hypothesis_ids": []}),
                 ({"p_values": [1.1]}, {"hypothesis_ids": ["a"]})]
        for inputs, params in cases:
            with self.subTest(inputs=inputs, params=params), self.assertRaises(ValueError):
                nodes.validate_request("multiple_testing", inputs, params)
        nodes.validate_request("multiple_testing", {"p_values": [{"$ref": "a.p_value"}, .2]},
                               {"hypothesis_ids": ["a", "b"]}, allow_refs=True)


class ResamplingExecutionTests(unittest.TestCase):
    def test_native_draw_ids_types_and_execution_identity_are_retained(self):
        inputs = {"series": series(), "series_b": series()}
        with patch.object(nodes, "engine_identity", return_value=ENGINE), patch.object(nodes, "_code_identity", return_value=CODE), \
             patch.object(nodes.native, "run", return_value=native_result()) as calculate:
            result = stats_nodes.run_stats_node("strategy_compare", inputs, {"n_resamples": 3, "seed": 17})
        self.assertEqual(calculate.call_args.args[0], "stats_compute")
        self.assertEqual(calculate.call_args.args[1]["seed"], 17)
        self.assertIsInstance(calculate.call_args.kwargs["engine_path"], Path)
        self.assertEqual(result["replicates"]["timestamps"], [0, 2])
        self.assertEqual(result["replicates"]["values"], [1., 3.])
        self.assertEqual(len(result["sample_rows"]["rows"]), 3)
        self.assertFalse(result["reject_null"])
        self.assertEqual(result["research_execution"]["input_sha256"], digest(inputs))
        self.assertEqual(result["research_execution"]["engine"], ENGINE)

    def test_existing_multiple_testing_cpp_is_reused_and_completeness_is_not_inferred(self):
        returned = {"adjusted_p_values": [.02, .2], "rejected": [True, False], "rejection_count": 1}
        with patch.object(nodes, "engine_identity", return_value=ENGINE), patch.object(nodes, "_code_identity", return_value=CODE), \
             patch.object(nodes.native, "run", return_value=returned) as calculate:
            result = nodes.run("multiple_testing", {"p_values": [.01, .2]}, {"hypothesis_ids": ["a", "b"], "method": "holm"})
        self.assertEqual(calculate.call_args.args[0], "multiple_testing")
        self.assertFalse(result["complete_family_declared"])
        self.assertEqual([row["hypothesis_id"] for row in result["correction_table"]["rows"]], ["a", "b"])
        self.assertIn("not verified", result["family_scope"])

    def test_reproduction_is_an_actual_rerun_and_refuses_changed_engine(self):
        original = {"research_execution": {"schema": nodes.SCHEMA, "engine": ENGINE, "adapter_sha256": CODE}, "estimate": .01}
        service = SimpleNamespace(run_stats_step=lambda request: deepcopy(original))
        with patch.object(nodes, "engine_identity", return_value=ENGINE), patch.object(nodes, "_code_identity", return_value=CODE):
            self.assertTrue(nodes.reproduce(service, {"op": "block_bootstrap"}, original)["matches"])
            service.run_stats_step = lambda request: {**deepcopy(original), "estimate": .02}
            self.assertFalse(nodes.reproduce(service, {"op": "block_bootstrap"}, original)["matches"])
        service.run_stats_step = lambda request: self.fail("Changed engines must fail before executing")
        with patch.object(nodes, "engine_identity", return_value={"executable_sha256": "changed"}), patch.object(nodes, "_code_identity", return_value=CODE):
            with self.assertRaisesRegex(RuntimeError, r"original C\+\+ binary"):
                nodes.reproduce(service, {}, original)

    def test_legacy_bootstrap_dispatch_does_not_acquire_new_engine_semantics(self):
        with patch.object(stats_nodes.native, "run", return_value={"ci_lower": 1}) as calculate:
            stats_nodes.run_stats_node("bootstrap", {"series": [1, 2, 3]}, {"n_boot": 100})
        self.assertEqual(calculate.call_args.args[1]["operation"], "bootstrap")
        self.assertEqual(calculate.call_args.kwargs, {})

    def test_unavailable_inference_remains_inspectable_but_cannot_feed_decisions(self):
        output = {"p_value": None, "reject_null": None, "inference_available": False,
                  "research_execution": {"schema": nodes.SCHEMA}}
        for name in ("p_value", "reject_null"):
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, "unavailable"):
                research_workflows._resolve({"$ref": "test." + name}, {"test": output})
        self.assertFalse(research_workflows._resolve({"$ref": "test.inference_available"}, {"test": output}))
        self.assertEqual(research_workflows._resolve({"$ref": "test.research_execution"}, {"test": output}), output["research_execution"])
        self.assertIsNone(research_workflows._resolve({"$ref": "legacy.p_value"}, {"legacy": {"p_value": None}}))

    def test_scalar_comparison_uses_native_cpp_and_rejects_missing_or_boolean_values(self):
        with patch.object(logic_nodes.native, "run", return_value={"last_value": 0, "engine": "C++20"}) as calculate:
            result = logic_nodes.run_logic_node("scalar_compare", {"a": .2}, {"operator": "lt", "scalar": .05})
        self.assertFalse(result["value"])
        self.assertEqual(calculate.call_args.args[1]["a"], [.2])
        for inputs in ({"a": None}, {"a": True}, {"a": [1]}, {"a": float("inf")}):
            with self.subTest(inputs=inputs), self.assertRaises(ValueError):
                logic_nodes.run_logic_node("scalar_compare", inputs)


def graph(nodes_, edges=()):
    return {"schema": graphs.SCHEMA, "name": "Testing contract fixture", "hypothesis": "SYNTHETIC test", "project_id": None,
            "nodes": nodes_, "edges": list(edges), "layout": {"nodes": {}, "viewport": {"x": 0, "y": 0, "zoom": 1}}}


class ResamplingGraphTests(unittest.TestCase):
    def test_scalar_pvalue_to_comparison_and_series_to_display_are_typed(self):
        recipe = graph([
            {"id": "test", "operation": "stats", "request": {"op": "permutation_test", "series": [1, 2], "series_b": [2, 3], "params": {}}},
            {"id": "decision", "operation": "logic", "request": {"op": "scalar_compare", "a": None, "params": {"scalar": .05}}},
            {"id": "view", "operation": "display", "request": {"input": None}}], [
            {"from": {"node": "test", "port": "p_value"}, "to": {"node": "decision", "port": "a"}},
            {"from": {"node": "test", "port": "replicates"}, "to": {"node": "view", "port": "input"}}])
        compiled = graphs.compile_graph(recipe)
        self.assertEqual({item["type"] for item in compiled["bindings"]}, {"number", "any"})
        self.assertEqual(compiled["specification"]["steps"][1]["a"], {"$ref": "test.p_value"})
        old_compare = deepcopy(recipe)
        old_compare["nodes"][1]["request"]["op"] = "compare"
        with self.assertRaisesRegex(ValueError, "types disagree"):
            graphs.compile_graph(old_compare)

    def test_multiple_testing_slots_compile_and_overlapping_array_wire_rejects(self):
        recipe = graph([
            {"id": "test", "operation": "stats", "request": {"op": "permutation_test", "series": [1, 2], "series_b": [2, 3], "params": {}}},
            {"id": "family", "operation": "stats", "request": {"op": "multiple_testing", "inputs": {"p_values": [None, .2]}, "params": {"hypothesis_ids": ["a", "b"]}}}], [
            {"from": {"node": "test", "port": "p_value"}, "to": {"node": "family", "port": "inputs.p_values.0"}}])
        compiled = graphs.compile_graph(recipe)
        self.assertEqual(compiled["specification"]["steps"][1]["inputs"]["p_values"][0], {"$ref": "test.p_value"})
        recipe["nodes"].append({"id": "other", "operation": "stats", "request": {"op": "multiple_testing", "inputs": {"p_values": [.2]}, "params": {"hypothesis_ids": ["c"]}}})
        recipe["edges"].append({"from": {"node": "other", "port": "adjusted_p_values"}, "to": {"node": "family", "port": "inputs.p_values"}})
        with self.assertRaisesRegex(ValueError, "overlap"):
            graphs.compile_graph(recipe)

    def test_unconnected_slots_and_invalid_sample_controls_report_not_ready(self):
        recipe = graph([{"id": "family", "operation": "stats", "request": {"op": "multiple_testing", "inputs": {"p_values": [None]}, "params": {"hypothesis_ids": ["a"]}}}])
        self.assertFalse(graphs.validate_graph(recipe)["ready"])
        recipe["nodes"][0]["request"] = {"op": "block_bootstrap", "series": [1, 2, 3], "params": {"n_resamples": 2.5}}
        self.assertFalse(graphs.validate_graph(recipe)["ready"])

    def test_corrected_hypothesis_outputs_are_scalar_and_boolean_sockets(self):
        node = {"id": "family", "operation": "stats", "request": {"op": "multiple_testing",
                "inputs": {"p_values": [.01, .2]}, "params": {"hypothesis_ids": ["a", "b"]}}}
        outputs = graphs._outputs(node)
        self.assertEqual(outputs["adjusted_p_values.0"], {"type": "number", "path": ["adjusted_p_values", "0"]})
        self.assertEqual(outputs["rejected.1"], {"type": "boolean", "path": ["rejected", "1"]})
        self.assertNotIn("adjusted_p_values.2", outputs)


class SavedResamplingInputTests(unittest.TestCase):
    def _compile_saved_value(self, field, value):
        target = "condition" if field == "reject_null" else "value"
        recipe = graph([
            {"id": "test", "operation": "stats", "request": {"op": "strategy_compare", "series": [.01, .02], "series_b": [0., 0.], "params": {}}},
            {"id": "alert", "operation": "listener_action", "request": {"action": "notify", target: None, "params": {"send_notification": False}}},
        ], [{"from": {"node": "test", "port": field}, "to": {"node": "alert", "port": target}}])
        saved = {"graph": recipe, "receipt": {"graph_id": "a" * 32, "revision": 1, "receipt_hash": "b" * 64, "graph_hash": digest(recipe)}}
        previous = {"graph_id": "a" * 32, "graph_revision": 1, "graph_receipt_hash": "b" * 64, "workflow_id": "c" * 32}
        retained = {field: value, "inference_available": value is not None,
                    "research_execution": {"schema": nodes.SCHEMA}}
        prior = {"steps": [{"step_id": "test", "operation": "stats", "status": "completed", "output": {}}]}
        with patch.object(graphs, "get_run", return_value=previous), \
             patch.object(research_workflows, "get", return_value=prior), \
             patch.object(research_workflows, "_original_result", return_value=retained):
            return graphs._saved_compile(None, saved, "alert", "d" * 32)

    def test_saved_nullable_inference_cannot_become_an_absent_listener_gate(self):
        for field in ("p_value", "reject_null"):
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "Inference output .* unavailable"):
                self._compile_saved_value(field, None)

    def test_saved_negative_finding_remains_false_in_listener_condition(self):
        compiled = self._compile_saved_value("reject_null", False)
        self.assertIs(compiled["specification"]["steps"][0]["condition"], False)
        self.assertFalse(compiled["specification"]["steps"][0]["params"]["send_notification"])


if __name__ == "__main__":
    unittest.main()
