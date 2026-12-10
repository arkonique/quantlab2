# Scoped historical instrument coverage gate

`quantlab.coverage` validates user-supplied or licensed normalized security-master
data and issues an evidence-bound certificate for an explicit, finite instrument
roster and date range. It neither discovers unknown market members nor certifies
market-wide coverage. Successful transport, row quarantine, a source URL, an
artifact hash, or an unverified `complete=true` flag never qualify as coverage
evidence on their own.

QuantLab2's free historical listing workflow cannot pass this gate by itself
because it supplies source listing episodes and retrospective aliases rather than
independently verified persistent identities, original historical aliases,
complete corporate actions, and confirmed economic outcomes. Any missing evidence
is surfaced explicitly as named blockers. To close a declared scope, researchers
import suitable historical data, archive the underlying source files, and supply
a separately reviewed verification registry. The module hardcodes no vendor and
makes no account, API-key, or network calls; it operates strictly as an offline
verification component within QuantLab2's local research workstation.

## API and normalized import

```python
from quantlab.coverage import validate_import, certify, component_hashes, scope_hash

scope = {
    "scope_id": "research-roster-2019",
    "start": "2019-01-01",
    "end": "2020-01-01",
    "security_ids": ["your-persistent-security-id"],
    "asset_types": ["Stock"],
    "venues": ["XNAS"],
}
accepted = validate_import(bundle)
result = certify(scope, bundle, verification_registry=trusted_registry)
```

All scope fields are required, and scope dates define date-level half-open
intervals (`[start, end)`, start inclusive, end exclusive) for a finite named
roster rather than an automatically enumerated market population. Calling
`canonical_scope` sorts the three set-like arrays (`security_ids`, `asset_types`,
and `venues`), and `scope_hash(scope)` hashes that canonical form.

`validate_import` expects a JSON object carrying `schema_version=1`, a `source`
metadata block, and any subset of the component arrays listed below (omitted
arrays default to empty). A partial import can pass structural validation while
still failing certification. To prevent silent data loss, the validator rejects
unknown fields, nonfinite values, aggregate component counts above 200,000
records, or JSON payloads exceeding 32 MiB without truncating rows. The caller is
responsible for archiving the original source files, the canonical normalized
bundle, and the returned `bundle_hash` in QuantLab2's immutable store.

```json
{
  "source_id": "your-licensed-or-reviewed-import",
  "basis": "licensed_provider",
  "artifact_hashes": ["SHA256 of each independently archived source artifact"]
}
```

| Array | Required semantics |
| --- | --- |
| `securities` | Explicit `security_id`, `identity_scope="persistent_security"`, `asset_type`, `lifecycle_status` (`ongoing` or `terminated`), termination date when applicable, and `evidence_refs`. A local UUID or listing episode alone does not establish persistent identity. |
| `reference_membership` | Separately attested expected roster intervals containing `security_id`, `venue`, `start`, `end`, `evidence_refs`, and an `exit_reason` for any exit occurring inside the window. |
| `membership` | Imported venue intervals reconciled exactly against `reference_membership`. |
| `aliases` | `security_id`, `venue`, `symbol`, explicitly bounded `start`/`end` dates, and `evidence_refs`. Unknown start dates and boundary-only symbol changes do not bridge missing history. |
| `events` | Explicit `event_id` (or legacy `assertion_id`), security ID, event type, date-precision effective time, economic terms, and `evidence_refs`. |
| `terminal_values` | Independently evidenced, explicitly confirmed economic outcomes; a missing record is never interpreted as zero. |
| `vintages` | Original publication and revision ledger, evaluated independently of economic completeness. |
| `coverage_declarations` | Preserved provider or user declarations retained for review; their own completeness flags never authorize certification. |

The `lifecycle_status` field accepts only `ongoing` or `terminated` as explicitly
supplied and reviewed master facts; source listing statuses such as `Active` or
`Delisted` are never converted automatically into economic lifecycle states.

Every factual row must carry `evidence_refs`, each referencing an archived
artifact hash, an independently verified registry ID, or an event-reconciler
`{document_id, locator}` pair resolved through
`event_reconciliation.document_bindings` to declared artifact hashes. Hash
matching establishes cryptographic binding to an input artifact, not semantic
truth.

An optional `event_reconciliation` block may carry normalized output from
`security_events.reconcile_manifest` without introducing a runtime import or
dependency on that module. Its securities, aliases, and events are used only when
the corresponding top-level component array is omitted, allowing top-level
`securities` rows to add explicitly reviewed master and lifecycle fields while
preserving the same security IDs. Reviewed `claim_bound_review` assertions are
honored, whereas unreviewed structural or artifact checks are never promoted to
semantic verification, and any reconciler quarantine stays a blocker.
Symbol-change `boundary_only` aliases are retained as supporting evidence without
contributing interval coverage or invalidating separately supplied bounded
reviewed intervals; any remaining alias interval gaps are flagged under
`alias_history_gap`.

## Separate verification registry

The verification registry is a caller-trusted policy input supplied **outside the
imported bundle**. Callers must never synthesize it from the import's own quality
flags or treat an untrusted JSON block as verified merely because it is present.
Each qualified entry names the source or reviewer accepting responsibility for
the declared scope:

```python
trusted_registry = {
    "review-reference": {
        "status": "verified",
        "role": "master_coverage",
        "basis": "licensed_provider_assertion",  # or reviewed_user_assertion,
                                                 # or independent_reconciliation
        "verified_by": "Named source or reviewer",
        "scope_hash": scope_hash(scope),
        "artifact_hashes": bundle["source"]["artifact_hashes"],
        "component_hashes": component_hashes(bundle),
    }
}
```

