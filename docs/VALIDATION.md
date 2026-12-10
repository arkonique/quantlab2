# QuantLab2 validation record

Platform: Windows x64, Python 3.12+ (validated through Python 3.15 in
development), MSVC C++20 (14.51), and Microsoft WebView2 Runtime. Evidence
receipts retain UTC observation timestamps.

## Current validation summary (QuantLab2 v2.11.x)

QuantLab2 v2.11.x builds and validates three native C++20 Windows binaries
alongside the Python workstation layer, visual Research canvas, background
Listeners engine, bundled real-data case studies, and illustrated PDF manuals:

- **Verified C++20 binaries**:
  - `quantlab-core.exe`: Native C++20 compute engine linked against **Eigen
    3.4**, **Boost.Math 1.87**, **TA-Lib 0.6.4**, **OpenCV 4.12 C++**,
    **LightGBM 4.7**, and **ONNX Runtime 1.32**, with OpenMP threading and
    DirectCompute GPU shaders. Only `cvar_optimize` and `convex_calibrate` use
    pinned HiGHS through the solver adapter.
  - `QuantLab2.exe`: Native WebView2 desktop host verified offline with **42
    passing native desktop self-test checks** covering startup, runtime policy,
    navigation, and window-host controls.
  - `quantlab-listener.exe`: Native C++20 background Listener daemon executing
    scheduled **Metric Notification** (value/range threshold) and **Signal
    Notification** (`Bullish` / `Bearish` / `Hold`) graphs and dispatching
    Windows Toast alerts via native C++20 WinRT APIs (`QuantLab2.Desktop`, never
    PowerShell), with optional Windows sign-in startup configurable during
    installation or in Setup/Listeners.
- **Verified workspace & registry inventory**: **60 quantitative methods**,
  **140 catalog source entries**, **116 CLI commands**, **446 guided tour
  steps**, **7 PDF manuals**, and **8 bundled real-data case studies** (5
  supported out of sample, 3 not). The visual **Research** canvas enforces up to
  100 nodes, 500 edges, and 4 MiB finite JSON with strict color-coded typed
  ports (`Table`, `Series`, `OHLCV`, `Float`, `Int`, `Bool`, `Text`, `Array`,
  `Image`, `Model`, `Plot`, `Signal`, `Object`), Interactive Display nodes,
  Typed Data/Variable nodes, and in-node sliders wired to typed parameter ports.
- **Focused v2.11.x automated regression suite**: **137 automated regression
  tests** covering the 8 bundled case studies, the C++20 numerical and ML/CV
  workbench, Metric and Signal Listeners (including state-change deduplication
  and WinRT dispatch paths), the Windows installer and startup registration,
  guided learning and tour steps, custom Python/C++ nodes, research graphs, and
  plot presets.

These checks establish functional correctness, causal timing rules, typed graph
validation, deterministic replay, and local workstation controls on the shipping
v2.11.x code. They do not guarantee future live trading profitability, universal
live-provider uptime, or independent institutional security or model sign-off.
Current operating boundaries remain documented in
[manuals/LIMITATIONS.md](manuals/LIMITATIONS.md) and
[KNOWN_ISSUES.md](KNOWN_ISSUES.md).

---

## Retained historical validation records (v0.12.2–v0.1)

The sections below preserve the original dated validation records from the
v0.1–v0.12.2 engineering releases together with their archived executable
SHA256 digests, independent reference totals, and evidence links. Method,
source, command, and tour counts within each subsection reflect the exact
release being documented rather than current v2.11.1 totals.

### Packaged release 0.12.2

Release 0.12.2 packaged the post-0.12.1 source cleanup with only version
metadata and release documentation updated after its 1,030-test run, setting
Windows executable file and product versions to 0.12.2 while leaving the C++
numerical engine unchanged. Attached release validation records verify exact
manifest and source hashes, fresh extraction, installer payload extraction, an
isolated per-user install, the pinned solver, archived replay, guided learning,
exports, and 35 native desktop self-checks, with download digests published in
`SHA256SUMS`. See [0.12.2 release notes](releases/0.12.2.md).

### Source cleanup after 0.12.1

This maintenance pass removed redundant copies and unused imports, shared the
CLI's exclusive UTF-8 file writer, consolidated repeated export, session, and
tour state handling, and dropped an unused include and method from the Windows
desktop host while retaining model assumptions, security checks, and
third-party notices.

The full suite passed again with **1,030 tests and zero failures, errors, or
skips**, including live Docker integration checks. All four dashboard scripts
passed syntax verification, the export DOM harness passed its 14 checks and
seven script/manifest download pairs, focused session and tour tests passed, and
the desktop host rebuilt offline and passed all 35 native self-checks while the
numerical C++ core stayed unchanged. The published regression log sanitized
local user-profile paths to `<user-profile>` while preserving existing release
archives untouched.

### Retained appearance update 0.12.1

A CSS-only stylesheet refresh was verified across desktop, tablet, and mobile
viewports in both light and dark modes ([appearance evidence](evidence/ui-style-0.12.1.json)).
Application logic, numerical binaries, and the 0.12.0 regression-tested code
were unchanged apart from the version string, so the 1,030-test result from
0.12.0 remained the applicable code evidence alongside 0.12.1's fresh-extraction
checks, manifest comparison against 0.12.0, and installer-payload verification.

### Retained research-workflow release 0.12.0

**1,030 regression tests passed with zero failures, errors, or skips**, spanning
guided learning, manuals, strategy export, and the existing platform suites
([regression record](evidence/regression.txt)).

