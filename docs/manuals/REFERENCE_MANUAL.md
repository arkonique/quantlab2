# QuantLab2 reference manual

The generated appendices at the bottom of this manual enumerate every registered quantitative method (`60`), data source entry (`140`), and terminal CLI command (`116`) directly from the shipped build so you never have to rely on stale hand-maintained counts. Keep in mind that a catalog entry documents an adapter's interface and status—it does not guarantee live vendor uptime, full historical depth, or your personal API entitlement.

## 1. Interface and execution architecture

Every client interface routes through `quantlab.service.Service` against the same User Data Folder (default `%LOCALAPPDATA%\QuantLab2\state`). Numerical finance models, statistics, technical analysis, machine learning, computer vision, and text-matrix operations execute inside the persistent C++20 engine (`build/quantlab-core.exe`, compiled with `/O2 /openmp /arch:AVX2` and DirectCompute D3D11 HLSL GPU shaders), backed by **Eigen 3.4**, **Boost.Math 1.87**, **TA-Lib 0.6.4**, **OpenCV 4.12 C++**, **Microsoft LightGBM 4.7**, and **Microsoft ONNX Runtime 1.32**. Two convex/CVaR optimization methods (`cvar_optimize` and `convex_calibrate`) delegate to pinned native HiGHS via the solver adapter. Typed user Python custom nodes are transpiled via AST into standalone C++20 and compiled with MSVC into cached native binaries under `<UserData>\cache\compiled_nodes\` (with optional Cython and bounded Python fallback). Python coordinates source connectors, graph compilation, plotting, and immutable receipt storage.

| Interface | Entry point | Scope and persistence |
| --- | --- | --- |
| Native Windows Desktop | `build/QuantLab2.exe` | Integrated desktop window, owned loopback backend, and isolated WebView2 profile |
| Background Signal Listener | `build/quantlab-listener.exe` | Detached C++20 daemon evaluating Metric & Signal listeners and dispatching native C++20 WinRT Windows notifications (`QuantLab2.Desktop`, never PowerShell) |
| Terminal CLI | QuantLab2 Terminal / `python -m quantlab` | Scriptable local CLI (`116` subcommands); global `--home` precedes any subcommand |
| Local Python SDK | `LocalClient(home)` | Direct in-process Python client sharing the user's workspace and encrypted vault |
| Loopback HTTP SDK | `APIClient(base_url, token)` | Authenticated loopback client used by Desktop and automated test harnesses |
| Isolated Code Runtime | `script` / Docker research runtime | Offline Linux container execution for Python, SQL (DuckDB), C++20, and digital PDF extraction |

```python
from quantlab.sdk import LocalClient

client = LocalClient(r"C:\Research\isolated-state")
run = client.run(
    "pricing",
    {"spot": 100, "strike": 100, "rate": 0.03, "volatility": 0.20, "maturity": 1, "option": "call"},
    hypothesis="SYNTHETIC flat-GBM numerical exercise",
)
assert client.reproduce(run["id"])["matches"]
```

The snippet above uses synthetic parameters without contacting any provider or broker. Call `client.catalog()`, `client.methods()`, `client.dataset(id)`, and `client.validation()` to inspect live contracts and retained receipts programmatically.

## 2. Node research canvas and Listener Studio

**Research** (`#workflow`) is the primary visual workbench, supporting up to **100 nodes**, **500 edges**, and **4 MiB** of finite JSON per saved graph. The **Node library** organizes operations into **Data & Variables**, **Data Sources**, **Data Engineering**, **Logic & Control Flow**, **Technical Analysis**, **Statistics & Econometrics**, **Machine Learning & AI**, **Computer Vision & Imagery**, **Natural Language & Text**, **Quantitative Finance**, **Visualizations** (including live **Interactive Display** cards and table/plot exports), and **Code & Custom**.

Every input and output socket carries an explicit color-coded type (`Table`, `Series`, `OHLCV`, `Float`, `Int`, `Bool`, `Text`, `Array`, `Image`, `Model`, `Plot`, `Signal`, `Object`) enforced by both the interactive canvas and the server compiler. Parameterized nodes render compact in-node sliders and expose every numeric slider parameter as a typed `Int` or `Float` input socket so values can also be driven dynamically from upstream **Data & Variables** nodes.

**Listeners** (`#listeners`) mounts the same typed node canvas alongside **Listener Actions**:
- **Metric Notification (`metric_notify`)**: Alerts when any computed metric or series meets a threshold or range condition (`>`, `>=`, `<`, `<=`, `==`, `between`, `outside`).
- **Signal Notification (`signal_notify`)**: Classifies a product as **Bullish**, **Bearish**, or **Hold** from numeric thresholds (`higher_is_bullish` / `lower_is_bullish`) or upstream boolean wires (`bullish_condition`, `bearish_condition`), emitting native notifications such as `"QQQ is Bullish"` with optional state-change deduplication.
- Additional actions include **Threshold Trigger**, **Condition Gate**, **Custom Windows Notification**, **Log Event**, and **Webhook Dispatch**. Windows sign-in startup for `quantlab-listener.exe` can be configured during installation or toggled anytime under **Setup → Signal Listener Engine & Windows Startup** or **Listeners → Service & History**.

In the **Inspector**, literal inputs must be cleared before wiring an incompatible override (except slider-parameter sockets, which seamlessly switch from slider control to wired input). Cycles, mismatched port types, and overlapping assignments are rejected before execution. Provider keys always live in **Setup → Connections**, never inside node parameters or exported graph JSON.

| Control | Retained behavior |
| --- | --- |
| **Save**, **Saved graphs…** | Persists or reopens immutable graph revisions (nodes, controls, edges, layout); stale-revision saves reject instead of silently overwriting concurrent edits. |
| **Check** | Validates required fields, acyclic topology, and typed socket compatibility without executing providers or models. |
| **Save & run** / **Run graph** | Saves pending edits and queues an explicit run of that exact graph revision; opening or saving alone never fetches data. |
| **Run node + inputs** | Runs the selected node and all upstream dependencies (including fresh requests for any wired Fetch ancestors). |
| **Use saved inputs** | Runs only the selected node using verified completed predecessor outputs from the same saved graph revision without refetching prerequisites. |
| **Node outputs**, **Saved runs…** | Inspects node status, tables, interactive charts, model diagnostics, and errors while labeling any prior-revision output clearly. |
| **Reproduce** | Replays a completed workflow from frozen input hashes without contacting external providers. |
| **Export / Import graph** | Transfers a content-hashed graph recipe without exporting local datasets, credentials, Docker state, or foreign project links. |

Workflows execute deterministically in topological order and halt downstream nodes on error. Use **Create project from graph** or **Open project / compare / report** to bind runs into immutable project revisions and structured reports. See [RESEARCH_GRAPHS.md](../RESEARCH_GRAPHS.md) for the complete JSON recipe schema and port catalog.

### Document, text, and spectral-imagery branches

- **Extract document text** reads retained HTML, plain text, or selected digital PDF pages (PDF extraction runs in the offline Docker research runtime; image-only scans have no OCR).
- **Text features / review** extracts deterministic keyword counts and numeric spans with page/source context. Inside **Review text evidence**, you explicitly select candidates, assign feature names, units, range bounds, and entity/date evidence, and publish a separate dataset bound to that exact preview hash—fresh feeds never auto-approve unseen text.
- **Spectral band summary** and **NDVI + quality mask** compute calibrated metrics on matching-grid Sentinel-2 B04/B08 rasters with optional SCL quality masks, reporting valid and excluded pixel counts without treating RGB thumbnails or raw DN values as physical reflectance.
- **Assert entity / feature labels** (`set_fields`) attaches evidence-linked text labels and explicit knowledge clocks without overwriting scientific values or backdating unavailable assertions into earlier as-of joins. See [RESEARCH_DATA.md](../RESEARCH_DATA.md), [DOCUMENT_DATA.md](../DOCUMENT_DATA.md), [TEXT_FEATURES.md](../TEXT_FEATURES.md), and [RASTER_FEATURES.md](../RASTER_FEATURES.md).

### Native quantitative models and asset-class contracts

The **Quantitative Finance** palette exposes all 60 registered pricing, volatility, rates, risk, portfolio, time-series, and execution models. **Use a saved research dataset** (`research_selection`) applies specifically to `factor`, `factor_model`, `linear_prediction`, `nested_research`, `purged_cv`, and `execution_backtest`; other methods retain their own explicit parameter or specialized data bindings. Sample parameter arrays are hypothetical defaults meant to be replaced with your own inputs.

| Asset class | Supported research path and key boundary |
| --- | --- |
| Equities | Price, filing, news, and imagery studies, pure TA / factor modeling, and cash-share backtests; free feeds do not supply survivorship-free historical masters. |
| Options | Pricing, implied volatility, surface calibration, and Greeks with explicit contract/exercise/carry conventions; historical OPRA equity-option chains are not bundled. |
| Foreign Exchange | Explicit quote-direction valuation, multi-currency consolidation, FX stress, and ledger attribution; indicative reporting is not live FX execution. |
| Futures | Pricing, positioning/crowding, and volatility studies with explicit multipliers and expiries; cash-share paper books do not model futures margin or rolls. |
| Fixed Income & Rates | Dated cashflows, day-count/calendar schedules, curve bootstrapping, and rate/credit risk; curve coverage remains source-specific. |
| ETFs | Multi-source price, volatility, portfolio, and non-margin cash-account studies; raw price series do not automatically decompose distributions or fund fees. |

## 3. Units, clocks, and numerical conventions

| Family | Required convention |
| --- | --- |
| Rates & volatility | Annual decimal rates and relative volatility unless otherwise stated (`1 bp = 0.0001`). |
| Bachelier pricing | Volatility is expressed in absolute forward units per square-root year. |
| Heston stochastic vol | `initial_variance` and `theta` are squared variances ($\sigma^2$), not standard deviations. |
| Option & bond notionals | Prices, premiums, cashflows, quantities, and multipliers must share compatible currency and notional units. |
| Legacy rate tenors | Measured in years from the declared settlement/valuation date rather than inferred calendars. |
| Dated instruments | Currency, index, holiday calendars, business-day rules, and fixing/payment schedules are declared explicitly. |
| Returns & covariance | Must share a single consistent observation interval and forecast horizon. |
| PSR / DSR | Benchmark and trial Sharpe inputs use per-observation units; annualization is reported separately. |
| Portfolio turnover | Constrained optimizers measure turnover as the L1 sum of absolute weight changes (never silently halved). |
| Native FX quotes | Expressed as quote/pivot-currency units per one unit of each currency, with the pivot currency fixed at `1.0`. |
| Event & publication clocks | `event_time` (observation), `available_at` (public release), `retrieved_at` (download), and `known_from` (label assertion) are kept strictly distinct; cutoffs require explicit timezones. |

Never invent an `available_at` timestamp to force a strict historical query to pass, and never substitute a forecast when a dated historical rate fixing is missing.

## 4. Outputs, diagnostics, and acceptance gates

Every registered method declares its ID, strict parameter allowlist (unknown fields reject), sample parameters, assumptions, and output schema. Full templates ship in `examples/tutorials/method_samples.json` and in the generated appendix below, and can be executed offline via [examples/tutorials/README.md](../../examples/tutorials/README.md).

| Result field | Meaning |
| --- | --- |
| `converged` | The numerical solver satisfied its declared residual and tolerance criteria. |
| `accepted` | Downstream quality gates passed (fit error, holdout bounds, feasibility, or accounting reconciliation). |
| Optimizer vs. pricing flags | Separate diagnostics; an optimizer can converge while still failing arbitrage or observed-quote tolerances. |
| `data_binding` | Exact resolved dataset hashes, parent IDs, conventions, and clock policy used by the run. |
| `receipt_hash` | SHA-256 seal protecting the saved calculation receipt against tampering. |
| Engine / adapter identity | Exact binary and solver metadata archived for deterministic replay. |
| Replay `matches` | Confirms archived numerical computation reproduces identically (not economic profitability). |
| Approval scope | Declares valid expiries, instruments, and usage boundaries; passing one scope never authorizes extrapolation. |

