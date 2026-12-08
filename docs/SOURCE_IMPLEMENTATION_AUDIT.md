# Source implementation audit

This audit separates working data paths from provider names that were retained
only because the plan mentioned them. It does **not** restrict subject matter or
remove broad news coverage. The original source requirements remain visible here
when their named adapters are not implemented.

The current snapshot contains **150 named catalog entries**: **140** have a
resolved implemented/configurable dispatch path and **10** are unimplemented
names or a grouping alias. `Service.catalog()` now returns only the 140 working
entries, so Sources, setup choices and generated tour counts share that boundary.
The raw connector catalog retains the ten requirements for audit; it does not
make them executable adapters. Counts describe this snapshot, not a permanent
target or a claim that every provider was checked live.

The full [machine audit](evidence/source-implementation-audit.json) lists each
exact source ID, declared capability, actual dispatch entrypoint/file/line,
credential field **names**, file-import contract, access boundary, located test
references and prior retained live-evidence references. It is sealed by a
SHA-256 receipt. Route tracing stopped before transport with synthetic markers;
no provider was queried or saved credential read during this audit. Resolving a
route is not a new live-provider certification or proof that every API mode works.

## Removed from working Sources and setup counts

| Exact ID | Actual implementation state | Requirement retained honestly |
|---|---|---|
| `broker_apis` | Grouping alias with no own fetch adapter | Read-only IBKR is implemented separately as `ibkr_gateway`; other broker providers are not implied. |
| `earnings_calendar` | No EarningsCalendar.net-specific adapter | Provider API/free-tier eligibility and a typed integration remain unimplemented. |
| `reddit` | No native Reddit Data API adapter | Provider-approved access/authentication and a dedicated normalizer remain unimplemented. |
| `x_api` | No native X API adapter | Account/paid access and a dedicated normalizer remain unimplemented under the free default. |
| `planet` | No native Planet API adapter | Permitted licensed imagery can enter through generic file intake; that is not a Planet API implementation. |
| `maxar` | No native Maxar API adapter | Generic licensed-image intake exists; provider API/authentication is not implemented. |
| `airbus` | No native Airbus API adapter | Generic licensed-image intake exists; provider API/authentication is not implemented. |
| `placer_ai` | No provider-specific adapter/export schema | Permitted generic CSV/JSON/file inputs remain separate from a Placer.ai connector. |
| `consumer_edge` | No provider-specific adapter/export schema | Permitted generic inputs do not imply a Consumer Edge integration. |
| `similarweb` | No provider-specific adapter/export schema | A user-configured permitted REST source is possible; no native Similarweb adapter is claimed. |

Their previous generic label “manual file import” did not identify an executable
provider-specific path. They are therefore absent from the working selector.
Existing saved connections/credentials are retained, marked unavailable in the
connection response and excluded from startup sign-in checks. De-listing does
not delete user data, create a new login failure or mark these requirements done.

## Working paths that must remain

- **Typed imports:** SEDAR+, AQR, Google Trends, product reviews and AccessAIS
  exports have real parsers, required schemas and tests. They are useful file
  paths, not live-provider APIs. Other adapters also offer a separate typed
  import mode; the machine audit records the exact file parameter and mode.
- **User-configured REST:** `custom_rest` has a bounded authenticated HTTPS JSON
  implementation. It needs a permitted user endpoint and mapping; it is not a
  native implementation of every named paid vendor.
- **Key/account/entitlement-gated adapters:** a required free key, provider
  approval, broker login or licensed plan is an access boundary, not evidence
  that the implementation is a no-op. Setup does not establish connectivity.
  Paid/BYO adapters stay clearly labelled and are not queried automatically.
- **Accepted data limits:** historical-security caps, SARON and free non-USD
  full-curve limits remain documented. An outage or limited historical feed does
  not make a working parser/fallback/import disappear, and does not become a
  claim that unavailable history was obtained.
- **Public aggregators:** Crucix public-dashboard snapshots, World Monitor
  public groups and supported Osiris payloads are secondary data, with their
  precise mode/source bounds. A public snapshot is not independent verification
  of every underlying provider.
- **Broad RSS:** `news_rss` is one working bounded RSS/Atom adapter. Its 1,377
  fixed endpoint facts remain selectable across all subjects; 23 primary routes
  had a live parsed sample, while the additional source-catalog facts were not
  individually checked. These are not counted as 1,377 independently verified
  provider adapters. Each selected response is validated when fetched.

