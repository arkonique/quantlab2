"""A retained SIMULATED research project; no provider or brokerage requests.

The default path needs the existing C++ engine. --with-runtime additionally
executes Python, SQL and C++ in an already-built optional research container.
"""
import argparse
from datetime import datetime, timedelta, timezone
import hashlib
import json
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from quantlab.sdk import LocalClient
from quantlab.store import digest


PYTHON = '''import json
from pathlib import Path
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
manifest = json.loads(Path("/data/manifest.json").read_text())
rows = json.loads(Path(manifest["datasets"][0]["records_path"]).read_text())
for row in rows:
    row["demand_scaled"] = row["demand_mean"] / 100
    row["demand_scaled_available_at"] = row["demand_mean_available_at"]
Path("/outputs/features.json").write_text(json.dumps(rows, sort_keys=True, separators=(",", ":"), allow_nan=False))
frame = pd.DataFrame(rows)
frame.plot(x="event_time", y="demand_mean", legend=False, title="SIMULATED lagged activity")
plt.tight_layout()
plt.savefig("/outputs/observations.png", metadata={"Software": "QuantLab2 SIMULATED tutorial"})
Path("/outputs/manifest.json").write_text(json.dumps({"artifacts": [{"name": "features.json", "kind": "feature_table"}, {"name": "observations.png", "kind": "plot"}], "metrics": {"rows": len(rows)}}))
print("SIMULATED feature rows:", len(rows))
'''
SQL = '''SELECT symbol, event_time, available_at, demand_mean,
       demand_mean_available_at, future_return, future_return_available_at,
       future_return_label_end
FROM dataset_1 ORDER BY event_time;
'''
CPP = '''#include <fstream>
#include <iostream>
#include <nlohmann/json.hpp>
using json = nlohmann::json;
int main() {
    json manifest, rows;
    std::ifstream("/data/manifest.json") >> manifest;
    std::ifstream(manifest["datasets"][0]["records_path"].get<std::string>()) >> rows;
    for (auto& row : rows) {
        row["demand_scaled"] = row["demand_mean"].get<double>() / 100;
        row["demand_scaled_available_at"] = row["demand_mean_available_at"];
    }
    std::ofstream("/outputs/features.json") << rows.dump();
    json description = {{"artifacts", json::array({{{"name", "features.json"}, {"kind", "feature_table"}}})}, {"metrics", {{"rows", rows.size()}}}};
    std::ofstream("/outputs/manifest.json") << description.dump();
    std::cout << "SIMULATED feature rows: " << rows.size() << "\\n";
}
'''
SCRIPTS = {"python": PYTHON, "sql": SQL, "cpp": CPP}


def clock(index):
    return (datetime(2025, 1, 1, tzinfo=timezone.utc) + timedelta(days=index)).isoformat()


