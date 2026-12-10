# Current scope and model-gap status

This document summarizes QuantLab2's current v2.11.1 capability baseline,
remaining open items, and accepted scope boundaries. For tracked defects in
shipped features, see [KNOWN_ISSUES.md](KNOWN_ISSUES.md); for day-to-day
operating limits, see [manuals/LIMITATIONS.md](manuals/LIMITATIONS.md); and for
the fixed completion criteria against the original architecture plan, see
[DELIVERY_CONTRACT.md](DELIVERY_CONTRACT.md).

## Current status (QuantLab2 v2.11.1)

QuantLab2 v2.11.1 ships as a self-contained, local single-user Windows research
workstation across native desktop (`QuantLab2.exe`), terminal CLI (`python -m
quantlab`), background alerting (`quantlab-listener.exe`), and Python SDK over a
shared immutable state store:

- **Native C++20 compute core (`quantlab-core.exe`)**: Linked against **Eigen
  3.4**, **Boost.Math 1.87**, **TA-Lib 0.6.4**, **OpenCV 4.12 C++**, **LightGBM
  4.7**, and **ONNX Runtime 1.32**, with OpenMP threading and DirectCompute GPU
  shaders. Only `cvar_optimize` and `convex_calibrate` use pinned HiGHS through
  the solver adapter.
- **Shipped registry, studies, and documentation**: **60 quantitative methods**,
  **140 catalog source entries**, **116 CLI commands**, **8 bundled real-data
  case studies** (5 supported out of sample, 3 not), and **7 PDF manuals**.
- **Visual Research canvas**: Supports up to **100 nodes**, **500 edges**, and
  **4 MiB** finite JSON with strict color-coded typed ports (`Table`, `Series`,
  `OHLCV`, `Float`, `Int`, `Bool`, `Text`, `Array`, `Image`, `Model`, `Plot`,
  `Signal`, `Object`), Interactive Display nodes, Typed Data/Variable nodes, and
  in-node sliders wired to typed parameter ports.
- **Listeners studio (`quantlab-listener.exe`)**: Evaluates scheduled node
  graphs across two notification types—**Metric Notification** (value/range
  thresholds) and **Signal Notification** (`Bullish` / `Bearish` / `Hold`)—and
  dispatches native C++20 WinRT Windows Toast notifications
  (`QuantLab2.Desktop`, never PowerShell), with optional Windows sign-in startup
  configurable during installation or in Setup/Listeners.

### Active open items and accepted boundaries in v2.11.1

- **Historical security-master data (accepted limitation):** Removed from open
  development gaps by user decision. QuantLab2 retains bounded listing queries,
  saved snapshots, reviewed event evidence, and licensed/reviewed import and
  replay tools; market-wide survivor-free history and original publication
  vintages are outside free-data scope. See
  [HISTORICAL_COVERAGE.md](HISTORICAL_COVERAGE.md). Data-level integrity and
  unsupported-coverage gates remain enforced.
- **Rates-data coverage (accepted free-only limits):** Following the 0.11.1 and
  0.11.2 repairs ([RATES_DATA_REPAIR.md](RATES_DATA_REPAIR.md)), all 14
  historical SARON administrator corrections are supplied and the public
  vendor-modelled CAD CORRA discount curve is connected for personal research.
  Automated acquisition of a current complete realized SARON fixing series and
  free full AUD AONIA / NZD NZIONA OIS discount curves remain accepted
  limitations under free-only scope; calculations missing required fixings or
  curve pillars continue to reject cleanly.
