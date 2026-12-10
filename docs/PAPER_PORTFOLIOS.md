# Paper portfolios and local monitoring

QuantLab2 provides persistent simulated cash-and-share accounts with deterministic native accounting, frozen two-step rebalances, and local health monitoring. Accounts default to CAD and also support USD, EUR, GBP, JPY, CHF, AUD, and NZD, with one base currency per account. Positions are strictly long-only and cash balances must remain nonnegative. Nothing in the paper-portfolio workflow submits broker orders, opens brokerage accounts, or purchases market data.

Accounting, rebalance solving, and rule evaluation run inside the native C++20 engine (`quantlab-core.exe`) through three contracts: `paper_portfolio`, `paper_rebalance`, and `paper_monitor`. The Python application layer manages timestamps, source identity bindings, immutable snapshot verification, SQLite transactions, and local worker scheduling. Test results and deployment verification receipts are recorded in [VALIDATION.md](VALIDATION.md).

## Desktop workflow

1. Open **Tools → Paper portfolios** and expand **New paper account** to configure the account name, base currency, opening cash, and timezone-bearing opening timestamp.
2. Under **Market inputs**, choose explicitly declared manual scenario prices, one or more saved raw-price snapshots, or the account's carried last quotes. Provide stable instrument IDs and symbols; saved-source bindings must also identify the provider and exact source symbol so an instrument ID can never silently merge distinct listings, currencies, aliases, or providers.
3. Record an individual **Paper trade**, or enter target allocation weights and run **Preview rebalance** to inspect orders, fills, and fees before choosing **Commit paper rebalance**. Any unallocated target weight remains in cash, and a preview cannot commit if the account revision or its eligible source inputs have changed in the meantime.
4. Run **Mark portfolio** to persist a new valuation snapshot. Each position displays the source and observation time of its mark, and the account header reports the saved valuation timestamp rather than claiming a live streaming quote.
5. Record external deposits, withdrawals, splits, cash dividends, account fees, and cash interest under **Cash flows and corporate actions**. Splits require an independently declared post-split raw price, and dividend amounts represent the total cash credited to the account rather than a per-share rate.
6. Review valuation history, the event ledger, and attribution breakdowns, and run **Verify ledger replay** to re-execute the archived native calculation against its frozen inputs and confirm exact agreement.

Valuation, event, and receipt tables support **Older**, **Newer**, and **Latest** pagination across the full retained history while pinning each browse session to a single verified snapshot. See [Paper-history browsing](PAPER_HISTORY.md) for the HTTP API, CLI, and SDK reference.

## Prices, identity, and time

Manual quotes are explicitly labelled as paper scenarios. Each quote declares `instrument_id`, `symbol`, the account's base currency, a positive `price`, `event_time`, `available_at`, `source_reference`, `price_basis: "raw"`, and `manual: true`. These fields document the user's scenario assumptions rather than independently observed market prices or original historical publication vintages.

Saved market snapshots preserve raw, normalized-record, provenance, and request hashes alongside explicit source bindings. Both `event_time` and `available_at` must fall on or before the valuation cutoff, and every required quote must satisfy the account's maximum age limit (seven days by default). Requests containing unknown currencies, adjusted series, future or unavailable prices, ambiguous observations, or conflicting instrument identities are rejected, leaving the prior ledger untouched. Carrying existing marks via **Last account quotes** preserves their original observation timestamps and never relabels them as fresh market data.

Because corporate actions are booked as explicit ledger events, share valuations require raw (unadjusted) prices; mixing split- or dividend-adjusted histories with explicit corporate actions would double-count payouts or share changes. Raw-price and currency declarations remain source assertions that depend on appropriate data rights and upstream validation.

## Accounting and rebalance policy

The native C++20 accounting core tracks cash, shares, average acquisition cost, realized and unrealized P&L, income, fees, and total equity. Average acquisition cost excludes separately expensed execution fees: slippage adjusts the simulated fill price, while proportional commissions and fixed per-order fees reduce cash directly. Across every state transition, portfolio P&L reconciles exactly as:

```text
net P&L = realized + unrealized + income - fees
```

External cash deposits and withdrawals issue or redeem portfolio units at the pre-flow unit NAV so cash flows never fabricate investment returns. The unitized NAV path drives retained time-weighted returns and drawdowns. Tax-lot accounting, tax treatment, settlement financing, and unreported corporate actions are outside scope.

Rebalancing solves simultaneously for post-cost equity under the declared target weights and execution costs, ordering sells before buys. Fractional shares are enabled by default; switching to an explicit lot-rounding policy rounds target holdings down and reports residual cash and tracking error. The simulator models deterministic cash/share arithmetic only—it makes no claims regarding executable liquidity, partial fills, exchange order queues, stock borrow, or live brokerage routing.

