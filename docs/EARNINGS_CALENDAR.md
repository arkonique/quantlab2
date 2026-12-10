# Expected earnings calendar

The `alpha_vantage` connector supports `mode=earnings_calendar` backed by Alpha Vantage's [Earnings Calendar API](https://www.alphavantage.co/documentation/#earnings-calendar). It reuses your saved free Alpha Vantage API key without adding a separate provider or subscription, subject to Alpha Vantage's quotas and current access terms.

## Request parameters and bounds

```json
{"mode":"earnings_calendar","horizon":"3month","limit":1000}
{"mode":"earnings_calendar","symbol":"IBM","horizon":"12month","limit":100}
```

The endpoint accepts an optional `symbol` and a `horizon` of `3month`, `6month`, or `12month`. When `symbol` is omitted, Alpha Vantage returns its complete upcoming schedule for the chosen horizon—QuantLab2 never injects a default example ticker. Each fetch executes a single CSV request with no automatic rate-limit retry.

`limit` (`1–10,000`) and `offset` (`0–50,000`) perform **local selection** over the retained CSV response rather than server-side pagination, and provenance reports the total provider row count, selected count, and next local offset. Because schedules shift between calls, frozen analyses should read from the saved raw CSV rather than issuing later offset requests.

Upstream responses are bounded to 8 MiB and 50,000 provider rows and must contain the unique required headers `symbol`, `name`, `reportDate`, `fiscalDateEnding`, `estimate`, and `currency` (additional bounded named columns are retained). Mismatched column counts, invalid dates, duplicate event identities, non-finite estimates, HTML error pages, quota or premium JSON notices, and malformed schemas fail explicitly. A valid header-only CSV remains distinguishable from an error and is stored as a validated empty result.

## Normalized schema and clocks

Each normalized row preserves:

- `symbol`, issuer name, `expected_report_date`, and `date_precision=date`.
- `provider_status=expected_upcoming`, `confirmation_status=not_supplied`, and **no confirmed date**: this feed reports expected schedules and neither certifies confirmation nor proves that an earnings release actually occurred.
- `fiscalDateEnding`, optional numeric `estimate`, and reported `currency`. Because the CSV schema does not define the estimate's unit, QuantLab2 does not scale, convert, or certify the figure as an issuer-reported fact.
- `release_session_reported` when the upstream CSV includes `timeOfTheDay` (such as pre-market or post-market). Exact release clock and exchange time zone remain unknown, so a session tag never yields an intraday tradable timestamp.
- Original raw provider fields, original row index, local `retrieved_at` / `known_from` timestamps, and `available_at=null`.

`event_time` holds the expected **calendar-date label**, never an actual earnings announcement instant, and no publication timestamp is backfilled from a future report date or fiscal period end. Studying how schedule expectations evolve requires collecting successive snapshots over time, while confirming an actual release requires separate issuer or regulator evidence carrying its own source URL and publication or acceptance clock. This endpoint is not a historical as-issued calendar, a reported-earnings master, a consensus-revision archive, or a standalone trading signal.

## Validation and catalog note

Bounded live validation executed a single keyed request for the 3-month horizon, returning 1,041 provider rows; QuantLab2 retained the full raw CSV and selected 1,000 normalized rows, and a follow-up normalization check replayed those exact captured bytes without consuming another API call. See the [sanitized validation evidence](evidence/earnings-calendar-validation.json). Observed counts and access reflect that capture date rather than guaranteed future coverage.

Separately, the `earnings_calendar` catalog entry refers to EarningsCalendar.net, whose native adapter remains unimplemented. This mode extends `alpha_vantage` without relabeling that vendor or changing catalog provider counts.
