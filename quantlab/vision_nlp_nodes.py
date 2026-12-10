"""Thin bridge to C++20 Computer Vision (OpenCV 4.12) and NLP (Eigen 3.4 + OpenCV) engines."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from . import native


def run_vision_node(
    operation: str,
    inputs: dict[str, Any],
    params: dict[str, Any] | None = None,
    *,
    export_dir: Path | None = None,
) -> dict[str, Any]:
    p = dict(params or {})
    op = str(operation or "inspect").strip().lower()
    payload: dict[str, Any] = {"operation": op}
    payload.update({k: v for k, v in p.items() if v is not None})

    img_in = inputs.get("image")
    if isinstance(img_in, dict) and img_in.get("path"):
        payload.setdefault("image_path", str(img_in["path"]))
    elif isinstance(img_in, str) and img_in:
        payload.setdefault("image_path", img_in)

    img_b = inputs.get("image_b")
    if isinstance(img_b, dict) and img_b.get("path"):
        payload.setdefault("image_b", str(img_b["path"]))
    elif isinstance(img_b, str) and img_b:
        payload.setdefault("image_b", img_b)

    if op == "change_detect" and "image_a" not in payload and "image_path" in payload:
        payload["image_a"] = payload.pop("image_path")

    if op == "spectral_index":
        a = inputs.get("band_a")
        b = inputs.get("band_b")
        if isinstance(a, dict) and a.get("kind") == "series":
            payload["band_a"] = [float(x) for x in a["values"] if x is not None]
        if isinstance(b, dict) and b.get("kind") == "series":
            payload["band_b"] = [float(x) for x in b["values"] if x is not None]

    if export_dir is not None and op in {"transform", "edges_contours", "morphology", "segment", "features", "object_detect", "auto_label", "change_detect"}:
        if not payload.get("output_path"):
            export_dir.mkdir(parents=True, exist_ok=True)
            payload["output_path"] = str(export_dir / f"vision_{op}.png")

    res = native.run("vision_compute", payload)
    if res.get("output_image"):
        res["kind"] = "image"
        res["path"] = res["output_image"]
    return res


def run_nlp_node(operation: str, inputs: dict[str, Any], params: dict[str, Any] | None = None) -> dict[str, Any]:
    p = dict(params or {})
    op = str(operation or "tfidf").strip().lower()
    payload: dict[str, Any] = {"operation": op}
    payload.update({k: v for k, v in p.items() if v is not None})

    docs_in = inputs.get("documents") or inputs.get("table") or inputs.get("text")
    if op in {"summarize", "extract_entities"}:
        if isinstance(docs_in, str):
            payload["text"] = docs_in
        elif isinstance(docs_in, list):
            payload["text"] = " ".join(str(x) for x in docs_in)
        elif isinstance(docs_in, dict) and isinstance(docs_in.get("rows"), list):
            col = str(p.get("text_column") or "")
            if not col and docs_in["rows"]:
                col = next((k for k, v in docs_in["rows"][0].items() if isinstance(v, str)), "")
            payload["text"] = " ".join(str(r.get(col, "")) for r in docs_in["rows"])
    else:
        if isinstance(docs_in, list):
            payload["documents"] = [str(x) for x in docs_in]
        elif isinstance(docs_in, str):
            payload["documents"] = [s.strip() for s in docs_in.splitlines() if s.strip()]
        elif isinstance(docs_in, dict) and isinstance(docs_in.get("rows"), list):
            col = str(p.get("text_column") or "")
            if not col and docs_in["rows"]:
                col = next((k for k, v in docs_in["rows"][0].items() if isinstance(v, str)), "")
            payload["documents"] = [str(r.get(col, "")) for r in docs_in["rows"]]
    return native.run("nlp_compute", payload)
