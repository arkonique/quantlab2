"""FX source parity, frozen paper lineage and mark-only attribution boundaries.

Every price/rate is an explicitly synthetic fixture. Provider fetching is
mocked; native account arithmetic and saved receipt replay are real.
"""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import uuid

from quantlab import fx, native
from quantlab.paper import Paper
from quantlab.service import Service
from quantlab.store import digest, utcnow


def source_fixture(currency="USD", values=None, *, fetched_at="2026-12-06T20:00:00Z", available_at=None):
    series = fx.SERIES[currency]
    values = values or [("2026-12-04", "1.3500")]
    raw = {"terms": {"url": "https://www.bankofcanada.ca/terms/"},
           "seriesDetail": {series: {"label": currency + "/CAD", "description": "Explicit synthetic daily FX fixture",
                                     "dateFormat": "daily", "metadata": {"unit": fx.UNITS[currency], "frequency": "Business daily"}}},
           "observations": [{"d": day, series: {"v": value}} for day, value in values]}
    return {"source_id": "bank_of_canada", "raw": json.dumps(raw), "fetched_at": fetched_at,
            "request": {"url": "https://www.bankofcanada.ca/valet/observations/" + series + "/json",
                        "params": {"recent": 60}, "method": "GET", "body": None},
            "records": [{"event_time": day, "series": series, "value": None if value in (None, "") else float(value),
                         "available_at": available_at, "retrieved_at": fetched_at, "source_id": "bank_of_canada"} for day, value in values],
            "provenance": {"explicit_synthetic_test_fixture": True}}


class MemorySnapshot:
    """No filesystem, Store, native executable or networking for parser checks."""
    def __init__(self, fetched):
        self.fetched = deepcopy(fetched)
        self.metadata = {key: self.fetched[key] for key in ("source_id", "fetched_at", "request", "provenance")}
        self.metadata.update(id="PURE_FIXTURE", raw_hash=digest(self.fetched["raw"]), records_hash=digest(self.fetched["records"]))
    def dataset(self, identifier):
        return {"dataset": deepcopy(self.metadata), "records": deepcopy(self.fetched["records"])}
    def read_blob(self, sha):
        if sha != digest(self.fetched["raw"]):
            raise RuntimeError("Fixture raw integrity failure")
        return self.fetched["raw"]


class FXSourceTests(unittest.TestCase):
    def test_exact_generic_connector_url_raw_parity_and_unknown_publication(self):
        fixture = MemorySnapshot(source_fixture())
        rows = fx.observations(fixture, "PURE_FIXTURE")
        self.assertEqual((rows[0]["currency"], rows[0]["series"], rows[0]["value"]), ("USD", "FXUSDCAD", 1.35))
        self.assertEqual(rows[0]["available_at"], fixture.metadata["fetched_at"])
        self.assertIn("original publication time unknown", rows[0]["availability_basis"])
        self.assertEqual(rows[0]["row_hash"], digest(fixture.fetched["records"][0]))

    def test_wrong_raw_direction_series_values_dates_and_nonpositive_rates_reject(self):
        cases = []
        for update in ("label", "unit", "frequency", "date_format", "raw_value", "row_value", "date", "series", "negative", "future_available"):
            fetched = source_fixture(); raw = json.loads(fetched["raw"])
            if update == "label": raw["seriesDetail"]["FXUSDCAD"]["label"] = "CAD/USD"
            elif update == "unit": raw["seriesDetail"]["FXUSDCAD"]["metadata"]["unit"] = "Canadian dollars per 100 US dollars"
            elif update == "frequency": raw["seriesDetail"]["FXUSDCAD"]["metadata"]["frequency"] = "Monthly"
            elif update == "date_format": raw["seriesDetail"]["FXUSDCAD"]["dateFormat"] = "monthly"
            elif update == "raw_value": raw["observations"][0]["FXUSDCAD"]["v"] = "1.5"
            elif update == "row_value": fetched["records"][0]["value"] = 1.4
            elif update == "date": fetched["records"][0]["event_time"] = "2026-12-03"
            elif update == "series": fetched["records"][0]["series"] = "FXEURCAD"
            elif update == "negative": raw["observations"][0]["FXUSDCAD"]["v"] = "-1"
            elif update == "future_available": fetched["records"][0]["available_at"] = "2026-12-07T00:00:00Z"
            fetched["raw"] = json.dumps(raw); cases.append((update, fetched))
        for label, fetched in cases:
            with self.subTest(case=label), self.assertRaises((ValueError, RuntimeError)):
                fx.observations(MemorySnapshot(fetched), "PURE_FIXTURE")

    def test_missing_values_remain_missing_and_raw_order_does_not_select_latest(self):
        fixture = MemorySnapshot(source_fixture(values=[("2026-12-04", "1.35"), ("2026-12-03", None), ("2026-12-02", "1.34")]))
        rows = fx.observations(fixture, "PURE_FIXTURE")
        self.assertEqual({row["date"] for row in rows}, {"2026-12-04", "2026-12-02"})
        self.assertEqual(max(row["date"] for row in rows), "2026-12-04")


