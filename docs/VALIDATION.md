# QuantLab2 validation record

Platform: Windows x64, Python 3.15, MSVC 14.51 C++20. Evidence receipts retain UTC observation times.

## Packaged release 0.12.2

The release packages the cleaned source below. Only version metadata and release
documentation were changed after its 1,030-test run. Windows executable file
and product versions are 0.12.2. The C++ numerical engine remains unchanged.

The release's attached validation records cover exact manifest/source hashes,
fresh extraction, installer payload extraction, an isolated per-user install,
the pinned solver, replay, learning and exports, and 35 native desktop checks.
Download hashes are supplied in `SHA256SUMS`.
[Release notes](releases/0.12.2.md).

## Source cleanup after 0.12.1

The source cleanup removes redundant copies and unused imports, shares the CLI's
exclusive UTF-8 file writer, and consolidates repeated export, session and tour
state handling. The Windows host drops an unused include and method. Short
comments explain byte preservation, form validation and modal ordering; model
assumptions, security checks and third-party notices are retained.

The full suite passed again: **1,030 tests, zero failures, errors or skips**,
including Docker integration checks. All four dashboard scripts pass syntax
checks. The export DOM harness passed its 14 checks and seven script/manifest
download pairs; focused session/tour checks also passed. The desktop rebuilt
offline and passed all 35 native self-checks. The numerical C++ core is unchanged.

The README now describes source builds and setup. Git excludes credentials,
personal API config, research state, books, backups and compiled output. The
published regression log replaces local user-profile paths with
`<user-profile>`; the unredacted local copy is retained outside version control.
Existing release archives are unchanged.

## Retained appearance update 0.12.1

This update changes the three shared stylesheets: rounder panels, dialogs and
controls; 14px body text; more space between and inside sections; stronger bottom
and side borders. Orange, light/dark colors, red/green statuses, serif headings
and sans-serif body text are retained. Mobile export fields use one column and
tour panels keep a margin on both sides. Browser checks cover desktop dark/light
views, forms, the phone export dialog and tour, tablet layout, scrolling and
page-width bounds. [Appearance evidence](evidence/ui-style-0.12.1.json).

Application behavior, numerical binaries and the 0.12.0 regression-tested code
are unchanged apart from the version string. The 1,030-test result below is
retained evidence; the CSS-only change does not claim a new full-suite run.
The adjacent 0.12.1 release validation record supplies current fresh-extraction
workflow checks, manifest comparison with 0.12.0 and installer-payload checks.

## Retained research-workflow release 0.12.0

**1,030 regression tests passed with zero failures, errors or skips.** The
retained regression log includes the guided-learning, manual, strategy-export
and existing platform suites. [Regression record](evidence/regression.txt).

The opt-in learning tour was traversed in a real browser through all **263
steps** across 11 chapters. Every one of the **58 model selections** and **98
source selections** was checked; the current command registry contributes 63
individual command steps. Pause/resume, completion and the duration warning were
checked. The computed reading/navigation estimate is **120–160 minutes**;
provider sign-ins, data gathering, model execution and real research exercises
can take longer. Tour navigation performed no implicit provider downloads,
calculations or account creation.

Four manuals cover operating workflows, research design, current limitations
and the complete method/source/command reference. The six product exercises
cover stocks, options, forex, futures, government fixed income and ETFs through
supported numerical/pricing/scenario contracts. Their **16 synthetic native
calculations** and all **58 registered hypothetical method templates** produced
**74 matching archived replays**. The FX exercise keeps its 160-row ADF/OU
training sample separate from 80 untouched, dependent forecast horizons; its
reported forecast-error threshold is an illustrative teaching rule. These
exercises made no provider request or broker order and tested no market
profitability hypothesis. Numerical reproduction and planted-sample diagnostics
are separate from economic validity.
[Learning/tutorial evidence](evidence/learning-exports.json),
[manuals](manuals/README.md), [runnable exercises](../examples/tutorials/README.md).

Strategy export is bounded to the supported **single-series, long/cash, lagged
SMA** rule, supplied explicitly or resolved from a verified retained `backtest`
receipt. The three targets are **TradingView Pine v6**, **IBKR Python** and
**Questrade Python**. Regression checks compare generated Python signal,
position, cost and equity behavior with the native baseline and exercise offline
self-tests and CSV inputs. Broker data transports use mocked-response/security
checks. Both broker outputs remain read-only data/signal assessment, with no
order, login, token-refresh or credential-export route. Other model families,
walk-forward selection, multi-asset strategies and arbitrary hypothesis notes
are rejected rather than generically translated.

**External validation limits:** TradingView compilation/runtime has not been
verified. The standalone live IBKR and Questrade export data adapters have not
been verified against authenticated live responses; the earlier implemented
IBKR stock-ingestion evidence is a separate workflow. Cross-platform broker
fills, account permissions and economic performance are not established.
[Export setup and limits](../examples/exports/README.md).

The export UI's isolated DOM harness passed 14 checks and seven exact script and
manifest download pairs using generated artifacts. A final correction preserves
the server's canonical manifest bytes, including `1.0` values that JavaScript
would otherwise rewrite. The full regression suite passed again after that fix.
Browser download automation did not return; the operating-system download flow
is not claimed as visually verified. Exact UTF-8 artifact bytes, manifest hashes
and overwrite protection passed client, DOM and packaged-command checks.
[UI evidence](evidence/learning-ui.json).

The numerical C++ executable retains SHA256
`cffa1841b0d4081c48d88433344878d1efe4a41060c46115f7ee633f742b90ff`.
The existing model contracts and accepted source/product boundaries are retained.

**Clean installation and local deployment passed.** An isolated per-user
installation verified all 407 candidate manifest files, an app-local pinned
solver, synthetic config import, all four manuals, tour persistence, all three
exports, both standalone Python self-tests, pricing replay, frozen paper-history
pages and 35 native desktop runtime/policy checks. The numerical engine and
desktop binaries are unchanged. The authenticated deployed service is 0.12.0;
all eight served dashboard assets match the workspace, the 42 connections are
preserved and no user paper account or tour preference was added.
[Clean-install evidence](evidence/installer-0.12.0.json),
[deployment evidence](evidence/deployment-0.12.0.json).

The final archive's adjacent validation JSON records its complete payload hash
verification, fresh-extraction workflows and installer payload extraction.
The Windows installer is unsigned. It requires 64-bit Python 3.12 or newer and
Microsoft's WebView2 Runtime for the native window; solver installation uses
official PyPI. No provider credential, personal configuration or user state is
distributed. See [installation](SETUP_CONFIG.md).

## Retained host patch 0.11.6 record

**992 regression tests passed with no failures, errors or skips**, including
actual local Docker execution, nine new backend history tests and seven new
client/interface tests.

E6 is repaired through snapshot-bound cursor pages for all retained valuations,
events and receipts in the dashboard, authenticated API, local/remote SDK and
terminal. Existing account-detail response shapes and accounting are unchanged.

