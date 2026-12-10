# Shipping activity and return-alignment tutorial

This tutorial demonstrates point-in-time vintage alignment for port activity against subsequent transport-equity returns (for example, Port of Vancouver cargo calls paired with a rail or transport ETF). It serves as a clean methodology exercise rather than an established trading signal.

## 1. Run the synthetic vintage-alignment exercise

From the QuantLab2 directory with `quantlab-core.exe` built:

```powershell
python examples/shipping/run_shipping_tutorial.py --home "build/shipping-tutorial-state" --output "build/shipping-tutorial.json"
```

The script generates 48 synthetic periods with explicit observation, discovery, decision, and execution timestamps, selects only the shipping vintage known prior to each decision (explicitly rejecting later revisions), fits the C++20 `factor` model on the first 32 periods, verifies exact replay, and scores frozen coefficients on the final 16 periods without contacting external providers.

## 2. Collect real port activity from IMF PortWatch

1. Open **Sources**, select **IMF PortWatch daily port activity** (no API key needed), and run a bounded query such as Vancouver (`port1350`):

   ```json
   {"port_id": "port1350", "start": "2026-11-20", "end": "2026-11-27", "metric": "portcalls_cargo"}
   ```

2. Inspect the saved snapshot's dates, units, and coverage. Queries cover one port and up to 366 days, and import/export series represent modeled metric-tonne estimates rather than verified bills of lading.
3. Archive dated snapshots prospectively if you plan to run strict point-in-time tests: PortWatch leaves `available_at` unknown and stamps `known_from` at retrieval time, so downloading historical rows retroactively does not establish what was known on past dates.
4. Prepare two JSON files—archived shipping vintages (`date`, `known_from`, `value`) and non-overlapping return intervals (`decision_at`, `start_at`, `end_at`, `start_price`, `end_price` with explicit timezones)—and run:

   ```powershell
   python examples/shipping/run_shipping_tutorial.py --home "build/shipping-real-study" --output "build/shipping-real-study.json" --shipping-json shipping-vintages.json --intervals-json transport-return-intervals.json
   ```

The runner rejects decisions lacking a prior known vintage, future-known revisions, and overlapping return intervals.

## 3. Optional NOAA AccessAIS and Global Fishing Watch inputs

- **NOAA Marine Cadastre AIS:** Export a small coastal area and date window from [NOAA AccessAIS](https://coast.noaa.gov/accessais/) (updated quarterly; not a real-time global feed) and import via `{"mode": "csv_import", "csv_text": "..."}` with `MMSI,BaseDateTime,LAT,LON` and optional `SOG` (the `102.3` unavailable-speed sentinel maps cleanly to missing while preserving raw text). Imports accept up to 4 MiB and 10,000 rows and reject duplicate vessel/timestamp entries.
- **Global Fishing Watch:** Supports bounded vessel-identity search (`{"query": "7831410", "limit": 20}`, max 50 rows) using a personal free Bearer token stored in **Setup → Connections**. Check [GFW's license terms](https://globalfishingwatch.org/our-apis/documentation/docs/license-rate-limits) before commercial or trading-directed use and preserve `"Powered by Global Fishing Watch"` attribution.

References: [IMF PortWatch](https://portwatch.imf.org/pages/data-and-methodology), [IMF Terms](https://www.imf.org/en/About/copyright-and-terms), [NOAA AIS FAQ](https://coast.noaa.gov/data/marinecadastre/ais/faq.pdf), and [GFW Authentication](https://globalfishingwatch.org/our-apis/documentation/docs/authentication).