Negative interest rates are permitted where mathematically valid; discount factors follow each curve method's positivity and monotonicity contract, and extrapolation occurs only when explicitly supported and requested. Solver nonconvergence is reported as a numerical status rather than a proof of mathematical infeasibility.

## 5. Source registry and dataset metadata

The generated source appendix below lists all 140 catalog entries with their adapter status (`implemented`, `configurable`, `manual`, or `candidate`), required and optional credential fields, sample requests, coverage limits, and official documentation links. `Service.catalog()` and `GET /api/catalog` read this same registry directly. During **Setup**, QuantLab2 prompts only for the credentials required by sources you select, masks stored secrets without disclosing them back to the UI, and preserves custom browser-session instructions without attempting unattended logins.

Saved snapshots record dataset ID, source ID, local retrieval timestamp, row count, `raw_hash`, `records_hash`, sanitized request parameters, provenance, and warnings. Use `python -m quantlab dataset ID --as-of ISO` to filter by point-in-time availability and `python -m quantlab inspect-data ID` to audit field quality. Locally imported files preserve user-asserted metadata rather than provider transport signatures.

## 6. Core HTTP API, SDK, and CLI map

| Area | Loopback HTTP routes | Terminal CLI / SDK equivalents |
| --- | --- | --- |
| Health & registries | `GET /api/health`, `/api/catalog`, `/api/methods` | `doctor`, `catalog`, `methods` |
| Setup & connections | `GET /api/setup-wizard`, `/api/session-setup`; declared `POST` actions | `setup`, `connect`, `connections`, `session-setup` |
| Source evidence | `GET /api/validation` | `validation`, `LocalClient.validation()` |
| Datasets & files | `GET /api/datasets`, `/api/datasets/ID`, `POST /api/research/files` | `fetch`, `import-file`, `import-csv`, `import-json`, `dataset`, `inspect-data` |
| Research graphs | `/api/research/graphs`, `/api/research/graph-runs/ID` | `graphs`, `graph-create`, `graph-validate`, `graph-run`, `graph-runs` |
| Signal listeners | `/api/listeners`, `/api/listeners/ID/evaluate`, `/api/listeners/daemon` | `listener-tick`, `listener-daemon` |
| Custom nodes | `/api/custom-nodes`, `/api/custom-nodes/import`, `/api/custom-nodes/run` | `custom-nodes`, `custom-node-import`, `custom-node-run`, `custom-node-result` |
| Plots & Explorer | `/api/plots`, `/api/plots/ID`, `/api/datasets/ID/raw` | Saved plot definitions and interactive workspace displays |
| Prepared data | `/api/research/data/prepare`, `/api/research/data/ID` | `research-prepare`, `research-get`, `research-reproduce` |
| Document, text & raster | `/api/research/documents/extract`, `/api/research/text-features`, `/api/research/raster-features` | `extract-document`, `text-features`, `raster-features` |
| Native calculations | `POST /api/research/run` | `run`, `LocalClient.run`, `APIClient.run` |
| Runs & workflows | `/api/experiments`, `/api/workflows` and exact ID routes | `experiment`, `reproduce`, `pipeline`, `workflow`, `reproduce-workflow` |
| Projects & reports | `/api/projects`, `/api/projects/ID/compare`, `/api/projects/ID/report` | `projects`, `project`, `project-compare`, `project-report` |
| Recurring runs & jobs | `/api/research/schedules`, `/api/monitoring`, `/api/jobs` | `research-schedules`, `monitoring`, `queue`, `worker`, `job`, `cancel-job` |
| Paper portfolios | `/api/paper`, `/api/paper/accounts`, `/api/paper/accounts/ID/history`, `/api/paper/replay` | `paper`, `paper-accounts`, `paper-history`, `paper-replay` |
| Planning & currencies | `/api/planning`, `/api/fx` | `planning`, `planning-replay`, `fx`, `fx-refresh`, `fx-replay` |
| Security master | `/api/security-master` (declared view/report actions) | `universe`, `reconcile-events`, `certify-coverage`, `resolve-history`, `instrument` |

Run `python -m quantlab <command> --help` or check the generated CLI appendix below for exact options. All loopback HTTP calls require bearer authentication, and state-mutating endpoints enforce origin/client checks—never place bearer tokens in shared URLs or exported artifacts.

### Paginated paper-account history

```python
page = client.paper_history("ACCOUNT_ID", section="valuations", limit=25)
older = (
    client.paper_history("ACCOUNT_ID", section="valuations", limit=25, cursor=page["next_cursor"])
    if page["next_cursor"]
    else None
)
```

Supported sections are `valuations`, `events`, and `receipts` (`limit` 1–100). Each response binds a consistent `snapshot_revision` and `snapshot_receipt_id` so newer commits cannot shift pages while you paginate; keep `section` and `limit` constant when passing `cursor`, or omit `cursor` to start a fresh snapshot.

### Source-validation records

Validation entries preserve `source_id`, `status`, `checked_at`, and optional `count` alongside `basis`, `last_explicit_check`, `latest_ingestion`, `latest_successful_ingestion`, and `explicit_check_superseded`. This distinguishes a dated ingestion (`data_ingested`) from an empty response (`ingestion_empty`), a transient ingestion failure (`ingestion_attempt_failed`), and an explicit live check without erasing earlier audit history.

## 7. Calendars, securities, and export compatibility

`python -m quantlab instrument` exposes coupon schedules, day-count fractions, business-day adjustments, NYSE sessions, and currency rate profiles. Security-master views distinguish `retrospective` universes from `observed` point-in-time universes (which require verified historical evidence at the cutoff), leaving unresolved rows visibly flagged. Paper, FX, and planning mutations verify expected account revisions and idempotent request IDs against frozen preview receipts.

QuantLab2 separates three export mechanisms so provenance is never conflated:
1. **Artifact and graph recipe downloads:** Export exact retained code/output files or a content-hashed graph JSON recipe (without local datasets or credentials).
2. **Frozen signal packages (`export-signals`):** Package reviewed saved weights/alerts for offline inspection or standalone IBKR/Questrade review scripts without translating the producing model or submitting orders.
3. **Supported strategy translation (`export-strategy`):** Translates the declared single-series long/cash SMA rule into TradingView Pine Script v6, IBKR Python, or Questrade Python with a provenance manifest, rather than acting as a lossless translator for arbitrary graphs or C++20 models.

## 8. Generated method, source, and CLI appendices

The sections below are generated directly from the shipped registries via `scripts/generate_learning_reference.py` (`python -m quantlab methods`, `catalog`, and `--help`). In a source checkout, complete model input templates also live in `examples/tutorials/method_samples.json`.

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

### linear_prediction — Frozen linear prediction and price contributions

Apply retained regression coefficients to held-out observations without fitting, with additive model contributions and forecast error diagnostics.

Parameters: `factors`, `y`, `coefficients`, `intercept`, `baseline_value`.

- Feature order and units must match the fitted coefficients.
- The supplied coefficients must be frozen before evaluation; this method cannot establish their training provenance by itself.
- Additive contributions are model attributions, not identified causal effects. Retrospective data does not establish historical tradability.

Hypothetical complete sample:

```json
{
  "factors": [
    [
      1
    ],
    [
      2
    ],
    [
      3
    ]
  ],
  "y": [
    0.01,
    0.02,
    0.025
  ],
  "coefficients": [
    0,
    0.01
  ],
  "intercept": true,
  "baseline_value": 0
}
```

### forecast_comparison — Out-of-sample forecast edge comparison (Clark-West & Diebold-Mariano)

Compare frozen baseline and augmented holdout forecasts on identical targets. Reports each model's RMSE, directional accuracy, correlation, skill versus a zero forecast, and skill versus the holdout-mean constant, plus relative OOS R-squared and Bartlett HAC Clark-West and Diebold-Mariano tests.

Parameters: `baseline_predictions`, `baseline_residuals`, `augmented_predictions`, `augmented_residuals`, `hac_lags`, `alpha`.

- Both models must evaluate identical held-out target observations using frozen ex-ante coefficients.
- Set hac_lags to reflect multi-step overlapping forecast horizons (e.g., h for h-period overlapping returns).
- edge_supported requires lower augmented MSE, a positive augmented Pearson correlation, and a Clark-West one-sided p-value at or below alpha.
- Skill versus the holdout mean uses that sample's own mean. It is a diagnostic constant, not a forecast that was known in advance.
- Tests predictive accuracy on supplied holdout errors; does not adjust for multiple hypothesis testing or trading costs.

Hypothetical complete sample:

