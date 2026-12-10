# Published-Curve Validation

On available public curve sources, **262 comparisons and controls passed with zero failures**. Overall free multi-currency coverage remains **incomplete**, as no verified full free OIS discount curve was available for AUD or NZD.

All 171,753 original Eurex `S`/`Z` pairs across nine declared discount and projection curve identities were checked for exact dates, units, compounding conventions, and printed precision. Seven discount curves spanning five currencies passed both QuantLib interpolation checks and independent cashflow PV comparisons, while all four verified EURIBOR projection grids retained their complete node sets without downsampling. For CAD, the vendor-derived Atlantis CORRA curve passed across its complete 32-point exported grid; these nodes represent vendor-modelled discount factors rather than executable market quotes.

Nineteen saved published-curve and dated-pricing experiments replayed identically from archived inputs, including an EUR ESTR discount parent bound to all four EURIBOR projection curves across four dated term trades. Controls additionally verified raw/record/provenance/request hashes, receipt cutoff enforcement, currency mismatch rejection, and rejection of market-quote refit risk against loaded curve parents.

For CHF fixings, all 6,903 historical SARON observations in the raw SNB `zirepo/H0` series (spanning 1999-06-30 through 2026-11-13) matched exact raw percentage conversion. Fourteen known administrator correction dates absent from that raw SNB series are supplied separately by `six_saron_corrections` as documented in [the E1 repair record](RATES_DATA_REPAIR.md). Historical conversion parity does not establish current fixing coverage, which remains an accepted limitation.

The retained DTCC public rates report audit serves as aggregate research evidence only: incomplete trade conventions, unresolved lifecycle chains, and sparse AUD/NZD maturity coverage prevent constructing a validated complete curve from it. From this installation, the SIX anonymous report-download endpoint returned HTTP 403, and no paid or trial feed was substituted.

The archived engine executable recorded in this validation run had SHA256 `cffa1841b0d4081c48d88433344878d1efe4a41060c46115f7ee633f742b90ff`.

See [aggregate proof](evidence/curve-market.json), [source roles and exact limits](PUBLISHED_CURVES.md), and [all validation](VALIDATION.md).
