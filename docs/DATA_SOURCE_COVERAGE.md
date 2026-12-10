# Original-Plan Data-Source Coverage

This audit maps the fixed 73 data sources named in the original [architecture plan](../quant_research_platform_plan_with_data_sources.md) to their actual implementation state, checked on **2026-12-08**. A catalog listing alone is not a working integration, and an implemented adapter covers only its declared request parameters and normalization schema—never every commercial product a vendor sells. API keys, accounts, plan tiers, or permitted-use terms can still restrict access for any individual user.

Throughout this checklist, status terms carry strict meanings:

- **Native API**: provider-specific request and normalization code exists in the codebase.
- **Local import**: a bounded parser ingests a provider export file locally without making network calls.
- **Manual**: users must obtain and prepare files themselves; no provider-specific contract is claimed.
- **Candidate**: no stable, supported feed has been established.
- **Not implemented**: the named source has no native adapter in the audited codebase.
- **Configurable REST**: a user-specified HTTPS JSON endpoint and mapping (`custom_rest`), which is never presented as a provider-specific integration.

This document serves as a fixed 73-row compliance checklist against the original plan rather than an expanding feature catalog. QuantLab2 v2.11.1's broader working catalog (`Service.catalog()`) contains **140 working source entries** (including additional official rate, weather, environmental, geospatial, traffic, aviation, and trade adapters documented in [DATA_SOURCES.md](DATA_SOURCES.md)), while release validation receipts record which live queries actually ran.

## Prices, identifiers, and broker data

| Original source | Implemented scope at audit | Proof / catalog IDs |
| --- | --- | --- |
| Yahoo Finance / yfinance | Native unofficial daily chart JSON and permitted CSV import; no bundled `yfinance` dependency or licensed consolidated-feed claim | `yahoo_finance` in [free-market adapters](../quantlab/free_market_data.py) |
| Alpha Vantage | Native API: daily prices, annual/quarterly income statements, balance sheets, cash flows, and expected earnings-calendar CSV; listings via a separate adapter. Overview and news depend on subscription tier, and expected dates are not confirmed releases | `alpha_vantage`; [calendar scope and live proof](EARNINGS_CALENDAR.md); `alpha_listings` in [listings](../quantlab/listings.py) |
| Alpaca | Native API: IEX daily stock bars only (not consolidated SIP coverage) | `alpaca` in connectors |
| Tiingo | Native API: daily prices using the user's token | `tiingo` in connectors |
| Massive / Polygon | Native API: daily aggregates under the user's plan | `massive` in connectors |
| Twelve Data | Native API: bounded daily time series | `twelve_data` in connectors |
| Stooq | Native daily CSV request plus typed CSV import fallback; challenged or gated downloads are not bypassed | `stooq` in free-market adapters |
| Nasdaq Data Link | Native API: explicit dataset query subject to dataset subscriptions and licenses | `nasdaq_data_link` in connectors |
| OpenFIGI | Native API: identifier mapping with match ambiguity preserved | `openfigi` in connectors |
| Broker APIs | Native read-only IBKR Client Portal Gateway stock contracts, quotes, and history only; no account sync or order submission | `ibkr_gateway` in [IBKR adapter](../quantlab/ibkr.py); generic `broker_apis` remains manual |
| Binance | Native API: venue spot candles, recent trades, best bid/ask, and aggregated order-book snapshots; geographic blocks remain provider-controlled | `binance`; [market-data contracts](CRYPTO_MARKET_DATA.md) |
| Kraken | Native API: public OHLC, trade cursor pages, ticker quotes, and aggregated order-book snapshots | `kraken`; crypto market-data contracts |
| Coinbase | Native API: Exchange candles, trade pages, ticker quotes, and bounded order-book snapshots with explicit maker/taker side and truncation metadata | `coinbase`; crypto market-data contracts |
| DeFiLlama | Native API: chain TVL, stablecoin series, and protocol fees/revenue; exact-pool yield history worked at audit, though its free route is deprecated | `defillama`; crypto market-data contracts |

## Company reports and fundamentals

