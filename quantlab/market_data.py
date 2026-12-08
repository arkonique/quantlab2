"""Public Deribit inverse-option snapshots and explicit calibration selection.

Coin premiums are converted using the separately observed index, never the
forward.  index/forward is Deribit's implied-rate quote convention, not a USD
risk-free curve. Original response texts and unmodified coin quotes survive.
"""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
from statistics import median

from .connectors import ConnectorError, _request, _utc

_SOURCE_BYTES = Path(__file__).read_bytes()
_SOURCE_HASH = hashlib.sha256(_SOURCE_BYTES).hexdigest()

BASE = "https://www.deribit.com/api/v2/public/"
YEAR_SECONDS = 365 * 86400


def _finite(value):
    if isinstance(value, bool):
        return None
    try:
        result = float(value)
        return result if math.isfinite(result) else None
    except (TypeError, ValueError, OverflowError):
        return None


def _iso(milliseconds):
    return datetime.fromtimestamp(milliseconds / 1000, timezone.utc).isoformat().replace("+00:00", "Z")


def options_snapshot(currency="BTC"):
    """Fetch a current BTC/ETH chain without authentication; no quote synthesis."""
    currency = str(currency).upper()
    if currency not in {"BTC", "ETH"}:
        raise ValueError("Inverse options currency must be BTC or ETH")
    specifications = {
        "instruments": ("get_instruments", {"currency": currency, "kind": "option", "expired": "false"}),
        "summaries": ("get_book_summary_by_currency", {"currency": currency, "kind": "option"}),
        "index": ("get_index_price", {"index_name": currency.lower() + "_usd"}),
    }
    raw, results, requests = {}, {}, []
    for name, (method, query) in specifications.items():
        response = _request(BASE + method, query, text=True)
        raw[name] = response
        try:
            parsed = json.loads(response)
        except (TypeError, ValueError) as exc:
            raise ConnectorError("Deribit returned malformed JSON") from exc
        if parsed.get("error") or "result" not in parsed:
            raise ConnectorError("Deribit public endpoint returned an error: " + method)
        results[name] = parsed["result"]
        requests.append({"url": BASE + method, "params": query, "method": "GET"})
    fetched_at = _utc()
    observed_ms = datetime.fromisoformat(fetched_at.replace("Z", "+00:00")).timestamp() * 1000
    index = _finite(results["index"].get("index_price"))
    if index is None or index <= 0:
        raise ConnectorError("Deribit returned no positive index price")
    instruments = {r.get("instrument_name"): r for r in results["instruments"] if isinstance(r, dict)}
    records = []
    for summary in results["summaries"]:
        meta = instruments.get(summary.get("instrument_name"))
        if not meta or meta.get("settlement_currency") != currency:
            continue
        expiry, strike = _finite(meta.get("expiration_timestamp")), _finite(meta.get("strike"))
        if not expiry or expiry <= observed_ms or not strike or strike <= 0:
            continue
        if meta.get("state", "open") != "open" or meta.get("is_active") is False:
            continue
        option = meta.get("option_type")
        if option not in {"call", "put"}:
            continue
        forward = _finite(summary.get("underlying_price"))
        timestamp = _finite(summary.get("creation_timestamp"))
        event = _iso(timestamp) if timestamp and timestamp > 0 else fetched_at
        bid, ask, mark = (_finite(summary.get(k)) for k in ("bid_price", "ask_price", "mark_price"))
        iv = _finite(summary.get("mark_iv"))
        row = {
            "source_id": "deribit_options", "symbol": meta["instrument_name"],
            "instrument_name": meta["instrument_name"], "option": option,
            "event_time": event, "quote_timestamp": event,
            "event_time_basis": "provider summary creation timestamp" if timestamp and timestamp > 0 else "receipt time; provider timestamp absent",
            "available_at": event if timestamp and timestamp > observed_ms else fetched_at,
            "fetched_at": fetched_at, "retrieved_at": fetched_at,
            "availability_basis": "converted snapshot received including separately observed index",
            "provider_timestamp_ms": timestamp, "expiry": _iso(expiry),
            "expiration_timestamp_ms": expiry, "maturity": (expiry-observed_ms)/1000/YEAR_SECONDS,
            "strike": strike, "forward": forward, "underlying_index": summary.get("underlying_index"),
            "index_price_usd": index, "discount_factor": index/forward if forward and forward > 0 else None,
            "bid_coin": bid, "ask_coin": ask, "mark_coin": mark,
            "bid": bid*index if bid is not None else None,
            "ask": ask*index if ask is not None else None,
            "mark_usd": mark*index if mark is not None else None,
            "mark_iv": iv/100 if iv is not None else None,
            "premium_currency": currency, "calibration_currency": "USD", "contract_size": meta.get("contract_size"),
            "bid_ask_provenance": "public/get_book_summary_by_currency; nullable, never replaced with mark",
            "discount_provenance": "index_price/underlying_price; Deribit implied-rate convention",
        }
        records.append(row)
    if not records:
        raise ConnectorError("Deribit returned no active inverse options")
    return {
        "source_id": "deribit_options", "fetched_at": fetched_at, "request": {"endpoints": requests},
        "records": records, "raw": raw,
        "metadata": {"currency": currency, "index_price_usd": index, "index_observed_at": fetched_at,
                     "year_basis": "ACT/365 fixed; exact UTC seconds", "premium_conversion": "coin premium * observed index price"},
        "provenance": {"provider": "Deribit public REST", "currency": currency,
                       "index_price_usd": index, "index_observed_at": fetched_at,
                       "year_basis": "ACT/365 fixed; exact UTC seconds",
                       "premium_conversion": "coin premium * observed index price",
                       "discount_basis": "index/forward implied-rate quote convention; not a USD discount curve",
                       "snapshot_availability": "receipt of chain, metadata and separately observed index",
                       "historical_reconstruction": False},
        "warnings": ["Current snapshot only; not a historical point-in-time chain.",
                     "Index and option endpoints are asynchronous. Preserve raw responses and observation times.",
                     "index/forward is an implied-rate pricing convention, not an independently observed USD discount curve.",
                     "Mark prices and mark IV are model marks, not executable bid/ask quotes. Missing sides remain missing.",
                     "Deribit open interest has an eight-hour delay; it is not used in calibration selection."],
    }


