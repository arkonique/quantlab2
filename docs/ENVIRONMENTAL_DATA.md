# Environmental data

QuantLab2 ships eight direct environmental connectors targeting official public APIs. All eight run over the same bounded HTTPS transport: outbound sockets verify public destinations at connection time, ignore proxy forwarding and automatic redirects, cap single responses at 8 MiB, never loop on quota errors, and reject caller-supplied arbitrary URLs. Combined retained responses are capped at 32 MiB, and normalized tables are capped at 10,000 records per fetch.

Every original response payload stays archived in raw storage, while normalized rows expose typed values, original units, source identity, and available geometry without imputing missing entries. `retrieved_at` and `known_from` record local receipt time, separate from observation, acquisition, and forecast-valid timestamps; unknown historical publication instants remain null, and provider revision timestamps are preserved rather than treated as immutable first releases.

## Sources and query scope

| Source ID | Modes and retained fields | Supported filters |
| --- | --- | --- |
| `usgs_earthquakes` | USGS ComCat GeoJSON: magnitude and magnitude type, depth, coordinates, intensity/felt/tsunami/significance, and quality/revision metadata | `bbox=[west, south, east, north]`, paired `start`/`end`, magnitude and depth bounds, event type, sort, explicit `offset`/`limit` |
| `usgs_water` | OGC v1 `latest-continuous`, `continuous`, `daily`, `monitoring-locations`, and `time-series-metadata`: values, units, parameter/statistic codes, approval/qualifiers, station and geometry metadata | Native bbox, date, station, parameter, statistic, state, site-type, and time-series filters; sort and offset; max 1,000 features per page |
| `nasa_eonet` | Reported natural-event categories, source links, complete available geometry history, and magnitude metadata | `bbox`, category, source, status, `days` or paired dates, event limit, `geometry=all\|latest` |
| `noaa_ndbc` | `stations`, `observations`, and `history`: standard meteorological buoy and coastal station observations with provider column units | Up to 10 explicit stations; current-station `bbox`; annual `history` year with optional same-year date bounds; output limit |
| `noaa_nhc` | `current` active-storm inventory and advisory links; `history` retrospective HURDAT2 best tracks with wind radii | Basin, explicit storm ID, `bbox`, paired historical dates, output limit |
| `nws_alerts` | `active` and recent `history`: full alert text and instructions, classification, geocodes/zones, and available geometry | Native area, point `[latitude, longitude]`, zone, region, event/severity/urgency/certainty/status/message type, recent dates; local output limit and optional local geometry `bbox` |
| `nasa_firms` | MODIS, VIIRS, and Landsat area CSV hotspot detections: acquisition time, confidence, brightness, fire radiative power, scan/track, satellite/instrument metadata | Explicit sensor/product, `bbox`, `day_range=1..10`, optional historical start date, confidence/day-night/FRP filters, output limit |
| `open_meteo` | `forecast` and `archive`: configurable hourly and daily model variables plus unit, grid, and elevation metadata | Single point, up to 10 points, or a 2×2 / 3×3 `bbox` grid; dates or duration, documented hourly/daily variables, model selector, output limit |

Date parameters use `YYYY-MM-DD` and span at most 366 days unless the upstream API enforces a shorter window, with interval inclusivity defined by each provider. Output caps and upstream continuation links are surfaced via `provenance.has_more`; pagination links inside provider payloads stay archived as references and are never followed automatically, so a bounded query never claims a full global archive.

## Source details and domain boundaries

### Earthquakes and water (`usgs_earthquakes`, `usgs_water`)

