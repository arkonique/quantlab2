# Official security-event evidence

`reconcile_manifest(manifest, raw_artifacts, *, trusted_authorities,
verification_registry=None, knowledge_as_of=None)` is a pure offline operation.
It does not fetch documents, infer identities from tickers, create a permanent
identifier, calculate returns or treat a delisting as a cashflow.

The exact input structure is:

```json
{
  "schema_version": 1,
  "name": "Explicitly reviewed finite evidence bundle",
  "documents": [{
    "document_id": "nasdaq-meta-change",
    "authority_id": "nasdaq",
    "source_url": "https://m.nasdaqtrader.com/TraderNews.aspx?id=ECA2022-125",
    "raw_hash": "<Store.blob canonical JSON SHA256>",
    "first_observed_at": "2026-12-06T12:00:00Z",
    "published": {"value": "2022-06-03", "precision": "date"}
  }],
  "issuers": [{
    "issuer_id": "qli:00000000-0000-0000-0000-000000000001",
    "name": "Meta Platforms Inc",
    "external_ids": [{"scheme": "CIK", "value": "0001326801"}],
    "evidence_refs": [{"document_id": "nasdaq-meta-change", "locator": "Issuer name"}],
    "evidence_status": "reviewed_assertion",
    "verification_ref": "review-issuer"
  }],
  "securities": [{
    "security_id": "qls:00000000-0000-0000-0000-000000000002",
    "issuer_id": "qli:00000000-0000-0000-0000-000000000001",
    "description": "Class A common stock",
    "external_ids": [{"scheme": "CUSIP", "value": "30303M102"}],
    "source_listing_ids": [{"source_id": "alpha_listings", "listing_id": "<explicit provider episode hash>"}],
    "evidence_refs": [{"document_id": "nasdaq-meta-change", "locator": "Class A common stock and unchanged CUSIP"}],
    "evidence_status": "reviewed_assertion",
    "verification_ref": "review-security"
  }],
  "assertions": [{
    "assertion_id": "meta-symbol-change-v1",
    "event_key": "meta-class-a-symbol-change-2022",
    "event_type": "symbol_change",
    "security_id": "qls:00000000-0000-0000-0000-000000000002",
    "effective": {"value": "2022-06-09", "precision": "date"},
    "announced": {"value": "2022-05-31", "precision": "date"},
    "terms": {"venue": "NASDAQ", "from_symbol": "FB", "to_symbol": "META"},
    "evidence_refs": [{"document_id": "nasdaq-meta-change", "locator": "Symbol change and effective date"}],
    "evidence_status": "reviewed_assertion",
    "verification_ref": "review-change",
    "supersedes": []
  }],
  "coverage_declarations": []
}
```

These UUIDs are explicit example **local** labels, not source-assigned IDs.
Supply stable `qli:UUID` issuer IDs and separate `qls:UUID` security IDs. CIK is
an issuer identifier and cannot substitute for a security identifier. A source
listing binding is always an explicit `{source_id, listing_id}` mapping backed
by the security's reviewed evidence; it is never a symbol-only join.

`raw_artifacts` maps each document's `raw_hash` to the exact JSON/string payload
previously archived by `Store.blob`. The hash is `digest(payload)`, the platform's
canonical JSON content hash. This differs from a PDF's byte hash unless the
archived payload explicitly contains those bytes in an agreed encoding.

The separate caller-supplied trust policy is keyed by `authority_id`:

```json
{
  "nasdaq": {
    "hosts": ["m.nasdaqtrader.com", "www.nasdaqtrader.com"],
    "kind": "exchange",
    "basis": "Explicitly approved official Nasdaq publication hosts"
  },
  "sec": {
    "hosts": ["www.sec.gov"],
    "kind": "regulator",
    "basis": "Explicitly approved SEC archive host"
  }
}
```

Allowed kinds are `exchange`, `regulator` and `issuer`. URL hosts must match
exactly and URLs must use HTTPS without credentials. Hash agreement and an
allowlisted hostname establish artifact/metadata consistency; they do not prove
that the text supports an extracted fact or that an offline payload originated
at that URL.

For each record marked `reviewed_assertion`, `verification_ref` must resolve in
the separate verification registry:

```json
{
  "review-change": {
    "status": "reviewed",
    "reviewer": "Explicit human or identified provider review authority",
    "reviewed_at": "2026-12-06T12:05:00Z",
    "claim_hash": "<claim_hash(the exact input assertion)>",
    "raw_hashes": ["<all referenced document raw hashes>"]
  }
}
```

