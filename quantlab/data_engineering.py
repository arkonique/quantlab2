"""Explicit event/publication/receipt-time transformations; no market calendars inferred.

Numerical portfolio research remains in C++. This module prepares and diagnoses
records without filling missing prices or inventing historical publication times.
"""
from __future__ import annotations

from bisect import bisect_left
from collections import defaultdict
from datetime import datetime, timezone
import math
import re


def _rows(records):
    if not isinstance(records, list) or any(not isinstance(row, dict) for row in records):
        raise ValueError("records must be a list of objects")
    return records


def _timestamp(value, *, allow_date=False):
    if not isinstance(value, str) or not value:
        raise ValueError("A nonempty ISO timestamp is required")
    precision = "timestamp"
    if allow_date:
        period = None
        if re.fullmatch(r"\d{4}", value):
            period, precision = (int(value), 1, 1), "year"
        else:
            month = re.fullmatch(r"(\d{4})-(?:M)?(\d{2})", value)
            quarter = re.fullmatch(r"(\d{4})-?Q([1-4])", value)
            if month:
                period, precision = (int(month[1]), int(month[2]), 1), "month"
            elif quarter:
                period, precision = (int(quarter[1]), (int(quarter[2])-1)*3+1, 1), "quarter"
        if period:
            try:
                return datetime(*period, tzinfo=timezone.utc), precision
            except ValueError:
                raise ValueError("Invalid economic period label: " + value) from None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise ValueError("Invalid ISO timestamp: " + value) from None
    if parsed.tzinfo is None:
        if not allow_date or len(value) != 10:
            raise ValueError("Publication/receipt and intraday timestamps require a timezone")
        parsed = parsed.replace(tzinfo=timezone.utc)
        precision = "date"
    return parsed.astimezone(timezone.utc), precision


def _iso(instant):
    return instant.isoformat().replace("+00:00", "Z")


def _entity(row):
    for field in ("symbol", "series", "entity_id"):
        if row.get(field) is not None and str(row[field]):
            return str(row[field])
    return "__unassigned__"


def _number(value, label, *, nonnegative=False):
    if isinstance(value, bool) or not isinstance(value, (float, int)) or not math.isfinite(value):
        raise ValueError(label + " must be finite numeric data")
    if nonnegative and value < 0:
        raise ValueError(label + " must be nonnegative")
    return float(value)


def _normalized(row):
    result = dict(row)
    event, precision = _timestamp(row.get("event_time"), allow_date=True)
    result["event_time"] = _iso(event)
    result["event_time_precision"] = row.get("event_time_precision", precision)
    if precision != "timestamp":
        result["event_time_label"] = row.get("event_time_label", row["event_time"])
    for field in ("available_at", "retrieved_at"):
        value = row.get(field)
        result[field] = _iso(_timestamp(value)[0]) if value else None
    return result


def inspect_records(records):
    """Return diagnostics without modifying observations or inferring freshness."""
    _rows(records)
    counters = {key: 0 for key in (
        "missing_event_time", "invalid_event_time", "date_only_event_count", "period_label_count",
        "missing_available_at", "invalid_available_at", "missing_retrieved_at",
        "invalid_retrieved_at", "invalid_close", "nonpositive_close",
        "out_of_order_events", "duplicate_observations", "revision_groups")}
    coverage = defaultdict(list)
    keys = defaultdict(list)
    previous = {}
    timing_complete = 0
    for row in records:
        entity = _entity(row)
        event_valid = available_valid = False
        if not row.get("event_time"):
            counters["missing_event_time"] += 1
        else:
            try:
                event, precision = _timestamp(row["event_time"], allow_date=True)
                event_valid = True
                coverage[entity].append(event)
                keys[(entity, event)].append(row)
                counters["date_only_event_count"] += precision == "date" or row.get("event_time_precision") == "date"
                counters["period_label_count"] += precision in {"year", "month", "quarter"} or row.get("event_time_precision") in {"year", "month", "quarter"}
                counters["out_of_order_events"] += entity in previous and event < previous[entity]
                previous[entity] = event
            except (ValueError, TypeError):
                counters["invalid_event_time"] += 1
        for field in ("available_at", "retrieved_at"):
            key = "available_at" if field == "available_at" else "retrieved_at"
            if not row.get(field):
                counters["missing_" + key] += 1
            else:
                try:
                    _timestamp(row[field])
                    if field == "available_at":
                        available_valid = True
                except (ValueError, TypeError):
                    counters["invalid_" + key] += 1
        if "close" in row:
            try:
                counters["nonpositive_close"] += _number(row["close"], "close") <= 0
            except ValueError:
                counters["invalid_close"] += 1
        timing_complete += event_valid and available_valid
    for rows in keys.values():
        counters["duplicate_observations"] += max(len(rows)-1, 0)
        if len(rows) > 1 and len({row.get("available_at") for row in rows}) > 1:
            counters["revision_groups"] += 1
    details = {entity: {"records": len(events), "unique_events": len(set(events)),
                        "event_start": _iso(min(events)), "event_end": _iso(max(events))}
               for entity, events in sorted(coverage.items())}
    return {"record_count": len(records), "entities": sorted({_entity(r) for r in records}),
            "coverage": details, **counters,
            "point_in_time_eligible_count": timing_complete,
            "limitations": ["Coverage describes supplied records, not a complete instrument universe or exchange calendar.",
                            "A date-only event is a UTC day label; its exchange close and publication time are unknown.",
                            "Freshness cannot be classified without a source-specific expected cadence and release calendar."]}


