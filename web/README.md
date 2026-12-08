# QuantLab2 dashboard

The dashboard is a dependency-free HTML/CSS/JavaScript client served by the local authenticated Python service. Run the service using the root README, then open its one-use launch URL. Opening the URL exchanges the ticket for an HttpOnly, SameSite=Strict session cookie. Alternatively, the initial authentication screen accepts the terminal-issued API token. No token or provider credential is put in localStorage or sessionStorage.

The seven workspaces provide:

- Overview with actual local dataset/run/connection counts. There are no invented live prices or performance tiles.
- Searchable source catalog with implementation status, public/free/paid access metadata, provider documentation, and setup.
- Credential setup for free and paid providers, explicit research/storage/display entitlement, and a skip path that leaves unconfigured sources unconfigured.
- Fetch parameters and CSV imports stored as versioned snapshots. CSV requires `event_time,close` and optionally `available_at`; unknown publication times stay unknown.
- Black–Scholes, binomial, Monte Carlo, implied-volatility, risk, allocation, backtest, factor, event-study, and walk-forward interfaces backed by the same C++ core as the terminal. The strategy lab includes an explicit JSON form for advanced methods.
- Clearly labeled simulated tutorial prices. Stored datasets can supply risk or backtest inputs; manually editing a loaded series removes its dataset binding.
- Saved results, full numerical diagnostics, reproducibility receipts, and reproduction checks. Nonconverged portfolio results display an explicit warning.

JavaScript syntax can be checked with `node --check web/app.js`. Live browser and endpoint tests are recorded in the root validation notes. Numerical test coverage belongs to the C++ core suite, not to duplicate browser calculations. The dashboard deliberately performs no independent financial calculations other than preview conversion of prices into returns; a dataset-bound run derives its actual inputs on the service.
