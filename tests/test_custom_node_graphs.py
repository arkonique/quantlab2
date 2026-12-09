"""Custom functions keep typed dataset wires and frozen source in saved graphs."""
from copy import deepcopy
import contextlib
import io
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch
from urllib import error

from quantlab.cli import execute, parser
from quantlab.sdk import APIClient, LocalClient
from quantlab.server import api_token, make_server
from quantlab.service import Service
from quantlab import research_graphs as graphs


PYTHON = 'def scale(value: float, factor: float = 2.0) -> float:\n    return value * factor\n'


class CustomNodeBridgeTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="quantlab-custom-bridge-")
        self.addCleanup(temporary.cleanup)
        self.home = Path(temporary.name)
        self.service = Service(self.home)

    def definition(self, code=PYTHON, filename="scale.py"):
        self.service.import_custom_node({"filename": filename, "code": code})
        return next(item["definition"] for item in self.service.custom_nodes()["nodes"]
                    if item["definition"]["filename"] == filename)

    def graph(self, definition, inputs=None):
        return {"schema": graphs.SCHEMA, "name": "Custom function wiring", "hypothesis": "Unit test only",
                "project_id": None, "nodes": [{"id": "custom", "operation": "custom_node", "request": {
                    "definition": definition, "inputs": {"value": 3.0} if inputs is None else inputs}}],
                "edges": [], "layout": {"nodes": {}, "viewport": {"x": 0, "y": 0, "zoom": 1}}}

    def test_named_outputs_feed_native_controls_and_custom_inputs(self):
        definition = self.definition()
        graph = self.graph(definition)
        graph["nodes"].append({"id": "next", "operation": "custom_node", "request": {
            "definition": definition, "inputs": {"value": None, "factor": 3.0}}})
        name = definition["outputs"][0]["name"]
        graph["edges"] = [{"from": {"node": "custom", "port": "outputs." + name},
                           "to": {"node": "next", "port": "inputs.value"}}]
        compiled = graphs.compile_graph(graph)
        self.assertEqual(compiled["specification"]["steps"][1]["inputs"]["value"],
                         {"$ref": "custom.outputs." + name})
        graph["nodes"][1] = {"id": "next", "operation": "model", "request": {
            "method": "pricing", "params": {"spot": None}}}
        graph["edges"][0]["to"]["port"] = "params.spot"
        self.assertEqual(graphs.compile_graph(graph)["bindings"][0]["type"], "json")

    def test_dataset_argument_has_one_dataset_wire_and_never_embeds_rows(self):
        definition = self.definition('def count(data: "Dataset") -> int:\n    return len(data["records"])\n', "count.py")
        graph = self.graph(definition, {"data": None})
        graph["nodes"].append({"id": "data", "operation": "dataset", "request": {"dataset_id": "1" * 32}})
        graph["edges"] = [{"from": {"node": "data", "port": "dataset"},
                           "to": {"node": "custom", "port": "inputs.data"}}]
        compiled = graphs.compile_graph(graph)
        self.assertEqual(compiled["specification"]["steps"][-1]["inputs"]["data"], {"$ref": "data.id"})
        self.assertEqual(compiled["bindings"][0]["type"], "dataset_id")

    def test_each_named_output_artifact_can_publish_independently(self):
        definition = self.definition('def split() -> tuple[int, list[dict]]:\n    return 1, [{"value": 2}]\n', "split.py")
        graph = self.graph(definition, {})
        graph["nodes"].append({"id": "publish", "operation": "publish", "request": {
            "script_id": None, "artifact_id": None, "availability_policy": "unknown"}})
        graph["edges"] = [
            {"from": {"node": "custom", "port": "script_id"}, "to": {"node": "publish", "port": "script_id"}},
            {"from": {"node": "custom", "port": "artifacts.result_2"}, "to": {"node": "publish", "port": "artifact_id"}}]
        step = graphs.compile_graph(graph)["specification"]["steps"][-1]
        self.assertEqual(step["artifact_id"], {"$ref": "custom.output_artifacts.result_2.id"})

    def test_source_is_pinned_on_save_export_import_and_cold_reopen(self):
        definition = self.definition()
        saved = self.service.research_graphs(self.graph(definition))
        (self.home / "custom_nodes" / "scale.py").write_text(PYTHON.replace("* factor", "+ factor"), encoding="utf-8")
        current = self.service.custom_nodes()["nodes"][0]["definition"]
        self.assertNotEqual(current["definition_sha256"], definition["definition_sha256"])
        reopened = Service(self.home).research_graph(saved["receipt"]["graph_id"])
        self.assertEqual(reopened["graph"]["nodes"][0]["request"]["definition"], definition)
        exported = self.service.export_graph(saved["receipt"]["graph_id"])
        imported = self.service.import_graph(exported)
        self.assertEqual(imported["graph"], reopened["graph"])

    def test_missing_arguments_bad_signatures_and_unknown_ports_do_not_execute(self):
        definition = self.definition()
        with patch.object(self.service, "run_research_script", side_effect=AssertionError("Discovery must not run")):
            self.assertFalse(graphs.validate_graph(self.graph(definition, {}))["ready"])
            changed = deepcopy(definition)
            changed["code"] += "\n# changed after import\n"
            self.assertFalse(graphs.validate_graph(self.graph(changed))["ready"])
            graph = self.graph(definition)
            graph["nodes"].append({"id": "next", "operation": "custom_node", "request": {
                "definition": definition, "inputs": {"value": None}}})
            graph["edges"] = [{"from": {"node": "custom", "port": "outputs.missing"},
                               "to": {"node": "next", "port": "inputs.value"}}]
            with self.assertRaises(ValueError):
                graphs.compile_graph(graph)

    def test_authenticated_http_sdk_and_cli_import_discover_without_execution(self):
        server, _ = make_server(0, self.home)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            remote = APIClient("http://127.0.0.1:" + str(server.server_port), api_token(self.service.store))
            remote.import_custom_node("scale.py", PYTHON)
            local = LocalClient(self.home)
            self.assertEqual(remote.custom_nodes(), local.custom_nodes())
            self.assertIn("custom_node", remote.graph_capabilities()["operations"])
            self.assertEqual(self.service.research_scripts(), [])
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                execute(parser().parse_args(["--home", str(self.home), "custom-nodes"]))
            self.assertEqual(json.loads(output.getvalue()), local.custom_nodes())
            for filename in ("../escape.py", "C:/escape.py", "file.exe"):
                with self.subTest(filename=filename), self.assertRaises(error.HTTPError) as rejected:
                    remote.import_custom_node(filename, PYTHON)
                self.assertIn(rejected.exception.code, (400, 422))
                rejected.exception.close()
        finally:
            server.shutdown()
            server.server_close()
            thread.join()


if __name__ == "__main__":
    unittest.main()
