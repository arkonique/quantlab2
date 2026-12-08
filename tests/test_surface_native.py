"""Analytic/global-bound and leakage tests for the C++ SSVI implementation.

The Python fixtures evaluate the defining formulas directly; calibration targets
are never obtained by invoking the native engine being tested.
"""
import copy
import math
import unittest

from quantlab import native


SURFACE = {"rho": -.4, "eta": .6, "gamma": .3,
           "maturities": [.25, 1., 2.], "atm_total_variances": [.015, .045, .085],
           "extrapolation": "none"}


def theta_at(t):
    times, theta = SURFACE["maturities"], SURFACE["atm_total_variances"]
    if t <= times[0]:
        return theta[0] * t / times[0]
    for j in range(1, len(times)):
        if t <= times[j]:
            return theta[j-1] + (theta[j]-theta[j-1])*(t-times[j-1])/(times[j]-times[j-1])
    raise ValueError("fixture maturity out of domain")


def total_variance(k, theta, rho=-.4, eta=.6, gamma=.3):
    phi = eta / (theta**gamma * (1+theta)**(1-gamma))
    return .5*theta*(1+rho*phi*k+math.sqrt((phi*k+rho)**2+1-rho*rho))


def black(f, strike, df, w, call=True):
    sd = math.sqrt(w)
    d1 = math.log(f/strike)/sd + sd/2
    d2 = d1-sd
    cdf = lambda z: .5*math.erfc(-z/math.sqrt(2))
    price = df*(f*cdf(d1)-strike*cdf(d2))
    return price if call else price-df*(f-strike)


def queries(strikes=(100,), t=.5, forward=100., df=.98, option="call"):
    return [{"maturity": t, "forward": forward, "discount_factor": df,
             "strike": k, "option": option} for k in strikes]


def evaluate(surface=SURFACE, rows=None):
    return native.run("ssvi_surface", {"surface": surface, "queries": rows or queries()})


def calibration_fixture():
    rows = []
    for t in (.25, .5, 1., 2.):
        for j, strike in enumerate((80, 90, 95, 100, 105, 110, 120)):
            option = "put" if j % 2 else "call"
            mid = black(100., strike, 1., total_variance(math.log(strike/100), theta_at(t)), option == "call")
            rows.append({"id": f"{t}-{strike}", "maturity": t, "forward": 100.,
                         "discount_factor": 1., "strike": strike, "bid": max(0., mid-.025),
                         "ask": mid+.025, "option": option, "holdout": j == 1})
    return {"quotes": rows, "holdout_expiries": [.5], "extrapolation": "none", "starts": 3}


