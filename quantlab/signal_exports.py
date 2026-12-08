"""Portable, frozen target series produced by any retained research method."""
from datetime import datetime, timedelta, timezone
import hashlib
from pathlib import Path
import re

from .store import canonical, digest

SCHEMA = "quantlab2.signal-export.v1"
TARGETS = ("tradingview", "ibkr", "questrade")
MAX_SIGNALS = 500
_SYMBOL = re.compile(r"[A-Z0-9][A-Z0-9_:.!/+\-]{0,79}\Z")
_TIMEFRAME = re.compile(r"(?:[1-9][0-9]{0,4}|(?:[1-9][0-9]{0,2})?[SDWM])\Z")


def capabilities():
    return {"schema": SCHEMA, "targets": list(TARGETS), "max_signals": MAX_SIGNALS,
            "source": "Any retained table with explicit effective time, known-at time and numeric target weight",
            "weight_range": [-1, 1], "live_orders": False, "recomputes_model": False,
            "modes": {"tradingview": "frozen_indicator_and_alerts", "ibkr": "frozen_instrument_target_review",
                      "questrade": "frozen_instrument_target_review"}}


def _chart_timeframe(value):
    if not isinstance(value, str) or not _TIMEFRAME.fullmatch(value):
        raise ValueError("Supply an explicit chart timeframe such as D, 60 or 1W")
    unit = value[-1] if value[-1].isalpha() else ""
    multiplier = int(value[:-1] or "1") if unit else int(value)
    valid = multiplier in {1, 5, 10, 15, 30, 45} if unit == "S" else 1 <= multiplier <= {"": 1440, "D": 365, "W": 52, "M": 12}[unit]
    if not valid:
        raise ValueError("Timeframe multiplier is outside TradingView's supported range")
    # Pine v6 timeframe.period includes the multiplier even for one day/week/month.
    return str(multiplier) + unit


def _stamp(value):
    if not isinstance(value, str) or len(value) > 64:
        raise ValueError("Signal times must be timezone-aware ISO timestamps")
    try:
        instant = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise ValueError("Signal times must be timezone-aware ISO timestamps") from None
    if instant.tzinfo is None or instant.utcoffset() is None or instant.microsecond % 1000:
        raise ValueError("Signal times require a timezone and millisecond precision or coarser")
    try:
        instant = instant.astimezone(timezone.utc)
    except OverflowError:
        raise ValueError("Signal time is outside the supported UTC range") from None
    if instant.microsecond % 1000:
        raise ValueError("Signal UTC times require millisecond precision or coarser")
    milliseconds = (instant - datetime(1970, 1, 1, tzinfo=timezone.utc)) // timedelta(milliseconds=1)
    if not 0 <= milliseconds <= 253402300799999:
        raise ValueError("Signal times must be in the supported 1970..9999 range")
    return milliseconds, instant.isoformat(timespec="milliseconds")


def _selection(store, body):
    fields = body.get("fields")
    required = {"effective_at", "available_at", "target_weight"}
    if (not isinstance(fields, dict) or not required <= set(fields) or set(fields) - required - {"symbol"}
            or any(not isinstance(value, str) or not value or len(value) > 200 for value in fields.values())
            or len(set(fields.values())) != len(fields)):
        raise ValueError("Map distinct effective_at, available_at and target_weight columns; symbol is optional")
    identifier = body.get("dataset_id")
    if not isinstance(identifier, str) or not re.fullmatch(r"[0-9a-f]{32}", identifier):
        raise ValueError("Choose an exact retained dataset ID")
    snapshot = store.dataset(identifier)
    metadata, records = snapshot["dataset"], snapshot["records"]
    if not 1 <= len(records) <= MAX_SIGNALS:
        raise ValueError("Signal export requires 1 to 500 rows for one explicitly identified instrument")
    # Verify both retained objects before exporting derived facts.
    store.read_blob(metadata["raw_hash"])
    signals, previous = [], -1
    for record in records:
        if not isinstance(record, dict) or any(field not in record for field in fields.values()):
            raise ValueError("Every signal row must contain every mapped column")
        at_ms, at = _stamp(record[fields["effective_at"]])
        known_ms, known = _stamp(record[fields["available_at"]])
        weight = record[fields["target_weight"]]
        if type(weight) not in (int, float) or not -1 <= weight <= 1:
            raise ValueError("Every target weight must be a finite number in [-1, 1]")
        if at_ms <= previous:
            raise ValueError("Signal rows must have unique ascending effective times; prepare their order explicitly")
        if known_ms > at_ms:
            raise ValueError("A target cannot be effective before its mapped availability time")
        if "symbol" in fields and record[fields["symbol"]] != body["symbol"]:
            raise ValueError("Every mapped symbol must match the explicit export instrument")
        previous = at_ms
        signals.append({"effective_at": at, "available_at": known, "effective_ms": at_ms,
                        "available_ms": known_ms, "target_weight": float(weight)})
    origin = {"dataset_id": identifier, "records_sha256": metadata["records_hash"],
              "raw_sha256": metadata["raw_hash"], "source_id": metadata["source_id"],
              "simulated": bool(metadata.get("simulated")), "fields": fields,
              "provenance_sha256": digest(metadata.get("provenance", {})),
              "availability_scope": "Explicit mapped row assertions; no independent historical-publication certification"}
    return signals, origin


