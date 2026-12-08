# QuantLab2 user manual

This manual covers the shipped local desktop, web dashboard, terminal and Python
clients. The [research manual](RESEARCH_MANUAL.md) teaches the research process;
the [reference](REFERENCE_MANUAL.md) explains contracts and registers every model
and source. Read [limitations](LIMITATIONS.md) before interpreting market results.

## First launch, tour and manuals

After setup and session sign-in dialogs are finished or deliberately deferred,
the app asks whether you want the complete tour. Allow **120–160 minutes** for
its 263 steps: workflows, 58 models, 98 source entries and 63 terminal commands.
Running models, registering for keys or collecting real data takes extra time.

Choose **Start tour**, **Not now** or **Don't show again**. The nonmodal guide
leaves the app usable. **Back / Next** walks the steps; **Topic / Step** jumps to
a specific subject. Model steps select a hypothetical sample and source steps
select a catalog entry. They never execute a model, fetch a provider, book a
paper event or place an order. **Minimize** folds the guide; **Pause** saves the
current step and visits in this workspace. Reopen **Help / Tour** to resume,
revisit or restart. A declined/completed tour does not automatically reopen.

Use **Manuals** in the sidebar or **Help / Tour → Manuals** to read these four
manuals. **Download Markdown** saves the full selected manual, including the
complete model/source/terminal reference. Terminal equivalents are `manuals`
and `manual user --output NEW_FILE.md`.

## Install, launch and choose a workspace

Run the Windows installer as your own user. It installs the native desktop,
separate web launcher and terminal launcher, with an application Python
environment. Personal state, credentials and WebView2 browser files are separate
from application files. Use the installer summary to locate the actual state
directory. An update should retain that state; keep a verified backup first.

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
synthetic exercises. A source omitted from setup is unconfigured, not broken.

For a prepared installation, use `setup --config PATH --dry-run` before
`setup --config PATH`. The configuration importer supports the documented JSON
schema and external environment references; see [configuration setup](../SETUP_CONFIG.md).
Keep real credentials in the private file/environment and out of research
examples, repositories, screenshots and exported reports.

## Session-start sign-ins and IBKR

The session checklist covers every configured connection, including declared
custom-feed browser sessions. Open each listed login in the normal browser,
complete the provider's login/MFA, then recheck supported status. A manual
confirmation applies to the interactive session; it is not proof of a usable
market quote. Reopen the checklist whenever a provider session expires.

IBKR uses the separately installed **Client Portal Gateway** and Java on the same
computer. QuantLab2 does not install or start them. This connector uses local
login and MFA rather than hosted OAuth or an API key. Start the Gateway,
authenticate locally and verify its certificate or exact configured certificate
fingerprint. An unreachable Gateway needs setup; a reachable Gateway that
requires authentication offers **Open Gateway sign-in**. Choose the exact stock listing/conid before
fetching a quote or history. QuantLab2's implemented adapter is read-only; the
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
| Workspace | Check engine, saved data and recent work | State directory, source dates and whether data is synthetic |
| Models | Select any registered model, load sample, edit parameters, run | Units, assumptions, convergence and acceptance |
| Options | European/American pricing, simulation and implied volatility | Exercise convention, dividend/rate assumptions and solver error |
| Volatility | Fit and evaluate saved smiles/surfaces | Quote conventions, train/holdout gates, approved maturity scope |
| Rates | Choose currency, dated trade, curves and fixings | Index identity, calendars, availability and required coverage |
| Portfolio risk | Historical/conditional risk and allocation work | Return alignment, horizon, exposure units and residual diagnostics |
| Backtest | Lagged research simulation | Costs, signal availability, holdouts and source selection |
| Paper portfolios | Persistent cash/share books | Account currency, current revision, exact frozen preview |
| Portfolio planner | Multiple dated decisions and first-step preview | Forecast horizon, costs, cash constraints and baseline revision |
| Currencies | CAD-pivot reporting, stress and P&L bridges | Common FX date, lag and fixed-holding versus ledger scope |
| Data | Configure/fetch/import and inspect saved snapshots | Adapter state, key requirements, clocks and raw/adjusted basis |
| Securities | Review exact-date listings, events and coverage | Permanent IDs, unresolved aliases and accepted reduced history |
| Monitoring | Rules, evaluations, alerts and schedules | Worker activity, eligible saved observations and thresholds |
| Runs | Inspect, reproduce and compare retained calculations | Inputs, dataset/engine hashes, warnings and hypothesis |
| Operations | Source evidence, jobs and operational status | Observation basis, dated explicit check and latest attempt |
| Setup | Sources, keys, sign-ins and preferences | Required fields and actual connection status |

Light/dark theme changes the presentation. Orange is the primary accent; red and
green express status. A green numerical result is not a forecast or trading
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

CSV imports require `event_time` and `close`; use `symbol` for multiple assets and
provide `available_at` only when supported by source evidence. JSON imports take
an array of records. Date-only observations are allowed where the input contract
permits them; availability requires a timezone-bearing timestamp. Inspect the
dataset and quality report after import. Imported assertions are not independent
provider verification. Use raw prices when explicit cash/share splits and
dividends are also applied; adjusted prices plus those events double count them.

From the terminal:

```powershell
python -m quantlab catalog
python -m quantlab datasets
python -m quantlab dataset DATASET_ID
python -m quantlab inspect-data DATASET_ID
python -m quantlab import-csv "C:/Research/observations.csv" --name "Reviewed input"
```

## Run, inspect and reproduce a model

Open **Models**, choose a method and load its sample. Every sample is a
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

## Evidence, exports, maintenance and recovery

Operations separates **latest observation**, **last explicit provider check** and
**latest successful ingestion**. `data_ingested` means a dated stored download;
it is not a fresh passing provider query. A later failure remains visible, and a
historical credential failure is retained even when later ingestion supersedes it.

Strategy export supports only the explicitly implemented portable specification.
It does not translate every model or hypothesis automatically. Review the export
manifest, units, signal timing and cost assumptions. Pine executes in TradingView;
broker-oriented examples remain GET-only signal/data workflows unless a separate
approved execution integration exists. See the export view and [reference](REFERENCE_MANUAL.md).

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

Use `backup NEW_FILE.zip` for a consistent registry plus immutable artifacts.
Backups contain private data. Credential restore is bound to the original Windows
user/machine protection; reconfigure keys on a different identity. Test restore
into a separate home before replacing working state. Never delete the original
state to troubleshoot an installation.

If a model is unavailable, check `doctor` and the pinned solver dependency. If a
feed fails, inspect required fields, sign-ins, entitlements and the dated status;
do not infer an outage from one malformed request. If replay fails, retain all
receipts/blobs and inspect identities before repairing anything. If a scheduled
check did not run, verify the worker and rule state first.
