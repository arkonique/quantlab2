"""Validate paper accounting and local monitoring with two saved IBM snapshots.

No provider requests, credentials or broker sessions are used. The second
snapshot enters an isolated store only after the first-snapshot bookings finish.
The original observations and receipt times remain unchanged. Public reports
are written only after every check and archived replay passes.
"""
from __future__ import annotations

import argparse
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from decimal import Decimal, localcontext
import hashlib
import json
import math
from pathlib import Path
import sys
from unittest.mock import patch
import uuid

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from quantlab import monitoring, native, paper
from quantlab.service import Service
from quantlab.store import digest, utcnow

CURRENCY_TOLERANCE = Decimal("0.0000001")
SHARE_TOLERANCE = Decimal("0.000000001")
RETURN_TOLERANCE = Decimal("0.000000000003")
COSTS = {"commission_bps": 1, "slippage_bps": 2, "fixed_fee": .25,
         "allow_fractional": True, "lot_size": 1}


def _instant(value):
    result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if result.tzinfo is None:
        raise ValueError("Saved receipt times must include a timezone")
    return result.astimezone(timezone.utc)


def _stamp(value):
    return value.isoformat().replace("+00:00", "Z")


def _identity(snapshot):
    metadata = snapshot["dataset"]
    return {key: metadata[key] for key in
            ("id", "source_id", "raw_hash", "records_hash", "fetched_at", "count")} | {
                "provenance_hash": digest(metadata.get("provenance", {})),
                "request_hash": digest(metadata.get("request", {}))}


def _check(report, label, actual, expected=True, tolerance=Decimal(0)):
    """Export residuals rather than source price tables or private account data."""
    if isinstance(actual, bool) or isinstance(expected, bool):
        passed = actual == expected
        row = {"case": label, "passed": passed}
    else:
        value, reference = Decimal(str(actual)), Decimal(str(expected))
        error = abs(value - reference)
        passed = value.is_finite() and reference.is_finite() and error <= tolerance
        row = {"case": label, "absolute_error": float(error),
               "absolute_tolerance": float(tolerance), "passed": passed}
    report["checks"].append(row)
    return passed


def _require(report, label, condition):
    if not _check(report, label, bool(condition)):
        raise ValueError("Validation prerequisite failed: " + label)


def decimal_book(price):
    """Independent one-asset buy and fractional post-cost target equations.

    This does not call the native engine, consume its proposed fills or reuse
    its solver. The target is 40% of equity *after* execution costs.
    """
    with localcontext() as context:
        context.prec = 50
        p = Decimal(str(price)); initial = Decimal(100000); quantity = Decimal(2)
        commission = Decimal(".0001"); slip = Decimal(".0002"); fixed = Decimal(".25")
        execution = p * (1 + slip)
        buy_fee = quantity * execution * commission + fixed
        buy_cash = initial - quantity * execution - buy_fee
        buy_equity = buy_cash + quantity * p
        before = buy_equity + Decimal(5000); weight = Decimal(".4")
        cost_rate = slip + commission * (1 + slip)
        after = (before + quantity * p * cost_rate - fixed) / (1 + weight * cost_rate)
        target_quantity = weight * after / p
        delta = target_quantity - quantity
        fee = delta * execution * commission + fixed
        slippage = delta * p * slip
        cash = buy_cash + Decimal(5000) - delta * execution - fee
        if not p > 0 or not buy_cash > 0 or not delta > 0 or not cash > 0:
            raise ValueError("The declared IBM case requires an affordable buy and positive rebalance buy")
        return {"price": p, "buy_execution": execution, "buy_fee": buy_fee,
                "buy_cash": buy_cash, "buy_equity": buy_equity,
                "funded_cash": buy_cash + Decimal(5000), "funded_equity": before,
                "target_quantity": target_quantity, "rebalance_delta": delta,
                "rebalance_fee": fee, "rebalance_slippage": slippage,
                "final_cash": cash, "final_equity": after,
                "total_fees": buy_fee + fee, "total_cost": fee + slippage,
                "buy_unit_nav": buy_equity / initial,
                "units_after_deposit": initial + Decimal(5000) / (buy_equity / initial)}


