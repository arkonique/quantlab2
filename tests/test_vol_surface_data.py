"""Surface quote splitting, original receipt dates and inverse-option units."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import math
import unittest

from quantlab.vol_surface import Selection, surface_inputs


RECEIPT = datetime(2026, 12, 6, 12, 34, 56, 123456, tzinfo=timezone.utc)


def snapshot_fixture(days=(14, 30, 60, 90, 180, 270, 365)):
    records = []
    for day in days:
        expiry = RECEIPT + timedelta(days=day, seconds=23)
        for strike in (75., 80., 85., 90., 95., 100., 105., 110., 115., 120., 125., 130.):
            option = "call" if strike >= 110 else "put"
            records.append({"instrument_name": f"BTC-{day}-{strike}-{option}", "source_id": "deribit_options",
                            "premium_currency": "BTC", "calibration_currency": "USD",
                            "fetched_at": RECEIPT.isoformat(), "retrieved_at": RECEIPT.isoformat(),
                            "expiry": expiry.isoformat(), "expiration_timestamp_ms": expiry.timestamp() * 1000,
                            "maturity": 999., "forward": 110., "index_price_usd": 100.,
                            "strike": strike, "option": option,
                            "bid_coin": .01, "ask_coin": .012, "mark_coin": 999., "mark_iv": 999.})
    return {"source_id": "deribit_options", "fetched_at": RECEIPT.isoformat(), "records": records}


class SurfaceDataTests(unittest.TestCase):
    def test_exact_original_receipt_maturity_and_conversion_not_stored_age_or_forward(self):
        snapshot = snapshot_fixture()
        result = surface_inputs(snapshot)
        self.assertEqual(result["method"], "ssvi_calibrate")
        quote = result["params"]["quotes"][0]
        self.assertAlmostEqual(quote["maturity"], (14 * 86400 + 23) / (365 * 86400), places=14)
        self.assertEqual(quote["bid"], 1.)
        self.assertEqual(quote["ask"], 1.2)
        self.assertAlmostEqual(quote["discount_factor"], 100 / 110)
        self.assertEqual(result["provenance"]["receipt_time"], RECEIPT.isoformat().replace("+00:00", "Z"))
        self.assertFalse(result["provenance"]["historical_reconstruction"])
        self.assertNotIn("surface", result["params"])
        self.assertNotIn("atm_total_variances", result["params"])

    def test_immutable_deterministic_global_budget_and_interior_holdout(self):
        snapshot = snapshot_fixture()
        original = deepcopy(snapshot)
        a = surface_inputs(snapshot, max_expiries=4, max_quotes=24)
        b = surface_inputs(snapshot, max_expiries=4, max_quotes=24)
        self.assertEqual(a, b)
        self.assertEqual(snapshot, original)
        self.assertEqual(len(a["params"]["quotes"]), 24)
        self.assertEqual(len(a["quality"]["training_expiries"]), 3)
        self.assertEqual(len(a["quality"]["whole_expiry_holdouts"]), 1)
        held = a["params"]["holdout_expiries"]
        times = sorted({q["maturity"] for q in a["params"]["quotes"]})
        self.assertNotIn(times[0], held)
        self.assertNotIn(times[-1], held)
        self.assertGreater(a["quality"]["role_counts"]["strike_holdout"], 0)

    def test_all_heldout_targets_and_marks_can_change_without_affecting_training_inputs(self):
        original = snapshot_fixture()
        first = surface_inputs(original)
        held_ids = set(first["quality"]["quote_roles"]["whole_expiry_holdout"] + first["quality"]["quote_roles"]["strike_holdout"])
        changed = deepcopy(original)
        for row in changed["records"]:
            if row["instrument_name"] in held_ids:
                row["bid_coin"] *= 1.75
                row["ask_coin"] *= 1.75
            row["mark_coin"] = 1e99
            row["mark_iv"] = 1e99
        second = surface_inputs(changed)
        train_ids = set(first["quality"]["quote_roles"]["training"])
        train = lambda job: [q for q in job["params"]["quotes"] if q["id"] in train_ids]
        self.assertEqual(train(first), train(second))
        self.assertEqual(first["quality"]["quote_roles"], second["quality"]["quote_roles"])
        self.assertEqual(first["params"]["holdout_expiries"], second["params"]["holdout_expiries"])
        self.assertEqual({k:v for k,v in first["params"].items() if k != "quotes"},
                         {k:v for k,v in second["params"].items() if k != "quotes"})

    def test_consistent_forward_discount_and_common_index_at_each_expiry(self):
        snapshot = snapshot_fixture()
        snapshot["records"][0]["forward"] *= 1.0001
        result = surface_inputs(snapshot)
        for maturity in {q["maturity"] for q in result["params"]["quotes"]}:
            quotes = [q for q in result["params"]["quotes"] if q["maturity"] == maturity]
            self.assertEqual(len({q["forward"] for q in quotes}), 1)
            self.assertEqual(len({q["discount_factor"] for q in quotes}), 1)
        mixed = deepcopy(snapshot)
        mixed["records"][1]["index_price_usd"] = 102.
        with self.assertRaisesRegex(ValueError, "consistently observed"):
            surface_inputs(mixed)

    def test_missing_quote_not_replaced_by_mark_and_mixed_receipt_excluded(self):
        snapshot = snapshot_fixture()
        snapshot["records"][0]["bid_coin"] = None
        snapshot["records"][1]["fetched_at"] = (RECEIPT + timedelta(seconds=1)).isoformat()
        result = surface_inputs(snapshot)
        ids = {q["id"] for q in result["params"]["quotes"]}
        self.assertNotIn(snapshot["records"][0]["instrument_name"], ids)
        self.assertNotIn(snapshot["records"][1]["instrument_name"], ids)
        self.assertEqual(result["quality"]["rejected"]["mixed_snapshot_receipt"], 1)
        self.assertGreater(result["quality"]["rejected"]["missing_or_invalid_two_sided_quote"], 0)

    def test_store_envelope_and_timezone_equivalence(self):
        snapshot = snapshot_fixture()
        wrapped = {"dataset": {k:v for k,v in snapshot.items() if k != "records"}, "records": snapshot["records"]}
        self.assertEqual(surface_inputs(snapshot), surface_inputs(wrapped))
        alternate = deepcopy(snapshot)
        alternate["fetched_at"] = RECEIPT.astimezone(timezone(timedelta(hours=-5))).isoformat()
        self.assertEqual(surface_inputs(snapshot), surface_inputs(alternate))

    def test_fail_closed_on_insufficient_expiries_wrong_convention_or_controls(self):
        with self.assertRaisesRegex(ValueError, "four eligible"):
            surface_inputs(snapshot_fixture((30, 90, 180)))
        for controls in ({"max_quotes": 23}, {"max_expiries": 3}, {"holdout_every": True},
                         {"holdout_expiry_every": 1}, {"min_days": "7"}, {"max_days": math.inf}):
            with self.subTest(controls=controls), self.assertRaises(ValueError):
                surface_inputs(snapshot_fixture(), **controls)
        snapshot = snapshot_fixture()
        snapshot["source_id"] = "user_records"
        with self.assertRaisesRegex(ValueError, "typed Deribit"):
            surface_inputs(snapshot)

    def test_observed_expiries_mode_is_explicit_and_keeps_identical_strike_holdouts(self):
        snapshot=snapshot_fixture()
        held=surface_inputs(snapshot)
        observed=surface_inputs(snapshot,mode="observed_expiries")
        self.assertEqual(observed["selection"]["mode"],"observed_expiries")
        self.assertEqual(observed["params"]["holdout_expiries"],[])
        self.assertEqual(observed["quality"]["whole_expiry_holdouts"],[])
        self.assertEqual(len(observed["quality"]["training_expiries"]),len(observed["expiries"]))
        self.assertEqual({q["id"] for q in held["params"]["quotes"]},{q["id"] for q in observed["params"]["quotes"]})
        train_expiries=set(held["quality"]["training_expiries"])
        held_by_id={q["id"]:q for q in held["params"]["quotes"]}
        for quote in observed["params"]["quotes"]:
            if quote["id"] not in held["quality"]["quote_roles"]["whole_expiry_holdout"]:
                self.assertEqual(quote,held_by_id[quote["id"]])
        three=surface_inputs(snapshot_fixture((30,90,180)),mode="observed_expiries",max_expiries=3)
        self.assertEqual(len(three["quality"]["training_expiries"]),3)
        with self.assertRaisesRegex(ValueError,"mode"):
            surface_inputs(snapshot,mode="silently_drop_holdout")


if __name__ == "__main__":
    unittest.main()
