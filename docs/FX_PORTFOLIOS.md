# Currency consolidation and FX attribution

QuantLab2 0.9 consolidates existing single-currency paper accounts into one
reporting currency and measures their cash/share FX exposure. CAD is the
reporting default; USD, EUR, GBP, JPY, CHF, AUD and NZD are also supported. The
native contracts are `currency_consolidation` and `fx_attribution`.

Each underlying account keeps its own currency and ledger. Consolidation reads
frozen receipts; it does not convert account cash, place trades or create an FX
hedge. This extension does not supply cross-currency swaps, FX forwards/basis,
derivative margin, collateral, XVA or broker routing.

## Dashboard

1. Open **Currencies**. Check the paper accounts to include and choose the
   reporting currency. Account equity and cash are displayed in their local
   currency before consolidation.
2. Use **Refresh free FX data** to save seven Bank of Canada daily series. The
   provider needs no API key. If its connection has not been configured, use
   **Setup** to confirm permitted research, storage and display. Partial failures
   remain listed by currency; they are not reported as complete coverage.
3. Choose the latest eligible saved snapshots or select exact saved FX snapshots.
   Leave the FX date blank for the latest common eligible date, or supply an
   exact date. Review the knowledge cutoff and age limits. Refreshing FX data
   advances the visible cutoff to include that completed refresh; **Use current
   cutoff** also advances it explicitly.
4. Expand **Hypothetical FX scenarios** to edit proportional shocks. For example,
   -10 means a 10% fall in reporting-currency units per foreign unit. Repeat a
   scenario ID on different rows to combine shocks. The reporting currency
   cannot be shocked. The editor starts empty; **Add shock** supplies an editable
   hypothetical -10% row. Requested shock currencies need their own eligible FX
   inputs even when their portfolio exposure is zero. These are user-defined
   stresses, not forecasts or advice.
5. **Consolidate accounts** retains a result showing reporting-currency equity,
   cash, positions, account/currency exposures and scenario P&L. Its FX date,
   cutoff and observation age remain visible. Source bindings and the full
   receipt are collapsed. **Verify archived replay** checks the frozen inputs.

Latest account selection freezes the selected current receipts for that run.
**Use frozen account receipts** accepts explicit receipt IDs instead of the
account checkboxes. Opening a recent currency run displays its saved result;
it does not value today's accounts using yesterday's receipt label.

## Rates and time

The free source is the Bank of Canada's indicative daily exchange-rate feed:
`FXUSDCAD`, `FXEURCAD`, `FXGBPCAD`, `FXJPYCAD`, `FXCHFCAD`, `FXAUDCAD` and
`FXNZDCAD`. Each rate is CAD per unit of the named foreign currency; CAD itself
has a pivot value of one. A cross rate in reporting-currency units per unit of
currency C is `CAD_per_C / CAD_per_reporting_currency`.

The selector requires a common observation date across the needed currencies.
It does not fill missing currencies, mix observation dates or substitute another
pair. Rates must be positive, unambiguous and eligible under the requested time
and age controls. Missing, conflicting, stale or unavailable inputs reject the
run. A CAD-only consolidation with no foreign-currency stress needs no foreign quote.

Raw responses, normalized rows, series identity and actual snapshot receipt times
are retained. These daily reference rates are not executable bid/ask prices.
Actual receipt establishes when this workspace knew the saved data; it does not
establish the original publication vintage of a historical observation. A current
download cannot silently become historically available data.

The dashboard's observation age uses the displayed knowledge cutoff and daily
observation date at UTC midnight. Exact selection and age controls are retained
in the receipt. The default maximum FX and account ages are seven days. Account
age checks cover each frozen valuation and every held source mark against that
same cutoff, including both attribution endpoints. Paper receipt creation and
source receipt times must also be visible by the cutoff. Callers can choose
explicit age limits for their research scope.

## Exposure and scenarios

C++ converts cash and positions from each account's currency into the reporting
currency and reconciles the account, currency and position totals. Holdings do
not change. Currency weight is reporting equity divided by total equity; a zero
portfolio equity leaves weights undefined rather than manufacturing a percentage.

