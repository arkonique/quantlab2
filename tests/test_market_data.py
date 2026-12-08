"""Public option chain contract, units, provenance, and selection tests."""
from datetime import datetime, timezone
import copy
import json
import unittest
from unittest.mock import patch

from quantlab.market_data import options_snapshot, calibration_inputs


NOW = "2026-12-05T12:00:00Z"
MS = datetime(2026,12,5,12,tzinfo=timezone.utc).timestamp()*1000


def responses(missing=False):
    instruments, summaries = [], []
    for expiry in (30,90,180):
        for i,k in enumerate((75,80,85,90,95,100,105,110,115,120,125,130)):
            option = "call" if k >= 110 else "put"
            name = "BTC-"+str(expiry)+"-"+str(k)+"-"+option
            instruments.append({"instrument_name":name,"settlement_currency":"BTC","expiration_timestamp":MS+expiry*86400000,"strike":k,"option_type":option,"state":"open","is_active":True,"contract_size":1})
            summaries.append({"instrument_name":name,"underlying_price":110.,"creation_timestamp":MS-1000,"bid_price":None if missing and i==3 else .01,"ask_price":.012,"mark_price":.011,"mark_iv":50.,"underlying_index":"SYN.BTC"})
    return {"get_instruments":instruments,"get_book_summary_by_currency":summaries,"get_index_price":{"index_price":100.}}


def fetch_fixture(missing=False):
    payload = responses(missing)
    def request(url, query, **kwargs):
        if not kwargs.get("text"):
            raise AssertionError("Original source text must be retained")
        return json.dumps({"jsonrpc":"2.0","result":payload[url.rsplit("/",1)[-1]]})
    with patch("quantlab.market_data._request",side_effect=request), patch("quantlab.market_data._utc",return_value=NOW):
        return options_snapshot("BTC")


class MarketSnapshotTests(unittest.TestCase):
    def test_coin_to_usd_uses_index_not_forward_and_retains_original(self):
        snapshot = fetch_fixture()
        row = snapshot["records"][0]
        self.assertEqual(row["bid_coin"],.01)
        self.assertEqual(row["bid"],1.)
        self.assertAlmostEqual(row["discount_factor"],100/110)
        self.assertEqual(row["mark_iv"],.5)
        self.assertEqual(row["premium_currency"],"BTC")
        self.assertEqual(row["quote_timestamp"],"2026-12-05T11:59:59Z")
        self.assertEqual(row["available_at"],NOW)
        self.assertEqual(row["retrieved_at"],NOW)
        self.assertIn("including separately observed index",row["availability_basis"])
        self.assertAlmostEqual(row["maturity"],30/365)
        self.assertEqual(json.loads(snapshot["raw"]["index"])["result"]["index_price"],100)
        self.assertEqual(snapshot["provenance"]["index_observed_at"],NOW)
        self.assertFalse(snapshot["provenance"]["historical_reconstruction"])

    def test_missing_bid_is_retained_and_excluded_without_mark_substitution(self):
        snapshot = fetch_fixture(True)
        missing = [r for r in snapshot["records"] if r["bid"] is None]
        self.assertEqual(len(missing),3)
        for row in missing:
            self.assertAlmostEqual(row["mark_usd"],1.1)
        jobs = calibration_inputs(snapshot,"sabr")
        selected = {q["id"] for j in jobs for q in j["params"]["quotes"]}
        self.assertFalse(any(r["instrument_name"] in selected for r in missing))
        self.assertEqual(jobs[0]["quality"]["rejected"]["missing_or_invalid_two_sided_quote"],3)

    def test_ready_jobs_split_sabr_and_joint_heston_and_preserve_spreads(self):
        snapshot = fetch_fixture()
        sabr = calibration_inputs(snapshot,"sabr")
        heston = calibration_inputs(snapshot,"heston")
        self.assertEqual(len(sabr),3)
        self.assertEqual(len(heston),1)
        self.assertEqual(len(heston[0]["expiries"]),3)
        for job in sabr+heston:
            rows=job["params"]["quotes"]
            self.assertTrue(any(q["holdout"] for q in rows))
            self.assertTrue(all(q["bid"]==1 and q["ask"]==1.2 for q in rows))
            self.assertEqual(job["method"],"heston_calibrate" if job in heston else "sabr_calibrate")

    def test_inconsistent_expiry_forwards_are_rejected_and_quotes_not_mutated(self):
        snapshot = fetch_fixture()
        before = copy.deepcopy(snapshot)
        snapshot["records"][0]["forward"] = 120
        self.assertEqual(len(calibration_inputs(snapshot)),2)
        self.assertEqual(snapshot["records"][1:],before["records"][1:])

    def test_currency_and_selection_controls_rejected_before_network(self):
        with patch("quantlab.market_data._request") as request:
            with self.assertRaises(ValueError): options_snapshot("SOL")
            request.assert_not_called()
        with self.assertRaises(ValueError):calibration_inputs({},model="svi")
        with self.assertRaises(ValueError):calibration_inputs({},max_quotes=3)


if __name__ == "__main__":
    unittest.main()
