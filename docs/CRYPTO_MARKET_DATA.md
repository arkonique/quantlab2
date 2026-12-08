# Public crypto market data

These modes extend the existing four sources. Their default candle/chain-TVL
requests stay available. No account key is needed or forwarded by the new public
modes. They perform bounded HTTPS GETs, not trading or WebSocket subscriptions.

| Existing source | Explicit mode and controls | Retained observations |
|---|---|---|
| `binance` | `trades`: symbol, limit 1–1000 | Recent spot trades, exact price/quantity strings, quote quantity, trade ID, exchange milliseconds, buyer-maker and match flags. |
| `kraken` | `trades`: symbol, limit 1–1000, optional decimal `since` cursor | One public trade page, direction/order type, trade ID where reported and exact next `last` cursor. Explicit further pages can retrieve venue history. |
| `coinbase` | `trades`: symbol, limit 1–1000, either `before` or `after` trade ID | One page; **side is the maker's side**, with the opposite taker side labelled separately. |
| All three | `quote`: one symbol | Best bid/ask and venue-populated ticker fields. Kraken lot/whole-lot sizes remain distinct. Coinbase's last-trade timestamp is not assigned to its quote. |
| All three | `order_book`: symbol, depth 1–100 per side | Aggregated price levels, bid/ask side, rank, quantities, update ID/sequence where supplied and original raw JSON. |
| `defillama` | `stablecoins`: numeric stablecoin ID, chain or `all`, dates/paging | Per-peg circulating/unreleased quantities and explicitly USD-denominated valuation fields. Missing values stay null; non-USD supply is not valued as USD. |
| `defillama` | `fees`: protocol slug, `data_type` of `dailyFees`, `dailyRevenue` or `dailyHoldersRevenue`, dates/paging | Actual daily chart observations, including reported negative or missing values; current summaries are retained in raw evidence rather than substituted for history. |
| `defillama` | `yield_history`: exact pool UUID, dates/paging | Actual APY/TVL observations from the currently accessible **deprecated** free route. APY is percent, not a decimal fraction. |

For Coinbase books, `level=1` returns the inside market and requires depth 1.
Larger depths use `level=2`: the provider sends its full aggregated snapshot,
subject to the 8 MiB transport cap, and QuantLab2 selects the requested levels.
Number of orders is separate from total size; size is never multiplied by it.
Level 3 is unsupported. Auction flags and source sequence remain available.
Kraken book timestamps describe individual levels; Binance books/quotes and
Kraken ticker quotes do not acquire invented exchange timestamps.

DeFi requests accept `start`/`end` as YYYY-MM-DD with at most 366 days between
them, `limit` 1–1000 and zero-based `offset`. The default is the last 30 days.
The source sends one bounded single-entity history response; dates/paging are
applied locally and disclosed as such. `scope.has_more` and `next_offset` show
remaining selected rows. There is no unrestricted automatic archive sweep.

```python
from quantlab.sdk import LocalClient

client = LocalClient()
trades = client.fetch("kraken", mode="trades", symbol="XBTUSD", limit=20)
book = client.fetch("coinbase", mode="order_book", symbol="BTC-USD", depth=5)
fees = client.fetch("defillama", mode="fees", protocol="aave", data_type="dailyFees",
                    start="2024-01-01", end="2024-01-31", limit=31)
```

Price and quantity units are defined by the exact venue pair. Requested aliases
and provider pair labels are retained; this adapter does not silently turn
USDT, USD and other quote assets into one currency. Raw source decimal strings,
nanosecond-formatted clocks and large IDs remain available even when normalized
numeric fields or UTC timestamps use ordinary floating-point/microsecond
precision. Rows from the same response share a source-payload hash.

Every payload is first known locally at retrieval. `available_at` and
`known_from` record that observation, explicitly labelled
`observed_payload_at_retrieval`. Trade, level and daily period timestamps are
separate. A current response does not establish a historical release vintage.
Snapshots from different venues or separate requests are not synchronized or
consolidated, and REST books do not provide a historical full-depth archive.

Binance availability depends on the venue's geographic/access rules. A denial
is reported directly; QuantLab2 does not switch hosts, proxies or identities.
Current access from one test environment does not establish permission or
availability elsewhere. Provider rate limits and terms apply to every source.

DeFiLlama currently documents free yield-history access as deprecated and due to
close. This adapter does not send a paid key or switch to the paid API when that
happens. Stablecoin/fee endpoints remain separate public modes. A reported APY
is an estimate of a pool's historical observation, not a guaranteed return.

Primary contracts: [Binance market endpoints](https://developers.binance.com/en/docs/catalog/core-trading-spot-trading/api/rest-api/market),
[Kraken public trades](https://docs.kraken.com/api-reference/market-data/get-recent-trades),
[Kraken book](https://docs.kraken.com/api-reference/market-data/get-order-book),
[Coinbase trades and maker side](https://docs.cdp.coinbase.com/api-reference/exchange-api/rest-api/products/get-product-trades),
[Coinbase books](https://docs.cdp.coinbase.com/api-reference/exchange-api/rest-api/products/get-product-book),
[DeFiLlama free endpoint and deprecation contracts](https://api-docs.defillama.com/llms-free.txt),
[DeFiLlama definitions](https://docs.llama.fi/analysts/data-definitions).
