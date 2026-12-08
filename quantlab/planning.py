"""Dated assumption-based portfolio plans and a frozen first paper execution.

Forecast inputs are declared research assumptions. The native optimizer and
native paper engine do all valuation, optimization, costs and share arithmetic.
Only the reviewed first step can be committed; later planned flows and trades
are never posted to an account automatically.
"""
from __future__ import annotations

from copy import deepcopy
from datetime import date, datetime, timedelta, timezone
import hashlib
import re
from pathlib import Path

from . import native, paper, store as store_module
from .store import digest, utcnow

_SOURCE_HASH = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
METHOD = "multi_period_portfolio"
KIND = "multi_period_portfolio_plan"
_DEPENDENCIES = {"planning.py": _SOURCE_HASH, "paper.py": paper._SOURCE_HASH,
                 "native.py": hashlib.sha256(Path(native.__file__).read_bytes()).hexdigest(),
                 "store.py": hashlib.sha256(Path(store_module.__file__).read_bytes()).hexdigest()}
_MARKET = {"quotes", "dataset_ids", "instruments", "latest_saved"}
_NATIVE = {"risk_aversion", "commission_bps", "slippage_bps", "fixed_fee", "allow_fractional", "tolerance", "max_iterations", "rho"}
_SELECTION = {"account_id", "expected_revision", "as_of", "forecast_as_of", "asset_ids", "periods", "terminal_date",
              "max_quote_age_days", "max_execution_delay_seconds"} | _MARKET | _NATIVE
_PERIOD = {"date", "expected_returns", "covariance", "cash_return", "cash_flow", "cash_floor", "lower_bounds", "upper_bounds",
           "turnover_limit", "linear_matrix", "linear_lower", "linear_upper"}


def _instant(value, label="as_of"):
    if not isinstance(value, str) or len(value) > 64:
        raise ValueError(label + " requires an ISO timestamp with timezone")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise ValueError("Invalid " + label) from None
    if parsed.tzinfo is None:
        raise ValueError(label + " requires a timezone")
    return parsed.astimezone(timezone.utc)


def _day(value, label):
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        raise ValueError(label + " requires YYYY-MM-DD")
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise ValueError("Invalid " + label) from None


def _archive(store):
    result = []
    for name, expected in _DEPENDENCIES.items():
        _, sha = store.archive_engine(Path(__file__).parent / name)
        if sha != expected:
            raise RuntimeError("Planning dependency changed after startup; restart before planning")
        result.append({"module": name, "sha256": sha})
    return result


def _baseline_identity(receipt):
    return {"account_id": receipt["account_id"], "receipt_id": receipt["id"], "receipt_hash": receipt["receipt_hash"],
            "revision": receipt["revision"], "head_hash": receipt["head_hash"], "as_of": receipt["as_of"],
            "created_at": receipt["created_at"], "event_count": receipt["event_count"],
            "account_hash": digest(receipt["account"]), "state_hash": digest(receipt["state"])}


def _verify_sources(store, identities):
    seen = {}
    for expected in identities:
        if expected["id"] in seen:
            if seen[expected["id"]] != expected:
                raise RuntimeError("Planning source has conflicting frozen identities")
            continue
        snapshot = store.dataset(expected["id"]); metadata = snapshot["dataset"]
        store.read_blob(expected["raw_hash"]); store.read_blob(expected["records_hash"])
        actual = {key: metadata[key] for key in ("id", "source_id", "raw_hash", "records_hash", "fetched_at")}
        actual.update(provenance_hash=digest(metadata.get("provenance", {})), request_hash=digest(metadata.get("request", {})))
        if actual != expected or digest(snapshot["records"]) != expected["records_hash"]:
            raise RuntimeError("Frozen planning source identity changed")
        seen[expected["id"]] = expected


def _verify_baseline(store, expected):
    """Verify exactly one immutable accounting prefix, without plan recursion."""
    manager = paper.Paper(store); receipt = manager.receipt(expected["receipt_id"])
    if _baseline_identity(receipt) != expected:
        raise RuntimeError("Frozen planning baseline receipt identity changed")
    events, head = manager._events(receipt["account_id"], through=receipt["revision"])
    if head != receipt["head_hash"] or len(events) != receipt["event_count"] or [row["native"] for row in events] != receipt["params"]["events"]:
        raise RuntimeError("Planning baseline disagrees with its immutable paper event chain")
    sources = list(receipt.get("source_bindings", []))
    sources.extend(q["dataset_identity"] for q in receipt.get("quotes", {}).values() if q.get("dataset_identity"))
    _verify_sources(store, sources)
    _, matched = manager._replay_calculation("paper_portfolio", receipt["params"], receipt["engine"], receipt["result"])
    if not matched:
        raise RuntimeError("Frozen planning baseline accounting did not reproduce")
    return receipt, events


