# Research Workspace

**Research projects** ties saved datasets, native model runs, code drafts, mixed workflows, and saved plots to an explicit, versioned hypothesis. Alongside the visual **Research** node canvas ([RESEARCH_GRAPHS.md](RESEARCH_GRAPHS.md)) and the **Listeners** studio (`quantlab-listener.exe`), it serves as the evidence ledger for iterative quantitative work. External provider calls stay isolated in **Sources**—opening projects or preparing saved data never initiates network fetches.

## Project lifecycle

1. Choose **New project**, enter a name and falsifiable hypothesis, and click **Create project**.
2. Attach saved snapshots, plots, scripts, workflows, or experiments under **Linked evidence** (the model result viewer also provides **Add to project…**).
3. Select **Save revision** to store the current hypothesis, notes, links, and entity mappings as a new immutable revision without overwriting prior versions.
4. Pick any historical revision to inspect it read-only, or click **Reload latest** to discard unsaved editor edits and return to the current saved state.

Every saved revision records direct artifact links and verified dependency hashes, so an altered dataset or artifact fails verification rather than silently substituting new evidence. Saves require `expected_revision` for optimistic concurrency: if another tab saves first, the conflicting save is rejected while keeping your draft intact in the editor so you can inspect the latest revision and reconcile changes cleanly.

Click **Export saved report** to download a self-contained offline HTML report for any saved revision, or **Report manifest** to download its canonical identities and SHA-256 hashes (save pending editor changes first). Reports assemble the hypothesis, notes, assumptions, linked evidence, variant comparisons, plot definitions, and supported retained figures without running models or contacting providers; arbitrary Explorer canvases are not automatically rasterized.

If a stored project fails integrity checks, it remains visible in the list marked **Integrity check failed**. Selecting it surfaces the verification error while leaving any healthy open project intact in the editor rather than clearing or silently repairing the manifest. Unsaved project, code, and preparation buffers persist in page memory across in-app navigation, not in browser storage—use **Save revision** and **Save code draft** before closing or reloading the window.

## Importing research files

In **Import file**, select a local CSV, JSON, Parquet, TIFF, PNG, JPEG, UTF-8 text, or PDF file between 1 byte and 64 MiB and click **Import and save file**. Intake retains the exact uploaded bytes and their SHA-256 digest in a separate dataset without running code or querying providers, and **Download original** returns the stored bytes unchanged.

CSV and supported JSON tables parse into normalized rows. CSV values stay text unless you explicitly map columns to `string`, `number`, `integer`, or `boolean`, whereas JSON retains its native value types. Optional event and publication clock names match exact top-level column names (including names containing literal dots). Publication defaults to **Unknown publication**; choosing **Use mapped timestamps · user asserted, unverified** records those timestamps explicitly as author assertions rather than provider-verified historical release times.

Image uploads preserve original pixels for inspection in **Data explorer** or canvas Display nodes. Parquet, plain text, and PDF uploads remain inert binary files with a single metadata row—intake does not decode Parquet tables, run OCR, or execute PDF scripts. Select those files explicitly under **Retained files / image assets** when running custom code so the runtime manifest exposes their staged read-only paths. CSV-specific typing and table clock controls stay disabled for non-tabular formats.

After upload, the summary distinguishes parsed rows from retained files or images and offers **Explore dataset**, **Add to project**, and **Download original**. Failed uploads keep your file selection and options intact for retry without saving file contents to browser storage. See [RESEARCH_FILES.md](RESEARCH_FILES.md) for full format limits and HTTP/SDK details.

## Preparing data

The **Prepare data** tab builds deterministic derived tables from a selected saved dataset. Add steps in execution order through the guided builder or edit the operations JSON directly, then click **Prepare and save dataset** to store a separate immutable snapshot binding parent IDs, operation specs, implementation hashes, output record hash, and quality diagnostics.

Guided operations cover field selection, top-level rename, row filtering, aggregation, returns, lagged rolling windows, and publication-aware as-of joins (up to 32 operations per preparation). Nested fields use component arrays, while aggregate grouping and as-of entity keys use top-level field names. Source clocks are protected, renaming a derived field renames its `_available_at` and `_label_end` companions together, `count` applies strictly to non-null values inside `aggregate`, rolling features default to `lag: 1` (`lag: 0` explicitly includes the current row), and forward returns are labeled as future outcomes. Missing dependencies remain null rather than becoming zero, and duplicate event times or ambiguous revisions require explicit filtering or entity selection. See [RESEARCH_DATA.md](RESEARCH_DATA.md) for exact semantics (including `observation_join` and retrospective bindings).

The output panel shows a bounded row preview, the preparation receipt, **Explore dataset**, **Add to project**, and **Verify reproduction** (which replays the frozen parents and recorded implementation offline). Remember to click **Save revision** after attaching a new derived dataset to the project.

