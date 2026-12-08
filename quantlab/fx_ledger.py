"""Frozen, retrospective FX attribution across committed cash/share ledgers.

The host verifies paper/source identities and selects exact observed daily rates.
All cross rates, accounting transitions and P&L decomposition execute in C++.
"""
from __future__ import annotations

from bisect import bisect_right
from datetime import datetime, timedelta, timezone
import hashlib
from pathlib import Path

from . import fx, native, paper, store as store_module
from .store import digest, utcnow

METHOD = "fx_ledger_attribution"
KIND = "fx_ledger_attribution"
MAX_ACCOUNTS = 20
MAX_STAGES = 500
MAX_EVENTS = 20000
_SOURCE_HASH = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
_DEPENDENCIES = {
    "fx_ledger.py": _SOURCE_HASH,
    "fx.py": fx._SOURCE_HASH,
    "paper.py": paper._SOURCE_HASH,
    "native.py": hashlib.sha256(Path(native.__file__).read_bytes()).hexdigest(),
    "store.py": hashlib.sha256(Path(store_module.__file__).read_bytes()).hexdigest(),
}
_CONTROLS = {"reporting_currency", "as_of", "max_age_days", "max_account_age_days",
             "max_fx_lag_days", "latest_saved", "dataset_ids", "start_receipt_ids", "end_receipt_ids"}
_WARNINGS = [
    *fx._WARNINGS,
    "Retrospective daily-observation attribution: source availability is checked at the reporting knowledge cutoff, not at each historical paper event.",
    "Each checkpoint uses its latest common observed FX date on or before its UTC valuation day, with an explicit bounded previous-observation carry; no missing daily rate is invented.",
    "External cash flows are converted at the owning checkpoint rate and excluded from P&L. This reporting bridge does not calculate a reporting-currency time-weighted return or execute FX trades.",
]


def _archive(store):
    result = []
    for name, expected in _DEPENDENCIES.items():
        _, actual = store.archive_engine(Path(__file__).parent / name)
        if actual != expected:
            raise RuntimeError("FX ledger dependency changed after startup; restart before preparing attribution")
        result.append({"module": name, "sha256": actual})
    return result


def _valid_receipt(manager, identifier, *, as_of, max_age, warnings, cache):
    if identifier in cache:
        return cache[identifier]
    receipt = manager.receipt(identifier)
    if receipt["kind"] == "rebalance_preview" or receipt.get("unchanged"):
        raise ValueError("Ledger attribution requires committed valuation receipts, not previews or no-op requests")
    stamp = fx._instant(receipt["as_of"], "paper valuation")
    if stamp > as_of or fx._instant(receipt["created_at"], "paper receipt creation") > as_of:
        raise ValueError("Paper valuation or receipt was unavailable at the reporting cutoff")
    if (as_of-stamp).total_seconds() > max_age*86400:
        raise ValueError("Paper valuation is stale under max_account_age_days")
    if receipt["account"].get("base_currency") not in fx.CURRENCIES:
        raise ValueError("Paper account has an unsupported base currency")
    for position in receipt["state"]["positions"]:
        quote = receipt.get("quotes", {}).get(position["symbol"])
        if quote is None:
            raise ValueError("A held paper instrument lacks its frozen source quote")
        observed = fx._observed(quote["event_time"], "paper mark observation")
        available = fx._instant(quote["available_at"], "paper mark availability")
        if observed > as_of or available > as_of:
            raise ValueError("Paper mark is unavailable at the reporting cutoff")
        if (as_of-observed).total_seconds() > max_age*86400:
            raise ValueError("A held paper quote is stale under max_account_age_days")
        if quote.get("manual"):
            warnings.append("Account " + receipt["account_id"] + " includes explicitly declared manual paper marks.")
    if not manager.replay(receipt_id=identifier)["matches"]:
        raise RuntimeError("Frozen paper checkpoint failed exact native replay")
    cache[identifier] = receipt
    return receipt


