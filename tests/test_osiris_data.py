"""Anonymous observational selectors, exact snapshots and no fabricated measures."""
import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from quantlab import osiris_data as osiris
from quantlab.connectors import ConnectorError


RUN = "2026-12-08T06:00:00Z"
POINT = {"id": "example", "lat": 51.5, "lng": -0.1, "name": "Example"}


def fixture(dataset):
    if dataset == "earthquakes":
        return {"earthquakes": [{**POINT, "time": 1796709600000, "magnitude": 3.2}], "timestamp": RUN}
    if dataset == "wind_times":
        return {"run": RUN, "times": [RUN, "2026-12-08T09:00:00Z"]}
    if dataset == "wind_field":
        return {"refTime": RUN, "ni": 2, "nj": 1, "la1": 90, "lo1": 0, "dx": 1, "dy": 1, "u": [10, -20], "v": [0, 30]}
    if dataset == "space_weather":
        return {"kp_index": 2.3, "kp_available": True, "kp_timestamp": "2026-12-08 06:00:00", "alerts": [], "solar_flares": []}
    if dataset == "crypto":
        return [{"symbol": "BTC", "price": 100.5}]
    if dataset == "frontlines":
        return {"frontlines": {"map": {"type": "FeatureCollection", "features": [
            {"type": "Feature", "properties": {"name": "Reference polygon"}, "geometry": {
                "type": "Polygon", "coordinates": [[[0,0],[1,0],[1,1],[0,0]]]}}]}}}
    if dataset == "markets":
        return {group: {"Example": {"symbol": "EXAMPLE", "price": 10.5, "time": 1796709600}}
                for group in osiris.DATASETS[dataset][1]}
    result = {field: [] for field in osiris.DATASETS[dataset][1]}
    result[osiris.DATASETS[dataset][1][0]] = [dict(POINT)]
    if dataset == "cctv":
        result.update(regions=["uk"], pendingRegions=[])
    if dataset == "transit":
        result["vehicles"][0]["t"] = 1796709600
    if dataset == "rain_frames":
        result["frames"] = [{"time": 1796709600000, "path": "/v2/radar/example"}]
    return result


def params(selector, **extra):
    result = {"mode": "public_snapshot", "dataset": selector}
    if selector == "cctv":
        result["region"] = "uk"
    if selector == "transit":
        result["bbox"] = [-0.2, 51.45, 0, 51.6]
    if selector == "wind_field":
        result.update(run=RUN, time="2026-12-08T09:00:00Z")
    return {**result, **extra}


