import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from quantlab import native
from quantlab.sdk import LocalClient


SCRIPT = Path(__file__).resolve().parents[1] / "examples/research/complete_workflow.py"
SPEC = importlib.util.spec_from_file_location("quantlab_research_tutorial", SCRIPT)
tutorial = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(tutorial)


@unittest.skipUnless(native.available(), "Build existing C++ engine first")
class ResearchTutorialTests(unittest.TestCase):
    def test_default_retained_workflow_is_simulated_and_never_fetches_or_runs_docker(self):
        with tempfile.TemporaryDirectory(prefix="quantlab-tutorial-") as home:
            with patch("quantlab.connectors._request", side_effect=AssertionError("Tutorial must not fetch")), \
                    patch("quantlab.research_runtime.run_script", side_effect=AssertionError("Default tutorial must not execute containers")):
                report = tutorial.run(home)
            self.assertTrue(report["passed"])
            self.assertTrue(all(report["checks"].values()))
            self.assertTrue(report["SIMULATED"])
            self.assertFalse(report["economic_null_rejected"])
            self.assertFalse(report["runtime_requested"])
            self.assertIsNone(report["published_dataset_id"])
            self.assertEqual(report["prepared_rows"], 76)
            self.assertEqual({item["language"] for item in report["code"]}, {"python", "cpp", "sql"})
            self.assertTrue(all(item["status"] == "draft" and not item["executed"] for item in report["code"]))
            client = LocalClient(home)
            project = client.project(report["project_id"])
            self.assertEqual(project["revision"], 2)
            self.assertEqual(project["receipt_hash"], report["project_receipt_hash"])
            self.assertTrue(client.prepared(report["prepared_dataset_id"])["dataset"]["simulated"])
            self.assertTrue(all(client.reproduce(item["id"])["matches"] for item in report["runs"]))

    def test_missing_optional_runtime_rejects_before_creating_simulated_inputs(self):
        with tempfile.TemporaryDirectory(prefix="quantlab-tutorial-missing-") as home:
            with patch.object(LocalClient, "research_runtime", return_value={"ready": False}), self.assertRaisesRegex(RuntimeError, "Build the optional"):
                tutorial.run(home, with_runtime=True)
            self.assertEqual(LocalClient(home).service.store.datasets(), [])

    def test_existing_report_is_preserved_before_any_work(self):
        with tempfile.TemporaryDirectory(prefix="quantlab-tutorial-report-") as home:
            report = Path(home) / "result.json"
            report.write_text("original evidence\n", encoding="utf-8")
            with patch.object(tutorial, "run", side_effect=AssertionError("No work before overwrite check")), self.assertRaises(FileExistsError):
                tutorial.main(["--home", home, "--output", str(report)])
            self.assertEqual(report.read_text(encoding="utf-8"), "original evidence\n")


if __name__ == "__main__":
    unittest.main()
