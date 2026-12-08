# Research workspace

**Research projects** connects saved datasets, model runs, code, workflows and plots to a hypothesis. Source requests remain in **Sources**; project reads and data preparation do not contact providers.

## Project lifecycle

1. Choose **New project**, enter a name and hypothesis, then **Create project**.
2. Add saved artifacts under **Linked evidence**. The model result viewer also has **Add to project…**.
3. **Save revision** retains the current hypothesis, notes, links and entity mappings. Saving creates another immutable revision; it does not overwrite the previous one.
4. Select a revision to inspect it. Historical project content is read-only. **Reload latest** returns to the current saved content and discards the current editor draft.

The project records direct artifact links and verified dependencies, including source hashes. A changed source or artifact fails verification instead of silently replacing research evidence. Revision saves use `expected_revision`: if another window saved first, the rejected save leaves the draft in the editor. Reopen the latest revision before reconciling the change.

**Export saved report** downloads a printable offline HTML report for the selected saved revision. **Report manifest** downloads its canonical identities and hashes. Save editor changes before exporting; historical saved revisions can also be exported. The report assembles the retained hypothesis, notes, assumptions, linked evidence and variant comparisons. Chart specifications and supported retained images/series are included according to its rendering metadata; exporting does not claim automatic rasterization of every arbitrary chart. No provider fetch or model run occurs.

An unverifiable project remains listed with **Integrity check failed**. Opening it reports the verification error and retains the healthy project already in the editor; it is not replaced with a blank or silently repaired manifest.

Unsaved project, code and preparation buffers survive navigation within the open page in memory. They are not browser storage or durable saves. Use **Save revision** and **Save code draft** before closing/reloading the browser.

## Import research files

**Import file** accepts an explicitly selected CSV, JSON, Parquet, TIFF, PNG, JPEG, UTF-8 text or PDF of 1 byte–64 MiB. **Import and save file** retains the original bytes and their hash, then creates a separate dataset. Uploading does not execute code or fetch a provider. **Download original** returns the retained file unchanged.

CSV and supported JSON tables become normalized rows. CSV cells remain text unless the optional column-type mapping selects `string`, `number`, `integer` or `boolean`; JSON preserves its value types. Optional event/publication column names are exact top-level names, including names containing dots. **Unknown publication** is the default. **Use mapped timestamps · user asserted, unverified** requires an explicit choice; it does not establish provider-verified historical availability.

Images retain their original pixels and can open in the explorer. Parquet, text and PDF remain inert files with one metadata record; intake does not claim automatic Parquet decoding, PDF text extraction or OCR. Select them explicitly under **Retained files / image assets** to read their bytes in custom code. The runtime manifest provides their staged paths. CSV-only typing and table clock controls are disabled for other formats.

The result identifies parsed rows versus retained file/image data, and offers **Explore dataset**, **Add to project** and **Download original**. A failed upload retains the selected file and options for retry. File contents are not saved in browser storage.

See [RESEARCH_FILES.md](RESEARCH_FILES.md) for exact intake limits, supported JSON table shapes and retained-file semantics.

## Prepare data

The **Prepare data** tab operates on a selected saved table. Add operations in execution order, or edit the explicit operations JSON. **Prepare and save dataset** creates a separate derived snapshot with parent identities, the operation specification, implementation hashes, output hash and quality information.

Guided operations include field selection, top-level rename, row filters, aggregation, returns, lagged rolling features and publication-aware as-of joins. Nested fields use component paths. Aggregate grouping and as-of entity keys are top-level fields. Source clocks are protected. Renaming a derived field also renames its existing publication/label companions.

The queue supports 32 operations. `count` counts non-null values and is aggregate-only. Rolling uses lag one by default; lag zero explicitly includes the current row. Forward returns are future labels. Missing dependencies remain null rather than becoming zero. Duplicate event times and ambiguous revisions require explicit preparation or entity selection. See [RESEARCH_DATA.md](RESEARCH_DATA.md) for exact clock and operation semantics.

The result exposes a bounded row preview, the retained preparation receipt, **Explore dataset**, **Add to project**, and **Verify reproduction**. Reproduction uses frozen inputs and the recorded operation implementation, without fetching providers. Save the project revision after adding the derived dataset link.

## Test a signal with existing C++ methods

The project’s **Test a signal** panel binds saved fields directly to five existing native methods:

| Method | Purpose |
|---|---|
| `factor` | Exploratory single-feature association |
| `factor_model` | Exploratory multivariate factor fit with its HAC contract |
| `nested_research` | Chronological nested training/holdout research |
| `purged_cv` | Purged validation splits over label-information intervals |
| `execution_backtest` | Paper execution simulation with explicit bars, volumes and signals |