def _history_identity(manager, receipt):
    """Verify a retained valuation-cache row against its immutable source receipt."""
    with manager.store.connect() as db:
        stored = db.execute("SELECT * FROM paper_valuations WHERE account_id=? AND revision=?",
                            (receipt["account_id"], receipt["revision"])).fetchone()
    if stored is None:
        raise RuntimeError("Paper checkpoint valuation history is incomplete")
    entry = dict(stored)
    summary = manager._summary(receipt)
    sha = digest(summary)
    expected = manager._history_hash(summary, sha, receipt["receipt_hash"], entry["previous_hash"])
    import json
    if (entry["receipt_id"] != receipt["id"] or entry["summary_hash"] != sha
            or digest(json.loads(entry["summary"])) != sha or entry["receipt_hash"] != receipt["receipt_hash"]
            or entry["history_hash"] != expected):
        raise RuntimeError("Paper checkpoint valuation-history integrity failure")
    if "history_summary_hash" in receipt and (receipt["history_summary_hash"] != sha
            or receipt["previous_history_hash"] != entry["previous_hash"]):
        raise RuntimeError("Paper checkpoint disagrees with its sealed valuation history")
    return {"receipt_id": receipt["id"], "revision": receipt["revision"],
            "history_hash": expected, "previous_hash": entry["previous_hash"], "summary_hash": sha}


def _path(manager, first, last, *, load):
    if first["account_id"] != last["account_id"] or first["account"]["base_currency"] != last["account"]["base_currency"]:
        raise ValueError("Ledger attribution endpoints must identify the same account and currency")
    if first["revision"] > last["revision"] or fx._instant(first["as_of"]) > fx._instant(last["as_of"]):
        raise ValueError("Ledger attribution endpoints must be chronological")
    if last["revision"]-first["revision"] > MAX_STAGES:
        raise ValueError("Ledger attribution supports at most 500 committed stages in total")
    reverse = [last]
    while reverse[-1]["id"] != first["id"]:
        item = reverse[-1]
        previous = item.get("previous_receipt_id")
        if not previous or item["revision"] <= first["revision"]:
            raise RuntimeError("Paper checkpoint path is incomplete or does not reach the selected start")
        prior = load(previous)
        if (prior["account_id"] != first["account_id"] or prior["revision"] != item["revision"]-1
                or fx._instant(prior["as_of"]) > fx._instant(item["as_of"])):
            raise RuntimeError("Paper checkpoint revisions or chronology are incomplete")
        reverse.append(prior)
    checkpoints = list(reversed(reverse))
    events, head = manager._events(first["account_id"], through=last["revision"])
    if head != last["head_hash"] or len(events) != last["event_count"]:
        raise RuntimeError("Ending paper checkpoint disagrees with its event chain")
    if len(events) > MAX_EVENTS:
        raise ValueError("Ledger attribution supports at most 20000 original paper events in total")
    prior_history = None
    result = []
    for receipt in checkpoints:
        n = receipt["event_count"]
        expected_head = events[n-1]["event_hash"] if n else ""
        if (receipt["params"]["events"] != [event["native"] for event in events[:n]]
                or receipt["head_hash"] != expected_head
                or receipt["params"]["base_currency"] != first["account"]["base_currency"]
                or receipt["params"]["initial_cash"] != first["params"]["initial_cash"]):
            raise RuntimeError("Paper checkpoint does not retain its exact native event prefix")
        history = _history_identity(manager, receipt)
        if prior_history is not None and history["previous_hash"] != prior_history:
            raise RuntimeError("Paper checkpoint valuation history has a missing or changed revision")
        prior_history = history["history_hash"]
        result.append((receipt, history))
    return result


def _pool(service, selection, currencies, as_of):
    needed = set(currencies)-{"CAD"}
    latest = selection.get("latest_saved") is True
    if latest and "dataset_ids" in selection:
        raise ValueError("Select exact FX dataset IDs or latest_saved=true, not both")
    if latest:
        metadata = [item for item in service.store.datasets() if item["source_id"] == fx.SOURCE_ID]
        if len(metadata) > 1000:
            raise ValueError("Automatic FX selection exceeds 1000 snapshots; select exact dataset IDs")
        identifiers = sorted(item["id"] for item in metadata if fx._instant(item["fetched_at"]) <= as_of
                             and fx._series(item) in {fx.SERIES[currency] for currency in needed})
    elif "dataset_ids" in selection:
        identifiers = fx._ids(selection["dataset_ids"], "dataset_ids", 1000)
    elif needed:
        raise ValueError("Ledger attribution requires dataset_ids or latest_saved=true")
    else:
        identifiers = []
    by_currency = {currency: {} for currency in needed}
    for identifier in sorted(identifiers):
        rows = fx.observations(service.store, identifier)
        if fx._instant(rows[0]["fetched_at"]) > as_of:
            raise ValueError("FX snapshot was received after the reporting cutoff")
        for row in rows:
            currency = row["currency"]
            if currency not in needed or fx._instant(row["available_at"]) > as_of or fx._observed(row["date"], "FX date") > as_of:
                continue
            stamp = (fx._instant(row["available_at"]), fx._instant(row["fetched_at"]))
            old = by_currency[currency].get(row["date"])
            if old is None or stamp > old["stamp"]:
                by_currency[currency][row["date"]] = {"stamp": stamp, "row": row, "conflict": False}
            elif stamp == old["stamp"]:
                old["conflict"] |= row["value"] != old["row"]["value"]
                if digest(row) < digest(old["row"]):
                    old["row"] = row
    common = sorted(set.intersection(*(set(rows) for rows in by_currency.values()))) if needed else []
    if needed and not common:
        raise ValueError("No common observed FX date for all ledger and reporting currencies")
    return by_currency, common


