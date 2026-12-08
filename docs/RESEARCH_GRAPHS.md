# Saved node workflows

Use **Node library** to browse expandable topic and analysis folders, search by
name or category, and keep frequently used nodes in **Favorites**. Sources are
grouped by subjects such as news, shipping, traffic and weather. Analysis uses
the existing method disciplines. Visualizations provides 32 presets divided
into tables, 2D plots, financial charts, 3D plots, maps/globes, hierarchy/flows
and images/rasters. Each preset selects a supported chart type and still needs
the appropriate source and field mappings.

Choose **Add node** or double-click empty canvas space for quick search. Arrow
keys select a result, Enter inserts it at the chosen position, and Escape
closes the search. Adding a node does not run a connector or calculation.

Drag a socket's cable onto empty canvas space to search for compatible nodes.
Choosing a node inserts it near the drop point and connects the compatible
socket. If it has several compatible sockets, choose which one to connect.
Escape cancels the search without changing the graph. You can also drag
backward from an input to find a source for it.

Successful runs open their final chart in **Chart**. **Runs** also provides
**Open chart** for completed plot outputs. The preview shows the saved plot and
its source information; the full **Explorer** has the editing and export tools.
Panning, zooming and moving nodes retain the output's original revision label.
Changes to requests, mappings or connections mark the output as prior evidence
until the changed graph is run. Saving and reproduction still retain the exact
graph revision, including its layout.

A research graph is an editable recipe. It compiles into the existing research
workflow runner; it does not introduce another numerical engine, source adapter
or code execution environment. Python, SQL and C++ nodes use the existing isolated
research runtime. Native model nodes retain their existing data, calibration,
currency, clock and numerical acceptance checks.

Recipes support up to 20 nodes, 200 connections and 2 MiB of finite JSON.
The node operations are `dataset`, `fetch`, `prepare`, `document`,
`text_features`, `raster_features`, `script`, `publish`, `model` and `plot`.
An unfinished recipe can be saved. Readiness reports identify missing controls;
cycle, invalid socket, type and conflicting-input errors reject the recipe.
Readiness checks inspect required controls and wiring. They do not certify
provider access, sufficient data, information availability or model convergence.

## Recipe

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

Choose a retained input for the first node before running. Its ID remains an
immutable snapshot reference; opening the graph never replaces it with newer
data. Fetch nodes explicitly request a fresh observation when run. Connections
use provider credentials already configured through Connections; recipes do not
read or export the credential vault. Fetch parameters reject credential/header
fields. Literal code, notes and other values are user content: do not put secrets
in them, because exported recipes retain those values.

Node identifiers use letters, digits and underscores and start with a letter.
Layout positions and zoom are retained separately from executable requests.
Moving a node changes the saved recipe hash but not the compiled workflow
specification. Independent ready nodes compile in identifier order; prerequisites
always precede their consumers. Connections cannot overwrite a non-null literal
control. Clear the field first. Indexed inputs require explicit existing array
slots; the compiler never expands a large array from a supplied index.

## Data and result connections

Normal data connections use the composite `dataset` output. A dataset-ID input
extracts its `id`. Connecting it to a plot's `plot_data` input binds
`spec.dataset_id`, `spec.records_hash` and `spec.raw_hash` together. A user does not
need to copy checksums to create a chart.

Advanced data outputs are `dataset_id`, `records_hash` and `raw_hash`. Script
outputs include `script_id` and `artifact_id:0` through `artifact_id:99` for the
retained artifact array. Choosing an index does not guarantee that a future run
will produce it; the existing workflow stops if that result path is absent.
Model outputs are `experiment_id` and `result`; the JSON result socket can select
an explicit component-array path, such as `["statistics", "mean"]`. It can feed
declared JSON parameter/input sockets, without a claim that different models have
compatible numerical contracts. Plots output `plot_id`.
Existing surface/curve evaluation inputs `surface_fit_id` and
`rate_curve_fit_id` accept the typed `experiment_id` output. Fixing and projection
dataset selections accept Data connections. These keep the original accepted-fit
and contract-validation rules; statistical research bindings are not substituted
for rates, FX or option-surface interfaces.