Choose feature/target fields and decision/publication/label clocks. Factor fits require an explicit UTC scoring cutoff. The multivariate HAC fit requires equally spaced eligible observations. Nested research uses the observed decision timeline; it does not turn an in-sample fit into held-out evidence. Execution requires an explicit symbol list and complete symbol/bar coverage.

The JSON method controls retain algorithm assumptions and hyperparameters; source observation arrays are removed from the library templates. Optional selection JSON can supply per-feature publication clocks or corporate-action fields. It cannot replace the dataset selected in the UI. Backend validation enforces compatible fields, clocks and native contracts.

**Run saved-data analysis** retains the real native result and complete binding. **Add run to project** adds it to the editor draft; **Save revision** makes it a project variant. The full run viewer retains its parameters and receipt. Unknown publication in a free feed remains unknown; fetching, scripting or preparing it does not create historical release evidence.

## Compare variants

Save the project revision, choose 1–20 linked runs and select **Compare selected runs**. Scalar outputs appear side by side, with metric search and 50-row pages. The panel identifies changed parameter paths and retains each variant’s full parameters, diagnostics, warnings, dataset identities and receipt hash.

This is a comparison of saved outputs. It does not rank models, reconcile differing metric units or claim statistical significance. Arrays remain available in the full run receipts.

## Entity mappings

Mappings connect a project-curated brand, site, facility or asset ID to an issuer ID. Each mapping has an effective interval, optional publication time, linked evidence and notes. The end date is exclusive. A claimed publication time requires linked project evidence; a blank time remains unknown.

**Resolve saved mappings** selects an effective date and optionally a timezone-qualified knowledge cutoff. The result reports selected mappings, ambiguous issuers and exclusions. Curation/recording time is distinct from historical publication. This editor does not overwrite the security master or infer issuer ownership.

## Code, runtime and outputs

The **Code** tab supports retained Python, DuckDB SQL and C++20 source. **Save code draft** stores code, parameters and selected immutable inputs without requiring a built runtime. Reopening a saved code/run entry restores them. **Load starter** and **New blank buffer** retain the previous buffer for **Undo buffer change**. Code import accepts at most 1 MiB and never executes on selection.

**Run code** requires the verified research runtime. Its status is shown beside the run controls; **Build research runtime** is an explicit setup action. The runtime is isolated, has no provider-network access and has no host execution fallback. The runtime receipt lists the actual image, recipe, language/library versions and limits.

Container I/O:

| Path / name | Meaning |
|---|---|
| `/data/input.json` | Explicit user parameters |
| `/data/manifest.json` | Selected datasets/assets and their retained identities |
| `/data/datasets/<id>/records.json` | Saved normalized records |
| `/data/datasets/<id>/raw.json` | Retained raw value |
| `/data/assets/<name>` | Selected retained image bytes |
| `/outputs` | Writable output artifact directory |
| `dataset_1`, `dataset_2`, … | DuckDB aliases in the submitted dataset order |

Selecting an image asset also includes its parent dataset identity in the request. The Python starter writes a JSON copy preserving numeric/nested records, a CSV table, summary and a bounded observation chart; selected asset bytes are copied unchanged. SQL’s final query writes `result.csv`. C++ includes nlohmann/json and can use the runtime’s Eigen headers.

### Download saved source and inputs

Saved code drafts and runs expose **Download source** (`.py`, `.cpp` or `.sql`) and **Download input manifest**. Both refer to the selected saved receipt; unsaved editor changes require **Save code draft** first. Source bytes preserve the original UTF-8 text and newlines. The canonical manifest is downloaded as returned by the service, without JSON reserialization.

The manifest binds the saved source, parameters, dataset/file identities, input hashes, runtime identity and output hashes where present. It adds no connection credentials or embedded source datasets. Downloads do not run the code or contact providers. A later edit creates another saved receipt and export.

Outputs retain names, media types, sizes and hashes. PNG/JPEG, JSON and CSV previews are inert data; CSV cells are not executed as formulas. Text/table previews are capped at 512 KiB and 100 rows; image preview downloads are capped at 16 MiB. Larger artifacts remain downloadable. TIFF pixels can be published and inspected in **Data explorer**. Parquet remains a downloadable artifact.

Successful scripts offer **Reproduce saved run**, which requires the original runtime identity/recipe and compares output bytes, finite metrics and logs. A differing rerun remains visible as a mismatch; successful execution alone is not a claim about research validity.

### Publish outputs

Expand **Publish as a saved dataset**, review its name and publication policy, then confirm:

- **Unknown publication** is the default.
- **Use output timestamps · user asserted, unverified** is explicit. It does not make an authored timestamp provider-verified.
- CSV column typing is explicit: map chosen columns to `string`, `number`, `integer` or `boolean`. Unmapped values remain text, preserving identifiers such as `001`. Empty typed numeric/boolean values become null; invalid values reject publication.

