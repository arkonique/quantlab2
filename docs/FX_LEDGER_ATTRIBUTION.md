# Ledger FX P&L attribution

QuantLab2 0.11 adds `fx_ledger_attribution`, an additive reporting-currency wealth
bridge across committed paper-account revisions. It supports trades, external
flows, fees, dividends, interest, splits and valuation marks. Existing
`fx_attribution` remains the narrower fixed-holding calculation; select the method
explicitly in **Currencies**.

Each paper account keeps its own currency and ledger. CAD is the reporting
default; USD, EUR, GBP, JPY, CHF, AUD and NZD are also supported. This workflow
reads frozen records. It creates no cash conversion, FX hedge, order, funding
instruction or broker operation, and calculates no reporting-currency
time-weighted return.

## Dashboard

1. Open **Currencies**, expand **FX P&L bridge and attribution**, and choose
   **Ledger P&L bridge**. Select one starting and ending committed receipt for
   each account. The selector uses retained committed valuation history;
   receipt IDs may also be entered directly. Previews and unchanged/no-op
   requests are not valid checkpoints.
2. Choose the reporting currency and report knowledge cutoff in the controls
   above. The cutoff governs when the report's source and paper receipts were
   available. This is retrospective current-vintage reporting, not an assertion
   that later-downloaded FX was known at every original event.
3. Use the latest eligible saved FX pool or select one shared snapshot pool for
   all checkpoints. There are no separate endpoint FX dates in ledger mode:
   the host walks every committed revision and chooses the observed date for
   each checkpoint automatically.
4. Review maximum FX/account age and checkpoint FX lag. The shared dashboard
   age controls remain explicit; historical intervals may require wider limits.
   **Maximum checkpoint FX lag** is separate and defaults to seven calendar days.
5. **Calculate attribution** shows the wealth bridge, signed local categories,
   account totals and committed checkpoints. Checkpoint rows retain the original
   valuation timestamp, actual observed FX date, lag and later-availability flag.
   Event components and complete source/receipt details remain collapsed.
6. **Verify archived replay** checks the frozen source and ledger lineage and
   archived numerical calculation. It does not substitute today's quotes or book.

Choose **Fixed-holding attribution** to retain the 0.9 endpoint-date workflow.
That method still rejects intervening trades, funding, income, fees and splits;
it has not silently acquired ledger-event semantics.

## Wealth bridge and ordering

The reporting-currency identity is:

`end equity = start equity + converted external flows + local P&L + FX P&L + interaction P&L`

`total P&L = local P&L + FX P&L + interaction P&L`; gross value change is simply
ending equity minus starting equity. Deposits and withdrawals are converted at
the owning checkpoint's rate and excluded from P&L.

For each ordered native event, let E0/E1 be the local-currency equity before/after,
C the signed external flow, and F0/F1 the preceding/new reporting cross rate.
Local change excluding funding is L = E1 - E0 - C. The exact bridge is:

`E1*F1 - E0*F0 = L*F0 + E0*(F1-F0) + L*(F1-F0) + C*F1`

These terms are local P&L, FX P&L, interaction and converted funding. The new
checkpoint FX rate applies at its stage's first retained event, or at the
valuation boundary if the stage adds no event. Subsequent events in that stage
keep that rate. This is a defined discrete ordering; it does not infer an
intraday FX path or claim a unique economic attribution.

Native shadow replay inserts valuation boundary marks so that a receipt's final
marks are represented even when they were not separate original ledger events.
The original paper receipts remain unchanged. Shadow endpoints must reproduce
the original account's native cash, holdings and equity.

## Signed local categories

The following reporting-currency components partition **local P&L** at the
preceding cross rate. FX and interaction remain separate:

| Component | Meaning |
|---|---|
| `price_pnl` | Mark and valuation changes |
| `execution_pnl` | Fill-versus-mark wealth effects with fill fees separated; includes declared slippage effects |
| `fee_pnl` | Signed fill commissions and explicit account fees |
| `dividend_pnl` | Declared total cash dividends |
| `interest_pnl` | Declared cash interest, including negative interest when permitted by the paper ledger |
| `split_roundoff_pnl` | Bounded floating roundoff from mechanical splits, not economic profit |
| `flow_roundoff_pnl` | Bounded floating cancellation residue from external flows, not a funding return or price profit |

A split preserves aggregate local equity within the native paper tolerance.
Funding creates no local economic P&L. Roundoff categories make those numerical
residues explicit instead of assigning them economic meaning. Components by
original event type and synthetic boundary marks are available in the details.

## FX observations and clocks

The same seven free Bank of Canada indicative daily average series provide a
CAD pivot: `FXUSDCAD`, `FXEURCAD`, `FXGBPCAD`, `FXJPYCAD`, `FXCHFCAD`, `FXAUDCAD`
and `FXNZDCAD`. No new API key or paid data is required. The existing no-key
connection must still have permitted research, storage and display configured
before the explicit FX refresh action fetches data.