`claim_hash(record)` excludes only `evidence_status` and `verification_ref`.
Reviews therefore bind the actual claim, terms, IDs, dates, evidence locators and
supersession references. The default `extracted_validated` status establishes
structural validation and source-artifact binding, **not reviewed semantic
truth**. Neither status is automatic external certification. A caller must trust
the named review authority separately.

Supported event types and terms:

| Type | Required terms |
|---|---|
| `symbol_change` | `venue`, `from_symbol`, `to_symbol` |
| `alias_interval` | `venue`, `symbol`, explicit `valid_from` and `valid_to` timepoints |
| `delisting` | `venue`; optional `reason` |
| `trading_suspension` | `venue`; optional `end` timepoint and `reason` |
| `cash_merger` | `cash_per_share` decimal string and `currency`; optional explicit acquirer issuer ID, conditions and payment date |
| `split` | Positive integer `new_shares` and `old_shares` |
| `dividend` | `cash_per_share` decimal string and `currency`; optional record/payment timepoints and conditions |

Timepoints always have `{value, precision}`. Dates remain dates; timestamps
require an explicit timezone. `effective` is required; `announced` is optional.
`alias_interval.effective` must equal its explicit `valid_from`. A symbol-change
notice establishes a boundary, not a complete interval back to IPO. Complete
alias intervals require separately stated evidence. Cash-merger and dividend
terms establish asserted entitlements, not confirmed payment, settlement,
terminal security value or realized return.

Optional finite `coverage_declarations` contain `declaration_id`, `security_id`,
`start`, `end` (ISO dates), `event_types`, `completeness` (`complete`, `partial` or
`unknown`), a `statement`, `evidence_refs`, `evidence_status` and optional
`verification_ref`. They remain source/reviewer claims; the reconciler's global
`coverage.complete` remains false. A separate coverage gate must check the
declared scope, review authority, roster, aliases, lifecycle and economic outcomes.

The deterministic output contains `documents`, `document_bindings`, `issuers`,
`securities`, normalized `events`, `aliases`, `coverage_declarations`,
`supersession_lineage`, `quarantined`, input/trust/review hashes and
`engine.source_sha256` captured at module import. `reconciliation_hash` binds
the complete result. `known_from` is no earlier than the referenced source
receipt, identity evidence and applicable review. A supplied knowledge cutoff
gates all those dependencies. Original publication validity remains distinct
from retrospective economic evidence.

## Resolving provider listing rows

`resolve_listing(rows, reconciliation, effective_date, knowledge_as_of=None)`
returns a deterministic overlay with a `resolution_hash`. It verifies the
reconciliation hash before use. Only an exact reviewed security mapping for
`{source_id, listing_id}` can supply a local security ID. It never falls back to
a symbol, name, CIK or nearest-date match.

Each output row retains `provider_row` unchanged, plus `provider_symbol` and
`provider_name`. The separate `security_id`, `issuer_id`, `economic_symbol` and
`economic_venue` describe the explicitly evidenced overlay. `alias_resolution`
is `verified`, `unresolved` or `conflict`, with `reasons` and
`alias_assertion_ids`. A verified symbol needs a reviewed **bounded**
`alias_interval` containing the query date. Intervals use their explicitly
asserted start-inclusive/end-exclusive bounds; transition-only aliases with
unknown starts or ends cannot satisfy this condition.

`trading_eligibility` is independent of alias identity. It remains uncertified
by default. Reviewed suspension, cash-conversion and venue-specific legal
delisting reports can supply restrictive signals, while the effective day
remains intraday-unknown at date precision. A prior restriction is never relaxed
merely because a later event has a coarser effective date. No resumption,
relisting or positive trading permission is inferred. Documented cash terms
still do not establish a confirmed payment or terminal return.

Raw source `first_observed_at`, normalized `announced`, `effective` and final
dependency-aware `known_from` remain separate. A reviewed exact announcement
timestamp may be retained as `available_at` with an explicit asserted-timestamp
basis; `original_vintage_verified` remains false. Date-only announcements keep
`available_at` null. Consumers must gate `known_from` as well as any asserted
announcement time; the reconciler and resolver do so when a cutoff is supplied.

The result always has `coverage_promoted=false`. Correctly resolving one
security alias does not certify the membership roster, every intervening action,
price history, terminal economics or original historical publication vintages.