def _source(root_store, identifier, report, label):
    snapshot = root_store.dataset(identifier)
    metadata = snapshot["dataset"]
    _require(report, label + " is actual Alpha Vantage data",
             metadata["source_id"] == "alpha_vantage" and not metadata.get("simulated"))
    _require(report, label + " is IBM raw daily",
             paper._request_symbol(metadata) == "IBM"
             and metadata.get("request", {}).get("params", {}).get("function") == "TIME_SERIES_DAILY")
    raw = root_store.read_blob(metadata["raw_hash"])
    parsed = json.loads(raw.lstrip("\ufeff")) if isinstance(raw, str) else raw
    _require(report, label + " has original raw daily prices",
             isinstance(parsed, dict) and bool(parsed.get("Time Series (Daily)")))
    _require(report, label + " raw and normalized hashes verify",
             digest(raw) == metadata["raw_hash"] and digest(snapshot["records"]) == metadata["records_hash"])
    # Connector requests are scrubbed before persistence. Reject legacy unsanitized
    # secret fields rather than altering the source request while copying it.
    def scrubbed(value):
        if isinstance(value, dict):
            for key, item in value.items():
                if str(key).lower() in {"apikey", "api_key", "token", "access_token", "authorization"}:
                    if item not in (None, "", "[REDACTED]"):
                        return False
                if not scrubbed(item):
                    return False
        elif isinstance(value, list):
            return all(scrubbed(item) for item in value)
        return True
    _require(report, label + " saved request contains no credential values",
             scrubbed(metadata.get("request", {})))
    return snapshot, raw, parsed


def _copy_snapshot(service, snapshot, raw, report, label):
    metadata = snapshot["dataset"]
    fields = {key: deepcopy(metadata[key]) for key in
              ("source_id", "request", "fetched_at", "provenance", "simulated", "warnings") if key in metadata}
    saved = service.store.save_dataset({**fields, "raw": deepcopy(raw),
                                       "records": deepcopy(snapshot["records"])},
                                      "Saved IBM paper validation / " + label)
    actual = service.store.dataset(saved["id"])
    expected = _identity(snapshot); copied = _identity(actual)
    _require(report, label + " immutable source copy matches",
             all(copied[key] == expected[key] for key in expected if key != "id")
             and actual["records"] == snapshot["records"]
             and service.store.read_blob(saved["raw_hash"]) == raw
             and actual["dataset"].get("request", {}) == metadata.get("request", {})
             and actual["dataset"].get("provenance", {}) == metadata.get("provenance", {}))
    return saved


def _force_due(service, rule_id):
    # Advance only this isolated scheduler's due flag. The evaluation uses its
    # actual current clock; source receipt/observation times are never changed.
    with service.store.connect() as db:
        db.execute("UPDATE monitor_rules SET next_due=0 WHERE id=?", (rule_id,))


def _fill_count(detail):
    return sum(event["native"]["type"] == "fill" for event in detail["events"])


