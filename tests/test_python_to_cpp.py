"""Tests for automatic Python -> C++20 transpilation, MSVC native compilation, caching & fallback."""
import math
import tempfile
import unittest
from pathlib import Path

from quantlab import custom_nodes, python_to_cpp
from quantlab.service import Service


ZSCORE_NODE = '''import math

def rolling_energy(values: list[float], scale: float = 1.0) -> tuple[float, float]:
    """Compute mean and root-mean-square energy scaled by factor."""
    n = len(values)
    if n == 0:
        return 0.0, 0.0
    total = 0.0
    sq = 0.0
    for x in values:
        total += x
        sq += x * x
    mean_v = total / n
    rms = math.sqrt(sq / n) * scale
    return mean_v, rms
'''

HEAVY_LOOP_NODE = '''import math

def heavy_signal(n: int, alpha: float = 0.01) -> float:
    acc = 0.0
    for i in range(1, n + 1):
        acc += math.sin(i * alpha) * math.exp(-0.00001 * i)
    return acc
'''

DYNAMIC_FALLBACK_NODE = '''def dynamic_dict(a: float) -> dict:
    return {"value": a * 2.0, "label": "dynamic"}
'''


class PythonToCppTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="ql-py2cpp-")
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.service = Service(self.home)

    def test_compiler_status_detects_msvc(self):
        status = python_to_cpp.compiler_status()
        self.assertIn("msvc_cpp20_available", status)
        self.assertIn("cython_available", status)
        self.assertIn("default_tier", status)

    def test_transpile_compile_cache_and_parity(self):
        found, errors = custom_nodes.discover("energy.py", ZSCORE_NODE)
        self.assertFalse(errors)
        defn = found[0]

        cpp_src = python_to_cpp.transpile_python_to_cpp(defn)
        self.assertIn("double", cpp_src)
        self.assertIn("std::sqrt", cpp_src)
        self.assertIn("rolling_energy", cpp_src)

        vals = [1.5, -2.0, 3.25, 4.75, -0.5, 6.0]
        res1 = custom_nodes.execute_compiled(self.service, {
            "definition": defn,
            "inputs": {"values": vals, "scale": 2.5},
        })
        expected_mean = sum(vals) / len(vals)
        expected_rms = math.sqrt(sum(x * x for x in vals) / len(vals)) * 2.5
        self.assertAlmostEqual(res1["outputs"]["result_1"], expected_mean, places=9)
        self.assertAlmostEqual(res1["outputs"]["result_2"], expected_rms, places=9)

        if python_to_cpp.find_msvc_env() is not None:
            self.assertEqual(res1["execution_tier"], "python_transpiled_cpp20")
            self.assertFalse(res1["cached"])
            self.assertGreater(res1["compile_ms"], 0.0)
            # Second invocation must hit the compiled binary cache in <UserData>/cache/compiled_nodes
            res2 = custom_nodes.execute_compiled(self.service, {
                "definition": defn,
                "inputs": {"values": vals, "scale": 2.5},
            })
            self.assertEqual(res2["execution_tier"], "python_transpiled_cpp20")
            self.assertTrue(res2["cached"])
            self.assertEqual(res2["compile_ms"], 0.0)
            self.assertAlmostEqual(res2["outputs"]["result_1"], expected_mean, places=9)

    def test_heavy_numeric_loop_matches_python_in_native_cpp20(self):
        found, errors = custom_nodes.discover("heavy.py", HEAVY_LOOP_NODE)
        self.assertFalse(errors)
        defn = found[0]
        res = custom_nodes.execute_compiled(self.service, {
            "definition": defn,
            "inputs": {"n": 200000, "alpha": 0.013},
        })
        py_expected = sum(math.sin(i * 0.013) * math.exp(-0.00001 * i) for i in range(1, 200001))
        self.assertAlmostEqual(res["outputs"]["result"], py_expected, places=6)
        if python_to_cpp.find_msvc_env() is not None:
            self.assertEqual(res["execution_tier"], "python_transpiled_cpp20")

    def test_dynamic_python_falls_back_cleanly(self):
        found, errors = custom_nodes.discover("dyn.py", DYNAMIC_FALLBACK_NODE)
        self.assertFalse(errors)
        defn = found[0]
        res = custom_nodes.execute_compiled(self.service, {
            "definition": defn,
            "inputs": {"a": 4.5},
        })
        self.assertEqual(res["execution_tier"], "python_interpreted")
        self.assertEqual(res["outputs"]["result"], {"value": 9.0, "label": "dynamic"})


if __name__ == "__main__":
    unittest.main()