In a live browser pass, the opt-in learning tour stepped through all **263
steps** across 11 chapters—checking every one of the **58 model selections**,
**98 source selections**, and 63 command steps—alongside pause/resume,
completion state, and the duration warning (estimated at **120–160 minutes** of
reading and navigation, before external sign-ins or full research runs). Tour
navigation triggered no implicit provider downloads, calculations, or account
creation.

Four manuals covered workflows, research design, current limitations, and the
method/source/command reference. Six product exercises spanning stocks, options,
forex, futures, government fixed income, and ETFs executed **16 synthetic native
calculations** alongside all **58 registered hypothetical method templates**,
producing **74 matching archived replays**. The FX tutorial kept its 160-row
ADF/OU training window separate from 80 untouched forecast horizons with an
explicitly illustrative teaching threshold, making no provider calls or broker
orders and asserting no market profitability hypothesis
([learning/tutorial evidence](evidence/learning-exports.json),
[manuals](manuals/README.md), [runnable exercises](../examples/tutorials/README.md)).

Strategy export stayed strictly bounded to the supported **single-series,
long/cash, lagged SMA** rule (supplied explicitly or resolved from a verified
`backtest` receipt) across **TradingView Pine v6**, **IBKR Python**, and
**Questrade Python**. Regression tests compared generated Python signal,
position, cost, and equity paths against the native baseline and exercised
offline self-tests and CSV inputs, while broker transports used mocked-response
and security tests. Both broker companions remained strictly read-only with zero
order, login, token-refresh, or credential-export paths; unsupported model
families, walk-forward loops, multi-asset strategies, and prose hypotheses were
rejected rather than loosely translated.

**External validation limits at 0.12.0:** TradingView compilation and runtime
execution were not tested, and standalone live IBKR/Questrade export adapters
were not tested against authenticated live broker responses (distinct from the
earlier IBKR stock-ingestion check); cross-platform broker fills, account
permissions, and economic returns were not established
([export setup and limits](../examples/exports/README.md)).

The export UI's isolated DOM harness passed 14 checks and seven script/manifest
download pairs, including a fix preserving canonical server manifest bytes such
as `1.0` rather than allowing JavaScript serialization to rewrite numeric
literals (re-verified by a full regression pass). Because browser download
automation did not return, OS-level save dialogs were not claimed as visually
verified, though UTF-8 artifact bytes, manifest hashes, and overwrite guards
passed client, DOM, and packaged-command checks
([UI evidence](evidence/learning-ui.json)).

The numerical C++ executable retained SHA256
`cffa1841b0d4081c48d88433344878d1efe4a41060c46115f7ee633f742b90ff`. An isolated
per-user clean installation verified all 407 candidate manifest files, an
app-local pinned solver, synthetic config import, all four manuals, tour
persistence, all three export targets, both standalone Python self-tests,
pricing replay, frozen paper-history pages, and 35 native desktop runtime/policy
checks, while deployed-service checks matched all eight served dashboard assets
and preserved 42 existing connections without adding accounts or tour state
([clean-install evidence](evidence/installer-0.12.0.json),
[deployment evidence](evidence/deployment-0.12.0.json),
[installation setup](SETUP_CONFIG.md)). The unsigned Windows installer required
64-bit Python 3.12+, WebView2 Runtime, and official PyPI for solver wheels,
distributing no credentials, personal config, or user state.

### Retained host patch 0.11.6 record

**992 regression tests passed with zero failures, errors, or skips**, including
local Docker execution, nine backend history tests, and seven client/interface
tests.

Patch 0.11.6 resolved issue E6 by adding snapshot-bound cursor pagination across
all retained paper-account valuations, events, and receipts in the dashboard,
authenticated API, local/remote SDK, and terminal while leaving existing
account-detail schemas and accounting intact. Independent live HTTP checks read
**511 valuations, 1,020 events, and 514 receipts** from genuine native-backed
synthetic cash-flow commits—including tied valuation timestamps—verifying every
balance, event sequence, and receipt ID. After adding a new deposit and preview,
open snapshot pages stayed byte-for-byte stable while **Latest** exposed 512
valuations, 1,022 events, and 516 receipts, with both full-ledger native replays
passing across **43 independent checks** without provider traffic, broker
orders, or production-account writes ([repair evidence](evidence/paper-history.json),
[workflow](PAPER_HISTORY.md)).

Browser verification paged back to the earliest valuation, event, and opening
receipt past the old caps, exercised Newer/Older/Latest, section refresh, and
account-selection reset, survived a deliberate service outage and retry after
restart, and confirmed light/dark layouts with zero console errors or warnings.
Backend and client suites covered malformed and cross-account cursors, timestamp
ties, concurrent commits/previews, omitted-middle tampering, receipt identity,
HTTP auth, CLI/SDK compatibility, and replay.

Both the numerical C++ executable and the Windows C++ desktop host remained
byte-identical to 0.11.5 (retaining the 423,925 independent numerical checks and
35 desktop self-checks). A clean Windows install inside a path containing spaces
verified its pinned solver environment, synthetic API-config import, CLI paging
in all three sections, frozen pages after a commit, native ledger replay, and
matching source hashes ([install proof](evidence/installer-0.11.6.json),
[local deployment](evidence/deployment-0.11.6.json)).

### Retained host patch 0.11.5 record

