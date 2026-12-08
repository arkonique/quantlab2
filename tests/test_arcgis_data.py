from copy import deepcopy
import json
from pathlib import Path
import tempfile
from unittest import TestCase
from unittest.mock import patch

from quantlab import arcgis_data as data
from quantlab.connectors import ConnectorError


SERVICE = "https://public.example.org/arcgis/rest/services/Facilities/FeatureServer"
LAYER = {"id": 0, "name": "Synthetic facilities", "capabilities": "Query", "maxRecordCount": 2,
         "objectIdField": "OBJECTID", "geometryType": "esriGeometryPoint", "supportedQueryFormats": "JSON, geoJSON",
         "advancedQueryCapabilities": {"supportsPagination": True, "supportsOrderBy": True},
         "fields": [{"name": "OBJECTID", "type": "esriFieldTypeOID"}, {"name": "name", "type": "esriFieldTypeString"},
                    {"name": "value", "type": "esriFieldTypeDouble"}, {"name": "observed", "type": "esriFieldTypeDate"},
                    {"name": "day", "type": "esriFieldTypeDateOnly"}, {"name": "available_at", "type": "esriFieldTypeString"}]}


def feature(identity=1, **attributes):
    return {"type": "Feature", "id": identity, "properties": {"OBJECTID": identity, "name": "Fixture", **attributes},
            "geometry": {"type": "Point", "coordinates": [-79.4, 43.7]}}


def collection(*rows, **extras):
    return {"type": "FeatureCollection", "features": list(rows), **extras}