def _public_markdown(report):
    sources = report["sources"]
    rows = "\n".join("| " + " | ".join(str(source[key]) for key in
           ("id", "fetched_at", "quote_date", "count")) + " |" for source in sources)
    return f"""# Saved-market paper validation

Passed {report['finished_at']}. {report['check_count']} checks; {report['paper_replay_count']} paper receipts and {report['monitor_replay_count']} monitoring evaluations reproduced with archived engines.

Two actual saved Alpha Vantage IBM daily snapshots were copied into a separate development store. Raw data, normalized rows, request metadata, provenance and original receipt times were preserved and their hashes verified. No connections or credentials were copied. Provider fetching and connector HTTP were blocked throughout the paper/monitor workflow.

| Original dataset | Actual receipt (UTC) | Selected quote date | Saved rows |
| --- | --- | --- | --- |
{rows}

The case opens a USD 100,000 paper account, buys two IBM shares with 1 bp commission, 2 bp slippage and a USD 0.25 per-order fee, deposits USD 5,000, and commits a frozen 40% allocation preview. Independent 50-digit Decimal equations check cash, equity, cost attribution, unitization and post-cost weights. Currency comparisons allow USD 0.0000001, share comparisons 0.000000001 and return comparisons 0.000000000003; these tolerances were declared before execution.

The second source snapshot becomes visible only after the rebalance commit. A persisted scheduled monitoring tick selects it, adds exactly one valuation revision and no fill. An immediate tick and a later due cycle add no duplicate valuation or fill. The configured 30% concentration alert recurs as the same alert, retains acknowledgement, and replays. Quote age is limited to seven days. Observation and receipt timestamps remain the actual saved values; paper booking timestamps are explicitly simulated at offsets after the first receipt.

Reproduce using two increasing, recent, already saved IBM raw daily snapshots:

```powershell
python scripts/validate_paper_market.py --dataset {sources[0]['id']} --newer-dataset {sources[1]['id']}
# Add --home PATH when the source snapshots are in a different QuantLab state directory.
```

Each run creates a unique `.quantlab/development/paper-market-UUID` state directory and retains the complete local replay evidence. It never trades a live brokerage account. The public aggregate receipt is [paper-market.json](evidence/paper-market.json).

This verifies a declared paper cash/share model against received daily data. Slippage and fees are explicit simulation assumptions, not executable prices or liquidity evidence. Alpha Vantage does not independently encode currency here: USD is the explicit IBM source binding, without FX conversion. Unknown original publication times use actual completed snapshot receipt, so these are retrospective paper bookings, not historical original-vintage performance. Equal market prices in successive receipts are retained unchanged. This case does not validate multi-asset portfolio optimization, live order routing, intraday coverage, full corporate-action coverage or investment performance.

Report SHA-256: `{report['receipt_hash']}`. Native engine SHA-256: `{report['native_engine_sha256']}`.
"""