provider_snapshot = options_snapshot


def calibration_inputs(snapshot, model="sabr", *, expiry=None, max_quotes=30,
                       min_days=7, max_days=365, max_relative_spread=.5, holdout_every=5):
    """Return ready native method jobs; no fabricated quotes or marks in target.

    SABR yields one job per expiry. Heston yields one joint job across at most
    three expiries. Selection is deterministic, OTM, and stratified by strike.
    ``quality`` records exclusions and the common-forward normalization.
    """
    if model not in {"sabr", "heston"}:
        raise ValueError("model must be sabr or heston")
    if not 6 <= max_quotes <= 128 or holdout_every < 2 or not 0 < max_relative_spread <= 10:
        raise ValueError("Invalid calibration selection controls")
    groups, rejected = {}, {}
    def reject(reason):
        rejected[reason] = rejected.get(reason, 0) + 1
    for row in snapshot.get("records", []):
        if expiry and row.get("expiry") != expiry:
            continue
        f, k, t, x, b, a = (_finite(row.get(key)) for key in ("forward", "strike", "maturity", "index_price_usd", "bid_coin", "ask_coin"))
        if any(v is None for v in (f,k,t,x,b,a)) or min(f,k,t,x) <= 0 or b <= 0 or a < b:
            reject("missing_or_invalid_two_sided_quote"); continue
        if not min_days <= t*365 <= max_days:
            reject("maturity_window"); continue
        if (a-b)/((a+b)/2) > max_relative_spread or abs(math.log(k/f)) > .6:
            reject("spread_or_moneyness"); continue
        if (k >= f and row.get("option") != "call") or (k < f and row.get("option") != "put"):
            reject("in_the_money_duplicate"); continue
        groups.setdefault(row["expiry"], []).append(row)
    selected = []
    for expiration, rows in sorted(groups.items()):
        f = median(r["forward"] for r in rows)
        if max(abs(r["forward"]/f-1) for r in rows) > .002:
            reject("inconsistent_expiry_forwards"); continue
        unique = {}
        for row in rows:
            prior = unique.get(row["strike"])
            if prior is None or row["ask_coin"]-row["bid_coin"] < prior["ask_coin"]-prior["bid_coin"]:
                unique[row["strike"]] = row
        rows = sorted(unique.values(), key=lambda r:r["strike"])
        if len(rows) < 6:
            reject("insufficient_expiry_quotes"); continue
        cap = max_quotes if model == "sabr" else max(6, max_quotes//3)
        if len(rows) > cap:
            rows = [rows[round(i*(len(rows)-1)/(cap-1))] for i in range(cap)]
        common_t = median(r["maturity"] for r in rows)
        quotes = []
        for i, row in enumerate(rows):
            x = row["index_price_usd"]
            quotes.append({"id":row["instrument_name"], "forward":f, "strike":row["strike"],
                           "maturity":common_t, "discount_factor":x/f, "option":row["option"],
                           "bid":row["bid_coin"]*x, "ask":row["ask_coin"]*x,
                           "holdout":i % holdout_every == holdout_every-1})
        selected.append((expiration, quotes, max(abs(r["forward"]/f-1) for r in rows)))
    if model == "heston" and len(selected) > 3:
        targets = (30,90,180)
        indices = sorted({min(range(len(selected)), key=lambda i:abs(selected[i][1][0]["maturity"]*365-target)) for target in targets})
        selected = [selected[i] for i in indices]
    collections = [[item] for item in selected] if model == "sabr" else ([selected] if selected else [])
    jobs = []
    for collection in collections:
        quotes = [q for _, rows, _ in collection for q in rows]
        if sum(not q["holdout"] for q in quotes) <= (3 if model == "sabr" else 5):
            continue
        jobs.append({"method":model+"_calibrate", "expiries":[e for e,_,_ in collection],
                     "params":{"quotes":quotes, "multi_starts":3, "max_iterations":100, "max_spread_rmse":2},
                     "quality":{"input_records":len(snapshot.get("records",[])), "selected_quotes":len(quotes),
                                "rejected":rejected, "max_forward_relative_normalization":max(v for _,_,v in collection),
                                "target":"supplied bid/ask midpoint; holdout quotes excluded from optimizer",
                                "units":"USD equivalents using observed index; implied-rate discount index/forward"}})
    return jobs
