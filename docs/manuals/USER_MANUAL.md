# QuantLab2 user manual

This manual describes the native Windows Desktop workstation (`QuantLab2.exe`),
Terminal CLI, background Windows Signal Listener daemon (`quantlab-listener.exe`),
and Python SDK. Standalone browser webapp mode has been removed.
**Workflow** is the primary research workspace. The [research manual](RESEARCH_MANUAL.md) teaches the research process;
the [reference](REFERENCE_MANUAL.md) explains contracts and registers every model
and source. Read [limitations](LIMITATIONS.md) before interpreting market results.

## Installation, User Data Folder & Compute Budget

During Windows installation (`Install-QuantLab2.ps1`), QuantLab2 asks for:

1. **User Data Folder** (defaulting to `%LOCALAPPDATA%\QuantLab2\state`): stores your
   `saves`, `cache` (including compiled C++20 custom-node binaries), `.env` file,
   `custom_nodes`, `workflows`, `listeners`, `config`, `exports`, `blobs`, and `engines`
   separately from the versioned application install. Upgrades preserve your user data untouched.
2. **Compute Engine Budget**: configures **Max CPU Threads** (OpenMP), **Max Allowed Memory (MB)**,
   and **GPU Acceleration** (DirectCompute D3D11 HLSL supporting AMD Radeon, NVIDIA, and Intel GPUs,
   or CPU Only) in `<UserData>\config\compute.json`. You can adjust these at any time under **Setup → Compute Engine, GPU & C++20 Compiler** and run the live 1M-path GPU vs CPU Benchmark.
3. **Required & Optional Toolchains**: the installer checks for **Python 3.12+**,
   **MSVC C++20 Build Tools**, and **Microsoft Edge WebView2 Runtime**, providing direct official
   download links for the latest versions whenever a prerequisite is missing, plus an optional
   checkbox to install **Cython** into QuantLab2's private environment.

## Liquid Glass Desktop Interface

QuantLab2 Desktop uses a frosted **Liquid Glass Aurora** interface with an animated
multi-orb gradient backdrop, subtle micro-grain surface texture, domain-colored navigation icons,
and light/dark appearance themes. On desktop, the sidebar smoothly expands when hovered or
keyboard-focused and collapses to icons when you leave it, while preserving slim custom scrollbars.

## Node-Based Signal Listeners & Windows Notifications

Open **Listeners** in the sidebar (or drag a **Signal listener (Polarity / Rule)** node onto the
**Workflow** canvas) to convert live data sources or saved datasets into real-time Windows alerts:

- Wire a Data Source, Saved Dataset, or **Text features** node into a **Signal listener** node.
- Configure segregated **Positive lexicon terms** and **Negative lexicon terms** (scored in parallel
  via C++20 OpenMP `text_polarity_batch`), directional thresholds (`positive_threshold`,
  `negative_threshold`), minimum evidence count (`min_evidence`), polling interval, and cooldown.
- Deploy listeners to the detached Windows background service (`build/quantlab-listener.exe`),
  which runs quietly in the Windows System Tray, optionally starts at Windows sign-in, and fires
  native **Windows 10/11 Toast Notifications** whenever directional evidence crosses your thresholds.

![QuantLab2 Liquid Glass Signal Listeners dashboard with Windows background service controls and C++20 polarity alerts](images/listeners-dashboard.png)

## Start in Workflow

Open **Workflow** in the sidebar. Add source, data, preparation, text, imagery,
model and chart nodes from **Node library**, then connect their sockets. Select a
node to edit its structured controls in **Inspector**. Ordinary research uses
these forms and connections; writing custom Python, SQL, C++ or workflow JSON is not required.
Custom code remains an optional node for methods you want to implement yourself.

Use **Import custom node** in the library header to import a Python or C++
function file. You can also put it in your user folder's `custom_nodes`
directory and choose **Rescan folder**. The resulting **Custom nodes** category
has argument controls and input/output sockets inferred from the function.
Importing does not run code; execution uses the offline research runtime.
Saved graphs retain the exact source version. See the
[custom-node guide](../CUSTOM_NODES.md) for examples, supported types,
data inputs, replay and the illustrated companion PDF.

The left library has expandable categories: **Data sources**, **Saved data**,
**Data preparation**, **Text & documents**, **Imagery analysis**,
**Visualizations**, **Analysis**, **Signal listeners**, **Code** and **Custom nodes**. Sources are grouped by topic,
including news, shipping, traffic, weather and market data; analysis is grouped
by discipline. Search names or categories, use the result's category path, and
star frequently used nodes to find them under **Favorites**.
Open **Filters** to limit the node type or include paid/BYO providers.
Credentials and permitted-use settings remain in **Connections / keys**.

Double-click empty canvas space, or choose **Add node**, to open quick search.
Use arrow keys to choose a result, Enter to insert it, and Escape to close.
You can also drag a socket's cable onto empty canvas space: search results are
limited to compatible nodes, and choosing one inserts and connects it. Choose
the input or output if several sockets match. Escape cancels without changing
the graph. Insertion does not fetch data or run a model. The center holds the
canvas; drag nodes to arrange it, pan/zoom, or use its controls and minimap.
The right inspector edits the selected node. The bottom **Data**, **Chart**,
**Runs** and **Project** tabs inspect retained results. Resize the panels with
their dividers; **Inspector** hides or restores that panel. **Undo / Redo**
change the graph draft. They do not undo a completed fetch, saved result or paper
transaction.

A successful run opens its final saved plot in **Chart**. You can reopen a
completed plot with **Open chart** in **Runs**. Moving nodes, panning or zooming
does not invalidate its calculation; the output still names the revision that
produced it. Changing inputs, field mappings or connections marks it as prior
output until you run the edited graph.