def asof_records(records, as_of, knowledge_cutoff=None):
    """Latest eligible source revision per entity/event, with optional system cutoff.

    as_of gates verified economic publication. knowledge_cutoff independently gates
    system receipt; it is never silently substituted for economic publication.
    Unknown publication times are excluded. Ambiguous tied revisions fail closed.
    """
    _rows(records)
    cutoff = _timestamp(as_of)[0]
    knowledge = _timestamp(knowledge_cutoff)[0] if knowledge_cutoff else None
    chosen = {}
    for row in records:
        if not row.get("available_at"):
            continue
        normalized = _normalized(row)
        event = _timestamp(normalized["event_time"])[0]
        available = _timestamp(normalized["available_at"])[0]
        if available > cutoff or event > cutoff:
            continue
        if knowledge:
            if not normalized.get("retrieved_at") or _timestamp(normalized["retrieved_at"])[0] > knowledge:
                continue
        key = (_entity(row), event)
        if key in chosen:
            old_available, old = chosen[key]
            if available == old_available:
                # Repeated downloads may differ only in receipt time.
                semantic = lambda r: {k: v for k, v in r.items() if k != "retrieved_at"}
                if semantic(old) != semantic(normalized):
                    raise ValueError("Conflicting revisions have the same entity, event and publication timestamp")
                continue
            if available < old_available:
                continue
        chosen[key] = (available, normalized)
    return [chosen[key][1] for key in sorted(chosen, key=lambda k: (k[1], k[0]))]


def _align_panel(records, symbols=None, as_of=None, *, field="close", price_mode=True):
    _rows(records)
    selected = asof_records(records, as_of) if as_of else [_normalized(row) for row in records]
    if symbols is None:
        symbols = sorted({_entity(row) for row in selected})
    if not isinstance(symbols, list) or not symbols or any(not isinstance(s, str) or not s for s in symbols) or len(set(symbols)) != len(symbols):
        raise ValueError("symbols must be a nonempty unique list")
    panels = {symbol: {} for symbol in symbols}
    date_labels = 0
    period_labels = 0
    for row in selected:
        symbol = _entity(row)
        if symbol not in panels:
            continue
        event = _timestamp(row["event_time"])[0]
        if event in panels[symbol]:
            raise ValueError("Unresolved duplicate/revision price for " + symbol + "; provide an as_of cutoff or resolve revisions")
        close = _number(row.get(field), field, nonnegative=price_mode)
        if price_mode and close == 0 and row.get("delisted") is not True:
            raise ValueError("Zero close requires explicit delisted=true; missing data are never interpreted as total loss")
        panels[symbol][event] = (close, row)
        date_labels += row.get("event_time_precision") == "date"
        period_labels += row.get("event_time_precision") in {"year", "month", "quarter"}
    if any(not panel for panel in panels.values()):
        raise ValueError("Every requested symbol needs eligible observations")
    common = set.intersection(*(set(panel) for panel in panels.values()))
    if not common:
        raise ValueError("No exact common event timestamps across symbols")
    times = sorted(common)
    prices, publication_times, availability_indices = [], [], []
    unknown = 0
    early_publications = 0
    for event_index, event in enumerate(times):
        price_row, publication_row, availability_row = [], [], []
        for symbol in symbols:
            close, row = panels[symbol][event]
            price_row.append(close)
            available = row.get("available_at")
            publication_row.append(available)
            if available:
                instant = _timestamp(available)[0]
                index = bisect_left(times, instant)
                if instant < event:
                    early_publications += 1
                availability_row.append(max(index, event_index) if index < len(times) else None)
            else:
                availability_row.append(None)
                unknown += 1
        prices.append(price_row); publication_times.append(publication_row); availability_indices.append(availability_row)
    if price_mode:
        for j, symbol in enumerate(symbols):
            was_delisted = False
            for row in prices:
                if was_delisted and row[j] != 0:
                    raise ValueError("Explicit total-loss delisting cannot later resurrect: " + symbol)
                was_delisted |= row[j] == 0
    dropped = {symbol: len(panel)-len(times) for symbol, panel in panels.items()}
    warnings = ["Exact event-time intersection only; no inferred holidays, forward filling or asynchronous price matching."]
    if any(dropped.values()):
        warnings.append("Non-common observations were dropped: " + str(dropped))
    if unknown:
        warnings.append(f"{unknown} aligned observations lack publication times; they cannot establish historical signal availability.")
    if date_labels:
        warnings.append("Date-only events are UTC day labels, not verified exchange-close timestamps.")
    if period_labels:
        warnings.append("Economic year/month/quarter labels align at UTC period starts, not publication dates, period-end observations or exchange closes; original labels remain in source metadata.")
    if early_publications:
        warnings.append(f"{early_publications} observations claim publication before their event labels; availability indices are conservatively no earlier than their event rows and source timing needs review.")
    if any(index is None for row in availability_indices for index in row):
        warnings.append("Null availability index means publication is unknown or later than the supplied panel; never replace it with the event index.")
    if not price_mode:
        warnings.append("Signed level-series alignment does not interpret values as asset prices, investment returns or delisting states.")
    return {"prices" if price_mode else "values": prices, "timestamps": [_iso(t) for t in times], "symbols": symbols,
            "publication_times": publication_times, "available_indices": availability_indices,
            "dropped_noncommon": dropped, "warnings": warnings}