Independent live HTTP checks read **511 valuations, 1,020 events and 514 receipts**
from genuine native-backed synthetic cash-flow commits. Every valuation balance,
event sequence and receipt ID matched the declared inputs. All declared valuation
times tied; separate regression fixtures also tie receipt creation timestamps.
After a new deposit and unchanged preview, existing pages remained byte-for-byte
stable while Latest exposed 512 valuations, 1,022 events and 516 receipts. Both
full-ledger native replays passed. These are synthetic accounting fixtures,
with no provider traffic, broker orders or production-account mutations.
The independent repair report contains **43 passing checks**.
[Repair evidence](evidence/paper-history.json), [workflow](PAPER_HISTORY.md).

Browser checks reached the earliest valuation, event and opening receipt beyond
the previous caps; checked Newer/Older/Latest, all-section refresh and account
selection reset; and preserved visible rows through a deliberate service outage
and successful retry after restart. Light/dark controls were inspected and no
console errors or warnings were recorded. Backend/client tests cover malformed
and cross-account cursors, fixed timestamp ties, later commits and previews,
omitted-middle history tampering, receipt payload identity, HTTP authentication,
CLI/SDK compatibility and replay.

The numerical C++ executable and the Windows C++ desktop host remain byte-identical
to their 0.11.5 release copies. Retained 423,925 independent numerical checks and
35 desktop runtime/policy checks bind those exact executables. This patch changes
history access and presentation, with no new numerical model or data acquisition.

A clean Windows installation in a path containing spaces verified its own pinned
solver environment, synthetic API-config import, CLI paging in all three sections,
frozen pages after a later commit and native ledger replay. Application-code hashes
matched the release inputs. [Install proof](evidence/installer-0.11.6.json),
[local deployment](evidence/deployment-0.11.6.json).

## Retained host patch 0.11.5 record

**976 regression tests passed, with no failures, errors or skips**, including
actual local Docker execution. A final conflicting local-only/config selection
guard was also checked by the ten config tests. A clean per-user-style install
in a path containing spaces created its own virtual environment, installed the
pinned solver wheels, imported a synthetic JSON/environment setup, served the
authenticated web mode and reproduced a native pricing receipt. The separate
Windows desktop executable passed 35 runtime/navigation/launch-policy checks.
[Installer evidence](evidence/installer.json).

The native window rendered during UI inspection. That observation preceded the
final Python-isolation/startup-visibility hardening; further Windows UI automation
was stopped by the user's physical Escape. Final native startup flags and runtime
were checked without GUI automation. The shared wizard/import flow passed its
separate browser checks below.

The setup wizard covers selected free and paid providers, required and optional
keys, saved-key preservation, explicit local-only setup and declared browser
sign-ins. Config import is available in the wizard, CLI and installer. Schema
validation completes before saving begins; vault failures report partial progress.
HTTP tests cover authentication, Origin/CSRF checks, explicit environment input
and rejection without partial credential changes. Browser checks verified the
guided flow, real masked-key save, reopening, local-only retention, JSON plus
environment-file import, light/dark layout and no console errors or warnings.
[Browser evidence](evidence/setup-browser.json), [setup format](SETUP_CONFIG.md).

E5 is repaired using immutable dated evidence. Alpha Vantage's verified 100-row
download supersedes its older credential-blocked check with `data_ingested`.
The old check remains separately visible. Offline proof persistence preserves
the actual download timestamp and adds a separate verification timestamp; it
does not claim fresh connectivity. New failed ingestion attempts supersede older
successes chronologically without asserting provider outage. Imports and
simulated records receive no automatic transport trust.
[Deployment](evidence/deployment-0.11.5.json), [source evidence](LIVE_VALIDATION.md).

The C++ numerical executable remains byte-identical to 0.11.2; retained 423,925
independent numerical checks apply to that exact SHA256. The Windows desktop
host is a separate C++ executable and does not change numerical model contracts.

## Retained host patch 0.11.4 record

**902 regression tests passed, with no failures, errors or skips**, including
local Docker execution. Twenty-one backend session tests and five interface
tests cover configured-source aggregation, missing keys, declared custom-feed
browser logins, manual confirmation scope, credential preservation, authenticated
API/CSRF controls, and shared server/CLI IBKR probe pacing. The shared SQLite
lease/cache keeps raw SSO responses and identity fields out of stored results.

IBKR actual ingestion passed **61 checks and 303 source-field comparisons**:
signed-in SSO, four distinct IBM contract listings, explicit NYSE selection,
an incomplete first snapshot followed by a usable **delayed** snapshot, and
19 daily OHLC bars. Source hashes, TLS identity, GET-only endpoints and the
disabled paid regulatory snapshot flag were verified. Real-time entitlement,
all-instrument coverage and finalization of the current daily bar are not inferred.
[Actual IBKR proof](evidence/ibkr-validation.json).

The live startup inventory checks 42 configured connections, with IBKR SSO
authenticated and no sign-ins pending. Isolated browser checks verify three
simultaneous startup requirements, custom-feed self-report wording, changed
login settings prompting again, saved-key preservation, light/dark layout and
absence of console warnings/errors or horizontal overflow.
[Session-start proof](evidence/session-startup.json),
[deployment](evidence/deployment-0.11.4.json), [user workflow](SESSION_START.md).

The compiled C++ engine remains version 0.11.2 with identical SHA256
`cffa1841b0d4081c48d88433344878d1efe4a41060c46115f7ee633f742b90ff`.
The retained 423,925 independent numerical checks bind that same executable.
No numerical model, fit threshold or accepted rates limitation changed.

## Retained host patch 0.11.3 record

**876 regression tests passed, with no failures, errors or skips**, including
local Docker execution. The repaired Bluesky connector passed actual 50-post
ingestion and 61 source controls. The production dashboard also fetched and
stored a snapshot successfully; its source connection needs no key.

The canonical RBNZ URL is corrected. Direct RBA/RBNZ workbook access still
returns HTTP 403 here. Fresh separate DBnomics AONIA and BIS NZIONA/OCR checks
passed with 25 and 20 observations, ending 2026-12-04 and 2026-11-27 respectively.
These source roles and the BIS lag are retained.
[Endpoint evidence](evidence/feed-repair.json),
[deployment proof](evidence/deployment-0.11.3.json),
[exact access limits](FEED_REPAIR.md).

The next-item model audit found no demonstrated implementation defect behind
the retained rejection outcomes: 24,106 normalization comparisons and 40 convex
interpolation/metric controls pass; independent SSVI optimizers reproduce the
native objectives, and the unchanged engine reproduces Heston exactly.
Fit thresholds, source filters and approved pricing scope remain unchanged.
[Model-fit audit](MARKET_FIT_AUDIT.md).

