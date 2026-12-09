# QuantLab2 reference manual

The live appendices enumerate every registered method, source and terminal
command directly from the shipped software. This avoids treating an old count or
stale coverage paragraph as the current contract. The working source palette
shows implemented/configurable adapters; original unimplemented named-provider
requirements remain in the coverage audit. A registry state does not establish
live access, complete historical coverage or a user's entitlement.

## Interface and state contracts

All clients use `quantlab.service.Service`. 99% of numerical computation runs in the
warm persistent C++20 engine (`build/quantlab-core.exe`, compiled with `/O2 /openmp /arch:AVX2`
and DirectCompute D3D11 HLSL GPU shaders for AMD Radeon, NVIDIA, and Intel GPUs);
`cvar_optimize` and `convex_calibrate` use pinned native C++ HiGHS through
the declared SciPy adapter. User Python custom nodes are automatically transpiled
via Python AST to standalone C++20 and compiled with MSVC into cached native binaries
under `<UserData>\cache\compiled_nodes\` (with optional Cython and transparent Python
fallback). Python handles orchestration, source connectors, plotting, and archiving.

| Interface | Entry | Authority and persistence |
|---|---|---|
| Native Windows Desktop | `build/QuantLab2.exe` | Own window, owned loopback backend and isolated WebView2 profile (standalone browser webapp removed) |
| Background Signal Listener | `build/quantlab-listener.exe` | Detached C++20 Windows System Tray daemon polling node-based listeners and firing Windows Toast alerts |
| Terminal CLI | Terminal launcher / `python -m quantlab` | Trusted local user; global `--home` precedes command |
| Local SDK | `LocalClient(home)` | Trusted local Python with current user's filesystem/credential authority |
| HTTP SDK | `APIClient(base_url, token)` | Authenticated loopback API for Desktop and automated tests |
| Bounded scripts | `script FILE --input JSON --timeout N` | Separate bounded Docker execution, not trusted-local isolation |

```python
from quantlab.sdk import LocalClient
client = LocalClient(r"C:\Research\isolated-state")
run = client.run("pricing", {"spot":100,"strike":100,"rate":0.03,
    "volatility":0.20,"maturity":1,"option":"call"},
    hypothesis="SYNTHETIC flat-GBM numerical exercise")
assert client.reproduce(run["id"])["matches"]
```

The example uses synthetic prices. It neither connects a feed nor submits an
order. `client.catalog()`, `.methods()`, `.dataset(id)`, `.validation()` and the
retained receipts expose the exact current contracts and evidence.

## Node research workspace

**Workflow** (`#workflow`) is the primary research canvas. In **Add nodes**, search
sources, tools and models or filter **Sources**, **Data**, **Prepare**, **Text**,
**Imagery**, **Visualize**, **Models**, **Listeners**, **Code** and **Custom**. Click a palette item or drag
it onto the canvas. The starting templates are **Company evidence**,
**Factor comparison** and **Public records → map**; select actual saved inputs
and review their controls before running them.

Select a node to open the **Inspector**. Controls use typed fields, dataset/field
choices and editable lists/tables. A connected input must be cleared before a
wire can supply it. Drag an output socket to a compatible input socket; cycles,
incompatible types and overlapping input assignments reject. The advanced-port
view exposes supported result paths without changing a method's input contract.
Provider credentials belong in **Connections / keys**, not source parameters or
graph exports. A source node's sample request is a starting request, not proof of
access, coverage or permission.

| Control | Retained behavior |
|---|---|
| **Save**, **Saved graphs…** | Save/reopen a graph revision, including nodes, controls, wires and layout; stale-editor saves reject instead of overwriting another revision. |
| **Check** | Check required controls and typed wiring. Provider access, clock eligibility and numerical acceptance are checked when their operations run. |
| **Save & run** / **Run graph** | Save when needed, then queue the exact graph revision and inspect its durable job/result. Saving or reopening alone does not fetch providers. |
| **Run node + inputs** | Execute the selected node and its required ancestors. Fetch ancestors make new explicit provider requests. |
| **Use saved inputs** | Execute only the selected node using verified completed outputs from the same saved graph revision. It does not refetch prerequisites. |
| **Node outputs**, **Saved runs…** | Inspect retained node status, datasets, plots, model diagnostics and failures. Old-revision results remain identified as previous results. |
| **Reproduce** | Replay the selected stored workflow from frozen evidence; it does not refresh sources or repair missing/changed evidence. |
| **Export saved graph**, **Import graph** | Transfer a saved recipe and its manifest. Input IDs do not transfer the underlying datasets, credentials, runtime or project state. |

A graph is limited to 20 nodes and 200 edges. Workflows execute in dependency
order and stop downstream work after a failure. **Create project from graph**
links retained work to a research project; **Open project / compare / report**
opens its hypotheses, exact revisions, comparisons and report controls. Use
**Research tools** for code/artifact exports, recurring runs and the other retained
research controls. Detailed graph/API contracts are in
[RESEARCH_GRAPHS.md](../RESEARCH_GRAPHS.md).

### No-code document, text and imagery branches

**Extract document text** reads retained HTML/plain text or selected digital PDF
pages. PDF extraction runs in the optional offline research image; image-only
pages have no OCR. **Text features / review** produces lexical and numeric
evidence, with source/page identity and text spans. In **Review text evidence**,
select candidates, **Feature name**, **Reviewed unit**, explicit entity/date
evidence and a range bound where applicable. **Publish … reviewed selections**
creates a separate feature dataset tied to that exact preview. New text needs a
new review; a wire or recurring fetch cannot approve unseen candidates.

**Spectral band summary** and **NDVI + quality mask** operate on retained supported
spectral AOIs. NDVI requires calibrated same-scene/grid Sentinel-2 B04/B08 inputs;
optional SCL screening preserves categorical masks. Rendered previews and stored
DN are not silently treated as calibrated reflectance. Counts, exclusions, units
and unknown publication remain explicit; these tools do not detect vehicles or
assign facility ownership.

Use **Rename fields** to normalize `mean` to `value` or `entity_id` to `symbol`.
**Assert entity / feature labels** adds only explicit text labels with evidence
and assertion knowledge/publication clocks; it cannot overwrite scientific
values or source clocks. Unknown/later assertions remain ineligible for earlier
joins and model inputs. Chain **Join by available time** → **Rename fields** to
retain separate `news_features`, `satellite_features` and `earnings_features`
objects, then select their nested value/clock fields directly. Project entity
mappings remain evidence-linked assertions and do not change source rows
automatically. See [preparation](../RESEARCH_DATA.md),
[documents](../DOCUMENT_DATA.md), [text features](../TEXT_FEATURES.md) and
[raster features](../RASTER_FEATURES.md).

### Native models and the six product exercises

The **Models** palette exposes the registered pricing, time-series, portfolio,
risk, execution and research methods. **Use a saved research dataset** is the
specialized binding for `factor`, `factor_model`, `nested_research`, `purged_cv`
and `execution_backtest`. It is not a universal interface for every model.
Other methods retain explicit parameters or their supported price, calibration,
surface, dated-rate or FX selections. Example parameter arrays are hypothetical;
replace them or connect the appropriate saved-data binding deliberately.

| Product | Research path and explicit boundary |
|---|---|
| Stocks | Price/news/filing/imagery evidence, causal feature studies, pricing/risk and supported cash/share simulation; historical identity and publication limits remain. |
| Options | Explicit contract, premium/underlying, volatility/exercise/carry conventions and pricing/calibration/risk diagnostics; no automatic OPRA history or exercise accounting. |
| Forex | Explicit pair/currency quote direction, valuation/reporting or supported currency-ledger analysis; reporting is not automated FX execution. |
| Futures | Forward/futures pricing and scenario research with explicit multiplier, expiry and units; cash/share paper accounting does not implement futures margin/settlement/roll. |
| Bonds | Dated cashflows, conventions, supported curves/fixings and rate/credit risk; quote coverage and curve-use scope remain source-specific. |
| ETFs | Price/portfolio/risk and supported cash/share studies; distributions, fund fees and changing constituents are not inferred from a price series. |

## Units, time and return conventions

| Input family | Required interpretation |
|---|---|
| Rates/volatility | Annual decimal rates and relative volatility unless the method explicitly declares another unit; 1bp = 0.0001 |
| Bachelier | Volatility is absolute forward units per square-root year |
| Heston | `initial_variance` and `theta` are squared volatilities |
| Option/bond notionals | Prices, premiums, cashflows, quantity and multiplier must use compatible currency/notional units |
| Legacy rate times | Years from the explicitly declared settlement/valuation origin; supplied accruals are not inferred calendars |
| Dated instruments | Currency, index, calendars, business-day rules, fixing and payment conventions are explicit |
| Returns/covariance | Per-observation or declared per-interval quantities, with matching expected-return and covariance horizon |
| PSR/DSR | Benchmark/trial Sharpe inputs use the contract's per-observation convention; reported annualization is separate |
| Turnover | General constrained methods use L1 sum of absolute weight changes, not a silently halved value |
| Native FX map | Quote/pivot-currency units per one unit of each listed currency; pivot quote exactly one |
| Clock fields | Observation/event time, economic availability and local retrieval time are distinct; timezone-bearing cutoffs are required |

`available_at` must not be invented to make a historical query pass. A dated
historical fixing missing at the cutoff is not replaced by a forecast. Native
indexed-array contracts cannot determine whether the caller's features or
historical universe were causal.

## Inputs, outputs and acceptance

Every method registers an ID, parameter allowlist, sample parameters, assumptions
and description. Unknown fields fail. Complete templates are available in
`examples/tutorials/method_samples.json`, in the live method appendix and through
`methods`. The [tutorial runner](../../examples/tutorials/README.md) can execute
and archive any current template by ID.

| Result field/control | Meaning |
|---|---|
| `converged` | Method-specific numerical solve completed its declared residual/error gates |
| `accepted` | Method-specific downstream-use gates passed; may include fit, holdout, feasibility or reconciliation |
| Optimizer/pricing flags | Independent diagnostics; a fit can optimize successfully yet fail pricing or observed bands |
| `data_binding` | Resolved dataset/parent/convention/source controls, not merely a display label |
| `receipt_hash` | Integrity of the retained calculation receipt |
| Archived engine/adapter identity | Exact numerical/runtime artifact used for replay |
| Replay `matches` | Archived computation reproduces; no market-data truth or profitability inference |
| Scope/approval | Supported maturities, instruments and use; passing one scope does not authorize another |

Negative rates are not universally invalid. Discount factors must follow each
method's positivity/coverage contract; a published curve is not rejected merely
because its factors rise. Extrapolation must be explicitly supported and selected.
Failure/nonconvergence is not a mathematical infeasibility certificate.

## Source registry and dataset schema

The dynamic source appendix gives every source ID, adapter state, key/identity
fields, required/optional and secret status, sample request, limitations and
provider documentation. Keyless public feeds, free keyed feeds, permitted file
imports and optional licensed adapters have distinct contracts. Unimplemented
named-provider requirements are documented in the
[source audit](../SOURCE_IMPLEMENTATION_AUDIT.md), not presented as working
connections. Do not substitute a free-tier label for request entitlement or full
historical coverage.

`Service.catalog()` and `GET /api/catalog` read the same registry used by setup.
The wizard asks for every required key/identity field for the sources the user
selects, including free keys. Existing saved fields are preserved/masked;
optional fields and API-only requirements stay explicit. User-added feeds can
declare their session checks. Connection checks do not authorize automatic login.
SEC's contact identity is a User-Agent field; IBKR uses local session/TLS fields.
`custom_rest` requires an authorized endpoint and mapping. OAuth/pagination/schema
support is not inferred for a named manual provider.

Saved metadata contains dataset ID/source ID, local creation/retrieval time,
count, raw/records hashes, sanitized request, provenance and warnings. Records
retain method/source-specific values and clocks. `dataset ID --as-of ISO` applies
availability selection; `inspect-data ID` reports quality. Import records retain
user assertions, not independent provider transport verification.

## Core API and SDK map

| Workflow | HTTP path | Local/HTTP SDK or terminal entry |
|---|---|---|
| Health/registry | `GET /api/health`, `/api/catalog`, `/api/methods` | `doctor`, `catalog`, `methods` |
| Setup/sign-ins | `GET /api/setup-wizard`, `/api/session-setup`; declared POST actions | `setup`, `connect`, `connections`, `session-setup` |
| Source evidence | `GET /api/validation` | `validation`, `LocalClient.validation()` |
| Data | `GET /api/datasets`, `/api/datasets/ID` | `fetch`, `import-csv`, `import-json`, `dataset`, `inspect-data` |
| Original files | `POST /api/research/files`; exact ID download route | `import-file`; both clients' `import_research_file` |
| Visual graph recipes/runs | `/api/research/graphs`, `/api/research/graph-runs/ID` | `graphs`, `graph-create`, `graph-run`, `graph-runs`; both clients' graph methods |
| Prepared data | `/api/research/data/prepare`, `/api/research/data/ID` | `research-prepare`, `research-get`, `research-reproduce` |
| Document/text/raster tools | `/api/research/documents/extract`, `/api/research/text-features`, `/api/research/raster-features` | `extract-document`, `text-features`, `raster-features`; corresponding SDK methods |
| Native calculation | `POST /api/research/run` | `run`, `LocalClient.run`, `APIClient.run` |
| Saved runs/workflows | `/api/experiments`, `/api/workflows` and ID routes | `experiment`, `reproduce`, `pipeline`, `workflow` |
| Projects/comparison/report | `/api/projects`, `/api/projects/ID/compare`, `/api/projects/ID/report` | `projects`, `project`, `project-report`; exact chosen revision |
| Recurring research | `/api/research/schedules` and exact ID route | `research-schedules`, `research-schedule-save`, explicit schedule actions |
| Paper books | `/api/paper`, `/api/paper/accounts`, `/api/paper/replay` | `paper`, `paper-accounts`, `paper-account`, `paper-replay` |
| Full paper history | `GET /api/paper/accounts/ID/history` | `paper-history`; both clients' `paper_history` |
| Planning/currencies | `/api/planning`, `/api/fx` | `planning`, `planning-replay`, `fx`, `fx-refresh`, `fx-replay` |
| Monitoring/jobs | `/api/monitoring`, `/api/jobs` | `monitoring`, `queue`, `worker`, `job`, `cancel-job` |
| Security history | `/api/security-master` with documented view/report actions | `universe`, event reconciliation, coverage, resolution and replay commands |

Use the live command appendix or `COMMAND --help` for the exact argument surface.
The table is a workflow map rather than an invitation to guess unsupported HTTP
verbs. Local API requests require authentication; writes retain origin/client
checks. Never place an API bearer token in a public URL or exported artifact.

### Frozen history pages

```python
page = client.paper_history("ACCOUNT_ID", section="valuations", limit=25)
older = client.paper_history("ACCOUNT_ID", section="valuations", limit=25,
    cursor=page["next_cursor"]) if page["next_cursor"] else None
```

Sections are `valuations`, `events`, `receipts`; limits are integer 1–100. The
response includes account/section, newest-first `items`, `total`, `offset`,
`limit`, current `cursor`, optional `next_cursor`, `snapshot_revision` and
`snapshot_receipt_id`. Keep account/section/limit unchanged when reusing a cursor.
Passing no cursor starts the latest snapshot. A cursor is opaque navigation
metadata, not a replacement for authentication or an API secret.

### Source-status observations

Source rows retain familiar `source_id`, `status`, `checked_at` and optional
`count`, plus `basis`, `last_explicit_check`, `latest_ingestion`,
`latest_successful_ingestion` and `explicit_check_superseded`.
`data_ingested` is a dated download, `ingestion_empty` claims no observations,
and `ingestion_attempt_failed` does not establish a provider outage. Explicit
checks remain separate and immutable. Offline legacy verification retains the
original download time and a separate verification date.

## Dates, securities and specialized workflows

`instrument` exposes schedules, day-count fractions, business-day adjustment,
NYSE sessions and rate profiles/calendars/schedules. Rates workbench bindings
freeze dated trades, quote/fixing datasets and accepted parents. Published curves
authorize loading/zero-curve risk, not arbitrary quote-refit risk.

Security views expose exact-date listing scope. Reconciled event manifests,
coverage certifications and reviewed identity resolutions retain their source
artifacts and review policy. A price row stays unresolved when permanent identity
is unproven. The `retrospective` and `observed` universe policies answer different
questions; the latter requires eligible historical evidence at the cutoff.

Paper/FX/planning workflows retain account revision and idempotent request
identity. A preview is frozen evidence; a commit rechecks its exact baseline.
Local monitoring uses configured thresholds and saved data, with durable alert
state. Script containers and continuous workers require their external/local
runtime to be available; neither is silently emulated.

## Export compatibility

Three exports have different meanings:

- Exact retained research source, input/evidence manifests and output artifacts
  can be downloaded; a saved graph export transfers the recipe.
- Frozen target-weight/signal exports replay explicit saved observations for
  TradingView alerts or standalone IBKR/Questrade review companions. They do not
  translate the model or submit broker requests/orders.
- Portable strategy translation supports the declared long/cash SMA subset and
  its timing/cost limitations. It is not a lossless translator for arbitrary
  hypotheses, C++ or every native method.

Inspect the export manifest and target requirements. The optional IBKR connector
uses a locally authenticated **Client Portal Gateway**, with explicit TLS/session
configuration and manual sign-in/MFA; it remains read-only. This is distinct from
IB Gateway/TWS and from an approved OAuth integration. Questrade export companions
do not imply a native account connection or retail order API implementation.
Paper portfolios and local monitoring use their own saved receipts and supported
cash/share/alert contracts; exported source is not a live deployment.

## Dynamic model, provider and command appendices

The application appends current model contracts (including complete samples),
every source's state/key/request/coverage metadata and the live terminal command
registry below. In an offline source checkout the same complete model samples
are in `examples/tutorials/method_samples.json`; `python -m quantlab methods`,
`catalog` and `--help` emit the exact shipped registries.

<!-- BEGIN_GENERATED_REGISTRY -->
## Complete method contracts

These templates are hypothetical inputs, not market observations. Rate/volatility units, observation frequency, acceptance gates and source bindings must be checked before use.

### pricing — Black–Scholes–Merton

Established local workbench method; see the core reference for units and detailed assumptions.

Parameters: `dividend`, `maturity`, `option`, `rate`, `spot`, `strike`, `volatility`.

- Templates are hypothetical examples, not observations from a live feed.
- Inputs must use compatible units, timestamps, and sampling frequency.

Hypothetical complete sample:

```json
{
  "spot": 100,
  "strike": 100,
  "rate": 0.05,
  "dividend": 0,
  "volatility": 0.2,
  "maturity": 1,
  "option": "call"
}
```

### binomial — American / European CRR

Established local workbench method; see the core reference for units and detailed assumptions.

Parameters: `american`, `dividend`, `maturity`, `option`, `rate`, `spot`, `steps`, `strike`, `volatility`.

- Templates are hypothetical examples, not observations from a live feed.
- Inputs must use compatible units, timestamps, and sampling frequency.

Hypothetical complete sample:

```json
{
  "spot": 100,
  "strike": 100,
  "rate": 0.05,
  "volatility": 0.2,
  "maturity": 1,
  "option": "put",
  "steps": 500,
  "american": true
}
```

### monte_carlo — Antithetic Monte Carlo

Established local workbench method; see the core reference for units and detailed assumptions.

Parameters: `dividend`, `maturity`, `option`, `paths`, `rate`, `seed`, `spot`, `strike`, `volatility`.

- Templates are hypothetical examples, not observations from a live feed.
- Inputs must use compatible units, timestamps, and sampling frequency.

Hypothetical complete sample:

```json
{
  "spot": 100,
  "strike": 100,
  "rate": 0.05,
  "volatility": 0.2,
  "maturity": 1,
  "paths": 100000,
  "seed": 42
}
```

### implied_vol — European implied volatility

Established local workbench method; see the core reference for units and detailed assumptions.

Parameters: `dividend`, `maturity`, `option`, `price`, `rate`, `spot`, `strike`, `volatility`.

- Templates are hypothetical examples, not observations from a live feed.
- Inputs must use compatible units, timestamps, and sampling frequency.

Hypothetical complete sample:

```json
{
  "spot": 100,
  "strike": 100,
  "rate": 0.05,
  "maturity": 1,
  "price": 10.450583572185565
}
```

### risk — Historical portfolio risk

Established local workbench method; see the core reference for units and detailed assumptions.

Parameters: `confidence`, `periods_per_year`, `returns`.

- Templates are hypothetical examples, not observations from a live feed.
- Inputs must use compatible units, timestamps, and sampling frequency.

Hypothetical complete sample:

```json
{
  "returns": [
    0.01,
    -0.02,
    0.005,
    0.012,
    -0.008,
    0.003
  ],
  "confidence": 0.95,
  "periods_per_year": 252
}
```

