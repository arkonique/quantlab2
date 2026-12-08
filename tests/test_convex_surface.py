"""Exact atomic-law, global-shape and one-sided derivative tests."""
import copy
import math
import unittest

from quantlab import native


SURFACE={"maturities":[.25,1.],"strike_ratios":[0,.5,1,1.5,2],
         "normalized_calls":[[1,.53125,.125,.03125,0],[1,.5625,.1875,.0625,0]],
         "time_interpolation":"sqrt_time","extrapolation":"none"}


def query(strike=100.,maturity=.5625,forward=100.,df=.98,option="call"):
    return {"strike":strike,"maturity":maturity,"forward":forward,"discount_factor":df,"option":option}


def evaluate(surface=SURFACE,rows=None):
    return native.run("convex_surface",{"surface":surface,"queries":rows or [query()]})


class ConvexSurfaceTests(unittest.TestCase):
    def test_exact_masses_normalization_mean_and_payoff_prices(self):
        rows=evaluate(rows=[query(k) for k in (25,50,75,100,125,150,175,200,250)])["evaluations"]
        masses=[.09375,.125,.5625,.125,.09375]
        for row in rows:
            self.assertEqual([a["probability"] for a in row["atoms"]],masses)
            self.assertAlmostEqual(row["probability_sum"],1,places=14)
            self.assertAlmostEqual(row["normalized_first_moment"],1,places=14)
            expected=.98*sum(p*max(100*x-row["strike"],0) for x,p in zip(SURFACE["strike_ratios"],masses))
            self.assertAlmostEqual(row["price"],expected,places=12)
            self.assertIsNone(row["terminal_density"])
            self.assertEqual(row["continuous_density"],0)
            self.assertEqual(row["distribution_kind"],"atomic")
        self.assertEqual(rows[-1]["price"],0)

    def test_one_sided_strike_deltas_jump_by_discounted_atom_mass(self):
        base=evaluate()["evaluations"][0]
        h=1e-4
        left,right=evaluate(rows=[query(100-h),query(100+h)])["evaluations"]
        self.assertAlmostEqual(base["strike_delta_left"],(base["price"]-left["price"])/h,places=8)
        self.assertAlmostEqual(base["strike_delta_right"],(right["price"]-base["price"])/h,places=8)
        self.assertAlmostEqual(base["strike_delta_right"]-base["strike_delta_left"],.98*.5625,places=14)
        self.assertEqual(base["discounted_strike_gamma_measure_mass"],.98*.5625)
        self.assertIsNone(base["strike_gamma"])
        self.assertEqual(left["strike_gamma"],0)
        self.assertEqual(left["atom_probability"],0)
        self.assertAlmostEqual(base["digital_call_probability_greater_equal"]-base["digital_call_probability_strict"],base["atom_probability"],places=14)

    def test_frozen_forward_one_sided_deltas_and_gamma_measure(self):
        base=evaluate()["evaluations"][0]
        h=1e-4
        left,right=evaluate(rows=[query(forward=100-h),query(forward=100+h)])["evaluations"]
        self.assertAlmostEqual(base["forward_delta_left_frozen_surface"],(base["price"]-left["price"])/h,places=8)
        self.assertAlmostEqual(base["forward_delta_right_frozen_surface"],(right["price"]-base["price"])/h,places=8)
        self.assertAlmostEqual(base["forward_delta_right_frozen_surface"]-base["forward_delta_left_frozen_surface"],base["forward_gamma_measure_mass"],places=14)
        self.assertIsNone(base["forward_gamma_frozen_surface"])
        self.assertEqual(left["forward_gamma_frozen_surface"],0)
        off=evaluate(rows=[query(75)])["evaluations"][0]
        a,b=evaluate(rows=[query(75,forward=100-h),query(75,forward=100+h)])["evaluations"]
        self.assertAlmostEqual(off["forward_delta_left_frozen_surface"],(b["price"]-a["price"])/(2*h),places=8)

    def test_put_call_parity_and_tail_strike_and_forward_derivatives(self):
        calls=evaluate(rows=[query(k) for k in (25,100,200,250)])["evaluations"]
        puts=evaluate(rows=[query(k,option="put") for k in (25,100,200,250)])["evaluations"]
        for call,put in zip(calls,puts):
            self.assertAlmostEqual(call["price"]-put["price"],.98*(100-call["strike"]),places=12)
            self.assertAlmostEqual(put["strike_delta_left"]-call["strike_delta_left"],.98,places=14)
            self.assertAlmostEqual(call["forward_delta_right_frozen_surface"]-put["forward_delta_right_frozen_surface"],.98,places=14)
        self.assertEqual(calls[-1]["price"],0)
        self.assertEqual(calls[-1]["strike_delta_right"],0)
        self.assertEqual(puts[-1]["strike_delta_right"],.98)
        self.assertEqual(puts[-1]["implied_volatility"],0)

    def test_origin_sqrt_time_exact_node_and_one_sided_calendar_derivatives(self):
        early=evaluate(rows=[query(maturity=.0625)])["evaluations"][0]
        self.assertEqual(early["normalized_call_price"],.0625)
        self.assertEqual([a["probability"] for a in early["atoms"]],[.03125,.0625,.8125,.0625,.03125])
        origin=evaluate(rows=[query(maturity=0)])["evaluations"][0]
        self.assertEqual(origin["price"],0)
        self.assertIsNone(origin["implied_volatility"])
        self.assertIsNone(origin["price_maturity_derivative_left_frozen_carry"])
        self.assertIsNone(origin["price_maturity_derivative_right_frozen_carry"])
        self.assertEqual(origin["atoms"],[{"strike_ratio":1,"terminal_underlying":100,"probability":1,"discounted_strike_gamma_measure_mass":.98}])
        node=evaluate(rows=[query(maturity=.25)])["evaluations"][0]
        self.assertAlmostEqual(node["price_maturity_derivative_left_frozen_carry"],24.5)
        self.assertAlmostEqual(node["price_maturity_derivative_right_frozen_carry"],12.25)
        last=evaluate(rows=[query(maturity=1)])["evaluations"][0]
        self.assertIsNone(last["price_maturity_derivative_right_frozen_carry"])

    def test_none_and_flat_call_extension_and_short_atm_iv_limit(self):
        with self.assertRaisesRegex(ValueError,"exceeds last maturity"):
            evaluate(rows=[query(maturity=1.1)])
        surface=dict(SURFACE,extrapolation="flat_call")
        vals=evaluate(surface,[query(maturity=t) for t in (1.,2.,1000.)])
        self.assertTrue(vals["certificate"]["all_positive_expiries"])
        for row in vals["evaluations"]:
            self.assertAlmostEqual(row["price"],.98*100*.1875)
            self.assertEqual(row["price_maturity_derivative_right_frozen_carry"],0)
        early=evaluate(rows=[query(maturity=1e-8)])["evaluations"][0]
        self.assertAlmostEqual(early["implied_volatility"],.25*math.sqrt(2*math.pi),places=7)

    def test_global_calendar_and_convexity_supplement(self):
        # These grid checks supplement the exact slope-and-positive-blend proof.
        ratios=[.01+i*.013 for i in range(200)]
        times=(0.,.01,.0625,.25,.5,1.)
        previous=None
        for t in times:
            rows=evaluate(rows=[query(strike=x*100,maturity=t,df=1) for x in ratios])["evaluations"]
            if previous is not None:
                self.assertTrue(all(b["price"]>=a["price"]-1e-12 for a,b in zip(previous,rows)))
            slopes=[(b["price"]-a["price"])/((ratios[i+1]-ratios[i])*100) for i,(a,b) in enumerate(zip(rows,rows[1:]))]
            self.assertTrue(all(-1-1e-12<=s<=1e-12 for s in slopes))
            self.assertTrue(all(a<=b+1e-12 for a,b in zip(slopes,slopes[1:])))
            previous=rows

    def test_rejects_invalid_node_grids_calls_and_calendar(self):
        changes=[{"strike_ratios":[0,.5,1.00001,1.5,2]},
                 {"strike_ratios":[0,.5,1,1,2]},
                 {"strike_ratios":[.01,.5,1,1.5,2]},
                 {"maturities":[1,.25]},
                 {"maturities":[1,1+2.220446049250313e-16]},
                 {"normalized_calls":[[1,.53125,.125,.03125,0]]},
                 {"normalized_calls":[[1,.53125,.125,.03125,.001],[1,.5625,.1875,.0625,0]]},
                 {"normalized_calls":[[1,.7,.2,.1,0],[1,.75,.25,.125,0]]},
                 {"normalized_calls":[[1,.53125,.125,.03125,0],[1,.52,.1875,.0625,0]]},
                 {"time_interpolation":"linear"}]
        for change in changes:
            with self.subTest(change=change),self.assertRaises(ValueError): evaluate(dict(SURFACE,**change))

    def test_strict_no_tolerance_repairs_and_unknown_field_rejection(self):
        # A minuscule but real decreasing calendar call must not receive a certificate.
        surface=copy.deepcopy(SURFACE)
        surface["normalized_calls"][1]=surface["normalized_calls"][0][:]
        surface["normalized_calls"][1][2]-=1e-14
        with self.assertRaisesRegex(ValueError,"nondecreasing in maturity"):
            evaluate(surface)
        with self.assertRaisesRegex(ValueError,"unknown convex surface field"):
            evaluate(dict(SURFACE,normalized_call=[]))
        row=query();row.pop("discount_factor")
        with self.assertRaisesRegex(ValueError,"missing required field"):
            evaluate(rows=[row])


if __name__=="__main__":
    unittest.main()
