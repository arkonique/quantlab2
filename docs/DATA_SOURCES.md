# Data-source guides and historical validation

The fixed [original-plan coverage](DATA_SOURCE_COVERAGE.md) and
[implementation audit](SOURCE_IMPLEMENTATION_AUDIT.md) describe the current
source boundary. [Traffic feeds setup](TRAFFIC_SETUP.md) collects optional
state/provincial credentials gradually; California and New York's current native
paths are keyless. See [California roadway data](CALIFORNIA_TRAFFIC.md) and
[global shipping data](GLOBAL_SHIPPING.md) for the expanded contracts and limits.

## Historical validation snapshot: version 0.3

At version 0.3 the catalog had 75 entries, including five new typed/reference adapters.
See [LIVE_VALIDATION.md](LIVE_VALIDATION.md) for actual queries, counts, blockers
and timestamps. FRED, ALFRED, Census, BEA and SEC have been checked using the
user-configured credentials/identity. API keys and local `.env` files are excluded
from portable packages. Census requires a free key under its May 2026 policy.

Additional adapters cover New York Fed SOFR/EFFR/OBFR, Nasdaq current listing
directories, Deribit inverse-option bid/ask snapshots, read-only local IBKR
market data and typed SEC companyfacts. See [IBKR.md](IBKR.md),
[FUNDAMENTALS.md](FUNDAMENTALS.md), and [CALIBRATION.md](CALIBRATION.md).
A current Nasdaq listing alias is not a permanent security ID or historical
universe. The IBKR adapter is an explicit fixed-loopback exception to the generic
public-only transport; its narrow GET allowlist cannot access orders or accounts.

The older implementation table below documents the original 70-source catalog.

# QuantLab2 data sources

The catalog in `data/catalog.json` contains 70 source entries from the supplied architecture plan: 35 implemented endpoint parsers, one configurable generic HTTPS JSON adapter, and manual/access-review entries. An implemented parser is not a claim that every product sold by that provider is integrated, that a subscription is included, or that every network endpoint was live-tested.

## Setup and credentials

Set up each connection before fetching. Setup displays its documentation, source-specific limitations, credential fields and intended usage rights. Supply your own credentials, including free registered API keys. No demonstration or shared provider keys are embedded. Optional keys are marked for OpenFIGI, BLS, GitHub, CFTC/Socrata and TfL. Census requires its free API key. SEC requires your name/organization and contact email in its `User-Agent` field. Public endpoints without authentication need no key.

Connection entitlements are enforced by the host. A user key does not grant redistribution rights. Select personal/research use, storage and display only when your agreement permits them; link the actual provider terms to the connection. Catalog `terms_url` points to an authoritative provider resource to start this review, which may be a documentation page containing the relevant terms links. It is not a platform-supplied commercial license.

Keys are passed only to their provider request and are redacted from returned request metadata and response text if a provider echoes them. Secret values shorter than three characters are rejected before network access. Windows credential encryption and connection storage are implemented by the host, not by the adapters.

## Implemented endpoint scope

| Area | Source IDs | Implemented scope |
|---|---|---|
| Official macro | `bank_of_canada`, `fred`, `alfred`, `world_bank` | Valet observations; FRED series observations; explicit ALFRED historical vintage bounds; World Bank indicator pages |
| Crypto / DeFi | `kraken`, `coinbase`, `binance`, `defillama` | Public venue candles and historical chain TVL. No exchange order routing or private account endpoints |
| Equity prices | `alpha_vantage`, `alpaca`, `tiingo`, `massive`, `twelve_data` | Daily equity bars/series. Alpaca uses IEX only. Alpha Vantage daily prices are unadjusted. Coverage/range depend on subscription |
| Data / identifiers | `nasdaq_data_link`, `openfigi` | Bounded dataset rows and current identifier mapping; no historical security-master reconstruction |
| Filings / news | `sec_edgar`, `finnhub` | Recent SEC submission metadata or one company-facts concept; Finnhub company-news metadata |
| Official statistics | `bls`, `bea`, `census`, `eia`, `usda_nass`, `cftc`, `ecb` | BLS series; BEA NIPA table; Census ACS one-year state tables; EIA daily value datasets; USDA national commodity/year; CFTC disaggregated futures-only reports; ECB EXR CSV series |
| News / software | `gdelt`, `github`, `npm`, `bluesky` | GDELT last-day article-link discovery; public GitHub releases; previous-month npm download totals; public Bluesky post search |
| Public records | `clinicaltrials`, `openfda`, `federal_register`, `usaspending` | Trial search; drug enforcement reports; Federal Register document metadata; federal contract-award search |
| Weather / transport | `noaa`, `tfl`, `ontario_511` | NOAA CDO GHCND station observations; TfL/Ontario road events, public camera metadata and supported still images |
| US roads | `us_wzdx`, `caltrans`, `iowa_511`, `wsdot`, `wisconsin_511`, `new_york_511` | Official work-zone registry/selected feeds; selected state events/cameras. The coverage view enumerates50states+DC and marks missing/keyed scopes. No complete nationwide traffic/camera coverage is implied. |
| Aviation / transport activity | `adsb_lol`, `opensky`, `faa_nas_status`, `aviation_weather`, `bts_transportation` | Public aircraft positions; US airport disruptions; worldwide selected-station METAR/TAF; national historical passenger/cargo and other transport series. See [flight-data guide](FLIGHT_DATA.md). |

