# Strategy export examples

These are synthetic examples of the implemented single-series, long/cash SMA baseline. They are examples of software behavior, not trading recommendations. A supported saved `backtest` receipt can also be exported, with its verified native engine, input and source identities in the manifest. Arbitrary hypothesis notes, pricing/calibration models, walk-forward selection and multi-asset strategies have no generic translation.

From the project root, generate a fresh artifact using the CLI:

```powershell
python -m quantlab export-strategy --file examples/exports/sma-rule.json --target ibkr --output my-sma-ibkr.py
```

The checked-in broker examples are standalone Python standard-library scripts. Test without QuantLab2, API keys or network access:

```powershell
python examples/exports/quantlab2-sma-ibkr.py --self-test
python examples/exports/quantlab2-sma-questrade.py --self-test
python examples/exports/quantlab2-sma-ibkr.py --csv examples/exports/synthetic-closes.csv
```

The rule compares the rolling fast SMA with the slow SMA after `slow` completed closes. Strictly greater means target weight 1; equality means cash, weight 0. A signal at close t changes exposure at close t+1. The existing exposure earns that intervening close-to-close return. Each transition deducts `(commission_bps + slippage_bps)/10000` times pre-transition equity times the absolute weight change. There is no automatic terminal liquidation. The scripts report target weights and simulated costs, never broker share quantities or submitted orders. `periods_per_year` and `confidence` are retained as metadata; full risk statistics are not exported.

CSV requires exactly `event_time,close`, with timezone-aware, strictly ascending unique timestamps and positive closes. Each time is the user's assertion of a completed close. Use matching adjustment, price currency, initial observation and sampling interval. This price-only baseline does not infer derivative contract economics, margin, leverage, financing, FX, lot size, publication availability, delistings or corporate actions.

## TradingView

Open `quantlab2-sma-tradingview.pine` in Pine Editor and choose the same instrument, adjustment, standard-chart timeframe and starting bar as the research input. Set “First eligible bar start” to reproduce its observation window. The reference-equity plot preserves the baseline formula on identical closes. The broker-emulator Strategy Tester report is approximate: bps slippage is represented as an equivalent percent fee, while quantity rounding, fill/margin rules and bar history can differ. Source generation follows the [Pine Script v6 strategy documentation](https://www.tradingview.com/pine-script-docs/concepts/strategies/); no TradingView compilation or runtime validation is claimed. Alerts describe the target for the next completed close.

## IBKR historical data

The IBKR script optionally performs one GET of [historical OHLC bars](https://www.interactivebrokers.com/docs/web-api/api-reference/trading/trading-market-data/get-md-history) through an already authenticated local Client Portal gateway. It uses numeric loopback and an independently verified TLS certificate SHA256 pin from `IBKR_TLS_SHA256`. Set it at runtime, never in the script. Then run with `--ibkr`, an explicit `--conid`, `--period`, `--bar` and `--completed-through` timestamp. For IBKR, the cutoff is the start timestamp of the last bar the user independently confirmed as complete; the adapter cannot certify its publication/finalization time. There is no login, account query, order route, retry loop or paid snapshot request. Subscription/session permissions and provider history limits still apply.

[IBKR's Canada FAQ](https://www.interactivebrokers.com/support/faq/content/use-api-canada-73525898) states that IBC clients cannot use their own applications to electronically submit orders for equities traded on Canadian exchanges or marketplaces. This export reads data and computes signals only.

## Questrade historical data

Provide a manually obtained short-lived `QUESTRADE_ACCESS_TOKEN` and the authorized `QUESTRADE_API_SERVER` in the runtime environment. The server must be an HTTPS `apiNN.iq.questrade.com` origin; credentials, arbitrary hosts and redirects are refused. Run with `--questrade`, an explicit `--symbol-id`, timezone-aware `--start`, `--end`, `--completed-through` and optional `--interval`. The script calls [GET historical candles](https://www.questrade.com/api/documentation/rest-operations/market-calls/markets-candles-id), selects completed candle ends and refuses an oversized response rather than silently paging. Questrade returns at most 2,000 candles per call; narrow the range as needed. Tokens are never saved or printed; token refresh is manual.

[Questrade permits retail customers to read account and market data, while API order execution is available only to approved partners](https://www.questrade.com/api). This export contains no order endpoint for any user. [Authorization setup is documented by Questrade](https://www.questrade.com/api/documentation/authorization).

## Validation and provenance

Generated Python positions, equity curves, returns, trades and costs are compared against the native baseline on synthetic edge and random fixtures. Fresh-process CSV and offline self-tests also run. Broker transports are tested with mocked responses and certificate failures; no live broker execution or cross-platform fill parity is claimed. Example artifact hashes and rules are in `export-manifests.json`. Neither keys, private notes, provider request URLs nor original historical prices are embedded in generated receipt-based scripts.
