"""Independent small-sample oracles and invariants for native strategy tests."""
from collections import Counter
import itertools
import math
import statistics
import unittest

from quantlab import native


def compute(operation, **parameters):
    return native.run("stats_compute", {"operation": operation, **parameters})


class ResamplingReferenceTests(unittest.TestCase):
    def assertValues(self, actual, expected, places=11):
        self.assertEqual(len(actual), len(expected))
        for left, right in zip(sorted(actual), sorted(expected)):
            self.assertAlmostEqual(left, right, places=places)

    def test_exact_independent_partitions_match_hand_enumeration(self):
        x, y = [1., 2.], [3., 4.]
        combined = x + y
        oracle = []
        for indices in itertools.combinations(range(4), 2):
            group = set(indices)
            oracle.append(statistics.mean(combined[i] for i in group)
                          - statistics.mean(combined[i] for i in range(4) if i not in group))
        for alternative, expected in (("less", 1 / 6), ("greater", 1.), ("two_sided", 1 / 3)):
            result = compute("permutation_test", x=x, y=y, design="independent", statistic="mean_difference",
                             mode="exact", alternative=alternative)
            self.assertAlmostEqual(result["estimate"], -2.)
            self.assertAlmostEqual(result["p_value"], expected)
            self.assertValues(result["replicates"], oracle)

    def test_exact_paired_sign_flips_match_all_eight_assignments(self):
        x = [1., 2., 3.]
        oracle = [statistics.mean(a * b for a, b in zip(x, signs))
                  for signs in itertools.product((-1, 1), repeat=3)]
        for alternative, expected in (("greater", 1 / 8), ("two_sided", 1 / 4)):
            result = compute("permutation_test", x=x, y=[0., 0., 0.], design="paired", statistic="mean_difference",
                             mode="exact", alternative=alternative)
            self.assertValues(result["replicates"], oracle)
            self.assertAlmostEqual(result["p_value"], expected)

    def test_permutation_tail_probabilities_are_invariant_to_small_measurement_units(self):
        for scale in (1., 1e-16, 1e-200):
            result = compute("permutation_test", x=[scale, 2 * scale], y=[3 * scale, 4 * scale],
                             design="independent", statistic="mean_difference", mode="exact", alternative="two_sided")
            self.assertAlmostEqual(result["p_value"], 1 / 3)

    def test_circular_correlation_uses_absolute_tail_not_twice_one_sided_tail(self):
        result = compute("permutation_test", x=[1., 2., 3., 4.], y=[1., 2., 3., 4.], design="circular",
                         statistic="correlation", mode="exact", alternative="two_sided")
        self.assertValues(result["replicates"], [1., -.2, -.6, -.2])
        self.assertAlmostEqual(result["p_value"], .25)

    def test_exact_association_and_circular_signal_product_have_different_null_spaces(self):
        x = [1., 2., 3., 4.]
        y = [0., 1., 0., -1.]
        for design, permutations in (("association", list(itertools.permutations(y))),
                                     ("circular", [y[i:] + y[:i] for i in range(4)])):
            oracle = [sum(a * b for a, b in zip(x, values)) / len(x) for values in permutations]
            result = compute("permutation_test", x=x, y=y, design=design, statistic="mean_product",
                             mode="exact", alternative="less")
            self.assertValues(result["replicates"], oracle)
            self.assertAlmostEqual(result["p_value"], sum(v <= -.5 + 1e-13 for v in oracle) / len(oracle))

    def test_randomized_pvalue_has_plus_one_and_repeats_with_same_seed(self):
        parameters = dict(x=[1., 2., 3., 4., 5.], y=[0.] * 5, design="paired", statistic="mean_difference",
                          mode="monte_carlo", alternative="greater", n_resamples=199, seed=819)
        result = compute("permutation_test", **parameters)
        repeat = compute("permutation_test", **parameters)
        self.assertEqual(result, repeat)
        extreme = sum(v >= result["estimate"] - 1e-12 for v in result["replicates"])
        self.assertEqual(result["extreme_count"], extreme)
        self.assertAlmostEqual(result["p_value"], (extreme + 1) / 200)
        self.assertGreaterEqual(result["p_value"], 1 / 200)

    def test_signal_products_preserve_representable_values_with_different_scales(self):
        result = compute("permutation_test", x=[1e-300, 0.], y=[1e200, 1e300],
                         design="association", statistic="mean_product", mode="exact", alternative="less")
        self.assertTrue(math.isclose(result["estimate"], 5e-101, rel_tol=1e-12))
        self.assertAlmostEqual(result["p_value"], .5)
        with self.assertRaises(ValueError):
            compute("permutation_test", x=[1e-200, 2e-200], y=[1e-200, 2e-200],
                    design="association", statistic="mean_product", mode="exact")

    def test_full_block_preserves_mean_median_and_sample_standard_deviation(self):
        x = [1., 3., 9., 13.]
        for method in ("moving", "circular"):
            for statistic, expected in (("mean", statistics.mean(x)), ("median", statistics.median(x)),
                                        ("std", statistics.stdev(x))):
                result = compute("block_bootstrap", x=x, method=method, statistic=statistic, block_length=len(x),
                                 confidence=.95, n_resamples=199, seed=77)
                self.assertAlmostEqual(result["estimate"], expected)
                self.assertAlmostEqual(result["ci_lower"], expected)
                self.assertAlmostEqual(result["ci_upper"], expected)
                self.assertTrue(all(abs(v - expected) < 1e-11 for v in result["replicates"]))

    def test_moving_blocks_do_not_wrap_or_draw_short_tail_blocks_from_the_end(self):
        result = compute("block_bootstrap", x=[1., 2., 100.], method="moving", statistic="mean", block_length=2,
                         n_resamples=999, seed=17)
        possible = {round(v / 3, 10) for v in (4, 5, 103, 104)}
        self.assertEqual({round(v, 10) for v in result["replicates"]}, possible)

    def test_stationary_unit_blocks_have_the_independent_bootstrap_distribution(self):
        result = compute("block_bootstrap", x=[0., 1., 2.], method="stationary", statistic="mean", block_length=1,
                         n_resamples=9999, seed=590)
        observed = Counter(round(v * 3) for v in result["replicates"])
        expected = Counter(sum(values) for values in itertools.product((0, 1, 2), repeat=3))
        for key, count in expected.items():
            self.assertLess(abs(observed[key] / 9999 - count / 27), .018)

    def test_paired_bootstrap_keeps_identical_strategy_and_benchmark_identical(self):
        x = [.02, -.01, .03, -.02, .005, .01, -.015, .025]
        for method in ("moving", "circular", "stationary"):
            result = compute("strategy_compare", x=x, y=x, method=method, block_length=2,
                             n_resamples=199, seed=42, confidence=.95, alternative="greater")
            self.assertEqual(result["estimate"], 0.)
            self.assertEqual(result["ci_lower"], 0.)
            self.assertEqual(result["ci_upper"], 0.)
            self.assertEqual(result["p_value"], 1.)
            self.assertFalse(result["reject_null"])

    def test_degenerate_nonzero_active_returns_do_not_claim_bootstrap_certainty(self):
        result = compute("strategy_compare", x=[.01] * 8, y=[0.] * 8, method="circular", block_length=2,
                         n_resamples=199, seed=42, confidence=.95)
        self.assertAlmostEqual(result["estimate"], .01)
        self.assertFalse(result["inference_available"])
        self.assertIsNone(result["p_value"])

    def test_path_risk_includes_initial_peak_and_intermediate_ruin_barrier(self):
        result = compute("monte_carlo_paths", x=[.1, -.2, .25], method="moving", block_length=3,
                         horizon=3, n_paths=199, initial_wealth=100., drawdown_threshold=.15,
                         ruin_threshold=.9, confidence=.95, seed=42)
        self.assertTrue(all(abs(v - 110.) < 1e-10 for v in result["terminal_wealths"]))
        self.assertTrue(all(abs(v - .2) < 1e-12 for v in result["drawdowns"]))
        self.assertAlmostEqual(result["drawdown_probability"], 1.)
        self.assertAlmostEqual(result["ruin_probability"], 1.)
        self.assertAlmostEqual(result["estimate"], 110.)

    def test_total_loss_remains_zero_wealth_without_nonfinite_results(self):
        result = compute("monte_carlo_paths", x=[-1., 0., 0.], method="moving", block_length=3,
                         horizon=3, n_paths=199, initial_wealth=100., drawdown_threshold=.5, ruin_threshold=0., seed=42)
        self.assertEqual(set(result["terminal_wealths"]), {0.})
        self.assertEqual(set(result["drawdowns"]), {1.})
        self.assertEqual(result["ruin_probability"], 1.)

    def test_bad_values_and_work_budgets_fail_before_large_allocations(self):
        invalid = [
            ("block_bootstrap", dict(x=[1., 2., 3.], confidence=1.1)),
            ("block_bootstrap", dict(x=[1., 2., 3.], block_length=4)),
            ("block_bootstrap", dict(x=[1., 2., 3.], statistic="unsupported")),
            ("block_bootstrap", dict(x=[1., 2., 3.], n_resamples=True)),
            ("monte_carlo_paths", dict(x=[-.1, -1.01, .2])),
            ("monte_carlo_paths", dict(x=[.1, -.2, .1], horizon=200000, n_paths=20000)),
            ("permutation_test", dict(x=[1., 2., 3.], y=[1., 2.], design="paired")),
            ("permutation_test", dict(x=[1.] * 20, y=[0.] * 20, design="paired", mode="exact")),
            ("permutation_test", dict(x=[1., 2.], y=[3., 4.], design="independent", statistic="sharpe")),
        ]
        for operation, parameters in invalid:
            with self.subTest(operation=operation, parameters=list(parameters)), self.assertRaises(ValueError):
                compute(operation, **parameters)

    def test_legacy_iid_bootstrap_retains_valid_mean_results_and_rejects_bad_confidence(self):
        result = compute("bootstrap", x=[2., 2., 2., 2.], statistic="mean", n_boot=199, confidence=.95, seed=42)
        self.assertEqual(result["estimate"], 2.)
        self.assertEqual(result["ci_lower"], 2.)
        self.assertEqual(result["ci_upper"], 2.)
        with self.assertRaises(ValueError):
            compute("bootstrap", x=[1., 2., 3.], confidence=3.)


if __name__ == "__main__":
    unittest.main()
