# Data integrity and historical availability

`quantlab.data_engineering` supplies explicit transformations for records that
already exist in the local registry. It does not infer market calendars, source
licenses, missing prices, adjusted-price conventions, or publication timestamps.
The C++ engine still performs numerical research methods.

Every supported observation has an `event_time`; `available_at` identifies when
that specific revision was public, and `retrieved_at` identifies system receipt.
Those three times are distinct. Intraday event times and all publication/receipt
times require an ISO timestamp with timezone. Date-only event labels are accepted
as UTC midnight day labels and marked `event_time_precision="date"`. They are not
exchange-close timestamps. No date-only publication time is accepted as verified.
Official economic labels `YYYY`, `YYYY-MM`, `YYYY-Qn`/`YYYYQn`, and BLS
`YYYY-M01` through `YYYY-M12` are mapped to UTC period starts with explicit
`year`, `month`, or `quarter` precision. `event_time_label` preserves the original
label. These labels never provide a publication time or imply period-end timing.
BLS `M13` annual-average labels are deliberately not treated as a thirteenth
month and are rejected until a separate annual-average convention is supplied.

## Record diagnostics

`inspect_records(records)` returns record/entity coverage, unique event counts,
duplicate/revision groups, out-of-order events, missing/invalid timestamps, and
invalid/nonpositive closes. It does not mutate records. Duplicate keys use UTC
instants, so two offset representations of one instant are the same event.
Entities come from `symbol`, `series`, or `entity_id`, with an explicit unassigned
bucket if none exists. Coverage is the supplied sample, not a complete universe.
Freshness cannot be asserted without a source-specific cadence/release calendar.

## Historical revisions

`asof_records(records, as_of, knowledge_cutoff=None)` selects the latest eligible
revision per entity/event. Both its economic event and verified publication time
must be at or before `as_of`. Unknown publication times are excluded; invalid or
timezone-ambiguous times fail validation. Revisions tied at the same publication
time must agree semantically; a conflicting tie raises an error. Repeated downloads
of the same observation can differ in receipt time without becoming a new economic
revision. UTC normalization precedes identity checks and ordering.

The optional `knowledge_cutoff` separately requires `retrieved_at` at or before
that cutoff. Without it, historical-source publication governs eligibility even
if this workstation downloaded the source later. This distinction permits either
economic historical reconstruction or replay of what this installation actually
possessed; one is never silently substituted for the other.

This function cannot reconstruct an unpublished old revision from a vendor's
current revised value. The vendor must actually supply revision-specific values
and availability metadata. A timestamp field alone does not certify provenance.

## Exact multi-asset alignment

`align_prices(records, symbols=None, as_of=None)` creates:

- `prices`: rows of common event times, columns in the requested symbol order.
- `timestamps`: normalized UTC event timestamps.
- `symbols`: the preserved explicit order, or deterministic sorted entity names.
- `publication_times`: source publication timestamps for each price cell.
- `available_indices`: the first supplied common close at or after publication,
  conservatively no earlier than that price's own event row.
- `dropped_noncommon` and warnings describing missing alignment and unknown timing.

Alignment uses **exact timestamp intersection**. It does not forward fill, infer
holidays, snap asynchronous quotes, fabricate closes, or backfill revisions.
Unresolved duplicate prices raise an error unless an explicit `as_of` cutoff
selects one revision. Publication after the final common close, or unknown
publication, yields a null availability index. A null index must never be replaced
with the event index in a historical strategy. A price claiming publication before
its event label is flagged for review and conservatively available no earlier than
its event row.

Positive closes are normal prices. A zero close requires the explicit observation
marker `delisted=true`; otherwise it is rejected rather than treated as a total
loss. The zero state must remain absorbing. The function cannot establish a
survivorship-free universe from an incomplete list of symbols. Single-instrument
methods that require strictly positive prices may still reject this panel.

`align_series(records, field="value", symbols=None, as_of=None)` uses the same
exact-time/publication/revision rules for signed finite economic levels. Its
numeric matrix is named `values`, not `prices`. Negative rates, zero inflation,
or signed spreads remain levels; no return conversion, positive-price constraint,
or delisting interpretation is applied. This permits stationarity, OU, and Kalman
workflows to preserve macro period labels and historical-availability warnings.

## Publication-safe feature joins

`asof_join(observations, features, entity_key="symbol")` adds a `features` mapping
to every observation while retaining observation order. Feature names use
`feature`, `feature_name`, or `series`, falling back to `value`. Entity matching is
exact on `entity_key`; global/macro broadcasts must be explicitly prepared by the
researcher. Features with unknown publication times do not join.

At each observation event time, an eligible feature's economic period and its
specific revision's publication time must both have arrived. For each feature
name, the newest eligible economic period is chosen, followed by its newest
eligible revision. This prevents a later correction from overwriting old feature
values and prevents pre-announced future economic observations from becoming
realized values. Forecast-event modeling requires a separate explicit feature
convention. A chronological sweep of eligibility times avoids rescanning the
complete feature history for every observation.

## Corporate-action transformation

`corporate_action_adjust(records, actions, as_of=None, price_basis="raw")` builds
forward total-return wealth from raw closes. The caller must explicitly declare
raw basis, either through the function argument or every record's `price_basis`.
Known adjusted/total-return inputs and previous outputs are rejected to prevent
double adjustment. The raw `close` remains intact; output adds `total_return`,
`total_return_index` (initial value 100), `split_ratio`, and `dividend_cash`.
Derived availability is conservative: interval-return availability uses both
endpoint prices and relevant actions; cumulative-wealth availability retains all
earlier dependencies. Output `available_at` reflects cumulative-wealth availability,
while `raw_available_at` preserves the raw close's timestamp. Separate
`total_return_available_at` and `total_return_index_available_at` fields prevent
an action revision learned later from becoming an earlier-known adjusted series.
Any unknown required dependency leaves derived availability unknown.

Actions use the same entity and exact event timestamps as prices:

- `type="split", ratio=...`: new shares per old share.
- `type="dividend", cash=...`: cash dividend per **post-split** share, reinvested
  at that event's closing raw price.

For the interval ending at event t:

`W_t / W_previous = split_ratio * (raw_close_t + dividend_cash) / raw_close_previous`.

For example, a 2-for-1 split with a post-split close of 49 and a dividend of 1 per
new share preserves wealth relative to a preceding raw close of 100. No taxes,
reinvestment fees, or cash-dividend holding period are inferred. Corporate-action
wealth currently requires strictly positive raw prices. Actions on the initial
bar lack a prior economic reference and are rejected. Multiple same-type actions
on one event require explicit consolidation to avoid ambiguous ordering.

With a historical cutoff, eligible price revisions and actions must be public by
that cutoff. Unknown action publication time raises an error rather than silently
dropping a split and creating a fictitious price crash. Without a cutoff, unknown
action times are permitted only with a warning that the resulting wealth is not
point-in-time evidence. This is forward wealth; it does not restate all historical
prices onto today's share basis or certify exchange/vendor corporate-action data.

## Validation boundary

The data-engineering suite checks revised macro values, publication-versus-receipt
cutoffs, future events, timezone-equivalent duplicates, conflicting revisions,
cross-symbol gaps without forward fill, unknown/late availability indices,
entity-safe feature joins, split/dividend wealth, explicit total-loss states, and
rejection of double/ambiguous historical adjustments. Tests establish these
transformation rules; they do not establish vendor data completeness or correctness.