def _checkpoint_fx(pool, receipt, *, as_of, max_age, max_lag):
    by_currency, common = pool
    checkpoint = fx._instant(receipt["as_of"])
    day = checkpoint.date().isoformat()
    index = bisect_right(common, day)-1
    if by_currency and index < 0:
        raise ValueError("No observed FX date on or before a paper checkpoint")
    chosen = common[index] if by_currency else day
    lag = (checkpoint.date()-fx._day(chosen)).days
    if lag > max_lag:
        raise ValueError("FX observation exceeds max_fx_lag_days at a paper checkpoint")
    if (as_of-fx._observed(chosen, "selected FX date")).total_seconds() > max_age*86400:
        raise ValueError("Selected FX date is stale under max_age_days")
    selected = []
    rates = {"CAD": 1}
    sources = {}
    retrospective = False
    for currency in sorted(by_currency):
        candidate = by_currency[currency][chosen]
        if candidate["conflict"]:
            raise ValueError("Conflicting same-time FX snapshots at a selected ledger checkpoint")
        row = candidate["row"]
        selected.append({key: value for key, value in row.items() if key != "source"})
        rates[currency] = row["value"]
        sources[row["source"]["id"]] = row["source"]
        retrospective |= max(fx._instant(row["available_at"]), fx._instant(row["fetched_at"])) > checkpoint
    return rates, {"receipt_id": receipt["id"], "account_id": receipt["account_id"],
        "as_of": receipt["as_of"], "date": chosen, "lag_days": lag,
        "quote_currency": "CAD", "rates_cad_per_unit": rates, "selected_rows": selected,
        "sources": [sources[key] for key in sorted(sources)], "retrospective_availability": retrospective,
        "alignment": "latest common observed date on or before checkpoint UTC day; bounded previous-observation carry", 
        "availability_policy": "retained source availability at the single reporting knowledge cutoff"}


