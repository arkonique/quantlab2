"""General-purpose trigger and notification nodes for node-based Listeners.

Supports two primary listener notification types plus low-level triggers and outputs:
1. Metric Notification (`metric_notify`): fires when any computed metric/series hits a target value or range.
2. Signal Notification (`signal_notify`): classifies a product as Bullish, Bearish, or Hold based on upstream
   return, volatility, trend, or custom strategy calculations and emits "<Product> is Bullish/Bearish/Hold".
"""
from __future__ import annotations

import json
import math
from typing import Any
import urllib.request

from . import listeners
from .logic_nodes import _eval_truthy, _to_series_values


def _latest_numeric(value_in: Any, fallback: float = 0.0) -> float:
    series, scalar, _ = _to_series_values(value_in)
    if series is not None:
        valid = [float(v) for v in series if v is not None and math.isfinite(float(v))]
        if valid:
            return valid[-1]
    if scalar is not None and math.isfinite(float(scalar)):
        return float(scalar)
    if isinstance(value_in, dict):
        for key in ("value", "latest", "last_value", "score", "prediction"):
            v = value_in.get(key)
            if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(float(v)):
                return float(v)
    return float(fallback)


def _compare_metric(latest: float, op: str, threshold: float, upper: float | None = None) -> tuple[bool, str]:
    op = op.strip().lower()
    if op in ("gt", ">"):
        return latest > threshold, "above"
    if op in ("gte", ">="):
        return latest >= threshold, "at or above"
    if op in ("lt", "<"):
        return latest < threshold, "below"
    if op in ("lte", "<="):
        return latest <= threshold, "at or below"
    if op in ("eq", "=="):
        return abs(latest - threshold) <= 1e-9, "equal to"
    if op in ("neq", "!="):
        return abs(latest - threshold) > 1e-9, "not equal to"
    if op == "between":
        hi = float(upper) if upper is not None else threshold
        lo, hi = (threshold, hi) if threshold <= hi else (hi, threshold)
        return lo <= latest <= hi, f"between {lo:g} and {hi:g}"
    if op == "outside":
        hi = float(upper) if upper is not None else threshold
        lo, hi = (threshold, hi) if threshold <= hi else (hi, threshold)
        return latest < lo or latest > hi, f"outside [{lo:g}, {hi:g}]"
    return latest > threshold, "above"


def _dispatch_if_live(send_live: bool, title: str, message: str, severity: str) -> dict | None:
    if not send_live or listeners.is_toast_deferred():
        return None
    return listeners.send_windows_notification(title, message, severity=severity)


