"""Provider/key setup plans with secret-free drafts and explicit save outcomes.

The wizard configures selected connections. It makes no provider requests and
does not turn saved-key presence into a live validation or subscription claim.
"""
from __future__ import annotations

import json

from .store import utcnow

STATE_SETTING = "setup_wizard_state"
MAX_SOURCES = 250
ENTITLEMENT_FIELDS = ("personal_use", "storage", "display", "redistribution")


def _write_state(store, state, complete):
    """Keep the resumable plan and its completion flag in one SQLite commit."""
    with store.connect() as db:
        db.execute("INSERT OR REPLACE INTO settings VALUES(?,?)", (STATE_SETTING, json.dumps(state)))
        db.execute("INSERT OR REPLACE INTO settings VALUES(?,?)", ("setup_complete", json.dumps(complete)))


def _catalog(service):
    return {source.get("id", source.get("source_id")): {**source, "id": source.get("id", source.get("source_id"))}
            for source in service.catalog()}


def _selection(value, catalog):
    if (not isinstance(value, list) or len(value) > MAX_SOURCES
            or any(not isinstance(item, str) for item in value)
            or len(set(value)) != len(value) or any(item not in catalog for item in value)):
        raise ValueError("Choose distinct source IDs from the setup catalog")
    if any(catalog[item].get("status") not in {"implemented", "configurable"} for item in value):
        raise ValueError("Only implemented or configurable sources can be configured by this wizard")
    return list(value)


def _entitlement(value):
    if (not isinstance(value, dict) or set(value) - set(ENTITLEMENT_FIELDS)
            or any(type(item) is not bool for item in value.values())
            or not all(value.get(key) for key in ("personal_use", "storage", "display"))
            or value.get("redistribution", False)):
        raise ValueError("Confirm personal research, local storage and display; redistribution remains disabled")
    return {key: bool(value.get(key, False)) for key in ENTITLEMENT_FIELDS}


def _credentials(service, source_id):
    try:
        return service.store.credentials(source_id), False
    except (ValueError, OSError, RuntimeError):
        return {}, True


def inventory(service):
    from .session_setup import effective_config
    catalog = _catalog(service)
    connections = {row["source_id"]: row for row in service.store.connections()}
    state = service.store.setting(STATE_SETTING, {})
    if not isinstance(state, dict):
        state = {}
    selected = state.get("selected_source_ids")
    if not isinstance(selected, list):
        selected = [name for name in connections if name in catalog and catalog[name].get("status") in {"implemented", "configurable"}]
    selected = [name for name in selected if isinstance(name, str) and name in catalog]
    if service.store.setting("ibkr_enabled", True) is False:
        selected = [name for name in selected if name != "ibkr_gateway"]
    rows = []
    for source_id, source in catalog.items():
        connection = connections.get(source_id)
        credentials, unreadable = _credentials(service, source_id) if connection else ({}, False)
        saved = sorted(name for name, value in credentials.items() if isinstance(value, str) and value.strip())
        fields = [{"name": field["name"], "label": field.get("label", field["name"]),
                   "secret": field.get("secret", True), "required": bool(field.get("required")),
                   **{key: field[key] for key in ("required_for_api", "required_for_modes") if key in field},
                   "saved": field["name"] in saved} for field in source.get("credential_fields", [])]
        missing = [field["name"] for field in fields if field["required"] and not field["saved"]]
        auth_error = False
        try:
            auth = effective_config(service.store, source_id, credentials)
        except (ValueError, OSError, RuntimeError):
            auth = None
            auth_error = True
        entitlement_ok = bool(connection) and all(connection.get("entitlement", {}).get(key) for key in ("personal_use", "storage", "display"))
        rows.append({"id": source_id, "name": source.get("name", source_id),
                     "category": source.get("category", "Other"), "status": source.get("status", "candidate"),
                     "selectable": source.get("status") in {"implemented", "configurable"},
                     "free_tier": source.get("free_tier"), "key_required": bool(source.get("key_required")),
                     "credential_fields": fields, "saved_fields": saved, "configured": bool(connection),
                     "missing_fields": missing, "credentials_unavailable": unreadable,
                     "session_auth": auth, "session_auth_error": auth_error,
                     "entitlement_sufficient": entitlement_ok,
                     "docs_url": source.get("docs_url", ""), "terms_url": source.get("terms_url", ""),
                     "access": source.get("access", ""), "cost": source.get("cost", ""),
                     "limitations": source.get("limitations", "")})
    by_id = {row["id"]: row for row in rows}
    completed = [name for name in selected if by_id[name]["configured"] and not by_id[name]["missing_fields"]
                 and not by_id[name]["credentials_unavailable"] and not by_id[name]["session_auth_error"]
                 and by_id[name]["entitlement_sufficient"]]
    return {"checked_at": utcnow(), "setup_complete": bool(service.store.setting("setup_complete", False)) and not state.get("in_progress", False),
            "selected_source_ids": selected, "completed_source_ids": completed, "sources": rows,
            "local_only": bool(state.get("local_only", False)),
            "existing_entitlement_sufficient": bool(selected) and all(by_id[name]["entitlement_sufficient"] for name in selected),
            "in_progress": bool(state.get("in_progress", False)), "updated_at": state.get("updated_at"),
            "scope": "Selected-source connection setup only; saved credentials are not live provider, subscription or data-coverage validation."}


