"""Independent recursion and regression references for time-series methods."""
import json
import math
import os
import random
import subprocess
import unittest

from quantlab import native


def run(method, params):
    harness = os.environ.get("QUANTLAB_TS_ENGINE")
    if not harness:
        return native.run(method, params)
    process = subprocess.run([harness], input=json.dumps({"method": method, "params": params}), capture_output=True, text=True, timeout=90)
    result = json.loads(process.stdout)
    if process.returncode:
        raise ValueError(result.get("error", "Time-series harness failed"))
    return result


def ols(x, y):
    k = len(x[0])
    cross = [[sum(row[i]*row[j] for row in x) for j in range(k)] for i in range(k)]
    rows = [cross[i] + [float(i == j) for j in range(k)] for i in range(k)]
    for c in range(k):
        pivot = max(range(c, k), key=lambda i: abs(rows[i][c]))
        rows[pivot], rows[c] = rows[c], rows[pivot]
        divisor = rows[c][c]
        rows[c] = [value/divisor for value in rows[c]]
        for i in range(k):
            if i != c:
                scale = rows[i][c]
                rows[i] = [a-scale*b for a, b in zip(rows[i], rows[c])]
    bread = [row[k:] for row in rows]
    rhs = [sum(row[i]*target for row, target in zip(x, y)) for i in range(k)]
    beta = [sum(row[i]*rhs[i] for i in range(k)) for row in bread]
    residuals = [target-sum(a*b for a,b in zip(row,beta)) for row,target in zip(x,y)]
    sse = sum(e*e for e in residuals)
    variance = sse/(len(y)-k)
    return beta, [math.sqrt(max(0, variance*bread[i][i])) for i in range(k)], sse


def adf_reference(series, lag, start, trend=False):
    x, y = [], []
    for t in range(start, len(series)):
        row = [1, series[t-1]]
        if trend:
            row.append(t)
        row.extend(series[t-j]-series[t-j-1] for j in range(1, lag+1))
        x.append(row)
        y.append(series[t]-series[t-1])
    beta, se, sse = ols(x, y)
    return beta[1]/se[1], sse


