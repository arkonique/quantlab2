# Text-to-number research tools

The deterministic text tool works on saved news fields and imported UTF-8 files.
It provides usable per-document counts and reviewable numeric evidence without
user-written code, provider requests, an LLM, network access or credential reads.
It does not classify sentiment, infer issuer ownership or certify an accounting
interpretation.

## Preview

Choose 1–10 saved dataset IDs and explicit top-level text fields such as
`headline`, `summary` or `body`. An imported UTF-8 text file can be selected
directly without text fields. News identifiers, URLs and event/publication fields
can be mapped explicitly. The default clock fields are `event_time` and
`available_at`; absent values stay unknown. Local receipt clocks are retained
from source records, rather than replaced with extraction time.

Company aliases are a user-curated mapping, for example
`{"MSFT":["Microsoft","MSFT"]}`. Counted terms are literal phrases such as
`["revenue","guidance"]`. Matching a name is evidence that the text mentions an
alias; it does not independently identify an issuer, stock listing or ownership.

The preview includes:

- Per-document character, lexical-token, numeric-mention, company-alias, term,
  negation-word and forecast/modal-word counts, including separate configured
  company/term counts.
- Numeric values with source currency, magnitude, percentage, basis-point and
  range evidence. Examples include `USD 1.2 billion`, `C$3 to 5 million`, `12%`,
  `25 bp`, scientific notation and financial currency parentheses.
- Exact matched text, sentence/context, document SHA-256, source dataset/row
  identity and character spans. Offsets count Unicode code points, not UTF-16
  units. A document consists of the exact selected source field strings joined
  by newlines; an imported text file retains its original UTF-8/BOM/newlines.
- Company/date mentions and negation/forecast hints for review. Recognized date
  and quarter expressions are excluded from numeric quantities. Scripts,
  styles, markup attributes and URLs are excluded from lexical analysis without
  executing or following anything; source text remains inert evidence.

Currency symbols such as `$` and `¥` stay unresolved. Percentages retain percent
points (`12%` is `12`), and basis points retain basis-point values. No conversion
to fractions, another currency, shares or fiscal quarters is inferred. Mixed
measures such as “grew 12% to USD 3 billion” remain separate candidates. Ranges
retain low/high bounds; no midpoint is invented. Short magnitude suffixes and
nearby negation/forecast words are heuristic evidence requiring review.

The preview is saved as an immutable derived dataset. Its `preview_id` and
`preview_hash` bind selected parents, raw/record/metadata hashes, document text,
counts, candidates, configuration and archived extraction code. The preview's
normalized rows contain document counts for inspection; number candidates remain
in its retained raw receipt.

## Reviewed publication

Publication requires the exact preview ID/hash and explicit selections:

- For numeric candidates, supply a feature name and unit, optional evidenced
  entity/date IDs, and a specific bound for a range. Unit labels describe the
  retained numeric value; changing a label does not convert the value.
- For document counts, select the document and built-in feature keys. Units are
  counts. No custom code or manual retyping of numeric values is required.

Only configured companies with evidence in the document can be assigned.
Optional period evidence must select an existing date/quarter mention; no current
quarter or issuer is filled in automatically. Publication does not turn that
period into the event or release timestamp. Company IDs remain `entity_id`
values, not automatically created security symbols.

The resulting long feature table contains `feature`, `value`, `unit`, entity and
period evidence, source identities, document hashes, exact spans and unchanged
source clocks. It links the preview and all original parents and propagates
simulation labels. Unknown publication remains unknown and still fails the
existing native models' historical-eligibility requirements when required.
User review records assertions; it is not independent verification.

## API, SDK and terminal

Use authenticated `POST /api/research/text-features` with `action: preview` or
`action: publish`. The same operation is available through
`Service.text_features(body)`, `LocalClient.text_features(action, **selection)`
and `APIClient.text_features(action, **selection)`.

```json
{
  "action":"preview",
  "dataset_ids":["SAVED_DATASET_ID"],
  "text_fields":["headline","summary"],
  "company_aliases":{"MSFT":["Microsoft","MSFT"]},
  "terms":["revenue","guidance"]
}
```

The response contains `preview_id`, `preview_hash`, `documents`, `candidates`,
`feature_definitions` and warnings. A reviewed publication can select ordinary
counts directly:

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

For numbers, use `numbers` entries containing `candidate_id`, `feature_name`,
`unit`, optional `entity_id`/`date_mention_id`, and `value_choice` (`value`, `low`
or `high`). The backend rejects foreign/stale candidates, invented assignments,
unreviewed ranges and changed evidence. It recomputes deterministic extraction
before publication to detect contradictory resealed previews.

The terminal accepts these declarative specifications without executing code:

```powershell
python -m quantlab text-features --file extraction.json
```

## Bounds and binary documents

Inputs allow 1,000 documents, 1 MiB per document, 10 MiB total selected text and
10,000 numeric candidates. Configure at most 20 companies, ten aliases per
company and 32 terms. Evidence lists are bounded; full literal counts remain
available unless the explicit per-document phrase-match limit is exceeded.

PDF, imagery and Parquet remain retained binary assets. The current pinned
scientific runtime does not bundle a PDF text/OCR extractor, and this operation
does not install one on the host. Supply a UTF-8 export or saved textual news
fields. Image analysis and Parquet decoding remain available through their
separate explicitly selected research-code paths. This text tool makes no
claim to extract earnings figures from image pixels or arbitrary PDF layouts.
