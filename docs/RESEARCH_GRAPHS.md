# Visual Research Graphs

QuantLab2's visual **Research** canvas stores analyses as editable, versioned node recipes. Rather than introducing a separate execution engine or connector stack, every graph compiles into the existing research workflow runner. Quantitative methods, technical indicators, statistics, machine learning, vision, NLP, data transforms, and logic nodes execute on the native C++20 compute engine (`quantlab-core.exe`—backed by Eigen 3.4, Boost.Math 1.87, TA-Lib 0.6.4, OpenCV 4.12 C++, LightGBM 4.7, ONNX Runtime 1.32, OpenMP, and DirectCompute GPU shaders, with only `cvar_optimize` and `convex_calibrate` delegating to pinned HiGHS via the solver adapter). Python, DuckDB SQL, and C++20 `script` and `custom_node` nodes execute inside the isolated Docker [research runtime](RESEARCH_RUNTIME.md), while native `model` nodes retain all existing data, calibration, currency, clock, and numerical acceptance checks.

## Canvas navigation and node library

Use the **Node library** to browse expandable groups, search by name or discipline, and pin frequent nodes to **Favorites**. In **Research** mode, the library spans twelve groups:

- **Data & Variables** (`data_value` typed literal, file, and pass-through nodes)
- **Data Sources** (all 140 catalog entries organized by topic such as economics, news, shipping, aviation, road traffic, weather, and satellite imagery)
- **Data Engineering** (`dataset`, `prepare`, `data_op`)
- **Logic & Control Flow** (`logic`, `control`)
- **Technical Analysis** (`indicator`)
- **Statistics & Econometrics** (`stats`)
- **Machine Learning & AI** (`ml`)
- **Computer Vision & Imagery** (`vision`, `raster_features`)
- **Natural Language & Text** (`nlp`, `document`, `text_features`)
- **Quantitative Finance** (`model`, covering all 60 shipped quantitative methods)
- **Visualizations** (34 chart and table presets for `plot`, plus the live **Interactive Display** `display` node)
- **Code & Custom** (`script`, `publish`, `custom_node`)

When opened in **Listeners** mode, the library adds **Triggers & Outputs** (`listener_action` for **Metric Notification** and **Signal Notification**) and omits Visualizations. Background listener execution is handled by `quantlab-listener.exe`, which dispatches native C++20 WinRT Windows Toast notifications (`QuantLab2.Desktop`, never PowerShell) with optional Windows sign-in startup configurable during installation or in Setup/Listeners.

Click **Add node** or double-click empty canvas space to open quick search; navigate results with the arrow keys, press Enter to insert at the cursor position, or press Escape to cancel. Adding a node never runs a connector or calculation on its own. Dragging a cable from any socket onto empty canvas space opens a filtered search of type-compatible nodes and automatically connects the matching socket on insertion (prompting you to pick when multiple sockets match). You can drag forward from outputs or backward from inputs to find an upstream source.

## Limits and node operations

A saved research graph recipe supports up to **100 nodes**, **500 edges**, and **4 MiB** of finite JSON, with up to **1,000 revisions** per graph. The 22 current node operations are:

| Category | Node operations | Role |
| --- | --- | --- |
| Data intake & tables | `dataset`, `fetch`, `prepare`, `data_op` | Reference immutable saved snapshots, fetch fresh provider data, run deterministic clocked preparations, or apply native table operations (`filter`, `join`, `train_test_split`, etc.). |
| Typed values & flow | `data_value`, `logic`, `control` | Inject typed inline/file constants (`Float`, `Int`, `Bool`, `Text`, `Series`, `Table`, `JSON`, `Image`), evaluate arithmetic/comparisons/crossovers/extractions, and route flow (`if_else`, `gate`, `switch`, `for_each`, `while_loop`, `merge`). |
| Native analytics & AI | `indicator`, `stats`, `ml`, `vision`, `nlp`, `model` | Compute technical indicators, time-series and econometric statistics, LightGBM/ONNX/classical ML training and prediction, OpenCV image analysis, NLP transforms, and QuantLab2's 60 quantitative finance methods. |
| Documents & rasters | `document`, `text_features`, `raster_features` | Extract text from retained PDFs, run reviewed text-feature previews and publications, and compute calibrated raster summaries or NDVI. |
| Code & custom nodes | `script`, `publish`, `custom_node` | Execute isolated Python, SQL, or C++20 code in the research runtime, publish checked artifacts as derived datasets, or run schema-validated custom node definitions. |
| Output & monitoring | `plot`, `display`, `listener_action` | Save immutable `quantlab2.plot.v1` definitions (with optional folder export), inspect results live on the canvas via Interactive Display, or evaluate Metric and Signal Notifications. |

