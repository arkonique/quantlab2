# Original-plan data-source coverage

This is an implementation audit of the sources named in the
[architecture plan](../quant_research_platform_plan_with_data_sources.md),
checked on 2026-12-08. A catalog listing is not a working provider integration.
An adapter covers its declared request and schema, not every product the vendor
offers. A key, account, data entitlement or permitted-use restriction can still
prevent a particular user from fetching a source.

**Native API** means provider-specific request/normalization code exists.
**Local import** means a bounded provider export can be parsed without a network
request. **Manual** means users must obtain and prepare a file; no native
provider contract is claimed. **Candidate** means no stable supported feed has
been established. **Not implemented** means the named capability has no native
adapter in the audited source. **Configurable REST** is a user-specified JSON
feed and mapping, not a substitute claim of provider-specific support.

The table records the current provider contracts, including supported export
paths. Release validation records identify executed checks; a code audit is not
a claim that every provider/account was tested live. This is a fixed source
checklist, not an expanding list of new research features.

## Prices, identifiers and broker data

| Original source | Implemented scope at audit | Proof / catalog IDs |
| --- | --- | --- |
| Yahoo Finance / yfinance | Native unofficial daily chart JSON and permitted CSV import; no bundled yfinance dependency or licensed consolidated-feed claim | `yahoo_finance` in [free-market adapters](../quantlab/free_market_data.py) |
| Alpha Vantage | Native API: daily prices, annual/quarterly income statements, balance sheets, cash flows and expected earnings-calendar CSV; listings through a separate adapter. Overview/news are plan-dependent; expected dates are not confirmed releases | `alpha_vantage`; [calendar scope and live proof](EARNINGS_CALENDAR.md); `alpha_listings` in [listings](../quantlab/listings.py) |
| Alpaca | Native API: IEX daily stock bars, not consolidated SIP coverage | `alpaca` in connectors |
| Tiingo | Native API: daily prices with the user's token | `tiingo` in connectors |
| Massive / Polygon | Native API: daily aggregates with the user's plan | `massive` in connectors |
| Twelve Data | Native API: bounded daily time series | `twelve_data` in connectors |
| Stooq | Native daily CSV request and typed CSV import fallback; a gated/challenged download is not bypassed | `stooq` in free-market adapters |
| Nasdaq Data Link | Native API: explicit dataset query; dataset licenses and subscriptions still apply | `nasdaq_data_link` in connectors |
| OpenFIGI | Native API: identifier mapping; ambiguity is retained | `openfigi` in connectors |
| Broker APIs | Native IBKR Client Portal Gateway stock contracts/quotes/history only; no account sync or orders | `ibkr_gateway` in [IBKR adapter](../quantlab/ibkr.py); generic `broker_apis` remains manual |
| Binance | Native API: venue spot candles, recent trades, best bid/ask and aggregated order-book snapshots; geographic restrictions remain provider decisions | `binance`; [market-data contracts](CRYPTO_MARKET_DATA.md) |
| Kraken | Native API: public OHLC, trade cursor pages, ticker quotes and aggregated order-book snapshots | `kraken`; crypto market-data contracts |
| Coinbase | Native API: Exchange candles, trade pages, ticker quotes and bounded book snapshots; maker/taker side and truncation explicit | `coinbase`; crypto market-data contracts |
| DeFiLlama | Native API: chain TVL, stablecoin series and protocol fees/revenue. Exact-pool yield history worked at audit but its free route is deprecated | `defillama`; crypto market-data contracts |

## Company reports and fundamentals

| Original source | Implemented scope at audit | Proof / catalog IDs |
| --- | --- | --- |
| SEC EDGAR APIs | Native API: submissions/company facts and a separate XBRL ledger | `sec_edgar` in connectors; `sec_companyfacts` in [fundamentals](../quantlab/fundamentals.py) |
| SEC filing archive, Forms 4, 13F, 13D/G | Native directory metadata, selected complete filing HTML/text/PDF and typed Forms 3/4/5 ownership and 13F information-table XML. Retained visible text supports reviewed numeric extraction; PDF extraction is explicit. 13D/G documents are not a typed beneficial-ownership master | `sec_archive`; [documents](DOCUMENT_DATA.md) and free-market adapters |
| SEDAR+ | Local typed official search-results CSV import: filing metadata/links only, not document text or financial-statement extraction. No public API claimed | `sedar_plus` in [typed export adapters](../quantlab/free_export_data.py) |
| Company investor-relations sites | Native authorized RSS/Atom feed GET, local XML import, public HTML/plain-text documents and exact public PDF bytes for explicit extraction. Original responses and visible text spans are retained; no complete company archive, paywall access or OCR is claimed | `issuer_ir`; [documents](DOCUMENT_DATA.md) and typed export adapters |
| Finnhub | Native API: company news; no blanket financial-statements/transcript/estimate coverage | `finnhub` in connectors |
| EarningsCalendar.net | Manual; provider-specific calendar API not implemented | `earnings_calendar` in catalog |