| Original source | Implemented scope at audit | Proof / catalog IDs |
| --- | --- | --- |
| SEC EDGAR APIs | Native API: submissions/company facts plus a separate typed XBRL ledger | `sec_edgar` in connectors; `sec_companyfacts` in [fundamentals](../quantlab/fundamentals.py) |
| SEC filing archive, Forms 4, 13F, 13D/G | Native directory metadata, selected complete filing HTML/text/PDF, and typed Forms 3/4/5 ownership and 13F information-table XML. Retained visible text supports reviewed numeric extraction and explicit PDF extraction; 13D/G filings are not a typed beneficial-ownership master | `sec_archive`; [documents](DOCUMENT_DATA.md) and free-market adapters |
| SEDAR+ | Local typed official search-results CSV import covering filing metadata and links only—no document text, statement extraction, or public API claimed | `sedar_plus` in [typed export adapters](../quantlab/free_export_data.py) |
| Company investor-relations sites | Native authorized RSS/Atom feed GET, local XML import, public HTML/plain-text documents, and exact public PDF bytes for explicit extraction. Raw responses and visible text spans are preserved; no complete archive, paywall bypass, or OCR is claimed | `issuer_ir`; [documents](DOCUMENT_DATA.md) and typed export adapters |
| Finnhub | Native API: company news only; no blanket financial-statement, transcript, or estimate coverage | `finnhub` in connectors |
| EarningsCalendar.net | Manual; no provider-specific calendar API implemented | `earnings_calendar` in catalog |

OpenFIGI and Alpha Vantage also appear in this section of the original plan, and their actual implemented subsets are listed in the prices section above; neither source name establishes every fundamentals or transcript workflow described in the plan.

## Economics, rates, and commodities

| Original source | Implemented scope at audit | Proof / catalog IDs |
| --- | --- | --- |
| FRED | Native API: explicit series observations using the user's free key | `fred` in connectors |
| ALFRED | Native API: explicit historical-vintage windows with user-supplied vintage bounds | `alfred` in connectors |
| Bank of Canada Valet | Native API: selected series plus separate CORRA and CORRA-index adapters | `bank_of_canada`; [international rates](../quantlab/international_rates_data.py) |
| Statistics Canada WDS | Native public WDS vector-series query with explicit period and count bounds | `statcan` in [official public-data adapters](../quantlab/free_public_data.py) |
| BLS | Native API: bounded time-series requests | `bls` in connectors |
| BEA | Native API: NIPA queries using the user's free key | `bea` in connectors |
| US Census | Native API: selected ACS queries using the user's key | `census` in connectors |
| EIA | Native API: specified open-data routes and series | `eia` in connectors |
| USDA NASS Quick Stats | Native API: bounded Quick Stats queries using the user's free key | `usda_nass` in connectors |
| CFTC Commitments of Traders | Native API: bounded COT report queries | `cftc` in connectors |
| ECB Data Portal | Native API: exchange rates plus a separate €STR adapter | `ecb`; international rates |
| World Bank Indicators | Native API: selected country and indicator observations | `world_bank` in connectors |

These macro and rates adapters do not imply a complete free OIS surface for every currency or verified intraday publication clocks for every series; see the accepted boundaries in the [limitations manual](manuals/LIMITATIONS.md).

## Positioning, news, social, and web activity

| Original source | Implemented scope at audit | Proof / catalog IDs |
| --- | --- | --- |
| AQR Data Library | Local typed CSV/XLSX research-factor import; no invented public API | `aqr` in free-market adapters |
| OCC market data/reports | Native public batch-volume CSV and typed CSV import | `occ` in free-market adapters |
| FINRA Developer Center | Native free Public-credential Treasury aggregates, keyless short-sale volume, and typed export import. A production token exchange and bounded two-row Treasury query passed, which does not certify full-universe coverage | `finra` in free-market adapters; [sanitized live evidence](evidence/finra-validation.json) |
| FINRA fixed-income data | Daily Treasury aggregate categories, counts, and volume only—not licensed bond-level TRACE transactions | `finra` in free-market adapters |
| GDELT | Native API: DOC article discovery only, not licensed full-text articles | `gdelt` in connectors |
| Alpha Vantage News & Sentiment | Native bounded `NEWS_SENTIMENT` contract; current provider docs classify it as premium, so a free key does not establish access | `alpha_vantage` in free-market adapters; [free-access audit](evidence/free-source-usability-audit.json) |
| Finnhub company news | Native API: bounded company-news requests | `finnhub` in connectors |
| Issuer newsrooms / regulatory RSS | Native fixed SEC structured-filing RSS plus typed issuer RSS/Atom import | `issuer_rss` in free-market adapters |
| Bluesky | Native API: bounded public post search, not the full firehose | `bluesky` in connectors |
| Reddit | Manual/account access; no provider-specific native API implemented | `reddit` in catalog |
| X | Manual/BYO; no free firehose or native adapter claimed | `x_api` in catalog |
| Google Trends | Local official chart-CSV import covering time/region interest and related queries while preserving censored, missing, and partial markers; no unofficial scraper or limited-alpha API claimed | `google_trends` in typed export adapters |
| GitHub REST API | Native API: repository releases, metadata, commits, issues, and pull-request pages. Mutable counters/text and asserted commit timestamps do not form a point-in-time adoption archive | `github`; [activity contracts](PUBLIC_ACTIVITY_DATA.md) |
| npm registry | Native API: package download counts | `npm` in connectors |
| Indeed Hiring Lab | Native official public GitHub CSV and typed CSV import, including Canadian aggregate and provincial indices | `indeed_hiring_lab` in free-market adapters |
| Public product/review sites | Local user-authorized CSV import parsing typed dates, product IDs, ratings, counts, and prices—it parses supplied files rather than scraping reviews or offering a consumer panel | `product_reviews` in typed export adapters |