On desktop, the sidebar expands when hovered or keyboard-focused and collapses
to icons when you leave it. Its labels remain available to screen readers.

For a first graph:

1. Choose **Saved dataset**, then select an existing snapshot in its inspector.
   Alternatively add a source and edit its declared request fields, or use
   **Import file**. Provider credentials belong in **Connections / keys**.
2. Add **Select fields**, **Filter records**, **Returns / labels**, **Lagged rolling
   feature** or another preparation tool. Drag the first node's **Data** output
   to its dataset input. Choose fields from the connected snapshot.
3. Add a model. For a supported source-bound method choose **Use a saved research
   dataset**, then connect Data. Select the actual value/feature, target and
   clock fields. Model-specific contracts, currencies and calibration parents
   still apply; every numerical method does not accept the same table.
4. Open **Visualizations**, then choose a preset under **2D plots**,
   **Financial charts**, **3D plots**, **Maps & globes**, **Hierarchy & flows**,
   **Images & rasters** or **Tables**. Connect Data and select mappings.
   One Data wire carries the dataset and its source hashes together.
5. Name the graph and write its hypothesis under **Project**. **Save** retains an
   immutable revision. An incomplete draft can be saved; **Check** identifies
   missing controls and incompatible connections.
6. Choose **Run graph**, or **Save & run** when the draft changed. Fetches,
   calculations and built-in extraction occur only after this explicit action.
   Inspect the saved node statuses and warnings under **Runs** before interpreting
   a result. Failure stops dependent steps; opening a graph does not rerun it.

The palette's **Templates** menu offers **Company evidence**, **Factor
comparison** and **Public records → map**. A template is a wiring aid with
unfinished inputs or hypothetical method parameters, not a validated hypothesis
or a download of every required dataset. Replace its inputs and inspect units,
publication clocks and numerical assumptions before running.

### Install a populated real-source study

Open **Workflow → Templates → Bundled studies** at the bottom of the node
library. On an empty canvas, choose **Open bundled study** instead. Select the TLT
rates/news/currency study or Panama shipping/weather/Brent study and inspect its
sources, fixed split and limitations. Choose **Install & open study** to create
local source datasets and a saved populated graph. It preserves your current
draft and makes no provider request. No API keys are needed for the included
retained snapshots. This differs from the unfinished wiring templates above.

TLT installs five datasets and three workflows. The initial **TLT · rate and
price attribution** tests the contemporaneous relationship. Under **Saved
graphs…**, select **TLT · incremental news prediction** for the separate future
return test or **TLT · review original Fed statements** for its 24-document
text preview. Each graph runs only when you choose **Run graph**. The shipping
example installs three datasets and one 17-node workflow.
The TLT attribution and news-prediction workflows each have 20 nodes, including
a candlestick view of retained actual OHLC prices. Its distribution-adjusted
return target is separate from the raw OHLC display.
Use **••• → Restore previous draft** to return to the draft you left when
opening the study.

![Actual web dashboard: the populated 20-node TLT attribution workflow and its saved 247-observation holdout scatter. Layout changes leave the saved analysis output intact.](images/study-tlt-workflow.jpg)

These study graphs contain a short supplied Python step to arrange native
prediction/contribution outputs into a chartable table. Build the optional
research image under **Projects → Code → Build research runtime** using an
existing Docker Linux engine before running it. You do not have to write that
step. Native C++ supplies the model fit, frozen-coefficient predictions and
metrics; missing runtime remains an explicit failure.

Return to the installed graph and choose **Run graph**. Inspect completed nodes
under **Runs**, then the retained **Data / Chart** outputs and baseline/augmented
holdout comparison. **Reproduce** replays its saved workflow. Installation,
opening and replay do not silently collect newer data or change provider keys.
Select a scatter, timeline, table or waterfall output node to inspect its saved
view. The contribution waterfall is for the first holdout observation, fixed
by date rather than selected for a favorable result.