**976 regression tests passed with zero failures, errors, or skips**, including
local Docker execution and ten config tests validating the conflicting
local-only/config guard. A clean per-user install into a path with spaces built
its own virtual environment, installed pinned solver wheels, imported a
synthetic JSON/environment setup, served authenticated web mode, and reproduced
a native pricing receipt; the separate Windows C++ desktop executable passed 35
runtime, navigation, and launch-policy checks
([installer evidence](evidence/installer.json)).

The native desktop window rendered during UI inspection prior to final Python
isolation and startup-visibility hardening; subsequent Windows UI automation was
halted by physical Escape, so final startup flags and runtime behavior were
verified programmatically while the shared wizard and config-import flow passed
separate browser checks. Browser and HTTP suites verified selected free/paid
providers, required/optional keys, saved-key preservation, explicit local-only
setup, declared browser logins, full schema validation before writes, partial
progress reporting on vault failures, authentication/Origin/CSRF checks, JSON
and `.env` import, light/dark layout, and zero console errors
([browser evidence](evidence/setup-browser.json),
[setup format](SETUP_CONFIG.md)).

Issue E5 was repaired using immutable dated evidence: Alpha Vantage's verified
100-row download superseded its older credential-blocked check as
`data_ingested` while keeping the historical check visible, offline proofs kept
original download timestamps separate from verification timestamps without
claiming live connectivity, newer failed ingestion attempts superseded older
successes chronologically without asserting provider outage, and imports or
simulated datasets received no automatic transport trust
([deployment](evidence/deployment-0.11.5.json),
[source evidence](LIVE_VALIDATION.md)). The numerical C++ binary remained
byte-identical to 0.11.2, preserving its 423,925 independent numerical checks.

### Retained host patch 0.11.4 record

**902 regression tests passed with zero failures, errors, or skips**, including
local Docker execution, 21 backend session tests, and five interface tests
covering configured-source aggregation, missing keys, declared custom-feed
browser logins, manual confirmation scope, credential preservation, HTTP/CSRF
controls, and shared server/CLI IBKR probe pacing (with the shared SQLite
lease/cache excluding raw SSO payloads and identity fields).

Live read-only IBKR ingestion passed **61 checks and 303 source-field
comparisons**: authenticated SSO, four distinct IBM contract listings, explicit
NYSE selection, an initial incomplete snapshot retained alongside a usable
**delayed** quote, and 19 daily OHLC bars, with verified source hashes, TLS
identity, GET-only requests, and the paid regulatory-snapshot flag disabled—without
claiming real-time entitlement, universal instrument coverage, or a finalized
current-day bar ([actual IBKR proof](evidence/ibkr-validation.json)).

Startup inventory checks covered 42 configured connections with IBKR SSO
authenticated and no pending sign-ins, while isolated browser checks verified
three simultaneous startup requirements, custom-feed self-report wording,
re-prompting on changed login settings, saved-key preservation, light/dark
layout, and clean rendering with no console warnings or horizontal overflow
([session-start proof](evidence/session-startup.json),
[deployment](evidence/deployment-0.11.4.json),
[user workflow](SESSION_START.md)). The C++ numerical binary remained 0.11.2
(`cffa1841b0d4081c48d88433344878d1efe4a41060c46115f7ee633f742b90ff`), retaining
its 423,925 independent numerical checks.

### Retained host patch 0.11.3 record

**876 regression tests passed with zero failures, errors, or skips**, including
local Docker execution. The repaired Bluesky connector passed live 50-post
ingestion and 61 source controls, and the production dashboard fetched and
persisted a snapshot without requiring a key. The canonical RBNZ URL was
corrected while direct RBA and RBNZ workbook downloads still returned HTTP 403
from this environment; fresh DBnomics AONIA (25 observations ending 2026-12-04)
and BIS NZIONA/OCR (20 observations ending 2026-11-27) checks passed with their
source roles and BIS lag preserved
([endpoint evidence](evidence/feed-repair.json),
[deployment proof](evidence/deployment-0.11.3.json),
[exact access limits](FEED_REPAIR.md)).

The bounded market-fit audit found no implementation defect behind retained
surface rejections: 24,106 normalization comparisons and 40 convex
interpolation/metric controls passed, independent SSVI optimizers reproduced
native objectives, and the unchanged engine reproduced Heston exactly while
keeping fit thresholds, source filters, and approved pricing scopes intact
([model-fit audit](MARKET_FIT_AUDIT.md)). The C++ binary remained byte-identical
to 0.11.2 (`cffa1841b0d4081c48d88433344878d1efe4a41060c46115f7ee633f742b90ff`,
423,925 passing independent checks), with 58 registered methods and 98 source
entries.

### Retained patch 0.11.2 record

**876 regression tests passed with zero failures, errors, or skips** with local
Docker enabled, and all nine independent reference suites passed **423,925
checks** on the release binary (58 methods, 98 source entries).

The public no-key CAD CORRA source passed **20 live checks**, covering all 32
discount factors (source date 2026-12-04, ACT/365F grid spanning 0.25–30 years),
independent rolled interpolation, dated C++ swap valuation, exact parent/child
archived replay, currency-misuse rejection, and preservation of existing paper
accounts, while clearly distinguishing vendor-modelled nodes from executable
market quotes and noting original-publication and collateral limits
([actual CAD evidence](evidence/personal-cad-curve.json)).

Saved published-curve validation passed **262 comparisons and controls** with 19
exact replays, adding CAD alongside the previously verified non-USD currencies.
Full free AUD/NZD OIS curves remained absent: bounded inspection verified ASX's
18 monthly cash-futures yields and NZD bank-bill swap data without substituting
either for an OIS discount curve, and current SARON remained a user-accepted
limitation ([source check](evidence/aud-nzd-free-coverage.json),
[published-curve proof](CURVE_VALIDATION.md)).

