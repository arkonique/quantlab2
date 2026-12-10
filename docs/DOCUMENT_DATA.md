# Filings, earnings releases, and PDF text

QuantLab2 includes built-in ingestion and text extraction for SEC filings, public issuer documents, and digital PDFs without requiring custom parsers. These pipelines remain strictly bounded: they do not provide paywalled transcript access, OCR for scanned images, accounting certification, or automatic issuer-ownership inference.

## SEC documents

Configure `sec_archive` with your application and contact identity (`User-Agent`) in Connections before fetching:

- `mode=filings` lists issuer submissions with accession number, form type, filing date, acceptance timestamp, report period, amendment flag, and XBRL flags. The issuer name returned by EDGAR is labeled explicitly as current metadata rather than a historical security alias.
- `mode=filing_text` and `mode=document` resolve a target accession through the issuer's official submission index and verify its exact filing directory (omitting an accession selects the first matching filing in the returned history). QuantLab2 retrieves either the primary document or an explicitly named HTML, plain-text, or PDF file listed in that accession—so an 8-K earnings exhibit can be targeted by its exact filename without automatically labeling every exhibit as an earnings release.

HTML and plain-text filings normalize into text chunks carrying stable document IDs, byte and text hashes, and Unicode character spans. Scripts, styles, and hidden markup are neither executed nor included in extracted visible text, while the original raw bytes remain archived separately.

```powershell
python -m quantlab fetch sec_archive --params '{"mode":"filings","cik":"320193","forms":["10-K","10-Q","8-K"],"limit":20}'
python -m quantlab fetch sec_archive --params '{"mode":"filing_text","cik":"320193","forms":["10-Q"]}'
```

Recent EDGAR submission arrays are bounded. To access older accessions, specify an exact `submissions_file` published by that issuer; arbitrary filenames and unbounded full-history sweeps are rejected. Amendments retain their own accession and document identities rather than overwriting earlier filings.

Full filing prose is kept distinct from `sec_companyfacts`, which stores the typed XBRL ledger (accession, concept, unit, start/end dates, fiscal year/period, form, filing date, and amendment metadata). Inline XBRL flags and narrative figures do not automatically make every reported amount comparable across issuers or periods—always join and filter on an explicit accession, concept, and unit, and never backdate aggregate facts or treat period-end dates as publication timestamps.

## Issuer documents and imported files

The `issuer_ir` connector supports `mode=document` for an explicitly specified public HTTPS `url` and optional title, extracting visible HTML or plain text or preserving raw PDF bytes. Query-token URLs, private network destinations, and HTTP redirects are rejected, and linked scripts, images, attachments, or referenced articles are never fetched automatically. RSS/Atom feeds and authorized feed imports remain separate modes.

Locally imported PDF, UTF-8 text, and HTML files—as well as retained `public_file` documents—pass through the same extraction pipeline while keeping exact-byte downloads intact. Upstream publication or ownership claims remain separate from the verifiable fact that a file was observed locally.

## Document extraction and lexical review

Extract pages and spans from any retained document dataset via CLI, SDK, or HTTP API:

```powershell
python -m quantlab extract-document DATASET_ID --start-page 1 --max-pages 100
```

Both SDK clients expose `extract_document(dataset_id, start_page=1, max_pages=100)`, and the authenticated HTTP endpoint is `POST /api/research/documents/extract` accepting those exact JSON fields and returning `dataset`, `records`, `script_id`, and `extraction`.

HTML and plain text run through a bounded standard-library parser directly without a container. Digital PDF extraction runs pinned `pypdf==7.3.1` inside the explicitly built isolated research image, with no host parser installation and no host execution fallback.

PDF page numbering is 1-based and bounded to 100 pages per operation and 2,000 pages per document, with requested ranges and any truncation recorded explicitly. Each extracted page retains its text, content hash, page identity, and bounded Unicode line spans (offsets into the extracted text stream, not raw PDF byte offsets or guaranteed visual layout coordinates). Empty or scanned-only pages explicitly report that no embedded text was found, encrypted PDFs are rejected, and OCR is not included. Page content, text byte volume, runtime memory, wall-clock time, and output size remain bounded by the extractor and container runtime.

Every derived text dataset cryptographically binds its source raw, record, and metadata hashes, exact byte identity, extractor implementation, and (for PDFs) the code, runtime, and output receipt. Source clocks carry forward unchanged: `accepted_at`, `filed_date`, `report_period`, and local observation time stay separate. Fetching or extracting a document never proves that the currently archived text version was public at an earlier historical instant; backtests require an explicit, defensible availability assumption rather than substituting filing dates or accounting periods.

Extracted datasets pass directly into the built-in numeric and lexical review workflow:

```python
from quantlab.sdk import LocalClient
client = LocalClient()
result = client.extract_document("SAVED_DOCUMENT_DATASET_ID", max_pages=20)
preview = client.text_features(
    "preview", dataset_ids=[result["dataset"]["id"]],
    text_fields=["text"], identifier_field="document_id"
)
```

Review extracted candidate numbers, units, dates, entities, and negation or hedging context before publishing numeric features into downstream Research models. Page and chunk text is source evidence—never an automatic GAAP/non-GAAP earnings classifier or a standalone trading signal.

## Runtime archives and deterministic replay

Successful containerized runs archive exact runtime code, fixed recipe files, and the matching immutable image receipt. Replaying an older run loads an isolated verified module instance against the original immutable image ID rather than mutating shared globals, rewriting the active recipe, falling back to a mutable image tag, or running research code on the host. Missing or modified archives and missing images block replay cleanly; older receipts predating archive retention require restoring their original environment evidence rather than fabricating missing code or dependencies.

Replaying a saved document extraction verifies the parent dataset and exact source bytes before executing anything. PDF replay re-runs its archived script inside the original immutable image and verifies the resulting artifact and record hashes; HTML/text replay requires the original extractor implementation, reapplies the saved page bounds, and checks output and record hashes. Neither replay path re-fetches over the network or modifies source clocks. Programmatic workflows call `document_data.reproduce(store, id)`, while `get_extraction` inspects and verifies stored receipts without re-running extraction.

During the `pypdf` dependency upgrade, QuantLab2 retained the prior image and recipe and verified both old-receipt replay (matching outputs, metrics, and logs) and new-image PDF page and span extraction. Those focused verification checks confirm replay continuity for the tested fixtures rather than guaranteeing support for every PDF font encoding, layout quirk, compression filter, or historical application build.
