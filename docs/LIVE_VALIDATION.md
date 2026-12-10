# Live API and Model Validation (December 2026 Snapshot)

> **Historical validation snapshot:** This report records the dated live-provider, numerical-reference, and Deribit option-calibration checks executed on **December 5–7, 2026** across the 90 catalog entries audited at that release milestone. Several sources listed as `not_implemented` in this December 5 snapshot (such as `yahoo_finance`, `stooq`, `finra`, `opensky`, `copernicus`, `world_monitor`, and `osiris_ai`) were subsequently implemented as the working catalog grew to **140 entries** in QuantLab2 v2.11.1. See [DATA_SOURCE_COVERAGE.md](DATA_SOURCE_COVERAGE.md) and [SOURCE_IMPLEMENTATION_AUDIT.md](SOURCE_IMPLEMENTATION_AUDIT.md) for the current 140-entry dispatch inventory, and `docs/evidence/` for later per-adapter live receipts.

Each row below represents an observed run from that Windows installation. A `passed` explicit check means its bounded test query fetched and normalized cleanly, whereas `data_ingested` identifies a previously retained download verified offline with its original receipt timestamp rather than a fresh probe. Earlier explicit checks stay visible in their own columns, and a newer failure is never masked by an older pass. None of these dated observations guarantees current vendor uptime, every endpoint mode, verified historical publication clocks, your account tier, or a production SLA.

## Provider observations (December 5–7, 2026)

| State | Count |
| --- | ---: |
| blocked configuration | 1 |
| blocked credentials | 11 |
| data ingested | 1 |
| failed | 2 |
| not implemented | 34 |
| passed | 41 |

