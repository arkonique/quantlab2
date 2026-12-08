# Optional Sharadar connection

This integration supplies four **optional, user-licensed** direct API table queries. It is implemented and tested with offline fixtures. **No Sharadar API request or paid/live credential validation was performed during implementation.** It does not make historical coverage complete by itself.

## What is included

| Source ID | Direct API table | Identity treatment |
| --- | --- | --- |
| `sharadar_tickers` | `https://api.sharadar.com/v1.0/data/tickers` | A valid vendor `permaticker` becomes `sharadar:permaticker:ID`. Investor rows are not assigned instrument identities. |
| `sharadar_actions` | `https://api.sharadar.com/v1.0/data/actions` | Vendor action fields are retained; `instrument_id` stays null pending reviewed master linkage. |
| `sharadar_stocks` | `https://api.sharadar.com/v1.0/data/stocks` | Active/delisted stock OHLCV fields are retained with their adjustment semantics; identity remains unbound. |
| `sharadar_funds` | `https://api.sharadar.com/v1.0/data/funds` | Fund OHLCV fields are retained; identity remains unbound. |

All source rows are preserved in `provider_record`, including unknown future fields. Normalized metadata records receipt time, known-from time, provider/table and identity status. Publication time remains null. Master `firstpricedate` is a first observed price date, not an IPO date; `firstadded` and `lastupdated` do not establish original historical publication.

The provider documents permanent IDs only in the master, with separate IDs for share classes. `relatedtickers` can contain both previous symbols and alternative share classes, so it is not an identity-equivalence list. This module never joins action/price tickers to master records automatically or promotes a guessed historical alias to fact. [Master schema](https://sharadar.com/docs/tickers), [provider FAQ](https://sharadar.com/docs/faqs)

## Setup

The [published plan table](https://sharadar.com/subscribe), checked December 6, 2026, lists **Prices / Full History at US$39/month or US$299/year**. It includes master, stock prices, fund prices and actions. Full History is needed for a research span that begins in 2010; a rolling ten-year entitlement does not reach that far in December 2026. Review current checkout and [license terms](https://sharadar.com/terms); personal pricing is not a professional/fund/redistribution license. This integration does not purchase anything or create an account.

Use your own issued key in masked connection setup for each source you intend to use:

```powershell
python -m quantlab connect sharadar_tickers
python -m quantlab connect sharadar_actions
python -m quantlab connect sharadar_stocks
python -m quantlab connect sharadar_funds
```

Confirm only the research, storage and display rights permitted by your agreement. The same subscription key may authorize several tables, but each connector retains its own scoped connection. Do not put keys in ordinary parameters, code, chat or JSON examples. Demonstration keys are rejected. These source entries advertise no free broad-history tier.

## Query examples

Every call requests JSON and all provider columns. Price/action calls require explicit `from` **and** `to` dates to avoid the provider's default recent-history window. Master calls can optionally filter by table, ticker or permanent ID. `permaticker` is accepted only for the documented master route.

```powershell
python -m quantlab fetch sharadar_tickers --params '{"table":"stocks","permaticker":"194817","limit":1000,"skip":0}'
python -m quantlab fetch sharadar_actions --params '{"ticker":"META","from":"2022-06-01","to":"2022-06-30","limit":1000,"skip":0}'
python -m quantlab fetch sharadar_stocks --params '{"ticker":"AAPL","from":"2019-01-01","to":"2019-01-07","limit":1000,"skip":0}'
python -m quantlab fetch sharadar_funds --params '{"ticker":"SPY","from":"2019-01-01","to":"2019-01-07","limit":1000,"skip":0}'
```

Identifiers and dates here illustrate the API syntax; they are not a recommendation, a verified provider response or evidence of your subscription rights. See the [stock](https://sharadar.com/docs/stocks), [fund](https://sharadar.com/docs/funds) and [action](https://sharadar.com/docs/actions) query documentation for source semantics.

One call fetches one page only. `limit` is 1–10,000; `skip` selects an explicit offset. When the page reaches the requested limit or carries an additional-page hint, the receipt warns that more rows may exist. A nonzero skip is always marked as omitting earlier rows. `coverage.query_result_complete` describes only a short initial bounded query result; `coverage.complete` remains false for a broad historical-universe claim. No pages are silently traversed, truncated or deduplicated. Pages fetched at different times are not represented as one atomic source vintage.

The parser requests strict JSON, accepts object-row arrays or a `data` array envelope, and validates required table fields. The public documentation specifies `format=json` without a normative envelope definition; these accepted shapes are fixture-tested compatibility guards, not a live wire-schema certification. Provider error envelopes, HTML, CSV returned against a JSON request, malformed numbers, duplicate JSON keys, missing required fields and rows outside requested date/symbol/master filters are rejected. It does not silently turn an error into an empty universe.

`open`, `high`, `low`, `close` and `volume` preserve the provider's split-adjusted values. `closeunadj` and `closeadj` remain distinct source fields. The adapter does not silently substitute an adjusted close for a raw close or construct final delisting consideration. Inconsistent OHLC/zero bars receive explicit review flags; no bad-price correction is guessed.

## Transport, secrets and receipts

The fixed HTTPS host/path cannot be overridden. Proxy forwarding and redirects are disabled; existing public-address pinning/TLS checks, 20-second socket timeout and 8 MiB response cap apply. The adapter makes **one attempt**, including on HTTP 429, with no hidden retries or bulk redirect following. Keys are redacted from query metadata, exact decoded response text and echoed provider fields, including JSON-escaped forms. Safe errors carry redacted request/response evidence when available and the loaded adapter hash; errors never include a raw provider error body in their message.

Successful receipts include the SHA-256 identity of the adapter bytes loaded into the running process. Changing a source file on disk does not retroactively change the identity attributed to an already loaded adapter. Original fields/text are retained subject to credential redaction, license rights and the host's storage workflow. Immutable receipt handling does not grant an unlimited right to retain licensed content after subscription termination.

## Separate full-export/import path

The provider's authenticated [bulk workflow](https://sharadar.com/docs/bulk) offers compressed CSV exports via temporary download redirects. This connector intentionally does not implement bulk redirects. If you select that workflow, download through your own authorized provider session, retain the matching master/actions/price files and export scope, and use QuantLab2's permitted file-import workflow. A generic CSV ingestion records a dataset; it does not automatically translate a raw vendor table into certified historical instrument evidence. Reviewed mapping, scope declarations and the coverage gate remain separate required steps.

## Acceptance limits and verification

The provider's published scopes and retail plan are described in [HISTORICAL_SOURCE_AUDIT.md](HISTORICAL_SOURCE_AUDIT.md). Downloaded master rows and action dates do not establish complete original publication vintages. Delisted prices, action type and an acquisition counterparty do not guarantee every terminal recovery or settlement cashflow. The integration leaves those evidence checks open.

Run deterministic verification without a subscription or network access:

```powershell
python -m unittest discover -s tests -p test_sharadar.py -v
```

Fourteen tests cover all four routes, required user keys, demonstration-key rejection, table fields, namespaced IDs/share-class separation, no ticker joins, date/receipt semantics, explicit paging/incompleteness, field/raw preservation, schema/filter rejection, escaped-key redaction, one-attempt behavior and loaded adapter identity. Live validation requires your own authorized credentials and remains pending.
