# Research data preparation

Preparation creates a new saved dataset from existing, immutable snapshots. It
does not fetch data or change its parents. The saved receipt binds the operation
specification, parent IDs and metadata/raw/record hashes, output record hash, and
the exact preparation and data-engineering source files. Original images and
documents remain available through the linked parents' raw snapshots.

Row `retrieved_at` and `known_from` retain source-record evidence; the
preparation receipt's `created_at` records when this derived artifact was first
computed locally. These are distinct clocks. A source-knowledge cutoff is not
proof that this derived artifact already existed at that historical time.

`prepare(store, {dataset_id, name?, operations})` returns
`{dataset, records, preparation}`. `get(store, id)` verifies the saved preparation
and its parent graph. `reproduce(store, id)` reruns its deterministic operations
and compares the complete record hash. These methods accept only datasets created
by this module (`source_id: research_prepared`) when reopening or reproducing.
Custom-code results have their own runtime receipts.

The shared interfaces are:

| Interface | Prepare | Open | Reproduce |
| --- | --- | --- | --- |
| Service / local or HTTP SDK | `prepare(spec)` | `prepared(id)` | `reproduce_prepared(id)` |
| Authenticated API | `POST /api/research/data/prepare` | `GET /api/research/data/<id>` | `POST /api/research/data/<id>/reproduce` with `{}` |
| Terminal | `research-prepare --file spec.json` | `research-get ID` | `research-reproduce ID` |

Use `client.run(method, params, research_selection=selection)` for a dataset-bound
model, or `run METHOD --research-selection selection.json --params '{}'` in the
terminal. Supply the dataset ID inside that selection; other data bindings and
explicit observation arrays cannot be combined with it. Experiment `reproduce`
verifies the frozen binding before running its archived numerical executable.
Projects link preparation ancestors and script output blobs without fetching
providers or executing code when the project is opened.

Reproduction makes no provider requests. It requires the current operation code
to match the saved source hashes. A changed implementation reports an unsupported
historical operation version instead of silently using new semantics; executing
an archived historical preparation engine is not implemented.

## Operations

Field paths may be component arrays, such as `["features", "cars", "value"]`,
or dot-separated strings. Arrays can address literal names containing dots.

| Operation | Controls | Result |
| --- | --- | --- |
| `select` | `fields: [path, ...]` | Keeps requested fields, source clocks, and selected fields' companion availability/label clocks. Nested selections retain their original structure and enclosing record clocks. |
| `rename` | `mapping: {old: new}` | Renames top-level fields without collisions. Source clocks cannot be renamed. A derived field and its `_available_at`/`_label_end` companions must be renamed together. |
| `set_fields` | `fields: {label: text}`, `assertion: {known_from, available_at, evidence}` | Add-only user-asserted labels: `symbol`, `entity_id`, `feature`, `feature_name`, `unit`. Missing/null labels or identical values are accepted; conflicting non-null labels, numerical values, source-clock changes and expressions are rejected. Explicit timezone-qualified assertion clocks and a nonempty evidence note are retained in the operation receipt; unknown availability stays null. |
| `filter` | `field`, `operator`, `value?` | Operators: `eq`, `ne`, `lt`, `lte`, `gt`, `gte`, `in`, `not_null`. No expressions are evaluated. Missing values do not pass ordered comparisons. |
| `aggregate` | `group_by: [top-level field, ...]`, `metrics: {output: {field, method}}` | Methods: `sum`, `mean`, `min`, `max`, `count`. Numeric aggregates become null if any dependency is missing. `count` explicitly counts non-null values. |
| `returns` | `field`, `output`, `periods` (default 1), `direction` (`backward` default or `forward`), `group_by`, `time_field` | Simple level ratio minus one. A zero denominator rejects. Forward returns also produce `output_label_end`; they are future labels, not decision-time features. |
| `rolling` | `field`, `output`, `window` (default 3), `method` (`mean` default, `sum`, `min`, `max`), `min_periods` (default window), `lag` (default 1), `group_by`, `time_field` | Uses preceding rows by default. A partial window needs `min_periods` actual rows; any missing value in its dependency window gives null. `lag: 0` explicitly includes the current row. |
| `asof_join` | `dataset_id` (right-hand saved dataset), `entity_key` (top-level name, default `symbol`) | Uses the existing publication-aware join. Unknown publication and future event dates cannot join. Latest eligible event/revision is selected separately for each feature. |

Returns and rolling operations append `output_available_at`: the latest known
publication of every contributing value, or null if any dependency is unknown.
Temporal transforms require unique event times within each group; they do not
choose an ambiguous revision. Rows retain their original order. No calendar,
interpolation, forward fill, currency conversion, or zero replacement is inferred.
An aggregate's event time is the latest contributing event unless event time is
itself an explicit grouping key. It is not the time the aggregate was published.

Transforms operate on the selected frozen table. Filtering on future outcomes or
choosing operations after inspecting results can still introduce research bias;
the platform does not certify a user's hypothesis or selection process.

## Combining news, imagery and earnings without custom code

Normalize each selected feature table first. Reviewed text features already carry
an explicit `entity_id`, `feature` and `value`; rename `entity_id` to `symbol`
when that is the shared entity convention. A raster summary can rename `mean`
to `value` and add an explicit feature/entity label:

```json
{
  "op": "set_fields",
  "fields": {"symbol": "EXAMPLE", "feature": "ndvi_mean", "unit": "1"},
  "assertion": {
    "known_from": "2025-01-02T12:00:00Z",
    "available_at": null,
    "evidence": "User-reviewed facility association; historical publication is unknown."
  }
}
```