| Provider | Latest observation | Rows | Observed at | Basis | Last explicit check | Checked at |
| --- | --- | ---: | --- | --- | --- | --- |
| `airbus` | not_implemented |  | 2026-12-05T18:57:37.431919+00:00 | explicit_provider_check | not_implemented | 2026-12-05T18:57:37.431919+00:00 |
| `alfred` | passed | 100 | 2026-12-05T19:18:46.085384+00:00 | explicit_provider_check | passed | 2026-12-05T19:18:46.085384+00:00 |
| `alpaca` | blocked_credentials |  | 2026-12-05T18:57:35.404890+00:00 | explicit_provider_check | blocked_credentials | 2026-12-05T18:57:35.404890+00:00 |
| `alpha_vantage` | data_ingested | 100 | 2026-12-07T00:58:14.631291Z | verified_retained_ingestion | blocked_credentials | 2026-12-05T18:57:35.404886+00:00 |
| `aqr` | not_implemented |  | 2026-12-05T18:57:37.431867+00:00 | explicit_provider_check | not_implemented | 2026-12-05T18:57:37.431867+00:00 |
| `bank_of_canada` | passed | 60 | 2026-12-05T18:57:34.588204+00:00 | explicit_provider_check | passed | 2026-12-05T18:57:34.588204+00:00 |
| `bea` | passed | 100 | 2026-12-05T20:01:17.532319+00:00 | explicit_provider_check | passed | 2026-12-05T20:01:17.532319+00:00 |
| `binance` | passed | 99 | 2026-12-05T18:57:35.349035+00:00 | explicit_provider_check | passed | 2026-12-05T18:57:35.349035+00:00 |
| `bis_nziona` | passed | 20 | 2026-12-07T08:20:57.412225+00:00 | explicit_provider_check | passed | 2026-12-07T08:20:57.412225+00:00 |
| `bls` | passed | 22 | 2026-12-05T18:57:35.451696+00:00 | explicit_provider_check | passed | 2026-12-05T18:57:35.451696+00:00 |
| `bluesky` | passed | 50 | 2026-12-07T08:20:57.199781+00:00 | explicit_provider_check | passed | 2026-12-07T08:20:57.199781+00:00 |
| `boc_corra` | passed | 169 | 2026-12-06T21:57:13.257186+00:00 | explicit_provider_check | passed | 2026-12-06T21:57:13.257186+00:00 |
| `boc_corra_index` | passed | 24 | 2026-12-06T21:49:43.057166+00:00 | explicit_provider_check | passed | 2026-12-06T21:49:43.057166+00:00 |
| `boe_ois_curve` | passed | 50 | 2026-12-06T23:26:18.114559+00:00 | explicit_provider_check | passed | 2026-12-06T23:26:18.114559+00:00 |
| `boe_sonia` | passed | 23 | 2026-12-06T21:49:44.038404+00:00 | explicit_provider_check | passed | 2026-12-06T21:49:44.038404+00:00 |
| `boj_tona` | passed | 21 | 2026-12-06T21:49:44.829179+00:00 | explicit_provider_check | passed | 2026-12-06T21:49:44.829179+00:00 |
| `broker_apis` | not_implemented |  | 2026-12-05T18:57:37.431903+00:00 | explicit_provider_check | not_implemented | 2026-12-05T18:57:37.431903+00:00 |
| `canadabuys` | not_implemented |  | 2026-12-05T18:57:37.431897+00:00 | explicit_provider_check | not_implemented | 2026-12-05T18:57:37.431897+00:00 |
| `census` | passed | 52 | 2026-12-05T20:01:17.532500+00:00 | explicit_provider_check | passed | 2026-12-05T20:01:17.532500+00:00 |
| `cftc` | passed | 100 | 2026-12-05T18:57:35.744092+00:00 | explicit_provider_check | passed | 2026-12-05T18:57:35.744092+00:00 |
| `clinicaltrials` | passed | 50 | 2026-12-05T18:57:36.596572+00:00 | explicit_provider_check | passed | 2026-12-05T18:57:36.596572+00:00 |
| `coinbase` | passed | 350 | 2026-12-05T18:57:34.589138+00:00 | explicit_provider_check | passed | 2026-12-05T18:57:34.589138+00:00 |
| `consumer_edge` | not_implemented |  | 2026-12-05T18:57:37.431929+00:00 | explicit_provider_check | not_implemented | 2026-12-05T18:57:37.431929+00:00 |
| `copernicus` | not_implemented |  | 2026-12-05T18:57:37.431884+00:00 | explicit_provider_check | not_implemented | 2026-12-05T18:57:37.431884+00:00 |
| `crucix_live` | not_implemented |  | 2026-12-05T18:57:37.431934+00:00 | explicit_provider_check | not_implemented | 2026-12-05T18:57:37.431934+00:00 |
| `custom_rest` | blocked_configuration |  | 2026-12-05T20:43:33.546206+00:00 | explicit_provider_check | blocked_configuration | 2026-12-05T20:43:33.546206+00:00 |
| `dbnomics_aonia` | passed | 25 | 2026-12-07T08:20:57.422821+00:00 | explicit_provider_check | passed | 2026-12-07T08:20:57.422821+00:00 |
| `defillama` | passed | 3357 | 2026-12-05T18:57:35.372217+00:00 | explicit_provider_check | passed | 2026-12-05T18:57:35.372217+00:00 |
| `deribit_options` | passed | 1246 | 2026-12-05T20:01:40.227709+00:00 | explicit_provider_check | passed | 2026-12-05T20:01:40.227709+00:00 |
| `earnings_calendar` | not_implemented |  | 2026-12-05T18:57:37.431906+00:00 | explicit_provider_check | not_implemented | 2026-12-05T18:57:37.431906+00:00 |
| `ecb` | passed | 100 | 2026-12-05T19:16:39.267778+00:00 | explicit_provider_check | passed | 2026-12-05T19:16:39.267778+00:00 |
| `ecb_estr` | passed | 24 | 2026-12-06T21:49:43.057302+00:00 | explicit_provider_check | passed | 2026-12-06T21:49:43.057302+00:00 |
| `eia` | blocked_credentials |  | 2026-12-05T18:57:35.744072+00:00 | explicit_provider_check | blocked_credentials | 2026-12-05T18:57:35.744072+00:00 |
| `eris_sofr` | passed | 21113 | 2026-12-06T18:00:58.910561+00:00 | explicit_provider_check | passed | 2026-12-06T18:00:58.910561+00:00 |
| `eurex_curves` | passed | 22333 | 2026-12-06T23:26:09.679509+00:00 | explicit_provider_check | passed | 2026-12-06T23:26:09.679509+00:00 |
| `federal_register` | passed | 50 | 2026-12-05T18:57:36.698241+00:00 | explicit_provider_check | passed | 2026-12-05T18:57:36.698241+00:00 |
| `finnhub` | blocked_credentials |  | 2026-12-05T18:57:35.451688+00:00 | explicit_provider_check | blocked_credentials | 2026-12-05T18:57:35.451688+00:00 |
| `finra` | not_implemented |  | 2026-12-05T18:57:37.431873+00:00 | explicit_provider_check | not_implemented | 2026-12-05T18:57:37.431873+00:00 |
| `fred` | passed | 100 | 2026-12-05T19:18:46.085217+00:00 | explicit_provider_check | passed | 2026-12-05T19:18:46.085217+00:00 |
| `gdelt` | passed | 32 | 2026-12-05T20:46:01.699272+00:00 | explicit_provider_check | passed | 2026-12-05T20:46:01.699272+00:00 |
| `github` | passed | 30 | 2026-12-05T18:57:35.980330+00:00 | explicit_provider_check | passed | 2026-12-05T18:57:35.980330+00:00 |
| `global_fishing_watch` | not_implemented |  | 2026-12-05T18:57:37.431921+00:00 | explicit_provider_check | not_implemented | 2026-12-05T18:57:37.431921+00:00 |
| `google_trends` | not_implemented |  | 2026-12-05T18:57:37.431942+00:00 | explicit_provider_check | not_implemented | 2026-12-05T18:57:37.431942+00:00 |
| `ibkr_gateway` | passed | 4 | 2026-12-07T16:11:29.493638+00:00 | explicit_provider_check | passed | 2026-12-07T16:11:29.493638+00:00 |
| `indeed_hiring_lab` | not_implemented |  | 2026-12-05T18:57:37.431879+00:00 | explicit_provider_check | not_implemented | 2026-12-05T18:57:37.431879+00:00 |
| `issuer_ir` | not_implemented |  | 2026-12-05T18:57:37.431864+00:00 | explicit_provider_check | not_implemented | 2026-12-05T18:57:37.431864+00:00 |
| `issuer_rss` | not_implemented |  | 2026-12-05T18:57:37.431876+00:00 | explicit_provider_check | not_implemented | 2026-12-05T18:57:37.431876+00:00 |
| `kraken` | passed | 720 | 2026-12-05T18:57:34.589085+00:00 | explicit_provider_check | passed | 2026-12-05T18:57:34.589085+00:00 |
| `landsat` | not_implemented |  | 2026-12-05T18:57:37.431887+00:00 | explicit_provider_check | not_implemented | 2026-12-05T18:57:37.431887+00:00 |
| `marine_cadastre` | not_implemented |  | 2026-12-05T18:57:37.431895+00:00 | explicit_provider_check | not_implemented | 2026-12-05T18:57:37.431895+00:00 |
| `massive` | blocked_credentials |  | 2026-12-05T18:57:35.404898+00:00 | explicit_provider_check | blocked_credentials | 2026-12-05T18:57:35.404898+00:00 |
| `maxar` | not_implemented |  | 2026-12-05T18:57:37.431917+00:00 | explicit_provider_check | not_implemented | 2026-12-05T18:57:37.431917+00:00 |
| `municipal_open_data` | not_implemented |  | 2026-12-05T18:57:37.431892+00:00 | explicit_provider_check | not_implemented | 2026-12-05T18:57:37.431892+00:00 |
| `nasa_earthdata` | not_implemented |  | 2026-12-05T18:57:37.431890+00:00 | explicit_provider_check | not_implemented | 2026-12-05T18:57:37.431890+00:00 |
| `nasdaq_data_link` | blocked_credentials |  | 2026-12-05T18:57:35.404904+00:00 | explicit_provider_check | blocked_credentials | 2026-12-05T18:57:35.404904+00:00 |
| `nasdaq_symbols` | passed | 13308 | 2026-12-05T19:06:19.680584+00:00 | explicit_provider_check | passed | 2026-12-05T19:06:19.680584+00:00 |
| `noaa` | blocked_credentials |  | 2026-12-05T18:57:37.078625+00:00 | explicit_provider_check | blocked_credentials | 2026-12-05T18:57:37.078625+00:00 |
| `npm` | passed | 1 | 2026-12-05T18:57:36.273841+00:00 | explicit_provider_check | passed | 2026-12-05T18:57:36.273841+00:00 |
| `nyfed_rates` | passed | 30 | 2026-12-05T19:05:52.696445+00:00 | explicit_provider_check | passed | 2026-12-05T19:05:52.696445+00:00 |
| `nyfed_sofr_fixings` | passed | 22 | 2026-12-06T18:00:58.910760+00:00 | explicit_provider_check | passed | 2026-12-06T18:00:58.910760+00:00 |
| `nyfed_sofr_index` | passed | 23 | 2026-12-06T18:00:58.910941+00:00 | explicit_provider_check | passed | 2026-12-06T18:00:58.910941+00:00 |
| `occ` | not_implemented |  | 2026-12-05T18:57:37.431870+00:00 | explicit_provider_check | not_implemented | 2026-12-05T18:57:37.431870+00:00 |
| `ontario_511` | blocked_credentials |  | 2026-12-05T18:57:37.431834+00:00 | explicit_provider_check | blocked_credentials | 2026-12-05T18:57:37.431834+00:00 |
| `openfda` | blocked_credentials |  | 2026-12-05T18:57:36.698231+00:00 | explicit_provider_check | blocked_credentials | 2026-12-05T18:57:36.698231+00:00 |
| `openfigi` | passed | 74 | 2026-12-05T18:57:35.404906+00:00 | explicit_provider_check | passed | 2026-12-05T18:57:35.404906+00:00 |
| `opensky` | not_implemented |  | 2026-12-05T18:57:37.431924+00:00 | explicit_provider_check | not_implemented | 2026-12-05T18:57:37.431924+00:00 |
| `osiris_ai` | not_implemented |  | 2026-12-05T18:57:37.431940+00:00 | explicit_provider_check | not_implemented | 2026-12-05T18:57:37.431940+00:00 |
| `placer_ai` | not_implemented |  | 2026-12-05T18:57:37.431926+00:00 | explicit_provider_check | not_implemented | 2026-12-05T18:57:37.431926+00:00 |
| `planet` | not_implemented |  | 2026-12-05T18:57:37.431914+00:00 | explicit_provider_check | not_implemented | 2026-12-05T18:57:37.431914+00:00 |
| `product_reviews` | not_implemented |  | 2026-12-05T18:57:37.431881+00:00 | explicit_provider_check | not_implemented | 2026-12-05T18:57:37.431881+00:00 |
| `rba_aonia` | failed |  | 2026-12-07T08:20:57.199959+00:00 | explicit_provider_check | failed | 2026-12-07T08:20:57.199959+00:00 |
| `rbnz_nziona` | failed |  | 2026-12-07T08:20:57.200120+00:00 | explicit_provider_check | failed | 2026-12-07T08:20:57.200120+00:00 |
| `reddit` | not_implemented |  | 2026-12-05T18:57:37.431909+00:00 | explicit_provider_check | not_implemented | 2026-12-05T18:57:37.431909+00:00 |
| `sec_archive` | not_implemented |  | 2026-12-05T18:57:37.431858+00:00 | explicit_provider_check | not_implemented | 2026-12-05T18:57:37.431858+00:00 |
| `sec_companyfacts` | passed | 148 | 2026-12-05T20:01:40.228015+00:00 | explicit_provider_check | passed | 2026-12-05T20:01:40.228015+00:00 |
| `sec_edgar` | passed | 1001 | 2026-12-05T19:58:30.886960+00:00 | explicit_provider_check | passed | 2026-12-05T19:58:30.886960+00:00 |
| `sedar_plus` | not_implemented |  | 2026-12-05T18:57:37.431862+00:00 | explicit_provider_check | not_implemented | 2026-12-05T18:57:37.431862+00:00 |
| `similarweb` | not_implemented |  | 2026-12-05T18:57:37.431931+00:00 | explicit_provider_check | not_implemented | 2026-12-05T18:57:37.431931+00:00 |
| `snb_saron` | passed | 10 | 2026-12-06T23:26:05.201829+00:00 | explicit_provider_check | passed | 2026-12-06T23:26:05.201829+00:00 |
| `stooq` | not_implemented |  | 2026-12-05T18:57:37.431855+00:00 | explicit_provider_check | not_implemented | 2026-12-05T18:57:37.431855+00:00 |
| `tfl` | passed | 113 | 2026-12-05T18:57:37.078634+00:00 | explicit_provider_check | passed | 2026-12-05T18:57:37.078634+00:00 |
| `tiingo` | blocked_credentials |  | 2026-12-05T18:57:35.404894+00:00 | explicit_provider_check | blocked_credentials | 2026-12-05T18:57:35.404894+00:00 |
| `twelve_data` | blocked_credentials |  | 2026-12-05T18:57:35.404901+00:00 | explicit_provider_check | blocked_credentials | 2026-12-05T18:57:35.404901+00:00 |
| `usaspending` | passed | 50 | 2026-12-05T18:57:36.798827+00:00 | explicit_provider_check | passed | 2026-12-05T18:57:36.798827+00:00 |
| `usda_nass` | blocked_credentials |  | 2026-12-05T18:57:35.744085+00:00 | explicit_provider_check | blocked_credentials | 2026-12-05T18:57:35.744085+00:00 |
| `uspto` | not_implemented |  | 2026-12-05T18:57:37.431900+00:00 | explicit_provider_check | not_implemented | 2026-12-05T18:57:37.431900+00:00 |
| `world_bank` | passed | 66 | 2026-12-05T18:57:34.588594+00:00 | explicit_provider_check | passed | 2026-12-05T18:57:34.588594+00:00 |
| `world_monitor` | not_implemented |  | 2026-12-05T18:57:37.431937+00:00 | explicit_provider_check | not_implemented | 2026-12-05T18:57:37.431937+00:00 |
| `x_api` | not_implemented |  | 2026-12-05T18:57:37.431911+00:00 | explicit_provider_check | not_implemented | 2026-12-05T18:57:37.431911+00:00 |
| `yahoo_finance` | not_implemented |  | 2026-12-05T18:57:37.431851+00:00 | explicit_provider_check | not_implemented | 2026-12-05T18:57:37.431851+00:00 |

