"""Node-based Signal Listeners, C++20 polarity/rule evaluation & Windows background daemon."""
from __future__ import annotations

import contextlib
import hashlib
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import threading
import time
import uuid

from . import native, user_paths
from .store import canonical, digest, utcnow

_TOAST_LOCAL = threading.local()


def is_toast_deferred() -> bool:
    return bool(getattr(_TOAST_LOCAL, "defer", False))


@contextlib.contextmanager
def defer_node_toasts():
    prev = is_toast_deferred()
    _TOAST_LOCAL.defer = True
    try:
        yield
    finally:
        _TOAST_LOCAL.defer = prev

SCHEMA = "quantlab2.signal-listener.v1"
EVENT_SCHEMA = "quantlab2.signal-event.v1"
MAX_LISTENERS = 64
MAX_EVENTS = 500

DEFAULT_POSITIVE_TERMS = [
    "surge", "rally", "beat", "beats", "upgrade", "growth", "expansion", "rebound",
    "strong", "robust", "bullish", "profit", "surplus", "cut rates", "rate cut",
    "easing", "dovish", "cooling inflation", "disinflation", "recovery", "record high",
]
DEFAULT_NEGATIVE_TERMS = [
    "slump", "crash", "miss", "misses", "downgrade", "recession", "contraction", "plunge",
    "weak", "crisis", "bearish", "loss", "default", "bankruptcy", "rate hike", "hawkish",
    "inflation surge", "stagflation", "layoffs", "warning", "downturn", "selloff",
]


def news_polarity_listener_template() -> dict:
    """Ready-to-deploy node-based News Polarity Signal Listener template."""
    return {
        "name": "News Polarity Evidence Listener",
        "description": "Scores incoming news headlines/articles with segregated positive & negative lexicons in C++20 OpenMP and fires a Windows notification when directional evidence exceeds thresholds.",
        "enabled": True,
        "poll_interval_seconds": 300,
        "cooldown_seconds": 900,
        "notify_windows": True,
        "source_mode": "dataset_or_feed",
        "source_config": {
            "source_id": "guardian",
            "params": {"query": "markets OR inflation OR treasury OR economy", "limit": 25},
        },
        "rule": {
            "mode": "text_polarity",
            "text_fields": ["title", "headline", "summary", "body", "text"],
            "positive_terms": list(DEFAULT_POSITIVE_TERMS),
            "negative_terms": list(DEFAULT_NEGATIVE_TERMS),
            "metric_field": "net_polarity",
            "aggregation": "mean",
            "positive_threshold": 0.22,
            "negative_threshold": -0.22,
            "min_evidence": 3,
            "positive_label": "Positive News Polarity Signal",
            "negative_label": "Negative News Polarity Signal",
        },
    }


def _listeners_dir(home: Path | str | None = None) -> Path:
    resolved = user_paths.resolve_home(home)
    d = user_paths.listeners_dir(resolved)
    d.mkdir(parents=True, exist_ok=True)
    return d


def _registry_path(home: Path | str | None = None) -> Path:
    return _listeners_dir(home) / "registry.json"


def _events_path(home: Path | str | None = None) -> Path:
    return _listeners_dir(home) / "events.jsonl"


def _daemon_path(home: Path | str | None = None) -> Path:
    return _listeners_dir(home) / "daemon.json"