## Testing signals with native C++20 methods

The **Test a signal** panel binds saved table columns directly to five native methods executing in QuantLab2's C++20 compute engine (`quantlab-core.exe`):

| Method | Purpose |
| --- | --- |
| `factor` | Exploratory single-feature association |
| `factor_model` | Exploratory multivariate factor fit with its HAC inference contract |
| `nested_research` | Chronological nested training and holdout evaluation |
| `purged_cv` | Purged validation splits over label-information intervals |
| `execution_backtest` | Paper execution simulation with explicit bars, volumes, and signals |

(The underlying `research_data.bind()` backend also supports `linear_prediction` and explicit retrospective mode via API, SDK, and CLI; see [RESEARCH_DATA.md](RESEARCH_DATA.md).)

Select feature, target, decision-time, publication, and label-maturity columns. Exploratory `factor` and `factor_model` fits require an explicit UTC `as_of` cutoff, and `factor_model` requires equally spaced observations when using positive HAC lags. `nested_research` evaluates strictly along the observed decision timeline without converting in-sample fits into holdout claims, while `execution_backtest` requires an explicit symbol list with complete symbol/bar coverage. Method JSON parameters hold hyperparameters and modeling assumptions with template arrays stripped, and optional selection JSON can specify per-feature publication clocks or corporate-action columns without overriding the dataset chosen in the UI.

Click **Run saved-data analysis** to run the native calculation and retain its binding, then use **Add run to project** and **Save revision** to store it as a project variant. Unknown publication times in free feeds remain unknown—fetching, scripting, or preparing them never creates historical release evidence.

## Comparing variants and curating entity mappings

From a saved project revision, select 1 to 20 linked runs and click **Compare selected runs** to inspect scalar metrics side by side with metric search and 50-row pagination. The comparison highlights changed parameter paths alongside each run's full parameters, diagnostics, warnings, dataset identities, and receipt hash. It is strictly a side-by-side record of saved outputs: it does not rank strategies, harmonize differing metric units, or claim statistical significance. Full arrays remain available inside each individual run receipt.

Under **Entity mappings**, associate project-curated brands, sites, facilities, or asset identifiers with an issuer ID using an effective interval (exclusive end date), optional publication timestamp (which requires linked project evidence and stays unknown when blank), and notes. **Resolve saved mappings** evaluates an effective date and optional timezone-qualified knowledge cutoff, reporting matched mappings, ambiguous issuers, and exclusions. Recording time stays separate from historical publication, and project mappings never alter the global security master or infer legal ownership.

## Code, isolated runtime, downloads, and publication

The **Code** tab manages retained Python, DuckDB SQL, and C++20 scripts. **Save code draft** persists source code, parameters, and immutable input selections without requiring Docker; reopening a saved entry restores the exact state, while **Load starter** and **New blank buffer** preserve the previous buffer for **Undo buffer change**. Imported code files are capped at 1 MiB and never run on selection.

**Run code** executes inside the verified Docker [research runtime](RESEARCH_RUNTIME.md), with live readiness displayed next to the controls and **Build research runtime** available as an explicit setup action. Execution is fully isolated with no provider network and no host fallback, and every receipt records the exact image ID, recipe hashes, library versions, and resource limits.

| Container path / alias | Contents |
| --- | --- |
| `/data/input.json` | Explicit user parameters |
| `/data/manifest.json` | Selected datasets, binary assets, and verified hashes |
| `/data/datasets/<id>/records.json` | Saved normalized records |
| `/data/datasets/<id>/raw.json` | Retained raw source value |
| `/data/assets/<name>` | Explicitly selected retained file or image bytes |
| `/outputs` | Writable output artifact directory |
| `dataset_1`, `dataset_2`, … | DuckDB table aliases in submitted dataset order |

Selecting a binary or image asset automatically includes its parent dataset identity. The Python starter writes a JSON copy preserving nested values, a CSV table, a summary, and a bounded chart while copying selected assets unchanged; SQL writes its final query to `result.csv`; and C++20 scripts have `<nlohmann/json.hpp>` and Eigen available in the container.

Saved code drafts and runs provide **Download source** (`.py`, `.cpp`, or `.sql`, preserving exact UTF-8 bytes and line endings) and **Download input manifest** (returned verbatim as canonical JSON without reserialization). Save pending changes via **Save code draft** before downloading. The manifest seals code, parameters, dataset/file identities, input hashes, runtime identity, and output hashes without including credentials or embedded source datasets.

Output previews render PNG/JPEG, JSON, and CSV as inert data (CSV cells are never evaluated as spreadsheet formulas), capping inline text/table previews at 512 KiB and 100 rows and inline image previews at 16 MiB while keeping larger artifacts downloadable. Published TIFFs can be inspected in **Data explorer**, and Parquet files remain downloadable artifacts. Completed runs offer **Reproduce saved run**, which requires the exact original runtime identity and compares output bytes, finite metrics, and logs—reporting any mismatch openly rather than assuming research validity.

