"""Build and run portable strategy-testing graphs from retained Tiingo observations.

No network requests or personal QuantLab2 state are used. All numerical return
transforms and resampling calculations run in the selected C++ core.
"""
from __future__ import annotations

import argparse
from copy import deepcopy
import hashlib
import json
import math
from pathlib import Path
import sys
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from quantlab import native, research_graphs, resampling_nodes
from quantlab.service import Service
from quantlab.store import digest

HERE = Path(__file__).resolve().parent
SOURCE = ROOT / "examples/multisource/qqq_regime/tiingo-qqq-shy.json"
EXPORTS = ("qqq_shy_mean_evidence.graph.json", "qqq_shy_path_stress.graph.json")


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8")


def finite(values, label):
    if not all(type(x) in (int, float) and math.isfinite(x) for x in values):
        raise ValueError(label + " contains a missing or non-finite observation")


def derive_series(engine):
    raw = SOURCE.read_bytes()
    source = json.loads(raw)
    if source.get("simulated") is not False or source.get("source_id") != "tiingo_eod":
        raise ValueError("Use the retained, non-simulated Tiingo source")
    dates = None
    series = {}
    derivations = {}
    for symbol in ("QQQ", "SHY"):
        rows = [row for row in source["records"] if row.get("symbol") == symbol
                and "2021-12-31" <= row["event_time"] <= "2024-12-31"]
        times = [row["event_time"] for row in rows]
        prices = [row["adjClose"] for row in rows]
        if not times or times[0] != "2021-12-31" or times[-1] != "2024-12-31":
            raise ValueError(symbol + " does not cover the exact requested price window")
        if times != sorted(set(times)):
            raise ValueError(symbol + " has duplicate or unordered prices")
        if dates is not None and dates != times:
            raise ValueError("QQQ and SHY calendars differ; do not compress missing dates")
        dates = times
        finite(prices, symbol + " prices")
        payload = {"operation": "math_transform", "function": "pct_change", "periods": 1, "a": prices}
        result = native.run("logic_compute", payload, engine_path=engine)
        values = result["values"]
        if len(values) != len(times) or values[0] is not None:
            raise ValueError("Expected exactly one undefined leading percentage change")
        finite(values[1:], symbol + " returns after the leading row")
        series[symbol] = {"kind": "series", "name": symbol + " adjusted daily simple returns, 2022-2024",
                          "values": values[1:], "timestamps": times[1:]}
        derivations[symbol] = {"price_rows": len(rows), "price_rows_sha256": digest(rows),
                               "native_request_sha256": digest(payload), "native_output_sha256": digest(result),
                               "derived_series_sha256": digest(series[symbol])}
    excess = native.run("logic_compute", {"operation": "arithmetic", "operator": "sub",
                        "a": series["QQQ"]["values"], "b": series["SHY"]["values"]}, engine_path=engine)
    finite(excess["values"], "QQQ minus SHY returns")
    series["excess"] = {"kind": "series", "name": "QQQ minus SHY adjusted daily return",
                        "values": excess["values"], "timestamps": dates[1:]}
    provenance = {
        "schema": "quantlab2.strategy-testing-example-provenance.v1",
        "source_file": str(SOURCE.relative_to(ROOT)).replace("\\", "/"),
        "source_file_sha256": hashlib.sha256(raw).hexdigest(),
        "source_id": source["source_id"], "source_fetched_at": source["fetched_at"], "simulated": False,
        "provider": "Tiingo End-of-Day Equities & ETF API",
        "field": "adjClose", "price_window": [dates[0], dates[-1]],
        "return_window": [dates[1], dates[-1]], "return_rows": len(dates) - 1,
        "derivation": "C++ logic_compute math_transform pct_change(periods=1); excess via C++ arithmetic sub",
        "missing_data_policy": "Jointly remove the single undefined 2021-12-31 leading return; reject all other missing values and unequal calendars. Retain trading-calendar gaps.",
        "derivations": derivations, "excess_series_sha256": digest(series["excess"]),
        "engine": resampling_nodes.engine_identity(),
        "limitations": [
            "Adjusted-price retrospective proxies; these are not executable cost-net strategy returns.",
            "Historical vendor corrections and original publication times are unknown; no point-in-time claim.",
            "Assets, periods, tests and assumptions were selected retrospectively. Findings are exploratory.",
            "Block resampling assumes the retained empirical process is informative; it cannot create unseen regimes or causal evidence.",
            "Only these retained QQQ/SHY observations are included; no broader security-universe claim."
        ]
    }
    return series, provenance


