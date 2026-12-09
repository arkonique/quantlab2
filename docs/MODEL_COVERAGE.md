# QuantLab2 model coverage and institutional gaps

For current readiness and source limits, use the [limitations manual](manuals/LIMITATIONS.md).
The current registry contains 58 models and 98 source definitions. Historical
release paragraphs below retain their original context; CAD's public CORRA model
curve and fourteen SARON corrections were delivered later, as recorded in the
[rates repair](RATES_DATA_REPAIR.md).

The research-depth release expands the numerical library and its data/workflow
controls. It is a research workstation with independently checked numerical
building blocks. Neither model count nor passing tests establish independent
model approval, live trading performance or production operations.

## Implemented model families

| Discipline | Callable models | Material boundaries |
|---|---|---|
| Vanilla derivatives | `pricing`, `implied_vol`, `binomial`, `monte_carlo` | Flat-rate GBM, European terminal simulation, CRR exercise; no generic exotic payoff engine |
| Volatility and PDE | `option_models`, `sabr`, `heston`, `finite_difference` | Black76/Bachelier, supplied SABR/Heston parameters, European Heston integration, monotone implicit vanilla PDE with American PSOR; mesh/domain acceptance is reported, not assumed |
| Legacy rates and bonds | `rates_curve`, `bond`, `swap` | Explicit settlement-relative times/accruals, deposit/par-swap bootstrap and optional supplied projection curve; these original methods retain their narrower contracts |
| Dated multicurve rates | `overnight_coupon`, `multicurve_swap`, `multicurve_bootstrap`, `multicurve_quote_risk` | USD/CAD/EUR/GBP/JPY/CHF/AUD/NZD single-currency fixed/term/overnight templates, fixing cutoffs, OIS and ordered projection/basis calibration, separate curve shifts and full quote-refit PV01; quote-refit risk requires actual calibration instruments; free published grids cover USD/EUR/GBP/JPY/CHF separately, with CAD/AUD/NZD full free OIS data unresolved and cross-currency derivatives/FX basis/XVA outside scope |
| Published curve loading | `published_rates_curve` | Full source discount grids or explicit continuous zeros, C++ conversion/interpolation/frozen roll, same-currency dated parents and zero-curve risk; loaded acceptance is not market-par fit approval, and does not authorize quote-refit risk |
| Credit | `credit_survival` | Piecewise hazard survival, defaultable cashflows, recovery/default-premium integrals; no ISDA convention certification, CVA/DVA/FVA or wrong-way risk |
| Estimation | `factor`, `factor_model`, `covariance_model` | Single-factor OLS; pivoted-QR multifactor regression with Newey-West inference; sample/EWMA/OAS covariance and PCA; no automatic economic-factor alignment or cluster-robust panel inference |
| Conditional risk | `risk`, `risk_model`, `garch` | Historical tails, Gaussian/component and filtered historical risk, explicit stress scenarios, stationary Gaussian GARCH(1,1) filtering/QMLE; no regulatory capital approval or full-revaluation derivative portfolio aggregation |
| Allocation | `portfolio`, `portfolio_optimize`, `black_litterman`, `hrp` | Long-only baseline allocations; box/minimum-return convex optimization with residuals; Gaussian views and single-link HRP; quadratic holding regularization is not a hard turnover cap |
| Time series | `kalman_filter`, `stationarity`, `ou_model` | Local-level Kalman/RTS, ADF with verified MacKinnon calibration and optional AIC lags, exact-transition scalar OU estimation; a smoother is explicitly future-using and ADF is not a cointegration test |
| Strategy simulation | `backtest`, `walk_forward`, `multi_asset_backtest` | Lagged SMA research and rolling holdouts; drifting multi-asset holdings, cash, explicit publication indices and post-fee target solving; fixed bps fees, no order-book/volume/borrow/fill model |
| Inference | `event_study`, `purged_cv`, `performance`, `multiple_testing` | AAR/CAR, interval-aware CV splitting, block bootstrap/PSR/DSR, BH/BY/Holm corrections; statistical assumptions and incomplete research histories remain limitations |
| Risk validation | `risk_backtest` | Ex-ante one-period VaR exception analysis with coverage/independence diagnostics; forecasts must already be correctly aligned; no ES validation claim |
| Attribution/execution | `attribution`, `execution_model` | Single-period Brinson-Fachler reconciliation, supplied square-root impact assumptions and discrete Almgren-Chriss liquidation schedules; no fitted venue execution model or broker routing |
| Market calibration | `sabr_calibrate`, `heston_calibrate` | Bounded multi-start bid/ask loss, explicit holdouts, local conditioning, pricing/fit/grid-arbitrage gates; current Deribit inverse-option normalization |
| Smooth volatility surface | `ssvi_surface`, `ssvi_calibrate` | Modified-power-law SSVI with all-strike butterfly/calendar sufficient conditions, monotone variance term curve, explicit tail policies and analytic Greeks; a shared shape can reject real quote bands |
| Flexible option-price surface | `convex_surface`, `convex_calibrate` | Native HiGHS constrained common-strike call grids with global convexity/calendar control, training-only construction and strict holdout gates; C++ pricing from an atomic bounded-support distribution, with one-sided Greeks |
| Signed constrained allocation | `constrained_portfolio`, `cvar_optimize` | General linear bands, net budget, gross leverage, hard L1 turnover and costs; custom convex QP with residuals and native HiGHS CVaR with KKT checks; no stochastic scenario-tree policy |
| Nested research | `nested_research` | Training-only transforms and ridge candidate selection in purged forward inner/outer folds with complete logs; explicit feature availability and label maturity; no unrestricted automatic strategy discovery |
| Capacity and actions | `execution_backtest` | Lagged long-only cash/share replay, participation limits, carried orders, explicit splits/dividends, stale/halt masks and costs; daily retrospective volume, no venue L2 reconstruction or borrow book |
| Full scenario valuation | `portfolio_revalue` | Position-level supported-model repricing and PnL aggregation under explicit spot/rate/volatility/hazard shocks; no regulatory XVA or legal netting implementation |
| Persistent paper portfolios | `paper_portfolio`, `paper_rebalance` | Long-only single-currency cash/share accounts, raw prices, average-cost P&L, unitized flows/returns, explicit actions and post-cost frozen rebalances; no live orders, leverage, implicit FX, derivative margin or tax-lot accounting |
| Local health monitoring | `paper_monitor` | Native drawdown/concentration/quote-age and PSI/KS input diagnostics with persisted local rules/alerts and frozen evaluations; heuristic input checks do not prove predictive stability or approve a model for trading |
| Cash/share FX reporting | `currency_consolidation`, `fx_attribution` | CAD-pivot spot conversion, cash/position currency exposures, proportional FX stress and strict unchanged-holding local/FX/interaction attribution; no FX trade ledger, forwards/basis, cross-currency swaps, collateral or XVA |
| Ledger FX money bridge | `fx_ledger_attribution` | Every committed cash/share revision, converted funding excluded from P&L, signed local/FX/interaction/category totals and retrospective common-date daily FX lineage; no reporting-currency TWR, intraday FX path, settlement conversion or GIPS-compliance claim |
| Multi-period portfolio planning | `multi_period_portfolio` | Deterministic certainty-equivalent cash/share planning, declared interval means/covariances/flows, proportional costs, fixed initial-NAV limits and accepted first-step paper preview/commit; no stochastic scenario tree, integer/fixed-fee optimizer, future order schedule or margin book |

