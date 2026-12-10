"""Independent algebra/recursion checks for institutional statistical estimators."""
import json
import math
import os
import random
import subprocess
import unittest

from quantlab import native


def run(method, params):
    harness = os.environ.get("QUANTLAB_STATS_ENGINE")
    if not harness:
        return native.run(method, params)
    process = subprocess.run([harness], input=json.dumps({"method": method, "params": params}), text=True, capture_output=True, timeout=90)
    result = json.loads(process.stdout)
    if process.returncode:
        raise ValueError(result.get("error", "Statistics harness failed"))
    return result


def multiply(a, b):
    return [[sum(a[i][k] * b[k][j] for k in range(len(b))) for j in range(len(b[0]))] for i in range(len(a))]


def transpose(a):
    return [list(row) for row in zip(*a)]


def inverse(a):
    n = len(a)
    rows = [list(row) + [float(i == j) for j in range(n)] for i, row in enumerate(a)]
    for column in range(n):
        pivot = max(range(column, n), key=lambda row: abs(rows[row][column]))
        rows[pivot], rows[column] = rows[column], rows[pivot]
        denominator = rows[column][column]
        rows[column] = [x / denominator for x in rows[column]]
        for row in range(n):
            if row != column:
                scale = rows[row][column]
                rows[row] = [a - scale * b for a, b in zip(rows[row], rows[column])]
    return [row[n:] for row in rows]


