"""General-purpose trigger and action nodes for node-based Signal Listeners.

Any upstream Research node (data source, technical indicator, statistics test,
ML prediction, computer vision detector, NLP analysis, or logic/control flow)
can wire into these trigger and action nodes to drive native QuantLab2 Windows
notifications, event logs, or webhooks.
"""
from __future__ import annotations

import json
from typing import Any
import urllib.request

from . import listeners
from .logic_nodes import _eval_truthy, _to_series_values


def run_listener_action(
    service,
    body: dict[str, Any],
) -> dict[str, Any]:
    action = str(body.get("action") or "notify").strip().lower()
    params = dict(body.get("params") or {})
    inputs = dict(body.get("inputs") or {})
    condition_in = body.get("condition") if "condition" in body else inputs.get("condition")
    value_in = body.get("value") if "value" in body else inputs.get("value")

    if action == "threshold_trigger":
        series, scalar, _ = _to_series_values(value_in if value_in is not None else params.get("value", 0.0))
        latest = scalar
        if series is not None:
            valid = [v for v in series if v is not None]
            latest = valid[-1] if valid else 0.0
        op = str(params.get("operator", "gt"))
        thresh = float(params.get("threshold", 0.0))
        triggered = False
        if latest is not None:
            if op in ("gt", ">"): triggered = latest > thresh
            elif op in ("gte", ">="): triggered = latest >= thresh
            elif op in ("lt", "<"): triggered = latest < thresh
            elif op in ("lte", "<="): triggered = latest <= thresh
            elif op in ("eq", "=="): triggered = abs(latest - thresh) <= 1e-12
            elif op in ("neq", "!="): triggered = abs(latest - thresh) > 1e-12
        return {
            "kind": "signal",
            "action": "threshold_trigger",
            "triggered": triggered,
            "triggered_last": triggered,
            "value": latest,
            "threshold": thresh,
            "operator": op,
            "summary": f"Latest value {latest} {op} {thresh}: {'TRIGGERED' if triggered else 'idle'}",
        }

    if action == "condition_gate":
        triggered = _eval_truthy(condition_in)
        return {
            "kind": "signal",
            "action": "condition_gate",
            "triggered": triggered,
            "triggered_last": triggered,
            "value": value_in,
            "summary": "Condition satisfied" if triggered else "Condition not met",
        }

    if action == "notify":
        triggered = True if condition_in is None else _eval_truthy(condition_in)
        title = str(body.get("title") or params.get("title") or "QuantLab2 Listener Alert")
        message = str(body.get("message") or params.get("message") or "")
        if not message:
            if isinstance(value_in, dict) and value_in.get("summary"):
                message = str(value_in["summary"])
            elif value_in is not None:
                message = f"Signal triggered (value: {str(value_in)[:240]})"
            else:
                message = "Listener condition triggered."
        severity = str(body.get("severity") or params.get("severity") or "info")
        send_live = bool(params.get("send_notification", True)) and triggered
        notif_result = None
        if send_live:
            notif_result = listeners.send_windows_notification(title, message, severity=severity)
        return {
            "kind": "signal",
            "action": "notify",
            "triggered": triggered,
            "title": title,
            "message": message,
            "severity": severity,
            "notified": bool(notif_result and notif_result.get("delivered")),
            "notification": notif_result,
            "summary": f"{title}: {message}" if triggered else "No notification (condition false)",
        }

    if action == "log_event":
        triggered = True if condition_in is None else _eval_truthy(condition_in)
        label = str(params.get("label") or body.get("title") or "Listener Event")
        message = str(params.get("message") or body.get("message") or f"Logged value: {str(value_in)[:240]}")
        if triggered:
            listeners._append_event(service.store.home, {
                "schema": listeners.EVENT_SCHEMA,
                "listener_id": str(params.get("listener_id") or "graph"),
                "listener_name": label,
                "signal": "triggered",
                "triggered": True,
                "summary": message,
                "evaluated_at": listeners.utcnow(),
                "notified": False,
            })
        return {
            "kind": "signal",
            "action": "log_event",
            "triggered": triggered,
            "label": label,
            "summary": message if triggered else "Skipped log (condition false)",
        }

    if action == "webhook":
        triggered = True if condition_in is None else _eval_truthy(condition_in)
        url = str(params.get("url") or "").strip()
        dispatched = False
        status_code = None
        if triggered and url.startswith(("https://", "http://")) and bool(params.get("allow_send", False)):
            payload = json.dumps({
                "source": "QuantLab2",
                "title": str(params.get("title") or "QuantLab2 Listener Webhook"),
                "message": str(params.get("message") or ""),
                "value": value_in,
            }).encode("utf-8")
            req = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json", "User-Agent": "QuantLab2/2.0"}, method="POST")
            with urllib.request.urlopen(req, timeout=10) as resp:
                status_code = resp.status
                dispatched = True
        return {
            "kind": "signal",
            "action": "webhook",
            "triggered": triggered,
            "url": url,
            "dispatched": dispatched,
            "status_code": status_code,
            "summary": f"Webhook {'sent' if dispatched else 'ready'} ({url or 'no URL'})",
        }

    raise ValueError(f"Unsupported listener action: {action}")
