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
    "ta_beginner_crossover_disproved": "ta_beginner_study.py",
    "ta_multi_indicator_stock_edge": "ta_proven_study.py",
    "oil_volatility_multisource": "oil_volatility_study.py",
    "qqq_cash_regime": "qqq_regime_study.py",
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
         "tlt_prices": "TLT ETF daily adjusted prices and 2-week forward total-return outcomes",
         "dow30_beginner_ta": "30 Dow-30 US stocks daily EMA(9)/EMA(21), RSI(14) 30/70, and MACD(12,26,9) panel (2012–2025)",
         "dow30_multi_ta": "30 Dow-30 US stocks 6-indicator pure technical panel: Donchian 52W High, Vol-Scaled 12-1m Momentum, Frog-in-the-Pan, EMA 50/200, Bollinger Bandwidth, NATR(14) (2012–2025)",
         "uso_har_ta": "Tiingo USO daily split-adjusted OHLCV, Corsi HAR-RV, Parkinson intraday range volatility, and TA-Lib NATR/BBW (2015–2026)",
         "eia_inventories": "EIA Weekly Petroleum Status Report U.S. Commercial Crude (WCESTUS1) and Cushing, OK hub stock 5-year seasonal anomalies",
         "fred_oil_macro": "FRED CBOE Crude Oil Volatility Index (OVXCLS) and Moody's Baa corporate spread over 10-Year Treasury (BAA10Y)",
         "cftc_wti_positioning": "CFTC Disaggregated Futures-Only COT NYMEX WTI Managed-Money crowding z-score (contract 067651)",
         "qqq_har_ta": "Tiingo QQQ & SHY retail cash-account ETF adjusted OHLCV, Corsi HAR-RV, Parkinson intraday range, and TA-Lib EMA(50/200)/NATR/BBW (2009–2026)",
         "fred_vol_term": "FRED CBOE VXNCLS (Nasdaq-100 VIX), VIXCLS (S&P 500 VIX), and VXVCLS (3-Month VIX3M) term-structure slope and cross-index vol spread"}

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


_WORKFLOW_NAMES = {
    "tlt_news": ["Rate attribution", "News prediction", "Review original Fed statements", "C++20 TA-Lib, Crossover & NLP"],
    "wheat_positioning": ["CFTC wheat crowding prediction", "Purged nested Ridge walk-forward", "C++20 TA-Lib, Boolean Gate & LightGBM"],
    "news_treasury_polarity": ["Segregated macro-news polarity prediction", "Unsegregated keyword-count control", "Review Guardian news polarity", "C++20 NLP, TA-Lib & LightGBM"],
    "ta_beginner_crossover_disproved": ["Short-term moving average, RSI, and MACD test", "Purged nested Ridge walk-forward", "C++20 TA-Lib EMA, RSI, and MACD"],
    "ta_multi_indicator_stock_edge": ["6-Indicator Pure TA stock selection", "Purged nested Ridge walk-forward", "Strictly non-overlapping quarterly test", "C++20 Multi-Indicator TA-Lib & LightGBM"],
    "shipping_brent": ["Shipping return prediction", "C++20 TA-Lib, Crossover & LightGBM"],
    "oil_volatility_multisource": [
        "HAR-RV vs Multi-Source volatility forecast",
        "Referee ablation vs HAR-RV + OVX",
        "Purged nested Ridge walk-forward",
        "Strictly non-overlapping monthly test",
        "C++20 TA-Lib, Inventory Regime & LightGBM",
    ],
    "qqq_cash_regime": [
        "HAR-RV vs Multi-Source QQQ volatility forecast",
        "Referee ablation vs HAR-RV + VXN",
        "Purged nested Ridge walk-forward",
        "Strictly non-overlapping monthly test",
        "C++20 TA-Lib, QQQ Candles & LightGBM",
        "Cash-Account QQQ Signal & Metric Listener",
    ],
}
_INVENTORY_CACHE = {"stamp": None, "payload": None}


def inventory():
    """List bundled studies from the saved workflow files.

    Rebuilding each study from its raw inputs takes several seconds and blocked
    the study picker. Install still rebuilds and checks the file against that code.
    """
    stamp = []
    for identifier in BUILDERS:
        path = DIRECTORY / "workflows" / (identifier + ".study.json")
        if path.is_file():
            stat = path.stat()
            stamp.append((str(path), stat.st_mtime_ns, stat.st_size))
        else:
            stamp.append((str(path), None, None))
    stamp = tuple(stamp)
    if _INVENTORY_CACHE["stamp"] == stamp and _INVENTORY_CACHE["payload"] is not None:
        return deepcopy(_INVENTORY_CACHE["payload"])
    examples = []
    for identifier in BUILDERS:
        path = DIRECTORY / "workflows" / (identifier + ".study.json")
        if not path.is_file():
            continue
        document = json.loads(path.read_text(encoding="utf-8"))
        study = document.get("study") if isinstance(document, dict) else None
        if not isinstance(study, dict) or study.get("id") != identifier or not isinstance(study.get("sources"), list):
            raise ValueError("Bundled study list could not be read from " + path.name)
        if identifier not in _WORKFLOW_NAMES:
            raise ValueError("Bundled study workflows are not listed for " + identifier)
        examples.append({"id": identifier, "name": study["name"], "question": study["question"],
            "summary": "Real retained observations with chronological holdout tests and native C++20 TA-Lib, Logic, ML, and NLP graphs.",
            "sources": [{"name": source["name"], "source_id": source["source_id"],
                         "role": ROLES[source["key"]]}
                        for source in study["sources"]],
            "limitations": ["Uses revised historical observations. Results are retrospective; original historical availability is not established.",
                            "The manual records the source coverage, price conventions and measured outcome of each test."],
            "install_mode": "bundled_retained", "available": True,
            "workflow_names": list(_WORKFLOW_NAMES[identifier]),
            "requirements": ["Built C++20 engine (quantlab-core.exe)"]})
    payload = {"schema": "quantlab2.bundled-studies.v1", "examples": examples}
    _INVENTORY_CACHE["stamp"] = stamp
    _INVENTORY_CACHE["payload"] = payload
    return deepcopy(payload)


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
    if len(nodes) > 100:
        raise ValueError("Split this study into smaller graphs; the node limit is 100")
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


