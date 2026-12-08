"""Independent inference references and research/execution invariants."""
import math
import statistics
import unittest

from quantlab import native


@unittest.skipUnless(native.available(), "Build C++ engine first")
class ResearchModelsTests(unittest.TestCase):
    def test_adjusted_p_values_known_examples(self):
        p = [.01, .04, .03, .002]
        bh = native.run("multiple_testing", {"p_values": p, "method": "bh"})
        holm = native.run("multiple_testing", {"p_values": p, "method": "holm"})
        by = native.run("multiple_testing", {"p_values": p, "method": "by"})
        for actual, expected in zip(bh["adjusted_p_values"], [.02, .04, .04, .008]):
            self.assertAlmostEqual(actual, expected)
        for actual, expected in zip(holm["adjusted_p_values"], [.03, .06, .06, .008]):
            self.assertAlmostEqual(actual, expected)
        harmonic = sum(1/i for i in range(1, 5))
        for actual, adjusted in zip(by["adjusted_p_values"], bh["adjusted_p_values"]):
            self.assertAlmostEqual(actual, adjusted*harmonic)
        self.assertEqual(holm["rejected"], [True, False, False, True])

    def test_purged_forward_splits_do_not_share_label_information(self):
        ends = [i+2 for i in range(10)]
        result = native.run("purged_cv", {"label_end": ends, "n_splits": 2})
        self.assertFalse(result["folds"][0]["usable"])
        self.assertEqual(result["folds"][1]["train"], [0, 1, 2])
        for fold in result["folds"]:
            for train in fold["train"]:
                for test in fold["test"]:
                    self.assertLess(ends[int(train)], test)
        gap = native.run("purged_cv", {"label_end": ends, "n_splits": 2, "gap": 1})
        self.assertEqual(gap["folds"][1]["train"], [0, 1])

    def test_embargo_nonforward_and_touching_intervals(self):
        result = native.run("purged_cv", {"label_end": list(range(12)), "n_splits": 3, "embargo": 2, "forward_only": False})
        self.assertEqual(result["folds"][0]["embargoed"], [4, 5])
        self.assertEqual(result["folds"][0]["train"], list(range(6, 12)))
        duplicate = native.run("purged_cv", {"label_start": [0, 1, 1, 2], "label_end": [0, 1, 1, 2], "n_splits": 2, "forward_only": False})
        self.assertIn(2, duplicate["folds"][0]["purged"])

    def test_psr_and_deflation_against_independent_formula(self):
        r = [.01, -.02, .005, .012, -.008, .003, .02, -.005, .004, -.003, .011, .001]
        trials = [-.15, .1, .05, -.05, .2]
        actual = native.run("performance", {"returns": r, "trial_sharpes": trials, "bootstrap_samples": 0})
        mean = statistics.mean(r)
        sr = mean/statistics.stdev(r)
        population_var = statistics.pvariance(r)
        skew = statistics.mean((v-mean)**3 for v in r)/population_var**1.5
        kurt = statistics.mean((v-mean)**4 for v in r)/population_var**2
        scale = math.sqrt((len(r)-1)/(1-skew*sr+(kurt-1)*sr*sr/4))
        normal = statistics.NormalDist()
        self.assertAlmostEqual(actual["probabilistic_sharpe"], normal.cdf(sr*scale), places=12)
        gamma = .5772156649015329
        maximum = statistics.stdev(trials)*((1-gamma)*normal.inv_cdf(1-1/len(trials))+gamma*normal.inv_cdf(1-1/(len(trials)*math.e)))
        self.assertAlmostEqual(actual["expected_max_trial_sharpe"], maximum, places=12)
        self.assertAlmostEqual(actual["deflated_sharpe"], normal.cdf((sr-maximum)*scale), places=12)
        self.assertLess(actual["deflated_sharpe"], actual["probabilistic_sharpe"])

    def test_bootstrap_reproducibility_zero_variance_and_benchmark(self):
        params = {"returns": [.01, -.02, .005, .012, -.008, .003], "benchmark": [.005, -.01, .0025, .006, -.004, .0015], "block_size": 2, "bootstrap_samples": 200, "seed": 17}
        a, b = native.run("performance", params), native.run("performance", params)
        self.assertEqual(a, b)
        self.assertAlmostEqual(a["beta"], 2)
        self.assertLessEqual(a["sharpe_ci"][0], a["sharpe_ci"][1])
        flat = native.run("performance", {"returns": [0, 0, 0, 0], "block_size": 2, "bootstrap_samples": 20})
        self.assertIsNone(flat["sharpe"])
        self.assertIsNone(flat["probabilistic_sharpe"])
        self.assertIsNone(flat["sharpe_ci"])
        self.assertEqual(flat["annualized_excess_mean_ci"], [0, 0])

    def test_brinson_reconciles_active_return(self):
        actual = native.run("attribution", {"portfolio_weights": [.6,.4], "benchmark_weights": [.5,.5], "portfolio_returns": [.1,.02], "benchmark_returns": [.08,.03]})
        self.assertAlmostEqual(actual["active_return"], .013)
        self.assertAlmostEqual(sum(actual["allocation"]), .005)
        self.assertAlmostEqual(sum(actual["selection"]), .005)
        self.assertAlmostEqual(sum(actual["interaction"]), .003)
        self.assertAlmostEqual(actual["reconciliation_error"], 0, places=15)

    def test_execution_square_root_units_and_ac_optimal_schedule(self):
        cost = native.run("execution_model", {"model":"square_root","quantity":10000,"price":100,"adv":1000000,"daily_volatility":.02,"spread_bps":5,"commission_bps":1,"impact_coefficient":.1})
        self.assertAlmostEqual(cost["estimated_total_cost"], 550)
        p = {"model":"almgren_chriss","quantity":100,"intervals":4,"horizon":1,"temporary_impact":.0001,"price_volatility":2,"risk_aversion":0}
        linear = native.run("execution_model", p)
        self.assertEqual(linear["trade_quantities"], [25,25,25,25])
        self.assertAlmostEqual(linear["temporary_impact_cost"], 1)
        front = native.run("execution_model", dict(p, risk_aversion=.001))
        self.assertGreater(front["trade_quantities"][0], front["trade_quantities"][-1])
        self.assertAlmostEqual(sum(front["trade_quantities"]), 100)
        # Discrete Euler equation is the first-order condition for interior inventory.
        inventory = front["inventory"]
        dt = .25
        for j in range(1,4):
            gradient = 2*.0001/dt*(2*inventory[j]-inventory[j-1]-inventory[j+1])+2*.001*4*dt*inventory[j]
            self.assertAlmostEqual(gradient, 0, places=12)

    def test_invalid_research_inputs(self):
        for method, params in [
            ("multiple_testing", {"p_values":[-.1,.2]}),
            ("purged_cv", {"label_start":[0,2,1],"label_end":[0,2,2],"n_splits":2}),
            ("performance", {"returns":[0,.1,-1.1,.2]}),
            ("attribution", {"portfolio_weights":[.1],"benchmark_weights":[1],"portfolio_returns":[.1],"benchmark_returns":[.1]}),
            ("execution_model", {"model":"almgren_chriss","temporary_impact":0})]:
            with self.subTest(method=method), self.assertRaises(ValueError):
                native.run(method, params)


if __name__ == "__main__":
    unittest.main()
