"""Native transaction-aware currency wealth bridges and rejection boundaries."""
from copy import deepcopy
from decimal import Decimal
import unittest

from quantlab import native
from scripts.validate_fx_ledger_reference import bridge_reference, sample_case, FIELDS, CURRENCIES, ANCHORS


@unittest.skipUnless(native.available(),"Build the C++ engine")
class FxLedgerNativeTests(unittest.TestCase):
    def run_case(self,params=None):return native.run("fx_ledger_attribution",params or sample_case())
    def assert_money(self,actual,expected):self.assertAlmostEqual(actual,float(expected),delta=2e-7+2e-11*abs(float(expected)))
    def cash_account(self,initial=1000,events=None):
        return {"id":"cash","currency":"USD","start":{"initial_cash":initial,"events":[],"marks":{}},"start_fx":{"CAD":1,"USD":1.4},
                "stages":[{"id":"next","events":events or [],"marks":{},"fx_rates":{"CAD":1,"USD":1.5}}]}

    def test_all_supported_event_types_reconcile_against_independent_cash_inventory(self):
        params=sample_case();actual=self.run_case(params);expected=bridge_reference(params)
        for name in FIELDS:self.assert_money(actual[name],expected[name])
        self.assertTrue(actual["accepted"]);self.assertTrue(actual["reconciliation"]["passed"])
        self.assertEqual({e["type"] for e in actual["events"]},{"mark","fill","fee","dividend","interest","external_flow","split","boundary_mark"})
        for a,b in zip(actual["events"],expected["events"]):
            for name in FIELDS:self.assert_money(a[name],b[name])

    def test_external_deposit_changes_wealth_without_becoming_pnl(self):
        r=self.run_case({"accounts":[self.cash_account(events=[{"type":"external_flow","amount":1000}])]})
        self.assert_money(r["gross_value_change"],1600);self.assert_money(r["net_external_flows"],1500)
        self.assert_money(r["total_pnl"],100);self.assert_money(r["local_pnl"],0);self.assert_money(r["fx_pnl"],100)

    def test_withdrawal_uses_event_fx_and_removes_capital_from_pnl(self):
        r=self.run_case({"accounts":[self.cash_account(events=[{"type":"external_flow","amount":-500}])]})
        self.assert_money(r["net_external_flows"],-750);self.assert_money(r["gross_value_change"],-650);self.assert_money(r["total_pnl"],100)

    def test_external_flow_cancellation_residue_is_non_economic_roundoff(self):
        account=self.cash_account(initial=1.1,events=[{"type":"external_flow","amount":.2}])
        r=self.run_case({"accounts":[account]});flow=r["events"][0]
        self.assertEqual(flow["price_pnl"],0);self.assertEqual(flow["flow_roundoff_pnl"],flow["local_pnl"])
        self.assert_money(flow["flow_roundoff_pnl"],0)

    def test_fee_at_first_event_has_explicit_interaction_and_cost_category(self):
        r=self.run_case({"accounts":[self.cash_account(events=[{"type":"fee","amount":2}])]})
        self.assert_money(r["local_pnl"],-2.8);self.assert_money(r["fee_pnl"],-2.8);self.assert_money(r["interaction_pnl"],-.2);self.assert_money(r["total_pnl"],97)

    def test_fill_fee_and_execution_effect_are_separated(self):
        params=sample_case();r=self.run_case(params);fills=[e for e in r["events"] if e["type"]=="fill"]
        self.assertLess(fills[0]["execution_pnl"],0);self.assertLess(fills[0]["fee_pnl"],0)
        for fill in fills:self.assert_money(fill["local_pnl"],fill["execution_pnl"]+fill["fee_pnl"])

    def test_dividend_and_interest_are_income_not_external_funding(self):
        r=self.run_case();income=[e for e in r["events"] if e["type"] in {"dividend","interest"}]
        self.assertTrue(all(e["net_external_flows"]==0 for e in income));self.assert_money(r["dividend_pnl"],15);self.assert_money(r["interest_pnl"],3)

    def test_splits_are_economically_neutral_with_roundoff_reported(self):
        split=next(e for e in self.run_case()["events"] if e["type"]=="split")
        self.assert_money(split["total_pnl"],0);self.assert_money(split["split_roundoff_pnl"],0)

    def test_unpersisted_endpoint_marks_are_explicit_boundary_events(self):
        params=sample_case();r=self.run_case(params);last=r["events"][-1]
        self.assertEqual(last["type"],"boundary_mark");self.assertIsNone(last["original_event_index"])
        self.assert_money(last["equity_after_local"]-last["equity_before_local"],50)
        self.assert_money(last["price_pnl"],72.5)

    def test_suppressed_mark_history_does_not_hide_price_changes(self):
        params=sample_case();params["accounts"][0]["stages"][0]["events"][0]["record_history"]=False
        r=self.run_case(params);self.assertEqual(r["events"][0]["type"],"mark");self.assert_money(r["events"][0]["local_effect_local"],200)

    def test_empty_stage_applies_fx_once_at_boundary(self):
        r=self.run_case({"accounts":[self.cash_account()]});self.assertEqual(len(r["events"]),1)
        self.assertEqual(r["events"][0]["type"],"boundary_mark");self.assert_money(r["fx_pnl"],100);self.assert_money(r["local_pnl"],0)

    def test_zero_interval_returns_same_values_with_zero_pnl(self):
        account=self.cash_account();account["stages"]=[];r=self.run_case({"accounts":[account]})
        self.assert_money(r["equity_start"],1400);self.assert_money(r["equity_end"],1400);self.assertEqual(r["events"],[]);self.assert_money(r["total_pnl"],0)

    def test_zero_capital_full_withdrawal_and_reseed(self):
        account=self.cash_account(initial=0,events=[{"type":"external_flow","amount":100}])
        account["stages"].append({"id":"withdraw","events":[{"type":"external_flow","amount":-100}],"marks":{},"fx_rates":{"CAD":1,"USD":1.6}})
        account["stages"].append({"id":"reseed","events":[{"type":"external_flow","amount":100}],"marks":{},"fx_rates":{"CAD":1,"USD":1.7}})
        params={"accounts":[account]};r=self.run_case(params);ref=bridge_reference(params)
        for name in FIELDS:self.assert_money(r[name],ref[name])

    def test_all_reporting_currencies_and_quote_pivot_invariance(self):
        for reporting in CURRENCIES:
            params=sample_case(reporting);r=self.run_case(params);ref=bridge_reference(params)
            for name in FIELDS:self.assert_money(r[name],ref[name])
            converted=deepcopy(params);converted["quote_currency"]="USD"
            for account in converted["accounts"]:
                for rates in [account["start_fx"],*(stage["fx_rates"] for stage in account["stages"])]:
                    divisor=rates["USD"]
                    for currency in rates:rates[currency]/=divisor
            q=self.run_case(converted)
            for name in FIELDS:self.assert_money(q[name],r[name])

    def test_reporting_currency_local_account_has_no_fx_or_interaction(self):
        params=sample_case("USD");r=self.run_case(params);self.assertEqual(r["fx_pnl"],0);self.assertEqual(r["interaction_pnl"],0)

    def test_account_permutation_preserves_aggregate_money(self):
        params=sample_case();other=deepcopy(params["accounts"][0]);other["id"]="other";other["currency"]="EUR";params["accounts"].append(other)
        original=self.run_case(params);params["accounts"].reverse();permuted=self.run_case(params)
        for name in FIELDS:self.assert_money(original[name],permuted[name])

    def test_same_fx_stage_regrouping_preserves_all_components(self):
        account=self.cash_account(events=[{"type":"external_flow","amount":100},{"type":"fee","amount":2}]);a=self.run_case({"accounts":[account]})
        account["stages"]=[{"id":"flow","events":[{"type":"external_flow","amount":100}],"marks":{},"fx_rates":{"CAD":1,"USD":1.5}},
                           {"id":"fee","events":[{"type":"fee","amount":2}],"marks":{},"fx_rates":{"CAD":1,"USD":1.5}}]
        b=self.run_case({"accounts":[account]})
        for name in FIELDS:self.assert_money(a[name],b[name])

    def test_unknown_fields_and_wrong_types_reject(self):
        mutations=[lambda p:p.update(extra=1),lambda p:p["accounts"][0].update(extra=1),lambda p:p["accounts"][0]["start"].update(extra=1),
                   lambda p:p["accounts"][0]["stages"][0].update(extra=1),lambda p:p["accounts"][0]["start"].update(initial_cash=True),
                   lambda p:p["accounts"][0]["stages"][0]["events"][0].update(record_history="false")]
        for mutate in mutations:
            with self.subTest(mutate=mutate):
                p=sample_case();mutate(p)
                with self.assertRaises(ValueError):self.run_case(p)

    def test_missing_currency_wrong_quote_invalid_rates_and_coverage_reject(self):
        mutations=[lambda p:p["accounts"][0]["start_fx"].pop("USD"),lambda p:p["accounts"][0]["start_fx"].update(CAD=2),
                   lambda p:p["accounts"][0]["start_fx"].update(USD=0),lambda p:p["accounts"][0]["start_fx"].update(USD=True),
                   lambda p:p["accounts"][0]["start_fx"].update(USD=1e13),lambda p:p["accounts"][0]["stages"][0]["fx_rates"].pop("EUR"),
                   lambda p:p["accounts"][0].update(currency="CNY")]
        for mutate in mutations:
            with self.subTest(mutate=mutate):
                p=sample_case();mutate(p)
                with self.assertRaises(ValueError):self.run_case(p)

    def test_duplicate_accounts_and_stage_ids_reject(self):
        p=sample_case();p["accounts"].append(deepcopy(p["accounts"][0]))
        with self.assertRaises(ValueError):self.run_case(p)
        p=sample_case();p["accounts"][0]["stages"][1]["id"]="first"
        with self.assertRaises(ValueError):self.run_case(p)

    def test_paper_ledger_overspend_shorting_and_missing_marks_reject(self):
        for event in ({"type":"fee","amount":20000},{"type":"external_flow","amount":-20000},
                      {"type":"fill","symbol":"A","quantity":-1000,"price":100}):
            p=sample_case();p["accounts"][0]["stages"][0]["events"]= [event]
            with self.assertRaises(ValueError):self.run_case(p)
        p=sample_case();p["accounts"][0]["stages"][-1]["marks"]={}
        with self.assertRaises(ValueError):self.run_case(p)

    def test_account_stage_and_shadow_event_budgets_reject(self):
        p={"accounts":[{**self.cash_account(),"id":str(i)} for i in range(21)]}
        with self.assertRaises(ValueError):self.run_case(p)
        a=self.cash_account();a["stages"]=[{**a["stages"][0],"id":str(i)} for i in range(501)]
        with self.assertRaises(ValueError):self.run_case({"accounts":[a]})
        a=self.cash_account();a["start"]["events"]=[{"type":"mark","prices":{}}]*20000
        with self.assertRaises(ValueError):self.run_case({"accounts":[a]})

    def test_empty_accounts_nonarrays_invalid_identifiers_and_scale_reject(self):
        cases=[{"accounts":[]},{"accounts":{}},{"accounts":[{**self.cash_account(),"id":"bad id"}]}]
        a=self.cash_account();a["start"]["initial_cash"]=1e13;cases.append({"accounts":[a]})
        a=self.cash_account();a["stages"][0]["events"]={};cases.append({"accounts":[a]})
        for p in cases:
            with self.subTest(p=p):
                with self.assertRaises(ValueError):self.run_case(p)


if __name__=="__main__":unittest.main()