Browser QA against the authenticated dashboard on port 8765 verified loading all
32 CAD nodes, curve replay, dated trade valuation and replay, disabled
unsupported quote-refit risk, clean layout without horizontal overflow or
console errors, and private credential handling
([deployment evidence](evidence/deployment-0.11.2.json)). Release executable
SHA256: `cffa1841b0d4081c48d88433344878d1efe4a41060c46115f7ee633f742b90ff`.

### Retained patch 0.11.1 record

**859 regression tests passed with zero failures, errors, or skips**, including
Docker isolation and 12 focused parser/workflow tests for the
administrator-published SARON historical corrections
([regression output](evidence/regression.txt)).

The free SIX PDF supplied all 14 reviewed historical corrections, passing **36
live assertions** covering exact document identity, independent percentage
conversion, fixing selection, a source-bound native coupon, and archived replay
without altering raw SNB snapshots; availability remained actual receipt time
rather than a backdated 2019 vintage
([correction evidence](evidence/saron-corrections.json)). Remaining exact SARON
tail coverage and free CAD/AUD/NZD OIS gaps stayed explicitly open at 0.11.1
(the exact SNB feed still ended 2026-11-13, SIX delayed history links were
inaccessible, and the public CAD numeric candidate still had unresolved terms
before 0.11.2; see [bounded findings](RATES_DATA_REPAIR.md)).

All nine independent reference suites passed **423,925 checks**, alongside
retained saved-data workflows: 70 paper checks (six paper and three monitoring
replays), 1,102 FX checks (16 replays), 43 planning checks (five replays), and
641 ledger FX checks (eight replays). The registry held 58 methods and 97 scoped
source entries. Patch executable SHA256:
`1aaa4a803904ce1142b369c3fc657df00096530f68b93a50396a00cf783626ba`
([deployment evidence](evidence/deployment-0.11.1.json)).

### Retained release 0.11.0 record

**847 regression tests passed with zero failures, errors, or skips** with Docker
isolation enabled, covering the native FX ledger bridge, complete paper
checkpoint chains, FX source selection, archived replay, SDK/API/CLI, pipelines,
jobs, and backup/restore
([retained regression output](evidence/regression-0.11.0.txt)).

The release binary passed **423,925 independent numerical checks** across nine
reference reports: 213,545 retained checks plus **210,380 new ledger FX checks**
comparing native C++ against independent 50-digit Decimal inventory/cash replay,
cross-rate conversion, local event categories, and wealth identities within
recorded tolerances—verifying numerical reconciliation rather than investment
returns or executable prices
([ledger reference receipt](evidence/fx-ledger-reference.json)).

`fx_ledger_attribution` added a transaction-aware additive money bridge across
committed single-currency cash/share paper valuations, verifying exact native
event prefixes and history hashes, separating local, FX, and interaction P&L
plus local price, execution, fee, dividend, interest, and roundoff categories,
converting external cash flows at each owning checkpoint's FX rate (excluded from
P&L), and preserving split value conservation. The host selected an actual
common daily FX observation on or before each checkpoint's UTC day within
`max_fx_lag_days` without interpolating missing dates, checking availability at
one retrospective reporting cutoff while preserving receipt timestamps.

The saved official-FX ledger workflow passed **641 checks and eight exact
archived report replays** (one per supported reporting currency) across seven
Bank of Canada snapshots and eight synthetic accounts covering trades, price
moves, deposits/withdrawals, dividends, interest, fees, and a split
([source-backed validation](FX_LEDGER_VALIDATION.md),
[aggregate receipt](evidence/fx-ledger-market.json)). Retained workflows also
passed: **70 paper checks** (six paper and three monitoring replays), **1,102 FX
checks** (16 replays), and **43 planner checks** (five replays)
([paper evidence](PAPER_VALIDATION.md), [FX evidence](FX_VALIDATION.md),
[planner evidence](PLANNING_VALIDATION.md)).

At 0.11.0, the registry exposed **58 numerical methods** (56 standalone C++ and
two pinned native HiGHS) and **96 source definitions**, operating strictly as a
reporting bridge without mutating books, converting balances, routing trades, or
claiming GIPS compliance, linked TWR, benchmark attribution, or intraday FX
execution ([workflow and exact limits](FX_LEDGER_ATTRIBUTION.md)). Final C++
executable SHA256:
`21ecbdf0a2a3aef504cc3ca2d8b111a1c919b629dae1fb70d2d49b4c583029ad`
([deployment evidence](evidence/deployment-0.11.0.json)).

### Retained release 0.10.0 record

**807 regression tests passed with zero failures, errors, or skips** with Docker
isolation enabled, covering native multi-period planning, source/forecast
bindings, accepted and rejected plans, frozen first-step execution, SDK/API/CLI,
jobs, retries, and recovery
([retained regression output](evidence/regression-0.10.0.txt)).

The release binary passed **213,545 independent numerical checks** (211,950
retained plus **1,595 new planner checks** verifying deterministic optimization,
projected transitions, constraints, and costed first-step execution without
claiming forecast accuracy or stochastic recourse;
[planner reference receipt](evidence/planning-reference.json)).

