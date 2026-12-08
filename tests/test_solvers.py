import unittest
from unittest.mock import patch

from quantlab import solvers


@unittest.skipUnless(solvers.dependency_info()["available"],"Pinned native HiGHS solver runtime is unavailable")
class SolverTests(unittest.TestCase):
    def test_one_asset_exact_fractional_tail_mass(self):
        result=solvers.run("cvar_optimize",{"scenarios":[[-.1],[-.04],[.01],[.03]],"confidence":.625,"expected_returns":[0]})
        self.assertTrue(result["converged"])
        self.assertAlmostEqual(result["weights"][0],1)
        self.assertAlmostEqual(result["scenario_var"],.04)
        self.assertAlmostEqual(result["scenario_cvar"],(.1+.5*.04)/1.5)
        self.assertAlmostEqual(result["objective"],result["scenario_cvar"])
        self.assertLess(result["dual_stationarity_residual"],1e-8)

    def test_two_asset_minimax_closed_form(self):
        result=solvers.run("cvar_optimize",{"scenarios":[[-.2,0],[0,-.1]],"confidence":.5,"expected_returns":[0,0]})
        self.assertTrue(result["converged"])
        self.assertAlmostEqual(result["weights"][0],1/3)
        self.assertAlmostEqual(result["weights"][1],2/3)
        self.assertAlmostEqual(result["scenario_cvar"],.2/3)

    def test_signed_gross_and_hard_l1_turnover(self):
        result=solvers.run("cvar_optimize",{"scenarios":[[.01,-.01],[-.01,.01]],"expected_returns":[.1,-.1],"risk_aversion":.01,"budget":0,"lower_bounds":[-1,-1],"upper_bounds":[1,1],"gross_limit":1,"prior_weights":[0,0],"turnover_limit":.6})
        self.assertTrue(result["converged"])
        self.assertAlmostEqual(result["weights"][0],.3)
        self.assertAlmostEqual(result["weights"][1],-.3)
        self.assertAlmostEqual(result["l1_turnover"],.6)
        self.assertAlmostEqual(result["gross_exposure"],.6)

    def test_linear_exposure_and_cost_constraints(self):
        p={"scenarios":[[0,0],[0,0]],"expected_returns":[.05,.01],"linear_matrix":[[1,0]],"linear_lower":[None],"linear_upper":[.2]}
        result=solvers.run("cvar_optimize",p)
        self.assertTrue(result["converged"])
        self.assertAlmostEqual(result["weights"][0],.2)
        costly=solvers.run("cvar_optimize",dict(p,prior_weights=[0,1],transaction_cost_bps=1000))
        self.assertTrue(costly["converged"])
        self.assertAlmostEqual(costly["weights"][0],0)

    def test_infeasible_has_no_fabricated_solution_or_certificate(self):
        result=solvers.run("cvar_optimize",{"scenarios":[[.01,.02],[-.01,-.02]],"expected_returns":[.01,.02],"target_return":.1})
        self.assertEqual(result["status"],"infeasible")
        self.assertFalse(result["converged"])
        self.assertFalse(result["certificate_available"])
        self.assertIsNone(result["weights"])

    def test_weighted_scenario_tail(self):
        result=solvers.run("cvar_optimize",{"scenarios":[[-.1],[-.04],[.02]],"scenario_probabilities":[.1,.2,.7],"expected_returns":[0],"confidence":.8})
        self.assertTrue(result["converged"])
        self.assertAlmostEqual(result["scenario_cvar"],(.1*.1+.1*.04)/.2)
        self.assertLess(result["primal_residual"],1e-8)
        self.assertLess(result["complementarity_residual"],1e-8)

    def test_solver_input_validation(self):
        for p in [{"scenarios":[[0],[0]],"confidence":1},{"scenarios":[[0],[0]],"turnover_limit":.2},{"scenarios":[[0],[0]],"scenario_probabilities":[.2,.2]},{"scenarios":[[0],[0]],"linear_matrix":[[1,2]]},{"scenarios":[[0],[0]],"unknown":1},{"scenarios":[[10**1000],[0]]}]:
            with self.assertRaises(ValueError):solvers.run("cvar_optimize",p)

    def test_native_runtime_identity_and_deterministic_result(self):
        info=solvers.dependency_info()
        self.assertEqual(len(info["adapter_sha256"]),64)
        self.assertEqual(len(info["native_runtime_sha256"]),64)
        self.assertTrue(info["python_version"])
        p={"scenarios":[[-.1],[.1]],"expected_returns":[0]}
        self.assertEqual(solvers.run("cvar_optimize",p),solvers.run("cvar_optimize",p))

    def test_partial_solution_without_duals_remains_unaccepted(self):
        import numpy as np
        from scipy.optimize import OptimizeResult
        unavailable=OptimizeResult(marginals=None,residual=None)
        partial=OptimizeResult(x=np.array([1,1,1,.1,0,0]),status=1,success=False,message="Time limit",
                               nit=3,fun=.1,ineqlin=unavailable,eqlin=unavailable,lower=unavailable,upper=unavailable)
        with patch("scipy.optimize.linprog",return_value=partial):
            result=solvers.run("cvar_optimize",{"scenarios":[[-.1],[.1]],"expected_returns":[0]})
        self.assertEqual(result["status"],"limit_reached")
        self.assertFalse(result["converged"])
        self.assertIsNone(result["dual_stationarity_residual"])
        self.assertIsNone(result["complementarity_residual"])

    def test_native_model_error_is_not_labeled_infeasible(self):
        from scipy.optimize import OptimizeResult
        failure=OptimizeResult(x=None,status=2,success=False,message="(HiGHS Status 2: Model error)",nit=0)
        with patch("scipy.optimize.linprog",return_value=failure):
            result=solvers.run("cvar_optimize",{"scenarios":[[-.1],[.1]]})
        self.assertEqual(result["solver_status"],2)
        self.assertEqual(result["highs_status"],2)
        self.assertEqual(result["status"],"solver_error")
        self.assertFalse(result["converged"])


if __name__=="__main__":unittest.main()