def subset(series, year):
    pairs = [(t, v) for t, v in zip(series["timestamps"], series["values"]) if t.startswith(str(year))]
    return {**series, "name": series["name"] + f" ({year})", "timestamps": [t for t, _ in pairs],
            "values": [v for _, v in pairs]}


class Graph:
    def __init__(self, name, hypothesis):
        self.value = {"schema": research_graphs.SCHEMA, "name": name, "hypothesis": hypothesis,
                      "project_id": None, "nodes": [], "edges": [],
                      "layout": {"nodes": {}, "viewport": {"x": 30, "y": 30, "zoom": .55}}}

    def node(self, identifier, operation, request, label, x, y):
        self.value["nodes"].append({"id": identifier, "operation": operation, "request": request, "label": label})
        self.value["layout"]["nodes"][identifier] = {"x": x, "y": y}
        return identifier

    def wire(self, source, port, target, input_port):
        self.value["edges"].append({"from": {"node": source, "port": port},
                                     "to": {"node": target, "port": input_port}})

    def data(self, identifier, data, label, x, y):
        return self.node(identifier, "data_value", {"data_type": "series", "literal": deepcopy(data)}, label, x, y)

    def stats(self, identifier, op, params, label, x, y, source=None, source_b=None):
        request = {"op": op, "params": params}
        if source is not None:
            request["series"] = None
        if source_b is not None:
            request["series_b"] = None
        result = self.node(identifier, "stats", request, label, x, y)
        if source is not None:
            self.wire(source, "value", identifier, "series")
        if source_b is not None:
            self.wire(source_b, "value", identifier, "series_b")
        return result

    def compare(self, identifier, source, port, operator, scalar, label, x, y, other=None):
        request = {"op": "scalar_compare", "a": None, "params": {"operator": operator, "scalar": scalar}}
        if other is not None:
            request["b"] = None
        self.node(identifier, "logic", request, label, x, y)
        self.wire(source, port, identifier, "a")
        if other is not None:
            self.wire(other[0], other[1], identifier, "b")
        return identifier

    def both(self, identifier, first, second, label, x, y):
        self.node(identifier, "logic", {"op": "and", "a": None, "b": None}, label, x, y)
        self.wire(first, "boolean", identifier, "a")
        self.wire(second, "boolean", identifier, "b")
        return identifier

    def display(self, identifier, source, port, label, x, y, chart="auto"):
        self.node(identifier, "display", {"input": None, "title": label, "chart_type": chart,
                  "options": {"max_rows": 2000, "show_grid": True}}, label, x, y)
        self.wire(source, port, identifier, "input")