The C++ executable is byte-identical to 0.11.2, with native version 0.11.2 and
SHA256 `cffa1841b0d4081c48d88433344878d1efe4a41060c46115f7ee633f742b90ff`.
The nine retained independent suites still bind this exact binary and contain
423,925 passing checks. No numerical model changed. App/host version is 0.11.3;
the registry remains 58 methods and 98 source entries. Accepted SARON and
AUD/NZD curve-coverage limitations remain unchanged.

## Retained patch 0.11.2 record

**876 regression tests passed, with no failures, errors or skips.** Local Docker
execution was enabled. All nine retained independent reference suites passed
on the release executable: **423,925 checks**. The numerical registry remains
58 methods; the catalog now has 98 source entries.

The public no-key CAD CORRA source passed **20 actual-source checks**, including
all 32 received discount factors, independent rolled interpolation, a dated C++
swap PV, exact archived parent/child replay, currency misuse rejection and
preservation of existing paper accounts. The source date was 2026-12-04 and its
exported ACT/365F grid spans 0.25–30 years. These vendor-modelled nodes are not
independent executable quotes. Original publication and collateral conventions
remain source limitations. [Actual CAD evidence](evidence/personal-cad-curve.json).

Saved published-curve validation passed **262 comparisons and controls** with
zero failures; 19 experiments replayed exactly. CAD now passes alongside the
previous verified non-USD currencies. Full AUD/NZD OIS coverage remains absent
from the checked inputs. The bounded check verified ASX's 18 monthly cash-futures
yields and NZD bank-bill swap data; neither is substituted as an OIS curve.
Current SARON is a user-accepted limitation and further acquisition is stopped.
[Source check](evidence/aud-nzd-free-coverage.json),
[published-curve proof](CURVE_VALIDATION.md).

The authenticated production dashboard on port 8765 serves version 0.11.2.
Browser checks loaded all 32 CAD nodes, replayed the curve, valued a dated trade
and replayed its receipt. Unsupported quote-refit risk was disabled. There was
no horizontal overflow or browser warning/error. Credentials and provider tables
remain private. [Deployment evidence](evidence/deployment-0.11.2.json).

Release executable SHA256:
`cffa1841b0d4081c48d88433344878d1efe4a41060c46115f7ee633f742b90ff`.

## Retained patch 0.11.1 record

**859 regression tests passed with zero failures, errors or skips**, including
actual Docker isolation. The patch adds 12 focused parser/source-workflow checks
for the administrator-published SARON repair. No numerical model was added.
[Regression output](evidence/regression.txt).

The actual free SIX PDF supplied all fourteen reviewed historical corrections.
The live source check passed **36 assertions**, including exact document identity,
independent percentage conversion, existing fixing selection, a source-bound
native coupon and archived replay. The SNB raw snapshots were not modified.
Availability remains actual receipt time, not a reconstructed 2019 vintage.
[Correction evidence](evidence/saron-corrections.json).

The remaining exact SARON tail and CAD/AUD/NZD curve inputs are not marked
complete. A fresh exact SNB response still ends 2026-11-13; SIX delayed history
is advertised free but is inaccessible through the checked links here. A public
CAD numeric candidate has unresolved analytics/storage terms and is not wired
into pricing. AUD/NZD full usable free OIS inputs remain unverified.
[Bounded findings and source links](RATES_DATA_REPAIR.md).

All nine retained independent reference suites passed on the patch executable:
**423,925 checks**. Retained saved-data workflows also passed: paper 70 checks
with six paper/three monitoring replays, FX 1,102 checks/16 replays, planning
43 checks/five replays, and ledger FX 641 checks/eight replays. The registry
remains 58 numerical methods; the catalog now contains 97 scoped source entries.

Patch executable SHA256:
`1aaa4a803904ce1142b369c3fc657df00096530f68b93a50396a00cf783626ba`.
[Deployment evidence](evidence/deployment-0.11.1.json).

## Retained release 0.11.0 record

**847 regression tests passed with zero failures, errors or skips**, with actual
Docker isolation enabled. The suite covers the native ledger bridge, complete
paper checkpoint paths, FX source selection and frozen replay, plus the shared
SDK/API/CLI, pipeline/job and backup/restore workflows.
[Retained regression output](evidence/regression-0.11.0.txt).

The final executable passed **423,925 independent numerical checks** across nine
reference reports: the retained 213,545 checks and **210,380 new ledger FX checks**.
Independent 50-digit Decimal inventory/cash replay, cross-rate conversion, local
event categories and event/stage/account wealth identities agree with native C++.
These checks establish numerical reconciliation within the recorded tolerances;
they do not validate investment performance or executable prices.
[Ledger reference receipt](evidence/fx-ledger-reference.json).

`fx_ledger_attribution` adds a transaction-aware additive money bridge for
existing single-currency cash/share paper accounts. Every committed valuation
between the selected endpoints is verified in order, including its exact native
event prefix and event/valuation-history hashes. The bridge separates local,
FX and interaction P&L, with local price, execution, fee, dividend and interest
categories and explicit floating-point roundoff categories. Each external cash
flow is converted at its owning checkpoint's FX rate and excluded from P&L.
Splits preserve economic value within the native reconciliation tolerance.

The host selects an actual common daily FX observation on or before each
checkpoint's UTC valuation day. Previous-observation carry is explicit and
bounded by `max_fx_lag_days`; rates are never interpolated or invented for missing
dates. Source availability is checked at the single reporting knowledge cutoff.
This is retrospective observed-daily reporting, with actual source receipt times
and current-vintage limits retained; it does not establish that the rate was
observable at the historical paper event.

The actual-saved-official-FX ledger workflow passed **641 checks and eight exact
archived report replays**, one in every supported reporting currency. Seven
Bank of Canada snapshots retain their original raw/normalized hashes and source
receipt times. Eight synthetic accounts exercise buys/sells, price changes,
deposits/withdrawals, dividends, interest, fees and a split. Independent Decimal
equations check the wealth bridge, converted flows and local/FX/interaction
components. All capital, shares, local prices and ledger events in this validation
are hypothetical. [Source-backed validation and limitations](FX_LEDGER_VALIDATION.md),
[aggregate receipt](evidence/fx-ledger-market.json).

Retained source-backed workflows also pass on the final executable: **70 paper
checks with six paper and three monitoring replays**, **1,102 FX checks with 16
replays**, and **43 planner checks with five plan/paper replays**.
[Paper evidence](PAPER_VALIDATION.md), [FX evidence](FX_VALIDATION.md),
[planner evidence](PLANNING_VALIDATION.md).

The registry has **58 numerical methods**: 56 standalone C++ contracts and two
pinned native HiGHS contracts, with **96 individually scoped source definitions**.
The ledger extension is a reporting operation and does not modify paper books,
convert balances or route trades. It is not a GIPS-compliance claim, linked
time-weighted return, benchmark-relative attribution or inferred intraday FX
execution path. Current historical/free-data boundaries and deferred iOS delivery
remain in force. [Workflow, formulas and exact limits](FX_LEDGER_ATTRIBUTION.md).

