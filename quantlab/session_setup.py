"""Session-start connection checklist, without login or market-data automation.

Only the explicitly requested IBKR SSO probe performs network I/O. Browser
confirmations are self-reports scoped to this process, never authentication
proof. Stored API keys remain in the credential vault.
"""
from __future__ import annotations

from datetime import datetime, timezone
import http.client
import json
import math
import ssl
import threading
import time
from urllib.parse import urlsplit
import uuid

from .store import digest, utcnow

SESSION_ID = uuid.uuid4().hex
CONFIG_SETTING = "connection_session_setup"
CONFIRM_SETTING = "session_setup_confirmations"
SSO_CACHE_SETTING = "session_setup_ibkr_sso_cache"
MAX_SSO_BYTES = 64 * 1024
PROBE_INTERVAL = 60.0
_probe_lock = threading.Lock()
_probe_cache = {}


def _login_url(value):
    if not isinstance(value, str) or not value or len(value) > 2048 or any(ord(c) <= 32 or ord(c) == 127 for c in value):
        raise ValueError("Session login URL must be a bounded HTTPS URL")
    try:
        parsed = urlsplit(value)
        port = parsed.port
    except ValueError:
        raise ValueError("Invalid session login URL") from None
    if (parsed.scheme != "https" or not parsed.hostname or parsed.username is not None
            or parsed.password is not None or parsed.query or parsed.fragment or "\\" in value
            or port is not None and not 1 <= port <= 65535):
        raise ValueError("Use an HTTPS login page without credentials, query tokens or fragments")
    return value


def normalize_config(value):
    if not isinstance(value, dict) or set(value) - {"auth_kind", "session_login_url", "manual_instructions"}:
        raise ValueError("Session setup accepts auth_kind, session_login_url and manual_instructions")
    kind = value.get("auth_kind", "none")
    if not isinstance(kind, str) or kind not in {"none", "browser_session"}:
        raise ValueError("auth_kind must be none or browser_session")
    instructions = value.get("manual_instructions", "")
    if (not isinstance(instructions, str) or len(instructions) > 2000
            or any(ord(c) < 32 and c not in "\n\t" for c in instructions)):
        raise ValueError("Manual sign-in instructions must be bounded text without control characters")
    url = value.get("session_login_url", "")
    if not isinstance(url, str):
        raise ValueError("Session login URL must be text")
    if kind == "browser_session":
        url = _login_url(url)
    elif url:
        raise ValueError("A login URL requires browser_session authentication")
    return {"auth_kind": kind, "session_login_url": url, "manual_instructions": instructions.strip()}


def effective_config(store, source_id, credentials=None):
    configured = store.setting(CONFIG_SETTING, {})
    value = configured.get(source_id) if isinstance(configured, dict) else None
    if source_id == "ibkr_gateway":
        from .ibkr import _credentials
        port, _ = _credentials(store.credentials(source_id) if credentials is None else credentials)
        base = {"auth_kind": "browser_session", "session_login_url": f"https://localhost:{port}",
                "manual_instructions": "Sign in to IBKR Client Portal Gateway on its local page and complete MFA. An enabled managed Gateway starts with QuantLab2. SSO sign-in does not verify brokerage-session readiness or market-data permissions."}
        if value is not None:
            supplied = normalize_config(value)
            if supplied["auth_kind"] != "browser_session" or supplied["session_login_url"].rstrip("/") != base["session_login_url"]:
                raise ValueError("IBKR sign-in must use its configured local Client Portal Gateway")
            base["manual_instructions"] = supplied["manual_instructions"] or base["manual_instructions"]
        return base
    return normalize_config(value) if value is not None else normalize_config({})


def prepare_config(store, source, credentials, value):
    """Validate public configuration before any connection/secret mutation."""
    config = normalize_config(value)
    if source["id"] == "ibkr_gateway":
        from .ibkr import _credentials
        port, _ = _credentials(credentials)
        if config["auth_kind"] != "browser_session" or config["session_login_url"].rstrip("/") != f"https://localhost:{port}":
            raise ValueError("IBKR sign-in must use its configured local Client Portal Gateway")
    public_text = json.dumps(config)
    for field in source.get("credential_fields", []):
        secret = credentials.get(field["name"], "")
        if field.get("secret") and len(secret) >= 3 and secret in public_text:
            raise ValueError("Public sign-in settings must not contain saved credentials")
    return config