OpenFIGI and Alpha Vantage also appear in this section of the plan; their actual
implemented subsets are listed above. Neither source name establishes every
fundamentals or transcript capability mentioned in the plan.

## Economics, rates and commodities

| Original source | Implemented scope at audit | Proof / catalog IDs |
| --- | --- | --- |
| FRED | Native API: explicit series observations with the user's free key | `fred` in connectors |
| ALFRED | Native API: explicit historical-vintage windows; user must specify vintage bounds | `alfred` in connectors |
| Bank of Canada Valet | Native API: selected series; separate CORRA/index adapters | `bank_of_canada`; [international rates](../quantlab/international_rates_data.py) |
| Statistics Canada WDS | Native public WDS vector-series query with explicit period/count bounds | `statcan` in [official public-data adapters](../quantlab/free_public_data.py) |
| BLS | Native API: bounded requested time series | `bls` in connectors |
| BEA | Native API: NIPA query with the user's free key | `bea` in connectors |
| US Census | Native API: selected ACS query with the user's key | `census` in connectors |
| EIA | Native API: specified open-data route/series | `eia` in connectors |
| USDA NASS Quick Stats | Native API: bounded Quick Stats query with the user's free key | `usda_nass` in connectors |
| CFTC Commitments of Traders | Native API: bounded report query | `cftc` in connectors |
| ECB Data Portal | Native API: exchange rates; separate ESTR adapter | `ecb`; international rates |
| World Bank Indicators | Native API: selected country/indicator observations | `world_bank` in connectors |

These adapters do not imply a free complete OIS surface for every currency or
point-in-time publication clocks for every series. Existing accepted rate and
historical-data limits remain in the [limitations manual](manuals/LIMITATIONS.md).

## Positioning, news, social and web activity

| Original source | Implemented scope at audit | Proof / catalog IDs |
| --- | --- | --- |
| AQR Data Library | Local typed CSV/XLSX research-factor import; no invented public API | `aqr` in free-market adapters |
| OCC market data/reports | Native public batch-volume CSV and typed CSV import | `occ` in free-market adapters |
| FINRA Developer Center | Native free Public-credential Treasury aggregates and no-key short-sale volume; typed export import. A production token exchange and bounded two-row Treasury query passed; this is not full coverage validation | `finra` in free-market adapters; [sanitized live evidence](evidence/finra-validation.json) |
| FINRA fixed-income data | Treasury daily aggregate categories/counts/volume only; not complete licensed bond-level TRACE transactions | `finra` in free-market adapters |
| GDELT | Native API: DOC article discovery, not licensed full-text articles | `gdelt` in connectors |
| Alpha Vantage News & Sentiment | Native bounded NEWS_SENTIMENT contract; current provider documentation marks it premium, so a free key does not establish news access | `alpha_vantage` in free-market adapters; [free-access audit](evidence/free-source-usability-audit.json) |
| Finnhub company news | Native API: bounded company-news request | `finnhub` in connectors |
| Issuer newsrooms / regulatory RSS | Native fixed SEC structured-filing RSS plus typed issuer RSS/Atom import | `issuer_rss` in free-market adapters |
| Bluesky | Native API: bounded public post search, not the full firehose | `bluesky` in connectors |
| Reddit | Manual/account access; no provider-specific native API at audit | `reddit` in catalog |
| X | Manual/BYO; no free firehose or native adapter claimed | `x_api` in catalog |
| Google Trends | Local official chart-CSV import: time/region interest and related-query data, retaining censoring/missing/partial fields. No limited-alpha API or pytrends scraper claimed | `google_trends` in typed export adapters |
| GitHub REST API | Native API: repository releases, metadata, commits, issues and pull-request pages. Mutable counters/text and asserted commit clocks are not a historical adoption archive | `github`; [activity contracts](PUBLIC_ACTIVITY_DATA.md) |
| npm registry | Native API: package download counts | `npm` in connectors |
| Indeed Hiring Lab | Native official public GitHub CSV and typed CSV import, including Canadian aggregate/provincial indices | `indeed_hiring_lab` in free-market adapters |
| Public product/review sites | Local user-authorized CSV observations with typed dates/product/rating/count/price. This parses supplied data; it does not acquire reviews or provide a consumer panel | `product_reviews` in typed export adapters |

