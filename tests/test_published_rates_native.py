"""Complete native published grids, rebasing identities and strict contracts."""
import math
import unittest

from quantlab import native


def flat(rate=.03, count=1201, step=.01):
    times = [step * i for i in range(1, count + 1)]
    return {"times": times, "discount_factors": [math.exp(-rate * t) for t in times]}


@unittest.skipUnless(native.available(), "Build the C++ engine")
class PublishedRatesNativeTests(unittest.TestCase):
    def run_curve(self, curve=None, **params):
        return native.run("published_rates_curve", {"curve": flat() if curve is None else curve, **params})

    def test_dense_grid_above_500_retains_every_observed_node_and_queries(self):
        source = flat(count=1501)
        result = self.run_curve(source, query_times=[0, .005, .12345, 5.55555, 15.01])
        self.assertEqual(result["source_node_count"], 1501)
        self.assertEqual(result["retained_discount_nodes"], 1501)
        self.assertEqual(result["discount_curve"]["times"], source["times"])
        self.assertEqual(result["discount_curve"]["discount_factors"], source["discount_factors"])
        for row in result["queries"]:
            self.assertAlmostEqual(row["discount_factor"], math.exp(-.03 * row["time"]), places=13)
            if row["time"]:
                self.assertAlmostEqual(row["continuous_zero_rate"], .03, places=12)
            else:
                self.assertIsNone(row["continuous_zero_rate"])
        self.assertTrue(result["accepted"])
        self.assertIn("not independent market-par", result["acceptance_scope"])

    def test_between_node_roll_preserves_all_later_nonflat_source_nodes(self):
        source = {"times": [.1 * i for i in range(1, 1002)]}
        source["discount_factors"] = [math.exp(-(.012 + .0002*t + .001*math.sin(t))*t) for t in source["times"]]
        anchor = .15
        base = math.sqrt(source["discount_factors"][0] * source["discount_factors"][1])
        result = self.run_curve(source, roll_time=anchor, query_times=[0, .05])
        self.assertEqual(result["source_node_count"], 1001)
        self.assertEqual(result["retained_discount_nodes"], 1000)
        self.assertAlmostEqual(result["roll_anchor_discount_factor"], base, places=14)
        output = result["discount_curve"]
        for t, df, old_t, old_df in zip(output["times"], output["discount_factors"], source["times"][1:], source["discount_factors"][1:]):
            self.assertEqual(t, old_t-anchor)
            self.assertAlmostEqual(df, old_df/base, places=14)
        self.assertEqual(result["queries"][0]["discount_factor"], 1)
        self.assertAlmostEqual(result["queries"][1]["discount_factor"], source["discount_factors"][1]/base, places=13)

    def test_continuous_zero_input_keeps_negative_and_zero_rates(self):
        source = {"times": [.25, .5, 1], "zero_rates": [-.01, 0, .035]}
        result = self.run_curve(source)
        for t, rate, df in zip(source["times"], source["zero_rates"], result["discount_curve"]["discount_factors"]):
            self.assertAlmostEqual(df, math.exp(-rate*t), places=14)
        self.assertGreater(result["discount_curve"]["discount_factors"][0], 1)
        self.assertEqual(result["discount_curve"]["discount_factors"][1], 1)

    def test_distinct_dense_projection_grid_and_discount_alias_roll_independently(self):
        discount = flat(.025, count=701)
        projection = flat(.047, count=901)
        result = self.run_curve(discount, projection_curves={"CHF-TERM-3M": projection}, projection_indices=["CHF-SARON"], roll_time=.135)
        self.assertEqual(result["projection_curves"]["CHF-SARON"], result["discount_curve"])
        output = result["projection_curves"]["CHF-TERM-3M"]
        self.assertEqual(len(output["times"]), 888)
        for t, df in zip(output["times"], output["discount_factors"]):
            self.assertAlmostEqual(df, math.exp(-.047*t), places=13)
        self.assertNotEqual(output, result["discount_curve"])

    def test_boundary_roll_and_terminal_extrapolation_are_explicit(self):
        source = flat(.04, count=3, step=1)
        for anchor in (-.01, 3, 4):
            with self.subTest(anchor=anchor), self.assertRaises(ValueError):
                self.run_curve(source, roll_time=anchor)
        for query in (-.01, 4, 201):
            with self.subTest(query=query), self.assertRaises(ValueError):
                self.run_curve(source, query_times=[query])
        source["extrapolate"] = True
        result = self.run_curve(source, roll_time=.5, query_times=[5])
        self.assertAlmostEqual(result["queries"][0]["discount_factor"], math.exp(-.04*5), places=13)
        with self.assertRaises(ValueError):
            self.run_curve(source, roll_time=3)

    def test_invalid_node_shapes_values_and_ambiguous_zero_contract_reject(self):
        cases = [
            {},
            {"times": [], "discount_factors": []},
            {"times": [0, 1], "discount_factors": [1, .9]},
            {"times": [-1, 1], "discount_factors": [1, .9]},
            {"times": [1, 1], "discount_factors": [.95, .9]},
            {"times": [2, 1], "discount_factors": [.95, .9]},
            {"times": [201], "discount_factors": [.9]},
            {"times": [1, 2], "discount_factors": [.9]},
            {"times": [1], "discount_factors": [0]},
            {"times": [1], "discount_factors": [-.9]},
            {"times": [1], "discount_factors": [True]},
            {"times": [True], "discount_factors": [.9]},
            {"times": [1], "zero_rates": [10.01]},
            {"times": [1], "discount_factors": [.9], "zero_rates": [.03]},
            {"times": [1]},
            {"times": [1], "discount_factors": [.9], "guessed_unit": "percent"},
        ]
        for source in cases:
            with self.subTest(source=source), self.assertRaises(ValueError):
                self.run_curve(source)
        for value in (float("nan"), float("inf")):
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.run_curve({"times": [1], "zero_rates": [value]})

    def test_projection_identity_limits_overlap_and_short_coverage_reject(self):
        cases = [
            {"projection_indices": ["CHF-SARON", "CHF-SARON"]},
            {"projection_indices": [""]},
            {"projection_indices": ["X"*129]},
            {"projection_indices": ["I"+str(i) for i in range(33)]},
            {"projection_curves": {"": flat(count=2)}},
            {"projection_curves": {"CHF-SARON": flat(count=2)}, "projection_indices": ["CHF-SARON"]},
            {"projection_curves": {"I"+str(i): flat(count=2) for i in range(33)}},
            {"projection_curves": {"CHF-TERM-3M": flat(count=2)}, "roll_time": .02},
            {"projection_curves": []},
            {"projection_indices": "CHF-SARON"},
        ]
        for params in cases:
            with self.subTest(params=params), self.assertRaises(ValueError):
                self.run_curve(flat(count=3), **params)


if __name__ == "__main__":
    unittest.main()
