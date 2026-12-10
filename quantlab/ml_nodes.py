"""Thin bridge to C++20 Machine Learning & AI Engine.

Delegates all training, prediction, clustering, PCA, anomaly detection,
evaluation, and ONNX deep-learning inference natively to quantlab-core.exe
(OpenCV 4.12 cv::ml, Microsoft LightGBM 4.7, Eigen 3.4, ONNX Runtime 1.32).
"""
from __future__ import annotations

from pathlib import Path
from typing import Any
import uuid

from . import native


def _flatten_numeric(row: dict[str, Any], prefix: str = "") -> dict[str, float]:
    out: dict[str, float] = {}
    for k, v in row.items():
        key = f"{prefix}.{k}" if prefix else str(k)
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            out[key] = float(v)
        elif isinstance(v, dict):
            out.update(_flatten_numeric(v, key))
    return out


def _table_to_xy(table: Any, target_col: str | None = None, feature_cols: list[str] | None = None):
    if not isinstance(table, dict) or not isinstance(table.get("rows"), list) or not table["rows"]:
        raise ValueError("ML nodes require a non-empty Table input")
    flat_rows = [_flatten_numeric(r) for r in table["rows"] if isinstance(r, dict)]
    if not flat_rows:
        raise ValueError("ML nodes require a non-empty Table input")
    num_cols = list(flat_rows[0].keys())
    if not num_cols:
        raise ValueError("Input table has no numeric columns")
    tgt = target_col or num_cols[-1]
    feats = list(feature_cols) if feature_cols else [c for c in num_cols if c != tgt]
    if not feats:
        raise ValueError("Select at least one numeric feature column")
    X, y = [], []
    for r in flat_rows:
        vals = [r.get(c) for c in feats]
        if any(v is None for v in vals):
            continue
        if target_col is not None or tgt in r:
            yv = r.get(tgt)
            if yv is None:
                continue
            y.append(float(yv))
        X.append([float(v) for v in vals])
    return X, y, feats, tgt


def run_ml_node(
    operation: str,
    inputs: dict[str, Any],
    params: dict[str, Any] | None = None,
    *,
    model_dir: Path | None = None,
) -> dict[str, Any]:
    p = dict(params or {})
    op = str(operation or "train").strip().lower()

    if op == "train":
        algo = str(p.get("algorithm", "lightgbm_regressor"))
        X, y, feats, tgt = _table_to_xy(inputs.get("table"), p.get("target"), p.get("features"))
        task = str(p.get("task") or ("classification" if ("classifier" in algo or algo in {"naive_bayes", "logistic_regression", "adaboost"}) else "regression"))
        model_path = ""
        if model_dir is not None and algo not in {"ridge_regression", "lasso_regression", "elastic_net", "logistic_regression"}:
            model_dir.mkdir(parents=True, exist_ok=True)
            ext = ".txt" if "lightgbm" in algo or algo == "gradient_boosting" else ".yml"
            model_path = str(model_dir / f"model_{algo}_{uuid.uuid4().hex[:8]}{ext}")
        payload = {k: v for k, v in p.items() if k not in {"target", "features"}}
        payload.update({"algorithm": algo, "task": task, "X": X, "y": y, "model_path": model_path})
        res = native.run("ml_train", payload)
        res["kind"] = "model"
        res["feature_names"] = feats
        res["target"] = tgt
        res["num_classes"] = len({int(round(v)) for v in y}) if task == "classification" else 1
        return res

    if op == "predict":
        model = inputs.get("model")
        if not isinstance(model, dict) or model.get("kind") != "model":
            raise ValueError("Model Predict requires a trained Model input")
        feats = model.get("feature_names")
        X, _, _, _ = _table_to_xy(inputs.get("table"), target_col=None, feature_cols=feats)
        algo = str(model.get("algorithm", ""))
        if algo in {"ridge_regression", "lasso_regression", "elastic_net", "logistic_regression"}:
            coefs = model.get("coefficients", [])
            b = float(model.get("intercept", 0.0))
            preds = []
            for row in X:
                val = b + sum(c * xv for c, xv in zip(coefs, row))
                if algo == "logistic_regression":
                    import math
                    val = 1.0 if (1.0 / (1.0 + math.exp(-max(-30.0, min(30.0, val))))) >= 0.5 else 0.0
                preds.append(val)
            return {"kind": "series", "name": f"{algo}_pred", "values": preds, "engine": "C++20/Eigen"}
        res = native.run("ml_predict", {
            "algorithm": algo,
            "model_path": model.get("model_path", ""),
            "task": model.get("task", "regression"),
            "num_classes": int(model.get("num_classes", 1)),
            "X": X,
        })
        return {"kind": "series", "name": f"{algo}_pred", "values": res["predictions"], "engine": res.get("engine")}

    if op in ("unsupervised", "kmeans", "gmm", "pca", "anomaly_detection"):
        algo = str(p.get("algorithm", op if op != "unsupervised" else "kmeans"))
        X, _, feats, _ = _table_to_xy(inputs.get("table"), target_col=None, feature_cols=p.get("features"))
        payload = {k: v for k, v in p.items() if k != "features"}
        payload.update({"algorithm": algo, "X": X})
        res = native.run("ml_unsupervised", payload)
        res["feature_names"] = feats
        return res

    if op == "evaluate":
        y_true = inputs.get("y_true")
        y_pred = inputs.get("y_pred")
        if isinstance(y_true, dict) and y_true.get("kind") == "series":
            y_true = [float(x) for x in y_true["values"] if x is not None]
        if isinstance(y_pred, dict) and y_pred.get("kind") == "series":
            y_pred = [float(x) for x in y_pred["values"] if x is not None]
        return native.run("ml_evaluate", {
            "y_true": y_true, "y_pred": y_pred, "task": str(p.get("task", "regression")),
        })

    if op == "onnx_infer":
        X, _, feats, _ = _table_to_xy(inputs.get("table"), target_col=None, feature_cols=p.get("features"))
        res = native.run("onnx_infer", {"model_path": str(p.get("model_path", "")), "X": X})
        res["feature_names"] = feats
        return res

    raise ValueError(f"Unsupported ML operation: {operation}")
