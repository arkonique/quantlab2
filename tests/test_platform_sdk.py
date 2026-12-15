"""Full-platform discovery, binary transport and subprocess host regressions."""
import hashlib
import inspect
import io
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from quantlab import platform_api, sdk_host, sdk_protocol as wire
from quantlab.sdk import LocalClient
from quantlab import research_graphs
from quantlab.service import Service


def request(method, *args, identifier=1, **kwargs):
    return wire.dumps({"protocol": wire.PROTOCOL, "id": identifier, "method": method,
                       "args": wire.encode_value(list(args)), "kwargs": wire.encode_value(kwargs)},
                      limit=wire.MAX_REQUEST_BYTES)


class PlatformAPITests(unittest.TestCase):
    def test_manifest_covers_every_public_service_operation_without_storage_internals(self):
        manifest = platform_api.operations_manifest()
        public = {name for name, value in vars(Service).items()
                  if not name.startswith("_") and inspect.isfunction(value)}
        self.assertEqual(set(manifest["service_operations"]), public)
        names = {item["name"] for item in manifest["operations"]}
        self.assertTrue(public <= names)
        self.assertTrue({"dataset", "dataset_raw", "datasets", "import_setup_config", "jobs", "manual_pdf", "create_backup"} <= names)
        self.assertFalse({"store", "set_setting", "_hydrate_table", "__dict__"} & names)
        descriptions = {item["name"]: item for item in manifest["operations"]}
        self.assertEqual(descriptions["evaluate_listener"]["signature"], "(listener_id, *, notify=True, force=False)")
        self.assertEqual(manifest["limits"]["binary_bytes"], 64 * 1024 * 1024)

    def test_every_discovered_service_method_is_dispatchable_with_its_declared_signature(self):
        service = object()
        for name, function in list(platform_api._SERVICE.items()):
            with self.subTest(operation=name):
                arguments, keywords = [], {}
                for parameter in list(inspect.signature(function).parameters.values())[1:]:
                    if parameter.default is not inspect.Parameter.empty:
                        continue
                    if parameter.kind in (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD):
                        arguments.append(None)
                    elif parameter.kind is inspect.Parameter.KEYWORD_ONLY:
                        keywords[parameter.name] = None
                def stub(self, *args, **kwargs):
                    return {"dispatch_target": self, "args": args, "kwargs": kwargs}
                stub.__signature__ = inspect.signature(function)
                with patch.dict(platform_api._SERVICE, {name: stub}):
                    result = platform_api.invoke(service, name, arguments, keywords)
                self.assertIs(result["dispatch_target"], service)
                self.assertEqual(result["args"], tuple(arguments))
                self.assertEqual(result["kwargs"], keywords)

    def test_python_client_uses_exact_service_contract_and_preserves_false(self):
        with tempfile.TemporaryDirectory() as folder:
            client = platform_api.PlatformClient(folder)
            self.assertEqual(str(inspect.signature(client.run_data_value_step)), "(body)")
            value = client.run_data_value_step({"data_type": "boolean", "literal": False})
            self.assertIs(value["last_value"], False)
            self.assertEqual(client.call("datasets"), [])
            self.assertEqual(client.call("sdk.capabilities"), client.operations())
            self.assertIn("save_connection", dir(client))
            with self.assertRaises(platform_api.InvalidArguments):
                client.call("catalog", unexpected=True)
            for method in ("store", "_hydrate_table", "__class__", "store.dataset", "catalog.__call__"):
                with self.subTest(method=method), self.assertRaises(platform_api.UnknownOperation):
                    client.call(method)

    def test_supplemental_setup_state_has_a_narrow_boolean_contract(self):
        with tempfile.TemporaryDirectory() as folder:
            client = platform_api.PlatformClient(folder)
            self.assertEqual(client.setup_state(), {"setup_complete": False})
            self.assertEqual(client.setup_state(True), {"setup_complete": True})
            with self.assertRaises(ValueError):
                client.setup_state("false")

    def test_existing_local_client_retains_wrappers_and_gains_complete_dispatch(self):
        with tempfile.TemporaryDirectory() as folder:
            client = LocalClient(folder)
            self.assertIn("save_connection", client.operations()["service_operations"])
            self.assertEqual(client.call("datasets"), [])
            self.assertEqual(client.graphs(), client.call("research_graphs"))