Final C++ executable SHA256:
`21ecbdf0a2a3aef504cc3ca2d8b111a1c919b629dae1fb70d2d49b4c583029ad`.
[Deployment evidence](evidence/deployment-0.11.0.json).

## Retained release 0.10.0 record

**807 regression tests passed with no failures, errors or skips**, with actual
Docker isolation enabled. The regression suite covers native planning, source
and forecast bindings, accepted/rejected plans, frozen first-step execution,
SDK/API/CLI/jobs, retries and durable recovery.
[Retained regression output](evidence/regression-0.10.0.txt).

The final executable passed **213,545 independent numerical checks**, including
**1,595 new planner checks** and the retained 211,950 checks. The planner reference
compares deterministic optimization, projected transitions, constraints and
costed first-step execution with independent calculations. These are numerical
and workflow checks, not forecast-performance or stochastic-recourse validation.
[Planner reference receipt](evidence/planning-reference.json).

`multi_period_portfolio` supports **1–12 ordered assets and 1–8 dated decision
intervals** for one single-currency paper cash/share account. Declared interval
means/covariances, cash returns and known future flow assumptions produce a
bounded deterministic certainty-equivalent plan. Holdings are long only, cash
cannot be borrowed, execution is fractional and fixed fees must be zero.
Proportional costs, fixed initial-NAV holding/turnover/linear limits and
account-currency cash floors remain explicit. Withdrawals are due before trades.
The stage covariance penalty is a planning risk proxy, not terminal wealth
variance or a probability of loss.

Only an accepted plan's **first paper rebalance** can be separately previewed
and committed. Forecast/source/paper lineage, account revision, same-UTC-day
validity, expiry and source age are checked. Future projected trades, returns and
cash flows never post to the ledger. Failed acceptance disables execution and
does not establish a formal infeasibility certificate. Archived replay retains
the original forecast payload, source inputs, selection dependencies, contract
and numerical engine.

The actual-saved-quote planner workflow passed **43 checks and five exact
archived plan/paper replays**. Original IBM daily source bytes, normalized hashes
and receipt availability were retained in an isolated store. The account,
forecasts and future withdrawal are synthetic. Independent Decimal equations
check projected cash, costs, holdings, terminal wealth and conservation; only
the first reviewed step commits. These checks do not validate expected returns,
investment performance, executable liquidity or future funding.
[Planner evidence and limitations](PLANNING_VALIDATION.md),
[actual-quote aggregate receipt](evidence/planning-market.json).

Retained source-backed workflows record **70 saved-paper checks**, with six paper
receipts and three monitoring evaluations replayed, plus **1,102 FX checks and
16 exact archived replays**. Daily indicative rates and raw share observations
retain their source identity and availability limits; neither is a live execution
claim. [Paper evidence](PAPER_VALIDATION.md), [FX evidence](FX_VALIDATION.md).

The registry has **57 numerical methods**: 55 standalone C++ contracts and two
pinned native HiGHS contracts, with **96 individually scoped source definitions**.
Stochastic scenario trees, contingent policies, integer/fixed-fee optimization,
multi-currency trading, derivative margin and broker routing remain separate.
The existing historical capability and free-data boundaries remain in force.
[Planner workflow and exact limits](PORTFOLIO_PLANNING.md).

Final C++ executable SHA256:
`c0cadb8d8ca5b606956b4add055ddc4f03cf7174730d37285d69643a20ae03d6`.
[Deployment evidence](evidence/deployment-0.10.0.json).

## Retained release 0.9.0 record

**770 regression tests passed with no failures or skips**, including actual
Docker isolation, the paper quote-conflict correction and 37 currency-native,
source-workflow, SDK/API/CLI/job and recovery tests.
[Retained regression output](evidence/regression-0.9.0.txt).

The new `currency_consolidation` and `fx_attribution` contracts perform all FX
cross-rate, valuation, scenario and P&L arithmetic in C++. Existing paper
accounts remain independent and unchanged by reporting. CAD is the default;
USD, EUR, GBP, JPY, CHF, AUD and NZD are also supported reporting currencies.
The registry has **56 methods**, comprising 54 standalone C++ contracts and two
pinned native HiGHS contracts, with **96 individually scoped source definitions**.

The final executable passed **211,950 independent numerical checks**, including
**103,584 new 50-digit Decimal FX checks** across all eight reporting currencies,
160 randomized cases, cross-rate triangles, scenario identities, permutations,
zero/cash boundaries and exact asset/FX/interaction attribution. The retained
numerical suites contribute the other 108,366 checks.
[FX reference receipt](evidence/fx-reference.json).

The saved official-data FX workflow passed **1,102 checks and 16 exact archived
replays**. Seven actual Bank of Canada series, each with 60 daily observations,
retain raw/normalized parity, exact units, common observation dates and actual
receipt availability. Independent Decimal calculations agree with consolidation,
currency exposure, FX stress and fixed-holding attribution in every supported
reporting currency. Paper accounts and local share marks in this test are
explicitly synthetic. This is indicative daily reporting validation, not
executable FX quotes, original-vintage historical returns or investment
performance. [Source-backed evidence and limitations](FX_VALIDATION.md).

The corrected paper ledger also passes its **70 actual-saved-IBM checks**, with
six paper receipts and three monitoring evaluations replayed on the final
engine. [Paper evidence](PAPER_VALIDATION.md). Equal-time conflicting automatic
prices reject atomically; equivalent observations retain deterministic lineage.

Currency reporting verifies frozen paper receipts and original FX source
identities. Missing, future, stale, mismatched-unit and ambiguous observations
reject. Source-bound runs cannot override prepared numerical inputs. Fixed-holding
attribution rejects intervening trades, flows, fees, income and corporate actions,
including offsetting changes. Replay checks the binding's numerical input hash,
archived workflow dependencies, original source records and exact paper chain.

Dashboard browser QA verified eight-account CAD consolidation, currency weights
and FX exposure, a USD stress, selected fixed-holding endpoints, separate
asset/FX/interaction P&L, rejection of a trading interval, and archived replay.
Source and receipt details stay collapsed. Attribution tables scroll internally;
the document remained within the tested viewport. Validation accounts remain in
isolated development stores. Exhaustive accessibility/load testing is not claimed.

Final C++ executable SHA256:
`539d008b823f8850771fbeb4dc73ae0174e5813435aea40e4406a6bfd533e661`.
[Workflow and limits](FX_PORTFOLIOS.md). No new API key, paid subscription or
temporary trial was used. Cross-currency swaps, FX forwards/basis, collateral,
XVA, transaction-aware multi-currency performance and broker execution remain
separate capabilities. Earlier portable releases remain unchanged.
[Deployed service and saved FX coverage](evidence/deployment-0.9.0.json).

## Retained release 0.8.1 record

The paper integrity patch rejects conflicting prices at the newest eligible
observation/availability/receipt tuple during automatic source selection. Equal
prices retain deterministic source lineage. An older conflict or adjusted input
cannot displace a newer valid raw quote. Failed automatic marks preserve cash,
shares, account revision, event/receipt counts and valuation history.

