# Current live validation in 0.3

The current catalog has 75 entries, including five new typed/reference adapters.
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
| Weather / transport | `noaa`, `tfl`, `ontario_511` | NOAA CDO GHCND station observations; current TfL road disruptions; current Ontario 511 roadway events |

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

## Manual entries and candidates

Manual entries include Yahoo/yfinance, Stooq, SEDAR+, issuer documents/RSS, AQR downloads, OCC reports, FINRA products, Indeed Hiring Lab datasets, product/review feeds, Copernicus, Landsat, NASA imagery, municipal portals, Marine Cadastre AIS, CanadaBuys and USPTO. Import permitted files or configure a documented, authorized REST endpoint. This release does not contain website scrapers, CAPTCHA bypasses, form-specific SEC ownership parsers, OAuth broker gateways or raster-processing pipelines. Stooq in particular may gate automated CSV downloads; use official permitted downloads and import them.

Named BYO paid/access-controlled entries include EarningsCalendar.net, Reddit, X, Planet, Maxar, Airbus, Global Fishing Watch, OpenSky, Placer.ai, Consumer Edge, Similarweb and broker APIs. Their contracts, accounts and optional custom configuration are not bundled subscriptions. Commercial access can differ from academic/noncommercial access.

Crucix Live, World Monitor, Osiris AI and Google Trends remain candidates. A working public website alone does not establish a reusable, stable, licensed data API. Their catalog presence does not imply an implemented fetch adapter.

## Point-in-time integrity

Every normalized record receives `event_time`, `available_at`, `retrieved_at` and `source_id`. Unknown values remain null. Observation periods, award start dates, COT positioning dates and release dates with only day precision are not converted into fabricated intraday publication timestamps. FRED vintage intervals and SEC filing/amendment fields are retained. SEC acceptance timestamps and explicit provider article-publication timestamps are retained where provided.

Kraken's currently forming final candle is excluded. Binance candles whose close timestamp is still in the future are excluded. Coinbase results are sorted chronologically. Other price sources may return current or revised observations; review their supplied timestamps and warnings before backtesting. Generic data access does not itself solve corporate actions, delistings, exchange calendars, survivorship bias or historical revisions.

The adapter returns `raw` as the original decoded UTF-8 response text, with credential values redacted if echoed, plus redacted request metadata and normalized records. The host stores and hashes these receipts. Retaining the downloaded snapshot preserves what this installation received; it does not retrospectively reconstruct what every historical researcher could have known.

## Validation evidence

`python -m unittest discover -s tests -p test_connectors.py -v` passes 12 tests. The fixtures exercise all 35 implemented parsers, schema rejection, required credentials, free optional-key metadata, credential redaction, exact response-text preservation, explicit vintages, SEC acceptance times, unfinished-candle filtering, invalid parameters, custom record selection, and private-address/DNS-rebinding rejection. These are offline deterministic tests; some fixtures deliberately exercise empty valid responses rather than exhaustive provider-schema coverage.

During this build, integrated host validation successfully fetched live Kraken public OHLC data. Separate sandbox attempts against Bank of Canada, Kraken and World Bank initially failed because network access was unavailable; the subsequent approval request was interrupted before yielding a result. No other adapter is represented here as live-verified. Provider-key endpoints need your own configured credentials and entitlements for end-to-end verification. Real provider availability, quota behavior, complete pagination, revisions and licensed usage need ongoing operational checks.

Official references reviewed for endpoint and availability semantics include [Bank of Canada Valet](https://www.bankofcanada.ca/valet/docs), [FRED series observations](https://fred.stlouisfed.org/docs/api/fred/series_observations.html), [FRED/ALFRED real-time periods](https://fred.stlouisfed.org/docs/api/fred/realtime_period.html), [SEC EDGAR APIs](https://www.sec.gov/search-filings/edgar-application-programming-interfaces), [World Bank V2](https://datahelpdesk.worldbank.org/knowledgebase/articles/889392), [Kraken historical limitations](https://support.kraken.com/articles/360047124832-downloadable-historical-ohlcvt-open-high-low-close-volume-trades-data), [openFDA authentication](https://open.fda.gov/apis/authentication/) and [USAspending endpoint documentation](https://api.usaspending.gov/docs/endpoints).
