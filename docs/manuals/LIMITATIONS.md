# Readiness and limitations

This is the current scope of the implemented local workstation. It is not a
growing list of unbuilt architecture ideas. The fixed [issue record](../KNOWN_ISSUES.md)
tracks E1–E6: repaired implementation defects and explicitly accepted coverage or
model limits remain distinct. No new confirmed implementation defect is asserted
by this manual.

## Implemented scope

QuantLab2 Desktop (`QuantLab2.exe`), Terminal CLI, background Windows Signal
Listener daemon (`quantlab-listener.exe`), and Python SDK expose the same
retained research state stored in your configured User Data Folder (default
`%LOCALAPPDATA%\QuantLab2\state`). Standalone browser webapp mode has been removed.
**Workflow** is the primary node workspace; its final candidate and release
checks are recorded in [RELEASE_ACCEPTANCE.md](../RELEASE_ACCEPTANCE.md).
The registered numerical methods execute in a warm C++20 + OpenMP + AVX2 +
DirectCompute GPU engine; user Python custom nodes compile automatically via
the static AST-to-C++20 MSVC compiler (cached in `<UserData>\cache\compiled_nodes\`),
with optional Cython and transparent bounded Python fallback for dynamic code.
Passing software tests or an empirically supported historical study does not
guarantee future live trading profitability or institutional approval.

## Node-workflow boundaries

- A saved graph retains its controls, wires, layout and revision. **Check** checks
  wiring/required controls; it does not test provider permission, source clocks
  or mathematical acceptance. Graphs have at most 20 nodes/200 edges.
- **Run graph** and **Run node + inputs** can explicitly fetch sources through
  their ancestors. **Use saved inputs** requires verified completed outputs from
  the same saved graph revision and executes only the selected node. Importing a
  graph does not import its datasets, keys, runtime or original project.
- **Node outputs** and **Saved runs…** identify the run/revision actually shown.
  Earlier results do not become outputs of an unsaved edit. A failed node stops
  downstream work; an integrity failure rejects the exact damaged read while
  listings can retain healthy objects and mark the damaged one unreadable.
- **Models** includes all registered families. Only the five declared
  statistical/execution research methods use `research_selection`; other methods
  keep their own explicit parameters and supported specialized bindings. A
  diagram does not make incompatible units, instruments or model inputs valid.

## Data boundaries that still matter

Research preparation and custom code create new frozen data; they do not repair
unobserved publication history. The preparation receipt records local creation
separately from retained source clocks. A matching replay verifies saved bytes
and computations, not the economic accuracy or causal validity of an authored
feature. Simulated parents remain labelled simulated through preparation and
publication.

| Boundary | Actual consequence | Supported response |
|---|---|---|
| Historical issue identity | Free/current symbol lists do not supply complete permanent issue IDs, ticker changes, corporate actions and delisting outcomes | Restrict the universe and date scope; retain unresolved coverage; import a licensed/reviewed master only if available |
| SARON | Fourteen published historical corrections are supplied, but complete current realized fixings are still not established | Combine the identified correction source with supported SNB observations; missing required fixings reject |
| AUD/NZD OIS | Secondary overnight observations do not supply full free AONIA/NZIONA discount curves | Use explicit supplied curves only with their assumptions; do not relabel cash futures/BKBM swaps or policy history as full OIS |
| CAD curves | A public CAD CORRA vendor-modelled discount curve is implemented; executable calibration quotes and independent collateral certification are not supplied | Use the published-curve loading/valuation scope and zero-curve risk; do not claim market-quote refit PV01 |
| Direct RBA/RBNZ access | This installation observed access failures; separately selected DBnomics/BIS observations have their own coverage and lag | Inspect source identity/date and choose those sources explicitly; missing eligibility still rejects |
| Free market prices | Quotas, exchange coverage, delays, adjustments and history depth vary | Check each catalog entry and actual saved response; no universal real-time/executable-price claim |
| Publication vintages | Downloaded historical values may contain revisions without proven original publication times | Preserve receipt/publication clocks; historical `as_of` excludes unavailable rows |
| Equity options | Current Deribit inverse-crypto snapshots do not provide historical OPRA equity-option chains | Use authorized correctly normalized inputs for separate explicit studies; never transfer crypto validation to equity options |

The current CAD implementation and historical SARON corrections supersede older
statements that those capabilities are wholly absent. [Rates repair](../RATES_DATA_REPAIR.md),
[published curves](../PUBLISHED_CURVES.md), [currency rates](../CURRENCY_RATES.md)
and each live catalog entry supply the exact source/model distinction.

## Product and execution boundaries

The optional IBKR adapter reads stock contract definitions, snapshots and bars
through a locally authenticated **Client Portal Gateway**, distinct from
IB Gateway/TWS. It needs its own local runtime/session, explicit TLS pin and
manual login/MFA; an account alone is not an OAuth integration. Disabled IBKR is
not started or probed. No certificate-store, Registry, autorun or Windows-service
change is authorized by this connection. Actual end-to-end validation covered IBM's
selected listing, a delayed quote and daily bars. Other symbols, permissions,
data subscriptions, products and sessions require their own checks. It does not
read account balances/positions or place orders. An IBKR account alone does not
prove market-data entitlement or broad product coverage.
[Implemented adapter and evidence](../IBKR.md),
[IBKR product/data permissions](https://www.interactivebrokers.ca/en/accounts/trading-and-market-data.php).

IBC states that clients' own applications cannot submit API orders for equities
on Canadian exchanges/marketplaces. This is a specific published restriction;
it is not a statement that every US-market or futures API workflow is prohibited.
QuantLab2 submits no orders in any case.
[Official Canadian API FAQ](https://www.interactivebrokers.com/support/faq/content/use-api-canada-73525898).

Paper accounting is long-only, single-currency cash/share accounting. It omits
margin, short borrow, derivative exercise/assignment, futures settlement/roll,
bond settlement/coupon custody, tax lots and tax reporting. Option/futures/bond
tutorials therefore use pricing, risk and scenario research, not unsupported
tradable cash/share backtests. Currency reporting is not an FX execution ledger.
An ETF price series does not encode fund distributions, fees, changing holdings
or creation/redemption mechanics automatically.

Questrade documents account/market-data access for personal applications, with
trade placement described for partner developers. A provider's exposed endpoint
does not make it an implemented QuantLab2 broker integration. Generated Questrade
and IBKR standalone companions review retained signals; they make no broker
requests or orders and do not connect an account automatically.
[Questrade getting started](https://www.questrade.com/api/documentation/getting-started).

Pine Script v6 is TradingView's hosted language. A supported exported strategy
must be reviewed under TradingView's simulator, costs, timing and data context;
it is not execution of QuantLab2's C++ engine inside Pine.
[Pine v6](https://www.tradingview.com/pine-script-docs/welcome/),
[broker emulator](https://www.tradingview.com/support/solutions/43000786181-broker-emulator/).

## Model and statistical boundaries

- Vanilla GBM, CRR, Heston, SABR and PDE methods retain their exercise, carry,
  quadrature/grid and approximation contracts. A finite strike check is not a
  global certificate. No general exotic-payoff framework is implied.
- Published discount loading is distinct from fitting observed par instruments.
  Quote-refit risk requires the original supported calibration instruments and
  successful independent refits. Historic fixings cannot be forecast away.
- Some current real quote sets reject SABR, Heston or SSVI fit gates. This is an
  audited model-fit limitation. Accepted convex fits can have approved use only
  at calibrated expiries. Do not relax gates or claim unseen-expiry validation.
  [Market-fit audit](../MARKET_FIT_AUDIT.md).
- Covariance, return forecasts and scenarios share one declared horizon.
  Numerical optimizer acceptance does not validate those estimates or certify
  infeasibility when a solve fails.
- ADF is not a cointegration test. Admissible OU estimation is not stationarity
  proof. Kalman smoothing consumes future observations. Training transforms,
  features and labels must obey causal availability.
- PSR/DSR, tail tests, bootstrap intervals and multiple-testing controls have
  sample-size/dependence assumptions. A synthetic short sample supplies no
  economic inference. Complete trial history and honest untouched holdouts matter.
- Daily capacity/impact models do not reconstruct live queue priority, order-book
  liquidity, borrow/funding, stochastic fills or exchange-specific matching.
- Credit/rates/full-revaluation methods do not establish ISDA certification,
  legal netting, collateral/XVA, cross-currency basis or regulatory capital approval.

The complete assumptions are carried by each installed registered method
contracts; use the reference appendix rather than inferring scope from a name.

## Research runtime and study boundaries

- Python, SQL and custom C++ execution needs an existing Docker Linux engine
  and an explicitly built optional image. Code can be saved without it. Jobs
  have no network access, receive only selected inputs, and have no host-code
  fallback. Third-party pretrained NLP corpora/models and optional GPU execution
  are not supplied by the image merely because a library is installed.
- JSON/CSV/image artifact validation checks structure, byte bounds and hashes;
  it does not certify an object detector, label quality, accounting interpretation
  or economic feature. CSV numeric/boolean types require an explicit mapping.
  Default publication is unknown; reviewed author timestamps are still assertions.
- Built-in HTML/plain-text and digital PDF extraction retain original bytes,
  hashes, source/page identity and extracted Unicode spans. PDF work needs the
  optional offline runtime; encrypted PDFs reject and scanned pages have no OCR.
  Lexical/numeric previews are not trained sentiment, issuer ownership or audited
  accounting interpretation. **Publish … reviewed selections** binds an exact
  reviewed preview; recurring new text requires a new human review.
- Roadwork reports, public camera stills, annual HPMS AADT, aircraft positions,
  airport disruptions, monthly national transport activity and port calls are
  different measures. They cannot be substituted for complete live traffic,
  passenger/freight totals, inventory or issuer revenues. Coverage and units stay
  with the source, and adjacent road-section AADTs cannot simply be summed.
- Satellite catalog search returns metadata. Retained preview or approved image
  downloads provide pixels, but a scene footprint is not a verified preview
  transform. Coarse public imagery does not establish individual parking-lot
  vehicle counts. Resolution, cloud masks, georeferencing and labelled accuracy
  need separate checks; no pretrained Target-specific detector is supplied.
- Built-in spectral summaries/NDVI operate on supported retained AOIs, with
  explicit calibration/grid/mask and valid-pixel rules. Stored DN and rendered
  previews are not reflectance. Unknown source publication stays unknown after
  summarization; NDVI is not a facility activity or stock-return predictor.
- Project brand/site/facility-to-issuer mappings are user-curated, effective-dated
  and evidence-linked. They do not rewrite security identity or prove historical
  knowledge. Model comparison does not rank candidates as investment advice.
- **Assert entity / feature labels** (`set_fields`) is add-only text assignment
  with evidence and declared knowledge/publication clocks, not an ownership
  lookup or expression engine. It cannot change source clocks/scientific values.
  Later or unknown assertions remain ineligible for earlier joins/model inputs;
  selecting, renaming or aggregating cannot erase that constraint. Chained
  as-of joins and renamed feature objects still require actual eligible rows.
- Downloading retained source/input manifests/artifacts, exporting frozen signal
  replay and translating strategy logic are separate operations. The portable
  strategy translator supports its declared long/cash SMA rule only. Frozen
  signal exports replay saved weights/alerts and do not translate their producing
  model. Lossless arbitrary-hypothesis/Pine translation and live broker orders are
  not supplied. See the [research manual](RESEARCH_MANUAL.md) and
  [export examples](../../examples/exports/README.md).

## Operations and assurance

Local monitoring needs a running service or worker and eligible saved snapshots.
Fetching providers is separate. Reproducing a run verifies computation from its
retained artifacts; it does not prove independent model approval, hardware
availability, source correctness or future performance. A source ingestion
observation is dated evidence, not a promise of current uptime or full coverage.

Recurring runs use an explicit saved workflow/code receipt or request and are
paused by default. They run while the local service/worker is active, skip missed
slots and prevent overlapping occurrences; this is not an installed OS service or
an exchange-calendar/DST scheduler. Pause/cancel affects future dispatch; queued
jobs have their own cancellation and retained attempts. Setup requests keys and
session requirements for selected sources, including free keys and declared
user-added feeds. A saved key or earlier successful check does not establish
current data access; no unattended sign-in/MFA is implied.

The Eris replacement transport remains unvalidated as a maintenance continuity
risk. That statement does not establish that the retained/current endpoint is
down. Offline fixtures do not become live paid-provider checks. Manual and
candidate catalog entries are not silently promoted to connected feeds.

The application is a local single-user workstation. It is not a highly available
distributed service, independently approved institutional trading platform or
automated broker execution system. iOS delivery is outside the current delivery
scope. These boundaries are deliberate scope statements, not additional E1–E6
repair tickets.