def prepare(service, selection, params):
    if not isinstance(params, dict) or params:
        raise ValueError("Bound FX ledger attribution prepares all native parameters; params must be empty")
    if not isinstance(selection, dict) or set(selection)-_CONTROLS:
        raise ValueError("Unknown FX ledger attribution selection controls")
    if "latest_saved" in selection and type(selection["latest_saved"]) is not bool:
        raise ValueError("latest_saved must be boolean")
    as_of = fx._instant(selection.get("as_of") or utcnow())
    if as_of > datetime.now(timezone.utc)+timedelta(seconds=60):
        raise ValueError("FX reporting cutoff cannot be in the future")
    reporting = selection.get("reporting_currency", "CAD")
    if reporting not in fx.CURRENCIES:
        raise ValueError("Choose one of the eight supported reporting currencies")
    max_age = fx._age(selection.get("max_age_days", 3660), "max_age_days")
    max_account_age = fx._age(selection.get("max_account_age_days", 7), "max_account_age_days")
    max_lag = fx._age(selection.get("max_fx_lag_days", 7), "max_fx_lag_days")
    starts = fx._ids(selection.get("start_receipt_ids"), "start_receipt_ids", MAX_ACCOUNTS)
    ends = fx._ids(selection.get("end_receipt_ids"), "end_receipt_ids", MAX_ACCOUNTS)
    if len(starts) != len(ends):
        raise ValueError("Select one starting and ending receipt for every account")
    manager = paper.Paper(service.store)
    warnings = list(_WARNINGS)
    cache = {}
    def load(identifier):
        return _valid_receipt(manager, identifier, as_of=as_of, max_age=max_account_age, warnings=warnings, cache=cache)
    first = [load(identifier) for identifier in starts]
    last = [load(identifier) for identifier in ends]
    first_map = {item["account_id"]: item for item in first}
    last_map = {item["account_id"]: item for item in last}
    if len(first_map) != len(first) or len(last_map) != len(last) or set(first_map) != set(last_map):
        raise ValueError("Select exactly one chronological endpoint pair for each identical account set")
    paths = [_path(manager, first_map[key], last_map[key], load=load) for key in sorted(first_map)]
    if sum(len(path)-1 for path in paths) > MAX_STAGES:
        raise ValueError("Ledger attribution supports at most 500 committed stages in total")
    if sum(path[-1][0]["event_count"]+len(path) for path in paths) > MAX_EVENTS:
        raise ValueError("Ledger attribution supports at most 20000 shadow paper events including checkpoint boundary marks")
    currencies = {reporting, *(item["account"]["base_currency"] for item in first)}
    pool = _pool(service, selection, currencies, as_of)
    accounts = []
    bindings = []
    fx_checkpoints = []
    for path in paths:
        start = path[0][0]
        rate, provenance = _checkpoint_fx(pool, start, as_of=as_of, max_age=max_age, max_lag=max_lag)
        fx_checkpoints.append(provenance)
        account = {"id": start["account_id"], "currency": start["account"]["base_currency"],
                   "start": {key: start["params"][key] for key in ("initial_cash", "events", "marks")},
                   "start_fx": rate, "stages": []}
        previous = start
        for receipt, history in path[1:]:
            rate, provenance = _checkpoint_fx(pool, receipt, as_of=as_of, max_age=max_age, max_lag=max_lag)
            fx_checkpoints.append(provenance)
            account["stages"].append({"id": receipt["id"], "events": receipt["params"]["events"][previous["event_count"]:],
                                      "marks": receipt["params"]["marks"], "fx_rates": rate})
            previous = receipt
        accounts.append(account)
        bindings.append({"account_id": start["account_id"], "currency": start["account"]["base_currency"],
                         "checkpoints": [{"paper": fx._account_identity(receipt), "history": history} for receipt, history in path]})
    prepared = {"reporting_currency": reporting, "quote_currency": "CAD", "accounts": accounts}
    binding = {"kind": KIND, "method": METHOD, "reporting_currency": reporting, "as_of": as_of.isoformat(),
               "selection": {**selection, "as_of": as_of.isoformat()}, "accounts": bindings,
               "fx_checkpoints": fx_checkpoints, "dependencies": _archive(service.store),
               "native_params_hash": digest(prepared), "sampling_policy": "retrospective latest-common-observation checkpoint sampling",
               "max_fx_lag_days": max_lag, "max_age_days": max_age, "max_account_age_days": max_account_age}
    return prepared, binding, digest(binding), list(dict.fromkeys(warnings))


