# Ledger FX P&L Attribution

The `fx_ledger_attribution` method (executed in the native C++20 engine, `quantlab-core.exe`) computes an additive reporting-currency wealth bridge across committed paper-account revisions, covering trades, external cash flows, fees, dividends, interest, splits, and valuation marks. The narrower fixed-holding calculation remains available as `fx_attribution`; select the desired mode explicitly in the **Currencies** workspace.

Every paper account keeps its own base currency and ledger, with CAD as the default reporting currency and full support for USD, EUR, GBP, JPY, CHF, AUD, and NZD. Ledger FX attribution reads frozen receipts only—it performs no cash conversion, FX hedging, trade execution, funding transfer, or broker routing, and it does not compute reporting-currency time-weighted returns (TWR).

## Dashboard Workflow

1. Open **Currencies**, expand **FX P&L bridge and attribution**, and choose **Ledger P&L bridge**. For each included account, select a starting and ending committed receipt from retained valuation history (or enter receipt IDs directly). Uncommitted previews and unchanged no-op requests are not valid checkpoints.
2. Select the reporting currency and report knowledge cutoff in the top controls. That cutoff governs when both FX snapshots and paper receipts were known to the workspace—this is retrospective current-vintage reporting rather than a claim that later-downloaded FX series were available when each historical event occurred.
3. Choose either the latest eligible saved FX pool or a single explicit snapshot pool shared across all checkpoints. Unlike fixed-holding mode, ledger mode exposes no manual endpoint FX dates: the host walks every committed revision and automatically binds the eligible observed FX date for each checkpoint.
4. Review the age and lag limits. The shared dashboard maximum FX and account age controls apply to the whole report interval (historical ranges often need wider limits), while **Maximum checkpoint FX lag** is controlled separately and defaults to seven calendar days.
5. Click **Calculate attribution** to inspect the reporting-currency wealth bridge, signed local P&L categories, per-account totals, and committed checkpoints. Each checkpoint row displays its valuation timestamp, observed FX date, lag, and later-availability flag, while granular event components and full source receipts stay collapsed until expanded.
6. Click **Verify archived replay** to re-verify frozen FX snapshots, paper ledger lineage, and the archived C++20 calculation without substituting newer quotes or later book states.

To run the endpoint-only fixed-holding workflow instead, choose **Fixed-holding attribution**. That contract continues to reject any intervening trades, funding flows, income, fees, or splits rather than adopting ledger-event semantics.

## Wealth Bridge and Discrete Ordering

In reporting currency, the wealth bridge satisfies the exact accounting identity:

```text
end equity = start equity + converted external flows + local P&L + FX P&L + interaction P&L
```

Total P&L equals `local P&L + FX P&L + interaction P&L`, while gross wealth change is `end equity - start equity`. External deposits and withdrawals translate at their owning checkpoint's FX rate and are excluded from P&L.

For each ordered native event, let `E0` and `E1` denote local-currency equity before and after the event, `C` the signed external flow, and `F0` and `F1` the preceding and updated reporting cross rates. Defining local economic change excluding funding as `L = E1 - E0 - C`, the exact discrete decomposition is:

```text
E1*F1 - E0*F0 = L*F0 + E0*(F1 - F0) + L*(F1 - F0) + C*F1
```

The four terms correspond to local P&L, FX P&L, interaction P&L, and converted external funding. A checkpoint's new FX rate takes effect at the first retained event of that stage—or at the valuation boundary if the stage introduces no ledger event—and persists through any remaining events in that stage. This is an explicit discrete ordering convention rather than an inferred intraday FX trajectory or a claim to a uniquely canonical economic decomposition.

During replay, the native engine inserts synthetic valuation boundary marks so that each committed receipt's final marks are captured even when they were not recorded as standalone ledger events. Original paper receipts remain untouched, and the shadow replay must reproduce each committed endpoint's exact native cash, holdings, and equity.

## Signed Local P&L Categories

Local P&L (translated at the preceding cross rate `F0`) partitions cleanly into seven signed reporting-currency components while FX and interaction remain separate:

| Component | Meaning |
|---|---|
| `price_pnl` | Mark and valuation price changes |
| `execution_pnl` | Fill-versus-mark wealth impact (excluding fill fees, including declared slippage) |
| `fee_pnl` | Signed fill commissions and explicit account fees |
| `dividend_pnl` | Declared total cash dividends |
| `interest_pnl` | Declared cash interest, including negative interest where allowed by the paper ledger |
| `split_roundoff_pnl` | Bounded floating-point roundoff from mechanical splits (not economic profit) |
| `flow_roundoff_pnl` | Bounded floating-point cancellation residue from external flows (not funding return or price profit) |

Splits preserve aggregate local equity within native paper tolerances and external funding generates zero local economic P&L; isolating `split_roundoff_pnl` and `flow_roundoff_pnl` keeps floating-point residues transparent rather than absorbing them into economic categories. Per-event-type breakdowns and synthetic boundary marks are included in the expandable details.