Use each entry's `sample_params` as a starting point. Example symbols, years and dataset identifiers are examples, not a promise of provider entitlement or current publication availability. Change them to match the source and your research question. `limit` bounds output for endpoints that support it. World Bank exposes `page`; ClinicalTrials exposes `page_token`. Some bounded first-page adapters report that more pages exist but do not automatically traverse all history.

## Paid and custom APIs

`custom_rest` is operational with catalog status `configurable`. It can fetch an authorized public HTTPS JSON API with bearer-token, custom-header, query-key or no authentication. It does not replace provider-specific OAuth flows, binary/raster downloads, WebSockets, proprietary SDKs or custom response interpretation.

Parameters:

```json
{
  "endpoint": "https://your-provider.example/v1/observations",
  "auth": "header",
  "auth_name": "X-API-Key",
  "records_path": "data.observations",
  "query": {"symbol": "YOUR_SYMBOL"}
}
```

Enter the actual key in the connection's `api_key` credential field, not inside the endpoint or ordinary parameters. For `auth="bearer"`, the credential becomes an Authorization bearer token. For `auth="query"`, `auth_name` selects the provider query parameter. For `auth="none"`, no credential is sent. `records_path` selects a dotted object path leading to an object or list; custom field names are retained for later interpretation. Custom source publication semantics are not guessed.

Transport accepts HTTPS on port 443 only. Redirects and proxy forwarding are disabled. Destination addresses must be public; DNS results are validated again at connection time, and the selected numeric address is pinned while TLS verifies the original hostname. These controls prevent the generic adapter from accessing local/private services or following a redirect to them. Normal provider requests have a 20-second socket timeout, an 8 MiB response cap and a single bounded retry for a short HTTP 429 cooldown. Larger cooldowns and authentication/access errors are returned for explicit handling rather than bypassed.

## Live adapters, file imports and access limits

The [source coverage audit](DATA_SOURCE_COVERAGE.md) maps the original plan to exact implemented modes. Native adapters now include bounded Yahoo/Stooq requests, issuer RSS/Atom, FINRA Public aggregates, OCC reports, Indeed Hiring Lab, STAC satellite search and permitted asset retrieval, municipal endpoints, CanadaBuys and USPTO metadata. Stooq and other providers may reject a particular automated request; a connector does not guarantee provider access. FINRA Public aggregates do not include all licensed security-level TRACE products.

SEDAR+ search results, AQR files, product/review observations, Marine Cadastre AIS, Google Trends and authorized Crucix/Osiris snapshots have explicit file-import contracts. An import contract requires the user's file and does not imply a continuously fetched feed. The research workspace also retains arbitrary supported files for user-authored processing; its isolated runtime includes image/raster and statistical libraries.

World Monitor has verified anonymous fast/slow/on-demand bootstrap routes that returned 127 public groups, plus its compatible weather mode, country-risk JSON import and separate optional paid REST mode. Crucix supports an explicit public-page JSON snapshot as well as raw-sweep imports. The [intelligence-source audit](INTELLIGENCE_DATA_SOURCES.md) distinguishes these working interfaces from static request candidates. OpenSky supports anonymous current positions or a complete OAuth client pair; authenticated positions were verified separately from its approval-only Trino historical database. Global Fishing Watch has its own token and permitted API scope.

Additional tools provide [public ArcGIS discovery and queries](ARCGIS_DATA.md),
[exact public-file retrieval](PUBLIC_FILES.md), [calibrated satellite AOIs and
science catalogs](SATELLITE_DATA.md), [world news](NEWS_DATA.md),
[agricultural trade](AGRICULTURAL_TRADE.md) and [UN Comtrade](GLOBAL_TRADE.md).
[Document extraction](DOCUMENT_DATA.md) connects retained filings, issuer
documents and PDF pages to [built-in numeric/text features](TEXT_FEATURES.md).
These data paths have stated bounds; they do not imply that every remote dataset
or provider product has been validated.