def _connection_plan(service, source, supplied, entitlement):
    """Mirror connection input checks before any batch write; reuse its saver."""
    from .session_setup import effective_config, prepare_config
    if not isinstance(supplied, dict) or set(supplied) - {"source_id", "credentials", "session_auth", "preserve_credentials"}:
        raise ValueError("Wizard connections accept source_id, credentials and optional session_auth")
    values = supplied.get("credentials", {})
    if (not isinstance(values, dict) or any(not isinstance(value, str) or len(value) > 4096
            or "\n" in value or "\r" in value for value in values.values())):
        raise ValueError("Credential fields must be bounded single-line strings")
    fields = source.get("credential_fields", [])
    allowed = {field["name"] for field in fields}
    if set(values) - allowed:
        raise ValueError("Unknown credential field in selected source")
    preserve = supplied.get("preserve_credentials", True)
    if type(preserve) is not bool:
        raise ValueError("preserve_credentials must be boolean")
    previous, unreadable = _credentials(service, source["id"]) if preserve else ({}, False)
    if unreadable:
        raise ValueError("Saved credentials could not be read; re-enter required fields without preserving the old vault entry")
    merged = {**previous, **{key: value for key, value in values.items() if value.strip()}} if preserve else dict(values)
    if set(merged) - allowed or any(not isinstance(value, str) for value in merged.values()):
        raise ValueError("Saved credential fields require review against the current source")
    for field in fields:
        if field.get("required") and not merged.get(field["name"], "").strip():
            raise ValueError(source.get("name", source["id"]) + ": required setup field " + field["name"])
    if "session_auth" in supplied:
        prepare_config(service.store, source, merged, supplied["session_auth"])
    else:
        effective_config(service.store, source["id"], merged)
    body = {"source_id": source["id"], "credentials": values, "preserve_credentials": preserve,
            "entitlement": entitlement}
    if "session_auth" in supplied:
        body["session_auth"] = supplied["session_auth"]
    return body


def update(service, body):
    if not isinstance(body, dict) or set(body) - {"action", "source_ids", "connections", "entitlement", "local_only"}:
        raise ValueError("Wizard accepts action, source_ids, connections, entitlement and local_only")
    action = body.get("action")
    if not isinstance(action, str) or action not in {"select", "save"}:
        raise ValueError("Wizard action must be select or save")
    catalog = _catalog(service)
    selected = _selection(body.get("source_ids"), catalog)
    local_only = body.get("local_only", False)
    if type(local_only) is not bool or local_only and selected:
        raise ValueError("local_only must be a boolean choice with no selected providers")
    if action == "select":
        if set(body) - {"action", "source_ids", "local_only"}:
            raise ValueError("Selection drafts do not accept credentials or entitlement fields")
        _write_state(service.store, {"selected_source_ids": selected, "local_only": local_only,
                                    "in_progress": True, "updated_at": utcnow()}, False)
        return inventory(service)
    if not selected and not local_only:
        raise ValueError("Select a provider or explicitly choose local-only setup")
    supplied = body.get("connections", [])
    if not isinstance(supplied, list) or len(supplied) > len(selected):
        raise ValueError("Wizard connections must be a list for the selected sources")
    by_id = {}
    for connection in supplied:
        if (not isinstance(connection, dict) or connection.get("source_id") not in selected
                or connection.get("source_id") in by_id):
            raise ValueError("Wizard connections must name distinct selected sources")
        by_id[connection["source_id"]] = connection
    entitlement = _entitlement(body.get("entitlement")) if selected else None
    # Finish every deterministic validation before the first connection/state write.
    plans = [_connection_plan(service, catalog[name], by_id.get(name, {"source_id": name}), entitlement) for name in selected]
    state = {"selected_source_ids": selected, "local_only": local_only, "in_progress": True,
             "saved_source_ids": [], "updated_at": utcnow()}
    _write_state(service.store, state, False)
    saved = []
    for plan in plans:
        try:
            service.save_connection(plan)
        except Exception:
            state.update(saved_source_ids=list(saved), failed_source_id=plan["source_id"], updated_at=utcnow())
            service.store.set_setting(STATE_SETTING, state)
            return {**inventory(service), "partial_save": bool(saved), "saved_source_ids": saved,
                    "failed_source_id": plan["source_id"],
                    "error": "Could not save all selected connections. Saved connections were retained; retry setup."}
        saved.append(plan["source_id"])
        state.update(saved_source_ids=list(saved), updated_at=utcnow())
        service.store.set_setting(STATE_SETTING, state)
    state.update(in_progress=False, completed_at=utcnow(), updated_at=utcnow())
    service.store.set_setting("ibkr_enabled", "ibkr_gateway" in selected)
    _write_state(service.store, state, True)
    service.store.audit("setup_wizard.completed", {"source_ids": selected, "local_only": local_only})
    return {**inventory(service), "saved_source_ids": saved, "partial_save": False}