class WireCodecTests(unittest.TestCase):
    def test_large_signed_integers_use_exact_decimal_tags(self):
        for value in (9007199254740993, -9007199254740993):
            with self.subTest(value=value):
                encoded = wire.encode_value(value)
                self.assertEqual(encoded, {wire.TYPE_KEY: "integer", "decimal": str(value)})
                self.assertEqual(wire.decode_value(wire.loads(wire.dumps(encoded))), value)
        self.assertEqual(wire.encode_value(9007199254740991), 9007199254740991)
        for decimal in ("+1", "01", "-0", "1.0", "1e5", "9" * 4097):
            with self.subTest(decimal=decimal), self.assertRaises(wire.ProtocolError):
                wire.decode_value({wire.TYPE_KEY: "integer", "decimal": decimal})

    def test_binary_tuple_and_tagged_user_dictionary_round_trip_losslessly(self):
        original = ({"name": "report\u2014\u6d4b\u8bd5.pdf", wire.TYPE_KEY: "literal user data"},
                    b"\x00\xff\r\nprivate file bytes", False, None)
        encoded = wire.encode_value(original)
        self.assertEqual(encoded[wire.TYPE_KEY], "tuple")
        self.assertEqual(encoded["items"][0][wire.TYPE_KEY], "dict")
        self.assertEqual(wire.decode_value(wire.loads(wire.dumps(encoded))), original)

    def test_bad_binary_hash_size_base64_and_duplicate_dictionary_keys_reject(self):
        encoded = wire.encode_value(b"abc")
        for change in ({"sha256": "0" * 64}, {"size": 4}, {"data": "????"}, {"encoding": "hex"}):
            with self.subTest(change=change), self.assertRaises(wire.ProtocolError):
                wire.decode_value({**encoded, **change})
        with self.assertRaises(wire.ProtocolError):
            wire.decode_value({wire.TYPE_KEY: "dict", "items": [["a", 1], ["a", 2]]})

    def test_nonfinite_duplicates_nesting_and_boolean_request_ids_reject(self):
        for raw in (b'{"x":1,"x":2}', b'{"x":NaN}'):
            with self.subTest(raw=raw), self.assertRaises(wire.ProtocolError):
                wire.loads(raw)
        with self.assertRaises(wire.ProtocolError):
            wire.decode_value(wire.loads(b'{"x":1e1000}'))
        value = 1
        for _ in range(wire.MAX_DEPTH + 1):
            value = [value]
        with self.assertRaises(wire.ProtocolError):
            wire.encode_value(value)
        for identifier in (True, None, -1, 9007199254740992, ""):
            with self.subTest(identifier=identifier), self.assertRaises(wire.ProtocolError):
                wire.request(request("catalog", identifier=identifier))


