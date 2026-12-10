# Strategy export examples

These synthetic examples demonstrate QuantLab2's single-series, long/cash SMA strategy export (`export-strategy`). They illustrate software behavior rather than investment advice. You can export either a rule file or any verified saved `backtest` receipt (embedding its exact engine, input, and source hashes inside the generated manifest). Arbitrary hypothesis notes, pricing or calibration models, walk-forward selectors, and multi-asset portfolios do not have a generic translation.

Generate a fresh artifact from the terminal:

```powershell
python -m quantlab export-strategy --file examples/exports/sma-rule.json --target ibkr --output my-sma-ibkr.py
```

The bundled Python companion scripts use only the Python standard library and can be self-tested offline without QuantLab2 or API keys:

```powershell
python examples/exports/quantlab2-sma-ibkr.py --self-test
python examples/exports/quantlab2-sma-questrade.py --self-test
python examples/exports/quantlab2-sma-ibkr.py --csv examples/exports/synthetic-closes.csv
```

## Signal and cost mechanics

Once `slow` closes have elapsed, the rule holds target weight `1` whenever the fast SMA is strictly greater than the slow SMA and `0` (cash) otherwise. Signals computed at close $t$ apply at close $t+1$ without lookahead, charging `(commission_bps + slippage_bps) / 10000` times pre-transition equity times absolute weight change on every transition. Scripts output target weights and simulated costs only—never broker share counts or live orders. CSV inputs require `event_time,close` with strictly ascending timezone-aware timestamps and consistently adjusted positive closes.

## Supported export targets

- **TradingView (`quantlab2-sma-tradingview.pine`)**: Open in Pine Editor on a standard chart matching your research instrument and adjustment basis, and set **First eligible bar start** to match the research window. TradingView's Strategy Tester approximates basis-point slippage as a percent fee and may differ in fill or rounding details ([Pine Script v6 strategies](https://www.tradingview.com/pine-script-docs/concepts/strategies/)).
- **IBKR read-only companion (`quantlab2-sma-ibkr.py`)**: Optionally fetches historical OHLC bars from an already authenticated local Client Portal Gateway over numeric loopback using a runtime `IBKR_TLS_SHA256` pin (`--ibkr --conid ... --period ... --bar ... --completed-through ...`). It performs read-only signal calculation with zero login, account, or order endpoints (note also [IBKR's Canada API FAQ](https://www.interactivebrokers.com/support/faq/content/use-api-canada-73525898)).
- **Questrade read-only companion (`quantlab2-sma-questrade.py`)**: Accepts a manually obtained short-lived `QUESTRADE_ACCESS_TOKEN` and authorized `apiNN.iq.questrade.com` `QUESTRADE_API_SERVER` in environment variables (`--questrade --symbol-id ... --start ... --end ... --completed-through ...`), capping responses at Questrade's 2,000-candle limit without storing tokens or exposing order endpoints ([Questrade API docs](https://www.questrade.com/api)).

Automated tests verify position, equity, return, trade, and cost parity against QuantLab2's C++20 `backtest` baseline on synthetic fixtures, while broker transports are tested against mocked responses and certificate failures (`export-manifests.json` records hashes). Generated scripts never embed credentials, private notes, or historical prices.
