# Research Data Preparation

Data preparation derives a new, immutable saved dataset from existing local snapshots without contacting external providers or mutating its parents. Every preparation receipt seals the operation specification, parent dataset IDs and metadata/raw/record hashes, the output record hash, and the SHA-256 digests of the preparation and data-engineering implementation files. Original images and binary documents remain accessible through the linked parent snapshots.

Row-level `retrieved_at` and `known_from` fields preserve source-record evidence, whereas the receipt's `created_at` records when the derived table was computed locally. Keeping those clocks separate prevents a historical source-knowledge cutoff from being mistaken for proof that a derived dataset already existed at that time.

## Core entry points and interfaces

`prepare(store, {dataset_id, name?, operations})` returns `{dataset, records, preparation}`. Calling `get(store, id)` verifies the saved preparation and its full parent lineage, while `reproduce(store, id)` replays the deterministic operations against the frozen parents and compares the complete output record hash. Both `get` and `reproduce` accept only datasets produced by this module (`source_id: research_prepared`); custom-code outputs carry their own runtime receipts.

| Interface | Prepare | Open | Reproduce |
| --- | --- | --- | --- |
| Service / local or HTTP SDK | `prepare(spec)` | `prepared(id)` | `reproduce_prepared(id)` |
| Authenticated API | `POST /api/research/data/prepare` | `GET /api/research/data/<id>` | `POST /api/research/data/<id>/reproduce` with `{}` |
| Terminal | `research-prepare --file spec.json` | `research-get ID` | `research-reproduce ID` |

To run a dataset-bound native model, call `client.run(method, params, research_selection=selection)` in Python or `run METHOD --research-selection selection.json --params '{}'` in the CLI. Supply `dataset_id` inside `research_selection` and do not mix it with other data bindings or explicit observation arrays. When an experiment is reproduced, QuantLab2 verifies the frozen dataset binding before executing the archived native binary. Opening a research project verifies preparation ancestors and script output blobs offline without querying providers or executing user code.

Preparation reproduction never contacts providers and checks that the current operation code matches the saved source hashes. If the implementation has changed, QuantLab2 reports an unsupported historical operation version rather than silently applying new semantics; executing an archived historical preparation engine is not supported.

## Structured operations

Field paths can be written as component arrays (such as `["features", "cars", "value"]`, which also addresses literal field names containing dots) or dot-separated strings.

| Operation | Controls | Behavior |
| --- | --- | --- |
| `select` | `fields: [path, ...]` | Retains requested fields, source clocks, and any companion availability/label clocks for selected fields. Nested paths preserve their original structure and enclosing record clocks. |
| `rename` | `mapping: {old: new}` | Renames top-level fields without collisions. Source clocks cannot be renamed, and any derived field must be renamed together with its `_available_at` and `_label_end` companions. |
| `set_fields` | `fields: {label: text}`, `assertion: {known_from, available_at, evidence}` | Add-only user-asserted labels limited to `symbol`, `entity_id`, `feature`, `feature_name`, and `unit`. Missing/null labels or identical values succeed; conflicting non-null values, numeric writes, source-clock edits, and expressions are rejected. Timezone-qualified assertion clocks and a nonempty evidence note are recorded in the receipt, while unknown availability stays null. |
| `filter` | `field`, `operator`, `value?` | Supports `eq`, `ne`, `lt`, `lte`, `gt`, `gte`, `in`, and `not_null` without arbitrary expression evaluation. Null values never satisfy ordered comparisons. |
| `aggregate` | `group_by: [top-level field, ...]`, `metrics: {output: {field, method}}` | Supports `sum`, `mean`, `min`, `max`, and `count`. Numeric aggregates return null whenever any dependency is missing; `count` counts non-null values explicitly. |
| `returns` | `field`, `output`, `periods` (default `1`), `direction` (`backward` default or `forward`), `group_by`, `time_field` | Computes simple level ratio minus one and rejects a zero denominator. Forward returns also attach `output_label_end` because they represent future labels rather than decision-time features. |
| `rolling` | `field`, `output`, `window` (default `3`), `method` (`mean` default, `sum`, `min`, `max`), `min_periods` (default `window`), `lag` (default `1`), `group_by`, `time_field` | Uses strictly preceding rows by default (`lag: 1`); set `lag: 0` explicitly to include the current row. Partial windows require at least `min_periods` actual rows, and any missing dependency within the window produces null. |
| `asof_join` | `dataset_id` (right-hand saved dataset), `entity_key` (top-level name, default `symbol`) | Publication-aware point-in-time join. Records with unknown publication or future event dates are excluded, and the latest eligible event or revision is chosen independently for each feature. |
| `observation_join` | `dataset_id`, `keys` (default `["event_time"]`), `prefix` (default `"observations"`), `how` (`inner` default or `left`) | Exact key-based join that nests the matched right-hand row under `prefix` and sets row clocks to the latest contributing clock. Explicitly flagged as a **retrospective** join because matching economic dates does not establish decision-time availability; use `asof_join` for information-time joins. |