Together, registry entries (which may split responsibility across multiple
reviewers) must bind identity, reference membership, imported membership,
aliases, corporate actions, and terminal outcomes. Each `component_hashes` entry
hashes the exact resolved normalized array—including empty arrays—because an
empty array alone does not prove the absence of events or terminations without a
qualified scope attestation. Every cited document and artifact hash must be
covered by the attestation, and any subsequent change to a row, evidence binding,
or scope invalidates the matching verification.

Entries carrying `role="official_document"` can support an individual reviewed
event, but they cannot certify master coverage because official notices do not
automatically enumerate all market members or corporate actions. Fundamentally,
the registry represents a semantic attestation by its named authority rather than
cryptographic proof that the authority is accurate; the output certificate
records each vendor or user assertion basis and states explicitly that it is not
an independent external data audit.

## Economic checks and outcome records

Certification enforces strict structural and economic consistency across the
scoped roster. Every scoped `security_id` must have exactly one persistent
security record matching the declared `asset_types`, imported venue membership
must match the reference membership interval unions, and aliases must cover every
membership interval without overlapping venue/symbol ownership across distinct
scoped IDs. Conflict diagnostics group overlaps into sorted prefix-maximum
clusters with bounded ID samples and explicit omitted-detail counts rather than
enumerating quadratic pairs, summarizing output without truncating any input
records.

Any membership exit occurring inside the scope window requires an explicit
`exit_reason` of `venue_transfer`, `termination`, or `universe_exit`. Termination
exits must match the security's lifecycle record, and membership cannot continue
past termination. Legal delisting is never treated as proof that the underlying
instrument ceased economically or settled at zero.

Supported event terms cover `symbol_change`, `alias_interval`, `delisting`,
`trading_suspension`, `cash_merger`, `split`, and `dividend`. Splits accept
either bounded positive integers (`new_shares` and `old_shares`) or an explicit
positive ratio; cash amounts accept finite nonnegative numbers or decimal strings
with at most 12 fractional digits paired with explicit three-letter currency
codes. Unsupported or unresolved event types block certification so economic
terms are never guessed.

A terminal or event-payment outcome row has the following form:

```json
{
  "security_id": "your-persistent-security-id",
  "purpose": "terminal",
  "kind": "confirmed_cash",
  "status": "confirmed",
  "effective_date": "2019-10-02",
  "value": "54.20",
  "currency": "USD",
  "evidence_refs": ["an archived artifact hash"]
}
```

Outcome values use the same per-original-security-unit basis as the underlying
event entitlement; the gate never infers contract multipliers, currency
conversions, discounting, or return calculations. The `purpose` field must be set
explicitly to `terminal` or `event_payment`, and supported confirmed `kind`
values are `confirmed_cash`, `confirmed_recovery`, `verified_zero`,
`confirmed_conversion`, and `confirmed_payment`. Confirmed conversions require a
resolved successor security and a positive conversion ratio, while verified zeros
require an explicit confirmed zero record rather than a missing value. Announced
merger terms, a last traded price, an unconfirmed dividend, or a legal delisting
date never substitute for a confirmed outcome.

Every terminated scoped instrument requires a `terminal` outcome dated on or
after its reported economic termination; an ordinary `event_payment` cannot close
out the security or stand in for final redemption or recovery. Likewise, any cash
event whose stated payment falls before scope end requires a matching confirmed
outcome referencing that event's normalized `event_id` with matching currency and
per-unit amount. Documented entitlements from the event reconciler do not provide
payment confirmation, and actual settlement dates—including settlements after the
scope window—are preserved rather than backdated to announcement, ex-date, or
delisting.

## Original-vintage certification and receipts

Economic completeness and original-vintage completeness are reported separately.
Under default settings, a bundle can pass with `scope_complete=true` and
`original_vintage_complete=false`; setting `require_original_vintage=True` causes
missing vintage evidence to block overall certification even when all economic
checks pass.

Qualifying for original-vintage completeness requires a separate registry entry
with `role="original_vintage_coverage"` bound to the revision ledger hash. Every
scoped fact must supply a timezone-qualified `available_at` timestamp and
`publication_basis="verified_original_publication"`, and its exact fact hash must
appear in `vintages` with a unique `revision_id`, `record_hash`, `published_at`,
and `evidence_refs`. Additional historical versions must include their full
`historical_record` payload matching `record_hash`. The validator verifies that
publication times agree, supersession ancestors exist, revisions never predate
their ancestors, and revision graphs remain acyclic; a filing date or local
retrieval timestamp is never substituted for an unknown historical publication
time.

Every certification run produces a receipt containing scope, bundle, registry,
and component hashes, the module's source-code identity (captured from source
bytes at import time so later disk edits cannot be misattributed to already
loaded code), per-component results, economic and vintage blockers, assertion
bases, and a deterministic `receipt_hash`. The gate writes nothing to disk; the
host application archives both inputs and receipts for replay through QuantLab2's
immutable store and reporting pipeline.

Finally, `global_complete` is always `false`. Passing this gate makes no claim
about unlisted instruments, outside periods, market-wide universes, price
histories, index constituents, execution realism, or complete return series.
Market-wide US original-vintage coverage remains blocked until separately
qualified data and evidence satisfy that broader scope.