@unittest.skipUnless(native.available(), "Build C++ core first")
class SurfaceEvaluationTests(unittest.TestCase):
    def test_matches_direct_formula_prices_and_put_call_parity(self):
        calls = evaluate(rows=queries((70, 90, 100, 110, 150)))
        puts = evaluate(rows=queries((70, 90, 100, 110, 150), option="put"))
        self.assertTrue(calls["certificate"]["passed"])
        for call, put in zip(calls["evaluations"], puts["evaluations"]):
            strike = call["strike"]
            w = total_variance(math.log(strike/100), theta_at(.5))
            self.assertAlmostEqual(call["total_variance"], w, places=13)
            self.assertAlmostEqual(call["price"], black(100, strike, .98, w), places=11)
            self.assertAlmostEqual(call["price"]-put["price"], .98*(100-strike), places=11)
            self.assertAlmostEqual(call["normalized_density"]*strike/100,call["log_moneyness_density"],places=12)

    def test_analytic_strike_derivatives_and_density_match_price_curvature(self):
        h = .02
        for strike in (80., 100., 130.):
            low, base, high = evaluate(rows=queries((strike-h, strike, strike+h)))["evaluations"]
            delta = (high["price"]-low["price"])/(2*h)
            gamma = (high["price"]-2*base["price"]+low["price"])/(h*h)
            self.assertAlmostEqual(base["strike_delta"],delta,places=6)
            self.assertAlmostEqual(base["strike_gamma"],gamma,places=6)
            self.assertAlmostEqual(base["terminal_density"]*.98,base["strike_gamma"],places=13)
            self.assertGreaterEqual(base["digital_call_probability"],0)
            self.assertLessEqual(base["digital_call_probability"],1)

    def test_analytic_frozen_surface_forward_greeks_match_repricing(self):
        h = .02
        for option in ("call","put"):
            low=evaluate(rows=queries((110,),forward=100-h,option=option))["evaluations"][0]
            base=evaluate(rows=queries((110,),forward=100,option=option))["evaluations"][0]
            high=evaluate(rows=queries((110,),forward=100+h,option=option))["evaluations"][0]
            self.assertAlmostEqual(base["forward_delta_frozen_surface"],(high["price"]-low["price"])/(2*h),places=6)
            self.assertAlmostEqual(base["forward_gamma_frozen_surface"],(high["price"]-2*base["price"]+low["price"])/(h*h),places=6)
            self.assertNotAlmostEqual(base["forward_delta_frozen_surface"],base["forward_delta_fixed_black_vol"],places=5)

    def test_theta_interpolation_origin_long_tail_and_one_sided_slopes(self):
        surface=dict(SURFACE,maturities=[.25,1.,2.],atm_total_variances=[.01,.03,.03],extrapolation="flat_forward_variance")
        rows=[queries(t=t)[0] for t in (.125,.5,1.,1.5,3.)]
        result=evaluate(surface,rows)["evaluations"]
        for row,expected in zip(result,(.005,.01+.02/3,.03,.03,.03)):
            self.assertAlmostEqual(row["atm_total_variance"],expected)
        self.assertGreater(result[2]["w_maturity_derivative_left"],0)
        self.assertEqual(result[2]["w_maturity_derivative_right"],0)
        self.assertEqual(result[-1]["w_maturity_derivative_left"],0)
        with self.assertRaisesRegex(ValueError,"exceeds last maturity"):
            evaluate(rows=queries(t=3))
        single=dict(SURFACE,maturities=[1.],atm_total_variances=[.04],extrapolation="flat_forward_variance")
        self.assertAlmostEqual(evaluate(single,queries(t=3))["evaluations"][0]["atm_total_variance"],.12)

    def test_expiry_payoff_and_flat_eta_special_case(self):
        row=evaluate(rows=queries((90,),t=0))["evaluations"][0]
        self.assertEqual(row["price"],9.8)
        self.assertEqual(row["total_variance"],0)
        self.assertIsNone(row["terminal_density"])
        self.assertIsNone(row["forward_gamma_frozen_surface"])
        self.assertIsNone(row["implied_volatility"])
        flat=evaluate(dict(SURFACE,eta=0),queries((80,100,120)))
        self.assertTrue(flat["warnings"])
        for row in flat["evaluations"]:
            self.assertAlmostEqual(row["total_variance"],theta_at(.5))
            self.assertEqual(row["w_k"],0)
            self.assertEqual(row["w_kk"],0)
            self.assertEqual(row["g"],1)
            self.assertEqual(row["forward_delta_frozen_surface"],row["forward_delta_fixed_black_vol"])

    def test_gamma_half_global_supremum_and_true_bounds(self):
        result=evaluate(dict(SURFACE,rho=0,eta=2,gamma=.5))
        self.assertEqual(result["certificate"]["M_gamma"],1)
        self.assertEqual(result["certificate"]["curvature_global_bound"],4)
        self.assertEqual(result["certificate"]["curvature_margin"],0)
        result=evaluate(dict(SURFACE,rho=0,eta=3.9,gamma=0))
        self.assertAlmostEqual(result["certificate"]["M_gamma"],.25)
        with self.assertRaisesRegex(ValueError,"curvature bound"):
            evaluate(dict(SURFACE,rho=0,eta=2.01,gamma=.5))
        with self.assertRaisesRegex(ValueError,"wing bound"):
            evaluate(dict(SURFACE,rho=0,eta=4,gamma=0))

    def test_density_mass_mean_and_global_grid_supplement(self):
        # Integrate in log-strike, including the required Jacobian K.
        n=1000;step=16/n
        rows=[{"maturity":.5,"forward":100,"discount_factor":1,"log_moneyness":-8+j*step} for j in range(n+1)]
        result=evaluate(rows=rows)["evaluations"]
        mass=sum((1 if j in (0,n) else 4 if j%2 else 2)*r["log_moneyness_density"] for j,r in enumerate(result))*step/3
        expectation=sum((1 if j in (0,n) else 4 if j%2 else 2)*math.exp(r["log_moneyness"])*r["log_moneyness_density"] for j,r in enumerate(result))*step/3
        self.assertAlmostEqual(mass,1,places=7)
        self.assertAlmostEqual(expectation,1,places=7)
        # A diagnostic supplement only; the all-strike guarantee is algebraic.
        surface=dict(SURFACE,extrapolation="flat_forward_variance")
        for k in (-50,-10,-1,0,1,10,50):
            rows=[{"maturity":t,"forward":1,"discount_factor":1,"log_moneyness":k} for t in (1e-8,.01,.25,.7,2,10,1000)]
            vals=evaluate(surface,rows)["evaluations"]
            self.assertTrue(all(a["total_variance"]<=b["total_variance"]+1e-12 for a,b in zip(vals,vals[1:])))
            self.assertTrue(all(v["g"]>=-1e-10 for v in vals))

    def test_rejects_invalid_surface_unknown_fields_and_missing_carry(self):
        for changed in ({"rho":1},{"gamma":.5001},{"eta":-.1},{"atm_total_variances":[.02,.01,.1]},
                        {"maturities":[1,.25,2]},{"atm_total_variance":[.01,.02,.03]}):
            with self.subTest(changed=changed),self.assertRaises(ValueError): evaluate(dict(SURFACE,**changed))
        for missing in ("forward","discount_factor"):
            row=queries()[0];row.pop(missing)
            with self.assertRaisesRegex(ValueError,"missing required field"): evaluate(rows=[row])
        row=queries()[0];row["volatilty"]=.2
        with self.assertRaisesRegex(ValueError,"unknown query field"): evaluate(rows=[row])


