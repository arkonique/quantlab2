# Environmental data

Eight direct adapters use official public endpoints. Fetches use the existing bounded HTTPS transport: public destination checks at connection time, no proxy forwarding, no automatic redirects, an 8 MiB response limit and no retry loop on quota errors. Requests cannot supply arbitrary URLs. Combined retained responses are limited to 32 MiB and normalized output to 10,000 records.

All original response fields remain in retained raw data. Normalized rows expose typed measurements, original units, source identity and available geometry without substituting missing values. `retrieved_at` and `known_from` are local receipt clocks. Observation/acquisition/forecast-valid dates are separate from publication; an unknown historical publication time remains null. Provider revision fields are retained rather than treated as immutable first releases.

## Sources and filters

| Source ID | Modes / fields | Query scope |
|---|---|---|
| `usgs_earthquakes` | USGS ComCat GeoJSON: magnitude/type, depth, coordinates, intensity/felt/tsunami/significance and quality/revision fields | Standard `bbox=[west,south,east,north]`, paired `start`/`end`, magnitude/depth ranges, event type, sort, explicit `offset`/`limit` |
| `usgs_water` | Modern OGC v1 `latest-continuous`, `continuous`, `daily`, `monitoring-locations`, `time-series-metadata`; values/units, parameter/statistic codes, approval/qualifiers, station and geometry metadata | Native bbox/date/station/parameter/statistic/state/site-type/time-series filters, sort and offset; maximum 1,000 features/page |
| `nasa_eonet` | Reported natural-event categories, sources, complete available geometry history and magnitude metadata | bbox, category, source, status, `days` or paired dates, event limit and `geometry=all|latest` |
| `noaa_ndbc` | `stations`, `observations`, `history`; standard meteorological buoy/coastal measurements with the provider’s column units | Explicit station(s), up to 10; current station bbox; annual history year with optional same-year dates; output limit |
| `noaa_nhc` | `current` storm inventory/advisory references; `history` retrospective HURDAT2 best tracks including wind radii | Basin, explicit storm ID, bbox, paired historical dates and limit |
| `nws_alerts` | `active` and recent `history`; full alert text/instructions, classification, geocodes/zones and available geometry | Native area, point `[latitude,longitude]`, zone, region, event/severity/urgency/certainty/status/message type; recent dates; local output limit and optional local geometry bbox |
| `nasa_firms` | MODIS/VIIRS/Landsat area CSV detections; acquisition, confidence, brightness, fire radiative power, scan/track and satellite/instrument metadata | Explicit sensor/product, bbox, `day_range=1..10`, optional historical start, confidence/day-night/FRP filters and limit |
| `open_meteo` | `forecast` and `archive`; configurable hourly/daily model variables and unit/grid/elevation metadata | Explicit point, up to 10 points, or a 2×2/3×3 bbox grid; dates/duration, documented hourly/daily variables, model selection and limit |

Dates use `YYYY-MM-DD`. Date queries are bounded to 366 days unless the provider has a shorter window. The provider defines endpoint interval semantics. Output caps and provider next-page links are reported with `provenance.has_more`; a successful bounded query never claims a complete global archive. Next URLs supplied in a response are retained references, not automatically followed.

### Earthquakes and water

