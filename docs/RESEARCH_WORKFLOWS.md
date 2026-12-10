# Saved Research Workflows

Mixed research workflows chain data snapshots, live connector fetches, deterministic preparation, native C++20 analytics, isolated scripts, artifact publication, visualizations, and monitoring into a single audited execution receipt. Every step delegates to the same underlying operations and validation checks used when running tools individually, while legacy model-only pipelines retain their original behavior. Visual **Research** graphs ([RESEARCH_GRAPHS.md](RESEARCH_GRAPHS.md)) compile directly into this workflow runner.

Submit a JSON specification via CLI (`python -m quantlab pipeline --file workflow.json`), Python SDK (`client.pipeline(specification)`), or authenticated HTTP (`POST /api/workflows`). A specification takes a `name` (1–300 printable characters) and **1 to 100** sequential `steps`. Each step has a unique identifier (`id`, starting with a letter and using letters, digits, or underscores up to 64 characters), an `operation` (defaulting to `model`), and that operation's request fields.

## Supported workflow operations

### Data, document, script, and quantitative model steps

| Operation | Request fields | Output reference examples |
| --- | --- | --- |
| `dataset` | `dataset_id` for an existing retained snapshot | `saved.id`, `saved.records_hash` |
| `fetch` | `source_id`, `params`, optional `name` | `source.id`, `source.records_hash` |
| `prepare` | `dataset_id`, `operations`, optional `name` | `table.dataset.id`, `table.preparation.receipt_hash` |
| `document` | `dataset_id`, optional `start_page`, `max_pages` | `document.dataset.id`, `document.extraction.receipt_hash` |
| `text_features` | Preview: `action="preview"`, `dataset_ids`, `text_fields`, `company_aliases`, `terms`, optional metadata fields. Publication: `action="publish"`, literal `preview_id`, `preview_hash`, explicit `numbers` and/or `documents` reviews | `text.preview_id`, `text.dataset.id`, `text.candidates` |
| `raster_features` | `params` containing the built-in raster tool request (`band_summary` or `ndvi`) | `raster.dataset.id`, `raster.extraction.receipt_hash` |
| `script` | `code`, `language`, `inputs`, `dataset_ids`, `asset_selections`, `timeout_seconds`, optional `name`, `parent_script_id` | `code.id`, `code.artifacts.0.id` |
| `custom_node` | `definition`, `inputs`, `dataset_ids`, `asset_selections`, `timeout_seconds`, optional `name` | `node.script_id`, `node.outputs.<name>`, `node.output_artifacts.<name>.id` |
| `publish` | `script_id`, `artifact_id`, optional `name`, `availability_policy`, `column_types` | `features.id`, `features.records_hash` |
| `plot` | `spec` (`quantlab2.plot.v1` with exact dataset hashes, mappings, type, options), optional `name` | `chart.id`, `chart.receipt_hash` |
| `model` | Native method request (`method`, `params`, optional `research_selection` or domain selection fields) | `fit.id`, `fit.result` |

### Native compute, flow, display, and listener steps

The following steps execute on QuantLab2's native C++20 compute engine (`quantlab-core.exe`—Eigen 3.4, Boost.Math 1.87, TA-Lib 0.6.4, OpenCV 4.12 C++, LightGBM 4.7, ONNX Runtime 1.32, OpenMP, and DirectCompute GPU shaders) or typed canvas helpers and persist content-addressed output blobs:

| Operation | Request fields | Role |
| --- | --- | --- |
| `data_value` | `data_type`, `value`, `literal`, `file_path`, `inline_text`, `data_uri`, `params`, optional `name` | Typed literal, file-loaded, or wired pass-through values (`number`, `integer`, `boolean`, `string`, `series`, `table`, `json`, `image`). |
| `data_op` | `op`, `params`, `table`, `table_b`, `dataset_id`, optional `name` | Native table transforms such as filter, join, and `train_test_split`. |
| `indicator` | `indicator`, `params`, `series`, `secondary`, `dataset_id`, optional `name` | Technical indicators over `series` or `ohlcv` inputs. |
| `logic` | `op`, `inputs`, `params`, `dataset_id`, `a`, `b`, `table`, optional `name` | Comparisons, boolean logic, crossovers, arithmetic, and OHLCV/series extraction. |
| `control` | `op`, `inputs`, `params`, `condition`, `if_true`, `if_false`, `value`, `selector`, `items`, `a`, `b`, optional `name` | Conditional routing (`if_else`, `gate`, `switch`, `for_each`, `while_loop`, `merge`). |
| `stats` | `op`, `params`, `inputs`, `series`, `series_b`, `table`, `dataset_id`, optional `name` | Descriptive statistics, regressions, ARIMA/SARIMA forecasting, Granger and hypothesis tests. |
| `ml` | `op`, `params`, `inputs`, `table`, `model`, `y_true`, `y_pred`, `dataset_id`, optional `name` | LightGBM, ONNX, and classical ML training, prediction, and evaluation. |
| `vision` | `op`, `params`, `inputs`, `image`, `image_b`, `band_a`, `band_b`, `dataset_id`, optional `name` | OpenCV image inspection, object detection, spectral indices, and change detection. |
| `nlp` | `op`, `params`, `inputs`, `documents`, `table`, `text`, `dataset_id`, optional `name` | Native TF-IDF, topic modeling, summarization, and text analytics. |
| `display` | `input`, `dataset_id`, `view_mode`, `chart_type`, `title`, `options`, optional `name` | Normalizes any plot, table, series, OHLCV, image, or JSON payload for Interactive Display rendering and optional folder export. |
| `listener_action` | `action`, `params`, `inputs`, `condition`, `bullish_condition`, `bearish_condition`, `value`, `title`, `message`, `severity`, optional `name` | Evaluates **Metric Notification** (`metric_notify`), **Signal Notification** (`signal_notify`), and alert actions (dispatching native WinRT Windows Toast notifications when enabled). |