class StatisticalTests(unittest.TestCase):
    def assertMatrixAlmostEqual(self, a, b, places=10):
        self.assertEqual(len(a), len(b))
        for row_a, row_b in zip(a, b):
            self.assertEqual(len(row_a), len(row_b))
            for x, y in zip(row_a, row_b):
                self.assertAlmostEqual(x, y, places=places)

    def test_multifactor_qr_recovers_known_coefficients_and_scaling(self):
        factors = [[1, 0], [2, 1], [3, -1], [4, 2], [5, -2], [6, 1], [7, 0], [8, 2]]
        y = [1.5 + .7 * x - 2 * z for x, z in factors]
        result = run("factor_model", {"factors": factors, "y": y, "hac_lags": 2})
        for actual, expected in zip(result["coefficients"], [1.5, .7, -2]):
            self.assertAlmostEqual(actual, expected, places=10)
        self.assertAlmostEqual(result["r_squared"], 1, places=12)
        scaled = run("factor_model", {"factors": [[x * 1e-8, z * 1e8] for x, z in factors], "y": y})
        self.assertAlmostEqual(scaled["coefficients"][1] * 1e-8, .7, places=10)
        self.assertAlmostEqual(scaled["coefficients"][2] * 1e8, -2, places=10)

    def test_hac_matches_independent_normal_equation_sandwich(self):
        x = [[1, -3], [1, -2], [1, -1], [1, 0], [1, 1], [1, 2], [1, 3], [1, 4]]
        y = [[.7], [1.9], [1.5], [2.2], [2.7], [3.1], [2.9], [4.3]]
        bread = inverse(multiply(transpose(x), x))
        beta = multiply(multiply(bread, transpose(x)), y)
        residuals = [y[t][0] - sum(x[t][j] * beta[j][0] for j in range(2)) for t in range(8)]
        scores = [[x[t][j] * residuals[t] for j in range(2)] for t in range(8)]
        meat = multiply(transpose(scores), scores)
        for lag in (1, 2):
            for i in range(2):
                for j in range(2):
                    meat[i][j] += (1 - lag / 3) * sum(scores[t][i] * scores[t-lag][j] + scores[t-lag][i] * scores[t][j] for t in range(lag, 8))
        reference = multiply(multiply(bread, meat), bread)
        reference = [[v * 8 / 6 for v in row] for row in reference]
        result = run("factor_model", {"factors": [[row[1]] for row in x], "y": [row[0] for row in y], "hac_lags": 2})
        self.assertMatrixAlmostEqual(result["covariance_hac"], reference, places=11)
        self.assertAlmostEqual(result["small_sample_correction"], 8 / 6)
        no_correction = run("factor_model", {"factors": [[row[1]] for row in x], "y": [row[0] for row in y], "hac_lags": 2, "small_sample": False})
        self.assertAlmostEqual(no_correction["covariance_hac"][1][1], reference[1][1] * 6 / 8, places=11)

    def test_factor_rank_deficiency_rejected_and_no_intercept_supported(self):
        with self.assertRaisesRegex(ValueError, "rank-deficient"):
            run("factor_model", {"factors": [[1, 2], [2, 4], [3, 6], [4, 8]], "y": [1, 2, 3, 4]})
        result = run("factor_model", {"factors": [[1], [2], [3], [4]], "y": [3, 6, 9, 12], "intercept": False})
        self.assertAlmostEqual(result["coefficients"][0], 3)
        self.assertFalse(result["intercept"])

    def test_sample_covariance_pca_reconstruction_and_zero_columns(self):
        data = [[.01, .02], [-.01, .02], [.01, -.02], [-.01, -.02]]
        result = run("covariance_model", {"returns": data, "method": "sample"})
        expected = [[4 * .01**2 / 3, 0], [0, 4 * .02**2 / 3]]
        self.assertMatrixAlmostEqual(result["covariance"], expected)
        vectors = result["eigenvectors"]
        diagonal = [[result["eigenvalues"][i] if i == j else 0 for j in range(2)] for i in range(2)]
        self.assertMatrixAlmostEqual(multiply(multiply(vectors, diagonal), transpose(vectors)), expected)
        self.assertTrue(result["eigensolver_converged"])
        zero = run("covariance_model", {"returns": [[1, 0], [1, 0], [1, 0]], "method": "sample"})
        self.assertTrue(zero["singular"])
        self.assertIsNone(zero["condition_number"])
        self.assertIsNone(zero["correlation"][0][0])

    def test_ewma_finite_weight_normalization_and_centering(self):
        data = [[1, 3], [2, 1], [4, 2]]
        weights = [1 / 7, 2 / 7, 4 / 7]
        means = [sum(w * row[j] for w, row in zip(weights, data)) for j in range(2)]
        reference = [[sum(weights[t] * (data[t][i]-means[i]) * (data[t][j]-means[j]) for t in range(3)) for j in range(2)] for i in range(2)]
        result = run("covariance_model", {"returns": data, "method": "ewma", "decay": .5})
        self.assertMatrixAlmostEqual(result["covariance"], reference)
        self.assertAlmostEqual(result["effective_observations"], 1 / sum(w*w for w in weights))
        uncentered = run("covariance_model", {"returns": data, "method": "ewma", "decay": .5, "center": False})
        self.assertAlmostEqual(uncentered["covariance"][0][0], sum(weights[t] * data[t][0]**2 for t in range(3)))

    def test_oas_matches_explicit_simplified_formula(self):
        data = [[2, 0, 1], [-2, 0, 1], [0, 1, -1], [0, -1, -1], [1, 0, 0], [-1, 0, 0]]
        n, d = len(data), len(data[0])
        empirical = [[sum(row[i] * row[j] for row in data) / n for j in range(d)] for i in range(d)]
        trace = sum(empirical[i][i] for i in range(d))
        trace_square = sum(v*v for row in empirical for v in row)
        shrinkage = min((trace_square + trace**2) / ((n+1)*(trace_square-trace**2/d)), 1)
        reference = [[(1-shrinkage)*empirical[i][j] + (shrinkage*trace/d if i == j else 0) for j in range(d)] for i in range(d)]
        result = run("covariance_model", {"returns": data, "method": "oas"})
        self.assertAlmostEqual(result["shrinkage"], shrinkage)
        self.assertMatrixAlmostEqual(result["covariance"], reference)
        self.assertTrue(all(v >= 0 for v in result["eigenvalues"]))

    def test_fixed_garch_recursion_forecast_and_small_scale(self):
        returns = [.01, -.02, .005, .012, -.008, .003]
        omega, alpha, beta = .000002, .08, .9
        initial = sum(x*x for x in returns) / len(returns)
        conditional = [initial]
        for previous in returns[:-1]:
            conditional.append(omega + alpha*previous**2 + beta*conditional[-1])
        expected_forecast = omega + alpha*returns[-1]**2 + beta*conditional[-1]
        result = run("garch", {"returns": returns, "fit": False, "mean": 0, "omega": omega, "alpha": alpha, "beta": beta, "forecast_steps": 3})
        for actual, expected in zip(result["conditional_variances"], conditional):
            self.assertAlmostEqual(actual, expected, places=14)
        self.assertAlmostEqual(result["forecast_variances"][0], expected_forecast, places=14)
        self.assertAlmostEqual(result["forecast_variances"][1], omega+(alpha+beta)*expected_forecast, places=14)
        small = run("garch", {"returns": [x*1e-5 for x in returns], "fit": False, "mean": 0, "omega": omega*1e-10, "alpha": alpha, "beta": beta})
        self.assertAlmostEqual(small["forecast_variances"][0] / 1e-10, expected_forecast, places=14)

    def test_garch_fitting_improves_likelihood_and_reports_nonconvergence(self):
        rng = random.Random(7129)
        returns, h, previous = [], .0001, 0
        for _ in range(450):
            h = .000003 + .11*previous**2 + .85*h
            previous = math.sqrt(h)*rng.gauss(0, 1)
            returns.append(previous)
        result = run("garch", {"returns": returns, "mean": 0, "max_iterations": 1200})
        self.assertGreaterEqual(result["log_likelihood"], result["starting_log_likelihood"] - 1e-8)
        self.assertTrue(result["converged"])
        self.assertGreater(result["omega"], 0)
        self.assertLess(result["persistence"], 1)
        self.assertEqual(len(result["standardized_residuals"]), len(returns))
        failed = run("garch", {"returns": returns, "mean": 0, "max_iterations": 1})
        self.assertFalse(failed["converged"])
        with self.assertRaises(ValueError):
            run("garch", {"returns": returns, "fit": False, "alpha": .2, "beta": .9})

    def test_gaussian_risk_known_normal_tail_and_component_additivity(self):
        data = [[.01, .02], [-.01, .02], [.01, -.02], [-.01, -.02]]
        result = run("risk_model", {"returns": data, "weights": [.6, .4], "method": "gaussian", "confidence": .95, "portfolio_value": 1000000, "scenarios": [[-.1, -.2], [.02, -.03]]})
        sigma = math.sqrt(.6**2 * 4*.01**2/3 + .4**2 * 4*.02**2/3)
        z = 1.6448536269514722
        self.assertAlmostEqual(result["var_loss"], z*sigma, places=12)
        self.assertAlmostEqual(result["expected_shortfall_loss"], sigma*math.exp(-z*z/2)/math.sqrt(2*math.pi)/.05, places=12)
        self.assertAlmostEqual(sum(result["component_variance"]), sigma*sigma, places=12)
        self.assertAlmostEqual(sum(result["component_gaussian_expected_shortfall"]), result["expected_shortfall_loss"], places=12)
        self.assertEqual(result["scenario_pnl"], [-140000, 0])

    def test_filtered_historical_matches_independent_recursion(self):
        data = [[.01], [-.02], [.005], [.012], [-.008], [.003]]
        returns = [row[0] for row in data]
        decay, confidence = .8, .75
        h = sum(x*x for x in returns)/len(returns)
        standardized = []
        for x in returns:
            standardized.append(x/math.sqrt(h))
            h = decay*h+(1-decay)*x*x
        losses = sorted(-math.sqrt(h)*x for x in standardized)
        expected_var = losses[math.ceil(confidence*len(losses))-1]
        expected_es = (losses[-1] + .5*losses[-2])/1.5
        result = run("risk_model", {"returns": data, "weights": [1], "method": "filtered_historical", "center": False, "decay": decay, "confidence": confidence})
        self.assertAlmostEqual(result["var_loss"], expected_var, places=12)
        self.assertAlmostEqual(result["expected_shortfall_loss"], expected_es, places=12)
        self.assertAlmostEqual(result["forecast_asset_variances"][0], h, places=12)

    def test_statistical_invalid_dimensions_and_limits(self):
        invalid = [("covariance_model", {"returns": [[1, 2], [3]]}),
                   ("covariance_model", {"returns": [[1], [2]], "decay": 1}),
                   ("factor_model", {"factors": [[1], [2], [3]], "y": [1, 2]}),
                   ("risk_model", {"returns": [[1, 2], [3, 4]], "weights": [1]}),
                   ("risk_model", {"returns": [[1], [2]], "confidence": 1}),
                   ("garch", {"returns": [0]*30})]
        for method, params in invalid:
            with self.subTest(method=method), self.assertRaises(ValueError):
                run(method, params)

    def test_forecast_comparison_detects_edge_and_rejects_mismatched_targets(self):
        y = [0.02, -0.01, 0.03, -0.02, 0.015, -0.025, 0.022, -0.018]
        base_pred = [0.0] * len(y)
        base_res = [yi - pi for yi, pi in zip(y, base_pred)]
        aug_pred = [0.6 * yi for yi in y]
        aug_res = [yi - pi for yi, pi in zip(y, aug_pred)]
        res = run("forecast_comparison", {
            "baseline_predictions": base_pred, "baseline_residuals": base_res,
            "augmented_predictions": aug_pred, "augmented_residuals": aug_res,
            "hac_lags": 1, "alpha": 0.05,
        })
        self.assertTrue(res["edge_supported"])
        self.assertGreater(res["oos_r_squared_vs_baseline"], 0.8)
        self.assertLess(res["clark_west_p_value_one_sided"], 0.01)
        self.assertAlmostEqual(res["augmented_pearson_ic"], 1.0, places=6)
        self.assertAlmostEqual(res["augmented_r_squared_vs_zero"], 0.84, places=6)
        self.assertAlmostEqual(res["baseline_r_squared_vs_zero"], 0.0, places=6)
        self.assertAlmostEqual(res["baseline_rmse"], res["zero_forecast_rmse"], places=8)
        self.assertIsNone(res["baseline_pearson_ic"])
        self.assertGreater(res["augmented_r_squared_vs_mean"], res["baseline_r_squared_vs_mean"])
        self.assertGreater(res["mean_forecast_rmse"], 0)
        worse_pred = [-0.5 * yi for yi in y]
        worse_res = [yi - pi for yi, pi in zip(y, worse_pred)]
        bad = run("forecast_comparison", {
            "baseline_predictions": base_pred, "baseline_residuals": base_res,
            "augmented_predictions": worse_pred, "augmented_residuals": worse_res,
            "hac_lags": 1, "alpha": 0.05,
        })
        self.assertFalse(bad["edge_supported"])
        self.assertLess(bad["oos_r_squared_vs_baseline"], 0)
        self.assertAlmostEqual(bad["augmented_r_squared_vs_zero"], -1.25, places=6)
        with self.assertRaisesRegex(ValueError, "same target observations"):
            run("forecast_comparison", {
                "baseline_predictions": base_pred, "baseline_residuals": base_res,
                "augmented_predictions": aug_pred, "augmented_residuals": [r + 0.5 for r in aug_res],
                "hac_lags": 0, "alpha": 0.05,
            })


if __name__ == "__main__":
    unittest.main()
