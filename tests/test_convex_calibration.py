"""HiGHS call-grid fitting, holdout separation and strict native evaluation."""
from copy import deepcopy
import math
import unittest
from unittest.mock import patch

from quantlab import native, solvers


def planted_quotes():
    quotes=[]
    for t in (.25,.5,1.,2.):
        a=.2*math.sqrt(t)
        for x in (.5,.65,.8,1.,1.2,1.35,1.5,1.7):
            distribution=sum(p*max(atom-x,0.) for atom,p in ((0.,.1),(.5,.2),(1.,.4),(1.5,.2),(2.,.1)))
            call=(1-a)*max(1-x,0.)+a*distribution
            price=100*call
            quotes.append({"id":f"{t}/{x}","maturity":t,"forward":100.,"discount_factor":1.,"strike":100*x,
                           "option":"call","bid":max(0.,price-.02),"ask":price+.02,"holdout":x in (.65,1.35)})
    return {"quotes":quotes,"holdout_expiries":[.5]}


@unittest.skipUnless(solvers.dependency_info()["available"],"Native HiGHS runtime is unavailable")
class ConvexCalibrationTests(unittest.TestCase):
    def test_planted_atomic_surface_accepted_with_fixed_holdout_gates(self):
        result=solvers.run("convex_calibrate",planted_quotes())
        self.assertTrue(result["converged"],result["fit"])
        self.assertTrue(result["accepted"],result["fit"])
        self.assertTrue(result["certificate"]["passed"])
        self.assertEqual(result["surface"]["maturities"],[.25,1.,2.])
        self.assertNotIn(.5,result["surface"]["maturities"])
        self.assertEqual(result["surface"]["time_interpolation"],"sqrt_time")
        self.assertEqual(len(result["fit"]["attempts"]),3)
        for stage in result["fit"]["attempts"]:
            self.assertTrue(stage["converged"])
            self.assertLessEqual(stage["dual_stationarity_residual"],1e-7)
        self.assertLessEqual(result["fit"]["floating_feasibility_mix"]["mixing_weight"],1e-5)
        for role in ("training","strike_holdout","whole_expiry_holdout"):
            self.assertLessEqual(result["fit"][role]["spread_rmse"],1)
            self.assertGreaterEqual(result["fit"][role]["within_bid_ask_fraction"],.8)

    def test_heldout_prices_strikes_and_carry_do_not_construct_nodes_or_move_fit(self):
        params=planted_quotes();first=solvers.run("convex_calibrate",params)
        changed=deepcopy(params)
        for quote in changed["quotes"]:
            if quote["holdout"] or quote["maturity"]==.5:
                quote["bid"]*=1.5;quote["ask"]*=1.5
                quote["strike"]*=1.01
                if quote["maturity"]==.5:
                    quote["forward"]*=1.02;quote["discount_factor"]*=.98
        second=solvers.run("convex_calibrate",changed)
        self.assertEqual(first["surface"],second["surface"])
        self.assertEqual(first["fit"]["attempts"],second["fit"]["attempts"])
        self.assertEqual(first["fit"]["training"],second["fit"]["training"])
        self.assertFalse(second["accepted"])

    def test_output_grid_passes_strict_cpp_atomic_evaluator(self):
        if not native.available():self.skipTest("Native evaluator not built")
        result=solvers.run("convex_calibrate",planted_quotes())
        evaluated=native.run("convex_surface",{"surface":result["surface"],"queries":[{"maturity":.5,"forward":100,"discount_factor":1,"strike":100}]})
        self.assertTrue(evaluated["certificate"]["passed"])
        row=evaluated["evaluations"][0]
        self.assertIsNone(row["terminal_density"])
        self.assertAlmostEqual(row["probability_sum"],1,places=10)
        self.assertAlmostEqual(row["normalized_first_moment"],1,places=10)

    def test_observed_expiries_are_a_distinct_fit_not_an_unseen_expiry_claim(self):
        params=planted_quotes();params["holdout_expiries"]=[]
        result=solvers.run("convex_calibrate",params)
        self.assertTrue(result["accepted"])
        self.assertIn(.5,result["surface"]["maturities"])
        self.assertEqual(result["fit"]["whole_expiry_holdout"]["count"],0)
        self.assertIsNone(result["fit"]["whole_expiry_holdout"]["spread_rmse"])

    def test_stage_limit_stays_rejected_without_later_fallback(self):
        from scipy.optimize import OptimizeResult
        failure=OptimizeResult(status=1,success=False,x=None,nit=0,message="Total time limit reached")
        with patch("scipy.optimize.linprog",return_value=failure) as solve:
            result=solvers.run("convex_calibrate",planted_quotes())
        self.assertFalse(result["accepted"])
        self.assertFalse(result["converged"])
        self.assertIsNone(result["surface"])
        self.assertEqual(solve.call_count,1)

    def test_finite_input_schema_and_domain_guards(self):
        cases=[{"unknown":1},{"time_limit":0},{"price_floor":0},{"extrapolation":"flat_forward_variance"},
               {"min_train_within_bid_ask_fraction":1.1},{"max_holdout_spread_rmse":0}]
        for updates in cases:
            with self.subTest(updates=updates),self.assertRaises(ValueError):
                solvers.run("convex_calibrate",{**planted_quotes(),**updates})
        bad=planted_quotes();bad["quotes"][0]["bid"]=math.inf
        with self.assertRaises(ValueError):solvers.run("convex_calibrate",bad)
        bad=planted_quotes();bad["holdout_expiries"]=[2.]
        with self.assertRaisesRegex(ValueError,"above the training domain"):
            solvers.run("convex_calibrate",bad)

    def test_quote_finance_and_native_evaluator_limits_fail_before_solving(self):
        for update in ({"maturity":101},{"forward":1e13},{"strike":1e13},{"discount_factor":101},
                       {"id":""},{"bid":101,"ask":102},{"bid":0,"ask":1}):
            with self.subTest(update=update):
                params=planted_quotes();params["quotes"][0].update(update)
                with self.assertRaises(ValueError):solvers.run("convex_calibrate",params)
        params=planted_quotes();params["holdout_expiries"]=[.5,.5]
        with self.assertRaisesRegex(ValueError,"unique"):
            solvers.run("convex_calibrate",params)
        params=planted_quotes();params["quotes"][3]["forward"]+=1
        with self.assertRaisesRegex(ValueError,"consistent"):
            solvers.run("convex_calibrate",params)
        params=planted_quotes()
        for quote in params["quotes"]:
            if quote["maturity"]==.25 and quote["strike"] not in (50,100):quote["holdout"]=True
        with self.assertRaisesRegex(ValueError,"three distinct"):
            solvers.run("convex_calibrate",params)

    def test_put_premiums_use_explicit_forward_parity_and_preserve_price_units(self):
        params=planted_quotes()
        for quote in params["quotes"]:
            parity=quote["discount_factor"]*(quote["forward"]-quote["strike"])
            quote["option"]="put";quote["bid"]-=parity;quote["ask"]-=parity
        result=solvers.run("convex_calibrate",params)
        self.assertTrue(result["accepted"],result["fit"])
        self.assertTrue(all(row["within_bid_ask"] for row in result["quote_fits"]))

    def test_pinned_runtime_deterministic_replay_and_no_input_mutation(self):
        params=planted_quotes();original=deepcopy(params)
        self.assertEqual(solvers.run("convex_calibrate",params),solvers.run("convex_calibrate",params))
        self.assertEqual(params,original)


if __name__=="__main__":unittest.main()