- **External source continuity (watch item):** Eris announced retirement of its
  anonymous public file/FTP endpoints effective January 1, 2027
  ([Eris primary notice](https://erisfutures.com/news/action-required-changes-erisfuturescom-and-eris-public-ftp-effective-january-1-2027)).
  Replacement registered transport remains unvalidated, while previously frozen
  receipts remain replayable
  ([PUBLISHED_CURVES.md#source-rights-and-continuity](PUBLISHED_CURVES.md#source-rights-and-continuity)).
- **Explicitly separate expansions:** Live broker order routing, institutional
  multi-user deployment (external MFA, RBAC, tenant isolation, TLS hosting),
  stochastic scenario-tree control, integer/fixed-fee portfolio optimization,
  cross-currency swaps, derivative collateral/XVA, and deferred iOS delivery
  remain outside local workstation scope.

---

## Historical delivery archive (v0.4–v0.11)

The sections below are preserved as an immutable historical record of how
individual analytical and operational capabilities were delivered prior to v2.x,
along with the data limits observed at each milestone. Where later patches
superseded an earlier gap—most notably the 0.11.1 SARON historical corrections
and 0.11.2 public CAD CORRA curve—that progression is noted explicitly so these
historical entries never contradict current v2.11.1 behavior.

### Delivered in 0.11: committed-ledger FX money attribution

Release 0.11 added a native bridge that walks every committed single-currency
paper revision between paired receipts and decomposes trades, external flows,
fees, income, splits, and price marks into local, FX, and interaction P&L plus
signed local event categories. Converted funding flows are excluded from P&L so
account and checkpoint totals reconcile ending wealth exactly to starting wealth
plus net external flows.

Seven existing no-key Bank of Canada indicative daily series supplied common
observed dates on or before each checkpoint within a bounded carry lag, using a
single retrospective knowledge cutoff, preserving later-availability flags, and
verifying the full paper and FX lineage through archived replay. The bridge
operated without executing conversions, routing orders, or computing
reporting-currency time-weighted returns, bounded to 20 accounts, 500 total
stages, and 20,000 shadow events. At 0.11.0, the registry held 58 methods and 96
scoped source definitions, and benchmark/regulatory attribution, linked TWR,
intraday FX execution, FX swaps/basis, collateral, XVA, and multi-currency
settlement remained separate. See
[FX_LEDGER_ATTRIBUTION.md](FX_LEDGER_ATTRIBUTION.md) and
[FX_LEDGER_VALIDATION.md](FX_LEDGER_VALIDATION.md).

### Delivered in 0.10: deterministic multi-period planning

Release 0.10 introduced a native certainty-equivalent planner projecting 1–8
dated decision intervals across 1–12 ordered assets in one fractional,
long-only, zero-fixed-fee paper account with nonnegative cash. Declared return
and covariance forecasts, proportional transaction costs, cash floors and known
cash flows, fixed initial-NAV holding/turnover/linear limits, and financial/KKT
acceptance checks produced an immutable plan; only its accepted first rebalance
could advance to a separate frozen preview and paper commit guarded by account
revision, source age, same-day validity, and expiry.

Projected later trades, cash flows, and returns remained planning assumptions
rather than scheduled orders or provider fetches, and the sum of stage
covariance penalties served as a risk proxy rather than terminal wealth variance
or a predictive guarantee. Forecast, source, paper, and native dependencies
remained replayable. At 0.10.0, the registry held 57 methods and 96 source
definitions; stochastic scenario trees, contingent controls, integer/fixed-fee
optimization, multi-currency trading, derivative margin, and external operations
remained separate. See [PORTFOLIO_PLANNING.md](PORTFOLIO_PLANNING.md) and
[VALIDATION.md](VALIDATION.md).

### Delivered in 0.9: spot-FX consolidation and fixed-holding attribution

Release 0.9 enabled reporting-currency consolidation across existing
single-currency paper accounts (defaulting to CAD across eight supported
currencies). C++ routines converted cash and positions, reconciled exposures,
computed proportional FX sensitivities, and evaluated declared hypothetical FX
stresses, while strict paired-receipt attribution separated local-price, FX, and
interaction P&L whenever quantities and cash remained unchanged between marks.

Seven no-key Bank of Canada daily series provided indicative CAD-pivot rates
under common-date, time/age eligibility, positivity, and frozen-lineage gates,
reading saved inputs on run/replay and reserving network calls for explicit
refresh. No FX trades, cash conversions, executable quotes, or original
historical publication vintages were claimed. At 0.9.0, the registry held 56
methods and 96 source definitions; FX forwards/basis, cross-currency swaps,
collateral/XVA, transaction-aware FX attribution, and hedge execution remained
separate. See [FX_PORTFOLIOS.md](FX_PORTFOLIOS.md) and
[VALIDATION.md](VALIDATION.md).

### Delivered in 0.8: paper portfolios and local monitoring

Release 0.8 delivered persistent long-only cash/share accounts with native
average-cost P&L attribution, unitized external flows, dated valuation history,
and frozen post-cost rebalances across the UI, CLI, SDK, and authenticated API.
Native C++ handled accounting, order sizing, and health statistics over atomic
revisions, idempotent requests, source bindings, and hash-chained receipts.

Local monitoring tracked account drawdown, concentration, manual/stale prices,
and model/data-health checks, persisting alerts and evaluation evidence where
acknowledgement recorded review without clearing the underlying condition.
Automatic marks consumed newer eligible saved snapshots only while the local
worker remained active, generating neither outbound provider polling nor broker
orders. At 0.8.0, the registry held 54 methods and 96 source definitions;
multi-currency margin books, derivative collateral, live execution, tax-lot
reconciliation, distributed alerting, and institutional approval remained
separate. See [PAPER_PORTFOLIOS.md](PAPER_PORTFOLIOS.md) and
[VALIDATION.md](VALIDATION.md).

### Delivered in 0.7: published curve loading and exact SARON history

Release 0.7 (51 numerical contracts, 96 catalog entries) introduced C++
`published_rates_curve` to retain full grids without downsampling while
performing continuous zero conversion, log-discount interpolation, and a
declared frozen-curve roll. Free Eurex snapshots supplied USD SOFR, EUR ESTR,
GBP SONIA, JPY TONA, and CHF SARON discount curves plus four separate EURIBOR
projection identities, alongside separate Bank of England short and whole fitted
SONIA OIS curves. Loaded curves enabled dated valuation and zero-curve risk,
kept strictly distinct from par-quote calibration and quote-refit risk.

Eight currency profiles, CAD defaults, same-currency dated parents, fixing
identity/cutoff checks, supplied-instrument calibration, compact UI tables, and
exact archived replay remained intact alongside the preserved 0.6 archive. See
[PUBLISHED_CURVES.md](PUBLISHED_CURVES.md), [CURRENCY_RATES.md](CURRENCY_RATES.md),
[RATES_WORKFLOW.md](RATES_WORKFLOW.md), and [VALIDATION.md](VALIDATION.md).

#### Historical 0.7 rates-data snapshot (partially superseded by 0.11.1–0.11.2)

- **SARON fixing coverage at 0.7:** The exact SNB `zirepo/D0(H0)` secondary
  series was ingested at supplied precision (6,903 observations from June 30,
  1999 through November 13, 2026), distinct from SNB's rounded monetary-policy
  table. At 0.7 it lacked 14 known administrator correction dates; **all 14
  historical corrections were subsequently supplied in 0.11.1** from SIX's
  official correction notice ([RATES_DATA_REPAIR.md](RATES_DATA_REPAIR.md)).
  Automated current closing-fixing acquisition from SIX remains an accepted
  free-data boundary, and published CHF discount factors never substitute for
  missing realized fixings
  ([CURRENCY_RATES.md#saron-historical-coverage-in-07](CURRENCY_RATES.md#saron-historical-coverage-in-07)).
- **Free CAD / AUD / NZD OIS audit at 0.7:** Under free-only scope, no complete
  free published curve was available at 0.7 because official fixings,
  government-bond yields, sparse futures, and BKBM swaps do not form a full OIS
  discount curve. Auditing the December 4, 2026 DTCC public report found 477
  CAD, 28 AUD, and 8 NZD same-currency OIS rows (narrowing to 87, 19, and 4
  after filtering for recent non-package new trades), which remained
  unreconciled candidates lacking full maturities and collateral/cashflow
  conventions; LCH automation restrictions and masked Chatham fields also
  blocked integration ([PUBLISHED_CURVES.md](PUBLISHED_CURVES.md)). **In
  0.11.2, a public no-key CAD CORRA vendor-modelled curve was connected for
  personal research**, while free full AUD AONIA and NZD NZIONA OIS curves
  remain accepted boundaries without relying on temporary trials.

### Retained delivery (0.5): dated multicurve rates and fixing-aware instruments

Release 0.5 delivered USD OIS, term-floating, and basis swap modeling through
four standalone C++ methods (`overnight_coupon`, `multicurve_swap`,
`multicurve_bootstrap`, and `multicurve_quote_risk`) with dated schedules,
payment lags, overnight observation conventions, required-fixing availability
checks, and complete dependent-curve quote refits across CLI, SDK, API,
pipelines, and the **Rates** view.

Free Eris SOFR model data and official NYFed fixings/index were bound to exact
snapshots with receipt-time availability and archived replay, complemented by
typed user term-fixing imports and masked custom REST connectors. At 0.5.0, the
registry recorded 50 methods (48 standalone C++ and two pinned native HiGHS
contracts), 83 source definitions, 555 tests, 46,212 independent checks, and
2,110 public SOFR validation checks with 35 exact replays (term and basis
reference checks used synthetic targets without certifying live paid market
feeds). See [MULTICURVE_RATES.md](MULTICURVE_RATES.md),
[RATES_WORKFLOW.md](RATES_WORKFLOW.md), [RATES_VALIDATION.md](RATES_VALIDATION.md),
and [examples/multicurve_pipeline.json](../examples/multicurve_pipeline.json).

### Retained delivery (0.4): globally controlled volatility surfaces

Release 0.4.0 introduced two volatility-surface families with global static
arbitrage controls, explicit maturity policies, and empirical acceptance gates:

- **Native C++ modified-power-law SSVI** calibration and evaluation enforcing
  sufficient all-strike butterfly and calendar conditions, monotone total
  variance curves, density diagnostics, and analytic Greeks.
- **Native HiGHS flexible normalized-call grid calibration** paired with C++
  evaluation over shared strike knots, convex decreasing calls, and ordered
  expiry rows implying nonnegative mean-one atomic distributions, global
  calendar ordering, explicit finite support, and one-sided Greeks.

Holdout targets never influenced fitted knots, expiry nodes, or optimizer
starts, and raw snapshots, selector rules, solver identities, and diagnostics
remained archived for replay. Fresh BTC and ETH observed-expiry flexible fits
passed strike-holdout gates strictly at calibrated maturities, while failed
whole-expiry interpolation checks and rejected shared-shape SSVI fits stayed
blocked rather than loosening thresholds. The 0.4 validation record captured 487
regression tests, 43,161 independent checks, and all eight accepted/rejected
market runs. See [SURFACES.md](SURFACES.md),
[CONVEX_SURFACES.md](CONVEX_SURFACES.md),
[SURFACE_VALIDATION.md](SURFACE_VALIDATION.md), and
[VALIDATION.md](VALIDATION.md).

#### Why per-slice smile checks were insufficient (historical motivation)

Before 0.4, independent per-expiry smile checks could miss calendar arbitrage.
For example, under forward 100, discount 1, beta 1, and zero `rho`/`nu`, a
six-month flat SABR smile at 40% priced an ATM call at `11.24629160`, whereas a
one-year flat smile at 15% priced the ATM call at `5.97852881`. Both smiles
passed individual strike checks even though the stitched calendar spread was
`-5.26776279`. The surface validators introduced in 0.4 reject inverted total
variance and decreasing normalized calendar calls (without implying that a
consistently specified Heston model suffers from that stitching defect).

## Remaining long-term boundaries

Stochastic volatility-surface hedge dynamics, smooth flexible smile extensions,
additional asset/quote conventions, and unseen-expiry predictive accuracy each
require separate modeling and empirical validation. Additional rates legal
conventions, cross-currency instruments, and XVA remain outside the delivered
single-currency rates workflows. Broader platform boundaries are cataloged in
[MODEL_COVERAGE.md](MODEL_COVERAGE.md) and
[DELIVERY_TARGETS.md](DELIVERY_TARGETS.md); historical security-master coverage
remains an accepted reduced scope, and iOS delivery remains deferred.