`fx_delta_base` is value sensitivity to a proportional FX move: foreign-currency
reporting equity, with zero sensitivity assigned to reporting-currency holdings.
It is not a fitted hedge ratio or an estimate of execution cost. Scenarios shock
these cross rates while holding local prices, cash and shares fixed. A scenario
return is undefined when starting equity is zero.

For a hypothetical CAD account holding 1,000 cash and a USD account holding 100
cash, a declared USD/CAD rate of 1.40 gives CAD equity of 1,140. A USD -10% stress
changes equity by -14 CAD. Those figures illustrate the contract; they are not
an observed portfolio, observed rate or investment recommendation.

## Fixed-holding attribution

Expand **Fixed-holding FX attribution**. For each account choose starting and
ending frozen paper receipts, then start/end FX dates and saved snapshots. The
same recent multi-date FX snapshots may support both endpoints. Paired receipt
IDs can also be entered directly when they are outside the recent selector.

The host verifies account identity, chronology, unchanged cash/quantities and
the intervening ledger. Only valuation marks are allowed between endpoints.
Trades, deposits/withdrawals, dividends, splits, fees and interest reject this
fixed-holding workflow, including offsetting events that leave the ending
quantity unchanged. This is not general transaction-aware performance attribution.

For quantity q, local price P and reporting cross rate F, the exact decomposition
is `total P&L = q*(P1-P0)*F0 + q*P0*(F1-F0) + q*(P1-P0)*(F1-F0)`.
The three terms are local-price, FX and interaction P&L. Unchanged local cash has
an FX contribution and no local-price contribution. Per-holding components
reconcile to the portfolio change without assigning interaction to another term.

## Terminal and SDK

Configure the no-key Bank of Canada connection once, then fetch the daily FX
series and inspect available inputs:

```powershell
python -m quantlab connect bank_of_canada
python -m quantlab fx-refresh --limit 60
python -m quantlab fx
```

Save the following as `fx-consolidation.json`, replacing both account IDs. The
omitted cutoff is frozen to the run time. `latest_saved` reads the local store;
only the explicit refresh action performs provider requests.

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

```powershell
python -m quantlab fx --file fx-consolidation.json
python -m quantlab fx-replay EXPERIMENT_ID
```

An attribution request instead supplies paired receipts and optional exact FX
dates. Replace the receipt IDs and dates with endpoints that meet the fixed
holding and source eligibility rules:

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

Explicit snapshot mode uses `dataset_ids` for consolidation or
`start_dataset_ids` and `end_dataset_ids` for attribution, instead of
`latest_saved`. `receipt_ids` can replace consolidation `account_ids`.

```python
from quantlab.sdk import LocalClient

client = LocalClient()  # Or LocalClient(home="path/to/workspace")
status = client.fx()
receipt = client.fx("run", method="currency_consolidation",
                    reporting_currency="CAD", account_ids=["ACCOUNT_ID"],
                    latest_saved=True)
verification = client.fx("replay", id=receipt["id"])
```

`APIClient.fx` uses the same controls through authenticated `GET/POST /api/fx`.
Generic research runs and pipeline steps can bind `fx_selection`; direct native
parameter calls remain explicit calculations rather than source-bound accounts.

## Persistence and scope

A source-bound run retains the exact paper receipt manifests, selected FX rows,
source hashes, knowledge cutoff, native parameters, model contract and executable
identity. Replay verifies the paper lineage and source dependencies as well as
the archived calculation. Later account changes or newer downloads do not replace
those frozen inputs.

This closes spot-FX consolidation, proportional currency stresses and the defined
fixed-holding attribution workflow for existing cash/share paper accounts.
Multi-currency trading/settlement ledgers, transaction-aware FX attribution,
hedge execution, derivative FX/basis instruments, XVA and institutional multi-user
operations remain separate scope. Historical security coverage remains the
accepted reduced capability; iOS delivery remains deferred. No paid data or
provider trial is required.

[Paper accounts](PAPER_PORTFOLIOS.md), [current validation](VALIDATION.md),
[remaining scope](OPEN_GAPS.md).
