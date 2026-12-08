# Saved research workflows

Mixed workflows connect existing ingestion, preparation, isolated scripts,
artifact publication and native models. They use the same operations and
validation as the individual tools. Existing model-only pipelines retain their
original behavior.

Submit a JSON specification using `pipeline --file workflow.json`, the SDK's
`pipeline(specification)`, or `POST /api/workflows`. A specification contains
`name` and one to twenty sequential `steps`. Each step has a unique `id` and an
`operation`; its remaining fields are the corresponding operation's request.

| Operation | Request fields | Output reference examples |
| --- | --- | --- |
| `dataset` | `dataset_id` for an existing retained snapshot | `saved.id`, `saved.records_hash` |
| `fetch` | `source_id`, `params`, optional `name` | `source.id`, `source.records_hash` |
| `prepare` | `dataset_id`, `operations`, optional `name` | `table.dataset.id`, `table.preparation.receipt_hash` |
| `script` | `code`, `language`, `inputs`, `dataset_ids`, `asset_selections`, `timeout_seconds`, optional name/parent | `code.id`, `code.artifacts.0.id` |
| `publish` | `script_id`, `artifact_id`, optional name/availability policy/column types | `features.id`, `features.records_hash` |
| `document` | `dataset_id`, optional `start_page`, `max_pages` | `document.dataset.id`, `document.extraction.receipt_hash` |
| `text_features` | Preview: `action=preview`, `dataset_ids`, text fields, aliases and counted terms. Reviewed publication: exact existing `preview_id`, `preview_hash`, explicit `numbers`/`documents` reviews | `text.preview_id`, `text.dataset.id`, `text.candidates` |
| `raster_features` | `params` containing the explicit built-in raster tool request | `raster.dataset.id`, `raster.extraction.receipt_hash` |
| `plot` | `spec` with exact dataset hashes, mappings/type/options; optional `name` | `chart.id`, `chart.receipt_hash` |
| `model` | Existing model request, including `research_selection` | `fit.id`, `fit.result` |

`operation` defaults to `model` inside a mixed workflow. A reference object has
exactly one field, for example `{"$ref":"table.dataset.id"}`. It can name only
an earlier step; a numeric component selects a list element. All reference
targets and operation fields are checked before any step runs. Actual output
paths are checked when resolved. The workflow stops at the first failure.

A live fetch step uses the saved connection's credentials and permissions.
Provider credentials belong in Connections, not in workflow parameters. A
workflow can instead begin with preparation or code over an already saved
dataset, avoiding any new provider request.

Built-in [document extraction](DOCUMENT_DATA.md) and [text tools](TEXT_FEATURES.md)
compose without user-written code. A `document` step can feed extracted `text`
into a `text_features` preview step, and its per-document count table can feed
preparation or a compatible model. Numeric candidates retain their exact text
spans and units for review. Publication binds an already inspected preview ID and
hash; dynamic references cannot automatically approve numbers from a newly
fetched article. A recurring workflow can collect fresh previews for review.

## Code and publication

The optional [research runtime](RESEARCH_RUNTIME.md) must be explicitly built
before a `script` step runs. Scripts receive the selected frozen datasets and
assets, with no host paths, provider keys or network access. A successful script
does not itself publish a feature table.

For publication, reference the exact script and output artifact:

```json
{
  "id":"features",
  "operation":"publish",
  "script_id":{"$ref":"code.id"},
  "artifact_id":{"$ref":"code.artifacts.0.id"},
  "availability_policy":"unknown"
}
```

Use a stable artifact index whose name you have inspected in the prior run.
The saved resolved request records the actual artifact ID and its producer
hash; a later edit to output ordering does not silently change an old run.
JSON tables preserve numeric values. CSV publication requires explicit
`column_types`, such as `{"feature":"number","count":"integer"}`, to create
numeric model inputs; unmapped cells stay strings. This avoids changing symbols,
ZIP codes or identifiers through guessed types.

Publication defaults to unknown historical availability. `user_asserted` keeps
explicit timezone-bearing `available_at` values as author assertions; it does
not verify a historical provider release. Native research selections still
enforce feature availability, label maturity and their documented model contracts.
Successful execution and a numerical acceptance flag do not prove predictive
validity or an economically correct hypothesis.

## Retained evidence

A mixed workflow receipt uses `quantlab2.research-workflow.v1`. It freezes:

- The original specification, its hash and the workflow implementation source.
- Every attempted step's operation, resolved request and request hash.
- Typed output identities and hashes: source raw/record/metadata hashes,
  preparation receipts/code hashes, script/code/image/recipe/artifact identities,
  publication producer links, and native experiment/engine hashes.
- A completed or failed status and the exact step where execution stopped.

A failed script or rejected numerical acceptance flag blocks downstream steps.
Successfully produced evidence from earlier steps remains available. A failed
step's retained receipt is evidence of failure, not a usable downstream result.

Specifications and individual resolved requests are limited to 4 MiB; all
resolved requests together are limited to 16 MiB. Use saved dataset references
instead of duplicating large record arrays in requests.

## Reopen and reproduce

`workflow ID` reads the saved receipt. Research projects can link it along with
its typed dataset/script/model dependencies. Reading the graph verifies hashes
without running scripts, models or provider requests.

Run `reproduce-workflow ID` or the SDK's `reproduce_pipeline(ID)` for an actual
reproduction check. It:

1. Verifies the original source snapshot rather than fetching a newer version.
2. Repeats deterministic preparation and compares exact record hashes.
3. Reruns scripts with the original code, parameters, inputs, image and runtime,
   comparing actual artifacts, metrics and logs.
4. Verifies the original publication and producer artifact without publishing a
   new dataset or substituting new retrieval clocks.
5. Repeats native models under their saved engine/contract checks.

Built-in document/raster operations replay their retained extraction evidence.
Text previews are actually recomputed over frozen text and their original
configuration; reviewed text publications remain frozen snapshots, preserving
the review and original source clocks.

Reproduction stops on a mismatch and returns the actual per-step comparisons.
It records zero provider requests and zero publisher reruns. Changed runtimes,
missing evidence or stochastic output differences are reported; results are
never forced to match. The overall check passes only for a completed workflow
whose every step actually matches.
