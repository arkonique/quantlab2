"""Comprehensive v2.9.0 test suite covering C++20 libraries, strict typed ports,
technical indicators, statistics, ML, computer vision, NLP, logic/control flow,
and node-based signal listeners."""
from __future__ import annotations

from pathlib import Path
import math
import tempfile
import unittest

from PIL import Image, ImageDraw

from quantlab import (
    __version__,
    data_ops,
    indicators,
    logic_nodes,
    ml_nodes,
    native,
    node_types,
    research_graphs,
    stats_nodes,
    vision_nlp_nodes,
)
from quantlab.service import Service


class V2CppWorkbenchTests(unittest.TestCase):
    def test_cpp_engine_version_and_libraries(self):
        info = native.run("version")
        self.assertEqual(info["version"], __version__)
        for lib in ("Eigen", "Boost.Math", "TA-Lib", "OpenCV", "LightGBM", "ONNX"):
            self.assertIn(lib, info["engine"])

    def test_strict_port_type_compatibility(self):
        self.assertTrue(node_types.types_compatible("dataset", "table"))
        self.assertTrue(node_types.types_compatible("ohlcv", "series"))
        self.assertTrue(node_types.types_compatible("integer", "number"))
        self.assertTrue(node_types.types_compatible("boolean", "signal"))
        # Strict rejections
        self.assertFalse(node_types.types_compatible("table", "plot"))
        self.assertFalse(node_types.types_compatible("plot_id", "table"))
        self.assertFalse(node_types.types_compatible("plot_id", "series"))
        self.assertFalse(node_types.types_compatible("table", "series"))
        self.assertFalse(node_types.types_compatible("table", "model"))
        self.assertFalse(node_types.types_compatible("model", "series"))

    def test_talib_and_eigen_technical_indicators(self):
        prices = [100.0 + i * 0.5 + (2.5 if i % 4 == 0 else -0.8) for i in range(60)]
        series = {"kind": "series", "name": "close", "values": prices, "timestamps": list(range(60))}
        ohlcv = {
            "kind": "ohlcv",
            "open": [p - 0.5 for p in prices],
            "high": [p + 1.5 for p in prices],
            "low": [p - 1.5 for p in prices],
            "close": prices,
            "volume": [1000.0 + i * 20.0 for i in range(60)],
            "timestamps": list(range(60)),
        }
        ema = indicators.compute_indicator("ema", series, {"period": 9})
        self.assertIn("TA-Lib", ema["engine"])
        self.assertEqual(len(ema["values"]), 60)
        self.assertIsNotNone(ema["values"][-1])

        rsi = indicators.compute_indicator("rsi", series, {"period": 14})
        self.assertTrue(0.0 <= rsi["values"][-1] <= 100.0)

        bb = indicators.compute_indicator("bollinger_bands", series, {"period": 20})
        self.assertGreater(len(bb["outputs"]), 1)

        macd = indicators.compute_indicator("macd", series, {"fast": 12, "slow": 26, "signal": 9, "output_key": "histogram"})
        self.assertEqual(macd["values"], macd["outputs"]["histogram"])
        self.assertNotIn("output_key", macd["params"])
        self.assertTrue(any(left != right for left, right in zip(macd["values"], macd["outputs"]["macd"]) if left is not None and right is not None))
        upper = indicators.compute_indicator("donchian_channels", ohlcv, {"period": 20, "output_key": "upper"})
        self.assertEqual(upper["values"], upper["outputs"]["upper"])

        atr = indicators.compute_indicator("atr", ohlcv, {"period": 14})
        self.assertGreater(atr["values"][-1], 0.0)

        hma = indicators.compute_indicator("hma", series, {"period": 16})
        self.assertIsNotNone(hma["values"][-1])

        # Series-only input cannot feed OHLCV-only indicator
        with self.assertRaises(ValueError):
            indicators.compute_indicator("atr", series, {"period": 14})

        # Raw table cannot bypass into indicator
        with self.assertRaises(ValueError):
            indicators.compute_indicator("ema", {"kind": "table", "rows": [{"close": 100.0}]})

    def test_eigen_logic_and_control_flow(self):
        a = {"kind": "series", "name": "fast", "values": [1.0, 2.0, 4.0, 3.0, 1.0]}
        b = {"kind": "series", "name": "slow", "values": [2.0, 2.5, 3.0, 3.5, 2.0]}
        up = logic_nodes.run_logic_node("crosses_above", {"a": a, "b": b})
        self.assertEqual(up["count"], 1)
        self.assertEqual(up["indices"], [2])
        self.assertIn("Eigen", up["engine"])

        down = logic_nodes.run_logic_node("crosses_below", {"a": a, "b": b})
        self.assertEqual(down["count"], 1)
        self.assertEqual(down["indices"], [3])

        branched = logic_nodes.run_logic_node("if_else", {"condition": True, "if_true": 42, "if_false": 0})
        self.assertEqual(branched["output"], 42)

        loop = logic_nodes.run_logic_node("while_loop", {}, {"initial": 0, "step": 2, "limit": 10})
        self.assertEqual(loop["values"], [0.0, 2.0, 4.0, 6.0, 8.0])

    def test_eigen_boost_statistics(self):
        x = [10.0 + i * 0.4 + (0.2 if i % 2 else -0.2) for i in range(40)]
        y = [20.0 + i * 0.4 for i in range(40)]
        desc = stats_nodes.run_stats_node("descriptive", {"x": x})
        self.assertIn("Boost.Math", desc["engine"])
        self.assertEqual(desc["count"], 40)

        tt = stats_nodes.run_stats_node("hypothesis_test", {"x": x, "y": y}, {"test": "ttest_2sample"})
        self.assertTrue(tt["reject_null"])
        self.assertLess(tt["pvalue"], 0.001)

        ols = stats_nodes.run_stats_node("ols", {"X": [[i, i % 5] for i in range(30)], "y": [1.5 + 2.0 * i for i in range(30)]})
        self.assertGreater(ols["r_squared"], 0.999)

        fc = stats_nodes.run_stats_node("arima", {"x": x}, {"p": 2, "d": 1, "horizon": 5})
        self.assertEqual(fc["q"], 0)
        self.assertEqual(fc["estimator"], "conditional least squares")
        self.assertEqual(fc["forecast"]["kind"], "series")
        self.assertEqual(len(fc["forecast"]["values"]), 5)
        self.assertTrue(all(math.isfinite(value) for value in fc["forecast"]["values"]))
        self.assertNotIn(None, fc["fitted"]["values"])

        geometric = [8, 4, 2, 1, 0.5, 0.25, 0.125, 0.0625]
        ar = stats_nodes.run_stats_node("arima", {"x": geometric}, {"p": 1, "d": 0, "q": 0, "horizon": 1, "intercept": False})
        self.assertAlmostEqual(ar["ar_coefficients"][0], 0.5, places=12)
        self.assertAlmostEqual(ar["forecast"]["values"][0], 0.03125, places=12)

        seasonal = [10, 11, 12, 13, 14, 11, 12, 13, 14, 15, 12, 13, 14, 15, 16]
        sarima = stats_nodes.run_stats_node("sarima", {"x": seasonal}, {
            "p": 0, "d": 0, "q": 0, "P": 0, "D": 1, "Q": 0, "seasonal_period": 5, "horizon": 5, "intercept": True})
        self.assertEqual(sarima["model"], "SARIMA(0,0,0)(0,1,0)[5]")
        for actual, expected in zip(sarima["forecast"]["values"], [13, 14, 15, 16, 17]):
            self.assertAlmostEqual(actual, expected, places=8)

        moving = [float(i) + (0.1 if i % 2 else -0.1) for i in range(36)]
        arma = stats_nodes.run_stats_node("arima", {"x": moving}, {"p": 1, "d": 1, "q": 1, "horizon": 3, "intercept": True})
        self.assertEqual(arma["model"], "ARIMA(1,1,1)")
        self.assertEqual(len(arma["forecast"]["values"]), 3)
        self.assertTrue(all(math.isfinite(value) for value in arma["forecast"]["values"]))

    def test_cpp_ml_lightgbm_opencv_eigen(self):
        rows = [{"x1": float(i), "x2": float((i % 7) * 2), "y": 5.0 + 2.0 * i - 0.5 * (i % 7)} for i in range(60)]
        tbl = {"kind": "table", "rows": rows}
        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            lgb = ml_nodes.run_ml_node("train", {"table": tbl}, {"algorithm": "lightgbm_regressor", "target": "y", "n_estimators": 30}, model_dir=tdp)
            self.assertIn("LightGBM", lgb["engine"])
            self.assertGreater(lgb["metrics"]["r2"], 0.95)
            pred = ml_nodes.run_ml_node("predict", {"model": lgb, "table": tbl})
            self.assertEqual(len(pred["values"]), 60)

            rf = ml_nodes.run_ml_node("train", {"table": tbl}, {"algorithm": "random_forest_regressor", "target": "y", "n_estimators": 40}, model_dir=tdp)
            self.assertIn("OpenCV", rf["engine"])
            self.assertGreater(rf["metrics"]["r2"], 0.9)

            pca = ml_nodes.run_ml_node("pca", {"table": tbl}, {"n_components": 2})
            self.assertIn("Eigen", pca["engine"])
            self.assertEqual(len(pca["explained_variance_ratio"]), 2)

            km = ml_nodes.run_ml_node("kmeans", {"table": tbl}, {"n_clusters": 3})
            self.assertEqual(sum(km["cluster_sizes"]), 60)

    def test_cpp_opencv_vision_and_eigen_nlp(self):
        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            img_path = tdp / "test_scene.png"
            im = Image.new("RGB", (320, 240), (12, 16, 28))
            draw = ImageDraw.Draw(im)
            draw.rectangle([30, 40, 120, 140], fill=(230, 245, 255), outline=(0, 255, 180), width=3)
            draw.rectangle([180, 80, 280, 190], fill=(255, 190, 90), outline=(255, 255, 255), width=3)
            im.save(img_path)

            det = vision_nlp_nodes.run_vision_node("auto_label", {"image": str(img_path)}, {"backend": "salient_regions"}, export_dir=tdp)
            self.assertIn("OpenCV", det["engine"])
            self.assertGreaterEqual(det["detection_count"], 2)
            self.assertEqual(len(det["yolo_annotations"]), det["detection_count"])

        docs = [
            "Yield curves steepen as inflation expectations rise across bond maturities.",
            "Central bank interest rates drive fixed income volatility higher.",
            "Computer vision object detection improves bounding box segmentation accuracy.",
            "Neural network image classifiers accelerate automated dataset labeling.",
        ]
        tm = vision_nlp_nodes.run_nlp_node("topic_model", {"documents": docs}, {"n_topics": 2})
        self.assertIn("Eigen", tm["engine"])
        self.assertEqual(len(tm["topics"]), 2)

    def test_data_ops_and_node_based_listener(self):
        rows = [{"date": f"2025-01-{i+1:02d}", "close": 90.0 + i * 2.0, "grp": "A" if i % 2 == 0 else "B"} for i in range(25)]
        scaled = data_ops.run_data_op("scale", {"table": {"kind": "table", "rows": rows}}, {"method": "zscore", "columns": ["close"]})
        self.assertEqual(scaled["row_count"], 25)
        self.assertIn("Eigen", scaled["engine"])
        grouped = data_ops.run_data_op("group_scale", {"table": {"kind": "table", "rows": [
            {"day": "d", "x": 1.0}, {"day": "d", "x": 3.0}, {"day": "e", "x": 10.0}, {"day": "e", "x": 12.0}]}},
            {"group_column": "day", "columns": "x", "suffix": "_z"})
        self.assertAlmostEqual(grouped["rows"][0]["x_z"], -1 / (2 ** 0.5))
        self.assertAlmostEqual(grouped["rows"][2]["x_z"], -1 / (2 ** 0.5))
        self.assertEqual(grouped["rows"][0]["x"], 1.0)
        demeaned = data_ops.run_data_op("group_demean", {"table": {"kind": "table", "rows": [
            {"day": "d", "x": 1.0}, {"day": "d", "x": 3.0}, {"day": "e", "x": 10.0}]}},
            {"column": "x", "group_column": "day", "output": "x_dm"})
        self.assertAlmostEqual(demeaned["rows"][0]["x_dm"], -1.0)
        self.assertAlmostEqual(demeaned["rows"][1]["x_dm"], 1.0)
        self.assertAlmostEqual(demeaned["rows"][2]["x_dm"], 0.0)
        lagged = data_ops.run_data_op("lagged_zscore", {"table": {"kind": "table", "rows": [
            {"t": i, "x": float(i)} for i in range(1, 8)]}},
            {"column": "x", "time_column": "t", "window": 3, "lag": 1, "output": "z"})
        self.assertIsNone(lagged["rows"][0]["z"])
        self.assertAlmostEqual(lagged["rows"][3]["z"], 2.0)
        logged = data_ops.run_data_op("log_return", {"table": {"kind": "table", "rows": [
            {"symbol": "A", "session_date": "2020-01-02", "close": 100.0},
            {"symbol": "B", "session_date": "2020-01-03", "close": 50.0},
            {"symbol": "A", "session_date": "2020-01-03", "close": math.e * 100.0},
            {"symbol": "B", "session_date": "2020-01-02", "close": 50.0}]}},
            {"column": "close", "group_column": "symbol", "time_column": "session_date", "periods": 1, "output": "r"})
        by_symbol = {row["symbol"]: row["r"] for row in logged["rows"] if row["session_date"] == "2020-01-03"}
        self.assertAlmostEqual(by_symbol["A"], 1.0)
        self.assertAlmostEqual(by_symbol["B"], 0.0)
        coded = data_ops.run_data_op("threshold_code", {"table": {"rows": [
            {"rsi": 20.0}, {"rsi": 50.0}, {"rsi": 80.0}, {"rsi": None}]}},
            {"column": "rsi", "rule": "bands", "low": 30, "high": 70, "output": "code"})
        self.assertEqual([row["code"] for row in coded["rows"]], [1.0, 0.0, -1.0, None])
        above = data_ops.run_data_op("threshold_code", {"table": {"rows": [
            {"fast": 2.0, "slow": 1.0}, {"fast": 1.0, "slow": 2.0}, {"fast": None, "slow": 1.0}]}},
            {"column": "fast", "rule": "above", "other_column": "slow", "output": "code"})
        self.assertEqual([row["code"] for row in above["rows"]], [1.0, -1.0, None])
        stacked = data_ops.run_data_op("stack", {"table": {"rows": [{"a": 1}]}, "table_b": {"rows": [{"a": 2}]}}, {})
        self.assertEqual([row["a"] for row in stacked["rows"]], [1, 2])
        calendar = data_ops.run_data_op("calendar_sum", {"table": {"rows": [
            {"event_time": "2020-01-01T00:00:00Z", "hits": 1.0},
            {"event_time": "2020-01-03T00:00:00Z", "hits": 4.0}]}},
            {"value_column": "hits", "time_column": "event_time", "window_days": 3, "output": "s"})
        self.assertAlmostEqual(calendar["rows"][0]["s"], 1.0)
        self.assertAlmostEqual(calendar["rows"][1]["s"], 5.0)
        ratio = data_ops.run_data_op("train_test_split", {"table": {"rows": [{"x": i} for i in range(10)]}},
            {"test_ratio": 0.3, "shuffle": False})
        self.assertEqual(ratio["test_count"], 3)
        divided = data_ops.run_data_op("column_math", {"table": {"rows": [{"close": 8.0, "upper": 2.0}]}},
            {"operator": "div", "column_a": "close", "column_b": "upper", "output": "ratio"})
        self.assertAlmostEqual(divided["rows"][0]["ratio"], 4.0)
        sampled = data_ops.run_data_op("sample_dates", {"table": {"rows": [
            {"session_date": f"2020-01-{day:02d}", "symbol": "A"} for day in range(1, 11)]}},
            {"time_column": "session_date", "step": 2, "offset": 2, "horizon": 1})
        self.assertEqual([row["session_date"] for row in sampled["rows"]], ["2020-01-03", "2020-01-05", "2020-01-07", "2020-01-09"])
        panel = data_ops.run_data_op("group_indicator", {"table": {"rows": [
            {"symbol": "A", "session_date": f"2020-01-{i+1:02d}", "close": 100.0 + i} for i in range(40)]}},
            {"indicator": "rsi", "period": 14, "group_column": "symbol", "time_column": "session_date",
             "value_column": "close", "output": "rsi14"})
        self.assertEqual(panel["row_count"], 40)
        self.assertIsNotNone(panel["rows"][-1]["rsi14"])
        self.assertIn("C++", panel["engine"])

        with tempfile.TemporaryDirectory() as td:
            svc = Service(Path(td))
            ds = svc.store.save_dataset({"source_id": "local_test", "raw": {"demo": True}, "records": rows}, "Demo")
            graph = {
                "schema": "quantlab2.research-graph.v1",
                "name": "Node Listener Verification",
                "nodes": [
                    {"id": "src", "operation": "dataset", "request": {"dataset_id": ds["id"]}},
                    {"id": "ext", "operation": "logic", "request": {"op": "series_extract", "params": {"column": "close"}}},
                    {"id": "trig", "operation": "listener_action", "request": {"action": "threshold_trigger", "params": {"operator": "gt", "threshold": 120.0}}},
                    {"id": "act", "operation": "listener_action", "request": {"action": "notify", "params": {"title": "QuantLab2 Alert", "message": "Triggered", "send_notification": False}}},
                ],
                "edges": [
                    {"from": {"node": "src", "port": "dataset"}, "to": {"node": "ext", "port": "table"}},
                    {"from": {"node": "ext", "port": "series"}, "to": {"node": "trig", "port": "value"}},
                    {"from": {"node": "trig", "port": "triggered"}, "to": {"node": "act", "port": "condition"}},
                ],
            }
            saved_g = svc.research_graphs(graph)
            lst = svc.save_listener({
                "name": "Node Graph Listener",
                "graph_id": saved_g["receipt"]["graph_id"],
                "poll_interval_seconds": 60,
                "cooldown_seconds": 300,
                "notify_windows": False,
                "rule": {"mode": "node_graph"},
            })
            res = svc.evaluate_listener(lst["id"], notify=False, force=True)
            self.assertTrue(res["event"]["triggered"])
            self.assertEqual(res["event"]["signal"], "triggered")

            # Verify strict graph rejection of plot -> table
            bad = {
                "schema": "quantlab2.research-graph.v1",
                "name": "Bad Wire",
                "nodes": [
                    {"id": "p1", "operation": "plot", "request": {"spec": {"schema": "quantlab2.plot.v1", "dataset_id": ds["id"], "records_hash": ds["records_hash"], "collection": "records", "collection_path": [], "type": "table", "mappings": {}, "options": {}}}},
                    {"id": "ext", "operation": "logic", "request": {"op": "series_extract", "params": {"column": "close"}}},
                ],
                "edges": [{"from": {"node": "p1", "port": "plot_id"}, "to": {"node": "ext", "port": "table"}}],
            }
            with self.assertRaises(ValueError):
                research_graphs.validate_graph(bad)

            # Verify Plot node save_to_disk option (both line chart & table visualization)
            p_no_save = svc.plots({"name": "Display Only Line", "spec": {
                "schema": "quantlab2.plot.v1", "dataset_id": ds["id"], "records_hash": ds["records_hash"],
                "collection": "records", "collection_path": [], "type": "line",
                "mappings": {"x": ["date"], "y": ["close"]}, "options": {"save_to_disk": False}}})
            self.assertNotIn("exported_files", p_no_save)
            p_saved = svc.plots({"name": "Saved Table Viz", "spec": {
                "schema": "quantlab2.plot.v1", "dataset_id": ds["id"], "records_hash": ds["records_hash"],
                "collection": "records", "collection_path": [], "type": "table",
                "mappings": {}, "options": {"save_to_disk": True, "export_filename": "my_table_viz"}}})
            self.assertEqual(len(p_saved.get("exported_files", [])), 3)
            for fpath in p_saved["exported_files"]:
                self.assertTrue(Path(fpath).is_file())
            self.assertTrue(any(f.endswith(".svg") for f in p_saved["exported_files"]))
            self.assertTrue(any(f.endswith(".csv") for f in p_saved["exported_files"]))
            self.assertTrue(any(f.endswith(".json") for f in p_saved["exported_files"]))

            # Verify Typed Data Nodes (matching dynamic ports), ComfyUI slider-param wiring, and Interactive Display Nodes
            dv_graph = {
                "schema": "quantlab2.research-graph.v1",
                "name": "Typed Data, Slider Port & Display Verification",
                "nodes": [
                    {"id": "src", "operation": "dataset", "request": {"dataset_id": ds["id"]}},
                    {"id": "ext", "operation": "logic", "request": {"op": "series_extract", "params": {"column": "close", "timestamp_column": "date"}}},
                    {"id": "p_var", "operation": "data_value", "request": {"data_type": "integer", "literal": 5, "file_path": ""}},
                    {"id": "p_pass", "operation": "data_value", "request": {"data_type": "integer", "literal": 99, "file_path": ""}},
                    {"id": "ema_n", "operation": "indicator", "request": {"indicator": "ema", "params": {"period": 20}}},
                    {"id": "disp_s", "operation": "display", "request": {"view_mode": "chart", "chart_type": "line", "title": "Live EMA", "options": {"show_trendline": True}}},
                    {"id": "tbl_var", "operation": "data_value", "request": {"data_type": "table", "inline_text": "sym,px\nAAPL,210.5\nMSFT,420.0", "file_path": ""}},
                    {"id": "disp_t", "operation": "display", "request": {"view_mode": "table", "title": "CSV Table Display", "options": {"save_to_disk": True, "export_filename": "disp_csv"}}},
                ],
                "edges": [
                    {"from": {"node": "src", "port": "dataset"}, "to": {"node": "ext", "port": "table"}},
                    {"from": {"node": "p_var", "port": "value"}, "to": {"node": "p_pass", "port": "value"}},
                    {"from": {"node": "ext", "port": "series"}, "to": {"node": "ema_n", "port": "series"}},
                    {"from": {"node": "p_pass", "port": "value"}, "to": {"node": "ema_n", "port": "params.period"}},
                    {"from": {"node": "ema_n", "port": "series"}, "to": {"node": "disp_s", "port": "input"}},
                    {"from": {"node": "tbl_var", "port": "value"}, "to": {"node": "disp_t", "port": "input"}},
                ],
            }
            saved_dv = svc.research_graphs(dv_graph)
            dv_run = svc.graph_run({
                "graph_id": saved_dv["receipt"]["graph_id"],
                "revision": saved_dv["receipt"]["revision"],
                "expected_receipt_hash": saved_dv["receipt"]["receipt_hash"],
            })
            self.assertEqual(dv_run["status"], "completed")
            pass_out = svc.workflow_step_output(dv_run["workflow_id"], "p_pass")["payload"]
            self.assertEqual(pass_out["value"], 5)
            self.assertEqual(pass_out["source"], "wire")
            disp_s_out = svc.workflow_step_output(dv_run["workflow_id"], "disp_s")["payload"]
            self.assertEqual(disp_s_out["kind"], "display")
            self.assertEqual(disp_s_out["mode"], "chart")
            self.assertEqual(disp_s_out["row_count"], 25)
            disp_t_out = svc.workflow_step_output(dv_run["workflow_id"], "disp_t")["payload"]
            self.assertEqual(disp_t_out["mode"], "table")
            self.assertEqual(disp_t_out["row_count"], 2)
            self.assertEqual(len(disp_t_out.get("exported_files", [])), 3)

    def test_metric_and_signal_listeners_and_zero_powershell(self):
        import os
        from unittest.mock import patch
        from quantlab import listener_nodes, listeners

        with patch.dict(os.environ, {"QUANTLAB_DISABLE_TOASTS": "1"}):
            # 1. Metric Notification (Value Threshold)
            m_hit = listener_nodes.run_listener_action(None, {
                "action": "metric_notify",
                "inputs": {"value": 0.312},
                "params": {"product": "QQQ", "metric_name": "21d Predicted Volatility", "operator": "gte", "threshold": 0.28, "decimals": 3, "send_notification": False},
            })
            self.assertTrue(m_hit["triggered"])
            self.assertEqual(m_hit["listener_type"], "metric")
            self.assertIn("QQQ", m_hit["notification_title"])
            self.assertIn("21d Predicted Volatility", m_hit["notification_title"])

            m_miss = listener_nodes.run_listener_action(None, {
                "action": "metric_notify",
                "inputs": {"value": 0.165},
                "params": {"product": "QQQ", "metric_name": "21d Predicted Volatility", "operator": "gte", "threshold": 0.28, "send_notification": False},
            })
            self.assertFalse(m_miss["triggered"])

            # 2. Signal Notification: higher_is_bullish (returns / composite score)
            s_bull = listener_nodes.run_listener_action(None, {
                "action": "signal_notify",
                "inputs": {"value": 1.25},
                "params": {"product": "AAPL", "focus": "Composite Return Score", "direction": "higher_is_bullish", "bullish_threshold": 0.75, "bearish_threshold": -0.75, "send_notification": False},
            })
            self.assertEqual(s_bull["classification"], "bullish")
            self.assertEqual(s_bull["notification_title"], "AAPL is Bullish")
            self.assertTrue(s_bull["triggered"])

            s_bear = listener_nodes.run_listener_action(None, {
                "action": "signal_notify",
                "inputs": {"value": -1.10},
                "params": {"product": "AAPL", "focus": "Composite Return Score", "direction": "higher_is_bullish", "bullish_threshold": 0.75, "bearish_threshold": -0.75, "send_notification": False},
            })
            self.assertEqual(s_bear["classification"], "bearish")
            self.assertEqual(s_bear["notification_title"], "AAPL is Bearish")
            self.assertTrue(s_bear["triggered"])

            s_hold_quiet = listener_nodes.run_listener_action(None, {
                "action": "signal_notify",
                "inputs": {"value": 0.10},
                "params": {"product": "AAPL", "direction": "higher_is_bullish", "bullish_threshold": 0.75, "bearish_threshold": -0.75, "notify_on_hold": False, "send_notification": False},
            })
            self.assertEqual(s_hold_quiet["classification"], "hold")
            self.assertEqual(s_hold_quiet["notification_title"], "AAPL is Hold")
            self.assertFalse(s_hold_quiet["triggered"])

            s_hold_alert = listener_nodes.run_listener_action(None, {
                "action": "signal_notify",
                "inputs": {"value": 0.10},
                "params": {"product": "AAPL", "direction": "higher_is_bullish", "bullish_threshold": 0.75, "bearish_threshold": -0.75, "notify_on_hold": True, "send_notification": False},
            })
            self.assertTrue(s_hold_alert["triggered"])

            # 3. Signal Notification: lower_is_bullish + explicit boolean condition override
            s_vol_bull = listener_nodes.run_listener_action(None, {
                "action": "signal_notify",
                "inputs": {"value": 0.155},
                "params": {"product": "QQQ", "direction": "lower_is_bullish", "bullish_threshold": 0.20, "bearish_threshold": 0.28, "send_notification": False},
            })
            self.assertEqual(s_vol_bull["classification"], "bullish")
            self.assertEqual(s_vol_bull["notification_title"], "QQQ is Bullish")

            s_bool_bear = listener_nodes.run_listener_action(None, {
                "action": "signal_notify",
                "inputs": {"value": 0.24, "bullish_condition": False, "bearish_condition": True},
                "params": {"product": "QQQ", "direction": "lower_is_bullish", "bullish_threshold": 0.20, "bearish_threshold": 0.28, "send_notification": False},
            })
            self.assertEqual(s_bool_bear["classification"], "bearish")
            self.assertEqual(s_bool_bear["notification_title"], "QQQ is Bearish")

            # 4. Verify notify_on_state_change suppresses duplicate alerts on unchanged signal
            with tempfile.TemporaryDirectory() as td:
                svc = Service(Path(td))
                rows = [{"date": f"2025-01-{i+1:02d}", "vol": 0.15} for i in range(5)]
                ds = svc.store.save_dataset({"source_id": "local_test", "raw": {"demo": True}, "records": rows}, "Calm Vol")
                g = {
                    "schema": "quantlab2.research-graph.v1",
                    "name": "QQQ Signal Notify Test",
                    "nodes": [
                        {"id": "src", "operation": "dataset", "request": {"dataset_id": ds["id"]}},
                        {"id": "ext", "operation": "logic", "request": {"op": "series_extract", "params": {"column": "vol"}}},
                        {"id": "sig", "operation": "listener_action", "request": {"action": "signal_notify", "params": {
                            "product": "QQQ", "direction": "lower_is_bullish", "bullish_threshold": 0.20, "bearish_threshold": 0.28, "send_notification": True}}},
                    ],
                    "edges": [
                        {"from": {"node": "src", "port": "dataset"}, "to": {"node": "ext", "port": "table"}},
                        {"from": {"node": "ext", "port": "series"}, "to": {"node": "sig", "port": "value"}},
                    ],
                }
                saved = svc.research_graphs(g)
                lst = svc.save_listener({
                    "name": "QQQ State Change Listener",
                    "graph_id": saved["receipt"]["graph_id"],
                    "listener_type": "signal",
                    "product": "QQQ",
                    "notify_on_state_change": True,
                    "poll_interval_seconds": 60,
                    "cooldown_seconds": 0,
                    "notify_windows": True,
                    "rule": {"mode": "node_graph"},
                })
                with patch.object(listeners, "send_windows_notification", return_value={"sent": True, "method": "native_cpp_winrt_toast", "source": "QuantLab2"}) as mock_toast:
                    ev1 = svc.evaluate_listener(lst["id"], notify=True, force=False)
                    self.assertTrue(ev1["event"]["triggered"])
                    self.assertTrue(ev1["event"]["notified"])
                    self.assertEqual(ev1["event"]["notification_title"], "QQQ is Bullish")
                    self.assertEqual(mock_toast.call_count, 1)
                    # Second evaluation with identical state must suppress duplicate toast
                    ev2 = svc.evaluate_listener(lst["id"], notify=True, force=False)
                    self.assertTrue(ev2["event"]["triggered"])
                    self.assertFalse(ev2["event"]["notified"])
                    self.assertTrue(ev2["event"]["in_cooldown"])
                    self.assertEqual(mock_toast.call_count, 1)

        # 5. Confirm zero PowerShell toast invocations remain in quantlab/listeners.py
        src_text = Path(listeners.__file__).read_text(encoding="utf-8")
        self.assertNotIn("powershell.exe", src_text.lower())
        self.assertNotIn("toastnotificationmanager", src_text.lower())


if __name__ == "__main__":
    unittest.main()