**733 regression tests passed without failures or skips**, including actual
Docker isolation and the new reversed-source-order and automatic-mark atomicity
cases. [Retained regression](evidence/regression-0.8.1.txt). The final native executable
also passed **108,366 independent numerical checks** and the saved actual IBM
workflow passed **70 checks**, with six paper receipts and three monitor
evaluations reproduced exactly. No provider query was needed for this patch.

Final C++ executable SHA256:
`f4eea8e662ab28c1ff1942487ce67ce8fb92fda4f012125e143dc47a852258fa`.
[Deployment verification](evidence/deployment-0.8.1.json),
[paper reference](evidence/paper-reference.json),
[actual-data proof](PAPER_VALIDATION.md). Version 0.8.0 remains archived unchanged.

## Retained release 0.8.0 record

**730 regression tests passed with no failures or skips**, including actual
Docker isolation and 63 focused paper-account, native-monitoring, SDK, HTTP,
terminal, scheduling and recovery tests. [Regression output](evidence/regression-0.8.0.txt).

Persistent paper accounts now retain cash, shares, execution costs, average-cost
P&L, explicit corporate actions and unitized cash-flow-neutral returns. Frozen
rebalances require the same account revision at commit. Atomic idempotent writes,
hash-linked events and compact valuation summaries are checked for concurrency,
tampering, restart and backup recovery. Archived native replay verifies current
and historical receipts, including the original execution-cost model.

The new paper accounting reference passed **52,220 independent checks**, using
50-digit Decimal ledgers and a separate post-cost rebalance equation. Together
with the retained numerical suites, the final executable passed **108,366
independent checks**. Synthetic accounting fixtures establish numerical behavior;
they do not establish executable liquidity or investment performance.
[Decimal reference receipt](evidence/paper-reference.json).

The actual saved IBM daily-data workflow passed **70 checks**, including six
paper receipts and three monitoring evaluations replayed exactly. Independent
Decimal equations agree on cash, equity, costs, deposit-neutral returns and
post-cost allocation. The second actual source receipt causes one automatic
valuation, with no duplicate valuations or fills on repeated ticks. Source
date-only observations and actual receipt availability remain intact.
[Actual-data paper evidence and limitations](PAPER_VALIDATION.md).

Local monitoring persists rules, evaluations, acknowledgement, resolution and
recurrence. It checks drawdown, concentration, quote age, price-source flags,
model acceptance and single-population PSI/KS input drift. Concurrent or obsolete
evaluations cannot clear newer alerts. Auto-mark uses eligible newer saved data;
provider fetching remains a separate operation. A running service or worker is
required for scheduled checks. [Workflow and limits](PAPER_PORTFOLIOS.md).

Browser QA verified creation of an isolated CAD account, a simulated trade with
commission and fixed fee, frozen rebalance preview/commit, persisted positions
and P&L, exact ledger replay, monitoring thresholds, acknowledgement and frozen
evaluation replay. Light/dark views retain orange controls, serif headings,
sans serif body text and custom scrollbars. Validation accounts are isolated
from the user's workspace. Exhaustive accessibility/load testing is not claimed.

Saved market checks were refreshed against the final engine: **2,110 USD-rate**,
**63 eight-currency fixing** and **234 published-curve** comparisons/controls,
with **35, eight and 17 exact replays**, respectively. Available curve validation
passes; the existing CAD/AUD/NZD full free OIS and current SARON coverage limits
remain. Option-surface workflows retain two accepted and six rejected fits.

Final C++ executable SHA256:
`16fe8c07746377a98fe2ce6570fa93a75b32aaafd96f67318e8b36f9035ffbdf`.
The current registry has **54 numerical methods** (52 standalone C++ contracts
and two native HiGHS contracts) and **96 source definitions**. No paid source or
temporary trial was used. Credentials, raw provider responses, private registry
state, books and validation accounts are excluded from the portable release.
The deployed authenticated loopback service, native runtime, monitor heartbeat,
preserved connections and exact served dashboard bytes passed the
[local deployment checks](evidence/deployment-0.8.0.json).

## Retained release 0.7.0 record

**667 regression tests passed with no skips**, including real Docker isolation,
authenticated HTTP, terminal/SDK workflows, dense published grids, negative rates,
explicit EURIBOR projections, source/clock/currency rejection, metadata tampering
and exact archived replay. [Regression output](evidence/regression-0.7.0.txt).

The final executable passed **56,146 independent numerical checks**: 6,901
existing model checks, 32,988 SSVI, 3,272 convex-surface, 3,051 multi-curve and
9,934 eight-currency checks. The last group includes 224,624 individual calendar
dates grouped by month; those dates are not counted again. These numerical
fixtures do not assert complete observed market-data coverage.

**234 published-data comparisons and controls passed**, with 17 exact parent
and dated-price replays. All 171,753 original Eurex S/Z pairs across five
discount and four EURIBOR projection identities passed independent date,
compounding, unit and printed-precision checks. Six non-USD discount/fitted
curves (EUR, GBP, JPY, CHF and separate BoE short/whole GBP fits) and four EURIBOR
projection grids retain their full source knots. QuantLib interpolation and
independent dated cashflow sums agree within the stated tolerances.
[Published-curve evidence](CURVE_VALIDATION.md).

Available curve validation passed; total requested non-USD coverage remains
**incomplete: CAD, AUD and NZD full free OIS curves are missing**. The actual
DTCC transaction report was audited without inventing missing pillars or
contract conventions. A loaded clearing/fitted curve is distinct from an
independently calibrated executable-market quote fit. Market-quote refit risk
requires an actual quote-calibrated parent.

**63 realized-fixing comparisons and controls passed across all eight
currencies**, with eight exact archived replays. This includes precise SARON
history. All 6,903 normalized observations in the largest saved SARON snapshot
match original percentage conversion exactly. Its dates are 1999-06-30 through
2026-11-13, with 14 known administrator correction dates missing. The current
SIX public download returned HTTP 403 from this installation. Neither historical
parity nor a current published CHF curve supplies missing realized fixings.
[Currency evidence](CURRENCY_VALIDATION.md).

The final engine also passed **2,110 saved USD public-market comparisons and
controls**, with 35 exact experiment replays. Retained option-chain surface
workflows were refreshed: two observed-expiry fits accepted, six fits rejected,
with rejected downstream use blocked. The three new free source adapters passed
live ingestion. No paid subscription or temporary trial was used for this work.

Dashboard browser QA verified compact workspace/source tables, CAD defaults,
published EUR curve loading with 22,333 nodes and all four EURIBOR projections,
dated EUR pricing, zero-curve risk, exact replay, collapsed curve/receipt details,
price-first option results, SARON staleness and the partial 4/7 non-USD coverage
badge. Navigation resets the previous page's scroll position. JavaScript syntax
checks passed. Exhaustive accessibility, browser and performance coverage is
not claimed.

