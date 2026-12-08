"""Independent cash/share, unitization, corporate action and cost identities."""
from copy import deepcopy
from decimal import Decimal, localcontext
import math
import random
import unittest

from quantlab import native


@unittest.skipUnless(native.available(),"Build the C++ engine")
class PaperNativeTests(unittest.TestCase):
    def ledger(self,events=None,marks=None,initial=10000,**controls):
        return native.run("paper_portfolio",{"base_currency":"CAD","initial_cash":initial,
            "events":events or [],"marks":marks or {},**controls})

    def rebalance(self,**changes):
        return native.run("paper_rebalance",{"cash":10000,"positions":{},"prices":{"A":100,"B":50},
            "target_weights":{"A":.5,"B":.4},**changes})

    def test_empty_cash_account_and_zero_cash_have_defined_units(self):
        result=self.ledger()
        self.assertEqual((result["cash"],result["equity"],result["units"],result["unit_nav"]),(10000,10000,10000,1))
        self.assertEqual(result["positions"],[])
        self.assertEqual(result["time_weighted_return"],0)
        self.assertEqual(result["max_drawdown"],0)
        zero=self.ledger(initial=0)
        self.assertEqual((zero["units"],zero["unit_nav"]),(0,1))

    def test_average_cost_realized_income_fees_and_split_reconcile(self):
        events=[{"type":"mark","prices":{"A":100}},
            {"type":"fill","symbol":"A","quantity":50,"price":100,"fee":5},
            {"type":"dividend","symbol":"A","amount":50},
            {"type":"mark","prices":{"A":110}},
            {"type":"fill","symbol":"A","quantity":-20,"price":110,"fee":2},
            {"type":"split","symbol":"A","ratio":2}]
        result=self.ledger(events,{"A":55})
        self.assertEqual(result["cash"],7243)
        self.assertEqual(result["equity"],10543)
        self.assertEqual(result["realized_pnl"],200)
        self.assertEqual(result["unrealized_pnl"],300)
        self.assertEqual(result["income"],50)
        self.assertEqual(result["fees"],7)
        self.assertEqual(result["net_pnl"],543)
        position=result["positions"][0]
        self.assertEqual((position["quantity"],position["cost_basis"],position["average_cost"]),(60,3000,50))
        self.assertEqual(result["reconciliation"]["residual"],0)

    def test_multiple_buys_use_weighted_average_and_closed_attribution_survives(self):
        result=self.ledger([
            {"type":"fill","symbol":"A","quantity":10,"price":100,"fee":1},
            {"type":"fill","symbol":"A","quantity":20,"price":130,"fee":2},
            {"type":"fill","symbol":"A","quantity":-30,"price":150,"fee":3}],{})
        self.assertEqual(result["positions"],[])
        self.assertEqual(result["realized_pnl"],900)
        self.assertEqual(result["equity"],10894)
        self.assertEqual(result["attribution"][0]["cost_basis"],0)
        self.assertEqual(result["attribution"][0]["realized_pnl"],900)

    def test_unitization_is_cashflow_neutral_and_drawdown_is_not_withdrawal_loss(self):
        events=[{"type":"mark","prices":{"A":100}},
            {"type":"fill","symbol":"A","quantity":10,"price":100},
            {"type":"mark","prices":{"A":110}},
            {"type":"external_flow","amount":1100},
            {"type":"fill","symbol":"A","quantity":10,"price":110},
            {"type":"mark","prices":{"A":99}},
            {"type":"fill","symbol":"A","quantity":-10,"price":99},
            {"type":"external_flow","amount":-990}]
        result=self.ledger(events,{"A":99},initial=1000)
        self.assertAlmostEqual(result["unit_nav"],.99,places=13)
        self.assertAlmostEqual(result["time_weighted_return"],-.01,places=13)
        self.assertAlmostEqual(result["max_drawdown"],.1,places=13)
        self.assertAlmostEqual(result["external_flows"],110)
        self.assertAlmostEqual(result["units"],1000)
        self.assertAlmostEqual(result["net_pnl"],-120)
        history=result["unit_nav_history"]
        for index in (3,7):
            before=history[index]["unit_nav"];after=history[index+1]["unit_nav"]
            self.assertAlmostEqual(before,after,places=13)

    def test_full_withdrawal_then_redeposit_retains_unit_nav_and_returns(self):
        result=self.ledger([{"type":"external_flow","amount":100},
            {"type":"interest","amount":10},{"type":"external_flow","amount":-110},
            {"type":"external_flow","amount":220}],initial=0)
        self.assertAlmostEqual(result["cash"],220)
        self.assertAlmostEqual(result["units"],200)
        self.assertAlmostEqual(result["unit_nav"],1.1)
        self.assertAlmostEqual(result["net_pnl"],10)

    def test_fees_and_negative_interest_are_economic_loss_not_external_flow(self):
        result=self.ledger([{"type":"fee","amount":10},{"type":"interest","amount":-5}],initial=100)
        self.assertEqual(result["equity"],85)
        self.assertEqual(result["external_flows"],0)
        self.assertEqual(result["net_pnl"],-15)
        self.assertAlmostEqual(result["max_drawdown"],.15)

    def test_preparatory_ex_dividend_mark_does_not_create_artificial_drawdown(self):
        result=self.ledger([{"type":"mark","prices":{"A":100}},
            {"type":"fill","symbol":"A","quantity":10,"price":100},
            {"type":"mark","prices":{"A":95},"record_history":False},
            {"type":"dividend","symbol":"A","amount":50}],{"A":95},initial=1000)
        self.assertEqual(result["equity"],1000)
        self.assertEqual(result["max_drawdown"],0)
        self.assertEqual(result["time_weighted_return"],0)
        self.assertEqual(len(result["unit_nav_history"]),5)

    def test_zero_nav_cannot_issue_infinite_new_units(self):
        with self.assertRaisesRegex(ValueError,"zero NAV"):
            self.ledger([{"type":"fee","amount":100},{"type":"external_flow","amount":100}],initial=100)

    def test_missing_or_partial_marks_never_become_zero_prices(self):
        fill={"type":"fill","symbol":"A","quantity":1,"price":10}
        with self.assertRaisesRegex(ValueError,"Missing mark"):
            self.ledger([fill],{})
        with self.assertRaisesRegex(ValueError,"Missing mark"):
            self.ledger([fill,{"type":"mark","prices":{"B":20}}],{"A":10})

    def test_cash_shorting_unknown_fields_and_invalid_actions_reject(self):
        invalid=[{"type":"fill","symbol":"A","quantity":-1,"price":10},
            {"type":"fill","symbol":"A","quantity":1001,"price":10},
            {"type":"fill","symbol":"A","quantity":1,"price":10,"fee":-1},
            {"type":"external_flow","amount":-10001},
            {"type":"dividend","symbol":"A","amount":5},
            {"type":"split","symbol":"A","ratio":2},
            {"type":"interest","amount":-10001},
            {"type":"fee","amount":-1},
            {"type":"mark","prices":{"A":0}},
            {"type":"fill","symbol":"A","quantity":1,"price":10,"currency":"USD"}]
        for event in invalid:
            with self.subTest(event=event),self.assertRaises(ValueError):self.ledger([event],{"A":10})
        for controls in ({"base_currency":"ALL"},{"initial_cash":True},{"surprise":1}):
            with self.subTest(controls=controls),self.assertRaises(ValueError):self.ledger(**controls)

    def test_fractional_rebalance_matches_independent_one_asset_post_cost_identity(self):
        result=self.rebalance(cash=1000,prices={"A":10},target_weights={"A":1},commission_bps=10,slippage_bps=20)
        expected_equity=1000/(1+.002+.001*1.002)
        self.assertAlmostEqual(result["equity_after"],expected_equity,places=10)
        self.assertAlmostEqual(result["positions_after"]["A"],expected_equity/10,places=10)
        self.assertAlmostEqual(result["cash_after"],0,places=10)
        self.assertAlmostEqual(result["commission"]+result["slippage_cost"],1000-expected_equity,places=10)

    def test_rebalance_sells_before_buying_and_replays_through_actual_ledger(self):
        result=self.rebalance(cash=0,positions={"A":100},target_weights={"B":.9},commission_bps=5,slippage_bps=10,fixed_fee=1)
        self.assertEqual([r["side"] for r in result["orders"]],["sell","buy"])
        events=[{"type":"mark","prices":{"A":100,"B":50}},
            {"type":"fill","symbol":"A","quantity":100,"price":100}]
        events.extend({k:row[k] for k in ("type","symbol","quantity","price","fee")} for row in result["orders"])
        replay=self.ledger(events,{"A":100,"B":50})
        self.assertAlmostEqual(replay["cash"],result["cash_after"],places=9)
        self.assertAlmostEqual(replay["equity"],result["equity_after"],places=9)
        self.assertLess(result["max_weight_error"],1e-12)

    def test_fixed_fee_piecewise_solver_prefers_existing_exact_target_without_trade(self):
        result=self.rebalance(cash=0,positions={"A":100},prices={"A":100},target_weights={"A":1},fixed_fee=100)
        self.assertEqual(result["orders"],[])
        self.assertEqual(result["equity_after"],10000)
        self.assertEqual(result["total_cost"],0)

    def test_nonfractional_targets_round_down_without_cash_overdraft(self):
        result=self.rebalance(cash=1000,prices={"A":333,"B":100},target_weights={"A":.5,"B":.5},
            commission_bps=10,slippage_bps=20,fixed_fee=1,allow_fractional=False)
        self.assertGreaterEqual(result["cash_after"],0)
        self.assertGreater(result["max_weight_error"],0)
        self.assertTrue(all(q==math.floor(q) for q in result["positions_after"].values()))
        self.assertAlmostEqual(result["equity_after"]+result["total_cost"],1000,places=9)

    def test_lot_policy_does_not_silently_round_fractional_mode(self):
        full=self.rebalance(cash=1000,prices={"A":300},target_weights={"A":1},lot_size=2)
        lots=self.rebalance(cash=1000,prices={"A":300},target_weights={"A":1},lot_size=2,allow_fractional=False)
        self.assertAlmostEqual(full["positions_after"]["A"],10/3)
        self.assertEqual(lots["positions_after"]["A"],2)
        self.assertAlmostEqual(lots["cash_after"],400)

    def test_rebalance_bad_weights_missing_prices_costs_and_short_positions_reject(self):
        invalid=[{"target_weights":{"A":1.1}}, {"target_weights":{"A":-.1}},
            {"target_weights":{"A":.8,"B":.3}}, {"positions":{"C":1}},
            {"positions":{"A":-1}}, {"commission_bps":-1}, {"slippage_bps":1001},
            {"fixed_fee":-1}, {"allow_fractional":1}, {"lot_size":0}, {"surprise":0}]
        for change in invalid:
            with self.subTest(change=change),self.assertRaises(ValueError):self.rebalance(**change)

    def test_explicit_order_costs_and_event_fields_are_native(self):
        result=native.run("paper_rebalance",{"cash":1000,"positions":{},"prices":{"A":10},
            "orders":[{"symbol":"A","quantity":20}],"commission_bps":10,"slippage_bps":20,"fixed_fee":1})
        self.assertAlmostEqual(result["events"][0]["price"],10.02)
        self.assertAlmostEqual(result["events"][0]["fee"],1.2004)
        self.assertAlmostEqual(result["cash_after"],798.3996)
        self.assertEqual(set(result["events"][0]),{"type","symbol","quantity","price","fee"})
        replay=self.ledger([{"type":"mark","prices":{"A":10}},*result["events"]],{"A":10},initial=1000)
        self.assertAlmostEqual(replay["equity"],result["equity_after"])

    def test_explicit_orders_reject_short_cash_unknown_fields_duplicates_and_wrong_lots(self):
        base={"cash":100,"positions":{},"prices":{"A":10},"orders":[{"symbol":"A","quantity":1}]}
        changes=[{"orders":[{"symbol":"A","quantity":-1}]},
            {"orders":[{"symbol":"A","quantity":20}]},
            {"orders":[{"symbol":"A","quantity":1},{"symbol":"A","quantity":1}]},
            {"orders":[{"symbol":"A","quantity":1,"limit":20}]},
            {"orders":[{"symbol":"A","quantity":1.5}],"allow_fractional":False},
            {"target_weights":{"A":1}}]
        for change in changes:
            with self.subTest(change=change),self.assertRaises(ValueError):native.run("paper_rebalance",{**base,**change})

    def test_large_holdings_cannot_sell_even_a_fraction_beyond_actual_inventory(self):
        events=[{"type":"fill","symbol":"A","quantity":5e11,"price":.01},
            {"type":"fill","symbol":"A","quantity":-(5e11+.25),"price":.01}]
        with self.assertRaisesRegex(ValueError,"Sell exceeds"):
            self.ledger(events,{"A":.01},initial=5e9)
        with self.assertRaisesRegex(ValueError,"sell exceeds"):
            native.run("paper_rebalance",{"cash":0,"positions":{"A":5e11},"prices":{"A":.01},"orders":[{"symbol":"A","quantity":-(5e11+.25)}]})

    def test_small_positive_expensive_fractional_remainder_is_not_erased(self):
        held=.1;sold=.1-1e-14
        result=self.ledger([{"type":"fill","symbol":"A","quantity":held,"price":1e12},
            {"type":"fill","symbol":"A","quantity":-sold,"price":1e12}],{"A":1e12},initial=1e11)
        self.assertEqual(len(result["positions"]),1)
        self.assertGreater(result["positions"][0]["quantity"],0)
        self.assertAlmostEqual(result["positions"][0]["market_value"],(held-sold)*1e12)
        self.assertAlmostEqual(result["equity"],1e11,delta=.0001)

    def test_aggregate_quantity_bound_and_strict_cash_no_clipping(self):
        with self.assertRaisesRegex(ValueError,"Aggregate held"):
            self.ledger([{"type":"fill","symbol":"A","quantity":1e12,"price":.001},
                {"type":"fill","symbol":"A","quantity":1,"price":.001}],{"A":.001},initial=2e9)
        with self.assertRaisesRegex(ValueError,"cash"):
            self.ledger([{"type":"fee","amount":10000.00000001}])
        result=self.rebalance(cash=999.99,prices={"A":7.13,"B":11.87},target_weights={"A":.5,"B":.5},commission_bps=3,slippage_bps=7)
        cash=999.99
        for row in result["events"]:cash-=row["quantity"]*row["price"]+row["fee"]
        self.assertEqual(cash,result["cash_after"])
        self.assertGreaterEqual(cash,0)

    def test_decimal_reference_randomized_weighted_average_accounting(self):
        rng=random.Random(1704)
        with localcontext() as ctx:
            ctx.prec=45
            for case in range(25):
                quantity=Decimal(0);cost=Decimal(0);cash=Decimal(100000);realized=Decimal(0);fees=Decimal(0);events=[]
                for i in range(20):
                    q=Decimal(rng.randint(1,20));price=Decimal(rng.randint(50,200));fee=Decimal(rng.randint(0,5))/10
                    if i%3==2 and quantity>0:
                        q=-min(q,quantity);removed=-q*cost/quantity;realized+=-q*price-removed;cost-=removed
                    else:cost+=q*price
                    quantity+=q;cash-=q*price+fee;fees+=fee
                    events.append({"type":"fill","symbol":"A","quantity":float(q),"price":float(price),"fee":float(fee)})
                result=self.ledger(events,{"A":125},initial=100000)
                expected_equity=cash+quantity*125
                for field,expected in (("cash",cash),("equity",expected_equity),("realized_pnl",realized),
                                       ("fees",fees),("unrealized_pnl",quantity*125-cost)):
                    with self.subTest(case=case,field=field):self.assertAlmostEqual(result[field],float(expected),delta=2e-9)


if __name__=="__main__":unittest.main()