### portfolio — Baseline allocation

Established local workbench method; see the core reference for units and detailed assumptions.

Parameters: `method`, `periods_per_year`, `returns`, `shrinkage`.

- Templates are hypothetical examples, not observations from a live feed.
- Inputs must use compatible units, timestamps, and sampling frequency.

Hypothetical complete sample:

```json
{
  "returns": [
    [
      0.01,
      0.02
    ],
    [
      -0.01,
      0.02
    ],
    [
      0.01,
      -0.02
    ],
    [
      -0.01,
      -0.02
    ]
  ],
  "method": "minimum_variance",
  "shrinkage": 0.1
}
```

### backtest — Single-asset SMA backtest

Established local workbench method; see the core reference for units and detailed assumptions.

Parameters: `commission_bps`, `confidence`, `fast`, `initial_cash`, `periods_per_year`, `prices`, `slippage_bps`, `slow`.

- Templates are hypothetical examples, not observations from a live feed.
- Inputs must use compatible units, timestamps, and sampling frequency.

Hypothetical complete sample:

```json
{
  "prices": [
    100,
    101,
    99,
    102,
    103,
    100,
    104,
    102
  ],
  "fast": 2,
  "slow": 3
}
```

### factor — Single-factor regression

Established local workbench method; see the core reference for units and detailed assumptions.

Parameters: `x`, `y`.

- Templates are hypothetical examples, not observations from a live feed.
- Inputs must use compatible units, timestamps, and sampling frequency.

Hypothetical complete sample:

```json
{
  "x": [
    1,
    2,
    3,
    4,
    5,
    6
  ],
  "y": [
    0.012,
    0.015,
    0.008,
    0.022,
    0.017,
    0.03
  ]
}
```

### event_study — Event-study aggregation

Established local workbench method; see the core reference for units and detailed assumptions.

Parameters: `abnormal_returns`, `confidence`, `event_offset`.

- Templates are hypothetical examples, not observations from a live feed.
- Inputs must use compatible units, timestamps, and sampling frequency.

Hypothetical complete sample:

```json
{
  "abnormal_returns": [
    [
      0.01,
      0.02,
      0.01
    ],
    [
      0,
      -0.01,
      0.03
    ],
    [
      -0.01,
      0.01,
      0.02
    ]
  ],
  "event_offset": 1
}
```

### walk_forward — Rolling walk-forward selection

Established local workbench method; see the core reference for units and detailed assumptions.

Parameters: `commission_bps`, `confidence`, `fast_windows`, `initial_cash`, `periods_per_year`, `prices`, `slippage_bps`, `slow_windows`, `test_size`, `train_size`.

- Templates are hypothetical examples, not observations from a live feed.
- Inputs must use compatible units, timestamps, and sampling frequency.

Hypothetical complete sample:

```json
{
  "prices": [
    100,
    101,
    99,
    102,
    103,
    100,
    104,
    102,
    105,
    103,
    106,
    104
  ],
  "train_size": 6,
  "test_size": 3,
  "fast_windows": [
    1,
    2
  ],
  "slow_windows": [
    3,
    4
  ]
}
```

### heston — Heston stochastic-volatility European options

Stable characteristic-function Fourier valuation with deterministic variance limits and empirical quadrature/domain convergence diagnostics.

Parameters: `spot`, `strike`, `rate`, `dividend`, `maturity`, `option`, `initial_variance`, `kappa`, `theta`, `vol_of_vol`, `rho`, `integration_limit`, `integration_steps`, `tolerance`.

- Risk-neutral variance process dv=kappa*(theta-v)dt+vol_of_vol*sqrt(v)dW; variance inputs are squared volatility.
- Little-trap characteristic function and Lewis single-integral representation; no parameter calibration or stochastic-volatility Greeks.
- converged requires mesh/tail differences within absolute price tolerance and valid price bounds. The empirical error estimate is not a rigorous bound.

Hypothetical complete sample:

```json
{
  "spot": 100,
  "strike": 100,
  "rate": 0.01,
  "dividend": 0.02,
  "maturity": 1,
  "option": "call",
  "initial_variance": 0.04,
  "kappa": 4,
  "theta": 0.25,
  "vol_of_vol": 1,
  "rho": -0.5,
  "integration_limit": 150,
  "integration_steps": 4096,
  "tolerance": 1e-06
}
```

### finite_difference — European / American option PDE

Monotone implicit log-price finite differences with American PSOR complementarity and independent mesh/domain checks.

Parameters: `spot`, `strike`, `rate`, `dividend`, `volatility`, `maturity`, `option`, `american`, `space_steps`, `time_steps`, `domain_stddevs`, `tolerance`, `solver_tolerance`, `omega`, `max_iterations`, `include_grid`.

- Flat rates/dividends and constant volatility; explicit European/American vanilla exercise only.
- American exercise uses a linear complementarity solve at every time step; grid refinement and domain expansion independently gate convergence.
- No discrete cash dividends, stochastic-volatility PDE, exotics or inferred calendar conventions.

Hypothetical complete sample:

```json
{
  "spot": 100,
  "strike": 100,
  "rate": 0.05,
  "dividend": 0,
  "volatility": 0.2,
  "maturity": 1,
  "option": "put",
  "american": true,
  "space_steps": 200,
  "time_steps": 400,
  "domain_stddevs": 6,
  "tolerance": 0.02,
  "solver_tolerance": 1e-08
}
```

### credit_survival — Hazard survival, defaultable bonds and CDS

Piecewise-constant hazard survival with exact discounted recovery/protection integrals and CDS default-premium accrual.

Parameters: `hazard_times`, `hazard_rates`, `rate`, `curve_times`, `discount_factors`, `cashflow_times`, `cashflows`, `maturity`, `notional`, `recovery_rate`, `query_times`, `cds_payment_times`, `cds_accruals`, `cds_spread`, `premium_accrual_on_default`, `extrapolate`, `extrapolate_hazard`.

- Risk-neutral hazard inputs are supplied; no CDS-quote calibration or issuer default forecast is inferred.
- Recovery of notional at default; scheduled bond cashflows require survival. Piecewise default and accrued-premium integrals are analytical.
- Explicit schedules omit step-in, accrual rebate and settlement conventions; this is not an ISDA-standard CDS implementation.

Hypothetical complete sample:

```json
{
  "hazard_times": [
    1,
    3,
    5
  ],
  "hazard_rates": [
    0.01,
    0.02,
    0.03
  ],
  "rate": 0.03,
  "maturity": 5,
  "notional": 100,
  "recovery_rate": 0.4,
  "query_times": [
    1,
    2,
    3,
    4,
    5
  ],
  "cds_payment_times": [
    0.5,
    1,
    1.5,
    2,
    2.5,
    3,
    3.5,
    4,
    4.5,
    5
  ],
  "cds_accruals": [
    0.5,
    0.5,
    0.5,
    0.5,
    0.5,
    0.5,
    0.5,
    0.5,
    0.5,
    0.5
  ],
  "premium_accrual_on_default": true
}
```

### sabr_calibrate — Bounded SABR bid/ask calibration

Multi-start bounded least squares for alpha, rho and nu with fixed beta, held-out quotes, integration-independent Black prices and conditioning diagnostics.

Parameters: `quotes`, `beta`, `shift`, `initial_parameters`, `parameter_bounds`, `max_iterations`, `multi_starts`, `tolerance`, `price_floor`, `max_spread_rmse`, `integration_steps`, `integration_limit`, `pricing_tolerance`.

- Sample quotes are hypothetical, not live observations or recommendations.
- One common forward and maturity per smile; bid/ask and forward must use compatible units and option convention.
- Hagan asymptotic lognormal smile; beta and shift fixed. Weighted midpoint least squares, not a global arbitrage-free surface.
- Optimization convergence, fit acceptance, held-out errors and finite-grid arbitrage checks are reported separately.

Hypothetical complete sample:

```json
{
  "beta": 0.5,
  "multi_starts": 3,
  "quotes": [
    {
      "forward": 100,
      "strike": 80,
      "maturity": 1,
      "bid": 20.9,
      "ask": 21.3
    },
    {
      "forward": 100,
      "strike": 90,
      "maturity": 1,
      "bid": 13.4,
      "ask": 13.8
    },
    {
      "forward": 100,
      "strike": 100,
      "maturity": 1,
      "bid": 8.2,
      "ask": 8.6
    },
    {
      "forward": 100,
      "strike": 110,
      "maturity": 1,
      "bid": 4.9,
      "ask": 5.3
    },
    {
      "forward": 100,
      "strike": 120,
      "maturity": 1,
      "bid": 2.9,
      "ask": 3.3,
      "holdout": true
    }
  ]
}
```

### heston_calibrate — Bounded Heston bid/ask calibration

Joint multi-expiry five-parameter Heston fit with shared characteristic functions, bounded multi-start least squares, final independent-grid integration checks and held-out diagnostics.

Parameters: `quotes`, `initial_parameters`, `parameter_bounds`, `max_iterations`, `multi_starts`, `tolerance`, `price_floor`, `max_spread_rmse`, `integration_steps`, `integration_limit`, `pricing_tolerance`.

- Sample quotes are hypothetical, not live observations or recommendations.
- European forward/discount representation; time in years, all premiums in compatible currency units. Parameters initial_variance, kappa, theta, vol_of_vol and rho shared across expiries.
- Feller condition is diagnostic, not imposed. Positive scale bounds and rho strictly within (-1,1).
- Local conditioning warns about weak identification; a successful fit does not establish parameter uniqueness or independent market validation.

Hypothetical complete sample:

```json
{
  "multi_starts": 3,
  "max_iterations": 100,
  "quotes": [
    {
      "forward": 100,
      "strike": 90,
      "maturity": 0.5,
      "bid": 11.3,
      "ask": 11.7
    },
    {
      "forward": 100,
      "strike": 100,
      "maturity": 0.5,
      "bid": 5.2,
      "ask": 5.6
    },
    {
      "forward": 100,
      "strike": 110,
      "maturity": 0.5,
      "bid": 1.2,
      "ask": 1.6
    },
    {
      "forward": 100,
      "strike": 90,
      "maturity": 1,
      "bid": 13.4,
      "ask": 13.8
    },
    {
      "forward": 100,
      "strike": 100,
      "maturity": 1,
      "bid": 7.4,
      "ask": 7.8
    },
    {
      "forward": 100,
      "strike": 110,
      "maturity": 1,
      "bid": 3.1,
      "ask": 3.5
    },
    {
      "forward": 100,
      "strike": 120,
      "maturity": 1,
      "bid": 1.1,
      "ask": 1.5,
      "holdout": true
    }
  ]
}
```

### constrained_portfolio — General constrained allocation with L1 costs

Convex ADMM mean-variance allocation with signed box bounds, net budget, linear exposure bands, gross leverage and L1 turnover constraints/costs, plus numerical residual acceptance.

Parameters: `covariance`, `expected_returns`, `risk_aversion`, `lower_bounds`, `upper_bounds`, `budget`, `gross_limit`, `prior_weights`, `turnover_limit`, `transaction_cost_bps`, `linear_matrix`, `linear_lower`, `linear_upper`, `target_return`, `rho`, `tolerance`, `max_iterations`.

- Original ADMM implementation with explicit primal/dual/stationarity and feasibility checks; not an externally reviewed solver.
- No infeasibility certificate is claimed; unresolved cases remain nonconverged and must not feed accepted allocations.
- L1 turnover is sum of absolute changes, not divided by two; cost and risk inputs share a horizon.

Hypothetical complete sample:

```json
{
  "covariance": [
    [
      0.04,
      0.006,
      0.002
    ],
    [
      0.006,
      0.09,
      0.004
    ],
    [
      0.002,
      0.004,
      0.025
    ]
  ],
  "expected_returns": [
    0.06,
    0.09,
    0.04
  ],
  "risk_aversion": 3,
  "lower_bounds": [
    -0.1,
    0,
    0
  ],
  "upper_bounds": [
    0.7,
    0.7,
    0.7
  ],
  "budget": 1,
  "gross_limit": 1.2,
  "prior_weights": [
    0.4,
    0.3,
    0.3
  ],
  "turnover_limit": 0.4,
  "transaction_cost_bps": 10,
  "linear_matrix": [
    [
      1,
      1,
      0
    ]
  ],
  "linear_lower": [
    0.3
  ],
  "linear_upper": [
    0.8
  ]
}
```

### cvar_optimize — HiGHS CVaR and constrained portfolio allocation

Native C++ HiGHS linear programming through SciPy for scenario CVaR, expected return, signed exposures, gross leverage and hard L1 turnover/cost constraints.

Parameters: `scenarios`, `scenario_probabilities`, `expected_returns`, `confidence`, `risk_aversion`, `lower_bounds`, `upper_bounds`, `budget`, `gross_limit`, `prior_weights`, `turnover_limit`, `transaction_cost_bps`, `linear_matrix`, `linear_lower`, `linear_upper`, `target_return`, `time_limit`.

- Requires the pinned native SciPy/HiGHS runtime; no handwritten optimization fallback.
- Scenarios, expected returns and trading costs share one horizon; the statistical quality of scenarios is not inferred.
- Solver status and KKT residuals are checked; SciPy's public interface does not expose a Farkas infeasibility certificate.
- Runtime versions and adapter identity must accompany replay; this is not the standalone quantlab-core executable.

Hypothetical complete sample:

```json
{
  "scenarios": [
    [
      -0.1,
      -0.02
    ],
    [
      -0.04,
      0.01
    ],
    [
      0.01,
      0.02
    ],
    [
      0.03,
      -0.01
    ],
    [
      0.05,
      0.03
    ]
  ],
  "confidence": 0.8,
  "risk_aversion": 1,
  "lower_bounds": [
    0,
    0
  ],
  "upper_bounds": [
    0.8,
    0.8
  ],
  "budget": 1,
  "gross_limit": 1,
  "prior_weights": [
    0.5,
    0.5
  ],
  "turnover_limit": 0.6,
  "transaction_cost_bps": 5,
  "linear_matrix": [
    [
      1,
      0
    ]
  ],
  "linear_lower": [
    0.2
  ],
  "linear_upper": [
    0.8
  ]
}
```

### convex_calibrate — Convex normalized-call surface calibration

Native HiGHS fits a common-strike normalized call grid with slope, convexity, calendar and mean-one terminal-distribution constraints. Three fixed LP objectives use training quotes only; strict held-out price gates remain separate from arbitrage feasibility.

Parameters: `quotes`, `holdout_expiries`, `extrapolation`, `time_limit`, `price_floor`, `max_train_spread_rmse`, `min_train_within_bid_ask_fraction`, `max_holdout_spread_rmse`, `min_holdout_within_bid_ask_fraction`.

- Hypothetical planted atomic-mixture quote example; no market observation or economic forecasting claim.
- Requires the pinned native HiGHS/SciPy runtime. All three optimization stages must solve and pass KKT checks within one total time budget; no approximate solver fallback.
- Training-only grid includes every training K/F ratio plus 0,1,X, where X=max(2,2*max training ratio). At most 32 expiry nodes and 256 strike knots; terminal support is explicitly bounded at X.
- Fixed hierarchy: minimax training spread error, L1 spread error, then weighted adjacent curvature-mass variation. Fixed numerical tie bounds and any tiny strict-feasibility safety mix are disclosed; all price gates are recomputed afterward.
- Calendar interpolation uses the predeclared square-root-time mixture, including intrinsic at time zero. It preserves normalized-call ordering, but does not establish predictive accuracy at an unseen expiry.
- The result is an atomic terminal-distribution model. Smooth density and smooth gamma are not supplied; use native convex_surface for atom masses and one-sided Greeks.
- Whole-expiry holdouts never create expiry nodes or strike knots. Observed-expiry mode has no whole-expiry validation and bound approved use is restricted by the receipt's declared scope.

Hypothetical complete sample:

```json
{
  "quotes": [
    {
      "id": "quarter-75",
      "maturity": 0.25,
      "forward": 100,
      "discount_factor": 1,
      "strike": 75,
      "bid": 26.23,
      "ask": 26.27
    },
    {
      "id": "quarter-100",
      "maturity": 0.25,
      "forward": 100,
      "discount_factor": 1,
      "strike": 100,
      "bid": 2.48,
      "ask": 2.52
    },
    {
      "id": "quarter-112",
      "maturity": 0.25,
      "forward": 100,
      "discount_factor": 1,
      "strike": 112.5,
      "bid": 1.855,
      "ask": 1.895,
      "holdout": true
    },
    {
      "id": "quarter-125",
      "maturity": 0.25,
      "forward": 100,
      "discount_factor": 1,
      "strike": 125,
      "bid": 1.23,
      "ask": 1.27
    },
    {
      "id": "half-75",
      "maturity": 0.5,
      "forward": 100,
      "discount_factor": 1,
      "strike": 75,
      "bid": 26.747766953,
      "ask": 26.787766953
    },
    {
      "id": "half-100",
      "maturity": 0.5,
      "forward": 100,
      "discount_factor": 1,
      "strike": 100,
      "bid": 3.515533906,
      "ask": 3.555533906
    },
    {
      "id": "half-112",
      "maturity": 0.5,
      "forward": 100,
      "discount_factor": 1,
      "strike": 112.5,
      "bid": 2.631650429,
      "ask": 2.671650429,
      "holdout": true
    },
    {
      "id": "half-125",
      "maturity": 0.5,
      "forward": 100,
      "discount_factor": 1,
      "strike": 125,
      "bid": 1.747766953,
      "ask": 1.787766953
    },
    {
      "id": "one-75",
      "maturity": 1,
      "forward": 100,
      "discount_factor": 1,
      "strike": 75,
      "bid": 27.48,
      "ask": 27.52
    },
    {
      "id": "one-100",
      "maturity": 1,
      "forward": 100,
      "discount_factor": 1,
      "strike": 100,
      "bid": 4.98,
      "ask": 5.02
    },
    {
      "id": "one-112",
      "maturity": 1,
      "forward": 100,
      "discount_factor": 1,
      "strike": 112.5,
      "bid": 3.73,
      "ask": 3.77,
      "holdout": true
    },
    {
      "id": "one-125",
      "maturity": 1,
      "forward": 100,
      "discount_factor": 1,
      "strike": 125,
      "bid": 2.48,
      "ask": 2.52
    },
    {
      "id": "two-75",
      "maturity": 2,
      "forward": 100,
      "discount_factor": 1,
      "strike": 75,
      "bid": 28.515533906,
      "ask": 28.555533906
    },
    {
      "id": "two-100",
      "maturity": 2,
      "forward": 100,
      "discount_factor": 1,
      "strike": 100,
      "bid": 7.051067812,
      "ask": 7.091067812
    },
    {
      "id": "two-112",
      "maturity": 2,
      "forward": 100,
      "discount_factor": 1,
      "strike": 112.5,
      "bid": 5.283300859,
      "ask": 5.323300859,
      "holdout": true
    },
    {
      "id": "two-125",
      "maturity": 2,
      "forward": 100,
      "discount_factor": 1,
      "strike": 125,
      "bid": 3.515533906,
      "ask": 3.555533906
    }
  ],
  "holdout_expiries": [
    0.5
  ],
  "extrapolation": "none",
  "time_limit": 20
}
```

### convex_surface — Global convex-call surface evaluation

Evaluate a shared-grid normalized-call surface with global convexity/calendar controls and an explicit finite-support atomic distribution. Supplies prices, implied volatility, one-sided Greeks and atom measures without inventing smooth densities.

Parameters: `surface`, `queries`.

- Hypothetical sample node calls are mathematical examples, not observed market data.
- Shared strike-ratio knots include 0, 1 and an explicit finite upper support X. Piecewise-linear calls imply an atomic marginal law.
- All maturity interpolation is affine in sqrt(time), including interpolation through intrinsic calls at time zero. Long flat_call extension must be explicitly selected.
- Certificate covers every nonnegative strike ratio and supported maturity in normalized-call coordinates; caller-supplied carry curves require separate validation.
- Smooth terminal density is intentionally null. One-sided deltas, atom probabilities and second-derivative measure masses replace false smooth Greeks at atoms.

Hypothetical complete sample:

```json
{
  "surface": {
    "maturities": [
      0.25,
      1.0
    ],
    "strike_ratios": [
      0,
      0.5,
      1,
      1.5,
      2
    ],
    "normalized_calls": [
      [
        1,
        0.52,
        0.08,
        0.02,
        0
      ],
      [
        1,
        0.55,
        0.15,
        0.05,
        0
      ]
    ],
    "time_interpolation": "sqrt_time",
    "extrapolation": "none"
  },
  "queries": [
    {
      "maturity": 0.5,
      "forward": 100,
      "discount_factor": 0.98,
      "strike": 100,
      "option": "call"
    }
  ]
}
```