Legacy graphs using `signal_listener` remain supported for backward compatibility, though new monitoring workflows should use `listener_action`.

Unfinished recipes can still be saved. Validation separates readiness checks from structural errors: missing required controls are reported as readiness issues, while cycles, unknown sockets, incompatible wire types, and conflicting inputs reject the recipe outright. Readiness checks confirm only required controls and typed wiring—they do not certify provider credentials, data sufficiency, historical information availability, or numerical convergence.

## Strict color-coded typed sockets and in-node parameter sliders

Both the canvas UI and the backend graph compiler enforce strict type compatibility across color-coded sockets so incompatible data cannot be silently coerced:

| Socket label | Internal type(s) | Color | Shape | Key compatibility rules |
| --- | --- | --- | --- | --- |
| **Table** | `table`, `dataset`, `dataset_id` | `#3B82F6` | Square | Connects across dataset/table ports and `plot_data`; cannot silently bypass into series-only indicator inputs. |
| **Series** | `series` | `#06B6D4` | Circle | Accepts `Series` or `OHLCV` (extracting close); feeds table inputs where supported. |
| **OHLCV** | `ohlcv` | `#14B8A6` | Circle | Feeds `OHLCV` indicators (such as ATR, Supertrend, OBV) and narrows cleanly to `Series`. |
| **Float** | `number` | `#10B981` | Circle | Accepts `Float` or promoted `Int`; feeds generic `Object` (`json`) parameter inputs. |
| **Int** | `integer` | `#84CC16` | Circle | Widens automatically to `Float`; feeds `Int`, `Float`, or `Object` inputs. |
| **Bool** | `boolean` | `#F59E0B` | Diamond | Interoperates with `Signal`; drives logic gates, control conditions, and listener gates. |
| **Text** | `string` | `#EC4899` | Circle | Feeds text/document inputs and generic `Object` parameters. |
| **Array** | `array` | `#6366F1` | Square | Connects array outputs (such as detections or loop items) to array or `Object` inputs; scalars do not silently promote to arrays. |
| **Image** | `image` | `#A855F7` | Square | Connects only to `Image` or compatible `Table`/`Dataset` inputs, never to generic `Object` parameters. |
| **Model** | `model`, `experiment_id` | `#7C3AED` | Diamond | Connects strictly to `Model` / `experiment_id` inputs (such as ML prediction, `surface_fit_id`, or `rate_curve_fit_id`). |
| **Plot** | `plot`, `plot_id` | `#F43F5E` | Square | Connects strictly to `Plot` inputs or the `Any` input of an Interactive Display node—never into data, series, or generic JSON sockets. |
| **Signal** | `signal` | `#F97316` | Diamond | Interoperates with `Bool` and connects to `Signal` or generic `Object` inputs. |
| **Object** | `json` | `#94A3B8` | Circle | Accepts structured JSON, scalars, arrays, signals, and series, while rejecting `Plot`, `Image`, and `Model` outputs. |

Specialized provenance sockets (`Run` / `script_id`, `Artifact` / `artifact_id`, `Preview` / `preview_id`, `Hash` / `sha256`, and `Any` / `any` on flow-control and display ports) follow the same strict checks.

Parameterized compute nodes (`indicator`, `stats`, `ml`, `vision`, `nlp`, `data_op`, `logic`, `control`, and `listener_action`) render inline controls—numeric sliders, dropdown selectors, checkboxes, and text inputs—directly inside the node body. Every numeric parameter in `request.params` also exposes a typed `params.<key>` input port (`Int` for discrete counts such as `period`, `fast`, `slow`, `window`, `lag`, `n_estimators`, `max_depth`, `horizon`, and `decimals`; `Float` for continuous parameters such as `std_mult`, `alpha`, `learning_rate`, `confidence`, and thresholds). Wiring a `data_value` node or upstream numeric output into `params.<key>` overrides the slider default cleanly and displays a `Wired` badge in place of the slider.

## Interactive Display and Plot outputs

