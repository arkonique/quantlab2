import unittest
from unittest.mock import patch

from quantlab import free_export_data, free_public_data
from quantlab.connectors import ConnectorError


class SourceImportBoundaries(unittest.TestCase):
    def test_import_provenance_does_not_retain_query_credentials(self):
        csv_text = "date,product,rating,review_count,price,currency\n2026-12-07,SKU-1,4.25,150,19.99,CAD\n"
        for query in ("api_key=synthetic-secret", "X-Amz-Credential=synthetic-secret", "sig=synthetic-secret", "access_token=synthetic-secret"):
            with self.subTest(query=query), self.assertRaises(ConnectorError) as rejected:
                free_export_data.fetch("product_reviews", {"mode": "import", "csv_text": csv_text,
                    "source_url": "https://example.com/export?" + query, "rating_max": 5})
            self.assertNotIn("synthetic-secret", str(rejected.exception))

    def test_official_export_rejects_duplicate_headers_and_bad_row_widths(self):
        header = "referenceNumber-numeroReference,publicationDate-datePublication,title-titre-eng"
        for text in (header + ",title-titre-eng\ncb-1,2026-12-07,First,Second\n",
                     header + "\ncb-1,2026-12-07\n", header + "\ncb-1,2026-12-07,Title,Extra\n"):
            with self.subTest(text=text), patch.object(free_public_data, "_request") as network, self.assertRaises(ConnectorError):
                free_public_data.fetch("canadabuys", {"mode": "csv_import", "csv_text": text})
            network.assert_not_called()


if __name__ == "__main__":
    unittest.main()