`multi_period_portfolio` planned across **1–12 ordered assets and 1–8 dated
decision intervals** for a single fractional, long-only, zero-fixed-fee paper
account with nonnegative cash, proportional costs, fixed initial-NAV
holding/turnover/linear limits, account-currency cash floors, withdrawals
preceding trades, and stage covariance penalties treated as a planning proxy
rather than terminal wealth variance. Only an accepted plan's **first paper
rebalance** could advance to separate frozen preview and commit guarded by
lineage, revision, same-UTC-day validity, expiry, and source age; rejected plans
disabled execution without issuing formal infeasibility certificates, and future
projected trades or flows never posted to the ledger.

The saved-quote planner workflow passed **43 checks and five archived plan/paper
replays** over original IBM daily source bytes paired with synthetic accounts,
forecasts, and withdrawals verified by independent Decimal conservation
equations ([planner evidence](PLANNING_VALIDATION.md),
[actual-quote aggregate receipt](evidence/planning-market.json)), alongside
retained **70 saved-paper checks** (six paper and three monitoring replays) and
**1,102 FX checks** (16 replays) ([paper evidence](PAPER_VALIDATION.md),
[FX evidence](FX_VALIDATION.md)). Registry totals at 0.10.0 stood at **57
numerical methods** (55 standalone C++ and two pinned native HiGHS) and **96
source definitions** ([planner workflow](PORTFOLIO_PLANNING.md)). Final C++
executable SHA256:
`c0cadb8d8ca5b606956b4add055ddc4f03cf7174730d37285d69643a20ae03d6`
([deployment evidence](evidence/deployment-0.10.0.json)).

### Retained release 0.9.0 record

**770 regression tests passed with zero failures or skips**, including Docker
isolation, the paper quote-conflict fix, and 37 currency, workflow, SDK/API/CLI,
job, and recovery tests
([retained regression output](evidence/regression-0.9.0.txt)).

`currency_consolidation` and `fx_attribution` moved all FX cross-rate,
valuation, scenario, and P&L calculations into C++ across eight reporting
currencies (CAD default) while leaving underlying paper accounts untouched (56
methods—54 standalone C++ and two pinned native HiGHS—and 96 source
definitions). The binary passed **211,950 independent numerical checks**, adding
**103,584 50-digit Decimal FX checks** across all eight reporting currencies,
160 randomized cases, cross-rate triangles, scenario identities, permutations,
zero/cash edges, and exact asset/FX/interaction attribution alongside 108,366
retained checks ([FX reference receipt](evidence/fx-reference.json)).

Saved official-data FX checks passed **1,102 assertions and 16 exact archived
replays** over seven Bank of Canada daily series (60 observations each) paired
with synthetic accounts and marks, establishing indicative daily reporting
accuracy rather than executable quotes or original-vintage returns
([source-backed FX evidence](FX_VALIDATION.md)). The corrected paper ledger
passed its **70 saved-IBM checks** (six paper and three monitoring replays),
rejecting equal-time conflicting automatic prices atomically while keeping
equivalent observations deterministic ([paper evidence](PAPER_VALIDATION.md)).

Currency reporting enforced frozen paper receipts, original FX identities,
missing/future/stale/unit/ambiguity rejection, locked source-bound inputs, and
strict fixed-holding attribution rejecting any intervening trades, flows, fees,
income, or corporate actions. Browser QA verified eight-account CAD
consolidation, currency weights/exposures, a USD stress, fixed-holding
attribution, trading-interval rejection, archived replay, collapsed receipts,
and viewport fit in isolated validation stores without claiming exhaustive
accessibility or load testing. Final C++ executable SHA256:
`539d008b823f8850771fbeb4dc73ae0174e5813435aea40e4406a6bfd533e661`
([FX workflow](FX_PORTFOLIOS.md),
[deployment evidence](evidence/deployment-0.9.0.json)).

### Retained release 0.8.1 record

This paper-integrity patch rejected conflicting prices at the newest eligible
observation/availability/receipt tuple during automatic source selection while
keeping equal prices deterministic, preventing older conflicts or adjusted feeds
from displacing newer valid raw quotes, and leaving cash, shares, account
revision, event/receipt counts, and valuation history untouched on failed
automatic marks.

**733 regression tests passed without failures or skips** including Docker
isolation and reversed-source-order/atomicity tests
([retained regression](evidence/regression-0.8.1.txt)), alongside **108,366
independent numerical checks** and **70 saved-IBM paper checks** (six paper and
three monitor replays) with no external provider queries required. Final C++
executable SHA256:
`f4eea8e662ab28c1ff1942487ce67ce8fb92fda4f012125e143dc47a852258fa`
([deployment verification](evidence/deployment-0.8.1.json),
[paper reference](evidence/paper-reference.json),
[actual-data proof](PAPER_VALIDATION.md)). Release 0.8.0 remained archived
unchanged.

### Retained release 0.8.0 record

**730 regression tests passed with zero failures or skips**, including Docker
isolation and 63 paper-account, native-monitoring, SDK, HTTP, terminal,
scheduling, and recovery tests ([regression output](evidence/regression-0.8.0.txt)).

Persistent paper accounts introduced cash/share accounting, execution costs,
average-cost P&L, corporate actions, unitized flow-neutral returns,
revision-checked frozen rebalances, atomic idempotent writes, hash-linked event
ledgers, and archived replay. The new 50-digit Decimal paper-accounting
reference added **52,220 independent checks**, bringing the release executable
to **108,366 independent checks** on synthetic accounting fixtures
([Decimal reference receipt](evidence/paper-reference.json)).

