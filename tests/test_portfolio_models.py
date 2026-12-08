"""Independent closed-form and accounting checks for institutional portfolio methods."""
import math
import unittest

from quantlab import native


@unittest.skipUnless(native.available(), "Build the C++ core first")
class PortfolioModelsTests(unittest.TestCase):
    def test_minimum_variance_closed_form_and_box_active(self):
        result = native.run("portfolio_optimize", {"covariance": [[.04, 0], [0, .16]]})
        self.assertTrue(result["converged"])
        self.assertAlmostEqual(result["weights"][0], .8, places=7)
        self.assertLess(result["projected_gradient_residual"], 1e-9)
        bounded = native.run("portfolio_optimize", {"covariance": [[.04, 0], [0, .16]], "upper_bounds": [.6, 1]})
        self.assertAlmostEqual(bounded["weights"][0], .6, places=9)
        self.assertAlmostEqual(sum(bounded["weights"]), 1, places=10)

    def test_target_return_constraint_and_infeasibility(self):
        p = {"covariance": [[.04, 0], [0, .09]], "expected_returns": [0, .1],
             "target_return": .08, "risk_aversion": 1000}
        result = native.run("portfolio_optimize", p)
        self.assertTrue(result["converged"])
        self.assertAlmostEqual(result["weights"][1], .8, places=7)
        self.assertLess(result["return_constraint_violation"], 1e-9)
        with self.assertRaisesRegex(ValueError, "infeasible target"):
            native.run("portfolio_optimize", dict(p, target_return=.11))
        with self.assertRaisesRegex(ValueError, "infeasible box"):
            native.run("portfolio_optimize", dict(p, upper_bounds=[.2, .2]))

    def test_regularization_and_nonconvergence_are_explicit(self):
        p = {"covariance": [[.04, 0], [0, .16]], "prior_weights": [.1, .9]}
        free = native.run("portfolio_optimize", p)
        regularized = native.run("portfolio_optimize", dict(p, turnover_penalty=10))
        self.assertLess(regularized["turnover_l1"], free["turnover_l1"])
        unfinished = native.run("portfolio_optimize", dict(p, max_iterations=1))
        self.assertFalse(unfinished["converged"])
        self.assertGreater(unfinished["projected_gradient_residual"], 1e-5)
        with self.assertRaises(ValueError):
            native.run("portfolio_optimize", {"covariance": [[1, 2], [2, 1]]})

    def test_black_litterman_one_asset_bayesian_update(self):
        p = {"covariance": [[.04]], "market_weights": [1], "risk_aversion": 2,
             "tau": .05, "views": [[1]], "view_returns": [.12], "view_uncertainty": [.002]}
        result = native.run("black_litterman", p)
        self.assertAlmostEqual(result["equilibrium_excess_returns"][0], .08)
        self.assertAlmostEqual(result["posterior_excess_returns"][0], .10)
        self.assertAlmostEqual(result["posterior_mean_covariance"][0][0], .001)
        self.assertAlmostEqual(result["posterior_predictive_covariance"][0][0], .041)
        none = native.run("black_litterman", {"covariance": [[.04]], "market_weights": [1], "risk_aversion": 2, "tau": .05})
        self.assertAlmostEqual(none["posterior_excess_returns"][0], .08)
        self.assertAlmostEqual(none["posterior_predictive_covariance"][0][0], .042)

    def test_black_litterman_relative_view_and_covariance_validation(self):
        p = {"covariance": [[.04, .005], [.005, .09]], "market_weights": [.5, .5],
             "views": [[1, -1]], "view_returns": [0], "view_uncertainty": [[.001]]}
        result = native.run("black_litterman", p)
        prior = result["equilibrium_excess_returns"]
        post = result["posterior_excess_returns"]
        self.assertLess(abs(post[0] - post[1]), abs(prior[0] - prior[1]))
        with self.assertRaises(ValueError):
            native.run("black_litterman", dict(p, view_uncertainty=[-1]))
        with self.assertRaises(ValueError):
            native.run("black_litterman", dict(p, covariance=[[1, 1], [1, 1]]))

    def test_hrp_two_asset_inverse_variance_and_permutation(self):
        result = native.run("hrp", {"covariance": [[.04, .01], [.01, .16]]})
        self.assertAlmostEqual(result["weights"][0], .8)
        permuted = native.run("hrp", {"covariance": [[.16, .01], [.01, .04]]})
        self.assertAlmostEqual(permuted["weights"][1], result["weights"][0])
        self.assertEqual(len(result["linkage"]), 1)
        self.assertAlmostEqual(result["linkage"][0][2], math.sqrt((1-.125)/2))
        self.assertAlmostEqual(native.run("hrp", {"covariance": [[.04]]})["weights"][0], 1)

    def test_hrp_four_assets_matches_independent_recursive_reference(self):
        c = [[.04, .025, .001, .002], [.025, .09, .003, .004],
             [.001, .003, .025, .018], [.002, .004, .018, .06]]
        result = native.run("hrp", {"covariance": c})
        self.assertEqual(result["leaf_order"], [2, 3, 0, 1])
        self.assertEqual([row[:2] for row in result["linkage"]], [[2,3],[0,1],[4,5]])
        def cluster(indices):
            w = [1/c[i][i] for i in indices]
            total = sum(w)
            w = [v/total for v in w]
            return sum(w[i]*c[a][b]*w[j] for i,a in enumerate(indices) for j,b in enumerate(indices))
        order = result["leaf_order"]
        weights = [1.] * 4
        def split(indices):
            if len(indices) <= 1:
                return
            left, right = indices[:len(indices)//2], indices[len(indices)//2:]
            share = cluster(right)/(cluster(left)+cluster(right))
            for i in left: weights[i] *= share
            for i in right: weights[i] *= 1-share
            split(left); split(right)
        split(order)
        for a,b in zip(weights, result["weights"]):
            self.assertAlmostEqual(a,b)
        self.assertAlmostEqual(sum(weights),1)
        permutation = [3,1,0,2]
        reordered = [[c[i][j] for j in permutation] for i in permutation]
        changed = native.run("hrp", {"covariance": reordered})
        for position, original in enumerate(permutation):
            self.assertAlmostEqual(changed["weights"][position], result["weights"][original])

    def test_multi_asset_buy_hold_drifts_without_free_rebalances(self):
        p = {"prices": [[100,100],[100,100],[110,90],[121,81]],
             "target_weights": [[.5,.5],None,None,None], "initial_cash":1000,
             "commission_bps":0,"slippage_bps":0}
        result = native.run("multi_asset_backtest",p)
        self.assertEqual(len(result["trades"]),1)
        self.assertEqual(result["trades"][0]["execution_index"],1)
        self.assertAlmostEqual(result["equity_curve"][1],1000)
        self.assertAlmostEqual(result["equity_curve"][2],1000)
        self.assertAlmostEqual(result["final_equity"],1010)
        self.assertAlmostEqual(result["weights"][2][0],.55)
        self.assertAlmostEqual(result["weights"][3][0],605/1010)

    def test_multi_asset_fee_equation_and_liquidation(self):
        p={"prices":[[100],[100],[110],[110]],"target_weights":[[1],None,None,None],
           "initial_cash":1000,"commission_bps":100,"slippage_bps":0,"liquidate_final":True}
        result=native.run("multi_asset_backtest",p)
        after_entry=1000/1.01
        final=after_entry*1.1*.99
        self.assertAlmostEqual(result["equity_curve"][1],after_entry)
        self.assertAlmostEqual(result["final_equity"],final)
        self.assertAlmostEqual(result["cash_curve"][-1],final)
        self.assertAlmostEqual(result["total_cost"],1000-after_entry+after_entry*1.1*.01)
        self.assertEqual(result["trades"][-1]["reason"],"terminal_liquidation")

    def test_publication_delay_and_future_prefix_causality(self):
        p={"prices":[[100],[110],[120],[130],[140]],"target_weights":[[1],None,None,[0],None],
           "availability_indices":[2,1,2,3,4],"commission_bps":0,"slippage_bps":0,"initial_cash":1000}
        result=native.run("multi_asset_backtest",p)
        self.assertEqual(result["equity_curve"][:4],[1000,1000,1000,1000])
        self.assertEqual(result["trades"][0]["execution_index"],3)
        self.assertEqual(result["trades"][0]["available_index"],2)
        self.assertAlmostEqual(result["final_equity"],1000*140/130)
        changed=dict(p,prices=[[100],[110],[120],[130],[300]])
        other=native.run("multi_asset_backtest",changed)
        self.assertEqual(result["equity_curve"][:4],other["equity_curve"][:4])
        with self.assertRaises(ValueError):
            native.run("multi_asset_backtest",dict(p,execution_lag=0))

    def test_explicit_total_loss_delisting_and_no_resurrection(self):
        p={"prices":[[100],[100],[0],[0]],"target_weights":[[1],None,None,None],
           "commission_bps":0,"slippage_bps":0,"initial_cash":1000}
        result=native.run("multi_asset_backtest",p)
        self.assertTrue(result["bankrupt"])
        self.assertEqual(result["equity_curve"],[1000,1000,0,0])
        self.assertEqual(result["returns"],[0,-1,0])
        with self.assertRaises(ValueError):
            native.run("multi_asset_backtest",dict(p,prices=[[100],[100],[0],[1]]))


if __name__ == "__main__":
    unittest.main()