@unittest.skipUnless(native.available(), "Build C++ core first")
class SurfaceCalibrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.params=calibration_fixture()
        cls.fit=native.run("ssvi_calibrate",cls.params)

    def test_joint_recovery_and_complete_diagnostics(self):
        result=self.fit
        self.assertTrue(result["converged"])
        self.assertTrue(result["accepted"])
        self.assertTrue(result["certificate"]["passed"])
        self.assertEqual(result["surface"]["maturities"],[.25,1,2])
        self.assertNotIn(.5,result["surface"]["maturities"])
        for field in ("rho","eta","gamma"):
            self.assertAlmostEqual(result["surface"][field],SURFACE[field],places=5)
        for actual,expected in zip(result["surface"]["atm_total_variances"],SURFACE["atm_total_variances"]):
            self.assertAlmostEqual(actual,expected,places=7)
        self.assertEqual(result["fit"]["training"]["count"],18)
        self.assertEqual(result["fit"]["whole_expiry_holdout"]["count"],7)
        self.assertEqual(result["fit"]["strike_holdout"]["count"],3)
        self.assertTrue(result["fit"]["conditioning"]["available"])
        self.assertEqual(result["fit"]["conditioning"]["rank"],6)
        self.assertEqual(len(result["quote_fits"]),len(self.params["quotes"]))
        self.assertTrue(all("input" in q and "role" in q for q in result["quote_fits"]))

    def test_strike_and_entire_expiry_target_changes_cannot_change_fitted_surface(self):
        params=copy.deepcopy(self.params)
        for quote in params["quotes"]:
            if quote["holdout"] or quote["maturity"] in params["holdout_expiries"]:
                quote["bid"]+=.2;quote["ask"]+=.2
        changed=native.run("ssvi_calibrate",params)
        self.assertEqual(changed["surface"],self.fit["surface"])
        self.assertEqual(changed["fit"]["training"],self.fit["fit"]["training"])
        self.assertFalse(changed["fit"]["holdout_passed"])
        self.assertFalse(changed["accepted"])
        self.assertTrue(changed["certificate"]["passed"])

    def test_whole_expiry_forward_changes_cannot_initialize_shape_or_nodes(self):
        params=copy.deepcopy(self.params)
        for quote in params["quotes"]:
            if quote["maturity"]==.5:
                quote["forward"]+=.1
                # Keep the interval in valid European bounds for calls and puts.
                if quote["option"]=="call": quote["bid"]+=.1;quote["ask"]+=.1
        changed=native.run("ssvi_calibrate",params)
        self.assertEqual(changed["surface"],self.fit["surface"])

    def test_arbitrage_certificate_does_not_accept_bad_training_fit(self):
        params=copy.deepcopy(self.params)
        for quote in params["quotes"]:
            if quote["maturity"]==1 and quote["strike"]==100:
                quote["bid"]+=4;quote["ask"]+=4
        changed=native.run("ssvi_calibrate",params)
        self.assertTrue(changed["certificate"]["passed"])
        self.assertFalse(changed["accepted"])
        self.assertFalse(changed["fit"]["training_passed"])

    def test_honest_iteration_and_evaluation_limits(self):
        params=dict(self.params,max_iterations=1,starts=1)
        result=native.run("ssvi_calibrate",params)
        self.assertFalse(result["converged"])
        self.assertFalse(result["accepted"])
        params=dict(self.params,max_evaluations=50)
        result=native.run("ssvi_calibrate",params)
        self.assertFalse(result["accepted"])
        self.assertLessEqual(result["fit"]["objective_evaluations"],50)

    def test_no_holdout_fit_is_explicitly_labeled(self):
        params=copy.deepcopy(self.params)
        params["quotes"]=[q for q in params["quotes"] if q["maturity"]!=.5]
        params["holdout_expiries"]=[]
        for quote in params["quotes"]: quote["holdout"]=False
        result=native.run("ssvi_calibrate",params)
        self.assertTrue(result["accepted"])
        self.assertEqual(result["fit"]["holdout"]["count"],0)
        self.assertTrue(any("No held-out quotes" in warning for warning in result["warnings"]))

    def test_rejects_bad_quotes_holdouts_and_nested_typos(self):
        for change in ("crossed","unknown","missing_forward","missing_discount","all_holdout","inconsistent_carry","unobserved_expiry","bad_holdout_type"):
            params=copy.deepcopy(self.params)
            if change=="crossed": params["quotes"][0]["bid"]=params["quotes"][0]["ask"]+1
            elif change=="unknown": params["quotes"][0]["discount"]=1
            elif change=="missing_forward": params["quotes"][0].pop("forward")
            elif change=="missing_discount": params["quotes"][0].pop("discount_factor")
            elif change=="all_holdout": params["holdout_expiries"]=[.25,.5,1,2]
            elif change=="inconsistent_carry": params["quotes"][0]["forward"]+=.1
            elif change=="unobserved_expiry": params["holdout_expiries"]=[.7]
            elif change=="bad_holdout_type": params["quotes"][7]["holdout"]="false"
            with self.subTest(change=change),self.assertRaises(ValueError): native.run("ssvi_calibrate",params)


if __name__ == "__main__":
    unittest.main()
