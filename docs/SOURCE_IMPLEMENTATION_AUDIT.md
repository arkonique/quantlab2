# Source Implementation Audit

This audit cleanly separates working data adapters from provider names carried over solely because the original architecture plan mentioned them. Excluding unimplemented names from active selectors does **not** restrict research domains or drop broad news coverage—instead, unmet requirements remain explicitly documented here instead of appearing as dead catalog items.

Across the **150 named catalog entries** in this inventory, **140** resolve to an implemented or configurable dispatch route (139 implemented adapters plus `custom_rest`) and **10** are unimplemented provider names or grouping aliases. In QuantLab2 v2.11.1, `Service.catalog()` exposes only those **140 working entries**, keeping **Sources**, **Setup**, the **Research** canvas data-source nodes, **Listeners**, and the guided tour aligned on one exact boundary. The raw catalog retains the ten unmet entries strictly for audit traceability. These counts reflect this verified snapshot rather than a static quota or a claim that all 140 providers were live-queried.

The complete [machine audit](evidence/source-implementation-audit.json)—sealed by a SHA-256 receipt—records each source ID, declared capability, resolved dispatch file and line number, credential field **names**, file-import contract, access boundary, test references, and prior retained live-evidence links. Route tracing stopped ahead of network transport using synthetic markers without querying external servers or reading local credentials; resolving a route proves executable dispatch wiring, not fresh live connectivity or validation of every sub-mode.

## Excluded from working Sources and setup counts

| Exact ID | Implementation state | Requirement retained honestly |
| --- | --- | --- |
| `broker_apis` | Grouping alias with no standalone fetch adapter | Read-only IBKR is shipped separately as `ibkr_gateway`; other brokers are not implied. |
| `earnings_calendar` | No EarningsCalendar.net adapter | Provider API/free-tier access and a typed integration remain unimplemented. |
| `reddit` | No native Reddit Data API adapter | Approved API access, authentication, and a dedicated normalizer remain unimplemented. |
| `x_api` | No native X API adapter | Account/paid API access and a dedicated normalizer remain unimplemented under the free default. |
| `planet` | No native Planet API adapter | Permitted licensed imagery can enter via generic file intake, which is not a Planet API integration. |
| `maxar` | No native Maxar API adapter | Generic licensed-image intake exists; no native provider API or auth flow is implemented. |
| `airbus` | No native Airbus API adapter | Generic licensed-image intake exists; no native provider API or auth flow is implemented. |
| `placer_ai` | No provider-specific adapter or export parser | Permitted generic CSV/JSON imports stay distinct from a Placer.ai connector. |
| `consumer_edge` | No provider-specific adapter or export parser | Generic user imports do not imply a Consumer Edge integration. |
| `similarweb` | No provider-specific adapter or export parser | User-configured permitted REST endpoints are possible via `custom_rest`; no native Similarweb connector is claimed. |

Because their earlier "manual file import" label did not correspond to an executable provider-specific parser, these ten entries are hidden from working selectors. Any pre-existing saved connections or credentials for them remain intact on disk, report as unavailable in connection responses, and are skipped by startup sign-in checks so de-listing never deletes user state, triggers login errors, or quietly marks unmet requirements complete.

## Working categories retained in the 140-entry catalog

- **Typed local imports:** SEDAR+, AQR, Google Trends, product reviews, and NOAA AccessAIS have real parsers, strict schemas, and unit tests. They are documented as typed file paths rather than live network APIs, alongside optional file-import modes on hybrid adapters recorded in the machine audit.
- **User-configured REST (`custom_rest`):** Provides a bounded authenticated HTTPS JSON client for user-authorized URLs and field mappings without pretending to be a native adapter for every commercial vendor.
- **Key-, account-, and entitlement-gated adapters:** Requiring a free registered key, provider approval, broker login, or paid plan is an access boundary rather than an empty stub. Saving credentials never establishes live access on its own, and paid/BYO adapters stay clearly labeled and are never polled automatically.
- **Documented data limits:** Historical security-master bounds, SARON correction scope, and free non-USD OIS curve coverage remain explicit limits; an upstream outage or bounded history does not erase a working parser or imply unavailable history was fetched.
- **Public discovery aggregators:** Crucix public-page snapshots, World Monitor public bootstrap groups, and supported Osiris selectors provide secondary context under declared bounds rather than independent certification of every underlying upstream feed.
- **Broad RSS (`news_rss`):** Ships as a single bounded RSS/Atom adapter covering 1,377 selectable endpoint definitions across subjects (23 primary routes have live parsed samples while the remaining definitions were not individually probed—they are never counted as 1,377 verified providers, and every fetched response is validated at runtime).

