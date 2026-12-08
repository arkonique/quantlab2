import copy
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from quantlab import native, research_data as data
from quantlab.store import Store, digest


def clock(day):
    return (datetime(2025, 1, 1, tzinfo=timezone.utc) + timedelta(days=day)).isoformat().replace("+00:00", "Z")


def build_multisource_fixture(store):
    """SIMULATED observations with independently specified arithmetic, not live evidence."""
    sources={}
    for source in ("prices", "news", "earnings", "raster"):
        rows=[]
        for index in range(12):
            news=float(index % 3);raster=.05*index+.03*(index % 2);earnings=float((index//2) % 3)
            row={"event_time":clock(index),"available_at":clock(index),"known_from":clock(100),"retrieved_at":clock(100)}
            if source=="prices":row.update(symbol="EXAMPLE",close=100+index,target=1+2*news+3*raster-.5*earnings,label_end=clock(index+1))
            elif source=="raster":row.update(symbol=None,entity_id=None,mean=raster,unit="1",band="B08")
            else:row.update(entity_id="EXAMPLE",feature="mentions" if source=="news" else "revenue",value=news if source=="news" else earnings)
            rows.append(row)
        sources[source]=store.save_dataset({"source_id":"simulated_"+source,"simulated":True,"records":rows,"raw":{"SIMULATED":True,"records":rows}})
    news=data.prepare(store,{"dataset_id":sources["news"]["id"],"operations":[{"op":"rename","mapping":{"entity_id":"symbol"}}]})
    earnings=data.prepare(store,{"dataset_id":sources["earnings"]["id"],"operations":[{"op":"rename","mapping":{"entity_id":"symbol"}}]})
    satellite=data.prepare(store,{"dataset_id":sources["raster"]["id"],"operations":[
        {"op":"select","fields":["mean","unit","band"]},{"op":"rename","mapping":{"mean":"value"}},
        {"op":"set_fields","fields":{"symbol":"EXAMPLE","feature":"ndvi_mean","unit":"1"},
         "assertion":{"known_from":clock(-1),"available_at":clock(-1),"evidence":"SIMULATED known entity/feature labels for deterministic arithmetic only"}}]})
    operations=[]
    for namespace, right in [("news_features",news),("satellite_features",satellite),("earnings_features",earnings)]:
        operations.extend([{"op":"asof_join","dataset_id":right["dataset"]["id"],"entity_key":"symbol"},
                           {"op":"rename","mapping":{"features":namespace}}])
    joined=data.prepare(store,{"dataset_id":sources["prices"]["id"],"name":"SIMULATED news + satellite + earnings","operations":operations})
    selection={"dataset_id":joined["dataset"]["id"],
        "feature_fields":[["news_features","mentions","value"],["satellite_features","ndvi_mean","value"],["earnings_features","revenue","value"]],
        "feature_available_fields":[["news_features","mentions","available_at"],["satellite_features","ndvi_mean","available_at"],["earnings_features","revenue","available_at"]],
        "target_field":"target","label_end_field":"label_end","as_of":clock(30)}
    return {"sources":sources,"normalized":{"news":news,"satellite":satellite,"earnings":earnings},"joined":joined,"selection":selection,
            "expected_coefficients":[1,2,3,-.5]}


class ResearchDataTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="quantlab-research-data-")
        self.addCleanup(self.temporary.cleanup)
        self.store = Store(Path(self.temporary.name))
        self.rows = [{"symbol": "EXAMPLE", "event_time": clock(i), "available_at": clock(i),
                      "retrieved_at": clock(100), "known_from": clock(100), "close": value,
                      "volume": 1000, "target_weight": 1 if i == 0 else None,
                      "feature": float(i), "target": 2.0*i+1, "label_end": clock(i+2),
                      "nested": {"value": i, "other": "source"}}
                     for i, value in enumerate([100, 110, 121, 100, 105, 110, 115, 120])]
        self.parent = self.save(self.rows)

    def save(self, rows, source="fixture"):
        return self.store.save_dataset({"source_id": source, "records": rows, "raw": {"unmodified_source": rows}, "warnings": ["Fixture source"],
                                        "provenance": {"license": "test-only", "units": "explicit fixture"}})

    def prepare(self, operations, parent=None):
        return data.prepare(self.store, {"dataset_id": (parent or self.parent)["id"], "name": "Prepared fixture", "operations": operations})

    def selection(self, parent=None, **extra):
        return {"dataset_id": (parent or self.parent)["id"], "feature_fields": [["feature"]], "target_field": ["target"],
                "decision_time_field": "event_time", "feature_available_field": "available_at", "target_available_field": "available_at", "label_end_field": "label_end", **extra}

    def test_select_rename_filter_preserve_source_clocks_and_reproduce_without_provider(self):
        operations = [{"op": "select", "fields": [["symbol"], ["nested", "value"], ["close"]]},
                      {"op": "rename", "mapping": {"close": "price"}},
                      {"op": "filter", "field": ["nested", "value"], "operator": "gte", "value": 3}]
        with patch("quantlab.connectors._request", side_effect=AssertionError("No provider fetch")):
            prepared = self.prepare(operations)
            replay = data.reproduce(Store(self.store.home), prepared["dataset"]["id"])
        self.assertEqual([r["price"] for r in prepared["records"]], [100, 105, 110, 115, 120])
        self.assertEqual(prepared["records"][0]["nested"], {"value": 3})
        self.assertEqual(prepared["records"][0]["available_at"], clock(3))
        self.assertEqual(self.store.dataset(self.parent["id"])["records"], self.rows)
        self.assertTrue(replay["matches"])
        self.assertEqual(replay["actual_records_hash"], prepared["dataset"]["records_hash"])
        self.assertEqual(prepared["preparation"]["parent_datasets"][0]["raw_hash"], self.parent["raw_hash"])
        self.assertEqual(prepared["preparation"]["code_hashes"], data._CODE_HASHES)

    def test_backward_returns_and_lagged_rolling_match_independent_math(self):
        prepared = self.prepare([{"op": "returns", "field": "close", "output": "ret", "group_by": ["symbol"]},
                                 {"op": "rolling", "field": "close", "output": "average", "window": 2, "lag": 1, "group_by": ["symbol"]}])
        rows = prepared["records"]
        self.assertIsNone(rows[0]["ret"])
        self.assertIsNone(rows[1]["average"])
        self.assertAlmostEqual(rows[2]["ret"], 121/110-1)
        self.assertEqual(rows[2]["average"], 105)
        self.assertEqual(rows[2]["average_available_at"], clock(1))
        self.assertTrue(data.reproduce(self.store, prepared["dataset"]["id"])["matches"])

    def test_simulated_parent_flag_survives_preparation_and_reopen(self):
        parent = self.store.save_dataset({"source_id": "simulated_fixture", "simulated": True, "raw": self.rows, "records": self.rows})
        prepared = self.prepare([{"op": "select", "fields": ["close"]}], parent)
        self.assertTrue(prepared["dataset"]["simulated"])
        self.assertTrue(data.get(self.store, prepared["dataset"]["id"])["dataset"]["simulated"])

    def test_forward_returns_are_explicit_labels_with_future_maturity(self):
        prepared = self.prepare([{"op": "returns", "field": ["close"], "output": "outcome", "direction": "forward", "periods": 2, "group_by": ["symbol"]}])
        first = prepared["records"][0]
        self.assertAlmostEqual(first["outcome"], .21)
        self.assertEqual(first["outcome_label_end"], clock(2))
        self.assertEqual(first["outcome_available_at"], clock(2))
        self.assertEqual(first["available_at"], clock(0))
        self.assertIsNone(prepared["records"][-1]["outcome"])
        self.assertIsNone(prepared["records"][-1]["outcome_label_end"])

    def test_missing_values_and_unknown_publication_never_become_zero_or_receipt(self):
        rows = copy.deepcopy(self.rows); rows[1]["close"] = None; rows[2]["available_at"] = None
        parent = self.save(rows)
        prepared = self.prepare([{"op": "rolling", "field": "close", "output": "lagged", "window": 2, "lag": 1},
                                 {"op": "aggregate", "group_by": ["symbol"], "metrics": {"total": {"field": "close", "method": "sum"}, "observed": {"field": "close", "method": "count"}}}], parent)
        row = prepared["records"][0]
        self.assertIsNone(row["total"]); self.assertEqual(row["observed"], 7)
        self.assertIsNone(row["available_at"]); self.assertIsNone(row["total_available_at"])
        self.assertEqual(prepared["preparation"]["quality"]["missing_available_at"], 1)

    def test_asof_join_excludes_future_unknown_and_late_revisions_and_keeps_parents(self):
        features = [{"symbol": "EXAMPLE", "feature": "count", "value": 10, "event_time": clock(0), "available_at": clock(1)},
                    {"symbol": "EXAMPLE", "feature": "count", "value": 99, "event_time": clock(0), "available_at": clock(4)},
                    {"symbol": "EXAMPLE", "feature": "future", "value": 20, "event_time": clock(7), "available_at": clock(0)},
                    {"symbol": "EXAMPLE", "feature": "unknown", "value": 30, "event_time": clock(0), "available_at": None}]
        right = self.save(features)
        prepared = self.prepare([{"op": "asof_join", "dataset_id": right["id"], "entity_key": "symbol"}])
        self.assertEqual(prepared["records"][0]["features"], {})
        self.assertEqual(prepared["records"][2]["features"]["count"]["value"], 10)
        self.assertEqual(prepared["records"][4]["features"]["count"]["value"], 99)
        self.assertNotIn("future", prepared["records"][6]["features"])
        self.assertNotIn("unknown", prepared["records"][-1]["features"])
        self.assertEqual(len(prepared["preparation"]["parent_datasets"]), 2)
        self.assertTrue(data.reproduce(self.store, prepared["dataset"]["id"])["matches"])

    def test_nested_feature_clock_and_derived_clock_renaming_stay_explicit(self):
        rows = copy.deepcopy(self.rows)
        for row in rows: row["features"] = {"cars": {"value": row["feature"], "available_at": clock(1)}}
        parent = self.save(rows)
        prepared = self.prepare([{"op": "rolling", "field": ["features", "cars", "value"], "output": "count", "window": 1, "lag": 0}], parent)
        self.assertEqual(prepared["records"][3]["count_available_at"], clock(1))
        with self.assertRaisesRegex(ValueError, "companion"):
            self.prepare([{"op": "rename", "mapping": {"count": "cars"}}], prepared["dataset"])
        renamed = self.prepare([{"op": "rename", "mapping": {"count": "cars", "count_available_at": "cars_available_at"}}], prepared["dataset"])
        self.assertEqual(renamed["records"][3]["cars_available_at"], clock(1))

    @unittest.skipUnless(native.available(), "Build existing C++ engine first")
    def test_no_code_news_satellite_earnings_join_rename_chain_binds_actual_native_fit(self):
        fixture=build_multisource_fixture(self.store)
        joined=fixture["joined"]
        first=joined["records"][0]
        self.assertEqual(set(first)&{"news_features","satellite_features","earnings_features"},{"news_features","satellite_features","earnings_features"})
        self.assertEqual(first["satellite_features"]["ndvi_mean"]["value"],0)
        params,binding=data.bind(self.store,"factor_model",{"hac_lags":1},fixture["selection"])
        result=native.run("factor_model",params)
        for actual,expected in zip(result["coefficients"],fixture["expected_coefficients"]):self.assertAlmostEqual(actual,expected,places=8)
        self.assertEqual(binding["output_count"],12)
        self.assertTrue(joined["dataset"]["simulated"])
        with patch("quantlab.connectors._request",side_effect=AssertionError("No source calls")):
            self.assertTrue(data.reproduce(self.store,joined["dataset"]["id"])["matches"])
        self.assertEqual(len(joined["preparation"]["parent_datasets"]),4)

    def test_add_only_label_assertions_preserve_source_clocks_and_delay_right_side_join(self):
        rows=[{"symbol":None,"mean":.3,"event_time":clock(0),"available_at":clock(0),"known_from":clock(0),"retrieved_at":clock(1)}]
        parent=self.save(rows)
        asserted=self.prepare([{"op":"rename","mapping":{"mean":"value"}},
            {"op":"set_fields","fields":{"symbol":"EXAMPLE","feature":"ndvi","unit":"1"},
             "assertion":{"known_from":clock(4),"available_at":clock(2),"evidence":"SIMULATED facility label reviewed later"}}],parent)
        row=asserted["records"][0]
        for field in ("event_time","available_at","known_from","retrieved_at"):self.assertEqual(row[field],rows[0][field])
        self.assertEqual(row[data.ASSERTION_CLOCK],clock(4))
        joined=self.prepare([{"op":"asof_join","dataset_id":asserted["dataset"]["id"]}])
        self.assertNotIn("ndvi",joined["records"][3]["features"])
        feature=joined["records"][4]["features"]["ndvi"]
        self.assertEqual(feature["available_at"],clock(4))
        self.assertEqual(feature["_research_source_available_at"],clock(0))
        self.assertTrue(data.reproduce(self.store,asserted["dataset"]["id"])["matches"])
        self.assertEqual(self.store.dataset(parent["id"])["records"],rows)

    def test_unknown_label_or_source_publication_stays_unusable_for_join(self):
        for source_time,asserted_time in [(clock(0),None),(None,clock(0))]:
            parent=self.save([{"value":2,"event_time":clock(0),"available_at":source_time}])
            labeled=self.prepare([{"op":"set_fields","fields":{"symbol":"EXAMPLE","feature":"signal"},
                "assertion":{"known_from":clock(0),"available_at":asserted_time,"evidence":"Explicit unknown clock"}}],parent)
            joined=self.prepare([{"op":"asof_join","dataset_id":labeled["dataset"]["id"]}])
            self.assertTrue(all(row["features"]=={} for row in joined["records"]))

    def test_join_respects_a_prepared_values_own_later_or_unknown_clock(self):
        right=self.save([{"symbol":"EXAMPLE","feature":"derived","value":5,"value_available_at":clock(4),"event_time":clock(0),"available_at":clock(0)},
                         {"symbol":"EXAMPLE","feature":"unknown_derived","value":9,"value_available_at":None,"event_time":clock(0),"available_at":clock(0)}])
        joined=self.prepare([{"op":"asof_join","dataset_id":right["id"]}])
        self.assertEqual(joined["records"][3]["features"],{})
        self.assertEqual(joined["records"][4]["features"]["derived"]["value"],5)
        self.assertEqual(joined["records"][4]["features"]["derived"]["available_at"],clock(4))
        self.assertTrue(all("unknown_derived" not in row["features"] for row in joined["records"]))

    def test_label_knowledge_cannot_be_erased_by_select_rename_rolling_or_aggregation(self):
        assertion={"known_from":clock(5),"available_at":clock(1),"evidence":"SIMULATED label was only known later"}
        labeled=self.prepare([{"op":"set_fields","fields":{"unit":"explicit fixture"},"assertion":assertion},
            {"op":"select","fields":["symbol","feature","target","label_end"]},
            {"op":"rename","mapping":{"feature":"renamed"}},
            {"op":"rolling","field":"renamed","output":"lagged","window":1,"lag":0}])
        self.assertEqual(labeled["records"][0][data.ASSERTION_CLOCK],clock(5))
        self.assertEqual(labeled["records"][0]["lagged_available_at"],clock(5))
        params,_=data.bind(self.store,"nested_research",{},self.selection(labeled["dataset"],feature_fields=["renamed"]))
        self.assertEqual(params["feature_available_indices"][:5],[5]*5)
        with self.assertRaisesRegex(ValueError,"mature"):
            data.bind(self.store,"factor",{},self.selection(labeled["dataset"],feature_fields=["renamed"],as_of=clock(4)))
        grouped=self.prepare([{"op":"aggregate","group_by":["symbol"],"metrics":{"value":{"field":"renamed","method":"mean"}}}],labeled["dataset"])
        self.assertEqual(grouped["records"][0][data.ASSERTION_CLOCK],clock(5))
        self.assertEqual(grouped["records"][0]["value_available_at"],clock(7))

    def test_label_assignment_rejects_values_source_clocks_conflicts_and_missing_evidence_without_saving(self):
        valid={"op":"set_fields","fields":{"unit":"1"},"assertion":{"known_from":clock(0),"available_at":clock(0),"evidence":"Explicit user label"}}
        cases=[]
        for field in ("value","available_at","known_from",data.ASSERTION_CLOCK):
            cases.append({**valid,"fields":{field:"1"}})
        cases.extend([{**valid,"fields":{"symbol":"OTHER"}},{**valid,"fields":{"unit":1}},
            {**valid,"assertion":{**valid["assertion"],"evidence":""}},
            {**valid,"assertion":{**valid["assertion"],"known_from":"2025-01-01"}},
            {**valid,"assertion":{"known_from":clock(0),"evidence":"Missing explicit availability"}}])
        initial=len(self.store.datasets())
        for operation in cases:
            with self.subTest(operation=operation),self.assertRaises(ValueError):self.prepare([operation])
        self.assertEqual(len(self.store.datasets()),initial)
        unknown=self.prepare([{**valid,"assertion":{**valid["assertion"],"available_at":None}}])
        again=self.prepare([valid],unknown["dataset"])
        self.assertTrue(all(row[data.ASSERTION_CLOCK] is None for row in again["records"]))
        with self.assertRaises(ValueError):self.prepare([{"op":"rename","mapping":{data.ASSERTION_CLOCK:"removed"}}],again["dataset"])

    def test_invalid_steps_collisions_duplicate_revisions_and_empty_results_do_not_save(self):
        invalid = [[{"op": "eval", "expression": "1"}], [{"op": "rename", "mapping": {"available_at": "publication"}}],
                   [{"op": "rename", "mapping": {"close": "symbol"}}], [{"op": "filter", "field": "close", "operator": "bad", "value": 0}],
                   [{"op": "rolling", "field": "close", "output": "close", "window": 2}],
                   [{"op": "aggregate", "metrics": {"x": {"field": "close", "method": "sum"}, "x_available_at": {"field": "close", "method": "sum"}}}],
                   [{"op": "filter", "field": "close", "operator": "gt", "value": 1e10}]]
        initial = len(self.store.datasets())
        for operations in invalid:
            with self.subTest(operations=operations), self.assertRaises(ValueError): self.prepare(operations)
        self.assertEqual(len(self.store.datasets()), initial)
        duplicate = self.save(self.rows + [self.rows[0]])
        with self.assertRaisesRegex(ValueError, "revision"):
            self.prepare([{"op": "returns", "field": "close", "output": "ret"}], duplicate)
        zero = self.save([{**self.rows[0], "close": 0}, self.rows[1]])
        with self.assertRaisesRegex(ValueError, "zero"):
            self.prepare([{"op": "returns", "field": "close", "output": "ret"}], zero)

    def test_preparation_parent_and_receipt_tampering_and_code_drift_are_detected(self):
        prepared = self.prepare([{"op": "select", "fields": ["close"]}])
        with patch.dict(data._CODE_HASHES, {"research_data.py": "0"*64}):
            with self.assertRaisesRegex(RuntimeError, "version changed"): data.reproduce(self.store, prepared["dataset"]["id"])
        with self.store.connect() as db:
            row = db.execute("SELECT metadata FROM datasets WHERE id=?", (self.parent["id"],)).fetchone()
            metadata = json.loads(row[0]); metadata["provenance"]["license"] = "changed"
            db.execute("UPDATE datasets SET metadata=? WHERE id=?", (json.dumps(metadata), self.parent["id"]))
        with self.assertRaisesRegex(RuntimeError, "parent identity"): data.get(self.store, prepared["dataset"]["id"])
        with self.assertRaises(ValueError): data.get(self.store, self.parent["id"])

    def test_unknown_feature_or_target_publication_never_gets_current_row_indices(self):
        rows = copy.deepcopy(self.rows); rows[1]["available_at"] = None; rows[2]["available_at"] = clock(5)
        parent = self.save(rows)
        params, binding = data.bind(self.store, "nested_research", {"outer_train_size": 8}, self.selection(parent))
        self.assertEqual(params["feature_available_indices"][1], len(rows))
        self.assertEqual(params["label_end"][1], len(rows))
        self.assertEqual(params["feature_available_indices"][2], 5)
        self.assertEqual(params["label_end"][2], 5)
        self.assertTrue(data.verify_binding(self.store, binding, params))
        with self.assertRaises(RuntimeError): data.verify_binding(self.store, binding, {**params, "gap": 2})

    def test_strict_mapping_missing_fields_naive_clocks_and_array_mixing_reject(self):
        for selection, params in [(self.selection(feature_fields=["missing"]), {}), (self.selection(label_end_field="missing"), {}),
                                  (self.selection(decision_time_field="symbol"), {}), (self.selection(), {"features": [[1]]})]:
            with self.subTest(selection=selection), self.assertRaises(ValueError): data.bind(self.store, "nested_research", params, selection)
        with self.assertRaisesRegex(ValueError, "as_of"):
            data.bind(self.store, "factor", {}, self.selection())
        with self.assertRaises(ValueError): data.bind(self.store, "pricing", {}, self.selection())

    def test_select_and_declared_clock_cannot_erase_forward_feature_dependencies(self):
        prepared = self.prepare([{"op": "returns", "field": "close", "output": "future", "direction": "forward"},
                                 {"op": "filter", "field": "future", "operator": "not_null"},
                                 {"op": "select", "fields": ["symbol", "feature", "target", "label_end", "future"]}])
        self.assertEqual(prepared["records"][0]["future_available_at"], clock(1))
        self.assertEqual(prepared["records"][0]["future_label_end"], clock(1))
        params, _ = data.bind(self.store, "nested_research", {}, self.selection(prepared["dataset"], feature_fields=["future"]))
        self.assertEqual(params["feature_available_indices"], list(range(1, 8)))
        with self.assertRaisesRegex(ValueError, "companion"):
            self.prepare([{"op": "rename", "mapping": {"future_available_at": "hidden"}}], prepared["dataset"])
        nested = copy.deepcopy(self.rows)
        for row in nested: row["features"] = {"late": {"value": 1, "available_at": clock(7), "event_time": clock(0)}}
        source = self.save(nested)
        selected = self.prepare([{"op": "select", "fields": [["features", "late", "value"], "target", "label_end"]}], source)
        self.assertEqual(selected["records"][0]["features"]["late"]["available_at"], clock(7))
        params, _ = data.bind(self.store, "nested_research", {}, self.selection(selected["dataset"], feature_fields=[["features", "late", "value"]]))
        self.assertEqual(params["feature_available_indices"][0], 7)

    def test_future_economic_event_cannot_be_made_known_by_an_early_publication_claim(self):
        rows = copy.deepcopy(self.rows)
        for row in rows: row["available_at"] = clock(0)
        parent = self.save(rows)
        prepared = self.prepare([{"op": "returns", "field": "close", "output": "future", "direction": "forward"},
                                 {"op": "filter", "field": "future", "operator": "not_null"}], parent)
        params, _ = data.bind(self.store, "nested_research", {}, self.selection(prepared["dataset"], feature_fields=["future"]))
        self.assertEqual(params["feature_available_indices"], list(range(1, 8)))
        smoothed = self.prepare([{"op": "rolling", "field": "future", "output": "future_mean", "window": 1, "lag": 0}], prepared["dataset"])
        self.assertEqual(smoothed["records"][0]["future_mean_available_at"], clock(1))

    def test_multigeneration_lineage_detects_grandparent_and_records_blob_tamper(self):
        first = self.prepare([{"op": "select", "fields": ["close"]}])
        second = self.prepare([{"op": "rolling", "field": "close", "output": "average", "window": 2}], first["dataset"])
        with self.store.connect() as db:
            metadata = json.loads(db.execute("SELECT metadata FROM datasets WHERE id=?", (self.parent["id"],)).fetchone()[0])
            metadata["warnings"].append("changed upstream")
            db.execute("UPDATE datasets SET metadata=? WHERE id=?", (json.dumps(metadata), self.parent["id"]))
        with self.assertRaisesRegex(RuntimeError, "parent identity"):
            data.get(self.store, second["dataset"]["id"])
        blob = self.store.home / "blobs" / (second["dataset"]["records_hash"] + ".json")
        blob.write_text("[]", encoding="utf-8")
        with self.assertRaisesRegex(RuntimeError, "Snapshot integrity"):
            data.get(self.store, second["dataset"]["id"])

    @unittest.skipUnless(native.available(), "Build existing C++ engine first")
    def test_native_factor_and_multifactor_use_real_saved_rows_and_mature_cutoff(self):
        selection = self.selection(as_of=clock(100))
        params, binding = data.bind(self.store, "factor", {}, selection)
        result = native.run("factor", params)
        self.assertAlmostEqual(result["beta"], 2)
        self.assertAlmostEqual(result["alpha"], 1)
        self.assertEqual(binding["output_count"], len(self.rows))
        params, _ = data.bind(self.store, "factor_model", {"hac_lags": 1}, selection)
        model = native.run("factor_model", params)
        self.assertAlmostEqual(model["coefficients"][1], 2)
        cutoff_params, cutoff = data.bind(self.store, "factor", {}, self.selection(as_of=clock(4)))
        self.assertEqual(cutoff_params["x"], [0, 1, 2])
        self.assertEqual(cutoff["excluded_count"], 5)

    @unittest.skipUnless(native.available(), "Build existing C++ engine first")
    def test_native_nested_protocol_has_causal_folds_and_holdout_changes_do_not_select_model(self):
        rows = [{**self.rows[0], "event_time": clock(i), "available_at": clock(i), "label_end": clock(i+2), "feature": float(i), "target": 2.0*i+1} for i in range(55)]
        parent = self.save(rows)
        prepared = self.prepare([{"op": "select", "fields": ["symbol", "feature", "target", "label_end"]}], parent)
        controls = {"outer_train_size": 30, "outer_test_size": 5, "inner_splits": 3, "ridge_alphas": [.001, .1, 10]}
        params, binding = data.bind(self.store, "nested_research", controls, self.selection(prepared["dataset"]))
        result = native.run("nested_research", params)
        for fold in result["folds"]:
            for index in fold["outer_train_indices"]:
                self.assertLess(params["label_end"][int(index)], fold["test_start"])
        changed = copy.deepcopy(rows)
        for i in range(30, 55): changed[i].update(feature=10000+i, target=-10000*i)
        other = self.save(changed)
        alternative, _ = data.bind(self.store, "nested_research", controls, self.selection(other))
        first, second = result["folds"][0], native.run("nested_research", alternative)["folds"][0]
        for field in ("selected_alpha", "fitted_transform", "candidate_trials"):
            self.assertEqual(first[field], second[field])
        self.assertTrue(data.verify_binding(self.store, binding, params))
        cv, _ = data.bind(self.store, "purged_cv", {"n_splits": 3}, {"dataset_id": parent["id"], "label_end_field": "label_end"})
        splits = native.run("purged_cv", cv)
        for fold in splits["folds"]:
            for train in fold["train"]:
                for test in fold["test"]: self.assertLess(cv["label_end"][int(train)], cv["label_start"][int(test)])

    @unittest.skipUnless(native.available(), "Build existing C++ engine first")
    def test_native_execution_applies_signal_publication_and_real_volume_without_synthetic_fill(self):
        rows = copy.deepcopy(self.rows)
        rows[0]["signal_time"] = clock(2)
        for row in rows[1:]: row["signal_time"] = row["available_at"]
        parent = self.save(rows)
        selection = {"dataset_id": parent["id"], "symbols": ["EXAMPLE"], "signal_available_field": "signal_time"}
        params, binding = data.bind(self.store, "execution_backtest", {"initial_cash": 1000, "commission_bps": 0, "spread_bps": 0, "impact_coefficient": 0}, selection)
        result = native.run("execution_backtest", params)
        self.assertEqual(result["trades"][0]["index"], 3)
        self.assertEqual(params["availability_indices"][0], 2)
        self.assertEqual(params["volumes"][0], [1000])
        self.assertTrue(data.verify_binding(self.store, binding, params))
        rows[0]["signal_time"] = None
        unknown = self.save(rows)
        hidden, binding = data.bind(self.store, "execution_backtest", {}, {**selection, "dataset_id": unknown["id"]})
        self.assertEqual(native.run("execution_backtest", hidden)["trades"], [])
        self.assertEqual(binding["unavailable_signal_count"], 1)

    def test_execution_requires_complete_panel_and_explicit_not_zero_weights(self):
        rows = copy.deepcopy(self.rows)
        other = [{**row, "symbol": "OTHER"} for row in rows]
        parent = self.save(rows + other[:-1])
        with self.assertRaisesRegex(ValueError, "complete"):
            data.bind(self.store, "execution_backtest", {}, {"dataset_id": parent["id"], "symbols": ["EXAMPLE", "OTHER"]})
        other[-1]["target_weight"] = None; other[0]["target_weight"] = None
        parent = self.save(rows + other)
        with self.assertRaisesRegex(ValueError, "wholly null"):
            data.bind(self.store, "execution_backtest", {}, {"dataset_id": parent["id"], "symbols": ["EXAMPLE", "OTHER"]})


if __name__ == "__main__":
    unittest.main()