def mean_evidence_graph(series, source_hash):
    g = Graph("QQQ vs SHY: mean-return evidence and sensitivity",
        "Exploratory instructional question: was the mean adjusted daily QQQ-minus-SHY return positive in 2024? "
        "These historical adjusted-price proxies exclude execution costs and are not a fitted trading strategy. "
        "Compare moving/circular/stationary percentile bootstrap intervals, a paired sign-flip permutation null, "
        "and a stationary centered-bootstrap comparison. The sign-flip null additionally needs exchangeable "
        "symmetric paired differences; it does not preserve serial dependence. Block length 10 and 1,999 draws "
        "are sensitivity choices, not optimized parameters. Holm covers only the two visible p-values; "
        "complete_family_declared=false because selection and prior research are not enumerated. "
        "The Boolean gate means adjusted p <= .05 AND stationary mean interval lower bound > 0; false is "
        "a successful inconclusive result, not a failed node. It establishes no future or causal alpha. "
        "Retained source SHA-256: " + source_hash)
    for identifier, key, y in (("qqq", "QQQ", 0), ("shy", "SHY", 390), ("excess", "excess", 780)):
        g.data(identifier, subset(series[key], 2024), identifier.upper() + " daily returns, 2024", 0, y)
    common = {"n_resamples": 1999, "block_length": 10, "confidence": .95, "seed": 42}
    for i, method in enumerate(("moving", "circular", "stationary")):
        identifier = "bootstrap_" + method
        g.stats(identifier, "block_bootstrap", {**common, "method": method, "statistic": "mean"},
                method.title() + " blocks: excess daily mean", 430, 700 + i * 390, "excess")
        g.display("view_" + method, identifier, "replicates", method.title() + " bootstrap mean distribution",
                  860, 1000 + i * 390, "histogram")
    g.stats("comparison", "strategy_compare", {**common, "method": "stationary", "statistic": "mean_difference",
            "alternative": "greater", "alpha": .05, "null_value": 0},
            "Stationary blocks: QQQ mean greater than SHY", 430, 0, "qqq", "shy")
    g.stats("permutation", "permutation_test", {"design": "paired", "statistic": "mean_difference",
            "mode": "monte_carlo", "alternative": "greater", "n_resamples": 1999, "seed": 42, "alpha": .05},
            "Paired sign-flip null (symmetry assumption)", 430, 350, "qqq", "shy")
    g.node("family", "stats", {"op": "multiple_testing", "inputs": {"p_values": [None, None]},
           "params": {"method": "holm", "alpha": .05,
                      "hypothesis_ids": ["stationary_mean_qqq_gt_shy", "paired_signflip_qqq_gt_shy"],
                      "family_id": "retrospective_2024_demonstration", "complete_family_declared": False}},
           "Holm: visible two-test exploratory family", 860, 0)
    g.wire("comparison", "p_value", "family", "inputs.p_values.0")
    g.wire("permutation", "p_value", "family", "inputs.p_values.1")
    g.compare("corrected_gate", "family", "adjusted_p_values.0", "lte", .05,
              "Adjusted stationary-test p <= 0.05?", 1290, 0)
    g.compare("interval_gate", "bootstrap_stationary", "ci_lower", "gt", 0,
              "Stationary mean lower bound > 0?", 1290, 390)
    g.both("evidence_gate", "corrected_gate", "interval_gate", "Both evidence conditions hold?", 1720, 0)
    g.display("view_family", "family", "correction_table", "Visible-family adjusted p-values", 1290, 780)
    g.display("view_comparison", "comparison", "summary_rows", "Stationary comparison summary", 860, 390)
    g.display("view_permutation", "permutation", "replicates", "Paired permutation null distribution", 860, 700, "histogram")
    g.display("view_gate", "evidence_gate", "boolean", "Exploratory evidence gate", 2150, 0)
    return g.value


