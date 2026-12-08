# Flight and air-transport data

These connectors are available in Sources, under F: satellite, weather, mobility and transport. Connect each source before fetching; the setup records your research, storage and display choices. The public modes below need no API key.

| Source ID | Data | Geography | Important boundary |
|---|---|---|---|
| `adsb_lol` | Current aircraft positions, callsigns, altitude, speed and track | Worldwide within receiver coverage | Aircraft transmissions and receivers are incomplete. A snapshot count is not a count of total flights, passengers or freight. |
| `opensky` | Current ADS-B state vectors | Worldwide within receiver coverage | Anonymous current states work without credentials. An optional complete OAuth client pair adds quota and recent-history access; provider operational/commercial use restrictions remain separate. |
| `faa_nas_status` | Reported airport closures, ground stops, delay programs and other disruptions | United States | Some notices apply only to particular aircraft or operations. Missing airports are not established to be delay-free. |
| `aviation_weather` | METAR observations and TAF forecasts | Selected airports worldwide, including Canada | Forecast issue and validity times must remain distinct from observed weather. |
| `bts_transportation` | Historical aggregate airline traffic, air-cargo revenue ton-miles, rail, truck, border and other transport series | United States / series-specific geography | Latest revised monthly or quarterly statistics, with reporting lag; not per-flight manifests or archived publication vintages. |

The catalog links the current provider documentation and terms. adsb.lol publishes under ODbL-1.0, including applicable attribution and database-sharing conditions. OpenSky has separate restrictions for operational and commercial use; access credentials do not establish those rights.

## Fetching data

Use the source's Fetch control and enter the parameters below. The same operations are available from the terminal after `python -m quantlab connect SOURCE_ID`.

```powershell
# Aircraft near the New York area: coordinates and radius in nautical miles.
python -m quantlab fetch adsb_lol --params '{"latitude":40.7,"longitude":-74,"radius_nm":25,"limit":100}'

# Anonymous current states in a small longitude/latitude box.
python -m quantlab fetch opensky --params '{"bbox":[-75,40,-73,41],"limit":100}'

# US airport disruption snapshot. Optional airports uses exact FAA/IATA codes.
python -m quantlab fetch faa_nas_status --params '{"limit":100}'

# Observed and forecast weather at JFK and Toronto Pearson.
python -m quantlab fetch aviation_weather --params '{"mode":"metar","stations":["KJFK","CYYZ"],"hours":2,"limit":100}'
python -m quantlab fetch aviation_weather --params '{"mode":"taf","stations":["KJFK","CYYZ"],"limit":100}'

# Discover official statistical series identifiers, labels and descriptions.
python -m quantlab fetch bts_transportation --params '{"mode":"series"}'

# Twelve monthly periods of passenger traffic and domestic/international cargo.
python -m quantlab fetch bts_transportation --params '{"start":"2025-01-01","end":"2025-12-31","limit":12}'
```

BTS `limit` counts source periods; each period produces one observation per selected series. Select up to ten numeric fields returned by `mode=series`. The default selects total non-seasonally-adjusted airline traffic and domestic/international air-cargo revenue ton-miles. A request that exceeds its period limit fails explicitly so a truncated history cannot pass as complete.

To select a different series:

```json
{
  "mode": "observations",
  "series": ["system_use_freight_rail", "u_s_canada_incoming_truck_crossings"],
  "start": "2025-01-01",
  "end": "2025-12-31",
  "limit": 12
}
```

Preserve each source series' scale and seasonal adjustment. The adapter retains official labels and descriptions, sets undocumented units to null, and leaves missing values null. It does not infer passengers from an aircraft count or replace unreleased statistical periods with zero.

## Source clocks and stored evidence

Every successful ingestion retains normalized observations, the raw response, retrieval time, source parameters, adapter hashes and content hashes. Credentials are excluded from these snapshots.

- Aircraft position, last-contact and provider-response clocks remain separate. For adsb.lol, position time is derived from the provider response time minus its reported position age.
- FAA's feed-update clock describes the snapshot. Start/reopen strings that omit a year remain text; the adapter does not invent dates. A zero-event summary preserves a meaningful empty status response.
- METAR observation, report and provider-receipt times remain separate. TAF issuance and forecast validity are separate fields.
- BTS dates describe reporting periods. Current revised values do not establish what a researcher could have known at an earlier historical date.

These modes leave `available_at` unknown. `known_from` records local retrieval, which supports prospective collection but does not create a historical publication archive. Unknown availability is excluded by historical point-in-time tools. Do not relabel observation dates as release times to force a backtest to run.

## Validation scope

`tests/test_flight_data.py` exercises typed schemas, unit conversion, clock separation, missing values, duplicate observations, source filters, bounds, credential redaction and XML entity rejection. `tests/test_free_geospatial_data.py` covers both anonymous and OAuth OpenSky behavior.

Local live evidence is written to ignored `build/free-flight-live.json`. It verifies normal `Service.fetch` ingestion and immutable storage for aircraft positions, FAA disruptions, both weather products and a twelve-period BTS sample. A passing sample establishes that request only; it does not establish complete geography, continuous uptime, passenger coverage or publication history.

## Authenticated OpenSky validation

On 2026-12-08 the connector exchanged a downloaded OAuth client pair and retained a five-row Toronto-area snapshot. The [sanitized validation receipt](evidence/opensky-validation.json) contains hashes and query bounds, without credentials or aircraft rows. Trino is a separate historical database with separate approval; this REST test does not establish Trino access.
