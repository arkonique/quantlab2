"""Satellite identity, calibration, bounded AOI and NASA metadata contracts."""
import base64
import copy
import json
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import patch

from quantlab import satellite_data as sat
from quantlab.connectors import ConnectorError
from tests.test_free_geospatial_data import png


def tiff(width=16, height=16, bands=2, bits=16, bbox=(-80, 43, -79, 44), tie_i=0, bad_block=False):
    west, south, east, north = bbox
    entries = {256: (4, [width]), 257: (4, [height]), 258: (3, [bits] * bands), 259: (3, [1]), 262: (3, [1]),
               273: (4, [0]), 277: (3, [bands]), 278: (4, [height]), 279: (4, [width * height * bands * bits // 8]),
               338: (3, [2]), 339: (3, [3 if bits == 64 else 1] * bands),
               33550: (12, [(east - west) / width, (north - south) / height, 0]),
               33922: (12, [tie_i, 1, 0, west + tie_i * (east - west) / width, north - (north - south) / height, 0]),
               34735: (3, [1, 1, 0, 2, 1025, 0, 1, 1, 2048, 0, 1, 4326])}
    fields = {3: 'H', 4: 'I', 12: 'd'}
    directory_end = 8 + 2 + len(entries) * 12 + 4
    tail, rows = bytearray(), []
    for tag, (kind, values) in sorted(entries.items()):
        encoded = struct.pack('<' + fields[kind] * len(values), *values)
        if len(encoded) > 4:
            location = directory_end + len(tail)
            tail += encoded
            pointer = struct.pack('<I', location)
        else:
            pointer = encoded.ljust(4, b'\0')
        rows.append((tag, struct.pack('<HHI', tag, kind, len(values)) + pointer))
    pixel_offset = directory_end + len(tail)
    rows = [data[:8] + struct.pack('<I', pixel_offset + (100000 if bad_block else 0)) if tag == 273 else data for tag, data in rows]
    return b'II*\0' + struct.pack('<I', 8) + struct.pack('<H', len(entries)) + b''.join(rows) + b'\0' * 4 + bytes(tail) + bytes(width * height * bands * bits // 8)


def scene():
    return {"type": "Feature", "id": "scene-1", "collection": "sentinel-2-l2a", "bbox": [-81, 42, -78, 45],
            "geometry": {"type": "Polygon", "coordinates": [[[-81, 42], [-78, 42], [-78, 45], [-81, 45], [-81, 42]]]},
            "properties": {"datetime": "2024-07-29T16:08:29Z", "s2:product_uri": "product.SAFE", "eo:cloud_cover": 3.1, "updated": "2026-01-01T00:00:00Z"},
            "assets": {"B04": {"roles": ["data"], "gsd": 10, "eo:bands": [{"common_name": "red"}]}, "B08": {"roles": ["data"], "gsd": 10},
                       "visual": {"roles": ["visual"]}, "product-metadata": {"href": "https://sentinel2l2a01.blob.core.windows.net/sentinel2-l2/product.SAFE/MTD_MSIL2A.xml"}}}


XML = b'<Product><PRODUCT_URI>product.SAFE</PRODUCT_URI><BOA_QUANTIFICATION_VALUE>10000</BOA_QUANTIFICATION_VALUE><BOA_ADD_OFFSET band_id="3">-1000</BOA_ADD_OFFSET><Spectral_Information bandId="3" physicalBand="B4"/></Product>'
SIGNED = {'href': scene()['assets']['product-metadata']['href']+'?sig=private-ephemeral-signature&sp=r', 'msft:expiry': '2099-01-01T00:00:00Z'}
INFO = {'B04': {'count': 1, 'dtype': 'uint16', 'scales': [1], 'offsets': [0]}, 'B08': {'count': 1, 'dtype': 'uint16'}}
CAPABILITIES = b'''<WMS_Capabilities><Capability><Layer><CRS>EPSG:4326</CRS><Layer><Name>Night</Name><Title>Night lights</Title><Abstract>Rendered radiance colors</Abstract><Dimension name="time" default="2016-01-01" nearestValue="1">2012-01-01/2012-01-01/P1Y,2016-01-01/2016-01-01/P1Y</Dimension><Style><Name>default</Name><Title>Browse colors</Title></Style></Layer><Layer><Name>Daily</Name><Dimension name="time">2024-01-01/2024-01-03/P1D,2024-01-06/2024-01-09/P1D</Dimension></Layer></Layer></Capability></WMS_Capabilities>'''


class SatelliteTests(unittest.TestCase):
    def test_dispatch_scope_preserves_legacy_gibs_modes_and_catalog_has_real_interfaces(self):
        self.assertTrue(sat.supports('planetary_computer', {}))
        self.assertTrue(sat.supports('nasa_cmr', {}))
        self.assertTrue(sat.supports('nasa_earthdata', {'mode': 'gibs_image'}))
        self.assertFalse(sat.supports('nasa_earthdata', {'mode': 'image'}))
        rows = json.loads((Path(sat.__file__).resolve().parents[1] / 'data/satellite_sources.json').read_text())
        self.assertEqual({row['id'] for row in rows}, sat.SOURCE_IDS)
        self.assertTrue(all(row.get('source') and row.get('research_use') for row in rows))

    def test_scene_search_preserves_assets_acquisition_and_unknown_publication(self):
        raw = {'type': 'FeatureCollection', 'features': [scene()], 'links': [{'rel': 'next', 'href': 'http://127.0.0.1/private'}]}
        with patch.object(sat, '_json_request', return_value=raw) as get:
            result = sat.fetch('planetary_computer', {'bbox': [-80, 43, -79, 44], 'start': '2024-06-01', 'end': '2024-08-01', 'max_cloud_cover': 10})
        self.assertEqual(json.loads(get.call_args.args[1]['query']), {'eo:cloud_cover': {'lte': 10}})
        row = result['records'][0]
        self.assertEqual(row['assets']['B04']['gsd'], 10)
        self.assertEqual(row['event_time'], '2024-07-29T16:08:29+00:00')
        self.assertIsNone(row['available_at'])
        self.assertTrue(result['provenance']['has_more'])
        self.assertEqual(get.call_count, 1)

    def test_exact_item_identity_cannot_be_substituted(self):
        with patch.object(sat, '_json_request', return_value=scene()):
            with self.assertRaisesRegex(ConnectorError, 'different'):
                sat.fetch('planetary_computer', {'mode': 'item', 'item_id': 'wrong'})

    def test_tiff_metadata_uses_returned_nonzero_tiepoints_and_bounded_pixel_blocks(self):
        info = sat._tiff_info(tiff(tie_i=2))
        self.assertEqual(info['width'], 16)
        self.assertEqual(info['samples_per_pixel'], 2)
        self.assertEqual(info['bbox'], [-80, 43, -79, 44])
        self.assertEqual(info['georeferencing']['gdal_geotransform'], [-80, 1/16, 0, 44, 0, -1/16])
        self.assertEqual(info['extra_samples'], [2])
        with self.assertRaisesRegex(ConnectorError, 'pixel blocks'):
            sat._tiff_info(tiff(bad_block=True))
        with self.assertRaises(ConnectorError):
            sat._tiff_info(b'not TIFF')

    def test_raw_aoi_preserves_bands_mask_scene_and_exact_tiff_bytes(self):
        image = tiff(bands=3)
        with patch.object(sat, '_json_request', side_effect=[scene(), INFO]), patch.object(sat, '_bytes_request', return_value=image) as download:
            result = sat.fetch('planetary_computer', {'mode': 'aoi', 'item_id': 'scene-1', 'assets': ['B04', 'B08'], 'bbox': [-80, 43, -79, 44], 'width': 16, 'height': 16})
        row = result['records'][0]
        self.assertEqual(row['assets'], ['B04', 'B08'])
        self.assertEqual(row['mask_band'], 3)
        self.assertEqual(row['data_kind'], 'stored_numeric_band_values')
        self.assertIsNone(row['calibration'])
        self.assertEqual(result['request']['params']['assets'], ['B04', 'B08'])
        self.assertEqual(base64.b64decode(result['raw']['image_base64']), image)
        self.assertEqual([value for key, value in download.call_args.args[1] if key == 'assets'], ['B04', 'B08'])
        self.assertNotIn('rescale', dict(download.call_args.args[1]))

    def test_reflectance_expression_is_derived_from_exact_product_xml_and_no_signature_is_retained(self):
        with patch.object(sat, '_json_request', side_effect=[scene(), INFO, SIGNED]), patch.object(sat, '_bytes_request', side_effect=[XML, tiff(bits=64)]) as download:
            result = sat.fetch('planetary_computer', {'mode': 'aoi', 'item_id': 'scene-1', 'assets': ['B04'], 'bbox': [-80, 43, -79, 44], 'width': 16, 'height': 16, 'calibration': 'reflectance'})
        calibration = result['records'][0]['calibration']
        self.assertEqual(calibration['quantification_value'], 10000)
        self.assertEqual(calibration['add_offset_dn'], -1000)
        self.assertEqual(calibration['offset'], -.1)
        self.assertEqual(dict(download.call_args.args[1])['expression'], '(B04+(-1000))/10000')
        self.assertEqual(result['records'][0]['data_kind'], 'bottom_of_atmosphere_reflectance')
        self.assertNotIn('private-ephemeral-signature', json.dumps(result))
        self.assertEqual(result['raw']['calibration_xml'], XML.decode())

    def test_wrong_product_missing_offset_or_nonread_signing_refuse_calibration(self):
        for xml in (XML.replace(b'product.SAFE', b'other.SAFE'), XML.replace(b'<BOA_ADD_OFFSET band_id="3">-1000</BOA_ADD_OFFSET>', b'')):
            with self.subTest(xml=xml), patch.object(sat, '_json_request', return_value=SIGNED), patch.object(sat, '_bytes_request', return_value=xml):
                with self.assertRaises(ConnectorError):
                    sat._sentinel_calibration(scene(), 'B04')
        for href in (SIGNED['href'].replace('sp=r', 'sp=rw'), 'https://private.example/file?sig=x&sp=r'):
            with patch.object(sat, '_json_request', return_value={**SIGNED, 'href': href}), patch.object(sat, '_bytes_request') as get:
                with self.assertRaises(ConnectorError):
                    sat._sentinel_calibration(scene(), 'B04')
                get.assert_not_called()
        with patch.object(sat, '_json_request', return_value=SIGNED), patch.object(sat, '_bytes_request', side_effect=ConnectorError(SIGNED['href'])):
            with self.assertRaises(ConnectorError) as caught:
                sat._sentinel_calibration(scene(), 'B04')
        self.assertNotIn('private-ephemeral-signature', str(caught.exception))

    def test_pixel_budget_visual_assets_and_wrong_grids_are_rejected(self):
        base = {'mode': 'aoi', 'item_id': 'scene-1', 'assets': ['B04'], 'bbox': [-80, 43, -79, 44], 'width': 1024, 'height': 1024, 'calibration': 'reflectance'}
        with patch.object(sat, '_json_request', side_effect=[scene(), INFO]), patch.object(sat, '_bytes_request') as get:
            with self.assertRaisesRegex(ConnectorError, 'budget'):
                sat.fetch('planetary_computer', base)
            get.assert_not_called()
        with patch.object(sat, '_json_request', return_value=scene()):
            with self.assertRaisesRegex(ConnectorError, 'preview'):
                sat.fetch('planetary_computer', {**base, 'assets': ['visual'], 'width': 16, 'height': 16})
        with patch.object(sat, '_json_request', side_effect=[scene(), INFO]), patch.object(sat, '_bytes_request', return_value=tiff(bbox=(-81, 43, -80, 44))):
            with self.assertRaisesRegex(ConnectorError, 'bounds'):
                sat.fetch('planetary_computer', {**base, 'calibration': 'none', 'width': 16, 'height': 16})

    def test_cmr_full_metadata_concepts_checksums_extents_and_pagination_are_retained(self):
        document = {'hits': 5, 'items': [{'meta': {'concept-id': 'G123-NASA', 'revision-id': 3, 'revision-date': '2026-01-01T00:00:00Z', 'provider-id': 'NASA'},
                     'umm': {'GranuleUR': 'actual-granule', 'TemporalExtent': {'RangeDateTime': {'BeginningDateTime': '2024-01-01T00:00:00Z', 'EndingDateTime': '2024-01-16T23:59:59Z'}},
                             'DataGranule': {'ArchiveAndDistributionInformation': [{'Checksum': {'Value': 'abc', 'Algorithm': 'SHA256'}}]},
                             'SpatialExtent': {'HorizontalSpatialDomain': {'Geometry': {'BoundingRectangles': [{'WestBoundingCoordinate': -80, 'SouthBoundingCoordinate': 43, 'EastBoundingCoordinate': -79, 'NorthBoundingCoordinate': 44}]}}},
                             'RelatedUrls': [{'URL': 'https://data.nasa.gov/needs-login.hdf', 'Type': 'GET DATA'}]}}]}
        with patch.object(sat, '_json_request', return_value=document) as get:
            result = sat.fetch('nasa_cmr', {'mode': 'granules', 'collection_concept_id': 'C123-NASA', 'bbox': [-80, 43, -79, 44], 'start': '2024-01-01', 'end': '2024-02-01', 'limit': 1})
        row = result['records'][0]
        self.assertEqual(row['concept_id'], 'G123-NASA')
        self.assertEqual(row['metadata']['DataGranule'], document['items'][0]['umm']['DataGranule'])
        self.assertEqual(row['geometry']['type'], 'Polygon')
        self.assertIsNone(row['available_at'])
        self.assertTrue(result['provenance']['has_more'])
        self.assertEqual(get.call_count, 1, 'related file URLs are not downloaded')
        with patch.object(sat, '_json_request', return_value={'hits': 0, 'items': []}):
            self.assertTrue(sat.fetch('nasa_cmr', {'mode': 'collections', 'keyword': 'unmatched'})['provenance']['validated_empty_response'])

    def test_cmr_collection_does_not_mislabel_coverage_as_observation(self):
        raw = {'hits': 1, 'items': [{'meta': {'concept-id': 'C1-NASA'}, 'umm': {'EntryTitle': 'Science collection', 'TemporalExtents': [{'RangeDateTimes': [{'BeginningDateTime': '1940-01-01T00:00:00Z'}]}], 'ScienceKeywords': [{'Category': 'EARTH SCIENCE'}]}}]}
        with patch.object(sat, '_json_request', return_value=raw):
            row = sat.fetch('nasa_cmr')['records'][0]
        self.assertIsNone(row['event_time'])
        self.assertEqual(row['metadata']['ScienceKeywords'], [{'Category': 'EARTH SCIENCE'}])

    def test_gibs_layer_metadata_preserves_time_styles_and_published_gaps(self):
        with patch.object(sat, '_bytes_request', return_value=CAPABILITIES):
            result = sat.fetch('nasa_earthdata', {'mode': 'gibs_layers', 'query': 'Night'})
        row = result['records'][0]
        self.assertEqual(row['dimensions'][0]['nearestValue'], '1')
        self.assertEqual(row['styles'][0]['Name'], 'default')
        self.assertTrue(sat._gibs_date_allowed('2016-01-01', row['dimensions'][0]['values']))
        self.assertFalse(sat._gibs_date_allowed('2015-01-01', row['dimensions'][0]['values']))
        self.assertFalse(sat._gibs_date_allowed('2024-01-04', '2024-01-01/2024-01-03/P1D,2024-01-06/2024-01-09/P1D'))

    def test_gibs_image_grid_is_declared_wms_output_and_not_physical_measurement(self):
        image = png(16, 32)
        with patch.object(sat, '_bytes_request', side_effect=[CAPABILITIES, image]) as get:
            result = sat.fetch('nasa_earthdata', {'mode': 'gibs_image', 'layer': 'Night', 'date': '2016-01-01', 'bbox': [-80, 43, -79, 44], 'width': 16, 'height': 32, 'style': 'default'})
        row = result['records'][0]
        self.assertIn('browse', row['data_kind'])
        self.assertIsNone(row['event_time'])
        self.assertEqual(row['requested_date'], '2016-01-01')
        self.assertIn('WMS', row['georeferencing']['basis'])
        self.assertEqual(list(map(float, get.call_args.args[1]['BBOX'].split(','))), [-80, 43, -79, 44])
        self.assertEqual(base64.b64decode(result['raw']['image_base64']), image)

    def test_gibs_nearest_dates_undeclared_styles_entities_and_wrong_png_are_rejected(self):
        params = {'mode': 'gibs_image', 'layer': 'Night', 'date': '2016-01-01', 'bbox': [-80, 43, -79, 44], 'width': 16, 'height': 16}
        for changes in ({'date': '2015-01-01'}, {'style': 'invented'}, {'layer': 'unknown'}):
            with patch.object(sat, '_bytes_request', return_value=CAPABILITIES) as get:
                with self.assertRaises(ConnectorError):
                    sat.fetch('nasa_earthdata', {**params, **changes})
                self.assertEqual(get.call_count, 1)
        with patch.object(sat, '_bytes_request', side_effect=[CAPABILITIES, png(17, 16)]):
            with self.assertRaisesRegex(ConnectorError, 'dimensions'):
                sat.fetch('nasa_earthdata', params)
        with patch.object(sat, '_bytes_request', return_value=b'<!DOCTYPE x><WMS_Capabilities/>'):
            with self.assertRaisesRegex(ConnectorError, 'declarations'):
                sat.fetch('nasa_earthdata', {'mode': 'gibs_layers'})

    def test_invalid_parameters_and_user_urls_are_not_sent(self):
        cases = [('nasa_cmr', {'mode': 'granules'}), ('planetary_computer', {'mode': 'collections', 'bbox': [-80, 43, -79, 44]}),
                 ('planetary_computer', {'mode': 'aoi', 'item_id': 'scene-1', 'assets': ['B04'], 'bbox': [0, 0, 0, 1]}),
                 ('nasa_cmr', {'cloud_cover': [90, 10]}), ('nasa_earthdata', {'mode': 'gibs_image', 'layer': 'x', 'bbox': [0, 0, 0, 1]})]
        for source, params in cases:
            with self.subTest(source=source, params=params), patch.object(sat, '_json_request') as json_get, patch.object(sat, '_bytes_request') as byte_get:
                with self.assertRaises(ConnectorError):
                    sat.fetch(source, params)
                json_get.assert_not_called()
                byte_get.assert_not_called()
        for source in ('planetary_computer', 'nasa_cmr'):
            with patch.object(sat, '_json_request') as get:
                with self.assertRaises(ConnectorError):
                    sat.fetch(source, {'url': 'http://127.0.0.1/private'})
                get.assert_not_called()

    def test_dispatch_keeps_legacy_image_route_and_new_modes_are_ingestible(self):
        from quantlab import connectors, free_geospatial_data

        with patch.object(sat, '_bytes_request', return_value=CAPABILITIES):
            self.assertEqual(connectors.fetch('nasa_earthdata', {'mode': 'gibs_layers', 'query': 'Night'})['records'][0]['styles'][0]['Name'], 'default')
        with patch.object(free_geospatial_data, '_bytes_request', return_value=CAPABILITIES):
            self.assertEqual(connectors.fetch('nasa_earthdata', {'mode': 'layers', 'query': 'Night'})['records'][0]['layer'], 'Night')

    def test_service_retains_aoi_pixel_bytes_and_calibration_roles(self):
        from quantlab.service import Service

        root = Path(sat.__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory(prefix='satellite-test-', dir=root / 'build') as home:
            service = Service(home)
            service.save_connection({'source_id': 'planetary_computer', 'credentials': {}, 'entitlement': {'personal_use': True, 'storage': True, 'display': True}})
            image = tiff(bands=3)
            with patch.object(sat, '_json_request', side_effect=[scene(), INFO]), patch.object(sat, '_bytes_request', return_value=image):
                saved = service.fetch({'source_id': 'planetary_computer', 'params': {'mode': 'aoi', 'item_id': 'scene-1', 'assets': ['B04', 'B08'], 'bbox': [-80, 43, -79, 44], 'width': 16, 'height': 16}})
            raw = service.store.dataset_raw(saved['id'])['raw']
            rows = service.store.dataset(saved['id'])['records']
            self.assertEqual(base64.b64decode(raw['image_base64']), image)
            self.assertEqual(rows[0]['assets'], ['B04', 'B08'])
            self.assertEqual(rows[0]['mask_band'], 3)
            self.assertIsNone(rows[0]['available_at'])
            self.assertEqual(saved['provenance']['scope'], 'Server-side bounded numeric GeoTIFF AOI; no full-scene download')


if __name__ == '__main__':
    unittest.main()