def _quote_account(binding):
    account = deepcopy(binding["market_inputs"]["account"])
    account["policy"]["max_quote_age_days"] = binding["max_quote_age_days"]
    return account


def _verify_market(store, binding, as_of):
    manager = paper.Paper(store); market = binding["market_inputs"]; account = _quote_account(binding)
    sources = list(market["source_bindings"])
    sources.extend(q["dataset_identity"] for q in market["quotes"].values() if q.get("dataset_identity"))
    _verify_sources(store, sources)
    for identifier in binding["asset_ids"]:
        quote = market["quotes"].get(identifier)
        if quote is None:
            raise RuntimeError("A planned asset has no frozen raw quote")
        manager._check_quote(quote, account, as_of)
        if quote.get("dataset_identity"):
            source = quote["dataset_identity"]; receipt = _instant(source["fetched_at"], "price snapshot receipt")
            if receipt > _instant(as_of) or manager._quote_time(quote["event_time"], "quote observation") > receipt or _instant(quote["available_at"]) > receipt:
                raise ValueError("Planned source quote was not available by its retained source receipt and cutoff")
            snapshot = store.dataset(source["id"]); identity = account["instruments"][identifier]
            matching = [row for row in snapshot["records"] if paper._row_symbol(row, snapshot["dataset"]) == identity["source_symbol"]
                        and row.get("event_time") == quote["event_time"]
                        and (row.get("available_at") or source["fetched_at"]) == quote["available_at"]
                        and row.get("close", row.get("price", row.get("last_price"))) == quote["price"]]
            if not matching:
                raise RuntimeError("Frozen planning quote does not match its normalized source observation")
        elif quote.get("manual") is not True:
            raise RuntimeError("Unbound planned prices must retain their explicit manual-scenario declaration")