### currency_consolidation — Cross-currency portfolio consolidation

Convert frozen long-only account marks into one reporting currency, reconcile exposures and apply explicit FX-only shocks.

Parameters: `reporting_currency`, `quote_currency`, `fx_rates`, `accounts`, `scenarios`.

- Synthetic example. FX inputs are quote_currency units per one currency unit; native reporting cross rates divide each pivot quote by the reporting currency quote. quote_currency must have rate exactly one.
- Supported currencies: CAD, USD, EUR, GBP, JPY, CHF, AUD, NZD. Long-only nonnegative cash and marked positions; no currency trading, borrowing, settlement, funding, tax or cross-currency derivative valuation.
- Scenarios are hypothetical proportional shocks to reporting-currency units per foreign unit. Reporting currency cannot be shocked. Foreign shocks lie in (-1,10]; omitted shocks are zero. FX delta is reporting exposure to a unit proportional FX change.
- At most 100 accounts, 200 positions per account and 100 scenarios. Scalar cash/market values are at most 1e15, FX pivot and derived rates lie in [1e-12,1e12], local account equity at most 1e20 and aggregate converted values at most 1e24. Zero-equity exposure weights and scenario returns are null.

Hypothetical complete sample:

```json
{
  "reporting_currency": "CAD",
  "quote_currency": "CAD",
  "fx_rates": {
    "CAD": 1,
    "USD": 1.4,
    "EUR": 1.5
  },
  "accounts": [
    {
      "id": "cad-cash",
      "currency": "CAD",
      "cash": 1000,
      "positions": []
    },
    {
      "id": "usd-paper",
      "currency": "USD",
      "cash": 100,
      "positions": [
        {
          "instrument_id": "SYNTH",
          "market_value": 2000
        }
      ]
    }
  ],
  "scenarios": [
    {
      "id": "usd-down-10pct",
      "shocks": {
        "USD": -0.1
      }
    }
  ]
}
```

### fx_attribution — Fixed-holdings asset and FX attribution

Exact endpoint P&L decomposition into local asset, FX and interaction terms for unchanged quantities.

Parameters: `reporting_currency`, `quote_currency`, `fx_start`, `fx_end`, `holdings`.

- Quantities are frozen over the endpoint interval; host workflows reject intervening trades, flows, fees, income or corporate actions. Cash is represented by its local balance as quantity with both prices equal to one.
- P&L identity: Q*(P1-P0)*F0 + Q*P0*(F1-F0) + Q*(P1-P0)*(F1-F0). F denotes native reporting cross rates; interaction is reported separately rather than assigned implicitly.
- Both endpoints use the same supported currency coverage and quote_currency rate exactly one. No historical availability, executable prices, currency hedges or intraperiod path is inferred by this numerical method.
- At most 20100 holdings (20000 marked positions plus 100 cash balances); composite holding IDs have at most 200 characters. Nonnegative quantity/prices at most 1e15; local holding values at most 1e20; pivot/derived rates in [1e-12,1e12]; converted values and aggregates at most 1e24. Zero prices and quantities have defined endpoint attribution.

Hypothetical complete sample:

```json
{
  "reporting_currency": "CAD",
  "quote_currency": "CAD",
  "fx_start": {
    "CAD": 1,
    "USD": 1.4
  },
  "fx_end": {
    "CAD": 1,
    "USD": 1.3
  },
  "holdings": [
    {
      "id": "SYNTH",
      "currency": "USD",
      "quantity": 10,
      "price_start": 100,
      "price_end": 110
    },
    {
      "id": "usd-cash",
      "currency": "USD",
      "quantity": 500,
      "price_start": 1,
      "price_end": 1
    }
  ]
}
```

### fx_ledger_attribution — Ledger-aware local and FX P&L bridge

Replay cash/share events and reconcile reporting-currency wealth changes into external funding, local P&L, FX and interaction.

Parameters: `reporting_currency`, `quote_currency`, `accounts`.

- Synthetic example, not market data or investment advice. Every account is an existing single-currency long-only cash/share ledger. Start contains full native paper events, initial cash and boundary marks. Each stage contains original appended native events, final valuation marks and an explicit FX map.
- The host verifies every committed valuation in order and source availability. Native code replays original start/end ledgers and a shadow event path with start/stage boundary marks. Source clocks, legal identity and missing events cannot be inferred from numerical inputs alone.
- Stage FX applies to the first stage event, or its boundary mark when empty, and remains fixed for subsequent stage events. For local wealth E, external flow C and cross rate F: local=(E1-E0-C)*F0, FX=E0*(F1-F0), interaction=(E1-E0-C)*(F1-F0), converted flow=C*F1. The four terms reconcile to E1*F1-E0*F0. External funding is excluded from total P&L.
- price_pnl, execution_pnl, fee_pnl, dividend_pnl, interest_pnl, split_roundoff_pnl and flow_roundoff_pnl partition local_pnl at previous event FX. Fill local effects are separated into execution/mark effects and expensed fees. Dividends and interest are income, not external flows; splits preserve wealth within native floating-point tolerance. Split and external-flow cancellation residues are labeled non-economic roundoff. FX and interaction remain separate from these local categories.
- Supported currencies CAD/USD/EUR/GBP/JPY/CHF/AUD/NZD; quote_currency must have rate exactly one. Pivot and derived FX rates lie in [1e-12,1e12], converted values/aggregates at most 1e24, and native paper input/wealth limits apply. At most 20 accounts, 500 stages total and 20000 shadow events total, counting original prefix/appended events plus inserted start/stage boundary marks. Empty stage lists give a zero-interval bridge.
- This is additive money attribution with an explicit valuation/event ordering. It is not a linked percentage return, benchmark-relative attribution, inferred intraday FX path, executable liquidity model, currency-trading ledger or GIPS-compliance claim. Daily observed source rates can be asynchronous with share marks. Different retained checkpoint/FX conventions can change component allocations while the wealth bridge remains exact.

Hypothetical complete sample:

```json
{
  "reporting_currency": "CAD",
  "quote_currency": "CAD",
  "accounts": [
    {
      "id": "synthetic-usd",
      "currency": "USD",
      "start": {
        "initial_cash": 1000,
        "events": [],
        "marks": {}
      },
      "start_fx": {
        "CAD": 1,
        "USD": 1.4
      },
      "stages": [
        {
          "id": "declared-funding-and-fee",
          "events": [
            {
              "type": "external_flow",
              "amount": 100
            },
            {
              "type": "fee",
              "amount": 2
            }
          ],
          "marks": {},
          "fx_rates": {
            "CAD": 1,
            "USD": 1.5
          }
        }
      ]
    }
  ]
}
```

### paper_monitor — Paper portfolio and input-distribution monitoring

Cash-flow-neutral drawdown, concentration, quote freshness and reference-binned PSI/KS diagnostics with explicit local alert thresholds.

Parameters: `unit_nav_history`, `position_values`, `equity`, `quote_ages`, `max_quote_age_seconds`, `drawdown_limit`, `concentration_limit`, `reference_values`, `current_values`, `psi_threshold`, `min_samples`, `bins`.

- Unit NAV must come from the cash-flow-neutral paper ledger; raw account NAV with deposits/withdrawals is not a return series.
- PSI and KS are descriptive input-distribution diagnostics, not evidence of forecast degradation or a calibrated statistical rejection.
- Thresholds are user configuration, not investment recommendations. Local alerts do not send external messages.

Hypothetical complete sample:

```json
{
  "unit_nav_history": [
    1,
    1.05,
    0.9
  ],
  "position_values": {
    "EXAMPLE": 600
  },
  "equity": 1000,
  "quote_ages": {
    "EXAMPLE": 60
  },
  "drawdown_limit": 0.2,
  "concentration_limit": 0.7,
  "max_quote_age_seconds": 86400
}
```

### overnight_coupon — Fixing-aware compounded overnight coupon

Resolve available known fixings and explicit future observation forwards; support lookback/observation-shift/lockout mappings, both observation- and interest-period weighting, and exact plain future telescopic projection.

Parameters: `coupon`, `projection_curve`, `notional`, `gearing`, `spread`.

- Hypothetical numerical schedules and rates are examples, not observed markets. Dates and publication cutoffs belong to the dated adapter.
- Missing/late historical fixings fail closed. Future rate projections use each supplied observation interval/accrual; no last-known or retrospective fixing fill.
- Spreads are simple outside compounding. observation_period uses raw product return; interest_period rescales by actual coupon accrual divided by applied observation accrual sum.
- telescopic_future is an explicit exact forecast identity only for future plain coupons with no lookback, lockout, shift or missing historical component.

Hypothetical complete sample:

```json
{
  "coupon": {
    "start_time": -0.01,
    "end_time": 0.01,
    "payment_time": 0.012,
    "accrual": 0.02,
    "observations": [
      {
        "value_start_time": -0.01,
        "value_end_time": 0,
        "observation_start_time": -0.01,
        "observation_end_time": 0,
        "rate_accrual": 0.01,
        "applied_accrual": 0.01,
        "fixing_required": true,
        "fixing": 0.04,
        "fixing_available_time": -0.005
      },
      {
        "value_start_time": 0,
        "value_end_time": 0.01,
        "observation_start_time": 0,
        "observation_end_time": 0.01,
        "rate_accrual": 0.01,
        "applied_accrual": 0.01,
        "fixing_required": false
      }
    ],
    "observation_shift_weighting": "observation_period"
  },
  "projection_curve": {
    "times": [
      0.1,
      0.5,
      1.0,
      2.0
    ],
    "discount_factors": [
      0.9960079893439915,
      0.9801986733067553,
      0.9607894391523232,
      0.9231163463866358
    ],
    "extrapolate": false
  },
  "notional": 1000000,
  "gearing": 1,
  "spread": 0.001
}
```

### multicurve_swap — Dated fixing-aware multi-curve swap valuation

Value explicitly signed fixed, term-floating and compounded overnight legs on independent discount/projection curves with actual payment lags and optional separate zero-curve sensitivities.

Parameters: `discount_curve`, `projection_curves`, `notional`, `legs`, `include_todays_cashflows`, `include_observations`, `risk_bump`.

- Constant notional, single currency, European cashflows; legal trade terms and calendars are explicit rather than inferred.
- Projection aliases use the explicit string discount. Independent curve objects otherwise supply index forwards. No historic fixing may be forecast.
- Past payments are excluded; payments exactly at time zero are excluded unless include_todays_cashflows=true. Known fixings remain fixed under risk.

Hypothetical complete sample:

```json
{
  "discount_curve": {
    "times": [
      0.1,
      0.5,
      1.0,
      2.0
    ],
    "discount_factors": [
      0.9960079893439915,
      0.9801986733067553,
      0.9607894391523232,
      0.9231163463866358
    ],
    "extrapolate": false
  },
  "projection_curves": {
    "USD-SOFR": "discount"
  },
  "notional": 1000000,
  "legs": [
    {
      "kind": "fixed",
      "direction": "pay",
      "rate": 0.041,
      "coupons": [
        {
          "start_time": 0,
          "end_time": 0.5,
          "payment_time": 0.51,
          "accrual": 0.5
        }
      ]
    },
    {
      "kind": "overnight",
      "direction": "receive",
      "index": "USD-SOFR",
      "coupons": [
        {
          "start_time": 0,
          "end_time": 0.5,
          "payment_time": 0.51,
          "accrual": 0.5,
          "forecast_mode": "telescopic_future",
          "observation_shift_weighting": "observation_period"
        }
      ]
    }
  ],
  "risk_bump": 0.0001
}
```

### multicurve_bootstrap — OIS discount, term and basis curve calibration

Calibrate positive log-linear discount and ordered projection pseudo-discount curves from explicit zero/deposit/OIS/fixed-swap/basis coupon equations, with strict availability, identifiability and full final repricing gates.

Parameters: `discount_quotes`, `discount_projection_indices`, `projection_groups`, `repricing_tolerance`, `max_iterations`, `extrapolate`.

- Hypothetical sample quotes do not claim live OIS/basis market data. Zero anchors are explicitly zero-rate quotes, not mislabeled observed deposits.
- Discount curve calibrates first; ordered projection groups may depend only on discount aliases, themselves and earlier groups. Each new quote must identify a unique new pillar.
- All quote availability times must be <=0 on the declared knowledge-cutoff axis. Curve/coupon times are years from the separately declared model valuation date.
- accepted requires convergence and every input quote repricing within the stated decimal-rate tolerance. Negative rates/forwards are permitted; extrapolation is off by default.

Hypothetical complete sample:

```json
{
  "discount_quotes": [
    {
      "kind": "zero",
      "id": "short-anchor",
      "pillar_time": 0.1,
      "end_time": 0.1,
      "quote": 0.04,
      "available_time": 0
    },
    {
      "kind": "swap",
      "id": "OIS-0.5",
      "pillar_time": 0.51,
      "quote": 0.040402680053511615,
      "quote_leg": 0,
      "instrument": {
        "notional": 1.0,
        "legs": [
          {
            "kind": "fixed",
            "direction": "pay",
            "rate": 0,
            "coupons": [
              {
                "start_time": 0,
                "end_time": 0.5,
                "payment_time": 0.51,
                "accrual": 0.5
              }
            ]
          },
          {
            "kind": "overnight",
            "direction": "receive",
            "index": "USD-SOFR",
            "coupons": [
              {
                "start_time": 0,
                "end_time": 0.5,
                "payment_time": 0.51,
                "accrual": 0.5,
                "forecast_mode": "telescopic_future",
                "observation_shift_weighting": "observation_period"
              }
            ]
          }
        ]
      },
      "available_time": 0
    },
    {
      "kind": "swap",
      "id": "OIS-1.0",
      "pillar_time": 1.01,
      "quote": 0.04081077419238823,
      "quote_leg": 0,
      "instrument": {
        "notional": 1.0,
        "legs": [
          {
            "kind": "fixed",
            "direction": "pay",
            "rate": 0,
            "coupons": [
              {
                "start_time": 0,
                "end_time": 1.0,
                "payment_time": 1.01,
                "accrual": 1.0
              }
            ]
          },
          {
            "kind": "overnight",
            "direction": "receive",
            "index": "USD-SOFR",
            "coupons": [
              {
                "start_time": 0,
                "end_time": 1.0,
                "payment_time": 1.01,
                "accrual": 1.0,
                "forecast_mode": "telescopic_future",
                "observation_shift_weighting": "observation_period"
              }
            ]
          }
        ]
      },
      "available_time": 0
    }
  ],
  "discount_projection_indices": [
    "USD-SOFR"
  ],
  "projection_groups": [
    {
      "index": "USD-TERM3M",
      "quotes": [
        {
          "kind": "deposit",
          "id": "TERM-0.25",
          "pillar_time": 0.25,
          "start_time": 0,
          "end_time": 0.25,
          "accrual": 0.25,
          "quote": 0.050313806162537514,
          "available_time": 0
        },
        {
          "kind": "deposit",
          "id": "TERM-0.5",
          "pillar_time": 0.5,
          "start_time": 0,
          "end_time": 0.5,
          "accrual": 0.5,
          "quote": 0.05063024104885769,
          "available_time": 0
        },
        {
          "kind": "deposit",
          "id": "TERM-1.0",
          "pillar_time": 1.0,
          "start_time": 0,
          "end_time": 1.0,
          "accrual": 1.0,
          "quote": 0.051271096376024054,
          "available_time": 0
        }
      ]
    }
  ],
  "repricing_tolerance": 1e-09,
  "max_iterations": 200,
  "extrapolate": false
}
```

### multicurve_quote_risk — Multi-curve full-refit quote PV01

Bump each original calibration quote and rebuild the complete dependent discount/projection framework before repricing a fixing-aware instrument.

Parameters: `calibration`, `instrument`, `bump`.

- Central currency risk is (PV(down)-PV(up))/2 for the stated quote bump, default one basis point. Up-change is reported separately.
- Every scenario refits all dependent curves and must independently pass repricing. Supplied known historical fixings are unchanged.
- Risk supports at most 100 calibration quotes per request. Zero-anchor bumps are continuous-rate scenarios, not independent observed-deposit changes.

Hypothetical complete sample:

```json
{
  "calibration": {
    "discount_quotes": [
      {
        "kind": "zero",
        "id": "short-anchor",
        "pillar_time": 0.1,
        "end_time": 0.1,
        "quote": 0.04,
        "available_time": 0
      },
      {
        "kind": "swap",
        "id": "OIS-0.5",
        "pillar_time": 0.51,
        "quote": 0.040402680053511615,
        "quote_leg": 0,
        "instrument": {
          "notional": 1.0,
          "legs": [
            {
              "kind": "fixed",
              "direction": "pay",
              "rate": 0,
              "coupons": [
                {
                  "start_time": 0,
                  "end_time": 0.5,
                  "payment_time": 0.51,
                  "accrual": 0.5
                }
              ]
            },
            {
              "kind": "overnight",
              "direction": "receive",
              "index": "USD-SOFR",
              "coupons": [
                {
                  "start_time": 0,
                  "end_time": 0.5,
                  "payment_time": 0.51,
                  "accrual": 0.5,
                  "forecast_mode": "telescopic_future",
                  "observation_shift_weighting": "observation_period"
                }
              ]
            }
          ]
        },
        "available_time": 0
      },
      {
        "kind": "swap",
        "id": "OIS-1.0",
        "pillar_time": 1.01,
        "quote": 0.04081077419238823,
        "quote_leg": 0,
        "instrument": {
          "notional": 1.0,
          "legs": [
            {
              "kind": "fixed",
              "direction": "pay",
              "rate": 0,
              "coupons": [
                {
                  "start_time": 0,
                  "end_time": 1.0,
                  "payment_time": 1.01,
                  "accrual": 1.0
                }
              ]
            },
            {
              "kind": "overnight",
              "direction": "receive",
              "index": "USD-SOFR",
              "coupons": [
                {
                  "start_time": 0,
                  "end_time": 1.0,
                  "payment_time": 1.01,
                  "accrual": 1.0,
                  "forecast_mode": "telescopic_future",
                  "observation_shift_weighting": "observation_period"
                }
              ]
            }
          ]
        },
        "available_time": 0
      }
    ],
    "discount_projection_indices": [
      "USD-SOFR"
    ],
    "projection_groups": [
      {
        "index": "USD-TERM3M",
        "quotes": [
          {
            "kind": "deposit",
            "id": "TERM-0.25",
            "pillar_time": 0.25,
            "start_time": 0,
            "end_time": 0.25,
            "accrual": 0.25,
            "quote": 0.050313806162537514,
            "available_time": 0
          },
          {
            "kind": "deposit",
            "id": "TERM-0.5",
            "pillar_time": 0.5,
            "start_time": 0,
            "end_time": 0.5,
            "accrual": 0.5,
            "quote": 0.05063024104885769,
            "available_time": 0
          },
          {
            "kind": "deposit",
            "id": "TERM-1.0",
            "pillar_time": 1.0,
            "start_time": 0,
            "end_time": 1.0,
            "accrual": 1.0,
            "quote": 0.051271096376024054,
            "available_time": 0
          }
        ]
      }
    ],
    "repricing_tolerance": 1e-09,
    "max_iterations": 200,
    "extrapolate": false
  },
  "instrument": {
    "notional": 1000000,
    "legs": [
      {
        "kind": "fixed",
        "direction": "pay",
        "rate": 0.041,
        "coupons": [
          {
            "start_time": 0,
            "end_time": 0.5,
            "payment_time": 0.51,
            "accrual": 0.5
          }
        ]
      },
      {
        "kind": "overnight",
        "direction": "receive",
        "index": "USD-SOFR",
        "coupons": [
          {
            "start_time": 0,
            "end_time": 0.5,
            "payment_time": 0.51,
            "accrual": 0.5,
            "forecast_mode": "telescopic_future",
            "observation_shift_weighting": "observation_period"
          }
        ]
      }
    ]
  },
  "bump": 0.0001
}
```

### paper_portfolio — Paper cash/share ledger and attribution

Long-only single-currency event replay with weighted-average cost, cashflow-neutral unitized returns, marked drawdowns and P&L reconciliation.

Parameters: `base_currency`, `initial_cash`, `events`, `marks`.

- Synthetic sample; no broker orders are placed. Marks, fills, event ordering and source availability are supplied explicitly.
- Single currency, long only, no margin or implicit FX. Fees are expensed separately from weighted-average trade-price cost.
- External flows issue/redeem units at the explicitly marked pre-flow NAV. Mark events before flows are required to represent changing market prices; unobserved extrema are not invented.
- A split ratio changes quantity and the carried mark inversely while preserving aggregate cost. Dividends are declared total cash amounts, not per-share rates.

Hypothetical complete sample:

