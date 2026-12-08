# Direct public data files

Use `public_file` to fetch an explicit public HTTPS data file into the same
immutable storage used for local file intake. It needs no API key. This opens
additional public datasets without presenting each file host as a separate
implemented provider.

CSV and arrays of JSON objects become tables. CSV cells remain strings unless
`column_types` explicitly requests `number`, `integer`, `boolean` or `string`.
For nested JSON, `json_path` selects an exact array of objects. The complete
original document is retained alongside the selected rows.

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

PDF, Parquet, PNG, JPEG and TIFF files remain exact retained assets until a
selected tool decodes them. UTF-8 text can go directly into
[text feature extraction](TEXT_FEATURES.md). Use the
[document extraction tool](DOCUMENT_DATA.md) for PDF pages. Other processing can
use the isolated research runtime and its read-only asset input. These paths
preserve the original file hash.

An optional `filename` supplies a simple filename when the URL path lacks an
extension. `media_type` can assert a supported format; conflicting signatures
fail. `clock_columns` and `availability_policy` have the explicit semantics in
[file intake](RESEARCH_FILES.md). The default publication clock is unknown.
Fetching a current file does not establish when its rows first became public.

The response defaults to a maximum of 8 MiB. `maximum_bytes` can explicitly raise
that bound to 64 MiB. Transport accepts public HTTPS port 443, rejects private and
loopback destinations, and follows no redirects. Credential query parameters,
signed URLs and embedded account details are rejected. Authenticated sources
belong in their masked provider connection; a permitted downloaded file can also
be imported locally.

The catalog's sample is a current community-maintained S&P constituent CSV. It
does not supply a historical security master, ticker history or delisting
outcomes. Provider access conditions, source accuracy and revision coverage
remain separate from successful file retrieval.

[Live validation](evidence/public-file-validation.json) records bounded CSV and
nested-JSON requests through normal connection setup, fetching and storage,
followed by exact-byte/hash verification. It contains no provider rows or keys.
