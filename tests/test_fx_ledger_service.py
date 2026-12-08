"""Transaction-aware reporting bindings; every rate/book below is synthetic."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from decimal import Decimal, localcontext
import json
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import patch
import uuid

from quantlab import fx, fx_ledger, native
from quantlab.service import Service
from quantlab.store import digest, utcnow
from test_fx_service import MemorySnapshot, source_fixture


class FXLedgerSelectionTests(unittest.TestCase):
    def test_observed_previous_date_is_explicit_and_rates_are_not_interpolated(self):
        snapshot = MemorySnapshot(source_fixture(values=[("2026-12-04", "1.35")]))
        service = SimpleNamespace(store=snapshot)
        cutoff = fx._instant("2026-12-06T22:00:00Z")
        pool = fx_ledger._pool(service, {"dataset_ids": ["PURE_FIXTURE"]}, {"USD", "CAD"}, cutoff)
        receipt = {"id": "PAPER", "account_id": "ACCOUNT", "as_of": "2026-12-05T16:00:00Z"}
        rates, binding = fx_ledger._checkpoint_fx(pool, receipt, as_of=cutoff, max_age=7, max_lag=1)
        self.assertEqual(rates, {"CAD": 1, "USD": 1.35})
        self.assertEqual((binding["date"], binding["lag_days"]), ("2026-12-04", 1))
        self.assertTrue(binding["retrospective_availability"])
        self.assertIn("previous-observation carry", binding["alignment"])
        with self.assertRaisesRegex(ValueError, "max_fx_lag_days"):
            fx_ledger._checkpoint_fx(pool, receipt, as_of=cutoff, max_age=7, max_lag=0)
        with self.assertRaisesRegex(ValueError, "max_age_days"):
            fx_ledger._checkpoint_fx(pool, receipt, as_of=cutoff, max_age=0, max_lag=7)

    def test_source_cutoff_and_mutually_exclusive_pool_controls(self):
        snapshot = MemorySnapshot(source_fixture())
        service = SimpleNamespace(store=snapshot)
        cutoff = fx._instant("2026-12-06T19:00:00Z")
        with self.assertRaisesRegex(ValueError, "received after"):
            fx_ledger._pool(service, {"dataset_ids": ["PURE_FIXTURE"]}, {"USD", "CAD"}, cutoff)
        with self.assertRaisesRegex(ValueError, "not both"):
            fx_ledger._pool(service, {"dataset_ids": ["PURE_FIXTURE"], "latest_saved": True}, {"USD"}, cutoff)
        with self.assertRaisesRegex(ValueError, "requires dataset_ids"):
            fx_ledger._pool(service, {}, {"USD"}, cutoff)

    def test_cad_only_checkpoint_needs_no_foreign_rate_or_snapshot(self):
        cutoff = fx._instant("2026-12-06T20:00:00Z")
        pool = fx_ledger._pool(SimpleNamespace(store=None), {}, {"CAD"}, cutoff)
        receipt = {"id": "PAPER", "account_id": "ACCOUNT", "as_of": "2026-12-06T16:00:00Z"}
        rates, binding = fx_ledger._checkpoint_fx(pool, receipt, as_of=cutoff, max_age=7, max_lag=0)
        self.assertEqual(rates, {"CAD": 1})
        self.assertEqual(binding["sources"], [])
        self.assertEqual(binding["lag_days"], 0)


@unittest.skipUnless(native.available(), "Build the C++ core")
class FXLedgerServiceTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.service = Service(temporary.name)
        self.store = self.service.store
        now = datetime.now(timezone.utc)
        self.day0 = (now-timedelta(days=3)).date().isoformat()
        self.day1 = (now-timedelta(days=2)).date().isoformat()
        self.t0 = self.day0+"T12:00:00Z"
        self.t1 = self.day1+"T12:00:00Z"
        self.received = (now-timedelta(minutes=1)).isoformat()

    def saved(self, currency="USD", values=None, received=None):
        return self.store.save_dataset(source_fixture(currency, values or [(self.day0, "1.30"), (self.day1, "1.40")],
            fetched_at=received or self.received), "Explicit synthetic ledger FX fixture")

    def opened(self, currency="USD", cash=10000):
        return self.service.paper({"action": "create", "request_id": uuid.uuid4().hex, "name": "Synthetic ledger FX fixture",
            "base_currency": currency, "initial_cash": cash, "as_of": self.t0})

    def quote(self, price, instant=None, currency="USD"):
        instant = instant or self.t1
        return {"instrument_id": "FIXTURE_A", "symbol": "FIXTURE_A", "currency": currency, "price": price,
                "event_time": instant, "available_at": instant, "source_reference": "Synthetic ledger FX quote",
                "price_basis": "raw", "manual": True}

    def mutate(self, previous, action, instant=None, **values):
        return self.service.paper({"action": action, "request_id": uuid.uuid4().hex, "account_id": previous["account_id"],
            "expected_revision": previous["revision"], "as_of": instant or self.t1, **values})

    def selection(self, first, last, **values):
        return {"as_of": utcnow(), "start_receipt_ids": [first["id"]], "end_receipt_ids": [last["id"]],
                "reporting_currency": "CAD", "latest_saved": True, **values}

    def run_ledger(self, first, last, **values):
        selection = self.selection(first, last, **values)
        return self.service.run({"method": fx_ledger.METHOD, "params": {}, "fx_selection": selection, "as_of": selection["as_of"]})

    def history(self):
        first = self.opened()
        buy = self.mutate(first, "trade", instant=self.t0, instrument_id="FIXTURE_A", side="buy", quantity=10,
                          quotes=[self.quote(100, self.t0)], commission_bps=10, slippage_bps=20)
        mark = self.mutate(buy, "mark", quotes=[self.quote(110)])
        dividend = self.mutate(mark, "corporate_action", event_type="dividend", instrument_id="FIXTURE_A", amount=20)
        fund = self.mutate(dividend, "fund", amount=500)
        fee = self.mutate(fund, "corporate_action", event_type="fee", amount=3)
        split = self.mutate(fee, "corporate_action", event_type="split", instrument_id="FIXTURE_A", ratio=2,
                            quotes=[self.quote(55)])
        interest = self.mutate(split, "corporate_action", event_type="interest", amount=5)
        sell = self.mutate(interest, "trade", instrument_id="FIXTURE_A", side="sell", quantity=5,
                           quotes=[self.quote(56)], commission_bps=10, slippage_bps=20)
        return [first, buy, mark, dividend, fund, fee, split, interest, sell]

    def test_complete_mixed_event_bridge_native_cashflow_exclusion_and_archived_replay(self):
        path = self.history()
        self.saved()
        with patch.object(Service, "fetch", side_effect=AssertionError("Ledger reports cannot fetch")):
            receipt = self.run_ledger(path[0], path[-1])
        result = receipt["result"]
        self.assertTrue(result["accepted"])
        self.assertTrue(result["reconciliation"]["passed"])
        self.assertEqual([stage["id"] for stage in receipt["params"]["accounts"][0]["stages"]], [item["id"] for item in path[1:]])
        self.assertEqual(len(receipt["data_binding"]["fx_checkpoints"]), len(path))
        self.assertTrue(all(item["retrospective_availability"] for item in receipt["data_binding"]["fx_checkpoints"]))
        with localcontext() as ctx:
            ctx.prec = 50
            expected = Decimal(str(path[-1]["state"]["equity"]))*Decimal("1.4")-Decimal("10000")*Decimal("1.3")-Decimal("500")*Decimal("1.4")
            self.assertAlmostEqual(result["total_pnl"], float(expected), places=7)
        self.assertAlmostEqual(result["net_external_flows"], 700)
        self.assertAlmostEqual(result["dividend_pnl"], 28)
        self.assertAlmostEqual(result["interest_pnl"], 7)
        self.assertLess(result["fee_pnl"], 0)
        self.assertTrue(self.service.reproduce(receipt["id"])["matches"])
        self.assertEqual(self.service.fx_status()["recent_runs"][0]["method"], fx_ledger.METHOD)

    def test_old_binding_stays_frozen_after_later_quotes_funding_and_fx_revisions(self):
        first = self.opened()
        last = self.mutate(first, "fund", amount=500)
        self.saved()
        frozen = self.run_ledger(first, last)
        self.mutate(last, "fund", amount=100)
        self.saved(values=[(self.day0, "1.31"), (self.day1, "1.41")], received=utcnow())
        later = self.run_ledger(first, last)
        self.assertNotEqual(frozen["params"], later["params"])
        self.assertEqual(frozen["result"]["local_pnl"], 0)
        self.assertTrue(self.service.reproduce(frozen["id"])["matches"])
        self.assertTrue(self.service.reproduce(later["id"])["matches"])

    def test_flow_round_trip_is_not_reported_as_local_pnl(self):
        first = self.opened()
        funded = self.mutate(first, "fund", amount=500)
        last = self.mutate(funded, "fund", amount=-500)
        self.saved()
        result = self.run_ledger(first, last)["result"]
        self.assertEqual(result["net_external_flows"], 0)
        self.assertEqual(result["local_pnl"], 0)
        self.assertEqual(result["interaction_pnl"], 0)
        self.assertAlmostEqual(result["total_pnl"], 1000)

    def test_cad_only_zero_interval_and_event_interval_need_no_fx_provider(self):
        first = self.opened("CAD", 1000)
        same = self.run_ledger(first, first)
        self.assertEqual(same["result"]["total_pnl"], 0)
        self.assertEqual(same["params"]["accounts"][0]["stages"], [])
        last = self.mutate(first, "fund", amount=500)
        result = self.run_ledger(first, last)["result"]
        self.assertEqual(result["net_external_flows"], 500)
        self.assertEqual(result["total_pnl"], 0)
        self.assertTrue(self.service.reproduce(same["id"])["matches"])

    def test_endpoint_sets_order_ages_controls_and_previews_are_checked(self):
        first = self.opened()
        last = self.mutate(first, "fund", amount=500)
        other = self.opened()
        source = self.saved()
        invalid = [({"end_receipt_ids": [other["id"]]}, "identical account set"),
                   ({"start_receipt_ids": [last["id"]], "end_receipt_ids": [first["id"]]}, "chronological"),
                   ({"max_account_age_days": 0}, "stale"), ({"max_age_days": 0}, "stale"),
                   ({"latest_saved": 1}, "boolean"), ({"dataset_ids": [source["id"]]}, "not both"),
                   ({"max_fx_lag_days": -1}, "integer"), ({"unexpected": 1}, "Unknown")]
        for controls, message in invalid:
            with self.subTest(controls=controls), self.assertRaisesRegex(ValueError, message):
                fx_ledger.prepare(self.service, self.selection(first, last, **controls), {})
        with self.assertRaisesRegex(ValueError, "params must be empty"):
            fx_ledger.prepare(self.service, self.selection(first, last), {"cash": 1})
        # Empty target weights still produce a valid frozen preview for a cash-only account.
        preview = self.mutate(last, "rebalance_preview", target_weights={})
        with self.assertRaisesRegex(ValueError, "not previews"):
            fx_ledger.prepare(self.service, self.selection(first, preview), {})

    def test_intermediate_history_and_event_chain_tampering_reject(self):
        first = self.opened()
        middle = self.mutate(first, "fund", amount=500)
        last = self.mutate(middle, "fund", amount=200)
        self.saved()
        with self.store.connect() as db:
            db.execute("UPDATE paper_valuations SET summary_hash=? WHERE receipt_id=?", ("0"*64, middle["id"]))
        with self.assertRaisesRegex(RuntimeError, "history|summary"):
            fx_ledger.prepare(self.service, self.selection(first, last), {})

    def test_missing_intermediate_checkpoint_receipt_rejects_complete_interval(self):
        first = self.opened()
        middle = self.mutate(first, "fund", amount=500)
        last = self.mutate(middle, "fund", amount=200)
        self.saved()
        with self.store.connect() as db:
            db.execute("DELETE FROM paper_receipts WHERE id=?", (middle["id"],))
        with self.assertRaises((KeyError, RuntimeError)):
            fx_ledger.prepare(self.service, self.selection(first, last), {})

    def test_source_lag_conflicts_and_earliest_missing_observations_reject(self):
        first = self.opened()
        last = self.mutate(first, "fund", amount=500)
        source = self.saved(values=[(self.day1, "1.4")])
        with self.assertRaisesRegex(ValueError, "on or before"):
            fx_ledger.prepare(self.service, self.selection(first, last), {})
        self.saved(values=[(self.day0, "1.3"), (self.day1, "1.4")])
        self.saved(values=[(self.day0, "1.31"), (self.day1, "1.4")])
        with self.assertRaisesRegex(ValueError, "Conflicting same-time"):
            fx_ledger.prepare(self.service, self.selection(first, last), {})

    def test_explicit_shared_pool_and_reporting_currency_need_every_exact_series(self):
        first = self.opened()
        last = self.mutate(first, "fund", amount=500)
        usd = self.saved()
        selection = self.selection(first, last, latest_saved=False, dataset_ids=[usd["id"]], reporting_currency="EUR")
        with self.assertRaisesRegex(ValueError, "common observed"):
            fx_ledger.prepare(self.service, selection, {})
        eur = self.saved("EUR", [(self.day0, "1.5"), (self.day1, "1.6")])
        selection["dataset_ids"].append(eur["id"])
        receipt = self.service.run({"method": fx_ledger.METHOD, "fx_selection": selection})
        self.assertAlmostEqual(receipt["result"]["equity_start"], 10000*1.3/1.5)
        self.assertTrue(self.service.reproduce(receipt["id"])["matches"])

    def test_frozen_checkpoint_source_row_and_dependency_integrity_reject_changes(self):
        first = self.opened()
        last = self.mutate(first, "fund", amount=500)
        self.saved()
        _, binding, _, _ = fx_ledger.prepare(self.service, self.selection(first, last), {})
        self.assertTrue(fx_ledger.verify_binding(self.store, binding))
        changed = deepcopy(binding)
        changed["fx_checkpoints"][0]["selected_rows"][0]["value"] += .1
        with self.assertRaisesRegex(RuntimeError, "observation changed"):
            fx_ledger.verify_binding(self.store, changed)
        changed = deepcopy(binding)
        changed["accounts"][0]["checkpoints"].pop(0)
        with self.assertRaisesRegex(RuntimeError, "coverage is incomplete"):
            fx_ledger.verify_binding(self.store, changed)
        changed = deepcopy(binding)
        changed["dependencies"].pop()
        with self.assertRaisesRegex(RuntimeError, "Incomplete"):
            fx_ledger.verify_binding(self.store, changed)


if __name__ == "__main__":
    unittest.main()
