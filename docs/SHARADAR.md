# Optional Sharadar Connection

This integration provides four **optional, user-licensed** direct table-API adapters (`sharadar_tickers`, `sharadar_actions`, `sharadar_stocks`, and `sharadar_funds`) implemented and verified against deterministic offline fixtures. **No live Sharadar API request or paid credential check was performed during implementation**, and connecting Sharadar does not by itself satisfy every historical coverage requirement.

## Supported tables and identity handling

| Source ID | Direct API table | Identity treatment |
| --- | --- | --- |
| `sharadar_tickers` | `https://api.sharadar.com/v1.0/data/tickers` | Valid vendor `permaticker` values map to `sharadar:permaticker:ID`; investor-table rows receive no instrument identity. |
| `sharadar_actions` | `https://api.sharadar.com/v1.0/data/actions` | Vendor corporate-action fields are retained intact with `instrument_id` left null pending reviewed master linkage. |
| `sharadar_stocks` | `https://api.sharadar.com/v1.0/data/stocks` | Active and delisted stock OHLCV fields keep their adjustment semantics with `instrument_id` unbound. |
| `sharadar_funds` | `https://api.sharadar.com/v1.0/data/funds` | Fund OHLCV fields are preserved with `instrument_id` unbound. |

Every raw vendor row is preserved inside `provider_record` (including unrecognized future columns), while normalized metadata records `retrieved_at`, `known_from`, provider/table identifiers, and identity status with `available_at` left null. In the master table, `firstpricedate` marks the first observed trading date rather than an IPO date, and `firstadded`/`lastupdated` do not establish original historical publication clocks.

