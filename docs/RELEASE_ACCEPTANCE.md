# Release acceptance against the original plan

This checklist reconciles the
[original architecture plan](../quant_research_platform_plan_with_data_sources.md)
and the fourteen fixed cases in [DELIVERY_CONTRACT.md](DELIVERY_CONTRACT.md)
against retained operator, interface, regression, and installation evidence.

## Current platform context (QuantLab2 v2.11.1)

The sealed journey receipts cited in the table below were recorded during the
v0.12.x candidate acceptance pass and remain retained verbatim as dated evidence.
Since that pass, QuantLab2 has expanded to **v2.11.1** while preserving every
data-integrity, causality, and reproducibility gate:

- **C++20 compute core (`quantlab-core.exe`)** linked against Eigen 3.4,
  Boost.Math 1.87, TA-Lib 0.6.4, OpenCV 4.12 C++, LightGBM 4.7, and ONNX Runtime
  1.32 with OpenMP and DirectCompute GPU shaders (only `cvar_optimize` and
  `convex_calibrate` use pinned HiGHS through the solver adapter).
- **Visual Research canvas** supporting up to 100 nodes, 500 edges, and 4 MiB
  finite JSON with strict color-coded typed ports (`Table`, `Series`, `OHLCV`,
  `Float`, `Int`, `Bool`, `Text`, `Array`, `Image`, `Model`, `Plot`, `Signal`,
  `Object`), Interactive Display nodes, Typed Data/Variable nodes, and in-node
  sliders wired to typed parameter ports.
- **Listeners studio (`quantlab-listener.exe`)** supporting **Metric
  Notification** (value/range thresholds) and **Signal Notification**
  (`Bullish` / `Bearish` / `Hold`) delivered via native C++20 WinRT Windows
  Toast notifications (`QuantLab2.Desktop`, never PowerShell), with optional
  Windows sign-in startup configurable during installation or in Setup/Listeners.
- **Shipped v2.11.1 inventory**: **60 quantitative methods**, **140 catalog
  source entries**, **116 CLI commands**, **8 bundled real-data case studies**
  (5 supported out of sample, 3 not), and **7 PDF manuals**.

Exact versioned distribution checks accompany each release's shipping assets;
earlier candidate receipts never certify later package bytes on their own.
Supporting candidate receipts cover the categorized node library in
[interface redesign validation](evidence/interface-redesign-validation.json)
(search, favorites, quick insertion, keyboard dismissal, and narrow-canvas
visibility), bound regression totals in
[regression validation](evidence/regression-validation.json), and canvas
interaction behavior in
[workflow interaction receipt](evidence/workflow-interaction-validation.json)
(loose-cable node creation, explicit port selection, minimap geometry, and chart
sizing). Current v2.11.x verification totals are recorded in
[VALIDATION.md](VALIDATION.md).

## Scope and evidence rules

- **Local workstation target:** Delivery covers a local, single-user Windows
  research workstation across native desktop (`QuantLab2.exe`), browser
  dashboard, terminal CLI, background Listeners (`quantlab-listener.exe`), and
  Python SDK/API. iOS remains deferred, and multi-user tenancy, SaaS billing,
  and enterprise role administration are outside this target.
- **Primary interface and observation discipline:** The visual **Research** node
  canvas is the primary research interface alongside Projects, Code, Listeners,
  Setup, and specialized workbenches. Acceptance separates live GUI/desktop
  observations from API, CLI, and SDK checks; older dashboard observations never
  stand in for replacement views.
- **Honest source status:** Free sources are used by default alongside permitted
  user-supplied keys, custom feeds, and licensed files. Fixture tests never
  prove live access for a keyed or gated provider, and file import adapters are
  never misrepresented as live feeds.
- **Preserved coverage boundaries:** Accepted reduced historical security-master
  coverage and documented SARON / free non-USD OIS limits stay explicit, unknown
  publication times stay unknown, and external data gaps do not justify
  unrelated model additions.
