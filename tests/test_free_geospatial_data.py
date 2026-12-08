import base64
import copy
import hashlib
import io
import json
from pathlib import Path
from datetime import datetime, timedelta, timezone
import struct
import unittest
from unittest.mock import MagicMock, patch
from urllib import error
import zlib

from quantlab import free_geospatial_data as geo
from quantlab.connectors import ConnectorError


def png(width=16, height=16):
    def chunk(name, data):
        return struct.pack(">I", len(data)) + name + data + struct.pack(">I", zlib.crc32(name + data))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress((b"\0" + b"\x20\x40\x60" * width) * height)) + chunk(b"IEND", b""))


def item(collection="sentinel-2-l2a", identifier="scene-1"):
    return {"type": "Feature", "id": identifier, "collection": collection, "bbox": [-80, 43, -79, 44],
            "geometry": {"type": "Polygon", "coordinates": [[[-80, 43], [-79, 43], [-79, 44], [-80, 44], [-80, 43]]]},
            "properties": {"datetime": "2024-01-15T10:00:00Z", "created": "2024-01-16T00:00:00Z",
                           "eo:cloud_cover": 12, "proj:epsg": 32617, "proj:shape": [16, 16]},
            "assets": {"thumbnail": {"href": "https://sentinel-cogs.s3.us-west-2.amazonaws.com/example/thumbnail.png",
                                      "type": "image/png", "roles": ["thumbnail"]}}}