## Expanded modes on existing source IDs

The entries below represent expanded modes under existing catalog IDs rather than newly counted providers. Listed scopes reflect catalog declarations; the dispatch audit does not run every mode or rerun historical live checks, and each source's dedicated guide retains full quota, licensing, and information-clock limits.

| Existing ID | Current declared scope |
| --- | --- |
| `alpha_vantage` | Legacy daily prices; annual/quarterly income statements, balance sheets, and cash flows; expected upcoming earnings calendar; entitlement-dependent company overview and news sentiment. |
| `binance` | Spot candles plus recent public trades, best bid/ask quotes, and bounded aggregated order-book snapshots per symbol. |
| `kraken` | Public OHLC plus cursor-paged trades (`since`/`last`), venue ticker quotes, and aggregated order-book levels per pair. |
| `coinbase` | Exchange candles, recent public trade pages, ticker bid/ask, and bounded L1/L2 aggregated order-book snapshots per product. |
| `defillama` | Chain TVL plus single-asset stablecoin circulation/USD series, daily protocol fees and revenue, and single-pool APY/TVL history while the deprecated free endpoint stays live. |
| `sec_archive` | Complete annual, quarterly, and current filing documents, accession-listed earnings exhibits, directory listings, and typed XML modes (`sec_companyfacts` remains the separate XBRL fact ledger). |
| `issuer_ir` | Visible HTML/plain-text issuer releases and documents, exact public PDF bytes, and selected issuer feed summaries. |
| `github` | Repository releases plus repository metadata, public commits, issues, and pull-request pages. |
| `openfda` | Drug enforcement plus drug labels, drug adverse reports, device adverse reports and recalls, and food enforcement pages with original dates, payloads, and pagination retained. |
| `global_fishing_watch` | Explicit v5.0 0.1-degree daily AIS presence and apparent-fishing grids by flag, port-visit/loitering/encounter/AIS-gap/fishing event pages, and global or area event statistics (not raw AIS tracks or real-time all-vessel tracking). |
| `imf_portwatch` | Worldwide port and chokepoint reference registries (with WGS84 coordinates and explicit paging), multi-port daily calls and import/export tonnes, and chokepoint transit/capacity series (not raw global AIS). |
| `barentswatch_ais` | Combined latest vessel position/static reports, vessel-name search, selected 24-hour or bounded recent tracks, MMSIs present within a bounded area/interval, and official open-coverage geometry. |
| `caltrans` | Cameras and lane closures across all twelve Caltrans districts, plus published travel-time feeds for districts 3, 8, 11, and 12 only (observation ages may be stale, and coverage covers participating State Highway Network devices rather than every California road). |

Important existing boundaries remain unchanged: Alpha Vantage overview and news stay tier-dependent and its expected earnings calendar is not a confirmed release archive; DeFiLlama's free yield history route is deprecated; Global Fishing Watch's CC BY-NC 4.0 license grants no commercial trading rights; and a successfully downloaded California traffic file can still carry stale observation timestamps.

**Audit summary:** **150 named requirements, 140 working IDs, 10 unimplemented names, 0 unresolved dispatch routes.**  
**Audit receipt (SHA-256):** `3a05a4b5496032f1fdf46ea2986025fece91d8e6336b521982cdfd0ae59cefd3` (generated without provider network calls, credential reads, or connection-state reads).

## Verification and ongoing maintenance

Regression tests verify exact working-catalog counts, raw requirement retention, masked setup and tour alignment, intact broad RSS coverage, and safe handling of legacy manual connections. Module unit tests and live receipts retain their own scopes—locating a test reference never claims every plan tier, date range, or mode was exercised online.

Whenever a new adapter is added, rerun the dispatch inventory so a catalog entry never silently masks an unimplemented requirement. A working source must produce validated records or raw assets, a valid structured empty result, or an explicit provider/configuration error; keep unmet requirements visible here and in [DATA_SOURCE_COVERAGE.md](DATA_SOURCE_COVERAGE.md) until a real, tested adapter replaces them.
