# Data Integrity and Historical Availability

`quantlab.data_engineering` provides deterministic point-in-time transformations for records already stored in the local registry, preparing clean, audit-ready inputs before they enter the native C++20 compute engine (`quantlab-core.exe`) or **Research** canvas workflows. By design, it does not guess market calendars, infer source licenses, synthesize missing prices, assume adjusted-price conventions, or fabricate publication timestamps.

Every observation tracks three distinct timestamps: `event_time` records when the economic event or market bar occurred, `available_at` records when that specific revision became publicly known, and `retrieved_at` records when this workstation received the payload. All intraday event times and all publication or receipt timestamps must be ISO-8601 strings with explicit timezone offsets. Date-only event labels are accepted as UTC midnight day markers with `event_time_precision="date"`, rather than exchange-close timestamps, and date-only strings are never accepted as verified publication times. Official economic period labels (`YYYY`, `YYYY-MM`, `YYYY-Qn`/`YYYYQn`, and BLS `YYYY-M01` through `YYYY-M12`) map to UTC period starts with explicit `year`, `month`, or `quarter` precision while preserving the original string in `event_time_label`; these labels never imply period-end timing or supply a publication clock. BLS `M13` annual-average labels are explicitly rejected rather than coerced into a thirteenth calendar month until a dedicated annual-average convention is defined.

## Record diagnostics

`inspect_records(records)` audits a dataset without mutating it, reporting entity and date coverage, unique event counts, duplicate or revision groups, out-of-order observations, missing or invalid timestamps, and invalid or nonpositive closes. Duplicate detection normalizes timestamps to UTC instants first, so two different timezone offsets pointing to the same moment are recognized as the same event. Entities are resolved from `symbol`, `series`, or `entity_id`, with unlabelled rows placed in an explicit unassigned bucket. Diagnostic coverage describes only the supplied sample rather than a complete market universe, and freshness cannot be asserted without a source-specific release calendar.

## Historical revisions

`asof_records(records, as_of, knowledge_cutoff=None)` selects the newest eligible revision for each entity and event. An observation is eligible only when both its economic `event_time` and its verified `available_at` timestamp are at or before `as_of`; records with unknown publication times are excluded, while malformed or timezone-ambiguous timestamps fail validation immediately. After UTC normalization, revisions sharing the exact same publication time must agree semantically—any conflicting tie raises an error—whereas repeated downloads of the same unchanged observation can carry different `retrieved_at` timestamps without being treated as a new economic revision.

Supplying the optional `knowledge_cutoff` enforces an additional check that `retrieved_at` is at or before that cutoff. Without `knowledge_cutoff`, eligibility follows historical source publication even if this machine downloaded the series later. Separating these two cutoffs lets you run either an economic historical reconstruction or an exact replay of what this installation actually held at a given moment, without ever silently substituting one for the other. Even so, `asof_records` cannot recover an unpublished prior revision from a vendor's current restated series: the upstream source must actually provide revision-specific values and availability metadata, and the mere presence of a timestamp field does not certify provenance.

## Exact multi-asset alignment

`align_prices(records, symbols=None, as_of=None)` builds a strict cross-sectional price panel containing:

- `prices`: rows of common event times with columns in the requested symbol order.
- `timestamps`: normalized UTC event timestamps.
- `symbols`: the requested symbol order, or deterministically sorted entity names when omitted.
- `publication_times`: source publication timestamps corresponding to each price cell.
- `available_indices`: the index of the first common close at or after publication, conservatively bounded so it is never earlier than the price's own event row.
- `dropped_noncommon` and warnings detailing excluded timestamps and unknown publication clocks.

Alignment uses **exact timestamp intersection**: it never forward-fills gaps, infers exchange holidays, snaps asynchronous quotes onto one grid, invents closes, or backfills revisions. Unresolved duplicate prices raise an error unless an explicit `as_of` cutoff selects a single revision. If a price's publication time is unknown or falls after the final common close, its availability index remains null and must never be replaced by its event index in a historical backtest. Any price claiming publication earlier than its own event label is flagged for review and conservatively treated as available no earlier than its event row.

