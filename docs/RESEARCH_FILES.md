# Importing Research Files

QuantLab2's file intake stores an immutable copy of your uploaded bytes alongside their SHA-256 digest, original filename, detected media type, and import options, then registers a local dataset snapshot. Intake is strictly passive: it never executes embedded code, follows links, launches external document viewers, contacts providers, or alters operating-system settings. Imported tables and images can be opened in **Data explorer**, attached to **Research projects**, or wired into visual **Research** graphs via `dataset` and `display` nodes.

| Format | Stored dataset representation | Explicit code usage in the research runtime |
| --- | --- | --- |
| UTF-8 CSV | Normalized rows with optional explicit `number`, `integer`, `boolean`, or `string` column types | `pandas`, DuckDB, Python `csv`, or C++20 |
| Finite JSON (array or `records` array) | Object rows preserving scalar and nested structures, plus the original JSON in raw data | Standard JSON parsers against records or original raw file |
| Other JSON structures | Original bytes and document retained with one file-metadata row | Parse the staged original file directly |
| PNG, JPEG, TIFF | Retained image bytes plus one image-metadata row compatible with Explorer and Display nodes | Pillow, `rasterio`, OpenCV, or C++20 |
| Parquet | Retained original bytes with one file-metadata row (no automatic table decoding) | PyArrow or DuckDB inside the research runtime |
| UTF-8 text | Retained original bytes with one file-metadata row | Python or C++20 text and byte processing |
| PDF | Retained original bytes with one file-metadata row | Inert byte access or the built-in `document` extraction step (intake itself performs no OCR or PDF script execution) |

## Size limits and format checks

Uploaded files may be between 1 byte and 64 MiB. Parsed tables allow up to 200,000 rows and 1,024 columns, with individual CSV cells capped at 1 MiB and unique, nonempty headers required. Text, CSV, and JSON uploads must be valid UTF-8 without NUL bytes, and JSON documents must contain finite numbers and unique object keys. Binary formats are verified by magic-byte signatures rather than full parsing, so intake does not certify the internal structure of a PDF, Parquet file, or image. An empty table still saves as a retained file with zero parsed rows and a single metadata row.

Because imported files are user-supplied, their provenance, units, corporate-action adjustments, coverage, revisions, and licensing remain user assertions. Setting `simulated: true` marks synthetic datasets, and that flag propagates automatically across preparation and script-publication lineage.

## Column types and clock policies

CSV cells remain strings unless explicitly mapped via `column_types`, which prevents ticker symbols, CUSIPs, or leading-zero identifiers from being silently mangled:

```json
{"price": "number", "count": "integer", "active": "boolean", "postal": "string"}
```

Empty cells in typed numeric or boolean columns become null. Integers must fit in signed 64-bit range, numbers must be finite, and booleans accept only literal `true` or `false`. JSON uploads keep their native scalar and nested types without coercion.

`clock_columns` maps only `event_time` and `available_at`. A string targets an exact top-level column name, while an array targets nested JSON components—for example `{"event_time": "observed", "available_at": ["release", "timestamp"]}`. If omitted, like-named columns are recognized automatically. Numeric epoch values are never guessed, date-only values stay calendar labels, and full timestamps must include an explicit timezone offset. Downstream native model bindings continue to enforce their own strict decision-time contracts.

Publication availability defaults to `unknown`, setting normalized `available_at` to null. Choosing `availability_policy: "user_asserted"` retains explicit timezone-qualified publication timestamps as author assertions while still keeping missing entries null. Local `retrieved_at` and `known_from` always reflect intake time and cannot be mapped to older source columns, though every original column remains recoverable from the stored raw file.

## CLI and Python SDK

```powershell
python -m quantlab import-file observations.csv --name "Own observations" --column-types '{"price":"number"}'
python -m quantlab research-file DATASET_ID --output original-copy.csv
```

The CLI reads only the explicit path you provide, and `research-file` refuses to overwrite an existing output file.

```python
from quantlab.sdk import LocalClient

client = LocalClient()
dataset = client.import_research_file(
    b"site,count\r\nA,12\r\n",
    "counts.csv",
    column_types={"count": "integer"},
)
assert client.research_file(dataset["id"]) == b"site,count\r\nA,12\r\n"
```

The authenticated `APIClient` provides the same `import_research_file` and `research_file` methods, uploading raw bytes directly and verifying the downloaded SHA-256 without transmitting local host paths to the server.

## HTTP contract

`POST /api/research/files` accepts raw `application/octet-stream` payloads up to 64 MiB independently of the standard 8 MiB JSON body limit. Authentication, same-origin/CSRF checks, and local concurrency limits are enforced before reading the request body.

- `X-QuantLab-Filename`: UTF-8 percent-encoded original filename (matching JavaScript `encodeURIComponent(file.name)`).
- `X-QuantLab-File-Options` (optional): base64url-encoded UTF-8 JSON (up to 16 KiB decoded) carrying `name`, `media_type`, `column_types`, `clock_columns`, `availability_policy`, and/or `simulated`.
- Exact `Content-Length` is required. Chunked or compressed uploads, query-string options, path separators, control characters, and reserved Windows device names are rejected.

The endpoint returns the saved dataset metadata. Its `provenance.file_import` record captures `filename`, `media_type`, `bytes`, `sha256`, `format`, `kind`, `parsed_rows`, columns, and applied options, where `kind` is `table`, `image`, or `opaque` (an opaque file's single metadata row is not a decoded observation table or page count).

`GET /api/research/files/<dataset_id>` requires authentication and streams the exact stored bytes as a download attachment (including for JSON) with an `X-QuantLab-SHA256` header. Stored filenames act strictly as download labels and never resolve to server filesystem paths. The raw dataset envelope stores `asset_base64` and `asset_sha256`, and image uploads also keep the legacy `image_base64` field for Explorer compatibility.

## Staging imported files in custom code

Uploading a file does not expose it automatically to scripts. To read the original binary or text asset inside a script or custom node, include its dataset ID in `dataset_ids` and list it explicitly in `asset_selections` (every selected asset must reference a selected parent dataset). Normalized rows and raw metadata remain available alongside the raw asset.

The isolated [research runtime](RESEARCH_RUNTIME.md) stages each selected file read-only at `/data/assets/<dataset-id>.<format-extension>` (or under an explicit portable alias) and lists its path and hash in `/data/manifest.json`. Host user directories, the credential vault, and the Docker socket are never mounted, and selected files count toward the runtime's 512 MiB total staged-input budget.

Inside Python or C++20 code, look up the staged path in `manifest["assets"]`—for instance passing it to `rasterio.open(path)` for GeoTIFFs, `pyarrow.parquet.read_table(path)` for Parquet, or `Path(path).read_bytes()` for raw text or PDF bytes. Write outputs under `/outputs`, then explicitly publish validated tables or images as derived datasets while preserving all parent links and simulation labels.