def run_listener_action(
    service,
    body: dict[str, Any],
) -> dict[str, Any]:
    action = str(body.get("action") or "notify").strip().lower()
    params = dict(body.get("params") or {})
    inputs = dict(body.get("inputs") or {})
    condition_in = body.get("condition") if "condition" in body else inputs.get("condition")
    value_in = body.get("value") if "value" in body else inputs.get("value")
    bullish_in = body.get("bullish_condition") if "bullish_condition" in body else inputs.get("bullish_condition")
    bearish_in = body.get("bearish_condition") if "bearish_condition" in body else inputs.get("bearish_condition")

    if action == "metric_notify":
        latest = _latest_numeric(value_in if value_in is not None else params.get("value", 0.0))
        op = str(params.get("operator", "gt"))
        thresh = float(params.get("threshold", 0.0))
        upper = float(params["upper_threshold"]) if params.get("upper_threshold") is not None else None
        metric_name = str(params.get("metric_name") or body.get("title") or "Monitored Metric").strip()[:100] or "Monitored Metric"
        product = str(params.get("product") or "").strip()[:40]
        units = str(params.get("units") or "").strip()[:16]
        decimals = max(0, min(6, int(params.get("decimals", 2))))
        gate_ok = True if condition_in is None else _eval_truthy(condition_in)
        matched, op_phrase = _compare_metric(latest, op, thresh, upper)
        triggered = bool(gate_ok and matched)
        fmt_val = f"{latest:.{decimals}f}{units}"
        fmt_thr = f"{thresh:.{decimals}f}{units}"
        title = f"{product} · {metric_name}" if product else metric_name
        if op in ("between", "outside"):
            body_text = f"{metric_name} hit {fmt_val} ({op_phrase})"
        else:
            body_text = f"{metric_name} hit {fmt_val} ({op_phrase} {fmt_thr})"
        if not triggered:
            body_text = f"{metric_name} = {fmt_val} (threshold {op} {fmt_thr} not met)"
        severity = str(params.get("severity") or ("warning" if triggered else "info"))
        send_live = bool(params.get("send_notification", True)) and triggered
        notif_result = _dispatch_if_live(send_live, title, body_text, severity)
        return {
            "kind": "signal",
            "action": "metric_notify",
            "listener_type": "metric",
            "product": product,
            "metric_name": metric_name,
            "units": units,
            "signal": "metric_triggered" if triggered else "neutral",
            "triggered": triggered,
            "triggered_last": triggered,
            "value": round(latest, 6),
            "threshold": thresh,
            "upper_threshold": upper,
            "operator": op,
            "notification_title": title,
            "notification_body": body_text,
            "severity": severity,
            "notified": bool(notif_result and notif_result.get("sent")),
            "notification": notif_result,
            "summary": body_text,
        }

    if action == "signal_notify":
        product = str(params.get("product") or body.get("title") or "Asset").strip()[:60] or "Asset"
        focus = str(params.get("focus") or "Strategy Score").strip()[:80] or "Strategy Score"
        direction = str(params.get("direction") or "higher_is_bullish").strip().lower()
        bull_thr = float(params.get("bullish_threshold", 0.5))
        bear_thr = float(params.get("bearish_threshold", -0.5))
        notify_on_hold = bool(params.get("notify_on_hold", False))
        decimals = max(0, min(6, int(params.get("decimals", 3))))
        units = str(params.get("units") or "").strip()[:16]
        latest = _latest_numeric(value_in if value_in is not None else params.get("value", 0.0))

        has_bool_inputs = (bullish_in is not None) or (bearish_in is not None)
        if has_bool_inputs:
            is_bull = _eval_truthy(bullish_in) if bullish_in is not None else False
            is_bear = _eval_truthy(bearish_in) if bearish_in is not None else False
            if is_bull and not is_bear:
                classification = "bullish"
            elif is_bear and not is_bull:
                classification = "bearish"
            else:
                classification = "hold"
            reason = f"{focus} ({latest:.{decimals}f}{units})" if value_in is not None else focus
        else:
            if direction == "lower_is_bullish":
                if latest <= bull_thr:
                    classification = "bullish"
                elif latest >= bear_thr:
                    classification = "bearish"
                else:
                    classification = "hold"
            else:
                if latest >= bull_thr:
                    classification = "bullish"
                elif latest <= bear_thr:
                    classification = "bearish"
                else:
                    classification = "hold"
            reason = f"{focus} = {latest:.{decimals}f}{units}"

        state_label = classification.title()  # Bullish / Bearish / Hold
        title = f"{product} is {state_label}"
        body_text = f"{product} classified as {state_label} · {reason}"
        gate_ok = True if condition_in is None else _eval_truthy(condition_in)
        triggered = bool(gate_ok and (classification in ("bullish", "bearish") or notify_on_hold))
        severity = "bullish" if classification == "bullish" else "bearish" if classification == "bearish" else "info"
        send_live = bool(params.get("send_notification", True)) and triggered
        notif_result = _dispatch_if_live(send_live, title, body_text, severity)
        return {
            "kind": "signal",
            "action": "signal_notify",
            "listener_type": "signal",
            "product": product,
            "focus": focus,
            "direction": direction,
            "classification": classification,
            "signal": classification,
            "triggered": triggered,
            "triggered_last": triggered,
            "value": round(latest, 6),
            "bullish_threshold": bull_thr,
            "bearish_threshold": bear_thr,
            "notification_title": title,
            "notification_body": body_text,
            "severity": severity,
            "notified": bool(notif_result and notif_result.get("sent")),
            "notification": notif_result,
            "summary": f"{title} ({reason})",
        }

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
            triggered, _ = _compare_metric(float(latest), op, thresh)
        return {
            "kind": "signal",
            "action": "threshold_trigger",
            "listener_type": "metric",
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
        notif_result = _dispatch_if_live(send_live, title, message, severity)
        return {
            "kind": "signal",
            "action": "notify",
            "triggered": triggered,
            "title": title,
            "message": message,
            "notification_title": title,
            "notification_body": message,
            "severity": severity,
            "notified": bool(notif_result and (notif_result.get("sent") or notif_result.get("delivered"))),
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
            req = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json", "User-Agent": "QuantLab2/2.11"}, method="POST")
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