Sharadar assigns permanent identifiers only in the master table—issuing distinct `permaticker` values for separate share classes—while `relatedtickers` can mix former symbols with sibling share classes and therefore cannot serve as an identity-equivalence map. QuantLab2 never auto-joins action or price tickers onto master rows or promotes guessed historical aliases into facts; see the [master schema](https://sharadar.com/docs/tickers) and [provider FAQ](https://sharadar.com/docs/faqs).

## Subscription and setup

As checked on **December 6, 2026**, Sharadar's [published plan table](https://sharadar.com/subscribe) lists **Prices / Full History** at **US$39/month or US$299/year**, bundling master tickers, stock prices, fund prices, and corporate actions. Full History is necessary for research beginning in 2010 (a rolling ten-year plan falls short as of December 2026). Verify current pricing and the [Personal Use License](https://sharadar.com/terms) before subscribing: personal-use terms exclude commercial, fund, and redistribution usage, and QuantLab2 neither creates accounts nor initiates purchases.

Configure each table you plan to use with your own issued key in masked setup (**Setup → Provider keys and settings**, **Sources**, or CLI):

```powershell
python -m quantlab connect sharadar_tickers
python -m quantlab connect sharadar_actions
python -m quantlab connect sharadar_stocks
python -m quantlab connect sharadar_funds
```

Confirm only the research, storage, and display permissions allowed by your agreement. Although one subscription key may cover all four tables, each source maintains its own scoped connection. Never place keys in query parameters, code, chat, or JSON examples; demonstration keys are rejected automatically, and these entries advertise no free broad-history tier.

## Querying and pagination

All requests ask for JSON with full provider columns. Price and action queries require explicit `from` **and** `to` dates so Sharadar's shortened default lookback window never silently clips history; master queries accept optional `table`, `ticker`, or `permaticker` filters (`permaticker` is valid on `sharadar_tickers` only):

```powershell
python -m quantlab fetch sharadar_tickers --params '{"table":"stocks","permaticker":"194817","limit":1000,"skip":0}'
python -m quantlab fetch sharadar_actions --params '{"ticker":"META","from":"2022-06-01","to":"2022-06-30","limit":1000,"skip":0}'
python -m quantlab fetch sharadar_stocks --params '{"ticker":"AAPL","from":"2019-01-01","to":"2019-01-07","limit":1000,"skip":0}'
python -m quantlab fetch sharadar_funds --params '{"ticker":"SPY","from":"2019-01-01","to":"2019-01-07","limit":1000,"skip":0}'
```

The symbols and dates above demonstrate request syntax only—not verified responses or subscription rights. Refer to Sharadar's [stock](https://sharadar.com/docs/stocks), [fund](https://sharadar.com/docs/funds), and [action](https://sharadar.com/docs/actions) documentation for exact field definitions.

Each fetch returns a single bounded page (`limit` 1–10,000, offset via `skip`). When a response fills `limit` or signals additional rows, the receipt warns that more pages may exist, and any nonzero `skip` explicitly marks earlier rows as omitted. `coverage.query_result_complete` reflects only whether a short initial bounded call finished without truncation, whereas `coverage.complete` stays false for broad historical-universe claims. Pages are never crawled, merged, or deduplicated silently, and pages downloaded at separate times are never presented as one atomic snapshot vintage.

The parser enforces strict JSON—accepting either a bare array of row objects or a `data` array envelope as fixture-tested guards since public docs request `format=json` without publishing a normative envelope spec—and rejects error envelopes, HTML/CSV responses, malformed numbers, duplicate JSON keys, missing required fields, and out-of-filter rows instead of silently returning an empty dataset.

Price rows preserve Sharadar's split-adjusted `open`, `high`, `low`, `close`, and `volume` alongside distinct `closeunadj` and `closeadj` columns without silently substituting adjusted closes for raw prices or fabricating delisting payoffs. Inconsistent OHLC ordering or zero bars are flagged for review rather than guessed-corrected.

## Transport security, redaction, and receipts

The fixed HTTPS host and route paths cannot be overridden, proxy forwarding and redirects are disabled, and QuantLab2's standard public-IP pinning, TLS hostname verification, 20-second socket timeout, and 8 MiB response cap apply. Every request makes **strictly one attempt**—including on HTTP 429—with no hidden retries or redirect chasing. API keys are redacted from request metadata, raw UTF-8 response text, and echoed JSON fields (including JSON-escaped sequences), while error exceptions carry redacted diagnostics and adapter hashes without dumping raw provider error bodies into exception strings.

Each receipt embeds the SHA-256 hash of the adapter module bytes actually loaded into memory, so editing files on disk later never rewrites attribution for past runs. Raw responses stay governed by your license terms: immutable local receipt storage does not grant a right to retain licensed data after terminating a Sharadar subscription.

## Separate bulk export workflow

Sharadar's authenticated [bulk download workflow](https://sharadar.com/docs/bulk) serves compressed CSV archives through temporary redirect URLs. Because this adapter intentionally disables redirect following, bulk users should download matching master, action, and price exports directly through their authorized provider session, record the export scope, and bring them in via QuantLab2's file-import tools. Generic CSV import stores a raw dataset; reviewed security mapping, scope declarations, and coverage-gate certification remain separate steps.

## Acceptance limits and offline verification

As detailed in [HISTORICAL_SOURCE_AUDIT.md](HISTORICAL_SOURCE_AUDIT.md), vendor master rows and action dates do not establish complete original publication vintages, and delisted prices or merger counterparties do not guarantee complete cash/stock settlement payoffs. Those checks remain open at the coverage gate unless backed by supplemental evidence.

Run the deterministic offline test suite without a subscription or network access:

```powershell
python -m unittest discover -s tests -p test_sharadar.py -v
```

Fourteen tests verify all four endpoints, required credentials, demonstration-key rejection, schema validation, namespaced share-class IDs, absence of automatic ticker joins, timestamp semantics, explicit pagination warnings, raw-field preservation, filter enforcement, escaped-key redaction, single-attempt error handling, and loaded-adapter SHA-256 attribution. End-to-end live testing remains pending your own authorized credentials.