Legacy `signal_listener` steps remain supported for existing workflows.

## Step references and source handling

A reference object contains a single `$ref` string, such as `{"$ref": "table.dataset.id"}`. References may point only to earlier steps, with numeric components indexing into arrays. QuantLab2 validates all step names, allowed fields, and reference targets before executing step 1, checks concrete output paths as each step resolves, and halts immediately on the first failure.

Live `fetch` steps draw credentials strictly from configured entries in **Connections**—credential and header keys are rejected inside workflow parameters. When you want purely offline execution, start the workflow with `dataset`, `prepare`, or `script` over an already saved snapshot.

Built-in [document extraction](DOCUMENT_DATA.md) and [text feature](TEXT_FEATURES.md) steps compose cleanly without custom code: a `document` step feeds extracted text into a `text_features` preview step, whose per-document count table can feed preparation or a downstream model while numeric candidates retain exact source spans and units for human inspection. Because `text_features` publication requires literal, already reviewed `preview_id` and `preview_hash` fields, dynamic `$ref` links cannot auto-approve freshly fetched articles—schedule recurring workflows to gather previews for review instead.

## Isolated code and artifact publication

Running `script` or `custom_node` steps requires the optional Docker [research runtime](RESEARCH_RUNTIME.md) to be built and verified beforehand. Scripts operate strictly on staged frozen datasets and selected assets with no host paths, provider keys, or network access. Completing a script does not automatically turn its outputs into a saved dataset; add an explicit `publish` step referencing the script run and artifact index:

```json
{
  "id": "features",
  "operation": "publish",
  "script_id": {"$ref": "code.id"},
  "artifact_id": {"$ref": "code.artifacts.0.id"},
  "availability_policy": "unknown"
}
```

Choose a stable artifact index you have inspected beforehand. Because the workflow receipt seals the resolved artifact ID and producer hash, later changes to output ordering never silently alter historical runs. JSON tables preserve numeric scalars automatically, whereas CSV publication requires explicit `column_types` (for example `{"feature": "number", "count": "integer"}`) so unmapped columns stay strings and identifiers such as symbols or postal codes are never corrupted by type inference.

Publication defaults to `availability_policy: "unknown"`. Setting `"user_asserted"` preserves explicit timezone-qualified `available_at` timestamps as author assertions without claiming independent provider verification. Native model bindings still enforce feature availability, label maturity, and numerical contracts, and a clean execution or numerical acceptance flag never proves economic validity or out-of-sample predictability.

## Receipts, limits, and offline reproduction

Completed and failed mixed workflows alike store a `quantlab2.research-workflow.v1` receipt recording:

- The original specification, its SHA-256 digest, and the workflow runner implementation hash.
- Each attempted step's operation, resolved request, and request hash.
- Typed output identities and content hashes across datasets, preparations, native compute blobs, scripts/custom nodes/images/artifacts, publications, plots, and native experiments.
- Final `completed` or `failed` status and the exact step where execution stopped.

A failed script or rejected native acceptance check halts downstream steps while preserving completed upstream evidence; the failed step's receipt serves as audit evidence of failure, never as a downstream input. Specifications and individual resolved requests are capped at **4 MiB**, and all resolved requests combined are capped at **16 MiB**—pass saved dataset references rather than inlining large record arrays.

Run `python -m quantlab workflow ID` to inspect a saved receipt, or link it in a **Research project** to verify all dependency hashes offline. Run `python -m quantlab reproduce-workflow ID` (or `client.reproduce_pipeline(ID)`) to execute a full offline verification check:

1. Verifies saved source snapshots by hash without fetching fresh data from providers.
2. Replays deterministic preparation steps and checks exact output record hashes.
3. Reruns `script` and `custom_node` steps with the original code, parameters, inputs, and verified container image, comparing output artifacts, metrics, and logs.
4. Verifies published datasets against their producer artifacts without creating duplicate datasets or substituting fresh timestamps.
5. Replays native models and compute steps under their archived engine and contract checks, replays document and raster extraction evidence, recomputes text previews over frozen text, and keeps reviewed text publications pinned to their original review and source clocks.

Reproduction halts on the first mismatch and returns actual per-step comparisons with zero provider calls and zero re-publications. Runtime drift, missing blobs, or unseeded stochastic differences are reported honestly rather than masked, and the overall check passes only when every step of a completed workflow matches.