- **Read-only brokers and user-scoped installation:** Broker connectors and
  exported companions are strictly read-only with zero live order routing.
  Installation and runtime stay per-user without administrator rights, Windows
  service installation, or certificate-store modifications; Windows sign-in
  startup for `quantlab-listener.exe` is strictly opt-in (configurable during
  installation or in Setup/Listeners), and native WinRT notifications use
  per-user `HKCU` `QuantLab2.Desktop` AppUserModelID registration.
- **Quantitative baseline:** Registered C++20 methods form the numerical
  baseline, governed by mathematical correctness, causal inputs, diagnostics,
  and replayability rather than an unbounded model count. Passing software tests
  does not prove future live profitability or institutional sign-off.
- **Export boundaries:** Exact source/artifact export, frozen-signal replay, and
  cross-platform strategy translation are distinct operations. Pine Script v6
  and broker companion generation cover a declared bounded subset (single-series
  SMA) rather than claiming lossless translation of arbitrary prose hypotheses
  or every numerical model.

The [operator receipt](evidence/operator-validation.json) documents twelve
integrated phases across the API, CLI, SDK, and isolated scientific runtime,
while the [interface receipt](evidence/interface-validation.json) records live
browser/desktop checks and inspected retained records. Both distinguish
synthetic arithmetic fixtures from real retained imagery and live public feeds,
and neither claims a profitable strategy, universal live-provider uptime, or
final distribution sign-off. Any remaining release check stays inside its owning
package rather than spawning new feature work.

## Fixed product journeys