```json
{
  "baseline_predictions": [
    0.0,
    0.0,
    0.0,
    0.0,
    0.0
  ],
  "baseline_residuals": [
    0.02,
    -0.01,
    0.03,
    -0.02,
    0.015
  ],
  "augmented_predictions": [
    0.012,
    -0.008,
    0.018,
    -0.011,
    0.009
  ],
  "augmented_residuals": [
    0.008,
    -0.002,
    0.012,
    -0.009,
    0.006
  ],
  "hac_lags": 1,
  "alpha": 0.05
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

### kraken — Kraken public spot market data

State: `implemented`. Free tier: True.

No credential fields declared.

Limitations: The OHLC route keeps its recent-window/unfinished-candle limits. Level timestamps describe individual book levels, not an atomic whole-book clock. Ticker quotes do not report an exchange quote timestamp. Whole-lot and lot volumes remain separate.

Docs url: https://docs.kraken.com/api-reference/market-data/get-recent-trades

Terms url: https://docs.kraken.com/api/docs/rest-api/get-ohlc-data/

Provider parameter template:

```json
{
  "symbol": "XBTUSD",
  "interval": 1440
}
```

### coinbase — Coinbase Exchange public spot market data

State: `implemented`. Free tier: True.

No credential fields declared.

Limitations: Public trade side is the maker side and is labelled accordingly. Ticker time describes the last trade, not the quote. Level 2 returns a full aggregated source snapshot before local depth slicing, subject to an 8 MiB response cap; level 3 is deliberately unsupported. Auction fields and sequence are retained.

Docs url: https://docs.cdp.coinbase.com/api-reference/exchange-api/rest-api/products/get-product-book

Terms url: https://docs.cdp.coinbase.com/api-reference/exchange-api/rest-api/products/get-product-candles

Provider parameter template:

```json
{
  "symbol": "BTC-USD",
  "granularity": 86400
}
```

### binance — Binance public spot market data

State: `implemented`. Free tier: True.

No credential fields declared.

Limitations: Venue terms and geographic restrictions apply. QuantLab2 does not switch hosts or proxies around unavailable access. Book update IDs are retained; book/quote timestamps absent from the response remain unknown. Current data is locally known at retrieval.

Docs url: https://developers.binance.com/en/docs/catalog/core-trading-spot-trading/api/rest-api/market

Terms url: https://developers.binance.com/docs/binance-spot-api-docs/rest-api/market-data-endpoints

Provider parameter template:

```json
{
  "symbol": "BTCUSDT",
  "interval": "1d",
  "limit": 100
}
```

### defillama — DeFiLlama TVL, stablecoins, fees and pool history

State: `implemented`. Free tier: True.

No credential fields declared.

Limitations: Free yield /chart/{pool} is officially deprecated and can close; no permanent free-yield guarantee or paid API fallback. APY stays in percent, null components stay null, peg-unit supplies are not silently converted to USD, negative reported fees/revenue are retained. No economic signal or return is inferred from summary values.

Docs url: https://api-docs.defillama.com/llms-free.txt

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

### alpha_vantage — Alpha Vantage prices / fundamentals / calendar

State: `implemented`. Free tier: True.

- `api_key`: API key; required; masked.

Limitations: Free key and quota required; each mode has its own contract and entitlement. Current official docs mark OVERVIEW and NEWS_SENTIMENT premium. Earnings-calendar dates are expected/upcoming, not confirmed announcements or a historical expectation-vintage archive; release session is a provider label without an exact time/timezone. Daily prices remain unadjusted. Fiscal dates are not publication timestamps. Quota/premium/schema messages reject ingestion.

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

### nasdaq_data_link — Nasdaq Data Link tables / time series

State: `implemented`. Free tier: True.

- `api_key`: API key; required; masked.

Limitations: The free account key accesses eligible datasets and limited provider samples; it does not unlock paid products or full histories. The default is a dated SHARADAR SEP sample, not current consolidated prices or a historical security master. Legacy time-series dataset requests remain available where the product still serves them; old examples can be discontinued.

Docs url: https://docs.data.nasdaq.com/

Terms url: https://docs.data.nasdaq.com/

Provider parameter template:

```json
{
  "mode": "table",
  "table": "SHARADAR/SEP",
  "filters": {
    "ticker": "AAPL",
    "date": "2018-09-04"
  },
  "limit": 5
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

### gdelt — GDELT events / DOC article discovery

State: `implemented`. Free tier: True.

No credential fields declared.

Limitations: Default bulk_events ingests one latest or explicitly selected UTC 15-minute event batch, bounded to 8 MiB compressed/expanded and 20,000 file rows. Selected normalized output is limited explicitly; full ZIP is retained. This is not keyword/full-text article search. DOC remains a separate mode and can return provider rate limits; no bypass or silent replacement occurs. SQLDATE and DATEADDED are separate clocks, and neither establishes independently verified article-publication availability.

Docs url: https://www.gdeltproject.org/data.html

Terms url: https://blog.gdeltproject.org/gdelt-doc-2-0-api-debuts/

Provider parameter template:

```json
{
  "mode": "bulk_events",
  "limit": 100
}
```

### github — GitHub repository activity and releases

State: `implemented`. Free tier: True.

- `api_key`: Optional GitHub read-only token; optional; masked.

Limitations: Public current snapshots and bounded pages, not complete historical software adoption or company mappings. Editable text/counters are not backdated to creation. Commit clocks are assertions, not first-public times. Issues can include PRs and are explicitly marked. Continuation page numbers are candidates, not verified Link-header pagination; no star-account scraping, private resource discovery or automatic complete history.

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

### openfda — openFDA labels, safety reports and recalls

State: `implemented`. Free tier: True.

- `api_key`: Optional API key (higher daily quota); optional; masked.

Limitations: Current FDA records and date semantics are not historical public-release vintages. Adverse reports do not establish causality or incidence; submitted labels are not proof of approval. API/no-match/rate-limit errors remain explicit; no empty success is invented for HTTP404. Optional free key is collected in setup and sent only to FDA. Pages are bounded and never automatically traverse a large result set.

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

### tfl — Transport for London roads / cameras

State: `implemented`. Free tier: True.

- `api_key`: Optional TfL app key; optional; masked.

Limitations: Legacy disruptions remain available. Explicit cameras/camera_image modes retain current public roadway views up to 2 MiB; these are not private CCTV or historical footfall panels. Optional existing TfL app key applies only to API requests, never to image downloads. Capture time is unknown.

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

### ontario_511 — Ontario 511 roads / cameras

State: `implemented`. Free tier: True.

- `api_key`: API key; required; masked.

Limitations: Legacy events remain available. Camera modes need the same free Ontario511 key already requested in setup. Only enabled views whose API-returned image URL is an approved 511on.ca/map/Cctv path are downloaded, up to 2 MiB. Provider verification/login restrictions are respected; other hosts are not fetched automatically. Capture time and image geotransform are unknown.

Docs url: https://511on.ca/developers/doc

Terms url: https://511on.ca/developers/doc

Provider parameter template:

```json
{}
```

### custom_rest — Bring your own REST API

State: `configurable`. Free tier: None.

- `api_key`: Provider API key / static bearer token; optional; masked.
- `client_id`: Optional OAuth2 client ID (for auth='oauth2_client_credentials'); optional; masked.
- `client_secret`: Optional OAuth2 client secret (for auth='oauth2_client_credentials'); optional; masked.

Limitations: Public HTTPS JSON endpoints only, redirects disabled. User chooses none, bearer, header, query, or oauth2_client_credentials (with public HTTPS token_url and long-term client_id/client_secret for automatic memory-only bearer tokens) and records_path. Credentials and derived OAuth tokens are never included in stored request metadata.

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

### yahoo_finance — Yahoo Finance (unofficial personal research)

State: `implemented`. Free tier: True.

No credential fields declared.

Limitations: Unsupported unofficial endpoint, personal research only under provider data rights. 401/403/quotas are honored; no cookies, crumb or paid-download bypass. No delisting completeness or guaranteed adjustment accuracy. CSV import accepts files already available to the user; Yahoo official CSV downloads may require Gold.

Docs url: https://github.com/ranaroussi/yfinance

Terms url: https://legal.yahoo.com/us/en/yahoo/terms/product-atos/apiforydn/index.html

Provider parameter template:

```json
{
  "symbol": "AAPL",
  "start": "2026-11-30",
  "end": "2026-12-05",
  "limit": 1000
}
```

### stooq — Stooq daily prices

State: `implemented`. Free tier: True.

No credential fields declared.

Limitations: Live download currently returns a browser verification challenge in this environment. Import an official Stooq CSV obtained by the user; the adapter does not bypass browser challenges. No historical security-master completeness guarantee.

Docs url: https://stooq.com/q/d/?s=aapl.us

Terms url: https://stooq.com/

Provider parameter template:

```json
{
  "symbol": "aapl.us",
  "start": "2026-11-30",
  "end": "2026-12-04",
  "limit": 1000
}
```

### sec_archive — SEC filing documents / archive XML

State: `implemented`. Free tier: True.

- `user_agent`: SEC application name + contact email (for downloads); optional; nonsecret setup field.

Limitations: filing_text/document resolves the requested accession through official issuer submissions and requires an exact filename from that accession directory. Current bytes are known at local retrieval; acceptanceDateTime, filed date, report period and amendment flags remain separate. HTML extraction is visible text, not a replacement for unit/fiscal-aware XBRL. PDFs are retained exactly for explicit built-in digital text extraction; OCR is not included. Aggregate SEC fair-access limits apply across all clients.

Docs url: https://www.sec.gov/search-filings/edgar-search-assistance/accessing-edgar-data

Terms url: https://www.sec.gov/about/developer-resources

Provider parameter template:

```json
{
  "mode": "filing_text",
  "cik": "320193",
  "forms": [
    "10-Q"
  ],
  "limit": 20
}
```

### sedar_plus — SEDAR+ document-search export

State: `implemented`. Free tier: True.

No credential fields declared.

Limitations: Import filing-search metadata, not full filing text, parsed financial statements or a certified Canadian ownership master. Submitted date is not first-publication time. Public document download limit is 30 files per batch; the CSV results list can be exported separately.

Docs url: https://systems.securities-administrators.ca/onlinehelp/general-help/search-sedar/search-and-download-documents/

Terms url: https://www.sedarplus.ca/

Provider parameter template:

```json
{
  "mode": "import",
  "limit": 1000
}
```

### issuer_ir — Issuer IR documents / RSS

State: `implemented`. Free tier: True.

No credential fields declared.

Limitations: The user selects a permitted public document URL with no query tokens/fragments. Private destinations and redirects are blocked; linked scripts/assets are never executed or fetched. Issuer ownership is not inferred from a URL. Source publication remains unknown unless separately supported; current document bytes become observed at retrieval. PDF text extraction is an explicit isolated-runtime operation; no paywalled transcript or OCR access is implied.

Docs url: https://www.rssboard.org/rss-specification

Terms url: https://www.rfc-editor.org/rfc/rfc4287

Provider parameter template:

```json
{
  "mode": "document",
  "url": "https://www.apple.com/newsroom/2025/10/apple-reports-fourth-quarter-results/",
  "title": "Apple Q4 2025 earnings release"
}
```

### aqr — AQR research datasets

State: `implemented`. Free tier: True.

No credential fields declared.

Limitations: Download an official AQR workbook, then import its data sheet as CSV or XLSX. Confirm decimal vs percent units from that workbook; these are research portfolios, not AQR fund returns. No stable documented public REST API is assumed.

Docs url: https://www.aqr.com/Insights/Datasets

Terms url: https://www.aqr.com/Terms-of-Use

Provider parameter template:

```json
{
  "mode": "import",
  "dataset": "Betting Against Beta equity factors daily",
  "return_units": "decimal",
  "source_url": "https://www.aqr.com/Insights/Datasets/Betting-Against-Beta-Equity-Factors-Daily",
  "limit": 1000
}
```

### occ — OCC daily contract volume

State: `implemented`. Free tier: True.

No credential fields declared.

Limitations: Not OPRA quotes, option chains or a complete corporate-action master. Daily URL returns the requested month; normalized rows are filtered to requested date. OCC totals include futures; separate futures-table rows overlap and must not be added to OCC totals.

Docs url: https://www.theocc.com/market-data/market-data-reports/other-market-data-info/batch-processing/volume-statistics-daily-batch-processing

Terms url: https://www.theocc.com/specialpages/terms-and-conditions

Provider parameter template:

```json
{
  "date": "2026-12-04",
  "limit": 1000
}
```

### finra — FINRA free Treasury aggregates and short-sale volume

State: `implemented`. Free tier: True.

- `client_id`: FINRA long-term Public API client ID (recommended); optional; masked.
- `client_secret`: FINRA long-term Public API client secret (recommended); optional; masked.
- `access_token`: Legacy temporary FINRA access token (ignored when client ID + secret are set); optional; masked.

Limitations: Free Public account client_id/client_secret credentials are recommended for long-term Treasury API access and automatically obtain a fresh OAuth2 bearer token on every request (taking precedence over any saved legacy access_token); CSV import needs no credentials. Public aggregate access is not licensed security-level TRACE trade history. Short-sale volume is neither short interest nor total market activity. Daily Treasury publication is next day; exact intraday publication time unknown. Provider notice checked 2026-12-08: Bills/TIPS information is incomplete since 2026-10-22; affected files/grids are pending regeneration. Check the current FINRA notice before using those categories.

Docs url: https://developer.finra.org/docs

Terms url: https://developer.finra.org/terms-of-service

Provider parameter template:

```json
{
  "mode": "treasury_daily",
  "limit": 1000,
  "offset": 0
}
```

### issuer_rss — Issuer RSS / Atom and SEC structured-filing feed

State: `implemented`. Free tier: True.

- `user_agent`: SEC application name + contact email (for downloads); optional; nonsecret setup field.

Limitations: SEC download requires application/contact User-Agent; issuer imports need no key. Arbitrary issuer URLs are provenance only and are not fetched. No full article scraping. Feed publication stamps are unverified provider assertions; Atom updated alone is not treated as initial publication.

Docs url: https://www.sec.gov/data-research/structured-data/structured-disclosure-rss-feeds

Terms url: https://www.sec.gov/about/developer-resources

Provider parameter template:

```json
{
  "mode": "sec_xbrl",
  "limit": 100
}
```

### indeed_hiring_lab — Indeed Hiring Lab job-postings indices

State: `implemented`. Free tier: True.

No credential fields declared.

Limitations: CC BY 4.0 attribution to Indeed Hiring Lab required. Indices are not vacancy counts or real-time hiring data. A pinned Git commit preserves file version, not historical first availability.

Docs url: https://github.com/hiring-lab/job_postings_tracker

Terms url: https://github.com/hiring-lab/job_postings_tracker/blob/master/LICENSE

Provider parameter template:

```json
{
  "country": "CA",
  "dataset": "aggregate",
  "limit": 1000
}
```

### product_reviews — Authorized product / review observations

State: `implemented`. Free tier: True.

No credential fields declared.

Limitations: No generic retailer/site scraping and no assumed reuse permission. Product observations and sampling are user assertions; ratings/counts are not sales. Prices require currency labels. No review text aggregation or artificial publication timestamp.

Docs url: https://www.rfc-editor.org/rfc/rfc4180

Terms url: https://www.rfc-editor.org/rfc/rfc9309

Provider parameter template:

```json
{
  "mode": "import",
  "rating_max": 5,
  "currency": "CAD",
  "limit": 1000
}
```

### copernicus — Copernicus Sentinel imagery and STAC

State: `implemented`. Free tier: True.

No credential fields declared.

Limitations: Search/collections metadata; explicit asset mode downloads approved public PNG/JPEG/TIFF assets up to 8 MiB with source metadata and SHA256. catalog=earthsearch offers public Sentinel COG/preview assets. Native CDSE full products/S3 may require separate free registration; no paid/requester-pays downloads. Preview footprints do not establish a pixel transform.

Docs url: https://documentation.dataspace.copernicus.eu/APIs/STAC.html

Terms url: https://dataspace.copernicus.eu/terms-and-conditions

Provider parameter template:

```json
{
  "mode": "search",
  "bbox": [
    -79.5,
    43.5,
    -79.2,
    43.8
  ],
  "start": "2024-01-01",
  "end": "2024-02-01",
  "limit": 5
}
```

### landsat — Landsat imagery and STAC

State: `implemented`. Free tier: True.

No credential fields declared.

Limitations: STAC search and approved-host image downloads up to 8 MiB. catalog=planetary_computer offers public rendered_preview pixels and Landsat COG assets with free ephemeral read signing; no subscription key is required. catalog=usgs assets can require free EarthExplorer sign-in. S3 requester-pays assets are never downloaded. Typical 30 m imagery cannot resolve individual cars.

Docs url: https://www.usgs.gov/landsat-missions/landsat-data-access

Terms url: https://www.usgs.gov/landsat-missions/landsat-data-access

Provider parameter template:

```json
{
  "mode": "search",
  "bbox": [
    -79.5,
    43.5,
    -79.2,
    43.8
  ],
  "start": "2024-01-01",
  "end": "2024-02-01",
  "limit": 5
}
```

### nasa_earthdata — NASA Earthdata GIBS imagery

State: `implemented`. Free tier: True.

No credential fields declared.

Limitations: GIBS PNG colors are rendered browse products, not calibrated spectral bands or radiance arrays. WMS requested date may describe composites rather than each contributing acquisition. No unrequested nearest-date fallback, object counting or inferred historical publication.

Docs url: https://nasa-gibs.github.io/gibs-api-docs/python-usage/

Terms url: https://www.earthdata.nasa.gov/engage/open-data-services-and-software/data-and-information-policy

Provider parameter template:

```json
{
  "mode": "gibs_layers",
  "query": "DayNightBand",
  "limit": 10
}
```

### municipal_open_data — Municipal CKAN and Socrata data

State: `implemented`. Free tier: True.

No credential fields declared.

Limitations: 100 rows per request, bounded offsets, no automatic pagination. Per-city dataset schema/license/cadence vary. Public HTTPS origins only; private addresses, redirects and DNS rebinding are blocked. No publication date inferred from catalog-modified fields.

Docs url: https://docs.ckan.org/en/latest/api/index.html

Terms url: https://open.toronto.ca/open-data-license/

Provider parameter template:

```json
{
  "platform": "ckan",
  "mode": "search",
  "query": "traffic",
  "limit": 5
}
```

### marine_cadastre — NOAA Marine Cadastre AIS

State: `implemented`. Free tier: True.

No credential fields declared.

Limitations: US-coastal AIS positions only. Import at most 4 MiB and 10,000 rows from a small NOAA AccessAIS export. Provider origin and original publication times are not established by importing a file. No complete global AIS, cargo manifest, realtime stream or automatic port-call inference.

Docs url: https://marinecadastre.gov/ais/

Terms url: https://marinecadastre.gov/ais/

Provider parameter template:

```json
{
  "mode": "csv_import",
  "csv_text": "MMSI,BaseDateTime,LAT,LON,SOG\n"
}
```

### canadabuys — CanadaBuys tender notices

State: `implemented`. Free tier: True.

No credential fields declared.

Limitations: No historical publication instant is inferred from date-only or timezone-free fields. Observation values retain provider units/scalar codes; transformations must be explicit.

Docs url: https://canadabuys.canada.ca/en/procurement-and-contracting-data

Terms url: https://open.canada.ca/en/open-government-licence-canada

Provider parameter template:

```json
{
  "dataset": "new_tenders",
  "limit": 1000
}
```

### uspto — USPTO Open Data Portal

State: `implemented`. Free tier: True.

- `api_key`: API key (required for live API; not for JSON export import); optional; masked.

Limitations: Free registered USPTO.gov account/personalized key required for API; identity-verification requirements apply. Bounded application search/metadata only, not complete patent full text or all historical vintages. Real keyed validation requires your own eligible account.

Docs url: https://data.uspto.gov/apis/getting-started

Terms url: https://www.uspto.gov/terms-use-uspto-websites

Provider parameter template:

```json
{
  "mode": "search",
  "query": "applicationMetaData.applicationTypeLabelName:Utility",
  "limit": 5
}
```

### global_fishing_watch — Global Fishing Watch

State: `implemented`. Free tier: True.

- `api_key`: Personal GFW API access token; required; masked.

Limitations: CC BY-NC4.0 noncommercial licence: API/token access does not grant profit-directed or trading-use rights. No complete global fleet/raw tracking, guaranteed cargo/owner identity, or historical publication clocks. Grids use at most25 square degrees,31-day ranges and100000 retained rows; events at most1000/provider page; statistics at most366 days. Every transport response is capped at8MiB. GFW service/data lags and eligibility limits apply.

Docs url: https://globalfishingwatch.org/our-apis/documentation

Terms url: https://globalfishingwatch.org/our-apis/documentation/docs/license-rate-limits

Provider parameter template:

```json
{
  "mode": "activity",
  "dataset": "presence",
  "bbox": [
    103.7,
    1.1,
    104.0,
    1.4
  ],
  "start": "2026-11-01",
  "end": "2026-11-02",
  "limit": 100,
  "offset": 0
}
```

### opensky — OpenSky aircraft state vectors

State: `implemented`. Free tier: True.

- `client_id`: Optional OpenSky OAuth API Client ID (use with client secret); optional; nonsecret setup field.
- `client_secret`: Optional OpenSky OAuth API Client secret (use with client ID); optional; masked.

Limitations: Current provider terms require written agreement for operational REST API integration and commercial/for-profit use. Free research access does not establish those rights. Anonymous access provides current states only (documented 400 credits/day/IP); an optional OAuth pair raises quota and enables up to one hour of recent states. Coverage is incomplete; positions are not passenger/cargo totals. No fetch occurs before user connection setup.

Docs url: https://openskynetwork.github.io/opensky-api/rest.html

Terms url: https://opensky-network.org/about/terms-of-use

Provider parameter template:

```json
{
  "bbox": [
    -79.8,
    43.4,
    -79.2,
    44.0
  ],
  "limit": 100
}
```

### crucix_live — Crucix public dashboard / raw sweep import

State: `implemented`. Free tier: True.

No credential fields declared.

Limitations: The hosted /api/data and /api/health routes returned 404 in the bounded audit even though local upstream server code declares them. public_dashboard explicitly parses only the published inline JSON value from www.crucix.live without executing JavaScript. This is secondary context and may contain derived interpretations/reference values. Provider success counts are not independent verification. The AGPL application license is not a blanket underlying-data license.

Docs url: https://github.com/calesthio/Crucix

Terms url: https://github.com/calesthio/Crucix/blob/master/LICENSE

Provider parameter template:

```json
{
  "mode": "public_dashboard",
  "limit": 100
}
```

### world_monitor — World Monitor public intelligence snapshots

State: `implemented`. Free tier: True.

- `api_key`: Optional hosted World Monitor API key (paid API entitlement); optional; masked.

Limitations: Public cached secondary data can be stale, empty, heuristic or upstream-unavailable; flags remain visible. Source dates are not certified historical text/data availability. No browser-session minting, cookies or paid-route bypass. Source/upstream terms remain applicable. Public bootstrap interfaces can change; missing requested groups fail explicitly.

Docs url: https://www.worldmonitor.app/docs/api-reference

Terms url: https://github.com/koala73/worldmonitor/blob/main/LICENSE

Provider parameter template:

```json
{
  "mode": "public_weather",
  "limit": 100
}
```

### osiris_ai — Osiris public intelligence snapshots

State: `implemented`. Free tier: True.

No credential fields declared.

Limitations: Hosted code version is not certified by the reference source commit. Current README target osirislive.app failed DNS in this environment; official legacy osirisai.live returned usable anonymous JSON. No auth/cookie bypass, scanning, AI/account action, linked article, image, stream or tile download. Air-quality route returned no observations and is not advertised as working; direct OpenAQ is separate. Maritime reference has no verified live ship coverage. Curated/editorial risk and status are not calibrated probabilities or measured congestion/availability.

Docs url: https://github.com/simplifaisoul/osiris

Terms url: https://github.com/simplifaisoul/osiris/blob/ad6ab87f2f91354e85913306d237d44a7d652c5b/LICENSE

Provider parameter template:

```json
{
  "mode": "public_snapshot",
  "dataset": "earthquakes",
  "limit": 100
}
```

### google_trends — Google Trends official CSV exports

State: `implemented`. Free tier: True.

No credential fields declared.

Limitations: Relative sampled interest is not absolute search volume. Preserve <1 censoring, missing values and partial periods; partial status stays unknown when absent. Related-query growth is distinct from 0–100 interest. Google Trends API is still limited-access alpha and uses different scaling; no API or pytrends bypass is claimed.

Docs url: https://support.google.com/trends/answer/4365538

Terms url: https://policies.google.com/terms

Provider parameter template:

```json
{
  "mode": "import",
  "dataset": "interest_over_time",
  "geography": "CA",
  "limit": 1000
}
```

### imf_portwatch — IMF PortWatch global ports and chokepoints

State: `implemented`. Free tier: True.

No credential fields declared.

Limitations: AIS-derived aggregate coverage and current revised history, without as-issued release/vintage clocks. Pages/counts can change between requests and are not an atomic inventory snapshot. Query caps are1000 rows/page,20 explicit activity IDs and366 inclusive days. No global raw vessel tracks or verified firm/brand ownership mapping.

Docs url: https://portwatch.imf.org/pages/data-and-methodology

Terms url: https://www.imf.org/en/About/copyright-and-terms

Provider parameter template:

```json
{
  "mode": "ports",
  "limit": 100,
  "offset": 0
}
```

### statcan — Statistics Canada WDS series

State: `implemented`. Free tier: True.

No credential fields declared.

Limitations: No historical publication instant is inferred from date-only or timezone-free fields. Observation values retain provider units/scalar codes; transformations must be explicit.

Docs url: https://www.statcan.gc.ca/en/developers/wds

Terms url: https://www.statcan.gc.ca/en/reference/licence

Provider parameter template:

```json
{
  "vector_ids": [
    41690973
  ],
  "latest_n": 12
}
```

### adsb_lol — adsb.lol aircraft positions

State: `implemented`. Free tier: True.

- `api_key`: Optional adsb.lol API key for higher quotas; optional; masked.

Limitations: Incomplete aircraft coverage; counts are not passenger/cargo totals or complete flight movements. ODbL-1.0 attribution and applicable database-sharing conditions apply. Historical availability is unknown before local retrieval.

Docs url: https://www.adsb.lol/docs/open-data/api

Terms url: https://www.adsb.lol/docs/privacy-and-license/

Provider parameter template:

```json
{
  "latitude": 40.7,
  "longitude": -74.0,
  "radius_nm": 25,
  "limit": 100
}
```

### faa_nas_status — FAA airport disruptions

State: `implemented`. Free tier: True.

No credential fields declared.

Limitations: Reported disruptions only, with no complete per-flight schedule or passenger/freight counts. Some closure notices restrict selected aircraft rather than all commercial traffic. Missing airports are not proven delay-free. Start/reopen strings without a year remain text.

Docs url: https://nasstatus.faa.gov/

Terms url: https://www.faa.gov/website_policies

Provider parameter template:

```json
{
  "limit": 100
}
```

### bts_transportation — BTS monthly transport activity

State: `implemented`. Free tier: True.

No credential fields declared.

Limitations: National aggregate series, not live flight schedules, manifests or airport-level cargo data. Units, scale and seasonal adjustment differ across fields; source labels are retained and no undocumented unit is inferred. Unknown publication times exclude historical as-of use unless supported separately.

Docs url: https://data.bts.gov/stories/s/Monthly-Transportation-Statistics/m9eb-yevh/

Terms url: https://www.bts.gov/learn-about-bts-and-our-work/about-bts/policies

Provider parameter template:

```json
{
  "mode": "observations",
  "start": "2024-01-01",
  "limit": 120
}
```

### aviation_weather — NOAA aviation weather

State: `implemented`. Free tier: True.

No credential fields declared.

Limitations: Forecasts are not realized observations. Provider report/receipt/issue times are retained separately and do not establish when the current API representation first became publicly available. Not a flight schedule or airline demand series.

Docs url: https://aviationweather.gov/data/api/

Terms url: https://www.weather.gov/disclaimer

Provider parameter template:

```json
{
  "mode": "metar",
  "stations": [
    "KJFK",
    "CYYZ"
  ],
  "limit": 100
}
```

### us_wzdx — US official work-zone registry / feeds

State: `implemented`. Free tier: True.

No credential fields declared.

Limitations: Only explicitly selected approved keyless WZDx/CWZ registry endpoints are ingested. Work-zone construction/lane restrictions are not traffic flow, speed, incidents or camera coverage. Fifty states plus DC are enumerated in coverage mode; absent entries are not proof no public data exists. Keyed feeds are listed, not queried with another provider key. Provider revisions, malformed feeds and empty snapshots remain explicit.

Docs url: https://data.transportation.gov/stories/s/Work-Zone-Data-Initiative-Partnership/jixs-h7uw/

Terms url: https://data.transportation.gov/stories/s/Work-Zone-Data-Initiative-Partnership/jixs-h7uw/

Provider parameter template:

```json
{
  "mode": "events",
  "feed_id": "idot",
  "limit": 100
}
```

### caltrans — Caltrans cameras, lane closures and travel times

State: `implemented`. Free tier: True.

No credential fields declared.

Limitations: No all-road traffic coverage, raw vehicle traces or historical camera archive. Camera image fetches retain one approved still up to2MiB without authentication workarounds. Travel-time files may remain online with old observations; availability is not freshness. New lane/travel modes validate one full district feed capped at32MiB then apply local limit/offset/bbox; this is not server pagination and limit does not narrow the download. This source-specific bound does not change other connectors. Full source bounds and dated outcomes are in docs/CALIFORNIA_TRAFFIC.md and the public validation receipt.

Docs url: https://cwwp2.dot.ca.gov/

Terms url: https://dot.ca.gov/conditions-of-use

Provider parameter template:

```json
{
  "mode": "cameras",
  "district": 3,
  "limit": 100
}
```

### iowa_511 — Iowa511 official events / cameras

State: `implemented`. Free tier: True.

No credential fields declared.

Limitations: Current selected agency roadway data, not all-road coverage or a historical footfall/traffic panel. Camera capture/publication clock is unknown; coordinates are camera location, not image georeferencing. Public still-image download is one explicit approved image, at most2MiB, without redirects/cookies. Local time strings are preserved without inventing UTC.

Docs url: https://iowadot.gov/travel-tools/iowa-511/511-data-feeds

Terms url: https://iowadot.gov/travel-tools/iowa-511/511-data-feeds

Provider parameter template:

```json
{
  "mode": "events",
  "limit": 100
}
```

### wsdot — Washington official highway cameras

State: `implemented`. Free tier: True.

No credential fields declared.

Limitations: Current selected agency roadway data, not all-road coverage or a historical footfall/traffic panel. Camera capture/publication clock is unknown; coordinates are camera location, not image georeferencing. Public still-image download is one explicit approved image, at most2MiB, without redirects/cookies. Local time strings are preserved without inventing UTC.

Docs url: https://wsdot.wa.gov/Traffic/api/

Terms url: https://wsdot.wa.gov/Traffic/api/

Provider parameter template:

```json
{
  "mode": "cameras",
  "limit": 100
}
```

### wisconsin_511 — Wisconsin511 events / cameras

State: `implemented`. Free tier: True.

- `api_key`: This state Developer API key; required; masked.

Limitations: Current selected agency roadway data, not all-road coverage or a historical footfall/traffic panel. Camera capture/publication clock is unknown; coordinates are camera location, not image georeferencing. Public still-image download is one explicit approved image, at most2MiB, without redirects/cookies. Local time strings are preserved without inventing UTC.

Docs url: https://511wi.gov/developers/doc

Terms url: https://511wi.gov/developers/doc

Provider parameter template:

```json
{
  "mode": "cameras",
  "limit": 100
}
```

### new_york_511 — New York511 public cameras / events

State: `implemented`. Free tier: True.

No credential fields declared.

Limitations: Current official SPA production configuration publishes a keyless CARS map-features data API. This is distinct from the separately approved NYSDOT TrafficEventsJSON/CameraInventoryXML/WinterJSON/SignsJSON program and the obsolete classic-key workflow. Public camera inventory includes multiple views; capture time is unknown, not camera.lastUpdated. API stability, usage/retention restrictions and permission remain provider-controlled. No historical image archive or full New York traffic-flow completeness is claimed.

Docs url: https://511ny.org/help/24

Terms url: https://511ny.org/help/24

Provider parameter template:

```json
{
  "mode": "cameras",
  "limit": 100
}
```

### oregon_tripcheck — Oregon public TripCheck camera mirror

State: `implemented`. Free tier: True.

No credential fields declared.

Limitations: Current selected agency roadway data, not all-road coverage or a historical footfall/traffic panel. Camera capture/publication clock is unknown; coordinates are camera location, not image georeferencing. Public still-image download is one explicit approved image, at most2MiB, without redirects/cookies. Local time strings are preserved without inventing UTC.

Docs url: https://tripcheck.com/Pages/Frequently-Asked-Questions

Terms url: https://tripcheck.com/Pages/Frequently-Asked-Questions

Provider parameter template:

```json
{
  "mode": "cameras",
  "limit": 100
}
```

### austin_traffic — Austin regional traffic incidents

State: `implemented`. Free tier: True.

No credential fields declared.

Limitations: City of Austin regional incident records only, not statewide Texas traffic/cameras. Dataset includes archived reports; default status ACTIVE filters explicitly. Floating provider timestamps are retained without inventing timezone/publication availability. Dataset metadata has no explicit license ID; permitted-use confirmation and City attribution remain necessary.

Docs url: https://data.austintexas.gov/Transportation-and-Mobility/Real-Time-Traffic-Incident-Reports/dx9v-zd7x

Terms url: https://data.austintexas.gov/Transportation-and-Mobility/Real-Time-Traffic-Incident-Reports/dx9v-zd7x

Provider parameter template:

```json
{
  "mode": "events",
  "status": "ACTIVE",
  "limit": 100
}
```

### alaska_511 — Alaska official511 events / cameras

State: `implemented`. Free tier: True.

- `api_key`: This state Developer API key; required; masked.

Limitations: Current selected agency roadway data, not all-road coverage or a historical footfall/traffic panel. Camera capture/publication clock is unknown; coordinates are camera location, not image georeferencing. Public still-image download is one explicit approved image, at most2MiB, without redirects/cookies. Local time strings are preserved without inventing UTC.

Docs url: https://511.alaska.gov/developers/doc

Terms url: https://511.alaska.gov/developers/doc

Provider parameter template:

```json
{
  "mode": "cameras",
  "limit": 100
}
```

### arizona_511 — Arizona official511 events / cameras

State: `implemented`. Free tier: True.

- `api_key`: This state Developer API key; required; masked.

Limitations: Current selected agency roadway data, not all-road coverage or a historical footfall/traffic panel. Camera capture/publication clock is unknown; coordinates are camera location, not image georeferencing. Public still-image download is one explicit approved image, at most2MiB, without redirects/cookies. Local time strings are preserved without inventing UTC.

Docs url: https://www.az511.com/developers/doc

Terms url: https://www.az511.com/developers/doc

Provider parameter template:

```json
{
  "mode": "cameras",
  "limit": 100
}
```

### idaho_511 — Idaho official511 events / cameras

State: `implemented`. Free tier: True.

- `api_key`: This state Developer API key; required; masked.

Limitations: Current selected agency roadway data, not all-road coverage or a historical footfall/traffic panel. Camera capture/publication clock is unknown; coordinates are camera location, not image georeferencing. Public still-image download is one explicit approved image, at most2MiB, without redirects/cookies. Local time strings are preserved without inventing UTC.

Docs url: https://511.idaho.gov/developers/doc

Terms url: https://511.idaho.gov/developers/doc

Provider parameter template:

```json
{
  "mode": "cameras",
  "limit": 100
}
```

### nevada_511 — Nevada official511 events / cameras

State: `implemented`. Free tier: True.

- `api_key`: This state Developer API key; required; masked.

Limitations: Current selected agency roadway data, not all-road coverage or a historical footfall/traffic panel. Camera capture/publication clock is unknown; coordinates are camera location, not image georeferencing. Public still-image download is one explicit approved image, at most2MiB, without redirects/cookies. Local time strings are preserved without inventing UTC.

Docs url: https://www.nvroads.com/developers/doc

Terms url: https://www.nvroads.com/developers/doc

Provider parameter template:

```json
{
  "mode": "cameras",
  "limit": 100
}
```

### connecticut_roads — Connecticut official511 events

State: `implemented`. Free tier: True.

- `api_key`: This state Developer API key; required; masked.

Limitations: Current selected agency roadway data, not all-road coverage or a historical footfall/traffic panel. Camera capture/publication clock is unknown; coordinates are camera location, not image georeferencing. Public still-image download is one explicit approved image, at most2MiB, without redirects/cookies. Local time strings are preserved without inventing UTC.

Docs url: https://ctroads.org/developers/doc

Terms url: https://ctroads.org/developers/doc

Provider parameter template:

```json
{
  "mode": "events",
  "limit": 100
}
```

### georgia_511 — Georgia official511 events / cameras

State: `implemented`. Free tier: True.

- `api_key`: This state Developer API key; required; masked.

Limitations: Current selected agency roadway data, not all-road coverage or a historical footfall/traffic panel. Camera capture/publication clock is unknown; coordinates are camera location, not image georeferencing. Public still-image download is one explicit approved image, at most2MiB, without redirects/cookies. Local time strings are preserved without inventing UTC.

Docs url: https://511ga.org/developers/doc

Terms url: https://511ga.org/developers/doc

Provider parameter template:

```json
{
  "mode": "cameras",
  "limit": 100
}
```

### louisiana_511 — Louisiana official511 events / cameras

State: `implemented`. Free tier: True.

- `api_key`: This state Developer API key; required; masked.

Limitations: Current selected agency roadway data, not all-road coverage or a historical footfall/traffic panel. Camera capture/publication clock is unknown; coordinates are camera location, not image georeferencing. Public still-image download is one explicit approved image, at most2MiB, without redirects/cookies. Local time strings are preserved without inventing UTC.

Docs url: https://511la.org/developers/doc

Terms url: https://511la.org/developers/doc

Provider parameter template:

```json
{
  "mode": "cameras",
  "limit": 100
}
```

### utah_traffic — Utah official511 events / cameras

State: `implemented`. Free tier: True.

- `api_key`: This state Developer API key; required; masked.

Limitations: Current selected agency roadway data, not all-road coverage or a historical footfall/traffic panel. Camera capture/publication clock is unknown; coordinates are camera location, not image georeferencing. Public still-image download is one explicit approved image, at most2MiB, without redirects/cookies. Local time strings are preserved without inventing UTC.

Docs url: https://udottraffic.utah.gov/developers/doc

Terms url: https://udottraffic.utah.gov/developers/doc

Provider parameter template:

```json
{
  "mode": "cameras",
  "limit": 100
}
```

### colorado_traffic — Colorado public COtrip cameras / events

State: `implemented`. Free tier: True.

No credential fields declared.

Limitations: The official frontend publishes map-features JSON, distinct from Traveliqv2 and legacy keyed COtrip APIs. Returned camera response contained1000 features; no documented total/paging was confirmed, so complete inventory is not claimed. Camera image-update metadata is provider-asserted, not independently verified capture/publication. Only fixed public cocam still-image paths are downloaded; HLS streams are retained as metadata, not fetched.

Docs url: https://www.cotrip.org/

Terms url: https://www.cotrip.org/

Provider parameter template:

```json
{
  "mode": "cameras",
  "limit": 100
}
```

### penndot_traffic — PennDOT free RCRS event data

State: `implemented`. Free tier: True.

- `username`: Issued RCRS data-feed username; required; nonsecret setup field.
- `password`: Issued RCRS data-feed password; required; masked.

Limitations: Public event-feed credentials require an approved request. Modes events/planned_events only, not the separate licensed camera/video partner program. Cleared events may remain30minutes. Provider timestamps have no documented timezone in examples; first-publication/UTC is not fabricated. From/to points approximate event location, not complete road geometry.

Docs url: https://www.pa.gov/agencies/penndot/programs-and-doing-business/online-services/developer-resources-documentation-api

Terms url: https://www.pa.gov/agencies/penndot/programs-and-doing-business/online-services/developer-resources-documentation-api

Provider parameter template:

```json
{
  "mode": "events",
  "limit": 100
}
```

### minnesota_511 — Minnesota approved CARS JSON events

State: `implemented`. Free tier: True.

- `username`: Issued Minnesota JSON feed username; required; nonsecret setup field.
- `password`: Issued Minnesota JSON feed password; required; masked.

Limitations: Access requires agency/vendor approval and credentials authorizing this JSON endpoint. No camera route is inferred from XML or another state. Published ZonedDateTime object units are unspecified; clocks remain raw/unknown rather than guessing seconds or milliseconds. Future fees, limits or revocation are reserved by provider; permanently free/unlimited access is not promised. Paging headers are not retained by text transport, so final-page completion is unknown.

Docs url: https://mn.carsprogram.org/carsapi_v1/console/

Terms url: https://www.dot.state.mn.us/metro/developer.html

Provider parameter template:

```json
{
  "mode": "events",
  "limit": 100,
  "offset": 0
}
```

### us_road_activity — US road activity · FHWA HPMS 2024

State: `implemented`. Free tier: True.

No credential fields declared.

Limitations: Annual averages are not live road traffic, camera coverage or unique vehicle counts. Not every section has every attribute. Single-unit truck counts include buses. Adjacent full-join sections may repeat AADT; summing section AADTs does not yield regional vehicles. Missing values remain null and source zeros are not independently certified. Unknown publication times prevent historical as-of claims before local retrieval.

Docs url: https://data.transportation.gov/Roadways-and-Bridges/HPMS-Spatial-All-Sections-2024/42um-tgh5

Terms url: https://www.fhwa.dot.gov/Policyinformation/hpms/fieldmanual/page05.cfm

Provider parameter template:

```json
{
  "mode": "segments",
  "state_fips": "36",
  "bbox": [
    -74.01,
    40.7,
    -74.0,
    40.71
  ],
  "limit": 100,
  "offset": 0
}
```

### news_rss — Direct world and Canadian news feeds

State: `implemented`. Free tier: True.

No credential fields declared.

Limitations: RSS access is not a full-text or unrestricted republication license. No linked article pages are scraped. Country/category/language filters select editorial feed coverage, not inferred story locations. Each request selects at most eight feeds; partial failures and selection/output truncation are explicit. Retained current text becomes available at retrieval; source-reported publication dates do not establish earlier versions of that text.

Docs url: https://www.bbc.com/news/10628494

Terms url: https://www.bbc.co.uk/usingthebbc/terms/

Provider parameter template:

```json
{
  "mode": "fetch",
  "feed_ids": [
    "bbc_world",
    "cbc_world",
    "un_en"
  ],
  "limit": 100
}
```

### guardian — The Guardian article text

State: `implemented`. Free tier: True.

- `api_key`: Guardian Open Platform API key; required; masked.

Limitations: One explicit page of at most 50 articles per request. A free key is not blanket commercial or redistribution permission. Current body text is not backdated to first publication. API availability, content rights and quota remain provider-specific; no article-page scraping or automatic order/signal generation occurs.

Docs url: https://open-platform.theguardian.com/documentation/

Terms url: https://www.theguardian.com/open-platform/terms-and-conditions

Provider parameter template:

```json
{
  "mode": "search",
  "query": "economy",
  "limit": 20,
  "include_body": true
}
```

### usgs_earthquakes — USGS earthquakes / ComCat

State: `implemented`. Free tier: True.

No credential fields declared.

Limitations: Revised current catalog is not an immutable first-release archive. Observation and updated timestamps are retained separately; historical publication remains unknown. Bounded pages are not complete global coverage.

Docs url: https://earthquake.usgs.gov/fdsnws/event/1/

Terms url: https://www.usgs.gov/information-policies-and-instructions/copyrights-and-credits

Provider parameter template:

```json
{
  "bbox": [
    125,
    25,
    150,
    45
  ],
  "start": "2024-01-01",
  "end": "2024-01-02",
  "min_magnitude": 5,
  "limit": 25
}
```

### usgs_water — USGS water observations / stations

State: `implemented`. Free tier: True.

- `api_key`: Optional free api.data.gov key for higher USGS quotas; optional; masked.

Limitations: Latest may be an old observation from a discontinued sensor. Data is provisional/revisable where marked. last_modified is not treated as first publication. Old labs Observations API is not used.

Docs url: https://api.waterdata.usgs.gov/docs/ogcapi/

Terms url: https://www.usgs.gov/information-policies-and-instructions/copyrights-and-credits

Provider parameter template:

```json
{
  "mode": "latest-continuous",
  "monitoring_location_id": "USGS-01646500",
  "parameter_code": "00060",
  "limit": 25
}
```

### nasa_eonet — NASA EONET natural events

State: `implemented`. Free tier: True.

No credential fields declared.

Limitations: Aggregated reported events are not a complete inventory. Geometry dates can have only daily source precision. Dates do not establish publication or immutable revisions.

Docs url: https://eonet.gsfc.nasa.gov/docs/v3

Terms url: https://eonet.gsfc.nasa.gov/disclaimer

Provider parameter template:

```json
{
  "category": "wildfires",
  "status": "all",
  "days": 30,
  "bbox": [
    -125,
    25,
    -60,
    50
  ],
  "limit": 25,
  "geometry": "latest"
}
```

### noaa_ndbc — NOAA NDBC buoy / coastal observations

State: `implemented`. Free tier: True.

No credential fields declared.

Limitations: No station is assumed operational. A missing station/year file returns a clear provider error. Field-specific missing codes stay null. Annual history uses current station-index position only where known and labels that basis; no historical station movement is reconstructed.

Docs url: https://www.ndbc.noaa.gov/faq/rt_data_access.shtml

Terms url: https://www.weather.gov/disclaimer

Provider parameter template:

```json
{
  "mode": "observations",
  "station": "44013",
  "limit": 100
}
```

### noaa_nhc — NOAA NHC tropical cyclones / best tracks

State: `implemented`. Free tier: True.

No credential fields declared.

Limitations: Empty current results mean no active storms in scope. HURDAT2 is revised retrospective best-track data, not historical as-issued forecast evidence. Publication clocks stay unknown. Forecast GIS URLs are retained references and are not silently downloaded.

Docs url: https://www.nhc.noaa.gov/data/

Terms url: https://www.weather.gov/disclaimer

Provider parameter template:

```json
{
  "mode": "history",
  "basin": "atlantic",
  "storm_id": "AL092021",
  "start": "2021-08-26",
  "end": "2021-09-02",
  "limit": 100
}
```

### nws_alerts — NOAA NWS weather alerts

State: `implemented`. Free tier: True.

- `user_agent`: Optional application/contact User-Agent; optional; nonsecret setup field.

Limitations: Not a long-term alert archive. Some alerts have no geometry; bbox filtering excludes those and cannot replace native zone/area coverage. Active endpoint has no native limit; transport is bounded and retained records are locally capped. CAP sent is preserved as explicit publication time.

Docs url: https://www.weather.gov/documentation/services-web-api

Terms url: https://www.weather.gov/disclaimer

Provider parameter template:

```json
{
  "mode": "active",
  "area": "CA",
  "limit": 100
}
```

### nasa_firms — NASA FIRMS satellite fire detections

State: `implemented`. Free tier: True.

- `map_key`: Free NASA FIRMS MAP_KEY; required; masked.

Limitations: Detections are not distinct fires or surveyed perimeters. Cloud, overpass, confidence and product differences affect coverage. Acquisition is not publication. Responses bounded to8MiB; large areas must be split. Key never retained in request paths or raw receipts.

Docs url: https://firms.modaps.eosdis.nasa.gov/api/area/

Terms url: https://firms.modaps.eosdis.nasa.gov/

Provider parameter template:

```json
{
  "source": "VIIRS_NOAA20_NRT",
  "bbox": [
    -125,
    32,
    -114,
    43
  ],
  "day_range": 1,
  "limit": 1000
}
```

### open_meteo — Open-Meteo forecast / reanalysis

State: `implemented`. Free tier: True.

No credential fields declared.

Limitations: Forecasts are future model values, not realized observations. Historical reanalysis is not station data or an immutable historical issue archive. Free endpoint is for non-commercial personal use and has no service guarantee. Bbox is an explicit sparse grid, not complete raster coverage.

Docs url: https://open-meteo.com/en/docs

Terms url: https://open-meteo.com/en/terms

Provider parameter template:

```json
{
  "mode": "forecast",
  "latitude": 43.65,
  "longitude": -79.38,
  "forecast_days": 2,
  "hourly": [
    "temperature_2m",
    "relative_humidity_2m",
    "precipitation",
    "wind_speed_10m",
    "cloud_cover",
    "shortwave_radiation"
  ],
  "limit": 1000
}
```

### openaq — OpenAQ global air-quality measurements

State: `implemented`. Free tier: True.

- `api_key`: OpenAQ v3 API key; required; masked.

Limitations: Sampling, units and licences differ by provider. Current historical readings can be revised and have no certified release/vintage clock. One explicit page is retained; no automatic full-history claim, representative panel or missing-value fill. OpenAQ v1/v2 are retired; this adapter uses v3 only.

Docs url: https://docs.openaq.org/using-the-api/api-key

Terms url: https://docs.openaq.org/about/terms

Provider parameter template:

```json
{
  "mode": "locations",
  "country": "CA",
  "limit": 20
}
```

### celestrak — CelesTrak satellite orbital elements

State: `implemented`. Free tier: True.

No credential fields declared.

Limitations: GP epoch is a UTC reference time, not data publication time. This supplies orbital elements, not observed satellite locations, mission classification, image rights or a certified collision assessment. Large groups can exceed transport bounds; select smaller groups or explicit NORAD IDs.

Docs url: https://celestrak.org/NORAD/documentation/gp-data-formats.php

Terms url: https://celestrak.org/

Provider parameter template:

```json
{
  "norad_id": 25544,
  "limit": 10
}
```

### noaa_space_weather — NOAA space weather and solar activity

State: `implemented`. Free tier: True.

No credential fields declared.

Limitations: Forecasts and observations remain distinct products. Selection retains the last rows in provider order with full bounded raw response. Observation/issuance dates do not certify historical publication; missing sentinels remain missing. No deterministic loss/market-impact inference.

Docs url: https://www.swpc.noaa.gov/content/data-access

Terms url: https://www.weather.gov/disclaimer

Provider parameter template:

```json
{
  "product": "kp_1m",
  "limit": 100
}
```

### cisa_kev — CISA known-exploited vulnerability catalog

State: `implemented`. Free tier: True.

No credential fields declared.

Limitations: Catalog inclusion is contextual risk evidence, not an active scan or evidence that a particular company installation is affected. Addition dates have day precision and no exact publication timestamp. Current descriptions can change; full raw catalog retained.

Docs url: https://www.cisa.gov/known-exploited-vulnerabilities-catalog

Terms url: https://www.cisa.gov/about/website-policies

Provider parameter template:

```json
{
  "limit": 100
}
```

### openstreetmap — OpenStreetMap facilities and places

State: `implemented`. Free tier: True.

No credential fields declared.

Limitations: Queries require 1–4 explicit equality filters and at most 0.25 square degrees, with up to 1000 results. Choose private_coffee global data or an explicit Europe/North America/Central America/South America/Asia/Africa/Oceania instance. The North America query was live-verified; Private.coffee returned an upstream database error on 2026-12-08. Continental endpoints use regional daily extracts. A result at the limit is potentially truncated. Centers are not verified building outlines; community tags can be incomplete/outdated and do not certify corporate ownership. Failure is explicit, with no silent provider change.

Docs url: https://wiki.openstreetmap.org/wiki/Overpass_API

Terms url: https://www.openstreetmap.org/copyright

Provider parameter template:

```json
{
  "bbox": [
    -79.45,
    43.6,
    -79.3,
    43.75
  ],
  "tags": {
    "shop": "supermarket"
  },
  "limit": 100,
  "instance": "north_america"
}
```

### safecast — Safecast radiation measurements

State: `implemented`. Free tier: True.

No credential fields declared.

Limitations: At most 100 records from one explicit page. Radius is bounded to 500 km. Bbox uses an enclosing radius plus a local page filter, not all matching measurements. Units/devices differ; CPM is not converted to dose or classified against a universal danger threshold. Captured time is distinct from observation availability at retrieval.

Docs url: https://api.safecast.org/

Terms url: https://safecast.org/frequently-asked-questions/openness-and-data-access/

Provider parameter template:

```json
{
  "mode": "measurements",
  "latitude": 35.68,
  "longitude": 139.76,
  "radius_km": 10,
  "limit": 20
}
```

### gdacs — GDACS disaster events

State: `implemented`. Free tier: True.

No credential fields declared.

Limitations: Up to 100 events per page, no automatic full-history download. Bbox filters the returned page only. Alert/severity units differ by hazard. Date strings without a timezone remain source-reported text; no UTC or historical publication clock is invented.

Docs url: https://www.gdacs.org/gdacsapi/swagger/index.html

Terms url: https://www.gdacs.org/documents/2025/GDACS_Terms_of_use_Mar_25.pdf

Provider parameter template:

```json
{
  "mode": "search",
  "event_types": [
    "EQ",
    "FL"
  ],
  "limit": 20
}
```

### ofac_sdn — OFAC current SDN list

State: `implemented`. Free tier: True.

No credential fields declared.

Limitations: The current export is downloaded within an 8 MiB/100,000-entry bound, then filtered/paged locally. This is not automated name matching, legal advice or a compliance decision. Per-entry effective/publication dates are unknown. Short-lived public artifact query tokens are never retained.

Docs url: https://ofac.treasury.gov/sanctions-list-service

Terms url: https://ofac.treasury.gov/faqs/topic/1641

Provider parameter template:

```json
{
  "mode": "sdn",
  "limit": 100
}
```

### reliefweb — ReliefWeb humanitarian reports

State: `implemented`. Free tier: True.

- `appname`: Approved organization appname (only for optional historical reports API; public RSS needs none); optional; nonsecret setup field.

Limitations: Public RSS is a separate current feed, not a substitute for authenticated historical API access. No borrowed appname is used. Original-source content rights apply; no linked report or attachment is downloaded automatically. Current text is not backdated to its first publication.

Docs url: https://apidoc.reliefweb.int/

Terms url: https://reliefweb.int/terms-conditions

Provider parameter template:

```json
{
  "mode": "rss",
  "limit": 20
}
```

### usda_fas — USDA FAS agricultural production / sales / trade

State: `implemented`. Free tier: True.

- `api_key`: Free api.data.gov key; required; masked.

Limitations: Current forecasts/revisions are not historical as-issued vintages. Marketing years differ by commodity/country. Period and latest release labels do not establish historical row availability. Units are retained by ID rather than inferred; join the system-specific dictionaries. No documented server paging; each response is bounded to 8 MiB and 100,000 rows, with local offset/limit selection. Annual or all-country requests may require a narrower route.

Docs url: https://apps.fas.usda.gov/opendatawebv2/

Terms url: https://www.fas.usda.gov/policies-and-links

Provider parameter template:

```json
{
  "mode": "psd",
  "scope": "world",
  "commodity_code": "0440000",
  "year": 2024,
  "limit": 100
}
```

### un_comtrade — UN Comtrade global goods / services trade

State: `implemented`. Free tier: True.

- `api_key`: Free UN Comtrade subscription key (data mode; preview is keyless); optional; masked.

Limitations: Free key can require renewal; bulk and async downloads are premium and unused here. A bounded preview/data response does not certify completeness. Missing/zero quantities are not interchangeable. Current revisions and dataset-level release dates do not reconstruct historical row vintages or vessel cargo manifests. Redistribution/commercial use remains subject to UN terms.

Docs url: https://comtrade.un.org/en/api-docs

Terms url: https://comtrade.un.org/en/license-agreement

Provider parameter template:

```json
{
  "mode": "preview",
  "reporter_code": 124,
  "period": "2024",
  "partner_code": 0,
  "commodity_code": "TOTAL",
  "flow": "M",
  "limit": 10
}
```

### planetary_computer — Planetary Computer spectral scenes / AOI data

State: `implemented`. Free tier: True.

No credential fields declared.

Limitations: Full scenes are not downloaded. Requested dimensions/resampling can differ from native resolution. The final band is a validity mask; cloud/shadow screening remains separate. Numeric source DN is not automatically physical reflectance. Calibration=reflectance currently requires one Sentinel-2 L2A spectral band with verified scene-linked XML quantification and offset. No car counts, inferred ownership or historical publication clocks.

Docs url: https://planetarycomputer.microsoft.com/api/data/v1/openapi.json

Terms url: https://planetarycomputer.microsoft.com/terms

Provider parameter template:

```json
{
  "mode": "search",
  "collection": "sentinel-2-l2a",
  "bbox": [
    -79.4,
    43.6,
    -79.3,
    43.7
  ],
  "start": "2024-06-01",
  "end": "2024-08-01",
  "max_cloud_cover": 10,
  "limit": 5
}
```

### nasa_cmr — NASA CMR science collections / granules

State: `implemented`. Free tier: True.

No credential fields declared.

Limitations: This source returns real searchable metadata and references, not downloaded granule pixels. Some file links require free Earthdata Login or separate provider access. Collection coverage is not an individual observation, and composite periods/revision clocks are not exact first-release history.

Docs url: https://cmr.earthdata.nasa.gov/search/site/docs/search/api.html

Terms url: https://www.earthdata.nasa.gov/data/use-policy

Provider parameter template:

```json
{
  "mode": "collections",
  "short_name": "MOD13Q1",
  "version": "061",
  "limit": 5
}
```

### public_file — Direct public data files

State: `implemented`. Free tier: True.

No credential fields declared.

Limitations: This is a file-transport/parser adapter, not a claim to represent every file host as an independent integrated provider. The sample is a current community-maintained constituent list, not a historical security master. File size defaults to8MiB and can be explicitly raised to64MiB; no redirects, embedded credentials, signed-URL secrets or private/loopback destinations. CSV typing and user-asserted clock mappings are explicit. Opaque formats are retained bytes until selected processing. Provider licensing and accuracy remain separate.

Docs url: https://www.rfc-editor.org/rfc/rfc9110

Terms url: https://dataprotocols.org/open-data-fundamentals/

Provider parameter template:

```json
{
  "url": "https://raw.githubusercontent.com/datasets/s-and-p-500-companies/main/data/constituents.csv",
  "filename": "constituents.csv",
  "maximum_bytes": 1048576
}
```

### public_arcgis — Public ArcGIS records and geometry

State: `implemented`. Free tier: True.

No credential fields declared.

Limitations: Only anonymous, public HTTPS services on port 443. No private services, tokens, editing, attachments or arbitrary SQL. Portal results can be stale and are not automatically followed. Pages are not atomic; limits, pagination support and unknown continuation are retained. Object IDs can change when a publisher refreshes a service. Access does not establish redistribution rights.

Docs url: https://developers.arcgis.com/rest/services-reference/enterprise/query-feature-service-layer/

Terms url: https://www.esri.com/en-us/legal/terms/full-master-agreement

Provider parameter template:

```json
{
  "mode": "query",
  "service_url": "https://services.arcgis.com/cJ9YHowT8TU7DUyn/arcgis/rest/services/FRS_Wastewater/FeatureServer",
  "layer_id": 0,
  "fields": [
    "REGISTRY_ID",
    "CWP_NAME",
    "CWP_STATE",
    "CWP_CITY",
    "NAICS_CODES"
  ],
  "filters": [
    {
      "field": "CWP_STATE",
      "op": "eq",
      "value": "NY"
    }
  ],
  "include_count": true,
  "limit": 5
}
```

### barentswatch_ais — BarentsWatch Norwegian open AIS

State: `implemented`. Free tier: True.

- `client_id`: BarentsWatch AIS full client ID; required; masked.
- `client_secret`: BarentsWatch AIS client secret; required; masked.

Limitations: Norwegian EEZ plus Svalbard/Jan Mayen protection zones, excluding fishing vessels under15m and leisure/sailing vessels under45m. No older-than14-day provider archive, full global fleet, verified ownership or historical publication certification. The8MiB response bound can require a smaller bbox/MMSI/time selection. limit/offset are local, not provider pagination.

Docs url: https://developer.barentswatch.no/docs/AIS/live-ais-api/

Terms url: https://www.barentswatch.no/om/api-vilkar

Provider parameter template:

```json
{
  "mode": "latest",
  "bbox": [
    5.2,
    60.3,
    5.4,
    60.5
  ],
  "limit": 100
}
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

### ibkr_gateway — IBKR Client Portal Gateway market data

State: `implemented`. Free tier: False.

- `port`: Client Portal Gateway port (default 5000); optional; nonsecret setup field.
- `tls_certificate_sha256`: Verified local TLS certificate SHA256 (optional with trusted certificate); optional; nonsecret setup field.

Limitations: Read-only local market data only; no accounts, balances, positions, orders, automated login or session POSTs. Managed startup requires the optional installation and an enabled connection; external Gateways are started by the user. Managed Python TLS uses the exact private Gateway certificate pin. No Windows certificate-store, Registry, service, task or autorun changes are made. Browser certificate warnings require the user's manual review. Snapshots may be delayed, frozen or incomplete. SSO readiness does not verify brokerage-session or market-data permissions.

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

### eris_sofr — Eris SOFR curve and cashflow bundle (SFTP / public HTTPS / import)

State: `implemented`. Free tier: True.

- `sftp_host`: Optional Eris MarketView SFTP hostname (required after 2027-01-01); optional; nonsecret setup field.
- `sftp_username`: Optional Eris MarketView SFTP username; optional; nonsecret setup field.
- `sftp_private_key_path`: Optional local OpenSSH private key path (matching uploaded MarketView SSH public key); optional; nonsecret setup field.
- `sftp_host_key`: Optional pinned OpenSSH server host key (e.g. ssh-ed25519 AAAA...); optional; nonsecret setup field.
- `sftp_port`: Optional Eris SFTP port (default 22); optional; nonsecret setup field.
- `sftp_remote_dir`: Optional Eris SFTP remote directory (default .); optional; nonsecret setup field.

Limitations: Vendor end-of-day par coupons, forecast cashflows, model discount factors and future holiday tables. Eris retires anonymous public FTP/HTTPS on 2027-01-01; configure free registered Eris MarketView SFTP credentials (SSH public-key auth with pinned server host key), import the four official CSVs via mode='import', or use keyless eurex_curves (currency='USD') for published USD SOFR discount factors. Exact file dates only; not executable swap quotes.

Docs url: https://www.erisfutures.com/erismarketview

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

### custom-node-import

```text
usage: quantlab custom-node-import [-h] file

positional arguments:
  file

options:
  -h, --help  show this help message and exit
```

### custom-node-result

```text
usage: quantlab custom-node-result [-h] id

positional arguments:
  id

options:
  -h, --help  show this help message and exit
```

### custom-node-run

```text
usage: quantlab custom-node-run [-h] file

positional arguments:
  file

options:
  -h, --help  show this help message and exit
```

### custom-nodes

```text
usage: quantlab custom-nodes [-h]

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

### export-signals

```text
usage: quantlab export-signals [-h] --file FILE [--output OUTPUT]

options:
  -h, --help       show this help message and exit
  --file FILE      JSON target/dataset_id/symbol/timeframe/fields selection
  --output OUTPUT  New source filename; creates its .manifest.json companion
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

### extract-document

```text
usage: quantlab extract-document [-h] [--start-page START_PAGE]
                                 [--max-pages MAX_PAGES]
                                 id

positional arguments:
  id

options:
  -h, --help            show this help message and exit
  --start-page START_PAGE
                        First PDF page, numbered from 1
  --max-pages MAX_PAGES
                        At most 100 PDF pages per extraction
```

### extracted-document

```text
usage: quantlab extracted-document [-h] id

positional arguments:
  id

options:
  -h, --help  show this help message and exit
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

### graph

```text
usage: quantlab graph [-h] [--revision REVISION] id

positional arguments:
  id

options:
  -h, --help           show this help message and exit
  --revision REVISION
```

### graph-capabilities

```text
usage: quantlab graph-capabilities [-h]

options:
  -h, --help  show this help message and exit
```

### graph-compile

```text
usage: quantlab graph-compile [-h] --file FILE [--node NODE]

options:
  -h, --help   show this help message and exit
  --file FILE
  --node NODE
```

### graph-create

```text
usage: quantlab graph-create [-h] --file FILE

options:
  -h, --help   show this help message and exit
  --file FILE
```

### graph-export

```text
usage: quantlab graph-export [-h] [--revision REVISION] [--output OUTPUT] id

positional arguments:
  id

options:
  -h, --help           show this help message and exit
  --revision REVISION
  --output OUTPUT      New JSON export filename; omit for terminal output
```

### graph-import

```text
usage: quantlab graph-import [-h] --file FILE

options:
  -h, --help   show this help message and exit
  --file FILE
```

### graph-run

```text
usage: quantlab graph-run [-h] [--revision REVISION]
                          [--expected-hash EXPECTED_HASH] [--node NODE]
                          [--saved-inputs SAVED_INPUTS] [--queue]
                          id

positional arguments:
  id

options:
  -h, --help            show this help message and exit
  --revision REVISION
  --expected-hash EXPECTED_HASH
  --node NODE
  --saved-inputs SAVED_INPUTS
                        Verified previous graph-run ID from the same saved
                        revision
  --queue               Queue the exact saved revision and return its job ID
```

### graph-run-receipt

```text
usage: quantlab graph-run-receipt [-h] id

positional arguments:
  id

options:
  -h, --help  show this help message and exit
```

### graph-runs

```text
usage: quantlab graph-runs [-h] id

positional arguments:
  id

options:
  -h, --help  show this help message and exit
```

### graph-save

```text
usage: quantlab graph-save [-h] --file FILE
                           --expected-revision EXPECTED_REVISION
                           --expected-hash EXPECTED_HASH
                           id

positional arguments:
  id

options:
  -h, --help            show this help message and exit
  --file FILE
  --expected-revision EXPECTED_REVISION
  --expected-hash EXPECTED_HASH
```

### graph-validate

```text
usage: quantlab graph-validate [-h] --file FILE

options:
  -h, --help   show this help message and exit
  --file FILE
```

### graphs

```text
usage: quantlab graphs [-h]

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

### import-file

```text
usage: quantlab import-file [-h] [--name NAME] [--media-type MEDIA_TYPE]
                            [--column-types COLUMN_TYPES]
                            [--clock-columns CLOCK_COLUMNS]
                            [--availability-policy {unknown,user_asserted}]
                            [--simulated]
                            file

positional arguments:
  file

options:
  -h, --help            show this help message and exit
  --name NAME
  --media-type MEDIA_TYPE
  --column-types COLUMN_TYPES
                        Explicit CSV column type JSON
  --clock-columns CLOCK_COLUMNS
                        Map event_time and available_at to exact input columns
                        or nested paths
  --availability-policy {unknown,user_asserted}
  --simulated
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

### listener-daemon

```text
usage: quantlab listener-daemon [-h] [--interval INTERVAL]

options:
  -h, --help           show this help message and exit
  --interval INTERVAL  Seconds between poll checks
```

### listener-tick

```text
usage: quantlab listener-tick [-h] [--force] [--no-notify]

options:
  -h, --help   show this help message and exit
  --force      Evaluate all enabled listeners immediately
  --no-notify  Suppress Windows toast notifications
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

### project

```text
usage: quantlab project [-h] [--revision REVISION] id

positional arguments:
  id

options:
  -h, --help           show this help message and exit
  --revision REVISION
```

### project-compare

```text
usage: quantlab project-compare [-h]
                                [--experiments EXPERIMENTS [EXPERIMENTS ...]]
                                [--revision REVISION]
                                id

positional arguments:
  id

options:
  -h, --help            show this help message and exit
  --experiments EXPERIMENTS [EXPERIMENTS ...]
  --revision REVISION
```

### project-create

```text
usage: quantlab project-create [-h] file

positional arguments:
  file

options:
  -h, --help  show this help message and exit
```

### project-entities

```text
usage: quantlab project-entities [-h] --effective-date EFFECTIVE_DATE
                                 [--knowledge-as-of KNOWLEDGE_AS_OF]
                                 [--revision REVISION]
                                 id

positional arguments:
  id

options:
  -h, --help            show this help message and exit
  --effective-date EFFECTIVE_DATE
  --knowledge-as-of KNOWLEDGE_AS_OF
  --revision REVISION
```

### project-report

```text
usage: quantlab project-report [-h] [--revision REVISION] [--output OUTPUT] id

positional arguments:
  id

options:
  -h, --help           show this help message and exit
  --revision REVISION
  --output OUTPUT      New HTML file; its evidence manifest is saved alongside
                       it
```

### project-revise

```text
usage: quantlab project-revise [-h] id file

positional arguments:
  id
  file        JSON content including expected_revision

options:
  -h, --help  show this help message and exit
```

### projects

```text
usage: quantlab projects [-h]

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

### raster-feature

```text
usage: quantlab raster-feature [-h] id

positional arguments:
  id

options:
  -h, --help  show this help message and exit
```

### raster-features

```text
usage: quantlab raster-features [-h] --file FILE

options:
  -h, --help   show this help message and exit
  --file FILE  JSON raster feature request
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

### reproduce-document

```text
usage: quantlab reproduce-document [-h] id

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

### reproduce-raster-feature

```text
usage: quantlab reproduce-raster-feature [-h] id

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

### reproduce-workflow

```text
usage: quantlab reproduce-workflow [-h] id

positional arguments:
  id

options:
  -h, --help  show this help message and exit
```

### research-artifact

```text
usage: quantlab research-artifact [-h] --output OUTPUT script_id artifact_id

positional arguments:
  script_id
  artifact_id

options:
  -h, --help       show this help message and exit
  --output OUTPUT
```

### research-execute

```text
usage: quantlab research-execute [-h] [--language {python,cpp,sql}]
                                 [--name NAME] [--input INPUT]
                                 [--dataset DATASET] [--asset ASSET]
                                 [--timeout TIMEOUT]
                                 file

positional arguments:
  file

options:
  -h, --help            show this help message and exit
  --language {python,cpp,sql}
  --name NAME
  --input INPUT         JSON parameter file
  --dataset DATASET     Saved dataset ID; repeat to select more
  --asset ASSET         Selected retained file/image dataset ID, optionally
                        followed by :filename
  --timeout TIMEOUT
```

### research-export

```text
usage: quantlab research-export [-h] [--output OUTPUT]
                                [--manifest-output MANIFEST_OUTPUT]
                                id

positional arguments:
  id

options:
  -h, --help            show this help message and exit
  --output OUTPUT       New source filename; omit to inspect the complete
                        export as JSON
  --manifest-output MANIFEST_OUTPUT
                        New manifest filename; requires --output
```

### research-file

```text
usage: quantlab research-file [-h] --output OUTPUT id

positional arguments:
  id

options:
  -h, --help       show this help message and exit
  --output OUTPUT
```

### research-get

```text
usage: quantlab research-get [-h] id

positional arguments:
  id

options:
  -h, --help  show this help message and exit
```

### research-prepare

```text
usage: quantlab research-prepare [-h] --file FILE

options:
  -h, --help   show this help message and exit
  --file FILE  JSON preparation specification
```

### research-publish

```text
usage: quantlab research-publish [-h] [--name NAME]
                                 [--column-types COLUMN_TYPES]
                                 [--availability-policy {unknown,user_asserted}]
                                 script_id artifact_id

positional arguments:
  script_id
  artifact_id

options:
  -h, --help            show this help message and exit
  --name NAME
  --column-types COLUMN_TYPES
                        Explicit CSV types, e.g. {"feature":"number"}; other
                        columns remain text
  --availability-policy {unknown,user_asserted}
```

### research-reproduce

```text
usage: quantlab research-reproduce [-h] id

positional arguments:
  id

options:
  -h, --help  show this help message and exit
```

### research-runtime

```text
usage: quantlab research-runtime [-h] [--build]

options:
  -h, --help  show this help message and exit
  --build
```

### research-save

```text
usage: quantlab research-save [-h] [--language {python,cpp,sql}] [--name NAME]
                              [--input INPUT] [--dataset DATASET]
                              [--asset ASSET] [--timeout TIMEOUT]
                              file

positional arguments:
  file

options:
  -h, --help            show this help message and exit
  --language {python,cpp,sql}
  --name NAME
  --input INPUT         JSON parameter file
  --dataset DATASET     Saved dataset ID; repeat to select more
  --asset ASSET         Selected retained file/image dataset ID, optionally
                        followed by :filename
  --timeout TIMEOUT
```

### research-schedule

```text
usage: quantlab research-schedule [-h] id

positional arguments:
  id

options:
  -h, --help  show this help message and exit
```

### research-schedule-action

```text
usage: quantlab research-schedule-action [-h]
                                         --expected-revision EXPECTED_REVISION
                                         [--request-id REQUEST_ID]
                                         {pause,resume,cancel,run_now} id

positional arguments:
  {pause,resume,cancel,run_now}
  id

options:
  -h, --help            show this help message and exit
  --expected-revision EXPECTED_REVISION
  --request-id REQUEST_ID
                        Idempotency token for an explicit run_now
```

### research-schedule-save

```text
usage: quantlab research-schedule-save [-h] --file FILE

options:
  -h, --help   show this help message and exit
  --file FILE
```

### research-schedules

```text
usage: quantlab research-schedules [-h]

options:
  -h, --help  show this help message and exit
```

### research-script

```text
usage: quantlab research-script [-h] id

positional arguments:
  id

options:
  -h, --help  show this help message and exit
```

### research-script-reproduce

```text
usage: quantlab research-script-reproduce [-h] id

positional arguments:
  id

options:
  -h, --help  show this help message and exit
```

### research-scripts

```text
usage: quantlab research-scripts [-h]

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

### restore

```text
usage: quantlab restore [-h] --destination DESTINATION archive

positional arguments:
  archive               Verified state backup ZIP

options:
  -h, --help            show this help message and exit
  --destination DESTINATION
                        New state directory; existing directories are
                        preserved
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
                    [--research-selection RESEARCH_SELECTION]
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
  --research-selection RESEARCH_SELECTION
                        JSON file with an explicit research dataset and
                        field/clock mappings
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
usage: quantlab serve [-h] [--port PORT]

options:
  -h, --help   show this help message and exit
  --port PORT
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

### text-features

```text
usage: quantlab text-features [-h] --file FILE

options:
  -h, --help   show this help message and exit
  --file FILE  JSON preview or reviewed-publication specification; no custom
               code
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