def prepare(service, selection, params):
    if not isinstance(params, dict) or params:
        raise ValueError("Source-bound planning prepares native parameters; params must be empty")
    if not isinstance(selection, dict) or set(selection) - _SELECTION:
        raise ValueError("Unknown portfolio planning selection controls")
    selection = deepcopy(selection); as_of = _instant(selection.get("as_of") or utcnow())
    if as_of > datetime.now(timezone.utc):
        raise ValueError("Planning cutoff cannot be in the future")
    forecast_as_of = _instant(selection.get("forecast_as_of"), "forecast_as_of")
    if forecast_as_of > as_of:
        raise ValueError("Forecast assumptions were declared after the planning cutoff")
    identifier = paper._id(selection.get("account_id"), "planning account ID")
    revision = selection.get("expected_revision")
    if type(revision) is not int or revision < 0:
        raise ValueError("Planning requires an explicit expected_revision")
    manager = paper.Paper(service.store); row = manager._row(identifier); events, baseline = manager._verify_account(row)
    if row["revision"] != revision:
        raise ValueError("Planning account revision conflict; refresh before planning")
    if _instant(baseline["created_at"]) > as_of or _instant(baseline["as_of"]) > as_of:
        raise ValueError("Paper baseline receipt was unavailable at the planning cutoff")
    _verify_baseline(service.store, _baseline_identity(baseline))
    account = deepcopy(baseline["account"])
    if account["policy"]["fixed_fee"] != 0 or account["policy"]["allow_fractional"] is not True:
        raise ValueError("Convex portfolio planning requires a zero-fixed-fee fractional-share paper account")
    if selection.get("fixed_fee", 0) != 0 or type(selection.get("fixed_fee", 0)) not in (int, float) or selection.get("allow_fractional", True) is not True:
        raise ValueError("Convex planning requires fixed_fee=0 and allow_fractional=true")
    assets = selection.get("asset_ids")
    if not isinstance(assets, list) or not 1 <= len(assets) <= 12:
        raise ValueError("asset_ids requires an explicit ordered list of 1 to 12 instruments")
    for asset in assets:
        paper._id(asset, "planned instrument ID")
    if len(set(assets)) != len(assets):
        raise ValueError("Planned asset IDs must be unique")
    held = {position["symbol"] for position in baseline["state"]["positions"]}
    if not held <= set(assets):
        raise ValueError("asset_ids must include every currently held instrument")
    max_age = selection.get("max_quote_age_days", account["policy"]["max_quote_age_days"])
    if type(max_age) is not int or not 0 <= max_age <= account["policy"]["max_quote_age_days"]:
        raise ValueError("max_quote_age_days must not relax the paper account's quote-age policy")
    delay = selection.get("max_execution_delay_seconds", 900)
    if type(delay) is not int or not 1 <= delay <= 3600:
        raise ValueError("max_execution_delay_seconds must lie in [1,3600]")
    periods = selection.get("periods")
    if not isinstance(periods, list) or not 1 <= len(periods) <= 8:
        raise ValueError("Planning requires 1 to 8 explicitly dated forecast periods")
    previous = None
    for period in periods:
        if not isinstance(period, dict) or set(period) - _PERIOD or not {"date", "expected_returns", "covariance"} <= set(period):
            raise ValueError("Each period needs date, expected_returns and covariance, with declared interval constraints")
        day = _day(period["date"], "period decision date")
        if previous is not None and day <= previous:
            raise ValueError("Forecast decision dates must strictly increase")
        previous = day
    if _day(periods[0]["date"], "first decision date") != as_of.date():
        raise ValueError("The first forecast decision date must equal the planning cutoff's UTC date")
    if periods[0].get("cash_flow", 0) != 0:
        raise ValueError("First-period forecast cash_flow must be zero; fund the paper account explicitly")
    terminal = _day(selection.get("terminal_date"), "terminal_date")
    if terminal <= previous:
        raise ValueError("terminal_date must follow the last forecast decision date")
    policy = deepcopy(account["policy"]); account["policy"]["max_quote_age_days"] = max_age
    quotes, sources = manager._quotes(account, {key: selection[key] for key in _MARKET if key in selection}, baseline.get("quotes", {}), as_of.isoformat(), set(assets))
    account["policy"] = policy; quotes = {asset: quotes[asset] for asset in assets}
    valuation_params, valuation_result, state, valuation_engine = manager._calculate(account, events, quotes)
    prepared = {"asset_ids": assets, "positions": {position["symbol"]: position["quantity"] for position in state["positions"]},
                "prices": {asset: quotes[asset]["price"] for asset in assets}, "cash": state["cash"], "base_currency": account["base_currency"],
                "periods": periods, "terminal_date": terminal.isoformat(), "risk_aversion": selection.get("risk_aversion", 1),
                "commission_bps": selection.get("commission_bps", policy["commission_bps"]),
                "slippage_bps": selection.get("slippage_bps", policy["slippage_bps"]), "fixed_fee": 0, "allow_fractional": True,
                **{key: selection[key] for key in ("tolerance", "max_iterations", "rho") if key in selection}}
    forecast = {"forecast_as_of": forecast_as_of.isoformat(), "asset_ids": assets, "periods": periods,
                "terminal_date": terminal.isoformat(), **{key: prepared[key] for key in _NATIVE if key in prepared}}
    binding = {"kind": KIND, "method": METHOD, "account_id": identifier, "revision": revision, "as_of": as_of.isoformat(),
               "forecast_as_of": forecast_as_of.isoformat(), "asset_ids": assets, "first_decision_date": periods[0]["date"],
               "terminal_date": terminal.isoformat(), "expires_at": (as_of + timedelta(seconds=delay)).isoformat(),
               "max_execution_delay_seconds": delay, "max_quote_age_days": max_age, "baseline": _baseline_identity(baseline),
               "market_inputs": {"account": account, "quotes": quotes, "source_bindings": sources},
               "initial_valuation": {"params": valuation_params, "result": valuation_result, "engine": valuation_engine},
               "forecast_payload": forecast, "forecast_payload_hash": digest(forecast), "native_params": prepared,
               "native_params_hash": digest(prepared), "dependencies": _archive(service.store)}
    warnings = ["Future means, covariance matrices, cash returns and flows are explicit dated research assumptions, not observed future data or validated forecasts.",
                "Holding bounds, exposure bands and turnover use fractions of frozen initial NAV; cash floors and flows are account-currency amounts. Forecasts apply from each decision date to the next date or terminal date.",
                "Only a separately reviewed first-step paper preview may commit. Future planned trades and cash flows never post automatically.",
                "Frozen raw marks can be manual scenarios or retrospective saved observations; their retained availability and age policy remain enforced."]
    return prepared, binding, digest(binding), warnings


