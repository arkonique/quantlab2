# Currency Consolidation and FX Attribution

QuantLab2 consolidates single-currency paper accounts into a chosen reporting currency and quantifies their spot FX exposure and fixed-holding P&L attribution via two native C++20 contracts in `quantlab-core.exe`: `currency_consolidation` and `fx_attribution`. CAD is the default reporting currency, with full support for USD, EUR, GBP, JPY, CHF, AUD, and NZD. (For transaction-aware FX money P&L attribution across trades, cash flows, fees, dividends, interest, and splits, see `fx_ledger_attribution` in [FX_LEDGER_ATTRIBUTION.md](FX_LEDGER_ATTRIBUTION.md).)

Each underlying paper account keeps its own local currency and immutable ledger. Consolidation reads frozen receipts only—it performs no cash conversion, order placement, or FX hedging, and does not cover cross-currency swaps, FX forwards or basis, derivative margin, collateral, XVA, or broker routing.

## Dashboard Workflow

1. Open **Currencies**, select the paper accounts to include, and pick the reporting currency. Each account's equity and cash remain visible in local currency prior to consolidation.
2. Click **Refresh free FX data** to fetch the seven no-key Bank of Canada daily series. If the `bank_of_canada` connection is not yet active, confirm permitted research, storage, and display usage in **Setup** first. Any per-currency fetch failure is reported explicitly rather than masked as complete coverage.
3. Choose either the latest eligible saved FX snapshots or explicit snapshot IDs, leaving the FX date blank to pick the latest common eligible date or specifying an exact date. Review the knowledge cutoff and maximum age limits; refreshing FX data advances the visible cutoff to include the completed download, and **Use current cutoff** advances it manually.
4. Expand **Hypothetical FX scenarios** to define proportional cross-rate stresses—for instance, `-10` represents a 10% drop in reporting-currency units per unit of foreign currency. Assign the same scenario ID across multiple rows to combine shocks, noting that the reporting currency itself cannot be shocked. The table starts empty (**Add shock** inserts an editable `-10%` template row), and every shocked currency requires an eligible FX rate even when current portfolio exposure to that currency is zero. Scenarios are user-defined stress tests rather than forecasts or recommendations.
5. Click **Consolidate accounts** to save a report detailing reporting-currency equity, cash, positions, account and currency exposures, and scenario P&L alongside its FX date, knowledge cutoff, and observation age. Source bindings and full receipts stay collapsed until expanded, and **Verify archived replay** checks the frozen lineage and native output.

Selecting live accounts freezes their current committed receipts for that consolidation run, or you can toggle **Use frozen account receipts** to supply explicit receipt IDs directly. Opening a historical currency run always renders its archived result rather than revaluing today's book under an old label.

## FX Rates, Crosses, and Time Controls

Free daily rates come from the Bank of Canada's indicative CAD-pivot feed: `FXUSDCAD`, `FXEURCAD`, `FXGBPCAD`, `FXJPYCAD`, `FXCHFCAD`, `FXAUDCAD`, and `FXNZDCAD`. Each quotes CAD per unit of foreign currency, with CAD anchored at `1`. Cross rates in reporting-currency units per unit of currency `C` compute deterministically as:

```text
cross_rate(C -> reporting) = CAD_per_C / CAD_per_reporting_currency
```

The selector enforces a single **common observation date** across all required currencies—never backfilling missing currencies, mixing dates across series, or substituting proxy pairs. Rates must be strictly positive, unambiguous, and within the requested cutoff and age controls; missing, conflicting, stale, or unavailable inputs reject the run. A pure CAD consolidation with no foreign-currency stresses requires no foreign FX quote.

Raw provider responses, normalized rows, series IDs, and actual download receipt timestamps are stored immutably. Bank of Canada daily averages are indicative reference rates rather than executable bid/ask prices, and actual receipt establishes only when the local workspace received the file—never the original historical publication vintage.

Observation age is measured between the displayed knowledge cutoff and the daily observation date at UTC midnight, with default maximum FX and account ages both set to seven days (callers can widen these explicitly for historical studies). Account age checks verify every frozen valuation and every held source mark against that same cutoff—including both endpoints in attribution runs—and require both paper receipts and FX snapshots to exist by the cutoff.

## Exposure and Proportional FX Scenarios

The C++20 engine translates cash and positions from each account's local currency into reporting currency and reconciles totals by account, currency, and position without modifying holdings. Currency weight is reporting equity divided by total portfolio equity; when total equity is zero, weights remain undefined rather than manufacturing percentages.

`fx_delta_base` measures first-order sensitivity to a proportional FX move—equal to reporting-currency equity held in each foreign currency, with zero assigned to reporting-currency holdings—rather than a fitted hedge ratio or execution cost estimate. Scenario stresses shock cross rates proportionally while holding local prices, cash, and share quantities constant, leaving scenario return undefined when starting equity is zero.

