"""Exercise real retained-study installation without providers or Docker."""
import contextlib
from copy import deepcopy
from http.client import HTTPConnection
import importlib.util
import io
import json
import math
import os
from pathlib import Path
import shutil
import tempfile
import threading
import unittest
from unittest.mock import patch

from quantlab import bundled_studies, native
from quantlab.server import api_token, make_server
from quantlab.service import Service
from quantlab.store import digest


def offline():
    return patch("quantlab.connectors._request", side_effect=AssertionError("Retained examples must not fetch providers"))


class BundledStudyTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="quantlab-real-study-")
        self.addCleanup(temporary.cleanup)
        self.home = Path(temporary.name)
        self.service = Service(self.home)

    def install(self):
        with offline(), patch("quantlab.research_runtime.run_script", side_effect=AssertionError("Installation must not run Docker")):
            return self.service.install_bundled_study("shipping_brent")

    def test_real_shipping_install_populates_a_ready_graph_without_fetching_or_running(self):
        installed = self.install()
        saved = installed["graph"]
        graph = saved["graph"]
        self.assertEqual(len(installed["datasets"]), 3)
        self.assertEqual(len(graph["nodes"]), 17)
        self.assertNotIn("fetch", {node["operation"] for node in graph["nodes"]})
        self.assertTrue(self.service.validate_graph(graph)["ready"])
        for dataset in installed["datasets"]:
            self.assertFalse(dataset["simulated"])
            records = self.service.store.dataset(dataset["id"])["records"]
            self.assertEqual(len(records), 103)
            self.assertTrue(all(row["available_at"] is None for row in records))
            self.assertTrue(all(row["known_from"][:10] > row["label_end"][:10] for row in records))
        scripts = [node for node in graph["nodes"] if node["operation"] == "script"]
        self.assertEqual(len(scripts), 1)
        self.assertEqual(scripts[0]["request"]["language"], "python")
        self.assertLessEqual(len(scripts[0]["request"]["code"].splitlines()), 20)
        self.assertEqual(sum(node["request"].get("method") == "linear_prediction" for node in graph["nodes"]), 2)
        self.assertEqual({node["request"]["spec"]["type"] for node in graph["nodes"] if node["operation"] == "plot"},
                         {"scatter", "line", "table", "waterfall"})
        self.assertEqual(self.service.store.experiments(), [])
        self.assertEqual(self.service.graph_runs(saved["receipt"]["graph_id"]), [])

    def test_graph_export_import_uses_same_retained_local_inputs_and_new_graph_identity(self):
        saved = self.install()["graph"]
        exported = self.service.export_graph(saved["receipt"]["graph_id"], 1)
        with offline():
            imported = self.service.import_graph(exported)
        self.assertNotEqual(imported["receipt"]["graph_id"], saved["receipt"]["graph_id"])
        self.assertEqual(imported["graph"]["nodes"], saved["graph"]["nodes"])
        self.assertEqual(imported["graph"]["edges"], saved["graph"]["edges"])
        self.assertIsNone(imported["graph"]["project_id"])
        self.assertTrue(self.service.validate_graph(imported["graph"])["ready"])
        self.assertEqual(len(self.service.store.datasets()), 3)

    def test_changed_retained_source_fails_before_datasets_projects_or_graphs_are_created(self):
        with tempfile.TemporaryDirectory(prefix="quantlab-corrupt-study-") as temporary:
            directory = Path(temporary)
            shutil.copyfile(bundled_studies.DIRECTORY / "shipping_study.py", directory / "shipping_study.py")
            shutil.copytree(bundled_studies.DIRECTORY / "shipping", directory / "shipping")
            shutil.copytree(bundled_studies.DIRECTORY / "workflows", directory / "workflows")
            source = directory / "shipping" / "panama-transits.json"
            original = json.loads(source.read_text())
            original["records"][0]["n_total"] += 1
            source.write_text(json.dumps(original))
            with patch.object(bundled_studies, "DIRECTORY", directory), offline(), self.assertRaisesRegex(ValueError, "Retained study input has changed"):
                self.service.install_bundled_study("shipping_brent")
        self.assertEqual(self.service.store.datasets(), [])
        self.assertEqual(self.service.projects(), [])
        self.assertEqual(self.service.research_graphs(), [])

    def test_changed_bundle_payload_and_rehashed_controls_reject_before_installation(self):
        original = bundled_studies.bundle("shipping_brent")
        with tempfile.TemporaryDirectory(prefix="quantlab-study-file-") as temporary:
            for rehash in (False, True):
                with self.subTest(rehash=rehash):
                    document = deepcopy(original)
                    fit = next(node for node in document["graph"]["nodes"] if node["id"] == "fit_augmented")
                    fit["request"]["params"]["hac_lags"] = 5
                    if rehash:
                        document["content_sha256"] = digest({key: value for key, value in document.items() if key != "content_sha256"})
                    path = Path(temporary) / ("rehashed.study.json" if rehash else "changed.study.json")
                    path.write_text(json.dumps(document))
                    expected = "retained inputs and controls" if rehash else "content hash does not match"
                    with patch.object(bundled_studies, "bundle", side_effect=lambda identifier: bundled_studies.read_bundle(path)), offline(), self.assertRaisesRegex(ValueError, expected):
                        self.service.install_bundled_study("shipping_brent")
                    self.assertEqual(self.service.store.datasets(), [])
                    self.assertEqual(self.service.projects(), [])
                    self.assertEqual(self.service.research_graphs(), [])

    def test_cli_accepts_supplied_workflow_file_without_running_and_rejects_bad_file_before_state(self):
        script = bundled_studies.DIRECTORY / "run_studies.py"
        spec = importlib.util.spec_from_file_location("quantlab_bundled_cli_test", script)
        runner = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(runner)
        workflow = bundled_studies.DIRECTORY / "workflows" / "shipping_brent.study.json"
        self.assertEqual(bundled_studies.read_bundle(workflow), bundled_studies.bundle("shipping_brent"))
        with tempfile.TemporaryDirectory(prefix="quantlab-workflow-cli-") as temporary:
            home = Path(temporary) / "state"
            output = io.StringIO()
            with offline(), patch("quantlab.research_runtime.run_script", side_effect=AssertionError("Install-only CLI must not execute Docker")), contextlib.redirect_stdout(output):
                self.assertEqual(runner.main(["--home", str(home), "--workflow", str(workflow)]), 0)
            installed = json.loads(output.getvalue())
            self.assertEqual(installed["example_id"], "shipping_brent")
            self.assertEqual(len(installed["datasets"]), 3)
            self.assertNotIn("run", installed)
            invalid = Path(temporary) / "invalid.study.json"
            invalid.write_text(json.dumps({"schema": bundled_studies.SCHEMA, "id": "shipping_brent", "content_sha256": "0" * 64}))
            untouched = Path(temporary) / "untouched"
            with self.assertRaisesRegex(ValueError, "content hash does not match"):
                runner.main(["--home", str(untouched), "--workflow", str(invalid)])
            self.assertFalse(untouched.exists())

    @unittest.skipUnless(native.available(), "Build the existing C++ engine first")
    def test_retrospective_native_fit_preserves_unknown_clocks_and_strict_binding_rejects(self):
        saved = self.install()["graph"]
        with offline(), patch("quantlab.research_runtime.run_script", side_effect=AssertionError("An ancestor-only native fit must not run Docker")):
            run = self.service.graph_run({"graph_id": saved["receipt"]["graph_id"], "revision": 1,
                                          "expected_receipt_hash": saved["receipt"]["receipt_hash"], "node_id": "fit_augmented"})
        self.assertEqual(run["status"], "completed")
        workflow = self.service.workflow(run["workflow_id"])
        self.assertNotIn("script", {step.get("operation") for step in workflow["steps"]})
        fit = next(step for step in workflow["steps"] if step["step_id"] == "fit_augmented")
        experiment = self.service.store.experiment(fit["output"]["experiment_id"])
        self.assertEqual(experiment["data_binding"]["analysis_mode"], "retrospective")
        self.assertFalse(experiment["data_binding"]["historically_tradable"])
        self.assertEqual(experiment["data_binding"]["output_count"], 51)
        self.assertTrue(all(math.isfinite(value) for value in experiment["result"]["coefficients"]))
        records = self.service.store.dataset(experiment["dataset_id"])["records"]
        self.assertTrue(all(row["available_at"] is None for row in records))
        strict = deepcopy(experiment["data_binding"]["selection"])
        strict.pop("analysis_mode")
        strict.update(as_of="2025-01-01T00:00:00Z", feature_available_field="available_at", target_available_field="available_at")
        with self.assertRaisesRegex(ValueError, "At least three mature, decision-available rows"):
            self.service.run({"method": "factor_model", "params": {"intercept": True, "hac_lags": 4, "small_sample": True},
                              "research_selection": strict, "hypothesis": "Strict publication exclusion of real revised history"})
        self.assertTrue(self.service.reproduce(experiment["id"])["matches"])

    def test_bond_builder_when_available_contains_real_source_domains(self):
        if not (bundled_studies.DIRECTORY / "bond_study.py").exists():
            self.skipTest("The separate retained bond-study builder is not yet present")
        with offline():
            study = bundled_studies._study("tlt_news")
            installed = self.service.install_bundled_study("tlt_news")
        self.assertGreaterEqual(len(study["sources"]), 3)
        self.assertTrue(all(not source["snapshot"].get("simulated") for source in study["sources"]))
        self.assertTrue(self.service.validate_graph(installed["graph"]["graph"])["ready"])
        self.assertEqual(len(installed["datasets"]), 5)
        self.assertEqual(len(self.service.research_graphs()), 4)
        self.assertEqual(len(installed["graph"]["graph"]["nodes"]), 20)
        saved = installed["graph"]
        with offline(), patch("quantlab.research_runtime.run_script", side_effect=AssertionError("Splitting source observations must not run Docker")):
            run = self.service.graph_run({"graph_id": saved["receipt"]["graph_id"], "revision": 1,
                                          "expected_receipt_hash": saved["receipt"]["receipt_hash"], "node_id": "training"})
        self.assertEqual(run["status"], "completed")
        steps = self.service.workflow(run["workflow_id"])["steps"]
        training = next(step for step in steps if step["step_id"] == "training")
        rows = self.service.store.dataset(training["output"]["dataset_id"])["records"]
        self.assertEqual(len(rows), 494)
        self.assertTrue(all(row["label_end"] <= study["split"]["holdout_start"] for row in rows))

    @unittest.skipUnless(native.available(), "Build the existing C++ engine first")
    def test_wheat_positioning_study_proves_holdout_edge_and_nested_cv_without_network(self):
        with offline(), patch("quantlab.research_runtime.run_script", side_effect=AssertionError("Native evaluation must not run Docker")):
            installed = self.service.install_bundled_study("wheat_positioning")
            self.assertEqual(len(installed["datasets"]), 3)
            self.assertEqual(len(installed["graphs"]), 3)
            primary, nested_graph, v2_graph = installed["graphs"]
            self.assertEqual(len(primary["graph"]["nodes"]), 18)
            self.assertTrue(self.service.validate_graph(primary["graph"])["ready"])
            self.assertTrue(self.service.validate_graph(nested_graph["graph"])["ready"])
            self.assertTrue(self.service.validate_graph(v2_graph["graph"])["ready"])
            v2_run = self.service.graph_run({"graph_id": v2_graph["receipt"]["graph_id"], "revision": 1,
                                             "expected_receipt_hash": v2_graph["receipt"]["receipt_hash"]})
            self.assertEqual(v2_run["status"], "completed")
            run = self.service.graph_run({"graph_id": primary["receipt"]["graph_id"], "revision": 1,
                                          "expected_receipt_hash": primary["receipt"]["receipt_hash"],
                                          "node_id": "compare_forecasts"})
            self.assertEqual(run["status"], "completed")
            wf = self.service.workflow(run["workflow_id"])
            fit_step = next(step for step in wf["steps"] if step["step_id"] == "fit_augmented")
            fit = self.service.store.experiment(fit_step["output"]["experiment_id"])
            self.assertEqual(fit["data_binding"]["analysis_mode"], "retrospective")
            self.assertLess(fit["result"]["coefficients"][2], 0)
            self.assertLess(fit["result"]["p_values_normal"][2], 0.01)
            cmp_step = next(step for step in wf["steps"] if step["step_id"] == "compare_forecasts")
            comparison = self.service.store.experiment(cmp_step["output"]["experiment_id"])["result"]
            self.assertTrue(comparison["edge_supported"])
            self.assertLess(comparison["augmented_rmse"], comparison["baseline_rmse"])
            self.assertGreater(comparison["oos_r_squared_vs_baseline"], 0.10)
            self.assertLess(comparison["clark_west_p_value_one_sided"], 0.05)
            self.assertTrue(self.service.reproduce_pipeline(wf["id"])["matches"])
            nested_run = self.service.graph_run({"graph_id": nested_graph["receipt"]["graph_id"], "revision": 1,
                                                 "expected_receipt_hash": nested_graph["receipt"]["receipt_hash"]})
            self.assertEqual(nested_run["status"], "completed")
            nwf = self.service.workflow(nested_run["workflow_id"])
            nb = self.service.store.experiment(next(s for s in nwf["steps"] if s["step_id"] == "nested_baseline")["output"]["experiment_id"])["result"]
            na = self.service.store.experiment(next(s for s in nwf["steps"] if s["step_id"] == "nested_augmented")["output"]["experiment_id"])["result"]
            self.assertLess(na["out_of_sample_mse"], nb["out_of_sample_mse"])
            self.assertTrue(self.service.reproduce_pipeline(nwf["id"])["matches"])
            strict = deepcopy(fit["data_binding"]["selection"])
            strict.pop("analysis_mode")
            strict.update(as_of="2026-01-01T00:00:00Z", feature_available_field="available_at", target_available_field="available_at")
            with self.assertRaisesRegex(ValueError, "At least three mature, decision-available rows"):
                self.service.run({"method": "factor_model", "params": {"intercept": True, "hac_lags": 4, "small_sample": True},
                                  "research_selection": strict, "hypothesis": "Strict publication rejection"})

    @unittest.skipUnless(native.available(), "Build the existing C++ engine first")
    def test_news_treasury_polarity_proves_segregated_edge_and_fails_unsegregated_control(self):
        with offline(), patch("quantlab.research_runtime.run_script", side_effect=AssertionError("Native evaluation must not run Docker")):
            installed = self.service.install_bundled_study("news_treasury_polarity")
            self.assertEqual(len(installed["datasets"]), 4)
            self.assertEqual(len(installed["graphs"]), 4)
            primary, control, review, v2_graph = installed["graphs"]
            for saved in (primary, control, review, v2_graph):
                self.assertTrue(self.service.validate_graph(saved["graph"])["ready"])
            v2_run = self.service.graph_run({"graph_id": v2_graph["receipt"]["graph_id"], "revision": 1,
                                             "expected_receipt_hash": v2_graph["receipt"]["receipt_hash"]})
            self.assertEqual(v2_run["status"], "completed")
            run_pos = self.service.graph_run({"graph_id": primary["receipt"]["graph_id"], "revision": 1,
                                              "expected_receipt_hash": primary["receipt"]["receipt_hash"],
                                              "node_id": "compare_forecasts"})
            self.assertEqual(run_pos["status"], "completed")
            wf_pos = self.service.workflow(run_pos["workflow_id"])
            fit_pos = self.service.store.experiment(next(s for s in wf_pos["steps"] if s["step_id"] == "fit_augmented")["output"]["experiment_id"])["result"]
            self.assertGreater(fit_pos["coefficients"][3], 0)
            self.assertLess(fit_pos["p_values_normal"][3], 0.05)
            cmp_pos = self.service.store.experiment(next(s for s in wf_pos["steps"] if s["step_id"] == "compare_forecasts")["output"]["experiment_id"])["result"]
            self.assertTrue(cmp_pos["edge_supported"])
            self.assertLess(cmp_pos["augmented_rmse"], cmp_pos["baseline_rmse"])
            self.assertLess(cmp_pos["clark_west_p_value_one_sided"], 0.05)
            self.assertTrue(self.service.reproduce_pipeline(wf_pos["id"])["matches"])
            run_ctl = self.service.graph_run({"graph_id": control["receipt"]["graph_id"], "revision": 1,
                                              "expected_receipt_hash": control["receipt"]["receipt_hash"],
                                              "node_id": "compare_forecasts"})
            self.assertEqual(run_ctl["status"], "completed")
            wf_ctl = self.service.workflow(run_ctl["workflow_id"])
            cmp_ctl = self.service.store.experiment(next(s for s in wf_ctl["steps"] if s["step_id"] == "compare_forecasts")["output"]["experiment_id"])["result"]
            self.assertFalse(cmp_ctl["edge_supported"])
            self.assertGreater(cmp_ctl["augmented_rmse"], cmp_ctl["baseline_rmse"])
            run_rev = self.service.graph_run({"graph_id": review["receipt"]["graph_id"], "revision": 1,
                                              "expected_receipt_hash": review["receipt"]["receipt_hash"]})
            self.assertEqual(run_rev["status"], "completed")
            wf_rev = self.service.workflow(run_rev["workflow_id"])
            extract_step = next(s for s in wf_rev["steps"] if s["step_id"] == "extract")
            records = self.service.store.dataset(extract_step["output"]["dataset_id"])["records"]
            self.assertEqual(len(records), 200)
            self.assertGreater(sum(r["positive_hits"] for r in records), 0)
            self.assertGreater(sum(r["negative_hits"] for r in records), 0)
            self.assertTrue(self.service.reproduce_pipeline(wf_rev["id"])["matches"])

    @unittest.skipUnless(native.available(), "Build the existing C++ engine first")
    def test_stock_ta_studies_disprove_beginner_rules_and_prove_six_indicator_edge(self):
        with offline(), patch("quantlab.research_runtime.run_script", side_effect=AssertionError("Native evaluation must not run Docker")):
            # Study 5: Beginner EMA 9/21 + RSI 14 + MACD disproved on 30 Dow-30 stocks
            s5 = self.service.install_bundled_study("ta_beginner_crossover_disproved")
            self.assertEqual(len(s5["datasets"]), 2)
            self.assertEqual(len(s5["graphs"]), 3)
            p5, n5, v5 = s5["graphs"]
            for g in (p5, n5, v5):
                self.assertTrue(self.service.validate_graph(g["graph"])["ready"])
            r5 = self.service.graph_run({"graph_id": p5["receipt"]["graph_id"], "revision": 1,
                                         "expected_receipt_hash": p5["receipt"]["receipt_hash"],
                                         "node_id": "compare_forecasts"})
            self.assertEqual(r5["status"], "completed")
            wf5 = self.service.workflow(r5["workflow_id"])
            c5 = self.service.store.experiment(next(s for s in wf5["steps"] if s["step_id"] == "compare_forecasts")["output"]["experiment_id"])["result"]
            self.assertFalse(c5["edge_supported"])
            self.assertLess(c5["oos_r_squared_vs_baseline"], 0.0)
            self.assertGreater(c5["clark_west_p_value_one_sided"], 0.25)
            self.assertTrue(self.service.reproduce_pipeline(wf5["id"])["matches"])
            rv5 = self.service.graph_run({"graph_id": v5["receipt"]["graph_id"], "revision": 1,
                                          "expected_receipt_hash": v5["receipt"]["receipt_hash"]})
            self.assertEqual(rv5["status"], "completed")

            # Study 6: 6-Indicator Pure Technical Ensemble proven edge on 30 Dow-30 stocks
            s6 = self.service.install_bundled_study("ta_multi_indicator_stock_edge")
            self.assertEqual(len(s6["datasets"]), 3)
            self.assertEqual(len(s6["graphs"]), 4)
            p6, n6, q6, v6 = s6["graphs"]
            for g in (p6, n6, q6, v6):
                self.assertTrue(self.service.validate_graph(g["graph"])["ready"])
            r6 = self.service.graph_run({"graph_id": p6["receipt"]["graph_id"], "revision": 1,
                                         "expected_receipt_hash": p6["receipt"]["receipt_hash"],
                                         "node_id": "compare_forecasts"})
            self.assertEqual(r6["status"], "completed")
            wf6 = self.service.workflow(r6["workflow_id"])
            c6 = self.service.store.experiment(next(s for s in wf6["steps"] if s["step_id"] == "compare_forecasts")["output"]["experiment_id"])["result"]
            self.assertTrue(c6["edge_supported"])
            self.assertGreater(c6["oos_r_squared_vs_baseline"], 0.005)
            self.assertLess(c6["clark_west_p_value_one_sided"], 0.01)
            self.assertTrue(self.service.reproduce_pipeline(wf6["id"])["matches"])
            rn6 = self.service.graph_run({"graph_id": n6["receipt"]["graph_id"], "revision": 1,
                                          "expected_receipt_hash": n6["receipt"]["receipt_hash"]})
            self.assertEqual(rn6["status"], "completed")
            wfn6 = self.service.workflow(rn6["workflow_id"])
            nb6 = self.service.store.experiment(next(s for s in wfn6["steps"] if s["step_id"] == "nested_baseline")["output"]["experiment_id"])["result"]
            na6 = self.service.store.experiment(next(s for s in wfn6["steps"] if s["step_id"] == "nested_augmented")["output"]["experiment_id"])["result"]
            self.assertLess(na6["out_of_sample_mse"], nb6["out_of_sample_mse"])
            rq6 = self.service.graph_run({"graph_id": q6["receipt"]["graph_id"], "revision": 1,
                                          "expected_receipt_hash": q6["receipt"]["receipt_hash"],
                                          "node_id": "compare_forecasts"})
            self.assertEqual(rq6["status"], "completed")
            wfq6 = self.service.workflow(rq6["workflow_id"])
            cq6 = self.service.store.experiment(next(s for s in wfq6["steps"] if s["step_id"] == "compare_forecasts")["output"]["experiment_id"])["result"]
            self.assertTrue(cq6["edge_supported"])
            self.assertGreater(cq6["oos_r_squared_vs_baseline"], 0.01)
            self.assertLess(cq6["clark_west_p_value_one_sided"], 0.05)
            rv6 = self.service.graph_run({"graph_id": v6["receipt"]["graph_id"], "revision": 1,
                                          "expected_receipt_hash": v6["receipt"]["receipt_hash"]})
            self.assertEqual(rv6["status"], "completed")

    @unittest.skipUnless(native.available(), "Build the existing C++ engine first")
    def test_oil_volatility_multisource_beats_har_rv_and_ovx_referee_without_network(self):
        with offline(), patch("quantlab.research_runtime.run_script", side_effect=AssertionError("Native evaluation must not run Docker")):
            s7 = self.service.install_bundled_study("oil_volatility_multisource")
            self.assertEqual(len(s7["datasets"]), 6)
            self.assertEqual(len(s7["graphs"]), 5)
            primary, ovx_ablation, nested_g, monthly_g, v2_g = s7["graphs"]
            for g in (primary, ovx_ablation, nested_g, monthly_g, v2_g):
                self.assertTrue(self.service.validate_graph(g["graph"])["ready"])

            # 1. Primary HAR-RV vs 8-feature Multi-Source (2022-2026 holdout)
            r_prim = self.service.graph_run({"graph_id": primary["receipt"]["graph_id"], "revision": 1,
                                             "expected_receipt_hash": primary["receipt"]["receipt_hash"],
                                             "node_id": "compare_forecasts"})
            self.assertEqual(r_prim["status"], "completed")
            wf_prim = self.service.workflow(r_prim["workflow_id"])
            fit_step = next(s for s in wf_prim["steps"] if s["step_id"] == "fit_augmented")
            fit_exp = self.service.store.experiment(fit_step["output"]["experiment_id"])
            self.assertGreater(fit_exp["result"]["coefficients"][4], 0)   # lovx > 0
            self.assertGreater(fit_exp["result"]["coefficients"][6], 0)   # baa10y > 0
            self.assertLess(fit_exp["result"]["coefficients"][7], 0)      # abs_crude_anom < 0
            self.assertGreater(fit_exp["result"]["coefficients"][8], 0)   # abs_cush_anom > 0
            cmp_prim = self.service.store.experiment(next(s for s in wf_prim["steps"] if s["step_id"] == "compare_forecasts")["output"]["experiment_id"])["result"]
            self.assertTrue(cmp_prim["edge_supported"])
            self.assertGreater(cmp_prim["augmented_r_squared_vs_mean"], 0.35)
            self.assertGreater(cmp_prim["oos_r_squared_vs_baseline"], 0.25)
            self.assertGreater(cmp_prim["augmented_pearson_ic"], 0.60)
            self.assertLess(cmp_prim["clark_west_p_value_one_sided"], 0.01)
            self.assertTrue(self.service.reproduce_pipeline(wf_prim["id"])["matches"])

            # 2. Referee ablation vs HAR-RV + OVX
            r_ovx = self.service.graph_run({"graph_id": ovx_ablation["receipt"]["graph_id"], "revision": 1,
                                            "expected_receipt_hash": ovx_ablation["receipt"]["receipt_hash"],
                                            "node_id": "compare_forecasts"})
            self.assertEqual(r_ovx["status"], "completed")
            wf_ovx = self.service.workflow(r_ovx["workflow_id"])
            cmp_ovx = self.service.store.experiment(next(s for s in wf_ovx["steps"] if s["step_id"] == "compare_forecasts")["output"]["experiment_id"])["result"]
            self.assertTrue(cmp_ovx["edge_supported"])
            self.assertGreater(cmp_ovx["oos_r_squared_vs_baseline"], 0.05)
            self.assertLess(cmp_ovx["clark_west_p_value_one_sided"], 0.01)

            # 3. Purged nested walk-forward Ridge CV
            r_nest = self.service.graph_run({"graph_id": nested_g["receipt"]["graph_id"], "revision": 1,
                                             "expected_receipt_hash": nested_g["receipt"]["receipt_hash"]})
            self.assertEqual(r_nest["status"], "completed")
            wf_nest = self.service.workflow(r_nest["workflow_id"])
            nb = self.service.store.experiment(next(s for s in wf_nest["steps"] if s["step_id"] == "nested_baseline")["output"]["experiment_id"])["result"]
            na = self.service.store.experiment(next(s for s in wf_nest["steps"] if s["step_id"] == "nested_augmented")["output"]["experiment_id"])["result"]
            self.assertLess(na["out_of_sample_mse"], nb["out_of_sample_mse"])

            # 4. Strictly non-overlapping 5-week test (verified 0 overlapping 21-trading-day pairs)
            s7_panel = next(d for d in s7["datasets"] if "5-Week" in d["name"])
            s7_rows = self.service.store.dataset(s7_panel["id"])["records"]
            self.assertEqual(sum(1 for a, b in zip(s7_rows, s7_rows[1:]) if a["forward_end_date"] > b["price_date"]), 0)
            r_mo = self.service.graph_run({"graph_id": monthly_g["receipt"]["graph_id"], "revision": 1,
                                           "expected_receipt_hash": monthly_g["receipt"]["receipt_hash"],
                                           "node_id": "compare_forecasts"})
            self.assertEqual(r_mo["status"], "completed")
            wf_mo = self.service.workflow(r_mo["workflow_id"])
            cmp_mo = self.service.store.experiment(next(s for s in wf_mo["steps"] if s["step_id"] == "compare_forecasts")["output"]["experiment_id"])["result"]
            self.assertTrue(cmp_mo["edge_supported"])
            self.assertGreater(cmp_mo["augmented_r_squared_vs_mean"], 0.40)
            self.assertLess(cmp_mo["clark_west_p_value_one_sided"], 0.01)

            # 5. Native C++20 v2 companion graph (USO Candles, TA-Lib, typed vars, LightGBM, Anomaly Detection)
            r_v2 = self.service.graph_run({"graph_id": v2_g["receipt"]["graph_id"], "revision": 1,
                                           "expected_receipt_hash": v2_g["receipt"]["receipt_hash"]})
            self.assertEqual(r_v2["status"], "completed")

            # 6. Strict point-in-time binding rejects unknown vendor revision clocks
            strict = deepcopy(fit_exp["data_binding"]["selection"])
            strict.pop("analysis_mode")
            strict.update(as_of="2026-03-01T00:00:00Z", feature_available_field="available_at", target_available_field="available_at")
            with self.assertRaisesRegex(ValueError, "At least three mature, decision-available rows"):
                self.service.run({"method": "factor_model", "params": {"intercept": True, "hac_lags": 4, "small_sample": True},
                                  "research_selection": strict, "hypothesis": "Strict publication rejection"})

    @unittest.skipUnless(native.available(), "Build the existing C++ engine first")
    def test_qqq_cash_regime_beats_har_rv_and_vxn_referee_and_drives_signal_listener(self):
        with offline(), patch.dict(os.environ, {"QUANTLAB_DISABLE_TOASTS": "1"}), patch(
            "quantlab.research_runtime.run_script", side_effect=AssertionError("Native evaluation must not run Docker")
        ):
            s8 = self.service.install_bundled_study("qqq_cash_regime")
            self.assertEqual(len(s8["datasets"]), 4)
            self.assertEqual(len(s8["graphs"]), 6)
            primary, vxn_ablation, nested_g, monthly_g, listener_g, v2_g = s8["graphs"]
            for g in (primary, vxn_ablation, nested_g, monthly_g, listener_g, v2_g):
                self.assertTrue(self.service.validate_graph(g["graph"])["ready"])

            # 1. Primary HAR-RV vs 7-feature Multi-Source (2022-2026 holdout)
            r_prim = self.service.graph_run({"graph_id": primary["receipt"]["graph_id"], "revision": 1,
                                             "expected_receipt_hash": primary["receipt"]["receipt_hash"],
                                             "node_id": "compare_forecasts"})
            self.assertEqual(r_prim["status"], "completed")
            wf_prim = self.service.workflow(r_prim["workflow_id"])
            fit_step = next(s for s in wf_prim["steps"] if s["step_id"] == "fit_augmented")
            fit_exp = self.service.store.experiment(fit_step["output"]["experiment_id"])
            self.assertGreater(fit_exp["result"]["coefficients"][4], 0)   # lvxn > 0
            self.assertGreater(fit_exp["result"]["coefficients"][5], 0)   # vts > 0
            self.assertGreater(fit_exp["result"]["coefficients"][6], 0)   # vxn_vix > 0
            cmp_prim = self.service.store.experiment(next(s for s in wf_prim["steps"] if s["step_id"] == "compare_forecasts")["output"]["experiment_id"])["result"]
            self.assertTrue(cmp_prim["edge_supported"])
            self.assertGreater(cmp_prim["augmented_r_squared_vs_mean"], 0.40)
            self.assertGreater(cmp_prim["oos_r_squared_vs_baseline"], 0.15)
            self.assertGreater(cmp_prim["augmented_pearson_ic"], 0.65)
            self.assertLess(cmp_prim["clark_west_p_value_one_sided"], 0.001)
            self.assertTrue(self.service.reproduce_pipeline(wf_prim["id"])["matches"])

            # 2. Referee ablation vs HAR-RV + VXN
            r_vxn = self.service.graph_run({"graph_id": vxn_ablation["receipt"]["graph_id"], "revision": 1,
                                            "expected_receipt_hash": vxn_ablation["receipt"]["receipt_hash"],
                                            "node_id": "compare_forecasts"})
            self.assertEqual(r_vxn["status"], "completed")
            wf_vxn = self.service.workflow(r_vxn["workflow_id"])
            cmp_vxn = self.service.store.experiment(next(s for s in wf_vxn["steps"] if s["step_id"] == "compare_forecasts")["output"]["experiment_id"])["result"]
            self.assertTrue(cmp_vxn["edge_supported"])
            self.assertGreater(cmp_vxn["oos_r_squared_vs_baseline"], 0.05)
            self.assertLess(cmp_vxn["clark_west_p_value_one_sided"], 0.01)

            # 3. Purged nested walk-forward Ridge CV (25 outer folds)
            r_nest = self.service.graph_run({"graph_id": nested_g["receipt"]["graph_id"], "revision": 1,
                                             "expected_receipt_hash": nested_g["receipt"]["receipt_hash"]})
            self.assertEqual(r_nest["status"], "completed")
            wf_nest = self.service.workflow(r_nest["workflow_id"])
            nb = self.service.store.experiment(next(s for s in wf_nest["steps"] if s["step_id"] == "nested_baseline")["output"]["experiment_id"])["result"]
            na = self.service.store.experiment(next(s for s in wf_nest["steps"] if s["step_id"] == "nested_augmented")["output"]["experiment_id"])["result"]
            self.assertLess(na["out_of_sample_mse"], nb["out_of_sample_mse"])

            # 4. Strictly non-overlapping 5-week test (verified 0 overlapping 21-trading-day pairs)
            s8_panel = next(d for d in s8["datasets"] if "5-Week" in d["name"])
            s8_rows = self.service.store.dataset(s8_panel["id"])["records"]
            self.assertEqual(sum(1 for a, b in zip(s8_rows, s8_rows[1:]) if a["forward_end_date"] > b["price_date"]), 0)
            r_mo = self.service.graph_run({"graph_id": monthly_g["receipt"]["graph_id"], "revision": 1,
                                           "expected_receipt_hash": monthly_g["receipt"]["receipt_hash"],
                                           "node_id": "compare_forecasts"})
            self.assertEqual(r_mo["status"], "completed")
            wf_mo = self.service.workflow(r_mo["workflow_id"])
            cmp_mo = self.service.store.experiment(next(s for s in wf_mo["steps"] if s["step_id"] == "compare_forecasts")["output"]["experiment_id"])["result"]
            self.assertTrue(cmp_mo["edge_supported"])
            self.assertGreater(cmp_mo["augmented_r_squared_vs_mean"], 0.40)
            self.assertLess(cmp_mo["clark_west_p_value_one_sided"], 0.01)

            # 5. Companion deployable QQQ Cash-Account Signal & Metric Listener graph
            lst = self.service.save_listener({
                "name": "QQQ Cash-Account Regime Listener",
                "graph_id": listener_g["receipt"]["graph_id"],
                "listener_type": "signal",
                "product": "QQQ",
                "notify_on_state_change": True,
                "poll_interval_seconds": 300,
                "cooldown_seconds": 900,
                "notify_windows": False,
                "rule": {"mode": "node_graph"},
            })
            ev = self.service.evaluate_listener(lst["id"], notify=False, force=True)
            self.assertEqual(ev["evaluation"]["listener_type"], "signal")
            self.assertEqual(ev["evaluation"]["product"], "QQQ")
            cls = ev["evaluation"]["classification"]
            self.assertIn(cls, {"bullish", "bearish", "hold"})
            self.assertEqual(ev["evaluation"]["notification_title"], f"QQQ is {cls.title()}")

            # 6. Native C++20 v2 companion graph (QQQ Candles, TA-Lib, typed vars, LightGBM, Anomaly Detection)
            r_v2 = self.service.graph_run({"graph_id": v2_g["receipt"]["graph_id"], "revision": 1,
                                           "expected_receipt_hash": v2_g["receipt"]["receipt_hash"]})
            self.assertEqual(r_v2["status"], "completed")

            # 7. Strict point-in-time binding rejects unknown vendor revision clocks
            strict = deepcopy(fit_exp["data_binding"]["selection"])
            strict.pop("analysis_mode")
            strict.update(as_of="2026-11-01T00:00:00Z", feature_available_field="available_at", target_available_field="available_at")
            with self.assertRaisesRegex(ValueError, "At least three mature, decision-available rows"):
                self.service.run({"method": "factor_model", "params": {"intercept": True, "hac_lags": 4, "small_sample": True},
                                  "research_selection": strict, "hypothesis": "Strict publication rejection"})