def save_config(store, source_id, config):
    saved = store.setting(CONFIG_SETTING, {})
    if not isinstance(saved, dict):
        saved = {}
    saved[source_id] = config
    store.set_setting(CONFIG_SETTING, saved)
    confirmations = store.setting(CONFIRM_SETTING, {})
    if isinstance(confirmations, dict) and source_id in confirmations:
        confirmations.pop(source_id)
        store.set_setting(CONFIRM_SETTING, confirmations)


def forget(store, source_id):
    for key in (CONFIG_SETTING, CONFIRM_SETTING):
        saved = store.setting(key, {})
        if isinstance(saved, dict) and source_id in saved:
            saved.pop(source_id)
            store.set_setting(key, saved)


def _safe_probe_result(value):
    """Only fixed, non-identity readiness fields may cross process boundaries."""
    if not isinstance(value, dict):
        value = {}
    status = value.get("status")
    messages = {
        "session_ready": "IBKR SSO is authenticated. Brokerage-session initialization and market-data permissions are separate checks.",
        "needs_signin": "Client Portal Gateway is reachable and requires IBKR sign-in. Open its local page and complete MFA.",
        "needs_setup": "Review Client Portal Gateway port and TLS trust. Verify its certificate independently before saving a pin.",
        "unavailable": "IBKR Client Portal Gateway is not reachable. Select IBKR in the Windows installer to set it up, or check the configured external Gateway and port, then recheck.",
        "session_unknown": "Client Portal Gateway SSO readiness could not be verified; this does not prove logout.",
        "not_checked": "An IBKR SSO check is already in progress; check again shortly.",
    }
    if not isinstance(status, str) or status not in messages:
        status = "session_unknown"
    result = {"status": status, "message": messages[status],
              "verification": "provider" if status in {"session_ready", "needs_signin"} else "configuration" if status == "needs_setup" else "unverified"}
    if status in {"session_ready", "needs_signin"}:
        result["verification_scope"] = "ibkr_sso_only"
    checked = value.get("checked_at")
    if isinstance(checked, str):
        try:
            parsed = datetime.fromisoformat(checked.replace("Z", "+00:00"))
            if parsed.tzinfo is not None:
                result["checked_at"] = parsed.astimezone(timezone.utc).isoformat()
        except ValueError:
            pass
    code = value.get("http_status")
    if type(code) is int and 100 <= code <= 599:
        result["http_status"] = code
        if status == "session_unknown":
            result["message"] = "Client Portal Gateway SSO check returned HTTP " + str(code) + "; authentication status is unverified."
    return result


def _shared_probe(store, key, *, claim=False, lease=None, result=None):
    """Atomically claim/cache one request per workspace and Gateway identity.

    No transaction spans the network request. A crashed caller's lease expires
    after a minute. Completed checks impose a full-minute cooldown after receipt.
    """
    identity = digest({"port": key[0], "configured_tls_pin": key[1]})
    now = time.time()
    with store.connect() as db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT value FROM settings WHERE key=?", (SSO_CACHE_SETTING,)).fetchone()
        try:
            values = json.loads(row[0]) if row else {}
        except (ValueError, TypeError):
            values = {}
        if not isinstance(values, dict):
            values = {}
        current = values.get(identity, {})
        if not isinstance(current, dict):
            current = {}
        until = current.get("until")
        active = type(until) in (int, float) and math.isfinite(until) and until > now
        changed = False
        if lease is not None:
            if current.get("lease") == lease:
                current = {"until": now + PROBE_INTERVAL, "result": _safe_probe_result(result)}
                values[identity] = current
                changed = True
            outcome = None
        elif active:
            cached = current.get("result")
            outcome = {"result": {**_safe_probe_result(cached if isinstance(cached, dict) else {"status": "not_checked"}), "cached": True}}
        elif claim:
            token = uuid.uuid4().hex
            values[identity] = {"until": now + PROBE_INTERVAL, "lease": token}
            # Keep the small registry bounded without discarding active claims.
            for old_key, old in list(values.items()):
                if old_key == identity or not isinstance(old, dict):
                    continue
                expiry = old.get("until")
                if type(expiry) in (int, float) and math.isfinite(expiry) and expiry < now - 3600:
                    values.pop(old_key)
            changed = True
            outcome = {"lease": token}
        else:
            outcome = None
        if changed:
            db.execute("INSERT OR REPLACE INTO settings VALUES(?,?)", (SSO_CACHE_SETTING, json.dumps(values, allow_nan=False)))
    return outcome


