"""Calibration recovery uses independent QuantLib targets, not native self-prices.

QuantLib is optional for the main application; the validation environment installs
it in .validation-deps. No network calls are made by this suite.
"""
import copy
import math
import os
from pathlib import Path
import sys
import unittest

from quantlab import native

_deps = Path(__file__).resolve().parents[1] / ".validation-deps"
if _deps.is_dir():
    sys.path.insert(0, str(_deps))
try:
    import QuantLib as ql
except ImportError:
    ql = None


def run(method, params):
    engine = os.environ.get("QUANTLAB_CALIBRATION_ENGINE")
    return native.run(method, params, engine_path=Path(engine) if engine else None)


def black(f, k, t, vol):
    sd = vol*math.sqrt(t)
    d = math.log(f/k)/sd + sd/2
    cdf = lambda v: .5*math.erfc(-v/math.sqrt(2))
    return f*cdf(d)-k*cdf(d-sd)


def sabr_quotes(noisy=False):
    quotes = []
    for i, strike in enumerate(range(70, 131, 5)):
        vol = ql.sabrVolatility(strike, 100., 1.2, 2.1, .5, .6, -.35)
        mid = black(100, strike, 1.2, vol)
        if noisy:
            mid += .025*math.sin(i*1.7)
        quotes.append({"forward":100,"strike":strike,"maturity":1.2,"bid":max(0,mid-.08),"ask":mid+.08,"holdout":i%5==4,"id":str(strike)})
    return quotes


def heston_quotes():
    today = ql.Date(5,12,2026)
    ql.Settings.instance().evaluationDate = today
    daycount = ql.Actual365Fixed()
    zero = ql.YieldTermStructureHandle(ql.FlatForward(today, 0., daycount))
    spot = ql.QuoteHandle(ql.SimpleQuote(100.))
    process = ql.HestonProcess(zero,zero,spot,.07,1.6,.045,.55,-.6)
    model = ql.HestonModel(process)
    engine = ql.AnalyticHestonEngine(model,192)
    quotes = []
    for days in (90,365,730):
        for j,strike in enumerate((75,85,95,100,105,115,130)):
            option = ql.VanillaOption(ql.PlainVanillaPayoff(ql.Option.Call,strike), ql.EuropeanExercise(today+days))
            option.setPricingEngine(engine)
            mid = option.NPV()
            quotes.append({"forward":100,"strike":strike,"maturity":days/365,"bid":mid-.01,"ask":mid+.01,"holdout":j==2,"id":str(days)+"-"+str(strike)})
    return quotes


@unittest.skipUnless(native.available() or os.environ.get("QUANTLAB_CALIBRATION_ENGINE"), "Build native core first")
class CalibrationInputTests(unittest.TestCase):
    def quotes(self):
        return [{"forward":100,"strike":k,"maturity":1,"bid":1,"ask":2} for k in (100,105,110,115,120,125,130)]

    def test_reject_crossed_quotes_and_bound_violation(self):
        rows = self.quotes(); rows[0]["bid"] = 3
        with self.assertRaisesRegex(ValueError,"uncrossed"):
            run("sabr_calibrate",{"quotes":rows})
        rows = self.quotes();rows[0].update(strike=50,bid=1,ask=2)
        with self.assertRaisesRegex(ValueError,"no-arbitrage"):
            run("sabr_calibrate",{"quotes":rows})

    def test_reject_underdetermined_or_mixed_expiry_sabr(self):
        rows = self.quotes()
        for row in rows[2:]: row["holdout"] = True
        with self.assertRaisesRegex(ValueError,"training quotes"):
            run("sabr_calibrate",{"quotes":rows})
        rows = self.quotes();rows[-1]["maturity"] = 2
        with self.assertRaisesRegex(ValueError,"common maturity"):
            run("sabr_calibrate",{"quotes":rows})

    def test_invalid_bounds_and_honest_iteration_limit(self):
        with self.assertRaisesRegex(ValueError,"rho bounds"):
            run("sabr_calibrate",{"quotes":self.quotes(),"parameter_bounds":{"rho":[-1,1]}})
        result = run("sabr_calibrate",{"quotes":self.quotes(),"max_iterations":1,"multi_starts":1})
        self.assertFalse(result["optimizer_converged"])
        self.assertFalse(result["converged"])

    def test_unknown_nested_constraints_and_initial_values_are_not_ignored(self):
        for field in ("parameter_bounds","initial_parameters"):
            value = [0.01,0.1] if field=="parameter_bounds" else 0.05
            with self.subTest(field=field),self.assertRaisesRegex(ValueError,"unknown "+field+" parameter"):
                run("heston_calibrate",{"quotes":self.quotes(),field:{"sigma":value}})

    def test_saved_live_smile_preserves_competitive_converged_start(self):
        # Accepted Deribit BTC Sep24-2027 snapshot, 24-strike selection from
        # dataset 7c4ab9d14f074e899b8f533c960f6e17. This previously selected a
        # failed no-decreasing-step start for an objective improvement of 2e-11.
        values = [
            (25000,3040.771455,3170.165985,"put",False),
            (30000,4636.637325000001,4766.031855,"put",False),
            (35000,6599.12103,6750.081315,"put",False),
            (40000,8885.09106,9079.182855000001,"put",False),
            (42000,9898.681545000001,10114.339095,"put",True),
            (44000,10998.53505,11149.495335000001,"call",False),
            (45000,10567.21995,10739.745990000001,"call",False),
            (48000,9402.66918,9553.629465,"call",False),
            (50000,8669.43351,8841.95955,"call",False),
            (52000,8000.8951050000005,8173.421145,"call",True),
            (54000,7375.488210000001,7548.01425,"call",False),
            (55000,7073.56764,7246.093680000001,"call",False),
            (58000,6254.06895,6426.59499,"call",False),
            (60000,5758.056585,5930.582625000001,"call",False),
            (62000,5305.17573,5477.701770000001,"call",True),
            (64000,4873.86063,5046.386670000001,"call",False),
            (65000,4679.768835,4852.2948750000005,"call",False),
            (68000,4140.62496,4291.585245,"call",False),
            (70000,3817.138635,3968.09892,"call",False),
            (72000,3515.2180650000005,3666.1783500000006,"call",True),
            (74000,3256.429005,3385.823535,"call",False),
            (76000,2997.6399450000004,3127.034475,"call",False),
            (78000,2760.4166400000004,2911.3769250000005,"call",False),
            (80000,2566.324845,2695.719375,"call",False),
        ]
        quotes = [{"forward":43993.28,"maturity":.8014385055237513,"discount_factor":.9804113264571317,
                   "strike":k,"bid":bid,"ask":ask,"option":kind,"holdout":held} for k,bid,ask,kind,held in values]
        result = run("sabr_calibrate",{"quotes":quotes,"multi_starts":3,"max_iterations":100,"max_spread_rmse":2})
        selected = result["multi_start_results"][result["selected_start"]]
        self.assertTrue(selected["converged"])
        self.assertTrue(result["optimizer_converged"])
        self.assertTrue(result["converged"])
        self.assertLessEqual(result["objective"]-result["best_observed_objective"],result["start_selection_objective_tolerance"])