Wire any `Plot`, `Table`, `Dataset`, `Series`, `OHLCV`, `Image`, or `Model`/JSON output into a `display` (**Interactive Display**) node to inspect results live directly on the canvas after a run. The Display widget switches between a searchable, sortable, filterable table (up to 2,000 rows with CSV copy), interactive SVG charts (`Line`, `Bar`, `Scatter`, `Candles`, and `OHLC` with optional OLS trendline, moving-average window slider, $\pm 1\sigma$ bands, data points, grid, log-Y scaling, and hover tooltips), image previews with detection counts, and filterable JSON.

For saved chart definitions, `plot` nodes create immutable `quantlab2.plot.v1` receipts tied to exact dataset hashes. Successful runs open their final chart in **Chart**, and **Runs** provides **Open chart** for completed plot outputs, with the full **Data explorer** available for deeper interactive editing and export. Enabling `save_to_disk` on a `plot` node (or on a `display` node with rows) also exports standalone `.json`, `.csv`, and `.svg` files directly into `<state>/exports/plots/`.

Panning, zooming, or repositioning nodes preserves the displayed output's original revision label. Editing requests, field mappings, or connections marks previous outputs as prior evidence until the modified graph is executed again, while saving and reproduction retain the exact graph revision including its layout.

## Recipe format

```json
{
  "schema": "quantlab2.research-graph.v1",
  "name": "Retained observations",
  "hypothesis": "Describe the hypothesis and its falsifiable controls here.",
  "project_id": null,
  "nodes": [
    {"id": "data", "operation": "dataset", "request": {"dataset_id": null}},
    {"id": "prepare", "operation": "prepare", "request": {
      "dataset_id": null,
      "operations": [{"op": "select", "fields": ["value"]}]
    }}
  ],
  "edges": [{
    "from": {"node": "data", "port": "dataset"},
    "to": {"node": "prepare", "port": "dataset_id"}
  }],
  "layout": {
    "nodes": {"data": {"x": 0, "y": 0}, "prepare": {"x": 300, "y": 0}},
    "viewport": {"x": 0, "y": 0, "zoom": 1}
  }
}
```

Select a retained dataset ID for the opening `dataset` node before running; that ID remains pinned to an immutable snapshot and is never silently swapped for newer data when the graph is reopened. When fresh observations are desired, add an explicit `fetch` node. Provider connections draw credentials exclusively from the **Connections** vault—recipes never read or export vault secrets, and `fetch` parameters reject credential or header keys. Because exported recipes preserve user-supplied literal code, notes, and parameter values verbatim, never place secrets inside literal fields.

Node identifiers start with a letter and contain only letters, digits, and underscores (up to 64 characters). Layout coordinates (`x`, `y`) and viewport zoom (`0.05` to `8`) are stored separately from executable requests: moving a node updates the saved recipe hash without altering the compiled workflow specification. Independent ready nodes compile deterministically in identifier order while respecting all upstream dependencies. Aside from `params.<key>` slider overrides on parameterized compute nodes, a wire cannot overwrite a non-null literal control—clear the field before connecting. Indexed array inputs require explicit pre-existing null array slots; the compiler never auto-expands an array from an arbitrary index.

## Data and result connections

Standard data wiring connects a composite `dataset` output to a downstream input. Wiring `dataset` into a `dataset_id` port extracts its `id` automatically, while wiring it into a plot's `plot_data` port binds `spec.dataset_id`, `spec.records_hash`, and `spec.raw_hash` atomically so you never need to copy checksums by hand.

Advanced and specialized sockets include:

- **Dataset metadata**: `dataset_id`, `records_hash`, and `raw_hash`.
- **Scripts and custom nodes**: `script` exposes `script_id` and indexed `artifact_id:0` through `artifact_id:99` (wiring an index does not guarantee a future run will emit that slot—the workflow stops if the path is absent). `custom_node` exposes `script_id`, `artifact_id`, `result`, and declared `outputs.<name>` / `artifacts.<name>` ports from its validated definition.
- **Native models**: `experiment_id` and `result`. Any `json`-typed output port accepts an explicit component-array `path` (such as `["statistics", "mean"]`, up to 16 components) to feed downstream JSON parameter sockets, without implying that separate models share a numerical contract. Existing surface and curve evaluation inputs (`surface_fit_id`, `rate_curve_fit_id`) accept typed `experiment_id` outputs, and fixing/projection dataset inputs accept data wires while keeping all accepted-fit and contract checks intact.
- **Plots and Display**: `plot` outputs `plot_id` and `plot`; `display` outputs `display` (`Plot`) and `result`.
- **Typed dataset-ID inputs**: preparation and document inputs, `operations.N.dataset_id` for joins, `dataset_ids.N` on scripts/custom nodes/text previews, `asset_selections.N.dataset_id`, raster band inputs (`params.dataset_id`, `params.red_dataset_id`, `params.nir_dataset_id`, `params.scl_dataset_id`), `research_selection.dataset_id`, and plot data fields.