## FX Observations and Clocks

Cross rates are built via a CAD pivot from seven free Bank of Canada indicative daily average series—`FXUSDCAD`, `FXEURCAD`, `FXGBPCAD`, `FXJPYCAD`, `FXCHFCAD`, `FXAUDCAD`, and `FXNZDCAD`. No API key or paid feed is required, though the `bank_of_canada` connection must have permitted research, storage, and display usage configured before running an explicit FX refresh.

At each checkpoint, the selector binds the latest **common observed date on or before that checkpoint's UTC valuation day** across all required account and reporting currencies. Weekends and holidays may roll back to an earlier retained observation only within `max_fx_lag_days`; the actual observed date is recorded explicitly, and missing daily rates are never invented, interpolated, or backfilled from later dates.

Three distinct time controls govern eligibility:

- `max_fx_lag_days` bounds `checkpoint UTC date - observed FX date` (default `7` days).
- `max_age_days` bounds each selected FX observation's age relative to the common report cutoff (the host default for ledger attribution is `3,660` days; the dashboard passes its shared age field explicitly).
- `max_account_age_days` defaults to `7` days and checks **every** checkpoint valuation and held mark—including intermediate committed revisions—against the report cutoff. Multi-month or multi-year historical intervals therefore require widening report-age limits alongside choosing an appropriate checkpoint FX lag.

Both source snapshots and paper receipts must exist on or before the report cutoff. When an FX snapshot fetched after a historical checkpoint is used in a retrospective report, the checkpoint is explicitly flagged as later-available rather than reconstructing original publication vintages. Bank of Canada daily averages are indicative reference rates, not executable bid/ask quotes or evidence of realizable FX liquidity.

For conceptual context, the [CFA Institute August 2025 currency-conversion discussion](https://www.gipsstandards.org/wp-content/uploads/2025/08/august2025.pdf) describes translating valuations and external cash flows at their respective dates as one recognized practice without mandating a single convention. QuantLab2's daily-observation wealth bridge makes no claim of GIPS compliance and does not compute composite performance returns.

## Terminal, SDK, and API Usage

Inspect retained FX inputs and refresh the free BoC series explicitly when desired:

```powershell
python -m quantlab fx
python -m quantlab fx-refresh --limit 60
```

Save the following request as `ledger-fx-report.json` with your paired committed receipt IDs (the 366-day report lookback and 7-day FX lag below are illustrative research controls—adjust them to match your actual history):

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

Execute and verify archived replay from the CLI:

```powershell
python -m quantlab fx --file ledger-fx-report.json
python -m quantlab fx-replay EXPERIMENT_ID
```

Omitting `as_of` freezes the report knowledge cutoff at execution time. To pin exact snapshots across every checkpoint, replace `latest_saved` with a single shared `dataset_ids` list (`start_dataset_ids`, `end_dataset_ids`, and endpoint FX dates apply only to `fx_attribution`).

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

`APIClient.fx` exposes the same payload over authenticated `GET/POST /api/fx`, and generic research runs or pipeline steps can bind snapshots via `fx_selection` (prepared native parameters cannot be overridden on a source-bound ledger report).

## Retained Lineage and Scope Limits

Before running C++20 attribution, the host verifies the complete committed revision chain, exact native event prefixes, hash-chained valuation history, paper receipt identities, and raw FX source records. Missing, reversed, duplicated, altered, or out-of-cutoff checkpoints fail closed. Every report permanently binds its selected FX dates, raw rows, cross-rate maps, later-availability flags, workflow dependencies, native contract, and engine metadata.

Hard native limits are 20 accounts, 500 total committed stages after the selected starting checkpoints, and 20,000 total shadow events (combining inserted valuation boundary marks and retained event prefixes needed for shadow replay). Each paper account remains single-currency, and identical start/end checkpoints yield zero interval P&L without inventing trades or flows.

This completes the defined transaction-aware FX **money P&L bridge** for QuantLab2's cash/share paper ledgers. Reporting-currency TWR, benchmark or regulatory attribution, intraday FX execution, FX swaps and cross-currency basis, collateral, XVA, multi-currency trade settlement, and broker routing remain out of scope. In the adjacent rates domain, full free AUD/NZD OIS coverage and current exact SARON fixing history remain documented limitations (while CAD uses the connected personal-use Atlantis model curve and historical SARON omissions are supplied separately via `six_saron_corrections`; see [RATES_DATA_REPAIR.md](RATES_DATA_REPAIR.md)), and the accepted historical-security limits and deferred iOS delivery remain unchanged.

See [ledger validation and actual-source evidence](FX_LEDGER_VALIDATION.md), [FX portfolio consolidation](FX_PORTFOLIOS.md), [paper accounts](PAPER_PORTFOLIOS.md), [current validation](VALIDATION.md), and [remaining scope](OPEN_GAPS.md).