| Case | User journey and implementation | Verification and remaining acceptance |
|---|---|---|
| **P1-A** | Persist hypotheses, notes, selected datasets, code, node workflows, plots, and model variants as immutable project revisions; `research_projects` verifies prepared parents and published script outputs. | **Journey passed.** Live browser verification created and reopened project `facbd610f7334314912db382790b0b50` (revision 1) with its retained workflow and explicit prior-output identity, while operator checks saved/reopened variant revisions and verified their dependency graph, backed by persistence, tamper, and revision tests. |
| **P1-B** | Open, run, and inspect the same project across desktop/browser UI, `project`/`projects` CLI commands, and both Python SDK clients while keeping exact identities intact. | **Operator check passed.** `operator-validation.json` verifies shared project IDs across authenticated API, CLI, and SDK plus source-free workflow and native replay; live browser reopening is recorded in the interface receipt. |
| **P2-A** | Reconcile original plan source sections A–I into executable API/feed connectors, authorized imports, access-blocked entries, free-unavailable entries, or candidates/aliases. | **Reconciliation passed with named limits.** [DATA_SOURCE_COVERAGE.md](DATA_SOURCE_COVERAGE.md) fixes 73 plan rows, 150 named requirements, 140 working catalog source IDs, and 10 unimplemented named requirements. The [source implementation audit](evidence/source-implementation-audit.json) checks routes and source hashes without claiming universal live access, and subsequent shipping, BarentsWatch, and California/New York receipts retain actual outcomes and failures without inflating provider counts. |
| **P2-B** | Collect selected free/BYO keys via masked setup; retain raw snapshots, normalized records, clocks, and failures; import original table, image, and document bytes; schedule explicit fetch runs. | **Interface and operator checks passed.** Native file-picker import verified two simulated CSV rows with integer volume and unknown publication timestamps against exact byte/record hashes; traffic setup preserved an isolated saved key when left blank without contacting any provider; browser controls created and dispatched an explicit recurrence, supplemented by schema, clock, and credential-privacy tests. |
| **P3-A** | Author filters, returns, lagged rolling features, aggregates, and publication-aware joins (or DuckDB SQL), publish typed outputs, and bind explicit fields and clocks into native methods. | **Composition and controls passed.** Live browser SQL executed against the imported two-row file, previewed and downloaded `2, 2100.0`, published typed output preserving unknown publication time, and replayed identically. A separate seven-node canvas graph ran causal joins into native factor fitting, and operator checks validated the full SQL/publication/native chain without misrepresenting a single-row SQL aggregate as a valid factor fit. |
| **P3-B** | Extract reviewed document text/numbers and imagery/GIS features preserving parent bytes, spans, units, clocks, and explicit entity mappings, then combine them inside workflows. | **Supported composition and component checks passed.** A seven-node simulated graph combined news, earnings, and NDVI-like features with a native model. Independently, retained Sentinel-2 B04/B08/SCL imagery produced a 512² NDVI summary, alongside real document/PDF extraction replay and reviewed simulated news spans. Unknown imagery publication stays excluded from historical as-of fitting rather than fabricating a real combined predictive fit; image-only PDFs have no OCR, and extraction never certifies accounting interpretation. |
| **P4-A** | Save and execute Python, DuckDB SQL, and C++20 inside a pinned isolated scientific/image/GIS/text runtime against explicit records, raw snapshots, or file inputs. | **Runtime, operator, and browser controls passed.** Real container runs and replays completed across all three languages with receipts binding image `eb35e67c…5a7c`, recipes, source, and inputs. Live browser SQL execution, preview, typed publication, artifact download, and exact reproduction passed; offline library availability remains distinct from external NLP models or datasets. |
| **P4-B** | Enforce CPU, memory, output, and time limits; retain image, recipe, code, and input hashes plus failure states; keep provider transport and credentials outside offline containers. | **Candidate operations checks passed.** Live container probes verified UID 65534, denied outbound network access, read-only inputs and root filesystem, absence of API-secret environment variables, and container cleanup, supplemented by timeout, output-bound, and redacted-failure tests. These establish concrete local workstation controls, not multi-tenant security certification. |
| **P5-A** | Apply registered native quantitative methods across factor research, pricing, portfolio construction, risk, execution research, and strategy simulation with explicit data bindings where supported. | **Representative receipts frozen and passed.** Operator validation verified nested native variants, factor analysis, comparison, and C++ engine replay; canvas node fitting and model/reference/portfolio/risk/backtest suites cover the declared numerical contracts. The baseline candidate inventory stood at 58 methods and has since expanded to **60 methods** (plus 8 bundled real-data studies, 5 supported out of sample and 3 not) in v2.11.1. |
| **P5-B** | Preserve causal decision, feature, and label clocks, trading costs, holdouts, warnings/rejections, and exact inputs, replaying against archived engine/runtime contracts. | **Replay and visible rejection passed.** Live browser reproduction verified matching output from saved inputs, while the native desktop UI surfaced a deliberate unknown-clock failure and retained the error instead of a spurious fit. Cold restore/replay and causal analytical test suites cover the wider contract boundaries. |
| **P6-A** | Compare experiment variants, inspect declared visualizations, and export source manifests, artifacts, plots, frozen signal replays, and offline HTML reports from saved revisions. | **Representative export and report checks passed with explicit limits.** Operator validation verified variant comparison, source/artifact bytes, three signal export targets, offline broker companions, and canonical report/manifest hashes. Live GUI checks rendered scatter, globe, and table views, downloaded and hash-checked a SQL artifact, and confirmed saved-report/manifest download actions (browser-written report bytes were not separately inspected on disk, as exact HTML/manifest generation was verified by the operator exercise). Automated tests cover the remaining declared views and exporters without claiming manual inspection of all 32 presets. |
| **P6-B** | Manage paused recurring runs (dispatch, enable, pause) with durable job tracking, exercise paper accounting and local monitoring, and verify backup/restore; in v2.11.1, also support scheduled Metric and Signal Listeners via `quantlab-listener.exe`. | **Operator and recurrence checks passed.** Live browser schedule `1cdd54d3d43e42d09cd2a2aa76881e52` completed a manual dispatch and returned cleanly to paused at revision 3; operator checks covered scheduled jobs, paper preview/commit/history, monitor receipts, backup, and cold all-language restore replay, plus an independent `restore` CLI test and lease/restart timing tests. In v2.11.1, scheduled Metric and Signal Listeners run via `quantlab-listener.exe` with native WinRT Windows Toasts (with optional user-level Windows sign-in startup rather than installing a Windows service). |
| **P7-A** | Protect localhost routes with authentication and origin/CSRF checks, encrypt masked credentials via DPAPI, isolate script execution, and keep broker MFA manual. | **Security, operator, and regression checks passed.** Live 401/403 HTTP enforcement and Docker isolation are recorded independently of UI walkthroughs. The sealed candidate regression run passed 1,896 tests with 11 skips and zero failures ([sealed result](evidence/regression-validation.json)), and current v2.11.x checks are summarized in [VALIDATION.md](VALIDATION.md). Immutable snapshot hard links use standard Windows user filesystem permissions without touching Windows services or certificate stores; enterprise RBAC, application MFA, and tenant isolation are outside scope. |
| **P7-B** | Install and upgrade cleanly while preserving state, reopen prior research, verify prerequisites, recover backups, and ship accurate illustrated manuals and tutorials. | **Candidate installation, manuals, and recovery passed.** [Installation evidence](evidence/installation-validation.json) records a clean default-solver install, 0.12.3 upgrade, same-version reinstall, and cold reopen preserving prior state. The dated candidate PDF audit ([five PDFs dated 2026-12-08](evidence/manual-pdf-validation.json)) passed structural checks across all 354 pages, visual review of 56 rendered pages (16 contact sheets and 18 enlarged pages) and all 14 refreshed screenshots plus the legacy empty-workspace capture, and full-text privacy screening against 32 eligible private values (zero matches; not every page visually inspected), covering the candidate inventory of 58 methods, 140 sources, 110 commands, and 433 steps in 14 chapters (210–280 minutes). By v2.11.1 this expanded to **7 PDF manuals**, **60 methods**, **140 sources**, **116 CLI commands**, **446 tour steps**, and **8 bundled studies** (see [VALIDATION.md](VALIDATION.md)). Final shipping ZIP, installer, NuGet bytes, and registry publication each require release-bound checksums and verification files. |