class TimeSeriesTests(unittest.TestCase):
    def test_kalman_hand_calculation_and_likelihood(self):
        result = run("kalman_filter", {"observations": [1, 2, 3], "process_variance": .5, "observation_variance": 1, "initial_mean": 0, "initial_variance": 1, "smooth": True})
        self.assertEqual(result["predicted_states"], [0, .5, 1.25])
        self.assertEqual(result["predicted_variances"], [1, 1, 1])
        self.assertEqual(result["filtered_states"], [.5, 1.25, 2.125])
        self.assertEqual(result["filtered_variances"], [.5, .5, .5])
        self.assertEqual(result["smoothed_states"], [1.09375, 1.6875, 2.125])
        self.assertEqual(result["smoothed_variances"], [.34375, .375, .5])
        expected = -.5*sum(math.log(2*math.pi)+math.log(2)+e*e/2 for e in [1,1.5,1.75])
        self.assertAlmostEqual(result["log_likelihood"], expected)
        self.assertTrue(result["smoother_uses_future"])

    def test_filter_prefix_causal_and_smoother_future_dependent(self):
        params = {"observations": [1,2,3,4], "process_variance": .1, "observation_variance": .3, "smooth": True}
        original = run("kalman_filter", params)
        changed = run("kalman_filter", dict(params, observations=[1,2,3,100]))
        self.assertEqual(original["filtered_states"][:3], changed["filtered_states"][:3])
        self.assertEqual(original["predicted_states"], changed["predicted_states"])
        self.assertNotEqual(original["smoothed_states"][0], changed["smoothed_states"][0])
        for smoothed, filtered in zip(original["smoothed_variances"], original["filtered_variances"]):
            self.assertLessEqual(smoothed, filtered+1e-14)

    def test_kalman_missing_observations_and_deterministic_state(self):
        result = run("kalman_filter", {"observations": [1,None,3], "process_variance": .5, "observation_variance": 1})
        self.assertEqual(result["missing_count"], 1)
        self.assertIsNone(result["innovations"][1])
        self.assertEqual(result["filtered_states"][1], .5)
        self.assertAlmostEqual(result["filtered_states"][2], 2)
        self.assertAlmostEqual(result["filtered_variances"][2], .6)
        known = run("kalman_filter", {"observations": [2,3,4], "initial_mean": 7, "initial_variance": 0, "process_variance": 0, "observation_variance": 1, "smooth": True})
        self.assertEqual(known["filtered_states"], [7,7,7])
        self.assertEqual(known["smoothed_variances"], [0,0,0])

    @staticmethod
    def example():
        rng = random.Random(7409)
        series = [.2, -.1]
        for _ in range(160):
            series.append(.6*series[-1] + .2*series[-2] + rng.gauss(0,.5))
        return series

    def test_adf_statistic_matches_independent_regression(self):
        series = self.example()
        for trend in (False, True):
            result = run("stationarity", {"series": series, "lags": 2, "regression": "trend" if trend else "constant"})
            reference, _ = adf_reference(series, 2, 3, trend)
            self.assertAlmostEqual(result["adf_statistic"], reference, places=9)
            self.assertEqual(result["observations"], len(series)-3)
            self.assertFalse(result["autolag"])

    def test_adf_mackinnon_critical_values_and_non_normal_pvalues(self):
        series = self.example()
        result = run("stationarity", {"series": series, "lags": 0})
        n = len(series)-1
        self.assertAlmostEqual(result["critical_values"]["1%"], -3.43035-6.5393/n-16.786/n**2-79.433/n**3)
        statistic = result["adf_statistic"]
        if statistic < -18.83:
            expected = 0
        elif statistic > 2.74:
            expected = 1
        elif statistic <= -1.61:
            expected = .5*math.erfc(-(2.1659+1.4412*statistic+.038269*statistic**2)/math.sqrt(2))
        else:
            expected = .5*math.erfc(-(1.7339+.93202*statistic-.12745*statistic**2-.010368*statistic**3)/math.sqrt(2))
        self.assertAlmostEqual(result["p_value_approximate"], expected, places=12)
        self.assertNotAlmostEqual(result["p_value_approximate"], .5*math.erfc(-statistic/math.sqrt(2)), places=5)
        trend = run("stationarity", {"series": series, "lags": 0, "regression": "trend"})
        self.assertAlmostEqual(trend["critical_values"]["5%"], -3.41049-4.3904/n-9.036/n**2-45.374/n**3)

    def test_adf_aic_selection_common_sample_then_refit(self):
        series = self.example()
        max_lag = 5
        choices = []
        common_n = len(series)-max_lag-1
        for lag in range(max_lag+1):
            _, sse = adf_reference(series, lag, max_lag+1)
            choices.append(common_n*(math.log(2*math.pi)+1+math.log(sse/common_n))+2*(2+lag))
        chosen = min(range(max_lag+1), key=lambda lag: choices[lag])
        result = run("stationarity", {"series": series, "lags": "aic", "max_lags": max_lag})
        self.assertEqual(result["lags"], chosen)
        self.assertAlmostEqual(result["selection_aic"], choices[chosen], places=9)
        self.assertEqual(result["observations"], len(series)-chosen-1)
        for candidate in result["lag_selection"]:
            self.assertEqual(candidate["observations"], common_n)
        reference, _ = adf_reference(series, chosen, chosen+1)
        self.assertAlmostEqual(result["adf_statistic"], reference, places=9)

    def test_adf_stationary_ar1_and_seeded_random_walk(self):
        rng = random.Random(55)
        stationary, walk = [0.0], [0.0]
        for _ in range(600):
            shock = rng.gauss(0,1)
            stationary.append(.55*stationary[-1]+shock)
            walk.append(walk[-1]+shock)
        stationary_result = run("stationarity", {"series": stationary, "lags": 1})
        walk_result = run("stationarity", {"series": walk, "lags": 1})
        self.assertLess(stationary_result["p_value_approximate"], .01)
        self.assertGreater(walk_result["p_value_approximate"], .05)
        self.assertTrue(stationary_result["reject_unit_root_5pct"])

    def test_ou_exact_mapping_and_forecast_from_ar1(self):
        series = [3,2,1.5,1,1.2,.9,.5,.8,.3,.4]
        x, y = series[:-1], series[1:]
        mx, my = sum(x)/len(x), sum(y)/len(y)
        phi = sum((a-mx)*(b-my) for a,b in zip(x,y))/sum((a-mx)**2 for a in x)
        intercept = my-phi*mx
        innovation = sum((b-intercept-phi*a)**2 for a,b in zip(x,y))/len(x)
        result = run("ou_model", {"series": series, "dt": .5, "forecast_steps": 2})
        theta = -math.log(phi)/.5
        self.assertTrue(result["valid_ou"])
        self.assertAlmostEqual(result["ar1_phi"], phi)
        self.assertAlmostEqual(result["mean_reversion_speed"], theta)
        self.assertAlmostEqual(result["half_life"], math.log(2)/theta)
        self.assertAlmostEqual(result["diffusion_sigma"], math.sqrt(innovation*2*theta/(1-phi*phi)))
        self.assertAlmostEqual(result["forecast_means"][0], intercept+phi*series[-1])
        self.assertAlmostEqual(result["forecast_variances"][0], innovation)
        self.assertAlmostEqual(result["forecast_variances"][1], innovation*(1+phi*phi))
        changed_units = run("ou_model", {"series": series, "dt": 1})
        self.assertAlmostEqual(changed_units["half_life"], 2*result["half_life"])

    def test_ou_rejects_invalid_continuous_mapping_without_false_stationarity(self):
        negative = run("ou_model", {"series": [1,-.7,.5,-.3,.2,-.1,.05]})
        self.assertTrue(negative["stationary_ar1"])
        self.assertFalse(negative["valid_ou"])
        self.assertIsNone(negative["half_life"])
        explosive = run("ou_model", {"series": [1,2,4,8,16]})
        self.assertFalse(explosive["stationary_ar1"])
        self.assertFalse(explosive["valid_ou"])
        unit_root = run("ou_model", {"series": [1,2,3,4,5]})
        self.assertFalse(unit_root["valid_ou"])

    def test_time_series_invalid_inputs(self):
        invalid = [("kalman_filter", {"observations": [1,2], "observation_variance": 0}),
                   ("kalman_filter", {"observations": [None,None]}),
                   ("stationarity", {"series": [1]*40}),
                   ("stationarity", {"series": list(range(10))}),
                   ("stationarity", {"series": self.example(), "lags": 0, "max_lags": 2}),
                   ("ou_model", {"series": [1,1,1,1]}),
                   ("ou_model", {"series": [1,2,3,4], "dt": 0})]
        for method, params in invalid:
            with self.subTest(method=method), self.assertRaises(ValueError):
                run(method, params)


if __name__ == "__main__":
    unittest.main()
