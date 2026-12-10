# Public crypto market data

QuantLab2's `binance`, `kraken`, `coinbase`, and `defillama` connectors expose public spot microstructure and DeFi history modes alongside their default candle (OHLCV) and chain-TVL endpoints. None of these public modes require or forward account credentials; all execute bounded HTTPS GET requests without order placement or WebSocket subscriptions.

## Modes and parameters

| Source ID | Mode and controls | Retained observations |
| --- | --- | --- |
| `binance` | `trades`: `symbol`, `limit` (`1–1000`) | Recent spot trades with exact price/quantity strings, quote quantity, trade ID, exchange milliseconds, buyer-maker flag, and match flag |
| `kraken` | `trades`: `symbol`, `limit` (`1–1000`), optional decimal `since` cursor | One public trade page with trade direction, order type, trade ID (when reported), and the exact `last` cursor for explicit pagination |
| `coinbase` | `trades`: `symbol`, `limit` (`1–1000`), optional `before` or `after` trade ID | One trade page; **Coinbase's `side` is the maker's side**, with the opposite taker side labeled separately |
| `binance`, `kraken`, `coinbase` | `quote`: `symbol` | Best bid/ask and venue-supplied ticker fields; Kraken lot vs whole-lot sizes remain distinct, and Coinbase's last-trade timestamp is never reassigned to its quote |
| `binance`, `kraken`, `coinbase` | `order_book`: `symbol`, `depth` (`1–100` per side) | Aggregated price levels, bid/ask side, level rank, quantities, update ID or sequence (when supplied), and raw JSON |
| `defillama` | `stablecoins`: numeric stablecoin ID, chain or `all`, date/paging controls | Per-peg circulating and unreleased quantities plus explicitly USD-denominated valuation fields; missing values stay null and non-USD supply is never valued as USD |
| `defillama` | `fees`: protocol slug, `data_type` (`dailyFees`, `dailyRevenue`, or `dailyHoldersRevenue`), date/paging controls | Daily chart observations including reported negative or missing values; current summary totals stay in raw evidence instead of replacing history |
| `defillama` | `yield_history`: exact pool UUID, date/paging controls | Historical APY and TVL observations from the currently accessible **deprecated** free endpoint; APY is stored as percent rather than a decimal fraction |

## Order-book and DeFi paging mechanics

For Coinbase order books, `level=1` returns the inside market and requires `depth=1`. Larger depths request `level=2`: Coinbase returns its full aggregated book snapshot (subject to QuantLab2's 8 MiB transport cap), from which QuantLab2 retains the requested depth. Order count is stored separately from aggregate size and never multiplied into it, auction flags and sequence numbers remain intact, and Level 3 books are unsupported. Across venues, Kraken book timestamps describe individual price levels, whereas Binance books/quotes and Kraken ticker quotes never receive fabricated exchange timestamps.

DeFiLlama modes accept `start` and `end` as `YYYY-MM-DD` spanning at most 366 days (defaulting to the last 30 days), alongside `limit` (`1–1000`) and zero-based `offset`. Because the provider returns a single bounded history payload per entity, date slicing and paging run locally and are disclosed in provenance via `scope.has_more` and `next_offset`; there is no unrestricted archive sweep.

Example usage via the Python SDK:

```python
from quantlab.sdk import LocalClient

client = LocalClient()
trades = client.fetch("kraken", mode="trades", symbol="XBTUSD", limit=20)
book = client.fetch("coinbase", mode="order_book", symbol="BTC-USD", depth=5)
fees = client.fetch("defillama", mode="fees", protocol="aave", data_type="dailyFees",
                    start="2024-01-01", end="2024-01-31", limit=31)
```

## Precision, quote currencies, and clocks

Price and quantity units follow each venue's exact trading pair. Requested aliases and provider pair labels stay intact, and QuantLab2 never merges `USDT`, `USD`, or other quote currencies into a single implicit unit. Raw source decimal strings, nanosecond-formatted clocks, and large integer IDs remain accessible even where normalized numeric columns or UTC timestamps use standard floating-point or microsecond precision. Every row parsed from a single fetch shares the same source-payload hash.

Payloads become known locally at retrieval time: `available_at` and `known_from` record that receipt timestamp and are explicitly labeled `observed_payload_at_retrieval`, separate from exchange trade, book-level, and daily period timestamps. A current response does not prove a historical release vintage, snapshots across venues or sequential requests are neither time-aligned nor consolidated, and REST order books provide point-in-time snapshots rather than historical full-depth archives.

## Venue access and deprecation boundaries

Binance endpoint access is governed by Binance's regional and geographic restrictions. Any denial surfaces directly without host, proxy, or identity switching, and successful access from one network location does not imply permission or availability elsewhere. Provider rate limits and usage terms apply across all four connectors.

DeFiLlama currently marks free `yield_history` access as deprecated and scheduled for shutdown. QuantLab2 will not inject a paid API key or silently redirect to a paid endpoint when that route closes; `stablecoins` and `fees` remain independent public modes. Reported pool APY represents a historical estimate rather than a guaranteed yield.

## Primary contracts

- [Binance spot market endpoints](https://developers.binance.com/en/docs/catalog/core-trading-spot-trading/api/rest-api/market)
- [Kraken public trades](https://docs.kraken.com/api-reference/market-data/get-recent-trades)
- [Kraken order book](https://docs.kraken.com/api-reference/market-data/get-order-book)
- [Coinbase product trades and maker side](https://docs.cdp.coinbase.com/api-reference/exchange-api/rest-api/products/get-product-trades)
- [Coinbase order book](https://docs.cdp.coinbase.com/api-reference/exchange-api/rest-api/products/get-product-book)
- [DeFiLlama free endpoints and deprecation notices](https://api-docs.defillama.com/llms-free.txt)
- [DeFiLlama data definitions](https://docs.llama.fi/analysts/data-definitions)