## Independent numerical evidence

Cross-validation against QuantLib 1.44 and NumPy/SciPy passed **6,901 checks** against the benchmarked C++ compute engine binary; see [reference evidence](evidence/reference-validation.json).

## Current-chain option calibration

| Model | Expiries | Accepted | Train spread RMSE | Holdout spread RMSE | Exact replay |
| --- | --- | --- | ---: | ---: | --- |
| `sabr_calibrate` | 2026-12-18 | True | 1.671515 | 1.573952 | True |
| `sabr_calibrate` | 2026-12-25 | True | 1.714069 | 1.310785 | True |
| `sabr_calibrate` | 2027-01-29 | True | 1.964676 | 1.945485 | True |
| `sabr_calibrate` | 2027-02-26 | True | 1.683456 | 1.412202 | True |
| `sabr_calibrate` | 2027-03-26 | True | 1.187120 | 1.038800 | True |
| `sabr_calibrate` | 2027-06-25 | True | 0.617601 | 0.407662 | True |
| `sabr_calibrate` | 2027-09-24 | True | 0.330607 | 0.272720 | True |
| `heston_calibrate` | 2026-12-25, 2027-02-26, 2027-06-25 | False | 2.070079 | 1.914964 | True |

Acceptance requires RMSE ≤ 2 in half-spread units across both training and holdout quotes alongside optimization, pricing, and strike-grid arbitrage checks (saved inside each experiment receipt). Passing the gate does not imply that every individual fitted price falls inside its bid-ask spread, nor does a live single-venue inverse crypto option chain substitute for historical OPRA data. Rejected calibrations—such as the multi-expiry Heston run above—stay transparently visible and block downstream accepted pipelines.

## External blockers and security hygiene

Interactive Brokers (`ibkr_gateway`) requires a locally running, authenticated Client Portal Gateway, OS TLS trust or a verified certificate pin, and active brokerage market-data entitlements ([IBKR.md](IBKR.md)); there is no retail API-key-only flow or order submission route. Providers marked `blocked_credentials` simply lacked configured keys at check time (no commercial subscriptions were purchased for this check), `custom_rest` requires an explicit user-supplied endpoint and mapping, and unimplemented catalog entries represent documented integration gaps rather than connected products.

Historical security-master reconstruction remains an accepted reduced capability, while XVA, venue queue/borrow/funding calibration, distributed clusters, and independent institutional model validation remain documented scope boundaries in [MODEL_COVERAGE.md](MODEL_COVERAGE.md).

The FRED, ALFRED, Census, BEA, and SEC checks above ran using locally configured credentials and contact metadata that are stripped from all public summaries. Complete raw snapshots and immutable experiment receipts stay in the workstation's private local state directory; see [machine-readable sanitized evidence](evidence/live-validation.json).