The saved IBM daily workflow passed **70 checks** (six paper receipts and three
monitoring evaluations replayed exactly), confirming deposit-neutral returns,
post-cost sizing, single automatic valuation on a newer source receipt without
duplicates on repeated ticks, and preserved date-only/receipt-time semantics
([actual-data paper evidence](PAPER_VALIDATION.md)). Local monitoring tracked
drawdown, concentration, quote age, price-source flags, model acceptance, and
single-population PSI/KS drift with persisted acknowledgement/resolution states
and concurrency fencing while requiring an active service/worker and initiating
no provider fetches or trades ([paper workflow](PAPER_PORTFOLIOS.md)).

Browser QA exercised isolated CAD account creation, simulated trades with
commission and fixed fees, frozen rebalance preview/commit, ledger replay,
monitoring alerts, acknowledgement, and frozen evaluation replay. Refreshed
saved-market checks passed **2,110 USD-rate** (35 replays), **63 eight-currency
fixing** (eight replays), and **234 published-curve** (17 replays) assertions,
while option-surface checks retained two accepted and six rejected fits. Final
C++ executable SHA256:
`16fe8c07746377a98fe2ce6570fa93a75b32aaafd96f67318e8b36f9035ffbdf` (54 methods:
52 standalone C++ and two HiGHS; 96 sources;
[local deployment checks](evidence/deployment-0.8.0.json)).

### Retained release 0.7.0 record

**667 regression tests passed with no skips**, covering Docker isolation,
authenticated HTTP, terminal/SDK flows, dense published grids, negative rates,
EURIBOR projections, source/clock/currency rejection, metadata tampering, and
archived replay ([regression output](evidence/regression-0.7.0.txt)).

The release binary passed **56,146 independent numerical checks** (6,901 core
model, 32,988 SSVI, 3,272 convex-surface, 3,051 multi-curve, and 9,934
eight-currency checks covering 224,624 monthly-grouped calendar dates without
double-counting). **234 published-data comparisons and controls passed** with 17
exact replays: all 171,753 original Eurex S/Z pairs across five discount and
four EURIBOR projection curves matched independent date, compounding, unit, and
precision checks, six non-USD discount/fitted curves and four EURIBOR grids
retained full knots, and QuantLib interpolation and independent cashflow sums
agreed within tolerance ([published-curve evidence](CURVE_VALIDATION.md)). At
0.7.0, free CAD, AUD, and NZD OIS curves remained missing (the DTCC report was
audited without inventing pillars or conventions, and loaded curves remained
distinct from market-par calibration and quote-refit risk).

**63 realized-fixing comparisons passed across all eight currencies** with eight
exact replays, verifying exact percentage conversion across all 6,903 SNB SARON
observations (1999-06-30 through 2026-11-13) while noting 14 missing correction
dates (later supplied in 0.11.1) and an HTTP 403 from SIX's public download
([currency evidence](CURRENCY_VALIDATION.md)). Saved USD public-market checks
passed **2,110 assertions** (35 replays), option-surface runs kept two accepted
and six rejected fits, and three new free adapters passed live ingestion.

Browser QA verified compact tables, CAD defaults, 22,333-node EUR curve loading
with all four EURIBOR projections, dated EUR valuation, zero-curve risk, replay,
collapsed receipts, price-first options, SARON staleness, partial 4/7 non-USD
coverage badges, scroll reset, and JS syntax checks. Final C++ executable
SHA256: `4f2c486f3926ff08e8c5d8badfeec38b8662823fcd68da988743fa5ba6bdd785` (51
methods: 49 standalone C++ and two pinned HiGHS; 96 sources;
[source roles and boundaries](PUBLISHED_CURVES.md)).

### Retained release 0.6.0 record

Eight single-currency rate profiles (USD, CAD, EUR, GBP, JPY, CHF, AUD, NZD)
with a CAD-first UI supported supplied quote calibration, dated valuation,
complete quote refits, and archived lineage replay
([profiles and exact scope](CURRENCY_RATES.md)). **606 regression tests passed
with no skips** ([regression output](evidence/regression-0.6.0.txt)), and
**56,146 independent numerical checks passed** (6,901 core, 32,988 SSVI, 3,272
convex-surface, 3,051 dated-rate, and 9,934 eight-currency synthetic checks
covering 224,624 monthly-grouped calendar dates). Final C++ executable SHA256:
`0d79ad5d8e13a3773bdd0b1bd361d400afb36403a89581b98dfbdbff2d321a43`
([currency references](evidence/currency-rates-reference.json),
[market evidence](CURRENCY_VALIDATION.md)).

**56 realized-rate checks passed across seven currencies** with seven exact
replays: CAD's 169 fixing dates aligned with the Toronto banking calendar across
April–December and compounded CORRA fell within official eight-decimal index
rounding bounds; AUD used DBnomics's republication of the RBA daily cash rate
and NZD used BIS's RBNZ OCR series while direct RBA/RBNZ access failures stayed
recorded and automated SIX SARON acquisition remained incomplete. Saved USD
checks passed **2,110 assertions** with 35 replays ([USD evidence](RATES_VALIDATION.md)).
Browser QA verified CAD defaults, eight currency templates, hypothetical CAD
calibration, dated pricing, full quote refits, foreign-index rejection clearing
stale prices, EUR template switching, and JS syntax checks across 50 methods and
93 source definitions.

### Retained release 0.5.0 record

**555 regression tests passed with no skips**
([regression output](evidence/regression-0.5.0.txt)), and **46,212 independent
numerical checks passed** (6,901 core, 32,988 SSVI, 3,272 convex-surface, and
3,051 dated/multi-curve rates checks against QuantLib and independent cashflow
calculations). Final C++ executable SHA256:
`84fb6030fcca13a1de5161b9d1a304f857e05f4a9bc844e466435974b03ee7d1` (exact 0.5.0
reference artifacts retained in
[QuantLab2-0.5.0-windows-x64.zip](../releases/QuantLab2-0.5.0-windows-x64.zip)).