## Current mode snapshot

The following are expanded contracts of existing source IDs, not additional providers. Mode names and scopes are catalog declarations; the route audit does not execute every mode or repeat prior live checks. Separate source guides retain provider/quota, licensing and information-clock limits.

| Existing ID | Current declared scope |
|---|---|
| `alpha_vantage` | Legacy daily prices; annual/quarterly income statements, balance sheets and cash flow; expected/upcoming earnings calendar; entitlement-limited company overview/news sentiment. |
| `binance` | Existing candles plus recent public trades, best bid/ask quotes and bounded aggregated order-book snapshots for one spot symbol. |
| `kraken` | Existing OHLC plus public trades with explicit since/last cursor, venue ticker quotes and aggregated order-book levels for one pair. |
| `coinbase` | Existing candles, recent public trade pages, ticker bid/ask and bounded L1/L2 aggregated order-book output for one product. |
| `defillama` | Existing chain TVL plus single-asset stablecoin circulation/explicit USD valuation series, protocol daily fees/revenue and one exact pool's public APY/TVL history while its deprecated free endpoint remains accessible. |
| `sec_archive` | Full annual/quarterly/current filing documents and accession-listed earnings exhibits, plus directory/XML modes. SEC companyfacts remains the separate typed XBRL fact ledger. |
| `issuer_ir` | Full visible HTML/plain-text issuer releases/documents, exact PDF bytes, and separately selected issuer feed summaries |
| `github` | Existing repository releases plus explicit repository metadata, public commits, issues and pull-request pages. |
| `openfda` | Existing drug-enforcement mode plus explicit drug labels/adverse reports, device adverse reports/recalls and food-enforcement pages. Source dates, original records and pagination retained. |
| `global_fishing_watch` | 0.1-degree daily AIS vessel-presence/apparent-fishing hours by flag in selected areas; port-visit, loitering, encounter, AIS-gap and fishing event pages; global or area daily event statistics. Explicit v5.0 datasets. Neither raw AIS tracks nor all-vessel global real-time tracking. |
| `imf_portwatch` | Worldwide provider port and maritime chokepoint registries, WGS84 map positions, multi-port daily calls/import-export estimates, and chokepoint transit/capacity series. Registry pages require explicit paging; this is not raw worldwide AIS. |
| `barentswatch_ais` | Latest combined vessel/position/static reports; vessel-name search; selected24-hour or recent bounded tracks; MMSIs present in a small area/time interval; official open-coverage geometry. |
| `caltrans` | Cameras and lane-closure records from the twelve Caltrans districts. Published travel-time feeds exist for districts3,8,11,12 only; their source observation ages must be checked and may be stale. State Highway Network/participating devices, not every California road. |

Alpha Vantage overview/news remain plan-dependent; its expected earnings calendar is not a confirmed release or historical expectation archive. DeFiLlama free yield history is deprecated. GFW CC BY-NC 4.0 access does not establish trading-use rights. California travel observations can be stale; a successfully downloaded file is not proof of current traffic. These are existing access/data limits, not newly invented gaps.

This snapshot: **150 named requirements, 140 working IDs, 10 unimplemented names, 0 unresolved dispatch routes**. Audit receipt: `3a05a4b5496032f1fdf46ea2986025fece91d8e6336b521982cdfd0ae59cefd3`. No provider requests, saved credential reads or connection-state reads were made.
## Evidence limits and follow-through

The tests for this change verify working-catalog equality, raw requirement
retention, masked setup/tour consistency, unchanged broad RSS coverage and
neutral handling of old manual connections. Source/module tests and actual live
checks retain their own scopes; a located test reference is not a claim that
every product, date range or credential entitlement was exercised.

Re-run the dispatch inventory after adding an adapter so a new catalog label
cannot silently replace an unimplemented requirement. A working source must
yield validated records/raw assets, a meaningful validated empty response, or a
clear provider/configuration failure. A catalog definition alone is not data.
Keep original unmet provider requirements in this audit and
[DATA_SOURCE_COVERAGE.md](DATA_SOURCE_COVERAGE.md), rather than quietly calling
them completed or removing their history.