Machine-readable contracts are in `data/methods/` and `quantlab.native.definitions()`;
the original ten contracts are defined in the Python registry. Every exposed
quantitative model executes the standalone C++ engine except `cvar_optimize` and
`convex_calibrate`, which use native C++ HiGHS through a pinned SciPy adapter.
The registry exposes 60 methods: 58 standalone C++ contracts and those two solver
contracts. The 140 source catalog entries record individual adapter states. Python prepares data,
dated conventions and contracts, resolves workflows, serves interfaces and
persists evidence. User scripts run separately in bounded Docker containers.

## Controls that accompany these methods

- Unknown parameter names fail instead of silently selecting defaults.
- Numerical nonconvergence is explicit. Pipelines stop downstream consumption of
  failed convergence/eigensolver flags and retain partial workflow receipts.
- Standalone runs archive exact executable bytes and the model contract. HiGHS
  runs archive the loaded adapter and record the pinned native runtime identity.
- Dataset hashes, column order, timestamps, transformation identity and resolved
  parameters are preserved. A pipeline result refers to every saved step.
- Economic publication and system receipt are different clocks. Unknown publication
  times are excluded by historical queries. Revisions are selected by visibility.
- Exact timestamp intersections do not infer exchange holidays or fill prices.
- Split/dividend transformations require explicit raw-price conventions and carry
  conservative dependency publication times; re-adjusting derived data is blocked.