Final C++ executable SHA256:
`4f2c486f3926ff08e8c5d8badfeec38b8662823fcd68da988743fa5ba6bdd785`.
The registry contains **51 numerical methods** (49 standalone C++ and two pinned
native HiGHS contracts) and **96 source definitions**. Credentials, books, raw
provider tables and local registry state are excluded from portable releases.
[Exact source roles and boundaries](PUBLISHED_CURVES.md).

## Retained release 0.6.0 record

Eight currency profiles now prepare explicit single-currency C++ rate inputs:
USD, CAD, EUR, GBP, JPY, CHF, AUD and NZD. The dashboard defaults to CAD and
supports supplied quote calibration, dated valuation and saved-parent complete
quote refits. Currency, model-date and knowledge-cutoff checks retain source and
profile lineage for archived replay. [Profiles and exact scope](CURRENCY_RATES.md).

**606 regression tests passed with no skips**, including actual Docker isolation,
all eight currency workflows, authenticated HTTP, SDK/CLI, parent quote refits,
currency/source/clock conflicts and exact archived replay.
[Regression output](evidence/regression-0.6.0.txt).

**56,146 independent checks passed** against the final 0.6.0 executable:
6,901 existing model checks, 32,988 SSVI checks, 3,272 convex-surface checks,
3,051 original dated-rate checks and 9,934 eight-currency checks. The last run
includes 224,624 individual calendar dates, grouped by month; those dates are
not added again to the check total. Synthetic OIS, term and basis comparisons
cover all eight currencies. Actual historical overnight receipts and forward
curve market validation have separate evidence and limits.

Final C++ executable SHA256:
`0d79ad5d8e13a3773bdd0b1bd361d400afb36403a89581b98dfbdbff2d321a43`.
[Current currency references](evidence/currency-rates-reference.json),
[current market evidence](CURRENCY_VALIDATION.md).

All **56 realized-rate comparisons and controls passed across seven currencies**,
with seven saved native experiments replayed exactly. CAD's 169 observed fixing
dates match its Toronto banking calendar across the requested April–December
interval, and compounded CORRA falls inside the official eight-decimal index
rounding bounds. AUD uses the separately identified DBnomics republication of
the exact RBA daily cash-rate series; NZD uses BIS's documented RBNZ OCR series.
Direct AUD/NZD source access failures remain recorded. Automated precise SIX
SARON acquisition remains manual, so the eight-currency market-data report
correctly remains incomplete. Authorized CHF fixing imports are supported.
The final executable also passes **2,110 saved USD public-market checks**, with
35 exact experiment replays. [USD evidence](RATES_VALIDATION.md).

Dashboard QA verified the CAD default, eight currency choices, a clearly labelled
hypothetical CAD curve, dated CAD pricing, complete quote refits and exact replay.
Foreign-index rejection clears the previous price. Switching to EUR changes the
index/day-count/calendar template. Visual inspection and JavaScript syntax checks
passed; exhaustive browser/accessibility/performance coverage is not claimed.
The registry retains 50 numerical methods and has 93 source definitions.

## Retained release 0.5.0 record

**555 regression tests passed with no skips**, including actual Docker isolation,
dated schedules, fixing availability and exact tenor matching, source/parent
integrity, authenticated HTTP, SDK/CLI/pipelines and archived numerical replay.
[Regression output](evidence/regression-0.5.0.txt).

**46,212 independent numerical checks passed** against the final executable:
6,901 existing model comparisons, 32,988 SSVI checks, 3,272 convex-surface checks
and 3,051 dated/multi-curve rates checks. The rates checks compare QuantLib and
independent cashflow calculations, including overnight weighting, business dates,
term/basis calibration and full-refit quote sensitivities. The final C++ executable
SHA256 is `84fb6030fcca13a1de5161b9d1a304f857e05f4a9bc844e466435974b03ee7d1`.
Exact 0.5.0 reference artifacts remain in the
[immutable portable release](../releases/QuantLab2-0.5.0-windows-x64.zip).
Shared evidence filenames are refreshed for the current executable.

**2,110 public-data comparisons and controls passed**, with all 35 saved native
experiments replayed exactly. The run checked 24 Eris SOFR instruments, 510
published cashflows and 115 exact vendor discount nodes. All 25 calibration
inputs reprice with a maximum decimal-rate error of 9.87e-12. The full-refit risk
run retains 25 quote buckets. Realized SOFR compounding falls inside the official
index's endpoint-rounding interval; missing and late required fixings reject.
The production fetch adapters also passed actual ingestion of all three new
sources. [Rates evidence and scope](RATES_VALIDATION.md),
[source-query receipts](LIVE_VALIDATION.md).

Dashboard QA verified public-curve calibration, accepted-curve loading, a dated
swap valuation, archived replay and missing-fixing rejection. A rejected request
clears the previous price. Desktop sidebar scrolling keeps connection setup
reachable. Visual inspection and JavaScript syntax checks passed. This does not
establish exhaustive browser, accessibility or performance coverage.

The registry exposes **50 methods**: 48 standalone C++ contracts and two native
HiGHS contracts through the pinned SciPy adapter. The catalog contains **83
source definitions**. Defined USD SOFR workflows have real public-data checks;
independent term/basis tests use synthetic targets. Separate term-index/basis
quotes and fixing sources must be supplied explicitly. Credentials, local source
tables and books are excluded from portable releases. Historical coverage remains
the accepted reduced capability. [Workflow](RATES_WORKFLOW.md),
[remaining boundaries](MODEL_COVERAGE.md).

## Retained release 0.4.0 record

**487 regression tests passed with no skips**, including actual Docker isolation,
native surface pricing, constrained HiGHS calibration, strict serialized-grid
validation, held-out target isolation, approval-scope enforcement, authenticated
HTTP, pipelines, source-integrity checks and exact archived replay.
[Regression output](evidence/regression-0.4.0.txt).

**43,161 independent numerical checks passed**: 6,901 existing model comparisons,
32,988 SSVI checks and 3,272 convex-surface checks. These include QuantLib/SciPy
prices and implied volatility, density mass/first moments/payoff integrals,
atomic payoff sums, one-sided derivatives, adversarial calendars and solver-limit
rejection. The final C++ executable SHA256 is
`ceaea840dd8a745ef614394b0bc863ab6ac98c24dcf9c8f827b4fb5fe52fee3a`.
The exact 0.4.0 evidence is retained in the
[immutable portable release](../releases/QuantLab2-0.4.0-windows-x64.zip).
The shared reference filenames above describe the current 0.5.0 executable.

Two fresh public chains, BTC with 1,186 contracts and ETH with 864, were received
after selection rules and fitting objectives were frozen. Eight family/mode fits
were retained and reproduced exactly. The flexible observed-expiry fits passed
for both currencies: all training quotes were within bid/ask, with held-out strike
RMSE 0.342917 BTC and 0.387116 ETH half-spreads. Their C++ grids and parent-bound
replays also passed. Whole-expiry interpolation fits remained rejected; they do
not inherit approval from observed-expiry calibration. Rejected SSVI fits also
remain visible. [Detailed market results and scope](SURFACE_VALIDATION.md).

