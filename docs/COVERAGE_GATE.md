# Scoped historical instrument coverage gate

`quantlab.coverage` validates user-supplied or licensed normalized master data
and produces an evidence-bound certificate for an explicit finite roster and
date range. It does not find unknown market members or certify the whole US
market. Successful transport, quarantining bad rows, a source URL, an artifact
hash and an arbitrary `complete=true` field are not coverage evidence.

The current free historical listing workflow cannot pass this gate by itself:
it provides source episodes and retrospective aliases, not independently
verified persistent identity, original aliases, complete corporate actions or
confirmed economic outcomes. Missing evidence is returned as named blockers.
The software path for closing a declared scope is to import suitable historical
data, archive its source files and supply a separately reviewed verification
registry. No vendor is hardcoded and no account, API key or network call is used
by this module.

## API and normalized import

```python
from quantlab.coverage import validate_import, certify, component_hashes, scope_hash

scope = {
    "scope_id": "research-roster-2019",
    "start": "2019-01-01", "end": "2020-01-01",
    "security_ids": ["your-persistent-security-id"],
    "asset_types": ["Stock"], "venues": ["XNAS"],
}
accepted = validate_import(bundle)
result = certify(scope, bundle, verification_registry=trusted_registry)
```

Scope dates are date-level, half-open intervals: start included, end excluded.
All scope fields are required. `canonical_scope` sorts the three set-like arrays;
`scope_hash(scope)` hashes that canonical form. Scopes identify a finite named
roster, not an automatically enumerated market population.

`validate_import` accepts a JSON object with `schema_version=1`, a `source`
object and the component arrays below. Omitted arrays are empty. A partial
import can be structurally accepted while failing certification. Unknown fields,
nonfinite values, more than 200,000 aggregate component records or a JSON body
larger than 32 MiB are rejected; no rows are silently truncated. The caller
archives the original files, canonical normalized bundle and returned
`bundle_hash` in the existing immutable store.

```
{
  "source_id": "your-licensed-or-reviewed-import",
  "basis": "licensed_provider",
  "artifact_hashes": ["SHA256 of each independently archived source artifact"]
}
```

| Array | Required meaning |
| --- | --- |
| `securities` | Explicit `security_id`, `identity_scope="persistent_security"`, `asset_type`, `lifecycle_status` (`ongoing` or `terminated`), termination date when applicable, and evidence references. A local UUID or listing episode alone does not establish persistence. |
| `reference_membership` | Separately attested expected roster intervals: `security_id`, `venue`, `start`, `end`, evidence references and an `exit_reason` for exits inside the window. |
| `membership` | Imported intervals to reconcile exactly against the declared reference roster. |
| `aliases` | `security_id`, `venue`, `symbol`, explicit bounded start/end and evidence references. Unknown starts and boundary-only symbol-change observations do not fill history. |
| `events` | Explicit `event_id` (or legacy `assertion_id`), security ID, event type, date-precision effective time, terms and evidence references. |
| `terminal_values` | Explicit confirmed economic outcomes, independently evidenced; their absence is never interpreted as zero. |
| `vintages` | Original publication/revision ledger, checked separately from economic completeness. |
| `coverage_declarations` | Preserved declarations for review; their own completeness labels do not authorize certification. |

The exact `lifecycle_status` labels are `ongoing` and `terminated`. They must be
supplied and reviewed as master facts; source listing labels such as `Active`
or `Delisted` are not automatically converted into an economic lifecycle.

Every factual row needs `evidence_refs`. A reference can be an archived artifact
hash, an independently verified registry ID, or the event reconciler's
`{document_id, locator}` object. Document references resolve through
`event_reconciliation.document_bindings` to declared artifact hashes. Hash
agreement establishes binding, not semantic truth.

`event_reconciliation` can contain the normalized output of
`security_events.reconcile_manifest`. Its securities, aliases and events are
used only when the corresponding top-level component is omitted. There is no
runtime import or dependency on that module. Top-level security records can
carry additional explicitly reviewed master/lifecycle fields while retaining
the same provided security IDs. Reviewed `claim_bound_review` assertions are
supported; unreviewed structural/artifact validation is not promoted to semantic
verification. Reconciler quarantines remain blockers. Symbol-change
`boundary_only` aliases are retained as evidence but do not contribute interval
coverage and do not invalidate separately supplied bounded reviewed intervals.
Missing actual intervals are reported by `alias_history_gap`.

## Separate verification registry

The registry is a caller-trusted policy input, **outside the imported bundle**.
Do not manufacture it from the import's own quality flags or accept it as trusted
merely because a user included a JSON field. Each qualified entry identifies the
named source/reviewer who accepts responsibility for the stated scope.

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

