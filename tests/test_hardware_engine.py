"""Tests for the C++20 + OpenMP + DirectCompute hardware runtime and accelerators."""
import tempfile
import unittest
from pathlib import Path

from quantlab import compute_config, native


class HardwareEngineTests(unittest.TestCase):
    def test_hardware_info_and_compute_config(self):
        info = native.run("hardware_info", {})
        self.assertIn("logical_cores", info)
        self.assertGreaterEqual(info["logical_cores"], 1)
        self.assertTrue(info["openmp_enabled"])
        self.assertIn("gpus", info)
        self.assertIsInstance(info["gpus"], list)

        with tempfile.TemporaryDirectory(prefix="ql-compute-") as tmp:
            home = Path(tmp)
            cfg = compute_config.load_config(home)
            self.assertGreaterEqual(cfg["cpu_threads"], 1)
            self.assertGreaterEqual(cfg["max_memory_mb"], 512)
            saved = compute_config.save_config(home, {"cpu_threads": 2, "gpu_mode": "cpu_only", "max_memory_mb": 2048})
            self.assertEqual(saved["cpu_threads"], 2)
            self.assertEqual(saved["gpu_mode"], "cpu_only")
            self.assertEqual(saved["max_memory_mb"], 2048)
            env = compute_config.engine_env(home)
            self.assertEqual(env["QUANTLAB_MAX_THREADS"], "2")
            self.assertEqual(env["QUANTLAB_GPU_ENABLED"], "0")

    def test_gpu_and_cpu_benchmark_matches_analytic_black_scholes(self):
        result = native.run("gpu_benchmark", {"paths": 200000})
        self.assertGreater(result["cpu_openmp_ms"], 0.0)
        self.assertAlmostEqual(result["cpu_price"], result["analytic_bs_price"], delta=0.25)
        if result.get("gpu_used"):
            self.assertGreater(result["gpu_directcompute_ms"], 0.0)
            self.assertAlmostEqual(result["gpu_price"], result["analytic_bs_price"], delta=0.25)

    def test_text_polarity_batch_openmp_scoring(self):
        docs = [
            "Strong surge and record rally with robust growth and upgrade",
            "Severe slump, crash, default crisis and sharp downturn warning",
            "Neutral quarterly filing without directional cues",
        ]
        result = native.run("text_polarity_batch", {
            "documents": docs,
            "positive_terms": ["surge", "rally", "robust", "growth", "upgrade"],
            "negative_terms": ["slump", "crash", "default", "crisis", "downturn"],
        })
        self.assertEqual(result["document_count"], 3)
        self.assertGreater(result["documents"][0]["net_polarity"], 0.8)
        self.assertLess(result["documents"][1]["net_polarity"], -0.8)
        self.assertEqual(result["documents"][2]["net_polarity"], 0.0)
        self.assertEqual(result["documents"][0]["positive_hits"], 5)
        self.assertEqual(result["documents"][1]["negative_hits"], 5)

    def test_raster_ndvi_accelerator(self):
        red = [0.1, 0.2, 0.0, 0.3, 0.15]
        nir = [0.5, 0.4, 0.0, 0.9, 0.45]
        valid_mask = [1.0, 1.0, 1.0, 0.0, 1.0]
        result = native.run("raster_ndvi", {
            "red": red,
            "nir": nir,
            "valid_mask": valid_mask,
        })
        self.assertEqual(result["pixel_count"], 5)
        self.assertEqual(result["valid_pixels"], 3)
        self.assertEqual(result["masked_pixels"], 2)
        expected = [(0.5 - 0.1) / 0.6, (0.4 - 0.2) / 0.6, (0.45 - 0.15) / 0.6]
        self.assertAlmostEqual(result["mean"], sum(expected) / 3.0, places=6)

    def test_table_transform_rolling_zscore_and_signal_rule(self):
        values = [100.0, 102.0, 101.0, 105.0, 110.0, 115.0, 125.0]
        result = native.run("table_transform", {
            "values": values,
            "operation": "rolling_zscore",
            "window": 4,
        })
        self.assertEqual(len(result["values"]), len(values))
        self.assertIsNone(result["values"][0])
        self.assertGreater(result["values"][-1], 1.0)

        sig_pos = native.run("evaluate_signal_rule", {
            "value": 0.55,
            "positive_threshold": 0.35,
            "negative_threshold": -0.35,
            "evidence_count": 4,
            "min_evidence": 3,
        })
        self.assertTrue(sig_pos["triggered"])
        self.assertEqual(sig_pos["signal"], "positive")

        sig_insuff = native.run("evaluate_signal_rule", {
            "value": 0.9,
            "positive_threshold": 0.35,
            "negative_threshold": -0.35,
            "evidence_count": 2,
            "min_evidence": 5,
        })
        self.assertFalse(sig_insuff["triggered"])
        self.assertEqual(sig_insuff["signal"], "neutral")

        sig_neg = native.run("evaluate_signal_rule", {
            "value": -0.52,
            "positive_threshold": 0.35,
            "negative_threshold": -0.35,
            "evidence_count": 4,
            "min_evidence": 3,
        })
        self.assertTrue(sig_neg["triggered"])
        self.assertEqual(sig_neg["signal"], "negative")


if __name__ == "__main__":
    unittest.main()