class GeospatialTests(unittest.TestCase):
    def setUp(self):
        self.search = {"bbox": [-79.5, 43.5, -79.2, 43.8], "start": "2024-01-01", "end": "2024-02-01", "limit": 2}

    def test_stac_scene_clocks_and_asset_references_are_explicit(self):
        feature = item()
        feature["assets"]["restricted"] = {"href": "https://example.com/x?token=temporary-secret", "roles": ["data"]}
        raw = {"type": "FeatureCollection", "features": [feature], "links": [{"rel": "next", "href": "http://127.0.0.1/private"}]}
        with patch.object(geo, "_json_request", return_value=raw) as fetch:
            result = geo.fetch("copernicus", {**self.search, "max_cloud_cover": 20})
        record = result["records"][0]
        self.assertEqual(record["event_time"], "2024-01-15T10:00:00+00:00")
        self.assertIsNone(record["available_at"])
        self.assertEqual(record["known_from"], result["fetched_at"])
        self.assertNotEqual(record["catalog_created_at"], record["known_from"])
        self.assertTrue(result["provenance"]["has_more"])
        self.assertFalse(result["provenance"]["complete_archive"])
        self.assertFalse(record["assets"][0]["downloaded"])
        self.assertIsNone(record["assets"][1]["href"])
        self.assertEqual(fetch.call_count, 1)
        self.assertEqual(json.loads(fetch.call_args.args[1]["query"]), {"eo:cloud_cover": {"lte": 20}})

    def test_stac_collection_ids_and_bounded_pages_are_preserved(self):
        raw = {"collections": [{"id": "landsat-c2-l2", "title": "Landsat", "license": "proprietary"}, {"id": "other"}]}
        with patch.object(geo, "_json_request", return_value=raw) as fetch:
            result = geo.fetch("landsat", {"mode": "collections", "limit": 1})
        self.assertEqual(result["records"][0]["collection"], "landsat-c2-l2")
        self.assertEqual(fetch.call_args.args[0], geo.STAC["landsat"] + "/collections")

    def test_stac_rejects_duplicates_wrong_collection_clock_and_oversized_page(self):
        valid = {"type": "FeatureCollection", "features": [item()]}
        cases = [[], {**valid, "features": [item(), item(), item()]}, {**valid, "features": [item(), item()]}]
        for changes in ({"collection": "wrong"}, {"properties": {"datetime": "2023-01-01T00:00:00Z"}},
                        {"properties": {"datetime": "2024-01-15T10:00:00"}}):
            modified = copy.deepcopy(valid)
            modified["features"][0].update(changes)
            cases.append(modified)
        for raw in cases:
            with self.subTest(raw_type=type(raw).__name__), patch.object(geo, "_json_request", return_value=raw), self.assertRaises(ConnectorError):
                geo.fetch("copernicus", self.search)

    def test_malformed_queries_rejected_before_network(self):
        cases = [{**self.search, "limit": True}, {**self.search, "bbox": [0, 0, -1, 1]},
                 {**self.search, "bbox": [False, 0, 1, 1]}, {**self.search, "end": "2023-01-01"},
                 {**self.search, "start": "2020-01-01"}, {**self.search, "unexpected": 1},
                 {"mode": "asset", "item_id": "../escape"}]
        with patch.object(geo, "_json_request") as fetch, patch.object(geo, "_bytes_request") as image:
            for params in cases:
                with self.subTest(params=params), self.assertRaises(ConnectorError):
                    geo.fetch("copernicus", params)
        fetch.assert_not_called()
        image.assert_not_called()

    def test_explicit_public_asset_retains_exact_pixels_hash_and_scene_georeferencing(self):
        image = png()
        feature = item()
        with patch.object(geo, "_json_request", return_value=feature) as metadata, patch.object(geo, "_bytes_request", return_value=image) as download:
            result = geo.fetch("copernicus", {"mode": "asset", "catalog": "earthsearch", "item_id": "scene-1"})
        self.assertIn("/collections/sentinel-2-l2a/items/scene-1", metadata.call_args.args[0])
        self.assertEqual(download.call_args.args[0], feature["assets"]["thumbnail"]["href"])
        self.assertTrue(download.call_args.kwargs["image_redirects"])
        self.assertEqual(base64.b64decode(json.loads(result["raw"])["image_base64"]), image)
        record = result["records"][0]
        self.assertEqual(record["image_sha256"], hashlib.sha256(image).hexdigest())
        self.assertEqual(record["georeferencing"]["epsg"], 32617)
        self.assertEqual(record["georeferencing"]["scene_bbox"], feature["bbox"])
        self.assertFalse(record["georeferencing"]["preview_pixel_transform_verified"])
        self.assertTrue(record["preview"])

    def test_asset_rejects_foreign_private_signed_s3_paid_and_wrong_scene(self):
        for url in ("https://evil.example/image.png", "https://127.0.0.1/image.png", "s3://usgs-landsat/paid.tif",
                    "https://sentinel-cogs.s3.us-west-2.amazonaws.com/a?signature=private"):
            feature = item()
            feature["assets"]["thumbnail"]["href"] = url
            with self.subTest(url=url), patch.object(geo, "_json_request", return_value=feature), \
                    patch.object(geo, "_bytes_request") as download, self.assertRaises(ConnectorError):
                geo.fetch("copernicus", {"mode": "asset", "item_id": "scene-1"})
            download.assert_not_called()
        for change in ({"id": "wrong"}, {"properties": {"storage:requester_pays": True}}):
            feature = item()
            feature.update(change)
            with patch.object(geo, "_json_request", return_value=feature), patch.object(geo, "_bytes_request") as download, self.assertRaises(ConnectorError):
                geo.fetch("copernicus", {"mode": "asset", "item_id": "scene-1"})
            download.assert_not_called()

    def test_landsat_public_sas_is_read_only_identity_bound_and_never_stored(self):
        feature = item("landsat-c2-l2")
        unsigned = "https://landsateuwest.blob.core.windows.net/landsat-c2/example/coastal.TIF"
        feature["assets"] = {"coastal": {"href": unsigned, "type": "image/tiff", "roles": ["data"]}}
        expiry = (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()
        signed = unsigned + "?sp=rl&sig=private-ephemeral-sas"
        with patch.object(geo, "_json_request", side_effect=[feature, {"href": signed, "msft:expiry": expiry}]) as request, \
                patch.object(geo, "_bytes_request", return_value=b"II*\0image-data") as download:
            result = geo.fetch("landsat", {"mode": "asset", "catalog": "planetary_computer", "item_id": "scene-1", "asset": "coastal"})
        self.assertEqual(request.call_args.args[0], "https://planetarycomputer.microsoft.com/api/sas/v1/sign")
        self.assertEqual(request.call_args.args[1], {"href": unsigned})
        self.assertEqual(download.call_args.args[0], signed)
        self.assertFalse(download.call_args.kwargs["image_redirects"])
        self.assertNotIn("private-ephemeral-sas", json.dumps(result))
        self.assertEqual(result["request"]["url"], unsigned)
        for invalid in ("https://evil.example/a?sp=r&sig=secret", unsigned + "?sp=rw&sig=secret", unsigned + "?sp=r&sig=secret"):
            expired = expiry if "sp=rw" in invalid or "evil" in invalid else "2020-01-01T00:00:00Z"
            with patch.object(geo, "_json_request", side_effect=[feature, {"href": invalid, "msft:expiry": expired}]), \
                    patch.object(geo, "_bytes_request") as download, self.assertRaises(ConnectorError):
                geo.fetch("landsat", {"mode": "asset", "catalog": "planetary_computer", "item_id": "scene-1", "asset": "coastal"})
            download.assert_not_called()

    def test_landsat_rendered_preview_is_bound_to_scene_and_selected_rgb_assets(self):
        feature = item("landsat-c2-l2")
        url = "https://planetarycomputer.microsoft.com/api/data/v1/item/preview.png?collection=landsat-c2-l2&item=scene-1&assets=red&assets=green&assets=blue"
        feature["assets"] = {"rendered_preview": {"href": url, "type": "image/png", "roles": ["overview"]}}
        with patch.object(geo, "_json_request", return_value=feature), patch.object(geo, "_bytes_request", return_value=png()) as download:
            result = geo.fetch("landsat", {"mode": "asset", "catalog": "planetary_computer", "item_id": "scene-1", "asset": "rendered_preview"})
        self.assertEqual(download.call_args.args[0], url)
        self.assertTrue(result["records"][0]["preview"])
        feature["assets"]["rendered_preview"]["href"] = url.replace("item=scene-1", "item=other-scene")
        with patch.object(geo, "_json_request", return_value=feature), patch.object(geo, "_bytes_request") as download, self.assertRaises(ConnectorError):
            geo.fetch("landsat", {"mode": "asset", "catalog": "planetary_computer", "item_id": "scene-1", "asset": "rendered_preview"})
        download.assert_not_called()

    def test_nasa_layers_namespace_filter_and_bound(self):
        xml = b'<WMS_Capabilities xmlns="http://www.opengis.net/wms"><Capability><Layer><Layer><Name>MODIS_Terra</Name><Title>Terra</Title><Dimension>2020/2024</Dimension></Layer><Layer><Name>Other</Name></Layer></Layer></Capability></WMS_Capabilities>'
        with patch.object(geo, "_bytes_request", return_value=xml) as request:
            result = geo.fetch("nasa_earthdata", {"mode": "layers", "query": "MODIS", "limit": 1})
        self.assertEqual(result["records"][0]["layer"], "MODIS_Terra")
        self.assertEqual(result["provenance"]["matched_layers"], 1)
        self.assertEqual(request.call_args.args[1]["REQUEST"], "GetCapabilities")

    def test_nasa_map_pixels_and_axis_transform_match_requested_roi(self):
        image = png(32, 16)
        params = {"mode": "image", "layer": "MODIS_Terra", "date": "2024-01-15", "bbox": [-80, 43, -79, 44], "width": 32, "height": 16}
        with patch.object(geo, "_bytes_request", return_value=image) as request:
            result = geo.fetch("nasa_earthdata", params)
        record = result["records"][0]
        self.assertEqual(record["georeferencing"]["gdal_geotransform"], [-80, 1 / 32, 0, 44, 0, -1 / 16])
        self.assertIsNone(record["event_time"])
        self.assertEqual(record["observation_date"], "2024-01-15")
        self.assertEqual(base64.b64decode(json.loads(result["raw"])["image_base64"]), image)
        self.assertEqual(request.call_args.args[1]["SRS"], "EPSG:4326")
        self.assertEqual(request.call_args.args[1]["BBOX"], "-80,43,-79,44")

    def test_nasa_refuses_entities_wrong_images_and_excessive_dimensions(self):
        for raw in (b'<!DOCTYPE x [<!ENTITY a "b">]><WMS_Capabilities/>', b'<html/>'):
            with patch.object(geo, "_bytes_request", return_value=raw), self.assertRaises(ConnectorError):
                geo.fetch("nasa_earthdata", {"mode": "layers"})
        params = {"mode": "image", "layer": "valid", "date": "2024-01-01", "bbox": [0, 0, 1, 1], "width": 16, "height": 16}
        for raw in (b'<ServiceException>Invalid layer</ServiceException>', png(32, 16)):
            with patch.object(geo, "_bytes_request", return_value=raw), self.assertRaises(ConnectorError):
                geo.fetch("nasa_earthdata", params)
        with patch.object(geo, "_bytes_request") as download, self.assertRaises(ConnectorError):
            geo.fetch("nasa_earthdata", {**params, "width": 513})
        download.assert_not_called()

    def test_ckan_catalog_and_rows_keep_dataset_specific_schema(self):
        raw = {"success": True, "result": {"results": [{"id": "dataset-id", "title": "Traffic", "license_id": "open", "resources": [{"id": "resource-id", "format": "CSV", "url": "https://example.gov/traffic.csv"}]}]}}
        with patch.object(geo, "_portal_url", return_value=geo.TORONTO), patch.object(geo, "_json_request", return_value=raw) as request:
            catalog = geo.fetch("municipal_open_data", {"query": "traffic", "limit": 1})
        self.assertEqual(catalog["records"][0]["dataset_id"], "dataset-id")
        self.assertEqual(request.call_args.args[1], {"q": "traffic", "rows": 1, "start": 0})
        raw = {"success": True, "result": {"records": [{"count": 7, "date": "2024-01-01"}], "total": 500}}
        with patch.object(geo, "_portal_url", return_value=geo.TORONTO), patch.object(geo, "_json_request", return_value=raw):
            result = geo.fetch("municipal_open_data", {"mode": "rows", "resource_id": "resource-id", "limit": 1})
        self.assertEqual(result["records"][0]["row"]["count"], 7)
        self.assertIsNone(result["records"][0]["event_time"])
        self.assertIsNone(result["records"][0]["available_at"])

    def test_socrata_query_is_bounded_without_raw_sql_or_auto_pagination(self):
        params = {"platform": "socrata", "mode": "rows", "portal_url": "https://data.example.gov", "resource_id": "abcd-1234", "limit": 2, "offset": 10}
        with patch.object(geo, "_portal_url", return_value=params["portal_url"]), patch.object(geo, "_json_request", return_value=[{"value": 1}]) as request:
            result = geo.fetch("municipal_open_data", params)
        self.assertEqual(request.call_args.args[0], "https://data.example.gov/resource/abcd-1234.json")
        self.assertEqual(request.call_args.args[1], {"$limit": 2, "$offset": 10, "$order": ":id"})
        self.assertEqual(result["records"][0]["resource_id"], "abcd-1234")
        self.assertEqual(request.call_count, 1)

    def test_municipal_private_dns_and_non_origin_urls_rejected(self):
        for url in ("http://example.gov", "https://user:pass@example.gov", "https://example.gov/path", "https://example.gov?q=1"):
            with self.subTest(url=url), patch.object(geo, "_json_request") as request, self.assertRaises(ConnectorError):
                geo.fetch("municipal_open_data", {"portal_url": url})
            request.assert_not_called()
        with patch("quantlab.connectors.socket.getaddrinfo", return_value=[(2, 1, 6, "", ("127.0.0.1", 443))]), \
                patch.object(geo, "_json_request") as request, self.assertRaises(ConnectorError):
            geo.fetch("municipal_open_data", {"portal_url": "https://rebinding.example"})
        request.assert_not_called()

    def test_uspto_key_sent_only_as_header_and_redacted_even_from_object_keys(self):
        key = "private-uspto-key"
        raw = {"patentFileWrapperDataBag": [{"applicationNumberText": "14412875", "applicationMetaData": {"inventionTitle": "Test", key: key, "filingDate": "2014-01-01"}}]}
        with patch.object(geo, "_json_request", return_value=raw) as request:
            result = geo.fetch("uspto", {"query": "applicationMetaData.applicationTypeLabelName:Utility", "limit": 1}, {"api_key": key})
        self.assertEqual(request.call_args.args[2], {"X-API-KEY": key})
        self.assertEqual(request.call_args.args[3]["pagination"], {"offset": 0, "limit": 1})
        self.assertNotIn(key, json.dumps(result))
        self.assertEqual(result["records"][0]["application_number"], "14412875")
        self.assertIsNone(result["records"][0]["event_time"])

    def test_uspto_application_and_authorized_export_have_distinct_origin(self):
        raw = {"patentFileWrapperDataBag": [{"applicationNumberText": "14412875", "applicationMetaData": {"inventionTitle": "Test"}}]}
        with patch.object(geo, "_json_request", return_value=raw) as request:
            fetched = geo.fetch("uspto", {"mode": "application", "application_number": "14412875"}, {"api_key": "test-key"})
        self.assertEqual(request.call_args.args[0], geo.USPTO + "/14412875/meta-data")
        imported = geo.import_uspto_json(json.dumps(raw))
        self.assertEqual(imported["request"]["method"], "IMPORT")
        self.assertFalse(imported["provenance"]["provider_origin_verified"])
        self.assertTrue(fetched["provenance"]["provider_origin_verified"])
        with patch.object(geo, "_json_request") as network:
            via_fetch = geo.fetch("uspto", {"mode": "import", "json_text": json.dumps(raw)})
        network.assert_not_called()
        self.assertFalse(via_fetch["provenance"]["provider_origin_verified"])
        self.assertEqual(via_fetch["request"]["method"], "IMPORT")
        from quantlab import connectors
        with patch.object(connectors, "_request") as network:
            via_dispatch = connectors.fetch("uspto", {"mode": "import", "json_text": json.dumps(raw)}, {})
        network.assert_not_called()
        self.assertEqual(via_dispatch["records"][0]["application_number"], "14412875")

    def test_opensky_oauth_is_ephemeral_and_all_four_clocks_remain_distinct(self):
        state = ["abc123", "TEST   ", "Canada", 1700000000, 1700000005, -79.5, 43.7, 1000, False, 120, 180, -1, None, 1100, "1200", False, 0]
        raw = {"time": 1700000010, "states": [state, ["def456", *state[1:]]]}
        credentials = {"client_id": "private-client-id", "client_secret": "private-client-secret"}
        with patch.object(geo, "_bytes_request", return_value=b'{"access_token":"ephemeral-bearer-token","token_type":"Bearer"}') as token, \
                patch.object(geo, "_json_request", return_value=raw) as request:
            result = geo.fetch("opensky", {"bbox": [-80, 43, -79, 44], "limit": 1}, credentials)
        self.assertEqual(token.call_args.kwargs["form"], {"grant_type": "client_credentials", **credentials})
        self.assertEqual(request.call_args.args[2], {"Authorization": "Bearer ephemeral-bearer-token"})
        record = result["records"][0]
        self.assertNotEqual(record["event_time"], record["last_contact"])
        self.assertNotEqual(record["last_contact"], record["response_time"])
        self.assertNotEqual(record["response_time"], record["retrieved_at"])
        self.assertIsNone(record["available_at"])
        self.assertTrue(result["provenance"]["truncated"])
        public = json.dumps(result)
        for secret in [*credentials.values(), "ephemeral-bearer-token"]:
            self.assertNotIn(secret, public)
        self.assertTrue(any("written agreement" in warning for warning in result["warnings"]))

    def test_opensky_bad_token_or_state_and_unsupported_credentials_fail_safely(self):
        params = {"bbox": [-80, 43, -79, 44]}
        with patch.object(geo, "_bytes_request") as token, patch.object(geo, "_json_request") as request:
            for credentials in ({"client_id": "test"}, {"api_key": "old-key"}, {"client_id": "test", "client_secret": "line\nbreak"}):
                with self.subTest(fields=list(credentials)), self.assertRaises(ConnectorError):
                    geo.fetch("opensky", params, credentials)
        token.assert_not_called()
        request.assert_not_called()
        with patch.object(geo, "_bytes_request", return_value=b'{"error":"invalid_client"}'), patch.object(geo, "_json_request") as request, self.assertRaises(ConnectorError):
            geo.fetch("opensky", params, {"client_id": "test-id", "client_secret": "test-secret"})
        request.assert_not_called()

    def test_opensky_anonymous_current_states_use_no_token_and_refuse_silent_historical_fallback(self):
        raw = {"time": 1700000010, "states": [["abc123", "TEST", "Canada", 1700000000, 1700000005,
            -79.5, 43.7, 1000, False, 120, 180, -1, None, 1100, "1200", False, 0]]}
        with patch.object(geo, "_bytes_request") as token, patch.object(geo, "_json_request", return_value=raw) as request:
            result = geo.fetch("opensky", {"bbox": [-80, 43, -79, 44]}, {})
            self.assertEqual(request.call_args.args[2], {})
            self.assertEqual(result["provenance"]["authentication"], "anonymous_current_states")
        token.assert_not_called()
        with patch.object(geo, "_json_request") as request, self.assertRaisesRegex(ConnectorError, "current states only"):
            geo.fetch("opensky", {"bbox": [-80, 43, -79, 44], "time": 1700000000}, {})
        request.assert_not_called()

    def test_opensky_duplicate_identity_future_clock_and_unknown_position_source_refused(self):
        state = ["abc123", "TEST", "Canada", 1700000000, 1700000005, -79.5, 43.7, 1000, False, 120, 180, -1, None, 1100, "1200", False, 0]
        cases = [[state, state], [[*state[:3], 1700000050, *state[4:]]], [[*state[:16], True]]]
        for states in cases:
            with self.subTest(states=states), patch.object(geo, "_bytes_request", return_value=b'{"access_token":"ephemeral-token"}'), \
                    patch.object(geo, "_json_request", return_value={"time": 1700000010, "states": states}), self.assertRaises(ConnectorError):
                geo.fetch("opensky", {"bbox": [-80, 43, -79, 44]}, {"client_id": "test-id", "client_secret": "test-secret"})

    def test_missing_free_keys_and_extra_credentials_do_not_make_requests(self):
        with patch.object(geo, "_json_request") as request, patch.object(geo, "_bytes_request") as binary:
            for source, params, credentials in (("uspto", {"query": "test"}, {}), ("copernicus", self.search, {"api_key": "unneeded"}),
                                                ("opensky", {"bbox": [-180, -90, 180, 90]}, {"client_id": "id-test", "client_secret": "secret-test"})):
                with self.subTest(source=source), self.assertRaises(ConnectorError):
                    geo.fetch(source, params, credentials)
        request.assert_not_called()
        binary.assert_not_called()

    def test_binary_transport_uses_public_handler_no_proxy_and_size_caps(self):
        response = MagicMock()
        response.__enter__.return_value = response
        response.headers = {"Content-Length": "2000"}
        opener = MagicMock()
        opener.open.return_value = response
        with patch.object(geo.request, "build_opener", return_value=opener) as build, self.assertRaises(ConnectorError):
            geo._bytes_request(geo.GIBS, maximum=1000)
        response.read.assert_not_called()
        self.assertEqual(build.call_args.args[0].proxies, {})
        response.headers = {}
        response.read.return_value = b"x" * 1001
        with patch.object(geo.request, "build_opener", return_value=opener), self.assertRaises(ConnectorError):
            geo._bytes_request(geo.GIBS, maximum=1000)
        response.read.assert_called_once_with(1001)

    def test_binary_transport_closes_forbidden_response_without_retry_or_body_echo(self):
        stream = io.BytesIO(b"private-error-details")
        failed = error.HTTPError(geo.OPENSKY_TOKEN, 403, "Forbidden", {}, stream)
        opener = MagicMock()
        opener.open.side_effect = failed
        with patch.object(geo.request, "build_opener", return_value=opener), self.assertRaisesRegex(ConnectorError, "HTTP 403") as caught:
            geo._bytes_request(geo.OPENSKY_TOKEN, form={"client_secret": "private-secret"})
        self.assertTrue(stream.closed)
        self.assertEqual(opener.open.call_count, 1)
        self.assertNotIn("private", str(caught.exception))

    def test_image_redirects_allow_only_fixed_public_asset_hosts(self):
        for url in ("http://landsatlook.usgs.gov/image", "https://example.com/image", "https://127.0.0.1/image", "https://sentinel-cogs.s3.us-west-2.amazonaws.com/x?token=secret"):
            with self.subTest(url=url), self.assertRaises(ConnectorError):
                geo._ImageRedirect().redirect_request(None, None, 302, "", {}, url)

    def test_overlay_replaces_existing_canonical_sources_with_real_setup_fields(self):
        rows = json.loads((geo.Path(__file__).resolve().parents[1] / "data/free_geospatial_sources.json").read_text())
        self.assertEqual({row["id"] for row in rows}, geo.SOURCE_IDS)
        self.assertTrue(all(row["status"] == "implemented" and row["free_tier"] for row in rows))
        keyed = {row["id"]: [field["name"] for field in row["credential_fields"] if field["required"] or field.get("required_for_api")] for row in rows if row["key_required"]}
        self.assertEqual(keyed, {"uspto": ["api_key"]})
        uspto = next(row for row in rows if row["id"] == "uspto")
        self.assertEqual(uspto["file_import"]["parameter"], "json_text")


if __name__ == "__main__":
    unittest.main()