def run(home, *, with_runtime=False):
    client = LocalClient(home)
    if with_runtime and not client.research_runtime().get("ready"):
        raise RuntimeError("Build the optional research runtime in this same --home first: python -m quantlab --home STATE research-runtime --build")
    rows = [{"symbol": "SIMULATED_ACTIVITY", "event_time": clock(i), "available_at": clock(i),
             "retrieved_at": clock(100), "known_from": clock(100), "simulated": True,
             "activity": 100 + .2*i + 5*math.sin(i/3), "close": 100 + .25*i + 2*math.sin(i/4),
             "volume": 1000, "target_weight": .5 if i == 0 else None} for i in range(80)]
    parent = client.service.store.save_dataset({"source_id": "tutorial_simulated_activity", "simulated": True,
        "fetched_at": clock(100), "raw": {"SIMULATED": True, "generator": "deterministic analytic fixture", "records": rows}, "records": rows,
        "warnings": ["SIMULATED invented observations and clocks; no real site, issuer, source feed or predictive relationship is established."]}, "SIMULATED activity and prices")
    project = client.create_project(name="SIMULATED activity research", hypothesis="Method exercise: does a prespecified lagged activity feature associate with the next synthetic return?",
        notes="SIMULATED fixture only. Compare frozen alternatives; do not interpret synthetic performance as market evidence.",
        artifacts=[{"kind": "dataset", "id": parent["id"], "label": "SIMULATED original inputs"}],
        entity_mappings=[{"id": "simulated-site-map", "entity_type": "site", "entity_id": "SIM:SITE:1", "entity_name": "SIMULATED facility",
            "issuer_id": "SIM:ISSUER:1", "issuer_name": "SIMULATED issuer", "effective_from": "2025-01-01", "effective_to": None,
            "available_at": None, "evidence": [{"kind": "dataset", "id": parent["id"]}], "notes": "Invented mapping; no security-master change or historical publication assertion."}])
    prepared = client.prepare({"dataset_id": parent["id"], "name": "SIMULATED lagged features and forward labels", "operations": [
        {"op": "rolling", "field": "activity", "output": "demand_mean", "window": 3, "lag": 1, "group_by": ["symbol"]},
        {"op": "returns", "field": "close", "output": "future_return", "periods": 1, "direction": "forward", "group_by": ["symbol"]},
        {"op": "filter", "field": "demand_mean", "operator": "not_null"},
        {"op": "filter", "field": "future_return", "operator": "not_null"}]})
    identifier = prepared["dataset"]["id"]
    selection = {"dataset_id": identifier, "feature_fields": [["demand_mean"]], "target_field": ["future_return"],
                 "decision_time_field": ["event_time"], "feature_available_field": ["demand_mean_available_at"],
                 "target_available_field": ["future_return_available_at"], "label_end_field": ["future_return_label_end"]}
    controls = {"outer_train_size": 30, "outer_test_size": 10, "inner_splits": 3, "ridge_alphas": [.001, .1, 10]}
    experiments = [client.run("factor", research_selection={**selection, "as_of": clock(100)}, hypothesis="SIMULATED exploratory association, not held-out evidence"),
                   client.run("nested_research", controls, research_selection=selection, hypothesis="SIMULATED frozen candidate family A"),
                   client.run("nested_research", {**controls, "ridge_alphas": [.01, 1, 100]}, research_selection=selection, hypothesis="SIMULATED frozen candidate family B"),
                   client.run("execution_backtest", {"initial_cash": 1000, "commission_bps": 1, "spread_bps": 2, "impact_coefficient": 0, "max_participation": .1},
                       research_selection={"dataset_id": parent["id"], "symbols": ["SIMULATED_ACTIVITY"]}, hypothesis="SIMULATED manually declared half-cash target, no predictive strategy")]
    links = [*project["artifacts"], {"kind": "dataset", "id": identifier, "label": "SIMULATED prepared table"}]
    links.extend({"kind": "experiment", "id": item["id"], "label": item["method"]} for item in experiments)
    script_receipts = []
    published = None
    runtime_replays = []
    for language, code in SCRIPTS.items():
        draft = client.save_research_script(code, language=language, dataset_ids=[identifier], name="SIMULATED " + language + " feature code", timeout_seconds=60)
        links.append({"kind": "script", "id": draft["id"], "label": language + " saved code"})
        if not with_runtime:
            script_receipts.append({"language": language, "id": draft["id"], "status": draft["status"], "executed": False})
            continue
        receipt = client.run_research_script(code, language=language, dataset_ids=[identifier], name="SIMULATED " + language + " feature run", timeout_seconds=60, parent_script_id=draft["id"])
        if receipt["status"] != "succeeded":
            raise RuntimeError(language + " tutorial run did not succeed: " + receipt["status"])
        links.append({"kind": "script", "id": receipt["id"], "label": language + " executed code"})
        for item in receipt["artifacts"]:
            if hashlib.sha256(client.research_artifact(receipt["id"], item["id"])).hexdigest() != item["sha256"]:
                raise RuntimeError("Tutorial artifact bytes disagree with their immutable receipt")
        runtime_replays.append(client.reproduce_research_script(receipt["id"]))
        script_receipts.append({"language": language, "id": receipt["id"], "status": receipt["status"], "executed": True,
                                "artifact_hashes": {item["name"]: item["sha256"] for item in receipt["artifacts"]}})
        if language == "python":
            item = next(item for item in receipt["artifacts"] if item["name"] == "features.json")
            published = client.publish_research_artifact(receipt["id"], item["id"], name="SIMULATED published Python features", availability_policy="user_asserted")
            links.append({"kind": "dataset", "id": published["id"], "label": "SIMULATED published feature table"})
            experiment = client.run("factor", research_selection={**selection, "dataset_id": published["id"], "feature_fields": [["demand_scaled"]],
                "feature_available_field": ["demand_scaled_available_at"], "as_of": clock(100)}, hypothesis="SIMULATED factor bound to published Python output")
            experiments.append(experiment); links.append({"kind": "experiment", "id": experiment["id"], "label": "Published feature fit"})
    project = client.revise_project(project["project_id"], project["revision"], artifacts=links)
    comparison = client.compare_project(project["project_id"], experiment_ids=[experiments[1]["id"], experiments[2]["id"]])
    reopened = LocalClient(home).project(project["project_id"])
    replays = [client.reproduce(item["id"]) for item in experiments]
    preparation_replay = client.reproduce_prepared(identifier)
    checks = {"simulated_parent": parent["simulated"], "simulated_preparation": prepared["dataset"]["simulated"],
              "preparation_reproduces": preparation_replay["matches"], "all_native_replays_match": all(item["matches"] for item in replays),
              "comparison_has_two_variants": len(comparison["variants"]) == 2,
              "variant_parameters_differ": bool(comparison["differing_parameters"]),
              "project_reopens_exactly": reopened["receipt_hash"] == project["receipt_hash"],
              "project_links_preparation_ancestors": any(node["id"] == parent["id"] for node in reopened["artifact_graph"]),
              "all_code_retained": len(script_receipts) == 3,
              "runtime_requested_behaviour": all(item["executed"] == with_runtime for item in script_receipts),
              "optional_runtime_replays": all(item["matches"] for item in runtime_replays)}
    if published is not None:
        checks["simulated_publication"] = published["simulated"]
    report = {"schema": "quantlab2.simulated-research-tutorial.v1", "SIMULATED": True,
              "economic_null_rejected": False, "provider_requests": False, "orders": False,
              "project_id": project["project_id"], "project_revision": project["revision"], "project_receipt_hash": project["receipt_hash"],
              "source_dataset_id": parent["id"], "prepared_dataset_id": identifier, "prepared_rows": len(prepared["records"]),
              "preparation_receipt_hash": prepared["preparation"]["receipt_hash"],
              "runs": [{"id": item["id"], "method": item["method"], "receipt_hash": item["receipt_hash"]} for item in experiments],
              "code": script_receipts, "runtime_requested": with_runtime, "published_dataset_id": published["id"] if published else None,
              "checks": checks, "passed": all(checks.values()),
              "limitations": ["Invented source values, publication clocks and entity mapping; no real issuer evidence.", "Native execution uses an explicit manual target, not a fitted alpha rule.", "Default execution saves Python/SQL/C++ drafts without running Docker or publishing outputs."]}
    report["receipt_hash"] = digest(report)
    if not report["passed"]:
        raise RuntimeError("Tutorial verification failed: " + ", ".join(key for key, value in checks.items() if not value))
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--home", required=True, help="Separate persistent tutorial state directory")
    parser.add_argument("--with-runtime", action="store_true", help="Execute all three languages in the already-built research image")
    parser.add_argument("--output", help="Write the report to a new file; existing files are never overwritten")
    args = parser.parse_args(argv)
    if args.output and Path(args.output).exists():
        raise FileExistsError("Choose a new tutorial report filename")
    report = run(args.home, with_runtime=args.with_runtime)
    text = json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
    if args.output:
        with Path(args.output).open("x", encoding="utf-8", newline="\n") as stream:
            stream.write(text)
    print(text, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