class ArcGISDataTests(TestCase):
    def setUp(self):
        self.safe = patch("quantlab.connectors._safe_public_url", side_effect=lambda x: x)
        self.safe.start()
        self.addCleanup(self.safe.stop)

    def fetch(self, responses, **params):
        with patch.object(data, "_get", side_effect=responses) as request:
            result = data.fetch("public_arcgis", {"mode": "query", "service_url": SERVICE, "layer_id": 0, **params})
        return result, request

    def test_features_preserve_attributes_geometry_ids_and_unknown_publication(self):
        identity = 9007199254740993
        result, request = self.fetch([LAYER, collection(feature(identity, available_at="provider text"))], fields=["name", "available_at"], limit=1)
        query = request.call_args.args[1]
        self.assertEqual(query["outFields"], "name,available_at,OBJECTID")
        self.assertEqual(query["orderByFields"], "OBJECTID ASC")
        row = result["records"][0]
        self.assertEqual(row["provider_object_id"], str(identity))
        self.assertEqual(row["attributes"]["OBJECTID"], identity)
        self.assertEqual(row["attributes"]["available_at"], "provider text")
        self.assertIsNone(row["available_at"])
        self.assertIsNone(row["event_time"])
        self.assertEqual(row["longitude"], -79.4)
        self.assertEqual(row["geometry"], feature()["geometry"])
        self.assertIsNone(result["provenance"]["has_more"])
        self.assertEqual(result["provenance"]["next_offset"], 1)
        self.assertFalse(result["provenance"]["continuation_verified"])

    def test_literal_filters_escape_quotes_and_never_execute_raw_sql(self):
        value = "O'Brien' OR 1=1 --"
        result, request = self.fetch([LAYER, collection()], filters=[{"field": "name", "op": "eq", "value": value},
                                    {"field": "value", "op": "in", "value": [0, -2.5]}, {"field": "name", "op": "not_null"}])
        where = request.call_args.args[1]["where"]
        self.assertEqual(where, "(name = 'O''Brien'' OR 1=1 --') AND (value IN (0,-2.5)) AND (name IS NOT NULL)")
        self.assertTrue(result["provenance"]["validated_empty_response"])

    def test_invalid_field_and_predicate_values_rejected_without_feature_query(self):
        bad = [{"filters": [{"field": "name); DROP TABLE x", "op": "eq", "value": "x"}]},
               {"filters": [{"field": "name", "op": "like", "value": "%"}]},
               {"filters": [{"field": "value", "op": "eq", "value": True}]},
               {"filters": [{"field": "value", "op": "eq", "value": float("nan")}]},
               {"fields": ["name AS other"]}, {"where": "1=1"}, {"token": "SYNTHETIC-SECRET"},
               {"filters": [{"field": "name", "op": "is_null", "value": None}]}]
        for params in bad:
            with self.subTest(params=params), patch.object(data, "_get", return_value=LAYER) as request, self.assertRaises(ConnectorError):
                data.fetch("public_arcgis", {"mode": "query", "service_url": SERVICE, "layer_id": 0, **params})
            self.assertLessEqual(request.call_count, 1)

    def test_url_authority_path_credentials_and_private_address_guards(self):
        bad = ["http://public.example.org/a/FeatureServer", "https://localhost:5000/a/FeatureServer",
               "https://user:password@public.example.org/a/FeatureServer", SERVICE + "?token=SECRET", SERVICE + "#secret",
               "https://public.example.org/../a/FeatureServer", "https://public.example.org/%2e%2e/a/FeatureServer",
               "https://public.example.org/%252e%252e/a/FeatureServer", "https://public.example.org/a%2fb/FeatureServer",
               "https://public.example.org/a%5cb/FeatureServer", "https://public.example.org/a/ImageServer"]
        for url in bad:
            with self.subTest(url=url), patch.object(data, "_get") as request, self.assertRaises(ConnectorError):
                data.fetch("public_arcgis", {"mode": "service", "service_url": url})
            request.assert_not_called()
        self.safe.stop()
        with patch("quantlab.connectors.socket.getaddrinfo", return_value=[(None, None, None, None, ("127.0.0.1", 443))]), self.assertRaises(ConnectorError):
            data.fetch("public_arcgis", {"mode": "service", "service_url": SERVICE})
        self.safe.start()

    def test_no_credentials_are_accepted_or_echoed(self):
        with patch.object(data, "_get") as request, self.assertRaises(ConnectorError) as error:
            data.fetch("public_arcgis", {}, {"token": "SYNTHETIC-PRIVATE-TOKEN"})
        request.assert_not_called()
        self.assertNotIn("SYNTHETIC-PRIVATE-TOKEN", str(error.exception))

    def test_bounded_count_paging_and_transfer_limit(self):
        result, request = self.fetch([LAYER, {"count": 5}, collection(feature(3), feature(4), exceededTransferLimit=True)],
                                     limit=20, offset=2, include_count=True)
        self.assertEqual(request.call_args.args[1]["resultRecordCount"], 2)
        p = result["provenance"]
        self.assertEqual((p["requested_limit"], p["effective_limit"], p["total_matches"], p["next_offset"]), (20, 2, 5, 4))
        self.assertTrue(p["has_more"])
        self.assertTrue(p["exceeded_transfer_limit"])
        self.assertFalse(p["complete_archive"])
        self.assertEqual(result["raw"]["count"], {"count": 5})

    def test_geojson_missing_transfer_flag_does_not_claim_completeness(self):
        result, _ = self.fetch([LAYER, collection(feature(), feature(2))], limit=2)
        self.assertIsNone(result["provenance"]["has_more"])
        self.assertFalse(result["provenance"]["continuation_verified"])
        result, _ = self.fetch([LAYER, collection(feature())], limit=2)
        self.assertFalse(result["provenance"]["has_more"])

    def test_transfer_limit_continues_even_an_empty_spatial_index_page(self):
        result, _ = self.fetch([LAYER, collection(exceededTransferLimit=True)], limit=2, offset=4)
        self.assertEqual(result["records"], [])
        self.assertTrue(result["provenance"]["has_more"])
        self.assertEqual(result["provenance"]["next_offset"], 6)

    def test_mapserver_data_capability_supports_real_layer_queries(self):
        layer = {**LAYER, "capabilities": "Data"}
        with patch.object(data, "_get", side_effect=[layer, collection(feature())]) as request:
            result = data.fetch("public_arcgis", {"mode": "query", "service_url": SERVICE.replace("FeatureServer", "MapServer"), "layer_id": 0})
        self.assertIn("/MapServer/0/query", request.call_args.args[0])
        self.assertEqual(result["records"][0]["provider_object_id"], "1")

    def test_nonpagination_uses_id_inventory_and_explicit_bounded_subset(self):
        layer = deepcopy(LAYER)
        layer["advancedQueryCapabilities"]["supportsPagination"] = False
        result, request = self.fetch([layer, {"objectIdFieldName": "OBJECTID", "objectIds": [7, 2, 5]}, collection(feature(2), feature(5))], limit=2)
        self.assertEqual(request.call_args_list[1].args[1]["returnIdsOnly"], "true")
        self.assertEqual(request.call_args.args[1]["objectIds"], "2,5")
        self.assertNotIn("resultRecordCount", request.call_args.args[1])
        self.assertEqual(result["provenance"]["total_matches"], 3)
        self.assertTrue(result["provenance"]["has_more"])
        self.assertIsNone(result["provenance"]["next_offset"])
        with patch.object(data, "_get", return_value=layer) as request, self.assertRaises(ConnectorError):
            data.fetch("public_arcgis", {"mode": "query", "service_url": SERVICE, "layer_id": 0, "offset": 1})
        self.assertEqual(request.call_count, 1)

    def test_nonpagination_empty_inventory_is_real_zero_rows(self):
        layer = deepcopy(LAYER)
        layer["advancedQueryCapabilities"]["supportsPagination"] = False
        result, request = self.fetch([layer, {"objectIds": []}])
        self.assertEqual(len(result["records"]), 0)
        self.assertTrue(result["provenance"]["validated_empty_response"])
        self.assertEqual(request.call_count, 2)

    def test_nonpagination_rejects_truncated_wrong_or_oversized_id_inventories(self):
        layer = deepcopy(LAYER)
        layer["advancedQueryCapabilities"]["supportsPagination"] = False
        for identities in [{"objectIds": [1], "exceededTransferLimit": True}, {"objectIds": [1], "objectIdFieldName": "other"},
                           {"objectIds": [1, 1]}, {"objectIds": [True]}, {"objectIds": list(range(data.MAX_IDS + 1))}]:
            with self.subTest(kind=list(identities)), self.assertRaises(ConnectorError):
                self.fetch([layer, identities])
        with self.assertRaises(ConnectorError):
            self.fetch([layer, {"objectIds": [1]}, collection(feature(2))])

    def test_empty_inventory_does_not_bypass_invalid_output_controls(self):
        layer = deepcopy(LAYER)
        layer["advancedQueryCapabilities"]["supportsPagination"] = False
        for params in [{"include_count": "false"}, {"return_geometry": "false"}, {"geometry_format": "bad"},
                       {"order_by": [{"field": "missing"}]}]:
            with self.subTest(params=params), patch.object(data, "_get", return_value=layer) as request, self.assertRaises(ConnectorError):
                data.fetch("public_arcgis", {"mode": "query", "service_url": SERVICE, "layer_id": 0, **params})
            self.assertEqual(request.call_count, 1)

    def test_explicit_ids_no_extra_inventory_and_no_ignored_offset(self):
        identity = 9007199254740993
        result, request = self.fetch([LAYER, collection(feature(identity))], object_ids=[str(identity)], limit=1)
        self.assertEqual(request.call_args.args[1]["objectIds"], str(identity))
        self.assertIsNone(result["provenance"]["next_offset"])
        for ids in [[1, 1], [True], [1.5], ["1;DROP"], [2 ** 63], [1, 2, 3]]:
            with self.subTest(ids=ids), self.assertRaises(ConnectorError):
                self.fetch([LAYER], object_ids=ids, limit=2)
        with self.assertRaises(ConnectorError):
            self.fetch([LAYER], object_ids=[1], offset=1)

    def test_bbox_crs_fields_and_stable_sort_reach_provider(self):
        result, request = self.fetch([LAYER, collection()], bbox=[-80, 43, -79, 44], fields=["name"],
                                     order_by=[{"field": "name", "direction": "desc"}])
        query = request.call_args.args[1]
        self.assertEqual(query["geometry"], "-80,43,-79,44")
        self.assertEqual(query["inSR"], 4326)
        self.assertEqual(query["spatialRel"], "esriSpatialRelIntersects")
        self.assertEqual(query["orderByFields"], "name DESC,OBJECTID ASC")
        for params in [{"bbox": [-181, 0, 1, 1]}, {"bbox": [0, 1, 0, 2]}, {"bbox_crs": 3857},
                       {"order_by": [{"field": "name", "direction": "DESC"}]}]:
            with self.subTest(params=params), self.assertRaises(ConnectorError):
                self.fetch([LAYER], **params)

    def test_projected_esri_geometry_is_not_mislabeled_geojson(self):
        raw = {"features": [{"attributes": {"OBJECTID": 1}, "geometry": {"x": 10, "y": 20}}], "spatialReference": {"wkid": 3857}}
        result, request = self.fetch([LAYER, raw], out_crs=3857)
        row = result["records"][0]
        self.assertEqual(request.call_args.args[1]["f"], "json")
        self.assertEqual(row["spatial_reference"], {"wkid": 3857})
        self.assertEqual(row["geometry_esri"], {"x": 10, "y": 20})
        self.assertNotIn("geometry", row)
        self.assertNotIn("longitude", row)
        with self.assertRaises(ConnectorError):
            self.fetch([LAYER], geometry_format="geojson", out_crs=3857)

    def test_reserved_provider_names_remain_in_attributes_without_false_normalized_fields(self):
        layer = deepcopy(LAYER)
        layer["fields"] += [{"name": name, "type": "esriFieldTypeString"} for name in ["geometry", "source_id", "longitude", "record_kind"]]
        raw = {"features": [{"attributes": {"OBJECTID": 1, "geometry": "provider field", "source_id": "publisher id", "longitude": "not a coordinate", "record_kind": "provider type"}}]}
        result, _ = self.fetch([layer, raw], geometry_format="esri")
        row = result["records"][0]
        self.assertEqual(row["record_kind"], "feature")
        self.assertEqual(row["source_id"], "public_arcgis")
        self.assertEqual(row["attributes"]["geometry"], "provider field")
        self.assertNotIn("geometry", row)
        self.assertNotIn("longitude", row)

    def test_date_filters_use_schema_and_timezone_without_publication_inference(self):
        _, request = self.fetch([LAYER, collection()], filters=[{"field": "observed", "op": "gte", "value": "2024-01-01T02:00:00+02:00"},
                                                               {"field": "day", "op": "eq", "value": "2024-01-02"}])
        self.assertEqual(request.call_args.args[1]["where"], "(observed >= TIMESTAMP '2024-01-01 00:00:00') AND (day = DATE '2024-01-02')")
        for changes in [{"dateFieldsTimeReference": {"timeZone": "Eastern Standard Time"}}, {"datesInUnknownTimezone": True}]:
            with self.subTest(changes=changes), self.assertRaises(ConnectorError):
                self.fetch([{**LAYER, **changes}], filters=[{"field": "observed", "op": "gte", "value": "2024-01-01T00:00:00Z"}])
        with self.assertRaises(ConnectorError):
            self.fetch([LAYER], filters=[{"field": "observed", "op": "eq", "value": "2024-01-01"}])
        with self.assertRaises(ConnectorError):
            self.fetch([LAYER], filters=[{"field": "observed", "op": "eq", "value": "2024-01-01T00:00:00+00:00:00.000001"}])

    def test_service_and_layer_metadata_are_actual_inspectable_records(self):
        raw = {"layers": [{"id": 0, "name": "Facilities"}], "tables": [{"id": 1, "name": "Measures"}], "copyrightText": "Fixture publisher"}
        with patch.object(data, "_get", return_value=raw):
            result = data.fetch("public_arcgis", {"mode": "service", "service_url": SERVICE})
        self.assertEqual([r["record_kind"] for r in result["records"]], ["layer", "table"])
        self.assertEqual(result["raw"], raw)
        with patch.object(data, "_get", return_value=LAYER):
            result = data.fetch("public_arcgis", {"mode": "layer", "service_url": SERVICE + "/0"})
        self.assertEqual(result["records"][0]["fields"], LAYER["fields"])
        self.assertEqual(len(result["provenance"]["schema_hash"]), 64)
        with self.assertRaises(ConnectorError):
            data.fetch("public_arcgis", {"mode": "service", "service_url": SERVICE + "/0"})
        with self.assertRaises(ConnectorError):
            data.fetch("public_arcgis", {"mode": "layer", "service_url": SERVICE + "/1", "layer_id": 0})

    def test_portal_literal_search_is_public_bounded_and_does_not_follow_urls(self):
        item = {"id": "a" * 32, "title": "Facilities", "type": "Feature Service", "access": "public", "url": SERVICE, "owner": "publisher"}
        with patch.object(data, "_get", return_value={"results": [item], "total": 8, "nextStart": 2}) as request:
            result = data.fetch("public_arcgis", {"mode": "portal_search", "query": 'water" OR access:private', "limit": 1, "owner": "EPA_GEO"})
        query = request.call_args.args[1]
        self.assertIn('"water\\" OR access:private" AND type:"Feature Service" AND access:public', query["q"])
        self.assertEqual(request.call_count, 1)
        self.assertEqual(result["provenance"]["next_start"], 2)
        self.assertFalse(result["provenance"]["returned_service_urls_followed"])
        self.assertEqual(result["records"][0]["service_url"], SERVICE)

    def test_empty_and_error_schemas_are_distinct(self):
        result, _ = self.fetch([LAYER, collection()])
        self.assertEqual(result["records"], [])
        for raw in [{}, {"features": None}, collection(feature(), feature(2), feature(3)),
                    collection({"type": "Feature", "properties": {"OBJECTID": True}}),
                    collection(feature(1, unrecognized="bad")), collection(feature(1, value=float("nan")))]:
            with self.subTest(raw=raw), self.assertRaises(ConnectorError):
                self.fetch([LAYER, raw], limit=2)

    def test_provider_http200_error_and_nonpublic_results_are_rejected_safely(self):
        for raw in [{"error": {"code": 499, "message": "SECRET"}}, {"error": {"code": 400, "details": ["SECRET"]}}, []]:
            with self.subTest(raw=raw), patch("quantlab.connectors._request", return_value=raw) as request, self.assertRaises(ConnectorError) as caught:
                data._get(SERVICE, {"f": "json"})
            self.assertNotIn("SECRET", str(caught.exception))
            self.assertFalse(request.call_args.kwargs["retry_429"])
        with patch.object(data, "_get", return_value={"results": [{"id": "a" * 32, "type": "Feature Service", "access": "private"}], "total": 1, "nextStart": -1}), self.assertRaises(ConnectorError):
            data.fetch("public_arcgis", {})

    def test_numeric_parameters_and_schema_types_are_not_silently_coerced(self):
        for params in [{"limit": True}, {"limit": "2"}, {"offset": -1}, {"include_count": "true"},
                       {"out_crs": 4326.0}, {"return_geometry": 1}, {"geometry_format": "pbf"}]:
            with self.subTest(params=params), self.assertRaises(ConnectorError):
                self.fetch([LAYER], **params)
        for raw in [{**LAYER, "id": 1}, {**LAYER, "capabilities": "Editing"}, {**LAYER, "fields": []}]:
            with self.subTest(raw=raw), self.assertRaises(ConnectorError):
                self.fetch([raw])

    def test_malformed_enums_and_metadata_raise_safe_connector_errors(self):
        for params in [{"mode": []}, {"mode": {}}, {"item_type": []}, {"sort": {}}, {"sort_direction": []}]:
            with self.subTest(params=params), self.assertRaises(ConnectorError):
                data.fetch("public_arcgis", params)
        for params in [{"geometry_format": []}, {"filters": [{"field": "name", "op": [], "value": "x"}]},
                       {"order_by": [{"field": "name", "direction": {}}]}]:
            with self.subTest(params=params), self.assertRaises(ConnectorError):
                self.fetch([LAYER], **params)
        for changes in [{"advancedQueryCapabilities": "bad"}, {"dateFieldsTimeReference": []}, {"id": False}]:
            with self.subTest(changes=changes), self.assertRaises(ConnectorError):
                self.fetch([{**LAYER, **changes}])

    def test_catalog_sample_and_source_identity_are_consistent(self):
        catalog = json.loads(Path("data/arcgis_sources.json").read_text())
        self.assertEqual({row["id"] for row in catalog}, data.SOURCE_IDS)
        self.assertEqual(catalog[0]["sample_params"]["mode"], "query")
        self.assertFalse(catalog[0]["key_required"])
        self.assertEqual(catalog[0]["credential_fields"], [])

    def test_service_dispatch_stores_original_schema_geometry_and_true_empty_result(self):
        from quantlab.service import Service

        with tempfile.TemporaryDirectory(prefix="arcgis-test-", dir=Path("build")) as home:
            service = Service(home)
            service.save_connection({"source_id": "public_arcgis", "credentials": {},
                                     "entitlement": {"personal_use": True, "storage": True, "display": True, "redistribution": False}})
            params = {"mode": "query", "service_url": SERVICE, "layer_id": 0, "limit": 1}
            raw = collection(feature())
            with patch.object(data, "_get", side_effect=[LAYER, raw]):
                metadata = service.fetch({"source_id": "public_arcgis", "params": params})
            saved = service.store.dataset(metadata["id"])
            self.assertEqual(saved["records"][0]["geometry"], feature()["geometry"])
            self.assertIsNone(saved["records"][0]["available_at"])
            self.assertEqual(service.store.dataset_raw(metadata["id"])["raw"], {"layer": LAYER, "query": raw})
            with patch.object(data, "_get", side_effect=[LAYER, collection()]):
                empty = service.fetch({"source_id": "public_arcgis", "params": params})
            self.assertEqual(empty["count"], 0)
            self.assertEqual(service.store.dataset(empty["id"])["records"], [])
            self.assertTrue(empty["provenance"]["validated_empty_response"])