def verify_binding(store, binding):
    if binding.get("kind") != KIND or binding.get("method") != METHOD:
        raise ValueError("Invalid FX ledger attribution binding")
    dependencies = binding["dependencies"]
    if len(dependencies) != len(_DEPENDENCIES) or {item["module"] for item in dependencies} != set(_DEPENDENCIES):
        raise RuntimeError("Incomplete archived FX ledger dependencies")
    for item in dependencies:
        path = store.home/"engines"/(item["sha256"]+".py")
        if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != item["sha256"]:
            raise RuntimeError("Archived FX ledger dependency integrity failure")
    as_of = fx._instant(binding["as_of"])
    max_age = fx._age(binding["max_age_days"], "max_age_days")
    max_account_age = fx._age(binding["max_account_age_days"], "max_account_age_days")
    max_lag = fx._age(binding["max_fx_lag_days"], "max_fx_lag_days")
    if not isinstance(binding["accounts"], list) or not 1 <= len(binding["accounts"]) <= MAX_ACCOUNTS:
        raise RuntimeError("Frozen FX ledger account coverage is invalid")
    manager = paper.Paper(store)
    cache = {}
    def load(identifier):
        return _valid_receipt(manager, identifier, as_of=as_of, max_age=max_account_age, warnings=[], cache=cache)
    expected_ids = set()
    seen_accounts = set()
    frozen_paths = []
    for account in binding["accounts"]:
        checkpoints = account["checkpoints"]
        if not checkpoints:
            raise RuntimeError("Frozen FX ledger account has no checkpoints")
        first = load(checkpoints[0]["paper"]["receipt_id"])
        last = load(checkpoints[-1]["paper"]["receipt_id"])
        path = _path(manager, first, last, load=load)
        actual = [{"paper": fx._account_identity(receipt), "history": history} for receipt, history in path]
        if account["account_id"] != first["account_id"] or account["currency"] != first["account"]["base_currency"] or actual != checkpoints:
            raise RuntimeError("Frozen FX ledger checkpoint identity changed")
        if account["account_id"] in seen_accounts:
            raise RuntimeError("Duplicate frozen FX ledger account")
        seen_accounts.add(account["account_id"])
        frozen_paths.append(path)
        expected_ids.update(item["paper"]["receipt_id"] for item in checkpoints)
    if len(binding["fx_checkpoints"]) != len(expected_ids) or {item["receipt_id"] for item in binding["fx_checkpoints"]} != expected_ids:
        raise RuntimeError("Frozen FX checkpoint source coverage is incomplete")
    parsed = {}
    checkpoint_rates = {}
    for item in binding["fx_checkpoints"]:
        receipt = load(item["receipt_id"])
        checkpoint = fx._instant(receipt["as_of"])
        chosen = fx._day(item["date"])
        if item["account_id"] != receipt["account_id"] or item["as_of"] != receipt["as_of"] or chosen > checkpoint.date() or item["lag_days"] != (checkpoint.date()-chosen).days or item["lag_days"] > max_lag:
            raise RuntimeError("Frozen FX checkpoint time identity changed")
        if (as_of-fx._observed(item["date"], "FX observation")).total_seconds() > max_age*86400:
            raise RuntimeError("Frozen FX checkpoint violates its original age bound")
        sources = {}
        for expected in item["sources"]:
            if expected["id"] not in parsed:
                rows = fx.observations(store, expected["id"])
                parsed[expected["id"]] = (rows[0]["source"], {row["row_hash"]: row for row in rows})
            identity, rows = parsed[expected["id"]]
            if identity != expected:
                raise RuntimeError("Frozen FX ledger source identity changed")
            sources[expected["id"]] = rows
        rates = {"CAD": 1}
        retrospective = False
        for selected in item["selected_rows"]:
            original = sources.get(selected["dataset_id"], {}).get(selected["row_hash"])
            if original is None or {key: value for key, value in original.items() if key != "source"} != selected or selected["date"] != item["date"]:
                raise RuntimeError("Frozen selected FX ledger observation changed")
            if fx._instant(selected["available_at"]) > as_of or fx._instant(selected["fetched_at"]) > as_of:
                raise RuntimeError("Frozen FX observation was unavailable at its original report cutoff")
            retrospective |= max(fx._instant(selected["available_at"]), fx._instant(selected["fetched_at"])) > checkpoint
            if selected["currency"] in rates:
                raise RuntimeError("Duplicate frozen FX ledger currency")
            rates[selected["currency"]] = selected["value"]
        if rates != item["rates_cad_per_unit"]:
            raise RuntimeError("Frozen FX ledger rate map differs from its selected source rows")
        if item["retrospective_availability"] is not retrospective:
            raise RuntimeError("Frozen FX retrospective-availability identity changed")
        checkpoint_rates[receipt["id"]] = rates
    if sum(len(path)-1 for path in frozen_paths) > MAX_STAGES or sum(path[-1][0]["event_count"]+len(path) for path in frozen_paths) > MAX_EVENTS:
        raise RuntimeError("Frozen FX ledger exceeds its original stage/event bounds")
    prepared = {"reporting_currency": binding["reporting_currency"], "quote_currency": "CAD", "accounts": []}
    for path in frozen_paths:
        first = path[0][0]
        account = {"id": first["account_id"], "currency": first["account"]["base_currency"],
                   "start": {key: first["params"][key] for key in ("initial_cash", "events", "marks")},
                   "start_fx": checkpoint_rates[first["id"]], "stages": []}
        previous = first
        for receipt, history in path[1:]:
            account["stages"].append({"id": receipt["id"], "events": receipt["params"]["events"][previous["event_count"]:],
                                      "marks": receipt["params"]["marks"], "fx_rates": checkpoint_rates[receipt["id"]]})
            previous = receipt
        prepared["accounts"].append(account)
    if digest(prepared) != binding["native_params_hash"]:
        raise RuntimeError("Frozen FX ledger native parameters differ from their verified paper/source inputs")
    return True