Dashboard QA verified the family/mode controls, real BTC fitting, calibrated-expiry
approval badge, a 35-query C++ grid, archived replay and explicit rejection of an
unapproved maturity. Visual inspection and JavaScript syntax checks passed.
This does not establish exhaustive browser, accessibility or performance coverage.

The registry now exposes **46 methods**: 44 standalone C++ contracts and two
native HiGHS contracts through the pinned SciPy adapter. The catalog remains
80 source definitions. Credentials, local quote chains and books are excluded
from portable releases. Accepted historical coverage limits remain unchanged.

## Retained release 0.3.3 record

**409 regression tests passed**, including live Docker isolation, event review
and correction lineage, exact listing-ID alias overlays, scoped coverage gates,
resource bounds, immutable input/policy replay and optional-source fixtures.
All **6,901 independent numerical comparisons passed** against the rebuilt C++
engine, SHA256 `6bb9cdb55ea10f485802d3570b8a755f17db22171749b4166270d95dda4dc769`.
[Retained regression](evidence/regression-0.3.3.txt). The executable and reference
results in this subsection describe the retained 0.3.3 release.

All twelve listing queries and six paired views now pass. Official Meta/Twitter
event reconciliation and five historical overlays reproduce from archived code
and source evidence. The actual incomplete master bundle correctly stays blocked
at the coverage gate and reproduces that decision. Global security history,
terminal outcomes and original publication vintages remain unverified.
[Coverage evidence and blocker](HISTORICAL_COVERAGE.md).

Scope update, December 6, 2026: these historical-data limits are accepted product
capability boundaries, removed from the open development gaps. The recorded
validation results and coverage safeguards are unchanged. Current surface
delivery and remaining boundaries are tracked in [OPEN_GAPS.md](OPEN_GAPS.md).

The inventory is 42 methods and 80 source definitions, including four optional
Sharadar tables with fixture-only validation. No paid account or request was made.
Dashboard checks verified the six pairs, real FB alias resolution, evidence
replay and blocked coverage. Native file-picker automation timed out, so that
specific upload step remains unverified; HTTP and CLI import tests passed.
The portable extraction check additionally exercises event import/replay and
rejection of an incomplete coverage bundle.

## Retained release 0.3.2 record

**345 tests passed with live Docker checks enabled**, with no skips. The suite
adds listing-schema/error preservation, receipt timing, conflict quarantine,
normalization lineage, historical cutoffs, frozen archived replay, resource
budgets, HTTP paging and provider-attempt limits.
[Full regression record](evidence/regression-0.3.2.txt).

The rebuilt standalone C++ engine SHA256 is
`1bc978ba9f560b26bc950b56fda01b4d06302de262c5b1201dde8ccb46d62fa8`.
All **6,901 independent reference checks passed** again against this executable.
[Current reference evidence](evidence/reference-validation-0.3.2.json).
The numerical model inventory remains 42 methods, and the source catalog now
has 76 entries. This update adds historical reference-data controls rather than
new numerical contracts.

The real 2019 listing subset has 8,416 active episodes, 3,588 delisted episodes
and 422 quarantined observations. Saved views and blocked historical cutoffs
reproduce exactly. Browser checks verified creation, paging, quarantine and
replay. The six-date query grid remains incomplete: five valid CSV responses
and seven rejected JSON responses produce one available date pair. Full
historical identity and original-vintage coverage remain unverified.
[Evidence and remaining work](HISTORICAL_COVERAGE.md).

The portable bundle is byte-verified and checked from a new extraction with
`python scripts/smoke_release.py releases/QuantLab2-0.3.2-windows-x64.zip`.
Extraction checks include historical listing fixtures, archived universe replay
and rejection of a cutoff that predates receipt. Credentials, user data and
books remain excluded.

## Retained release 0.3.1 record

**259 tests passed with live Docker checks enabled**, including numerical models,
data integrity, required/optional credentials, immutable snapshots, typed SEC
revision identity, real loopback authentication, exact archived replay, bound
option calibration, durable queue lease races, result/resource limits and actual
container network/filesystem/timeout/output isolation. No test was skipped in
this final run. [Test record](evidence/regression-0.3.1.txt).

**6,901 independent reference checks passed** against QuantLib 1.44, NumPy 2.5.4
and SciPy 1.18.1. They cover five day counts, NYSE dates, rolling/schedules, BSM
prices and Greeks, Black/Bachelier, SABR, Heston, explicit curves/bonds/swaps,
covariance/regression/HAC/risk, constrained QP and native HiGHS CVaR.
[Versioned reference evidence](evidence/reference-validation-0.3.1.json).

The final standalone C++ engine SHA256 is
`fcf8b1f9ac8d2907a779017f020973602a210e3e4502c958eaa372e68a15fe0e`.
The model registry exposes 42 methods: 41 standalone C++ contracts and one
native C++ HiGHS contract through the pinned Python/SciPy adapter. HiGHS receipts
identify both adapter and native extension; replay refuses a changed runtime.

The 75-entry catalog has **26 successful live API queries**, including FRED,
ALFRED, Census, BEA, SEC submissions/typed facts, SOFR, ECB, Nasdaq current
directories and Deribit. Specific queries, counts, timestamps and remaining
blocks are in [LIVE_VALIDATION.md](LIVE_VALIDATION.md). A successful query does
not validate all history, dataset products or subscription tiers.

Seven preselected SABR expiries passed the configured train/holdout criteria.
The joint Heston fit converged numerically but failed the current snapshot's
training-spread RMSE limit; its rejection is retained and blocks downstream
acceptance. All eight saved fits reproduce exactly, including source hashes.
Independent planted Heston calibration targets from QuantLib recover their
parameters within the documented tolerances. Model validity and market fit
acceptance remain separate from API transport success.

Browser checks verified 42 models/75 sources, dates, an actual isolated Python
result, background job completion, native HiGHS allocation and exact replay.
Windows x64 portable extraction is separately checked by
`python scripts/smoke_release.py releases/QuantLab2-0.3.1-windows-x64.zip`.
Credentials, local registry/raw data and books are excluded from the bundle.

To repeat reference checks, install the pinned solver requirements and QuantLib
1.44 into `.validation-deps`, then run `python scripts/validate_reference.py`.
To include real containers in regression, set `QUANTLAB_DOCKER_TEST=1` and run
`scripts/verify.ps1`. The pinned Docker image must already be present.

These tests are finite implementation/control evidence, not an independent
institutional model, security or operational approval. Licensed historical
universe/corporate-action coverage and full production gates remain explicit.

## Retained historical 0.2 record