Both `returns` and `rolling` append `output_available_at`, set to the latest known publication time across all contributing observations (or null if any dependency has unknown availability). Temporal operations require unique event times within each group so they never pick arbitrarily among competing revisions. Row ordering is preserved, and QuantLab2 never infers a trading calendar, interpolates, forward-fills, converts currencies, or replaces missing values with zero. An aggregate's `event_time` equals the latest contributing event unless `event_time` itself is a grouping key—and it is never treated as the aggregate's publication time.

Because preparation operates on frozen tables, filtering on future outcomes or iterating on transforms after inspecting results can still introduce look-ahead or selection bias. The platform enforces mechanical clock integrity, not experimental design validity.

## Combining news, imagery, and earnings without custom code

To align heterogeneous sources without writing scripts, normalize each feature table before joining. Reviewed text features already carry `entity_id`, `feature`, and `value` (rename `entity_id` to `symbol` if your target table uses `symbol`). A raster summary can rename `mean` to `value` and attach explicit entity and feature labels with `set_fields`:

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

A `set_fields` block records a user assertion rather than verified issuer ownership. Project entity queries can inspect evidence-linked effective and knowledge intervals beforehand, but they never rewrite source rows automatically, and assertion clocks never replace a source's own publication timestamp. In the example above, leaving `available_at` null keeps the record ineligible for historical point-in-time joins—never fabricate a historical release date just to make a model run.

Once each feature table is normalized, chain `asof_join` and `rename` steps on the observation table:

```json
[
  {"op": "asof_join", "dataset_id": "<reviewed news dataset>", "entity_key": "symbol"},
  {"op": "rename", "mapping": {"features": "news_features"}},
  {"op": "asof_join", "dataset_id": "<labelled raster dataset>", "entity_key": "symbol"},
  {"op": "rename", "mapping": {"features": "satellite_features"}},
  {"op": "asof_join", "dataset_id": "<reviewed earnings dataset>", "entity_key": "symbol"},
  {"op": "rename", "mapping": {"features": "earnings_features"}}
]
```

Downstream model selections can bind nested paths directly—such as `["news_features", "mentions", "value"]`, `["satellite_features", "ndvi_mean", "value"]`, and `["earnings_features", "revenue", "value"]`—while preserving each field's availability clock and mature label endpoint. Keep missing observations as null and filter explicitly for an eligible sample instead of imputing zeros.

`set_fields` leaves original `event_time`, `available_at`, `known_from`, and `retrieved_at` columns untouched and tracks the latest declared assertion clock (or null when unknown) in `_research_assertion_available_at`. `select`, `rename`, `rolling`, `returns`, and `aggregate` all propagate that guard so it cannot be stripped or renamed away, and subsequent assertions can only move it later or to null. During `asof_join`, each joined feature's effective `available_at` incorporates both its assertion guard and its value clock while preserving the original source timestamp in `_research_source_available_at` and the immutable parent. Native bindings enforce both primary and nested assertion guards; these remain user-declared evidence clocks rather than independently verified release claims, and the receipt always records the separate local creation timestamp.