Existing providers also expose their declared
[earnings-calendar](EARNINGS_CALENDAR.md), [FDA/repository](PUBLIC_ACTIVITY_DATA.md)
and [crypto market/DeFi](CRYPTO_MARKET_DATA.md) modes. Built-in
[raster summaries and NDVI](RASTER_FEATURES.md) operate on retained numeric
satellite bands. These additions are product modes and research tools, not extra
providers counted under new names.

Paid or account-controlled providers such as Reddit, X, Planet, Maxar, Airbus,
Placer.ai, Consumer Edge and Similarweb are named in the original plan. Their
accounts and product entitlements are not bundled subscriptions, and their
provider-specific adapters are not implemented. Permitted user files and the
separate configurable REST tool remain available within their stated formats.
EarningsCalendar.net access has not been established. Website pages, catalog
entries and saved credentials alone are not evidence of a successful request.

Named providers with no executable adapter are now excluded from working Sources
and setup counts. They remain explicit unmet requirements in the
[implementation audit](SOURCE_IMPLEMENTATION_AUDIT.md). This does not exclude a
subject area: working broad news feeds, typed imports and user-configured REST
sources remain available.

Additional working data contracts cover [environmental observations](ENVIRONMENTAL_DATA.md),
[direct public context](PUBLIC_CONTEXT_DATA.md), [agricultural supply and trade](AGRICULTURAL_TRADE.md),
[global trade](GLOBAL_TRADE.md), [news and article text](NEWS_DATA.md), and the
direct upstream examples in the [intelligence-source audit](INTELLIGENCE_DATA_SOURCES.md).

## Point-in-time integrity

Every normalized record receives `event_time`, `available_at`, `retrieved_at` and `source_id`. Unknown values remain null. Observation periods, award start dates, COT positioning dates and release dates with only day precision are not converted into fabricated intraday publication timestamps. FRED vintage intervals and SEC filing/amendment fields are retained. SEC acceptance timestamps and explicit provider article-publication timestamps are retained where provided.

Kraken's currently forming final candle is excluded. Binance candles whose close timestamp is still in the future are excluded. Coinbase results are sorted chronologically. Other price sources may return current or revised observations; review their supplied timestamps and warnings before backtesting. Generic data access does not itself solve corporate actions, delistings, exchange calendars, survivorship bias or historical revisions.

The adapter returns `raw` as the original decoded UTF-8 response text, with credential values redacted if echoed, plus redacted request metadata and normalized records. The host stores and hashes these receipts. Retaining the downloaded snapshot preserves what this installation received; it does not retrospectively reconstruct what every historical researcher could have known.

## Validation evidence

`python -m unittest discover -s tests -p test_connectors.py -v` passes 12 tests. The fixtures exercise all 35 implemented parsers, schema rejection, required credentials, free optional-key metadata, credential redaction, exact response-text preservation, explicit vintages, SEC acceptance times, unfinished-candle filtering, invalid parameters, custom record selection, and private-address/DNS-rebinding rejection. These are offline deterministic tests; some fixtures deliberately exercise empty valid responses rather than exhaustive provider-schema coverage.

During this build, integrated host validation successfully fetched live Kraken public OHLC data. Separate sandbox attempts against Bank of Canada, Kraken and World Bank initially failed because network access was unavailable; the subsequent approval request was interrupted before yielding a result. No other adapter is represented here as live-verified. Provider-key endpoints need your own configured credentials and entitlements for end-to-end verification. Real provider availability, quota behavior, complete pagination, revisions and licensed usage need ongoing operational checks.

Official references reviewed for endpoint and availability semantics include [Bank of Canada Valet](https://www.bankofcanada.ca/valet/docs), [FRED series observations](https://fred.stlouisfed.org/docs/api/fred/series_observations.html), [FRED/ALFRED real-time periods](https://fred.stlouisfed.org/docs/api/fred/realtime_period.html), [SEC EDGAR APIs](https://www.sec.gov/search-filings/edgar-application-programming-interfaces), [World Bank V2](https://datahelpdesk.worldbank.org/knowledgebase/articles/889392), [Kraken historical limitations](https://support.kraken.com/articles/360047124832-downloadable-historical-ohlcvt-open-high-low-close-volume-trades-data), [openFDA authentication](https://open.fda.gov/apis/authentication/) and [USAspending endpoint documentation](https://api.usaspending.gov/docs/endpoints).