Standard prices must be strictly positive. A zero close is rejected unless the record carries an explicit `delisted=true` marker, and once entered, the zero state must remain absorbing rather than resuming positive trading. Passing a subset of symbols cannot establish a survivorship-free universe, and downstream single-instrument methods that require strictly positive prices may still reject panels containing zero terminal states.

`align_series(records, field="value", symbols=None, as_of=None)` applies the same exact-time, publication, and revision rules to signed finite economic series, outputting its matrix under `values` instead of `prices`. Negative interest rates, zero inflation prints, and signed spreads stay as raw levels without return conversions, positive-price checks, or delisting semantics, allowing stationarity, Ornstein-Uhlenbeck, and Kalman workflows to retain macro period labels and availability warnings intact.

## Publication-safe feature joins

`asof_join(observations, features, entity_key="symbol")` attaches a `features` mapping to each observation while preserving the input observation order. Feature names resolve from `feature`, `feature_name`, or `series`, falling back to `value`. Entity matching is exact on `entity_key`, so macro or global features must be explicitly broadcast by the researcher before joining, and features lacking a verified publication time are never joined.

At each observation's `event_time`, a candidate feature is eligible only once both its economic period and its specific revision's publication time have arrived. For every feature name, the join picks the most recent eligible economic period and then the latest eligible revision for that period. This prevents later restatements from leaking backward into historical feature vectors and prevents pre-announced future economic dates from masquerading as realized data (modeling forecast-release events requires a separate explicit feature convention). Internally, a chronological sweep over eligibility times avoids rescanning the full feature history for every observation.

## Corporate-action transformation

`corporate_action_adjust(records, actions, as_of=None, price_basis="raw")` computes forward total-return wealth from raw closing prices. Callers must declare the raw price basis explicitly—either through `price_basis` or on every input record—so previously adjusted series, total-return inputs, and prior outputs are rejected before double adjustment can occur. Raw `close` values stay untouched while outputs add `total_return`, `total_return_index` (initialized at 100), `split_ratio`, and `dividend_cash`.

Derived availability propagates conservatively: interval-return availability depends on both endpoint prices and any intervening actions, and cumulative-wealth availability inherits every earlier dependency. Output `available_at` tracks cumulative-wealth availability while `raw_available_at` retains the raw close timestamp, and dedicated `total_return_available_at` and `total_return_index_available_at` fields prevent a late-discovered corporate-action revision from appearing known on an earlier date. If any required input lacks a verified publication time, derived availability remains unknown.

Corporate actions must match the price series on entity and exact event timestamp:

- `type="split", ratio=...`: new shares received per old share.
- `type="dividend", cash=...`: cash dividend per **post-split** share, assumed reinvested at that event's raw closing price.

For the interval ending at event $t$:

`W_t / W_previous = split_ratio * (raw_close_t + dividend_cash) / raw_close_previous`

For instance, a 2-for-1 split with a post-split close of 49 and a cash dividend of 1 per new share preserves wealth relative to a prior raw close of 100. Taxes, reinvestment costs, and cash-settlement delays are not inferred. Because total-return ratios require strictly positive raw closes, actions falling on the initial bar (which has no preceding close) are rejected, and multiple same-type actions on one event must be consolidated beforehand to prevent ordering ambiguity.

When an `as_of` cutoff is active, both prices and corporate actions must be public by that cutoff; an action with an unknown publication time raises an error rather than silently dropping a split and introducing a spurious price crash. Without a cutoff, unknown action publication times are allowed only with an explicit warning that the resulting wealth series is not point-in-time evidence. This transform builds forward wealth; it neither back-adjusts historical price levels onto today's share basis nor certifies vendor corporate-action accuracy.

## Validation boundary

The data-engineering test suite verifies revised macro series, publication-versus-receipt cutoffs, future-dated events, timezone-equivalent duplicates, conflicting revision ties, cross-symbol gaps without forward fill, unknown or late availability indices, entity-safe feature joins, split-and-dividend wealth compounding, explicit delisting states, and rejection of double or ambiguous adjustments. Passing these tests establishes the correctness of the transformation rules themselves; it does not certify the completeness or accuracy of upstream vendor feeds.
