"""Align shipping vintages with later returns, fit C++ regression and replay it."""
from __future__ import annotations

import argparse
from datetime import date, timedelta
import hashlib
import json
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from quantlab.sdk import LocalClient
from quantlab.shipping_data import causal_pairs


def synthetic_inputs():
    days, current = [], date(2026, 1, 5)
    while len(days) < 49:
        if current.weekday() < 5:
            days.append(current)
        current += timedelta(days=1)
    shipping, intervals = [], []
    for index, day in enumerate(days[:-1]):
        count = 20 + (index * 7 % 17)
        shipping.append({"portid": "synthetic-port", "date": str(day - timedelta(days=1)),
                         "known_from": str(day) + "T10:00:00Z", "value": count, "synthetic": True})
        hypothetical_return = .0003 * (count - 28) + .002 * math.sin(index * 1.7)
        intervals.append({"decision_at": str(day) + "T15:00:00Z", "start_at": str(day) + "T15:30:00Z",
                          "end_at": str(days[index + 1]) + "T15:30:00Z", "start_price": 100,
                          "end_price": 100 * (1 + hypothetical_return)})
    # A later revision must not replace a vintage already used in an earlier decision.
    shipping.append({**shipping[0], "known_from": "2026-12-01T10:00:00Z", "value": 999})
    return shipping, intervals


def read_json(path):
    if path.stat().st_size > 8 * 1024 * 1024:
        raise ValueError("Tutorial input exceeds 8 MiB")
    value = json.loads(path.read_text(encoding="utf-8-sig"))
    value = value.get("records") if isinstance(value, dict) else value
    if not isinstance(value, list):
        raise ValueError("Input must be a JSON list or a snapshot with records")
    return value


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--home", required=True, type=Path, help="Explicit tutorial workspace")
    parser.add_argument("--output", required=True, type=Path, help="New JSON report")
    parser.add_argument("--shipping-json", type=Path, help="Archived rows with date, known_from and value")
    parser.add_argument("--intervals-json", type=Path, help="Decision/execution timestamps and endpoint prices")
    args = parser.parse_args(argv)
    if args.output.exists():
        parser.error("Report already exists; choose a new output filename")
    if bool(args.shipping_json) != bool(args.intervals_json):
        parser.error("Supply both --shipping-json and --intervals-json, or neither for the synthetic exercise")
    synthetic = args.shipping_json is None
    shipping, intervals = synthetic_inputs() if synthetic else (read_json(args.shipping_json), read_json(args.intervals_json))
    aligned = causal_pairs(shipping, intervals)
    if len(aligned["x"]) < 12:
        parser.error("At least 12 aligned periods are needed for this training/holdout exercise")
    split = len(aligned["x"]) * 2 // 3
    client = LocalClient(args.home)
    hypothesis = ("SYNTHETIC WORKFLOW: " if synthetic else "USER-SUPPLIED VINTAGE STUDY: ") + (
        "Are port-activity observations known before execution associated with subsequent transport-equity returns? "
        "Fit only the training periods; evaluate frozen coefficients on the chronological holdout.")
    receipt = client.run("factor", {"x": aligned["x"][:split], "y": aligned["y"][:split]}, hypothesis=hypothesis)
    if client.reproduce(receipt["id"])["matches"] is not True:
        raise RuntimeError("Archived C++ regression replay failed")
    fitted = receipt["result"]
    forecasts = [fitted["alpha"] + fitted["beta"] * value for value in aligned["x"][split:]]
    actual = aligned["y"][split:]
    training_mean = sum(aligned["y"][:split]) / split
    mse = sum((predicted - observed) ** 2 for predicted, observed in zip(forecasts, actual)) / len(actual)
    baseline = sum((training_mean - observed) ** 2 for observed in actual) / len(actual)
    inputs = json.dumps({"shipping": shipping, "intervals": intervals}, sort_keys=True, separators=(",", ":"), allow_nan=False)
    report = {"synthetic": synthetic, "economic_null_rejected": False, "provider_requests": 0, "orders_sent": False,
              "input_sha256": hashlib.sha256(inputs.encode()).hexdigest(), "inputs": json.loads(inputs),
              "method": "factor", "experiment_id": receipt["id"], "receipt_hash": receipt["receipt_hash"],
              "archived_replay_matches": True, "training_periods": split, "holdout_periods": len(actual),
              "frozen_alpha": fitted["alpha"], "frozen_beta_per_port_call": fitted["beta"],
              "holdout_mse": mse, "training_mean_baseline_mse": baseline,
              "aligned_information_clocks": aligned["pairs"], "holdout_forecasts": forecasts,
              "limits": ["Synthetic success establishes no market edge." if synthetic else "User-supplied provenance and vintage claims require independent review.",
                         "Bivariate association does not establish economic causation; native regression standard errors assume IID residuals.",
                         "This scores forecasts, without a trading rule, execution costs or profitability claim.",
                         "A current PortWatch history download cannot be treated as a vintage available before retrieval."]}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(report, stream, indent=2, allow_nan=False)
        stream.write("\n")
    print(json.dumps({key: report[key] for key in ("synthetic", "training_periods", "holdout_periods",
                                                  "archived_replay_matches", "provider_requests")}))


if __name__ == "__main__":
    main()