At each checkpoint the selector uses the latest **common observed date on or
before its UTC valuation day** across required account/reporting currencies.
A weekend/holiday may use a retained earlier observation only within the explicit
lag. The report records that actual date; it does not invent a missing daily rate,
interpolate a rate or select a later observation for an earlier checkpoint.

`max_fx_lag_days` bounds checkpoint UTC date minus observed FX date.
`max_age_days` bounds each selected FX observation's age at the common report
cutoff. The host ledger default for the latter is 3,660 days; the dashboard's
shared age fields are sent explicitly. `max_account_age_days` defaults to seven
and checks **every** checkpoint valuation and held mark against that report
cutoff, including intermediate committed revisions. Historical ranges can
therefore need wider report-age limits as well as an appropriate checkpoint lag.

Source snapshot/row availability and paper receipt creation must be visible by
the report cutoff. A source received after an original checkpoint may be used
for this retrospective report and is flagged. Original historical publication
vintages are not reconstructed. Indicative daily averages are not executable
bid/ask quotes or evidence of realizable FX conversion.

As context, the [CFA Institute August 2025 currency-conversion discussion](https://www.gipsstandards.org/wp-content/uploads/2025/08/august2025.pdf)
describes translating valuations and external cash flows at their respective
dates as one approach; it does not prescribe a unique conversion method.
QuantLab2's bounded daily-observation money bridge does not claim GIPS compliance
or calculate composite performance returns.

## Terminal and SDK

Inspect saved inputs and refresh the free series only when intended:

```powershell
python -m quantlab fx
python -m quantlab fx-refresh --limit 60
```

Save the following as `ledger-fx-report.json`, replacing the paired committed
receipt IDs. The example allows an explicitly chosen one-year report lookback
but retains a seven-day observation lag. Those limits are example research
controls; choose them for the actual retained interval and evidence.

```json
{
  "action": "run",
  "method": "fx_ledger_attribution",
  "reporting_currency": "CAD",
  "start_receipt_ids": ["STARTING_COMMITTED_RECEIPT_ID"],
  "end_receipt_ids": ["ENDING_COMMITTED_RECEIPT_ID"],
  "latest_saved": true,
  "max_age_days": 366,
  "max_account_age_days": 366,
  "max_fx_lag_days": 7
}
```

```powershell
python -m quantlab fx --file ledger-fx-report.json
python -m quantlab fx-replay EXPERIMENT_ID
```

Omitting `as_of` freezes the report cutoff at run time. Exact snapshot mode
replaces `latest_saved` with one `dataset_ids` array shared by every checkpoint.
`start_dataset_ids`, `end_dataset_ids` and selected endpoint FX dates belong to
the fixed-holding method and are not ledger controls.

```python
from quantlab.sdk import LocalClient

client = LocalClient()
report = client.fx("run", method="fx_ledger_attribution",
                   reporting_currency="CAD",
                   start_receipt_ids=["STARTING_COMMITTED_RECEIPT_ID"],
                   end_receipt_ids=["ENDING_COMMITTED_RECEIPT_ID"],
                   latest_saved=True, max_age_days=366,
                   max_account_age_days=366, max_fx_lag_days=7)
verification = client.fx("replay", id=report["id"])
```

`APIClient.fx` uses the same authenticated `GET/POST /api/fx` service. Generic
research runs and pipeline steps use `fx_selection`; prepared native parameters
cannot be overridden in a source-bound ledger report.

## Retained lineage and scope

The host verifies the complete committed revision path, exact native event
prefixes, hash-chained valuation history, paper receipt identities and original
source records. Missing, reversed, duplicated, changed or unavailable checkpoints
reject. Frozen FX dates, selected raw rows, rate maps, availability flags,
workflow dependencies, native contract and engine remain bound to the report.

Supported limits are 20 accounts, 500 total committed stages after the selected
starts and 20,000 total shadow events, including inserted valuation boundary
marks and the retained event prefixes needed for native replay. Every paper
account still has one currency. Empty start/end intervals produce zero interval
P&L rather than fabricating trades or flows.

This closes the defined transaction-aware FX **money P&L bridge** for existing
cash/share ledgers. It does not implement reporting-currency TWR, benchmark or
regulatory attribution, intraday FX execution, FX swaps/basis, collateral, XVA,
multi-currency trade settlement or broker routing. Free full CAD/AUD/NZD OIS
coverage and current SARON coverage remain open at their documented boundaries.
Accepted historical security limits and deferred iOS delivery remain unchanged.

[Ledger validation and actual-source evidence](FX_LEDGER_VALIDATION.md),
[FX reporting](FX_PORTFOLIOS.md), [paper accounts](PAPER_PORTFOLIOS.md),
[current validation](VALIDATION.md), [remaining scope](OPEN_GAPS.md).
