"""Published Heston benchmarks, PDE complementarity and exact credit identities."""
import math
import unittest

from quantlab import native


@unittest.skipUnless(native.available(), "Build the C++ core first")
class AdvancedPricingTests(unittest.TestCase):
    def test_heston_alan_lewis_published_prices_and_parity(self):
        # Alan Lewis, FinancePress 2019: dv=(1-4v)dt+sqrt(v)dW.
        p={"spot":100,"rate":.01,"dividend":.02,"maturity":1,"initial_variance":.04,"kappa":4,"theta":.25,"vol_of_vol":1,"rho":-.5}
        for strike,expected in [(80,26.774758743998854),(100,16.070154917028834),(120,9.024913483457836)]:
            with self.subTest(strike=strike):
                call=native.run("heston",dict(p,strike=strike))
                put=native.run("heston",dict(p,strike=strike,option="put"))
                self.assertTrue(call["converged"])
                self.assertAlmostEqual(call["price"],expected,places=7)
                self.assertAlmostEqual(call["price"]-put["price"],100*math.exp(-.02)-strike*math.exp(-.01),places=10)

    def test_heston_deterministic_variance_and_near_zero_vol_of_vol(self):
        p={"spot":110,"strike":100,"rate":.03,"dividend":.01,"maturity":2,"initial_variance":.09,"kappa":1.7,"theta":.04,"vol_of_vol":0,"rho":-.7}
        integrated=.04*2+(.09-.04)*(-math.expm1(-1.7*2))/1.7
        reference=native.run("pricing",{"spot":110,"strike":100,"rate":.03,"dividend":.01,"maturity":2,"volatility":math.sqrt(integrated/2)})
        exact=native.run("heston",p)
        self.assertAlmostEqual(exact["price"],reference["price"],places=11)
        self.assertTrue(exact["deterministic_variance_limit"])
        nearly=native.run("heston",dict(p,vol_of_vol=1e-7))
        self.assertTrue(nearly["converged"])
        self.assertLess(abs(nearly["price"]-reference["price"]),1e-5)

    def test_heston_reports_insufficient_tail_domain_and_feller_failure(self):
        result=native.run("heston",{"spot":100,"strike":100,"rate":.01,"dividend":.02,"maturity":1,"initial_variance":.04,"kappa":4,"theta":.25,"vol_of_vol":1,"rho":-.5,"integration_limit":10,"integration_steps":128,"tolerance":1e-12})
        self.assertFalse(result["converged"])
        self.assertGreater(result["tail_extension_difference"],1e-12)
        failed_feller=native.run("heston",{"kappa":1,"theta":.04,"vol_of_vol":1,"rho":-.7})
        self.assertFalse(failed_feller["feller_condition_satisfied"])

    def test_pde_european_matches_black_scholes_and_greeks(self):
        p={"spot":100,"strike":100,"rate":.05,"dividend":.02,"volatility":.2,"maturity":1,"option":"call"}
        reference=native.run("pricing",p)
        result=native.run("finite_difference",dict(p,american=False,space_steps=400,time_steps=1000,tolerance=.01))
        self.assertTrue(result["converged"])
        self.assertLess(abs(result["price"]-reference["price"]),.01)
        self.assertLess(abs(result["delta"]-reference["delta"]),.002)
        self.assertLess(abs(result["gamma"]-reference["gamma"]),.0002)
        self.assertTrue(result["solver_converged"])

    def test_pde_american_put_matches_crr_and_exercise_constraint(self):
        p={"spot":100,"strike":100,"rate":.05,"dividend":0,"volatility":.2,"maturity":1,"option":"put"}
        tree=native.run("binomial",dict(p,steps=2000,american=True))
        result=native.run("finite_difference",dict(p,american=True,space_steps=300,time_steps=800,tolerance=.02,include_grid=True))
        self.assertTrue(result["converged"])
        self.assertLess(abs(result["price"]-tree["price"]),.015)
        self.assertLess(result["maximum_complementarity_residual"],1e-6)
        for stock,value in zip(result["stock_grid"],result["option_values"]):
            self.assertGreaterEqual(value+1e-9,max(100-stock,0))
        self.assertTrue(any(row["boundary_spot"] is not None for row in result["exercise_boundary"]))

    def test_pde_solver_failure_and_mesh_failure_are_explicit(self):
        limited=native.run("finite_difference",{"option":"put","american":True,"max_iterations":1,"tolerance":1})
        self.assertFalse(limited["solver_converged"])
        self.assertFalse(limited["converged"])
        coarse=native.run("finite_difference",{"american":False,"space_steps":40,"time_steps":20,"tolerance":1e-10})
        self.assertFalse(coarse["converged"])

    def test_pde_deterministic_american_limit(self):
        p={"spot":80,"strike":100,"rate":.1,"volatility":0,"maturity":2,"option":"put","american":True}
        result=native.run("finite_difference",p)
        self.assertAlmostEqual(result["price"],20,places=12)
        self.assertTrue(result["deterministic_limit"])

    def test_credit_flat_hazard_defaultable_zero_coupon_exact(self):
        r=.03;h=.02;t=5;recovery=.4;notional=100
        result=native.run("credit_survival",{"hazard_times":[t],"hazard_rates":[h],"rate":r,"maturity":t,"notional":notional,"recovery_rate":recovery})
        expected=notional*math.exp(-(r+h)*t)+notional*recovery*h/(r+h)*(1-math.exp(-(r+h)*t))
        self.assertAlmostEqual(result["defaultable_bond_pv"],expected,places=10)
        self.assertAlmostEqual(result["survival_probabilities"][0],math.exp(-h*t),places=12)
        no_default=native.run("credit_survival",{"hazard_times":[t],"hazard_rates":[0],"rate":r,"maturity":t})
        self.assertAlmostEqual(no_default["defaultable_bond_pv"],100*math.exp(-r*t),places=10)
        self.assertEqual(no_default["recovery_pv"],0)

    def test_credit_piecewise_hazard_and_discount_segmentation(self):
        p={"hazard_times":[1,3],"hazard_rates":[.01,.03],"curve_times":[1,2,3],"discount_factors":[math.exp(-.02),math.exp(-.02-.04),math.exp(-.02-.04-.01)],"maturity":3,"recovery_rate":.4,"query_times":[0,1,2,3]}
        result=native.run("credit_survival",p)
        self.assertEqual(result["survival_probabilities"][0],1)
        self.assertAlmostEqual(result["survival_probabilities"][-1],math.exp(-.01-.03*2),places=12)
        # Independent sum of exact constant-rate intervals at the union of knots.
        segments=[(0,1,.02,.01),(1,2,.04,.03),(2,3,.01,.03)]
        prior=1.;integral=0
        for start,end,r,h in segments:
            integral+=prior*h*(-math.expm1(-(r+h)*(end-start)))/(r+h)
            prior*=math.exp(-(r+h)*(end-start))
        self.assertAlmostEqual(result["discounted_default_probability"],integral,places=12)

    def test_cds_exact_accrued_premium_and_small_payment_limit(self):
        h=.02;r=.03;t=5;rec=.4;dates=[i/4 for i in range(1,21)]
        p={"hazard_times":[t],"hazard_rates":[h],"rate":r,"maturity":t,"recovery_rate":rec,"cds_payment_times":dates,"cds_accruals":[.25]*20}
        result=native.run("credit_survival",p)
        scheduled=sum(.25*math.exp(-(r+h)*date) for date in dates)
        a=.25;k=r+h
        accrued=sum(math.exp(-k*(date-a))*h*(1-math.exp(-k*a)*(1+k*a))/(k*k) for date in dates)
        protection=(1-rec)*h*(-math.expm1(-k*t))/k
        self.assertAlmostEqual(result["cds_default_accrual_annuity"],accrued,places=11)
        self.assertAlmostEqual(result["cds_par_spread"],protection/(scheduled+accrued),places=12)
        self.assertAlmostEqual(result["cds_protection_buyer_pv"],0,places=10)
        omitted=native.run("credit_survival",dict(p,premium_accrual_on_default=False))
        self.assertEqual(omitted["cds_default_accrual_annuity"],0)
        self.assertGreater(omitted["cds_par_spread"],result["cds_par_spread"])

    def test_advanced_pricing_rejects_invalid_domains(self):
        for method,params in [("heston",{"initial_variance":-.01}),("heston",{"rho":1}),
            ("finite_difference",{"space_steps":41}),("finite_difference",{"omega":2}),
            ("credit_survival",{"hazard_times":[1],"hazard_rates":[-.01],"maturity":1}),
            ("credit_survival",{"hazard_times":[1],"hazard_rates":[.01],"maturity":5})]:
            with self.subTest(method=method),self.assertRaises(ValueError):native.run(method,params)


if __name__ == "__main__":unittest.main()
