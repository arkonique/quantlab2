"""Native reporting cross rates, frozen-holdings identities and invalid inputs."""
from copy import deepcopy
from decimal import Decimal, localcontext
import math
import unittest

from quantlab import native


CURRENCIES=("CAD","USD","EUR","GBP","JPY","CHF","AUD","NZD")
RATES={"CAD":1,"USD":1.4,"EUR":1.5,"GBP":1.8,"JPY":.01,"CHF":1.6,"AUD":.9,"NZD":.8}


@unittest.skipUnless(native.available(),"Build the C++ engine")
class FxNativeTests(unittest.TestCase):
    def consolidate(self,**changes):
        params={"reporting_currency":"CAD","quote_currency":"CAD","fx_rates":RATES,
            "accounts":[{"id":"cad","currency":"CAD","cash":100,"positions":[]},
                {"id":"usd","currency":"USD","cash":20,"positions":[{"instrument_id":"nasdaq:Ab.c-1","market_value":1000}]}]}
        params.update(changes)
        return native.run("currency_consolidation",params)

    def attribution(self,**changes):
        params={"reporting_currency":"CAD","quote_currency":"CAD","fx_start":{"CAD":1,"USD":1.4},
            "fx_end":{"CAD":1,"USD":1.3},"holdings":[{"id":"usd:A","currency":"USD","quantity":10,"price_start":100,"price_end":110}]}
        params.update(changes)
        return native.run("fx_attribution",params)

    def test_consolidated_cash_positions_and_fx_delta_reconcile(self):
        state=self.consolidate()
        self.assertEqual(state["equity"],1528)
        self.assertEqual(state["cash"],128)
        self.assertEqual(state["position_value"],1400)
        self.assertEqual(state["accounts"][1]["equity_local"],1020)
        self.assertEqual(state["positions"][0]["market_value_base"],1400)
        exposures={row["currency"]:row for row in state["currency_exposures"]}
        self.assertEqual(exposures["CAD"]["fx_delta_base"],0)
        self.assertEqual(exposures["USD"]["fx_delta_base"],1428)
        self.assertAlmostEqual(sum(row["weight"] for row in exposures.values()),1)
        self.assertTrue(state["reconciliation"]["passed"])

    def test_all_eight_reporting_currencies_use_pivot_ratio(self):
        for reporting in CURRENCIES:
            with self.subTest(reporting=reporting):
                state=self.consolidate(reporting_currency=reporting)
                self.assertAlmostEqual(state["equity"],1528/RATES[reporting],delta=1e-9)
                for row in state["accounts"]:
                    self.assertAlmostEqual(row["fx_rate"],RATES[row["currency"]]/RATES[reporting])

    def test_non_cad_quote_currency_and_triangle_identity(self):
        usd_rates={c:rate/RATES["USD"] for c,rate in RATES.items()}
        cad=self.consolidate(reporting_currency="EUR")
        usd=self.consolidate(reporting_currency="EUR",quote_currency="USD",fx_rates=usd_rates)
        self.assertAlmostEqual(cad["equity"],usd["equity"])
        jpy=self.consolidate(reporting_currency="JPY")
        self.assertAlmostEqual(jpy["equity"]*.01/1.5,cad["equity"])

    def test_scenarios_shock_reporting_cross_rate_and_leave_local_values_frozen(self):
        state=self.consolidate(scenarios=[{"id":"usd-down","shocks":{"USD":-.1}},
            {"id":"none","shocks":{}},{"id":"max","shocks":{"USD":10,"CAD":0}}])
        self.assertAlmostEqual(state["scenarios"][0]["pnl"],-142.8)
        self.assertEqual(state["scenarios"][1]["pnl"],0)
        self.assertAlmostEqual(state["scenarios"][2]["pnl"],14280)
        noncad=self.consolidate(reporting_currency="USD",scenarios=[{"id":"cad","shocks":{"CAD":.1}}])
        self.assertAlmostEqual(noncad["scenarios"][0]["pnl"],100/1.4*.1)

    def test_zero_equity_has_null_weights_and_returns(self):
        state=self.consolidate(accounts=[{"id":"zero","currency":"USD","cash":0,"positions":[]}],
            scenarios=[{"id":"zero","shocks":{"USD":.1}}])
        self.assertEqual(state["equity"],0)
        self.assertIsNone(state["currency_exposures"][0]["weight"])
        self.assertIsNone(state["scenarios"][0]["return"])
        self.assertEqual(self.consolidate(accounts=[])["currency_exposures"],[])

    def test_repeated_instrument_across_distinct_accounts_is_not_netting(self):
        accounts=[{"id":"a","currency":"CAD","cash":0,"positions":[{"instrument_id":"same","market_value":1}]},
            {"id":"b","currency":"USD","cash":0,"positions":[{"instrument_id":"same","market_value":2}]}]
        state=self.consolidate(accounts=accounts)
        self.assertEqual(len(state["positions"]),2)
        self.assertAlmostEqual(state["equity"],3.8)

    def test_account_permutation_preserves_totals_and_exposures(self):
        accounts=[{"id":str(i),"currency":c,"cash":i+.25,"positions":[{"instrument_id":"A","market_value":i*100.125}]} for i,c in enumerate(CURRENCIES)]
        a=self.consolidate(accounts=accounts);b=self.consolidate(accounts=list(reversed(accounts)))
        for field in ("equity","cash","position_value"):self.assertAlmostEqual(a[field],b[field])
        self.assertEqual(a["currency_exposures"],b["currency_exposures"])

    def test_fixed_quantity_pnl_has_asset_fx_and_interaction(self):
        result=self.attribution()
        for name,expected in {"equity_start":1400,"equity_end":1430,"total_pnl":30,"asset_pnl":140,"fx_pnl":-100,"interaction_pnl":-10}.items():
            self.assertAlmostEqual(result[name],expected)
        self.assertEqual(result["positions"][0]["fx_start"],1.4)
        self.assertTrue(result["reconciliation"]["passed"])

    def test_cash_has_only_fx_pnl_and_reporting_cash_has_no_pnl(self):
        holdings=[{"id":c,"currency":c,"quantity":500,"price_start":1,"price_end":1} for c in ("CAD","USD")]
        result=self.attribution(holdings=holdings)
        self.assertEqual(result["asset_pnl"],0)
        self.assertEqual(result["interaction_pnl"],0)
        self.assertAlmostEqual(result["fx_pnl"],-50)
        self.assertEqual(result["positions"][0]["total_pnl"],0)

    def test_reporting_currency_change_uses_both_endpoint_denominators(self):
        result=self.attribution(reporting_currency="USD",holdings=[{"id":"cad","currency":"CAD","quantity":10,"price_start":100,"price_end":110}])
        with localcontext() as ctx:
            ctx.prec=50
            expected=Decimal(1100)/Decimal("1.3")-Decimal(1000)/Decimal("1.4")
        self.assertAlmostEqual(result["total_pnl"],float(expected),places=11)
        self.assertAlmostEqual(result["total_pnl"],sum(result[f] for f in ("asset_pnl","fx_pnl","interaction_pnl")),places=11)

    def test_zero_quantity_prices_and_complete_local_loss_are_defined(self):
        result=self.attribution(holdings=[{"id":"zero","currency":"USD","quantity":0,"price_start":0,"price_end":100},
            {"id":"loss","currency":"USD","quantity":2,"price_start":100,"price_end":0}])
        self.assertEqual(result["positions"][0]["total_pnl"],0)
        self.assertAlmostEqual(result["total_pnl"],-280)
        self.assertEqual(self.attribution(holdings=[])["total_pnl"],0)

    def test_composite_holding_identifier_accepts_full_account_and_instrument_ids(self):
        result=self.attribution(holdings=[{"id":"a"*80+":"+"x"*80,"currency":"USD","quantity":1,"price_start":1,"price_end":1}])
        self.assertEqual(len(result["positions"][0]["id"]),161)

    def test_missing_nonpositive_unknown_and_nonidentity_fx_reject(self):
        invalid=[{"CAD":1},{"CAD":1,"USD":0},{"CAD":1,"USD":-1},{"CAD":1,"USD":True},
            {"CAD":1,"USD":1.4,"BTC":2},{"CAD":1.0000000000001,"USD":1.4},
            {"CAD":1,"USD":1e13},{"CAD":1,"USD":1e-13}]
        for rates in invalid:
            with self.subTest(rates=rates),self.assertRaises(ValueError):self.consolidate(fx_rates=rates)
        with self.assertRaises(ValueError):self.consolidate(fx_rates={"CAD":1,"USD":1e12,"JPY":1e-12},reporting_currency="JPY")

    def test_duplicate_accounts_and_positions_and_negative_balances_reject(self):
        account={"id":"a","currency":"USD","cash":0,"positions":[]}
        bad=[[account,account],[{**account,"cash":-1}],[{**account,"cash":True}],
            [{**account,"positions":[{"instrument_id":"A","market_value":1}]*2}],
            [{**account,"positions":[{"instrument_id":"A","market_value":-1}]}],
            [{**account,"currency":"BTC"}],[{**account,"id":""}],[{**account,"cash":1e16}]]
        for accounts in bad:
            with self.subTest(accounts=accounts),self.assertRaises(ValueError):self.consolidate(accounts=accounts)

    def test_invalid_scenarios_reject(self):
        bad=[[{"id":"s","shocks":{"CAD":.1}}],[{"id":"s","shocks":{"USD":-1}}],
            [{"id":"s","shocks":{"USD":10.01}}],[{"id":"s","shocks":{"BTC":0}}],
            [{"id":"s","shocks":{"USD":True}}],[{"id":"s","shocks":{}}]*2]
        for scenarios in bad:
            with self.subTest(scenarios=scenarios),self.assertRaises(ValueError):self.consolidate(scenarios=scenarios)

    def test_unknown_nested_fields_and_excess_counts_reject(self):
        for params in ({"accounts":[{"id":"a","currency":"CAD","cash":0,"positions":[],"ignored":1}]},
            {"accounts":[{"id":"a","currency":"CAD","cash":0,"positions":[{"instrument_id":"a","market_value":1,"price":1}]}]},
            {"scenarios":[{"id":"s","shocks":{},"ignored":1}]},
            {"accounts":[{"id":str(i),"currency":"CAD","cash":0,"positions":[]} for i in range(101)]},
            {"accounts":[{"id":"a","currency":"CAD","cash":0,"positions":[{"instrument_id":str(i),"market_value":0} for i in range(201)]}]}):
            with self.subTest(params=params),self.assertRaises(ValueError):self.consolidate(**params)

    def test_attribution_rejects_changing_coverage_duplicate_negative_or_unbounded_holdings(self):
        holding={"id":"a","currency":"USD","quantity":1,"price_start":1,"price_end":1}
        for params in ({"fx_end":{"CAD":1,"USD":1.3,"EUR":1.5}},
            {"fx_end":{"CAD":1,"EUR":1.5}},{"holdings":[holding,holding]},
            {"holdings":[{**holding,"quantity":-1}]},{"holdings":[{**holding,"price_end":-1}]},
            {"holdings":[{**holding,"quantity":True}]},{"holdings":[{**holding,"cashflow":1}]},
            {"holdings":[{**holding,"quantity":1e15,"price_start":1e15}]}):
            with self.subTest(params=params),self.assertRaises(ValueError):self.attribution(**params)

    def test_large_values_and_tiny_remainders_remain_finite(self):
        result=self.attribution(holdings=[{"id":"large","currency":"USD","quantity":1e9,"price_start":1e10,"price_end":1e10+.01}])
        self.assertTrue(all(math.isfinite(result[k]) for k in ("equity_start","equity_end","total_pnl","asset_pnl","fx_pnl","interaction_pnl")))
        self.assertLessEqual(abs(result["reconciliation"]["residual"]),result["reconciliation"]["tolerance"])


if __name__=="__main__":unittest.main()