- Raw indexed-array simulations remain explicit input contracts. They do not prove
  that the caller built features or a historical universe without leakage.

## Committed-ledger FX P&L bridge delivered in 0.11

`fx_ledger_attribution` binds paired paper receipts and verifies every committed
intermediate revision, native event prefix and sealed valuation checkpoint.
C++ shadow replay handles fills, funding, fees, dividends, interest, splits and
boundary marks. Converted flows are excluded from P&L; local, FX and interaction
terms and signed local categories reconcile the full money bridge.

Daily indicative FX uses the latest common observed date on or before each
checkpoint UTC day with an explicit carry lag. Availability is checked at one
retrospective reporting cutoff; original historical vintages, linked percentage
returns and a unique intraday attribution are not inferred. Limits are 20
accounts, 500 stages and 20,000 shadow events. All paper/source/workflow/native
identities remain replayable. No conversions, broker operations or claims to
close free OIS/current SARON coverage gaps are introduced.
[Workflow and scope](FX_LEDGER_ATTRIBUTION.md),
[actual-source validation](FX_LEDGER_VALIDATION.md).

## Multi-period planning delivered in 0.10

`multi_period_portfolio` optimizes 1–8 dated decision intervals for 1–12 explicitly
ordered assets. Means and PSD covariances are declared interval assumptions;
proportional costs, cash floors/flows and fixed initial-NAV holding/turnover/linear
constraints feed a continuous certainty-equivalent plan. Withdrawals are due
before trading; borrowing, fixed fees and nonfractional execution are unsupported.
Stage covariance exposure is a risk penalty, not terminal wealth variance.

Acceptance retains financial reconciliation and solver/KKT diagnostics. The host
freezes paper/source/forecast lineage, revision and same-UTC-day execution expiry.
Only the first step can be separately previewed and committed; future flows and
trades never become instructions. Exact archived replay is distinct from forecast
validity or realized performance. Failed acceptance does not prove infeasibility.
[Workflow and exact limits](PORTFOLIO_PLANNING.md), [validation](VALIDATION.md).

## Spot-FX reporting delivered in 0.9

Source-bound consolidation freezes existing paper receipts and one common-date
set of positive Bank of Canada indicative CAD-pivot rates. Currency/account/position
totals reconcile in the requested reporting currency, with proportional FX
sensitivities and explicitly hypothetical stresses. Fixed-holding attribution
requires matched accounts, unchanged cash/quantities and only intervening marks;
local-price, FX and interaction terms reconcile exactly to the valuation change.

Actual source receipt times govern knowledge eligibility; daily observations do
not establish original publication vintages or executable bid/ask prices. Source
hashes, paper lineage, selection controls and archived calculations remain
replayable. The extension does not convert account balances, route orders or
supply FX forwards/basis, cross-currency derivatives, collateral or XVA.
[Workflow and exact limits](FX_PORTFOLIOS.md), [validation](VALIDATION.md).