@unittest.skipUnless(native.available(), "Build the C++ core")
class FXServiceTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(); self.addCleanup(self.temporary.cleanup)
        self.service = Service(self.temporary.name); self.store = self.service.store
        current = datetime.now(timezone.utc)
        self.day0 = (current - timedelta(days=2)).date().isoformat()
        self.day1 = (current - timedelta(days=1)).date().isoformat()
        self.t0 = self.day0 + "T16:00:00Z"; self.t1 = self.day1 + "T16:00:00Z"

    def saved(self, currency="USD", values=None, *, received=None, available_at=None):
        return self.store.save_dataset(source_fixture(currency, values or [(self.day0, "1.30"), (self.day1, "1.35")],
            fetched_at=received or self.day1 + "T20:00:00Z", available_at=available_at), "Explicit synthetic FX source")

    def opened(self, currency="USD", cash=10000):
        return self.service.paper({"action": "create", "request_id": uuid.uuid4().hex, "name": "Explicit synthetic FX paper fixture",
            "base_currency": currency, "initial_cash": cash, "as_of": self.day0 + "T12:00:00Z"})

    def quote(self, price, instant, currency="USD"):
        return {"instrument_id": "FIXTURE_A", "symbol": "FIXTURE_A", "currency": currency, "price": price,
            "event_time": instant, "available_at": instant, "source_reference": "Explicit synthetic FX fixture",
            "price_basis": "raw", "manual": True}

    def mutate(self, previous, action, *, instant=None, **values):
        return self.service.paper({"action": action, "account_id": previous["account_id"], "expected_revision": previous["revision"],
            "request_id": uuid.uuid4().hex, "as_of": instant or self.t1, **values})

    def bought(self):
        return self.mutate(self.opened(), "trade", instant=self.t0, instrument_id="FIXTURE_A", side="buy", quantity=10,
            quotes=[self.quote(100, self.t0)])

    def selection(self, **values):
        return {"as_of": utcnow(), "reporting_currency": "CAD", **values}

    def run_fx(self, method, selection):
        return self.service.run({"method": method, "params": {}, "fx_selection": selection, "as_of": selection["as_of"]})

    def test_frozen_accounts_cross_rates_and_native_reporting_replay(self):
        usd = self.bought(); eur = self.opened("EUR", 2000)
        dollars = self.saved(); euros = self.saved("EUR", [(self.day1, "1.50")])
        selection = self.selection(receipt_ids=[usd["id"], eur["id"]], dataset_ids=[dollars["id"], euros["id"]])
        with patch.object(Service, "fetch", side_effect=AssertionError("Consolidation cannot fetch")):
            receipt = self.run_fx("currency_consolidation", selection)
        self.assertAlmostEqual(receipt["result"]["equity"], 16500)
        self.assertAlmostEqual(receipt["result"]["cash"], 15150)
        self.assertAlmostEqual(receipt["result"]["position_value"], 1350)
        self.assertEqual(receipt["params"]["fx_rates"], {"CAD": 1, "USD": 1.35, "EUR": 1.5})
        self.assertEqual(receipt["data_binding"]["fx"]["date"], self.day1)
        self.assertTrue(self.service.reproduce(receipt["id"])["matches"])
        cross = self.run_fx("currency_consolidation", {**selection, "reporting_currency": "EUR"})
        self.assertAlmostEqual(cross["result"]["equity"], 11000)
        self.assertTrue(cross["result"]["reconciliation"]["passed"])

    def test_current_anchor_deposits_are_principal_and_historical_binding_stays_frozen(self):
        opened = self.opened(cash=1000); self.saved()
        before = self.run_fx("currency_consolidation", self.selection(account_ids=[opened["account_id"]], latest_saved=True))
        funded = self.mutate(opened, "fund", amount=500)
        after = self.run_fx("currency_consolidation", self.selection(account_ids=[opened["account_id"]], latest_saved=True))
        self.assertAlmostEqual(before["result"]["equity"], 1350)
        self.assertAlmostEqual(after["result"]["equity"], 2025)
        self.assertEqual(funded["state"]["time_weighted_return"], 0)
        self.assertNotIn("total_pnl", after["result"])
        self.assertEqual(before["data_binding"]["accounts"][0]["receipt_id"], opened["id"])
        self.assertEqual(after["data_binding"]["accounts"][0]["receipt_id"], funded["id"])
        self.assertTrue(self.service.reproduce(before["id"])["matches"])

    def test_explicit_scenario_currencies_require_rates_even_without_an_exposure(self):
        account = self.opened("CAD", 1000)
        selection = self.selection(receipt_ids=[account["id"]], latest_saved=True,
                                   scenarios=[{"id": "HYPOTHETICAL_USD_DOWN", "shocks": {"USD": -.1}}])
        with self.assertRaisesRegex(ValueError, "common observed FX date"):
            fx.prepare(self.service, "currency_consolidation", selection, {})
        self.saved()
        receipt = self.run_fx("currency_consolidation", selection)
        self.assertEqual(receipt["params"]["fx_rates"]["USD"], 1.35)
        self.assertEqual(receipt["result"]["equity"], 1000)
        self.assertEqual(receipt["result"]["scenarios"][0]["pnl"], 0)
        self.assertEqual(receipt["data_binding"]["fx"]["selected_rows"][0]["currency"], "USD")

    def test_exact_common_date_missing_reporting_rate_and_no_fill(self):
        usd = self.opened(); eur = self.opened("EUR", 2000)
        dollars = self.saved(); euros = self.saved("EUR", [(self.day0, "1.45")])
        selection = self.selection(receipt_ids=[usd["id"], eur["id"]], dataset_ids=[dollars["id"], euros["id"]])
        params, binding, _, _ = fx.prepare(self.service, "currency_consolidation", selection, {})
        self.assertEqual(binding["fx"]["date"], self.day0)
        self.assertEqual(params["fx_rates"]["USD"], 1.30)
        with self.assertRaisesRegex(ValueError, "Missing"):
            fx.prepare(self.service, "currency_consolidation", {**selection, "fx_date": self.day1}, {})
        with self.assertRaisesRegex(ValueError, "common observed FX date"):
            fx.prepare(self.service, "currency_consolidation", self.selection(receipt_ids=[usd["id"]], dataset_ids=[dollars["id"]], reporting_currency="GBP"), {})

    def test_equal_timestamp_conflicts_reject_and_equal_prices_have_stable_lineage(self):
        account = self.opened(); first = self.saved(values=[(self.day1, "1.35")]); second = self.saved(values=[(self.day1, "1.35")])
        selection = self.selection(receipt_ids=[account["id"]], latest_saved=True)
        metadata = self.store.datasets(); selected = []
        for order in (metadata, list(reversed(metadata))):
            with patch.object(self.store, "datasets", return_value=order):
                selected.append(fx.prepare(self.service, "currency_consolidation", selection, {})[1]["fx"])
        self.assertEqual(selected[0], selected[1])
        self.assertIn(selected[0]["selected_rows"][0]["dataset_id"], {first["id"], second["id"]})
        self.saved(values=[(self.day1, "1.36")]); metadata = self.store.datasets()
        for order in (metadata, list(reversed(metadata))):
            with patch.object(self.store, "datasets", return_value=order), self.assertRaisesRegex(ValueError, "Conflicting same-time FX"):
                fx.prepare(self.service, "currency_consolidation", selection, {})
        newest = self.saved(values=[(self.day1, "1.37")], received=self.day1 + "T21:00:00Z")
        params, binding, _, _ = fx.prepare(self.service, "currency_consolidation", selection, {})
        self.assertEqual(params["fx_rates"]["USD"], 1.37)
        self.assertEqual(binding["fx"]["selected_rows"][0]["dataset_id"], newest["id"])

    def test_future_receipts_stale_fx_marks_duplicate_accounts_and_previews_reject(self):
        bought = self.bought(); source = self.saved(); base = self.selection(receipt_ids=[bought["id"]], dataset_ids=[source["id"]])
        with self.assertRaisesRegex(ValueError, "stale"):
            fx.prepare(self.service, "currency_consolidation", {**base, "max_age_days": 0}, {})
        before_creation = self.day1 + "T23:00:00Z"
        with self.assertRaisesRegex(ValueError, "receipt was unavailable"):
            fx.prepare(self.service, "currency_consolidation", {**base, "as_of": before_creation}, {})
        marked = self.mutate(bought, "mark", instant=(datetime.now(timezone.utc)-timedelta(hours=1)).isoformat())
        with self.assertRaisesRegex(ValueError, "held paper quote is stale"):
            fx.prepare(self.service, "currency_consolidation", self.selection(receipt_ids=[marked["id"]], dataset_ids=[source["id"]], max_account_age_days=1), {})
        preview = self.mutate(marked, "rebalance_preview", instant=utcnow(), target_weights={"FIXTURE_A": .1})
        with self.assertRaisesRegex(ValueError, "not previews"):
            fx.prepare(self.service, "currency_consolidation", self.selection(receipt_ids=[preview["id"]], dataset_ids=[source["id"]]), {})
        with self.assertRaisesRegex(ValueError, "one valuation receipt per account"):
            fx.prepare(self.service, "currency_consolidation", self.selection(receipt_ids=[bought["id"], marked["id"]], dataset_ids=[source["id"]]), {})
        future = self.saved(received=(datetime.now(timezone.utc)+timedelta(minutes=5)).isoformat())
        with self.assertRaisesRegex(ValueError, "received after"):
            fx.prepare(self.service, "currency_consolidation", {**base, "dataset_ids": [future["id"]]}, {})

    def test_mark_only_attribution_asset_fx_interaction_and_cash_match_decimal_identities(self):
        start = self.bought(); end = self.mutate(start, "mark", quotes=[self.quote(110, self.t1)])
        first = self.saved(values=[(self.day0, "1.30")], received=self.day0 + "T20:00:00Z")
        last = self.saved(values=[(self.day1, "1.40")])
        selection = self.selection(start_receipt_ids=[start["id"]], end_receipt_ids=[end["id"]],
            start_dataset_ids=[first["id"]], end_dataset_ids=[last["id"]])
        receipt = self.run_fx("fx_attribution", selection); result = receipt["result"]
        for field, expected in {"equity_start": 13000, "equity_end": 14140, "total_pnl": 1140, "asset_pnl": 130, "fx_pnl": 1000, "interaction_pnl": 10}.items():
            self.assertAlmostEqual(result[field], expected)
        self.assertEqual(len(receipt["params"]["holdings"]), 2)
        self.assertTrue(result["reconciliation"]["passed"])
        self.assertTrue(self.service.reproduce(receipt["id"])["matches"])
        latest_selection = {key: value for key, value in selection.items() if key not in {"start_dataset_ids", "end_dataset_ids"}}
        latest_selection.update(latest_saved=True, start_fx_date=self.day0, end_fx_date=self.day1)
        self.assertAlmostEqual(self.run_fx("fx_attribution", latest_selection)["result"]["total_pnl"], 1140)
        with self.assertRaisesRegex(ValueError, "chronological"):
            fx.prepare(self.service, "fx_attribution", {**selection, "start_fx_date": self.day1, "end_fx_date": self.day0,
                "start_dataset_ids": [last["id"]], "end_dataset_ids": [first["id"]]}, {})

    def test_round_trip_trades_flows_and_fees_cannot_hide_inside_attribution(self):
        first = self.saved(values=[(self.day0, "1.30")], received=self.day0 + "T20:00:00Z"); last = self.saved()
        for kind in ("round_trip", "flow", "fee"):
            start = self.bought()
            if kind == "round_trip":
                sold = self.mutate(start, "trade", instrument_id="FIXTURE_A", side="sell", quantity=1)
                end = self.mutate(sold, "trade", instrument_id="FIXTURE_A", side="buy", quantity=1)
                self.assertEqual(start["state"]["cash"], end["state"]["cash"])
            elif kind == "flow":
                deposited = self.mutate(start, "fund", amount=100)
                end = self.mutate(deposited, "fund", amount=-100)
                self.assertEqual(start["state"]["cash"], end["state"]["cash"])
            else:
                end = self.mutate(start, "corporate_action", event_type="fee", amount=0)
            selection = self.selection(start_receipt_ids=[start["id"]], end_receipt_ids=[end["id"]], start_dataset_ids=[first["id"]], end_dataset_ids=[last["id"]])
            with self.subTest(kind=kind), self.assertRaisesRegex(ValueError, "only valuation marks"):
                fx.prepare(self.service, "fx_attribution", selection, {})

    def test_attribution_cash_namespace_cannot_collide_with_a_cash_named_instrument(self):
        opened = self.opened(cash=1000)
        initial_quote = {**self.quote(100, self.t0), "instrument_id": "cash", "symbol": "cash"}
        start = self.mutate(opened, "trade", instant=self.t0, instrument_id="cash", side="buy", quantity=1, quotes=[initial_quote])
        final_quote = {**initial_quote, "price": 110, "event_time": self.t1, "available_at": self.t1}
        end = self.mutate(start, "mark", quotes=[final_quote])
        first = self.saved(values=[(self.day0, "1.30")], received=self.day0 + "T20:00:00Z")
        last = self.saved(values=[(self.day1, "1.40")])
        selection = self.selection(start_receipt_ids=[start["id"]], end_receipt_ids=[end["id"]],
            start_dataset_ids=[first["id"]], end_dataset_ids=[last["id"]])
        receipt = self.run_fx("fx_attribution", selection)
        identifiers = {row["id"] for row in receipt["params"]["holdings"]}
        self.assertEqual(identifiers, {opened["account_id"] + ":cash", opened["account_id"] + ":position:cash"})
        self.assertAlmostEqual(receipt["result"]["total_pnl"], 114)

    def test_restart_archive_and_source_metadata_tampering_are_verified(self):
        account = self.opened(); source = self.saved()
        receipt = self.run_fx("currency_consolidation", self.selection(receipt_ids=[account["id"]], dataset_ids=[source["id"]]))
        restarted = Service(self.store.home)
        self.assertTrue(restarted.reproduce(receipt["id"])["matches"])
        dependency = receipt["data_binding"]["dependencies"][0]
        path = self.store.home / "engines" / (dependency["sha256"] + ".py"); original = path.read_bytes()
        try:
            path.write_bytes(original + b"\n# tampered test fixture\n")
            with self.assertRaisesRegex(RuntimeError, "Archived FX"):
                fx.verify_binding(self.store, receipt["data_binding"])
        finally:
            path.write_bytes(original)
        metadata = deepcopy(source); metadata["provenance"]["changed"] = True
        with self.store.connect() as db:
            db.execute("UPDATE datasets SET metadata=? WHERE id=?", (json.dumps(metadata), source["id"]))
        with self.assertRaisesRegex(RuntimeError, "source metadata identity"):
            restarted.reproduce(receipt["id"])

    def test_raw_blob_and_normalized_storage_pointer_tampering_reject(self):
        account = self.opened(); source = self.saved()
        receipt = self.run_fx("currency_consolidation", self.selection(receipt_ids=[account["id"]], dataset_ids=[source["id"]]))
        path = self.store.home / "blobs" / (source["raw_hash"] + ".json"); original = path.read_bytes()
        try:
            path.write_bytes(original + b" ")
            with self.assertRaisesRegex(RuntimeError, "Snapshot integrity"):
                fx.verify_binding(self.store, receipt["data_binding"])
        finally:
            path.write_bytes(original)
        records = self.store.dataset(source["id"])["records"]
        records[0]["value"] = 999
        changed = self.store.blob(records)
        with self.store.connect() as db:
            db.execute("UPDATE datasets SET records_hash=? WHERE id=?", (changed, source["id"]))
        with self.assertRaisesRegex(RuntimeError, "Dataset registry integrity failure"):
            fx.verify_binding(self.store, receipt["data_binding"])

    def test_refresh_requires_setup_preserves_partial_errors_and_status_is_compact(self):
        with patch.object(self.service, "fetch") as fetch:
            with self.assertRaisesRegex(ValueError, "Configure Bank of Canada"):
                fx.refresh(self.service, {})
            fetch.assert_not_called()
        configured = [{"source_id": "bank_of_canada", "entitlement": {key: True for key in ("personal_use", "storage", "display")}}]
        def fetched(body):
            if body["params"]["series"] == "FXEURCAD":
                raise ValueError("Explicit synthetic transport failure")
            return {"id": uuid.uuid4().hex, "fetched_at": utcnow(), "count": 60, "raw_hash": "a"*64, "records_hash": "b"*64}
        with patch.object(self.store, "connections", return_value=configured), patch.object(self.service, "fetch", side_effect=fetched) as fetch:
            result = fx.refresh(self.service, {"action": "refresh", "limit": 30})
        self.assertEqual(fetch.call_count, 7)
        self.assertEqual(len(result["dataset_ids"]), 6)
        self.assertEqual(result["errors"][0]["series"], "FXEURCAD")
        self.assertFalse(result["complete"])
        self.assertEqual({call.args[0]["params"]["limit"] for call in fetch.call_args_list}, {30})
        status = fx.status(self.service)
        self.assertEqual(set(status["currencies"]), set(fx.CURRENCIES))
        self.assertEqual(status["recent_runs"], [])


if __name__ == "__main__":
    unittest.main()
