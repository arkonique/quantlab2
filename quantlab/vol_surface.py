"""Deterministic, receipt-dated Deribit quote selection for native SSVI fits.

This module selects observations and records their conventions. All implied
volatility inversion, training-only node initialization, optimization, pricing,
and arbitrage constraints belong to the C++ methods. It never builds a theta
curve from either training or held-out targets.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import hashlib
import math
from pathlib import Path
from statistics import median

from .market_data import YEAR_SECONDS, _finite, calibration_inputs

_SOURCE_BYTES = Path(__file__).read_bytes()
_SOURCE_HASH = hashlib.sha256(_SOURCE_BYTES).hexdigest()


@dataclass(frozen=True)
class Selection:
    """Fixed controls chosen before looking at calibration residuals.

    ``max_quotes`` is a global budget, not a per-expiry budget. Whole-expiry
    holdouts are interior only; the first and last selected expiries always
    train the surface. At least three expiries remain in training. Explicit
    observed-expiry mode instead trains every selected expiry, without a claim
    to have validated unseen-expiry interpolation.
    """
    min_days: float = 7
    max_days: float = 730
    max_relative_spread: float = .5
    max_quotes: int = 128
    max_expiries: int = 8
    holdout_every: int = 5
    holdout_expiry_every: int = 4
    mode: str = "expiry_holdout"

    def validate(self):
        for name in ("max_quotes", "max_expiries", "holdout_every", "holdout_expiry_every"):
            if type(getattr(self, name)) is not int:
                raise ValueError(name + " must be an integer")
        if not 24 <= self.max_quotes <= 1000:
            raise ValueError("max_quotes must be between 24 and 1000 across all expiries")
        if self.mode not in {"expiry_holdout", "observed_expiries"}:
            raise ValueError("mode must be expiry_holdout or observed_expiries")
        minimum = 4 if self.mode == "expiry_holdout" else 3
        if not minimum <= self.max_expiries <= 32:
            raise ValueError("max_expiries must be between " + str(minimum) + " and 32 for this mode")
        if not 2 <= self.holdout_every <= 128 or not 2 <= self.holdout_expiry_every <= 32:
            raise ValueError("holdout intervals must be at least two and within their selection bounds")
        values = (self.min_days, self.max_days, self.max_relative_spread)
        if any(type(v) not in (int, float) for v in values):
            raise ValueError("Selection controls must be numeric")
        numbers = [_finite(v) for v in values]
        if any(v is None for v in numbers):
            raise ValueError("Selection controls must be finite numbers")
        if not 0 <= self.min_days < self.max_days <= 36500:
            raise ValueError("Use 0 <= min_days < max_days <= 36500")
        if not 0 < self.max_relative_spread <= 10:
            raise ValueError("max_relative_spread must be in (0,10]")


def _instant(value, label):
    if not isinstance(value, str):
        raise ValueError(label + " requires an ISO timestamp with timezone")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (ValueError, OverflowError):
        raise ValueError(label + " requires a valid ISO timestamp") from None
    if parsed.tzinfo is None:
        raise ValueError(label + " requires an explicit timezone")
    return parsed.astimezone(timezone.utc)


def _spread_sample(items, count):
    """Even ranks, including both endpoints; does not inspect quote targets."""
    if len(items) <= count:
        return list(items)
    return [items[round(i * (len(items) - 1) / (count - 1))] for i in range(count)]


def surface_inputs(snapshot, *, min_days=7, max_days=730, max_relative_spread=.5,
                   max_quotes=128, max_expiries=8, holdout_every=5,
                   holdout_expiry_every=4, mode="expiry_holdout"):
    """Return one native ``ssvi_calibrate`` job from a typed saved snapshot.

    Accepts either ``market_data.options_snapshot`` output or the store's
    ``{dataset, records}`` envelope. The default mode needs four eligible
    expiries to withhold an interior expiry while retaining three train
    expiries. Explicit observed-expiry mode needs three and has no whole-expiry
    validation. No wall-clock lookup, provider fetch, IV mark, ATM estimate, fit
    result or held-out price is used to choose maturities or initialize nodes.
    """
    selection = Selection(min_days, max_days, max_relative_spread, max_quotes,
                          max_expiries, holdout_every, holdout_expiry_every, mode)
    selection.validate()
    if not isinstance(snapshot, dict):
        raise ValueError("An observed Deribit snapshot object is required")
    metadata = snapshot.get("dataset", snapshot)
    if not isinstance(metadata, dict) or metadata.get("source_id") != "deribit_options":
        raise ValueError("Surface selection requires a typed Deribit inverse-option snapshot")
    receipt = _instant(metadata.get("fetched_at"), "Snapshot fetched_at")
    records = snapshot.get("records")
    if not isinstance(records, list):
        raise ValueError("Snapshot records must be a list")
    prepared, rejected = [], {}

    def reject(reason):
        rejected[reason] = rejected.get(reason, 0) + 1

    currencies, indices = set(), []
    for row in records:
        if not isinstance(row, dict):
            reject("invalid_record"); continue
        currency = row.get("premium_currency")
        if currency not in {"BTC", "ETH"} or row.get("calibration_currency") != "USD":
            reject("unsupported_option_convention"); continue
        try:
            expiry = _instant(row.get("expiry"), "Option expiry")
            row_receipt = _instant(row.get("fetched_at", row.get("retrieved_at")), "Quote receipt")
        except ValueError:
            reject("missing_or_invalid_receipt_or_expiry"); continue
        if abs((row_receipt - receipt).total_seconds()) > 1e-6:
            reject("mixed_snapshot_receipt"); continue
        milliseconds = _finite(row.get("expiration_timestamp_ms"))
        if milliseconds is not None and abs(milliseconds / 1000 - expiry.timestamp()) > .001:
            reject("conflicting_expiration_timestamp"); continue
        maturity = (expiry - receipt).total_seconds() / YEAR_SECONDS
        if maturity <= 0:
            reject("expired_at_receipt"); continue
        index = _finite(row.get("index_price_usd"))
        if index is None or index <= 0:
            reject("invalid_index_conversion"); continue
        copy = dict(row, expiry=expiry.isoformat().replace("+00:00", "Z"), maturity=maturity)
        # Both quote-side coin premiums are retained. calibration_inputs uses
        # this separate observed index, not the expiry forward, for conversion.
        prepared.append(copy)
        currencies.add(currency)
        indices.append(index)
    if len(currencies) > 1:
        raise ValueError("A surface cannot mix BTC and ETH inverse-option contracts")
    if indices and max(indices) / min(indices) - 1 > 1e-12:
        raise ValueError("A surface requires one consistently observed USD index conversion per snapshot")
    common_index = median(indices) if indices else None
    if common_index is not None:
        for row in prepared:
            row["index_price_usd"] = common_index
    jobs = calibration_inputs({"records": prepared}, model="sabr", max_quotes=128,
                              min_days=min_days, max_days=max_days,
                              max_relative_spread=max_relative_spread,
                              holdout_every=holdout_every)
    # max_quotes can constrain the number of expiries, but never retain fewer
    # than six selected strikes per expiry to manufacture extra expiry counts.
    count = min(max_expiries, max_quotes // 6)
    jobs = _spread_sample(sorted(jobs, key=lambda j: j["params"]["quotes"][0]["maturity"]), count)
    if mode == "expiry_holdout" and len(jobs) < 4:
        raise ValueError("At least four eligible two-sided expiries are required: three training expiries and one complete interior expiry holdout")
    if mode == "observed_expiries" and len(jobs) < 3:
        raise ValueError("Observed-expiries mode requires at least three eligible expiries; it provides no whole-expiry validation")
    base, remainder = divmod(max_quotes, len(jobs))
    interior = list(range(1, len(jobs) - 1))
    held_indices = [i for i in interior if (i + 1) % holdout_expiry_every == 0] if mode == "expiry_holdout" else []
    if mode == "expiry_holdout" and not held_indices:
        held_indices = [(len(jobs) - 1) // 2]
    # This is only reachable with aggressive user split controls; reducing the
    # held set uses rank order, not target values or fit results.
    held_indices = held_indices[:len(jobs) - 3]
    held = set(held_indices)
    quotes, expiries, training_expiries, held_expiries = [], [], [], []
    role_ids = {"training": [], "strike_holdout": [], "whole_expiry_holdout": []}
    max_normalization = 0.0
    for expiry_index, job in enumerate(jobs):
        quota = min(128, base + (expiry_index < remainder))
        rows = _spread_sample(sorted(job["params"]["quotes"], key=lambda q: q["strike"]), quota)
        expiry = job["expiries"][0]
        expiries.append(expiry)
        whole_holdout = expiry_index in held
        (held_expiries if whole_holdout else training_expiries).append(expiry)
        # A very large requested strike interval still leaves one fixed-rank
        # quote for out-of-sample strike evaluation on each training expiry.
        strike_held = {i for i in range(len(rows)) if (i + 1) % holdout_every == 0}
        if not strike_held:
            strike_held = {len(rows) // 2}
        for i, quote in enumerate(rows):
            item = dict(quote, holdout=not whole_holdout and i in strike_held)
            role = "whole_expiry_holdout" if whole_holdout else "strike_holdout" if item["holdout"] else "training"
            role_ids[role].append(item["id"])
            quotes.append(item)
        max_normalization = max(max_normalization, job["quality"]["max_forward_relative_normalization"])
    whole_ids = set(role_ids["whole_expiry_holdout"])
    held_maturities = sorted({q["maturity"] for q in quotes if q["id"] in whole_ids})
    for job in jobs:
        for reason, count in job["quality"]["rejected"].items():
            # Shared calibration quality exclusions appear identically on every
            # SABR job. Merge once, not once per selected expiry.
            rejected[reason] = max(rejected.get(reason, 0), count)
    return {
        "method": "ssvi_calibrate",
        "params": {"quotes": quotes, "holdout_expiries": held_maturities,
                   "extrapolation": "none", "starts": 4, "max_iterations": 150,
                   "max_evaluations": 20000},
        "expiries": expiries,
        "selection": asdict(selection),
        "provenance": {
            "source_id": "deribit_options", "receipt_time": receipt.isoformat().replace("+00:00", "Z"),
            "premium_currency": next(iter(currencies), None), "calibration_currency": "USD",
            "index_price_usd": common_index,
            "premium_conversion": "bid_coin/ask_coin multiplied by the separately observed index_price_usd",
            "discount_basis": "one common index_price_usd / median expiry forward; Deribit implied-rate convention, not an independent USD discount curve",
            "maturity_basis": "ACT/365 fixed, exact UTC expiry minus original snapshot receipt; stored maturity field ignored",
            "historical_reconstruction": False,
            "scope": "current inverse crypto-option snapshot; endpoints are asynchronous; no equity/FX or historical-chain claim",
        },
        "quality": {
            "input_records": len(records), "selected_quotes": len(quotes), "selected_expiries": len(expiries),
            "training_expiries": training_expiries, "whole_expiry_holdouts": held_expiries,
            "mode": mode,
            "whole_expiry_policy": "deterministic interior expiry ranks only; endpoint expiries always train" if mode == "expiry_holdout" else "all observed expiries train; no whole-expiry validation or approved interpolation claim",
            "strike_policy": "deterministic strike ranks within each training expiry; at least one holdout",
            "selection_policy": "evenly spaced expiry and strike ranks after fixed two-sided/OTM/spread filters; no fit-result selection",
            "role_counts": {role: len(ids) for role, ids in role_ids.items()}, "quote_roles": role_ids,
            "initialization": "none in adapter; native calibration must exclude all held-out targets from theta nodes and initialization",
            "max_forward_relative_normalization": max_normalization, "rejected": rejected,
        },
    }