def _atomic_write_json(path: Path, payload: dict | list) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    data = (json.dumps(payload, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".ql-lst-", delete=False) as stream:
        tmp = Path(stream.name)
        stream.write(data)
    try:
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def _load_registry(home: Path | str | None = None) -> list[dict]:
    path = _registry_path(home)
    if not path.is_file():
        return []
    try:
        raw = json.loads(path.read_text(encoding="utf-8-sig"))
        return list(raw.get("listeners", [])) if isinstance(raw, dict) else []
    except Exception:
        return []


def _save_registry(home: Path | str | None, items: list[dict]) -> None:
    _atomic_write_json(_registry_path(home), {"schema": SCHEMA, "updated_at": utcnow(), "listeners": items})


def _append_event(home: Path | str | None, event: dict) -> None:
    path = _events_path(home)
    path.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps(event, ensure_ascii=False, separators=(",", ":")) + "\n"
    with path.open("a", encoding="utf-8") as stream:
        stream.write(line)


def list_events(home: Path | str | None = None, limit: int = 80) -> list[dict]:
    path = _events_path(home)
    if not path.is_file():
        return []
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    events = []
    for line in lines[-max(1, min(limit, MAX_EVENTS)):]:
        line = line.strip()
        if not line:
            continue
        try:
            events.append(json.loads(line))
        except Exception:
            continue
    events.reverse()
    return events


def validate_signal_rule(rule: dict) -> dict:
    if not isinstance(rule, dict):
        raise ValueError("Signal listener rule must be a JSON object")
    mode = str(rule.get("mode", "text_polarity")).strip().lower()
    if mode not in {"text_polarity", "numeric_metric"}:
        raise ValueError("Signal listener mode must be 'text_polarity' or 'numeric_metric'")
    pos_thresh = float(rule.get("positive_threshold", 0.25))
    neg_thresh = float(rule.get("negative_threshold", -0.25))
    if not (math.isfinite(pos_thresh) and math.isfinite(neg_thresh)) or neg_thresh >= pos_thresh:
        raise ValueError("negative_threshold must be finite and strictly below positive_threshold")
    min_evidence = int(rule.get("min_evidence", 3))
    if not 1 <= min_evidence <= 100000:
        raise ValueError("min_evidence must be an integer between 1 and 100000")
    aggregation = str(rule.get("aggregation", "mean")).strip().lower()
    if aggregation not in {"mean", "sum", "latest", "max_abs"}:
        raise ValueError("aggregation must be mean, sum, latest, or max_abs")
    text_fields = rule.get("text_fields", ["title", "headline", "summary", "body", "text"])
    if not isinstance(text_fields, list) or not all(isinstance(f, str) and f.strip() for f in text_fields):
        raise ValueError("text_fields must be a list of non-empty field names")
    pos_terms = rule.get("positive_terms", DEFAULT_POSITIVE_TERMS)
    neg_terms = rule.get("negative_terms", DEFAULT_NEGATIVE_TERMS)
    if not isinstance(pos_terms, list) or not isinstance(neg_terms, list):
        raise ValueError("positive_terms and negative_terms must be lists of phrases")
    pos_terms = [str(t).strip() for t in pos_terms if str(t).strip()][:128]
    neg_terms = [str(t).strip() for t in neg_terms if str(t).strip()][:128]
    metric_field = str(rule.get("metric_field", "net_polarity")).strip() or "net_polarity"
    pos_label = str(rule.get("positive_label", "Positive Signal Triggered")).strip()[:140] or "Positive Signal Triggered"
    neg_label = str(rule.get("negative_label", "Negative Signal Triggered")).strip()[:140] or "Negative Signal Triggered"
    return {
        "mode": mode,
        "text_fields": list(text_fields)[:16],
        "positive_terms": pos_terms,
        "negative_terms": neg_terms,
        "metric_field": metric_field,
        "aggregation": aggregation,
        "positive_threshold": pos_thresh,
        "negative_threshold": neg_thresh,
        "min_evidence": min_evidence,
        "positive_label": pos_label,
        "negative_label": neg_label,
    }


def _aggregate(values: list[float], aggregation: str) -> float:
    if not values:
        return 0.0
    if aggregation == "sum":
        return float(sum(values))
    if aggregation == "latest":
        return float(values[-1])
    if aggregation == "max_abs":
        return float(max(values, key=lambda x: abs(x)))
    return float(sum(values) / len(values))


def evaluate_signal_node(service, request: dict) -> dict:
    """Evaluate a node-based `signal_listener` workflow step using C++20 accelerators."""
    if not isinstance(request, dict):
        raise ValueError("signal_listener request must be a JSON object")
    rule = validate_signal_rule(request.get("rule", request))
    records: list[dict] = []
    source_dataset_id = request.get("dataset_id")
    if isinstance(source_dataset_id, str) and re.fullmatch(r"[0-9a-f]{32}", source_dataset_id):
        snap = service.store.dataset(source_dataset_id)
        records = list(snap.get("records", []))
    elif isinstance(request.get("records"), list):
        records = [r for r in request["records"] if isinstance(r, dict)]
    elif isinstance(request.get("documents"), list):
        records = [{"text": str(d)} for d in request["documents"] if isinstance(d, str)]

    polarity_details = None
    series: list[float] = []
    evidence_count = 0

    if rule["mode"] == "text_polarity":
        # Check if records already contain numeric net_polarity (e.g., from upstream text_features node)
        precomputed = [float(r[rule["metric_field"]]) for r in records
                       if isinstance(r.get(rule["metric_field"]), (int, float))
                       and not isinstance(r.get(rule["metric_field"]), bool)
                       and math.isfinite(float(r[rule["metric_field"]]))]
        has_lex_hits = any(isinstance(r.get("positive_hits"), (int, float)) or isinstance(r.get("negative_hits"), (int, float)) for r in records)
        if precomputed and has_lex_hits:
            series = precomputed
            evidence_count = sum(1 for r in records if (r.get("positive_hits") or 0) + (r.get("negative_hits") or 0) > 0)
        else:
            docs = []
            for r in records:
                parts = [str(r[f]).strip() for f in rule["text_fields"] if isinstance(r.get(f), str) and r[f].strip()]
                if parts:
                    docs.append("\n".join(parts))
            if docs:
                batch = native.run("text_polarity_batch", {
                    "documents": docs[:5000],
                    "positive_terms": rule["positive_terms"],
                    "negative_terms": rule["negative_terms"],
                })
                scored_docs = batch.get("documents", [])
                series = [float(d["net_polarity"]) for d in scored_docs]
                evidence_count = sum(1 for d in scored_docs if (d.get("positive_hits", 0) + d.get("negative_hits", 0)) > 0)
                polarity_details = {
                    "document_count": len(docs),
                    "total_positive_hits": int(batch.get("total_positive_hits", 0)),
                    "total_negative_hits": int(batch.get("total_negative_hits", 0)),
                    "aggregate_net_polarity": float(batch.get("aggregate_net_polarity", 0.0)),
                    "engine": batch.get("engine", "C++20 OpenMP"),
                }
    else:
        field = rule["metric_field"]
        for r in records:
            v = r.get(field)
            if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(float(v)):
                series.append(float(v))
        evidence_count = len(series)

    agg_value = _aggregate(series, rule["aggregation"]) if series else 0.0
    eval_res = native.run("evaluate_signal_rule", {
        "value": agg_value,
        "positive_threshold": rule["positive_threshold"],
        "negative_threshold": rule["negative_threshold"],
        "evidence_count": float(evidence_count),
        "min_evidence": float(rule["min_evidence"]),
    })
    signal = str(eval_res["signal"])
    triggered = bool(eval_res["triggered"])
    label = rule["positive_label"] if signal == "positive" else rule["negative_label"] if signal == "negative" else "No Signal (Neutral / Insufficient Evidence)"
    summary = (
        f"{label}: score={agg_value:+.4f} "
        f"(pos>={rule['positive_threshold']:+.3f}, neg<={rule['negative_threshold']:+.3f}), "
        f"evidence={evidence_count}/{rule['min_evidence']}"
    )
    out = {
        "kind": "signal_listener",
        "status": "succeeded",
        "signal": signal,
        "triggered": triggered,
        "value": round(agg_value, 6),
        "evidence_count": int(evidence_count),
        "min_evidence": int(rule["min_evidence"]),
        "strength": round(float(eval_res.get("strength", 0.0)), 6),
        "label": label,
        "summary": summary,
        "records_evaluated": len(records),
        "dataset_id": source_dataset_id,
        "rule": rule,
        "engine": eval_res.get("engine", "C++20"),
    }
    if polarity_details is not None:
        out["polarity"] = polarity_details
    if request.get("notify_windows") and triggered:
        out["notification"] = send_windows_notification(
            f"QuantLab2 Signal: {label}",
            summary,
            severity="bullish" if signal == "positive" else "bearish",
        )
    return out


def _ensure_windows_aumid() -> str:
    """Register QuantLab2.Desktop AppUserModelID under HKCU so Windows notifications show QuantLab2."""
    app_id = "QuantLab2.Desktop"
    if os.name != "nt":
        return app_id
    try:
        import winreg
        root = Path(__file__).resolve().parent.parent
        ico = root / "desktop" / "quantlab2.ico"
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, r"Software\Classes\AppUserModelId\QuantLab2.Desktop") as key:
            winreg.SetValueEx(key, "DisplayName", 0, winreg.REG_SZ, "QuantLab2")
            if ico.is_file():
                winreg.SetValueEx(key, "IconUri", 0, winreg.REG_SZ, str(ico))
    except OSError:
        pass
    return app_id


