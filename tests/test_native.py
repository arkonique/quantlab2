"""Analytical and structural numerical checks for the compiled C++ engine."""
import json
import math
import subprocess
import unittest

from quantlab import native


@unittest.skipUnless(native.available(), "C++ core has not been built")
class NativeTests(unittest.TestCase):
    def test_black_scholes_reference_and_parity(self):
        call = native.run("pricing", {})
        put = native.run("pricing", {"option": "put"})
        self.assertAlmostEqual(call["price"], 10.450583572185565, places=10)
        self.assertAlmostEqual(put["price"], 5.573526022256971, places=10)
        self.assertAlmostEqual(call["price"] - put["price"], 100 - 100 * math.exp(-.05), places=10)
        self.assertAlmostEqual(call["delta"], .6368306511756191, places=10)

    def test_dividend_parity_and_greeks_finite_differences(self):
        p = {"spot": 110, "strike": 100, "rate": -.01, "dividend": .025,
             "volatility": .3, "maturity": 1.3}
        base = native.run("pricing", p)
        put = native.run("pricing", dict(p, option="put"))
        self.assertAlmostEqual(base["price"] - put["price"], 110*math.exp(-.025*1.3)-100*math.exp(.01*1.3), places=9)
        h = .001
        high = native.run("pricing", dict(p, spot=p["spot"]+h))["price"]
        low = native.run("pricing", dict(p, spot=p["spot"]-h))["price"]
        self.assertAlmostEqual(base["delta"], (high-low)/(2*h), places=7)
        self.assertAlmostEqual(base["gamma"], (high-2*base["price"]+low)/(h*h), places=6)

    def test_expiry_and_deterministic_limits(self):
        self.assertEqual(native.run("pricing", {"spot": 120, "maturity": 0})["price"], 20)
        result = native.run("pricing", {"volatility": 0})
        self.assertAlmostEqual(result["price"], 100-100*math.exp(-.05))
        self.assertIsNone(result["gamma"])
        self.assertAlmostEqual(native.run("binomial", {"volatility": 0,"american":False})["price"],result["price"],places=9)

    def test_crr_convergence_and_early_exercise(self):
        analytical = native.run("pricing", {})["price"]
        tree = native.run("binomial", {"steps": 1500, "american": False})["price"]
        self.assertLess(abs(tree-analytical), .002)
        params = {"option": "put", "spot": 70, "strike": 100, "rate": .1,"steps":800}
        american = native.run("binomial", dict(params, american=True))["price"]
        european = native.run("binomial", dict(params, american=False))["price"]
        self.assertGreaterEqual(american,30)
        self.assertGreater(american,european)

    def test_implied_vol_round_trip_and_bounds(self):
        price = native.run("pricing", {"volatility": .413,"dividend":.02})["price"]
        iv = native.run("implied_vol", {"price":price,"dividend":.02})
        self.assertAlmostEqual(iv["volatility"], .413, places=10)
        with self.assertRaises(ValueError):
            native.run("implied_vol", {"price": 101})

    def test_antithetic_monte_carlo_reproducibility_and_uncertainty(self):
        a = native.run("monte_carlo", {"paths":200000,"seed":63})
        b = native.run("monte_carlo", {"paths":200000,"seed":63})
        self.assertEqual(a,b)
        self.assertLess(abs(a["price"]-a["analytic_price"]),5*a["standard_error"])
        self.assertGreater(a["standard_error"],0)
        self.assertEqual(a["independent_pairs"],100000)
        flat = native.run("monte_carlo", {"volatility":0,"paths":1000})
        self.assertAlmostEqual(flat["price"],flat["analytic_price"],places=10)
        self.assertEqual(flat["standard_error"],0)

    def test_historical_tail_fractional_mass(self):
        r = native.run("risk", {"returns":[-.1,-.04,.01,.03],"confidence":.625,"periods_per_year":1})
        self.assertAlmostEqual(r["historical_var"],.04)
        self.assertAlmostEqual(r["historical_expected_shortfall"],(.1+.5*.04)/1.5)
        self.assertAlmostEqual(r["max_drawdown"],-.136)
        self.assertAlmostEqual(r["total_return"],.9*.96*1.01*1.03-1)
        self.assertIsNone(native.run("risk",{"returns":[0,0,0]})["sharpe_zero_rf"])

    def test_portfolio_constraints_and_risk_parity(self):
        # Balanced orthogonal centered observations: covariance diag(a,4a).
        data = [[.01,.02],[-.01,.02],[.01,-.02],[-.01,-.02]]
        mv = native.run("portfolio",{"returns":data,"shrinkage":0})
        self.assertTrue(mv["converged"])
        self.assertAlmostEqual(sum(mv["weights"]),1,places=10)
        self.assertAlmostEqual(mv["weights"][0],.8,places=8)
        rp = native.run("portfolio",{"returns":data,"method":"risk_parity","shrinkage":0})
        self.assertAlmostEqual(rp["weights"][0],2/3,places=8)
        self.assertAlmostEqual(rp["risk_contributions"][0],.5,places=8)
        with self.assertRaises(ValueError): native.run("portfolio",{"returns":[[1,2],[2],[3,4]]})

    def test_portfolio_single_asset_rank_deficiency_and_zero_variance(self):
        for method in ("minimum_variance","risk_parity"):
            one = native.run("portfolio",{"returns":[[.01],[-.02],[.03]],"method":method})
            self.assertTrue(one["converged"])
            self.assertEqual(one["weights"],[1])
            self.assertAlmostEqual(one["risk_contributions"][0],1)
            rank_deficient = native.run("portfolio",{"returns":[[.01,.01],[-.02,-.02],[.03,.03]],"method":method,"shrinkage":.1})
            self.assertTrue(rank_deficient["converged"])
            for weight in rank_deficient["weights"]:
                self.assertAlmostEqual(weight,.5)
            with self.assertRaises(ValueError):
                native.run("portfolio",{"returns":[[0,0],[0,0],[0,0]],"method":method})
        perfect_hedge = native.run("portfolio",{"returns":[[.01,-.01],[-.02,.02],[.03,-.03]],"shrinkage":0})
        self.assertEqual(perfect_hedge["weights"],[.5,.5])
        self.assertEqual(perfect_hedge["annualized_volatility"],0)
        self.assertEqual(perfect_hedge["risk_contributions"],[None,None])

    def test_backtest_lags_execution_and_charges_costs(self):
        prices = [100,110,120,130,260,130,140]
        p = {"prices":prices,"fast":1,"slow":2,"commission_bps":0,"slippage_bps":0,"initial_cash":100}
        z = native.run("backtest",p)
        self.assertEqual(z["trades"][0]["signal_index"],1)
        self.assertEqual(z["trades"][0]["index"],2)
        # No exposure to the 100->110 or 110->120 return.
        self.assertEqual(z["equity_curve"][:3],[100,100,100])
        self.assertAlmostEqual(z["equity_curve"][3],100*130/120)
        self.assertEqual(len(z["equity_curve"]),len(prices))
        costly = native.run("backtest",dict(p,commission_bps=10,slippage_bps=5))
        self.assertGreater(costly["total_cost"],0)
        self.assertLess(costly["final_equity"],z["final_equity"])

    def test_backtest_full_accounting_and_future_causality(self):
        params = {"fast":1,"slow":2,"commission_bps":20,"slippage_bps":10,"initial_cash":100}
        prices = [100,110,120,130,140,100,90,110,120]
        result = native.run("backtest",dict(params,prices=prices))
        for i in range(1,len(prices)):
            prior_equity=result["equity_curve"][i-1]
            prior_position=result["positions"][i-1]
            turnover=abs(result["positions"][i]-prior_position)
            gross_equity=prior_equity*(1+prior_position*(prices[i]/prices[i-1]-1))
            expected=gross_equity*(1-.003*turnover)
            self.assertAlmostEqual(result["equity_curve"][i],expected,places=10)
            self.assertAlmostEqual(result["returns"][i-1],expected/prior_equity-1,places=10)
        self.assertAlmostEqual(result["total_cost"],sum(t["cost"] for t in result["trades"]),places=10)
        changed = native.run("backtest",dict(params,prices=prices[:6]+[10,1000,1]))
        self.assertEqual(result["equity_curve"][:6],changed["equity_curve"][:6])
        self.assertEqual(result["positions"][:6],changed["positions"][:6])
        flat = native.run("backtest",dict(params,prices=[100]*10))
        self.assertEqual(flat["trades"],[])
        self.assertEqual(flat["final_equity"],100)

    def test_factor_regression_and_tie_aware_ranks(self):
        z = native.run("factor",{"x":[1,2,2,4,5],"y":[3,5,5,9,11]})
        self.assertAlmostEqual(z["alpha"],1)
        self.assertAlmostEqual(z["beta"],2)
        self.assertAlmostEqual(z["r_squared"],1)
        self.assertAlmostEqual(z["spearman_ic"],1)
        with self.assertRaises(ValueError): native.run("factor",{"x":[1,1,1],"y":[1,2,3]})
        constant_y = native.run("factor",{"x":[1,2,3],"y":[2,2,2]})
        self.assertIsNone(constant_y["pearson_ic"])
        self.assertIsNone(constant_y["spearman_ic"])

    def test_event_study_cross_section_and_cumulative_covariance(self):
        result = native.run("event_study",{"abnormal_returns":[[.01,.02,-.01],[.03,0,.01],[.02,.01,0]],"event_offset":1})
        self.assertEqual(result["offsets"],[-1,0,1])
        for actual,expected in zip(result["aar"],[.02,.01,0]): self.assertAlmostEqual(actual,expected)
        for actual,expected in zip(result["car"],[.02,.03,.03]): self.assertAlmostEqual(actual,expected)
        se=.01/math.sqrt(3)
        self.assertAlmostEqual(result["aar_standard_errors"][0],se)
        self.assertAlmostEqual(result["aar_t_statistics"][0],.02/se)
        self.assertAlmostEqual(result["aar_confidence_intervals"][0][1],.02+1.959963984540054*se)
        # Event cumulative values at day 0 are all .03; temporal covariance cancels variance.
        self.assertAlmostEqual(result["car_standard_errors"][1],0,places=15)
        self.assertIsNone(result["car_t_statistics"][1])
        self.assertEqual(result["event_count"],3)

    def test_event_study_one_column_and_invalid_inputs(self):
        result = native.run("event_study",{"abnormal_returns":[[.01],[.03]],"event_offset":0})
        self.assertEqual(result["offsets"],[0])
        self.assertAlmostEqual(result["aar"][0],.02)
        self.assertEqual(result["car"],result["aar"])
        for params in ({"abnormal_returns":[[.1]]},
                       {"abnormal_returns":[[.1],[.2,.3]]},
                       {"abnormal_returns":[[.1],[.2]],"event_offset":1},
                       {"abnormal_returns":[[.1],[.2]],"confidence":0}):
            with self.subTest(params=params), self.assertRaises(ValueError): native.run("event_study",params)

    def test_walk_forward_fold_accounting_and_cash_boundaries(self):
        prices=list(range(100,113))
        result=native.run("walk_forward",{"prices":prices,"train_size":4,"test_size":3,"fast_windows":[1],"slow_windows":[2],"commission_bps":20,"slippage_bps":10,"initial_cash":100})
        self.assertEqual(len(result["folds"]),3)
        self.assertEqual(result["price_indices"],list(range(3,13)))
        self.assertEqual(result["positions"],[0,1,1,0,1,1,0,1,1,0])
        expected=100*(106/104)*(109/107)*(112/110)*(.997**6)
        self.assertAlmostEqual(result["final_equity"],expected,places=10)
        self.assertAlmostEqual(result["total_return"],expected/100-1,places=10)
        self.assertEqual([t["index"] for t in result["trades"]],[4,6,7,9,10,12])
        self.assertEqual([t["reason"] for t in result["trades"]],["prior_close_signal","fold_liquidation"]*3)
        self.assertAlmostEqual(result["total_cost"],sum(t["cost"] for t in result["trades"]),places=10)
        for j,fold in enumerate(result["folds"]):
            self.assertEqual(fold["train_end"],fold["test_start"])
            self.assertEqual(fold["train_start"],fold["test_start"]-4)
            self.assertEqual(fold["test_end"]-fold["test_start"],3)
            if j: self.assertEqual(fold["test_start"],result["folds"][j-1]["test_end"])
        for i,ret in enumerate(result["returns"]):
            self.assertAlmostEqual(result["equity_curve"][i]*(1+ret),result["equity_curve"][i+1],places=10)

    def test_walk_forward_never_selects_using_test_and_prefix_is_causal(self):
        prices=[100,103,101,105,108,104,102,107,110,115,109,104,101,106,114,120,116,110,117,122,118,125,121,130]
        params={"prices":prices,"train_size":8,"test_size":4,"fast_windows":[1,2],"slow_windows":[3,5],"commission_bps":1,"slippage_bps":1}
        base=native.run("walk_forward",params)
        # Independently calculated training scores for this eight-close fixture:
        # (1,3)=-8.76204717; (1,5)=-6.07187490; (2,3)=5.75620812; (2,5)=3.18290562.
        self.assertEqual((base["folds"][0]["fast"],base["folds"][0]["slow"]),(2,3))
        self.assertAlmostEqual(base["folds"][0]["train_sharpe_zero_rf"],5.756208123372336,places=10)
        modified=prices[:8]+[float(500 if i%2 else 2) for i in range(8,len(prices))]
        changed=native.run("walk_forward",dict(params,prices=modified))
        for key in ("fast","slow","train_sharpe_zero_rf"):
            self.assertEqual(base["folds"][0][key],changed["folds"][0][key])
        appended=native.run("walk_forward",dict(params,prices=prices+[2,1000,3,2000]))
        self.assertEqual(base["equity_curve"],appended["equity_curve"][:len(base["equity_curve"])])
        self.assertEqual(base["folds"],appended["folds"][:len(base["folds"])])

    def test_walk_forward_flat_history_and_short_last_fold(self):
        result=native.run("walk_forward",{"prices":[100]*15,"train_size":6,"test_size":4,"fast_windows":[1,2],"slow_windows":[3,4]})
        self.assertEqual(len(result["folds"]),3)
        self.assertEqual(result["folds"][-1]["test_end"]-result["folds"][-1]["test_start"],1)
        self.assertEqual(result["trades"],[])
        self.assertEqual(result["final_equity"],100000)
        for fold in result["folds"]:
            self.assertIsNone(fold["train_sharpe_zero_rf"])
            self.assertFalse(fold["training_score_estimable"])
            self.assertEqual((fold["fast"],fold["slow"]),(1,3))

    def test_walk_forward_rejects_invalid_windows_and_folds(self):
        p={"prices":list(range(100,120)),"train_size":8,"test_size":4,"fast_windows":[1],"slow_windows":[3]}
        for change in ({"train_size":20},{"test_size":1},{"fast_windows":[4],"slow_windows":[3]},
                       {"slow_windows":[8]},{"fast_windows":[1.5]},{"commission_bps":-1}):
            with self.subTest(change=change),self.assertRaises(ValueError): native.run("walk_forward",dict(p,**change))

    def test_invalid_parameters_are_rejected(self):
        for method,params in [("pricing",{"spot":-1}), ("pricing",{"spot_price":100}), ("pricing",{"option":"bogus"}),
                              ("binomial",{"steps":50000}), ("monte_carlo",{"paths":101}),
                              ("risk",{"returns":[.01,float("nan")]}),
                              ("risk",{"returns":[-.01,-1.1]}),
                              ("risk",{"returns":[1e300,1e300]}),
                              ("risk",{"returns":[.01,.02],"confidence":-.95}),
                              ("risk",{"returns":[.01,.02],"confidence":1}),
                              ("risk",{"returns":[.01,.02],"periods_per_year":0}),
                              ("portfolio",{"returns":[[.01],[.02],[.03]],"shrinkage":-1}),
                              ("backtest",{"prices":[1,0,2]})]:
            with self.subTest(method=method,params=params), self.assertRaises(ValueError):
                native.run(method,params)

    def test_transport_rejects_malformed_and_duplicate_json(self):
        for data in ['{"method":"pricing","params":{"spot":NaN}}',
                     '{"method":"pricing","method":"risk"}',
                     '{"method":"pricing"} trailing']:
            proc = subprocess.run([str(native.executable())],input=data,text=True,capture_output=True)
            self.assertEqual(proc.returncode,2)
            self.assertIn("error",json.loads(proc.stdout))


if __name__ == "__main__":
    unittest.main()
