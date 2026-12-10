# Flight and air-transport data

Five aviation and transportation connectors live in the Catalog under **F: satellite, weather, mobility and transport**. Connect each source before fetching so QuantLab2 records your research, storage, and display preferences. Every public mode documented below works without an API key.

## Connectors and boundaries

| Source ID | Returned data | Geography | Key boundary |
| --- | --- | --- | --- |
| `adsb_lol` | Current aircraft positions, callsigns, altitude, speed, and track | Worldwide within receiver coverage | Transponders and ground receivers are incomplete; a snapshot count is never a total count of flights, passengers, or freight |
| `opensky` | Current ADS-B state vectors | Worldwide within receiver coverage | Anonymous snapshots work without credentials; an optional OAuth client pair adds quota and recent-history access, while OpenSky's operational and commercial use restrictions remain separate |
| `faa_nas_status` | Reported airport closures, ground stops, delay programs, and NAS disruptions | United States | Notices can target specific aircraft or operations; an unlisted airport is not guaranteed delay-free |
| `aviation_weather` | METAR weather observations and TAF terminal forecasts | Selected airports worldwide, including Canada | Forecast issuance and validity intervals stay distinct from observed METAR weather |
| `bts_transportation` | Historical aggregate airline traffic, air-cargo revenue ton-miles, rail, truck, border-crossing, and related transport statistics | United States and series-specific geography | Latest revised monthly or quarterly statistics with reporting lag—not per-flight manifests or archived release vintages |

The data catalog links current documentation and terms for each upstream provider. Note in particular that `adsb.lol` publishes under **ODbL-1.0** (with attribution and database share-alike conditions), while **OpenSky** maintains separate restrictions on operational and commercial use that API credentials alone do not waive.

## Fetching data

Run fetches from each connector's Fetch panel or from the CLI after connecting via `python -m quantlab connect SOURCE_ID`:

```powershell
# Aircraft near the New York area (coordinates and radius in nautical miles).
python -m quantlab fetch adsb_lol --params '{"latitude":40.7,"longitude":-74,"radius_nm":25,"limit":100}'

# Anonymous current ADS-B states within a small longitude/latitude box.
python -m quantlab fetch opensky --params '{"bbox":[-75,40,-73,41],"limit":100}'

# US airport disruption snapshot (optional "airports" filters exact FAA/IATA codes).
python -m quantlab fetch faa_nas_status --params '{"limit":100}'

# Observed METAR and forecast TAF weather at JFK and Toronto Pearson.
python -m quantlab fetch aviation_weather --params '{"mode":"metar","stations":["KJFK","CYYZ"],"hours":2,"limit":100}'
python -m quantlab fetch aviation_weather --params '{"mode":"taf","stations":["KJFK","CYYZ"],"limit":100}'

# Discover official BTS statistical series IDs, labels, and descriptions.
python -m quantlab fetch bts_transportation --params '{"mode":"series"}'

# Twelve monthly periods of passenger traffic and domestic/international cargo.
python -m quantlab fetch bts_transportation --params '{"start":"2025-01-01","end":"2025-12-31","limit":12}'
```

For `bts_transportation`, `limit` counts source reporting periods—each period produces one normalized row per selected series. You can select up to 10 numeric fields discovered via `mode=series`; omitting `series` defaults to total non-seasonally-adjusted airline traffic alongside domestic and international air-cargo revenue ton-miles. If a date range exceeds `limit`, the fetch fails explicitly so a truncated series cannot pass as complete history.

Selecting specific BTS series:

```json
{
  "mode": "observations",
  "series": ["system_use_freight_rail", "u_s_canada_incoming_truck_crossings"],
  "start": "2025-01-01",
  "end": "2025-12-31",
  "limit": 12
}
```

QuantLab2 preserves each series' native scale, seasonal adjustment, official label, and description while setting undocumented units and missing observations to null. It never estimates passenger counts from aircraft snapshots or fills unreleased reporting periods with zero.

## Clocks and stored provenance

Every successful fetch persists normalized rows, the exact raw payload, local retrieval time, request parameters, adapter hashes, and content hashes—always stripping credentials from stored artifacts:

- **ADS-B (`adsb_lol`, `opensky`):** Aircraft position time, last-contact time, and provider response time remain separate fields. For `adsb_lol`, position time is computed as provider response time minus the reported position age.
- **FAA NAS (`faa_nas_status`):** The feed-update timestamp dates the snapshot itself. Start or reopen strings that omit a calendar year remain raw text without invented dates, and a zero-event feed stores cleanly as an explicit empty snapshot.
- **Aviation Weather (`aviation_weather`):** METAR observation, report, and receipt clocks remain separate, as do TAF issuance and forecast-validity windows.
- **BTS (`bts_transportation`):** Dates identify statistical reporting periods; latest revised values do not reconstruct what was publicly released on an earlier date.

Across all five connectors, `available_at` stays null and `known_from` records local retrieval. That supports prospective live collection, but does not fabricate a historical point-in-time archive. Point-in-time backtesting tools exclude rows with unknown availability—never relabel observation or period dates as publication timestamps to force a backtest to execute.

## Validation

Unit test suites in `tests/test_flight_data.py` and `tests/test_free_geospatial_data.py` verify typed schemas, unit conversions, clock separation, missing sentinels, duplicate handling, source filters, bounds, credential redaction, XML entity rejection, and both anonymous and OAuth OpenSky flows.

Local live capture evidence written to ignored `build/free-flight-live.json` verifies `Service.fetch` ingestion and immutable storage for aircraft positions, FAA disruptions, METAR/TAF bulletins, and a 12-period BTS pull. Passing samples validate only those specific requests, not global coverage, continuous uptime, passenger completeness, or historical publication vintages.

### Authenticated OpenSky validation

On 2026-12-08, the `opensky` adapter exchanged a downloaded OAuth client pair and stored a five-row Toronto-area snapshot. The [sanitized validation receipt](evidence/opensky-validation.json) records query bounds and content hashes without credentials or aircraft records. OpenSky's Trino historical archive is a separate service requiring independent approval, and this REST check does not establish Trino access.
