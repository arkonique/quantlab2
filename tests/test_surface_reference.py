"""Independent SSVI mathematics, probability integrals and native comparisons."""
import importlib.util
import math
import unittest

from quantlab import native
from scripts import validate_surfaces as ref

SCIPY_AVAILABLE=importlib.util.find_spec("scipy") is not None
NATIVE_AVAILABLE=native.available() and any(item["id"]=="ssvi_surface" for item in native.definitions())


@unittest.skipUnless(SCIPY_AVAILABLE,"Optional SciPy independent validation runtime is unavailable")
class SurfaceReferenceTests(unittest.TestCase):
    def test_global_supremum_has_correct_boundary_and_interior_peak(self):
        from scipy.optimize import minimize_scalar
        for gamma in (0.,.1,.25,.49,.5):
            cap,maximum=ref.eta_cap(-.7,gamma)
            a=1-2*gamma
            result=minimize_scalar(lambda x:-math.exp(a*x-(1+a)*math.log1p(math.exp(x))),bounds=(-50,50),method="bounded")
            self.assertAlmostEqual(-result.fun,maximum,places=9)
            if a>0:
                peak=a**a/(1+a)**(1+a)
                self.assertAlmostEqual(peak,maximum,places=14)
            else:self.assertEqual(maximum,1)
            self.assertLessEqual(cap*(1+.7),4+1e-14)
            self.assertLessEqual(cap*cap*(1+.7)*maximum,4+1e-14)

    def test_variance_derivatives_have_independent_complex_step_agreement(self):
        for theta,k,rho,eta,gamma in ((.001,-.5,-.8,.7,.5),(.05,0.,.5,.8,.25),(10.,3.,-.4,1.,0.)):
            value=ref.ssvi_reference(theta,k,rho,eta,gamma);h=1e-25
            self.assertAlmostEqual(value["wk"],ref.complex_variance(theta,k+1j*h,rho,eta,gamma).imag/h,places=10)
            self.assertAlmostEqual(value["wtheta"],ref.complex_variance(theta+1j*h,k,rho,eta,gamma).imag/h,places=10)

    def test_density_integrates_probability_mean_and_option_payoff(self):
        theta,rho,eta,gamma=.045,-.6,.8,.25
        integrals=ref.density_integrals(theta,rho,eta,gamma,strike_ratio=1.2)
        self.assertAlmostEqual(integrals["mass"],1,places=7)
        self.assertAlmostEqual(integrals["first_moment"],1,places=7)
        self.assertAlmostEqual(integrals["normalized_call"],ref.surface_price(1,1.2,1,theta,rho,eta,gamma),places=7)

    def test_surface_greeks_follow_repricing_and_differ_from_fixed_vol(self):
        theta,rho,eta,gamma=.06,-.7,.7,.25
        f,k,d=113.,120.,.96;h=f*2e-4
        values=[ref.surface_price(f+offset*h,k,d,theta,rho,eta,gamma) for offset in (-2,-1,0,1,2)]
        a,b,c,e,g=values
        delta=(a-8*b+8*e-g)/(12*h)
        gamma_fd=(-g+16*e-30*c+16*b-a)/(12*h*h)
        actual=ref.forward_greeks_reference(f,k,d,theta,rho,eta,gamma)
        self.assertAlmostEqual(actual["delta"],delta,places=7)
        self.assertAlmostEqual(actual["gamma"],gamma_fd,places=7)
        self.assertGreater(abs(actual["delta"]-actual["fixed_black_delta"]),1e-3)
        self.assertGreater(abs(actual["gamma"]-actual["fixed_black_gamma"]),1e-6)

    def test_calendar_condition_uses_normalized_fixed_moneyness(self):
        prices=[];normalized=[]
        for maturity in (.25,1.):
            theta=.04*maturity;forward=100*math.exp(-.7*maturity)
            prices.append(ref.surface_price(forward,100,1,theta,-.4,.5,.25))
            normalized.append(ref.surface_price(forward,forward,1,theta,-.4,.5,.25)/forward)
        self.assertGreater(prices[0],prices[1])
        self.assertLess(normalized[0],normalized[1])

    def test_theta_curve_rejects_calendar_inversion_and_reports_knot_sides(self):
        with self.assertRaises(ValueError):ref.theta_reference([.5,1],[.08,.0225],.75)
        curve=ref.theta_reference([.25,.5,1.],[.01,.04,.08],.5)
        self.assertAlmostEqual(curve["slope_left"],.12)
        self.assertAlmostEqual(curve["slope_right"],.08)
        self.assertTrue(curve["at_knot"])
        self.assertAlmostEqual(ref.theta_reference([.5],[.04],.1)["theta"],.008)
        self.assertAlmostEqual(ref.theta_reference([.5],[.04],2)["theta"],.16)
        with self.assertRaises(ValueError):ref.theta_reference([.5],[.04],2,"none")