## Paper accounts and monitoring delivered in 0.8

Paper account mutations retain exact revisions, account-scoped idempotent
request IDs, atomic hash-chained events, quote/identity/availability assertions
and archived native replay. Positions, cash, costs, average-cost realized and
unrealized P&L, income, flow-neutral unit NAV, returns and drawdown remain
reconciled. Rebalance previews freeze source prices, costs and account state;
commit rechecks the unchanged revision and source validity.

Local monitoring retains account rules, frozen same-population model/data
baselines, periodic evaluations and acknowledged/resolved alert state. Automatic
marks use new eligible stored snapshots without provider requests or trading.
The worker requires a running local service/continuous worker. Input drift and
model acceptance are distinct from economic predictive performance. The UI and
terminal expose common paper workflows and evidence replay.
[Exact cash/share scope](PAPER_PORTFOLIOS.md), [validation](VALIDATION.md).

## Published curves delivered in 0.7

Free Eurex outputs provide USD SOFR, EUR ESTR, GBP SONIA, JPY TONA and CHF SARON
discount grids. EURIBOR 1M/3M/6M/12M projection pseudo-discounts keep their exact
source identities and periodic zero conventions. BoE whole and short fitted
SONIA OIS spot grids remain separate, with published fractional-year coordinates.
No source grid is downsampled to fit the old bootstrap node budget.

`published_rates_curve` preserves full source inputs and performs conversion,
log-discount interpolation and a frozen-curve roll in C++. Actual receipt controls
availability; source-date/age/currency/role checks reject unsupported binding.
A loaded parent supplies dated valuation and zero-curve risk. Full market-quote
refit risk requires calibration instruments and cannot consume published nodes
as if they were independently observed quotes. Source fitting/collateral
conventions and commercial rights are not independently certified.

The free-only search did not find usable verified full CAD/AUD/NZD OIS
publications. The actual DTCC report has candidates, not a complete reconciled
quote set or established cashflow conventions. SNB exact H0 SARON historical
precision is delivered, but the received series ends 2026-11-13 and omits 14
known correction dates; current SIX completeness remains unresolved. These
boundaries remain open rather than being relabelled successful coverage.
[Source guide and exact limits](PUBLISHED_CURVES.md), [open gaps](OPEN_GAPS.md),
[final validation evidence](VALIDATION.md). No new check total is inferred from
method counts. The 0.6 portable release remains intact.

## Eight-currency dated workflows delivered in 0.6

USD, CAD, EUR, GBP, JPY, CHF, AUD and NZD have explicit profiles and local
calendars. Toronto CORRA uses ACT/365 fixed and banking holidays; recognized
foreign benchmark identities cannot be placed inside another currency's trade.
NZIONA uses the RBNZ OCR by definition, and the NZD calendar distinguishes the
current NZBD regime from legacy regional anniversaries. Calendar projections
end in 2100, except JPY in 2099 and NZD in 2052. The boundaries and sourced
exception dates remain visible in every prepared trade.

The dashboard defaults to CAD, supports supplied quote calibration, dated
same-currency parent binding and full quote-refit risk. Official historical
fixings and market forward curves remain separate inputs. Release 0.7 adds the
published-grid path described above; par OIS/term/basis calibration and quote
refits still require actual supplied instruments. Synthetic independent
references do not certify live market inputs.
See [currency profiles and sources](CURRENCY_RATES.md) and
[current numerical/market evidence](VALIDATION.md).

## Retained dated multicurve delivery in 0.5

The dated workflow is available in the terminal, SDK, authenticated API,
pipelines and **Rates** dashboard. It supports separate accrual
and payment dates, explicit day counts, versioned/custom calendars, stubs,
lookback, both observation-shift weighting variants, lockout and known/pending
fixing distinctions. Missing or late required observations fail closed.
Discount/projection quote scenarios rebuild dependent curves and hold known
fixings constant; they are distinct from direct zero-curve shifts.

