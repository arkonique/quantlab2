"""Canonical typed port definitions and compatibility rules for QuantLab2 node graphs."""
from __future__ import annotations

PORT_TYPES: dict[str, dict[str, str]] = {
    "table": {"label": "Table", "color": "#3B82F6", "shape": "square"},
    "dataset": {"label": "Table", "color": "#3B82F6", "shape": "square"},
    "dataset_id": {"label": "Table", "color": "#3B82F6", "shape": "square"},
    "series": {"label": "Series", "color": "#06B6D4", "shape": "circle"},
    "ohlcv": {"label": "OHLCV", "color": "#14B8A6", "shape": "circle"},
    "number": {"label": "Float", "color": "#10B981", "shape": "circle"},
    "integer": {"label": "Int", "color": "#84CC16", "shape": "circle"},
    "boolean": {"label": "Bool", "color": "#F59E0B", "shape": "diamond"},
    "string": {"label": "Text", "color": "#EC4899", "shape": "circle"},
    "array": {"label": "Array", "color": "#6366F1", "shape": "square"},
    "image": {"label": "Image", "color": "#A855F7", "shape": "square"},
    "model": {"label": "Model", "color": "#7C3AED", "shape": "diamond"},
    "plot": {"label": "Plot", "color": "#F43F5E", "shape": "square"},
    "plot_id": {"label": "Plot", "color": "#F43F5E", "shape": "square"},
    "signal": {"label": "Signal", "color": "#F97316", "shape": "diamond"},
    "experiment_id": {"label": "Model", "color": "#7C3AED", "shape": "diamond"},
    "script_id": {"label": "Run", "color": "#64748B", "shape": "circle"},
    "artifact_id": {"label": "Artifact", "color": "#64748B", "shape": "circle"},
    "preview_id": {"label": "Preview", "color": "#EC4899", "shape": "circle"},
    "sha256": {"label": "Hash", "color": "#94A3B8", "shape": "circle"},
    "json": {"label": "Object", "color": "#94A3B8", "shape": "circle"},
    "any": {"label": "Any", "color": "#CBD5E1", "shape": "circle"},
}

TABLE_TYPES = frozenset({"table", "dataset", "dataset_id"})
NUMERIC_TYPES = frozenset({"number", "integer"})
SERIES_LIKE_TYPES = frozenset({"series", "ohlcv"})
VALUE_TYPES = frozenset({"number", "integer", "boolean", "string", "array", "series", "ohlcv", "table", "dataset", "dataset_id", "signal", "json"})


def normalize_port_type(port_type: str | None) -> str:
    value = str(port_type or "json").strip().lower()
    if value in {"float", "double"}:
        return "number"
    if value in {"int"}:
        return "integer"
    if value in {"bool"}:
        return "boolean"
    if value in {"str", "text"}:
        return "string"
    if value in {"plot_data"}:
        return "table"
    if value in {"object", "dict"}:
        return "json"
    return value if value in PORT_TYPES else "json"


def types_compatible(source_type: str, target_type: str) -> bool:
    """Strict type compatibility check enforced across frontend and backend."""
    src = normalize_port_type(source_type)
    dst = normalize_port_type(target_type)
    if src == dst:
        return True
    if dst == "any":
        return True
    # Plot outputs can ONLY connect to plot inputs (never into data, series, or generic json)
    if src in {"plot", "plot_id"} or dst in {"plot", "plot_id"}:
        return src in {"plot", "plot_id"} and dst in {"plot", "plot_id"}
    # Image outputs only feed image or table/dataset inputs where explicitly accepted
    if dst == "image":
        return src in {"image", "dataset", "dataset_id", "table"}
    if src == "image":
        return dst in {"image", "dataset", "dataset_id", "table"}
    # Model artifacts only feed model/experiment inputs
    if dst in {"model", "experiment_id"}:
        return src in {"model", "experiment_id"}
    if src in {"model", "experiment_id"}:
        return dst in {"model", "experiment_id"}
    # Tables / datasets
    if src in TABLE_TYPES and dst in TABLE_TYPES:
        return True
    # Series & OHLCV: OHLCV can feed series (extracts close), tables cannot silently bypass into series-only indicators
    if src == "ohlcv" and dst == "series":
        return True
    if src in SERIES_LIKE_TYPES and dst in TABLE_TYPES:
        return True
    # Numeric promotion: integer -> number; number/integer -> series (broadcast scalar)
    if src == "integer" and dst == "number":
        return True
    if src in NUMERIC_TYPES and dst == "array":
        return False
    # Boolean can feed signal
    if src == "boolean" and dst == "signal":
        return True
    if src == "signal" and dst == "boolean":
        return True
    # Generic JSON parameter input accepts scalar/array/json/signal (never plot, image, or model)
    if dst == "json":
        return src in {"json", "number", "integer", "boolean", "string", "array", "signal", "series"}
    return False