def _pine(signals, symbol, timeframe, signal_hash):
    times = ", ".join(str(row["effective_ms"]) for row in signals)
    weights = ", ".join(repr(row["target_weight"]) for row in signals)
    return f'''//@version=6
// Frozen QuantLab2 signal series SHA256: {signal_hash}
// Display and alert only. No model recomputation, strategy orders or PnL.
// A signal is visible only when its effective time equals a confirmed bar close.
indicator("QuantLab2 frozen targets", overlay=false)
var array<int> qlTimes = array.from({times})
var array<float> qlWeights = array.from({weights})
var int qlCursor = -1
float qlTarget = na
if syminfo.tickerid != "{symbol}" or timeframe.period != "{timeframe}"
    runtime.error("Choose the exact exported chart instrument and timeframe")
if barstate.isconfirmed and not na(time_close)
    while qlCursor + 1 < array.size(qlTimes)
        if array.get(qlTimes, qlCursor + 1) > time_close
            break
        qlCursor += 1
    if qlCursor >= 0
        if array.get(qlTimes, qlCursor) == time_close
            qlTarget := array.get(qlWeights, qlCursor)
            alert("QuantLab2 frozen target weight=" + str.tostring(qlTarget), alert.freq_once_per_bar_close)
plot(qlTarget, "Frozen target weight", color=color.orange, style=plot.style_circles, linewidth=3)
hline(0, "Cash")
'''


_REVIEW = r'''
import argparse
from datetime import datetime, timezone
import hashlib
import json


def review(as_of, instrument_id):
    """Resolve one exact saved signal; never infer broker lots or place an order."""
    if not isinstance(instrument_id, str) or not instrument_id.isascii() or not instrument_id.isdecimal() or not 1 <= len(instrument_id) <= 16 or int(instrument_id) <= 0:
        raise ValueError('Supply the broker instrument ID, not an account number')
    at = datetime.fromisoformat(as_of.replace('Z', '+00:00'))
    if at.tzinfo is None or at.utcoffset() is None:
        raise ValueError('An exact timezone-aware effective time is required')
    if at.microsecond % 1000:
        raise ValueError('An exact millisecond timestamp is required')
    at = at.astimezone(timezone.utc)
    if at.microsecond % 1000:
        raise ValueError('An exact millisecond UTC timestamp is required')
    at = at.isoformat(timespec='milliseconds')
    match = [row for row in SIGNALS if row['effective_at'] == at]
    if len(match) != 1:
        raise ValueError('No saved signal has this exact effective time; new or carried-forward targets are not inferred')
    row = match[0]
    return {'broker': TARGET, 'symbol': SYMBOL, 'conid' if TARGET == 'ibkr' else 'symbolId': int(instrument_id),
            **{key: row[key] for key in ('effective_at', 'available_at', 'target_weight')},
            'signal_series_sha256': SIGNAL_SHA256, 'source_dataset_id': DATASET_ID,
            'mode': 'frozen_signal_review', 'live_orders': False, 'network_requests': 0,
            'quantity_inferred': False}


def main(argv=None):
    parser = argparse.ArgumentParser(description='Review frozen QuantLab2 targets for an explicitly mapped broker instrument. No network or order submission.')
    choice = parser.add_mutually_exclusive_group(required=True)
    choice.add_argument('--as-of', help='Exact saved effective timestamp, with timezone')
    choice.add_argument('--list', action='store_true', help='List the frozen signal timestamps and weights')
    parser.add_argument('--instrument-id', help='IBKR conid or Questrade symbolId; independently verify the product, currency and contract')
    args = parser.parse_args(argv)
    try:
        if hashlib.sha256(json.dumps(SIGNALS, sort_keys=True, separators=(',', ':'), ensure_ascii=False, allow_nan=False).encode()).hexdigest() != SIGNAL_SHA256:
            raise ValueError('Saved signal identity changed')
        result = {'symbol': SYMBOL, 'signals': SIGNALS, 'live_orders': False} if args.list else review(args.as_of, args.instrument_id)
        print(json.dumps(result, allow_nan=False))
        return 0
    except (ValueError, TypeError, AttributeError, OverflowError):
        print(json.dumps({'error': 'Check the exact saved timestamp and broker instrument ID', 'live_orders': False}))
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
'''


