# Published-curve validation

**262 comparisons and controls passed** on available data, with 0 failures. Overall declared currency coverage is **incomplete**. No verified full OIS input was available for AUD, NZD.

All 171,753 original Eurex S/Z pairs across 9 declared discount/projection identities were checked for exact dates, units, compounding and printed precision. 7 discount source curves across 5 currencies passed QuantLib interpolation and independent cashflow PV comparisons. All 4 verified EURIBOR projections retain their complete source grids. The Atlantis CAD CORRA vendor-derived curve passed on its complete 32-point exported grid; these are modelled discounts, not executable market quotes. No source grid is compressed.

19 saved published-curve/dated-price experiments replayed exactly, including an EUR ESTR parent with all four EURIBOR projections and four dated term trades. Source raw/record/provenance/request identity, receipt cutoffs, currency and quote-risk misuse rejection were checked.

6,903 precise historical SARON observations matched raw published percentage conversion exactly. The retained raw SNB series runs from 1999-06-30 through 2026-11-13. Fourteen known correction dates are absent from that raw SNB series and are supplied by the separate official historical-correction source documented in [the repair record](RATES_DATA_REPAIR.md). Current exact SARON fixing coverage remains a separate documented limitation. Historical conversion parity does not establish current coverage.

The DTCC report audit is aggregate research evidence. Incomplete conventions, unresolved lifecycle chains and sparse AUD/NZD maturity coverage prevent a complete curve claim. The current SIX anonymous download returned HTTP 403 from this installation. No paid/trial source was substituted.

Final executable SHA256: `cffa1841b0d4081c48d88433344878d1efe4a41060c46115f7ee633f742b90ff`.

[Aggregate proof](evidence/curve-market.json), [source roles and exact limits](PUBLISHED_CURVES.md), [all validation](VALIDATION.md).