def send_windows_notification(title: str, message: str, severity: str = "info", tag: str = "quantlab2") -> dict:
    """Display a native Windows 10/11 notification directly from quantlab-listener.exe (QuantLab2, never PowerShell)."""
    title = str(title or "QuantLab2")[:120]
    message = str(message or "")[:400]
    if os.name != "nt" or os.environ.get("QUANTLAB_DISABLE_TOASTS") == "1":
        return {"sent": False, "reason": "skipped_in_non_windows_or_test_env", "title": title, "message": message}
    app_id = _ensure_windows_aumid()
    root = Path(__file__).resolve().parent.parent
    exe = root / "build" / "quantlab-listener.exe"
    if not exe.is_file():
        return {"sent": False, "reason": "native_listener_binary_missing", "app_id": app_id, "source": "QuantLab2", "title": title, "message": message}
    try:
        payload = json.dumps({"title": title, "message": message, "severity": severity, "tag": tag}, ensure_ascii=False).encode("utf-8")
        proc = subprocess.run(
            [str(exe), "--notify-stdin", "--app-root", str(root)],
            input=payload,
            capture_output=True,
            timeout=10,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        out = proc.stdout.decode("utf-8", errors="replace").strip()
        if out.startswith("{"):
            parsed = json.loads(out)
            parsed.update(title=title, message=message, delivered=bool(parsed.get("sent")))
            return parsed
        sent = proc.returncode == 0
        return {"sent": sent, "delivered": sent, "method": "native_cpp_winrt_toast", "app_id": app_id, "source": "QuantLab2", "title": title, "message": message}
    except Exception as exc:
        return {"sent": False, "delivered": False, "error": str(exc)[:200], "source": "QuantLab2", "title": title, "message": message}


def save_listener(service, body: dict) -> dict:
    """Create or update a persistent node-based Signal Listener in <UserData>/listeners/."""
    if not isinstance(body, dict):
        raise ValueError("Listener payload must be a JSON object")
    name = str(body.get("name", "")).strip()
    if not 1 <= len(name) <= 160:
        raise ValueError("Listener name must be 1 to 160 characters")
    description = str(body.get("description", "")).strip()[:500]
    enabled = bool(body.get("enabled", True))
    poll_interval = int(body.get("poll_interval_seconds", 300))
    if not 15 <= poll_interval <= 86400:
        raise ValueError("poll_interval_seconds must be between 15 and 86400")
    cooldown = int(body.get("cooldown_seconds", 900))
    if not 0 <= cooldown <= 604800:
        raise ValueError("cooldown_seconds must be between 0 and 604800")
    notify_windows = bool(body.get("notify_windows", True))
    notify_on_state_change = bool(body.get("notify_on_state_change", False))
    listener_type = str(body.get("listener_type", "signal" if body.get("graph_id") else "metric")).strip().lower()
    if listener_type not in {"metric", "signal", "node_graph"}:
        listener_type = "signal"
    product = str(body.get("product", "")).strip()[:60]
    graph_id = body.get("graph_id")
    if graph_id is not None and (not isinstance(graph_id, str) or not re.fullmatch(r"[0-9a-f]{32}", graph_id)):
        raise ValueError("graph_id must be a saved 32-hex workflow graph ID or null")
    raw_rule = body.get("rule")
    if graph_id and (raw_rule is None or (isinstance(raw_rule, dict) and raw_rule.get("mode") in {"node_graph", "metric", "signal"})):
        rule = {"mode": "node_graph", "listener_type": listener_type}
    else:
        rule = validate_signal_rule(raw_rule if isinstance(raw_rule, dict) else {})
    dataset_id = body.get("dataset_id")
    if dataset_id is not None and (not isinstance(dataset_id, str) or not re.fullmatch(r"[0-9a-f]{32}", dataset_id)):
        raise ValueError("dataset_id must be a saved 32-hex dataset ID or null")
    source_config = body.get("source_config")
    if source_config is not None and not isinstance(source_config, dict):
        raise ValueError("source_config must be a JSON object or null")

    items = _load_registry(service.store.home)
    listener_id = str(body.get("id", "")).strip() or uuid.uuid4().hex
    if not re.fullmatch(r"[0-9a-f]{32}", listener_id):
        raise ValueError("Listener ID must be a 32-hex identifier")

    existing = next((x for x in items if x["id"] == listener_id), None)
    if existing is None and len(items) >= MAX_LISTENERS:
        raise ValueError(f"Maximum of {MAX_LISTENERS} listeners reached")

    now = utcnow()
    entry = {
        "schema": SCHEMA,
        "id": listener_id,
        "name": name,
        "description": description,
        "listener_type": listener_type,
        "product": product,
        "enabled": enabled,
        "poll_interval_seconds": poll_interval,
        "cooldown_seconds": cooldown,
        "notify_windows": notify_windows,
        "notify_on_state_change": notify_on_state_change,
        "graph_id": graph_id,
        "dataset_id": dataset_id,
        "source_config": source_config,
        "rule": rule,
        "created_at": existing["created_at"] if existing else now,
        "updated_at": now,
        "last_checked_at": existing.get("last_checked_at") if existing else None,
        "last_triggered_at": existing.get("last_triggered_at") if existing else None,
        "last_triggered_epoch": existing.get("last_triggered_epoch", 0.0) if existing else 0.0,
        "last_checked_epoch": existing.get("last_checked_epoch", 0.0) if existing else 0.0,
        "last_signal": existing.get("last_signal", "neutral") if existing else "neutral",
        "last_summary": existing.get("last_summary", "Not yet evaluated") if existing else "Not yet evaluated",
        "trigger_count": int(existing.get("trigger_count", 0)) if existing else 0,
    }
    if existing is not None:
        items = [entry if x["id"] == listener_id else x for x in items]
    else:
        items.append(entry)
    _save_registry(service.store.home, items)
    return entry


def delete_listener(home: Path | str | None, listener_id: str) -> dict:
    items = _load_registry(home)
    remaining = [x for x in items if x["id"] != listener_id]
    if len(remaining) == len(items):
        raise ValueError("Listener not found")
    _save_registry(home, remaining)
    return {"deleted": True, "id": listener_id}


def evaluate_listener(service, listener_id: str, *, notify: bool = True, force: bool = False) -> dict:
    """Evaluate one saved listener, apply cooldown, persist history, and fire Windows notification."""
    items = _load_registry(service.store.home)
    listener = next((x for x in items if x["id"] == listener_id), None)
    if listener is None:
        raise ValueError("Listener not found")

    now_epoch = time.time()
    now_iso = utcnow()
    eval_req: dict = {"rule": listener["rule"], "notify_windows": False}

    # Resolve input data: 1) live source fetch if configured & connected, 2) pinned dataset_id, 3) graph_id
    fetched_dataset_id = None
    source_error = None
    if listener.get("graph_id"):
        try:
            with defer_node_toasts():
                graph_run = service.graph_run({"graph_id": listener["graph_id"]})
            workflow = service.store.workflow(graph_run["workflow_id"]) if graph_run.get("workflow_id") else {}
            steps = workflow.get("steps") or graph_run.get("steps") or []
            res = None
            for st in reversed(steps):
                if not isinstance(st, dict) or st.get("status") != "completed":
                    continue
                op = st.get("operation")
                out_meta = st.get("output") or {}
                if op == "signal_listener" and isinstance(out_meta, dict):
                    res = dict(out_meta)
                    break
                if op in {"listener_action", "logic", "control"} and isinstance(out_meta, dict) and out_meta.get("blob_hash"):
                    blob = service.store.read_blob(out_meta["blob_hash"])
                    if isinstance(blob, dict):
                        act = str(blob.get("action") or "").lower()
                        trig = bool(blob.get("triggered") or blob.get("triggered_last") or blob.get("result") or blob.get("last_value"))
                        val = blob.get("value")
                        if not isinstance(val, (int, float)):
                            val = 1.0 if trig else 0.0
                        if act == "signal_notify":
                            cls = str(blob.get("classification") or "hold").lower()
                            res = {
                                "listener_type": "signal",
                                "product": str(blob.get("product") or listener.get("product") or ""),
                                "classification": cls,
                                "signal": cls,
                                "triggered": trig,
                                "value": float(val),
                                "evidence_count": 1,
                                "notification_title": str(blob.get("notification_title") or f"{blob.get('product', 'Asset')} is {cls.title()}"),
                                "notification_body": str(blob.get("notification_body") or blob.get("summary") or ""),
                                "severity": str(blob.get("severity") or cls),
                                "summary": str(blob.get("summary") or blob.get("notification_body") or ""),
                            }
                        elif act == "metric_notify":
                            res = {
                                "listener_type": "metric",
                                "product": str(blob.get("product") or listener.get("product") or ""),
                                "metric_name": str(blob.get("metric_name") or ""),
                                "signal": "metric_triggered" if trig else "neutral",
                                "triggered": trig,
                                "value": float(val),
                                "evidence_count": 1,
                                "notification_title": str(blob.get("notification_title") or f"QuantLab2 Metric: {listener['name']}"),
                                "notification_body": str(blob.get("notification_body") or blob.get("summary") or ""),
                                "severity": str(blob.get("severity") or ("warning" if trig else "info")),
                                "summary": str(blob.get("summary") or blob.get("notification_body") or ""),
                            }
                        else:
                            res = {
                                "listener_type": str(blob.get("listener_type") or listener.get("listener_type") or "signal"),
                                "signal": str(blob.get("signal") or ("triggered" if trig else "neutral")),
                                "triggered": trig,
                                "value": float(val),
                                "evidence_count": int(blob.get("count", 1 if trig else 0)),
                                "notification_title": str(blob.get("notification_title") or blob.get("title") or f"QuantLab2: {listener['name']}"),
                                "notification_body": str(blob.get("notification_body") or blob.get("summary") or blob.get("message") or ""),
                                "severity": str(blob.get("severity") or "info"),
                                "summary": str(blob.get("summary") or blob.get("message") or f"Graph node {st.get('step_id')}: {'triggered' if trig else 'idle'}"),
                            }
                        break
            if res is not None:
                eval_result = res
            else:
                for st in reversed(steps):
                    did = st.get("dataset_id") or (st.get("output") or {}).get("dataset_id")
                    if isinstance(did, str) and re.fullmatch(r"[0-9a-f]{32}", did):
                        fetched_dataset_id = did
                        break
                if listener.get("rule", {}).get("mode") == "node_graph":
                    eval_result = {"signal": "neutral", "triggered": False, "value": 0.0, "evidence_count": 0, "summary": "Graph completed without a trigger node"}
                else:
                    eval_req["dataset_id"] = fetched_dataset_id or listener.get("dataset_id")
                    eval_result = evaluate_signal_node(service, eval_req)
        except Exception as exc:
            source_error = str(exc)[:300]
            eval_result = {"signal": "neutral", "triggered": False, "value": 0.0, "evidence_count": 0, "summary": f"Graph evaluation error: {source_error}"}
    else:
        src = listener.get("source_config")
        if isinstance(src, dict) and src.get("source_id") and not listener.get("dataset_id"):
            try:
                fetched = service.fetch(src["source_id"], src.get("params") or {})
                fetched_dataset_id = fetched.get("dataset", {}).get("id") or fetched.get("id")
            except Exception as exc:
                source_error = str(exc)[:300]
        eval_req["dataset_id"] = fetched_dataset_id or listener.get("dataset_id")
        eval_result = evaluate_signal_node(service, eval_req)

    prev_signal = str(listener.get("last_signal", "neutral"))
    curr_signal = str(eval_result.get("signal", "neutral"))
    triggered = bool(eval_result.get("triggered"))
    state_unchanged_skip = bool(triggered and not force and listener.get("notify_on_state_change") and curr_signal == prev_signal)
    in_cooldown = False
    if triggered and not force:
        elapsed = now_epoch - float(listener.get("last_triggered_epoch", 0.0))
        if elapsed < float(listener.get("cooldown_seconds", 900)):
            in_cooldown = True

    notified = False
    notification_result = None
    notif_title = str(eval_result.get("notification_title") or f"QuantLab2: {listener['name']}")
    notif_body = str(eval_result.get("notification_body") or eval_result.get("summary") or "")
    notif_sev = str(eval_result.get("severity") or ("bullish" if curr_signal in ("positive", "bullish") else "bearish" if curr_signal in ("negative", "bearish") else "info"))
    if triggered and not in_cooldown and not state_unchanged_skip and notify and listener.get("notify_windows", True):
        notification_result = send_windows_notification(
            notif_title,
            notif_body,
            severity=notif_sev,
            tag=listener["id"][:12],
        )
        notified = bool(notification_result.get("sent"))

    if eval_result.get("listener_type"):
        listener["listener_type"] = eval_result["listener_type"]
    if eval_result.get("product"):
        listener["product"] = eval_result["product"]
    listener["last_checked_at"] = now_iso
    listener["last_checked_epoch"] = now_epoch
    listener["last_signal"] = curr_signal
    listener["last_summary"] = eval_result["summary"]
    if triggered and not in_cooldown and not state_unchanged_skip:
        listener["last_triggered_at"] = now_iso
        listener["last_triggered_epoch"] = now_epoch
        listener["trigger_count"] = int(listener.get("trigger_count", 0)) + 1
    _save_registry(service.store.home, items)

    event = {
        "schema": EVENT_SCHEMA,
        "id": uuid.uuid4().hex,
        "listener_id": listener["id"],
        "listener_name": listener["name"],
        "listener_type": listener.get("listener_type", "signal"),
        "product": listener.get("product", ""),
        "timestamp": now_iso,
        "signal": curr_signal,
        "triggered": triggered,
        "in_cooldown": in_cooldown or state_unchanged_skip,
        "notified": notified,
        "notification_title": notif_title,
        "value": eval_result["value"],
        "evidence_count": eval_result["evidence_count"],
        "summary": eval_result["summary"],
        "source_error": source_error,
    }
    _append_event(service.store.home, event)
    return {"listener": listener, "evaluation": eval_result, "event": event, "notification": notification_result}


def tick_due_listeners(service, *, notify: bool = True, force: bool = False) -> dict:
    """Evaluate all enabled listeners whose poll interval has elapsed."""
    items = _load_registry(service.store.home)
    now_epoch = time.time()
    checked = []
    triggered_alerts = []
    for item in items:
        if not item.get("enabled", True):
            continue
        due = force or (now_epoch - float(item.get("last_checked_epoch", 0.0)) >= float(item.get("poll_interval_seconds", 300)))
        if not due:
            continue
        res = evaluate_listener(service, item["id"], notify=notify, force=force)
        checked.append(res["event"])
        if res["event"]["triggered"] and not res["event"]["in_cooldown"]:
            triggered_alerts.append(res["event"])
    return {"checked": len(checked), "triggered": len(triggered_alerts), "events": checked, "alerts": triggered_alerts}


def _pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if os.name == "nt":
        import ctypes
        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        handle = ctypes.windll.kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid))
        if not handle:
            return False
        try:
            code = ctypes.c_ulong(0)
            ok = ctypes.windll.kernel32.GetExitCodeProcess(handle, ctypes.byref(code))
            return bool(ok and code.value == 259)  # STILL_ACTIVE
        finally:
            ctypes.windll.kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def _stop_event_name(home: Path) -> str:
    h = hashlib.sha256(str(home.resolve()).lower().encode("utf-8")).hexdigest()[:16]
    return f"Local\\QuantLab2SignalListenerStop_{h}"