## Imagery, weather, mobility, and shipping

| Original source | Implemented scope at audit | Proof / catalog IDs |
| --- | --- | --- |
| Copernicus / Sentinel | Native public STAC scene search and bounded approved image assets; not a turnkey vehicle-counting model | `copernicus` in [geospatial adapters](../quantlab/free_geospatial_data.py) |
| USGS Landsat | Native public Earth Search/USGS STAC metadata and approved browse imagery | `landsat` in geospatial adapters |
| NASA Earthdata / GIBS | Native GIBS WMS metadata and bounded historical PNG requests with collection-specific date spans | `nasa_earthdata` in geospatial adapters |
| NOAA data APIs | Native API: Climate Data Online observations (separate from AIS) | `noaa` in connectors |
| Planet | Paid/BYO imagery; manual only, no native raster adapter | `planet` in catalog |
| Maxar | Paid/BYO imagery; manual only, no native raster adapter | `maxar` in catalog |
| Airbus | Paid/BYO imagery; manual only, no native raster adapter | `airbus` in catalog |
| Ontario 511 | Native API: roadway events, public camera/view metadata, and approved still images | `ontario_511` in connectors and [transport adapters](../quantlab/transport_data.py) |
| TfL Open Data | Native API: road disruptions, JamCam metadata, and approved still images | `tfl` in connectors and transport adapters |
| Municipal open-data portals | Native public CKAN/Socrata metadata and rows (Toronto CKAN default) with city-specific approved origins; use `custom_rest` for other declared JSON feeds | `municipal_open_data` in geospatial adapters; `custom_rest` |
| NOAA Marine Cadastre AIS | Local import: validated AccessAIS CSV capped at 4 MiB and 10,000 points | `marine_cadastre` in [shipping adapter](../quantlab/shipping_data.py) |
| Global Fishing Watch | Native v5.0 presence/fishing grids, port-visit/loitering/encounter/gap/fishing event pages, global/area statistics, and current vessel-identity search. Its CC BY-NC 4.0 license does not grant commercial trading rights | `global_fishing_watch`; [global shipping contracts and evidence](GLOBAL_SHIPPING.md) |
| OpenSky Network | Native anonymous current or OAuth-authenticated state vectors; a five-row authenticated Toronto query passed on 2026-12-08. Approval-gated Trino history and usage terms remain separate | `opensky`; [live validation](evidence/opensky-validation.json) |
| Placer.ai | Paid/BYO, manual at audit | `placer_ai` in catalog |
| Consumer Edge | Paid/BYO, manual at audit | `consumer_edge` in catalog |
| Similarweb | Paid/BYO, manual at audit | `similarweb` in catalog |

Additional shipping contracts reuse existing catalog IDs without adding rows to the 73-source checklist. **IMF PortWatch** (`imf_portwatch`) provides keyless worldwide port and chokepoint reference pages along with explicit multi-ID daily calls, estimated import/export tonnes, and chokepoint transit series; both the earlier eight-day Vancouver check and the [expanded global validation](evidence/global-shipping-validation.json) remain dated evidence for revised aggregate series rather than raw global AIS, cargo manifests, or historical publication vintages. **BarentsWatch** (`barentswatch_ais`) provides Norwegian open-coverage latest reports, vessel search, bounded recent tracks, and area-presence queries under its registered-client and 14-day history limits. NOAA retains its bounded local file parser, and Global Fishing Watch remains constrained by its noncommercial terms (see [GLOBAL_SHIPPING.md](GLOBAL_SHIPPING.md)).