Typed dataset-ID inputs include preparation/document inputs,
`operations.N.dataset_id` for as-of joins, script/text `dataset_ids.N`, script
`asset_selections.N.dataset_id`, raster band IDs, native
`research_selection.dataset_id`, and plot data fields. `capabilities()` returns
the actual input/output descriptors, allowed request fields and starter requests.
The `N` and `FIELD` entries describe indexed or nested sockets; actual edges name
an exact index or field. Graph requests contain no literal `$ref` objects: the
server creates those references from validated connections.

Text extraction and review remain separate. A preview node retains candidates,
source spans, units and clocks. Publication binds a literal preview ID/hash and
explicit reviews that the user has already inspected. A new fetch or preview
cannot be connected into an automatic approval of new candidate values. Raster
nodes likewise retain the existing exact calibration, grid, mask and clock rules.

## Save, reopen and import

The module creates `research_graphs`, `research_graph_revisions` and
`research_graph_runs` tables in the existing state `registry.sqlite3`.
Recipes and compiler source evidence use the existing content-addressed
`blobs/<sha256>.json` storage. No application files, OS settings or services change.
Revision rows form a bounded hash chain. Recipe bytes, compiler evidence and an
optional immutable project revision are checked on reopen. These are content
integrity checks, not a digital signature or protection against an administrator
rewriting the entire state.

`create`, `revise` and `get` return:

```text
{receipt, graph, current_revision, history, validation}
```

The sealed `receipt` includes graph ID/revision, previous revision hash, graph
blob/hash, compiler hash and project binding. Revisions require both the expected
revision and expected receipt hash, so a stale editor cannot silently overwrite
another save. The list keeps an unreadable graph visible without hiding healthy
graphs. Opening, listing, validating or exporting never fetches or runs a node.

An export is `quantlab2.research-graph-export.v1`, with the recipe, original
identity and an export hash. Import verifies that exact document before saving.
It clears the original project link unless a local project is explicitly chosen,
and retains the export origin as import provenance. Input IDs are not portable
copies of datasets: select matching local retained inputs when absent. Import
does not invent data, rerun providers or configure accounts.

## Run modes

Full execution compiles all nodes and calls `Service.pipeline` once. A selected
node in `ancestors` mode compiles only that node and its prerequisite subgraph;
unrelated unfinished branches remain untouched. Required inputs in that subgraph
must be ready. Fetch nodes in the selected subgraph make fresh provider requests.

In `saved_inputs` mode only the selected node runs. Every connected prerequisite
must have a completed, verified output in an explicitly selected previous graph
run belonging to the exact same graph revision. Missing, failed, foreign or stale
inputs reject before execution. Previously observed source snapshots are used;
prerequisite fetches, preparations and code are not rerun.

Each graph run seals the graph revision, compiled specification, compiler source
and existing workflow receipt. A failed script or rejected native calculation
retains its failure and stops downstream operations through the existing runner.
`get_run` verifies those bindings. Reproduction uses the existing workflow's
source-free replay and reports actual matches; it does not contact providers or
silently approve new text reviews. Running does not edit the linked project.
`list_runs` reopens the graph's bounded run history with verified status and
workflow IDs. An unreadable receipt remains visible as an integrity failure
without hiding healthy runs. Select a retained run to inspect its workflow
outputs or use its completed inputs for a single-node run.

Queued `graph_run` requests must freeze `revision` and
`expected_receipt_hash` when enqueued. An immediate module call may omit them to
select the current saved revision at invocation; a queued graph ID alone must not
resolve to a later editor revision at worker execution.

Module entry points are `capabilities`, `validate_graph`, `compile_graph`,
`create`, `revise`, `get`, `list_graphs`, `export_graph`, `import_graph`,
`run`, `get_run` and `list_runs`. HTTP, SDK, CLI and local Jobs use these same functions.
