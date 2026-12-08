# Expected earnings calendar

The existing `alpha_vantage` connection supports `mode=earnings_calendar` using the provider's [documented Earnings Calendar API](https://www.alphavantage.co/documentation/#earnings-calendar). Use the same saved free key; no additional provider or subscription is created. Provider quotas and any changed access terms still apply.

```json
{"mode":"earnings_calendar","horizon":"3month","limit":1000}
{"mode":"earnings_calendar","symbol":"IBM","horizon":"12month","limit":100}
```

The provider accepts an optional symbol and a3-,6- or12-month horizon. When symbol is omitted, the API supplies its full selected-horizon list. No default example symbol is silently inserted. The connector makes one CSV request with no automatic rate-limit retry. `limit`1–10,000 and `offset`0–50,000 are **local selections** from the retained response; they are not provider paging parameters. Provenance reports the provider row count, selected count and next local offset. A later query can return a changed calendar; use the saved raw CSV for a frozen analysis.

The response is limited to8MiB and50,000 provider rows, with unique required columns `symbol`, `name`, `reportDate`, `fiscalDateEnding`, `estimate`, `currency`. Additional bounded named columns are retained. Invalid row widths/dates, duplicate event identities, non-finite estimates, HTML, quota/premium JSON messages and malformed schemas fail explicitly. A header-only valid CSV is distinguishable from an error and can be retained as a validated empty result.

Each normalized row contains:

- `symbol`, issuer name, `expected_report_date` and `date_precision=date`.
- `provider_status=expected_upcoming`, `confirmation_status=not_supplied` and **no confirmed date**. The endpoint describes expected earnings; it does not prove confirmation or that a release occurred.
- Fiscal-period ending, optional numeric estimate and its reported currency. The estimate's unit is not specified by this response schema and is not silently converted or certified as an issuer fact.
- `release_session_reported` when the CSV supplies `timeOfTheDay`, such as pre-market/post-market. Exact release time and exchange timezone stay unknown; the session label does not create an intraday tradable timestamp.
- Original provider fields and row index, actual `retrieved_at`/`known_from`, and `available_at=null`.

`event_time` retains the expected **calendar-date label**, not an actual earnings announcement instant. No publication timestamp is backfilled from that future date or the fiscal-period ending. Collect successive snapshots to study when expectations changed. Confirmation requires separate issuer/regulator evidence with its own source URL and publication/acceptance clock. This feed is not a historical as-issued calendar, reported earnings master, consensus-revision archive or proof of a trading signal.

The bounded live validation used exactly one supplied-key request for a3-month calendar. It returned1,041 provider rows; the application retained the complete raw CSV and selected1,000 normalized records. A subsequent normalization check reused those exact captured bytes rather than spending another API call. See the [sanitized evidence](evidence/earnings-calendar-validation.json). Counts and access are dated observations, not guaranteed future coverage.

The separate `earnings_calendar` catalog name refers to EarningsCalendar.net, whose native integration remains unimplemented. This mode expands Alpha Vantage; it does not relabel that vendor or add a provider count.