```json
{
  "base_currency": "CAD",
  "initial_cash": 10000,
  "events": [
    {
      "type": "mark",
      "prices": {
        "SYNTH": 100
      }
    },
    {
      "type": "fill",
      "symbol": "SYNTH",
      "quantity": 20,
      "price": 100,
      "fee": 1
    },
    {
      "type": "dividend",
      "symbol": "SYNTH",
      "amount": 10
    }
  ],
  "marks": {
    "SYNTH": 105
  }
}
```

### paper_rebalance — Post-cost paper rebalance proposal

Cash-feasible long-only target sizing with slippage, commission, fixed fees, optional lot rounding and sell-before-buy ordering.

Parameters: `base_currency`, `cash`, `positions`, `prices`, `target_weights`, `orders`, `commission_bps`, `slippage_bps`, `fixed_fee`, `allow_fractional`, `lot_size`.

- Simulated orders only. Input prices are explicit reference marks, not inferred executable liquidity or guaranteed fill prices.
- All holdings and targets share the declared base currency. Long-only target weights sum to at most one; remaining weight is cash.
- Proportional fees and slippage enter the post-cost target-equity equation. A piecewise fixed-fee solution is checked explicitly; infeasible targets reject.
- Nonfractional sizing rounds target holdings down to lots and can leave residual cash/tracking error; those deviations are reported.

Hypothetical complete sample:

```json
{
  "base_currency": "CAD",
  "cash": 10000,
  "positions": {},
  "prices": {
    "SYNTH_A": 100,
    "SYNTH_B": 50
  },
  "target_weights": {
    "SYNTH_A": 0.5,
    "SYNTH_B": 0.4
  },
  "commission_bps": 1,
  "slippage_bps": 2,
  "fixed_fee": 0,
  "allow_fractional": true,
  "lot_size": 1
}
```

### multi_period_portfolio — Multi-period cost-aware portfolio plan

Deterministic convex planning with declared interval moments, known future cash flows, fixed-initial-NAV exposure/turnover limits and an exact native first paper rebalance.

Parameters: `asset_ids`, `positions`, `prices`, `cash`, `base_currency`, `periods`, `terminal_date`, `risk_aversion`, `commission_bps`, `slippage_bps`, `fixed_fee`, `allow_fractional`, `tolerance`, `max_iterations`, `rho`.

- Declared per-interval simple return means/covariances; no annualization or statistical forecast validity is inferred. The objective rewards forecast terminal NAV minus a sum of stage covariance risk penalties, not a claimed exact terminal variance or stochastic recourse solution.
- Long-only single currency, 1 to 12 assets and 1 to 8 decision dates. All holdings/exposure/turnover bounds use frozen initial NAV units. Cash has lower bounds only; withdrawals must be financed before trading. First-date cash flow is zero.
- Fractional shares and zero fixed fees are mandatory. Buy/sell proportional costs exactly match native paper slippage/commission. Positive terminal cash value and cash-monotone constraints make artificial round trips suboptimal; actual net costs and every cash transition are independently rechecked.
- Native ADMM, numerical polishing and KKT gates supply numerical acceptance, not an infeasibility certificate. Actual native first-step sizing and the projected canonical trajectory must pass cash, exposure, turnover, objective and conservation gates. Rejected results expose no executable first step.
- Only the frozen first paper preview may be committed. Future trades, cash flows and returns are projections; a new observed-state plan is required at every later date. Initial and projected NAV are bounded by 1e12; each flow/reserve is at most1000 frozen initial NAV units; dates are Gregorian years1900 through2200.

Hypothetical complete sample:

```json
{
  "base_currency": "CAD",
  "asset_ids": [
    "SYNTH_A",
    "SYNTH_B"
  ],
  "positions": {},
  "prices": {
    "SYNTH_A": 100,
    "SYNTH_B": 50
  },
  "cash": 10000,
  "risk_aversion": 3,
  "commission_bps": 2,
  "slippage_bps": 3,
  "fixed_fee": 0,
  "allow_fractional": true,
  "periods": [
    {
      "date": "2026-12-07",
      "expected_returns": [
        0.02,
        0.01
      ],
      "covariance": [
        [
          0.01,
          0.002
        ],
        [
          0.002,
          0.005
        ]
      ],
      "cash_return": 0,
      "cash_flow": 0,
      "cash_floor": 100,
      "turnover_limit": 1
    },
    {
      "date": "2027-01-07",
      "expected_returns": [
        0.01,
        0.015
      ],
      "covariance": [
        [
          0.012,
          0.001
        ],
        [
          0.001,
          0.006
        ]
      ],
      "cash_return": 0,
      "cash_flow": -500,
      "cash_floor": 100,
      "turnover_limit": 1
    }
  ],
  "terminal_date": "2027-02-07"
}
```

### portfolio_optimize — Constrained mean-variance allocation

Convex mean-variance allocation with fully invested long-only box bounds, optional minimum expected return, and quadratic regularization toward prior holdings. Reports constraint and projected-gradient residuals.

Parameters: `covariance`, `expected_returns`, `risk_aversion`, `lower_bounds`, `upper_bounds`, `prior_weights`, `turnover_penalty`, `target_return`, `max_iterations`, `tolerance`.

- Input expected returns and covariance share the same horizon.
- Fully invested long-only allocation; no implicit sector/leverage/turnover cap.
- turnover_penalty is a quadratic L2 regularizer, not an L1 trading-cost model.
- Nonconverged output is an intermediate numerical result, not an accepted allocation.

Hypothetical complete sample:

```json
{
  "covariance": [
    [
      0.04,
      0.006
    ],
    [
      0.006,
      0.09
    ]
  ],
  "expected_returns": [
    0.06,
    0.09
  ],
  "risk_aversion": 3,
  "lower_bounds": [
    0,
    0
  ],
  "upper_bounds": [
    0.8,
    0.8
  ],
  "prior_weights": [
    0.5,
    0.5
  ],
  "turnover_penalty": 0.01
}
```

### black_litterman — Black-Litterman posterior estimates

Combines a market-equilibrium excess-return prior with absolute or relative Gaussian views, separating posterior mean uncertainty from predictive return covariance.

Parameters: `covariance`, `market_weights`, `risk_aversion`, `tau`, `views`, `view_returns`, `view_uncertainty`.

- Covariance is positive definite and all expectations/views use one horizon.
- Outputs expected excess returns, not absolute total returns.
- View uncertainty is a positive-definite covariance or positive diagonal vector; default is diagonal P(tau Sigma)P transpose.
- Posterior estimates do not themselves enforce portfolio constraints.

Hypothetical complete sample:

```json
{
  "covariance": [
    [
      0.04,
      0.006
    ],
    [
      0.006,
      0.09
    ]
  ],
  "market_weights": [
    0.6,
    0.4
  ],
  "risk_aversion": 2.5,
  "tau": 0.05,
  "views": [
    [
      1,
      -1
    ]
  ],
  "view_returns": [
    0.02
  ],
  "view_uncertainty": [
    0.003
  ]
}
```

### hrp — Hierarchical risk parity

Single-link correlation clustering and recursive bisection using inverse-variance cluster portfolios, with full linkage and leaf-order diagnostics.

Parameters: `covariance`.

- Positive-definite covariance with positive marginal variances.
- Correlation distance is sqrt((1-rho)/2); linkage uses condensed pairwise distances conceptually.
- HRP is a heuristic, not a mean-variance optimizer; tie/leaf ordering can affect allocations.

Hypothetical complete sample:

```json
{
  "covariance": [
    [
      0.04,
      0.006,
      0.002
    ],
    [
      0.006,
      0.09,
      0.004
    ],
    [
      0.002,
      0.004,
      0.025
    ]
  ]
}
```

### multi_asset_backtest — Publication-aware multi-asset simulation

Long-only cash/share accounting with drifting holdings, explicitly published target signals, delayed execution, post-fee target solving, and absorbing total-loss delistings.

Parameters: `prices`, `target_weights`, `availability_indices`, `execution_lag`, `commission_bps`, `slippage_bps`, `initial_cash`, `periods_per_year`, `confidence`, `liquidate_final`.

- Targets are long-only fractions summing to at most one; null means no new target.
- A target executes only after its availability close plus positive execution_lag.
- Cash earns zero interest; fixed proportional fees stand in for commission and slippage.
- No volume, borrowing, order-book, corporate-action, or execution-capacity model is inferred.
- Zero prices are explicit absorbing total-loss delistings, never missing data; initial prices must be positive.

Hypothetical complete sample:

```json
{
  "prices": [
    [
      100,
      100
    ],
    [
      100,
      100
    ],
    [
      110,
      90
    ],
    [
      121,
      81
    ],
    [
      121,
      90
    ]
  ],
  "target_weights": [
    [
      0.5,
      0.5
    ],
    null,
    null,
    [
      0,
      0
    ],
    null
  ],
  "availability_indices": [
    0,
    1,
    2,
    3,
    4
  ],
  "execution_lag": 1,
  "commission_bps": 1,
  "slippage_bps": 1,
  "initial_cash": 100000,
  "periods_per_year": 252,
  "liquidate_final": false
}
```

### nested_research — Nested purged ridge research protocol

Automated rolling outer prediction with training-only feature standardization, inner forward-purged hyperparameter validation, and complete candidate/fold evidence.

Parameters: `features`, `targets`, `label_end`, `feature_available_indices`, `outer_train_size`, `outer_test_size`, `inner_splits`, `ridge_alphas`, `gap`.

- Features and targets are supplied indexed observations; feature construction and true label endpoints remain user/provider assertions.
- Feature standardization and every fitted model use only their own eligible training rows. Labels must mature strictly before the validation/test start minus gap.
- This predicts targets and reports held-out squared error; it does not transform forecast accuracy into a trading profit claim.
- Late feature rows are skipped. Test targets are scored only when their label endpoints mature by the final input index.

Hypothetical complete sample:

```json
{
  "features": [
    [
      0
    ],
    [
      1
    ],
    [
      2
    ],
    [
      3
    ],
    [
      4
    ],
    [
      5
    ],
    [
      6
    ],
    [
      7
    ],
    [
      8
    ],
    [
      9
    ],
    [
      10
    ],
    [
      11
    ],
    [
      12
    ],
    [
      13
    ],
    [
      14
    ],
    [
      15
    ],
    [
      16
    ],
    [
      17
    ],
    [
      18
    ],
    [
      19
    ],
    [
      20
    ],
    [
      21
    ],
    [
      22
    ],
    [
      23
    ]
  ],
  "targets": [
    1,
    3,
    5,
    7,
    9,
    11,
    13,
    15,
    17,
    19,
    21,
    23,
    25,
    27,
    29,
    31,
    33,
    35,
    37,
    39,
    41,
    43,
    45,
    47
  ],
  "outer_train_size": 12,
  "outer_test_size": 4,
  "inner_splits": 2,
  "ridge_alphas": [
    0.01,
    0.1,
    1
  ],
  "gap": 0
}
```

### execution_backtest — Capacity-constrained multi-asset execution ledger

Cash/share simulation with explicit publication lag, partial carried orders, volume participation, spread/impact/commission, stale/halting masks, and split/dividend cashflows.

Parameters: `prices`, `volumes`, `target_weights`, `availability_indices`, `execution_lag`, `max_participation`, `commission_bps`, `spread_bps`, `impact_coefficient`, `daily_volatility`, `split_ratios`, `dividends`, `tradable`, `quote_age`, `max_quote_age`, `price_basis`, `cash_return_per_period`, `initial_cash`, `periods_per_year`, `confidence`, `liquidate_final`.

- Daily-bar volume capacity is retrospective realized capacity, not a live queue/fill model. Impact coefficients and daily volatility are supplied, not fitted here.
- Long-only fractional holdings and nonnegative cash; no borrow/shorting, permanent impact, stochastic fills or endogenous volume.
- Desired share orders are fixed at signal activation and carried until filled or superseded. Partial buys are scaled together to preserve the cash constraint.
- Only raw prices may apply explicit split/dividend actions. Stale/tradable masks block fills; supplied stale marks still value positions and no price is silently forward-filled.

Hypothetical complete sample:

```json
{
  "prices": [
    [
      100,
      100
    ],
    [
      100,
      100
    ],
    [
      101,
      99
    ],
    [
      102,
      98
    ],
    [
      103,
      100
    ]
  ],
  "volumes": [
    [
      1000,
      1000
    ],
    [
      1000,
      1000
    ],
    [
      1000,
      1000
    ],
    [
      1000,
      1000
    ],
    [
      1000,
      1000
    ]
  ],
  "target_weights": [
    [
      0.5,
      0.5
    ],
    null,
    null,
    [
      0,
      0
    ],
    null
  ],
  "max_participation": 0.1,
  "commission_bps": 1,
  "spread_bps": 5,
  "impact_coefficient": 0.1,
  "daily_volatility": [
    0.02,
    0.02
  ],
  "initial_cash": 100000,
  "price_basis": "raw"
}
```

### portfolio_revalue — Portfolio-wide full-revaluation stress

Instantaneous same-currency repricing of supported option, rate and credit positions under explicit underlying, volatility, rate and hazard shocks.

Parameters: `positions`, `scenarios`.

- All instrument values/quantities use consistent currency and notional units; no FX, time roll, funding, netting/closeout, XVA or scenario probabilities.
- Supports pricing, Heston, Black76/Bachelier, explicit bond/swap and credit-survival valuation; model calibration is not performed.
- Rate scenarios jointly shift discount/projection zero curves. Heston vol shifts affect square roots of initial/long-run variance, not vol-of-vol.
- Underlying/volatility shocks do not change pure rate/credit instruments; hazard shocks apply only to credit positions. Numerical acceptance failures remain explicit.

Hypothetical complete sample:

```json
{
  "positions": [
    {
      "model": "pricing",
      "quantity": 10,
      "params": {
        "spot": 100,
        "strike": 100,
        "rate": 0.03,
        "volatility": 0.2,
        "maturity": 1,
        "option": "call"
      }
    },
    {
      "model": "credit_survival",
      "quantity": 2,
      "params": {
        "hazard_times": [
          1,
          3,
          5
        ],
        "hazard_rates": [
          0.01,
          0.02,
          0.03
        ],
        "rate": 0.03,
        "maturity": 5,
        "notional": 100,
        "recovery_rate": 0.4
      }
    }
  ],
  "scenarios": [
    {
      "name": "Equity/rates/credit stress",
      "shocks": {
        "spot_relative": -0.15,
        "rate_shift": 0.01,
        "volatility_shift": 0.05,
        "hazard_multiplier": 2
      }
    },
    {
      "name": "Unchanged",
      "shocks": {}
    }
  ]
}
```

### published_rates_curve — Published discount-curve loading and dated roll

Load complete observed discount grids or explicitly continuous zero rates, convert and rebase in C++, retain original knots and evaluate requested discounts. Numerical loading is separate from market-par quote calibration.

Parameters: `curve`, `projection_curves`, `projection_indices`, `roll_time`, `query_times`.

- Published source grids and their economic identities must be verified by the source adapter; this method performs numerical loading, not an observed par-quote fit.
- All original nodes are retained; discount interpolation is log-linear with D(0)=1. A frozen-curve roll D(t+roll)/D(roll) is a model transformation, not a new market observation.
- Zero-rate inputs are annual decimal continuous rates on their explicitly supplied time axis. Negative rates and increasing positive discounts are permitted.
- At most100000 nodes per curve and200000 total source nodes. No automatic extrapolation; query and roll coverage are enforced.

Hypothetical complete sample:

```json
{
  "curve": {
    "times": [
      0.25,
      1,
      2
    ],
    "discount_factors": [
      0.9925280548191384,
      0.9704455335485082,
      0.9417645335842487
    ]
  },
  "projection_indices": [
    "CAD-CORRA"
  ],
  "roll_time": 0,
  "query_times": [
    0,
    0.5,
    1.5
  ]
}
```

### rates_curve — Deposit / swap yield-curve bootstrap

Positive discount-factor bootstrap with log-linear interpolation and quote repricing diagnostics.

Parameters: `deposits`, `swaps`, `query_times`, `extrapolate`.

- Spot-start single-curve deposit/par-swap valuation; accrual fractions and times are explicit inputs.
- Log-linear positive discount factors; no default extrapolation; negative rates/forwards permitted.
- Does not infer exchange calendars, OIS daily compounding, collateral or basis calibration.

Hypothetical complete sample:

```json
{
  "deposits": [
    {
      "maturity": 0.5,
      "rate": 0.04
    },
    {
      "maturity": 1,
      "rate": 0.041
    }
  ],
  "swaps": [
    {
      "maturity": 2,
      "rate": 0.042,
      "payment_times": [
        0.5,
        1,
        1.5,
        2
      ],
      "accruals": [
        0.5,
        0.5,
        0.5,
        0.5
      ]
    },
    {
      "maturity": 3,
      "rate": 0.043,
      "payment_times": [
        0.5,
        1,
        1.5,
        2,
        2.5,
        3
      ],
      "accruals": [
        0.5,
        0.5,
        0.5,
        0.5,
        0.5,
        0.5
      ]
    }
  ],
  "query_times": [
    0.25,
    0.5,
    1,
    1.5,
    2,
    2.5,
    3
  ]
}
```

### bond — Bond cashflows, yield and key-rate risk

Explicit cashflow PV, clean/dirty price, yield inversion, duration, convexity, DV01 and key-rate sensitivity.

Parameters: `cashflow_times`, `cashflows`, `curve_times`, `discount_factors`, `accrued`, `yield_frequency`, `market_price`, `extrapolate`.

- Times are years from settlement; cashflows/accrued share currency/notional units.
- YTM is nominal frequency-compounded; key-rate bumps shift continuous zero rates by one basis point.
- Nonnegative cashflows only; no embedded options, default recovery, accrued calculation or calendar generation.

Hypothetical complete sample:

```json
{
  "cashflow_times": [
    0.5,
    1,
    1.5,
    2
  ],
  "cashflows": [
    2,
    2,
    2,
    102
  ],
  "curve_times": [
    0.5,
    1,
    2,
    3
  ],
  "discount_factors": [
    0.9801986733067553,
    0.9607894391523232,
    0.9231163463866358,
    0.8869204367171575
  ],
  "accrued": 0,
  "yield_frequency": 2
}
```

### swap — Fixed / floating interest-rate swap

Explicit-schedule swap valuation with optional separate projection curve, par rate and joint curve PV01.

Parameters: `payment_times`, `accruals`, `curve_times`, `discount_factors`, `fixed_rate`, `notional`, `payer`, `spread`, `start_time`, `projection_times`, `projection_discounts`, `extrapolate`.

- Simple forward rates from projection discount factors; payer receives floating and pays fixed.
- Par rate includes the specified floating spread; risk jointly bumps discount and projection zero rates.
- No historic fixing, payment lag, overnight compounding or counterparty adjustments are inferred.

Hypothetical complete sample:

```json
{
  "payment_times": [
    0.5,
    1,
    1.5,
    2
  ],
  "accruals": [
    0.5,
    0.5,
    0.5,
    0.5
  ],
  "curve_times": [
    0.5,
    1,
    2,
    3
  ],
  "discount_factors": [
    0.9801986733067553,
    0.9607894391523232,
    0.9231163463866358,
    0.8869204367171575
  ],
  "fixed_rate": 0.04,
  "notional": 1000000,
  "payer": true
}
```

### option_models — Black76 / Bachelier forward options

Shifted lognormal and normal European forward-option pricing with analytical forward Greeks.

Parameters: `model`, `forward`, `strike`, `volatility`, `maturity`, `discount_factor`, `option`, `shift`.

- Black76 volatility is relative per sqrt(year); Bachelier volatility is in absolute forward units per sqrt(year).
- Black76 requires positive shifted forward/strike; Bachelier directly supports negative rates.
- Theta holds the input discount factor fixed; no calibrated smile dynamics or exercise optionality.

Hypothetical complete sample:

```json
{
  "model": "bachelier",
  "forward": -0.005,
  "strike": 0,
  "volatility": 0.01,
  "maturity": 2,
  "discount_factor": 0.97,
  "option": "call"
}
```

### sabr — SABR implied-volatility smile

Hagan shifted-lognormal asymptotic SABR smile and finite-grid strike-arbitrage diagnostics.

Parameters: `forward`, `strikes`, `maturity`, `alpha`, `beta`, `rho`, `nu`, `shift`, `discount_factor`.

- Hagan 2002 asymptotic shifted-lognormal implied volatility; supplied parameters are not automatically calibrated.
- Single-expiry finite-grid convexity/spread diagnostics do not certify an arbitrage-free surface.
- Large vol-of-vol times sqrt(maturity) produces an explicit approximation-validity warning.

Hypothetical complete sample:

```json
{
  "forward": 0.03,
  "strikes": [
    0.01,
    0.02,
    0.03,
    0.04,
    0.05
  ],
  "maturity": 2,
  "alpha": 0.035,
  "beta": 0.5,
  "rho": -0.25,
  "nu": 0.4,
  "shift": 0,
  "discount_factor": 0.94
}
```