def _ibkr_probe(credentials, store=None):
    from . import ibkr
    try:
        port, pin = ibkr._credentials(credentials)
    except ValueError:
        return {"status": "needs_setup", "message": "Check the local Client Portal Gateway port and TLS trust settings.", "verification": "configuration"}
    cache_key = (port, pin)
    # A lock also bounds concurrent browser refreshes to one SSO request/minute.
    with _probe_lock:
        lease = None
        if store is not None:
            shared = _shared_probe(store, cache_key, claim=True)
            if "result" in shared:
                return shared["result"]
            lease = shared["lease"]
        else:
            now = time.monotonic()
            cached = _probe_cache.get(cache_key)
            if cached is not None and now - cached[0] < PROBE_INTERVAL:
                return {**cached[1], "cached": True}
        result = {"status": "session_unknown", "message": "Client Portal Gateway SSO readiness could not be verified; this does not prove logout.",
                  "verification": "unverified", "checked_at": utcnow(), "cached": False}
        connection = None
        try:
            connection = ibkr._LoopbackConnection(port, pin)
            connection.timeout = 3
            connection.connect()
            connection.request("GET", "/v1/api/sso/validate", headers={"Accept": "application/json", "User-Agent": "QuantLab2-session-readiness"})
            response = connection.getresponse()
            if response.status == 401:
                result.update(status="needs_signin", verification="provider", verification_scope="ibkr_sso_only", http_status=401,
                              message="Client Portal Gateway is reachable and requires IBKR sign-in. Open its local page and complete MFA.")
            elif response.status != 200:
                result["http_status"] = response.status
                result["message"] = "Client Portal Gateway SSO check returned HTTP " + str(response.status) + "; authentication status is unverified."
            else:
                size = response.getheader("Content-Length")
                if size is not None and (not size.isdigit() or int(size) > MAX_SSO_BYTES):
                    raise ValueError("Invalid SSO response length")
                raw = response.read(MAX_SSO_BYTES + 1)
                if len(raw) > MAX_SSO_BYTES:
                    raise ValueError("SSO response exceeds limit")
                body = json.loads(raw.decode("utf-8-sig"))
                if isinstance(body, dict) and isinstance(body.get("success"), dict):
                    body = body["success"].get("value")
                if not isinstance(body, dict) or type(body.get("RESULT")) is not bool:
                    raise ValueError("Unverified SSO response schema")
                if body["RESULT"]:
                    result.update(status="session_ready", verification="provider", verification_scope="ibkr_sso_only",
                                  message="IBKR SSO is authenticated. Brokerage-session initialization and market-data permissions are separate checks.")
                else:
                    result.update(status="needs_signin", verification="provider", verification_scope="ibkr_sso_only",
                                  message="Client Portal Gateway is reachable and requires IBKR sign-in. Open its local page and complete MFA.")
                # EXPIRES has differing documented/live semantics. User identity,
                # internal IDs, cookies and raw SSO responses are never retained.
        except ssl.SSLCertVerificationError:
            result.update(status="needs_setup", verification="configuration", message="Client Portal Gateway TLS trust needs review. Verify its certificate independently before saving a pin.")
        except ibkr.ConnectorError:
            result.update(status="needs_setup", verification="configuration", message="Review Client Portal Gateway port and TLS trust. Verify its certificate independently before saving a pin.")
        except (OSError, http.client.HTTPException):
            result.update(status="unavailable", message="IBKR Client Portal Gateway is not reachable. Select IBKR in the Windows installer to set it up, or check the configured external Gateway and port, then recheck.")
        except (ValueError, UnicodeError):
            pass
        finally:
            if connection is not None:
                connection.close()
        if store is not None:
            _shared_probe(store, cache_key, lease=lease, result=result)
        else:
            _probe_cache[cache_key] = (time.monotonic(), result)
        return dict(result)


def _cached_ibkr(credentials, store=None):
    from . import ibkr
    try:
        key = ibkr._credentials(credentials)
    except ValueError:
        return None
    with _probe_lock:
        if store is not None:
            shared = _shared_probe(store, key)
            return shared["result"] if shared is not None else None
        cached = _probe_cache.get(key)
        if cached is not None and time.monotonic() - cached[0] < PROBE_INTERVAL:
            return {**cached[1], "cached": True}
    return None


