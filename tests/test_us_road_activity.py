import json
from pathlib import Path
import unittest
from unittest.mock import patch

from quantlab import us_road_activity as road
from quantlab.connectors import ConnectorError


def section(identifier=10, **changes):
    return {"shapeid": str(identifier), "stateid": "36", "year_record": "2024", "aadt": "51960",
            "aadt_single_unit": "120", "aadt_combination": "80", "route_id": "route-1", "routename": "Fixture road",
            "begin_point": "0.1", "end_point": "0.2", "sectionlength": "0.1", "aadt_d": "2024-01-01T00:00:00.000",
            "line": {"type": "LineString", "coordinates": [[-74.0102, 40.7018], [-74.0090, 40.7022]]}, **changes}


def catalog():
    columns = [{"fieldName": name, "name": name, "description": "Fixture only",
                "dataTypeName": "line" if name == "line" else "text" if name in {"route_id", "routename", "aadt_d"} else "number"}
               for name in section()]
    return {"id": road.DATASET_ID, "name": "HPMS Spatial All Sections - 2024", "licenseId": "USGOV_WORKS", "columns": columns}


class RoadActivityTests(unittest.TestCase):
    def call(self, rows=None, params=None, metadata=None):
        with patch.object(road, "_json", side_effect=[catalog() if metadata is None else metadata, [section()] if rows is None else rows]) as network:
            result = road.fetch(road.SOURCE_ID, {"state_fips": "36", **(params or {})})
        return result, network

    def test_official_query_keeps_annual_units_raw_attributes_and_unknown_publication(self):
        result, network = self.call(params={"bbox": [-74.01, 40.7, -74, 40.71], "limit": 1})
        self.assertEqual(network.call_args_list[0].args[0], road.METADATA_URL)
        self.assertEqual(network.call_args.args[0], road.URL)
        query = network.call_args.args[1]
        self.assertEqual(query["$limit"], 2)
        self.assertEqual(query["$order"], "shapeid ASC")
        self.assertIn("stateid = 36", query["$where"])
        self.assertIn("intersects(line, 'POLYGON", query["$where"])
        row = result["records"][0]
        self.assertEqual(row["reported_year"], 2024)
        self.assertEqual(row["aadt_vehicles_per_day"], 51960)
        self.assertEqual(row["single_unit_truck_and_bus_aadt_per_day"], 120)
        self.assertEqual(row["combination_truck_aadt_per_day"], 80)
        self.assertEqual(row["unit"], "vehicles/day")
        self.assertIsNone(row["event_time"])
        self.assertIsNone(row["available_at"])
        self.assertEqual(row["known_from"], result["fetched_at"])
        self.assertEqual(row["source_attributes"], section())
        self.assertEqual(result["raw"]["observations"], [section()])
        self.assertEqual(result["raw"]["catalog_metadata"], catalog())
        self.assertIn("not live traffic", " ".join(result["warnings"]))
        self.assertIn("Do not sum", " ".join(result["warnings"]))

    def test_lookahead_and_offsets_reach_each_section_once_without_claiming_total(self):
        source = [section(i) for i in range(10, 17)]
        def respond(url, query=None):
            if url == road.METADATA_URL:
                return catalog()
            return source[query["$offset"]:query["$offset"] + query["$limit"]]
        offset, identifiers, pages = 0, [], []
        with patch.object(road, "_json", side_effect=respond):
            while True:
                result = road.fetch(road.SOURCE_ID, {"state_fips": 36, "limit": 2, "offset": offset})
                pages.append(result)
                identifiers.extend(row["source_section_id"] for row in result["records"])
                self.assertIsNone(result["provenance"]["total_matching_sections"])
                offset = result["provenance"]["next_offset"]
                if offset is None:
                    break
        self.assertEqual(identifiers, [str(i) for i in range(10, 17)])
        self.assertEqual([len(page["records"]) for page in pages], [2, 2, 2, 1])
        self.assertTrue(all(page["provenance"]["has_more"] for page in pages[:-1]))
        self.assertFalse(pages[-1]["provenance"]["truncated"])
        self.assertEqual(len(pages[0]["raw"]["observations"]), 3)

    def test_missing_counts_stay_null_and_reported_zero_is_not_filled_or_discarded(self):
        item = section(aadt=None, aadt_single_unit="0")
        item.pop("aadt_combination")
        result, _ = self.call(rows=[item])
        row = result["records"][0]
        self.assertIsNone(row["aadt_vehicles_per_day"])
        self.assertEqual(row["single_unit_truck_and_bus_aadt_per_day"], 0)
        self.assertIsNone(row["combination_truck_aadt_per_day"])
        self.assertIn("zeros are not independently verified", " ".join(result["warnings"]))

    def test_bbox_only_and_crossing_segment_are_valid_but_wholly_outside_is_not(self):
        params = {"bbox": [-74.01, 40.7, -74, 40.71]}
        with patch.object(road, "_json", side_effect=[catalog(), [section()]]):
            result = road.fetch(road.SOURCE_ID, params)
        self.assertEqual(result["records"][0]["state_fips"], "36")
        self.assertNotIn("stateid", result["request"]["params"]["$where"])
        outside = section(line={"type": "LineString", "coordinates": [[-80, 40], [-79, 41]]})
        with patch.object(road, "_json", side_effect=[catalog(), [outside]]), self.assertRaisesRegex(ConnectorError, "outside"):
            road.fetch(road.SOURCE_ID, params)

    def test_geometry_can_be_unknown_without_a_bbox_and_multiline_is_retained(self):
        result, _ = self.call(rows=[section(line=None)])
        self.assertIsNone(result["records"][0]["geometry"])
        geometry = {"type": "MultiLineString", "coordinates": [[[1, 2], [3, 4]], [[5, 6], [7, 8]]]}
        result, _ = self.call(rows=[section(line=geometry)])
        self.assertEqual(result["records"][0]["geometry"], geometry)

    def test_invalid_region_paging_credentials_and_url_parameters_fail_before_network(self):
        cases = [{}, {"state_fips": "36 OR 1=1"}, {"state_fips": True}, {"state_fips": "03"},
                 {"state_fips": "36", "limit": True}, {"state_fips": "36", "limit": 1001},
                 {"state_fips": "36", "offset": -1}, {"state_fips": "36", "offset": "0"},
                 {"bbox": [-180, -90, 180, 90]}, {"bbox": [-74, 40, -75, 41]},
                 {"state_fips": "36", "mode": "live"}, {"state_fips": "36", "url": "https://invalid"}]
        with patch.object(road, "_json") as network:
            for params in cases:
                with self.subTest(params=params), self.assertRaises(ConnectorError):
                    road.fetch(road.SOURCE_ID, params)
            with self.assertRaises(ConnectorError):
                road.fetch(road.SOURCE_ID, {"state_fips": "36"}, {"api_key": "must-not-be-sent"})
        network.assert_not_called()

    def test_wrong_catalog_identity_license_types_and_duplicate_fields_reject(self):
        versions = [None, {**catalog(), "id": "wrong"}, {**catalog(), "licenseId": "unknown"}]
        wrong_type = catalog(); wrong_type["columns"][0]["dataTypeName"] = "text"; versions.append(wrong_type)
        duplicate = catalog(); duplicate["columns"].append(duplicate["columns"][0]); versions.append(duplicate)
        for metadata in versions:
            with self.subTest(metadata_type=type(metadata).__name__), patch.object(road, "_json", return_value=metadata), self.assertRaises(ConnectorError):
                road.fetch(road.SOURCE_ID, {"state_fips": "36"})

    def test_bad_numeric_source_identity_year_state_and_order_reject(self):
        variants = [section(aadt=True), section(aadt="NaN"), section(aadt="-1"), section(aadt="1.5"),
                    section(shapeid="wrong"), section(year_record="2023"), section(stateid="06"),
                    section(begin_point="2", end_point="1"), section(sectionlength="-0.2")]
        for item in variants:
            with self.subTest(fields=item), self.assertRaises(ConnectorError):
                self.call(rows=[item])
        for rows in ([section(10), section(10)], [section(11), section(10)]):
            with self.assertRaises(ConnectorError):
                self.call(rows=rows)

    def test_invalid_geometry_schema_coordinates_and_position_budget_reject(self):
        geometries = [{"type": "Point", "coordinates": [1, 2]}, {"type": "LineString", "coordinates": [[1, 2]]},
                      {"type": "LineString", "coordinates": [[True, 2], [3, 4]]},
                      {"type": "LineString", "coordinates": [[181, 2], [3, 4]]},
                      {"type": "LineString", "coordinates": [[float("inf"), 2], [3, 4]]},
                      {"type": "MultiLineString", "coordinates": []}]
        for geometry in geometries:
            with self.subTest(geometry=geometry), self.assertRaises(ConnectorError):
                self.call(rows=[section(line=geometry)])
        with patch.object(road, "MAX_COORDINATES", 2), self.assertRaisesRegex(ConnectorError, "positions"):
            self.call(rows=[section(line={"type": "LineString", "coordinates": [[1, 2], [2, 3], [3, 4]]})])

    def test_provider_error_oversize_unknown_attribute_and_empty_result_are_honest(self):
        for raw in ({"error": "quota"}, [section(i) for i in range(10, 14)], [section(unknown_field="unexpected")]):
            with self.subTest(raw_type=type(raw).__name__), self.assertRaises(ConnectorError):
                self.call(rows=raw, params={"limit": 2})
        result, _ = self.call(rows=[])
        self.assertEqual(result["records"], [])
        self.assertFalse(result["provenance"]["has_more"])
        self.assertIsNone(result["provenance"]["next_offset"])

    def test_invalid_json_is_bounded_and_no_nonfinite_values_are_accepted(self):
        for raw in (b'{"value":NaN}', b'{"incomplete":', b'\xff'):
            with patch.object(road, "_bytes_request", return_value=raw) as network, self.assertRaises(ConnectorError):
                road._json(road.URL, {"$limit": 1})
            self.assertEqual(network.call_args.kwargs["maximum"], road.MAX_BYTES)

    def test_catalog_exposes_keyless_annual_scope_and_bounded_sample(self):
        definition = json.loads((Path(__file__).resolve().parents[1] / "data/us_road_activity_sources.json").read_text(encoding="utf-8"))[0]
        self.assertEqual(definition["id"], road.SOURCE_ID)
        self.assertEqual(definition["credential_fields"], [])
        self.assertTrue(definition["free_tier"])
        self.assertFalse(definition["key_required"])
        self.assertIn("not live", definition["update_frequency"])
        self.assertIn("truck counts include buses", definition["limitations"])
        self.assertLessEqual(definition["sample_params"]["limit"], 1000)


if __name__ == "__main__":
    unittest.main()
