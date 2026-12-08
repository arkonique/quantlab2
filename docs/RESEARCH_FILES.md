# Bring your own research files

File intake retains an immutable copy of the exact uploaded bytes, their SHA-256,
original filename, detected media type and import options. It saves a local
dataset; it does not run code, follow embedded links, open a document application,
contact a provider or change operating-system settings.

| Input | Saved dataset | Explicit research-code use |
| --- | --- | --- |
| UTF-8 CSV | Generic rows; explicit optional number/integer/boolean/string types | pandas, DuckDB, Python CSV or C++ |
| Finite JSON | Object rows from an array or a `records` array; nested values retained | Standard JSON tools; retained original document also remains in raw data |
| Other JSON structures | Original bytes and document retained; one file-metadata row | Parse the selected original file yourself |
| PNG, JPEG, TIFF | One image-metadata row and retained image bytes compatible with Explorer | Pillow, rasterio, OpenCV or user C++ code |
| Parquet | Original bytes; one file-metadata row, no automatic table decoding | PyArrow or DuckDB in the optional runtime |
| UTF-8 text | Original bytes; one file-metadata row | Python/C++ text or byte processing |
| PDF | Original bytes; one file-metadata row | Inert byte access; no bundled PDF text extraction, OCR or document execution is claimed |

The file limit is 64 MiB. Parsed tables allow 200,000 rows and 1,024 columns.
CSV cells allow 1 MiB; headers must be unique and nonempty. Text must be UTF-8.
JSON must be finite and have unique object keys. Binary recognition checks file
signatures; intake does not fully decode or certify a PDF, Parquet file or image.
Empty tables remain retained files with zero parsed rows and one metadata row.

Imported data is user supplied. Its source identity, units, adjustments,
coverage, revisions and permitted use remain user assertions. The `simulated`
option labels synthetic inputs; that label propagates through the existing
preparation and script-publication lineage.

## Types and clocks

CSV cells stay strings unless their columns are explicitly typed. For example:

```json
{"price":"number","count":"integer","active":"boolean","postal":"string"}
```

Empty typed numeric/boolean cells become null. Integers must fit signed 64-bit;
numbers must be finite; booleans use `true` or `false`. JSON retains its own
scalar and nested value types. No guessed type changes a symbol or postal code.

`clock_columns` can map only `event_time` and `available_at`. A string is an exact
top-level column name; an array identifies nested components, for example
`{"event_time":"observed","available_at":["release","timestamp"]}`.
Like-named fields are used when no mapping is supplied. Numeric epochs are not
guessed. A date-only event stays a calendar label; full timestamps require a
timezone. Native decision-time bindings still require their explicit clock
contracts.

Publication defaults to `unknown`, which sets normalized `available_at` to null.
Only the explicit `user_asserted` policy keeps reviewed, timezone-bearing source
publication timestamps. Missing publication remains unknown. Local
`retrieved_at` and `known_from` always record intake time and cannot map to an
older source column. Original fields remain recoverable from the exact file.

## Terminal and SDK

```powershell
python -m quantlab import-file observations.csv --name "Own observations" --column-types '{"price":"number"}'
python -m quantlab research-file DATASET_ID --output original-copy.csv
```

The terminal reads only the explicitly supplied path. A download creates a new
file and refuses to overwrite an existing file.

```python
from quantlab.sdk import LocalClient

client = LocalClient()
dataset = client.import_research_file(
    b"site,count\r\nA,12\r\n", "counts.csv",
    column_types={"count": "integer"},
)
assert client.research_file(dataset["id"]) == b"site,count\r\nA,12\r\n"
```

The authenticated `APIClient` exposes the same two methods. It uploads raw bytes
and checks the download's SHA-256. It does not send a local filesystem path to
the server.

## HTTP contract

`POST /api/research/files` accepts raw `application/octet-stream`, independently
of the ordinary 8 MiB JSON request limit. Authentication, same-origin/CSRF rules
and the local work limit apply before bytes are read.

- `X-QuantLab-Filename`: UTF-8 percent-encoded original filename, as produced by
  JavaScript `encodeURIComponent(file.name)`.
- Optional `X-QuantLab-File-Options`: base64url-encoded UTF-8 JSON, at most 16 KiB
  decoded, containing `name`, `media_type`, `column_types`, `clock_columns`,
  `availability_policy` and/or `simulated`.
- One exact `Content-Length` is required. Chunked/compressed uploads, query
  controls and path-like/control/device filenames are rejected.

The response is saved dataset metadata. `provenance.file_import` records
`filename`, `media_type`, `bytes`, `sha256`, `format`, `kind`, `parsed_rows`, columns
and options. `kind` distinguishes `table`, `image` and `opaque`; an opaque file's
single metadata record is not a decoded observation or PDF page count.

`GET /api/research/files/<dataset_id>` requires authentication and returns the
exact bytes as an attachment, including for JSON. The response includes
`X-QuantLab-SHA256`. Filenames are display/download metadata, never server paths.
The raw dataset envelope retains `asset_base64`/`asset_sha256`; images also retain
the legacy `image_base64` representation for Explorer compatibility.

## Use files in your own code

Upload does not automatically select a file for execution. Add its dataset ID to
`dataset_ids` and explicitly select it in `asset_selections`. Every selected
asset must have a selected parent dataset. Original table rows and raw metadata
remain available separately.

The [research runtime](RESEARCH_RUNTIME.md) stages a read-only original file under
`/data/assets/<dataset-id>.<format-extension>`, listed in `/data/manifest.json`.
An explicitly supplied portable alias can replace that staging name. The
original filename remains in its import metadata. No user folder, credential
store or Docker socket is mounted. Selected files count toward the runtime's
512 MiB total staged-data bound, including retained raw envelopes.

For example, obtain the selected path from `manifest['assets']`, use
`rasterio.open(path)` for TIFF, `pyarrow.parquet.read_table(path)` for Parquet, or
`Path(path).read_bytes()` for text/PDF bytes. Write checked outputs under
`/outputs`, then explicitly publish a supported table or image if it should become
a derived dataset. Its parent identities and simulation labels remain linked.