## Imagery, weather, mobility and shipping

| Original source | Implemented scope at audit | Proof / catalog IDs |
| --- | --- | --- |
| Copernicus / Sentinel | Native public STAC scene search and bounded approved image assets; not a vehicle-counting model | `copernicus` in [geospatial adapters](../quantlab/free_geospatial_data.py) |
| USGS Landsat | Native public Earth Search/USGS STAC metadata and approved browse imagery | `landsat` in geospatial adapters |
| NASA Earthdata / GIBS | Native GIBS WMS metadata and bounded historical PNG image requests; collection-specific dates | `nasa_earthdata` in geospatial adapters |
| NOAA data APIs | Native API: Climate Data Online observations; this is separate from AIS | `noaa` in connectors |
| Planet | Paid/BYO imagery; manual, no native raster model claimed | `planet` in catalog |
| Maxar | Paid/BYO imagery; manual, no native raster model claimed | `maxar` in catalog |
| Airbus | Paid/BYO imagery; manual, no native raster model claimed | `airbus` in catalog |
| Ontario 511 | Native API: roadway events, public camera/view metadata and approved still images | `ontario_511` in connectors and [transport adapters](../quantlab/transport_data.py) |
| TfL Open Data | Native API: road disruptions, JamCam metadata and approved still images | `tfl` in connectors and transport adapters |
| Municipal open-data portals | Native public CKAN/Socrata metadata/rows, Toronto CKAN default; city-specific approved origins/contracts | `municipal_open_data` in geospatial adapters; `custom_rest` for other declared JSON feeds |
| NOAA Marine Cadastre AIS | Local import: validated AccessAIS CSV, at most 4 MiB/10,000 points | `marine_cadastre` in [shipping adapter](../quantlab/shipping_data.py) |
| Global Fishing Watch | Native v5.0 presence/fishing grids, port-visit/loitering/encounter/gap/fishing event pages and global/area event statistics, plus current vessel-identity search. CC BY-NC 4.0 noncommercial terms do not grant trading-use rights | `global_fishing_watch`; [global shipping contracts and evidence](GLOBAL_SHIPPING.md) |
| OpenSky Network | Native anonymous current or OAuth-authenticated state vectors; five-row authenticated Toronto request verified 2026-12-08. Historical Trino approval and provider usage permissions remain separate | `opensky`; [live validation](evidence/opensky-validation.json) |
| Placer.ai | Paid/BYO, manual at audit | `placer_ai` in catalog |
| Consumer Edge | Paid/BYO, manual at audit | `consumer_edge` in catalog |
| Similarweb | Paid/BYO, manual at audit | `similarweb` in catalog |

Additional shipping contracts reuse their existing IDs. **IMF PortWatch**
(`imf_portwatch`) supplies keyless worldwide current port/chokepoint reference
pages and explicit multi-ID daily calls, estimated import/export tonnes and
chokepoint transit/trade series. The earlier eight-day Vancouver check remains
dated evidence; the [expanded validation](evidence/global-shipping-validation.json)
records the bounded global-reference and activity queries. These are revised
aggregate series, not global raw AIS, cargo manifests or historical publication
vintages. **BarentsWatch** (`barentswatch_ais`) supplies Norwegian open-coverage
latest reports, search, bounded recent tracks and area-presence queries under
its existing registered-client and 14-day history limits. Neither adds a row to
the original 73-source checklist. The original NOAA source retains its bounded
file parser. GFW's noncommercial license does not grant profit-directed
trading-use rights; see the [global shipping guide](GLOBAL_SHIPPING.md).