### performance — Performance, PSR / DSR & block bootstrap

Performance attribution against a benchmark, nonnormal Sharpe diagnostics, and seeded circular moving-block percentile intervals.

Parameters: `returns`, `benchmark`, `periods_per_year`, `risk_free_per_period`, `confidence`, `benchmark_sharpe`, `trial_sharpes`, `bootstrap_samples`, `block_size`, `seed`.

- benchmark_sharpe and trial_sharpes are PER-OBSERVATION Sharpe estimates; reported Sharpe and its bootstrap interval are annualized.
- PSR/DSR moment formulas assume serial independence. DSR additionally assumes comparable independent trials and the complete trial history.
- Short hypothetical templates demonstrate the API and are insufficient evidence of predictive performance.

Hypothetical complete sample:

```json
{
  "returns": [
    0.01,
    -0.02,
    0.005,
    0.012,
    -0.008,
    0.003,
    0.02,
    -0.005,
    0.004,
    -0.003,
    0.011,
    0.001
  ],
  "periods_per_year": 252,
  "risk_free_per_period": 0,
  "benchmark_sharpe": 0,
  "bootstrap_samples": 500,
  "block_size": 3,
  "seed": 42
}
```

### purged_cv — Purged and embargoed validation splits

Chronological folds with closed-label-interval purging, optional gaps, embargo, and a default causal training policy.

Parameters: `label_start`, `label_end`, `n_splits`, `embargo`, `gap`, `forward_only`.

- Integer input indices represent information intervals; provide the true label end, including forward outcome horizons.
- Splits do not fit estimators. All transformations and tuning must be fit within training folds.
- A first causal fold may have no usable training rows. Nonforward folds train on future data and are not walk-forward simulations.

Hypothetical complete sample:

```json
{
  "label_end": [
    2,
    3,
    4,
    5,
    6,
    7,
    8,
    9,
    10,
    11,
    12,
    13
  ],
  "n_splits": 3,
  "embargo": 1,
  "gap": 0,
  "forward_only": true
}
```

### multiple_testing — Multiple-testing error control

Benjamini-Hochberg, Benjamini-Yekutieli, or Holm adjusted p-values and rejection decisions.

Parameters: `p_values`, `alpha`, `method`.

- Supply valid marginal p-values for the complete testing family, including failed research trials.
- BH requires independence or suitable positive dependence; BY and Holm support arbitrary dependence with different error targets.

Hypothetical complete sample:

```json
{
  "p_values": [
    0.001,
    0.01,
    0.04,
    0.2
  ],
  "alpha": 0.05,
  "method": "by"
}
```

### attribution — Brinson-Fachler attribution

Reconciled single-period allocation, selection, and interaction effects against a bucketed benchmark.

Parameters: `portfolio_weights`, `benchmark_weights`, `portfolio_returns`, `benchmark_returns`.

- Both weight vectors must sum to one and represent beginning-of-period exposures.
- Bucket return observations must be aligned. Multi-period linking and costs are not inferred.

Hypothetical complete sample:

```json
{
  "portfolio_weights": [
    0.6,
    0.4
  ],
  "benchmark_weights": [
    0.5,
    0.5
  ],
  "portfolio_returns": [
    0.1,
    0.02
  ],
  "benchmark_returns": [
    0.08,
    0.03
  ]
}
```

### execution_model — Execution impact & Almgren-Chriss schedules

Parameterized square-root transaction-cost scenarios or a discrete linear-impact risk/cost liquidation schedule.

Parameters: `model`, `quantity`, `price`, `adv`, `daily_volatility`, `spread_bps`, `commission_bps`, `impact_coefficient`, `horizon_days`, `intervals`, `horizon`, `temporary_impact`, `price_volatility`, `risk_aversion`.

- Impact coefficients and liquidity are explicit user assumptions, not measured fills or calibrated venue estimates.
- Almgren-Chriss mode omits permanent impact, drift, volume caps and stochastic liquidity.
- This module performs execution research only; it sends no broker orders.

Hypothetical complete sample:

```json
{
  "model": "almgren_chriss",
  "quantity": 10000,
  "intervals": 20,
  "horizon": 1,
  "temporary_impact": 1e-05,
  "price_volatility": 2,
  "risk_aversion": 1e-06
}
```

### risk_backtest — VaR coverage and exception-independence validation

Kupiec coverage and Christoffersen first-order independence/conditional coverage, with explicit sparse-state diagnostics.

Parameters: `losses`, `var_forecasts`, `confidence`, `test_level`.

- Each loss and VaR forecast must be aligned in the same units; forecasts must be generated before their loss periods.
- One-period, nonoverlapping outcomes and constant nominal confidence; strict loss>VaR breaches.
- P values use chi-square asymptotics. Unvisited or uninformative transition states give null independence/conditional results; no ES or regulatory approval claim.

Hypothetical complete sample:

```json
{
  "losses": [
    0.01,
    -0.005,
    0.025,
    0.008,
    0.012,
    0.03,
    -0.01,
    0.009,
    0.011,
    0.024,
    0.005,
    0.006
  ],
  "var_forecasts": [
    0.02,
    0.02,
    0.02,
    0.02,
    0.02,
    0.02,
    0.02,
    0.02,
    0.02,
    0.02,
    0.02,
    0.02
  ],
  "confidence": 0.95,
  "test_level": 0.05
}
```

### factor_model — Multifactor regression with Newey-West inference

Column-pivoted Householder QR with Bartlett HAC coefficient covariance, residuals, and asymptotic inference.

Parameters: `factors`, `y`, `intercept`, `hac_lags`, `small_sample`.

- Rows are consecutive equally spaced, information-aligned observations.
- Normal asymptotic HAC inference; no clustered or multiple-testing correction.
- Rank deficiency is rejected, not silently regularized.

Hypothetical complete sample:

```json
{
  "factors": [
    [
      1,
      0
    ],
    [
      2,
      1
    ],
    [
      3,
      -1
    ],
    [
      4,
      2
    ],
    [
      5,
      -2
    ],
    [
      6,
      1
    ],
    [
      7,
      0
    ],
    [
      8,
      2
    ]
  ],
  "y": [
    0.012,
    0.021,
    0.024,
    0.043,
    0.039,
    0.053,
    0.061,
    0.072
  ],
  "intercept": true,
  "hac_lags": 1,
  "small_sample": true
}
```

### covariance_model — Covariance estimation and principal components

Sample, finite-history EWMA, and OAS shrinkage covariance with correlations, eigenvectors, and conditioning diagnostics.

Parameters: `returns`, `method`, `decay`, `center`, `components`.

- Per-observation covariance; no annualization.
- OAS uses the simplified scikit-learn convention, Gaussian-moment scaled-identity shrinkage.
- EWMA is a normalized weighted population moment; sample centered covariance uses n-1.

Hypothetical complete sample:

```json
{
  "returns": [
    [
      0.01,
      0.02,
      -0.002
    ],
    [
      -0.01,
      0.02,
      0.004
    ],
    [
      0.01,
      -0.02,
      0.001
    ],
    [
      -0.01,
      -0.02,
      0.003
    ],
    [
      0.005,
      0.01,
      -0.001
    ]
  ],
  "method": "oas",
  "decay": 0.94,
  "center": true,
  "components": 3
}
```

### garch — GARCH(1,1) conditional volatility

Stationary Gaussian conditional variance filtering, deterministic multi-start QMLE, standardized residuals, and variance forecasts.

Parameters: `returns`, `fit`, `mean`, `omega`, `alpha`, `beta`, `forecast_steps`, `max_iterations`.

- Fitting requires 30 observations; example filters supplied hypothetical parameters.
- Mean is supplied or a plug-in sample mean, not jointly optimized.
- Convergence is local; parameter inference and historical out-of-sample replay are not claimed.

Hypothetical complete sample:

```json
{
  "returns": [
    0.01,
    -0.02,
    0.005,
    0.012,
    -0.008,
    0.003
  ],
  "fit": false,
  "mean": 0,
  "omega": 2e-06,
  "alpha": 0.08,
  "beta": 0.9,
  "forecast_steps": 10
}
```

### risk_model — Gaussian and filtered historical portfolio risk

One-period VaR and expected shortfall, Gaussian component risk, EWMA-filtered historical scenarios, and explicit stress shocks.

Parameters: `returns`, `weights`, `method`, `covariance_method`, `confidence`, `decay`, `portfolio_value`, `scenarios`, `center`.

- Linear per-observation exposures; gross exposure at most 100 times portfolio value.
- Filtered scenarios preserve empirical simultaneous residual vectors; full-sample calibration is not historical replay.
- Component diagnostics are explicitly Gaussian in both modes; no regulatory capital claim.

Hypothetical complete sample:

```json
{
  "returns": [
    [
      0.01,
      0.02
    ],
    [
      -0.01,
      0.02
    ],
    [
      0.01,
      -0.02
    ],
    [
      -0.01,
      -0.02
    ],
    [
      0.005,
      0.01
    ]
  ],
  "weights": [
    0.6,
    0.4
  ],
  "method": "gaussian",
  "covariance_method": "oas",
  "confidence": 0.99,
  "portfolio_value": 1000000,
  "scenarios": [
    [
      -0.1,
      -0.15
    ],
    [
      0.02,
      -0.08
    ]
  ],
  "center": true
}
```

### ssvi_surface — Globally controlled SSVI surface and pricing

Evaluate a validated modified-power-law SSVI surface with theorem-based all-strike/static-arbitrage sufficient conditions, explicit maturity policies and analytic prices, strike density and frozen-surface Greeks.

Parameters: `surface`, `queries`.

- Inputs are hypothetical examples. Explicit forward and discount factors are required at each query.
- The certificate covers all real log-moneyness and every supported expiry; no extrapolation beyond final node unless flat_forward_variance is selected.
- Calendar monotonicity is in normalized call/forward moneyness coordinates, not arbitrary caller-supplied raw carry curves.
- Greeks distinguish fixed local Black volatility from frozen SSVI parameters; neither implies a calibrated spot-volatility dynamic.

Hypothetical complete sample:

```json
{
  "surface": {
    "rho": -0.4,
    "eta": 0.6,
    "gamma": 0.3,
    "maturities": [
      0.25,
      1.0,
      2.0
    ],
    "atm_total_variances": [
      0.015,
      0.045,
      0.085
    ],
    "extrapolation": "none"
  },
  "queries": [
    {
      "maturity": 0.5,
      "forward": 100,
      "discount_factor": 1,
      "strike": 100,
      "option": "call"
    }
  ]
}
```

### ssvi_calibrate — Joint arbitrage-controlled SSVI calibration

Fit rho, eta, gamma and monotone ATM total-variance nodes jointly to multi-expiry bid/ask midpoints. Entire expiry and strike holdouts never initialize nodes or shape parameters. Fit/convergence and analytic arbitrage certificates are distinct acceptance gates.

Parameters: `quotes`, `holdout_expiries`, `extrapolation`, `max_iterations`, `starts`, `tolerance`, `price_floor`, `max_train_spread_rmse`, `min_train_within_bid_ask_fraction`, `max_holdout_spread_rmse`, `min_holdout_within_bid_ask_fraction`, `max_evaluations`.

- Hypothetical generated quotes demonstrate the contract; no market fit or investment evidence is implied.
- Quotes require explicit maturity, forward, discount_factor, strike, bid and ask; option defaults to call; holdout is a boolean strike holdout.
- Whole-expiry holdouts are excluded from node construction, initial estimates and optimization. Their predictions use the training surface only.
- This conservative family need not fit arbitrary market quotes. Downstream approved use requires accepted=true, including optimizer, training and each present holdout group.
- Parameter identification is a local diagnostic; successful local multistart fitting is not a proof of uniqueness.

Hypothetical complete sample:

```json
{
  "quotes": [
    {
      "id": "0.25-80",
      "maturity": 0.25,
      "forward": 100,
      "discount_factor": 1,
      "strike": 80,
      "bid": 20.226713337281645,
      "ask": 20.27671333728164,
      "option": "call",
      "holdout": false
    },
    {
      "id": "0.25-90",
      "maturity": 0.25,
      "forward": 100,
      "discount_factor": 1,
      "strike": 90,
      "bid": 11.382701176321524,
      "ask": 11.432701176321524,
      "option": "call",
      "holdout": true
    },
    {
      "id": "0.25-95",
      "maturity": 0.25,
      "forward": 100,
      "discount_factor": 1,
      "strike": 95,
      "bid": 7.744438735258042,
      "ask": 7.794438735258042,
      "option": "call",
      "holdout": false
    },
    {
      "id": "0.25-100",
      "maturity": 0.25,
      "forward": 100,
      "discount_factor": 1,
      "strike": 100,
      "bid": 4.857973070306434,
      "ask": 4.907973070306435,
      "option": "call",
      "holdout": false
    },
    {
      "id": "0.25-105",
      "maturity": 0.25,
      "forward": 100,
      "discount_factor": 1,
      "strike": 105,
      "bid": 2.781675269144755,
      "ask": 2.8316752691447546,
      "option": "call",
      "holdout": false
    },
    {
      "id": "0.25-110",
      "maturity": 0.25,
      "forward": 100,
      "discount_factor": 1,
      "strike": 110,
      "bid": 1.442829776445381,
      "ask": 1.4928297764453808,
      "option": "call",
      "holdout": false
    },
    {
      "id": "0.25-120",
      "maturity": 0.25,
      "forward": 100,
      "discount_factor": 1,
      "strike": 120,
      "bid": 0.277941005897857,
      "ask": 0.327941005897857,
      "option": "call",
      "holdout": false
    },
    {
      "id": "0.5-80",
      "maturity": 0.5,
      "forward": 100,
      "discount_factor": 1,
      "strike": 80,
      "bid": 20.68185358846346,
      "ask": 20.73185358846346,
      "option": "call",
      "holdout": false
    },
    {
      "id": "0.5-90",
      "maturity": 0.5,
      "forward": 100,
      "discount_factor": 1,
      "strike": 90,
      "bid": 12.43271925013868,
      "ask": 12.48271925013868,
      "option": "call",
      "holdout": true
    },
    {
      "id": "0.5-95",
      "maturity": 0.5,
      "forward": 100,
      "discount_factor": 1,
      "strike": 95,
      "bid": 9.048821658088931,
      "ask": 9.098821658088932,
      "option": "call",
      "holdout": false
    },
    {
      "id": "0.5-100",
      "maturity": 0.5,
      "forward": 100,
      "discount_factor": 1,
      "strike": 100,
      "bid": 6.276266802851941,
      "ask": 6.326266802851942,
      "option": "call",
      "holdout": false
    },
    {
      "id": "0.5-105",
      "maturity": 0.5,
      "forward": 100,
      "discount_factor": 1,
      "strike": 105,
      "bid": 4.135521176777237,
      "ask": 4.185521176777238,
      "option": "call",
      "holdout": false
    },
    {
      "id": "0.5-110",
      "maturity": 0.5,
      "forward": 100,
      "discount_factor": 1,
      "strike": 110,
      "bid": 2.5838650415330755,
      "ask": 2.6338650415330753,
      "option": "call",
      "holdout": false
    },
    {
      "id": "0.5-120",
      "maturity": 0.5,
      "forward": 100,
      "discount_factor": 1,
      "strike": 120,
      "bid": 0.8571741023852549,
      "ask": 0.907174102385255,
      "option": "call",
      "holdout": false
    },
    {
      "id": "1.0-80",
      "maturity": 1.0,
      "forward": 100,
      "discount_factor": 1,
      "strike": 80,
      "bid": 21.72866546057238,
      "ask": 21.778665460572377,
      "option": "call",
      "holdout": false
    },
    {
      "id": "1.0-90",
      "maturity": 1.0,
      "forward": 100,
      "discount_factor": 1,
      "strike": 90,
      "bid": 14.198008328545091,
      "ask": 14.248008328545092,
      "option": "call",
      "holdout": true
    },
    {
      "id": "1.0-95",
      "maturity": 1.0,
      "forward": 100,
      "discount_factor": 1,
      "strike": 95,
      "bid": 11.073719645052085,
      "ask": 11.123719645052086,
      "option": "call",
      "holdout": false
    },
    {
      "id": "1.0-100",
      "maturity": 1.0,
      "forward": 100,
      "discount_factor": 1,
      "strike": 100,
      "bid": 8.422002662322816,
      "ask": 8.472002662322817,
      "option": "call",
      "holdout": false
    },
    {
      "id": "1.0-105",
      "maturity": 1.0,
      "forward": 100,
      "discount_factor": 1,
      "strike": 105,
      "bid": 6.2433085500687096,
      "ask": 6.29330855006871,
      "option": "call",
      "holdout": false
    },
    {
      "id": "1.0-110",
      "maturity": 1.0,
      "forward": 100,
      "discount_factor": 1,
      "strike": 110,
      "bid": 4.511591281891937,
      "ask": 4.561591281891937,
      "option": "call",
      "holdout": false
    },
    {
      "id": "1.0-120",
      "maturity": 1.0,
      "forward": 100,
      "discount_factor": 1,
      "strike": 120,
      "bid": 2.18759264046007,
      "ask": 2.2375926404600697,
      "option": "call",
      "holdout": false
    },
    {
      "id": "2.0-80",
      "maturity": 2.0,
      "forward": 100,
      "discount_factor": 1,
      "strike": 80,
      "bid": 23.736478269246575,
      "ask": 23.786478269246572,
      "option": "call",
      "holdout": false
    },
    {
      "id": "2.0-90",
      "maturity": 2.0,
      "forward": 100,
      "discount_factor": 1,
      "strike": 90,
      "bid": 16.959583243978564,
      "ask": 17.00958324397856,
      "option": "call",
      "holdout": true
    },
    {
      "id": "2.0-95",
      "maturity": 2.0,
      "forward": 100,
      "discount_factor": 1,
      "strike": 95,
      "bid": 14.086267339592586,
      "ask": 14.136267339592587,
      "option": "call",
      "holdout": false
    },
    {
      "id": "2.0-100",
      "maturity": 2.0,
      "forward": 100,
      "discount_factor": 1,
      "strike": 100,
      "bid": 11.565003841992661,
      "ask": 11.615003841992662,
      "option": "call",
      "holdout": false
    },
    {
      "id": "2.0-105",
      "maturity": 2.0,
      "forward": 100,
      "discount_factor": 1,
      "strike": 105,
      "bid": 9.388247175917966,
      "ask": 9.438247175917967,
      "option": "call",
      "holdout": false
    },
    {
      "id": "2.0-110",
      "maturity": 2.0,
      "forward": 100,
      "discount_factor": 1,
      "strike": 110,
      "bid": 7.538628306806961,
      "ask": 7.588628306806962,
      "option": "call",
      "holdout": false
    },
    {
      "id": "2.0-120",
      "maturity": 2.0,
      "forward": 100,
      "discount_factor": 1,
      "strike": 120,
      "bid": 4.715015517552308,
      "ask": 4.765015517552309,
      "option": "call",
      "holdout": false
    }
  ],
  "holdout_expiries": [
    0.5
  ],
  "extrapolation": "none",
  "max_iterations": 100,
  "starts": 4
}
```

### kalman_filter — Local-level Kalman filter and RTS smoother

Gaussian local-level filtering with missing measurements, innovation likelihood, and explicitly retrospective optional smoothing.

Parameters: `observations`, `process_variance`, `observation_variance`, `initial_mean`, `initial_variance`, `smooth`.

- Gaussian random-walk latent level with independent Gaussian measurement noise.
- Parameters are supplied; filtered state uses the current observation, predicted state does not.
- Optional RTS smoothing explicitly uses future observations and is unsuitable as a causal feature.

Hypothetical complete sample:

```json
{
  "observations": [
    100,
    100.5,
    99.8,
    null,
    100.2,
    101.1,
    100.9
  ],
  "process_variance": 0.05,
  "observation_variance": 0.5,
  "initial_mean": 100,
  "initial_variance": 1,
  "smooth": false
}
```

### stationarity — Augmented Dickey-Fuller unit-root test

ADF regression with constant or trend, fixed/AIC lag selection, and MacKinnon unit-root response-surface inference.

Parameters: `series`, `regression`, `lags`, `max_lags`.

- Equally spaced univariate series; standard ADF null is a unit root.
- MacKinnon N=1 inference is not calibrated for cointegration-regression residuals.
- Finite-sample critical values and asymptotic p approximations are reported separately; structural breaks/repeated tests remain concerns.

Hypothetical complete sample:

```json
{
  "series": [
    1.2,
    0.9,
    0.4,
    -0.1,
    0.3,
    0.5,
    0.1,
    -0.3,
    -0.2,
    0.2,
    0.6,
    0.1,
    -0.1,
    0.2,
    0.4,
    0.3,
    -0.2,
    0.1,
    -0.4,
    -0.1,
    0.3,
    0.2,
    0.1,
    -0.3,
    -0.1,
    0.2,
    0.1,
    0.4,
    0.2,
    -0.2
  ],
  "regression": "constant",
  "lags": "aic",
  "max_lags": 3
}
```