def verify_binding(store, binding):
    if binding.get("kind") != KIND or binding.get("method") != METHOD:
        raise ValueError("Invalid multi-period planning binding")
    if digest(binding["native_params"]) != binding["native_params_hash"] or digest(binding["forecast_payload"]) != binding["forecast_payload_hash"]:
        raise RuntimeError("Frozen planning parameters or forecast assumptions changed")
    if {item["module"] for item in binding["dependencies"]} != set(_DEPENDENCIES):
        raise RuntimeError("Incomplete archived planning dependencies")
    for item in binding["dependencies"]:
        path = store.home / "engines" / (item["sha256"] + ".py")
        if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != item["sha256"]:
            raise RuntimeError("Archived planning dependency integrity failure")
    baseline, _ = _verify_baseline(store, binding["baseline"])
    if binding["account_id"] != baseline["account_id"] or binding["revision"] != baseline["revision"]:
        raise RuntimeError("Planning baseline account/revision identity changed")
    cutoff = _instant(binding["as_of"])
    if _instant(binding["forecast_as_of"]) > cutoff or binding["forecast_payload"]["forecast_as_of"] != binding["forecast_as_of"]:
        raise RuntimeError("Planning forecast knowledge cutoff changed")
    if _instant(baseline["created_at"]) > cutoff or _instant(baseline["as_of"]) > cutoff:
        raise RuntimeError("Planning baseline was unavailable at its frozen cutoff")
    if _instant(binding["expires_at"]) != cutoff + timedelta(seconds=binding["max_execution_delay_seconds"]):
        raise RuntimeError("Planning execution-window identity changed")
    account = binding["market_inputs"]["account"]; original_account = baseline["account"]
    if {key: value for key, value in account.items() if key != "instruments"} != {key: value for key, value in original_account.items() if key != "instruments"}:
        raise RuntimeError("Planning changed the frozen account's non-instrument metadata")
    if any(account["instruments"].get(key) != value for key, value in original_account["instruments"].items()):
        raise RuntimeError("Planning changed an existing frozen instrument identity")
    _verify_market(store, binding, binding["as_of"])
    valuation = binding["initial_valuation"]
    expected_valuation = {**baseline["params"], "marks": {key: quote["price"] for key, quote in binding["market_inputs"]["quotes"].items()}}
    if digest(expected_valuation) != digest(valuation["params"]):
        raise RuntimeError("Initial planning valuation differs from the frozen baseline and raw marks")
    _, matched = paper.Paper(store)._replay_calculation("paper_portfolio", valuation["params"], valuation["engine"], valuation["result"])
    if not matched:
        raise RuntimeError("Frozen initial planning valuation did not reproduce")
    prepared = binding["native_params"]; forecast = binding["forecast_payload"]
    if prepared["asset_ids"] != binding["asset_ids"] or prepared["periods"][0]["date"] != binding["first_decision_date"] or prepared["terminal_date"] != binding["terminal_date"]:
        raise RuntimeError("Planning asset order or decision-date identity changed")
    if prepared["cash"] != valuation["result"]["cash"] or prepared["positions"] != {row["symbol"]: row["quantity"] for row in valuation["result"]["positions"]}:
        raise RuntimeError("Planned cash/shares differ from native initial accounting")
    if prepared["prices"] != expected_valuation["marks"] or prepared["base_currency"] != baseline["account"]["base_currency"]:
        raise RuntimeError("Planned raw prices or account currency changed")
    if any(prepared[key] != forecast[key] for key in ("asset_ids", "periods", "terminal_date")) or any(prepared.get(key) != forecast.get(key) for key in _NATIVE):
        raise RuntimeError("Native plan differs from its declared forecast assumptions")
    return True