See the [shipping workbook](../examples/shipping/README.md) for the native
regression/replay exercise and information-clock rules. Source checks:
[NOAA AccessAIS](https://coast.noaa.gov/accessais/),
[IMF-owned public service](https://services9.arcgis.com/weJ1QsnbMYJlCHdG/ArcGIS/rest/services/Daily_Ports_Data/FeatureServer/0),
[GFW v3 authentication](https://globalfishingwatch.org/our-apis/documentation/docs/authentication)
and [GFW usage terms](https://globalfishingwatch.org/our-apis/documentation/docs/license-rate-limits).

## Public records and named discovery services

| Original source | Implemented scope at audit | Proof / catalog IDs |
| --- | --- | --- |
| USAspending | Native API: bounded contract-award query | `usaspending` in connectors |
| CanadaBuys | Native official public CSV download and typed tender export import | `canadabuys` in official public-data adapters |
| ClinicalTrials.gov API v2 | Native API: bounded trial search | `clinicaltrials` in connectors |
| openFDA | Native API: drug labels/adverse reports, device adverse reports/recalls, and drug/food enforcement reports; no clinical causality or historical publication claim | `openfda`; [record contracts](PUBLIC_ACTIVITY_DATA.md) |
| USPTO Open Data Portal | Native ODP application metadata with the user's free registered key, or authorized JSON export | `uspto` in geospatial adapters |
| Federal Register | Native API: document query | `federal_register` in connectors |
| Crucix Live | Explicit public-page JSON snapshot with 29 sampled data groups; typed raw-sweep import remains separate. Hosted `/api/data` returned 404 and is not claimed working | `crucix_live`; [access and evidence](CRUCIX_ACCESS.md) |
| World Monitor | Verified anonymous tier/on-demand bootstrap returning 127 public groups; exact collection selection and raw snapshots. Country-risk import and optional paid REST remain separate | `world_monitor`; [interface audit](INTELLIGENCE_DATA_SOURCES.md) and [live receipt](evidence/world-monitor-public-validation.json) |
| Osiris AI | Twenty-four bounded anonymous public snapshot selectors, with raw payloads, source clocks and explicit display/heuristic quality limits; existing authorized instance and earthquake import remain separate | `osiris_ai`; [contracts and all-selector evidence](OSIRIS.md) |

## Verification boundaries

The executable catalog and dispatch are the source of truth:
[base adapters](../quantlab/connectors.py),
[additional dispatch](../quantlab/reference_data.py) and
[base source definitions](../data/catalog.json), with provider overrides in
`data/free_market_sources.json`, `data/free_geospatial_sources.json`,
`data/free_export_sources.json` and `data/free_public_sources.json` when present.
Unimplemented manual/candidate provider names are excluded from working Sources
and retained in the [implementation audit](SOURCE_IMPLEMENTATION_AUDIT.md).
`custom_rest` is configurable and requires an
explicit authorized URL and mapping. Native code plus fixture tests proves the
supported contract; only a dated successful live request proves that specific
request/account worked. Neither proves every plan, product, date or entitlement.

Shipping checks cover bounded queries, malformed/truncated responses, coordinate
and timestamp validation, token redaction and rejection of future-known data.
The reproducible synthetic exercise fits 32 training periods and evaluates 16
holdout periods with a frozen native model. It is a software demonstration,
not evidence of profitable shipping-based trading.

The seven typed-export/feed contracts are covered by 14 fixture tests in
[test_free_export_data.py](../tests/test_free_export_data.py). That establishes
parsing/routing behavior, not live access to seven free feeds. SEDAR+, product
reviews and Google Trends use files the user must first obtain. Crucix also has
an explicit working public-page snapshot; World Monitor has verified anonymous
bootstrap routes, while its hosted REST entitlement remains separate. Imports do not verify their
original provider provenance or turn snapshot timestamps into publication times.

The fixed 73 rows above retain the scope of the original plan. New working
environmental, news, public-context, satellite and trade adapters have additional
metadata and validation records linked in [data-source documentation](DATA_SOURCES.md).
Feed URLs, public group names, unique providers and verified data queries are
different count units.

State keys can be added gradually in [Traffic feeds setup](TRAFFIC_SETUP.md).
[California roadway data](CALIFORNIA_TRAFFIC.md) distinguishes the twelve-district
camera/closure feeds from the four published travel-time feeds, source-specific
32 MiB/local-page bounds, and potentially stale observation clocks. These are
expanded scopes of existing IDs, not new provider counts or full-road coverage.
