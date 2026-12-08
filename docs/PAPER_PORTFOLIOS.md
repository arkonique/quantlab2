# Paper portfolios and local monitoring

QuantLab2 0.8 adds persistent simulated cash/share accounts, native accounting,
frozen rebalances and local health alerts. Accounts default to CAD; USD, EUR,
GBP, JPY, CHF, AUD and NZD are also supported. Each account has one base currency.
Positions are long only and cash must remain nonnegative. These workflows do
not submit broker orders, open brokerage accounts or purchase data.

The three native contracts are `paper_portfolio`, `paper_rebalance` and
`paper_monitor`. Python binds dates, source identity, immutable snapshots,
SQLite transactions and worker scheduling. Final test counts and deployment
evidence are recorded in [VALIDATION.md](VALIDATION.md).

## Dashboard workflow

1. Open **Paper portfolios** and expand **New paper account**. Enter its name,
   currency, opening cash and timezone-bearing opening time.
2. Select **Market inputs**. Choose explicitly declared manual scenario prices,
   one or more saved price snapshots, or the last account quotes. Enter stable
   instrument IDs and symbols. Saved-source bindings also identify the provider
   and exact source symbol. An instrument ID does not silently merge listings,
   currencies, aliases or providers.
3. Record a **Paper trade**, or set target percentages and **Preview rebalance**.
   Inspect orders and costs before **Commit paper rebalance**. Unallocated target
   weight remains cash. A preview cannot commit after the account revision or
   its valid source inputs change.
4. Use **Mark portfolio** to retain a new valuation. Positions show the source
   and observation time of their marks. The account header shows its valuation
   time; this is a saved valuation rather than a streaming quote claim.
5. Cash deposits/withdrawals and explicit splits, cash dividends, account fees
   and cash interest are under **Cash flows and corporate actions**. For a split,
   provide the independently declared post-split raw price. Dividend amounts are
   total cash credited, not a per-share rate.
6. Inspect valuation history, the event ledger and attribution. **Verify ledger
   replay** compares frozen inputs with the archived native calculation.

Valuation, event and receipt tables support **Older**, **Newer** and **Latest**
across retained history. Pages stay on one verified snapshot while new activity
is recorded. [History API and terminal guide](PAPER_HISTORY.md).

Body text and controls use sans serif; headings/branding use serif. The orange
palette, light/dark/system appearance preference and custom scrollbars are
included in this release.

## Prices, identity and time

Manual quotes are labelled paper scenarios. Each declares `instrument_id`,
`symbol`, account currency, positive `price`, `event_time`, `available_at`,
`source_reference`, `price_basis: "raw"` and `manual: true`. They establish the
user's scenario assumptions, not independently observed market prices or an
original publication vintage.

Saved snapshots retain raw/record/provenance/request hashes and explicit source
bindings. Both event and availability time must be visible at the valuation
cutoff. Required quotes must pass the account's age limit (seven days by
default). Unknown currency, adjusted input, future/unavailable prices, ambiguous
observations and conflicting identities reject. Existing quotes can be carried
only with their original timestamps; choosing **Last account quotes** does not
make them new observations. Failed valuation requests leave the prior ledger
intact.

Raw share prices are required because corporate actions are separate events.
Adjusted histories cannot be combined with explicit splits/dividends without
double counting. The source's raw-price and currency declarations remain
assertions that need appropriate data rights and validation.

## Accounting and rebalance policy

C++ maintains cash, shares, average acquisition cost, realized/unrealized P&L,
income, fees and portfolio equity. Acquisition basis excludes separately
expensed execution fees. Slippage changes the simulated fill price; commission
and fixed per-order fees reduce cash. The P&L reconciliation is
`net P&L = realized + unrealized + income - fees`.

External deposits/withdrawals issue or redeem portfolio units at the pre-flow
unit NAV, so external flows do not create investment returns. Unitized NAV gives
the retained time-weighted return and drawdown path. The system does not infer
tax lots, tax treatment, settlement financing or unreported corporate actions.

Rebalancing solves for post-cost equity with declared target weights and costs.
Sells precede buys. Fractional shares are supported by default; explicit lot
policy can instead round target holdings down and report residual cash/tracking
error. The simulator does not claim executable liquidity, partial fills,
exchange queues, borrow availability or live brokerage execution.

## Terminal and SDK

The following JSON is an explicitly hypothetical documentation scenario. Save it
as `paper-create.json`; opening time can be replaced with your desired paper
start. A `request_id` names one logical operation: retain it when retrying that
same request and use a new one for a different operation.

```json
{
  "action": "create",
  "request_id": "example-paper-open-20261206",
  "name": "Documentation scenario",
  "base_currency": "CAD",
  "initial_cash": 100000,
  "as_of": "2026-12-06T12:00:00Z"
}
```