def validate(home=None, dataset=None, newer_dataset=None):
    if not dataset or not newer_dataset or dataset == newer_dataset:
        raise ValueError("Provide two different saved IBM daily dataset IDs")
    root_service = Service(home); root_store = root_service.store
    identifier = uuid.uuid4().hex
    isolated_home = ROOT / ".quantlab" / "development" / ("paper-market-" + identifier)
    isolated_home.parent.mkdir(parents=True, exist_ok=True)
    isolated_home.mkdir(exist_ok=False)
    report = {"schema_version": 1, "id": identifier, "created_at": utcnow(),
              "kind": "saved-public-market-paper-validation", "status": "running", "checks": [],
              "sources": [], "paper_receipts": [], "monitor_evaluations": [],
              "script_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
              "native_engine_sha256": hashlib.sha256(native.engine_path().read_bytes()).hexdigest(),
              "adapter_hashes": {"paper": paper._SOURCE_HASH, "monitoring": monitoring._SOURCE_HASH},
              "assumptions": {"symbol": "IBM", "base_currency": "USD", "initial_cash": 100000,
                              "initial_buy_shares": 2, "external_deposit": 5000, "target_weight": .4,
                              **COSTS, "max_quote_age_days": 7, "concentration_limit": .3},
              "scope": "Explicit paper simulation using unchanged saved raw daily prices; no provider or broker requests."}
    evaluations = []; paper_receipts = []
    try:
        first, first_raw, first_parsed = _source(root_store, dataset, report, "First snapshot")
        second, second_raw, second_parsed = _source(root_store, newer_dataset, report, "Second snapshot")
        first_time = _instant(first["dataset"]["fetched_at"])
        second_time = _instant(second["dataset"]["fetched_at"])
        _require(report, "Second actual receipt follows all first-snapshot bookings",
                 first_time + timedelta(seconds=4) < second_time <= datetime.now(timezone.utc))
        service = Service(isolated_home)
        def execute(action, as_of, revision=None, **values):
            body = {"action": action, "as_of": _stamp(as_of), "request_id": uuid.uuid4().hex, **values}
            if revision is not None:
                body.update(account_id=account_id, expected_revision=revision)
            result = service.paper(body); paper_receipts.append(result)
            return result
        with patch.object(Service, "fetch", side_effect=AssertionError("Saved-data validation forbids provider fetching")) as fetch_mock, \
             patch("quantlab.connectors._request", side_effect=AssertionError("Saved-data validation forbids HTTP")) as http_mock:
            saved_first = _copy_snapshot(service, first, first_raw, report, "First snapshot")
            _require(report, "Only first snapshot is initially visible", len(service.store.datasets()) == 1)
            opened = execute("create", first_time + timedelta(seconds=1), name="Saved IBM paper validation",
                             base_currency="USD", initial_cash=100000,
                             policy={"max_quote_age_days": 7, **COSTS})
            account_id = opened["account_id"]
            bought = execute("trade", first_time + timedelta(seconds=2), 0,
                             instrument_id="IBM", side="buy", quantity=2, dataset_ids=[saved_first["id"]],
                             instruments=[{"instrument_id": "IBM", "symbol": "IBM", "currency": "USD",
                                           "source_id": "alpha_vantage", "source_symbol": "IBM",
                                           "price_basis": "raw", "asset_type": "equity"}], **COSTS)
            first_quote = bought["quotes"]["IBM"]
            quote_day = first_quote["event_time"][:10]
            reference = decimal_book(first_parsed["Time Series (Daily)"][quote_day]["4. close"])
            _check(report, "First normalized quote equals original raw close", first_quote["price"], reference["price"], Decimal("1e-10"))
            _require(report, "First quote uses actual receipt availability", _instant(first_quote["available_at"]) == first_time)
            for key in ("cash", "equity", "unit_nav"):
                _check(report, "Decimal initial buy " + key, bought["state"][key], reference["buy_" + key],
                       RETURN_TOLERANCE if key == "unit_nav" else CURRENCY_TOLERANCE)
            _check(report, "Decimal initial buy fee", bought["state"]["fees"], reference["buy_fee"], CURRENCY_TOLERANCE)
            funded = execute("fund", first_time + timedelta(seconds=3), 1, amount=5000)
            for key in ("cash", "equity"):
                _check(report, "Decimal deposited " + key, funded["state"][key], reference["funded_" + key], CURRENCY_TOLERANCE)
            _check(report, "Deposit preserves unit NAV", funded["state"]["unit_nav"], bought["state"]["unit_nav"], RETURN_TOLERANCE)
            _check(report, "Deposit preserves TWR", funded["state"]["time_weighted_return"], bought["state"]["time_weighted_return"], RETURN_TOLERANCE)
            _check(report, "Decimal units after deposit", funded["state"]["units"], reference["units_after_deposit"], SHARE_TOLERANCE)
            preview_time = first_time + timedelta(seconds=4)
            preview = execute("rebalance_preview", preview_time, 2, target_weights={"IBM": .4}, **COSTS)
            proposal = preview["proposal"]
            _require(report, "Preview leaves account revision unchanged", service.paper_account(account_id)["revision"] == 2)
            for key, expected in (("cash_after", "final_cash"), ("equity_after", "final_equity"),
                                  ("commission", "rebalance_fee"), ("slippage_cost", "rebalance_slippage"),
                                  ("total_cost", "total_cost")):
                _check(report, "Decimal post-cost proposal " + key, proposal[key], reference[expected], CURRENCY_TOLERANCE)
            _check(report, "Decimal proposal target shares", proposal["positions_after"]["IBM"], reference["target_quantity"], SHARE_TOLERANCE)
            _check(report, "Proposal realizes post-cost 40% weight", proposal["realized_weights"]["IBM"], Decimal(".4"), RETURN_TOLERANCE)
            committed = execute("rebalance_commit", preview_time, 2, preview_id=preview["id"])
            _check(report, "Commit executes frozen cash", committed["state"]["cash"], proposal["cash_after"], CURRENCY_TOLERANCE)
            _check(report, "Commit executes frozen equity", committed["state"]["equity"], proposal["equity_after"], CURRENCY_TOLERANCE)
            _check(report, "Commit total fees independently reconcile", committed["state"]["fees"], reference["total_fees"], CURRENCY_TOLERANCE)
            _check(report, "Commit unit NAV independently reconciles", committed["state"]["unit_nav"],
                   reference["final_equity"] / reference["units_after_deposit"], RETURN_TOLERANCE)
            _require(report, "Book committed before second snapshot was imported", len(service.store.datasets()) == 1)
            rule = service.monitoring({"action": "save_account_rule", "account_id": account_id,
                                       "enabled": True, "auto_mark": True, "interval_seconds": 30,
                                       "max_quote_age_seconds": 7 * 86400, "concentration_limit": .3,
                                       "drawdown_limit": .2})
            baseline_tick = service.monitor_tick({})
            evaluations.extend(baseline_tick["evaluations"])
            _require(report, "First due monitor evaluates once", len(baseline_tick["evaluations"]) == 1)
            _require(report, "First monitor observes declared concentration breach",
                     any(alert["code"] == "concentration" for alert in baseline_tick["evaluations"][0]["alerts"]))
            before = service.paper_account(account_id)
            _require(report, "Monitoring first snapshot adds no valuation", before["revision"] == 3)
            concentration = next(alert for alert in service.monitoring_status()["alerts"] if alert["code"] == "concentration")
            service.monitoring({"action": "acknowledge", "alert_id": concentration["id"]})
            saved_second = _copy_snapshot(service, second, second_raw, report, "Second snapshot")
            _force_due(service, rule["id"])
            second_tick = service.monitor_tick({}); evaluations.extend(second_tick["evaluations"])
            _require(report, "New-source due monitor evaluates once", len(second_tick["evaluations"]) == 1)
            marked = service.paper_account(account_id)
            _require(report, "New-source auto-mark advances exactly one revision", marked["revision"] == before["revision"] + 1)
            _require(report, "Auto-mark binds second actual snapshot", marked["quotes"]["IBM"]["dataset_id"] == saved_second["id"])
            _require(report, "Auto-mark adds no fill", _fill_count(marked) == _fill_count(before) == 2)
            second_quote = marked["quotes"]["IBM"]; second_day = second_quote["event_time"][:10]
            second_price = Decimal(second_parsed["Time Series (Daily)"][second_day]["4. close"])
            _check(report, "Second normalized quote equals original raw close", second_quote["price"], second_price, Decimal("1e-10"))
            _require(report, "Second quote uses actual receipt availability", _instant(second_quote["available_at"]) == second_time)
            _check(report, "Auto-mark preserves committed cash", marked["state"]["cash"], reference["final_cash"], CURRENCY_TOLERANCE)
            _check(report, "Auto-mark preserves shares", marked["positions"][0]["quantity"], reference["target_quantity"], SHARE_TOLERANCE)
            expected_equity = reference["final_cash"] + reference["target_quantity"] * second_price
            _check(report, "Decimal actual second-source NAV", marked["state"]["equity"], expected_equity, CURRENCY_TOLERANCE)
            _check(report, "Decimal final cashflow-neutral return", marked["state"]["time_weighted_return"],
                   expected_equity / reference["units_after_deposit"] - 1, RETURN_TOLERANCE)
            immediate = service.monitor_tick({})
            _require(report, "Immediate repeat respects persisted schedule", not immediate["evaluations"])
            _force_due(service, rule["id"])
            repeated = service.monitor_tick({}); evaluations.extend(repeated["evaluations"])
            _require(report, "Later due cycle evaluates once", len(repeated["evaluations"]) == 1)
            final = service.paper_account(account_id)
            _require(report, "Repeated ticks add no valuation or fill",
                     final["revision"] == marked["revision"] and final["event_count"] == marked["event_count"]
                     and final["state"] == marked["state"] and _fill_count(final) == 2)
            status = service.monitoring_status()
            recurring = [alert for alert in status["alerts"] if alert["code"] == "concentration" and alert["resolved_at"] is None]
            _require(report, "Concentration recurrence is deduplicated and acknowledgement retained",
                     len(recurring) == 1 and recurring[0]["id"] == concentration["id"] and recurring[0]["acknowledged"])
            _require(report, "All monitor evaluations have native diagnostics", all(e["status"] == "alerting" and e.get("experiment_id") for e in evaluations))
            _require(report, "No unavailable or stale automatic mark",
                     not any(a["code"] in {"automatic_mark_unavailable", "evaluation_unavailable", "stale_quote"}
                             for evaluation in evaluations for a in evaluation["alerts"]))
            with service.store.connect() as db:
                receipt_ids = [row[0] for row in db.execute("SELECT id FROM paper_receipts WHERE account_id=? ORDER BY rowid", (account_id,))]
            from quantlab.paper import Paper
            manager = Paper(service.store)
            for receipt_id in receipt_ids:
                receipt = manager.receipt(receipt_id)
                replay = service.paper_replay({"receipt_id": receipt_id})
                _require(report, "Archived paper replay " + receipt["kind"], replay["matches"] and replay["sources_verified"] and replay["ledger_verified"])
                report["paper_receipts"].append({key: receipt[key] for key in ("id", "kind", "revision", "as_of", "receipt_hash")} | {
                    "engine_sha256": replay["engine_sha256"], "execution_models_verified": replay["execution_models_verified"], "reproduced": replay["matches"]})
            for evaluation in evaluations:
                replay = service.monitoring({"action": "replay", "evaluation_id": evaluation["id"]})
                _require(report, "Archived monitor replay", replay["matches"])
                report["monitor_evaluations"].append({key: evaluation[key] for key in ("id", "evaluated_at", "status", "receipt_hash")} | {
                    "alert_codes": sorted(a["code"] for a in evaluation["alerts"]), "reproduced": replay["matches"]})
            _require(report, "Every paper receipt is replayed including preview and auto-mark",
                     len(receipt_ids) == 6 and {r["kind"] for r in report["paper_receipts"]} ==
                     {"create", "trade", "fund", "rebalance_preview", "rebalance_commit", "mark"})
            _require(report, "No provider fetching or connector HTTP calls", fetch_mock.call_count == http_mock.call_count == 0)
            _require(report, "Isolated state contains no connection credentials", not service.store.connections())
            _require(report, "Final native P&L reconciliation passes", final["state"]["reconciliation"]["passed"])
            report["sources"] = [_identity(snapshot) | {"copied_dataset_id": saved["id"], "quote_date": quote["event_time"][:10],
                "availability_basis": quote.get("availability_basis"), "currency_basis": quote.get("currency_basis")}
                for snapshot, saved, quote in ((first, saved_first, first_quote), (second, saved_second, second_quote))]
            report["workflow"] = {"paper_receipt_count": len(receipt_ids), "valuation_count": len(final["history"]),
                                  "final_revision": final["revision"], "fill_count": _fill_count(final),
                                  "monitor_evaluation_count": len(evaluations), "automatic_mark_revision_count": 1,
                                  "provider_request_count": 0, "connector_http_count": 0,
                                  "second_raw_price_equal_to_first": second_price == reference["price"],
                                  "booking_clock": "Explicit simulated first-receipt offsets +1s open, +2s buy, +3s deposit, +4s preview/commit; actual clock for monitoring.",
                                  "source_timestamps_modified": False}
    except (ValueError, RuntimeError, KeyError, ArithmeticError, AssertionError, OSError) as exc:
        report["error"] = {"type": type(exc).__name__, "message": str(exc)}
    failures = [row for row in report["checks"] if not row["passed"]]
    report.update(finished_at=utcnow(), check_count=len(report["checks"]), failed_check_count=len(failures),
                  paper_replay_count=len(report["paper_receipts"]), monitor_replay_count=len(report["monitor_evaluations"]),
                  status="passed" if not failures and "error" not in report else "failed")
    report["receipt_hash"] = digest(report)
    report_path = isolated_home / "paper-market.json"
    report_path.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    summary = {key: report[key] for key in ("id", "status", "check_count", "failed_check_count", "finished_at",
                                             "paper_replay_count", "monitor_replay_count", "receipt_hash")}
    summary.update(path=str(report_path), isolated_home=str(isolated_home))
    root_store.set_setting("latest_paper_validation", summary)
    if report["status"] == "passed":
        evidence = ROOT / "docs" / "evidence" / "paper-market.json"
        evidence.parent.mkdir(parents=True, exist_ok=True)
        evidence.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8")
        (ROOT / "docs" / "PAPER_VALIDATION.md").write_text(_public_markdown(report), encoding="utf-8")
    print(json.dumps(summary), flush=True)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", required=True, help="First already-saved Alpha Vantage IBM raw daily snapshot")
    parser.add_argument("--newer-dataset", required=True, help="Second already-saved snapshot with a later actual receipt")
    parser.add_argument("--home", help="Source QuantLab state directory; defaults to QUANTLAB_HOME or .quantlab")
    args = parser.parse_args()
    report = validate(args.home, args.dataset, args.newer_dataset)
    return int(report["status"] != "passed")


if __name__ == "__main__":
    raise SystemExit(main())