The focused **SIMULATED** integration fixture in `tests/test_research_data.py` runs all three joins end to end, binds the nested fields into the C++ multiple-factor model, verifies independently specified coefficients, and reproduces the preparation offline without custom code. It validates the interface contract rather than predictive power on real issuer data.

Local preparation bounds are 200,000 rows, 32 MiB per table, 32 operations per preparation, 20 million rolling dependencies, 500,000 attached as-of feature cells, and a verified preparation lineage of up to 256 datasets and 64 generations. Preparations that yield zero rows report an error without saving an empty dataset.

## Native C++20 model bindings

`bind(store, method, params, selection)` maps saved dataset rows into the native arrays expected by `quantlab-core.exe` and returns `(native_params, data_binding)`. The binding records selected field paths, decision timestamps, information indices, source hashes, preparation receipt hash, and `native_inputs_hash`. Explicit observation arrays in `params` cannot be mixed with a dataset binding.

Supported native method IDs are `factor`, `factor_model`, `linear_prediction`, `nested_research`, `purged_cv`, and `execution_backtest` (the legacy aliases `factor_research` and `nested_purged_cv` are not valid IDs). Binding introduces no new numerical algorithms; it strictly validates clocks and maps fields onto the existing C++20 implementations.

A standard strict-mode `research_selection` specifies:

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

Use `feature_available_field` for one shared publication column (defaulting to `available_at`) or `feature_available_fields` for per-feature publication paths; `target_available_field` also defaults to `available_at`, while `label_end_field` must always be supplied explicitly. Optional `entity_field` and `entity_value` filter the table to one series before chronological sorting. Decision timestamps must be timezone-qualified, unique, and unambiguous—date-only economic labels are never silently promoted to intraday trading timestamps. Derived fields and nested joined records retain their own availability clocks, so mapping a feature to an earlier column cannot bypass a later or unknown dependency clock.

Method-specific binding contracts:

- **`nested_research`**: maps per-row feature availability and label maturity/publication endpoints onto the ordered decision timeline (a label's information endpoint is never earlier than either its outcome maturity or its publication time). Rows with unknown feature publication are skipped for fitting and prediction, and unknown label publication prevents training or scoring within the window. Inner standardization, model selection, and outer holdout predictions remain inside the native chronological purged protocol.
- **`purged_cv`**: binds the same label information intervals using `dataset_id`, `label_end_field`, and `target_available_field` without feature or target value arrays, returning fold indices only.
- **`factor`, `factor_model`, and `linear_prediction`**: require an explicit timezone-qualified `as_of` cutoff in strict mode so only rows whose features were available by decision time and whose labels matured and published by `as_of` enter the fit. Factor fits are exploratory in-sample estimates; `factor_model` additionally requires equally spaced selected timestamps when positive HAC lags are used. Missing numeric values reject rather than defaulting to zero—filter the table explicitly during preparation when excluding incomplete rows.
- **Explicit retrospective mode (`analysis_mode: "retrospective"`)**: supported for `factor`, `factor_model`, `linear_prediction`, and `nested_research` when studying revised historical data without claiming point-in-time tradability. Retrospective bindings forbid `as_of`, stamp `historically_tradable: false`, and attach an explicit warning noting that observation ordering is not historical information availability.
- **`execution_backtest`**: takes an explicit unique `symbols` list (1–50 symbols), optional `symbol_field` (default `symbol`), `price_field` (`close`), `volume_field` (`volume`), `target_field` (`target_weight`), `decision_time_field` (`event_time`), and `signal_available_field` (`available_at`), plus optional `split_ratio_field`, `dividend_field`, `tradable_field`, and `quote_age_field`. Every selected symbol must appear at every included timestamp, target weight vectors must be either complete or wholly null, unknown signal publication pushes activation past the input window, and native `execution_lag` remains at least one bar. Realized bar volumes model retrospective capacity rather than promised live fills.

`verify_binding(store, binding, params)` validates source hashes, preparation lineage, code digests, and native input hashes offline without calling providers or rerunning the model. Unknown publication timestamps in free feeds remain a source limitation—local ingestion or preparation timestamps can never manufacture missing historical release times.
