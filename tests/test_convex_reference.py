"""Independent atomic-payoff references for the global convex-call surface."""
import importlib.util
import math
import unittest

from quantlab import native
from scripts import validate_convex_surfaces as ref

SCIPY_AVAILABLE=importlib.util.find_spec("scipy") is not None
NATIVE_AVAILABLE=native.available() and any(item["id"]=="convex_surface" for item in native.definitions())


class AtomicPayoffReferenceTests(unittest.TestCase):
    def test_planted_distribution_mass_mean_and_put_call_parity(self):
        for t in (0.,1e-8,.125,.25,.5625,1.,3.,4.,100.):
            probabilities=ref.marginal(t)
            self.assertAlmostEqual(math.fsum(probabilities),1.,places=14)
            self.assertAlmostEqual(math.fsum(x*p for x,p in zip(ref.SUPPORT,probabilities)),1.,places=14)
            self.assertTrue(all(p>=0 for p in probabilities))
            for strike in (10.,50.,100.,150.,250.):
                call=ref.payoff(100.,strike,.97,t)
                put=ref.payoff(100.,strike,.97,t,"put")
                self.assertAlmostEqual(call-put,.97*(100-strike),places=12)

    def test_reference_normalized_calls_are_ordered_at_every_strike(self):
        for x in (.01,.33,.5,.87,1.,1.33,2.,8.):
            prices=[ref.payoff(1.,x,1.,t) for t in (0.,.01,.25,.5625,1.,2.,4.,40.)]
            self.assertTrue(all(a<=b+1e-14 for a,b in zip(prices,prices[1:])))

    def test_sqrt_origin_has_finite_atm_volatility_limit(self):
        # C_ATM/F ~ sigma*sqrt(T)/sqrt(2*pi); the planted short-end
        # mixture has exactly constant C_ATM/sqrt(T), unlike linear-T mixing.
        normalized=[ref.payoff(1.,1.,1.,t)/math.sqrt(t) for t in (1e-12,1e-8,1e-4,.01)]
        for value in normalized:self.assertAlmostEqual(value,normalized[0],places=14)
        self.assertGreater(math.sqrt(2*math.pi)*normalized[0],0.)