def path_stress_graph(series, source_hash):
    g = Graph("QQQ vs SHY: empirical path stress and follow-up questions",
        "Conditional scenario question: under stationary-block resampling of actual 2022-2024 adjusted daily "
        "returns, is QQQ's chance of a 20% drawdown over 252 sessions greater than SHY's, and greater than 10%? "
        "Use 1,999 paths per ETF, block length 10, seed 42, initial wealth 1. Drawdown is a positive peak-to-trough "
        "loss fraction. Quantile endpoints describe scenario terminal wealth, not a confidence interval on mean wealth. "
        "The follow-up gate compares the two empirical scenario frequencies; it is a model-conditional question, "
        "not a significance test on new market observations. A separate IID bootstrap of simulated terminal wealth "
        "shows conditional MONTE CARLO NUMERICAL PRECISION only. Its draws are not additional historical data "
        "and do not measure predictive uncertainty, investment alpha or parameter uncertainty. Retrospective "
        "adjusted-price proxies omit unknown execution costs, unseen regimes and point-in-time corrections. "
        "Retained source SHA-256: " + source_hash)
    for i, symbol in enumerate(("QQQ", "SHY")):
        identifier = symbol.lower()
        g.data(identifier, series[symbol], symbol + " daily returns, 2022-2024", 0, i * 650)
        path = identifier + "_paths"
        g.stats(path, "monte_carlo_paths", {"method": "stationary", "block_length": 10, "horizon": 252,
                "n_paths": 1999, "initial_wealth": 1, "drawdown_threshold": .2, "ruin_threshold": 0,
                "confidence": .95, "seed": 42}, symbol + " stationary empirical paths", 430, i * 650, identifier)
        g.display("view_" + identifier + "_wealth", path, "terminal_wealths", symbol + " terminal wealth scenarios",
                  860, i * 650, "histogram")
        g.display("view_" + identifier + "_drawdowns", path, "drawdowns", symbol + " maximum drawdown scenarios",
                  860, 300 + i * 650, "histogram")
        g.display("view_" + identifier + "_summary", path, "summary_rows", symbol + " empirical scenario summary",
                  1290, 700 + i * 450)
    g.compare("relative_risk", "qqq_paths", "drawdown_probability", "gt", 0,
              "QQQ drawdown probability > SHY?", 1290, 0, ("shy_paths", "drawdown_probability"))
    g.compare("risk_threshold", "qqq_paths", "drawdown_probability", "gt", .1,
              "QQQ 20% drawdown probability > 10%?", 1290, 350)
    g.both("risk_gate", "relative_risk", "risk_threshold", "Both conditional scenario risks hold?", 1720, 0)
    g.display("view_risk_gate", "risk_gate", "boolean", "Model-conditional risk gate", 2150, 0)
    g.node("simulation_precision", "stats", {"op": "block_bootstrap", "series": None,
           "params": {"method": "iid", "statistic": "mean", "n_resamples": 999, "confidence": .95, "seed": 123}},
           "SIMULATION PRECISION: conditional mean wealth", 1290, 1650)
    g.wire("qqq_paths", "terminal_wealths", "simulation_precision", "series")
    g.display("view_precision", "simulation_precision", "summary_rows",
              "Monte Carlo numerical precision only", 1720, 1650)
    g.display("view_precision_distribution", "simulation_precision", "replicates",
              "Conditional simulated-mean precision distribution", 1720, 2050, "histogram")
    return g.value


def output(service, workflow_id, step):
    return service.workflow_step_output(workflow_id, step)["payload"]


def summarize(service, workflow_id, index):
    if index == 0:
        comparison = output(service, workflow_id, "comparison")
        permutation = output(service, workflow_id, "permutation")
        family = output(service, workflow_id, "family")
        bootstraps = {method: {key: output(service, workflow_id, "bootstrap_" + method).get(key)
                              for key in ("estimate", "ci_lower", "ci_upper", "inference_available")}
                      for method in ("moving", "circular", "stationary")}
        return {"observations": comparison["n_observations"], "mean_excess_per_session": comparison["estimate"],
                "stationary_comparison_p_value": comparison["p_value"],
                "paired_signflip_p_value": permutation["p_value"],
                "holm_adjusted_p_values": family["adjusted_p_values"],
                "complete_family_declared": family["complete_family_declared"], "bootstrap_intervals": bootstraps,
                "evidence_gate": output(service, workflow_id, "evidence_gate")["last_value"]}
    paths = {}
    for symbol in ("qqq", "shy"):
        result = output(service, workflow_id, symbol + "_paths")
        paths[symbol.upper()] = {key: result.get(key) for key in
                                ("n_observations", "n_paths", "estimate", "ci_lower", "ci_upper",
                                 "terminal_wealth_mean", "drawdown_probability", "ruin_probability")}
    precision = output(service, workflow_id, "simulation_precision")
    return {"conditional_scenario_results": paths,
            "risk_gate": output(service, workflow_id, "risk_gate")["last_value"],
            "simulation_precision_only": {key: precision.get(key) for key in ("estimate", "ci_lower", "ci_upper")}}