def _load_plan(store, identifier):
    receipt = store.experiment(paper._id(identifier, "plan ID")); binding = receipt.get("data_binding") or {}
    if receipt["method"] != METHOD or binding.get("kind") != KIND or binding.get("method") != METHOD:
        raise ValueError("Select a source-bound multi-period portfolio plan")
    if binding.get("native_params_hash") != digest(receipt["params"]):
        raise RuntimeError("Plan native parameters disagree with their frozen binding")
    verify_binding(store, binding)
    if receipt["result"].get("accepted") is not True or receipt["result"].get("converged") is not True:
        raise ValueError("A rejected or nonconverged plan cannot produce a paper preview")
    path = store.archived_engine(receipt["engine"]["sha256"])
    if path is None:
        raise RuntimeError("Archived planning numerical engine is unavailable")
    contract = receipt["model_contract"]
    if digest(contract) != receipt["model_contract_hash"] or contract.get("id") != METHOD:
        raise RuntimeError("Archived planning model contract identity changed")
    result = native.run(METHOD, receipt["params"], engine_path=path, contract=contract)
    if digest(result) != digest(receipt["result"]):
        raise RuntimeError("Archived portfolio plan did not reproduce exactly")
    return receipt


def _execution_gate(plan, as_of):
    instant = _instant(as_of, "paper execution time"); now = datetime.now(timezone.utc); binding = plan["data_binding"]
    if abs((instant - now).total_seconds()) > 60:
        raise ValueError("Planned paper execution must use the current wall-clock time")
    if instant < _instant(plan["created_at"]) or instant < _instant(binding["as_of"]) or now < _instant(plan["created_at"]) or now < _instant(binding["as_of"]) or now < _instant(binding["forecast_as_of"]):
        raise ValueError("The plan receipt was unavailable before this execution time")
    if now > _instant(binding["expires_at"]) or instant > _instant(binding["expires_at"]):
        raise ValueError("The portfolio plan has expired; create and review a new plan")
    if now.date().isoformat() != binding["first_decision_date"] or instant.date().isoformat() != binding["first_decision_date"]:
        raise ValueError("Planned execution must remain on its first decision UTC date")
    if hashlib.sha256(native.engine_path().read_bytes()).hexdigest() != plan["engine"]["sha256"]:
        raise ValueError("The planning numerical engine changed; create and review a new plan")
    if {item["module"]: item["sha256"] for item in binding["dependencies"]} != _DEPENDENCIES:
        raise ValueError("Planning workflow dependencies changed; create and review a new plan")


def preview_inputs(store, body):
    if set(body) - {"action", "account_id", "expected_revision", "request_id", "as_of", "plan_id"}:
        raise ValueError("A planned preview cannot override its frozen quotes, weights, costs or market inputs")
    plan = _load_plan(store, body.get("plan_id")); binding = plan["data_binding"]
    if body.get("account_id") != binding["account_id"] or body.get("expected_revision") != binding["revision"]:
        raise ValueError("Planned preview must use its exact account and revision")
    row = paper.Paper(store)._row(binding["account_id"])
    if row["revision"] != binding["revision"] or row["head_hash"] != binding["baseline"]["head_hash"]:
        raise ValueError("Paper account changed after planning; create a new plan")
    _execution_gate(plan, body["as_of"]); _verify_market(store, binding, body["as_of"])
    first = plan["result"]["first_step"]
    return {"account": deepcopy(binding["market_inputs"]["account"]), "quotes": deepcopy(binding["market_inputs"]["quotes"]),
            "source_bindings": deepcopy(binding["market_inputs"]["source_bindings"]), "params": deepcopy(first["rebalance_params"]),
            "expected_result": deepcopy(first["rebalance_result"]), "engine_sha256": plan["engine"]["sha256"],
            "plan_binding": {"plan_id": plan["id"], "plan_receipt_hash": plan["receipt_hash"],
                             "baseline_receipt_id": binding["baseline"]["receipt_id"], "baseline_head_hash": binding["baseline"]["head_hash"],
                             "rebalance_params_hash": digest(first["rebalance_params"]), "rebalance_result_hash": digest(first["rebalance_result"]),
                             "expires_at": binding["expires_at"], "first_decision_date": binding["first_decision_date"]}}