def _autostart_value_name() -> str:
    return "QuantLab2SignalListener"


def get_autostart() -> bool:
    if os.name != "nt":
        return False
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run", 0, winreg.KEY_READ) as key:
            winreg.QueryValueEx(key, _autostart_value_name())
            return True
    except OSError:
        return False


def set_autostart(home: Path | str | None, enabled: bool) -> dict:
    if os.name != "nt":
        return {"enabled": False, "supported": False}
    import winreg
    resolved = user_paths.resolve_home(home)
    root = Path(__file__).resolve().parent.parent
    exe = root / "build" / "quantlab-listener.exe"
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run", 0, winreg.KEY_SET_VALUE) as key:
        if enabled:
            if exe.is_file():
                cmd = f'"{exe}" --home "{resolved}" --python "{sys.executable}" --app-root "{root}"'
            else:
                pyw = Path(sys.executable).with_name("pythonw.exe")
                interp = pyw if pyw.is_file() else Path(sys.executable)
                cmd = f'"{interp}" -m quantlab --home "{resolved}" listener-daemon'
            winreg.SetValueEx(key, _autostart_value_name(), 0, winreg.REG_SZ, cmd)
        else:
            try:
                winreg.DeleteValue(key, _autostart_value_name())
            except FileNotFoundError:
                pass
    return {"enabled": get_autostart(), "supported": True}