def confirm(service, source_id):
    source = service.source(source_id)
    connection = next((c for c in service.store.connections() if c["source_id"] == source_id), None)
    if connection is None:
        raise ValueError("Configure the source before confirming its sign-in")
    config = effective_config(service.store, source_id)
    if source_id == "ibkr_gateway" or config["auth_kind"] != "browser_session":
        raise ValueError("This connection requires its provider check rather than manual confirmation")
    saved = service.store.setting(CONFIRM_SETTING, {})
    if not isinstance(saved, dict):
        saved = {}
    saved[source_id] = {"session_id": SESSION_ID, "config_hash": digest(config),
                        "connection_updated_at": connection.get("updated_at"), "confirmed_at": utcnow()}
    service.store.set_setting(CONFIRM_SETTING, saved)
    return source


def build(service, *, probe=False):
    if type(probe) is not bool:
        raise ValueError("probe must be boolean")
    sources = {s["id"]: s for s in service.catalog()}
    from .connectors import catalog
    unavailable = {source["id"] for source in catalog() if source.get("status") not in {"implemented", "configurable"}}
    confirmations = service.store.setting(CONFIRM_SETTING, {})
    entries = []
    for connection in service.store.connections():
        source_id = connection["source_id"]
        if source_id in unavailable:
            continue
        if source_id == "ibkr_gateway" and service.store.setting("ibkr_enabled", True) is False:
            continue
        source = sources.get(source_id)
        entry = {"source_id": source_id, "name": source.get("name", source_id) if source else source_id,
                 "status": "ready", "verification": "configuration", "login_url": "", "instructions": "",
                 "required_action": "none", "missing_fields": [], "checked_at": None}
        try:
            credentials = service.store.credentials(source_id)
            config = effective_config(service.store, source_id, credentials)
        except (ValueError, OSError, RuntimeError):
            entry.update(status="needs_setup", required_action="setup", message="Review saved connection or session settings.")
            entries.append(entry)
            continue
        entry.update(login_url=config["session_login_url"], instructions=config["manual_instructions"], auth_kind=config["auth_kind"])
        missing = [f["name"] for f in (source or {}).get("credential_fields", []) if f.get("required") and not credentials.get(f["name"], "").strip()]
        if source is None:
            entry.update(status="needs_setup", required_action="setup", message="This saved connection is not present in the current source catalog.")
        elif missing:
            entry.update(status="missing_credentials", required_action="setup", missing_fields=missing, message="Complete the required fields in masked connection setup.")
        elif not all(connection.get("entitlement", {}).get(k) for k in ("personal_use", "storage", "display")):
            entry.update(status="needs_setup", required_action="setup", message="Review research, local storage and display setup.")
        elif config["auth_kind"] == "browser_session":
            if source_id == "ibkr_gateway":
                checked = _ibkr_probe(credentials, service.store) if probe else _cached_ibkr(credentials, service.store)
                if checked is None:
                    entry.update(status="not_checked", required_action="check", message="Check the local IBKR SSO session before requesting data.")
                else:
                    entry.update(checked)
                    entry["required_action"] = "none" if entry["status"] == "session_ready" else "signin" if entry["status"] == "needs_signin" else "setup" if entry["status"] in {"unavailable", "needs_setup"} else "check"
            else:
                previous = confirmations.get(source_id, {}) if isinstance(confirmations, dict) else {}
                if (previous.get("session_id") == SESSION_ID and previous.get("config_hash") == digest(config)
                        and previous.get("connection_updated_at") == connection.get("updated_at")):
                    entry.update(status="manual_confirmed", verification="manual", checked_at=previous.get("confirmed_at"), message="Confirmed by you for this session; provider authentication has not been independently checked.")
                else:
                    entry.update(status="needs_signin", verification="unverified", required_action="signin", message="Complete this provider's sign-in, then confirm it for this session.")
        else:
            entry["message"] = "Saved connection fields are present; provider connectivity has not been checked."
        entries.append(entry)
    for entry in entries:
        entry["needs_attention"] = entry["status"] not in {"ready", "session_ready", "manual_confirmed"}
    pending = sum(e["needs_attention"] for e in entries)
    return {"id": SESSION_ID, "checked_at": utcnow(), "entries": entries, "pending_count": pending,
            "summary": {status: sum(e["status"] == status for e in entries) for status in sorted({e["status"] for e in entries})},
            "scope": "Configured connections only. Stored keys are not requested again. SSO readiness and manual confirmations do not establish brokerage sessions, data entitlements or connector compatibility."}