@unittest.skipUnless(NATIVE_AVAILABLE,"Build the native convex surface method")
class NativeAtomicReferenceTests(unittest.TestCase):
    def evaluate(self,t,x,option="call",surface=None):
        return native.run("convex_surface",{"surface":surface or ref.planted_surface(),"queries":[{"maturity":t,"forward":100.,"discount_factor":.97,"strike":100*x,"option":option}]})["evaluations"][0]

    def test_native_prices_match_direct_atomic_payoffs(self):
        for t in (0.,.1,.25,.5625,1.,3.,8.):
            for x in (.1,.4,.5,.9,1.,1.25,2.,5.):
                row=self.evaluate(t,x)
                self.assertAlmostEqual(row["price"],ref.payoff(100.,100*x,.97,t),places=11)
                self.assertAlmostEqual(row["probability_sum"],1.,places=14)
                self.assertAlmostEqual(row["normalized_first_moment"],1.,places=14)
                self.assertIsNone(row["terminal_density"])
                self.assertEqual(row["continuous_density"],0.)

    def test_returned_atoms_reprice_both_option_payoffs(self):
        for option in ("call","put"):
            row=self.evaluate(.5625,.8,option)
            expected=.97*math.fsum(atom["probability"]*max((atom["terminal_underlying"]-80.)*(1 if option=="call" else -1),0.) for atom in row["atoms"])
            self.assertAlmostEqual(row["price"],expected,places=12)
            self.assertTrue(any(atom["terminal_underlying"]==0 and atom["probability"]>0 for atom in row["atoms"]))

    def test_atom_digital_and_delta_jumps_have_correct_units(self):
        row=self.evaluate(1.,1.)
        atom=ref.marginal(1.)[ref.SUPPORT.index(1.)]
        self.assertAlmostEqual(row["digital_call_probability_greater_equal"]-row["digital_call_probability_strict"],atom,places=14)
        self.assertAlmostEqual(row["strike_delta_right"]-row["strike_delta_left"],.97*atom,places=14)
        self.assertAlmostEqual(row["forward_delta_right_frozen_surface"]-row["forward_delta_left_frozen_surface"],.97*atom,places=14)
        self.assertAlmostEqual(row["discounted_strike_gamma_measure_mass"],.97*atom,places=14)
        self.assertAlmostEqual(row["forward_gamma_measure_mass"],.97*atom,places=14)
        self.assertIsNone(row["strike_gamma"])
        self.assertIsNone(row["forward_gamma_frozen_surface"])

    def test_nonatom_greeks_match_independent_payoff_repricing(self):
        t,f,k,d,h=.5625,100.,83.,.97,.001
        row=self.evaluate(t,k/f)
        value=ref.payoff(f,k,d,t)
        strike_delta=(ref.payoff(f,k+h,d,t)-ref.payoff(f,k-h,d,t))/(2*h)
        forward_delta=(ref.payoff(f+h,k,d,t)-ref.payoff(f-h,k,d,t))/(2*h)
        self.assertAlmostEqual(row["strike_delta_right"],strike_delta,places=8)
        self.assertAlmostEqual(row["forward_delta_right_frozen_surface"],forward_delta,places=8)
        self.assertEqual(row["strike_gamma"],0)
        self.assertEqual(row["forward_gamma_frozen_surface"],0)
        self.assertGreater(value,0)

    def test_time_knots_report_distinct_sided_derivatives(self):
        t,x,h=1.,1.15,1e-7
        row=self.evaluate(t,x)
        left=(row["price"]-ref.payoff(100.,115.,.97,t-h))/h
        right=(ref.payoff(100.,115.,.97,t+h)-row["price"])/h
        self.assertAlmostEqual(row["price_maturity_derivative_left_frozen_carry"],left,places=5)
        self.assertAlmostEqual(row["price_maturity_derivative_right_frozen_carry"],right,places=5)
        self.assertGreater(abs(left-right),.1)
        zero=self.evaluate(0.,x)
        self.assertIsNone(zero["implied_volatility"])
        self.assertIsNone(zero["price_maturity_derivative_right_frozen_carry"])

    def test_finite_support_and_maturity_policy_are_explicit(self):
        row=self.evaluate(8.,4.)
        self.assertEqual(row["price"],0)
        self.assertEqual(row["implied_volatility"],0)
        self.assertEqual(row["price_maturity_derivative_right_frozen_carry"],0)
        none=ref.planted_surface(extrapolation="none")
        with self.assertRaises(ValueError):self.evaluate(8.,1.,surface=none)
        last=self.evaluate(4.,1.,surface=none)
        self.assertIsNone(last["price_maturity_derivative_right_frozen_carry"])

    def test_native_rejects_negative_atom_and_negative_calendar(self):
        bad=ref.planted_surface()
        bad["normalized_calls"]=[[1.,.8,.6,.5,.4,.25,.15,0.,0.]]*3
        with self.assertRaises(ValueError):self.evaluate(.5,1.,surface=bad)
        bad=ref.planted_surface()
        bad["normalized_calls"][0],bad["normalized_calls"][1]=bad["normalized_calls"][1],bad["normalized_calls"][0]
        with self.assertRaises(ValueError):self.evaluate(.5,1.,surface=bad)

    def test_near_zero_knot_snap_is_visible_and_iv_undefined(self):
        row=self.evaluate(.5,1e-17)
        self.assertEqual(row["evaluated_strike"],0)
        self.assertGreater(row["strike"],0)
        self.assertIsNone(row["implied_volatility"])
        self.assertEqual(row["price"],97.)


@unittest.skipUnless(SCIPY_AVAILABLE and NATIVE_AVAILABLE,"Optional SciPy runtime and native surface are required")
class ConvexIndependentIntegrationTests(unittest.TestCase):
    def test_full_native_atomic_reference_sweep(self):
        evidence=ref.Evidence();ref.native_checks(evidence)
        self.assertEqual(evidence.failed,0,evidence.groups)
        self.assertGreater(evidence.count,2500)

    def test_planted_lp_nonleakage_rejections_and_budget_failure(self):
        evidence=ref.Evidence();ref.solver_checks(evidence)
        self.assertEqual(evidence.failed,0,evidence.groups)
        self.assertIn("planted_atomic_calibration",evidence.groups)
        self.assertIn("heldout_covariate_nonleakage",evidence.groups)
        self.assertIn("resource_failure_injection",evidence.groups)


if __name__=="__main__":unittest.main()