def _v2_analysis_recipe(identifier, study):
    """Create a native C++20 v2 companion graph (TA-Lib, Logic, Control, Stats, LightGBM, NLP, Listener)."""
    nodes, edges, positions = [], [], {}

    def node(nid, operation, request, label, x, y):
        nodes.append({"id": nid, "operation": operation, "request": request, "label": label})
        positions[nid] = {"x": x, "y": y}

    def edge(origin, port, target, input_port):
        edges.append({"from": {"node": origin, "port": port}, "to": {"node": target, "port": input_port}})

    sources = study["sources"]
    for i, src in enumerate(sources):
        node(src["key"], "dataset", {"dataset_id": "@" + src["key"]}, src["name"], 0, i * 200)

    previous = sources[0]["key"]
    for i, src in enumerate(sources[1:], 1):
        key = src["key"]
        jid = "join_" + key
        node(jid, "prepare", {"dataset_id": None, "name": "Observation join · " + key,
             "operations": [{"op": "observation_join", "dataset_id": None, "keys": ["event_time"], "prefix": key, "how": "inner"}]},
             "Match observation date · " + key, i * 310, 60)
        edge(previous, "dataset_id", jid, "dataset_id")
        edge(key, "dataset_id", jid, "operations.0.dataset_id")
        previous = jid

    x0 = len(sources) * 310

    if identifier == "shipping_brent":
        node("brent_series", "logic", {"op": "series_extract", "params": {"column": "brent_usd_per_barrel", "timestamp_column": "event_time"}}, "Extract Brent Spot Series", 310, 420)
        edge("oil", "dataset", "brent_series", "table")
        node("var_fast_w", "data_value", {"data_type": "integer", "literal": 6, "file_path": ""}, "Fast EMA Period (Int)", 310, 260)
        node("ema_fast", "indicator", {"indicator": "ema", "params": {"period": 6}}, "EMA (6w)", 620, 320)
        node("ema_slow", "indicator", {"indicator": "ema", "params": {"period": 16}}, "EMA (16w)", 620, 480)
        node("rsi_14", "indicator", {"indicator": "rsi", "params": {"period": 14}}, "RSI (14w)", 620, 640)
        edge("brent_series", "series", "ema_fast", "series")
        edge("var_fast_w", "value", "ema_fast", "params.period")
        edge("brent_series", "series", "ema_slow", "series")
        edge("brent_series", "series", "rsi_14", "series")
        node("cross_up", "logic", {"op": "crosses_above", "params": {}}, "EMA 6 Crosses Above EMA 16", 940, 380)
        edge("ema_fast", "series", "cross_up", "a")
        edge("ema_slow", "series", "cross_up", "b")
        node("brent_stats", "stats", {"op": "descriptive", "params": {}}, "Descriptive statistics", 940, 640)
        edge("rsi_14", "series", "brent_stats", "series")
        node("log_cross", "listener_action", {"action": "log_event", "params": {"label": "Brent EMA Crossover", "message": "EMA(6) crossed above EMA(16) on retained Brent series"}}, "Log Crossover Signal", 1260, 380)
        edge("cross_up", "boolean", "log_cross", "condition")
        node("disp_brent", "display", {"view_mode": "chart", "chart_type": "line", "title": "Brent EMA(6w) Interactive Chart", "options": {"show_trendline": True, "show_ma": False, "show_grid": True}}, "Display Brent EMA", 1260, 560)
        edge("ema_fast", "series", "disp_brent", "input")
        node("split", "data_op", {"op": "train_test_split", "params": {"test_size": 0.3, "shuffle": False}}, "Chronological 70/30 Split", x0, 60)
        edge(previous, "dataset", "split", "table")
        node("lgbm_fit", "ml", {"op": "train", "params": {"algorithm": "lightgbm_regressor", "n_estimators": 40, "max_depth": 3,
             "features": ["shipping_shock", "weather.rainfall_100mm", "oil.brent_return"], "target": "oil.next_brent_return"}}, "Gradient boosting regressor", x0 + 310, 0)
        edge("split", "train", "lgbm_fit", "table")
        node("lgbm_pred", "ml", {"op": "predict", "params": {}}, "Predict Holdout (C++20)", x0 + 620, 60)
        edge("lgbm_fit", "model", "lgbm_pred", "model")
        edge("split", "test", "lgbm_pred", "table")
        node("disp_preds", "display", {"view_mode": "chart", "chart_type": "line", "title": "Brent Holdout Predictions", "options": {"show_trendline": True, "show_grid": True}}, "Display Holdout Preds", x0 + 930, 60)
        edge("lgbm_pred", "series", "disp_preds", "input")
        node("brent_log", "data_op", {"op": "log_return", "params": {
            "column": "brent_usd_per_barrel", "time_column": "event_time", "group_column": "",
            "periods": 1, "lag": 0, "output": "brent_return_from_price"}},
            "Log return of retained weekly Brent", x0, 280)
        edge("oil", "dataset", "brent_log", "table")
        node("brent_next", "data_op", {"op": "log_return", "params": {
            "column": "brent_usd_per_barrel", "time_column": "event_time", "group_column": "",
            "periods": 1, "lag": -1, "output": "next_brent_return_from_price"}},
            "Next-week log return of retained Brent", x0 + 340, 280)
        edge("oil", "dataset", "brent_next", "table")
        node("transit_log", "data_op", {"op": "log_return", "params": {
            "column": "transit_calls", "time_column": "event_time", "group_column": "",
            "periods": 1, "lag": 0, "output": "transit_log_change"}},
            "Log change of retained weekly transits", x0, 480)
        edge("shipping", "dataset", "transit_log", "table")
        node("transit_neg", "data_op", {"op": "column_math", "params": {
            "operator": "mul", "column_a": "transit_log_change", "scalar": -1, "output": "shipping_shock_from_table"}},
            "Negative of that transit log change", x0 + 340, 480)
        edge("transit_log", "table", "transit_neg", "table")
        node("rain_scale", "data_op", {"op": "column_math", "params": {
            "operator": "div", "column_a": "rainfall_mm", "scalar": 100, "output": "rainfall_100mm_from_mm"}},
            "Retained rainfall divided by 100", x0, 680)
        edge("weather", "dataset", "rain_scale", "table")
        name = "Panama Brent · C++20 TA-Lib, Crossover & LightGBM"
        hyp = "Native C++20 v2 workflow combining typed Data variables, TA-Lib EMA/RSI, crossover logic, Boost.Math statistics, LightGBM regression, and live interactive Display nodes on retained shipping, weather, and Brent data."

    elif identifier == "tlt_news":
        node("tlt_series", "logic", {"op": "series_extract", "params": {"column": "tlt_close", "timestamp_column": "event_time"}}, "Extract TLT Close Series", 310, 480)
        edge("prices", "dataset", "tlt_series", "table")
        node("var_ema_fast", "data_value", {"data_type": "integer", "literal": 12, "file_path": ""}, "Fast EMA Period (Int)", 310, 320)
        node("ema_12", "indicator", {"indicator": "ema", "params": {"period": 12}}, "EMA (12d)", 620, 380)
        node("ema_26", "indicator", {"indicator": "ema", "params": {"period": 26}}, "EMA (26d)", 620, 530)
        node("rsi_14", "indicator", {"indicator": "rsi", "params": {"period": 14}}, "RSI (14d)", 620, 680)
        edge("tlt_series", "series", "ema_12", "series")
        edge("var_ema_fast", "value", "ema_12", "params.period")
        edge("tlt_series", "series", "ema_26", "series")
        edge("tlt_series", "series", "rsi_14", "series")
        node("cross_dn", "logic", {"op": "crosses_below", "params": {}}, "EMA 12 Crosses Below EMA 26", 940, 440)
        edge("ema_12", "series", "cross_dn", "a")
        edge("ema_26", "series", "cross_dn", "b")
        node("gate_sig", "control", {"op": "gate", "params": {}}, "Condition Gate", 1250, 440)
        edge("cross_dn", "boolean", "gate_sig", "condition")
        edge("rsi_14", "series", "gate_sig", "value")
        node("log_sig", "listener_action", {"action": "log_event", "params": {"label": "TLT Trend Signal", "message": "Evaluated TLT EMA(12)/EMA(26) trend gate"}}, "Log Trend Signal", 1550, 440)
        edge("cross_dn", "boolean", "log_sig", "condition")
        node("tlt_stats", "stats", {"op": "descriptive", "params": {}}, "Descriptive statistics", 940, 680)
        edge("rsi_14", "series", "tlt_stats", "series")
        node("fomc_docs", "dataset", {"dataset_id": "@news_documents"}, "24 Original FOMC Statements", 0, 780)
        node("fomc_tfidf", "nlp", {"op": "tfidf", "params": {"text_column": "text", "max_features": 120, "top_k": 10}}, "TF-IDF keywords", 360, 780)
        edge("fomc_docs", "dataset", "fomc_tfidf", "table")
        node("disp_tlt", "display", {"view_mode": "chart", "chart_type": "line", "title": "TLT Close Interactive Chart", "options": {"show_trendline": True, "show_ma": True, "ma_window": 12, "show_grid": True}}, "Display TLT Series", 1250, 680)
        edge("tlt_series", "series", "disp_tlt", "input")
        name = "TLT & FOMC · C++20 TA-Lib, Crossover & NLP"
        hyp = "Native C++20 v2 workflow running typed Data parameters, TA-Lib EMA/RSI, crossover condition gating, Boost.Math statistics, Eigen TF-IDF, and interactive Display views on retained TLT prices and FOMC statements."

    elif identifier == "wheat_positioning":
        node("weat_series", "logic", {"op": "series_extract", "params": {"column": "weat_adjusted_close", "timestamp_column": "event_time"}}, "Extract WEAT Close Series", 310, 420)
        edge("wheat_prices", "dataset", "weat_series", "table")
        node("rsi_14", "indicator", {"indicator": "rsi", "params": {"period": 14}}, "RSI (14w)", 620, 420)
        edge("weat_series", "series", "rsi_14", "series")
        node("var_rsi_cut", "data_value", {"data_type": "number", "literal": 45.0, "file_path": ""}, "RSI Cutoff (Float)", 620, 280)
        node("rsi_low", "logic", {"op": "compare", "params": {"operator": "lt", "scalar": 45.0}}, "RSI < 45", 930, 420)
        edge("rsi_14", "series", "rsi_low", "a")
        edge("var_rsi_cut", "value", "rsi_low", "params.scalar")
        node("crowd_series", "logic", {"op": "series_extract", "params": {"column": "managed_money_crowding_z", "timestamp_column": "event_time"}}, "Extract Crowding Z-Score", 310, 620)
        edge("positioning", "dataset", "crowd_series", "table")
        node("crowd_low", "logic", {"op": "compare", "params": {"operator": "lt", "scalar": -0.5}}, "Crowding Z < -0.5", 620, 620)
        edge("crowd_series", "series", "crowd_low", "a")
        node("both_cond", "logic", {"op": "and", "params": {}}, "Oversold AND Short-Crowded", 1230, 520)
        edge("rsi_low", "boolean", "both_cond", "a")
        edge("crowd_low", "boolean", "both_cond", "b")
        node("branch", "control", {"op": "if_else", "params": {}}, "If / Else Signal Router", 1530, 520)
        edge("both_cond", "boolean", "branch", "condition")
        edge("crowd_series", "series", "branch", "if_true")
        edge("rsi_14", "series", "branch", "if_false")
        node("log_crowd", "listener_action", {"action": "log_event", "params": {"label": "Wheat Crowding Setup", "message": "Evaluated WEAT RSI + CFTC crowding boolean rule"}}, "Log Crowding Signal", 1830, 520)
        edge("both_cond", "boolean", "log_crowd", "condition")
        node("disp_crowd", "display", {"view_mode": "chart", "chart_type": "line", "title": "CFTC Crowding Z-Score (Interactive)", "options": {"show_bands": True, "show_grid": True}}, "Display Crowding Z", 930, 660)
        edge("crowd_series", "series", "disp_crowd", "input")
        node("split", "data_op", {"op": "train_test_split", "params": {"test_size": 0.3, "shuffle": False}}, "Chronological 70/30 Split", x0, 60)
        edge(previous, "dataset", "split", "table")
        node("lgbm_fit", "ml", {"op": "train", "params": {"algorithm": "lightgbm_regressor", "n_estimators": 50, "max_depth": 3,
             "features": ["managed_money_crowding_z", "plains_weather.plains_drought_anomaly", "wheat_prices.lag_weat_return"], "target": "wheat_prices.next_4w_weat_return"}}, "Gradient boosting regressor", x0 + 310, 0)
        edge("split", "train", "lgbm_fit", "table")
        node("lgbm_pred", "ml", {"op": "predict", "params": {}}, "Predict Holdout (C++20)", x0 + 620, 60)
        edge("lgbm_fit", "model", "lgbm_pred", "model")
        edge("split", "test", "lgbm_pred", "table")
        node("anom", "ml", {"op": "anomaly_detection", "params": {"contamination": 0.05, "features": ["managed_money_crowding_z", "plains_weather.plains_drought_anomaly"]}}, "Anomaly detection", x0 + 310, 200)
        edge(previous, "dataset", "anom", "table")
        node("crowd_z", "data_op", {"op": "lagged_zscore", "params": {
            "column": "managed_money_net_oi", "group_column": "", "time_column": "event_time",
            "window": 52, "lag": 1, "min_std": 1e-12, "output": "crowding_z_from_table"}},
            "Previous-52 z-score of retained Managed Money net", x0, 280)
        edge("positioning", "dataset", "crowd_z", "table")
        name = "Wheat Crowding · C++20 TA-Lib, Boolean Gate & LightGBM"
        hyp = "Native C++20 v2 workflow combining typed threshold variables, TA-Lib RSI, boolean AND / If-Else control flow, Eigen anomaly detection, LightGBM regression, and interactive Display views on retained CFTC wheat, Kansas drought, and WEAT data."

    elif identifier == "ta_beginner_crossover_disproved":
        node("aapl_ohlcv", "dataset", {"dataset_id": "@aapl_ohlcv"}, "AAPL · Daily Adjusted OHLCV (2018–2025)", 0, 260)
        node("aapl_close", "logic", {"op": "series_extract", "params": {"column": "close", "timestamp_column": "session_date"}}, "Extract AAPL Close Series", 310, 260)
        edge("aapl_ohlcv", "dataset", "aapl_close", "table")
        node("aapl_bars", "logic", {"op": "ohlcv_extract", "params": {"open": "open", "high": "high", "low": "low", "close": "close", "volume": "volume", "timestamp": "session_date"}}, "Extract AAPL OHLCV Bars", 0, 480)
        edge("aapl_ohlcv", "dataset", "aapl_bars", "table")
        node("disp_ohlcv", "display", {"view_mode": "chart", "chart_type": "candlestick", "title": "AAPL Daily Candlestick + Volume", "options": {"show_ma": True, "ma_window": 20, "show_grid": True}}, "Display AAPL Candles", 310, 480)
        edge("aapl_bars", "ohlcv", "disp_ohlcv", "input")
        node("var_fast_p", "data_value", {"data_type": "integer", "literal": 9, "file_path": ""}, "Retail Fast EMA (Int)", 310, 100)
        node("ema_9", "indicator", {"indicator": "ema", "params": {"period": 9}}, "EMA (9d)", 620, 140)
        node("ema_21", "indicator", {"indicator": "ema", "params": {"period": 21}}, "EMA (21d)", 620, 280)
        node("rsi_14", "indicator", {"indicator": "rsi", "params": {"period": 14}}, "RSI (14d)", 620, 420)
        node("macd_12_26", "indicator", {"indicator": "macd", "params": {"fast": 12, "slow": 26, "signal": 9, "output_key": "histogram"}}, "MACD histogram (12, 26, 9)", 620, 560)
        edge("aapl_close", "series", "ema_9", "series")
        edge("var_fast_p", "value", "ema_9", "params.period")
        edge("aapl_close", "series", "ema_21", "series")
        edge("aapl_close", "series", "rsi_14", "series")
        edge("aapl_close", "series", "macd_12_26", "series")
        node("disp_macd", "display", {"view_mode": "chart", "chart_type": "line", "title": "AAPL MACD histogram (2018 chart sample)", "options": {"show_grid": True}}, "Display MACD histogram", 1250, 700)
        edge("macd_12_26", "series", "disp_macd", "input")
        node("cross_up", "logic", {"op": "crosses_above", "params": {}}, "EMA 9 Crosses Above EMA 21", 940, 200)
        edge("ema_9", "series", "cross_up", "a")
        edge("ema_21", "series", "cross_up", "b")
        node("rsi_oversold", "logic", {"op": "compare", "params": {"operator": "lt", "scalar": 30.0}}, "RSI(14) < 30 Oversold", 940, 420)
        edge("rsi_14", "series", "rsi_oversold", "a")
        node("retail_and", "logic", {"op": "and", "params": {}}, "Crossover AND Oversold", 1250, 300)
        edge("cross_up", "boolean", "retail_and", "a")
        edge("rsi_oversold", "boolean", "retail_and", "b")
        node("log_retail", "listener_action", {"action": "log_event", "params": {"label": "Retail TA Rule Check", "message": "Evaluated beginner EMA 9/21 + RSI 14 rule on retained AAPL bars"}}, "Log Retail Signal", 1560, 300)
        edge("retail_and", "boolean", "log_retail", "condition")
        node("rsi_stats", "stats", {"op": "descriptive", "params": {}}, "RSI distribution", 940, 560)
        edge("rsi_14", "series", "rsi_stats", "series")
        node("disp_rsi", "display", {"view_mode": "chart", "chart_type": "line", "title": "AAPL RSI(14) Interactive Chart", "options": {"show_bands": True, "show_grid": True}}, "Display AAPL RSI(14)", 1250, 560)
        edge("rsi_14", "series", "disp_rsi", "input")
        node("split", "data_op", {"op": "train_test_split", "params": {"test_size": 0.42, "shuffle": False}}, "Chronological Train/Holdout Split", x0, 0)
        edge(previous, "dataset", "split", "table")
        node("lgbm_fit", "ml", {"op": "train", "params": {"algorithm": "lightgbm_regressor", "n_estimators": 40, "max_depth": 3,
             "features": ["lag_rel_return", "ema9_21_cross", "rsi14_30_70", "macd_sign"], "target": "next_60d_rel_return"}}, "Gradient boosting on beginner rules", x0 + 310, 0)
        edge("split", "train", "lgbm_fit", "table")
        node("lgbm_pred", "ml", {"op": "predict", "params": {}}, "Predict 2020–2025 Holdout", x0 + 620, 0)
        edge("lgbm_fit", "model", "lgbm_pred", "model")
        edge("split", "test", "lgbm_pred", "table")
        name = "Stocks TA · C++20 TA-Lib Beginner Rule Disproof"
        hyp = "Live C++20 TA-Lib computation of EMA(9)/EMA(21) crossover, RSI(14) 30/70, and MACD(12,26,9) with typed Data variables, an AAPL candlestick display, and interactive inspection on real Dow-30 US stocks demonstrating lack of out-of-sample predictive edge."

    elif identifier == "ta_multi_indicator_stock_edge":
        node("aapl_ohlcv", "dataset", {"dataset_id": "@aapl_ohlcv"}, "AAPL · Daily Adjusted OHLCV (2018–2025)", 0, 280)
        node("aapl_close", "logic", {"op": "series_extract", "params": {"column": "close", "timestamp_column": "session_date"}}, "Extract AAPL Close Series", 310, 240)
        node("aapl_bars", "logic", {"op": "ohlcv_extract", "params": {"open": "open", "high": "high", "low": "low", "close": "close", "volume": "volume", "timestamp": "session_date"}}, "Extract AAPL OHLCV Bars", 310, 440)
        edge("aapl_ohlcv", "dataset", "aapl_close", "table")
        edge("aapl_ohlcv", "dataset", "aapl_bars", "table")
        node("var_ema_50", "data_value", {"data_type": "integer", "literal": 50, "file_path": ""}, "Trend Fast EMA (Int)", 310, 80)
        node("ema_50", "indicator", {"indicator": "ema", "params": {"period": 50}}, "EMA (50d)", 620, 140)
        node("ema_200", "indicator", {"indicator": "ema", "params": {"period": 200}}, "EMA (200d)", 620, 260)
        node("bb_bw", "indicator", {"indicator": "bollinger_bandwidth", "params": {"period": 20, "std_mult": 2.0}}, "Bollinger Bandwidth (20d)", 620, 380)
        node("natr_14", "indicator", {"indicator": "natr", "params": {"period": 14}}, "NATR (14d)", 620, 500)
        node("donch_252", "indicator", {"indicator": "donchian_channels", "params": {"period": 252, "output_key": "upper"}}, "52W Donchian upper band", 620, 620)
        node("roc_126", "indicator", {"indicator": "roc", "params": {"period": 126}}, "ROC (126d)", 620, 740)
        edge("aapl_close", "series", "ema_50", "series")
        edge("var_ema_50", "value", "ema_50", "params.period")
        edge("aapl_close", "series", "ema_200", "series")
        edge("aapl_close", "series", "bb_bw", "series")
        edge("aapl_close", "series", "roc_126", "series")
        edge("aapl_bars", "ohlcv", "natr_14", "series")
        edge("aapl_bars", "ohlcv", "donch_252", "series")
        node("disp_donch", "display", {"view_mode": "chart", "chart_type": "line", "title": "AAPL 252-day Donchian upper band (2018 chart sample)", "options": {"show_grid": True}}, "Display Donchian upper band", 940, 820)
        edge("donch_252", "series", "disp_donch", "input")
        node("trend_up", "logic", {"op": "compare", "params": {"operator": "gt"}}, "EMA 50 > EMA 200 Trend", 940, 200)
        edge("ema_50", "series", "trend_up", "a")
        edge("ema_200", "series", "trend_up", "b")
        node("vol_stats", "stats", {"op": "descriptive", "params": {}}, "NATR regime statistics", 940, 500)
        edge("natr_14", "series", "vol_stats", "series")
        node("log_regime", "listener_action", {"action": "log_event", "params": {"label": "Multi-Indicator Stock Regime", "message": "Evaluated 6-indicator pure technical trend and volatility regime on retained Dow-30 stock data"}}, "Log Technical Regime", 1250, 200)
        edge("trend_up", "boolean", "log_regime", "condition")
        node("disp_ohlcv", "display", {"view_mode": "chart", "chart_type": "candlestick", "title": "AAPL Daily Candlestick + Volume", "options": {"show_trendline": True, "show_ma": True, "ma_window": 20, "show_grid": True}}, "Display AAPL Candles", 940, 680)
        edge("aapl_bars", "ohlcv", "disp_ohlcv", "input")
        node("disp_panel", "display", {"view_mode": "table", "chart_type": "table", "title": "Dow-30 6-Indicator Panel (Search/Sort/Filter)", "options": {"save_to_disk": False}}, "Display Stock Panel", x0 + 930, 0)
        edge(previous, "dataset", "disp_panel", "input")
        node("split", "data_op", {"op": "train_test_split", "params": {"test_size": 0.42, "shuffle": False}}, "Chronological Train/Holdout Split", x0, 0)
        edge(previous, "dataset", "split", "table")
        node("lgbm_fit", "ml", {"op": "train", "params": {"algorithm": "lightgbm_regressor", "n_estimators": 60, "max_depth": 3,
             "features": ["lag_rel_return", "high52w_ratio_cs", "mom_12_1_vol_cs", "fip_12_cs", "ema50_200_spread_cs", "bb_bw_cs", "natr14_cs"],
             "target": "next_60d_rel_return"}}, "Gradient boosting on 6 indicators", x0 + 310, 0)
        edge("split", "train", "lgbm_fit", "table")
        node("lgbm_pred", "ml", {"op": "predict", "params": {}}, "Predict 2020–2025 Holdout", x0 + 620, 0)
        edge("lgbm_fit", "model", "lgbm_pred", "model")
        edge("split", "test", "lgbm_pred", "table")
        name = "Stocks TA · C++20 6-Indicator Pure Technical Ensemble"
        hyp = "Live C++20 TA-Lib multi-indicator workflow with typed parameter variables, interactive Candlestick & Table Display nodes, EMA(50)/EMA(200), Bollinger Bandwidth, NATR(14), 52-week Donchian Channels, ROC(126), Boost.Math regime statistics, and LightGBM regression on 30 real Dow-30 US stocks."

    elif identifier == "oil_volatility_multisource":
        node("uso_ohlcv", "dataset", {"dataset_id": "@uso_ohlcv"}, "USO · Daily Adjusted OHLCV (2020–2026)", 0, 820)
        node("uso_bars", "logic", {"op": "ohlcv_extract", "params": {"open": "open", "high": "high", "low": "low", "close": "close", "volume": "volume", "timestamp": "session_date"}}, "Extract USO OHLCV Bars", 310, 820)
        node("uso_close", "logic", {"op": "series_extract", "params": {"column": "close", "timestamp_column": "session_date"}}, "Extract USO Close Series", 310, 980)
        edge("uso_ohlcv", "dataset", "uso_bars", "table")
        edge("uso_ohlcv", "dataset", "uso_close", "table")
        node("disp_uso_candles", "display", {"view_mode": "chart", "chart_type": "candlestick", "title": "USO Daily Candlestick + Volume (2020–2026)", "options": {"show_ma": True, "ma_window": 20, "show_grid": True}}, "Display USO Candles", 620, 740)
        edge("uso_bars", "ohlcv", "disp_uso_candles", "input")
        node("var_ema_fast", "data_value", {"data_type": "integer", "literal": 20, "file_path": ""}, "USO Fast EMA Period (Int)", 310, 1140)
        node("ema_20", "indicator", {"indicator": "ema", "params": {"period": 20}}, "EMA (20d)", 620, 920)
        node("ema_60", "indicator", {"indicator": "ema", "params": {"period": 60}}, "EMA (60d)", 620, 1060)
        node("natr_14", "indicator", {"indicator": "natr", "params": {"period": 14}}, "NATR (14d)", 620, 1200)
        node("bbw_20", "indicator", {"indicator": "bollinger_bandwidth", "params": {"period": 20, "std_mult": 2.0}}, "Bollinger Bandwidth (20d)", 620, 1340)
        edge("uso_close", "series", "ema_20", "series")
        edge("var_ema_fast", "value", "ema_20", "params.period")
        edge("uso_close", "series", "ema_60", "series")
        edge("uso_bars", "ohlcv", "natr_14", "series")
        edge("uso_close", "series", "bbw_20", "series")
        node("natr_stats", "stats", {"op": "descriptive", "params": {}}, "USO NATR(14) statistics", 940, 1200)
        edge("natr_14", "series", "natr_stats", "series")
        node("cush_series", "logic", {"op": "series_extract", "params": {"column": "abs_cush_anom", "timestamp_column": "event_time"}}, "Extract Cushing Anomaly Magnitude", 310, 380)
        edge("eia_inventories", "dataset", "cush_series", "table")
        node("var_cush_thr", "data_value", {"data_type": "number", "literal": 0.25, "file_path": ""}, "Cushing Imbalance Threshold (Float)", 310, 520)
        node("cush_high", "logic", {"op": "compare", "params": {"operator": "gt", "scalar": 0.25}}, "Cushing |Anom| > 25%", 620, 380)
        edge("cush_series", "series", "cush_high", "a")
        edge("var_cush_thr", "value", "cush_high", "params.scalar")
        node("ovx_series", "logic", {"op": "series_extract", "params": {"column": "ovx_level", "timestamp_column": "event_time"}}, "Extract FRED OVX Level", 310, 620)
        edge("fred_oil_macro", "dataset", "ovx_series", "table")
        node("ovx_high", "logic", {"op": "compare", "params": {"operator": "gt", "scalar": 40.0}}, "OVX > 40 Stress", 620, 560)
        edge("ovx_series", "series", "ovx_high", "a")
        node("stress_or", "logic", {"op": "or", "params": {}}, "Physical Hub OR Implied Vol Stress", 940, 460)
        edge("cush_high", "boolean", "stress_or", "a")
        edge("ovx_high", "boolean", "stress_or", "b")
        node("log_stress", "listener_action", {"action": "log_event", "params": {"label": "Oil Volatility Stress Regime", "message": "Triggered Cushing physical imbalance or OVX > 40 stress alert"}}, "Log Oil Stress Alert", 1250, 460)
        edge("stress_or", "boolean", "log_stress", "condition")
        node("disp_ovx", "display", {"view_mode": "chart", "chart_type": "line", "title": "FRED CBOE OVX Volatility Index (Interactive)", "options": {"show_bands": True, "show_grid": True}}, "Display FRED OVX", 940, 660)
        edge("ovx_series", "series", "disp_ovx", "input")
        node("oil_anom", "ml", {"op": "anomaly_detection", "params": {"contamination": 0.05, "features": ["eia_inventories.abs_crude_anom", "eia_inventories.abs_cush_anom", "cftc_wti_positioning.cftc_wti_crowding_z"]}}, "EIA/CFTC Regime Anomalies", x0, 260)
        edge(previous, "dataset", "oil_anom", "table")
        node("disp_oil_panel", "display", {"view_mode": "table", "chart_type": "table", "title": "4-Source Crude Volatility Panel (Search/Sort/Filter)", "options": {"save_to_disk": False}}, "Display 4-Source Panel", x0 + 310, 260)
        edge(previous, "dataset", "disp_oil_panel", "input")
        node("split", "data_op", {"op": "train_test_split", "params": {"test_size": 0.37, "shuffle": False}}, "Chronological Train/Holdout Split", x0, 60)
        edge(previous, "dataset", "split", "table")
        node("lgbm_fit", "ml", {"op": "train", "params": {"algorithm": "lightgbm_regressor", "n_estimators": 60, "max_depth": 3,
             "features": ["lrv1", "lrv5", "lrv21", "lpk5", "fred_oil_macro.lovx", "fred_oil_macro.baa10y",
                          "eia_inventories.abs_crude_anom", "eia_inventories.abs_cush_anom",
                          "cftc_wti_positioning.cftc_wti_crowding_z"],
             "target": "fwd_lrv21"}}, "Gradient boosting oil volatility", x0 + 310, 60)
        edge("split", "train", "lgbm_fit", "table")
        node("lgbm_pred", "ml", {"op": "predict", "params": {}}, "Predict 2022–2026 Holdout", x0 + 620, 60)
        edge("lgbm_fit", "model", "lgbm_pred", "model")
        edge("split", "test", "lgbm_pred", "table")
        node("disp_lgbm_vol", "display", {"view_mode": "chart", "chart_type": "line", "title": "Predicted 21d Log Oil Volatility (LightGBM)", "options": {"show_trendline": True, "show_grid": True}}, "Display Vol Predictions", x0 + 930, 60)
        edge("lgbm_pred", "series", "disp_lgbm_vol", "input")
        name = "Crude Oil Volatility · C++20 TA-Lib, Inventory Regime & LightGBM"
        hyp = "Native C++20 v2 workflow uniting four authenticated API datasets (EIA, FRED, Tiingo, CFTC) with USO Candlestick display, TA-Lib EMA/NATR/BBW, typed threshold variables, boolean stress alerts, Eigen anomaly detection, and LightGBM volatility forecasting."

    elif identifier == "qqq_cash_regime":
        node("qqq_ohlcv", "dataset", {"dataset_id": "@qqq_ohlcv"}, "QQQ · Daily Adjusted OHLCV (2020–2026)", 0, 520)
        node("qqq_bars", "logic", {"op": "ohlcv_extract", "params": {"open": "open", "high": "high", "low": "low", "close": "close", "volume": "volume", "timestamp": "session_date"}}, "Extract QQQ OHLCV Bars", 310, 520)
        node("qqq_close", "logic", {"op": "series_extract", "params": {"column": "close", "timestamp_column": "session_date"}}, "Extract QQQ Close Series", 310, 680)
        edge("qqq_ohlcv", "dataset", "qqq_bars", "table")
        edge("qqq_ohlcv", "dataset", "qqq_close", "table")
        node("disp_qqq_candles", "display", {"view_mode": "chart", "chart_type": "candlestick", "title": "QQQ Daily Candlestick + Volume (2020–2026)", "options": {"show_ma": True, "ma_window": 50, "show_grid": True}}, "Display QQQ Candles", 620, 440)
        edge("qqq_bars", "ohlcv", "disp_qqq_candles", "input")
        node("var_ema_50", "data_value", {"data_type": "integer", "literal": 50, "file_path": ""}, "Fast Trend EMA (Int)", 310, 840)
        node("ema_50", "indicator", {"indicator": "ema", "params": {"period": 50}}, "EMA (50d)", 620, 620)
        node("ema_200", "indicator", {"indicator": "ema", "params": {"period": 200}}, "EMA (200d)", 620, 760)
        node("natr_14", "indicator", {"indicator": "natr", "params": {"period": 14}}, "NATR (14d)", 620, 900)
        node("bbw_20", "indicator", {"indicator": "bollinger_bandwidth", "params": {"period": 20, "std_mult": 2.0}}, "Bollinger Bandwidth (20d)", 620, 1040)
        edge("qqq_close", "series", "ema_50", "series")
        edge("var_ema_50", "value", "ema_50", "params.period")
        edge("qqq_close", "series", "ema_200", "series")
        edge("qqq_bars", "ohlcv", "natr_14", "series")
        edge("qqq_close", "series", "bbw_20", "series")
        node("natr_stats", "stats", {"op": "descriptive", "params": {}}, "QQQ NATR(14) statistics", 940, 900)
        edge("natr_14", "series", "natr_stats", "series")
        node("disp_panel", "display", {"view_mode": "table", "chart_type": "table", "title": "QQQ Cash-Account Multi-Source Panel (Search/Sort/Filter)", "options": {"save_to_disk": False}}, "Display QQQ Panel", x0 + 310, 240)
        edge(previous, "dataset", "disp_panel", "input")
        node("split", "data_op", {"op": "train_test_split", "params": {"test_size": 0.27, "shuffle": False}}, "Chronological Train/Holdout Split", x0, 60)
        edge(previous, "dataset", "split", "table")
        node("lgbm_fit", "ml", {"op": "train", "params": {"algorithm": "lightgbm_regressor", "n_estimators": 60, "max_depth": 3,
             "features": ["lrv1", "lrv5", "lrv21", "lpk5", "fred_vol_term.lvxn", "fred_vol_term.vts", "fred_vol_term.vxn_vix"],
             "target": "fwd_lrv21"}}, "Gradient boosting QQQ volatility", x0 + 310, 60)
        edge("split", "train", "lgbm_fit", "table")
        node("lgbm_pred", "ml", {"op": "predict", "params": {}}, "Predict 2022–2026 Holdout", x0 + 620, 60)
        edge("lgbm_fit", "model", "lgbm_pred", "model")
        edge("split", "test", "lgbm_pred", "table")
        node("disp_lgbm", "display", {"view_mode": "chart", "chart_type": "line", "title": "Predicted 21d Log QQQ Volatility (LightGBM)", "options": {"show_trendline": True, "show_grid": True}}, "Display Vol Predictions", x0 + 930, 60)
        edge("lgbm_pred", "series", "disp_lgbm", "input")
        name = "QQQ Cash Regime · C++20 TA-Lib, Candles & LightGBM"
        hyp = "Native C++20 workflow uniting Tiingo QQQ/SHY and FRED VXN/VIX/VXV term structure with QQQ Candlestick Display, TA-Lib EMA(50/200)/NATR/BBW, typed slider variable, Boost.Math statistics, and LightGBM volatility forecasting."

    else:
        node("tlt_series", "logic", {"op": "series_extract", "params": {"column": "tlt_adjusted_close", "timestamp_column": "event_time"}}, "Extract TLT Adj Close", 310, 400)
        edge("tlt_prices", "dataset", "tlt_series", "table")
        node("ema_9", "indicator", {"indicator": "ema", "params": {"period": 9}}, "EMA (9w)", 620, 320)
        node("ema_21", "indicator", {"indicator": "ema", "params": {"period": 21}}, "EMA (21w)", 620, 480)
        edge("tlt_series", "series", "ema_9", "series")
        edge("tlt_series", "series", "ema_21", "series")
        node("cross_up", "logic", {"op": "crosses_above", "params": {}}, "EMA 9 Crosses Above EMA 21", 930, 400)
        edge("ema_9", "series", "cross_up", "a")
        edge("ema_21", "series", "cross_up", "b")
        node("pol_series", "logic", {"op": "series_extract", "params": {"column": "news_polarity_28d", "timestamp_column": "event_time"}}, "Extract 28d News Polarity", 310, 620)
        edge("macro_news", "dataset", "pol_series", "table")
        node("var_pol_thr", "data_value", {"data_type": "number", "literal": 0.1, "file_path": ""}, "Polarity Threshold (Float)", 310, 740)
        node("pol_trig", "listener_action", {"action": "threshold_trigger", "params": {"operator": "gt", "threshold": 0.1}}, "Polarity > 0.10 Trigger", 620, 620)
        edge("pol_series", "series", "pol_trig", "value")
        edge("var_pol_thr", "value", "pol_trig", "params.threshold")
        node("log_pol", "listener_action", {"action": "log_event", "params": {"label": "Guardian Polarity Signal", "message": "Evaluated Guardian macro-news polarity threshold"}}, "Log Polarity Signal", 930, 620)
        edge("pol_trig", "triggered", "log_pol", "condition")
        node("disp_pol", "display", {"view_mode": "chart", "chart_type": "bar", "title": "28d Guardian News Polarity (Interactive)", "options": {"show_bands": True, "show_grid": True}}, "Display Polarity Bars", 1250, 620)
        edge("pol_series", "series", "disp_pol", "input")
        node("docs", "dataset", {"dataset_id": "@news_documents"}, "200 Guardian Business Articles", 0, 860)
        node("tfidf", "nlp", {"op": "tfidf", "params": {"text_column": "text", "max_features": 150, "top_k": 10}}, "TF-IDF keywords", 360, 860)
        edge("docs", "dataset", "tfidf", "table")
        node("split", "data_op", {"op": "train_test_split", "params": {"test_size": 0.3, "shuffle": False}}, "Chronological 70/30 Split", x0, 60)
        edge(previous, "dataset", "split", "table")
        node("lgbm_fit", "ml", {"op": "train", "params": {"algorithm": "lightgbm_regressor", "n_estimators": 50, "max_depth": 3,
             "features": ["news_polarity_28d", "treasury_rates.change_20y_pp", "tlt_prices.lag_tlt_return"], "target": "tlt_prices.next_2w_tlt_return"}}, "Gradient boosting regressor", x0 + 310, 0)
        edge("split", "train", "lgbm_fit", "table")
        node("lgbm_pred", "ml", {"op": "predict", "params": {}}, "Predict Holdout (C++20)", x0 + 620, 60)
        edge("lgbm_fit", "model", "lgbm_pred", "model")
        edge("split", "test", "lgbm_pred", "table")
        node("hit_spread", "data_op", {"op": "column_math", "params": {
            "operator": "sub", "column_a": "positive_hits_28d", "column_b": "negative_hits_28d", "output": "hit_spread"}},
            "Positive minus negative 28-day hits", x0, 280)
        edge("macro_news", "dataset", "hit_spread", "table")
        node("hit_sum", "data_op", {"op": "column_math", "params": {
            "operator": "add", "column_a": "positive_hits_28d", "column_b": "negative_hits_28d", "output": "hit_sum"}},
            "Positive plus negative 28-day hits", x0 + 340, 280)
        edge("hit_spread", "table", "hit_sum", "table")
        node("hit_denom", "data_op", {"op": "column_math", "params": {
            "operator": "add", "column_a": "hit_sum", "scalar": 1, "output": "hit_denom"}},
            "Hit sum plus one", x0 + 680, 280)
        edge("hit_sum", "table", "hit_denom", "table")
        node("polarity_ratio", "data_op", {"op": "column_math", "params": {
            "operator": "div", "column_a": "hit_spread", "column_b": "hit_denom", "output": "polarity_from_sums"}},
            "Polarity ratio from saved 28-day sums", x0 + 1020, 280)
        edge("hit_denom", "table", "polarity_ratio", "table")
        node("article_denom", "data_op", {"op": "column_math", "params": {
            "operator": "add", "column_a": "articles_28d", "scalar": 1, "output": "article_denom"}},
            "Article count plus one", x0 + 1360, 280)
        edge("polarity_ratio", "table", "article_denom", "table")
        node("unseg_ratio", "data_op", {"op": "column_math", "params": {
            "operator": "div", "column_a": "hit_sum", "column_b": "article_denom", "output": "unsegregated_from_sums"}},
            "Unsegregated rate from saved 28-day sums", x0 + 1700, 280)
        edge("article_denom", "table", "unseg_ratio", "table")
        name = "Guardian Macro News · C++20 NLP, TA-Lib & LightGBM"
        hyp = "Native C++20 v2 workflow combining typed threshold variables, Eigen TF-IDF, TA-Lib EMA crossovers, threshold listener triggers, interactive Polarity Display, and LightGBM regression on retained Guardian news, DGS20, and TLT data."

    return {"schema": "quantlab2.research-graph.v1", "name": name, "hypothesis": hyp, "project_id": None,
            "nodes": nodes, "edges": edges, "layout": {"nodes": positions, "viewport": {"x": 30, "y": 30, "zoom": .6}}}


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
    elif identifier in {"wheat_positioning", "ta_beginner_crossover_disproved", "ta_multi_indicator_stock_edge"} and study.get("nested_controls"):
        additional.append({"key": "nested_walk_forward", "graph": _nested_recipe(study)})
        if identifier == "ta_multi_indicator_stock_edge" and study.get("quarterly_panel"):
            q_study = {
                **study,
                "name": "Stocks TA · 6-Indicator Pure Technical (Non-Overlapping Quarterly)",
                "sources": [{
                    "key": study["quarterly_panel"]["key"],
                    "name": study["quarterly_panel"]["name"],
                    "source_id": "yahoo_finance_chart",
                    "fields": study["sources"][0]["fields"],
                    "snapshot": study["quarterly_panel"]["snapshot"],
                }],
                "forecast_comparison": {"hac_lags": 1, "alpha": 0.05},
            }
            additional.append({"key": "non_overlapping_quarterly", "graph": recipe(q_study)})
    elif identifier == "oil_volatility_multisource":
        additional.append({"key": "har_ovx_ablation", "graph": recipe({
            **study,
            "name": "Crude Oil Volatility · Referee ablation vs HAR-RV + OVX",
            "question": (
                "Does adding EIA physical crude & Cushing inventories, FRED BAA10Y credit spreads, and "
                "Tiingo Parkinson intraday range still improve out-of-sample 21-day oil volatility forecasts "
                "when the baseline already includes CBOE OVX implied volatility?"
            ),
            "baseline_features": study["ovx_baseline_features"],
        })})
        additional.append({"key": "nested_walk_forward", "graph": _nested_recipe(study)})
        if study.get("monthly_panel"):
            m_study = {
                **study,
                "name": "Crude Oil Volatility · Strictly Non-Overlapping Monthly Test",
                "sources": [{
                    "key": study["monthly_panel"]["key"],
                    "name": study["monthly_panel"]["name"],
                    "source_id": "oil_volatility_multisource",
                    "fields": study["monthly_panel"]["fields"],
                    "snapshot": study["monthly_panel"]["snapshot"],
                }],
                "forecast_comparison": {"hac_lags": 1, "alpha": 0.05},
            }
            additional.append({"key": "non_overlapping_monthly", "graph": recipe(m_study)})
    elif identifier == "qqq_cash_regime":
        additional.append({"key": "har_vxn_ablation", "graph": recipe({
            **study,
            "name": "QQQ Risk Regimes · Referee ablation vs HAR-RV + VXN",
            "question": (
                "Does adding the S&P 500 VIX term-structure slope (VIX/VXV), Nasdaq-vs-S&P implied-vol spread "
                "(VXN/VIX), and 5-day intraday Parkinson range still improve out-of-sample 21-day QQQ volatility "
                "forecasts when the baseline already includes CBOE VXN implied volatility?"
            ),
            "baseline_features": study["vxn_baseline_features"],
        })})
        additional.append({"key": "nested_walk_forward", "graph": _nested_recipe(study)})
        if study.get("monthly_panel"):
            m_study = {
                **study,
                "name": "QQQ Risk Regimes · Strictly Non-Overlapping Monthly Test",
                "sources": [{
                    "key": study["monthly_panel"]["key"],
                    "name": study["monthly_panel"]["name"],
                    "source_id": "qqq_cash_regime",
                    "fields": study["monthly_panel"]["fields"],
                    "snapshot": study["monthly_panel"]["snapshot"],
                }],
                "forecast_comparison": {"hac_lags": 1, "alpha": 0.05},
            }
            additional.append({"key": "non_overlapping_monthly", "graph": recipe(m_study)})
        # Companion deployable Listener Graph demonstrating BOTH Signal Notification ("QQQ is Bullish/Bearish/Hold")
        # and Metric Notification ("QQQ · 21d Predicted Volatility")
        lnodes = [
            {"id": "qqq_har_ta", "operation": "dataset", "label": "Tiingo · QQQ & SHY Panel", "request": {"dataset_id": "@qqq_har_ta"}},
            {"id": "fred_vol_term", "operation": "dataset", "label": "FRED · VXN, VIX & VIX3M", "request": {"dataset_id": "@fred_vol_term"}},
            {"id": "join_vol", "operation": "prepare", "label": "Join QQQ + FRED Term Structure",
             "request": {"dataset_id": None, "name": "QQQ + FRED Listener Join",
                         "operations": [{"op": "observation_join", "dataset_id": None, "keys": ["event_time"], "prefix": "fred_vol_term", "how": "inner"}]}},
            {"id": "split_lst", "operation": "data_op", "label": "Train / Live Holdout Split",
             "request": {"op": "train_test_split", "params": {"test_size": 0.27, "shuffle": False}}},
            {"id": "lgbm_vol", "operation": "ml", "label": "Fit QQQ 21d Volatility Model (LightGBM)",
             "request": {"op": "train", "params": {"algorithm": "lightgbm_regressor", "n_estimators": 60, "max_depth": 3,
                         "features": ["lrv1", "lrv5", "lrv21", "lpk5", "fred_vol_term.lvxn", "fred_vol_term.vts", "fred_vol_term.vxn_vix"],
                         "target": "fwd_lrv21"}}},
            {"id": "pred_lvol", "operation": "ml", "label": "Predict Log 21d Volatility", "request": {"op": "predict", "params": {}}},
            {"id": "pred_vol_ann", "operation": "logic", "label": "Annualized Vol = exp(pred)", "request": {"op": "math_transform", "params": {"function": "exp"}}},
            {"id": "trend_series", "operation": "logic", "label": "Extract QQQ EMA(50/200) Spread", "request": {"op": "series_extract", "params": {"column": "ema50_200_spread", "timestamp_column": "event_time"}}},
            {"id": "var_bull_vol", "operation": "data_value", "label": "Bullish Vol Cap (20%)", "request": {"data_type": "number", "literal": 0.20, "file_path": ""}},
            {"id": "var_bear_vol", "operation": "data_value", "label": "Bearish Vol Floor (28%)", "request": {"data_type": "number", "literal": 0.28, "file_path": ""}},
            {"id": "vol_calm", "operation": "logic", "label": "Predicted Vol <= 20%", "request": {"op": "compare", "params": {"operator": "lte", "scalar": 0.20}}},
            {"id": "trend_up", "operation": "logic", "label": "EMA(50) > EMA(200)", "request": {"op": "compare", "params": {"operator": "gt", "scalar": 0.0}}},
            {"id": "bull_and", "operation": "logic", "label": "Bullish: Calm Vol AND Uptrend", "request": {"op": "and", "params": {}}},
            {"id": "vol_stress", "operation": "logic", "label": "Bearish: Predicted Vol >= 28%", "request": {"op": "compare", "params": {"operator": "gte", "scalar": 0.28}}},
            {"id": "metric_alert", "operation": "listener_action", "label": "Metric Notification (QQQ 21d Vol)",
             "request": {"action": "metric_notify", "params": {"product": "QQQ", "metric_name": "21d Predicted Volatility", "operator": "gte", "threshold": 0.28, "units": "", "decimals": 3, "severity": "warning", "send_notification": True}}},
            {"id": "signal_alert", "operation": "listener_action", "label": "Signal Notification (QQQ Bullish/Bearish/Hold)",
             "request": {"action": "signal_notify", "params": {"product": "QQQ", "focus": "21d Volatility + EMA(50/200) Cash Regime", "direction": "lower_is_bullish", "bullish_threshold": 0.20, "bearish_threshold": 0.28, "units": "", "decimals": 3, "notify_on_hold": False, "send_notification": True}}},
        ]
        ledges = [
            {"from": {"node": "qqq_har_ta", "port": "dataset_id"}, "to": {"node": "join_vol", "port": "dataset_id"}},
            {"from": {"node": "fred_vol_term", "port": "dataset_id"}, "to": {"node": "join_vol", "port": "operations.0.dataset_id"}},
            {"from": {"node": "join_vol", "port": "dataset"}, "to": {"node": "split_lst", "port": "table"}},
            {"from": {"node": "split_lst", "port": "train"}, "to": {"node": "lgbm_vol", "port": "table"}},
            {"from": {"node": "lgbm_vol", "port": "model"}, "to": {"node": "pred_lvol", "port": "model"}},
            {"from": {"node": "split_lst", "port": "test"}, "to": {"node": "pred_lvol", "port": "table"}},
            {"from": {"node": "pred_lvol", "port": "series"}, "to": {"node": "pred_vol_ann", "port": "a"}},
            {"from": {"node": "qqq_har_ta", "port": "dataset"}, "to": {"node": "trend_series", "port": "table"}},
            {"from": {"node": "pred_vol_ann", "port": "series"}, "to": {"node": "vol_calm", "port": "a"}},
            {"from": {"node": "var_bull_vol", "port": "value"}, "to": {"node": "vol_calm", "port": "params.scalar"}},
            {"from": {"node": "trend_series", "port": "series"}, "to": {"node": "trend_up", "port": "a"}},
            {"from": {"node": "vol_calm", "port": "boolean"}, "to": {"node": "bull_and", "port": "a"}},
            {"from": {"node": "trend_up", "port": "boolean"}, "to": {"node": "bull_and", "port": "b"}},
            {"from": {"node": "pred_vol_ann", "port": "series"}, "to": {"node": "vol_stress", "port": "a"}},
            {"from": {"node": "var_bear_vol", "port": "value"}, "to": {"node": "vol_stress", "port": "params.scalar"}},
            {"from": {"node": "pred_vol_ann", "port": "series"}, "to": {"node": "metric_alert", "port": "value"}},
            {"from": {"node": "var_bear_vol", "port": "value"}, "to": {"node": "metric_alert", "port": "params.threshold"}},
            {"from": {"node": "pred_vol_ann", "port": "series"}, "to": {"node": "signal_alert", "port": "value"}},
            {"from": {"node": "bull_and", "port": "boolean"}, "to": {"node": "signal_alert", "port": "bullish_condition"}},
            {"from": {"node": "vol_stress", "port": "boolean"}, "to": {"node": "signal_alert", "port": "bearish_condition"}},
        ]
        lpos = {
            "qqq_har_ta": {"x": 0, "y": 100}, "fred_vol_term": {"x": 0, "y": 300},
            "join_vol": {"x": 310, "y": 140}, "split_lst": {"x": 620, "y": 140},
            "lgbm_vol": {"x": 930, "y": 60}, "pred_lvol": {"x": 1240, "y": 140},
            "pred_vol_ann": {"x": 1540, "y": 140}, "trend_series": {"x": 310, "y": 420},
            "var_bull_vol": {"x": 1540, "y": 320}, "var_bear_vol": {"x": 1540, "y": 480},
            "vol_calm": {"x": 1840, "y": 120}, "trend_up": {"x": 1840, "y": 280},
            "bull_and": {"x": 2140, "y": 160}, "vol_stress": {"x": 1840, "y": 440},
            "metric_alert": {"x": 2140, "y": 440}, "signal_alert": {"x": 2450, "y": 240},
        }
        additional.append({"key": "cash_account_listener", "graph": {
            "schema": "quantlab2.research-graph.v1",
            "name": "QQQ Cash Account · Signal & Metric Listener",
            "hypothesis": "Deployable Listener workflow emitting 'QQQ is Bullish / Bearish / Hold' Signal Notifications and 'QQQ · 21d Predicted Volatility' Metric Notifications for unlevered Questrade/IBKR cash accounts.",
            "project_id": None,
            "nodes": lnodes,
            "edges": ledges,
            "layout": {"nodes": lpos, "viewport": {"x": 20, "y": 20, "zoom": 0.55}},
        }})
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
    additional.append({"key": "v2_cpp_analysis", "graph": _v2_analysis_recipe(identifier, study)})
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
    if study.get("ohlcv_sample", {}).get("snapshot"):
        ohlcv_ds = service.store.save_dataset(study["ohlcv_sample"]["snapshot"], study["ohlcv_sample"]["name"])
        identities[study["ohlcv_sample"]["key"]] = ohlcv_ds["id"]
        datasets.append(ohlcv_ds)
    if study.get("quarterly_panel", {}).get("snapshot"):
        q_ds = service.store.save_dataset(study["quarterly_panel"]["snapshot"], study["quarterly_panel"]["name"])
        identities[study["quarterly_panel"]["key"]] = q_ds["id"]
        datasets.append(q_ds)
    if study.get("monthly_panel", {}).get("snapshot"):
        m_ds = service.store.save_dataset(study["monthly_panel"]["snapshot"], study["monthly_panel"]["name"])
        identities[study["monthly_panel"]["key"]] = m_ds["id"]
        datasets.append(m_ds)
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
