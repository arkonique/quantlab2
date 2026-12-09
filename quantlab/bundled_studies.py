"""Portable real-data studies, installed without contacting their providers."""
from copy import deepcopy
import importlib.util
import json
from pathlib import Path

from .store import ROOT, canonical, digest

DIRECTORY = ROOT / "examples" / "multisource"
BUILDERS = {
    "shipping_brent": "shipping_study.py",
    "tlt_news": "bond_study.py",
    "wheat_positioning": "wheat_study.py",
    "news_treasury_polarity": "news_polarity_study.py",
}
SCHEMA = "quantlab2.bundled-study.v1"
ROLES = {"prices": "Observed prices, distributions and return outcomes", "rates": "Treasury yield levels and curve changes",
         "fx": "Canadian-dollar return decomposition", "news": "Original Fed text and reviewed extraction features",
         "shipping": "Weekly Panama Canal traffic and disruption measure", "weather": "Rainfall near Gatun Lake",
         "oil": "Brent spot prices and subsequent weekly returns",
         "positioning": "Weekly CFTC CBOT Wheat Disaggregated COT positioning and crowding z-score",
         "plains_weather": "Daily Kansas Plains ERA5 evapotranspiration and drought anomaly",
         "wheat_prices": "WEAT ETF daily adjusted prices and 4-week forward log returns",
         "macro_news": "The Guardian business-press segregated polarity and unsegregated count control",
         "treasury_rates": "FRED 20-year Treasury yield levels and weekly changes",
         "tlt_prices": "TLT ETF daily adjusted prices and 2-week forward total-return outcomes"}

# Native nodes do the estimation. This small step only makes their output plottable.
PREDICTION_CODE = '''import json
from pathlib import Path
m = json.loads(Path("/data/manifest.json").read_text())
p = json.loads(Path("/data/input.json").read_text())
rows = json.loads(Path(m["datasets"][0]["records_path"]).read_text())
rows.sort(key=lambda row: row["event_time"])
assert len(rows) == len(p["predictions"]) == len(p["baseline"]) == len(p["contributions"])
for row, prediction, baseline, terms in zip(rows, p["predictions"], p["baseline"], p["contributions"]):
    row.update(actual_return=row[p["target"]], predicted_return=prediction, baseline_prediction=baseline)
    row["prediction_error"] = row["actual_return"] - prediction
    row["model_contributions"] = dict(zip(["intercept"] + p["feature_names"], terms))
contributions = [{"component": key, "return_contribution": value} for key, value in rows[0]["model_contributions"].items()]
Path("/outputs/predictions.json").write_text(json.dumps({"records": rows, "contribution_records": contributions}, allow_nan=False))
'''