The [USGS ComCat API](https://earthquake.usgs.gov/fdsnws/event/1/) serves a continuously revised catalog, meaning current magnitude, location, and `source_updated_at` values do not establish what an earlier historical model could have observed.

The `usgs_water` connector targets [USGS Water OGC v1](https://api.waterdata.usgs.gov/docs/ogcapi/) rather than the retired experimental labs Observations API. In `latest-continuous` mode, "latest" means the final reading recorded for a given series—which can be years old on a discontinued gauge—so always inspect `event_time`, approval status, and qualifiers. Numeric normalization preserves `raw_value` and `unit_of_measure`, daily records retain date precision, and station metadata rows never receive fabricated observation timestamps. An optional [free USGS/api.data.gov key](https://api.waterdata.usgs.gov/signup/) increases anonymous quotas and travels strictly in `X-Api-Key`; bounded anonymous fetches work without a key, subject to USGS's published response rate policy.

### Natural-event footprints (`nasa_eonet`)

[NASA EONET v3](https://eonet.gsfc.nasa.gov/docs/v3) aggregates reported events rather than surveying every physical hazard. Because EONET expects upper-left/lower-right bounding boxes, QuantLab2 translates the standard `[west, south, east, north]` input explicitly. Every geometry entry retains its index, timestamp, and magnitude units; polygon footprints remain polygons rather than being collapsed into synthetic centroids. Source dates may carry only day-level precision, and upstream third-party terms continue to apply.

### Buoy observations (`noaa_ndbc`)

[NDBC realtime access](https://www.ndbc.noaa.gov/faq/rt_data_access.shtml) provides roughly 45 days of provisional standard meteorological readings alongside an active-station XML index detailing current coordinates, station type, and ownership. Annual historical `.gz` archives are decompressed under explicit byte limits.

File headers define available variables and units: missing `MM` markers and field-specific numeric sentinels normalize to null, whereas calm wind (`0`) remains zero. Sensor coverage varies by buoy, and a missing station/year archive returns an error rather than a synthetic series. Because historical buoy rows inherit coordinates from the current station index without reconstructing historical buoy relocations, `bbox` filtering explicitly operates on that current-index location basis.

### Tropical cyclones (`noaa_nhc`)

[NHC data](https://www.nhc.noaa.gov/data/) exposes current active-storm JSON and versioned HURDAT2 archives. QuantLab2 resolves the HURDAT2 archive link from the official NHC data page and validates it against the published `/data/hurdat/` filename grammar rather than accepting caller-supplied URLs.

An empty active-storm list is stored cleanly as a valid no-storm result, and advisory or GIS file links inside active inventories are preserved as references without auto-fetching secondary assets. HURDAT2 is retrospective, revisable best-track reanalysis rather than an archive of real-time forecasts as issued. Wind speed is reported in knots, central pressure in hPa, and wind radii in nautical miles, with missing codes left null.

### Weather alerts (`nws_alerts`)

The [NWS alerts API](https://www.weather.gov/documentation/services-web-api) serves active products plus roughly the past seven days (older date requests are rejected). Requests identify QuantLab2 via `User-Agent`, with an optional application/contact override configurable in Setup.

Because the active-alerts endpoint offers no native row limit, QuantLab2 enforces bounded transport and local row caps—prefer native area, zone, or point filters to narrow downloads upstream. Local `bbox` filtering inspects available alert geometry only, counting alerts without polygons as excluded rather than inventing point locations. Unlike most feeds here, CAP `sent` provides an explicit publication timestamp and is stored as `available_at`, distinct from effective, onset, and expiry timestamps. Respect NWS guidance and do not poll more often than once every 30 seconds.

### Fire detections (`nasa_firms`)

The [NASA FIRMS area API](https://firms.modaps.eosdis.nasa.gov/api/area/) requires a [free MAP_KEY](https://firms.modaps.eosdis.nasa.gov/api/map_key/) configured as `map_key` in Connections or `NASA_FIRMS_MAP_KEY` in private setup. Because FIRMS embeds the key directly in the request URL path, the adapter scrubs the key from retained URLs, raw responses, normalized fields, and error messages, and never writes keys into catalogs, examples, or validation receipts.

NASA documents a quota of 5,000 transaction units per 10-minute window, with wide or multi-day queries consuming multiple units. Requests are constrained to a 10,000-square-degree `bbox`, `day_range=1..10`, standard byte/row caps, and product-specific near-real-time (NRT) or standard archive availability.

Thermal hotspots represent satellite pixel detections—not distinct fires or surveyed fire perimeters. Brightness temperature is stored in Kelvin and fire radiative power (FRP) in MW, with categorical and numeric confidence fields kept distinct. Acquisition time does not establish historical publication time, and orbital revisit gaps, cloud cover, and false detections remain material analytical limits.

### Forecasts and reanalysis (`open_meteo`)

Variable definitions, model coverage, and units follow the [Open-Meteo forecast documentation](https://open-meteo.com/en/docs) and [historical reanalysis documentation](https://open-meteo.com/en/docs/historical-weather-api). The free hosted endpoint is restricted to personal and non-commercial use under Open-Meteo's [terms](https://open-meteo.com/en/terms) and fair-use quotas; commercial deployments require an appropriate commercial plan or self-hosting.

Every returned series is aligned and validated against its UTC time axis with missing entries preserved as null. Forecast records carry `weather_kind=forecast` and historical archive records carry `weather_kind=reanalysis`; neither is relabeled as a ground-station observation. Forecast-valid timestamps, provider generation milliseconds, and local retrieval time do not document historical model issuance, and reanalysis histories vary by model and remain subject to delay or revision.

Passing a `bbox` constructs an explicit sparse 2×2 or 3×3 coordinate grid rather than dense areal raster coverage, retaining both requested and provider-snapped grid coordinates. Up to 40 documented variables may be selected per hourly or daily request; requesting an unsupported variable returns the provider's error instead of empty placeholder columns.

## Verification

Deterministic tests in `tests/test_environmental_data.py` exercise field preservation, unit handling, source-vs-receipt clocks, daily precision, missing sentinels, station and geometry filters, EONET bbox translation, HURDAT2 URL validation, bounded gzip decoding, malformed array/XML rejection, FIRMS key redaction, unknown-parameter rejection, and connector dispatch. These offline checks verify adapter invariants rather than live provider uptime.

Bounded development live receipts and sanitized counts/hashes reside under `build/environmental-live/`, where `final-verification.json` separates baseline live captures from subsequent schema-tightening runs without altering original fetch timestamps or module hashes. Schema discovery fixtures live separately under `build/environmental-discovery/`. An empty active-storm response from NHC is recorded honestly as empty, and mocked schema fixtures are never reported as live observations.