The registry must bind identity, population/reference membership, imported
membership, aliases, actions and terminal outcomes. Entries may divide those
components among multiple reviewers. The component hashes are exact hashes of
the resolved normalized arrays, including empty arrays. A qualified scope
attestation is still required for a no-event or no-termination case; an empty
array does not prove absence. All cited document/artifact hashes must be covered
by the attestation. Changing a row, evidence binding or scope invalidates its
matching verification.

An entry with `role="official_document"` can support an individual reviewed
event but cannot certify master coverage. Official notices do not automatically
describe all market members or all corporate actions. A registry is a semantic
attestation by its named authority, not a cryptographic proof that the authority
is correct. The result records its vendor/user assertion basis and explicitly
states that this is not an independent external data audit.

## Economic checks and outcome records

Every scoped ID must have exactly one persistent security record and match the
declared asset classes. Imported venue membership must match reference interval
unions. Aliases must cover each membership interval, and overlapping ownership
of the same venue/symbol by different scoped IDs blocks certification. Conflict
diagnostics use sorted prefix-maximum clusters, with bounded ID samples and
explicit omitted-detail counts, rather than quadratically enumerating pairs.
No input data is truncated by that diagnostic summarization.

Interior membership exits require `venue_transfer`, `termination` or
`universe_exit`. Termination exits must agree with the security lifecycle;
membership cannot continue beyond termination. Legal delisting is not assumed
to mean the underlying security ceased economically or that its last price was
zero.

Supported event terms include `symbol_change`, `alias_interval`, `delisting`,
`trading_suspension`, `cash_merger`, `split` and `dividend`. Splits accept bounded
positive integer `new_shares`/`old_shares` or an explicit positive ratio. Cash
amounts accept finite nonnegative numbers or decimal strings with at most twelve
fractional digits. Three-letter currencies are explicit. Unsupported or
unresolved event types remain blockers; no economic terms are guessed.

A terminal/outcome row specifies:

```
{
  "security_id": "your-persistent-security-id",
  "purpose": "terminal",
  "kind": "confirmed_cash",
  "status": "confirmed",
  "effective_date": "2019-10-02",
  "value": "54.20", "currency": "USD",
  "evidence_refs": ["an archived artifact hash"]
}
```

Values use the same per-original-security-unit basis as the event entitlement;
no contract multiplier, currency conversion, discounting or return calculation
is inferred. A confirmed conversion additionally needs a resolved successor
security and positive conversion ratio. A verified zero requires an explicit
confirmed zero record. Announced merger consideration, a last trade, an
unconfirmed dividend or a legal delisting date cannot substitute for a confirmed
outcome. A terminated scoped instrument needs a terminal outcome at or after its
reported economic termination.
`purpose` is explicitly `terminal` or `event_payment`. Other confirmed kinds
are `confirmed_recovery`, `verified_zero`, `confirmed_conversion` and
`confirmed_payment`. An ordinary confirmed event payment cannot implicitly
close the security or stand in for its final redemption/recovery.

Cash events whose stated payment falls before the scope end need a corresponding
confirmed outcome referencing the normalized event's `event_id`. Currency and
per-unit amount must agree. The event reconciler's documented entitlements do not
provide this confirmation. Actual settlement dates are retained, including
later settlements; they are not backdated to announcement, ex-date or delisting.

## Original-vintage certification and receipts

Economic completeness and original-vintage completeness are separate outputs.
Default certification may report `scope_complete=true` and
`original_vintage_complete=false`. With `require_original_vintage=True`, missing
vintage evidence blocks overall status even if the economic checks pass.

Original-vintage qualification requires a separate registry role
`original_vintage_coverage` binding the revision ledger hash. Every scoped fact
needs a timezone-qualified `available_at` and
`publication_basis="verified_original_publication"`. Each exact fact hash must
appear in `vintages` with a unique `revision_id`, `record_hash`, `published_at`
and evidence references. Extra historical versions require their complete
`historical_record` payload matching that hash. Publication times must agree,
supersession ancestors must exist, revisions cannot predate ancestors and cycles
are rejected. A filing day or current retrieval time is never substituted for an
unknown historical publication timestamp.

Receipts contain scope/bundle/registry/component hashes, source code identity,
component results, economic and vintage blockers, assertion bases and a
deterministic `receipt_hash`. Source bytes are bound at module import so a
long-lived process cannot attribute a later disk edit to code it already loaded.
The gate performs no writes; the application archives this module and the full
inputs for replay using its existing store/report mechanism.

`global_complete` is always false. The certificate makes no claim about other
assets, periods, market universes, price history, index constituents, execution
or a complete return series. Complete all-US original-vintage coverage remains
blocked until separately qualified data and evidence actually meet that scope.