**2,110 public-data comparisons passed** with 35 exact replays across 24 Eris
SOFR instruments, 510 published cashflows, and 115 vendor discount nodes: all 25
calibration inputs repriced within a maximum decimal-rate error of `9.87e-12`,
full-refit risk retained 25 quote buckets, realized SOFR compounding matched
official endpoint rounding, missing/late fixings rejected, and all three new
adapters passed live ingestion ([rates evidence](RATES_VALIDATION.md),
[source-query receipts](LIVE_VALIDATION.md)). Dashboard QA verified public
calibration, accepted curve loading, dated swap pricing, archived replay,
missing-fixing rejection clearing prior prices, sidebar scrolling, and JS
syntax. Registry totals at 0.5.0: **50 methods** (48 standalone C++ and two
pinned HiGHS via SciPy) and **83 source definitions**
([workflow](RATES_WORKFLOW.md), [boundaries](MODEL_COVERAGE.md)).

### Retained release 0.4.0 record

**487 regression tests passed with no skips**
([regression output](evidence/regression-0.4.0.txt)), and **43,161 independent
numerical checks passed** (6,901 core, 32,988 SSVI, and 3,272 convex-surface
checks against QuantLib and SciPy covering prices, implied volatilities, density
mass/moments/payoff integrals, atomic sums, one-sided derivatives, adversarial
calendars, and solver-limit rejection). Final C++ executable SHA256:
`ceaea840dd8a745ef614394b0bc863ab6ac98c24dcf9c8f827b4fb5fe52fee3a` (exact 0.4.0
evidence preserved in
[QuantLab2-0.4.0-windows-x64.zip](../releases/QuantLab2-0.4.0-windows-x64.zip)).

Two fresh Deribit option chains (1,186 BTC and 864 ETH contracts) fetched after
freezing selection rules and objectives produced eight archived, replayable
family/mode fits. Flexible observed-expiry fits passed for both currencies (all
training quotes within bid/ask; held-out strike RMSE `0.342917` BTC and
`0.387116` ETH half-spreads) along with C++ grids and parent-bound replays,
whereas whole-expiry interpolation fits and SSVI fits stayed explicitly rejected
([detailed market results](SURFACE_VALIDATION.md)). Browser QA verified
family/mode controls, BTC fitting, approval badges, a 35-query C++ grid,
archived replay, and unapproved-maturity rejection across **46 methods** (44
standalone C++ and two pinned HiGHS) and 80 source definitions.

### Retained release 0.3.3 record

**409 regression tests passed** including live Docker isolation, event review
and correction lineage, listing-ID alias overlays, scoped coverage gates,
resource bounds, immutable policy replay, and optional-source fixtures, while
all **6,901 independent numerical checks passed** against C++ engine SHA256
`6bb9cdb55ea10f485802d3570b8a755f17db22171749b4166270d95dda4dc769`
([retained regression](evidence/regression-0.3.3.txt)).

All 12 listing queries and six paired views passed, official Meta/Twitter event
reconciliation and five historical overlays reproduced from archived evidence,
and the incomplete master bundle stayed blocked at the coverage gate
([coverage evidence](HISTORICAL_COVERAGE.md)). Under the December 6, 2026 scope
update, those historical security-master boundaries became accepted product
scope rather than open development gaps ([OPEN_GAPS.md](OPEN_GAPS.md)). The
0.3.3 inventory held 42 methods and 80 sources (including four optional
fixture-only Sharadar tables with no paid account used). Browser checks verified
six pairs, FB alias resolution, evidence replay, and blocked coverage (native
file-picker automation timed out while HTTP and CLI import tests passed), and
portable extraction added event import/replay and incomplete-bundle rejection.

### Retained release 0.3.2 record

**345 tests passed with live Docker checks enabled and no skips**
([full regression record](evidence/regression-0.3.2.txt)), and all **6,901
independent reference checks passed** against C++ engine SHA256
`1bc978ba9f560b26bc950b56fda01b4d06302de262c5b1201dde8ccb46d62fa8`
([reference evidence](evidence/reference-validation-0.3.2.json)) with 42 methods
and 76 source entries.

The 2019 listing subset retained 8,416 active episodes, 3,588 delisted episodes,
and 422 quarantined observations, with exact replay of saved views and blocked
cutoffs. Across the six-date query grid, five valid CSV responses and seven
rejected JSON responses yielded one available date pair, leaving market-wide
historical identity and original-vintage coverage unverified
([HISTORICAL_COVERAGE.md](HISTORICAL_COVERAGE.md)). Portable bundle smoke tests
(`python scripts/smoke_release.py releases/QuantLab2-0.3.2-windows-x64.zip`)
verified byte hashes, historical listing fixtures, archived universe replay, and
rejection of cutoffs predating receipt.

### Retained release 0.3.1 record

**259 tests passed with live Docker checks enabled and no skips**
([test record](evidence/regression-0.3.1.txt)), and **6,901 independent
reference checks passed** against QuantLib 1.44, NumPy 2.5.4, and SciPy 1.18.1
across five day counts, NYSE calendars, schedules, BSM prices/Greeks,
Black/Bachelier, SABR, Heston, curves/bonds/swaps, covariance/regression/HAC,
risk, constrained QP, and native HiGHS CVaR
([versioned reference evidence](evidence/reference-validation-0.3.1.json)). Final
C++ engine SHA256:
`fcf8b1f9ac8d2907a779017f020973602a210e3e4502c958eaa372e68a15fe0e` (42 methods:
41 standalone C++ and one HiGHS contract via SciPy, binding both adapter and
native extension on replay).