def align_prices(records, symbols=None, as_of=None):
    """Exact common-time price panel; no forward fill, interpolation or calendar guess."""
    return _align_panel(records, symbols, as_of, field="close", price_mode=True)


def align_series(records, field="value", symbols=None, as_of=None):
    """Align finite signed economic levels without treating them as asset returns."""
    if not isinstance(field, str) or not field:
        raise ValueError("field must be a nonempty source field name")
    return _align_panel(records, symbols, as_of, field=field, price_mode=False)


def asof_join(observations, features, entity_key="symbol"):
    """Attach newest economically dated feature whose revision was public by each observation.

    Feature names come from feature/feature_name/series, falling back to 'value'.
    Unknown publication times never join. A future event feature cannot join even
    if pre-announced; that separate forecast-event use case requires an explicit model.
    """
    _rows(observations); _rows(features)
    if not isinstance(entity_key, str) or not entity_key:
        raise ValueError("entity_key must be a nonempty field name")
    prepared = defaultdict(list)
    for row in features:
        if not row.get("available_at"):
            continue
        item = _normalized(row)
        entity = str(row.get(entity_key, "__unassigned__"))
        name = str(row.get("feature", row.get("feature_name", row.get("series", "value"))))
        event = _timestamp(item["event_time"])[0]
        publication = _timestamp(item["available_at"])[0]
        prepared[entity].append((max(event, publication), name, event, publication, item))
    observation_groups = defaultdict(list)
    joined = [None] * len(observations)
    for index, row in enumerate(observations):
        normalized = _normalized(row)
        event = _timestamp(normalized["event_time"])[0]
        entity = str(row.get(entity_key, "__unassigned__"))
        observation_groups[entity].append((event, index, normalized))
    # Sweep each entity's publication/event eligibility timeline once rather than
    # repeatedly scanning all feature history for every observation.
    for entity, group in observation_groups.items():
        timeline = sorted(prepared.get(entity, []), key=lambda row: (row[0], row[1], row[2], row[3]))
        cursor = 0
        selected = {}
        for event, index, observation in sorted(group, key=lambda row: (row[0], row[1])):
            while cursor < len(timeline) and timeline[cursor][0] <= event:
                _, name, period, publication, item = timeline[cursor]
                cursor += 1
                candidate_key = (period, publication)
                if name in selected:
                    old_period, old_publication, old = selected[name]
                    if candidate_key == (old_period, old_publication):
                        semantic = lambda r: {k: v for k, v in r.items() if k != "retrieved_at"}
                        if semantic(old) != semantic(item):
                            raise ValueError("Ambiguous feature revisions at the same publication time")
                        continue
                    if candidate_key < (old_period, old_publication):
                        continue
                selected[name] = (period, publication, item)
            observation["features"] = {name: dict(item) for name, (_, _, item) in selected.items()}
            joined[index] = observation
    return joined