### ou_model — Ornstein-Uhlenbeck exact-transition calibration

Conditional AR(1) Gaussian estimation mapped to exact continuous-time mean-reversion parameters and forecasts when admissible.

Parameters: `series`, `dt`, `forecast_steps`.

- dt is equal observation spacing in caller-chosen time units.
- Only fitted phi in (0,1) has a stationary scalar OU mapping; invalid conversions are null.
- Fitted mean reversion is not a calibrated stationarity/cointegration test or executable trading signal.

Hypothetical complete sample:

```json
{
  "series": [
    1.2,
    0.9,
    0.4,
    -0.1,
    0.3,
    0.5,
    0.1,
    -0.3,
    -0.2,
    0.2,
    0.6,
    0.1,
    -0.1,
    0.2,
    0.4,
    0.3
  ],
  "dt": 1,
  "forecast_steps": 10
}
```

## Complete source catalog and setup fields

An entry marked manual/candidate is not a working automated integration. Provider credentials and saved user values are never included here.

### bank_of_canada — Bank of Canada Valet

State: `implemented`. Free tier: True.

No credential fields declared.

Limitations: Provider quotas, coverage and rights apply; verify entitlement before storage or display.

Docs url: https://www.bankofcanada.ca/valet/docs

Terms url: https://www.bankofcanada.ca/terms/

Provider parameter template:

```json
{
  "series": "FXUSDCAD",
  "limit": 60
}
```

### fred — FRED

State: `implemented`. Free tier: True.

- `api_key`: API key; required; masked.

Limitations: A free registered key is required. Individual series may have third-party rights. Latest revisions are not historical vintages.

Docs url: https://fred.stlouisfed.org/docs/api/fred/

Terms url: https://fred.stlouisfed.org/legal/

Provider parameter template:

```json
{
  "series": "DGS10",
  "limit": 100
}
```

### alfred — ALFRED historical vintages

State: `implemented`. Free tier: True.

- `api_key`: API key; required; masked.

Limitations: Explicit vintage dates required. Day-level vintage metadata does not establish an intraday publication timestamp.

Docs url: https://fred.stlouisfed.org/docs/api/fred/realtime_period.html

Terms url: https://fred.stlouisfed.org/docs/api/fred/realtime_period.html

Provider parameter template:

```json
{
  "series": "GDP",
  "realtime_start": "2025-01-30",
  "realtime_end": "2025-01-30",
  "limit": 100
}
```

### world_bank — World Bank Indicators

State: `implemented`. Free tier: True.

No credential fields declared.

Limitations: Provider quotas, coverage and rights apply; verify entitlement before storage or display.

Docs url: https://datahelpdesk.worldbank.org/knowledgebase/articles/889392

Terms url: https://datahelpdesk.worldbank.org/knowledgebase/articles/889392

Provider parameter template:

```json
{
  "country": "CAN",
  "indicator": "NY.GDP.MKTP.CD",
  "limit": 100
}
```

### kraken — Kraken public OHLC

State: `implemented`. Free tier: True.

No credential fields declared.

Limitations: At most 720 recent venue-specific candles; current unfinished candle excluded. No exchange keys needed for public data.

Docs url: https://docs.kraken.com/api/docs/rest-api/get-ohlc-data/

Terms url: https://docs.kraken.com/api/docs/rest-api/get-ohlc-data/

Provider parameter template:

```json
{
  "symbol": "XBTUSD",
  "interval": 1440
}
```

### coinbase — Coinbase Exchange candles

State: `implemented`. Free tier: True.

No credential fields declared.

Limitations: At most 300 venue-specific candles. No account key required for this public endpoint.

Docs url: https://docs.cdp.coinbase.com/api-reference/exchange-api/rest-api/products/get-product-candles

Terms url: https://docs.cdp.coinbase.com/api-reference/exchange-api/rest-api/products/get-product-candles

Provider parameter template:

```json
{
  "symbol": "BTC-USD",
  "granularity": 86400
}
```

### binance — Binance spot klines

State: `implemented`. Free tier: True.

No credential fields declared.

Limitations: Geographical restrictions and venue terms apply. Do not circumvent unavailable venue access.

Docs url: https://developers.binance.com/docs/binance-spot-api-docs/rest-api/market-data-endpoints

Terms url: https://developers.binance.com/docs/binance-spot-api-docs/rest-api/market-data-endpoints

Provider parameter template:

```json
{
  "symbol": "BTCUSDT",
  "interval": "1d",
  "limit": 100
}
```

### defillama — DeFiLlama chain TVL

State: `implemented`. Free tier: True.

No credential fields declared.

Limitations: Aggregate historical TVL. Attribution/provenance and endpoint coverage vary; premium data is separate.

Docs url: https://defillama.com/docs/api

Terms url: https://defillama.com/docs/api

Provider parameter template:

```json
{
  "chain": "Ethereum"
}
```

### sec_edgar — SEC EDGAR submissions and company facts

State: `implemented`. Free tier: True.

- `user_agent`: Name/organization and contact email for SEC User-Agent; required; nonsecret setup field.

Limitations: No API key. Identifying User-Agent required. Bounded single-company requests only; recent submissions exclude older history shards. For facts select dataset=companyfacts and concept=Revenues.

Docs url: https://www.sec.gov/search-filings/edgar-application-programming-interfaces

Terms url: https://www.sec.gov/about/privacy-information

Provider parameter template:

```json
{
  "cik": "0000320193",
  "dataset": "submissions"
}
```

### alpha_vantage — Alpha Vantage daily prices

State: `implemented`. Free tier: True.

- `api_key`: API key; required; masked.

Limitations: Free key and quota required. Implemented method is TIME_SERIES_DAILY (unadjusted), not every provider product.

Docs url: https://www.alphavantage.co/documentation/

Terms url: https://www.alphavantage.co/documentation/

Provider parameter template:

```json
{
  "symbol": "IBM"
}
```

### alpaca — Alpaca IEX daily stock bars

State: `implemented`. Free tier: True.

- `api_key`: API key; required; masked.
- `api_secret`: API secret; required; masked.

Limitations: IEX-only equity daily bars. Free feed is not consolidated SIP. Data endpoint only; no broker order placement.

Docs url: https://docs.alpaca.markets/docs/about-market-data-api

Terms url: https://docs.alpaca.markets/docs/about-market-data-api

Provider parameter template:

```json
{
  "symbol": "AAPL",
  "limit": 100,
  "start": "2026-01-01"
}
```

### tiingo — Tiingo daily prices

State: `implemented`. Free tier: True.

- `api_key`: API key; required; masked.

Limitations: Provider quotas, coverage and rights apply; verify entitlement before storage or display.

Docs url: https://www.tiingo.com/documentation/general/overview

Terms url: https://www.tiingo.com/documentation/general/overview

Provider parameter template:

```json
{
  "symbol": "AAPL",
  "start": "2026-01-01"
}
```

### massive — Massive (formerly Polygon.io) daily aggregates

State: `implemented`. Free tier: True.

- `api_key`: API key; required; masked.

Limitations: Coverage and historical range are subscription dependent. This adapter retrieves stock aggregates only.

Docs url: https://massive.com/docs/rest/stocks/aggregates/custom-bars

Terms url: https://massive.com/docs/rest/stocks/aggregates/custom-bars

Provider parameter template:

```json
{
  "symbol": "AAPL",
  "start": "2026-01-01",
  "end": "2026-02-01",
  "limit": 100
}
```

### twelve_data — Twelve Data daily time series

State: `implemented`. Free tier: True.

- `api_key`: API key; required; masked.

Limitations: Provider quotas, coverage and rights apply; verify entitlement before storage or display.

Docs url: https://twelvedata.com/docs

Terms url: https://twelvedata.com/docs

Provider parameter template:

```json
{
  "symbol": "AAPL",
  "limit": 100
}
```

### nasdaq_data_link — Nasdaq Data Link datasets

State: `implemented`. Free tier: True.

- `api_key`: API key; required; masked.

Limitations: Each dataset has separate license/availability. Sample dataset identifier is illustrative and may need replacing.

Docs url: https://docs.data.nasdaq.com/

Terms url: https://docs.data.nasdaq.com/

Provider parameter template:

```json
{
  "dataset": "FRED/GDP",
  "limit": 100
}
```

### openfigi — OpenFIGI identifier mapping

State: `implemented`. Free tier: True.

- `api_key`: API key; optional; masked.

Limitations: Optional free API key is requested during setup for higher quotas. Current mappings do not establish historical identifier coverage.

Docs url: https://www.openfigi.com/api/documentation

Terms url: https://www.openfigi.com/api/documentation

Provider parameter template:

```json
{
  "id_type": "TICKER",
  "symbol": "AAPL"
}
```

### finnhub — Finnhub company news

State: `implemented`. Free tier: True.

- `api_key`: API key; required; masked.

Limitations: Adapter covers company-news metadata. Fundamentals/transcripts/estimates require separate methods and plan entitlement.

Docs url: https://finnhub.io/docs/api/company-news

Terms url: https://finnhub.io/docs/api/company-news

Provider parameter template:

```json
{
  "symbol": "AAPL",
  "start": "2026-01-01",
  "end": "2026-01-07"
}
```

### bls — US Bureau of Labor Statistics

State: `implemented`. Free tier: True.

- `api_key`: API key; optional; masked.

Limitations: Optional free registration key requested at setup. Registered and anonymous quotas/ranges differ. Revised values are not vintage history.

Docs url: https://www.bls.gov/developers/

Terms url: https://www.bls.gov/developers/

Provider parameter template:

```json
{
  "series": "CUUR0000SA0",
  "start_year": "2025",
  "end_year": "2026"
}
```

### bea — US Bureau of Economic Analysis NIPA

State: `implemented`. Free tier: True.

- `api_key`: API key; required; masked.

Limitations: Provider quotas, coverage and rights apply; verify entitlement before storage or display.

Docs url: https://apps.bea.gov/api/signup/

Terms url: https://apps.bea.gov/api/signup/

Provider parameter template:

```json
{
  "table": "T10101",
  "year": "2025"
}
```

### census — US Census ACS

State: `implemented`. Free tier: True.

- `api_key`: API key; required; masked.

Limitations: Census requires a registered free API key for all data queries under its May 2026 policy. Adapter covers ACS one-year state-level tables; latest datasets depend on release calendar.

Docs url: https://www.census.gov/data/developers/data-sets.html

Terms url: https://www.census.gov/data/developers/data-sets.html

Provider parameter template:

```json
{
  "year": "2024",
  "variable": "B01003_001E"
}
```

### eia — US Energy Information Administration

State: `implemented`. Free tier: True.

- `api_key`: API key; required; masked.

Limitations: Free registered API key required; adapter covers daily data endpoints with a value measure. Dataset schemas vary.

Docs url: https://www.eia.gov/opendata/documentation.php

Terms url: https://www.eia.gov/opendata/documentation.php

Provider parameter template:

```json
{
  "dataset": "petroleum/pri/spt",
  "limit": 100
}
```

### usda_nass — USDA NASS Quick Stats

State: `implemented`. Free tier: True.

- `api_key`: API key; required; masked.

Limitations: Free key required. National-level records; narrow commodity/year to avoid response-size limits.

Docs url: https://quickstats.nass.usda.gov/api

Terms url: https://quickstats.nass.usda.gov/api

Provider parameter template:

```json
{
  "commodity": "CORN",
  "year": "2025"
}
```

### cftc — CFTC Commitments of Traders

State: `implemented`. Free tier: True.

- `api_key`: Optional Socrata app token; optional; masked.

Limitations: Disaggregated futures-only dataset (6dca-aqww). Report positions are delayed; report date is not first publication time.

Docs url: https://publicreporting.cftc.gov/

Terms url: https://publicreporting.cftc.gov/

Provider parameter template:

```json
{
  "limit": 100
}
```

### ecb — ECB exchange rates

State: `implemented`. Free tier: True.

No credential fields declared.

Limitations: Adapter covers EXR CSV series; other SDMX dataflows require separate schema mapping.

Docs url: https://data.ecb.europa.eu/help/api/overview

Terms url: https://data.ecb.europa.eu/help/api/overview

Provider parameter template:

```json
{
  "series": "D.USD.EUR.SP00.A",
  "limit": 100
}
```

### gdelt — GDELT DOC article discovery

State: `implemented`. Free tier: True.

No credential fields declared.

Limitations: DOC 2.0 article-link search over the last day. Duplicates and source bias apply. Does not license article full text.

Docs url: https://blog.gdeltproject.org/gdelt-doc-2-0-api-debuts/

Terms url: https://blog.gdeltproject.org/gdelt-doc-2-0-api-debuts/

Provider parameter template:

```json
{
  "query": "inflation",
  "limit": 50
}
```

### github — GitHub repository releases

State: `implemented`. Free tier: True.

- `api_key`: Optional GitHub read-only token; optional; masked.

Limitations: Read-only public release metadata; optional token improves limits. No account write actions.

Docs url: https://docs.github.com/en/rest/releases/releases

Terms url: https://docs.github.com/en/rest/releases/releases

Provider parameter template:

```json
{
  "repository": "microsoft/vscode",
  "limit": 30
}
```

### npm — npm package downloads

State: `implemented`. Free tier: True.

No credential fields declared.

Limitations: Previous-month downloads are noisy adoption proxies, not revenue or users.

Docs url: https://github.com/npm/registry/blob/main/docs/download-counts.md

Terms url: https://github.com/npm/registry/blob/main/docs/download-counts.md

Provider parameter template:

```json
{
  "package": "react"
}
```

### clinicaltrials — ClinicalTrials.gov API v2

State: `implemented`. Free tier: True.

No credential fields declared.

Limitations: Trial sponsor updates may lag real events. Current records are not a historical point-in-time trial database.

Docs url: https://clinicaltrials.gov/data-api/api

Terms url: https://clinicaltrials.gov/data-api/api

Provider parameter template:

```json
{
  "query": "diabetes",
  "limit": 50
}
```

### openfda — openFDA drug enforcement reports

State: `implemented`. Free tier: True.

- `api_key`: API key; required; masked.

Limitations: Free API key requested/required by this client. Reports do not establish causality or incidence.

Docs url: https://open.fda.gov/apis/authentication/

Terms url: https://open.fda.gov/apis/authentication/

Provider parameter template:

```json
{
  "limit": 100
}
```

### federal_register — Federal Register documents

State: `implemented`. Free tier: True.

No credential fields declared.

Limitations: Public API metadata only. Publication date, effective date and final-rule status are distinct.

Docs url: https://www.federalregister.gov/developers/documentation/api/v1

Terms url: https://www.federalregister.gov/developers/documentation/api/v1

Provider parameter template:

```json
{
  "query": "energy",
  "limit": 50
}
```

### usaspending — USAspending contract awards

State: `implemented`. Free tier: True.

No credential fields declared.

Limitations: Bounded contract-award search. Awards are not recognized revenue; action dates and revisions matter.

Docs url: https://api.usaspending.gov/docs/endpoints

Terms url: https://api.usaspending.gov/docs/endpoints

Provider parameter template:

```json
{
  "query": "semiconductor",
  "limit": 50
}
```

### noaa — NOAA Climate Data Online

State: `implemented`. Free tier: True.

- `api_key`: Free NOAA CDO token; required; masked.

Limitations: GHCND station observations only; free token required. Other NOAA datasets need different adapters.

Docs url: https://www.ncei.noaa.gov/cdo-web/webservices/v2

Terms url: https://www.ncei.noaa.gov/cdo-web/webservices/v2

Provider parameter template:

```json
{
  "station": "GHCND:USW00094728",
  "start": "2026-01-01",
  "end": "2026-01-07",
  "limit": 100
}
```

### tfl — Transport for London road disruptions

State: `implemented`. Free tier: True.

- `api_key`: Optional TfL app key; optional; masked.

Limitations: Current roadway disruptions, not historic store footfall. Optional app key requested during setup.

Docs url: https://api.tfl.gov.uk/

Terms url: https://api.tfl.gov.uk/

Provider parameter template:

```json
{}
```

### bluesky — Bluesky public post search

State: `implemented`. Free tier: True.

No credential fields declared.

Limitations: Personal research from public search snapshots; not a complete firehose or guaranteed historical coverage. Anonymous access is provider-controlled.

Docs url: https://bsky.network/docs/api-directory/

Terms url: https://docs.bsky.app/docs/api/app-bsky-feed-search-posts

Provider parameter template:

```json
{
  "query": "inflation",
  "limit": 50
}
```

### ontario_511 — Ontario 511 roadway events

State: `implemented`. Free tier: True.

- `api_key`: API key; required; masked.

Limitations: Free developer key required. Roadway events only; not private retail CCTV or a footfall panel.

Docs url: https://511on.ca/developers/doc

Terms url: https://511on.ca/developers/doc

Provider parameter template:

```json
{}
```

### custom_rest — Bring your own REST API

State: `configurable`. Free tier: False.

- `api_key`: Provider API key / access token; optional; masked.

Limitations: Public HTTPS JSON endpoints only, redirects disabled. User chooses none/bearer/header/query authentication and records_path. Credentials are never included in stored request metadata.

Docs url: https://www.rfc-editor.org/rfc/rfc9110

Terms url: https://www.rfc-editor.org/rfc/rfc9110

Provider parameter template:

```json
{
  "endpoint": "https://api.example.com/v1/data",
  "auth": "bearer",
  "records_path": "data",
  "query": {}
}
```

### yahoo_finance — Yahoo Finance / yfinance

State: `manual`. Free tier: True.

No credential fields declared.

Limitations: Unofficial wrapper; download permitted personal-use files externally and import CSV. No dependable licensed commercial adapter.

Docs url: https://github.com/ranaroussi/yfinance

Terms url: https://github.com/ranaroussi/yfinance

Provider parameter template:

```json
{}
```

### stooq — Stooq

State: `manual`. Free tier: True.

No credential fields declared.

Limitations: Manual CSV import. Automated downloads may be browser/CAPTCHA gated; client does not bypass access controls.

Docs url: https://stooq.com/

Terms url: https://stooq.com/

Provider parameter template:

```json
{}
```

### sec_archive — SEC filing archive / Forms 4, 13F, 13D/G

State: `manual`. Free tier: True.

No credential fields declared.

Limitations: Use official archive links or import downloaded files. SEC submissions adapter indexes filing metadata; form-specific parsing is pending.

Docs url: https://www.sec.gov/edgar

Terms url: https://www.sec.gov/edgar

Provider parameter template:

```json
{}
```

### sedar_plus — SEDAR+

State: `manual`. Free tier: True.

No credential fields declared.

Limitations: Official document/search export import. No documented general-purpose public API established.

Docs url: https://www.sedarplus.ca/

Terms url: https://www.sedarplus.ca/

Provider parameter template:

```json
{}
```

### issuer_ir — Company investor-relations sites

State: `manual`. Free tier: True.

No credential fields declared.

Limitations: Issuer-specific official downloads; preserve publication times and source URL. No generic website scraper.

Docs url: https://www.sec.gov/edgar/searchedgar/companysearch

Terms url: https://www.sec.gov/edgar/searchedgar/companysearch

Provider parameter template:

```json
{}
```

### aqr — AQR Data Library

State: `manual`. Free tier: True.

No credential fields declared.

Limitations: Import permitted downloaded research datasets. Dataset-specific terms apply; not a live price feed.

Docs url: https://www.aqr.com/Insights/Datasets

Terms url: https://www.aqr.com/Insights/Datasets

Provider parameter template:

```json
{}
```

### occ — OCC public reports

State: `manual`. Free tier: True.

No credential fields declared.

Limitations: Import official reports. Public summaries are not full OPRA quote/trade history.

Docs url: https://www.theocc.com/market-data/market-data-reports

Terms url: https://www.theocc.com/market-data/market-data-reports

Provider parameter template:

```json
{}
```

### finra — FINRA Developer Center / fixed income

State: `manual`. Free tier: True.

No credential fields declared.

Limitations: Dataset-specific credentials and entitlements; configure authorized REST endpoint with custom_rest. TRACE and short-interest products differ.

Docs url: https://developer.finra.org/

Terms url: https://developer.finra.org/

Provider parameter template:

```json
{}
```

### issuer_rss — Issuer newsrooms / regulatory RSS

State: `manual`. Free tier: True.

No credential fields declared.

Limitations: Source-specific feed import; link originals instead of republishing article text.

Docs url: https://www.sec.gov/about/developer-resources

Terms url: https://www.sec.gov/about/developer-resources

Provider parameter template:

```json
{}
```

### indeed_hiring_lab — Indeed Hiring Lab

State: `manual`. Free tier: True.