![Actual web dashboard: the first held-out TLT observation's three fitted model contributions. These terms describe the model prediction.](images/study-tlt-contributions.jpg)

![Actual web dashboard: 742 retained TLT OHLC observations mapped to a candlestick chart in Inspector. Cash distributions belong to the separate return calculation.](images/study-tlt-candles.jpg)

In **TLT · review original Fed statements**, run **Extract terms and numbers**
to inspect the original text and numeric candidates. The passage **0 to 1/4
percent** has an upper value of **0.25 percent**. Select **High · 0.25** and the
reviewed **percent** unit for `federal_funds_upper_bound`; entity/date evidence
remain **Unassigned** until reviewed. Checking a candidate is a review
selection, not publication of a financial fact.

![Actual web dashboard: the retained Fed statement and its 0 to 1/4 percent source span, with publication unknown.](images/study-tlt-news-source.jpg)

![Actual web dashboard: High 0.25 is selected for the percent range. Entity/date evidence are Unassigned and the reviewed feature remains unpublished.](images/study-tlt-news.jpg)

![Actual web dashboard: the 17-node Panama shipping/weather/Brent workflow, its 52-observation holdout scatter and the open Templates menu containing Bundled studies.](images/study-shipping-workflow.jpg)

![Actual web dashboard: the expanded saved shipping holdout scatter displays all 52 observations with zero excluded. Its weak visual relationship is retained.](images/study-shipping-holdout.jpg)

The study nodes labelled **Match observation date** (`observation_join`) align exact observation keys,
not historical availability. The explicit retrospective model mode permits a
descriptive fit while retaining unknown publication clocks. The separate strict
clock check remains ineligible for a historical trading claim. Follow the
[two-study workbook](TUTORIAL_WORKBOOK.md) before interpreting any coefficient,
forecast error or currency contribution. The studies place no orders.
The retained tests support the expected contemporaneous TLT/rate association;
the fixed news and shipping predictive extensions did not improve their
held-out error comparisons. See the workbook's measured results and the
[validation receipt](../evidence/multisource-studies-validation.json).

### Run one node, reopen and export a graph

**Run node + inputs** runs the selected node and its prerequisites. An upstream
Fetch node therefore makes a fresh request. **Use saved inputs** runs only that
node using completed, verified predecessor outputs from a retained run of the
same graph revision. It rejects missing, failed or stale predecessors. Select
the intended **Runs → Saved runs…** entry first; do not assume an earlier result belongs
to edited parameters. Prior-revision output is labelled as such.

**Saved graphs…** reopens a recipe. Its saved revisions retain the request
values, wires and layout. **Saved revision** selects an older version; saving
requires the current revision identity so concurrent edits do not silently
overwrite one another. Changing a model control creates new research work;
previous calculations remain retained. The **Runs** tab can reopen older graph
runs and **Reproduce** their frozen workflows without provider requests.

Use **••• → Export saved graph** for an exact saved recipe and hash, and
**Import graph** to verify and copy one into this workspace. An export contains
the supplied recipe, not copies of its datasets or provider credentials. Choose
local retained inputs when their original IDs do not exist. Import clears a
foreign project link unless a local one is explicitly supplied. Code and other
literal user content stay in the recipe: do not embed secrets in them.

Each graph supports at most **20 nodes**. Use separate saved preparation and
analysis graphs when a study is larger, connecting them through explicitly
selected retained datasets. A source snapshot is never replaced just because
a newer download exists. [Graph contract](../RESEARCH_GRAPHS.md).

### Text, imagery and combined evidence without custom code

For a filing or imported document, connect **Saved dataset → Extract document
text**. Choose pages and inspect their source evidence. Connect its output, or
a news table, to **Text features / review**; select top-level text fields,
company aliases and counted terms. Run the preview, inspect each sentence,
number, currency, unit, range and date/entity evidence, then explicitly publish
the selected features. **Per-document word / term / company counts** supplies
built-in numeric features as well. A new preview never automatically approves
its candidates. Nearby company names do not establish issuer exposure or a
fiscal quarter.

![Actual native text review of a simulated news item: select a quantity and review its feature name, unit, entity and date evidence before publishing](images/workflow-text-review.png)

For numeric satellite work, obtain compatible retained spectral AOIs, then use
**Spectral band summary** or **NDVI + quality mask**. NDVI requires calibrated
Sentinel-2 B04/B08 from the same scene and grid; optional SCL screening uses
declared classes and matching nearest-neighbor data. Inspect valid/excluded
pixels, units and acquisition/publication clocks. A thumbnail, GIBS color image
or uncalibrated band is not interchangeable with reflectance. A vegetation
statistic is not a count of cars or evidence of a retailer's sales.

![Actual retained Sentinel-2 B04, B08 and SCL inputs connected to NDVI. These are real spectral observations; publication time remains unknown and no issuer mapping is assigned](images/workflow-raster-join.png)

**Assert entity / feature labels** adds only reviewed text labels and their
evidence/knowledge clocks. It cannot overwrite numeric measurements or original
publication times. **Join by available time** aligns eligible entity features
to decision rows. Follow a join with **Rename fields** to keep its `features`
under a distinct name before joining another source. Unknown or later source
or assertion clocks remain ineligible for earlier decisions. The
[workbook](TUTORIAL_WORKBOOK.md) gives the complete cross-source sequence.

Built-in PDF and raster extraction use the fixed offline research runtime.
When needed, open **Projects → Code** and explicitly **Build research runtime**
using an already installed Docker Linux engine. No custom script is required
for those built-ins. The app does not install Docker, alter OS settings or use
a host-execution fallback. Saving graphs, inspecting data and running ordinary
native numerical methods do not require building that image.

## First launch, tour and manuals

After setup and session sign-in dialogs are finished or deliberately deferred,
the app asks whether you want the complete tour. The tour panel shows the
current topics, step count and estimated reading time from the installed
content. Running models, registering for keys and collecting real data take
additional time; the guide does not perform those actions automatically.

Choose **Start tour**, **Not now** or **Don't show again**. The nonmodal guide
leaves the app usable. **Back / Next** walks the steps; **Topic / Step** jumps to
a specific subject. Model steps select a hypothetical sample and source steps
select a catalog entry. They never execute a model, fetch a provider, book a
paper event or place an order. **Minimize** folds the guide; **Pause** saves the
current step and visits in this workspace. Reopen **Help / Tour** to resume,
revisit or restart. A declined/completed tour does not automatically reopen.

Use **Manuals** in the sidebar or **Help / Tour → Manuals** to read these five
manuals. **Download Markdown** saves the full selected manual, including the
complete model/source/terminal reference. Terminal equivalents are `manuals`
and `manual user --output NEW_FILE.md`.

## Install, launch and choose a workspace

Run the Windows installer as your own user. It installs the native desktop,
separate web launcher and terminal launcher, with an application Python
environment. **User content** has its own text field and **Browse...** button.
Choose the folder for saved research, workflows, custom nodes, `.env`, API
configuration and local state. The initial default is
`%LOCALAPPDATA%\QuantLab2\state`; updates remember the selected folder. The
installer shows it again in the completion summary. Keep a verified backup
before updating.

The selected folder contains:

| Location | Contents |
| --- | --- |
| `registry.sqlite3`, `blobs/` | Saved projects, workflows, datasets, run receipts and encrypted connection records |
| `saves/`, `workflows/`, `exports/` | Folders for your saved and exported files |
| `custom_nodes/` | Imported custom-node source and metadata |
| `config/imports/` | Private copies of explicitly imported API setup files and their environment values |
| `.env` | Your local API environment file, when supplied; existing contents are never replaced by setup |
| `engines/`, `research-runtime/` | Retained native engines and the research-runtime receipt for this home |

Selecting an existing folder reuses its saved state. A new folder starts a
separate home; setup does not move or delete the previous folder's contents.
Application versions keep their own recorded home. To change a previously
installed version's home, use a separate install location rather than replacing
its launch settings. The desktop, web and terminal launchers use the same
selection. Explicit terminal `--home` or launcher `-HomeDirectory` options can
open another home for a separate session.

For a file-based API setup import, `<home>/.env` takes precedence over the
config's referenced environment file. If the chosen home has no `.env`, setup
uses the explicitly referenced file; a source checkout can also fall back to its
project `.env` when no reference is given. A dry run writes no setup copies.
Browser imports accept an uploaded environment file rather than reading a
config-supplied path on the computer. Do not publish or share the private
`config/` folder or `.env`.

The **IBKR Client Portal Gateway** installer option is optional and unchecked
for a new installation. Select it to download Gateway and a private Java runtime,
generate its private localhost certificate and Python certificate pin, and
enable IBKR. It changes no Windows certificate store or Registry settings and
adds no service, scheduled task or autorun entry. No administrator account is
needed. QuantLab2 starts this managed Gateway when the
connection is enabled; you still complete IBKR login and MFA yourself.

Leave the option off to use QuantLab2 without IBKR. On a reinstall, **Keep
existing IBKR choice** preserves the current setting. Uncheck that control to
change the choice: an unchecked **Use IBKR** disables it without deleting saved
connection settings or keys. Disabled IBKR connections do not request sign-in
or start the managed Gateway. An unattended upgrade keeps the existing choice
unless an IBKR option is supplied. Rerun the installer with IBKR selected to
install the managed runtime later.

Open **QuantLab2** for the native window. **QuantLab2 Web** opens the authenticated
dashboard in your normal browser. **QuantLab2 Terminal** opens the command
environment. Both interfaces use the selected local state. A separate launch can
own a separate local backend; closing one desktop does not stop an independently
started web service. Scheduled local work requires a service or continuous worker
to remain running.

The desktop needs Microsoft WebView2 Runtime. Its missing-runtime dialog links
to Microsoft's installer. The backend chooses an available loopback port and
uses a one-use launch ticket privately. Refresh the loaded page rather than
copying a consumed ticket. To use the ordinary browser, use the web launcher.
Never share a launch URL, service token, state backup or API configuration file.

For a source checkout, run `./scripts/build-core.ps1` and
`./scripts/build-desktop.ps1`, then use the project launcher. `python -m quantlab
doctor` checks native and solver availability. Global `--home` precedes the
subcommand: `python -m quantlab --home "D:/Research/state" doctor`.

## First-run source wizard

1. Select the sources you actually intend to use. Filter/search the catalog;
   free access can still require a personal API key.
2. For each selected source, supply the displayed required fields. Optional
   keys can improve a provider limit, but the source contract remains the
   authority. Registration links lead to the provider's site.
3. Configure browser sign-in instructions when a feed requires an interactive
   session. Do not paste browser cookies or brokerage passwords into key fields.
4. Confirm the displayed personal research, storage and display permissions.
   A public endpoint does not by itself grant every use or redistribution right.
5. Review and finish. Existing saved secret fields are shown as saved, not
   disclosed. Leaving one blank preserves its saved value where the wizard says
   so. A validation error should be corrected before completing setup.

Use **Setup → Setup wizard** to reopen it. You can deliberately complete
local-only setup without connecting a provider, then use imported data and
synthetic exercises. Completing the wizard without IBKR selected turns IBKR
off and retains its saved settings. Other previously saved connections remain
configured until removed.

For a prepared installation, use `setup --config PATH --dry-run` before
`setup --config PATH`. The configuration importer supports the documented JSON
schema and external environment references; see [configuration setup](../SETUP_CONFIG.md).
Keep real credentials in the private file/environment and out of research
examples, repositories, screenshots and exported reports.

## Traffic feeds

Open **Setup → Traffic feeds** to enter supported state or provincial credentials
one provider at a time. California Caltrans cameras and New York public
cameras/events are pinned as **No API key**; **Open source** selects the existing
adapter without requesting data. Ontario has its own issued-key form.

**Save credentials** stays local. Blank saved fields keep their values, and
**Clear entered values** clears only unsaved text. **Test saved connection** is
an explicit bounded provider request that retains validation evidence. Missing
optional state credentials leave those providers unconfigured. PennDOT and
Minnesota use issued data-feed credentials, not website passwords.

See [traffic feed setup](../TRAFFIC_SETUP.md) for registration links, keyless
coverage and the 50-state/DC capability table. A listed state does not imply
complete road or camera coverage.

## Session-start sign-ins and IBKR

The session checklist covers every enabled, configured connection, including declared
custom-feed browser sessions. Open each listed login in the normal browser,
complete the provider's login/MFA, then recheck supported status. A manual
confirmation applies to the interactive session; it is not proof of a usable
market quote. Reopen the checklist whenever a provider session expires.

IBKR uses **Client Portal Gateway** on the same computer. The optional installer
component supplies and starts a managed Gateway while IBKR is enabled. You can
instead run an external Gateway yourself and configure its port and trusted
certificate or independently verified fingerprint. Use **Setup → Use IBKR**
to choose whether this connection participates in startup
checks. Disabling preserves its saved settings and removes its sign-in reminder.

This connector uses local login and MFA; QuantLab2 has no registered IBKR OAuth
integration. An unreachable Gateway needs setup; a reachable Gateway that
requires authentication offers **Open Gateway sign-in**. The browser may show a
private-certificate warning; review it and decide whether to proceed yourself.
The app does not add OS trust or bypass that warning. Choose the exact stock
listing/conid before fetching a quote or history. QuantLab2's adapter is read-only; the
actual verified workflow is IBM listing selection, delayed quote and daily
history. It neither imports brokerage positions nor submits orders. The
[IBKR guide](../IBKR.md) contains exact setup and verified scope. IBKR documents
retail Gateway authentication and separate product/data permissions in its
[Web API introduction](https://www.interactivebrokers.com/docs/web-api/getting-started)
and [Canadian permissions guide](https://www.interactivebrokers.ca/en/accounts/trading-and-market-data.php).

For Canadian accounts, IBC's published restriction concerns API submission from
your own application for equities on Canadian exchanges/marketplaces. Do not
generalize that statement to every US product or every futures contract.
[IBC API FAQ](https://www.interactivebrokers.com/support/faq/content/use-api-canada-73525898).

## Workspace and navigation

| View | Main task | What to inspect before proceeding |
|---|---|---|
| Workflow | Build a graph through forms and typed Data connections | Saved graph revision, source inputs, clocks, failures and prior-run labels |
| Workspace | Check engine, saved data and recent work | State directory, source dates and whether data is synthetic |
| Tools → Model library | Inspect any registered model's complete contract and sample | Units, assumptions, convergence and acceptance |
| Options | European/American pricing, simulation and implied volatility | Exercise convention, dividend/rate assumptions and solver error |
| Volatility | Fit and evaluate saved smiles/surfaces | Quote conventions, train/holdout gates, approved maturity scope |
| Rates | Choose currency, dated trade, curves and fixings | Index identity, calendars, availability and required coverage |
| Portfolio risk | Historical/conditional risk and allocation work | Return alignment, horizon, exposure units and residual diagnostics |
| Backtest | Lagged research simulation | Costs, signal availability, holdouts and source selection |
| Paper portfolios | Persistent cash/share books | Account currency, current revision, exact frozen preview |
| Portfolio planner | Multiple dated decisions and first-step preview | Forecast horizon, costs, cash constraints and baseline revision |
| Currencies | CAD-pivot reporting, stress and P&L bridges | Common FX date, lag and fixed-holding versus ledger scope |
| Sources | Configure/fetch/import and inspect saved snapshots | Adapter state, key requirements, clocks and raw/adjusted basis |
| Projects | Retain a hypothesis, linked evidence, comparisons, reports and recurring research | Project revision, frozen inputs, feature/label clocks and run lineage |
| Explorer | Chart saved records and inspect maps or retained image pixels | Typed mappings, examined/excluded rows, source hashes and georeferencing |
| Securities | Review exact-date listings, events and coverage | Permanent IDs, unresolved aliases and accepted reduced history |
| Monitoring | Rules, evaluations, alerts and schedules | Worker activity, eligible saved observations and thresholds |
| Runs | Inspect, reproduce and compare retained calculations | Inputs, dataset/engine hashes, warnings and hypothesis |
| Operations | Source evidence, jobs and operational status | Observation basis, dated explicit check and latest attempt |
| Setup | Sources, keys, sign-ins and preferences | Required fields and actual connection status |

Use **Appearance** for Light, Dark or System. Navigation and controls use the
same glass theme throughout the app. Fonts are bundled for offline use;
decorative gradients and transitions respect reduced-motion preferences.
Orange is the primary accent; red and green express status.
A green numerical result is not a forecast or trading
approval. The learning tour can be paused and resumed; selecting a model step
loads its hypothetical contract for inspection and does not run it automatically.

## Fetch, import and inspect data

Select an **implemented** source, save its connection, inspect its sample request
and change only declared parameters. Fetch a bounded request once and inspect
the resulting count, warnings, request identity and receipt date. Provider quotas
and free-tier coverage vary. A **manual** entry names a source to import or
integrate; a **candidate** entry has no proven reusable adapter. **Configurable**
REST requires your authorized endpoint and explicit response mapping.

Saved datasets retain original raw content and normalized records in hashed
snapshots. A series observation date, its publication time and the local download
time are different fields. An unknown original publication time must remain
unknown. Historical `as_of` selections exclude unavailable rows rather than
inventing a publication date or forward-filling a missing fixing.

**Import file** accepts generic CSV/JSON tables and retained Parquet,
PNG/JPEG/TIFF, UTF-8 text and PDF bytes, up to 64 MiB. Generic tables do not need
market-only `close` or symbol columns. The fuller **Projects → Import file** form
lets you select column types and explicit clock mappings. CSV stays text unless
types are chosen; JSON retains nested values. Opaque files remain exact assets
for a separate extraction or processing step. Publication is unknown by default;
user-asserted times need evidence and do not become provider verification.

The separate legacy `import-csv` command is a market-price importer with
`event_time`/`close` requirements. Use `symbol` to distinguish assets when the
chosen model needs it. Date-only observations are allowed where the contract
permits them; full publication clocks require a timezone. Inspect quality after
import. Use raw prices when explicit cash/share splits and dividends are also
applied; adjusted prices plus those events double count them.

From the terminal:

```powershell
python -m quantlab catalog
python -m quantlab datasets
python -m quantlab dataset DATASET_ID
python -m quantlab inspect-data DATASET_ID
python -m quantlab import-csv "C:/Research/observations.csv" --name "Reviewed input"
```

## Charts, maps and imagery

Open **Data explorer**, choose a **Saved snapshot**, then select its **Record
collection**. Normalized records are available immediately. **Inspect retained
raw data / assets** exposes supported arrays from the saved provider response
and retained PNG/JPEG/TIFF bytes; it does not fetch a provider or follow an
arbitrary image URL. JSON stored as text is decoded at most twice, with a
24 MiB bound per layer. The original raw value and its hash remain unchanged.

Choose a **Visualization**, map its fields, then **Render**. Fields show their
detected types; discovery examines the first 1,000 rows and at most 240 fields.
Use numeric quantities for numeric mappings, explicit time for chronological
axes, and a series/group field when observations belong to different assets or
tracks. Decimal/scientific numeric text is accepted; blanks, booleans and
nonfinite values do not become zero. Unsupported choices state the fields they
need. The 32 views are grouped below.

| Family | Views | Required mapping or source |
| --- | --- | --- |
| Time and prices · 5 | Line, area, bar, candlestick + volume, OHLC | X/time plus value; candles/OHLC need open, high, low and close; volume is optional |
| Statistics · 7 | Scatter, bubble, histogram, 2D histogram, box, violin, correlation matrix | Numeric values; pairs for relationships, nonnegative bubble area, optional groups |
| Grids and 3D · 5 | Heatmap, contour, 3D surface, 3D scatter, 3D triangulated mesh | X/Y/Z or grid cell values; mesh connectivity is inferred, not observed |
| Composition and flows · 8 | Pie, donut, treemap, sunburst, waterfall, polar, ternary, Sankey | Labels and values, optional hierarchy, source/target nodes or three nonnegative components |
| Geography · 4 | Map · 2D, globe · 3D, geographic tracks, country choropleth | Longitude/latitude or supported GeoJSON; tracks can add group/order fields, countries need ISO-3/ADM0 codes |
| Images · 2 | Image asset, GeoTIFF raster / pixels | Retained image bytes; a supported CRS and affine transform are needed for geographic overlay |
| Inspection · 1 | Table | Any supported saved record collection |

Read **Quality, sampling and source** after rendering. Counts distinguish total,
examined, plotted, excluded and not sampled rows. The default examines 5,000 rows;
the maximum is 20,000, sampled evenly with both endpoints retained. Distributions
and aggregates describe those examined rows. Invalid values, timestamps,
coordinates and OHLC ranges are counted rather than silently repaired. Lines
retain missing-value gaps; logarithmic axes exclude nonpositive values. Duplicate
grid cells and countries need an explicit sum, mean or count rule. **Rows** shows
50 rows per page and up to 24 fields. Hover inspection retains source-row identity
and discovered source, clock and unit fields; unknown publication stays unknown.

For maps, longitude/latitude must be valid degrees or geometry must be supported
GeoJSON. Choose **Projection** for the actual 2D map or 3D globe. Track segments
connect sampled observations, not an inferred route between unobserved points.
The local basemap is coarse contemporary Natural Earth geography, not historical
boundaries. A country name alone is not a supported country-code join.

For a retained TIFF or COG, choose a zero-based **Band** or **TIFF RGB photometric
conversion**. COG bytes are a retained TIFF asset, not a live remote tile feed.
Scalar inspection reports raw sampled values, range and nodata; RGB is a display
conversion, not physical calibration. Display is limited to 1,024 pixels per
side, using nearest-neighbor TIFF sampling. Decoder bounds include 16,384 pixels
per source side, 64 million source pixels, 16 bands and 128 MiB estimated samples;
a particular codec can still reject. **Place georeferenced pixels on map** needs
a valid transform and a supported EPSG:4326, EPSG:3857 or WGS84 UTM CRS. Unsupported
or inconsistent georeferencing remains available in native pixel view. A scene
footprint or preview image does not prove pixel-to-ground placement, a vehicle
count or historical publication time.

**Save plot** retains an immutable definition bound to dataset/raw/record hashes,
collection, mappings, options and renderer versions. **Reopen a plot** verifies
that source identity. Saving a changed view creates another definition. **Spec
JSON** downloads the definition; **Import plot JSON** reopens a specification up
to 64 KiB when its referenced dataset exists in the same workspace. Specs contain
no copied observations or credentials. Add the saved plot to **Research projects**
to retain it with the hypothesis and other evidence.

**PNG** includes source/quality details; map PNGs contain the rendered canvas,
not interactive controls or popups. **SVG** is available for chart views, and
WebGL traces may be embedded raster images. Maps and TIFF pixels export as PNG.
**CSV** contains plotted source rows and discovered fields, so an active sample
does not export the full underlying dataset. **CSV spreadsheet safety** prefixes
formula-like text by default; disable it only when exact text is needed. Editing
fields/options marks the view changed and disables saving/exporting until the
next **Render**. Rendering remains bounded: meshes use at most 5,000 points,
grids 250,000 cells and maps 300,000 retained vertices.

See the [full explorer guide](../DATA_EXPLORER.md) for geometry, raster and export
details, and the [research workspace guide](../RESEARCH_WORKSPACE.md) for linking
saved views to a project.

## Research projects: preparation, code and saved-data tests

Use the graph's **Project** tab to create/link a hypothesis record, then
**Open project / compare / report** for the detailed **Projects** view.
Create a project with its question, notes and selected
evidence. **Create project** saves the first immutable revision; **Save revision**
appends changes. Linked datasets, scripts, plots, workflows and model runs keep
their exact identities. Opening an older revision is read only. Adding an item
to the draft does not persist the link until the project revision is saved.

Use **Prepare a saved dataset** to queue field selection, renaming, filters,
grouped aggregates, returns, lagged rolling features or a publication-aware
as-of join. Inspect the ordered operations before **Prepare and save dataset**.
The result is a new dataset; its parents remain intact. **Verify reproduction**
checks its frozen operations and parent hashes without fetching a provider.
The full operation contract is in [research data](../RESEARCH_DATA.md).

### Optional custom code with selected inputs

For code, select frozen datasets and retained image assets, choose Python, SQL
or C++, and inspect the actual source before saving or running it. Saving code
does not require Docker. Executing it requires the optional research runtime:
an explicitly built, pinned Linux container with no network access and no host
execution fallback. **Build research runtime** builds that environment using
an existing Docker installation; it does not install Docker or change operating
system settings. The job sees only selected raw/normalized data, selected asset
bytes and parameters. Standard statistical, SQL, image and GIS packages are in
the image; pretrained NLP corpora/models are separate inputs.

Inspect run status, logs and artifact hashes. Download code or outputs to use
them elsewhere, or publish a JSON/CSV table or image as a new dataset. Keep the
default unknown publication policy unless you have reviewed the output clocks;
**user asserted** timestamps remain unverified author assertions. CSV columns
stay text unless their types are explicitly selected; empty typed numeric or
boolean values become null, not zero. JSON preserves numeric and boolean types.

**Test a signal** binds one saved table to the existing C++ methods `factor`,
`factor_model`, `nested_research`, `purged_cv` or `execution_backtest`. Select
the feature, target, decision, publication and label-maturity fields explicitly.
The factor fits require an explicit scoring cutoff; nested research retains
training/holdout evidence. Execution needs a complete symbol/time panel, real
volume and explicit target publication. Unknown publication cannot activate a
historical signal. **Add run to project**, save the revision, and compare the
retained variants without silently refitting them.

Run a complete **SIMULATED** example without provider keys:

```powershell
python examples/research/complete_workflow.py --home "build/research-tutorial-state" --output "build/research-tutorial.json"
```

It prepares data, runs and compares C++ models, saves code drafts, reopens the
project and checks replay. Optional `--with-runtime` executes all three languages
and publishes a checked feature table after the runtime has been explicitly
built in that same home. [Tutorial instructions](../../examples/research/README.md).

## Run, inspect and reproduce a model

In **Workflow**, add the method and edit its structured inspector; use
**Tools → Model library** for its full standalone contract. Every sample is a
hypothetical numerical example. Read the parameter list and assumptions before
replacing values. Unknown fields reject. Monetary units, decimal versus percent
rates, per-period returns, covariance horizon and year fractions must agree.

Run once, then inspect the result and warnings. `converged`, `accepted`, pricing
error, fit error, holdout performance, feasibility and reconciliation measure
different things. A failed acceptance gate should stop downstream use; increasing
a tolerance solely to obtain green output changes the research question.

Open the retained run to inspect its resolved parameters, hypothesis, source
binding, contract and executable identity. **Reproduce** reruns the archived
calculation. A matching result verifies computational replay; it does not verify
the original market data, future returns or economic hypothesis. Pipelines bind
saved steps and stop on failed numerical acceptance.

```powershell
python -m quantlab methods
python -m quantlab run pricing --file "examples/tutorials/pricing-parameters.json" --hypothesis "SYNTHETIC numerical exercise"
python -m quantlab experiment RUN_ID
python -m quantlab reproduce RUN_ID
```

Use the actual `pricing-parameters.json` supplied with the tutorials. For any
other model, copy its exact sample from the reference or `method_samples.json`.

## Paper accounts, history and rebalances

Create a clearly named synthetic or research book with its single base currency
and initial cash. Book manual quotes only when labeled as manual; otherwise bind
eligible saved source observations and instrument identities. Buys and sells
update cash, average cost, realized/unrealized P&L and explicit expenses. Deposits
and withdrawals are external flows; unitized returns distinguish them from
investment P&L. Splits, total-cash dividends, fees and interest are explicit events.

Account changes require the expected revision and a unique logical request ID.
Retry an unchanged request with its original ID rather than posting it twice.
For rebalancing, create a preview, review reference prices, costs, quantities,
residual cash and deviations, then commit that exact preview if the account and
sources remain valid. A new account change invalidates a stale preview.

The three history tabs page all retained **valuations**, **events** and
**receipts**, newest first. Older/previous controls retain the same snapshot;
**Latest** starts a new snapshot. New commits do not move an existing page.
Replay a receipt or the whole account when investigating a discrepancy. The
older account-detail arrays stay bounded for compatibility; the history endpoint
is how you retrieve every retained row. See [history](../PAPER_HISTORY.md).

```powershell
python -m quantlab paper-history ACCOUNT_ID --section valuations --limit 25
python -m quantlab paper-history ACCOUNT_ID --section events --limit 25 --cursor OPAQUE_CURSOR
python -m quantlab paper-replay ACCOUNT_ID
python -m quantlab paper-replay RECEIPT_ID --receipt
```

These books support long-only cash/share positions. An options, futures or bond
pricing exercise does not turn into a derivative paper ledger or broker order.

## Planning, currencies and monitoring

Planning accepts declared interval means, covariance, cash flows, reserves,
holding/turnover bounds and costs. Review solver/KKT and conservation gates.
Only the first accepted step can become a separately reviewed paper preview;
future decisions remain projections. Replan after new information or a changed
account. Supplied expected returns are assumptions, not automatic forecasts.

Currency consolidation converts frozen accounts to a reporting currency from an
explicit common-date FX selection. Use fixed-holding attribution only when
quantities and cash did not change. Use the ledger bridge when trades, funding,
income or other events occurred. Read FX carry lag and availability warnings.
Neither view converts brokerage balances or supplies executable FX prices.

Monitoring evaluates local paper and input diagnostics. Configure thresholds,
review frozen evaluations and acknowledge/resolve alerts. Automatic marks use
eligible saved snapshots; source fetching is separate. Acknowledgment records
review, not remediation. The local worker must be running for schedules.
Queued jobs have durable states; inspect a failed job before retrying or canceling
queued work. Bounded Docker scripts are separate from trusted local SDK scripts.

For recurring research, open **Projects → Recurring runs**, choose **New
schedule**, select a retained code run, model or workflow, and inspect **Review
configuration**. Schedules are paused unless **Enable recurring execution after
saving** is deliberately checked. Use **Run once now**, inspect its saved job
and outputs, then **Enable** or **Pause**. Bind an exact project revision where
appropriate. Fresh downloads require explicit Fetch steps in the saved workflow;
missed slots are skipped and queued/running occurrences do not overlap. Local
execution requires QuantLab2's worker to remain open; this is not a hosted service.

## Evidence, exports, maintenance and recovery

### Reproducibility and evidence failures

Opening an exact project, plot, prepared dataset or linked artifact verifies its
retained identity. Missing or changed evidence rejects the read; the application
does not silently substitute a newer snapshot, repair a hash or refetch a source.
In **Research projects**, an unverifiable project remains listed as **Integrity
check failed** while healthy projects remain available. Its name is shown only
when its revision chain verifies; otherwise it is **Unreadable project**. Opening
that entry reports the failure and keeps the healthy project already in the
editor. Preserve the state and restore the exact missing evidence from a verified
backup, or create a new reviewed research record; a failed record is not a
verified result.

Matching replay verifies a computation against retained data, parameters and
engine/runtime identities. It does not verify source accuracy, an authored
feature's causal validity or future performance. A changed preparation or code
runtime may require its original implementation/image; it must not masquerade
as an exact historical replay. [Research workspace](../RESEARCH_WORKSPACE.md).

### Dated observations, exports and recovery

Operations separates **latest observation**, **last explicit provider check** and
**latest successful ingestion**. `data_ingested` means a dated stored download;
it is not a fresh passing provider query. A later failure remains visible, and a
historical credential failure is retained even when later ingestion supersedes it.

Strategy export supports only the explicitly implemented portable specification.
It does not translate every model or hypothesis automatically. Review the export
manifest, units, signal timing and cost assumptions. Pine executes in TradingView;
broker-oriented examples remain GET-only signal/data workflows unless a separate
approved execution integration exists. See the export view and [reference](REFERENCE_MANUAL.md).

Downloading your retained Python/SQL/C++ source or an output artifact is separate
from strategy translation: it preserves that file's bytes. Arbitrary research
notes and models are not losslessly converted into Pine or broker scripts.

**Projects → Export signals** is a third, separate operation: it packages a
reviewed saved target/signal table with source, decision and availability
evidence for bounded replay. It does not translate or retrain the model that
produced that table, invent later signals or refresh a provider. Read the exact
selection and manifest before downloading. This differs from both unchanged
source-file download and the supported SMA-rule translator below.
The frozen Pine output is an indicator/alert replay at exact matching bar
closes, without strategy P&L. Its Python broker companions are offline target
review tools; they do not request broker data or submit orders.

### Export a supported hypothesis rule

1. Save a **Backtest** run. Its receipt must be the supported single-series,
   long/cash SMA method; exporting verifies the retained inputs and native replay.
2. In its result or **Runs**, choose **Export hypothesis**. Alternatively choose
   **Export** in the top bar and enter a retained backtest ID, or select
   **Explicit SMA rule** and enter fast/slow windows, costs, capital and frequency.
   A declared rule is not a validated market hypothesis.
3. Choose **TradingView · Pine v6**, **IBKR · Python signals** or
   **Questrade · Python signals**, then **Generate script**.
4. Read **Scope and differences**, inspect the generated code, and download the
   script and manifest. The manifest records rules, provenance and the exact
   content hash. Credentials and free-form private notes are excluded.
5. For TradingView, use Pine Editor on the intended standard chart and matching
   starting observation, then check the reference curve and simulator differences.
   Pine compilation/runtime is an external validation step.
6. For Python, first run `python SCRIPT.py --self-test` and then `--help`.
   Use the documented synthetic CSV before optional authenticated historical-data
   adapters. Supply runtime environment values separately; the platform vault is
   not copied into a standalone script. Broker outputs are signals/assessment,
   with no orders or token refresh.

```powershell
python -m quantlab export-capabilities
python -m quantlab export-strategy --receipt BACKTEST_ID --target tradingview --output NEW_STRATEGY.pine
python -m quantlab export-strategy --file examples/exports/sma-rule.json --target ibkr --output NEW_IBKR_SCRIPT.py
python -m quantlab export-strategy --file examples/exports/sma-rule.json --target questrade --output NEW_QUESTRADE_SCRIPT.py
```

Existing files are not overwritten. Unsupported methods reject with a specific
reason; options, futures, bonds, walk-forward and multi-asset model results are
not silently converted into this price-only rule. Questrade personal API orders
are unavailable; IBKR's Canadian-equity personal API restriction also applies.
[Exact target setup and validation limits](../../examples/exports/README.md).

Create a backup, restore into a new directory, then open that recovered state:

```text
python -m quantlab --home CURRENT_STATE backup NEW_FILE.zip
python -m quantlab restore NEW_FILE.zip --destination NEW_RESTORED_STATE
python -m quantlab --home NEW_RESTORED_STATE doctor
```

Both commands preserve existing destinations. Restore verifies the archive's
member hashes, database integrity and retained runtime source/recipe bindings.
It includes runtime identity receipts and replay recipes; Docker image binaries
remain separate prerequisites, so the exact retained image IDs must still be
available for offline code replay. Backups contain private data. Credential
restore is bound to the original Windows user/machine protection; reconfigure
keys on a different identity. Reopen and replay the chosen research records in
the recovered state before replacing working state. Never delete the original
state to troubleshoot an installation.

If a model is unavailable, check `doctor` and the pinned solver dependency. If a
feed fails, inspect required fields, sign-ins, entitlements and the dated status;
do not infer an outage from one malformed request. If replay fails, retain all
receipts/blobs and inspect identities before repairing anything. If a scheduled
check did not run, verify the worker and rule state first.
