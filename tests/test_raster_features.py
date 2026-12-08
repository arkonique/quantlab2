import ast
import base64
from copy import deepcopy
import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import threading
from urllib import error, request
from unittest import TestCase, skipUnless
from unittest.mock import patch

from quantlab import raster_features as raster
from quantlab import research_scripts
from quantlab.satellite_data import _tiff_info
from quantlab.store import Store, digest
from tests.test_satellite_data import tiff


XML = '<Product><PRODUCT_URI>fixture.SAFE</PRODUCT_URI><BOA_QUANTIFICATION_VALUE>10000</BOA_QUANTIFICATION_VALUE><BOA_ADD_OFFSET band_id="3">-1000</BOA_ADD_OFFSET><BOA_ADD_OFFSET band_id="7">-1000</BOA_ADD_OFFSET><Spectral_Information bandId="3" physicalBand="B4"/><Spectral_Information bandId="7" physicalBand="B8"/></Product>'


def source(band="B04", calibrated=True, *, availability=None, known="2024-02-01T00:00:00Z", scene="fixture-scene", bbox=(-80, 43, -79, 44)):
    payload = tiff(bits=64 if calibrated else 16, bbox=bbox)
    info = _tiff_info(payload)
    calibration = {"kind": "bottom_of_atmosphere_reflectance", "unit": "1", "quantification_value": 10000., "add_offset_dn": -1000.,
                   "scale": .0001, "offset": -.1, "band_id": "3" if band == "B04" else "7", "metadata_sha256": hashlib.sha256(XML.encode()).hexdigest()} if calibrated else None
    row = {"record_type": "satellite_spectral_aoi", "collection": "sentinel-2-l2a", "item_id": scene, "assets": [band],
           "mask_band": 2, "resampling": "nearest", "requested_bbox": list(bbox), **info, "calibration": calibration,
           "data_kind": "bottom_of_atmosphere_reflectance" if calibrated else "stored_numeric_band_values", "units": "1" if calibrated else "source storage units",
           "image_sha256": hashlib.sha256(payload).hexdigest(), "bytes": len(payload), "event_time": "2024-01-01T12:00:00Z",
           "available_at": availability, "known_from": known, "retrieved_at": known}
    raw = {**row, "image_base64": base64.b64encode(payload).decode(), "calibration_xml": XML if calibrated else None,
           "scene": {"id": scene, "collection": "sentinel-2-l2a", "properties": {"s2:product_uri": "fixture.SAFE", "datetime": row["event_time"]}}}
    return {"source_id": "planetary_computer", "records": [row], "raw": raw}


def output(controls, context):
    total = context["width"] * context["height"]
    row = {**context, **{key: .5 for key in raster.STATISTICS}, "std": 0., **{key: 0 for key in raster.EXCLUSION_FIELDS},
           "total_pixels": total, "valid_pixels": total, "ndvi_outside_unit_range_pixels": 0}
    return {"schema": raster.SCHEMA, "controls": controls, "records": [row], "parser_versions": {"numpy": "fixture", "rasterio": "fixture"},
            "quantile_method": "linear", "std_ddof": 0, "ndvi_clipped": False, "exclusion_priority": list(raster.EXCLUSION_FIELDS)}