## Terminal and SDK

The following JSON illustrates a hypothetical paper account setup. Save it as `paper-create.json`, adjusting `as_of` to your chosen opening time. Each `request_id` identifies one logical mutation: reuse it when retrying the same operation and supply a fresh value for any distinct operation.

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

Substitute the returned account identifier for `ACCOUNT_ID`. Every subsequent mutation must include the exact current `expected_revision`. Save the following trade payload as `paper-trade.json`:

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

Buying 10 shares at 100 with a fixed fee of 1 leaves cash at 98,999, equity at 99,999, and net P&L at -1 prior to any subsequent price move. These figures illustrate the accounting contract rather than observed market data or an investment recommendation.

Additional paper actions follow the same schema discipline: `fund` takes a signed `amount`; `corporate_action` takes an `event_type` (`split`, `dividend`, `fee`, or `interest`) with an explicit `ratio` or cash `amount`; `rebalance_preview` takes `target_weights`, quote inputs, and cost parameters; and `rebalance_commit` accepts the returned `preview_id` against the unchanged account revision without permitting overrides to frozen weights, quotes, or fees.

Both `quantlab.sdk.LocalClient` and `APIClient` expose `paper(action, **controls)`, `paper_accounts()`, `paper_account(id)`, `paper_replay(**controls)`, and `monitoring(action=None, **controls)`. HTTP clients communicate with the same authenticated `/api/paper/accounts`, `/api/paper`, `/api/paper/replay`, and `/api/monitoring` endpoints used by the desktop interface.

## Local monitoring

Open **Tools → Monitoring** to configure local account rules covering drawdown limits, position concentration, maximum quote age, evaluation interval, and optional auto-mark. New paper accounts receive a default monitoring rule automatically through the application service. Scheduled checks execute while the local server or background worker process is running, and the Monitoring view displays the last worker tick while polling alert summaries.

Auto-mark consumes newer eligible **stored snapshots only**. It issues no outbound provider requests and submits no trades or rebalances; data acquisition remains governed by provider keys, source rights, and explicit ingestion workflows. Manual quotes, stale or missing prices, and failed evaluations remain surfaced as explicit alerts.

Model and data-health rules pair a frozen reference snapshot, a current source identity, a numeric field, and a registered model method. Distribution drift is checked through configured PSI and KS diagnostics with minimum sample-size guards, and current observations must post-date the reference period so a snapshot cannot silently evaluate against itself. Treat these metrics as heuristic input-health indicators rather than proof of predictive failure, guaranteed stability, or model sign-off.

Rules, evaluations, and alerts persist locally. Acknowledging an alert records operator review without clearing the underlying breach; only a subsequent healthy evaluation resolves an active condition. Evaluation receipts can be replayed from **Tools → Monitoring** or the CLI:

```powershell
python -m quantlab monitoring
python -m quantlab monitoring --params '{"action":"evaluate"}'
python -m quantlab monitoring --params '{"action":"replay","evaluation_id":"EVALUATION_ID"}'
```

> **Note on Listeners:** **Tools → Monitoring** evaluates persisted paper-account and input-drift rules inside the local application service. For continuous graph-based research alerts (**Metric Notification** threshold/range rules and **Signal Notification** `Bullish`/`Bearish`/`Hold` alerts) delivered as native C++20 WinRT Windows Toast notifications (`QuantLab2.Desktop`) by `quantlab-listener.exe`, use the dedicated **Listeners** studio in the navigation rail.

## Persistence and limits

SQLite transactions enforce optimistic concurrency via `expected_revision`, account-scoped idempotency via `request_id`, and atomic ledger appends. Immutable event chains, receipt digests, source identity bindings, and archived native engine binaries and contracts enable tamper detection and bit-reproducible replay. Replaying a historical receipt always evaluates against its frozen input state rather than the current book or newer quotes.

While the `paper-account` detail endpoint returns a bounded window of recent history and events, full ledger verification, replay, and paginated history cover the entire retained chain subject to local runtime capacity limits on accounts, instruments, and events. QuantLab2 is a single-user local Windows desktop and terminal workstation—not a multi-tenant brokerage, regulatory reporting engine, or live order router. Multi-currency accounts, implicit FX conversion, leverage, short selling, derivative margin or collateral, and broker tax-lot reconciliation remain outside this single-currency cash/share accounting scope.

No paid data subscription or temporary trial is required to run paper portfolios. Free-provider coverage boundaries, reduced historical security-master coverage, and deferred iOS delivery remain unchanged.

Related guides: [Validation](VALIDATION.md), [source coverage](PUBLISHED_CURVES.md), and [remaining platform scope](MODEL_COVERAGE.md).