def _study(identifier):
    if identifier not in BUILDERS:
        raise KeyError("Bundled study not found")
    path = DIRECTORY / BUILDERS[identifier]
    spec = importlib.util.spec_from_file_location("quantlab_study_" + identifier, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    study = module.build_study()
    if study["id"] != identifier or any(source["snapshot"].get("simulated") for source in study["sources"]):
        raise ValueError("Bundled studies require their exact identity and real observations")
    return study


def inventory():
    examples = []
    for identifier in BUILDERS:
        try:
            study = _study(identifier)
            workflow_names = (
                ["Rate attribution", "News prediction", "Review original Fed statements"] if identifier == "tlt_news"
                else ["CFTC wheat crowding prediction", "Purged nested Ridge walk-forward"] if identifier == "wheat_positioning"
                else ["Segregated macro-news polarity prediction", "Unsegregated keyword-count control", "Review Guardian news polarity"] if identifier == "news_treasury_polarity"
                else ["Shipping return prediction"]
            )
            examples.append({"id": identifier, "name": study["name"], "question": study["question"],
                "summary": "Real retained observations; frozen chronological train/holdout comparison.",
                "sources": [{"name": source["name"], "source_id": source["source_id"],
                             "role": ROLES[source["key"]]}
                            for source in study["sources"]],
                "limitations": ["Uses revised historical observations. Results are retrospective; original historical availability is not established.",
                                "The manual records the source coverage, price conventions and measured outcome of each test."],
                "install_mode": "bundled_retained", "available": True,
                "workflow_names": workflow_names,
                "requirements": ["Built C++ engine", "Optional research runtime built in Settings for the short Python output step."]})
        except FileNotFoundError:
            continue
    return {"schema": "quantlab2.bundled-studies.v1", "examples": examples}


def recipe(study):
    """Create an exact-key data graph with no local dataset IDs embedded."""
    nodes, edges, positions = [], [], {}
    def node(identifier, operation, request, label, x, y):
        nodes.append({"id": identifier, "operation": operation, "request": request, "label": label})
        positions[identifier] = {"x": x, "y": y}
    def edge(origin, port, target, input_port, path=None):
        start = {"node": origin, "port": port}
        if path is not None:
            start["path"] = path
        edges.append({"from": start, "to": {"node": target, "port": input_port}})
    sources = study["sources"]
    feature_paths = {}
    for i, source in enumerate(sources):
        key = source["key"]
        node(key, "dataset", {"dataset_id": "@" + key}, source["name"], 0, i*190)
        for field in source["fields"]:
            if field in feature_paths:
                raise ValueError("Study fields must have one unambiguous source")
            feature_paths[field] = [field] if i == 0 else [key, field]
    previous = sources[0]["key"]
    for i, source in enumerate(sources[1:], 1):
        key = source["key"]; identifier = "join_" + key
        node(identifier, "prepare", {"dataset_id": None, "name": "Retrospective observation join · " + key,
            "operations": [{"op": "observation_join", "dataset_id": None, "keys": ["event_time"], "prefix": key, "how": "inner"}]},
            "Match observation date · " + key, i*330, 80)
        edge(previous, "dataset_id", identifier, "dataset_id")
        edge(key, "dataset_id", identifier, "operations.0.dataset_id")
        previous = identifier
    x = len(sources)*330
    for name, operator, cutoff, y in (("training", "lte", study["split"]["train_end"], 0),
                                      ("holdout", "gte", study["split"]["holdout_start"], 230)):
        node(name, "prepare", {"dataset_id": None, "name": study["name"] + " · " + name,
            "operations": [{"op": "filter", "field": "event_time", "operator": operator, "value": cutoff}] +
                          ([{"op": "filter", "field": "label_end", "operator": "lte", "value": study["split"]["holdout_start"]}] if name == "training" else [])},
            "Frozen " + name + " period", x, y)
        edge(previous, "dataset_id", name, "dataset_id")
    target_path = feature_paths[study["target"]]
    fit_params = {key:value for key,value in study.get("model_params", {"hac_lags": 0}).items() if key != "method"}
    for name, fields, y in (("baseline", study["baseline_features"], 0), ("augmented", study["features"], 240)):
        selection = {"dataset_id": None, "analysis_mode": "retrospective", "feature_fields": [feature_paths[field] for field in fields],
                     "target_field": target_path, "decision_time_field": "event_time", "label_end_field": "label_end"}
        node("fit_"+name, "model", {"method": "factor_model", "params": deepcopy(fit_params), "research_selection": selection,
            "hypothesis": "RETROSPECTIVE TRAINING ONLY · " + study["question"]}, "Fit " + name + " · C++", x+360, y)
        edge("training", "dataset_id", "fit_"+name, "research_selection.dataset_id")
        node("evaluate_"+name, "model", {"method": "linear_prediction", "params": {"coefficients": None, "intercept": True, "baseline_value": 0},
            "research_selection": deepcopy(selection), "hypothesis": "RETROSPECTIVE untouched holdout · " + study["question"]},
            "Frozen " + name + " holdout · C++", x+710, y)
        edge("holdout", "dataset_id", "evaluate_"+name, "research_selection.dataset_id")
        edge("fit_"+name, "result", "evaluate_"+name, "params.coefficients", ["coefficients"])
    if study.get("forecast_comparison"):
        fc_params = {
            "baseline_predictions": None,
            "baseline_residuals": None,
            "augmented_predictions": None,
            "augmented_residuals": None,
            **study["forecast_comparison"],
        }
        node("compare_forecasts", "model", {"method": "forecast_comparison", "params": fc_params,
            "hypothesis": "RETROSPECTIVE out-of-sample Clark-West & Diebold-Mariano edge test · " + study["question"]},
            "Forecast edge test · C++", x+1060, -100)
        edge("evaluate_baseline", "result", "compare_forecasts", "params.baseline_predictions", ["predictions"])
        edge("evaluate_baseline", "result", "compare_forecasts", "params.baseline_residuals", ["residuals"])
        edge("evaluate_augmented", "result", "compare_forecasts", "params.augmented_predictions", ["predictions"])
        edge("evaluate_augmented", "result", "compare_forecasts", "params.augmented_residuals", ["residuals"])
    node("predictions", "script", {"name": "Format native predictions for plotting", "language": "python", "code": PREDICTION_CODE,
        "dataset_ids": [None], "inputs": {"predictions": None, "baseline": None, "contributions": None,
                                         "target_path": target_path, "target": "actual_source_target", "feature_names": study["features"]},
        "timeout_seconds": 60}, "Python · format predictions", x+1060, 140)
    # Nested targets stay in their original namespace. Pass the path to the short formatter.
    nodes[-1]["request"]["code"] = PREDICTION_CODE.replace('row[p["target"]]', 'value(row, p["target_path"])').replace(
        'for row, prediction', 'def value(row, path):\n    for key in path: row = row[key]\n    return row\nfor row, prediction')
    edge("holdout", "dataset_id", "predictions", "dataset_ids.0")
    edge("evaluate_augmented", "result", "predictions", "inputs.predictions", ["predictions"])
    edge("evaluate_augmented", "result", "predictions", "inputs.contributions", ["contributions"])
    edge("evaluate_baseline", "result", "predictions", "inputs.baseline", ["predictions"])
    node("publish_predictions", "publish", {"script_id": None, "artifact_id": None, "availability_policy": "unknown",
        "name": study["name"] + " · retained holdout predictions"}, "Publish actual holdout results", x+1400, 140)
    edge("predictions", "script_id", "publish_predictions", "script_id")
    edge("predictions", "artifact_id:0", "publish_predictions", "artifact_id")
    for i,(identifier,kind,mappings,label) in enumerate((
        ("prediction_scatter", "scatter", {"x": ["actual_return"], "y": ["predicted_return"]}, "Held-out actual versus predicted return"),
        ("prediction_timeline", "line", {"x": ["event_time"], "y": ["predicted_return"]}, "Held-out predicted price change"),
        ("prediction_table", "table", {}, "Holdout, baseline and model contributions"),
        ("contribution_waterfall", "waterfall", {"x": ["component"], "y": ["return_contribution"]}, "First holdout observation · model contributions"))):
        node(identifier, "plot", {"name": study["name"] + " · " + label, "spec": {"schema": "quantlab2.plot.v1", "dataset_id": None,
            "records_hash": None, "raw_hash": None, "collection": "records", "collection_path": [], "type": kind,
            "mappings": mappings, "options": {"title": label, "limit": 5000}}}, label, x+1750, i*210)
        if identifier == "contribution_waterfall":
            nodes[-1]["request"]["spec"].update(collection="raw", collection_path=["contribution_records"])
        edge("publish_predictions", "dataset", identifier, "plot_data")
    if "tlt_open" in feature_paths:
        node("price_candles", "plot", {"name": "TLT · actual unadjusted OHLC", "spec": {
            "schema": "quantlab2.plot.v1", "dataset_id": None, "records_hash": None, "raw_hash": None,
            "collection": "records", "collection_path": [], "type": "candlestick",
            "mappings": {"x": ["session_date"], "open": ["tlt_open"], "high": ["tlt_high"], "low": ["tlt_low"], "close": ["tlt_close"]},
            "options": {"title": "TLT actual OHLC · cash distributions are separate", "limit": 5000}}}, "Actual TLT price candles", x+360, -240)
        edge("prices", "dataset", "price_candles", "plot_data")
    if len(nodes) > 20:
        raise ValueError("Split this study into smaller graphs; the node limit is 20")
    return {"schema": "quantlab2.research-graph.v1", "name": study["name"], "hypothesis": study["question"] +
        "\nRETROSPECTIVE revised-data study; not an executable historical trading strategy.", "project_id": None,
        "nodes": nodes, "edges": edges, "layout": {"nodes": positions, "viewport": {"x": 30, "y": 30, "zoom": .5}}}


def _nested_recipe(study):
    """Create a native purged walk-forward Ridge CV companion graph."""
    nodes, edges, positions = [], [], {}
    def node(identifier, operation, request, label, x, y):
        nodes.append({"id": identifier, "operation": operation, "request": request, "label": label})
        positions[identifier] = {"x": x, "y": y}
    def edge(origin, port, target, input_port):
        edges.append({"from": {"node": origin, "port": port}, "to": {"node": target, "port": input_port}})
    sources = study["sources"]
    feature_paths = {}
    for i, source in enumerate(sources):
        key = source["key"]
        node(key, "dataset", {"dataset_id": "@" + key}, source["name"], 0, i * 190)
        for field in source["fields"]:
            feature_paths[field] = [field] if i == 0 else [key, field]
    previous = sources[0]["key"]
    for i, source in enumerate(sources[1:], 1):
        key = source["key"]
        identifier = "join_" + key
        node(identifier, "prepare", {"dataset_id": None, "name": "Retrospective observation join · " + key,
            "operations": [{"op": "observation_join", "dataset_id": None, "keys": ["event_time"], "prefix": key, "how": "inner"}]},
            "Match observation date · " + key, i * 330, 80)
        edge(previous, "dataset_id", identifier, "dataset_id")
        edge(key, "dataset_id", identifier, "operations.0.dataset_id")
        previous = identifier
    x = len(sources) * 330
    target_path = feature_paths[study["target"]]
    controls = deepcopy(study["nested_controls"])
    for name, fields, y in (("baseline", study["baseline_features"], 0), ("augmented", study["features"], 240)):
        selection = {"dataset_id": None, "analysis_mode": "retrospective",
                     "feature_fields": [feature_paths[field] for field in fields],
                     "target_field": target_path, "decision_time_field": "event_time", "label_end_field": "label_end"}
        node("nested_" + name, "model", {"method": "nested_research", "params": deepcopy(controls),
            "research_selection": selection, "hypothesis": "RETROSPECTIVE purged walk-forward CV · " + study["question"]},
            "Purged nested Ridge (" + name + ") · C++", x + 360, y)
        edge(previous, "dataset_id", "nested_" + name, "research_selection.dataset_id")
    return {"schema": "quantlab2.research-graph.v1", "name": study["name"] + " · purged nested Ridge walk-forward",
            "hypothesis": "Chronological purged walk-forward Ridge CV comparing baseline vs augmented predictors without Docker.",
            "project_id": None, "nodes": nodes, "edges": edges,
            "layout": {"nodes": positions, "viewport": {"x": 30, "y": 30, "zoom": .65}}}


def _build_bundle(identifier):
    study = _study(identifier)
    additional = []
    primary = study
    if study.get("attribution_features"):
        primary = {**study, "name": "TLT · rate and price attribution", "question": study["plan"]["strong_question"],
                   "features": study["attribution_features"], "baseline_features": [study["attribution_features"][0]],
                   "target": study["attribution_target"]}
        additional.append({"key": "news_prediction", "graph": recipe({**study, "name": "TLT · incremental news prediction",
                           "question": study["plan"]["uncertain_question"]})})
        additional.append({"key": "news_extraction", "graph": {
            "schema": "quantlab2.research-graph.v1", "name": "TLT · review original Fed statements",
            "hypothesis": "Inspect real dated source passages, extracted numeric mentions and fixed literal term counts. Counts are not a sentiment classifier.",
            "project_id": None, "nodes": [
                {"id": "documents", "operation": "dataset", "label": "24 original FOMC statements", "request": {"dataset_id": "@news_documents"}},
                {"id": "extract", "operation": "text_features", "label": "Extract terms and numbers", "request": {
                    "action": "preview", "dataset_ids": [None], "text_fields": ["text"], "identifier_field": "document_id",
                    "url_field": "url", "event_time_field": "event_time", "available_at_field": "available_at", "terms": study["news"]["terms"]}}],
            "edges": [{"from": {"node": "documents", "port": "dataset_id"}, "to": {"node": "extract", "port": "dataset_ids.0"}}],
            "layout": {"nodes": {"documents": {"x": 0, "y": 0}, "extract": {"x": 380, "y": 0}}, "viewport": {"x": 50, "y": 100, "zoom": .9}}}})
    elif identifier == "wheat_positioning" and study.get("nested_controls"):
        additional.append({"key": "nested_walk_forward", "graph": _nested_recipe(study)})
    elif identifier == "news_treasury_polarity":
        additional.append({"key": "unsegregated_control", "graph": recipe({
            **study,
            "name": "TLT · unsegregated keyword-count control",
            "question": study["plan"]["control_question"],
            "features": study["unsegregated_features"],
        })})
        additional.append({"key": "news_extraction", "graph": {
            "schema": "quantlab2.research-graph.v1", "name": study["news"]["workflow_name"],
            "hypothesis": "Inspect real dated Guardian business articles and deterministic segregated positive/negative polarity extraction.",
            "project_id": None, "nodes": [
                {"id": "documents", "operation": "dataset", "label": study["news"]["documents_label"], "request": {"dataset_id": "@news_documents"}},
                {"id": "extract", "operation": "text_features", "label": "Extract segregated polarity", "request": {
                    "action": "preview", "dataset_ids": [None], "text_fields": ["text"], "identifier_field": "document_id",
                    "url_field": "url", "event_time_field": "event_time", "available_at_field": "available_at",
                    "terms": study["news"]["terms"],
                    "positive_terms": study["news"]["positive_terms"],
                    "negative_terms": study["news"]["negative_terms"]}}],
            "edges": [{"from": {"node": "documents", "port": "dataset_id"}, "to": {"node": "extract", "port": "dataset_ids.0"}}],
            "layout": {"nodes": {"documents": {"x": 0, "y": 0}, "extract": {"x": 380, "y": 0}}, "viewport": {"x": 50, "y": 100, "zoom": .9}}}})
    result = {"schema": SCHEMA, "id": identifier, "study": study, "graph": recipe(primary), "additional_graphs": additional}
    result["content_sha256"] = digest(result)
    return result


def read_bundle(path):
    path = Path(path)
    if path.stat().st_size > 32 * 1024 * 1024:
        raise ValueError("Study workflows are limited to 32 MiB")
    document = json.loads(path.read_text(encoding="utf-8"))
    if (not isinstance(document, dict) or document.get("schema") != SCHEMA or
            document.get("content_sha256") != digest({key:value for key,value in document.items() if key != "content_sha256"})):
        raise ValueError("Study workflow content hash does not match")
    expected = _build_bundle(document.get("id"))
    if document != expected:
        raise ValueError("Study workflow differs from this version's retained inputs and controls")
    return document


def bundle(identifier):
    if identifier not in BUILDERS:
        raise KeyError("Bundled study not found")
    return read_bundle(DIRECTORY / "workflows" / (identifier + ".study.json"))


def install(service, identifier):
    document = bundle(identifier)
    study = document["study"]
    datasets = []
    for source in study["sources"]:
        datasets.append(service.store.save_dataset(source["snapshot"], source["name"]))
    identities = {source["key"]: metadata["id"] for source,metadata in zip(study["sources"], datasets)}
    if study.get("news", {}).get("snapshot"):
        documents = service.store.save_dataset(study["news"]["snapshot"], study["news"].get("documents_label", "Original Federal Reserve statement documents"))
        identities["news_documents"] = documents["id"]
        datasets.append(documents)
    project = service.projects({"name": study["name"], "hypothesis": study["question"],
        "notes": "\n".join(study["limitations"] + study["transformations"]),
        "artifacts": [{"kind": "dataset", "id": dataset["id"], "label": dataset["name"]} for dataset in datasets]})
    graphs = []
    for template in [document["graph"], *[item["graph"] for item in document["additional_graphs"]]]:
        graph = deepcopy(template)
        graph["project_id"] = project["project_id"]
        for node in graph["nodes"]:
            if node["operation"] == "dataset":
                node["request"]["dataset_id"] = identities[node["request"]["dataset_id"].removeprefix("@")]
        graphs.append(service.research_graphs(graph))
    return {"example_id": identifier, "graph": graphs[0], "graphs": graphs, "project": project, "datasets": datasets,
            "warnings": study["limitations"], "bundle_sha256": document["content_sha256"]}


def write_bundles(directory=None):
    directory = DIRECTORY / "workflows" if directory is None else Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    for identifier in BUILDERS:
        document = _build_bundle(identifier)
        (directory / (identifier + ".study.json")).write_bytes(canonical(document) + b"\n")


def execute(service, installed):
    """Run saved nodes, verify cold reads and actually replay every operation."""
    from . import research_data
    summaries = []
    links = list(installed["project"]["artifacts"])
    for saved in installed["graphs"]:
        receipt = saved["receipt"]
        run = service.graph_run({"graph_id": receipt["graph_id"], "revision": receipt["revision"],
                                 "expected_receipt_hash": receipt["receipt_hash"]})
        workflow = service.workflow(run["workflow_id"])
        if run["status"] != "completed":
            raise RuntimeError("Study stopped: " + json.dumps(workflow.get("failure")))
        metrics, strict_checks = {}, []
        for step in workflow["steps"]:
            output = step["output"]
            kind = output["kind"]
            if kind == "experiment":
                experiment = service.store.experiment(output["experiment_id"])
                metrics[step["step_id"]] = {"experiment_id": experiment["id"], "method": experiment["method"],
                    "receipt_hash": experiment["receipt_hash"], "result": experiment["result"],
                    "selection": experiment["data_binding"]["selection"]}
                links.append({"kind": "experiment", "id": experiment["id"]})
                if experiment["method"] == "factor_model":
                    selection = {**experiment["data_binding"]["selection"], "analysis_mode": "strict", "as_of": "2026-12-09T00:00:00Z"}
                    try:
                        research_data.bind(service.store, "factor_model", {}, selection)
                    except ValueError as error:
                        if "decision-available" not in str(error):
                            raise
                        strict_checks.append({"blocked": True, "reason": str(error)})
                    else:
                        raise RuntimeError("Unknown historical publication was incorrectly accepted")
            elif kind == "plot":
                links.append({"kind": "plot", "id": output["plot_id"]})
            elif kind == "research_script":
                links.append({"kind": "script", "id": output["script_id"]})
        replay = service.reproduce_pipeline(workflow["id"])
        if not replay["matches"]:
            raise RuntimeError("A retained study operation did not reproduce")
        reopened = type(service)(service.store.home).graph_run_receipt(run["id"])
        if reopened["receipt_hash"] != run["receipt_hash"]:
            raise RuntimeError("Cold reopened graph-run evidence changed")
        links.append({"kind": "workflow", "id": workflow["id"]})
        summaries.append({"name": saved["graph"]["name"], "graph_id": receipt["graph_id"], "graph_receipt_hash": receipt["receipt_hash"],
            "node_count": len(saved["graph"]["nodes"]), "run_id": run["id"], "run_receipt_hash": run["receipt_hash"],
            "workflow_id": workflow["id"], "status": run["status"], "metrics": metrics,
            "strict_historical_checks": strict_checks, "replay": replay, "cold_reopen_matches": True,
            "plots": [{"node_id": step["step_id"], "plot_id": step["output"]["plot_id"]} for step in workflow["steps"] if step["operation"] == "plot"]})
    project = service.revise_project(installed["project"]["project_id"], {"expected_revision": installed["project"]["revision"], "artifacts": links})
    report = {"schema": "quantlab2.real-study-validation.v1", "id": installed["example_id"], "simulated": False,
              "bundle_sha256": installed["bundle_sha256"], "provider_requests_during_run": 0,
              "project_id": project["project_id"], "project_revision": project["revision"], "project_receipt_hash": project["receipt_hash"],
              "graphs": summaries, "passed": True,
              "scope": "Real retained data, retrospective association and chronological evaluation; unknown historical publication is rejected in strict mode."}
    report["receipt_hash"] = digest(report)
    return report