class BundledStudyAPITests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="quantlab-study-http-")
        self.addCleanup(temporary.cleanup)
        self.home = Path(temporary.name)
        self.service = Service(self.home)
        self.server, _ = make_server(0, self.home)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.close)
        self.token = api_token(self.service.store)

    def close(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()

    def request(self, method, path, *, body=None, headers=None, send=True):
        payload = json.dumps({} if body is None else body).encode() if method == "POST" else None
        with contextlib.closing(HTTPConnection("127.0.0.1", self.server.server_port, timeout=15)) as connection:
            connection.putrequest(method, path)
            values = {"Connection": "close", **(headers or {})}
            if payload is not None:
                values.update({"Content-Type": "application/json", "Content-Length": str(len(payload))})
            for key, value in values.items():
                connection.putheader(key, value)
            # Early auth/origin rejection must not read an unauthorized body.
            connection.endheaders(payload if send else None)
            with connection.getresponse() as response:
                return response.status, json.loads(response.read())

    def test_authenticated_inventory_and_install_do_not_fetch_or_run(self):
        authorization = {"Authorization": "Bearer " + self.token}
        with offline(), patch("quantlab.research_runtime.run_script", side_effect=AssertionError("Install must not run Docker")):
            status, listing = self.request("GET", "/api/research/examples", headers=authorization)
            self.assertEqual(status, 200)
            entry = next(item for item in listing["examples"] if item["id"] == "shipping_brent")
            self.assertEqual(entry["install_mode"], "bundled_retained")
            self.assertEqual(len(entry["sources"]), 3)
            status, installed = self.request("POST", "/api/research/examples/shipping_brent/install", headers=authorization)
        self.assertEqual(status, 200)
        self.assertEqual(installed["example_id"], "shipping_brent")
        self.assertEqual(len(installed["datasets"]), 3)
        self.assertTrue(self.service.validate_graph(installed["graph"]["graph"])["ready"])
        self.assertEqual(self.service.store.experiments(), [])

    def test_auth_origin_query_body_and_unknown_identity_reject_without_writes(self):
        authorization = {"Authorization": "Bearer " + self.token}
        path = "/api/research/examples/shipping_brent/install"
        cases = [
            ("GET", "/api/research/examples", {}, None, True, 401),
            ("POST", path, {}, None, False, 403),
            ("POST", path, {"X-QuantLab-Client": "dashboard"}, None, False, 401),
            ("POST", path, {**authorization, "Origin": "https://untrusted.example"}, None, False, 403),
            ("GET", "/api/research/examples?ignored=1", authorization, None, True, 400),
            ("POST", path + "?ignored=1", authorization, None, True, 400),
            ("POST", path, authorization, {"run": True}, True, 400),
            ("POST", "/api/research/examples/unknown/install", authorization, None, True, 404),
            ("POST", path + "/extra", authorization, None, True, 400),
        ]
        with offline():
            for method, url, headers, body, send, expected in cases:
                with self.subTest(method=method, path=url, expected=expected):
                    status, result = self.request(method, url, headers=headers, body=body, send=send)
                    self.assertEqual(status, expected)
                    self.assertIn("error", result)
        self.assertEqual(self.service.store.datasets(), [])
        self.assertEqual(self.service.projects(), [])
        self.assertEqual(self.service.research_graphs(), [])

    def test_source_integrity_errors_are_visible_and_leave_no_partial_install(self):
        with patch.object(bundled_studies, "_study", side_effect=ValueError("Retained study input has changed")):
            status, response = self.request("POST", "/api/research/examples/shipping_brent/install", headers={"Authorization": "Bearer " + self.token})
        self.assertEqual(status, 400)
        self.assertIn("Retained study input has changed", response["error"])
        self.assertEqual(self.service.store.datasets(), [])
        self.assertEqual(self.service.projects(), [])
        self.assertEqual(self.service.research_graphs(), [])


if __name__ == "__main__":
    unittest.main()