def daemon_status(home: Path | str | None = None) -> dict:
    resolved = user_paths.resolve_home(home)
    path = _daemon_path(resolved)
    root = Path(__file__).resolve().parent.parent
    native_exe = root / "build" / "quantlab-listener.exe"
    info = {}
    if path.is_file():
        try:
            info = json.loads(path.read_text(encoding="utf-8-sig"))
        except Exception:
            info = {}
    pid = int(info.get("pid", 0))
    running = _pid_alive(pid)
    return {
        "running": running,
        "pid": pid if running else None,
        "started_at": info.get("started_at") if running else None,
        "mode": info.get("mode", "native_cpp20_tray" if native_exe.is_file() else "python_background") if running else None,
        "native_daemon_available": native_exe.is_file(),
        "autostart": get_autostart(),
        "home": str(resolved),
    }


def start_daemon(home: Path | str | None = None) -> dict:
    resolved = user_paths.resolve_home(home)
    status = daemon_status(resolved)
    if status["running"]:
        return status
    root = Path(__file__).resolve().parent.parent
    native_exe = root / "build" / "quantlab-listener.exe"
    creation = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0) | getattr(subprocess, "CREATE_NO_WINDOW", 0)
    if os.name == "nt" and native_exe.is_file():
        cmd = [str(native_exe), "--home", str(resolved), "--python", sys.executable, "--app-root", str(root)]
        mode = "native_cpp20_tray"
    else:
        pyw = Path(sys.executable).with_name("pythonw.exe") if os.name == "nt" else Path(sys.executable)
        interp = pyw if pyw.is_file() else Path(sys.executable)
        cmd = [str(interp), "-m", "quantlab", "--home", str(resolved), "listener-daemon"]
        mode = "python_background"
    proc = subprocess.Popen(
        cmd,
        cwd=str(root),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=creation if os.name == "nt" else 0,
    )
    _atomic_write_json(_daemon_path(resolved), {
        "pid": proc.pid,
        "mode": mode,
        "started_at": utcnow(),
        "home": str(resolved),
    })
    return daemon_status(resolved)