Call `capabilities()` to inspect the live input/output descriptors, port-type definitions, indicator metadata, allowed request fields, and starter templates. Placeholder `N` and `FIELD` tokens in descriptors denote indexed or nested sockets; concrete edges always specify exact indices or field names. Graph recipes never contain literal `$ref` objects because the compiler generates those references from validated edges.

Text extraction and human review remain strictly separated. A `text_features` preview node retains candidate numbers, exact text spans, units, and clocks, whereas publication binds a literal `preview_id`, `preview_hash`, and explicit user-reviewed entries—live edges cannot connect a fresh fetch or preview into automatic approval. Raster nodes likewise preserve exact calibration, grid, mask, and clock checks.

## Saving, reopening, and importing

Graphs are stored in `research_graphs`, `research_graph_revisions`, and `research_graph_runs` inside the local `registry.sqlite3`, with recipes and compiler source evidence saved in content-addressed `blobs/<sha256>.json` files. Saving a graph modifies no application binaries, OS settings, or services.

Revisions form a bounded hash chain verified on reopen alongside the recipe bytes, compiler source hash, and any linked immutable project revision. These are local content-integrity checks rather than cryptographic signatures or defense against an administrator rewriting the entire state directory.

`create`, `revise`, and `get` return:

```text
{receipt, graph, current_revision, history, validation}
```

The sealed `receipt` records the graph ID, revision number, previous revision hash, graph blob and digest, compiler hash, and project binding. Calling `revise` requires both `expected_revision` and `expected_receipt_hash` so a stale editor cannot silently clobber a newer save. `list_graphs` surfaces unreadable graphs explicitly with an integrity error without hiding healthy graphs. Opening, listing, validating, or exporting a graph never contacts providers or executes nodes.

Graph exports use the `quantlab2.research-graph-export.v1` schema containing the recipe, original identity, and `export_hash`. `import_graph` verifies that exact envelope before saving, clears the original project link unless you supply a local `project_id`, and records the original identity as `import_provenance`. Dataset IDs are references rather than portable data copies, so select matching local datasets when original IDs are absent; importing never invents data, reruns providers, or configures accounts.

## Run modes and module entry points

Running an entire graph compiles all nodes in topological order and invokes `Service.pipeline` once. You can also target a single `node_id` using two dependency modes:

- **`ancestors`** (default): compiles only the selected node and its upstream prerequisites, leaving unrelated unfinished branches untouched. Required controls across that subgraph must be ready, and any `fetch` node inside the subgraph makes a fresh provider request.
- **`saved_inputs`**: runs only the selected node by binding every connected prerequisite to a completed, verified output from an explicitly chosen `previous_run_id` belonging to the exact same graph revision. Missing, failed, foreign, or stale prerequisite outputs reject before execution, and upstream fetches, preparations, and scripts are not rerun.

Every graph run seals a `quantlab2.research-graph-run.v1` receipt binding the graph revision, compiled specification, compiler source, and underlying workflow receipt. If a script fails or a native model fails numerical acceptance, execution halts downstream through the workflow runner while preserving the failure evidence. `get_run` verifies all bindings on read, `list_runs` returns bounded run history while surfacing any unreadable receipts explicitly, and reproduction uses the workflow runner's source-free replay without contacting providers or silently approving text reviews. Running a graph never edits a linked research project.

Queued `graph_run` jobs must freeze `revision` and `expected_receipt_hash` at enqueue time so a queued graph ID can never resolve to a newer editor revision when picked up by the worker (immediate direct calls may omit them to target the latest saved revision).

The Python module, HTTP API, SDK, CLI, and local Jobs worker all share the same entry points: `capabilities`, `validate_graph`, `compile_graph`, `create`, `revise`, `get`, `list_graphs`, `export_graph`, `import_graph`, `run`, `get_run`, and `list_runs`.
