import base64
import hashlib
import io
import json
import unittest
from unittest.mock import patch
import zipfile

from quantlab import gdelt_data
from quantlab.connectors import ConnectorError


def fixture(*, rows=2, filename="20261208053000.export.CSV", change=None):
    values=[""]*61
    for index,value in {0:"12345678901",1:"20251208",6:"Actor one",7:"CAN",16:"Actor two",17:"USA",26:"010",30:"0.5",31:"2",32:"1",33:"1",34:"-2.5",53:"CA",59:"20261208053000",60:"https://example.com/news"}.items():values[index]=value
    if change:
        for index,value in change.items():values[index]=value
    lines=[]
    for index in range(rows):
        row=list(values);row[0]=str(int(row[0])+index);lines.append("\t".join(row))
    output=io.BytesIO()
    with zipfile.ZipFile(output,"w",compression=zipfile.ZIP_DEFLATED) as archive:archive.writestr(filename,"\n".join(lines)+"\n")
    compressed=output.getvalue()
    manifest=f'{len(compressed)} {hashlib.md5(compressed).hexdigest()} http://data.gdeltproject.org/gdeltv2/20261208053000.export.CSV.zip\n'
    return manifest,compressed


class GdeltBulkTests(unittest.TestCase):
    def test_official_batch_preserves_event_first_seen_and_receipt_clocks(self):
        manifest,compressed=fixture()
        with patch.object(gdelt_data,"_request",return_value=manifest),patch.object(gdelt_data,"_bytes_request",return_value=compressed) as download:
            result=gdelt_data.fetch("gdelt",{"mode":"bulk_events","limit":1})
        row=result["records"][0]
        self.assertEqual(row["event_time"],"2025-12-08T00:00:00+00:00")
        self.assertEqual(row["provider_first_seen_at"],"2026-12-08T05:30:00+00:00")
        self.assertEqual(row["event_code"],"010")
        self.assertIsNone(row["available_at"])
        self.assertEqual(row["known_from"],result["fetched_at"])
        self.assertTrue(result["provenance"]["archive_manifest_md5_verified"])
        self.assertTrue(result["provenance"]["truncated"])
        self.assertEqual(base64.b64decode(json.loads(result["raw"])["archive_base64"]),compressed)
        self.assertEqual(download.call_args.args[0],gdelt_data.BASE+"20261208053000.export.CSV.zip")

    def test_explicit_batch_never_queries_DOC_or_accepts_caller_URL(self):
        _,compressed=fixture()
        with patch.object(gdelt_data,"_request") as index,patch.object(gdelt_data,"_bytes_request",return_value=compressed):
            result=gdelt_data.fetch("gdelt",{"mode":"bulk_events","batch":"20261208053000"})
        index.assert_not_called();self.assertFalse(result["provenance"]["archive_manifest_md5_verified"])
        with patch.object(gdelt_data,"_request") as network:
            for params in ({"mode":"doc"},{"mode":"bulk_events","batch":"https://localhost/private"},{"mode":"bulk_events","limit":True},{"mode":"bulk_events","endpoint":"https://example.com"}):
                with self.subTest(params=params),self.assertRaises(ConnectorError):gdelt_data.fetch("gdelt",params)
        network.assert_not_called()

    def test_manifest_wrong_host_duplicate_or_wrong_checksum_refused(self):
        manifest,compressed=fixture()
        for value in (manifest.replace("data.gdeltproject.org","127.0.0.1"),manifest+manifest,manifest.replace(hashlib.md5(compressed).hexdigest(),"0"*32)):
            with self.subTest(manifest=value[:30]),patch.object(gdelt_data,"_request",return_value=value),patch.object(gdelt_data,"_bytes_request",return_value=compressed),self.assertRaises(ConnectorError):gdelt_data.fetch("gdelt",{"mode":"bulk_events"})

    def test_zip_paths_and_invalid_typed_columns_rejected(self):
        for filename,change in (("../escape.csv",None),("20261208053000.export.CSV",{59:"not-a-time"}),("20261208053000.export.CSV",{34:"NaN"}),("20261208053000.export.CSV",{31:"-1"})):
            manifest,compressed=fixture(filename=filename,change=change)
            with self.subTest(filename=filename,change=change),patch.object(gdelt_data,"_request",return_value=manifest),patch.object(gdelt_data,"_bytes_request",return_value=compressed),self.assertRaises(ConnectorError):gdelt_data.fetch("gdelt",{"mode":"bulk_events"})


if __name__=="__main__":unittest.main()
