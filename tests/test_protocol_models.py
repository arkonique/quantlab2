"""Independent leakage, cash/share conservation and nonlinear-repricing checks."""
import copy
import math
import os
from pathlib import Path
import statistics
import unittest

from quantlab import native


ENGINE = Path(os.environ["QUANTLAB_PROTOCOL_ENGINE"]) if os.environ.get("QUANTLAB_PROTOCOL_ENGINE") else None


def run(method, params):
    return native.run(method, params, engine_path=ENGINE)


def research_input(n=40):
    return {"features": [[float(i)] for i in range(n)],
            "targets": [2.0*i+1 for i in range(n)],
            "outer_train_size": 20, "outer_test_size": 5,
            "inner_splits": 3, "ridge_alphas": [.001, .1, 10]}


def execution_input(n=6, assets=1):
    return {"prices": [[100.0]*assets for _ in range(n)],
            "volumes": [[1000.0]*assets for _ in range(n)],
            "target_weights": [[1.0/assets]*assets]+[None]*(n-1),
            "initial_cash": 1000, "max_participation": 1,
            "commission_bps": 0, "spread_bps": 0, "impact_coefficient": 0}


@unittest.skipUnless(ENGINE.is_file() if ENGINE else native.available(), "Build C++ engine first")
class NestedProtocolTests(unittest.TestCase):
    def test_univariate_ridge_matches_independent_closed_form(self):
        p = research_input()
        result = run("nested_research", p)
        for fold in result["folds"]:
            indices = [int(i) for i in fold["outer_train_indices"]]
            xs = [p["features"][i][0] for i in indices]
            ys = [p["targets"][i] for i in indices]
            xm, ym = statistics.mean(xs), statistics.mean(ys)
            scale = statistics.pstdev(xs)
            alpha = fold["selected_alpha"]
            standardized = [(x-xm)/scale for x in xs]
            beta = sum(x*(y-ym) for x, y in zip(standardized, ys))/(len(xs)+alpha)
            coefficient = beta/scale
            intercept = ym-coefficient*xm
            self.assertAlmostEqual(fold["fitted_transform"]["means"][0], xm, places=12)
            self.assertAlmostEqual(fold["fitted_transform"]["scales"][0], scale, places=12)
            self.assertAlmostEqual(fold["fitted_transform"]["coefficients_original_units"][0], coefficient, places=12)
            for prediction in fold["predictions"]:
                i = int(prediction["index"])
                self.assertAlmostEqual(prediction["prediction"], intercept+coefficient*p["features"][i][0], places=11)
        self.assertLess(result["out_of_sample_mse"], .0001)

    def test_outer_holdout_changes_cannot_change_selection_or_fit(self):
        p = research_input()
        baseline = run("nested_research", p)["folds"][0]
        changed = copy.deepcopy(p)
        for i in range(20, len(changed["features"])):
            changed["features"][i][0] = 10000+i
            changed["targets"][i] = -10000*i
        actual = run("nested_research", changed)["folds"][0]
        for field in ("selected_alpha", "selected_inner_mse", "fitted_transform", "candidate_trials", "inner_folds"):
            self.assertEqual(actual[field], baseline[field])
        self.assertNotEqual(actual["predictions"], baseline["predictions"])

    def test_forward_label_purging_and_training_only_transforms(self):
        p = research_input(55)
        p.update(outer_train_size=30, label_end=[i+3 for i in range(55)], gap=1)
        result = run("nested_research", p)
        for fold in result["folds"]:
            begin = int(fold["test_start"])
            for index in fold["outer_train_indices"]:
                self.assertLess(p["label_end"][int(index)], begin-p["gap"])
            for split in fold["inner_folds"]:
                # Splits are a partition of the raw rolling training window;
                # the validation cutoff is independent of subsequent purging.
                k = int(split["inner_fold"])
                validation_start = int(fold["train_start"])+30*(k+1)//4
                for index in split["train_indices"]:
                    self.assertLess(p["label_end"][int(index)], validation_start-p["gap"])
                for index in split["validation_indices"]:
                    self.assertLess(p["label_end"][int(index)], begin-p["gap"])
            for trial in fold["candidate_trials"]:
                for score in trial["inner_scores"]:
                    split = fold["inner_folds"][int(score["inner_fold"])]
                    expected = statistics.mean(p["features"][int(i)][0] for i in split["train_indices"])
                    self.assertAlmostEqual(score["fitted_transform"]["means"][0], expected)
        self.assertEqual(result["evaluated_indices"][-1], 51)

    def test_complete_candidate_log_and_score_selection(self):
        p = research_input()
        p["ridge_alphas"] = [10, .1, .001, .1]
        result = run("nested_research", p)
        for fold in result["folds"]:
            self.assertEqual([t["alpha"] for t in fold["candidate_trials"]], [.001, .1, 10])
            eligible = [t for t in fold["candidate_trials"] if t["eligible"]]
            best = min(eligible, key=lambda t: t["pooled_validation_mse"])
            self.assertEqual(fold["selected_alpha"], best["alpha"])
            for trial in eligible:
                count = sum(s["observations"] for s in trial["inner_scores"])
                mse = sum(s["observations"]*s["mse"] for s in trial["inner_scores"])/count
                self.assertAlmostEqual(mse, trial["pooled_validation_mse"])

    def test_unavailable_features_are_never_fit_or_predicted(self):
        p = research_input()
        p["feature_available_indices"] = list(range(40))
        p["feature_available_indices"][4] = 5
        p["feature_available_indices"][22] = 23
        result = run("nested_research", p)
        self.assertIsNone(result["predictions"][22])
        self.assertEqual(result["folds"][0]["skipped_unavailable_features"], 1)
        for fold in result["folds"]:
            self.assertNotIn(4, fold["outer_train_indices"])
            self.assertNotIn(22, fold["outer_train_indices"])
            for split in fold["inner_folds"]:
                self.assertNotIn(4, split["train_indices"]+split["validation_indices"])

    def test_mature_scores_only_and_future_extension_causality(self):
        short = research_input(30)
        long = research_input(40)
        a, b = run("nested_research", short), run("nested_research", long)
        self.assertEqual(a["predictions"][-1], b["predictions"][29])
        self.assertFalse(a["folds"][-1]["predictions"][-1]["target_mature_by_input_end"])
        self.assertNotIn(29, a["evaluated_indices"])
        for fa, fb in zip(a["folds"], b["folds"]):
            for field in ("fitted_transform", "candidate_trials", "selected_alpha"):
                self.assertEqual(fa[field], fb[field])

    def test_constant_and_collinear_features_are_regularized(self):
        p = research_input(45)
        p["features"] = [[float(i), 2.0*i, 7.0] for i in range(45)]
        p["outer_train_size"] = 28
        result = run("nested_research", p)
        self.assertTrue(result["converged"])
        self.assertEqual(result["folds"][0]["fitted_transform"]["scales"][2], 1)
        self.assertLess(result["out_of_sample_mse"], .0001)

    def test_reject_invalid_or_unusable_research_inputs(self):
        for change in ({"ridge_alphas": [0]}, {"targets": [1, 2]}, {"label_end": [0]*40},
                       {"gap": 100}, {"outer_train_size": 40}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                run("nested_research", research_input() | change)


@unittest.skipUnless(ENGINE.is_file() if ENGINE else native.available(), "Build C++ engine first")
class ExecutionProtocolTests(unittest.TestCase):
    def assert_ledger(self, p, result):
        for i, (cash, shares, equity) in enumerate(zip(result["cash_curve"], result["shares"], result["equity_curve"])):
            self.assertGreaterEqual(cash, -1e-8)
            self.assertTrue(all(q >= -1e-8 for q in shares))
            self.assertAlmostEqual(cash+sum(q*price for q, price in zip(shares, p["prices"][i])), equity, places=8)
        for fill in result["trades"]:
            self.assertLessEqual(fill["participation"], p["max_participation"]+1e-12)

    def test_volume_cap_partial_fills_carry_without_retargeting(self):
        p = execution_input()
        p["volumes"] = [[2] for _ in p["prices"]]
        p["max_participation"] = .5
        result = run("execution_backtest", p)
        self.assertEqual([t["quantity"] for t in result["trades"]], [1]*5)
        self.assertEqual(result["shares"][-1], [5])
        self.assertEqual(result["open_orders"][-1], [5])
        self.assertEqual(len(result["order_events"]), 1)
        self.assertEqual(result["equity_curve"], [1000]*6)
        self.assert_ledger(p, result)

    def test_null_signals_hold_shares_and_new_signal_cancels_pending(self):
        p = execution_input()
        p["prices"] = [[100], [100], [120], [140], [140], [140]]
        result = run("execution_backtest", p)
        self.assertEqual(result["shares"][-1], [10])
        self.assertEqual(len(result["trades"]), 1)
        self.assertEqual(result["final_equity"], 1400)
        p["volumes"] = [[2] for _ in p["prices"]]
        p["max_participation"] = .5
        p["target_weights"][2] = [0]
        result = run("execution_backtest", p)
        self.assertEqual([t["quantity"] for t in result["trades"]], [1, 1, -1, -1])
        self.assertEqual(result["shares"][-1], [0])
        self.assert_ledger(p, result)

    def test_costs_use_actual_fill_and_reconcile_to_cash(self):
        p = execution_input()
        p.update(volumes=[[10] for _ in p["prices"]], max_participation=.1,
                 commission_bps=10, spread_bps=20, impact_coefficient=.4, daily_volatility=[.03])
        p["target_weights"][2] = [0]
        result = run("execution_backtest", p)
        for fill in result["trades"]:
            q, price = abs(fill["quantity"]), fill["mid_price"]
            self.assertAlmostEqual(fill["commission"], q*price*.001)
            self.assertAlmostEqual(fill["spread_cost"], q*price*.001)
            self.assertAlmostEqual(fill["impact_cost"], q*price*.4*.03*math.sqrt(q/10))
        self.assertAlmostEqual(result["final_equity"], 1000-result["total_cost"])
        self.assert_ledger(p, result)

    def test_funding_constraint_scales_buys_without_asset_order_bias(self):
        p = execution_input(4, 2)
        p.update(prices=[[90, 150]]*4, target_weights=[[.6, .4], None, None, None],
                 commission_bps=30, spread_bps=100, impact_coefficient=.8, daily_volatility=[.02, .05])
        result = run("execution_backtest", p)
        swapped = copy.deepcopy(p)
        for key in ("prices", "volumes"):
            swapped[key] = [row[::-1] for row in p[key]]
        swapped["daily_volatility"] = p["daily_volatility"][::-1]
        swapped["target_weights"][0] = p["target_weights"][0][::-1]
        other = run("execution_backtest", swapped)
        self.assertAlmostEqual(result["final_equity"], other["final_equity"], places=8)
        for x, y in zip(result["shares"][-1], other["shares"][-1][::-1]):
            self.assertAlmostEqual(x, y, places=10)
        self.assert_ledger(p, result)

    def test_stale_halted_and_zero_volume_bars_never_fill(self):
        p = execution_input(7)
        p["volumes"] = [[2]]*7
        p["max_participation"] = .5
        p["tradable"] = [[True], [True], [False], [True], [True], [True], [True]]
        p["quote_age"] = [[0], [0], [0], [1], [0], [0], [0]]
        p["volumes"][4] = [0]
        result = run("execution_backtest", p)
        self.assertEqual([t["index"] for t in result["trades"]], [1, 5, 6])
        self.assertEqual(result["stale_position_marks"], 1)
        self.assert_ledger(p, result)

    def test_signal_publication_and_positive_execution_lag(self):
        p = execution_input()
        p["availability_indices"] = [2, 1, 2, 3, 4, 5]
        result = run("execution_backtest", p)
        self.assertEqual(result["trades"][0]["index"], 3)
        p["execution_lag"] = 2
        self.assertEqual(run("execution_backtest", p)["trades"][0]["index"], 4)
        p["execution_lag"] = 0
        with self.assertRaises(ValueError):
            run("execution_backtest", p)

    def test_raw_split_dividend_and_interest_are_self_financing(self):
        p = execution_input(5)
        p["prices"] = [[100], [100], [50], [50], [50]]
        p["split_ratios"] = [[1], [1], [2], [1], [1]]
        p["dividends"] = [[0], [0], [0], [1], [0]]
        result = run("execution_backtest", p)
        self.assertEqual(len(result["trades"]), 1)
        self.assertEqual(result["shares"][-1], [20])
        self.assertEqual(result["total_dividends"], 20)
        self.assertEqual(result["final_equity"], 1020)
        self.assert_ledger(p, result)
        p = execution_input(4)
        p["target_weights"] = [None]*4
        p["cash_return_per_period"] = .01
        result = run("execution_backtest", p)
        self.assertAlmostEqual(result["final_equity"], 1000*1.01**3)
        self.assertAlmostEqual(result["total_cash_interest"], result["final_equity"]-1000)

    def test_capacity_constrained_terminal_liquidation_is_not_forced(self):
        p = execution_input(5)
        p["volumes"] = [[2]]*5
        p.update(max_participation=.5, liquidate_final=True)
        result = run("execution_backtest", p)
        self.assertEqual(result["shares"][-1], [2])
        self.assertFalse(result["terminal_liquidation_complete"])
        self.assertEqual(result["order_events"][-1]["reason"], "capacity_constrained_terminal_liquidation")

    def test_total_loss_is_absorbing_and_adjusted_actions_rejected(self):
        p = execution_input(4)
        p["prices"] = [[100], [100], [0], [0]]
        result = run("execution_backtest", p)
        self.assertEqual(result["final_equity"], 0)
        self.assertEqual(result["returns"], [0, -1, 0])
        p["prices"][-1] = [1]
        with self.assertRaises(ValueError):
            run("execution_backtest", p)
        p = execution_input()
        p.update(price_basis="adjusted", split_ratios=[[1]]*6)
        with self.assertRaisesRegex(ValueError, "adjusted"):
            run("execution_backtest", p)

    def test_future_prices_and_signals_do_not_change_past_execution(self):
        p = execution_input(8, 2)
        first = run("execution_backtest", p)
        p["prices"][5:] = [[200, 50]]*3
        p["target_weights"][5] = [0, 0]
        second = run("execution_backtest", p)
        for key in ("equity_curve", "cash_curve", "shares", "open_orders"):
            self.assertEqual(first[key][:5], second[key][:5])

    def test_execution_input_rejections(self):
        for change in ({"target_weights": [[-1]]+[None]*5}, {"max_participation": 0},
                       {"volumes": [[-1]]*6}, {"tradable": [[1]]*6},
                       {"prices": [[0]]*6}, {"daily_volatility": [-.1]}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                run("execution_backtest", execution_input() | change)


@unittest.skipUnless(ENGINE.is_file() if ENGINE else native.available(), "Build C++ engine first")
class FullRevaluationTests(unittest.TestCase):
    def test_option_full_repricing_matches_independent_bsm(self):
        option = {"spot": 100, "strike": 105, "rate": .03, "dividend": .01,
                  "volatility": .2, "maturity": 2, "option": "call"}
        shocks = {"spot_relative": -.2, "rate_shift": .01, "volatility_shift": .1}
        p = {"positions": [{"model": "pricing", "quantity": 7, "params": option}],
             "scenarios": [{"name": "stress", "shocks": shocks}, {"name": "unchanged", "shocks": {}}]}
        result = run("portfolio_revalue", p)
        def bsm(s, r, v):
            t, k, q = 2, 105, .01
            d1 = (math.log(s/k)+(r-q+.5*v*v)*t)/(v*math.sqrt(t))
            d2 = d1-v*math.sqrt(t)
            cdf = statistics.NormalDist().cdf
            return s*math.exp(-q*t)*cdf(d1)-k*math.exp(-r*t)*cdf(d2)
        expected = 7*(bsm(80, .04, .3)-bsm(100, .03, .2))
        self.assertAlmostEqual(result["scenarios"][0]["portfolio_pnl"], expected, places=10)
        self.assertAlmostEqual(result["scenarios"][1]["portfolio_pnl"], 0, places=12)

    def test_mixed_bond_credit_positions_reprice_without_irrelevant_shocks(self):
        bond = {"cashflow_times": [1, 2], "cashflows": [3, 103],
                "curve_times": [1, 2], "discount_factors": [math.exp(-.03), math.exp(-.06)]}
        credit = {"hazard_times": [2], "hazard_rates": [.02], "rate": .03,
                  "maturity": 2, "notional": 100, "recovery_rate": .4}
        p = {"positions": [{"model": "bond", "quantity": 2, "params": bond},
                           {"model": "credit_survival", "quantity": -1, "params": credit}],
             "scenarios": [{"shocks": {"rate_shift": .01, "hazard_multiplier": 2}},
                           {"shocks": {"spot_relative": -.5, "volatility_shift": .3}}]}
        result = run("portfolio_revalue", p)
        expected_bond = 2*(3*math.exp(-.04)+103*math.exp(-.08))
        self.assertAlmostEqual(result["scenarios"][0]["position_values"][0], expected_bond)
        self.assertLess(result["scenarios"][0]["position_pnl"][0], 0)
        self.assertGreater(result["scenarios"][0]["position_pnl"][1], 0)
        self.assertAlmostEqual(sum(result["scenarios"][0]["position_pnl"]), result["scenarios"][0]["portfolio_pnl"])
        self.assertEqual(result["scenarios"][1]["position_pnl"], [0, 0])

    def test_heston_root_variance_shock_and_zero_net_value(self):
        params = {"spot": 100, "strike": 100, "rate": .03, "maturity": 1,
                  "initial_variance": .04, "theta": .04, "vol_of_vol": 0}
        p = {"positions": [{"model": "heston", "quantity": 1, "params": params},
                           {"model": "heston", "quantity": -1, "params": params}],
             "scenarios": [{"shocks": {"volatility_shift": .1}}]}
        result = run("portfolio_revalue", p)
        self.assertEqual(result["baseline_value"], 0)
        self.assertEqual(result["scenarios"][0]["portfolio_pnl"], 0)
        self.assertIsNone(result["scenarios"][0]["relative_pnl"])
        self.assertGreater(result["scenarios"][0]["position_pnl"][0], 0)

    def test_unknown_models_fields_and_invalid_shocks_fail_explicitly(self):
        baseline = {"positions": [{"model": "pricing", "params": {}}], "scenarios": [{"shocks": {}}]}
        cases = []
        for model in ("eval", "binomial"):
            p = copy.deepcopy(baseline)
            p["positions"][0]["model"] = model
            cases.append(p)
        p = copy.deepcopy(baseline)
        p["positions"][0]["params"]["spoot"] = 10
        cases.append(p)
        for shock in ({"random": 1}, {"spot_relative": -1}, {"volatility_shift": -.3}, {"hazard_multiplier": -1}):
            p = copy.deepcopy(baseline)
            p["scenarios"][0]["shocks"] = shock
            cases.append(p)
        for p in cases:
            with self.subTest(p=p), self.assertRaises(ValueError):
                run("portfolio_revalue", p)


if __name__ == "__main__":
    unittest.main()