def verify_plan_preview(store, preview, *, _plan=None):
    """Historical verification uses original receipts, never today's expiry."""
    metadata = preview.get("plan_binding")
    if metadata is None:
        return True
    plan = _plan or _load_plan(store, metadata["plan_id"]); binding = plan["data_binding"]; first = plan["result"]["first_step"]
    if metadata["plan_receipt_hash"] != plan["receipt_hash"] or preview["account_id"] != binding["account_id"] or preview["revision"] != binding["revision"]:
        raise RuntimeError("Planned paper preview identity changed")
    if preview["engine"]["sha256"] != plan["engine"]["sha256"] or metadata["expires_at"] != binding["expires_at"] or metadata["first_decision_date"] != binding["first_decision_date"]:
        raise RuntimeError("Planned preview engine or execution-window identity changed")
    if preview["head_hash"] != binding["baseline"]["head_hash"] or metadata["baseline_receipt_id"] != binding["baseline"]["receipt_id"] or metadata["baseline_head_hash"] != binding["baseline"]["head_hash"]:
        raise RuntimeError("Planned preview baseline identity changed")
    if digest(preview["params"]) != metadata["rebalance_params_hash"] or digest(first["rebalance_params"]) != metadata["rebalance_params_hash"]:
        raise RuntimeError("Planned preview parameters differ from its accepted first step")
    if digest(preview["result"]) != metadata["rebalance_result_hash"] or digest(first["rebalance_result"]) != metadata["rebalance_result_hash"]:
        raise RuntimeError("Planned preview fills/costs differ from its accepted first step")
    if digest(preview["quotes"]) != digest(binding["market_inputs"]["quotes"]) or digest(preview["account"]) != digest(binding["market_inputs"]["account"]) or digest(preview["source_bindings"]) != digest(binding["market_inputs"]["source_bindings"]):
        raise RuntimeError("Planned preview frozen market inputs changed")
    original = _instant(preview["as_of"])
    if original < _instant(plan["created_at"]) or original > _instant(binding["expires_at"]) or original.date().isoformat() != binding["first_decision_date"]:
        raise RuntimeError("Historical planned preview was outside its declared execution window")
    _verify_market(store, binding, preview["as_of"])
    return True


def verify_preview(store, preview, as_of):
    if preview.get("plan_binding"):
        plan = _load_plan(store, preview["plan_binding"]["plan_id"])
        verify_plan_preview(store, preview, _plan=plan)
        _execution_gate(plan, as_of); _verify_market(store, plan["data_binding"], as_of)
    return True


def preview(service, body):
    if not isinstance(body, dict) or set(body) - {"action", "plan_id", "account_id", "expected_revision", "request_id", "as_of"}:
        raise ValueError("Planning preview requires plan_id, account_id, expected_revision, request_id and optional current as_of")
    if not {"plan_id", "account_id", "expected_revision", "request_id"} <= set(body):
        raise ValueError("Planning preview requires explicit plan, account, revision and request identity")
    return service.paper({**{key: value for key, value in body.items() if key != "action"}, "action": "rebalance_preview"})


def commit(service, body):
    if not isinstance(body, dict) or set(body) - {"action", "preview_id", "account_id", "expected_revision", "request_id", "as_of"}:
        raise ValueError("Planning commit uses only a frozen preview and explicit account/revision/request identity")
    if not {"preview_id", "account_id", "expected_revision", "request_id"} <= set(body):
        raise ValueError("Planning commit requires preview_id, account_id, expected_revision and request_id")
    manager = paper.Paper(service.store); frozen = manager.receipt(body["preview_id"])
    if not frozen.get("plan_binding"):
        raise ValueError("Select a planned paper preview for the planning commit workflow")
    return service.paper({**{key: value for key, value in body.items() if key != "action"}, "action": "rebalance_commit"})


def status(service):
    with service.store.connect() as db:
        rows = db.execute("SELECT id FROM experiments WHERE json_extract(receipt,'$.method')='multi_period_portfolio' ORDER BY rowid DESC LIMIT 20").fetchall()
    recent = []
    for row in rows:
        receipt = service.store.experiment(row["id"]); binding = receipt.get("data_binding") or {}
        if binding.get("kind") != KIND:
            continue
        recent.append({key: receipt[key] for key in ("id", "created_at", "as_of", "receipt_hash")} | {
            "account_id": binding["account_id"], "revision": binding["revision"], "accepted": receipt["result"].get("accepted", False),
            "converged": receipt["result"].get("converged", False), "terminal_date": binding["terminal_date"],
            "period_count": len(binding["forecast_payload"]["periods"]), "expires_at": binding["expires_at"]})
    return {"accounts": paper.accounts(service.store), "recent_runs": recent,
            "limits": ["Explicit dated deterministic forecast assumptions; 1 to 12 assets and 1 to 8 periods", "Zero fixed fees, fractional long-only paper accounts and no automatic future funding or trading", "First-step preview and commit require unchanged account state, current execution time, fresh frozen quotes and an unexpired plan"]}