Across 75 catalog entries, **26 live API queries succeeded** (FRED, ALFRED,
Census, BEA, SEC submissions/facts, SOFR, ECB, Nasdaq directories, Deribit; see
[LIVE_VALIDATION.md](LIVE_VALIDATION.md)). Seven preselected SABR expiries
passed train/holdout criteria while the joint Heston fit converged numerically
but failed the training-spread RMSE gate and stayed rejected, with all eight
fits replaying identically and planted QuantLib Heston targets recovering within
tolerance. Browser QA verified 42 models, 75 sources, calendars, an isolated
Python container run, queue execution, HiGHS allocation, and replay, alongside
portable extraction via `python scripts/smoke_release.py
releases/QuantLab2-0.3.1-windows-x64.zip`. Reference checks could be repeated by
installing pinned solver dependencies and QuantLib 1.44 into `.validation-deps`
and running `python scripts/validate_reference.py`, or running
`scripts/verify.ps1` with `QUANTLAB_DOCKER_TEST=1` when the pinned Docker image
is present.

### Retained historical 0.2 and 0.1 baseline records

Release 0.2 passed **133 tests** (86 numerical/model, 13 data-integrity, 12
connector, and 22 platform/workflow integration tests), expanding on the
retained 46-test release 0.1 portable bundle:

- **Numerical engine (0.1–0.2):** Retained all 20 original analytical pricing,
  parity, dividend Greek, implied-volatility, American binomial, antithetic
  Monte Carlo, empirical tail-mass, minimum-variance/risk-parity, rank-deficient
  covariance, regression/rank-correlation, lagged backtest, event-study, and
  walk-forward tests, expanding to 35 callable methods covering curve repricing,
  negative-rate options, bonds, swaps, SABR limits, three published Alan Lewis
  Heston prices, American PDE inequalities/diagnostics, piecewise credit/CDS
  integrals, HAC sandwich estimators, pivoted-QR, EWMA/OAS shrinkage, PCA, GARCH
  with explicit nonconvergence, filtered historical simulation, causal Kalman
  filtering, calibrated ADF, AR1-to-OU mappings, Black-Litterman, HRP,
  multi-asset self-financing simulation, purged CV/embargo, PSR/DSR, block
  bootstrap, multiple-testing p-values, Brinson attribution, optimal execution,
  and VaR coverage/independence tests. Static MSVC `/MT` build of
  `build/quantlab-core.exe` depended solely on `KERNEL32.dll` (SHA-256:
  `bca6b852a3e36f1fc610877cacc77f5ac5ecff3d84416fe6c4791db297b5e183`).
- **Local platform (0.1–0.2):** Verified SQLite persistence, blob/receipt
  integrity, concurrent snapshot publication, Windows DPAPI credential
  encryption, entitlement checks, timezone-normalized deduplication, historical
  cutoff and revision reads, cross-entity feature joins, split/dividend wealth
  propagation, all 35 catalog templates, sequential pipelines, archived
  executable/contract replay, backup/restore including archived engines, and
  loopback HTTP authentication, Host/Origin checks, and one-use launch tickets
  (targeted local controls rather than an independent penetration test).
- **Data adapters (0.1–0.2):** Cataloged 70 entries (35 endpoint adapters with
  normalization fixtures plus a generic HTTPS REST connector) covering schema
  validation, credential redaction, partial candles, vintage clocks, and
  private-address/redirect defenses. An initial live public Kraken OHLC query
  returned 720 completed daily XBT/USD bars (2024-12-15 through 2026-12-04) with
  unfinished candles excluded and unknown publication times preserved
  ([DATA_SOURCES.md](DATA_SOURCES.md)).
- **Dashboard QA (0.1–0.2):** Live in-app Chromium checks verified engine/catalog
  loading, Black-Scholes default call pricing (`10.450583572185565`), simulated
  SMA backtesting, masked FRED setup, event-study replay, dataset-bound
  walk-forward validation, zero horizontal overflow at 1090 CSS pixels, model
  library loading, Heston (`~16.070154917`) and American PDE (`~6.087513`)
  pricing with archived replay, dataset timestamp diagnostics, two-step
  covariance-to-allocation pipelines, and JS syntax checks.
- **Deferred iOS acceptance gate:** SwiftUI client source, XcodeGen project
  spec, and plist passed static source review (including Keychain token storage,
  HTTPS enforcement, and redirect refusal), but without macOS/Xcode attached the
  client has never been compiled, signed, simulator-tested, or device-tested and
  is not a ready-to-install iOS app.
- **Historical 0.2 release boundaries:** Portable bundles verified ZIP CRCs and
  per-file SHA-256 digests while excluding credentials, user state, live
  snapshots, and books. Many of the 0.2-era workstation gaps (isolated user
  code, SQL/imagery/text workflows, visual research canvas, background
  Listeners) have since been delivered in v2.x, while external multi-user
  identity/tenancy, live broker routing, deferred iOS delivery, and independent
  institutional audits remain explicit boundaries documented in
  [OPEN_GAPS.md](OPEN_GAPS.md), [MODEL_COVERAGE.md](MODEL_COVERAGE.md), and
  [DELIVERY_TARGETS.md](DELIVERY_TARGETS.md).