No credential fields declared.

Limitations: Import datasets under each repository license; aggregate hiring research rather than a complete jobs feed.

Docs url: https://github.com/hiring-lab

Terms url: https://github.com/hiring-lab

Provider parameter template:

```json
{}
```

### product_reviews — Product pages / review sites

State: `manual`. Free tier: True.

No credential fields declared.

Limitations: User-authorized feeds/files only; no general scraper or assumed reuse permission.

Docs url: https://www.rfc-editor.org/rfc/rfc9309

Terms url: https://www.rfc-editor.org/rfc/rfc9309

Provider parameter template:

```json
{}
```

### copernicus — Copernicus Data Space Sentinel

State: `manual`. Free tier: True.

No credential fields declared.

Limitations: Connect an authorized STAC/OData endpoint using custom_rest or import metadata/files. Raster processing and authenticated asset downloads are pending.

Docs url: https://documentation.dataspace.copernicus.eu/

Terms url: https://documentation.dataspace.copernicus.eu/

Provider parameter template:

```json
{}
```

### landsat — USGS Landsat

State: `manual`. Free tier: True.

No credential fields declared.

Limitations: Import official imagery/metadata; dataset-specific account workflow. Typical 30 m data cannot resolve individual cars.

Docs url: https://www.usgs.gov/landsat-missions/landsat-data-access

Terms url: https://www.usgs.gov/landsat-missions/landsat-data-access

Provider parameter template:

```json
{}
```

### nasa_earthdata — NASA Earthdata / GIBS

State: `manual`. Free tier: True.

No credential fields declared.

Limitations: Import permitted metadata/rasters or configure provider API. OAuth and raster workflow not built into this adapter.

Docs url: https://www.earthdata.nasa.gov/data/tools/gibs

Terms url: https://www.earthdata.nasa.gov/data/tools/gibs

Provider parameter template:

```json
{}
```

### municipal_open_data — Municipal open-data portals

State: `manual`. Free tier: True.

No credential fields declared.

Limitations: Use custom_rest for JSON portals or import official CSVs. Each municipality has its own schema, rights and cadence.

Docs url: https://www.opendatasoft.com/

Terms url: https://www.opendatasoft.com/

Provider parameter template:

```json
{}
```

### marine_cadastre — NOAA Marine Cadastre AIS

State: `manual`. Free tier: True.

No credential fields declared.

Limitations: Download/import permitted AIS files; streaming and large geospatial ingest are pending.

Docs url: https://marinecadastre.gov/ais/

Terms url: https://marinecadastre.gov/ais/

Provider parameter template:

```json
{}
```

### canadabuys — CanadaBuys

State: `manual`. Free tier: True.

No credential fields declared.

Limitations: Import official export files or configure an authorized documented feed; no scraping.

Docs url: https://canadabuys.canada.ca/en/tender-opportunities

Terms url: https://canadabuys.canada.ca/en/tender-opportunities

Provider parameter template:

```json
{}
```

### uspto — USPTO Open Data Portal

State: `manual`. Free tier: True.

No credential fields declared.

Limitations: User registration/current API product required; configure documented REST feed. No assumed legacy endpoint.

Docs url: https://data.uspto.gov/

Terms url: https://data.uspto.gov/

Provider parameter template:

```json
{}
```

### broker_apis — Interactive Brokers / other broker APIs

State: `manual`. Free tier: True.

No credential fields declared.

Limitations: Account-specific gateway/OAuth setup and exchange permissions. No order routes or broker execution implemented.

Docs url: https://www.interactivebrokers.com/campus/ibkr-api-page/

Terms url: https://www.interactivebrokers.com/campus/ibkr-api-page/

Provider parameter template:

```json
{}
```

### earnings_calendar — EarningsCalendar.net

State: `manual`. Free tier: False.

- `api_key`: API key; required; masked.

Limitations: BYO contract/account. Configure an authorized JSON REST endpoint with custom_rest; provider-specific OAuth, pagination and schema mapping may require an additional adapter. No prepaid entitlement or automatic redistribution rights.

Docs url: https://api.earningscalendar.net/documentation

Terms url: https://api.earningscalendar.net/documentation

Provider parameter template:

```json
{}
```

### reddit — Reddit Data API

State: `manual`. Free tier: False.

- `api_key`: API key; required; masked.

Limitations: BYO contract/account. Configure an authorized JSON REST endpoint with custom_rest; provider-specific OAuth, pagination and schema mapping may require an additional adapter. No prepaid entitlement or automatic redistribution rights.

Docs url: https://redditinc.com/policies/data-api-terms

Terms url: https://redditinc.com/policies/data-api-terms

Provider parameter template:

```json
{}
```

### x_api — X API

State: `manual`. Free tier: False.

- `api_key`: API key; required; masked.

Limitations: BYO contract/account. Configure an authorized JSON REST endpoint with custom_rest; provider-specific OAuth, pagination and schema mapping may require an additional adapter. No prepaid entitlement or automatic redistribution rights.

Docs url: https://docs.x.com/

Terms url: https://docs.x.com/

Provider parameter template:

```json
{}
```

### planet — Planet imagery

State: `manual`. Free tier: False.

- `api_key`: API key; required; masked.

Limitations: BYO contract/account. Configure an authorized JSON REST endpoint with custom_rest; provider-specific OAuth, pagination and schema mapping may require an additional adapter. No prepaid entitlement or automatic redistribution rights.

Docs url: https://docs.planet.com/

Terms url: https://docs.planet.com/

Provider parameter template:

```json
{}
```

### maxar — Maxar imagery

State: `manual`. Free tier: False.

- `api_key`: API key; required; masked.

Limitations: BYO contract/account. Configure an authorized JSON REST endpoint with custom_rest; provider-specific OAuth, pagination and schema mapping may require an additional adapter. No prepaid entitlement or automatic redistribution rights.

Docs url: https://developers.maxar.com/

Terms url: https://developers.maxar.com/

Provider parameter template:

```json
{}
```

### airbus — Airbus imagery

State: `manual`. Free tier: False.

- `api_key`: API key; required; masked.

Limitations: BYO contract/account. Configure an authorized JSON REST endpoint with custom_rest; provider-specific OAuth, pagination and schema mapping may require an additional adapter. No prepaid entitlement or automatic redistribution rights.

Docs url: https://www.intelligence-airbusds.com/

Terms url: https://www.intelligence-airbusds.com/

Provider parameter template:

```json
{}
```

### global_fishing_watch — Global Fishing Watch

State: `manual`. Free tier: False.

- `api_key`: API key; required; masked.

Limitations: BYO contract/account. Configure an authorized JSON REST endpoint with custom_rest; provider-specific OAuth, pagination and schema mapping may require an additional adapter. No prepaid entitlement or automatic redistribution rights.

Docs url: https://globalfishingwatch.org/our-apis/documentation

Terms url: https://globalfishingwatch.org/our-apis/documentation

Provider parameter template:

```json
{}
```

### opensky — OpenSky Network

State: `manual`. Free tier: False.

- `api_key`: API key; required; masked.

Limitations: BYO contract/account. Configure an authorized JSON REST endpoint with custom_rest; provider-specific OAuth, pagination and schema mapping may require an additional adapter. No prepaid entitlement or automatic redistribution rights.

Docs url: https://openskynetwork.github.io/opensky-api/

Terms url: https://openskynetwork.github.io/opensky-api/

Provider parameter template:

```json
{}
```

### placer_ai — Placer.ai

State: `manual`. Free tier: False.

- `api_key`: API key; required; masked.

Limitations: BYO contract/account. Configure an authorized JSON REST endpoint with custom_rest; provider-specific OAuth, pagination and schema mapping may require an additional adapter. No prepaid entitlement or automatic redistribution rights.

Docs url: https://www.placer.ai/

Terms url: https://www.placer.ai/

Provider parameter template:

```json
{}
```

### consumer_edge — Consumer Edge

State: `manual`. Free tier: False.

- `api_key`: API key; required; masked.

Limitations: BYO contract/account. Configure an authorized JSON REST endpoint with custom_rest; provider-specific OAuth, pagination and schema mapping may require an additional adapter. No prepaid entitlement or automatic redistribution rights.

Docs url: https://www.consumeredge.com/

Terms url: https://www.consumeredge.com/

Provider parameter template:

```json
{}
```

### similarweb — Similarweb

State: `manual`. Free tier: False.

- `api_key`: API key; required; masked.

Limitations: BYO contract/account. Configure an authorized JSON REST endpoint with custom_rest; provider-specific OAuth, pagination and schema mapping may require an additional adapter. No prepaid entitlement or automatic redistribution rights.

Docs url: https://developers.similarweb.com/

Terms url: https://developers.similarweb.com/

Provider parameter template:

```json
{}
```

### crucix_live — Crucix Live

State: `candidate`. Free tier: True.

No credential fields declared.

Limitations: A public website is not a documented reusable feed. Verify API stability, provenance, history and reuse rights before enabling. No scraper or presumed connector.

Docs url: https://crucix.live/

Terms url: https://crucix.live/

Provider parameter template:

```json
{}
```

### world_monitor — World Monitor

State: `candidate`. Free tier: True.

No credential fields declared.

Limitations: A public website is not a documented reusable feed. Verify API stability, provenance, history and reuse rights before enabling. No scraper or presumed connector.

Docs url: https://worldmonitor.app/

Terms url: https://worldmonitor.app/

Provider parameter template:

```json
{}
```

### osiris_ai — Osiris AI

State: `candidate`. Free tier: True.

No credential fields declared.

Limitations: A public website is not a documented reusable feed. Verify API stability, provenance, history and reuse rights before enabling. No scraper or presumed connector.

Docs url: https://osirisai.live/

Terms url: https://osirisai.live/

Provider parameter template:

```json
{}
```

### google_trends — Google Trends

State: `candidate`. Free tier: True.

No credential fields declared.

Limitations: A public website is not a documented reusable feed. Verify API stability, provenance, history and reuse rights before enabling. No scraper or presumed connector.

Docs url: https://developers.google.com/search/apis/trends

Terms url: https://developers.google.com/search/apis/trends

Provider parameter template:

```json
{}
```

### nyfed_rates — New York Fed reference rates

State: `implemented`. Free tier: True.

No credential fields declared.

Limitations: Official published overnight reference rates. Effective dates are not publication timestamps. No OIS term curve or forward-rate quotes are inferred.

Docs url: https://markets.newyorkfed.org/static/docs/markets-api.html

Terms url: https://www.newyorkfed.org/terms-of-use

Provider parameter template:

```json
{
  "rate": "sofr",
  "limit": 30
}
```

### nasdaq_symbols — Nasdaq Trader current symbol directories

State: `implemented`. Free tier: True.

No credential fields declared.

Limitations: Current US listing snapshots only. Symbol-based aliases are not permanent security identifiers or a historical delisted universe. Reuse rights require review.

Docs url: https://www.nasdaqtrader.com/trader.aspx?id=symboldirdefs

Terms url: https://www.nasdaqtrader.com/Trader.aspx?id=Legal

Provider parameter template:

```json
{}
```

### deribit_options — Deribit public option quotes

State: `implemented`. Free tier: True.

No credential fields declared.

Limitations: Venue-specific current option snapshots. Bid/ask and mark quotes remain distinct; BTC/ETH premiums require explicit USD conversion and forward/discount conventions. No OPRA equity-options coverage.

Docs url: https://docs.deribit.com/

Terms url: https://www.deribit.com/pages/information/terms-and-conditions

Provider parameter template:

```json
{
  "currency": "BTC"
}
```

### ibkr_gateway — IBKR local Gateway market data

State: `implemented`. Free tier: False.

- `port`: Local Gateway port (default 5000); optional; nonsecret setup field.
- `tls_certificate_sha256`: Verified local TLS certificate SHA256 (optional with trusted certificate); optional; nonsecret setup field.

Limitations: Read-only local market data only; no accounts, balances, positions, orders, authentication automation or session POSTs. TLS verification is strict unless an exact certificate pin was explicitly configured. Snapshots may be delayed, frozen or incomplete. Live account/entitlement validation requires your authenticated local Gateway.

Docs url: https://www.interactivebrokers.com/docs/web-api/authentication/cpgw/installation-authentication

Terms url: https://www.interactivebrokers.com/docs/web-api/getting-started

Provider parameter template:

```json
{
  "mode": "contracts",
  "symbols": [
    "IBM"
  ]
}
```

### sec_companyfacts — SEC XBRL company fundamentals ledger

State: `implemented`. Free tier: True.

- `user_agent`: Your name/organization and contact email for SEC User-Agent; required; nonsecret setup field.

Limitations: Typed whole-entity standardized XBRL facts, preserving accession revisions, period start/end and original units. No custom/segment dimensions, fiscal-quarter/TTM inference or fabricated filing-day publication times. Up to 10,000 filtered facts and 8 MiB source response. Exact concept required (default Assets); all matching revisions retained.

Docs url: https://www.sec.gov/search-filings/edgar-application-programming-interfaces

Terms url: https://www.sec.gov/about/privacy-information

Provider parameter template:

```json
{
  "cik": "0000320193",
  "taxonomy": "us-gaap",
  "concept": "Assets",
  "unit": "USD"
}
```

### alpha_listings — Alpha Vantage historical listing status

State: `implemented`. Free tier: True.

- `api_key`: Your Alpha Vantage API key; required; masked.

Limitations: No permanent security/issuer IDs, original-vintage guarantee, delisting proceeds or index-constituent history. Exact CSV schema and dates are validated without silent row dropping. Default terms are private individual noncommercial use; commercial/redistribution rights require separate agreement.

Docs url: https://www.alphavantage.co/documentation/#listing-status

Terms url: https://www.alphavantage.co/terms_of_service/

Provider parameter template:

```json
{
  "state": "active"
}
```

### sharadar_tickers — Sharadar security master (own subscription)

State: `implemented`. Free tier: False.

- `api_key`: Your Sharadar API key (licensed scope); required; masked.

Limitations: Optional BYO subscription. Offline-fixture validated only, no paid/live requests performed. Full historical scope, terminal outcomes and original publication vintages are not guaranteed. Prices/actions stay unbound to permanent IDs until reviewed master linkage. No automatic retries, pages or bulk redirects.

Docs url: https://sharadar.com/docs/tickers

Terms url: https://sharadar.com/terms

Provider parameter template:

```json
{
  "table": "stocks",
  "limit": 1000,
  "skip": 0
}
```

### sharadar_actions — Sharadar corporate actions (own subscription)

State: `implemented`. Free tier: False.

- `api_key`: Your Sharadar API key (licensed scope); required; masked.

Limitations: Optional BYO subscription. Offline-fixture validated only, no paid/live requests performed. Full historical scope, terminal outcomes and original publication vintages are not guaranteed. Prices/actions stay unbound to permanent IDs until reviewed master linkage. No automatic retries, pages or bulk redirects.

Docs url: https://sharadar.com/docs/actions

Terms url: https://sharadar.com/terms

Provider parameter template:

```json
{
  "from": "2019-01-01",
  "to": "2019-01-07",
  "limit": 1000,
  "skip": 0,
  "ticker": "AAPL"
}
```

### sharadar_stocks — Sharadar stock prices (own subscription)

State: `implemented`. Free tier: False.

- `api_key`: Your Sharadar API key (licensed scope); required; masked.

Limitations: Optional BYO subscription. Offline-fixture validated only, no paid/live requests performed. Full historical scope, terminal outcomes and original publication vintages are not guaranteed. Prices/actions stay unbound to permanent IDs until reviewed master linkage. No automatic retries, pages or bulk redirects.

Docs url: https://sharadar.com/docs/stocks

Terms url: https://sharadar.com/terms

Provider parameter template:

```json
{
  "from": "2019-01-01",
  "to": "2019-01-07",
  "limit": 1000,
  "skip": 0,
  "ticker": "AAPL"
}
```

### sharadar_funds — Sharadar fund prices (own subscription)

State: `implemented`. Free tier: False.

- `api_key`: Your Sharadar API key (licensed scope); required; masked.

Limitations: Optional BYO subscription. Offline-fixture validated only, no paid/live requests performed. Full historical scope, terminal outcomes and original publication vintages are not guaranteed. Prices/actions stay unbound to permanent IDs until reviewed master linkage. No automatic retries, pages or bulk redirects.

Docs url: https://sharadar.com/docs/funds

Terms url: https://sharadar.com/terms

Provider parameter template:

```json
{
  "from": "2019-01-01",
  "to": "2019-01-07",
  "limit": 1000,
  "skip": 0,
  "ticker": "SPY"
}
```

### eris_sofr — Eris public SOFR curve and cashflow bundle

State: `implemented`. Free tier: True.

No credential fields declared.

Limitations: Public vendor end-of-day par coupons, forecast cashflows, model discount factors and future holiday tables. Exact file dates only; not executable swap quotes or an independent curve at every date. Research/storage/display permissions remain explicit setup choices.

Docs url: https://www.erisfutures.com/index.php/forum/ftp-site-guide

Terms url: https://www.erisfutures.com/

Provider parameter template:

```json
{}
```

### nyfed_sofr_fixings — New York Fed SOFR fixing history

State: `implemented`. Free tier: True.

No credential fields declared.

Limitations: Official overnight decimal ACT/360 observations. Availability is conservative snapshot receipt, not inferred original publication. Revisions and gaps remain explicit; no OIS forward curve is inferred.

Docs url: https://www.newyorkfed.org/markets/reference-rates/sofr

Terms url: https://www.newyorkfed.org/terms-of-use

Provider parameter template:

```json
{
  "start_date": "2026-11-01",
  "end_date": "2026-12-04"
}
```

### nyfed_sofr_index — New York Fed SOFR index and averages

State: `implemented`. Free tier: True.

No credential fields declared.

Limitations: Realized compounded index and backward-looking averages for independent compounding checks. Index rounding is explicit. Snapshot receipt does not certify original historical availability or provide forward-looking rates.

Docs url: https://www.newyorkfed.org/markets/reference-rates/sofr-averages-and-index

Terms url: https://www.newyorkfed.org/terms-of-use

Provider parameter template:

```json
{
  "start_date": "2026-11-01",
  "end_date": "2026-12-04"
}
```

### boc_corra — Bank of Canada CORRA fixing history

State: `implemented`. Free tier: True.

No credential fields declared.

Limitations: Official Valet AVG.INTWO daily CORRA, percent converted to decimal ACT/365F. Received historical snapshot can contain revisions; original publication vintage is unverified. No forward OIS curve is inferred.

Docs url: https://www.bankofcanada.ca/rates/interest-rates/corra/

Terms url: https://www.bankofcanada.ca/terms/

Provider parameter template:

```json
{
  "start_date": "2026-04-01",
  "end_date": "2026-12-04"
}
```

### boc_corra_index — Bank of Canada CORRA Compounded Index

State: `implemented`. Free tier: True.

No credential fields declared.

Limitations: Realized compounded index for rounding-aware independent checks. Index levels remain unscaled. Informational, received-vintage data; not a forward curve.

Docs url: https://www.bankofcanada.ca/rates/interest-rates/corra/

Terms url: https://www.bankofcanada.ca/terms/

Provider parameter template:

```json
{
  "start_date": "2026-11-02",
  "end_date": "2026-12-04"
}
```

### ecb_estr — ECB euro short-term rate ESTR history

State: `implemented`. Free tier: True.

No credential fields declared.

Limitations: Official weighted-trimmed-mean ESTR, decimal ACT/360. Conservative snapshot availability; no assumed original publication timestamps or automatic OIS projection curve.

Docs url: https://data.ecb.europa.eu/data/datasets/EST/EST.B.EU000A2X2A25.WT

Terms url: https://www.ecb.europa.eu/services/disclaimer/html/index.en.html

Provider parameter template:

```json
{
  "start_date": "2026-11-02",
  "end_date": "2026-12-04"
}
```

### boe_sonia — Bank of England delayed SONIA history

State: `implemented`. Free tier: True.

No credential fields declared.

Limitations: IUDSOIA daily SONIA, decimal ACT/365F. Free database data is delayed until the business day after first publication. Source terms remain applicable; observed receipt, not scheduled publication, controls fixing eligibility.

Docs url: https://www.bankofengland.co.uk/statistics/details/further-details-about-wholesale-interbank-sterling-market-data/

Terms url: https://www.bankofengland.co.uk/legal

Provider parameter template:

```json
{
  "start_date": "2026-11-02",
  "end_date": "2026-12-04"
}
```

### boj_tona — Bank of Japan TONA overnight average history

State: `implemented`. Free tier: True.

No credential fields declared.

Limitations: FM01 STRDCLUCON daily uncollateralized overnight average, decimal ACT/365F. No monthly average, policy target or daily high/low substitution. Snapshot receipt cannot establish original publication vintage.

Docs url: https://www.stat-search.boj.or.jp/ssi/docs/info/nme_aphelp_en.html