For the native regression and replay workflow and information-clock rules, see the [shipping workbook](../examples/shipping/README.md). Source references checked during this audit: [NOAA AccessAIS](https://coast.noaa.gov/accessais/), [IMF-owned public service](https://services9.arcgis.com/weJ1QsnbMYJlCHdG/ArcGIS/rest/services/Daily_Ports_Data/FeatureServer/0), [GFW v3 authentication](https://globalfishingwatch.org/our-apis/documentation/docs/authentication), and [GFW usage terms](https://globalfishingwatch.org/our-apis/documentation/docs/license-rate-limits).

## Public records and named discovery services

| Original source | Implemented scope at audit | Proof / catalog IDs |
| --- | --- | --- |
| USAspending | Native API: bounded contract-award queries | `usaspending` in connectors |
| CanadaBuys | Native official public CSV download and typed tender export import | `canadabuys` in official public-data adapters |
| ClinicalTrials.gov API v2 | Native API: bounded trial search | `clinicaltrials` in connectors |
| openFDA | Native API: drug labels and adverse reports, device adverse reports and recalls, and drug/food enforcement reports, with no clinical causality or historical publication claim | `openfda`; [record contracts](PUBLIC_ACTIVITY_DATA.md) |
| USPTO Open Data Portal | Native ODP application metadata using the user's free registered key, or authorized JSON export | `uspto` in geospatial adapters |
| Federal Register | Native API: bounded document queries | `federal_register` in connectors |
| Crucix Live | Explicit public-page JSON snapshot covering 29 sampled data groups alongside a separate typed raw-sweep import; hosted `/api/data` returned HTTP 404 and is not claimed working | `crucix_live`; [access and evidence](CRUCIX_ACCESS.md) |
| World Monitor | Verified anonymous tier/on-demand bootstrap returning 127 public groups with exact collection selection and raw snapshots; country-risk import and optional paid REST remain separate | `world_monitor`; [interface audit](INTELLIGENCE_DATA_SOURCES.md) and [live receipt](evidence/world-monitor-public-validation.json) |
| Osiris AI | Twenty-four bounded anonymous public snapshot selectors retaining raw payloads, source clocks, and explicit display/heuristic quality limits; authorized instance and earthquake imports remain separate | `osiris_ai`; [contracts and all-selector evidence](OSIRIS.md) |

## Verification boundaries

Executable dispatch code and catalog manifests—[base adapters](../quantlab/connectors.py), [additional dispatch](../quantlab/reference_data.py), and [base source definitions](../data/catalog.json), together with `data/free_market_sources.json`, `data/free_geospatial_sources.json`, `data/free_export_sources.json`, and `data/free_public_sources.json`—are the authoritative source of truth. Unimplemented manual and candidate provider names are excluded from working **Sources** and preserved in [SOURCE_IMPLEMENTATION_AUDIT.md](SOURCE_IMPLEMENTATION_AUDIT.md). `custom_rest` requires an explicit authorized URL and response mapping. Native adapter code backed by unit fixtures proves the request and parsing contract, whereas only a dated live receipt proves that a specific remote query worked under a specific account—neither certifies every plan, product, date range, or entitlement.

Shipping tests validate bounded queries, malformed or truncated responses, coordinate and timestamp integrity, token redaction, and rejection of future-known records. The accompanying synthetic workbook fits 32 training periods and evaluates 16 holdout periods with a frozen native model strictly as a software demonstration, not as evidence of profitable shipping-based trading.

The seven typed-export and feed contracts are exercised by 14 deterministic fixture tests in [test_free_export_data.py](../tests/test_free_export_data.py). Those tests verify parsing and dispatch routing rather than live access to seven free APIs: SEDAR+, product reviews, and Google Trends rely on files the researcher obtains first, while Crucix and World Monitor keep their public snapshot routes distinct from hosted or paid REST tiers. File imports neither verify upstream provenance nor promote snapshot timestamps into historical publication times.

The 73 rows above intentionally preserve the original architecture plan's scope. Additional working environmental, news, public-context, satellite, rate, and trade adapters are documented with their own validation records in [DATA_SOURCES.md](DATA_SOURCES.md), keeping feed URLs, public group names, unique providers, and verified queries strictly separated as distinct count units. State traffic credentials can be added incrementally in [TRAFFIC_SETUP.md](TRAFFIC_SETUP.md), and [CALIFORNIA_TRAFFIC.md](CALIFORNIA_TRAFFIC.md) documents the twelve-district camera/closure feeds, the four published travel-time feeds, source-specific 32 MiB/local-page bounds, and potentially stale observation clocks as expanded modes of existing IDs rather than new provider counts or complete roadway coverage.