@unittest.skipUnless(ql is not None and (native.available() or os.environ.get("QUANTLAB_CALIBRATION_ENGINE")), "Independent QuantLib and native core required")
class IndependentRecoveryTests(unittest.TestCase):
    def test_sabr_planted_parameter_and_holdout_recovery(self):
        result = run("sabr_calibrate",{"quotes":sabr_quotes(),"beta":.5,"multi_starts":3,"tolerance":1e-9})
        self.assertTrue(result["converged"],result)
        for name,expected in {"alpha":2.1,"rho":-.35,"nu":.6}.items():
            self.assertAlmostEqual(result["fitted_parameters"][name],expected,places=5)
        self.assertLess(result["holdout_metrics"]["price_rmse"],1e-6)
        self.assertLess(result["train_volatility_rmse"],1e-7)
        self.assertEqual(result["train_metrics"]["count"],11)

    def test_noisy_quotes_fit_inside_supplied_spreads(self):
        result = run("sabr_calibrate",{"quotes":sabr_quotes(True),"multi_starts":3})
        self.assertTrue(result["fit_within_tolerance"])
        self.assertEqual(result["train_metrics"]["within_bid_ask_fraction"],1)
        self.assertEqual(result["holdout_metrics"]["within_bid_ask_fraction"],1)
        self.assertLess(abs(result["fitted_parameters"]["rho"]+.35),.04)

    def test_holdout_does_not_enter_optimizer(self):
        rows = sabr_quotes()
        baseline = run("sabr_calibrate",{"quotes":rows,"multi_starts":1})
        changed = copy.deepcopy(rows)
        for row in changed:
            if row["holdout"]:
                row["bid"] += 2;row["ask"] += 2
        altered = run("sabr_calibrate",{"quotes":changed,"multi_starts":1})
        self.assertEqual(baseline["fitted_parameters"],altered["fitted_parameters"])
        self.assertFalse(altered["fit_within_tolerance"])

    def test_active_bound_stationarity_and_fit_rejection_are_separate(self):
        result = run("sabr_calibrate",{"quotes":sabr_quotes(),"parameter_bounds":{"rho":[-.1,.8]},"multi_starts":2})
        self.assertTrue(result["optimizer_converged"])
        self.assertEqual(result["fitted_parameters"]["rho"],-.1)
        self.assertIn("rho",result["boundary_parameters"])
        self.assertFalse(result["fit_within_tolerance"])
        self.assertFalse(result["converged"])

    def test_heston_independent_multi_expiry_parameter_recovery(self):
        result = run("heston_calibrate",{"quotes":heston_quotes(),"multi_starts":3,"max_iterations":150,"tolerance":1e-8})
        self.assertTrue(result["converged"],result)
        expected={"initial_variance":.07,"kappa":1.6,"theta":.045,"vol_of_vol":.55,"rho":-.6}
        for name,value in expected.items():
            self.assertLess(abs(result["fitted_parameters"][name]-value),2e-4,(name,result))
        self.assertLess(result["holdout_metrics"]["price_rmse"],2e-5)
        self.assertTrue(result["pricing_converged"])
        self.assertLess(result["max_candidate_final_difference_spread_units"],.001)

    def test_degenerate_strikes_expose_weak_identification(self):
        rows = heston_quotes()
        rows = [copy.deepcopy(rows[3]) for _ in range(7)]
        result = run("heston_calibrate",{"quotes":rows,"multi_starts":1,"max_iterations":10})
        self.assertTrue(result["conditioning"]["rank_deficient"])
        self.assertTrue(any("Single-expiry" in warning for warning in result["warnings"]))


if __name__ == "__main__":
    unittest.main()