Release 0.2 passes **133 tests**: 86 focused numerical/model tests, 13 data-integrity
tests, 12 connector tests and 22 platform/workflow integration tests. The original
46-test release remains retained as the separate 0.1 portable bundle.

## Numerical engine

The original 20 numerical tests remain supported. They include analytical pricing
benchmarks and parity, dividend Greeks, deterministic limits, implied-volatility
round trips, American exercise, antithetic Monte Carlo uncertainty, exact empirical
tail-mass integration, known minimum-variance/risk-parity allocations, rank-deficient
covariance behavior, regression/rank correlations, lagged execution accounting,
event-study cumulative-return covariance, and walk-forward training/test separation.
The tests check known quantities and causality rather than profitable performance.

The expanded library exposes 35 callable methods. New checks cover curve quote
repricing, negative-rate forward options, bond yield/key-rate differences, swap
parity, SABR limits, three published Alan Lewis Heston prices, deterministic
variance limits, American PDE exercise inequalities/CRR comparison and numerical
failure diagnostics, and exact piecewise credit/default/CDS accrual integrals.

Estimation checks include independent HAC sandwich calculations, pivoted-QR
coefficient/scaling recovery, sample/EWMA/OAS references, PCA reconstruction,
GARCH recursion/likelihood improvement and explicit local nonconvergence, normal
tail/component-risk additivity, filtered historical recursion, Kalman hand values
and prefix causality, ADF calibrated critical values/independent regression, and
exact AR1-to-OU mappings and invalid conversions.

Portfolio/research checks verify constrained known solutions and infeasibility,
Black-Litterman Bayesian updates, HRP allocations, multi-asset self-financing fee
equations, delayed signals, drifting holdings, absorbing total losses, future-prefix
invariance, purged labels/embargo, PSR/DSR reference formulas, seeded block bootstrap,
multiple-test adjusted p-values, Brinson reconciliation, optimal-execution Euler
conditions, and VaR coverage/independence likelihoods including sparse boundaries.

The Windows release uses a static MSVC runtime (`/MT`). Dependency inspection of
`build/quantlab-core.exe` found only `KERNEL32.dll`. Engine SHA-256:

`bca6b852a3e36f1fc610877cacc77f5ac5ecff3d84416fe6c4791db297b5e183`

## Local platform

Integration tests exercise SQLite persistence, blob/receipt integrity failures,
atomic concurrent snapshot publication, Windows DPAPI encryption and secret-free
connection metadata, entitlement checks including free public sources, ingestion
provenance, timezone-normalized duplicate detection, historical cutoff filtering,
dataset-bound C++ research, identity-aware reproduction, and backup/restore of a
registry plus its data blobs followed by successful experiment reproduction.

The 0.2 integration checks additionally exercise all 35 catalog templates and
strict parameter whitelists; model pipelines with resolved previous-step inputs;
partial failure/nonconvergence gates; exact executable and full-contract replay
despite simulated current-engine/contract changes; and corruption rejection before
archived execution. Backups now include those archived engines.

Data tests check historical revision selection, independent publication/receipt
clocks, cross-entity feature joins, signed macro levels, explicit period-label
semantics, multi-symbol column ordering and no-fill intersections, and dependency
publication propagation for split/dividend wealth transformations. No authoritative
calendar, complete corporate-action feed or delisted universe is inferred.

HTTP tests use a real loopback server: unauthenticated requests fail, wrong Host
and cross-origin writes fail, a one-use launch ticket establishes an HttpOnly
session cookie, and an authenticated calculation persists a retrievable receipt.
These are targeted controls, not an independent security audit or penetration test.

## Data adapters

The catalog contains 70 entries. 35 endpoint-specific adapters have normalization
fixtures; a separate generic HTTPS REST connector supports explicit configuration.
Fixtures validate representative schemas, credential redaction, source access
states, partial candles, vintage metadata, and private-address/redirect defenses.
They do not establish provider uptime or every subscription tier's access.

A direct live request during the earlier 0.1 validation on this date to Kraken's
public OHLC endpoint succeeded:
720 completed daily XBT/USD price records, from 2024-12-15 through 2026-12-04,
with the unfinished candle excluded. Publication times remain unknown. No private
API keys were used. Further provider-by-provider live outcomes are recorded in
[DATA_SOURCES.md](DATA_SOURCES.md).

## Dashboard

Verified in the actual in-app Chromium browser against the local service:

- Authenticated dashboard loads the real engine/catalog/registry state.
- Black-Scholes default call returns 10.450583572185565 and records its receipt.
- Explicitly simulated tutorial prices load; the SMA backtest returns an equity
  chart, trading costs, diagnostics, and stored output.
- FRED setup displays a required masked free-tier API-key field and entitlement
  checkboxes; skipping leaves the connection unconfigured.
- Event study runs through the advanced JSON form and reproduces successfully.
- Walk-forward validation accepts a stored dataset without conflicting arrays.
- Result-grid overflow was fixed and rechecked; at a 1090 CSS-pixel viewport the
  document's content width equals its viewport width.
- The 0.2 Model library loads model categories, accepted-field contracts, explicit
  assumptions and hypothetical templates from the authenticated service.
- Heston returns approximately 16.070154917 for the supplied published-reference
  parameters; American PDE pricing returns approximately 6.087513 with successful
  solver/mesh/domain checks. Archived reproduction succeeds through the dashboard.
- A stored simulated dataset can feed covariance estimation, and dataset quality
  diagnostics display its real timestamp/publication coverage.
- A two-step covariance-to-constrained-allocation pipeline completes through the
  dashboard and saves its workflow and individual experiment receipts.

JavaScript syntax checks pass. This is functional desktop-browser QA; it does not
establish exhaustive accessibility, mobile-browser, load, or visual acceptance.

## Deferred iOS acceptance gate

SwiftUI client source, XcodeGen project configuration, and plist exist. Plist parsing
and source-level API review pass. Keychain token storage, HTTPS requirements, and
refusal of HTTP redirects are implemented in source. No Mac/Xcode is connected:
the app has not been compiled, signed, simulator-tested, or device-tested.
Do not interpret this source delivery as a ready-to-install iOS app.

## Release and remaining limits

The portable bundle includes source, dashboard, catalog, tests, documentation,
iOS source, and the Windows C++ engine. Packaging verifies ZIP CRCs and every
included file's SHA-256. User state, credentials, live snapshots, and books are
excluded. Python must already be installed; run from the extracted folder.

Remaining institutional gates include calibrated/convention-complete market
models and calendar conventions,
general exposure/execution constraints, nested full research-protocol automation,
isolated user code, SQL/lakehouse/feature stores, imagery/NLP workflows,
distributed scheduling/monitoring, collaboration, external identity/tenant controls and
independent operational/model review. Exact current model boundaries and the
current priorities are in [OPEN_GAPS.md](OPEN_GAPS.md),
[MODEL_COVERAGE.md](MODEL_COVERAGE.md) and
[DELIVERY_TARGETS.md](DELIVERY_TARGETS.md).