def stop_daemon(home: Path | str | None = None) -> dict:
    resolved = user_paths.resolve_home(home)
    status = daemon_status(resolved)
    pid = status.get("pid")
    if os.name == "nt":
        # Signal graceful stop event first for native C++20 daemon
        import ctypes
        EVENT_MODIFY_STATE = 0x0002
        ev = ctypes.windll.kernel32.OpenEventW(EVENT_MODIFY_STATE, False, _stop_event_name(resolved))
        if ev:
            ctypes.windll.kernel32.SetEvent(ev)
            ctypes.windll.kernel32.CloseHandle(ev)
            time.sleep(0.3)
    if pid and _pid_alive(pid):
        if os.name == "nt":
            subprocess.run(
                ["taskkill", "/PID", str(pid), "/T", "/F"],
                capture_output=True, timeout=10,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        else:
            try:
                os.kill(pid, 15)
            except OSError:
                pass
    _daemon_path(resolved).unlink(missing_ok=True)
    return daemon_status(resolved)


def overview(home: Path | str | None = None) -> dict:
    resolved = user_paths.resolve_home(home)
    return {
        "listeners": _load_registry(resolved),
        "events": list_events(resolved, limit=60),
        "daemon": daemon_status(resolved),
        "template": news_polarity_listener_template(),
    }


def run_daemon_loop(home: Path | str | None = None, interval: float = 15.0) -> None:
    """Fallback Python background daemon loop (used when native exe is not present)."""
    from .service import Service
    resolved = user_paths.resolve_home(home)
    _atomic_write_json(_daemon_path(resolved), {
        "pid": os.getpid(),
        "mode": "python_background",
        "started_at": utcnow(),
        "home": str(resolved),
    })
    service = Service(resolved)
    try:
        while True:
            try:
                tick_due_listeners(service, notify=True, force=False)
            except Exception:
                pass
            time.sleep(max(5.0, float(interval)))
    except KeyboardInterrupt:
        pass
