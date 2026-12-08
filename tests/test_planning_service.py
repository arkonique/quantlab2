"""Frozen forecast plans, native first execution and durable paper boundaries.

Every forecast/quote below is explicitly synthetic. No provider fetch or real
broker action is used; integration tests invoke actual native calculations.
"""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import patch
import uuid

from quantlab import native, planning
from quantlab.paper import Paper
from quantlab.service import Service
from quantlab.store import digest, utcnow


class PlanningClockTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 7, 12, tzinfo=timezone.utc)
        self.engine = b"explicit pure engine fixture"
        self.plan = {"created_at": (self.now-timedelta(seconds=1)).isoformat(),
            "engine": {"sha256": hashlib.sha256(self.engine).hexdigest()},
            "data_binding": {"as_of": (self.now-timedelta(seconds=2)).isoformat(),
                "expires_at": (self.now+timedelta(seconds=60)).isoformat(),
                "forecast_as_of": (self.now-timedelta(seconds=2)).isoformat(),
                "first_decision_date": self.now.date().isoformat(),
                "dependencies": [{"module": key, "sha256": value} for key, value in planning._DEPENDENCIES.items()]}}

    def gate(self, actual, declared=None, plan=None):
        class Clock(datetime):
            @classmethod
            def now(cls, tz=None): return actual
        with patch("quantlab.planning.datetime", Clock), patch("quantlab.planning.native.engine_path", return_value=SimpleNamespace(read_bytes=lambda: self.engine)):
            return planning._execution_gate(plan or self.plan, (declared or actual).isoformat())

    def test_current_clock_allows_execution_and_backdating_cannot_evade_expiry(self):
        self.gate(self.now)
        with self.assertRaisesRegex(ValueError, "expired"):
            self.gate(self.now+timedelta(seconds=61), self.now+timedelta(seconds=59))
        with self.assertRaisesRegex(ValueError, "wall-clock"):
            self.gate(self.now+timedelta(minutes=10), self.now)
        future = deepcopy(self.plan)
        future["data_binding"]["as_of"] = (self.now+timedelta(seconds=30)).isoformat()
        future["data_binding"]["forecast_as_of"] = future["data_binding"]["as_of"]
        with self.assertRaisesRegex(ValueError, "unavailable"):
            self.gate(self.now, self.now+timedelta(seconds=30), future)

    def test_engine_dependency_and_first_decision_day_changes_reject(self):
        changed = deepcopy(self.plan); changed["engine"]["sha256"] = "0"*64
        with self.assertRaisesRegex(ValueError, "numerical engine changed"):
            self.gate(self.now, plan=changed)
        changed = deepcopy(self.plan); changed["data_binding"]["dependencies"][0]["sha256"] = "0"*64
        with self.assertRaisesRegex(ValueError, "dependencies changed"):
            self.gate(self.now, plan=changed)
        changed = deepcopy(self.plan); changed["data_binding"]["first_decision_date"] = "2026-12-06"
        with self.assertRaisesRegex(ValueError, "first decision UTC date"):
            self.gate(self.now, plan=changed)


