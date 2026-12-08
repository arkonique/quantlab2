"""Analytical multi-period finance, exact first fills and rejection gates."""
from copy import deepcopy
from decimal import Decimal, localcontext
import unittest
from quantlab import native


def period(mean=.02,variance=.04,**changes):
    return {"date":"2027-01-01","expected_returns":[mean],"covariance":[[variance]],**changes}


@unittest.skipUnless(native.available(),"Build the C++ core")
class PlanningNativeTests(unittest.TestCase):
    def solve(self,**changes):
        params={"asset_ids":["A"],"positions":{},"prices":{"A":100},"cash":1000,
            "periods":[period()],"terminal_date":"2027-02-01","risk_aversion":1,"tolerance":1e-10}
        params.update(changes);return native.run("multi_period_portfolio",params)

    def accepted(self,result):
        self.assertTrue(result["accepted"],result)
        self.assertTrue(result["converged"])
        self.assertEqual(result["status"],"solved")
        self.assertTrue(result["reconciliation"]["passed"])
        self.assertFalse(result["solver_diagnostics"]["certificate_available"])
        self.assertLess(result["reconciliation"]["canonical_primal_residual"],1e-7)
        self.assertLess(result["reconciliation"]["canonical_stationarity_residual"],1e-7)
        for row in result["periods"]:
            self.assertGreaterEqual(row["cash_before_trade"],0)
            self.assertGreaterEqual(row["cash_after"],row["required_cash_floor"])

    def test_one_period_analytical_cash_asset_mean_variance(self):
        result=self.solve();self.accepted(result)
        self.assertAlmostEqual(result["periods"][0]["holdings"]["A"],500,places=6)
        self.assertAlmostEqual(result["forecast_terminal_equity"],1010,places=7)
        self.assertAlmostEqual(result["risk_penalty"],.005,places=10)
        self.assertAlmostEqual(result["objective"],-1.005,places=10)

    def test_buy_proportional_slippage_commission_closed_form(self):
        result=self.solve(commission_bps=10,slippage_bps=20);self.accepted(result)
        k=.002+.001*1.002;expected=(.02-k)/.04*1000
        self.assertAlmostEqual(result["periods"][0]["holdings"]["A"],expected,places=6)
        self.assertAlmostEqual(result["forecast_total_cost"],expected*k,places=7)

    def test_sell_cost_and_initial_held_position_closed_form(self):
        result=self.solve(positions={"A":8},cash=200,periods=[period(mean=.01)],commission_bps=10,slippage_bps=20)
        self.accepted(result);k=.002+.001*.998;expected=(.01+k)/.04*1000
        self.assertAlmostEqual(result["periods"][0]["holdings"]["A"],expected,places=6)
        self.assertAlmostEqual(result["forecast_total_cost"],(800-expected)*k,places=7)

    def test_cost_no_trade_band_preserves_existing_holdings(self):
        result=self.solve(positions={"A":5},cash=500,commission_bps=20,slippage_bps=20)
        self.accepted(result)
        self.assertAlmostEqual(result["periods"][0]["holdings"]["A"],500,places=6)
        self.assertAlmostEqual(result["forecast_total_cost"],0,places=7)

    def test_zero_covariance_cash_limited_position_has_exact_postcost_fills(self):
        result=self.solve(periods=[period(.2,0)],commission_bps=10,slippage_bps=20)
        self.accepted(result);k=.002+.001*1.002;expected=1000/(1+k)
        self.assertAlmostEqual(result["periods"][0]["holdings"]["A"],expected,places=6)
        self.assertGreaterEqual(result["first_step"]["rebalance_result"]["cash_after"],0)

    def test_negative_forecast_and_positive_cost_do_not_burn_cash(self):
        result=self.solve(periods=[period(-.1,.04)],commission_bps=50,slippage_bps=50)
        self.accepted(result)
        self.assertAlmostEqual(result["forecast_total_cost"],0,places=6)
        self.assertAlmostEqual(result["forecast_terminal_equity"],1000,places=6)
        self.assertLess(result["normalized_cost_slack"],1e-9)

    def test_hard_minimum_holding_cannot_be_evaded_by_cost_slack(self):
        result=self.solve(periods=[period(-.1,.04,lower_bounds=[.2])],risk_aversion=100,commission_bps=50,slippage_bps=50)
        self.accepted(result);row=result["periods"][0]
        self.assertAlmostEqual(row["holdings"]["A"],200,places=5)
        self.assertAlmostEqual(row["execution_cost"],200*(.005+.005*1.005),places=6)
        self.assertLess(result["normalized_cost_slack"],1e-9)

    def test_two_period_no_cost_analytic_holdings_have_drift_between_dates(self):
        result=self.solve(periods=[period(),period(.01,.04,date="2027-02-01")],terminal_date="2027-03-01")
        self.accepted(result);first,last=result["periods"]
        self.assertAlmostEqual(first["holdings"]["A"],500,places=5)
        self.assertAlmostEqual(last["pretrade_holdings"]["A"],510,places=5)
        self.assertAlmostEqual(last["holdings"]["A"],250,places=5)
        self.assertAlmostEqual(result["forecast_terminal_equity"],1012.5,places=6)

    def test_announced_withdrawal_requires_cash_before_later_trading(self):
        result=self.solve(periods=[period(.2,0),period(.1,0,date="2027-02-01",cash_flow=-800)],terminal_date="2027-03-01")
        self.accepted(result)
        self.assertGreaterEqual(result["periods"][0]["cash_after"],800)
        self.assertLessEqual(result["periods"][0]["holdings"]["A"],200+1e-6)
        self.assertGreaterEqual(result["periods"][1]["cash_before_trade"],0)
        self.assertEqual(result["forecast_total_cash_flows"],-800)

    def test_future_deposit_never_finances_first_step(self):
        result=self.solve(periods=[period(.2,0),period(.1,0,date="2027-02-01",cash_flow=1000,upper_bounds=[2])],terminal_date="2027-03-01")
        self.accepted(result)
        self.assertLessEqual(result["periods"][0]["holdings"]["A"],1000+1e-6)
        self.assertLessEqual(result["first_step"]["rebalance_result"]["equity_after"],1000)
        self.assertEqual(result["forecast_total_cash_flows"],1000)

    def test_cash_return_is_in_terminal_wealth_objective(self):
        result=self.solve(periods=[period(.005,0,cash_return=.01)],commission_bps=5)
        self.accepted(result)
        self.assertAlmostEqual(result["periods"][0]["holdings"]["A"],0,places=5)
        self.assertAlmostEqual(result["forecast_terminal_equity"],1010,places=6)

    def test_turnover_and_linear_exposure_are_initial_nav_fractions(self):
        result=self.solve(asset_ids=["A","B"],prices={"A":100,"B":50},periods=[{
            "date":"2027-01-01","expected_returns":[.05,.03],"covariance":[[.04,0],[0,.04]],
            "turnover_limit":.4,"linear_matrix":[[1,0]],"linear_lower":[0],"linear_upper":[.25]}])
        self.accepted(result);row=result["periods"][0]
        self.assertAlmostEqual(row["holdings"]["A"],250,places=4)
        self.assertAlmostEqual(row["holdings"]["B"],150,places=4)
        self.assertAlmostEqual(row["turnover_fraction"],.4,places=7)

    def test_exact_first_native_rebalance_and_independent_paper_account_replay(self):
        result=self.solve(positions={"A":5},cash=500,commission_bps=10,slippage_bps=20)
        self.accepted(result);first=result["first_step"]
        self.assertEqual(native.run("paper_rebalance",first["rebalance_params"]),first["rebalance_result"])
        events=[{"type":"fill","symbol":"A","quantity":5,"price":100},*first["rebalance_result"]["events"]]
        state=native.run("paper_portfolio",{"initial_cash":1000,"events":events,"marks":{"A":100}})
        self.assertAlmostEqual(state["cash"],first["rebalance_result"]["cash_after"],places=8)
        self.assertAlmostEqual(state["equity"],first["rebalance_result"]["equity_after"],places=8)

    def test_full_projected_cash_withdrawal_can_leave_zero_future_nav(self):
        result=self.solve(periods=[period(-.1,0),period(-.1,0,date="2027-02-01",cash_flow=-1000)],terminal_date="2027-03-01",commission_bps=10)
        self.accepted(result)
        self.assertAlmostEqual(result["forecast_terminal_equity"],0,places=5)

    def test_later_projected_deposit_reseeds_after_zero_nav(self):
        result=self.solve(periods=[period(-.1,0),period(-.1,0,date="2027-02-01",cash_flow=-1000),
            period(.02,.04,date="2027-03-01",cash_flow=500)],terminal_date="2027-04-01",commission_bps=10)
        self.accepted(result)
        self.assertAlmostEqual(result["periods"][1]["equity_after"],0,places=5)
        self.assertGreater(result["periods"][2]["holdings"]["A"],0)
        self.assertGreater(result["forecast_terminal_equity"],500)

    def test_zero_cost_degenerate_round_trips_are_canonicalized_without_cash_burn(self):
        result=self.solve(periods=[period(0,0),period(0,0,date="2027-02-01")],terminal_date="2027-03-01")
        self.accepted(result)
        self.assertEqual(result["forecast_total_cost"],0)
        self.assertAlmostEqual(result["forecast_terminal_equity"],1000,places=6)
        self.assertEqual(result["normalized_cost_slack"],0)

    def test_maximum_native_shape_is_bounded_and_iteration_limit_stays_rejected(self):
        ids=["A"+str(i) for i in range(12)]
        forecasts=[{"date":f"2027-{i+1:02d}-01","expected_returns":[.01]*12,
            "covariance":[[.01 if row==col else 0 for col in range(12)] for row in range(12)]} for i in range(8)]
        result=self.solve(asset_ids=ids,prices={key:100 for key in ids},periods=forecasts,terminal_date="2027-09-01",max_iterations=1)
        self.assertFalse(result["accepted"])
        self.assertEqual(result["solver_diagnostics"]["variables"],296)
        self.assertIsNone(result["first_step"])

    def test_independent_slsqp_and_holdings_only_sign_regions(self):
        try:import scipy
        except ImportError:self.skipTest("Optional independent SciPy validation runtime unavailable")
        import random
        from scripts.validate_planning_reference import random_case,qp_reference,sign_branch_reference
        params=random_case(random.Random(791),0,n=2,horizon=2)
        actual=native.run("multi_period_portfolio",params);self.accepted(actual)
        self.assertAlmostEqual(actual["objective"],qp_reference(params)["objective"],places=7)
        self.assertAlmostEqual(actual["objective"],sign_branch_reference(params)["objective"],places=7)

    def test_decimal_stage_cash_and_terminal_conservation(self):
        params=next(x for x in native.definitions() if x["id"]=="multi_period_portfolio")["sample_params"]
        result=native.run("multi_period_portfolio",params);self.accepted(result)
        with localcontext() as context:
            context.prec=50;D=lambda value:Decimal(str(value));cash=D(params["cash"]);held={key:D(0) for key in params["asset_ids"]}
            c=D(params["commission_bps"])/10000;s=D(params["slippage_bps"])/10000
            for row,forecast in zip(result["periods"],params["periods"]):
                cash+=D(forecast.get("cash_flow",0));cost=D(0)
                for key in held:
                    after=D(row["holdings"][key]);delta=after-held[key];cost+=abs(delta)*(s+c*(1+s if delta>=0 else 1-s));cash-=delta;held[key]=after
                cash-=cost;self.assertAlmostEqual(float(cash),row["cash_after"],places=7)
                cash*=1+D(forecast.get("cash_return",0))
                for key,mean in zip(params["asset_ids"],forecast["expected_returns"]):held[key]*=1+D(mean)
            self.assertAlmostEqual(float(cash+sum(held.values())),result["forecast_terminal_equity"],places=7)

    def test_iteration_limit_and_infeasible_withdrawal_expose_no_first_step(self):
        unfinished=self.solve(max_iterations=1)
        self.assertFalse(unfinished["accepted"]);self.assertIsNone(unfinished["first_step"])
        impossible=self.solve(periods=[period(),period(date="2027-02-01",cash_flow=-2000)],terminal_date="2027-03-01",max_iterations=2000)
        self.assertFalse(impossible["accepted"]);self.assertIsNone(impossible["first_step"])
        self.assertFalse(impossible["solver_diagnostics"]["certificate_available"])

    def test_strict_shape_covariance_dates_and_execution_policy(self):
        changes=[{"fixed_fee":1},{"allow_fractional":False},{"asset_ids":["A","A"]},
            {"positions":{"MISSING":1}},{"prices":{"A":100,"EXTRA":1}},
            {"periods":[period(cash_flow=1)]},{"periods":[period(date="2027-02-30")]},
            {"terminal_date":"2027-01-01"},{"periods":[{**period(),"cash_upper":1}]}]
        # Deliberately unknown fields are data rather than accepted constraints.
        changes.extend([{"periods":[period(mean=-1)]},{"periods":[period(cash_return=-1)]},
            {"periods":[period(variance=-1)]},{"periods":[period(variance=0,covariance=[[.1,0],[0,.1]])]}])
        for change in changes:
            with self.subTest(change=change),self.assertRaises(ValueError):self.solve(**change)
        with self.assertRaises(ValueError):self.solve(asset_ids=["A","B"],prices={"A":1,"B":1},periods=[{
            "date":"2027-01-01","expected_returns":[.1,.1],"covariance":[[1,2],[2,1]]}])


if __name__=="__main__":unittest.main()