This is an assertion, not verified issuer ownership. Existing project entity
queries can inspect evidence-linked effective/knowledge intervals before the
user assigns labels; they do not modify source rows automatically. A label's
known/availability clocks are not substituted for the source's publication.
The example's unknown assertion availability makes it ineligible for a historical
as-of join; do not replace it with a made-up date to force a model to run.

On the observation table, chain the existing operations:

```json
[
  {"op":"asof_join","dataset_id":"<reviewed news dataset>","entity_key":"symbol"},
  {"op":"rename","mapping":{"features":"news_features"}},
  {"op":"asof_join","dataset_id":"<labelled raster dataset>","entity_key":"symbol"},
  {"op":"rename","mapping":{"features":"satellite_features"}},
  {"op":"asof_join","dataset_id":"<reviewed earnings dataset>","entity_key":"symbol"},
  {"op":"rename","mapping":{"features":"earnings_features"}}
]
```

Bind nested fields directly, for example
`["news_features","mentions","value"]`,
`["satellite_features","ndvi_mean","value"]` and
`["earnings_features","revenue","value"]`. Use their own retained availability
fields and mature target/label clocks. Missing observations remain missing;
filter/select an explicit eligible sample rather than inserting zeros.

`set_fields` keeps source `event_time`, `available_at`, `known_from` and
`retrieved_at` unchanged. Its separate `_research_assertion_available_at` is the
latest declared assertion knowledge/publication time, or null when unknown.
Select/rename, rolling/return dependencies and aggregation preserve this guard;
it cannot be selected away or renamed to bypass eligibility. Additional label
assertions can only make it later or unknown. A joined feature's usable
`available_at` includes its assertion and own value clocks; its original source
publication remains in `_research_source_available_at` and the immutable parent.
Native binding also checks primary and nested assertion guards. These are
user-declared evidence clocks, not independently verified publication claims;
the receipt records the separate actual local creation time.

The focused SIMULATED integration fixture in `tests/test_research_data.py`
executes all three joins, binds the three nested fields to the existing C++
multiple-factor fit, checks independently specified coefficients, and reproduces
the frozen preparation without provider requests or custom code. It demonstrates
the executable interface, not predictive performance on real company data.

Local bounds are 200,000 rows, 32 MiB per table, 32 operations per preparation,
20 million rolling dependencies, 500,000 attached as-of feature cells, and a
verified preparation graph of 256 datasets and 64 generations. Empty results
are reported without saving a dataset.

## Existing C++ model bindings

`bind(store, method, params, selection)` returns `(native_params, data_binding)`.
The binding records selected fields, decision timestamps, information indices,
source hashes, preparation identity, and the exact native-input hash. Explicit
observation arrays cannot be mixed with dataset-bound arrays.

Supported native IDs are `factor`, `factor_model`, `nested_research`, `purged_cv`,
and `execution_backtest`. The names `factor_research` and `nested_purged_cv` are
not native model IDs. Binding adds no numerical models.

Research selection uses:

```json
{
  "dataset_id": "<saved dataset ID>",
  "feature_fields": [["vehicle_count"]],
  "target_field": ["future_return"],
  "decision_time_field": ["event_time"],
  "feature_available_fields": [["vehicle_count_available_at"]],
  "target_available_field": ["future_return_available_at"],
  "label_end_field": ["future_return_label_end"]
}
```

`feature_available_field` can supply one shared publication field instead of the
per-feature list; its default is `available_at`. Target publication also defaults
to `available_at`. The label endpoint must be explicit. Optional
`entity_field`/`entity_value` selects one series before ordering. Decision times
must be timezone-qualified, unique, and unambiguous; date-only economic labels
are not silently turned into trading decision times.

Derived fields' and nested joined records' own availability clocks are enforced
in addition to the selected publication mapping. Mapping a feature to an earlier
clock cannot erase a retained later or unknown dependency clock.

`nested_research` receives feature-availability indices and label information
endpoints, each mapped onto the ordered decision timeline. A label's information
endpoint is no earlier than both its outcome maturity and its publication time.
Unknown feature publication skips fitting/prediction for that row; unknown label
publication prevents training/scoring within the input window. Native training
standardization, inner selection, and outer predictions remain inside the
existing chronological, purged protocol.

`purged_cv` binds the same label information intervals; it supplies splits and
does not fit a model. It needs `dataset_id`, `label_end_field`, and an appropriate
`target_available_field`, without feature/target value mappings.

`factor` and `factor_model` require an explicit timezone-qualified `as_of`
scoring cutoff. Only features available at their own decision time and labels
mature and published by that cutoff enter the fit. These are exploratory
in-sample fits. `factor_model` additionally requires equally spaced selected
observations for its HAC inference contract. Missing numeric feature or target
values reject rather than becoming zero; use an explicit preparation filter
when rows should be excluded.

Execution selection uses an explicit `symbols` list, optional `symbol_field`
(default `symbol`), `price_field` (`close`), `volume_field` (`volume`),
`target_field` (`target_weight`), `decision_time_field` (`event_time`), and
`signal_available_field` (`available_at`). Every selected symbol needs a row at
every included timestamp. A target vector is either complete or wholly null.
Unknown signal publication places activation beyond the supplied input window;
native `execution_lag` remains at least one bar. Optional dataset mappings are
`split_ratio_field`, `dividend_field`, `tradable_field`, and `quote_age_field`.
Native price/action conventions and cash/share checks remain in force. Realized
bar volume models retrospective capacity, not a promised live fill.

`verify_binding(store, binding, params)` verifies source and input identities
without contacting providers or running the model. Unknown publication in free
feeds remains a source limitation; ingestion or preparation time cannot repair
missing historical release information.