class OsirisDataTests(unittest.TestCase):
    def fetch(self, dataset, document=None, **extra):
        raw = json.dumps(fixture(dataset) if document is None else document, indent=2)
        with patch.object(osiris, "_request", return_value=raw) as request:
            result = osiris.fetch("osiris_ai", params(dataset, **extra))
        return result, request, raw

    def test_every_declared_selector_yields_retained_data_from_one_fixed_request(self):
        for dataset, (route, _, _) in osiris.DATASETS.items():
            with self.subTest(dataset=dataset):
                result, request, raw = self.fetch(dataset)
                self.assertTrue(result["records"])
                self.assertEqual(result["raw"], raw)
                self.assertEqual(request.call_args.args[0], "https://osirisai.live/api/" + route)
                self.assertEqual(request.call_args.kwargs["headers"], {"Accept": "application/json"})
                self.assertTrue(request.call_args.kwargs["text"])
                self.assertFalse(request.call_args.kwargs["retry_429"])
                self.assertIsNone(result["records"][0]["available_at"])
                self.assertEqual(result["records"][0]["known_from"], result["fetched_at"])
                self.assertFalse(result["provenance"]["hosted_code_version_verified"])

    def test_no_keys_hosts_actions_or_unknown_parameters_are_forwarded(self):
        cases = [params("earthquakes", url="https://other.example"), params("earthquakes", endpoint="https://other.example"),
                 params("earthquakes", dataset="scanner"), params("earthquakes", mode="api"),
                 params("earthquakes", dataset="oi"), params("earthquakes", dataset="../../account"),
                 params("cctv", region="all"), params("cctv", region="uk,canada"),
                 params("transit", bbox=[0,1,0,2]), params("wind_field", run="2026-12-08"),
                 params("gdelt_events", quad=[[1]]), params("earthquakes", limit=True), params("earthquakes", offset=-1)]
        with patch.object(osiris, "_request") as request:
            for body in cases:
                with self.subTest(body=body), self.assertRaises(ConnectorError):
                    osiris.fetch("osiris_ai", body)
            with self.assertRaises(ConnectorError):
                osiris.fetch("osiris_ai", params("earthquakes"), {"api_key": "private-key"})
        request.assert_not_called()

    def test_known_invented_volcano_metrics_are_null_and_exact_raw_is_preserved(self):
        document = {"fires": [{**POINT, "type": "volcano", "brightness": 500, "frp": 100, "confidence": "high"},
                              {**POINT, "type": "fire", "brightness": 303.2, "frp": 5.5, "confidence": "n"}]}
        original = copy.deepcopy(document)
        result, _, raw = self.fetch("fires", document)
        volcano, fire = result["records"]
        self.assertTrue(volcano["quality_notes"])
        self.assertEqual([volcano["provider_record"][key] for key in ("brightness", "frp", "confidence")], [None] * 3)
        self.assertEqual(fire["provider_record"]["frp"], 5.5)
        self.assertEqual(json.loads(raw), original)
        self.assertEqual(document, original)

    def test_no_ship_reports_is_unknown_activity_not_measured_normal_congestion(self):
        document = {"ports": [{**POINT, "congestion": "NORMAL", "dwell_time": "1-2 Days", "ships_nearby": 0,
                                "ships_waiting": 0, "volume": "10M TEU | LIVE: 0", "throughput": "10M TEU"}],
                    "chokepoints": [{**POINT, "risk": "HIGH", "ships_nearby": 0, "traffic": "21M bpd | LIVE SHIPS: 0", "share": "21M bpd"}], "ships": []}
        result, _, raw = self.fetch("maritime", document)
        port, choke = [row["provider_record"] for row in result["records"]]
        for field in ("congestion", "dwell_time", "ships_nearby", "ships_waiting"):
            self.assertIsNone(port[field])
        self.assertIsNone(choke["risk"])
        self.assertIsNone(choke["ships_nearby"])
        self.assertEqual((port["volume"], choke["traffic"]), ("10M TEU", "21M bpd"))
        self.assertEqual(json.loads(raw), document)

    def test_hardcoded_cve_severity_and_facility_operating_status_are_suppressed(self):
        for dataset, field, value in (("cyber_threats", "severity", "CRITICAL"), ("infrastructure", "status", "ACTIVE")):
            document = fixture(dataset)
            document[osiris.DATASETS[dataset][1][0]][0][field] = value
            result, _, _ = self.fetch(dataset, document)
            self.assertIsNone(result["records"][0]["provider_record"][field])
            self.assertTrue(result["records"][0]["quality_notes"])

    def test_reference_and_editorial_data_never_become_calibrated_probabilities(self):
        for dataset in ("country_risk", "conflicts", "satellites", "cyber_indicators"):
            result, _, _ = self.fetch(dataset)
            self.assertFalse(result["provenance"]["upstream_observations_independently_verified"])
            self.assertEqual(result["records"][0]["data_basis"], osiris.DATASETS[dataset][2])
            self.assertNotIn("value", result["records"][0])

    def test_wind_units_grid_reference_and_forecast_valid_time_are_distinct(self):
        result, request, _ = self.fetch("wind_field")
        row, = result["records"]
        self.assertEqual(row["component_scale_to_m_per_s"], 0.1)
        self.assertEqual(row["provider_record"]["u"], [10, -20])
        self.assertEqual(row["model_reference_time"], "2026-12-08T06:00:00+00:00")
        self.assertEqual(row["event_time"], "2026-12-08T09:00:00+00:00")
        self.assertEqual(request.call_args.args[1]["t"], row["event_time"])
        bad = fixture("wind_field")
        bad["v"] = [0]
        with self.assertRaises(ConnectorError):
            self.fetch("wind_field", bad)

    def test_event_clocks_use_declared_units_not_snapshot_generation(self):
        quake, _, _ = self.fetch("earthquakes")
        rain, _, _ = self.fetch("rain_frames")
        transit, _, _ = self.fetch("transit")
        self.assertEqual(quake["records"][0]["event_time"], rain["records"][0]["event_time"])
        self.assertEqual(transit["records"][0]["event_time"], "2026-12-08T06:00:00+00:00")
        kp, _, _ = self.fetch("space_weather")
        self.assertIsNone(kp["records"][0]["event_time"])
        self.assertIsNone(kp["records"][0]["available_at"])

    def test_local_bounds_collections_preserve_raw_and_do_not_fake_provider_paging(self):
        document = {field: [] for field in osiris.DATASETS["flights"][1]}
        document["commercial_flights"] = [{**POINT, "id": str(n)} for n in range(4)]
        document["private_jets"] = [dict(POINT)]
        result, request, raw = self.fetch("flights", document, collection="commercial_flights", offset=1, limit=2,
                                         bbox=[-0.2,51.45,0,51.6])
        self.assertEqual([row["provider_row_index"] for row in result["records"]], [1,2])
        self.assertEqual(result["provenance"]["selection"]["next_offset"], 3)
        self.assertEqual(result["provenance"]["selection"]["provider_collection_rows"], 5)
        self.assertIsNone(request.call_args.args[1])
        self.assertEqual(json.loads(raw), document)

    def test_zero_location_fallback_is_unknown_and_excluded_from_bbox(self):
        document = {"events": [{**POINT, "lat": 0, "lng": 0}]}
        result, _, _ = self.fetch("weather", document)
        self.assertIsNone(result["records"][0]["latitude"])
        self.assertIsNone(result["records"][0]["provider_record"]["lat"])
        selected, _, _ = self.fetch("weather", document, bbox=[-1,-1,1,1])
        self.assertEqual(selected["records"], [])
        self.assertFalse(selected["provenance"]["validated_empty_response"])

    def test_html_urls_are_inert_and_do_not_trigger_secondary_fetches(self):
        document = {"news": [{"id": "story", "title": "<script>evil()</script>", "description": "USD1m reported",
                               "link": "javascript:evil()", "published": "2026-12-08T06:00:00Z", "media": {"url":"http://127.0.0.1/private"}}]}
        result, request, raw = self.fetch("news", document)
        request.assert_called_once()
        self.assertIsNone(result["records"][0]["url"])
        self.assertEqual(result["records"][0]["title"], document["news"][0]["title"])
        self.assertEqual(json.loads(raw), document)

    def test_invalid_schema_geometry_coordinates_or_silent_empty_feed_is_rejected(self):
        cases = [("earthquakes", {"error":"failed","earthquakes":[]}), ("crypto", []),
                 ("cctv", {"cameras":[POINT],"regions":[],"pendingRegions":[]}),
                 ("frontlines", {"frontlines":{"map":{"type":"FeatureCollection","features":[{"type":"Feature"}]}}}),
                 ("weather", {"events":[{**POINT,"lat":91}]}), ("weather", {"events":{}})]
        for dataset, document in cases:
            with self.subTest(dataset=dataset), self.assertRaises(ConnectorError):
                self.fetch(dataset, document)
        for raw in ('{"earthquakes":[],"earthquakes":[]}', '{"x":1e999}', '{"x":NaN}', '<html>login</html>'):
            with patch.object(osiris,"_request",return_value=raw), self.assertRaises(ConnectorError):
                osiris.fetch("osiris_ai",params("earthquakes"))

    def test_one_explicit_cctv_region_and_gdelt_native_limits_are_separate(self):
        result, request, _ = self.fetch("cctv", bbox=[-1,51,1,52])
        self.assertEqual(request.call_args.args[1], {"region":"uk"})
        self.assertEqual(result["provenance"]["provider_status"]["pendingRegions"], [])
        _, request, _ = self.fetch("gdelt_events", quad=[1,4], min_articles=2, provider_limit=25, limit=10)
        self.assertEqual(request.call_args.args[1], {"quad":"1,4","min_articles":2,"limit":25})

    def test_catalog_overlay_keeps_existing_provider_and_explicit_working_selectors(self):
        path = Path(__file__).resolve().parents[1] / "data/osiris_sources.json"
        source, = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(source["id"], "osiris_ai")
        self.assertEqual({row["id"] for row in source["public_datasets"]}, set(osiris.DATASETS))
        self.assertNotIn("air_quality", osiris.DATASETS)
        self.assertFalse(source["key_required"])

    def test_application_dispatch_retains_exact_raw_and_suppressed_measurements(self):
        from quantlab.service import Service
        with tempfile.TemporaryDirectory() as home:
            service = Service(home)
            service.save_connection({"source_id":"osiris_ai","credentials":{},
                                     "entitlement":{"personal_use":True,"storage":True,"display":True}})
            document = {"fires":[{**POINT,"type":"volcano","frp":100,"brightness":500,"confidence":"high"}]}
            raw = json.dumps(document, indent=2)
            with patch.object(osiris,"_request",return_value=raw):
                metadata = service.fetch({"source_id":"osiris_ai","params":params("fires")})
            self.assertEqual(service.store.dataset_raw(metadata["id"])["raw"], raw)
            row, = service.store.dataset(metadata["id"])["records"]
            self.assertIsNone(row["provider_record"]["frp"])
            self.assertEqual(metadata["provenance"]["transport"],"anonymous_fixed_host_public_snapshot")

    def test_existing_authorized_json_import_keeps_legacy_parser_and_route(self):
        from quantlab.connectors import fetch
        with patch.object(osiris,"fetch") as public:
            result = fetch("osiris_ai",{"mode":"import","json_text":json.dumps(fixture("earthquakes"))},{})
        public.assert_not_called()
        self.assertEqual(result["records"][0]["record_kind"],"osiris_earthquake")


if __name__ == "__main__":
    unittest.main()
