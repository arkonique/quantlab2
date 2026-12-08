# Shipping activity and subsequent returns

Hypothesis to investigate: port activity known before a trading decision helps
explain the next session's transport-equity return. Vancouver activity and a
Canadian rail stock or transport ETF are possible study inputs. This example
does not supply a stock recommendation or an established trading signal.

## Run the complete synthetic exercise

From the QuantLab2 folder, with the C++ engine built:

```powershell
python examples/shipping/run_shipping_tutorial.py --home "build/shipping-tutorial-state" --output "build/shipping-tutorial.json"
```

The script creates 48 synthetic periods with explicit observation, discovery,
decision and execution timestamps. It selects only the shipping vintage known
before each decision, including a test that excludes a later revision. It fits
the native C++ **factor** model on the first 32 periods, replays its saved
calculation and scores the frozen coefficients on the last 16. The JSON report
retains all inputs and timing pairs. It makes no provider requests or orders.
The synthetic relationship is deliberately constructed; it is not market
evidence. Choose a new output filename when rerunning.

## Obtain actual free port activity

1. In **Data**, configure **IMF PortWatch daily port activity**. No key is needed.
2. Use this small request. `port1350` is Vancouver:

   ```json
   {"port_id":"port1350","start":"2026-11-20","end":"2026-11-27","metric":"portcalls_cargo"}
   ```

3. Inspect the saved snapshot, its source, dates and units. Other supported
   metrics include container/dry-bulk/tanker calls and import/export estimates.
   Import/export values are estimated metric tonnes, rather than bills of lading
   or confirmed individual shipments. Queries cover one port and at most 366 days.
4. Start collecting dated snapshots for prospective decisions. The adapter leaves
   `available_at` unknown and sets `known_from` to retrieval. Fetching old rows
   today does not show what a trader knew on those old dates. No historical
   publication lag is invented.
5. Export archived shipping rows with `date`, `known_from` and `value`. Prepare
   nonoverlapping return intervals with `decision_at`, `start_at`, `end_at`,
   `start_price` and `end_price`, all timestamps carrying their timezone. Use
   consistently adjusted prices, the actual trading calendar and your chosen
   product's executable currency/contract convention.
6. Run the same workflow with those two JSON files:

   ```powershell
   python examples/shipping/run_shipping_tutorial.py --home "build/shipping-real-study" --output "build/shipping-real-study.json" --shipping-json shipping-vintages.json --intervals-json transport-return-intervals.json
   ```

The alignment rejects decisions for which no shipping observation was yet known,
future-known vintages and overlapping execution intervals. Rejecting a current
history download as a past signal is expected. The regression is an association
test with IID error estimates; test stability, dependent errors, controls and
out-of-sample execution costs before considering any trading rule.

## Original NOAA AIS source

[NOAA AccessAIS](https://coast.noaa.gov/accessais/) exports US-coastal vessel
positions. Select a small area and date range in NOAA's interface. Its order may
take time; national bulk days can be too large for the workstation import.
NOAA adds archive records quarterly. This is not a realtime global AIS feed.

Configure **NOAA Marine Cadastre AIS** and submit
`{"mode":"csv_import","csv_text":"<complete CSV text>"}`. The CSV must have
`MMSI,BaseDateTime,LAT,LON` (or AccessAIS's lower-case/underscore coordinate names)
and may include `SOG`. Its `102.3` unavailable-speed sentinel becomes missing,
with the raw value retained. The importer accepts at most
4 MiB and 10,000 rows, validates positions and UTC timestamps, and rejects
duplicate vessel/timestamp rows. A header alone is not a dataset. This local
import does not verify that the file came from NOAA and does not infer port
calls or cargo quantities. Its `known_from` is the import time.

## Global Fishing Watch

The native adapter supports one bounded **current vessel-identity search**:
`{"query":"7831410","limit":20}`. Register for your own free token and enter
it in the masked `api_key` connection field. The token is sent only in an
Authorization Bearer header. Search returns at most 50 records; it does not
download complete tracks, all fishing events or the global fleet.

GFW's [license](https://globalfishingwatch.org/our-apis/documentation/docs/license-rate-limits)
permits eligible noncommercial use. API access does not establish permission
for trading or profit-directed use. Attribution is retained as “Powered by
Global Fishing Watch.” Token access and the permitted research scope must be
established before a live query; fixture checks alone do not validate an account.

Sources: [IMF PortWatch methodology](https://portwatch.imf.org/pages/data-and-methodology),
[official IMF-owned service](https://services9.arcgis.com/weJ1QsnbMYJlCHdG/ArcGIS/rest/services/Daily_Ports_Data/FeatureServer/0),
[IMF data terms](https://www.imf.org/en/About/copyright-and-terms),
[NOAA AccessAIS](https://coast.noaa.gov/accessais/),
[NOAA AIS field/coverage FAQ](https://coast.noaa.gov/data/marinecadastre/ais/faq.pdf),
[GFW authentication](https://globalfishingwatch.org/our-apis/documentation/docs/authentication).
