"""Independent rates/derivative benchmarks and numerical invariants."""
import math
import unittest

from quantlab import native


@unittest.skipUnless(native.available(), "Build the C++ core first")
class RatesModelTests(unittest.TestCase):
    def test_bootstrap_recovers_flat_curve_and_reprices_interpolated_swap(self):
        r = .04
        swap_rate = (1 - math.exp(-r*2))/sum(.5*math.exp(-r*t) for t in [.5,1,1.5,2])
        result = native.run("rates_curve", {"deposits":[{"maturity":.5,"rate":math.expm1(r*.5)/.5},{"maturity":1,"rate":math.expm1(r)}],
            "swaps":[{"maturity":2,"rate":swap_rate,"payment_times":[.5,1,1.5,2],"accruals":[.5]*4}],"query_times":[0,.25,.5,1,1.5,2]})
        for time, discount in zip(result["query_times"], result["query_discounts"]):
            self.assertAlmostEqual(discount, math.exp(-r*time), places=11)
        self.assertLess(result["max_quote_residual"],1e-12)
        self.assertTrue(result["converged"])

    def test_negative_rate_curve_and_extrapolation_boundary(self):
        result=native.run("rates_curve",{"deposits":[{"maturity":1,"rate":-.01}],"query_times":[.5,1]})
        self.assertGreater(result["discount_factors"][0],1)
        self.assertEqual(result["negative_forward_segments"],1)
        with self.assertRaises(ValueError):
            native.run("rates_curve",{"deposits":[{"maturity":1,"rate":.02}],"query_times":[2]})
        extrapolated=native.run("rates_curve",{"deposits":[{"maturity":1,"rate":.02}],"query_times":[2],"extrapolate":True})
        self.assertAlmostEqual(extrapolated["query_discounts"][0],1/1.02**2)

    def test_zero_coupon_bond_exact_yield_duration_and_key_rates(self):
        p={"cashflow_times":[2],"cashflows":[100],"curve_times":[1,2],"discount_factors":[math.exp(-.04),math.exp(-.08)],"yield_frequency":2}
        result=native.run("bond",p)
        expected_y=2*math.expm1(.04/2)
        self.assertAlmostEqual(result["dirty_price"],100*math.exp(-.08),places=10)
        self.assertAlmostEqual(result["yield_to_maturity"],expected_y,places=11)
        self.assertAlmostEqual(result["macaulay_duration"],2,places=11)
        self.assertAlmostEqual(result["modified_duration"],2/(1+expected_y/2),places=10)
        self.assertAlmostEqual(result["yield_convexity"],2*2.5/(1+expected_y/2)**2,places=10)
        self.assertAlmostEqual(sum(result["key_rate_dv01"]),result["curve_dv01"],places=9)
        self.assertAlmostEqual(result["key_rate_dv01"][0],0,places=10)

    def test_coupon_bond_clean_market_yield_and_parallel_derivative(self):
        times=[.5,1,1.5,2]; cashflows=[2,2,2,102]; y=.05; accrued=.3
        market=sum(cf/(1+y/2)**(2*t) for cf,t in zip(cashflows,times))-accrued
        result=native.run("bond",{"cashflow_times":times,"cashflows":cashflows,"curve_times":[.5,1,2],"discount_factors":[math.exp(-.04*t) for t in [.5,1,2]],"accrued":accrued,"market_price":market})
        self.assertAlmostEqual(result["yield_to_maturity"],y,places=10)
        self.assertAlmostEqual(result["dirty_price"]-result["clean_price"],accrued)
        self.assertAlmostEqual(sum(result["key_rate_dv01"]),result["curve_dv01"],places=8)
        h=1e-5
        price=lambda rate:sum(cf/(1+rate/2)**(2*t) for cf,t in zip(cashflows,times))
        derivative=-(price(y+h)-price(y-h))/(2*h)/price(y)
        self.assertAlmostEqual(result["modified_duration"],derivative,places=7)

    def test_swap_parity_single_curve_and_multi_curve(self):
        times=[.5,1,1.5,2]; dfs=[math.exp(-.04*t) for t in times]
        par=(1-dfs[-1])/sum(.5*d for d in dfs)
        p={"payment_times":times,"accruals":[.5]*4,"curve_times":times,"discount_factors":dfs,"fixed_rate":par,"notional":1e6}
        payer=native.run("swap",p)
        self.assertAlmostEqual(payer["pv"],0,places=7)
        self.assertAlmostEqual(payer["par_rate"],par,places=11)
        p["fixed_rate"] = .06
        self.assertAlmostEqual(native.run("swap",p)["pv"],-native.run("swap",dict(p,payer=False))["pv"],places=8)
        p.update(projection_times=times,projection_discounts=[math.exp(-.05*t) for t in times])
        multi=native.run("swap",p)
        expected=sum(((math.exp(.05*.5)-1)-.06*.5)*df for df in dfs)*1e6
        self.assertAlmostEqual(multi["pv"],expected,places=7)
        self.assertTrue(multi["multi_curve"])

    def test_black76_reference_parity_and_greeks(self):
        p={"model":"black76","forward":100,"strike":100,"volatility":.2,"maturity":1,"discount_factor":math.exp(-.05)}
        result=native.run("option_models",p)
        expected=math.exp(-.05)*100*(2*.5*math.erfc(-.1/math.sqrt(2))-1)
        self.assertAlmostEqual(result["price"],expected,places=11)
        h=.001
        up=native.run("option_models",dict(p,forward=100+h))["price"]
        down=native.run("option_models",dict(p,forward=100-h))["price"]
        self.assertAlmostEqual(result["delta"],(up-down)/(2*h),places=7)
        self.assertAlmostEqual(result["gamma"],(up-2*result["price"]+down)/h**2,places=6)
        self.assertAlmostEqual(result["price"]-native.run("option_models",dict(p,option="put"))["price"],0,places=12)

    def test_bachelier_negative_rates_atm_price_and_normal_vega(self):
        p={"model":"bachelier","forward":-.01,"strike":-.01,"volatility":.005,"maturity":2,"discount_factor":.97}
        result=native.run("option_models",p)
        self.assertAlmostEqual(result["price"],.97*.005*math.sqrt(2)/math.sqrt(2*math.pi),places=14)
        self.assertAlmostEqual(result["delta"],.97/2,places=12)
        h=1e-6
        derivative=(native.run("option_models",dict(p,volatility=.005+h))["price"]-native.run("option_models",dict(p,volatility=.005-h))["price"])/(2*h)
        self.assertAlmostEqual(result["vega"],derivative,places=10)
        self.assertEqual(native.run("option_models",dict(p,maturity=0))["price"],0)

    def test_sabr_lognormal_limit_atm_and_near_atm_continuity(self):
        p={"forward":.03,"strikes":[.01,.02,.03,.04,.05],"maturity":3,"alpha":.25,"beta":1,"rho":-.3,"nu":0}
        flat=native.run("sabr",p)
        for vol in flat["implied_black_volatilities"]: self.assertAlmostEqual(vol,.25,places=12)
        self.assertEqual(flat["strike_arbitrage_violations"],[])
        p.update(alpha=.035,beta=.5,nu=.4,strikes=[.03*(1-1e-8),.03,.03*(1+1e-8)])
        smile=native.run("sabr",p)
        f=.03;a=.035;b=.5;r=-.3;v=.4;t=3
        atm=a/f**(1-b)*(1+((1-b)**2*a*a/(24*f**(2-2*b))+r*b*v*a/(4*f**(1-b))+(2-3*r*r)*v*v/24)*t)
        self.assertAlmostEqual(smile["atm_volatility"],atm,places=12)
        for vol in smile["implied_black_volatilities"]: self.assertLess(abs(vol-atm),1e-8)

    def test_rates_invalid_inputs_rejected(self):
        for method,p in [("rates_curve",{"deposits":[{"maturity":1,"rate":.03},{"maturity":1,"rate":.04}]}),
            ("bond",{"cashflow_times":[1],"cashflows":[-100],"curve_times":[1],"discount_factors":[.95]}),
            ("swap",{"payment_times":[1],"accruals":[-1],"curve_times":[1],"discount_factors":[.95]}),
            ("option_models",{"model":"black76","forward":-.01}),
            ("sabr",{"forward":.03,"strikes":[.02,.03],"rho":1})]:
            with self.subTest(method=method), self.assertRaises(ValueError): native.run(method,p)


if __name__ == "__main__":
    unittest.main()