def corporate_action_adjust(records, actions, as_of=None, *, price_basis=None):
    """Build forward total-return wealth from explicit raw closes/splits/dividends.

    Dividend cash is per post-split share and reinvested at the event close. Split
    ratio is new shares per old share. Action times must exactly match price bars.
    This is forward wealth, not backward restated adjusted prices.
    """
    _rows(records); _rows(actions)
    if price_basis is None and records and all(row.get("price_basis") == "raw" for row in records):
        price_basis = "raw"
    if price_basis != "raw":
        raise ValueError("Explicit price_basis='raw' is required to avoid double adjustment")
    for row in records:
        if row.get("adjusted") is True or row.get("price_basis") in {"adjusted", "total_return"} or row.get("output_basis") == "forward_total_return_wealth":
            raise ValueError("Already adjusted or total-return input cannot be adjusted again")
    selected = asof_records(records, as_of) if as_of else [_normalized(row) for row in records]
    cutoff = _timestamp(as_of)[0] if as_of else None
    by_symbol = defaultdict(dict)
    for row in selected:
        event = _timestamp(row["event_time"])[0]
        symbol = _entity(row)
        if event in by_symbol[symbol]:
            raise ValueError("Resolve price revisions before corporate-action adjustment")
        price = _number(row.get("close"), "raw close")
        if price <= 0:
            raise ValueError("Corporate-action wealth currently requires strictly positive raw closes")
        by_symbol[symbol][event] = row
    action_map = defaultdict(dict)
    unknown_publications = 0
    for action in actions:
        event, _ = _timestamp(action.get("event_time"), allow_date=True)
        symbol = _entity(action)
        if cutoff and event > cutoff:
            continue
        available = action.get("available_at")
        if cutoff and not available:
            raise ValueError("Action publication time is unknown; historical adjustment would be ambiguous")
        publication = _timestamp(available)[0] if available else None
        if publication and cutoff and publication > cutoff:
            continue
        if not available:
            unknown_publications += 1
        kind = action.get("type")
        if kind not in {"split", "dividend"}:
            raise ValueError("Corporate action type must be split or dividend")
        key = (event, kind)
        if key in action_map[symbol]:
            raise ValueError("Multiple same-type actions at one event require explicit consolidation")
        if symbol not in by_symbol or event not in by_symbol[symbol]:
            raise ValueError("Action must match an eligible symbol and exact price timestamp")
        value = _number(action.get("ratio") if kind == "split" else action.get("cash"), kind)
        if (kind == "split" and value <= 0) or (kind == "dividend" and value < 0):
            raise ValueError("Split ratios must be positive and dividend cash nonnegative")
        action_map[symbol][key] = (value, publication)
    output = []
    for symbol, panel in sorted(by_symbol.items()):
        wealth, previous = 100., None
        previous_publication = wealth_publication = None
        for event, row in sorted(panel.items()):
            split, split_publication = action_map[symbol].get((event, "split"), (1., None))
            dividend, dividend_publication = action_map[symbol].get((event, "dividend"), (0., None))
            if previous is None and (split != 1 or dividend):
                raise ValueError("Action on the first price bar needs a preceding raw close")
            price = float(row["close"])
            total_return = split * (price + dividend) / previous - 1 if previous is not None else 0.
            wealth *= 1 + total_return
            if not math.isfinite(wealth):
                raise ValueError("Total-return wealth overflow")
            raw_publication = _timestamp(row["available_at"])[0] if row.get("available_at") else None
            needed_publications = [raw_publication]
            if previous is not None:
                needed_publications.append(previous_publication)
            if (event, "split") in action_map[symbol]:
                needed_publications.append(split_publication)
            if (event, "dividend") in action_map[symbol]:
                needed_publications.append(dividend_publication)
            return_publication = max(needed_publications) if all(value is not None for value in needed_publications) else None
            if previous is None:
                wealth_publication = return_publication
            elif wealth_publication is not None and return_publication is not None:
                wealth_publication = max(wealth_publication, return_publication)
            else:
                wealth_publication = None
            output.append({**row, "raw_available_at": row.get("available_at"),
                           "available_at": _iso(wealth_publication) if wealth_publication else None,
                           "total_return_available_at": _iso(return_publication) if return_publication else None,
                           "total_return_index_available_at": _iso(wealth_publication) if wealth_publication else None,
                           "total_return": total_return, "total_return_index": wealth,
                           "split_ratio": split, "dividend_cash": dividend,
                           "output_basis": "forward_total_return_wealth"})
            previous = price
            previous_publication = raw_publication
    warnings = ["Actions and prices are user assertions. Dividends are per post-split share and reinvested at the event close; taxes and reinvestment costs are omitted.",
                "Event/action timestamps match exactly; no ex-date calendar or exchange-close inference is performed."]
    if unknown_publications:
        warnings.append(f"{unknown_publications} actions have unknown publication times; this unrestricted wealth series is not historical point-in-time evidence.")
    return {"records": output, "warnings": warnings, "convention": "W_t/W_previous = split_ratio * (raw_close_t + dividend_per_post_split_share) / raw_close_previous"}
