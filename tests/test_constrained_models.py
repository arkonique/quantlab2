"""Analytical and independent SLSQP checks of the native convex QP solver."""
import os
from pathlib import Path
import unittest

from quantlab import native


def engine():
    selected = os.environ.get("QUANTLAB_CONSTRAINT_ENGINE")
    return Path(selected).resolve() if selected else native.executable()


def solve(params):
    return native.run("constrained_portfolio", params, engine_path=engine())


@unittest.skipUnless(engine().is_file(), "Build the C++ core first")
class ConstrainedModelsTests(unittest.TestCase):
    def assert_accepted(self, result):
        self.assertTrue(result["converged"], result)
        self.assertTrue(result["feasible"])
        self.assertLess(result["constraint_violation"], 1e-7)
        self.assertLess(result["stationarity_residual"], 1e-7)
        self.assertFalse(result["certificate_available"])

    def test_known_minimum_variance_and_active_box(self):
        p = {"covariance":[[.04,0],[0,.16]],"tolerance":1e-10}
        result = solve(p)
        self.assert_accepted(result)
        self.assertAlmostEqual(result["weights"][0], .8, places=7)
        bounded = solve(dict(p, upper_bounds=[.6,1]))
        self.assert_accepted(bounded)
        self.assertAlmostEqual(bounded["weights"][0], .6, places=7)

    def test_general_exposure_both_sides_and_minimum_return(self):
        p = {"covariance":[[.04,0],[0,.16]],"linear_matrix":[[2,1]],
             "linear_lower":[1.3],"linear_upper":[1.5],"tolerance":1e-10}
        result = solve(p)
        self.assert_accepted(result)
        self.assertAlmostEqual(result["weights"][0], .5, places=7)
        target = solve(dict(p,expected_returns=[.1,0],risk_aversion=1000,target_return=.045))
        self.assert_accepted(target)
        self.assertGreaterEqual(target["expected_return"], .045-1e-8)
        lower = solve(dict(p,linear_lower=[1.9],linear_upper=[None]))
        self.assert_accepted(lower)
        self.assertAlmostEqual(lower["weights"][0], .9, places=7)

    def test_signed_gross_and_net_budget(self):
        result = solve({"covariance":[[.04,0],[0,.04]],"expected_returns":[.1,-.1],
                        "lower_bounds":[-1,-1],"upper_bounds":[1,1],"budget":0,
                        "gross_limit":.6,"tolerance":1e-10})
        self.assert_accepted(result)
        self.assertAlmostEqual(result["weights"][0], .3, places=7)
        self.assertAlmostEqual(result["weights"][1], -.3, places=7)
        self.assertAlmostEqual(result["gross_exposure"], .6, places=7)

    def test_true_l1_turnover_cap_and_cost(self):
        p = {"covariance":[[.04,0],[0,.16]],"prior_weights":[.2,.8],"tolerance":1e-10}
        capped = solve(dict(p,turnover_limit=.2))
        self.assert_accepted(capped)
        self.assertAlmostEqual(capped["weights"][0], .3, places=7)
        self.assertAlmostEqual(capped["l1_turnover"], .2, places=7)
        cost = solve(dict(p,transaction_cost_bps=100))
        self.assert_accepted(cost)
        self.assertAlmostEqual(cost["weights"][0], .7, places=7)
        self.assertAlmostEqual(cost["transaction_cost"], .01, places=7)
        pinned = solve(dict(p,transaction_cost_bps=[1000,1000],turnover_limit=0))
        self.assert_accepted(pinned)
        self.assertAlmostEqual(pinned["weights"][0], .2, places=7)

    def test_infeasibility_and_iteration_limit_are_not_success(self):
        p = {"covariance":[[.04,0],[0,.16]]}
        impossible = solve(dict(p,linear_matrix=[[1,1]],linear_lower=[2],max_iterations=200))
        self.assertFalse(impossible["converged"])
        self.assertFalse(impossible["feasible"])
        self.assertFalse(impossible["certificate_available"])
        self.assertGreater(impossible["constraint_violation"], .1)
        unfinished = solve(dict(p,max_iterations=1,tolerance=1e-10))
        self.assertFalse(unfinished["converged"])
        with self.assertRaisesRegex(ValueError,"infeasible"):
            solve(dict(p,upper_bounds=[.2,.2]))

    def test_invalid_dimensions_covariance_and_missing_prior(self):
        p = {"covariance":[[.04,0],[0,.16]]}
        cases = [{"turnover_limit":.2},{"transaction_cost_bps":10},
                 {"linear_matrix":[[1]]},{"linear_lower":[0]},
                 {"linear_matrix":[[1,1]],"linear_lower":[2],"linear_upper":[1]},
                 {"covariance":[[1,2],[2,1]]},{"gross_limit":.5},
                 {"prior_weights":[101,-100]}]
        for change in cases:
            with self.subTest(change=change), self.assertRaises(ValueError):
                solve(dict(p,**change))

    def test_independent_slsqp_linear_auxiliary_qp_reference(self):
        try:
            import numpy as np
            from scipy.optimize import Bounds, LinearConstraint, minimize
        except ImportError:
            self.skipTest("Optional independent SciPy validation runtime is unavailable")
        rng = np.random.default_rng(317)
        for case in range(8):
            n = 4
            raw = rng.normal(size=(n,n))
            covariance = (raw.T@raw+np.eye(n))*.025
            expected = rng.normal(0,.05,n)
            prior = np.full(n,.25)
            cost = np.array([.0005,.001,.0015,.002])
            matrix = np.array([[1,1,0,0],[1,-1,.5,-.5]])
            lo, hi = [.3,-.15],[.7,.2]
            params = {"covariance":covariance.tolist(),"expected_returns":expected.tolist(),
                      "risk_aversion":2,"lower_bounds":[-.2]*n,"upper_bounds":[.8]*n,
                      "gross_limit":1.2,"prior_weights":prior.tolist(),"turnover_limit":.5,
                      "transaction_cost_bps":(cost*10000).tolist(),"linear_matrix":matrix.tolist(),
                      "linear_lower":lo,"linear_upper":hi,"tolerance":1e-10}
            actual = solve(params)
            self.assert_accepted(actual)
            # Independently formulate a smooth QP on [w, abs(w), abs(w-prior)]
            # with only linear constraints. SLSQP uses no ADMM projections.
            rows, lower, upper = [],[],[]
            def add(row,a,b): rows.append(row);lower.append(a);upper.append(b)
            add(np.r_[np.ones(n),np.zeros(2*n)],1,1)
            add(np.r_[np.zeros(n),np.ones(n),np.zeros(n)],-np.inf,1.2)
            add(np.r_[np.zeros(2*n),np.ones(n)],-np.inf,.5)
            for row,a,b in zip(matrix,lo,hi): add(np.r_[row,np.zeros(2*n)],a,b)
            for i in range(n):
                for sign in (-1,1):
                    row=np.zeros(3*n);row[i]=sign;row[n+i]=-1
                    add(row,-np.inf,0)
                    row=np.zeros(3*n);row[i]=sign;row[2*n+i]=-1
                    add(row,-np.inf,sign*prior[i])
            def objective(x): return x[:n]@covariance@x[:n]-expected@x[:n]+cost@x[2*n:]
            def gradient(x): return np.r_[2*covariance@x[:n]-expected,np.zeros(n),cost]
            rows=np.asarray(rows);lower=np.asarray(lower);upper=np.asarray(upper)
            equality = lower==upper
            constraints = [LinearConstraint(rows[equality],lower[equality],upper[equality]),
                           LinearConstraint(rows[~equality],lower[~equality],upper[~equality])]
            reference = minimize(objective,np.r_[prior,prior,np.zeros(n)],jac=gradient,
                                 bounds=Bounds(np.r_[[-.2]*n,[0]*(2*n)],np.r_[[.8]*n,[np.inf]*(2*n)]),
                                 constraints=constraints,method="SLSQP",options={"ftol":1e-14,"maxiter":1000})
            self.assertTrue(reference.success,reference.message)
            self.assertAlmostEqual(actual["objective"],reference.fun,places=8)
            np.testing.assert_allclose(actual["weights"],reference.x[:n],atol=2e-6)


if __name__ == "__main__":
    unittest.main()