class RasterFeatureTests(TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="raster-test-", dir=Path("build"))
        self.addCleanup(self.temporary.cleanup)
        self.store = Store(self.temporary.name)
        self.red = self.store.save_dataset(source(), "red")["id"]
        self.nir = self.store.save_dataset(source("B08", known="2024-02-02T00:00:00Z"), "nir")["id"]
        self.scl = self.store.save_dataset(source("SCL", False), "scl")["id"]

    def ndvi(self, **kwargs):
        return {"operation": "ndvi", "red_dataset_id": self.red, "nir_dataset_id": self.nir, **kwargs}

    def test_selection_binds_exact_scene_grid_calibration_masks_and_clock_union(self):
        controls, assets, context = raster._selection(self.store, self.ndvi(scl_dataset_id=self.scl))
        self.assertEqual(controls["exclude_scl_classes"], raster.DEFAULT_SCL_EXCLUSIONS)
        self.assertEqual(assets["red"]["runtime"]["band"], 1)
        self.assertEqual(assets["red"]["runtime"]["mask_band"], 2)
        self.assertIsNone(context["available_at"])
        self.assertEqual(context["known_from"], "2024-02-02T00:00:00+00:00")
        self.assertEqual(context["retrieved_at"], "2024-02-02T00:00:00+00:00")
        self.assertEqual(context["event_time"], "2024-01-01T12:00:00+00:00")
        self.assertEqual([p["role"] for p in context["parent_clocks"]], ["red", "nir", "scl"])
        self.assertIsNone(context["entity_id"])
        self.assertIsNone(context["symbol"])

    def test_known_availability_is_max_only_when_every_required_parent_is_known(self):
        red = self.store.save_dataset(source(availability="2024-01-02T00:00:00Z"))["id"]
        nir = self.store.save_dataset(source("B08", availability="2024-01-03T01:00:00+01:00"))["id"]
        body = {"operation": "ndvi", "red_dataset_id": red, "nir_dataset_id": nir}
        self.assertEqual(raster._selection(self.store, body)[2]["available_at"], "2024-01-03T00:00:00+00:00")
        self.assertIsNone(raster._selection(self.store, {**body, "scl_dataset_id": self.scl})[2]["available_at"])

    def test_wrong_scene_grid_resampling_or_acquisition_is_rejected_before_running(self):
        cases = [source("B08", scene="another-scene"), source("B08", bbox=(-81, 43, -79, 44))]
        other = source("B08");other["raw"]["resampling"] = other["records"][0]["resampling"] = "bilinear";cases.append(other)
        other = source("B08");other["raw"]["event_time"] = other["records"][0]["event_time"] = "2024-01-02T00:00:00Z";cases.append(other)
        for receipt in cases:
            identifier = self.store.save_dataset(receipt)["id"]
            with self.subTest(identifier=identifier), patch.object(research_scripts, "run") as run, self.assertRaises((ValueError, RuntimeError)):
                raster.extract(self.store, self.ndvi(nir_dataset_id=identifier))
            run.assert_not_called()

    def test_dn_and_previews_are_not_physical_reflectance(self):
        dn = self.store.save_dataset(source("B08", False))["id"]
        with self.assertRaises(ValueError):
            raster._selection(self.store, self.ndvi(nir_dataset_id=dn))
        receipt = source();receipt["source_id"] = "nasa_earthdata"
        preview = self.store.save_dataset(receipt)["id"]
        with self.assertRaises(ValueError):
            raster._selection(self.store, self.ndvi(red_dataset_id=preview))
        context = raster._selection(self.store, {"operation": "band_summary", "dataset_id": dn, "band": "B08"})[2]
        self.assertEqual(context["unit"], "stored_DN")
        self.assertEqual(raster._selection(self.store, {"operation": "band_summary", "dataset_id": self.red, "band": "B04"})[2]["unit"], "1")

    def test_calibration_xml_and_bytes_cannot_be_changed_or_guessed(self):
        receipts = []
        for key, value in [("calibration_xml", XML.replace("10000", "20000")), ("image_sha256", "0" * 64), ("width", 17), ("mask_band", 1)]:
            receipt = source();receipt["raw"][key] = value;receipts.append(receipt)
        receipt = source();receipt["raw"]["calibration"]["offset"] = 0;receipt["records"][0]["calibration"]["offset"] = 0;receipts.append(receipt)
        for receipt in receipts:
            identifier = self.store.save_dataset(receipt)["id"]
            with self.subTest(identifier=identifier), self.assertRaises((ValueError, RuntimeError)):
                raster._selection(self.store, self.ndvi(red_dataset_id=identifier))

    def test_scl_is_categorical_nearest_and_explicit_codes_only(self):
        for classes in [[True], [-1], [12], [3, 3], "cloud", list(range(13))]:
            with self.subTest(classes=classes), self.assertRaises(ValueError):
                raster._selection(self.store, self.ndvi(scl_dataset_id=self.scl, exclude_scl_classes=classes))
        controls, _, _ = raster._selection(self.store, self.ndvi(scl_dataset_id=self.scl, exclude_scl_classes=[]))
        self.assertEqual(controls["exclude_scl_classes"], [])
        with self.assertRaises(ValueError):
            raster._selection(self.store, self.ndvi(exclude_scl_classes=[9]))
        with self.assertRaises(ValueError):
            raster._selection(self.store, {"operation": "band_summary", "dataset_id": self.scl, "band": "SCL"})

    def test_bad_controls_have_no_runtime_or_network_side_effects(self):
        for body in [{}, {"operation": []}, self.ndvi(code="print(1)"), self.ndvi(name=""), self.ndvi(red_dataset_id="../file"),
                     {"operation": "band_summary", "dataset_id": self.red, "band": "visual"}]:
            with self.subTest(body=body), patch.object(research_scripts, "run") as run, self.assertRaises((ValueError, RuntimeError)):
                raster.extract(self.store, body)
            run.assert_not_called()

    def test_invalid_source_clocks_do_not_become_retrieval_availability(self):
        receipt = source("B08");receipt["records"][0]["available_at"] = "2024-01-01"
        identifier = self.store.save_dataset(receipt)["id"]
        with self.assertRaises(ValueError):
            raster._selection(self.store, self.ndvi(nir_dataset_id=identifier))

    def test_output_requires_exact_pixel_partition_and_unchanged_context(self):
        controls, _, context = raster._selection(self.store, self.ndvi())
        valid = output(controls, context)
        raster._validate_output(valid, controls, context)
        bads = []
        for key, value in [("valid_pixels", 255), ("min", float("nan")), ("p50", 5), ("available_at", "2024-01-01T00:00:00Z"), ("ndvi_outside_unit_range_pixels", 257)]:
            bad = deepcopy(valid);bad["records"][0][key] = value;bads.append(bad)
        bad = deepcopy(valid);bad["ndvi_clipped"] = True;bads.append(bad)
        bad = deepcopy(valid);bad["exclusion_priority"].reverse();bads.append(bad)
        for bad in bads:
            with self.assertRaises(RuntimeError):
                raster._validate_output(bad, controls, context)
        zero = deepcopy(valid);zero["records"][0].update(valid_pixels=0, source_mask_excluded_pixels=256, **{key: None for key in raster.STATISTICS})
        raster._validate_output(zero, controls, context)

    def fake_runtime(self, controls, context):
        result = output(controls, context)
        payload = json.dumps(result, sort_keys=True, separators=(",", ":")).encode()
        item = {"id": "b" * 32, "name": "raster-features.json", "sha256": hashlib.sha256(payload).hexdigest()}
        script = {"id": "a" * 32, "status": "succeeded", "receipt_hash": "c" * 64, "artifacts": [item]}
        def run(store, body):
            script["source_blob_hash"] = store.blob(research_scripts._request(body))
            return script
        return run, script, item, payload

    def test_extraction_retains_fixed_code_parent_hashes_and_qualified_producer(self):
        body = self.ndvi();controls, assets, context = raster._selection(self.store, body)
        run, script, item, payload = self.fake_runtime(controls, context)
        with patch.object(research_scripts, "run", side_effect=run) as called, patch.object(research_scripts, "artifact", return_value=(item, payload)), patch.object(research_scripts, "load_receipt", return_value=script):
            result = raster.extract(self.store, {**body, "name": "Reviewed AOI features"})
            reopened = raster.get(self.store, result["dataset"]["id"])
        self.assertEqual(result, reopened)
        self.assertEqual(called.call_args.args[1]["code"], raster.RASTER_SCRIPT)
        self.assertEqual(called.call_args.args[1]["timeout_seconds"], 120)
        self.assertEqual(result["dataset"]["name"], "Reviewed AOI features")
        details = result["extraction"]
        self.assertEqual(details["parents"], [{"role": role, **value["identity"]} for role, value in assets.items()])
        self.assertEqual(details["receipt_hash"], digest({k: v for k, v in details.items() if k != "receipt_hash"}))
        self.assertEqual(result["dataset"]["provenance"]["producer_artifact_sha256"], item["sha256"])
        self.assertIsNone(result["records"][0]["available_at"])

    def test_failed_run_never_publishes_a_feature_dataset(self):
        before = len(self.store.datasets())
        with patch.object(research_scripts, "run", return_value={"id": "a" * 32, "status": "failed"}), self.assertRaises(RuntimeError):
            raster.extract(self.store, self.ndvi())
        self.assertEqual(len(self.store.datasets()), before)

    def test_reopen_checks_retained_output_and_producer_identity(self):
        controls, _, context = raster._selection(self.store, self.ndvi())
        run, script, item, payload = self.fake_runtime(controls, context)
        with patch.object(research_scripts, "run", side_effect=run), patch.object(research_scripts, "artifact", return_value=(item, payload)):
            result = raster.extract(self.store, self.ndvi())
        changed = {**script, "receipt_hash": "d" * 64}
        with patch.object(research_scripts, "load_receipt", return_value=changed), patch.object(research_scripts, "artifact", return_value=(item, payload)), self.assertRaises(RuntimeError):
            raster.get(self.store, result["dataset"]["id"])

    def test_reproduction_replays_verified_saved_script_without_fetching(self):
        saved = {"script_id": "a" * 32, "extraction": {"receipt_hash": "b" * 64}}
        with patch.object(raster, "get", return_value=saved), patch.object(research_scripts, "reproduce", return_value={"matches": True}) as replay:
            result = raster.reproduce(self.store, "c" * 32)
        replay.assert_called_once_with(self.store, "a" * 32)
        self.assertTrue(result["matches"])
        self.assertEqual(result["extraction_receipt_hash"], "b" * 64)

    def test_authenticated_http_local_sdk_and_reproduce_preserve_the_saved_chain(self):
        from quantlab.sdk import APIClient, LocalClient
        from quantlab.server import api_token, make_server

        controls, _, context = raster._selection(self.store, self.ndvi())
        run, script, item, payload = self.fake_runtime(controls, context)
        server, _ = make_server(0, self.temporary.name)
        thread = threading.Thread(target=server.serve_forever, daemon=True);thread.start()
        self.addCleanup(lambda: (server.shutdown(), server.server_close(), thread.join()))
        base = "http://127.0.0.1:" + str(server.server_port)
        token = api_token(self.store)
        body = json.dumps(self.ndvi()).encode()
        with patch.object(research_scripts, "run", side_effect=run) as compute, patch.object(research_scripts, "artifact", return_value=(item, payload)), patch.object(research_scripts, "load_receipt", return_value=script):
            for headers, status in [({"X-QuantLab-Client": "dashboard"}, 401), ({"Authorization": "Bearer " + token, "Origin": "https://untrusted.example"}, 403), ({"Cookie": "quantlab_session=" + token}, 403)]:
                with self.subTest(headers=list(headers)), self.assertRaises(error.HTTPError) as caught:
                    request.urlopen(request.Request(base + "/api/research/raster-features", data=body, headers={"Content-Type": "application/json", **headers}), timeout=10)
                actual = caught.exception.code;caught.exception.close();self.assertEqual(actual, status)
            compute.assert_not_called()
            client = APIClient(base, token)
            result = client.raster_features("ndvi", red_dataset_id=self.red, nir_dataset_id=self.nir)
            self.assertEqual(client.raster_feature(result["dataset"]["id"]), result)
            local = LocalClient(self.temporary.name)
            again = local.raster_features("ndvi", red_dataset_id=self.red, nir_dataset_id=self.nir)
            self.assertEqual(result["extraction"]["output_hash"], again["extraction"]["output_hash"])
            with patch.object(research_scripts, "reproduce", return_value={"matches": True}) as replay:
                self.assertTrue(client.reproduce_raster_features(result["dataset"]["id"])["matches"])
            self.assertEqual(replay.call_args.args[1], script["id"])

    def test_workflow_composes_verified_raster_features_and_preparation_without_custom_code(self):
        from quantlab.service import Service
        from quantlab import research_workflows

        controls, _, context = raster._selection(self.store, self.ndvi())
        run, script, item, payload = self.fake_runtime(controls, context)
        service = Service(self.temporary.name)
        spec = {"steps": [{"id": "vegetation", "operation": "raster_features", "params": self.ndvi()},
                          {"id": "features", "operation": "prepare", "dataset_id": {"$ref": "vegetation.dataset.id"},
                           "operations": [{"op": "select", "fields": ["mean", "valid_pixels", "event_time"]}]}]}
        with patch.object(research_scripts, "run", side_effect=run), patch.object(research_scripts, "artifact", return_value=(item, payload)), patch.object(research_scripts, "load_receipt", return_value=script):
            result = research_workflows.run(service, spec)
            self.assertEqual(result["status"], "completed", result.get("failure"))
            self.assertEqual(research_workflows.get(service.store, result["id"]), result)
        self.assertEqual(result["steps"][0]["output"]["kind"], "raster_features")
        prepared = service.store.dataset(result["steps"][1]["output"]["dataset_id"])["records"][0]
        self.assertEqual(prepared["mean"], .5)
        self.assertIsNone(prepared["available_at"])


