"""Provider contracts, units, clocks, bounds and credential redaction."""
import copy
import gzip
import hashlib
import json
from pathlib import Path
import tempfile
import traceback
import unittest
from unittest.mock import patch

from quantlab import environmental_data as env
from quantlab.connectors import ConnectorError


def feature(properties, coordinates=(-77, 39), identifier="record"):
    return {"type": "Feature", "id": identifier, "properties": properties,
            "geometry": None if coordinates is None else {"type": "Point", "coordinates": list(coordinates)}}


def collection(*features, **extra):
    return {"type": "FeatureCollection", "features": list(features), **extra}


STATIONS = '<stations created="2026-12-08T00:00:00UTC"><station id="44013" lat="42.3" lon="-70.7" elev="2" name="Boston" owner="NOAA" type="buoy" met="y"/></stations>'
NDBC = ("#YY MM DD hh mm WDIR WSPD WVHT PRES ATMP WTMP VIS\n"
        "#yr mo dy hr mn degT m/s m hPa degC degC nmi\n"
        "2024 01 01 00 00 999 0.0 99.00 1014.6 -3.0 MM 99.0\n"
        "2024 01 01 00 10 327 5.9 0.58 1014.5 2.8 7.2 10.0\n")


class EnvironmentalTests(unittest.TestCase):
    def test_catalog_is_complete_and_only_firms_requires_a_key(self):
        path = Path(env.__file__).resolve().parents[1] / "data/environmental_sources.json"
        rows = json.loads(path.read_text())
        self.assertEqual({row["id"] for row in rows}, env.SOURCE_IDS)
        self.assertEqual([row["id"] for row in rows if row["key_required"]], ["nasa_firms"])
        for row in rows:
            self.assertEqual(row["status"], "implemented")
            self.assertTrue(row["docs_url"].startswith("https://"))
            self.assertIn("sample_params", row)

    def test_earthquake_keeps_rich_fields_and_revision_is_not_publication(self):
        raw = collection(feature({"time": 1704067200000, "updated": 1710000000000, "mag": 5.2, "magType": "Mw", "tsunami": 0, "felt": 12, "quality": {"review": "manual"}}, (137, 37, 10)))
        with patch.object(env, "_get", return_value=raw) as get:
            result = env.fetch("usgs_earthquakes", {"bbox": [125, 25, 150, 45], "start": "2024-01-01", "end": "2024-01-02", "min_magnitude": 5, "limit": 1})
        query = get.call_args.args[1]
        self.assertEqual(query["minlongitude"], 125)
        self.assertEqual(query["minmagnitude"], 5)
        row = result["records"][0]
        self.assertEqual(row["event_time"], "2024-01-01T00:00:00+00:00")
        self.assertEqual(row["depth_km"], 10)
        self.assertEqual(row["quality"], {"review": "manual"})
        self.assertEqual(row["units"]["mag"], "Mw")
        self.assertIsNone(row["available_at"])
        self.assertNotEqual(row["source_updated_at"], row["known_from"])
        self.assertTrue(result["provenance"]["has_more"])

    def test_water_uses_modern_api_header_key_and_preserves_units_qualifiers_and_old_latest(self):
        raw = collection(feature({"time": "2019-01-01T00:00:00Z", "value": "6.20", "unit_of_measure": "_FNU", "approval_status": "Approved", "qualifier": "P", "monitoring_location_id": "USGS-01646500", "last_modified": "2026-08-08T00:00:00Z"}), links=[{"rel": "next", "href": "http://127.0.0.1/private"}])
        secret = "private-water-key"
        with patch.object(env, "_get", return_value=raw) as get:
            result = env.fetch("usgs_water", {"mode": "latest-continuous", "monitoring_location_id": "USGS-01646500", "parameter_code": "00060"}, {"api_key": secret})
        self.assertEqual(get.call_args.kwargs["headers"], {"X-Api-Key": secret})
        self.assertIn("/ogcapi/v1/collections/latest-continuous/items", get.call_args.args[0])
        row = result["records"][0]
        self.assertEqual(row["value"], 6.2)
        self.assertEqual(row["raw_value"], "6.20")
        self.assertEqual(row["qualifier"], "P")
        self.assertEqual(row["units"]["value"], "_FNU")
        self.assertEqual(row["event_time"], "2019-01-01T00:00:00+00:00")
        self.assertIsNone(row["available_at"])
        self.assertNotIn(secret, json.dumps(result))
        self.assertTrue(result["provenance"]["has_more"])
        self.assertEqual(get.call_count, 1, "untrusted next links are not followed")

    def test_water_daily_date_precision_and_station_metadata_are_distinct(self):
        with patch.object(env, "_get", return_value=collection(feature({"time": "2024-01-01", "value": None, "unit_of_measure": "ft3/s"}))):
            row = env.fetch("usgs_water", {"mode": "daily", "start": "2024-01-01", "end": "2024-01-02"})["records"][0]
        self.assertEqual(row["event_time_precision"], "date")
        self.assertIsNone(row["value"])
        with patch.object(env, "_get", return_value=collection(feature({"monitoring_location_name": "Gauge", "site_type_code": "ST", "drainage_area": 125}))):
            row = env.fetch("usgs_water", {"mode": "monitoring-locations"})["records"][0]
        self.assertIsNone(row["event_time"])
        self.assertEqual(row["drainage_area"], 125)
        with patch.object(env, "_get", return_value=collection(feature({"monitoring_location_name": "3D station"}, (-77, 39, 25)))):
            row = env.fetch("usgs_water", {"mode": "monitoring-locations"})["records"][0]
        self.assertEqual(row["coordinate_z"], 25)
        self.assertNotIn("depth_km", row, "generic GeoJSON Z is not earthquake depth")

    def test_eonet_translates_bbox_and_retains_geometry_history_identity(self):
        raw = {"events": [{"id": "EONET_1", "title": "Fire", "categories": [{"id": "wildfires"}], "sources": [{"id": "EO", "url": "https://example.org/report"}], "closed": None,
                           "geometry": [{"type": "Point", "coordinates": [-120, 40], "date": "2024-01-01T00:00:00Z", "magnitudeValue": 10, "magnitudeUnit": "acres"}, {"type": "Point", "coordinates": [-119, 41], "date": "2024-01-02T00:00:00Z", "magnitudeValue": 20, "magnitudeUnit": "acres"}]}]}
        with patch.object(env, "_get", return_value=raw) as get:
            result = env.fetch("nasa_eonet", {"bbox": [-125, 25, -60, 50], "geometry": "latest", "limit": 2})
        self.assertEqual(get.call_args.args[1]["bbox"], "-125.0,50.0,-60.0,25.0")
        row = result["records"][0]
        self.assertEqual(row["geometry_index"], 1)
        self.assertEqual(row["magnitude_value"], 20)
        self.assertEqual(row["magnitude_unit"], "acres")
        self.assertEqual(row["longitude"], -119)
        self.assertEqual(row["sources"], raw["events"][0]["sources"])
        self.assertIsNone(row["available_at"])

    def test_ndbc_station_bbox_and_scalar_units_missing_codes_are_preserved(self):
        with patch.object(env, "_get", side_effect=[STATIONS, NDBC]):
            result = env.fetch("noaa_ndbc", {"station": "44013", "limit": 10})
        older = result["records"][1]
        self.assertEqual(older["WSPD"], 0, "calm wind is not a missing value")
        self.assertIsNone(older["WDIR"])
        self.assertIsNone(older["WVHT"])
        self.assertIsNone(older["WTMP"])
        self.assertEqual(older["ATMP"], -3)
        self.assertEqual(older["units"]["ATMP"], "degC")
        self.assertEqual(older["latitude"], 42.3)
        self.assertIsNone(older["available_at"])
        with patch.object(env, "_get", return_value=STATIONS):
            self.assertEqual(env.fetch("noaa_ndbc", {"mode": "stations", "bbox": [0, 0, 1, 1]})["records"], [])

    def test_ndbc_annual_gzip_dates_and_current_position_basis_are_explicit(self):
        with patch.object(env, "_get", return_value=STATIONS), patch("quantlab.free_geospatial_data._bytes_request", return_value=gzip.compress(NDBC.encode())) as get:
            result = env.fetch("noaa_ndbc", {"mode": "history", "station": "44013", "year": 2024, "start": "2024-01-01", "end": "2024-01-01", "limit": 1})
        self.assertTrue(get.call_args.args[0].endswith("/44013h2024.txt.gz"))
        self.assertEqual(result["records"][0]["position_basis"], "current_station_index_not_historical_position")
        self.assertTrue(result["provenance"]["has_more"])
        with patch.object(env, "_get", return_value=STATIONS), patch("quantlab.free_geospatial_data._bytes_request", return_value=gzip.compress(NDBC.encode())), patch.object(env, "MAX_BYTES", 20):
            with self.assertRaisesRegex(ConnectorError, "Decompressed"):
                env.fetch("noaa_ndbc", {"mode": "history", "station": "44013", "year": 2024})

    def test_xml_entities_and_bad_measurement_rows_are_rejected(self):
        with patch.object(env, "_get", return_value='<!DOCTYPE x [<!ENTITY y SYSTEM "file:///private">]><stations/>'):
            with self.assertRaisesRegex(ConnectorError, "declarations"):
                env.fetch("noaa_ndbc", {"mode": "stations"})
        with patch.object(env, "_get", side_effect=[STATIONS, NDBC + "2024 01 bad\n"]):
            with self.assertRaises(ConnectorError):
                env.fetch("noaa_ndbc", {"station": "44013"})

    def test_nhc_current_preserves_advisory_fields_and_empty_inventory_is_valid(self):
        storm = {"id": "ep012024", "name": "Storm", "latitudeNumeric": 17, "longitudeNumeric": -110, "intensity": "25", "pressure": "1008", "lastUpdate": "2024-01-01T00:00:00Z", "forecastTrack": {"issuance": "2024-01-01T00:00:00Z", "zipFile": "https://www.nhc.noaa.gov/gis/example.zip"}}
        with patch.object(env, "_get", return_value={"activeStorms": [storm]}) as get:
            result = env.fetch("noaa_nhc", {"mode": "current"})
        row = result["records"][0]
        self.assertEqual(row["maximum_wind_kts"], 25)
        self.assertEqual(row["storm_id"], "EP012024")
        self.assertEqual(row["forecastTrack"], storm["forecastTrack"])
        self.assertIsNone(row["available_at"])
        self.assertEqual(get.call_count, 1, "GIS links are not followed automatically")
        with patch.object(env, "_get", return_value={"activeStorms": []}):
            self.assertEqual(env.fetch("noaa_nhc")["records"], [])

    def test_nhc_archive_discovers_exact_official_link_and_parses_wind_radii(self):
        href = '/data/hurdat/hurdat2-1851-2025-092326.txt'
        data = 'AL012024, NAME, 1,\n20240101, 0600, L, HU, 30.0N, 80.0W, 80, -999, 10, 20, 30, 40, 5, 6, 7, 8, 0, 0, 0, 0, 12,\n'
        with patch.object(env, "_get", side_effect=['<a href="'+href+'">archive</a><a href="https://private.example/hurdat.txt">ignored</a>', data]) as get:
            result = env.fetch("noaa_nhc", {"mode": "history", "start": "2024-01-01", "end": "2024-01-02", "storm_id": "AL012024"})
        self.assertEqual(get.call_args.args[0], "https://www.nhc.noaa.gov" + href)
        row = result["records"][0]
        self.assertEqual(row["wind_radius_34kt_nw_nm"], 40)
        self.assertEqual(row["maximum_wind_radius_nm"], 12)
        self.assertIsNone(row["minimum_pressure_hpa"])
        self.assertEqual(row["longitude"], -80)
        with patch.object(env, "_get", return_value='<a href="https://other.example/archive.txt">bad</a>'):
            with self.assertRaisesRegex(ConnectorError, "archive link"):
                env.fetch("noaa_nhc", {"mode": "history", "start": "2024-01-01", "end": "2024-01-02"})

    def test_nws_sent_is_explicit_publication_and_active_limit_is_local(self):
        alert = feature({"sent": "2024-01-01T00:00:00-05:00", "onset": "2024-01-01T08:00:00Z", "severity": "Severe", "headline": "Warning", "instruction": "Shelter", "geocode": {"UGC": ["CAZ001"]}}, None)
        with patch.object(env, "_get", return_value=collection(alert, alert)) as get:
            result = env.fetch("nws_alerts", {"area": "CA", "limit": 1})
        self.assertNotIn("limit", get.call_args.args[1])
        row = result["records"][0]
        self.assertEqual(row["available_at"], "2024-01-01T05:00:00+00:00")
        self.assertEqual(row["event_time"], "2024-01-01T08:00:00+00:00")
        self.assertEqual(row["instruction"], "Shelter")
        self.assertTrue(result["provenance"]["has_more"])
        with patch.object(env, "_get", return_value=collection(alert)):
            result = env.fetch("nws_alerts", {"bbox": [-125, 25, -60, 50]})
        self.assertEqual(result["records"], [])
        self.assertIn("1 alerts without geometry", " ".join(result["warnings"]))
        with self.assertRaisesRegex(ConnectorError, "seven days"):
            env.fetch("nws_alerts", {"mode": "history", "start": "2020-01-01", "end": "2020-01-02"})

    def test_firms_full_fields_units_filters_and_path_key_are_redacted(self):
        secret = "private-map-key-12345"
        data = 'latitude,longitude,bright_ti4,scan,track,acq_date,acq_time,satellite,instrument,confidence,version,bright_ti5,frp,daynight\n40,-120,340.1,0.4,0.5,2024-01-01,5,N20,VIIRS,n,2.0NRT,290,8.5,D\n'
        with patch.object(env, "_get", return_value=data) as get:
            result = env.fetch("nasa_firms", {"bbox": [-125, 30, -110, 45], "day_range": 1, "confidence": "n,h", "min_frp": 1}, {"map_key": secret})
        self.assertIn(secret, get.call_args.args[0])
        self.assertNotIn(secret, json.dumps(result))
        self.assertIn("[REDACTED]", result["request"]["url"])
        row = result["records"][0]
        self.assertEqual(row["event_time"], "2024-01-01T00:05:00+00:00")
        self.assertEqual(row["frp"], 8.5)
        self.assertEqual(row["bright_ti4"], 340.1)
        self.assertEqual(row["confidence"], "n")
        self.assertEqual(row["units"]["frp"], "MW")
        self.assertIsNone(row["available_at"])
        with patch.object(env, "_get", side_effect=ConnectorError("request /" + secret + "/ failed")):
            with self.assertRaises(ConnectorError) as caught:
                env.fetch("nasa_firms", {"bbox": [-125, 30, -110, 45]}, {"map_key": secret})
        self.assertNotIn(secret, "".join(traceback.format_exception(caught.exception)))

    def test_firms_missing_key_bad_product_and_nonfinite_values_are_not_accepted(self):
        with self.assertRaisesRegex(ConnectorError, "MAP_KEY"):
            env.fetch("nasa_firms", {"bbox": [-125, 30, -110, 45]})
        with patch.object(env, "_get") as get:
            with self.assertRaises(ConnectorError):
                env.fetch("nasa_firms", {"source": "https://private", "bbox": [-125, 30, -110, 45]}, {"map_key": "mock-secret-key"})
            get.assert_not_called()
        with patch.object(env, "_get", return_value='Invalid MAP_KEY private-key-123'):
            with self.assertRaises(ConnectorError) as caught:
                env.fetch("nasa_firms", {"bbox": [-125, 30, -110, 45]}, {"map_key": "private-key-123"})
        self.assertNotIn("private-key-123", str(caught.exception))

    def test_open_meteo_units_parallel_arrays_and_nulls_remain_source_values(self):
        raw = {"latitude": 43.65, "longitude": -79.38, "elevation": 120, "utc_offset_seconds": 0,
               "hourly_units": {"temperature_2m": "°C", "precipitation": "mm"}, "hourly": {"time": ["2024-01-01T00:00", "2024-01-01T01:00"], "temperature_2m": [-2, None], "precipitation": [0, 1.2]}}
        with patch.object(env, "_get", return_value=raw) as get:
            result = env.fetch("open_meteo", {"mode": "archive", "latitude": 43.65, "longitude": -79.38, "start": "2024-01-01", "end": "2024-01-02", "hourly": ["temperature_2m", "precipitation"]})
        self.assertIn("archive-api.open-meteo.com", get.call_args.args[0])
        self.assertEqual(get.call_args.args[1]["timezone"], "UTC")
        self.assertIsNone(result["records"][1]["temperature_2m"])
        self.assertEqual(result["records"][0]["weather_kind"], "reanalysis")
        self.assertEqual(result["records"][0]["units"]["temperature_2m"], "°C")
        self.assertIsNone(result["records"][0]["available_at"])
        bad = copy.deepcopy(raw)
        bad["hourly"]["precipitation"] = [0]
        with patch.object(env, "_get", return_value=bad):
            with self.assertRaisesRegex(ConnectorError, "arrays"):
                env.fetch("open_meteo", {"latitude": 43, "longitude": -79})

    def test_open_meteo_grid_daily_dates_and_input_objects_are_not_mutated(self):
        params = {"locations": [[43, -79], [44, -80]], "daily": ["temperature_2m_max"], "limit": 1}
        before = json.dumps(params)
        raw = {"latitude": 43, "longitude": -79, "utc_offset_seconds": 0, "hourly": {"time": []}, "daily_units": {"temperature_2m_max": "°C"}, "daily": {"time": ["2026-12-08"], "temperature_2m_max": [3]}}
        with patch.object(env, "_get", return_value=[raw, raw]):
            result = env.fetch("open_meteo", params)
        self.assertEqual(json.dumps(params), before)
        self.assertEqual(result["records"][0]["event_time_precision"], "date")
        self.assertTrue(result["provenance"]["has_more"])
        with patch.object(env, "_get", return_value=raw) as get:
            env.fetch("open_meteo", {"bbox": [-80, 43, -79, 44], "grid_size": 3})
        self.assertEqual(len(get.call_args.args[1]["latitude"].split(",")), 9)

    def test_invalid_bounds_dates_unknown_keys_and_urls_fail_before_transport(self):
        cases = [("usgs_earthquakes", {"bbox": [0, 0, 0, 1]}), ("usgs_water", {"mode": "../private"}),
                 ("nasa_eonet", {"start": "2024-02-30", "end": "2024-03-01"}), ("noaa_ndbc", {"station": "../etc"}),
                 ("noaa_nhc", {"mode": "history", "basin": "all", "start": "2024-01-01", "end": "2024-01-02"}),
                 ("nws_alerts", {"point": [91, 0]}), ("open_meteo", {"locations": [[False, 0]]})]
        for source, params in cases:
            with self.subTest(source=source), patch.object(env, "_get") as get:
                with self.assertRaises(ConnectorError):
                    env.fetch(source, params)
                get.assert_not_called()
        for source in env.SOURCE_IDS:
            with self.subTest(source=source), patch.object(env, "_get") as get:
                with self.assertRaises(ConnectorError):
                    env.fetch(source, {"url": "http://127.0.0.1/private"})
                get.assert_not_called()

    def test_connector_dispatch_and_store_receipt_module_identity(self):
        from quantlab import connectors
        with patch.object(env, "_get", return_value=collection()):
            result = connectors.fetch("usgs_earthquakes", {"limit": 2})
        self.assertEqual(result["source_id"], "usgs_earthquakes")
        self.assertFalse(result["provenance"]["complete_archive"])
        self.assertEqual(result["provenance"]["module_hashes"]["environmental_data.py"], hashlib.sha256(Path(env.__file__).read_bytes()).hexdigest())

    def test_validated_empty_flag_only_follows_successful_provider_schema(self):
        cases = [("usgs_earthquakes", {}, collection()), ("usgs_water", {}, collection()),
                 ("nasa_eonet", {}, {"events": []}), ("noaa_ndbc", {"mode": "stations"}, '<stations count="0"/>'),
                 ("noaa_nhc", {}, {"activeStorms": []}), ("nws_alerts", {}, collection()),
                 ("nasa_firms", {"bbox": [-125, 30, -110, 45]}, 'latitude,longitude,acq_date,acq_time\n'),
                 ("open_meteo", {"latitude": 43, "longitude": -79}, {"utc_offset_seconds": 0, "hourly": {"time": []}})]
        for source, params, raw in cases:
            credentials = {"map_key": "mock-private-map-key"} if source == "nasa_firms" else {}
            with self.subTest(source=source), patch.object(env, "_get", return_value=raw):
                result = env.fetch(source, params, credentials)
                self.assertEqual(result["records"], [])
                self.assertTrue(result["provenance"]["schema_validated"])
                self.assertTrue(result["provenance"]["validated_empty_response"])
            with self.subTest(source=source, invalid=True), patch.object(env, "_get", return_value={}):
                with self.assertRaises(ConnectorError):
                    env.fetch(source, params, credentials)

    def test_service_setup_ingestion_and_raw_dataset_retain_environmental_fields(self):
        from quantlab.service import Service

        raw = collection(feature({"sent": "2024-01-01T00:00:00Z", "onset": "2024-01-01T01:00:00Z", "severity": "Severe", "headline": "Source warning", "parameters": {"windGust": ["50 MPH"]}}))
        root = Path(env.__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory(prefix='environmental-test-', dir=root / 'build') as home:
            service = Service(home)
            service.save_connection({"source_id": "nws_alerts", "credentials": {}, "entitlement": {"personal_use": True, "storage": True, "display": True, "redistribution": False}})
            with patch.object(env, "_get", return_value=raw):
                metadata = service.fetch({"source_id": "nws_alerts", "params": {"area": "CA", "limit": 1}})
            saved = service.store.dataset_raw(metadata["id"])
            self.assertEqual(saved["raw"], raw)
            row = service.store.dataset(metadata["id"])["records"][0]
            self.assertEqual(row["parameters"], {"windGust": ["50 MPH"]})
            self.assertEqual(row["available_at"], "2024-01-01T00:00:00+00:00")
            self.assertEqual(metadata["provenance"]["module_hashes"]["environmental_data.py"], hashlib.sha256(Path(env.__file__).read_bytes()).hexdigest())

    def test_service_retains_verified_no_active_storms_as_zero_rows(self):
        from quantlab.service import Service

        root = Path(env.__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory(prefix='environmental-empty-test-', dir=root / 'build') as home:
            service = Service(home)
            service.save_connection({"source_id": "noaa_nhc", "credentials": {}, "entitlement": {"personal_use": True, "storage": True, "display": True}})
            with patch.object(env, "_get", return_value={"activeStorms": []}):
                metadata = service.fetch({"source_id": "noaa_nhc", "params": {"mode": "current"}})
            self.assertEqual(metadata["count"], 0)
            self.assertEqual(service.store.dataset(metadata["id"])["records"], [])
            self.assertEqual(service.store.dataset_raw(metadata["id"])["raw"], {"activeStorms": []})


if __name__ == '__main__':
    unittest.main()
