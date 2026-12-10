# Direct public data files

The `public_file` connector downloads an explicit public HTTPS file directly into the same content-hashed immutable storage used by local file intake, with no API key required. This gives researchers access to arbitrary public CSV, JSON, document, and binary datasets without listing every file host as a separate catalog provider.

## Parsing and retained formats

CSV files and JSON object arrays are parsed into normalized tables. CSV cells remain text unless `column_types` explicitly maps columns to `number`, `integer`, `boolean`, or `string`. For nested JSON documents, `json_path` targets an exact array of objects while keeping the complete raw JSON file attached alongside the extracted rows.

```json
{
  "source_id": "public_file",
  "params": {
    "url": "https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/all_hour.geojson",
    "json_path": ["features"],
    "maximum_bytes": 1048576
  }
}
```

Binary and document formats—PDF, Parquet, PNG, JPEG, and TIFF—remain stored as exact immutable assets with verified SHA-256 digests until decoded by a downstream operation. UTF-8 text files feed directly into [text feature extraction](TEXT_FEATURES.md), digital PDFs decode page by page through the [document extraction tool](DOCUMENT_DATA.md), images can be inspected in **Explorer** or processed through **Research** canvas vision nodes (OpenCV 4.12 C++), and any retained asset can be staged read-only inside the optional isolated research runtime for custom Python, SQL, or C++20 processing.

## Options, clocks and transport limits

When a URL path lacks a file extension, an optional `filename` parameter assigns a clean filename, and `media_type` can assert an expected format (conflicting file signatures fail explicitly). Time mapping via `clock_columns` and `availability_policy` follows the exact rules in [file intake](RESEARCH_FILES.md): publication clocks default to unknown because downloading a current file never proves when individual rows first became public.

Responses are capped at 8 MiB by default, though `maximum_bytes` may explicitly raise the limit up to 64 MiB. Transport enforces public HTTPS on port 443, blocks private and loopback addresses, follows no HTTP redirects, and rejects URLs containing credential query parameters, temporary signatures, or embedded account details. Authenticated feeds belong in masked provider connections under **Setup → Connections**, or users can import permitted downloaded files locally.

## Scope and validation

The catalog sample for `public_file` points to a current community-maintained S&P constituent CSV, which provides neither a point-in-time historical security master nor ticker-change and delisting history. Access terms, data accuracy, and revision coverage stay independent of whether the HTTP transfer succeeded.

The [live validation receipt](evidence/public-file-validation.json) records bounded CSV and nested-JSON downloads run through normal connection setup, fetch, and immutable storage, followed by exact byte and SHA-256 verification without retaining provider rows or keys.
