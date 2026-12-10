# Text-to-number research tools

QuantLab2's deterministic text-feature tool extracts countable lexical statistics and human-reviewable numeric candidates from saved news datasets, extracted document text, and imported UTF-8 files. It runs completely locally without user-written code, provider calls, an LLM, network access, or credential reads. It does not run black-box sentiment classification, infer corporate ownership, or certify financial accounting interpretations.

## Preview extraction

A preview targets 1 to 10 distinct saved dataset IDs and up to eight explicit top-level text fields (such as `headline`, `summary`, or `body`), or selects an imported UTF-8 text file directly without specifying text fields. Optional field mappings bind `identifier_field`, `url_field`, `event_time_field` (default `event_time`), and `available_at_field` (default `available_at`). Missing timestamps remain unknown (`null`), and local receipt clocks inherit source observation times rather than being overwritten by extraction time.

You can pass user-curated `company_aliases` (for example, `{"MSFT":["Microsoft","MSFT"]}`), literal counted `terms` (such as `["revenue","guidance"]`), and optional directional lexicon lists (`positive_terms` and `negative_terms`, up to 64 distinct phrases each). Matching an alias only documents that the text mentions that string—it never independently confirms an issuer, listing, or ownership link.

Each preview produces:

- **Per-document counts**: `character_count`, visible lexical `word_count`, `number_count`, `company_hits`, `term_hits`, `negation_count`, `forecast_count`, individual per-company and per-term counts (`company_<i>_count`, `term_<i>_count`), plus `positive_hits`, `negative_hits`, `polarity_spread` (count), and `net_polarity` (ratio) whenever optional directional lexicons are configured.
- **Structured numeric candidates**: values paired with detected currency, magnitude, percentage, basis-point, and range metadata—covering forms such as `USD 1.2 billion`, `C$3 to 5 million`, `12%`, `25 bp`, scientific notation, fractions, and parenthetical negative currency.
- **Full evidence spans**: exact matched text, surrounding sentence/context, document SHA-256, source dataset and row IDs, and character offsets measured in Unicode code points (not UTF-16 code units). Multi-field documents join selected field strings with newlines (`\n`), while imported UTF-8 files preserve their exact original bytes, BOM, and line endings.
- **Contextual review hints**: company mentions, recognized date/quarter expressions (excluded from numeric candidates), and nearby negation or forecast/modal cue counts. `<script>`, `<style>`, HTML comments, markup tags/attributes, entities, and URLs are masked out prior to lexical scanning without executing code or following links, keeping source text strictly inert.

Ambiguous units and symbols are never silently normalized: bare `$` and `¥` stay unresolved, percentages stay in percentage points (`12%` → `12`), and basis points stay in basis points without automatic conversion to fractions, other currencies, share counts, or fiscal quarters. Mixed statements such as `"grew 12% to USD 3 billion"` stay separate candidates, and ranges preserve exact `low` and `high` endpoints without inventing a midpoint. Short magnitude suffixes (like `m` or `b`) and nearby negation/forecast words are surfaced as heuristic evidence for human review.

Every preview is persisted as an immutable derived dataset identified by `preview_id` and `preview_hash`, cryptographically binding selected parent datasets, raw/record/metadata hashes, assembled document text, counts, candidates, configuration, and archived extraction code. Normalized preview rows expose document counts for immediate inspection, while candidate numeric spans remain in the raw receipt until explicitly reviewed and published.

## Reviewed publication gates

Publishing features from a preview requires supplying the exact `preview_id` and `preview_hash` along with explicit user approvals:

- **Numeric candidates (`numbers`)**: select each `candidate_id`, assign a `feature_name` and `unit`, specify `value_choice` (`value`, `low`, or `high` for ranges), and optionally attach an evidenced `entity_id` and `date_mention_id`. Unit labels describe the stored figure without converting its numeric value.
- **Document counts (`documents`)**: select each `document_id`, optional evidenced `entity_id`, and built-in `feature_keys` without retyping numbers or writing glue code.

Strict provenance gates enforce every link: only configured companies actually evidenced in a document can be assigned to its features, and optional period links must reference a real extracted date or quarter mention—no current quarter or issuer is auto-filled, and attached period mentions never overwrite `event_time` or `available_at`. Assigned company keys remain `entity_id` values rather than auto-generated security tickers.

Published output is a long-format feature table containing `feature`, `value`, `unit`, entity and period evidence, source dataset/row IDs, document hashes, exact spans, and unchanged source clocks. It chains back to the preview and original parents and propagates simulation flags. Unknown publication clocks stay unknown and continue to fail point-in-time historical eligibility gates wherever required. Human review records explicit researcher assertions rather than independent external verification.

Before committing publication, the backend rejects foreign or stale candidate IDs, unsupported entity/date bindings, unreviewed ranges, and tampered payloads, and deterministically re-runs extraction to detect contradictory resealed previews.

## API, SDK and terminal

Run previews and publications through authenticated `POST /api/research/text-features` with `"action": "preview"` or `"action": "publish"`, or via `Service.text_features(body)`, `LocalClient.text_features(action, **selection)`, and `APIClient.text_features(action, **selection)`.

Preview request:

```json
{
  "action":"preview",
  "dataset_ids":["SAVED_DATASET_ID"],
  "text_fields":["headline","summary"],
  "company_aliases":{"MSFT":["Microsoft","MSFT"]},
  "terms":["revenue","guidance"]
}
```

The response returns `preview_id`, `preview_hash`, `documents`, `candidates`, `feature_definitions`, and any warnings. Publish reviewed document counts directly:

```json
{
  "action":"publish",
  "preview_id":"SAVED_PREVIEW_ID",
  "preview_hash":"EXACT_PREVIEW_HASH",
  "documents":[{
    "document_id":"SELECTED_DOCUMENT_ID",
    "entity_id":"MSFT",
    "feature_keys":["word_count","term_0_count"]
  }]
}
```

To publish reviewed numeric candidates, pass a `numbers` array with `candidate_id`, `feature_name`, `unit`, optional `entity_id` and `date_mention_id`, and `value_choice` (`value`, `low`, or `high`).

From the CLI, run declarative JSON specs without executing code:

```powershell
python -m quantlab text-features --file extraction.json
```

On the **Research** canvas, **Natural Language & Text** combines this reviewed text-extraction workflow with native C++20 analytics (`quantlab-core.exe`) for tokenization, TF-IDF vectorization, cosine similarity, keywords, and lexicon scoring.

## Limits and binary documents

A single preview handles up to 1,000 documents, 1 MiB per document, 10 MiB total selected text, and 10,000 numeric candidates. Configurations support up to 20 companies (10 distinct aliases each), 32 counted `terms`, up to 64 distinct phrases each in optional `positive_terms` and `negative_terms`, and 32 KiB total configuration JSON. Detailed evidence lists are bounded while full literal counts remain accurate unless a document exceeds the 10,000 phrase-match limit.

Binary PDF, imagery, and Parquet snapshots are not decoded directly by `text-features`. For digital PDFs containing embedded text, extract page text first using the built-in [document extraction tool](DOCUMENT_DATA.md) (`python -m quantlab extract-document`, which runs pinned `pypdf==7.3.1` inside the optional isolated Docker research runtime, with no OCR and no host fallback), or import a UTF-8 text export. Spectral imagery and general vision workflows use [raster features](RASTER_FEATURES.md) or native OpenCV 4.12 C++ nodes, while Parquet decoding uses the isolated research runtime—this text tool makes no claim to extract financial tables from scanned images or arbitrary PDF layouts.