class HostTests(unittest.TestCase):
    def test_private_methods_bad_arguments_and_exception_details_are_not_exposed(self):
        with tempfile.TemporaryDirectory() as folder:
            service = Service(folder)
            self.assertEqual(sdk_host.handle(service, request("__dict__"))["error"]["code"], "unknown_operation")
            self.assertEqual(sdk_host.handle(service, request("catalog", unexpected="private-key"))["error"]["code"], "invalid_arguments")
            def noisy(self):
                print("secret-value-that-must-not-appear")
                print("secret-value-that-must-not-appear", file=sys.stderr)
                raise ValueError("secret-value-that-must-not-appear")
            destination = io.BytesIO()
            with patch.dict(platform_api._SERVICE, {"catalog": noisy}):
                sdk_host.serve(service, io.BytesIO(request("catalog") + b"\n"), destination)
            response = wire.loads(destination.getvalue())
            self.assertFalse(response["ok"])
            self.assertEqual(response["error"]["type"], "ValueError")
            self.assertNotIn(b"secret-value", destination.getvalue())

    def test_oversized_frame_is_drained_and_next_request_still_works(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(wire, "MAX_REQUEST_BYTES", 128):
            destination = io.BytesIO()
            frames = b"x" * 300 + b"\n" + request("datasets", identifier=2) + b"\n"
            sdk_host.serve(Service(folder), io.BytesIO(frames), destination)
            responses = [wire.loads(line) for line in destination.getvalue().splitlines()]
            self.assertEqual(responses[0]["error"]["code"], "request_too_large")
            self.assertEqual(responses[1]["id"], 2)
            self.assertEqual(responses[1]["result"], [])

    def test_real_subprocess_discovery_and_binary_research_file_round_trip(self):
        data = b"date,value\n2024-01-02,1\n2024-01-03,2\n"
        with tempfile.TemporaryDirectory() as folder:
            process = subprocess.Popen([sys.executable, "-m", "quantlab.sdk_host", "--home", folder],
                                       stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            try:
                def call(method, *args, identifier=1, **kwargs):
                    process.stdin.write(request(method, *args, identifier=identifier, **kwargs) + b"\n")
                    process.stdin.flush()
                    response = wire.loads(process.stdout.readline())
                    self.assertEqual(response["id"], identifier)
                    self.assertTrue(response["ok"], response)
                    return wire.decode_value(response["result"])
                manifest = call("sdk.capabilities")
                self.assertIn("import_research_file", manifest["service_operations"])
                imported = call("import_research_file", data, "observations.csv", identifier=2)
                identifier = imported["dataset"]["id"] if "dataset" in imported else imported["id"]
                info, retained = call("research_file", identifier, identifier=3)
                self.assertEqual(retained, data)
                self.assertEqual(info["sha256"], hashlib.sha256(data).hexdigest())
                self.assertIs(call("run_data_value_step", {"data_type": "boolean", "literal": False}, identifier=4)["value"], False)
                for serial, value in enumerate((9007199254740993, -9007199254740993), start=5):
                    result = call("run_data_value_step", {"data_type": "json", "literal": {"provider_id": value}}, identifier=serial)
                    self.assertEqual(result["value"]["provider_id"], value)
                process.stdin.close()
                self.assertEqual(process.wait(timeout=15), 0)
                self.assertEqual(process.stderr.read(), b"")
                self.assertEqual(process.stdout.read(), b"")
            finally:
                if process.poll() is None:
                    process.kill()
                    process.wait(timeout=15)
                for stream in (process.stdin, process.stdout, process.stderr):
                    stream.close()

    def test_real_subprocess_native_graph_workflow_and_actual_reproduction(self):
        from quantlab import native
        if not native.available():
            self.skipTest("Build the C++ core before the full native host integration test")
        graph = {"schema": research_graphs.SCHEMA, "name": "SDK protocol native integration fixture",
                 "hypothesis": "Synthetic contract fixture; no market finding.", "project_id": None,
                 "nodes": [
                     {"id": "returns", "operation": "data_value", "request": {"data_type": "series", "literal": [.01, -.02, .03, .01, -.01, .02]}},
                     {"id": "bootstrap", "operation": "stats", "request": {"op": "block_bootstrap", "series": None,
                      "params": {"method": "stationary", "statistic": "mean", "n_resamples": 127, "block_length": 2, "seed": 9}}},
                     {"id": "gate", "operation": "logic", "request": {"op": "scalar_compare", "a": None,
                      "params": {"operator": "gt", "scalar": 10}}},
                     {"id": "display", "operation": "display", "request": {"input": None, "chart_type": "histogram"}}
                 ], "edges": [
                     {"from": {"node": "returns", "port": "value"}, "to": {"node": "bootstrap", "port": "series"}},
                     {"from": {"node": "bootstrap", "port": "estimate"}, "to": {"node": "gate", "port": "a"}},
                     {"from": {"node": "bootstrap", "port": "replicates"}, "to": {"node": "display", "port": "input"}}
                 ], "layout": {"nodes": {}, "viewport": {"x": 0, "y": 0, "zoom": 1}}}
        with tempfile.TemporaryDirectory() as folder:
            process = subprocess.Popen([sys.executable, "-m", "quantlab.sdk_host", "--home", folder],
                                       stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            try:
                serial = 0
                def call(method, *args):
                    nonlocal serial
                    serial += 1
                    process.stdin.write(request(method, *args, identifier=serial) + b"\n")
                    process.stdin.flush()
                    response = wire.loads(process.stdout.readline())
                    self.assertEqual(response["id"], serial)
                    self.assertTrue(response["ok"], response)
                    return wire.decode_value(response["result"])
                saved = call("research_graphs", graph)
                run = call("graph_run", {"graph_id": saved["receipt"]["graph_id"]})
                self.assertEqual(run["status"], "completed")
                output = call("workflow_step_output", run["workflow_id"], "gate")["payload"]
                self.assertIs(output["last_value"], False)
                replay = call("reproduce_pipeline", run["workflow_id"])
                self.assertTrue(replay["matches"])
                bootstrap = next(item for item in replay["steps"] if item["step_id"] == "bootstrap")
                self.assertEqual(bootstrap["reproduction"]["comparison"], "Actual native rerun over the frozen request and seed")
                process.stdin.close()
                self.assertEqual(process.wait(timeout=15), 0)
                self.assertEqual(process.stderr.read(), b"")
            finally:
                if process.poll() is None:
                    process.kill()
                    process.wait(timeout=15)
                for stream in (process.stdin, process.stdout, process.stderr):
                    stream.close()


if __name__ == "__main__":
    unittest.main()