To promote a checked script output into a saved dataset, expand **Publish as a saved dataset**, review its name and clock policy, and confirm:

- **Unknown publication** is the default; **Use output timestamps · user asserted, unverified** is explicit and does not certify provider release times.
- CSV publication maps explicit column types (`string`, `number`, `integer`, or `boolean`) so unmapped columns remain strings, empty typed cells become null, and invalid cells reject publication. JSON tables keep their native numeric types.

Publishing creates a separate dataset linked to the script receipt, artifact hash, and input parents without mutating the original artifact.

## Recurring research runs

**Recurring runs** lists saved local schedules and their latest job state. Build a schedule from a saved code receipt, a completed workflow, or your current **Code**, **Prepare data**, or **Test a signal** settings—selecting **Current preparation → current signal** creates a two-step workflow binding the model to the preparation output (verify transformed field names before saving).

Configure an elapsed UTC interval between 60 seconds and 365 days, a timezone-qualified start time, an optional exclusive end time, and an optional pinned project revision. Use **Review configuration** to inspect the operation sequence and timing before saving. New schedules remain paused unless **Enable recurring execution after saving** is checked. **Enable**, **Pause**, **Run once now**, and **Cancel schedule** are explicit actions: running once leaves a paused schedule paused, reuses the same request identity on retry, and prevents overlapping queued/running occurrences while separating blocked capacity or overlap states from accepted runs.

Schedules execute on QuantLab2's local job worker while the application or `python -m quantlab worker` is running; they never install OS services or Task Scheduler entries (continuous sign-in alert monitoring belongs in the **Listeners** studio via `quantlab-listener.exe`). Missed intervals skip cleanly to the next single slot without backlog floods, and inputs stay frozen unless the scheduled workflow contains an explicit `fetch` step. Inspecting a schedule displays its configuration hash, next due time, and the 50 most recent dispatches; **Inspect latest job** opens the underlying receipt so verified outputs can be added to your project draft. Timing and name updates enforce `expected_revision` while keeping the frozen operation and project link unchanged.

## Exporting frozen signal series

**Export signals** takes any retained prepared, imported, or code-published table and generates an offline signal handoff for **TradingView**, **IBKR**, or **Questrade**. Enter the explicit instrument and timeframe, then map distinct top-level effective-time, known-publication, and numeric target-weight columns (exact column names, including literal dots), plus an optional instrument-check column.

Validation requires 1 to 500 rows, a single explicit instrument, strictly ascending unique timezone-aware effective times at millisecond precision, known publication times no later than effective time, and target weights within `[-1, 1]`. Missing clocks or out-of-range weights reject cleanly without sampling, sorting, or silent repair. Clicking **Generate export** summarizes the export scope and enables exact source and canonical-manifest downloads (changing any mapping invalidates prior downloads).

Signal export replays frozen targets rather than translating strategy logic:

- **TradingView**: generates a Pine Script indicator plotting isolated points and alerts strictly on exact confirmed bar-close matches for the specified instrument and timeframe—it does not carry targets forward, simulate fills, or compute strategy P&L, and should still be checked in Pine Editor.
- **IBKR and Questrade**: generates standalone offline target-review companion scripts to which you supply the broker instrument ID and exact signal timestamp. These companions never authenticate, contact a broker API, or submit orders; contract identity, currency, and exposure sizing remain explicit human review steps.

## Frontend bridge and QA boundaries

`web/research.js` exposes `QuantLabResearch.mount`, `openProject`, `openScript`, `attach`, and `dispose`, paired with app-bridge helpers `openProject`, `openScript`, `openDataset`, `openPlot`, and the experiment viewer. All workspace calls use authenticated same-origin endpoints with the dashboard CSRF header, never evaluate untrusted JSON or code in the browser, never fetch arbitrary artifact URLs, and never store research buffers in persistent browser storage.

`tests/test_research_ui.py` exercises the production frontend handlers against a synthetic DOM/API harness covering revisions, conflict handling, evidence links, variant comparisons, preparation, code/runtime/output flows, all five native signal contracts, exact download bytes, raw file uploads, reviewed clocks/types, paused schedules, guarded actions, navigation, and stale-response cancellation, plus artifact-validator checks on Python starter I/O. Those unit tests do not verify native C++ math, real browser rendering/downloads, or container packages—those are verified separately by backend suites and real browser/runtime QA.

For isolated browser QA, run `scripts/seed_research_qa.py --home build/explorer-qa-state` to populate explicitly **SIMULATED** clocked data, two real C++ factor variants, a plot, a code draft, and a research project (indexed in `research-qa.json`) without modifying installed user state or implying live market predictability.
