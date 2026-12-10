# Official security-event evidence

`reconcile_manifest(manifest, raw_artifacts, *, trusted_authorities, verification_registry=None, knowledge_as_of=None)` is a pure offline reconciliation step. It issues no network requests, never infers security identity from ticker strings, never fabricates permanent identifiers, calculates no returns, and never treats a delisting notice as a cash flow.

## Manifest structure and identities

The reconciler expects the following manifest schema:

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

The `qli:UUID` issuer IDs and `qls:UUID` security IDs shown above are caller-managed **local** identifiers, not vendor-assigned permanent IDs; always keep issuers and securities separate, since a CIK identifies an issuer rather than a share class or security. Linking to provider listings requires an explicit `{source_id, listing_id}` entry supported by the security's reviewed evidence rather than a symbol-only join.

`raw_artifacts` maps each document's `raw_hash` to the exact canonical JSON or string payload previously archived via `Store.blob`. Because `raw_hash` uses QuantLab2's canonical JSON hash (`digest(payload)`), it differs from a raw PDF byte digest unless the archived blob explicitly encodes those file bytes under an agreed convention.

## Trust policy and verification registry

Callers supply a separate trust policy keyed by `authority_id`:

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

Valid `kind` values are `exchange`, `regulator`, and `issuer`. Document URLs must use HTTPS with no embedded credentials and match an allowlisted hostname exactly. Keep in mind that matching a content hash and allowlisted hostname verifies structural consistency between artifact and metadata—it does not prove that the underlying document text supports an extracted claim or that an offline file actually originated at that URL.

Every record labelled `reviewed_assertion` must point its `verification_ref` to an entry in the separate `verification_registry`:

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

`claim_hash(record)` hashes the complete record excluding only `evidence_status` and `verification_ref`, binding the review to the exact IDs, terms, dates, evidence locators, and supersession references. Records carrying the default `extracted_validated` status confirm schema validity and artifact binding only, **not reviewed semantic truth**. Neither status implies independent external certification; the caller decides whether to trust the named reviewer.

## Event types, timepoints, and coverage declarations

| Type | Required terms |
| --- | --- |
| `symbol_change` | `venue`, `from_symbol`, `to_symbol` |
| `alias_interval` | `venue`, `symbol`, explicit `valid_from` and `valid_to` timepoints |
| `delisting` | `venue`; optional `reason` |
| `trading_suspension` | `venue`; optional `end` timepoint and `reason` |
| `cash_merger` | `cash_per_share` decimal string and `currency`; optional explicit acquirer issuer ID, conditions, and payment date |
| `split` | Positive integer `new_shares` and `old_shares` |
| `dividend` | `cash_per_share` decimal string and `currency`; optional record/payment timepoints and conditions |

All timepoints carry `{value, precision}`: calendar dates stay at date precision without fabricated midnight timestamps, and timestamps require an explicit timezone. `effective` is mandatory while `announced` is optional. For `alias_interval`, `effective` must equal `valid_from`. A `symbol_change` notice establishes only a transition boundary rather than a full symbol lifetime back to IPO; bounded alias intervals require dedicated supporting evidence. Likewise, `cash_merger` and `dividend` terms record asserted entitlements rather than confirmed settlement, terminal value, or realized returns.

Optional finite `coverage_declarations` supply `declaration_id`, `security_id`, `start` and `end` ISO dates, `event_types`, `completeness` (`complete`, `partial`, or `unknown`), `statement`, `evidence_refs`, `evidence_status`, and an optional `verification_ref`. These remain source or reviewer claims—the reconciler keeps its global `coverage.complete` set to `false`, leaving complete-roster, alias, lifecycle, and economic checks to an explicit downstream coverage gate.

## Deterministic output and knowledge gating

The reconciliation output contains `documents`, `document_bindings`, `issuers`, `securities`, normalized `events`, `aliases`, `coverage_declarations`, `supersession_lineage`, `quarantined`, input/trust/review digests, and `engine.source_sha256` captured at module import, all sealed under `reconciliation_hash`. Each item's `known_from` timestamp cannot precede its referenced source receipt, identity evidence, or review timestamp, and passing `knowledge_as_of` gates all of those dependencies simultaneously. Original historical publication validity remains distinct from retrospective economic evidence.

## Resolving provider listing rows

`resolve_listing(rows, reconciliation, effective_date, knowledge_as_of=None)` verifies `reconciliation_hash` before running and produces a deterministic overlay sealed with `resolution_hash`. Local security IDs attach strictly through an exact reviewed `{source_id, listing_id}` mapping; the resolver never falls back to matching by symbol, issuer name, CIK, or nearest date.

Each output entry preserves `provider_row` intact alongside `provider_symbol` and `provider_name`, while placing overlaid fields in `security_id`, `issuer_id`, `economic_symbol`, and `economic_venue`. `alias_resolution` reports `verified`, `unresolved`, or `conflict` together with `reasons` and `alias_assertion_ids`. Achieving `verified` requires a reviewed, **bounded** `alias_interval` (start-inclusive, end-exclusive) containing `effective_date`; open-ended transition notices without explicit start and end bounds never qualify.

`trading_eligibility` is tracked independently of alias identity and stays uncertified by default. Reviewed trading suspensions, cash conversions, and venue-specific legal delistings can contribute restrictive flags—with date-precision effective days remaining intraday-unknown and coarser later dates never relaxing an earlier restriction—while no resumption, relisting, or affirmative permission to trade is ever inferred. Documented cash-merger terms still do not establish confirmed payout or terminal return.

Raw `first_observed_at`, normalized `announced`, `effective`, and dependency-aware `known_from` clocks remain distinct. When a reviewed assertion supplies an exact announcement timestamp, it may populate `available_at` with an explicit asserted-timestamp basis while `original_vintage_verified` remains `false`; date-only announcements keep `available_at` as `null`. Downstream consumers must gate both `known_from` and any asserted announcement clock, as the reconciler and resolver do whenever `knowledge_as_of` is provided.

Every resolution returns `coverage_promoted=false`: resolving individual security aliases never certifies full universe membership, intervening corporate actions, price series, terminal economics, or original historical publication vintages.