```powershell
python -m quantlab paper --file paper-create.json
python -m quantlab paper-accounts
python -m quantlab paper-account ACCOUNT_ID
```

Replace `ACCOUNT_ID` with the returned account ID. A mutation requires the exact
current `expected_revision`. Save this example as `paper-trade.json`:

```json
{
  "action": "trade",
  "account_id": "ACCOUNT_ID",
  "expected_revision": 0,
  "request_id": "example-paper-buy-20261206",
  "as_of": "2026-12-06T12:01:00Z",
  "instrument_id": "EXAMPLE-ABC-CAD",
  "side": "buy",
  "quantity": 10,
  "commission_bps": 0,
  "slippage_bps": 0,
  "fixed_fee": 1,
  "quotes": [{
    "instrument_id": "EXAMPLE-ABC-CAD",
    "symbol": "ABC",
    "currency": "CAD",
    "price": 100,
    "event_time": "2026-12-06T12:01:00Z",
    "available_at": "2026-12-06T12:01:00Z",
    "source_reference": "Hypothetical documentation scenario",
    "price_basis": "raw",
    "manual": true
  }]
}
```

```powershell
python -m quantlab paper --file paper-trade.json
python -m quantlab paper-account ACCOUNT_ID
python -m quantlab paper-replay ACCOUNT_ID
python -m quantlab paper-replay RECEIPT_ID --receipt
```

The frozen scenario buys ten shares at 100 with a fee of one: cash is 98,999,
equity is 99,999 and net P&L is -1 before a subsequent price change. These numbers
describe this scenario, not an asset recommendation or observed market data.

`fund` uses a signed `amount`. `corporate_action` uses `event_type` (`split`,
`dividend`, `fee` or `interest`) and explicit `ratio` or cash `amount`.
`rebalance_preview` accepts `target_weights`, quote inputs and costs;
`rebalance_commit` accepts the returned `preview_id` with the unchanged account
revision. Commit cannot override its frozen weights, prices or costs.

`quantlab.sdk.LocalClient` and `APIClient` expose `paper(action, **controls)`,
`paper_accounts()`, `paper_account(id)`, `paper_replay(**controls)` and
`monitoring(action=None, **controls)`. HTTP clients share the authenticated
`/api/paper/accounts`, `/api/paper`, `/api/paper/replay` and `/api/monitoring`
routes used by the dashboard.

## Monitoring

Open **Monitoring** and configure an account rule: drawdown, position
concentration, maximum quote age, check interval and optional auto-mark. New
accounts receive the default local account rule through the application service.
The worker requires the local server or continuous worker process to remain
running. The dashboard shows its last tick and polls alert summaries while the
monitoring view is open.

Auto-mark consumes newer eligible **stored snapshots only**. It makes no
outbound provider requests and creates no trades or rebalances. Provider keys,
data rights and the separate ingestion workflow still govern data acquisition.
Manual prices, stale/missing prices and failed checks remain visible as alerts.

Model/data rules bind a frozen reference snapshot, a current source identity, a
numeric field and a registered model method. Input-distribution drift uses
configured PSI/KS diagnostics and adequate sample controls. Current observations
must follow the reference period; a snapshot cannot silently become its own
post-baseline comparison. These are heuristic input-health checks, not proof of
predictive failure, guaranteed stability or automatic model approval.

Rules, evaluations and local alerts persist. Acknowledging an alert records that
it was seen; it does not resolve the underlying condition. A later healthy
evaluation resolves a condition. Evaluation receipts can be replayed from the
dashboard or with the monitoring action `replay`.

```powershell
python -m quantlab monitoring
python -m quantlab monitoring --params '{"action":"evaluate"}'
python -m quantlab monitoring --params '{"action":"replay","evaluation_id":"EVALUATION_ID"}'
```

## Persistence and limits

SQLite transactions enforce expected revisions, account-scoped idempotent
requests and atomic event appends. Immutable event chains, receipt hashes,
source identities, archived native engines and contracts support tamper
detection and exact replay. Replaying an earlier receipt uses its frozen input
state rather than today's book or quotes.

The current account API returns a bounded recent history/event window; immutable
ledger verification and replay cover the retained full account chain. Runtime
limits bound accounts, instruments and events. This is a local single-user
research deployment, not a multi-tenant brokerage, regulatory reporting system
or live order router. Multi-currency accounts, implicit FX, leverage, shorting,
derivative collateral/margin and broker tax-lot reconciliation are outside this
defined paper cash/share scope.

No paid data or temporary trial is required by this extension. Existing free
coverage limits remain explicit; historical security coverage stays the accepted
reduced capability and iOS delivery stays deferred.

[Validation](VALIDATION.md), [source coverage](PUBLISHED_CURVES.md),
[remaining platform scope](MODEL_COVERAGE.md).