@skipUnless(importlib.util.find_spec("numpy"), "Arithmetic-only tests use NumPy when already installed; production decoding uses the isolated runtime")
class RasterArithmeticTests(TestCase):
    def setUp(self):
        import numpy as np
        self.np = np
        function = next(n for n in ast.parse(raster.RASTER_SCRIPT).body if isinstance(n, ast.FunctionDef) and n.name == "summarize")
        namespace = {"np": np}
        exec(compile(ast.Module(body=[function], type_ignores=[]), "<fixed raster arithmetic>", "exec"), namespace)
        self.summarize = namespace["summarize"]

    def params(self, operation="ndvi", **controls):
        return {"controls": {"operation": operation, **controls}, "context": {}, "exclusion_fields": list(raster.EXCLUSION_FIELDS), "statistic_fields": list(raster.STATISTICS)}

    def test_independent_eight_pixel_reference_partitions_every_exclusion_and_does_not_clip(self):
        np = self.np
        arrays = {"red": np.array([[.2, .2, np.nan, .1, .1, .2, -.1, 1e308]]),
                  "nir": np.array([[.6, .2, .5, -.1, .9, .2, .3, 1e308]]), "scl": np.array([[4., 4, 4, 4, 9, 4, 4, 4]])}
        masks = {key: np.ones((1, 8), dtype=bool) for key in arrays}
        masks["red"][0, 1] = False;masks["scl"][0, 5] = False
        result = self.summarize(arrays, masks, self.params(exclude_scl_classes=raster.DEFAULT_SCL_EXCLUSIONS))
        self.assertEqual(result["valid_pixels"], 2)
        self.assertEqual([result[key] for key in raster.EXCLUSION_FIELDS], [1, 1, 1, 1, 1, 1])
        self.assertEqual(result["ndvi_outside_unit_range_pixels"], 1)
        expected = {"min": .5, "max": 2., "mean": 1.25, "std": .75, "p05": .575, "p50": 1.25, "p95": 1.925}
        for key, value in expected.items():
            self.assertAlmostEqual(result[key], value)
        self.assertNotAlmostEqual(result["mean"], ((.6 + .3) - (.2 - .1)) / ((.6 + .3) + (.2 - .1)))

    def test_band_summary_keeps_zero_negative_values_and_excludes_nonfinite(self):
        np = self.np
        result = self.summarize({"band": np.array([[-5., 0., 4., np.nan]])}, {"band": np.array([[True, True, False, True]])}, self.params("band_summary"))
        self.assertEqual((result["valid_pixels"], result["mean"], result["std"]), (2, -2.5, 2.5))
        self.assertEqual((result["source_mask_excluded_pixels"], result["nonfinite_input_excluded_pixels"]), (1, 1))

    def test_all_invalid_pixels_return_null_statistics_not_zero_measurements(self):
        np = self.np
        result = self.summarize({"band": np.zeros((2, 2))}, {"band": np.zeros((2, 2), dtype=bool)}, self.params("band_summary"))
        self.assertEqual(result["valid_pixels"], 0)
        self.assertTrue(all(result[key] is None for key in raster.STATISTICS))

    def test_invalid_scl_codes_are_excluded_even_with_empty_class_exclusions(self):
        np = self.np
        arrays = {"red": np.array([[.2, .2, .2]]), "nir": np.array([[.6, .6, .6]]), "scl": np.array([[4., 4.5, 12.]])}
        masks = {key: np.ones((1, 3), dtype=bool) for key in arrays}
        result = self.summarize(arrays, masks, self.params(exclude_scl_classes=[]))
        self.assertEqual((result["valid_pixels"], result["scl_invalid_excluded_pixels"], result["scl_class_excluded_pixels"]), (1, 2, 0))
