"""Small self-contained function nodes; importing through the app does not run them."""
from __future__ import annotations


def simple_return(current: float, previous: float) -> float:
    """Fractional price change; this does not include distributions or FX."""
    if previous <= 0:
        raise ValueError("Previous price must be positive")
    return current / previous - 1


# quantlab-node: {"function":"summarize","name":"Count and mean","output_names":["count","mean"]}
def summarize(values: list[float]) -> tuple[int, float]:
    """Return two independently wireable values from a finite numeric list."""
    if not values:
        raise ValueError("Select at least one value")
    return len(values), sum(values) / len(values)


def selected_rows(data: Dataset, field: str = "close") -> list[dict]:
    """Extract one column from an explicitly connected retained dataset."""
    return [{"event_time": row.get("event_time"), "value": row[field],
             "available_at": None} for row in data["records"]]