JSON tables preserve numeric types. Publishing records or supported images creates a separate dataset bound to the source script, output hash and selected input parents. It does not change the original output. Add the resulting dataset to the project and save its revision, or open it in the explorer. Use preparation or reviewed clocks before binding output tables to historical research.

## Recurring research

**Recurring runs** lists retained schedules and their latest job state. Configure a saved code receipt or completed workflow, or snapshot the current Code, Prepare data or Test a signal controls. **Current preparation → current signal** builds a two-step workflow: the model binds to the new preparation output, with the selected fields and clocks. Review those field names after any transformation.

Choose an elapsed interval of 60 seconds–365 days, a first due time with an explicit timezone, and an optional exclusive end time. Optionally bind the current saved project revision. **Review configuration** shows the operation sequence and timing; the exact frozen request remains available in its details.

New schedules are paused unless **Enable recurring execution after saving** is checked. **Enable**, **Pause**, **Run once now** and **Cancel schedule** are explicit actions. Run once leaves a paused schedule paused and reuses the same request identity when retrying an uncertain request. A queued/running occurrence prevents another overlapping run. Blocked input/capacity and overlap outcomes are shown separately from an accepted run.

Schedules run through QuantLab2’s existing local worker while the application is open. They do not create OS services or scheduler entries. Missed intervals are skipped, without a catch-up flood. Dataset/code references are frozen; obtaining fresh provider data requires an explicitly retained workflow with a fetch step.

Inspecting a schedule shows its configuration hash, next due time and latest 50 retained dispatches. **Inspect latest job** exposes the actual retained result and attempts; verified model, workflow, code or dataset results can be opened or added to the current project draft. Save a project revision to retain that new result link. Timing/name edits use the displayed expected revision and preserve the frozen operation/project reference; create another schedule to choose a different source. Pausing/cancelling stops future dispatches and leaves existing jobs in their own lifecycle.

## Export a frozen signal series

**Export signals** accepts a retained prepared, imported or code-published table from any research source. Choose TradingView, IBKR or Questrade; enter the explicit instrument and timeframe; map distinct top-level effective-time, known-publication and numeric target-weight columns. The instrument-check column is optional and is not assumed automatically. Column names are exact, including literal dots.

The service requires 1–500 rows, a single explicit instrument, ascending unique timezone-aware effective times at millisecond precision, known publication no later than effective time, and weights in `[-1,1]`. It rejects missing/unknown clocks and invalid weights; it does not sample, sort or silently repair the source. **Generate export** shows the export scope and then offers exact source and canonical-manifest downloads. Changing a mapping clears the previous downloads.

Frozen signal replay does not translate model logic. TradingView receives a Pine indicator with isolated points and alerts only at exact confirmed bar-close matches on the specified instrument/timeframe. It does not carry targets forward, simulate trades or calculate strategy P&L. The generated source still needs checking in Pine Editor on the intended chart.

IBKR and Questrade receive standalone offline target-review companions. The user supplies the broker instrument ID and exact signal timestamp to the downloaded script. These companions do not authenticate, make broker requests or submit orders. Instrument/currency/contract identity and the meaning of exposure weights remain explicit review tasks. The exported manifest retains source, mapping, code and signal identities; code and dataset receipts remain available in QuantLab2.

## Interfaces and validation

`web/research.js` exposes `QuantLabResearch.mount`, `openProject`, `openScript`, `attach` and `dispose`. The app bridge includes `openProject`, `openScript`, `openDataset`, `openPlot` and the existing full experiment viewer. The UI uses authenticated same-origin APIs with the dashboard CSRF header. It does not evaluate JSON/code in the browser, follow arbitrary artifact URLs or use persistent browser storage for research buffers.

`tests/test_research_ui.py` runs production handlers against a synthetic DOM/API fixture: revisions, conflicts, evidence, comparisons, preparation, draft/runtime/output flows, all five native request contracts, exact saved-source/manifest download bytes, raw file uploads, reviewed clocks/types, paused schedules, guarded actions, navigation and stale-response handling. Python starter file I/O is also executed with plotting-library stand-ins and checked by the actual artifact validator. These checks do not establish native calculations, browser downloads/layout or container-library behavior; backend suites and actual browser/runtime QA establish those separate boundaries.

For isolated browser QA, `scripts/seed_research_qa.py --home build/explorer-qa-state` adds explicitly **SIMULATED** clocked data, two real C++ factor variants, a plot, a code draft and a research project. The resulting `research-qa.json` identifies the fixtures. They provide no evidence of live market predictability and do not modify installed/user-profile state.
