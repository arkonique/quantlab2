"""Tests for node-based Signal Listeners, C++20 polarity rules, cooldowns, graphs & API."""
import os
from pathlib import Path
import tempfile
import threading
import unittest

from quantlab import listeners, research_graphs as graphs
from quantlab.server import api_token, make_server
from quantlab.service import Service


class SignalListenersTests(unittest.TestCase):
    def setUp(self):
        os.environ["QUANTLAB_DISABLE_TOASTS"] = "1"
        tmp = tempfile.TemporaryDirectory(prefix="ql-listeners-")
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.service = Service(self.home)

    def _save_news_dataset(self, headlines: list[str], name: str = "News fixture") -> str:
        records = [{"title": h, "event_time": f"2025-05-0{i+1}T12:00:00Z"} for i, h in enumerate(headlines)]
        meta = self.service.store.save_dataset({
            "source_id": "test_news",
            "simulated": True,
            "records": records,
            "raw": {"records": records},
        }, name)
        return meta["id"]

    def test_positive_negative_and_insufficient_evidence_polarity_signals(self):
        pos_id = self._save_news_dataset([
            "Markets rally on strong growth and rate cut optimism",
            "Earnings beat forecasts with robust profit expansion",
            "Inflation cooling sparks rebound and record high",
            "Upgrade lifts bullish recovery outlook",
        ], "Bullish news")
        pos_res = self.service.evaluate_signal_node({
            "dataset_id": pos_id,
            "mode": "text_polarity",
            "positive_threshold": 0.25,
            "negative_threshold": -0.25,
            "min_evidence": 3,
        })
        self.assertTrue(pos_res["triggered"])
        self.assertEqual(pos_res["signal"], "positive")
        self.assertGreaterEqual(pos_res["evidence_count"], 3)
        self.assertGreater(pos_res["value"], 0.5)

        neg_id = self._save_news_dataset([
            "Markets plunge amid severe recession crisis and crash fears",
            "Company misses earnings with deep loss and layoffs warning",
            "Default risk rises as downturn and selloff deepen",
            "Hawkish rate hike triggers stagflation slump",
        ], "Bearish news")
        neg_res = self.service.evaluate_signal_node({
            "dataset_id": neg_id,
            "mode": "text_polarity",
            "positive_threshold": 0.25,
            "negative_threshold": -0.25,
            "min_evidence": 3,
        })
        self.assertTrue(neg_res["triggered"])
        self.assertEqual(neg_res["signal"], "negative")
        self.assertLess(neg_res["value"], -0.5)

        # Insufficient evidence must NOT fire a signal
        sparse_id = self._save_news_dataset([
            "Markets crash on severe default warning",
            "Routine administrative notice without directional words",
        ], "Sparse news")
        sparse_res = self.service.evaluate_signal_node({
            "dataset_id": sparse_id,
            "mode": "text_polarity",
            "positive_threshold": 0.25,
            "negative_threshold": -0.25,
            "min_evidence": 4,
        })
        self.assertFalse(sparse_res["triggered"])
        self.assertEqual(sparse_res["signal"], "neutral")

    def test_node_based_graph_runs_signal_listener_end_to_end(self):
        did = self._save_news_dataset([
            "Strong rally and robust growth lift stocks",
            "Record high expansion and profit beat",
            "Bullish rebound follows dovish rate cut",
        ], "Graph news")
        graph = {
            "schema": graphs.SCHEMA,
            "name": "News Polarity Node Listener",
            "hypothesis": "Detect strong positive news polarity evidence",
            "project_id": None,
            "nodes": [
                {"id": "news_data", "operation": "dataset", "request": {"dataset_id": did}},
                {"id": "polarity_alert", "operation": "signal_listener", "request": {
                    "dataset_id": None,
                    "mode": "text_polarity",
                    "positive_threshold": 0.25,
                    "negative_threshold": -0.25,
                    "min_evidence": 3,
                    "notify_windows": False,
                }},
            ],
            "edges": [
                {"from": {"node": "news_data", "port": "dataset"}, "to": {"node": "polarity_alert", "port": "dataset_id"}},
            ],
            "layout": {"nodes": {"news_data": {"x": 80, "y": 100}, "polarity_alert": {"x": 420, "y": 100}}, "viewport": {"x": 0, "y": 0, "zoom": 1}},
        }
        saved = self.service.research_graphs(graph)
        run_receipt = self.service.graph_run({"graph_id": saved["receipt"]["graph_id"]})
        self.assertEqual(run_receipt["status"], "completed")
        wf = self.service.workflow(run_receipt["workflow_id"])
        step = wf["steps"][-1]
        self.assertEqual(step["operation"], "signal_listener")
        self.assertTrue(step["output"]["triggered"])
        self.assertEqual(step["output"]["signal"], "positive")

    def test_listener_persistence_cooldown_and_tick(self):
        did = self._save_news_dataset([
            "Severe slump, crash and recession warning hit markets",
            "Plunge accelerates on default crisis and layoffs",
            "Bearish downturn and selloff deepen",
        ], "Negative news")
        created = self.service.save_listener({
            "name": "Macro Bearish Polarity Watch",
            "dataset_id": did,
            "poll_interval_seconds": 60,
            "cooldown_seconds": 3600,
            "notify_windows": True,
            "rule": {
                "mode": "text_polarity",
                "positive_threshold": 0.25,
                "negative_threshold": -0.25,
                "min_evidence": 3,
            },
        })
        # First tick triggers
        tick1 = self.service.tick_listeners(notify=True, force=True)
        self.assertEqual(tick1["checked"], 1)
        self.assertEqual(tick1["triggered"], 1)
        self.assertEqual(tick1["alerts"][0]["signal"], "negative")

        # Second immediate tick is suppressed by 3600s cooldown
        eval2 = self.service.evaluate_listener(created["id"], notify=True, force=False)
        self.assertTrue(eval2["event"]["triggered"])
        self.assertTrue(eval2["event"]["in_cooldown"])

        ov = self.service.listeners_overview()
        self.assertEqual(len(ov["listeners"]), 1)
        self.assertGreaterEqual(len(ov["events"]), 2)
        self.assertIn("daemon", ov)
        self.assertIn("template", ov)

        deleted = self.service.delete_listener(created["id"])
        self.assertTrue(deleted["deleted"])
        self.assertEqual(len(self.service.listeners_overview()["listeners"]), 0)

    def test_authenticated_http_listener_endpoints(self):
        import urllib.request
        import json
        server, _ = make_server(0, self.home)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            token = api_token(self.service.store)
            base = f"http://127.0.0.1:{server.server_port}"
            req = urllib.request.Request(base + "/api/listeners", headers={"Authorization": "Bearer " + token})
            with urllib.request.urlopen(req, timeout=10) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            self.assertIn("listeners", data)
            self.assertIn("daemon", data)
            self.assertIn("template", data)
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    unittest.main()
