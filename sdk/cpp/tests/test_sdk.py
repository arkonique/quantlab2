"""Exercise the shipped C ABI, native parity and the real local platform host."""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import ctypes
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[3]
SDK_BIN = ROOT / "build/sdk-cpp/install/bin"
CORE = ROOT / "build/quantlab-core.exe"


class Buffer(ctypes.Structure):
    _fields_ = [("data", ctypes.c_void_p), ("size", ctypes.c_size_t)]


class Options(ctypes.Structure):
    _fields_ = [("struct_size", ctypes.c_uint32), ("timeout_ms", ctypes.c_uint32),
                ("python_executable", ctypes.c_char_p), ("home", ctypes.c_char_p)]


class SDKTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dll_directory = os.add_dll_directory(str(SDK_BIN))
        cls.dll = ctypes.CDLL(str(SDK_BIN / "quantlab2.dll"))
        cls.dll.ql2_abi_version.restype = ctypes.c_uint32
        cls.dll.ql2_version.restype = ctypes.c_char_p
        cls.dll.ql2_evaluate_json.argtypes = [ctypes.c_char_p, ctypes.c_size_t, ctypes.POINTER(Buffer)]
        cls.dll.ql2_evaluate_json.restype = ctypes.c_int
        cls.dll.ql2_buffer_free.argtypes = [ctypes.POINTER(Buffer)]
        cls.dll.ql2_platform_open.argtypes = [ctypes.POINTER(Options), ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(Buffer)]
        cls.dll.ql2_platform_open.restype = ctypes.c_int
        cls.dll.ql2_platform_call.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_char_p, ctypes.c_char_p, ctypes.POINTER(Buffer)]
        cls.dll.ql2_platform_call.restype = ctypes.c_int
        cls.dll.ql2_platform_close.argtypes = [ctypes.c_void_p]

    def read(self, buffer):
        try:
            return json.loads(ctypes.string_at(buffer.data, buffer.size)) if buffer.data else None
        finally:
            self.dll.ql2_buffer_free(ctypes.byref(buffer))
            self.assertIsNone(buffer.data)
            self.assertEqual(buffer.size, 0)

    def native(self, request):
        data = json.dumps(request).encode()
        output = Buffer()
        status = self.dll.ql2_evaluate_json(data, len(data), ctypes.byref(output))
        return status, self.read(output)

    def test_abi_version_and_owned_buffers(self):
        self.assertEqual(self.dll.ql2_abi_version(), 1)
        self.assertEqual(self.dll.ql2_version(), b"2.12.0")
        output = Buffer()
        self.dll.ql2_buffer_free(ctypes.byref(output))
        self.dll.ql2_buffer_free(ctypes.byref(output))
        status = self.dll.ql2_evaluate_json(b"{", 1, ctypes.byref(output))
        self.assertEqual(status, 1)
        self.assertIn("error", self.read(output))

    def test_native_parity_including_new_inference_and_existing_logic(self):
        requests = [
            {"method": "version", "params": {}},
            {"method": "pricing", "params": {"spot": 100, "strike": 100, "maturity": 1, "rate": .05, "volatility": .2}},
            {"method": "risk", "params": {"returns": [.1, -.2, .25]}},
            {"method": "logic_compute", "params": {"operation": "arithmetic", "operator": "sub", "a": [1, 2], "b": [3, 4]}},
            {"method": "stats_compute", "params": {"operation": "permutation_test", "design": "independent", "mode": "exact", "x": [1, 2], "y": [3, 4]}},
            {"method": "stats_compute", "params": {"operation": "block_bootstrap", "x": [.1, -.2, .25], "n_resamples": 199, "seed": 42}},
            {"method": "stats_compute", "params": {"operation": "monte_carlo_paths", "method": "moving", "block_length": 3, "horizon": 3, "n_paths": 199, "initial_wealth": 100, "drawdown_threshold": .15, "ruin_threshold": .9, "x": [.1, -.2, .25]}},
        ]
        for request in requests:
            with self.subTest(method=request["method"], operation=request["params"].get("operation")):
                status, actual = self.native(request)
                self.assertEqual(status, 0, actual)
                completed = subprocess.run([str(CORE)], input=json.dumps(request), text=True, capture_output=True, check=True)
                self.assertEqual(actual, json.loads(completed.stdout))

    def test_negative_findings_are_successful_native_results(self):
        status, result = self.native({"method": "stats_compute", "params": {"operation": "strategy_compare", "x": [.01, .02, -.01], "y": [.01, .02, -.01], "n_resamples": 199}})
        self.assertEqual(status, 0)
        self.assertFalse(result["reject_null"])
        self.assertEqual(result["p_value"], 1)

    def test_native_calls_from_multiple_threads_remain_consistent(self):
        request = {"method": "pricing", "params": {}}
        with ThreadPoolExecutor(max_workers=4) as executor:
            outputs = list(executor.map(lambda _: self.native(request), range(12)))
        self.assertTrue(all(result == outputs[0] for result in outputs))

    def test_real_full_platform_discovery_false_result_and_remote_error(self):
        test_home = ROOT / "build/sdk-cpp/qa-user-home"
        options = Options(ctypes.sizeof(Options), 120000, str(Path(sys.executable)).encode(), str(test_home).encode())
        client, output = ctypes.c_void_p(), Buffer()
        status = self.dll.ql2_platform_open(ctypes.byref(options), ctypes.byref(client), ctypes.byref(output))
        error = self.read(output)
        self.assertEqual(status, 0, error)
        try:
            status = self.dll.ql2_platform_call(client, b"sdk.capabilities", b"[]", b"{}", ctypes.byref(output))
            capabilities = self.read(output)
            self.assertEqual(status, 0)
            self.assertIn("catalog", capabilities["service_operations"])
            self.assertIn("run_stats_step", capabilities["service_operations"])
            self.assertEqual(capabilities["protocol"], "quantlab2.sdk.v1")
            status = self.dll.ql2_platform_call(client, b"catalog", b"[]", b"{}", ctypes.byref(output))
            self.assertEqual(status, 0)
            self.assertTrue(self.read(output))
            body = [{"op": "constant", "params": {"data_type": "boolean", "value": False}}]
            status = self.dll.ql2_platform_call(client, b"run_logic_step", json.dumps(body).encode(), b"{}", ctypes.byref(output))
            result = self.read(output)
            self.assertEqual(status, 0, result)
            self.assertIs(result["value"], False)
            status = self.dll.ql2_platform_call(client, b"_private", b"[]", b"{}", ctypes.byref(output))
            self.assertEqual(status, 5)
            self.assertEqual(self.read(output)["code"], "unknown_operation")
            # A native double JSON parser must not round platform issue IDs.
            # Whitespace is deliberate: frames must still remain one JSON line.
            records = [[{"event_time": "2024-01-02", "symbol": "SDK_FIXTURE",
                         "close": 1, "issue_id": 9007199254740993,
                         "negative_id": -9007199254740993}]]
            status = self.dll.ql2_platform_call(client, b"import_records", json.dumps(records, indent=2).encode(), b"{}", ctypes.byref(output))
            imported = self.read(output)
            self.assertEqual(status, 0, imported)
            status = self.dll.ql2_platform_call(client, b"dataset", json.dumps([imported["id"]]).encode(), b"{}", ctypes.byref(output))
            dataset = self.read(output)
            self.assertEqual(status, 0, dataset)
            self.assertEqual(dataset["records"][0]["issue_id"], {"$ql2_type": "integer", "decimal": "9007199254740993"})
            self.assertEqual(dataset["records"][0]["negative_id"], {"$ql2_type": "integer", "decimal": "-9007199254740993"})
        finally:
            self.dll.ql2_platform_close(client)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--sdk-bin", type=Path, default=SDK_BIN)
    parser.add_argument("--core", type=Path, default=CORE)
    args, remaining = parser.parse_known_args()
    SDK_BIN, CORE = args.sdk_bin.resolve(), args.core.resolve()
    unittest.main(argv=[sys.argv[0], *remaining])