Free Eris SOFR par coupons, model cashflows and discount factors and official
NYFed fixings/index have archived-source bindings and replay. Own term-fixing
imports declare index/tenor/source/availability semantics; authorized custom
REST feeds use masked credential setup. Source assertions and frozen-curve
rolls remain visible rather than becoming implicit publication evidence.

The release records 555 tests and 46,212 independent numerical checks.
Independent OIS/term/basis comparisons use synthetic QuantLib fixtures. Actual
SOFR validation covers 24 vendor instruments, 510 cashflows, 25 calibration/risk
inputs, 2,110 checks and 35 exact replays. No independent live term/basis source
is inferred from overnight SOFR. See [contracts](MULTICURVE_RATES.md),
[workflow](RATES_WORKFLOW.md), [validation](RATES_VALIDATION.md), and the
[pipeline example](../examples/multicurve_pipeline.json).

## Gates closed or expanded in 0.3

1. Dated cashflow schedules, five day counts and bounded official NYSE calendar
   snapshots now have independent QuantLib comparisons. SOFR, ECB reference rates,
   listing directories and typed SEC fact revisions are live checked.
2. Real quote SABR/Heston calibration now has bid/ask weights, held-out strikes,
   multi-start diagnostics and rejection gates. A model can correctly fail a
   current market even when its implementation passes independent benchmarks.
3. General signed exposure/gross/net/turnover allocation and native HiGHS CVaR
   now retain primal/dual diagnostics and explicit infeasibility/limit states.
4. Purged nested feature/ridge fitting now enforces information cutoffs and
   logs every inner candidate and outer prediction. This automates that defined
   protocol, not arbitrary future model implementations.
5. Supported-model portfolio repricing and daily participation-limited execution
   now retain accounting ledgers and explicit corporate-action/stale/halt inputs.
6. Pinned resource-limited scripts, durable local schedules/attempts/leases and
   provider/reference evidence are available in the terminal and dashboard.

## Accepted historical data capability limits

Historical security/universe data has been removed from the open development
gaps by user decision. Built-in historical listing queries cover requested dates
after January 1, 2010; six exact-date pairs are validated locally, most recently
December 4, 2026. This does not imply continuous price or universe history.
Numerical methods accept inputs according to their own contracts and have no
common history cutoff. Complete all-market identity, terminal outcomes and
original publication vintages are outside the accepted current scope.
[Exact supported dates and limits](HISTORICAL_COVERAGE.md).

## Remaining external and research boundaries

The supplied plan remains broader than this local workstation. Remaining work
includes additional rates legal conventions and independently supplied term/basis
market coverage; cross-currency instruments; calibrated stochastic surface
dynamics and smooth flexible smile extensions; stochastic-rate/path-dependent
exotics and XVA; multi-period allocation;
calibrated L2/queue/borrow/funding execution; distributed storage/compute;
multi-user identity and independent model/security/operational approval.
Historical data upgrades are optional expansions of the accepted scope.
Surface assumptions and supported maturity/strike domains are documented in
[SURFACES.md](SURFACES.md) and [CONVEX_SURFACES.md](CONVEX_SURFACES.md).
IBKR live validation requires your own authenticated local Gateway and data
permissions. No trades or subscriptions are created. iOS delivery is deferred.

## Method references

Details, units, numerical algorithms, sources and focused tests are documented in
[RATES_MODELS.md](RATES_MODELS.md), [ADVANCED_PRICING.md](ADVANCED_PRICING.md),
[STATISTICAL_MODELS.md](STATISTICAL_MODELS.md), [TIME_SERIES_MODELS.md](TIME_SERIES_MODELS.md),
[PORTFOLIO_MODELS.md](PORTFOLIO_MODELS.md), [RESEARCH_VALIDATION.md](RESEARCH_VALIDATION.md),
[RISK_VALIDATION.md](RISK_VALIDATION.md), and [DATA_INTEGRITY.md](DATA_INTEGRITY.md).