@unittest.skipUnless(native.available(), "Build the C++ core")
class PlanningServiceTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(); self.addCleanup(self.temporary.cleanup)
        self.service = Service(self.temporary.name); self.store = self.service.store
        self.start = datetime.now(timezone.utc)-timedelta(hours=1)
        self.opened = self.service.paper({"action": "create", "name": "Explicit synthetic planner fixture", "base_currency": "CAD",
            "initial_cash": 10000, "as_of": self.start.isoformat(), "request_id": "OPEN"})
        self.account = self.opened["account_id"]

    def quote(self, price=100, *, instant=None, identifier="SYNTH_A"):
        stamp = (instant or self.start).isoformat()
        return {"instrument_id": identifier, "symbol": identifier, "currency": "CAD", "price": price, "event_time": stamp,
            "available_at": stamp, "source_reference": "Explicit synthetic planner quote", "manual": True, "price_basis": "raw"}

    def selection(self, **values):
        now = datetime.now(timezone.utc)
        periods = [{"date": (now.date()+timedelta(days=7*i)).isoformat(), "expected_returns": [.03], "covariance": [[.04]],
                    "cash_return": 0, "cash_flow": 0 if i == 0 else 1000, "cash_floor": 100,
                    "lower_bounds": [0], "upper_bounds": [.75], "turnover_limit": 1.5} for i in range(2)]
        return {"account_id": self.account, "expected_revision": self.service.paper_account(self.account)["revision"],
                "as_of": now.isoformat(), "forecast_as_of": now.isoformat(), "asset_ids": ["SYNTH_A"], "periods": periods,
                "terminal_date": (now.date()+timedelta(days=14)).isoformat(), "risk_aversion": 5,
                "commission_bps": 1, "slippage_bps": 2, "quotes": [self.quote()], **values}

    def run_plan(self, selection=None):
        return self.service.planning({"action": "run", **(selection or self.selection())})

    def mutation(self, action, **values):
        return {"action": action, "account_id": self.account, "expected_revision": self.service.paper_account(self.account)["revision"],
                "request_id": uuid.uuid4().hex, "as_of": utcnow(), **values}

    def test_run_is_read_only_and_only_exact_frozen_first_step_commits(self):
        before = self.service.paper_account(self.account)
        with patch.object(Service, "fetch", side_effect=AssertionError("Planning cannot fetch providers")):
            plan = self.run_plan()
            self.assertTrue(plan["result"]["accepted"])
            self.assertEqual(self.service.paper_account(self.account)["state"], before["state"])
            preview_body = self.mutation("preview", plan_id=plan["id"])
            preview = self.service.planning(preview_body)
            self.assertEqual(preview["params"], plan["result"]["first_step"]["rebalance_params"])
            self.assertEqual(preview["result"], plan["result"]["first_step"]["rebalance_result"])
            self.assertEqual(self.service.planning(preview_body)["id"], preview["id"])
            commit_body = self.mutation("commit", preview_id=preview["id"])
            committed = self.service.planning(commit_body)
            self.assertEqual(self.service.planning(commit_body)["id"], committed["id"])
            self.assertEqual(self.service.planning(preview_body)["id"], preview["id"])
        detail = self.service.paper_account(self.account)
        self.assertEqual(detail["revision"], 1)
        self.assertEqual(detail["state"]["external_flows"], 0)
        self.assertEqual(sum(event["native"]["type"] == "external_flow" for event in detail["events"]), 0)
        self.assertAlmostEqual(committed["state"]["cash"], preview["proposal"]["cash_after"])
        self.assertAlmostEqual(committed["state"]["equity"], preview["proposal"]["equity_after"])
        self.assertTrue(self.service.reproduce(plan["id"])["matches"])
        self.assertTrue(self.service.paper_replay({"receipt_id": preview["id"]})["matches"])
        self.assertTrue(self.service.paper_replay({"account_id": self.account})["matches"])

    def test_preview_and_direct_paper_routes_reject_overrides_or_changed_revision(self):
        plan = self.run_plan()
        for extra in ({"target_weights": {"SYNTH_A": 1}}, {"quotes": [self.quote(1)]}, {"commission_bps": 0}):
            body = self.mutation("rebalance_preview", plan_id=plan["id"], **extra)
            with self.subTest(extra=extra), self.assertRaisesRegex(ValueError, "cannot override"):
                self.service.paper(body)
        deposited = self.service.paper(self.mutation("fund", amount=100))
        with self.assertRaisesRegex(ValueError, "revision"):
            self.service.planning(self.mutation("preview", expected_revision=plan["data_binding"]["revision"], plan_id=plan["id"]))
        self.assertEqual(self.service.paper_account(self.account)["revision"], deposited["revision"])

    def test_forecast_dates_first_flow_and_asset_coverage_are_enforced(self):
        selection = self.selection()
        variants = []
        future = deepcopy(selection); future["forecast_as_of"] = (datetime.now(timezone.utc)+timedelta(days=1)).isoformat(); variants.append(future)
        wrong_day = deepcopy(selection); wrong_day["periods"][0]["date"] = (datetime.now(timezone.utc).date()-timedelta(days=1)).isoformat(); variants.append(wrong_day)
        first_flow = deepcopy(selection); first_flow["periods"][0]["cash_flow"] = 1; variants.append(first_flow)
        terminal = deepcopy(selection); terminal["terminal_date"] = terminal["periods"][-1]["date"]; variants.append(terminal)
        duplicate = deepcopy(selection); duplicate["asset_ids"] = ["SYNTH_A", "SYNTH_A"]; variants.append(duplicate)
        for variant in variants:
            with self.subTest(selection=variant), self.assertRaises(ValueError):
                self.run_plan(variant)
        bought = self.service.paper(self.mutation("trade", instrument_id="HELD", side="buy", quantity=1, quotes=[self.quote(identifier="HELD")]))
        with self.assertRaisesRegex(ValueError, "every currently held"):
            self.run_plan(self.selection(expected_revision=bought["revision"]))
        self.assertEqual(self.service.paper_account(self.account)["revision"], bought["revision"])

    def test_quote_age_policy_future_quote_and_nonconvex_execution_settings_reject(self):
        old = self.quote(instant=datetime.now(timezone.utc)-timedelta(days=2))
        for selection in (self.selection(quotes=[old], max_quote_age_days=1), self.selection(max_quote_age_days=8),
                          self.selection(fixed_fee=1), self.selection(allow_fractional=False),
                          self.selection(quotes=[self.quote(instant=datetime.now(timezone.utc)+timedelta(minutes=1))])):
            with self.subTest(selection=selection), self.assertRaises(ValueError):
                self.run_plan(selection)
        for policy in ({"fixed_fee": 1}, {"allow_fractional": False}):
            opened = self.service.paper({"action": "create", "request_id": uuid.uuid4().hex, "name": "Unsupported convex-execution fixture",
                "base_currency": "CAD", "initial_cash": 10000, "as_of": self.start.isoformat(), "policy": policy})
            with self.assertRaisesRegex(ValueError, "zero-fixed-fee fractional"):
                self.run_plan(self.selection(account_id=opened["account_id"], expected_revision=0))

    def test_infeasible_native_plan_exposes_no_executable_first_step_or_mutation(self):
        selection = self.selection(max_iterations=20)
        selection["periods"][0]["cash_floor"] = 10001
        plan = self.run_plan(selection)
        self.assertFalse(plan["result"]["accepted"])
        self.assertIsNone(plan["result"]["first_step"])
        with self.assertRaisesRegex(ValueError, "rejected or nonconverged"):
            self.service.planning(self.mutation("preview", plan_id=plan["id"]))
        self.assertEqual(self.service.paper_account(self.account)["revision"], 0)
        self.assertEqual(self.service.paper_account(self.account)["state"]["cash"], 10000)

    def test_current_clock_expiry_cannot_be_bypassed_by_direct_commit_or_backdating(self):
        plan = self.run_plan(self.selection(max_execution_delay_seconds=60))
        preview_body = self.mutation("preview", plan_id=plan["id"])
        preview = self.service.planning(preview_body)
        expires = planning._instant(plan["data_binding"]["expires_at"])
        actual = expires+timedelta(seconds=1)
        class Clock(datetime):
            @classmethod
            def now(cls, tz=None): return actual
        declared = (expires-timedelta(seconds=1)).isoformat()
        with patch("quantlab.planning.datetime", Clock):
            self.assertEqual(self.service.planning(preview_body)["id"], preview["id"])
            with self.assertRaisesRegex(ValueError, "expired"):
                self.service.paper(self.mutation("rebalance_commit", preview_id=preview["id"], as_of=declared))
            with self.assertRaisesRegex(ValueError, "expired"):
                self.service.planning(self.mutation("preview", plan_id=plan["id"], as_of=declared))
        self.assertEqual(self.service.paper_account(self.account)["revision"], 0)

    def test_saved_source_selection_is_frozen_and_append_does_not_reprice_preview(self):
        event = (self.start+timedelta(minutes=10)).isoformat(); received = (self.start+timedelta(minutes=20)).isoformat()
        row = {"symbol": "SYNTH_A", "currency": "CAD", "close": 100, "event_time": event, "available_at": None, "price_basis": "raw"}
        source = self.store.save_dataset({"source_id": "user_records", "fetched_at": received, "records": [row], "raw": {"explicit_synthetic": row}, "request": {"symbol": "SYNTH_A"}}, "Explicit synthetic planner source")
        binding = {"instrument_id": "SYNTH_A", "symbol": "SYNTH_A", "currency": "CAD", "source_id": "user_records", "source_symbol": "SYNTH_A", "price_basis": "raw"}
        selection = self.selection(dataset_ids=[source["id"]], instruments=[binding]); selection.pop("quotes")
        plan = self.run_plan(selection)
        newer = {**row, "close": 150, "event_time": utcnow()}
        self.store.save_dataset({"source_id": "user_records", "fetched_at": utcnow(), "records": [newer], "raw": {"explicit_synthetic": newer}, "request": {"symbol": "SYNTH_A"}}, "Later synthetic revision")
        preview = self.service.planning(self.mutation("preview", plan_id=plan["id"]))
        self.assertEqual(preview["quotes"]["SYNTH_A"]["price"], 100)
        self.assertEqual(preview["quotes"]["SYNTH_A"]["dataset_id"], source["id"])
        self.assertEqual(preview["params"], plan["result"]["first_step"]["rebalance_params"])
        metadata = deepcopy(source); metadata["provenance"]["tampered"] = True
        with self.store.connect() as db:
            db.execute("UPDATE datasets SET metadata=? WHERE id=?", (json.dumps(metadata), source["id"]))
        with self.assertRaisesRegex(RuntimeError, "source identity"):
            self.service.reproduce(plan["id"])

    def test_planning_from_a_previous_planned_commit_does_not_recurse_through_plan_replay(self):
        first = self.run_plan(); preview = self.service.planning(self.mutation("preview", plan_id=first["id"]))
        committed = self.service.planning(self.mutation("commit", preview_id=preview["id"]))
        with patch.object(Paper, "replay", side_effect=AssertionError("Baseline verification must use direct archived accounting")), \
             patch("quantlab.planning._load_plan", side_effect=AssertionError("Baseline cannot recursively replay prior plans")):
            second = self.run_plan(self.selection(expected_revision=committed["revision"]))
            self.assertTrue(self.service.reproduce(second["id"])["matches"])
        self.assertEqual(second["data_binding"]["baseline"]["receipt_id"], committed["id"])
        self.assertEqual(self.service.paper_account(self.account)["revision"], 1)

    def test_historical_plan_preview_and_commit_replay_survive_current_engine_change_and_expiry(self):
        plan = self.run_plan(); preview = self.service.planning(self.mutation("preview", plan_id=plan["id"]))
        committed = self.service.planning(self.mutation("commit", preview_id=preview["id"]))
        replacement = self.store.home / "explicit-new-engine-fixture.bin"; replacement.write_bytes(b"A different nonexecuted current engine")
        later = datetime.now(timezone.utc)+timedelta(days=1)
        class Clock(datetime):
            @classmethod
            def now(cls, tz=None): return later
        with patch("quantlab.planning.native.engine_path", return_value=replacement), patch("quantlab.planning.datetime", Clock):
            restarted = Service(self.store.home)
            self.assertTrue(restarted.reproduce(plan["id"])["matches"])
            self.assertTrue(restarted.paper_replay({"receipt_id": preview["id"]})["matches"])
            self.assertTrue(restarted.paper_replay({"receipt_id": committed["id"]})["matches"])

    def test_forecast_and_archived_dependency_integrity_fail_closed(self):
        plan = self.run_plan(); binding = plan["data_binding"]
        tampered = deepcopy(binding); tampered["forecast_payload"]["periods"][0]["expected_returns"][0] = 9
        with self.assertRaisesRegex(RuntimeError, "forecast assumptions changed"):
            planning.verify_binding(self.store, tampered)
        dependency = next(row for row in binding["dependencies"] if row["module"] == "planning.py")
        path = self.store.home / "engines" / (dependency["sha256"] + ".py"); original = path.read_bytes()
        try:
            path.write_bytes(original+b"\n# explicit corruption fixture\n")
            with self.assertRaisesRegex(RuntimeError, "Archived planning"):
                self.service.reproduce(plan["id"])
        finally:
            path.write_bytes(original)


if __name__ == "__main__":
    unittest.main()