def build(engine, home):
    series, provenance = derive_series(engine)
    builder = Service(home / "builder")
    graphs = (mean_evidence_graph(series, provenance["source_file_sha256"]),
              path_stress_graph(series, provenance["source_file_sha256"]))
    documents = []
    for filename, graph in zip(EXPORTS, graphs):
        validation = builder.validate_graph(graph)
        if not validation["ready"]:
            raise RuntimeError(json.dumps(validation, indent=2))
        saved = builder.research_graphs(graph)
        document = builder.export_graph(saved["receipt"]["graph_id"])
        write_json(HERE / filename, document)
        documents.append({"file": filename, "graph_hash": document["graph_hash"],
                          "nodes": len(graph["nodes"]), "edges": len(graph["edges"])})
    provenance["graphs"] = documents
    provenance["example_1_return_window"] = ["2024-01-02", "2024-12-31"]
    provenance["example_1_observations"] = len(subset(series["QQQ"], 2024)["values"])
    write_json(HERE / "data_provenance.json", provenance)


def run_examples(home):
    runner_home = home / "runner"
    service = Service(runner_home)
    evidence = {"schema": "quantlab2.strategy-testing-example-evidence.v1",
                "engine": resampling_nodes.engine_identity(), "api_calls": 0, "examples": []}
    for index, filename in enumerate(EXPORTS):
        document = json.loads((HERE / filename).read_text(encoding="utf-8"))
        if any(n["operation"] not in {"data_value", "stats", "logic", "display"} for n in document["graph"]["nodes"]):
            raise ValueError("Portable examples must not fetch or depend on external saved objects")
        imported = service.import_graph(document)
        graph_id = imported["receipt"]["graph_id"]
        validation = service.validate_graph(imported["graph"])
        if not validation["ready"]:
            raise RuntimeError(json.dumps(validation, indent=2))
        run = service.graph_run({"graph_id": graph_id})
        workflow = service.workflow(run["workflow_id"])
        if run["status"] != "completed":
            raise RuntimeError(json.dumps(workflow, indent=2))
        metrics = summarize(service, workflow["id"], index)
        reopened = Service(runner_home)
        cold = reopened.graph_run_receipt(run["id"]) == run
        cold_metrics = summarize(reopened, workflow["id"], index)
        if not cold or metrics != cold_metrics:
            raise AssertionError("Cold retained state changed")
        replay = reopened.reproduce_pipeline(workflow["id"])
        if not replay["matches"]:
            raise AssertionError(json.dumps(replay, indent=2))
        rerun_stats = [step for step in replay["steps"] if step["operation"] == "stats"]
        item = {"file": filename, "graph_id": graph_id, "run_id": run["id"], "workflow_id": workflow["id"],
                "graph_hash": document["graph_hash"], "status": run["status"], "ready": validation["ready"],
                "node_count": len(document["graph"]["nodes"]), "metrics": metrics,
                "cold_receipt_verified": cold, "cold_metrics_match": metrics == cold_metrics,
                "reproduction_matches": replay["matches"],
                "stats_reproduction": [{"step_id": step["step_id"], "matches": step["matches"],
                                        "comparison": step["reproduction"].get("comparison")}
                                       for step in rerun_stats]}
        evidence["examples"].append(item)
        print(json.dumps(item, indent=2), flush=True)
    write_json(home / "execution-evidence.json", evidence)
    return evidence


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build", action="store_true", help="Regenerate exports from retained real observations before running")
    parser.add_argument("--engine", type=Path, default=ROOT / "build/quantlab-core.exe")
    parser.add_argument("--home", type=Path, default=ROOT / "build/strategy-testing-examples")
    args = parser.parse_args()
    engine, home = args.engine.resolve(), args.home.resolve()
    if not engine.is_file():
        parser.error("Build the C++ core first or provide --engine PATH")
    home.mkdir(parents=True, exist_ok=True)
    with patch.object(native, "executable", return_value=engine):
        if args.build:
            build(engine, home)
        run_examples(home)


if __name__ == "__main__":
    main()