As a contract illustration (not an observed portfolio, rate, or investment advice): a hypothetical CAD account holding `1,000` CAD cash paired with a USD account holding `100` USD cash at a declared USD/CAD rate of `1.40` yields `1,140` CAD reporting equity, and a `-10%` USD stress changes reporting equity by `-14` CAD.

## Fixed-Holding FX Attribution (`fx_attribution`)

Expand **Fixed-holding FX attribution**, select starting and ending frozen paper receipts for each account, and bind start/end FX dates and saved snapshots (a single multi-date snapshot pool can cover both endpoints, and receipt IDs outside the recent picker can be entered directly).

Before executing C++20 attribution, the host checks account identity, chronological order, unchanged cash and share quantities, and the intervening ledger. Only valuation mark updates are allowed between endpoints—any intervening trade, deposit, withdrawal, dividend, split, fee, or interest rejects the fixed-holding contract, even if offsetting events leave ending quantities identical. When intervening ledger events exist, use `fx_ledger_attribution` ([FX_LEDGER_ATTRIBUTION.md](FX_LEDGER_ATTRIBUTION.md)).

For quantity `q`, local prices `P0 -> P1`, and reporting cross rates `F0 -> F1`, the exact identity is:

```text
total P&L = q*(P1 - P0)*F0 + q*P0*(F1 - F0) + q*(P1 - P0)*(F1 - F0)
```

These three terms separate local-price P&L, FX P&L, and interaction P&L cleanly without absorbing interaction into another component; unchanged local cash contributes purely through FX P&L. Per-holding components reconcile exactly to the portfolio total.

## Terminal, SDK, and API Usage

Configure the no-key Bank of Canada connection once, refresh the daily series, and inspect saved state:

```powershell
python -m quantlab connect bank_of_canada
python -m quantlab fx-refresh --limit 60
python -m quantlab fx
```

Save the following payload as `fx-consolidation.json` with your account IDs (omitting `as_of` freezes the cutoff at run time; `latest_saved` reads local snapshots only without triggering network requests):

```json
{
  "action": "run",
  "method": "currency_consolidation",
  "reporting_currency": "CAD",
  "account_ids": ["CAD_ACCOUNT_ID", "USD_ACCOUNT_ID"],
  "latest_saved": true,
  "max_age_days": 7,
  "max_account_age_days": 7,
  "scenarios": [{"id": "hypothetical-usd-minus-10", "shocks": {"USD": -0.1}}]
}
```

Run and verify replay:

```powershell
python -m quantlab fx --file fx-consolidation.json
python -m quantlab fx-replay EXPERIMENT_ID
```

A fixed-holding attribution payload supplies paired committed receipts and optional exact FX dates satisfying the unchanged-holdings and eligibility rules:

```json
{
  "action": "run",
  "method": "fx_attribution",
  "reporting_currency": "CAD",
  "start_receipt_ids": ["STARTING_PAPER_RECEIPT_ID"],
  "end_receipt_ids": ["ENDING_PAPER_RECEIPT_ID"],
  "latest_saved": true,
  "start_fx_date": "2026-12-03",
  "end_fx_date": "2026-12-04",
  "max_age_days": 7,
  "max_account_age_days": 7
}
```

For pinned snapshots, replace `latest_saved` with `dataset_ids` (consolidation) or `start_dataset_ids` and `end_dataset_ids` (attribution); consolidation also accepts `receipt_ids` in place of `account_ids`.

```python
from quantlab.sdk import LocalClient

client = LocalClient()  # Or LocalClient(home="path/to/workspace")
status = client.fx()
receipt = client.fx("run", method="currency_consolidation",
                    reporting_currency="CAD", account_ids=["ACCOUNT_ID"],
                    latest_saved=True)
verification = client.fx("replay", id=receipt["id"])
```

`APIClient.fx` mirrors these controls via authenticated `GET/POST /api/fx`. Generic research runs and pipeline steps can bind FX inputs through `fx_selection`, whereas direct native parameter calls run standalone calculations without binding paper accounts.

## Persistence and Scope

Every source-bound run archives exact paper receipt manifests, selected FX rows, cryptographic source hashes, knowledge cutoff, native parameters, method contract, and engine metadata. Replay validates both paper lineage and source dependencies alongside the C++20 output, guaranteeing that later account mutations or newer FX downloads never alter a historical report.

Together with [ledger FX attribution](FX_LEDGER_ATTRIBUTION.md) (`fx_ledger_attribution`), this covers spot-FX consolidation, proportional currency stresses, fixed-holding attribution, and transaction-aware money P&L attribution across cash/share paper accounts without requiring paid data or trials. Reporting-currency TWR, multi-currency trade settlement ledgers, hedge execution, derivative FX and basis instruments, XVA, and institutional multi-user operations remain outside scope, alongside the accepted historical-security limits and deferred iOS delivery.

See [FX portfolio validation](FX_VALIDATION.md), [ledger FX attribution](FX_LEDGER_ATTRIBUTION.md), [paper accounts](PAPER_PORTFOLIOS.md), [current validation](VALIDATION.md), and [remaining scope](OPEN_GAPS.md).