[USGS ComCat API](https://earthquake.usgs.gov/fdsnws/event/1/) is a revised catalog. Current magnitude/location and `source_updated_at` do not establish the value originally available to a historical model.

[USGS Water OGC v1](https://api.waterdata.usgs.gov/docs/ogcapi/) replaces older interfaces; this adapter does not use the retired experimental labs Observations API. “Latest” is latest for a time series and can be years old for a discontinued sensor. Inspect `event_time`, approval status and qualifiers. Numeric conversion retains `raw_value` and `unit_of_measure`. Daily observations retain date precision. Station metadata does not acquire a fabricated observation date.

An optional [free USGS/api.data.gov key](https://api.waterdata.usgs.gov/signup/) raises anonymous quotas and is sent only in `X-Api-Key`. No key is required for the tested bounded anonymous queries. Rate information comes from the provider’s response policy, rather than a promised fixed quota.

### Natural-event footprints

[NASA EONET v3](https://eonet.gsfc.nasa.gov/docs/v3) aggregates reported events rather than surveying every hazard. Its API expects upper-left/lower-right bbox coordinates; the adapter translates the common west/south/east/north input explicitly. Each geometry retains its original index, timestamp and magnitude units. A polygon is preserved as a polygon, not replaced with an invented point. Source dates may have day-level precision, and source/third-party terms remain applicable.

### Buoy observations

[NDBC realtime access](https://www.ndbc.noaa.gov/faq/rt_data_access.shtml) publishes approximately 45 days of provisional standard meteorological data. The active-station XML supplies current location, type and ownership. Historical annual gzip files are decompressed with an explicit size bound.

Headers define the available measurements and their units. Missing `MM` and field-specific numeric sentinels become null; calm wind `0` remains zero. Stations differ in sensor coverage. A missing station/year file returns an error rather than a synthetic series. Historical rows label positions taken from the current station index; station movement history is not reconstructed. Bbox filtering therefore uses that explicitly identified location basis.

### Tropical cyclones

[NHC data](https://www.nhc.noaa.gov/data/) provides current storm JSON and versioned HURDAT2 files. The archive URL is selected from the official data page and restricted to its published `/data/hurdat/` filename grammar. It cannot be replaced with a caller URL.

An empty current inventory is a valid no-active-storm result. Current advisory/GIS references are retained without silently fetching additional files. HURDAT2 is retrospective, revisable best-track evidence; it is not an archive of forecasts as issued. Wind speed is in knots, pressure in hPa and wind radii in nautical miles. Provider missing codes remain null.

### Alerts

[NWS alerts](https://www.weather.gov/documentation/services-web-api) expose active products and approximately the most recent seven days. Older dates are rejected explicitly. A User-Agent identifies QuantLab2; an optional application/contact override can be configured.

The active endpoint does not accept a native limit, so the transport is bounded and normalized rows are locally capped. Prefer native area/zone/point filters. Bbox is only a local filter on available geometry; alerts without polygons are counted as excluded and are not assumed to have a point location. The CAP `sent` field is an explicit alert publication timestamp and is retained as `available_at`, separately from effective/onset/expiry clocks. Do not refresh more often than every 30 seconds.

### Fire detections

[NASA FIRMS area API](https://firms.modaps.eosdis.nasa.gov/api/area/) requires a [free MAP_KEY](https://firms.modaps.eosdis.nasa.gov/api/map_key/). Configure `map_key` in Connections or `NASA_FIRMS_MAP_KEY` through the private setup configuration. The API embeds the key in its path; the adapter redacts it from retained URLs, raw responses, fields and error messages. Keys are never written into the catalog, examples or evidence.

NASA describes 5,000 transaction units per ten-minute window; a large or multi-day request can cost several units. A query is limited to a bbox of 10,000 square degrees, 1–10 days and the normal byte/row limits. Product-specific NRT/standard date availability applies.

Hotspots are detections, not distinct fires or surveyed perimeters. Brightness is retained in Kelvin and fire radiative power in MW. Confidence categories and numeric confidence are kept distinct. Acquisition time does not establish historical publication; orbital coverage, clouds and false detections remain material limitations.

### Forecasts and reanalysis

[Open-Meteo forecast documentation](https://open-meteo.com/en/docs) and [historical reanalysis documentation](https://open-meteo.com/en/docs/historical-weather-api) describe variable names, model coverage and units. The free hosted service is for personal/non-commercial use under its [terms](https://open-meteo.com/en/terms) and fair-use quotas. A commercial deployment needs the provider’s appropriate plan or self-hosting.

Response arrays are checked against their time axis; missing values stay null. UTC is required. Forecast rows are labelled `weather_kind=forecast`; archive rows are `reanalysis`. Neither is relabelled a station observation. Forecast-valid times, response computation milliseconds and local retrieval are not historical model issuance evidence. Reanalysis history depends on the selected model and may be revised or delayed.

A bbox creates an explicit sparse 2×2 or 3×3 point grid. It does not promise complete pixels or observations inside the whole region. Actual returned grid coordinates and requested coordinates are both retained. The adapter accepts up to 40 documented variable names per hourly/daily selection; unavailable variables return the provider’s error instead of fabricated columns.

## Verification

`tests/test_environmental_data.py` checks rich field preservation, units, source versus receipt clocks, daily precision, missing values, station/geometry filters, bbox translation, archive-link restrictions, bounded gzip decoding, malformed arrays/XML, credential redaction, unknown parameters and connector dispatch. These deterministic tests do not themselves prove provider uptime.

Bounded development live receipts and sanitized counts/hashes are retained under `build/environmental-live/`. `final-verification.json` distinguishes the original live baseline from later schema-tightening checks; receipt fetch clocks and original module hashes are not relabelled. The separate discovery fixtures under `build/environmental-discovery/` record the official schemas used during development. An empty current storm inventory is recorded as empty, and mocked schema tests are not described as live observations.