Terms url: https://www.stat-search.boj.or.jp/info/api_notice_en.html

Provider parameter template:

```json
{
  "start_date": "2026-11-02",
  "end_date": "2026-12-04"
}
```

### rba_aonia — RBA actual overnight cash rate AONIA history

State: `implemented`. Free tier: True.

No credential fields declared.

Limitations: Table F1 FIRMMCRID actual interbank overnight cash rate, decimal ACT/365F, distinct from the cash-rate target. Received-vintage data only; no forward OIS curve is supplied. Uses the separately published official F1 XLSX workbook; the CSV endpoint returned HTTP 403 in this installation and is not retried automatically.

Docs url: https://www.rba.gov.au/statistics/cash-rate/

Terms url: https://www.rba.gov.au/copyright/

Provider parameter template:

```json
{
  "start_date": "2026-11-02",
  "end_date": "2026-12-04"
}
```

### snb_saron — SNB full-precision SARON closing history

State: `implemented`. Free tier: True.

No credential fields declared.

Limitations: Exact D0(H0) closing SARON at up to six percentage decimals, separate from rounded displays. Received SNB history can be stale and excludes known administrator-correction dates. Missing/current values are not filled. Original SIX use conditions remain applicable; no institutional rights are asserted.

Docs url: https://data.snb.ch/en/topics/ziredev/cube/zirepo

Terms url: https://www.snb.ch/en/services-events/disclaimer

Provider parameter template:

```json
{
  "start_date": "2026-11-02",
  "end_date": "2026-12-04"
}
```

### rbnz_nziona — RBNZ Official Cash Rate NZIONA observations

State: `implemented`. Free tier: True.

No credential fields declared.

Limitations: Official B2 daily OCR series INM.DP1.N, decimal ACT/365F. NZIONA contractually references OCR, distinct from overnight interbank cash rate and realized NZONIA. Daily source file from 2018, one-business-day publication lag, conservative observed-receipt eligibility; no sparse-policy-history forward fill.

Docs url: https://www.rbnz.govt.nz/statistics/series/exchange-and-interest-rates/wholesale-interest-rates

Terms url: https://www.rbnz.govt.nz/terms-and-conditions

Provider parameter template:

```json
{
  "start_date": "2026-11-02",
  "end_date": "2026-12-04"
}
```

### bis_nziona — BIS secondary publication of RBNZ OCR / NZIONA

State: `implemented`. Free tier: True.

No credential fields declared.

Limitations: Separate BIS WS_CBPOL D.NZ publication of RBNZ Official Cash Rate, supporting the contractual NZIONA input after1999-03-17. Daily effective periods are released around mid-week; receipt availability is conservative. Can include weekends; NZFMA coupon weights are determined by the instrument calendar. This is a secondary provider, no automatic replacement of direct RBNZ data, no sparse decision-history forward fill, and no authorization to substitute policy targets for other currencies benchmark rates.

Docs url: https://data.bis.org/topics/CBPOL

Terms url: https://data.bis.org/help/legal

Provider parameter template:

```json
{
  "start_date": "2026-11-02",
  "end_date": "2026-12-04"
}
```

### dbnomics_aonia — DBnomics redistribution of RBA actual cash rate / AONIA

State: `implemented`. Free tier: True.

No credential fields declared.

Limitations: Separate DBnomics redistribution of RBA/F1/FIRMMCRID actual daily interbank overnight cash rate, percent converted to decimal ACT/365F. Exact provider/dataset/series, daily frequency and percent metadata required. Can lag the original RBA and contain missing values; receipt eligibility is conservative. No automatic fallback, policy target substitution, resampling or forward fill; original RBA attribution and terms remain applicable.

Docs url: https://db.nomics.world/RBA/F1/FIRMMCRID

Terms url: https://www.rba.gov.au/copyright/

Provider parameter template:

```json
{
  "start_date": "2026-11-02",
  "end_date": "2026-12-04"
}
```

### eurex_curves — Eurex published OIS and EURIBOR settlement curves

State: `implemented`. Free tier: True.

No credential fields declared.

Limitations: Exact published clearing discount factors for USD SOFR, EUR ESTR, GBP SONIA, JPY TONAR and CHF SARON; explicit EURIBOR projection curve IDs are separate. No CAD/AUD/NZD substitution. Personal non-commercial informational-copy conditions apply; commercial redistribution rights are not asserted. Original full CSV is bounded, compressed losslessly and retained privately. Derived curve-node risk is not executable par-quote risk.

Docs url: https://www.eurex.com/ec-en/clear/eurex-otc-clear/settlement-prices

Terms url: https://www.eurex.com/ec-en/disclaimer

Provider parameter template:

```json
{
  "currency": "EUR"
}
```

### boe_ois_curve — Bank of England fitted SONIA OIS spot curve

State: `implemented`. Free tier: True.

No credential fields declared.

Limitations: Published current-month SONIA OIS continuous annual spot yields. Whole and short fitted segments remain separate; source year horizons are retained without invented maturity dates. Instantaneous forwards and gilt curves are not substituted. Source fitting instruments/code are not fully public; local interpolation and any receipt-date roll are explicit model assumptions. Exact missing dates fail instead of substituting another date.

Docs url: https://www.bankofengland.co.uk/statistics/yield-curves

Terms url: https://www.bankofengland.co.uk/legal

Provider parameter template:

```json
{
  "segment": "whole"
}
```

### bluegamma_curves — BlueGamma overnight discount curves (key required)

State: `implemented`. Free tier: False.

- `api_key`: BlueGamma API key; required; masked.

Limitations: An entitled API key is required in the x-api-key header. All-index free trial lasts 14 days; permanent free access is not asserted. Documented CORRA/CAD and AONIA/AUD curves plus OCR/NZD are supported by the adapter, pending live response verification. OCR maps explicitly to contractual NZIONA; separately selected NZONIA retains a distinct benchmark identity. Exact supplied discount-factor schedule, timestamps, source precision and actual receipt are retained. Provider fitting inputs, collateral conventions and executable bid/ask instruments are not independently verified.

Docs url: https://www.bluegamma.io/documentation/integrations/api/api-reference#discount-curve

Terms url: https://www.bluegamma.io/legal/rate-data-terms

Provider parameter template:

```json
{
  "currency": "CAD",
  "index": "CORRA",
  "end_date": "30Y",
  "frequency": "1M"
}
```

### six_saron_corrections — SIX SARON historical corrections (14 published fixings)

State: `implemented`. Free tier: True.

No credential fields declared.

Limitations: Fourteen exact SARON closing fixings explicitly published in SIX Exfeed Message 11/2019. A pinned official PDF and independently verified curated table are retained as separate correction-source evidence. No API key. This repairs those historical omissions only; it supplies no later fixings and does not establish complete/current history or an original publication vintage. SIX usage terms apply. Select alongside the SNB SARON snapshot for CHF realized fixings; conflicting observations with the same availability time reject.

Docs url: https://www.six-group.com/dam/download/market-data/news/exfeed-messages/2019/exfeed-message-2019-11.pdf

Terms url: https://www.six-group.com/en/market-data/indices/switzerland/saron.html

Provider parameter template:

```json
{}
```

### atlantis_cad_ois — Atlantis public CAD CORRA model discount curve

State: `implemented`. Free tier: True.

No credential fields declared.

Limitations: Public 32-point CAD CORRA vendor-modelled discount export, 3M through 30Y, for local personal research. Not independent market-par calibration, executable quotes, original fit knots or a collateral certificate. Actual receipt controls availability. No API key; no AUD/NZD curve. Provider attribution and terms are retained in private snapshots.

Docs url: https://atlantisdatasolutions.com/api

Terms url: https://atlantisdatasolutions.com/terms-of-service

Provider parameter template:

```json
{
  "currency": "CAD"
}
```

## Complete terminal command reference

Run commands from the app folder or use the installed Terminal shortcut. `--home` selects a workspace.

### backup

```text
usage: quantlab backup [-h] destination

positional arguments:
  destination  New .zip file; existing files are preserved

options:
  -h, --help   show this help message and exit
```

### cancel-job

```text
usage: quantlab cancel-job [-h] id

positional arguments:
  id

options:
  -h, --help  show this help message and exit
```

### catalog

```text
usage: quantlab catalog [-h]

options:
  -h, --help  show this help message and exit
```

### certify-coverage

```text
usage: quantlab certify-coverage [-h] file

positional arguments:
  file        JSON object with scope, bundle and optional artifacts

options:
  -h, --help  show this help message and exit
```

### connect

```text
usage: quantlab connect [-h] [--session-login-url SESSION_LOGIN_URL]
                        [--session-instructions SESSION_INSTRUCTIONS]
                        source_id

positional arguments:
  source_id

options:
  -h, --help            show this help message and exit
  --session-login-url SESSION_LOGIN_URL
                        Declare a browser sign-in URL for this source or
                        custom feed
  --session-instructions SESSION_INSTRUCTIONS
                        Manual sign-in steps; never enter credentials here
```

### connections

```text
usage: quantlab connections [-h]

options:
  -h, --help  show this help message and exit
```

### dataset

```text
usage: quantlab dataset [-h] [--as-of AS_OF] id

positional arguments:
  id

options:
  -h, --help     show this help message and exit
  --as-of AS_OF  ISO timestamp with timezone; excludes unknown publication
                 times
```

### datasets

```text
usage: quantlab datasets [-h]

options:
  -h, --help  show this help message and exit
```

### demo

```text
usage: quantlab demo [-h]

options:
  -h, --help  show this help message and exit
```

### disconnect

```text
usage: quantlab disconnect [-h] source_id

positional arguments:
  source_id

options:
  -h, --help  show this help message and exit
```

### doctor

```text
usage: quantlab doctor [-h]

options:
  -h, --help  show this help message and exit
```

### experiment

```text
usage: quantlab experiment [-h] id

positional arguments:
  id

options:
  -h, --help  show this help message and exit
```

### experiments

```text
usage: quantlab experiments [-h]

options:
  -h, --help  show this help message and exit
```

### export-capabilities

```text
usage: quantlab export-capabilities [-h]

options:
  -h, --help  show this help message and exit
```

### export-strategy

```text
usage: quantlab export-strategy [-h] --target {tradingview,ibkr,questrade}
                                (--receipt RECEIPT | --file FILE)
                                [--output OUTPUT]

options:
  -h, --help            show this help message and exit
  --target {tradingview,ibkr,questrade}
  --receipt RECEIPT     Saved backtest experiment ID
  --file FILE           JSON quantlab2.sma.v1 rule specification
  --output OUTPUT       New script filename; omit to inspect the artifact as
                        JSON
```

### fetch

```text
usage: quantlab fetch [-h] [--params PARAMS] [--name NAME] source_id

positional arguments:
  source_id

options:
  -h, --help       show this help message and exit
  --params PARAMS  JSON provider parameters; use catalog sample_params
  --name NAME
```

### fx

```text
usage: quantlab fx [-h] [--file FILE | --params PARAMS]

options:
  -h, --help       show this help message and exit
  --file FILE
  --params PARAMS
```

### fx-refresh

```text
usage: quantlab fx-refresh [-h] [--limit LIMIT]

options:
  -h, --help     show this help message and exit
  --limit LIMIT
```

### fx-replay

```text
usage: quantlab fx-replay [-h] id

positional arguments:
  id

options:
  -h, --help  show this help message and exit
```

### history-report

```text
usage: quantlab history-report [-h] [--section SECTION] [--offset OFFSET]
                               [--limit LIMIT]
                               id

positional arguments:
  id

options:
  -h, --help         show this help message and exit
  --section SECTION
  --offset OFFSET
  --limit LIMIT
```

### history-reports

```text
usage: quantlab history-reports [-h]

options:
  -h, --help  show this help message and exit
```

### import-csv

```text
usage: quantlab import-csv [-h] [--name NAME] file

positional arguments:
  file

options:
  -h, --help   show this help message and exit
  --name NAME
```

### import-json

```text
usage: quantlab import-json [-h] [--name NAME] file

positional arguments:
  file

options:
  -h, --help   show this help message and exit
  --name NAME
```

### inspect-data

```text
usage: quantlab inspect-data [-h] id

positional arguments:
  id

options:
  -h, --help  show this help message and exit
```

### instrument

```text
usage: quantlab instrument [-h] [--params PARAMS] operation

positional arguments:
  operation

options:
  -h, --help       show this help message and exit
  --params PARAMS
```

### job

```text
usage: quantlab job [-h] id

positional arguments:
  id

options:
  -h, --help  show this help message and exit
```

### jobs

```text
usage: quantlab jobs [-h]

options:
  -h, --help  show this help message and exit
```

### learning

```text
usage: quantlab learning [-h]

options:
  -h, --help  show this help message and exit
```

### manual

```text
usage: quantlab manual [-h] [--output OUTPUT] id

positional arguments:
  id

options:
  -h, --help       show this help message and exit
  --output OUTPUT  New file to create; existing files are never overwritten
```

### manuals

```text
usage: quantlab manuals [-h]

options:
  -h, --help  show this help message and exit
```

### methods

```text
usage: quantlab methods [-h]

options:
  -h, --help  show this help message and exit
```

### monitoring

```text
usage: quantlab monitoring [-h] [--file FILE | --params PARAMS]

options:
  -h, --help       show this help message and exit
  --file FILE
  --params PARAMS
```

### paper

```text
usage: quantlab paper [-h] (--file FILE | --params PARAMS)

options:
  -h, --help       show this help message and exit
  --file FILE
  --params PARAMS
```

### paper-account

```text
usage: quantlab paper-account [-h] id

positional arguments:
  id

options:
  -h, --help  show this help message and exit
```

### paper-accounts

```text
usage: quantlab paper-accounts [-h]

options:
  -h, --help  show this help message and exit
```

### paper-history

```text
usage: quantlab paper-history [-h] [--section {valuations,events,receipts}]
                              [--limit LIMIT] [--cursor CURSOR]
                              id

positional arguments:
  id

options:
  -h, --help            show this help message and exit
  --section {valuations,events,receipts}
  --limit LIMIT
  --cursor CURSOR       Opaque current/older page cursor returned by paper-
                        history
```

### paper-replay

```text
usage: quantlab paper-replay [-h] [--receipt] id

positional arguments:
  id

options:
  -h, --help  show this help message and exit
  --receipt
```

### pipeline

```text
usage: quantlab pipeline [-h] --file FILE

options:
  -h, --help   show this help message and exit
  --file FILE
```

### planning

```text
usage: quantlab planning [-h] [--file FILE | --params PARAMS]

options:
  -h, --help       show this help message and exit
  --file FILE
  --params PARAMS
```

### planning-replay

```text
usage: quantlab planning-replay [-h] id

positional arguments:
  id

options:
  -h, --help  show this help message and exit
```

### queue

```text
usage: quantlab queue [-h] --file FILE

options:
  -h, --help   show this help message and exit
  --file FILE  JSON with action, payload, optional run_at and max_attempts
```

### reconcile-events

```text
usage: quantlab reconcile-events [-h] file

positional arguments:
  file        JSON object with manifest and optional artifacts/knowledge_as_of

options:
  -h, --help  show this help message and exit
```

### reproduce

```text
usage: quantlab reproduce [-h] id

positional arguments:
  id

options:
  -h, --help  show this help message and exit
```

### reproduce-history

```text
usage: quantlab reproduce-history [-h] id

positional arguments:
  id

options:
  -h, --help  show this help message and exit
```

### reproduce-universe

```text
usage: quantlab reproduce-universe [-h] id

positional arguments:
  id

options:
  -h, --help  show this help message and exit
```

### resolve-history

```text
usage: quantlab resolve-history [-h] [--symbols SYMBOLS] view_id events_id

positional arguments:
  view_id
  events_id

options:
  -h, --help         show this help message and exit
  --symbols SYMBOLS  Exact comma-separated provider symbols
```

### run

```text
usage: quantlab run [-h] [--params PARAMS | --file FILE] [--dataset DATASET]
                    [--symbols SYMBOLS] [--value-field VALUE_FIELD]
                    [--as-of AS_OF] [--hypothesis HYPOTHESIS]
                    [--expiry EXPIRY] [--surface-selection SURFACE_SELECTION]
                    [--surface-fit SURFACE_FIT] [--dated-trade DATED_TRADE]
                    [--rate-selection RATE_SELECTION]
                    [--rate-curve-fit RATE_CURVE_FIT]
                    [--fixing-datasets FIXING_DATASETS]
                    method

positional arguments:
  method                Model ID; use methods to inspect available contracts

options:
  -h, --help            show this help message and exit
  --params PARAMS
  --file FILE           JSON parameter file
  --dataset DATASET
  --symbols SYMBOLS     Comma-separated columns in desired order
  --value-field VALUE_FIELD
                        Observation field; use value for macro level-series
                        models
  --as-of AS_OF
  --hypothesis HYPOTHESIS
  --expiry EXPIRY       Exact ISO expiry for a bound Deribit calibration;
                        default is earliest eligible
  --surface-selection SURFACE_SELECTION
                        JSON deterministic multi-expiry quote/holdout
                        selection controls
  --surface-fit SURFACE_FIT
                        Accepted calibration ID to bind a surface query of the
                        same family
  --dated-trade DATED_TRADE
                        JSON file with valuation instant/date and dated rate
                        legs
  --rate-selection RATE_SELECTION
                        JSON currency, valuation_time/date and optional bound
                        Eris maturity limit; anchors supplied quote
                        calibration
  --rate-curve-fit RATE_CURVE_FIT
                        Accepted dated curve calibration to use for a rate
                        valuation
  --fixing-datasets FIXING_DATASETS
                        Comma-separated official or declared imported fixing
                        snapshot IDs
```

### script

```text
usage: quantlab script [-h] [--input INPUT] [--timeout TIMEOUT] file

positional arguments:
  file

options:
  -h, --help         show this help message and exit
  --input INPUT      JSON input file; mounted read-only with the script only
  --timeout TIMEOUT
```

### scripts

```text
usage: quantlab scripts [-h]

options:
  -h, --help  show this help message and exit
```

### security-master

```text
usage: quantlab security-master [-h]

options:
  -h, --help  show this help message and exit
```

### serve

```text
usage: quantlab serve [-h] [--port PORT] [--open]

options:
  -h, --help   show this help message and exit
  --port PORT
  --open       Open the authenticated dashboard in your default browser
```

### session-setup

```text
usage: quantlab session-setup [-h] [--check | --confirm-source CONFIRM_SOURCE]

options:
  -h, --help            show this help message and exit
  --check               Recheck supported read-only login status
  --confirm-source CONFIRM_SOURCE
                        Record a manual browser sign-in inside the current
                        interactive shell session
```

### setup

```text
usage: quantlab setup [-h] [--config CONFIG] [--dry-run]

options:
  -h, --help       show this help message and exit
  --config CONFIG  Import a quantlab2.setup.v1 JSON config and its optional
                   local environment file
  --dry-run        Validate a setup config without saving credentials or
                   settings
```

### shell

```text
usage: quantlab shell [-h]

options:
  -h, --help  show this help message and exit
```

### token

```text
usage: quantlab token [-h]

options:
  -h, --help  show this help message and exit
```

### universe

```text
usage: quantlab universe [-h] [--policy {retrospective,observed}]
                         [--knowledge-as-of KNOWLEDGE_AS_OF]
                         [--symbols SYMBOLS]
                         date

positional arguments:
  date

options:
  -h, --help            show this help message and exit
  --policy {retrospective,observed}
  --knowledge-as-of KNOWLEDGE_AS_OF
  --symbols SYMBOLS     Exact comma-separated source symbols; punctuation is
                        preserved
```

### universe-view

```text
usage: quantlab universe-view [-h]
                              [--section {universe,delisted,quarantined,exceptions}]
                              [--offset OFFSET] [--limit LIMIT]
                              id

positional arguments:
  id

options:
  -h, --help            show this help message and exit
  --section {universe,delisted,quarantined,exceptions}
  --offset OFFSET
  --limit LIMIT
```

### universe-views

```text
usage: quantlab universe-views [-h]

options:
  -h, --help  show this help message and exit
```

### validate-sources

```text
usage: quantlab validate-sources [-h] sources

positional arguments:
  sources     Comma-separated provider IDs, at most ten per request

options:
  -h, --help  show this help message and exit
```

### validation

```text
usage: quantlab validation [-h]

options:
  -h, --help  show this help message and exit
```

### worker

```text
usage: quantlab worker [-h] [--once]

options:
  -h, --help  show this help message and exit
  --once      Execute at most one due job
```

### workflow

```text
usage: quantlab workflow [-h] id

positional arguments:
  id

options:
  -h, --help  show this help message and exit
```

### workflows

```text
usage: quantlab workflows [-h]

options:
  -h, --help  show this help message and exit
```

<!-- END_GENERATED_REGISTRY -->