## End-to-end acceptance exercise

Run the explicitly **SIMULATED** fixture in
[examples/research/complete_workflow.py](../examples/research/complete_workflow.py)
for a deterministic arithmetic and workflow check, then repeat the ingestion
stage with a real permitted file or retained public image:

1. Create a project capturing a hypothesis, explicit assumptions, and selected
   input identities.
2. Import original bytes or select a frozen provider snapshot, inspecting raw
   values, clocks, units, and quality diagnostics without inferring historical
   publication times from retrieval timestamps.
3. Build lagged features and mature future labels (or execute isolated Python,
   DuckDB SQL, or C++20 code), inspect generated artifacts, and explicitly
   publish a typed feature dataset.
4. Run a compatible native analysis with explicit field and clock bindings, save
   a second declared variant, verify warning and rejection handling, and compare
   variants side by side.
5. Save plots, export source manifests, artifacts, and an offline HTML research
   report, then reopen that exact revision and verify computational replay.
6. Save the workflow as a paused recurring run, trigger one occurrence, verify
   durable job recording, pause it again, and confirm no duplicate or
   overlapping execution.

The parking-lot counting example from the original specification follows this
same pipeline when paired with sufficiently high-resolution permitted imagery
and user-supplied counting code. Free Sentinel and Landsat imagery validate
raster/GIS plumbing but never establish vehicle-level counts, historical store
ownership mappings, or a validated sales predictor.

## Final release gates and stop rule

Every shipping distribution requires privacy screening against frozen inputs
plus checksum and payload verification bound to the exact shipping ZIP, Windows
installer, NuGet package, and uploaded release/package artifacts—earlier
candidate archives never certify a modified final build.

Each contract case must be recorded honestly as passed, externally blocked, or
explicitly excluded together with its exact evidence and limits. Provider
outages and access restrictions remain documented source statuses rather than
triggers to bolt on unrelated feeds, numerical models, or enterprise
requirements. Feature work for a release concludes once the fixed journeys pass
or the user explicitly accepts any named remaining limitation.