def export_signals(store, body):
    if not isinstance(body, dict) or set(body) != {"target", "dataset_id", "symbol", "timeframe", "fields"}:
        raise ValueError("Signal export requires target, dataset_id, symbol, timeframe and fields")
    target, symbol, timeframe = body["target"], body["symbol"], body["timeframe"]
    if not isinstance(target, str) or target not in TARGETS:
        raise ValueError("Choose tradingview, ibkr or questrade")
    if not isinstance(symbol, str) or not _SYMBOL.fullmatch(symbol):
        raise ValueError("Supply a bounded uppercase exchange:ticker instrument label")
    chart_timeframe = _chart_timeframe(timeframe)
    signals, origin = _selection(store, body)
    signal_hash = digest(signals)
    if target == "tradingview":
        content = _pine(signals, symbol, chart_timeframe, signal_hash)
    else:
        constants = {"TARGET": target, "SYMBOL": symbol, "DATASET_ID": body["dataset_id"], "SIGNAL_SHA256": signal_hash, "SIGNALS": signals}
        content = '#!/usr/bin/env python3\n"""Frozen QuantLab2 broker-target review. Standard library only; no credentials or orders."""\nimport json\n'
        content += ''.join(key + ' = json.loads(' + repr(canonical(value).decode('utf-8')) + ')\n' for key, value in constants.items()) + _REVIEW
    filename = 'quantlab2-signals-' + body["dataset_id"][:12] + '-' + target + ('.pine' if target == 'tradingview' else '.py')
    manifest = {"schema": SCHEMA, "target": target, "symbol": symbol, "timeframe": timeframe, "chart_timeframe": chart_timeframe,
                "origin": origin, "signal_series_sha256": signal_hash, "signal_count": len(signals),
                "generator_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                "content_sha256": hashlib.sha256(content.encode('utf-8')).hexdigest(),
                "live_orders": False, "recomputes_model": False, "credentials_embedded": False}
    manifest["manifest_sha256"] = digest(manifest)
    limitations = ["Frozen target series only: the originating model and new data are not evaluated by this export.",
        "Availability is taken from the explicitly mapped column. It is a user/source assertion, not independent point-in-time certification.",
        "One explicitly identified instrument, at most 500 signals, target weights [-1,1]. Weights are exposure fractions, not shares or derivative contract counts.",
        "No inference of lot sizes, leverage, contract multipliers, margin, FX conversion, costs, fills or profitability."]
    if target == 'tradingview':
        limitations += ["Pine v6 indicator with exact confirmed bar-close matches; mismatching chart dates, session or timeframe omit signals. No carry-forward or broker-emulator trades.",
                        "Generated source has not been compiled in TradingView; check it in Pine Editor on the exact exported instrument and timeframe."]
    else:
        limitations += ["The standalone companion reviews explicit IBKR conid or Questrade symbolId mappings offline. It does not authenticate, read accounts, fetch prices or submit orders.",
                        "Independently verify instrument, currency and contract identity. Broker access and Canadian trading restrictions remain separate."]
    return {"target": target, "filename": filename, "content": content, "manifest": manifest,
            "manifest_json": canonical(manifest).decode('utf-8'),
            "metadata": {"supported": True, "mode": capabilities()["modes"][target], "live_orders": False,
                         "recomputes_model": False, "limitations": limitations, "source": origin}}