@unittest.skipUnless(SCIPY_AVAILABLE and NATIVE_AVAILABLE,"Build the SSVI core and install optional SciPy validation")
class NativeSurfaceReferenceTests(unittest.TestCase):
    def setUp(self):
        self.surface={"rho":-.6,"eta":.8,"gamma":.25,"maturities":[.25,.5,1.],"atm_total_variances":[.01,.04,.08],"extrapolation":"flat_forward_variance"}

    def evaluate(self,t,k=0.,option="call",surface=None):
        return native.run("ssvi_surface",{"surface":surface or self.surface,"queries":[{"maturity":t,"forward":100.,"discount_factor":.96,"log_moneyness":k,"option":option}]})["evaluations"][0]

    def test_native_price_and_density_match_probability_integral(self):
        t,k=.7,.2;curve=ref.theta_reference(self.surface["maturities"],self.surface["atm_total_variances"],t)
        density=ref.density_integrals(curve["theta"],-.6,.8,.25,strike_ratio=math.exp(k))
        row=self.evaluate(t,k)
        self.assertAlmostEqual(row["price"]/(.96*100),density["normalized_call"],places=7)
        self.assertAlmostEqual(row["terminal_density"]*row["strike"],row["log_moneyness_density"],places=12)
        self.assertAlmostEqual(row["terminal_density"]*100,row["normalized_density"],places=12)

    def test_native_time_derivatives_are_one_sided_at_knots(self):
        row=self.evaluate(.5,.2);h=1e-7
        left=(row["price"]-self.evaluate(.5-h,.2)["price"])/h
        right=(self.evaluate(.5+h,.2)["price"]-row["price"])/h
        self.assertAlmostEqual(row["price_maturity_derivative_left_frozen_carry"],left,places=4)
        self.assertAlmostEqual(row["price_maturity_derivative_right_frozen_carry"],right,places=4)
        self.assertGreater(abs(left-right),.01)

    def test_invalid_calendar_and_declared_support_are_enforced(self):
        invalid=dict(self.surface,maturities=[.5,1.],atm_total_variances=[.08,.0225])
        with self.assertRaises(ValueError):self.evaluate(.7,surface=invalid)
        restricted=dict(self.surface,extrapolation="none")
        with self.assertRaises(ValueError):self.evaluate(2.,surface=restricted)
        last=self.evaluate(1.,surface=restricted)
        self.assertIsNone(last["w_maturity_derivative_right"])
        self.assertGreater(self.evaluate(.05,surface=restricted)["total_variance"],0)

    def test_expiry_density_is_undefined_and_price_is_payoff(self):
        row=self.evaluate(0.,-.2)
        self.assertAlmostEqual(row["price"],.96*(100-100*math.exp(-.2)))
        self.assertIsNone(row["terminal_density"])
        self.assertIsNone(row["forward_delta_frozen_surface"])

    def test_fixed_vol_and_surface_greeks_have_explicit_independent_meaning(self):
        row=self.evaluate(.7,.2);theta=ref.theta_reference(self.surface["maturities"],self.surface["atm_total_variances"],.7)["theta"]
        expected=ref.forward_greeks_reference(100,row["strike"],.96,theta,-.6,.8,.25)
        self.assertAlmostEqual(row["forward_delta_frozen_surface"],expected["delta"],places=11)
        self.assertAlmostEqual(row["forward_gamma_frozen_surface"],expected["gamma"],places=11)
        self.assertAlmostEqual(row["forward_delta_fixed_black_vol"],expected["fixed_black_delta"],places=11)
        self.assertAlmostEqual(row["forward_gamma_fixed_black_vol"],expected["fixed_black_gamma"],places=11)

    def test_good_training_fit_and_whole_expiry_holdout_can_be_accepted(self):
        surface={"rho":-.35,"eta":.6,"gamma":.25,"maturities":[.25,.5,2.],"atm_total_variances":[.015,.03,.12],"extrapolation":"flat_forward_variance"}
        result=native.run("ssvi_calibrate",{"quotes":ref.synthetic_quotes(surface,[.25,.5,1.,2.]),"holdout_expiries":[1.],"extrapolation":"flat_forward_variance","starts":3,"max_iterations":180,"max_evaluations":20000})
        self.assertTrue(result["accepted"])
        self.assertTrue(result["fit"]["training_passed"])
        self.assertTrue(result["fit"]["holdout_passed"])
        self.assertEqual(result["fit"]["whole_expiry_holdout"]["count"],5)
        self.assertEqual(result["surface"]["maturities"],[.25,.5,2.])
        self.assertTrue(result["fit"]["conditioning"]["available"])

    def test_zero_smile_shape_reduces_to_black_and_flat_tail_has_zero_time_greek(self):
        surface=dict(self.surface,eta=0.,atm_total_variances=[.02,.04,.04])
        row=self.evaluate(3.,.2,surface=surface)
        expected=ref.black_reference(100,row["strike"],.96,.04)
        self.assertAlmostEqual(row["price"],expected,places=12)
        self.assertEqual(row["w_k"],0)
        self.assertEqual(row["g"],1)
        self.assertEqual(row["w_maturity_derivative_left"],0)
        self.assertEqual(row["w_maturity_derivative_right"],0)
        self.assertEqual(row["price_maturity_derivative_left_frozen_carry"],0)
        self.assertAlmostEqual(row["forward_delta_frozen_surface"],row["forward_delta_fixed_black_vol"],places=14)
        self.assertAlmostEqual(row["forward_gamma_frozen_surface"],row["forward_gamma_fixed_black_vol"],places=14)


if __name__=="__main__":unittest.main()
