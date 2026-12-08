# Filings, earnings releases and PDF text

SEC/issuer text and digital PDF extraction are built-in data operations. They do
not require the user to write a parser. No paywalled transcript access, OCR,
financial accounting certification or issuer ownership inference is implied.

## SEC documents

Configure `sec_archive` with your application/contact identity in Connections.
`mode=filings` lists issuer submissions with accession, form, filed date,
acceptance timestamp, report period, amendment and XBRL flags. The current issuer
name is explicitly current metadata, rather than a historical security alias.

`mode=filing_text` or `mode=document` resolves a selected accession through that
issuer's official submissions and checks its exact directory. With no explicit
accession it selects the first matching filing in the returned source history.
The normalizer retrieves the primary document, or an explicitly selected
accession-listed HTML/text/PDF filename. An 8-K earnings exhibit can therefore be
selected by its real filename; every exhibit is not automatically classified as
earnings. HTML/plain-text bodies become text chunks with stable document IDs,
original-byte/text hashes and Unicode spans. Hidden/scripts/style content is not
executed or included as visible text. Original bytes remain separately retained.

```powershell
python -m quantlab fetch sec_archive --params '{"mode":"filings","cik":"320193","forms":["10-K","10-Q","8-K"],"limit":20}'
python -m quantlab fetch sec_archive --params '{"mode":"filing_text","cik":"320193","forms":["10-Q"]}'
```

Recent submission arrays are bounded. For older accessions, select one exact
`submissions_file` listed by that issuer; arbitrary names and automatic full
history sweeps are rejected. Amendments have their own accession/document
identities, without silently replacing the earlier report.

Full filing text is distinct from the existing `sec_companyfacts` typed XBRL
ledger. That ledger retains accession, concept, unit, start/end, fiscal year/
period, form, filed date and amendment information. Inline filing flags and text
do not make every amount a comparable fact. Join/filter an explicit accession,
concept and unit; do not backdate a current aggregate fact or use a period-end
date as its release time.

## Issuer documents and user files

`issuer_ir` now supports `mode=document` with an explicitly selected permitted
public HTTPS `url` and optional title. It retrieves visible HTML/plain text or
retains PDF bytes. Query-token URLs, private destinations and redirects are
rejected. No linked script, image, attachment or article is fetched automatically.
RSS/Atom and authorized feed imports keep their separate modes.

An imported PDF/UTF-8 text/HTML file, or a retained `public_file` document, can
also be extracted. The original file remains available through its existing
exact-byte download. Source ownership/publication claims remain distinct from
the fact that the file was locally observed.

## Built-in extraction and NLP

```powershell
python -m quantlab extract-document DATASET_ID --start-page 1 --max-pages 100
```

Both SDK clients expose `extract_document(dataset_id, start_page=1,
max_pages=100)`. The authenticated endpoint is
`POST /api/research/documents/extract` with those exact JSON fields. It returns
`dataset`, `records`, `script_id` and `extraction`. HTML/plain text uses the
bounded standard-library parser without a container. PDF uses pinned
`pypdf==7.3.1` in the explicitly built isolated research image; there is no host
parser installation or host execution fallback.

PDF pages are numbered from one, with at most 100 pages per operation and 2,000
pages in a document. Requested page range/truncation is explicit. Each retained
page has exact extracted text/hash, page identity and bounded Unicode line spans.
These are extracted-text offsets, not original PDF byte offsets or guaranteed
physical layout coordinates. Empty/scanned-only pages state that no embedded
text was found. Encrypted PDFs are rejected; OCR is not included. Page content,
text bytes, memory/time and output budgets remain bounded by the parser/runtime.

The derived dataset binds its source raw/records/metadata hashes, exact byte
identity, extractor implementation and, for PDF, the code/runtime/output receipt.
Source clocks are inherited. `accepted_at`, `filed_date`, `report_period` and
local observation time are separate; retrieval/extraction does not prove that
the currently retained text version was public at a historical timestamp.
Historical use requires a declared, supportable availability assumption, rather
than automatically substituting a filed date or accounting period.

Pass the saved text dataset into the existing numeric/lexical review operation:

```python
from quantlab.sdk import LocalClient
client = LocalClient()
result = client.extract_document("SAVED_DOCUMENT_DATASET_ID", max_pages=20)
preview = client.text_features(
    "preview", dataset_ids=[result["dataset"]["id"]],
    text_fields=["text"], identifier_field="document_id"
)
```

Review candidate numbers, units, dates/entities and negation/hedging context
before publishing numeric features. Page/chunk text is evidence, not an automatic
GAAP/non-GAAP earnings classifier or a trading signal.

## Runtime upgrades and replay

Successful runtime runs retain an application-managed archive of exact runtime
code, fixed recipe files and matching image receipt. An old replay uses an
isolated verified module instance and the original immutable image ID. It never
swaps shared module globals, rewrites the current recipe, falls back to an image
tag or executes user research code on the host. Missing/changed archives or
images block replay. Earlier receipts created before archives existed require
their original application evidence to be preserved/restored; no missing old
code or package environment is fabricated.

Saved document extraction replay verifies the original parent and exact bytes
before doing any work. PDF replay reruns its retained script in the original
immutable image and compares the retained output artifact and records. HTML/text
replay requires the original extractor implementation, repeats the saved page
controls and compares output/record hashes. Neither path refetches a document or
changes its source clocks. Workflows use `document_data.reproduce(store, id)`;
reopening with `get_extraction` verifies evidence without rerunning it.

The PDF dependency update preserved the previous image/recipe and passed an
actual old-receipt replay with matching outputs/metrics/logs, as well as actual
new-image PDF page/span extraction. Those focused checks are not a blanket
claim that every PDF font/layout/compression or historical application version
is supported.
