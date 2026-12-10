# IBKR Client Portal Gateway Connection

## Before you begin

QuantLab2 connects to **IBKR Client Portal Gateway**, the local Java gateway for Interactive Brokers' Web API—a different application from **IB Gateway** and **Trader Workstation (TWS)**, which serve the legacy TWS socket API.

IBKR integration is entirely optional and starts disabled on a fresh installation. During Windows installation, you can opt in to have QuantLab2 download Client Portal Gateway alongside a private Java runtime, generate a private localhost TLS certificate, and enable the connection automatically. Leaving IBKR disabled suppresses startup launches and sign-in reminders (even if a prior connection exists) without erasing saved settings or credentials. Saving port or certificate settings alone never proves that a Gateway process is running or that your brokerage session is authenticated.

By design, IBKR's Gateway login portal runs locally at `https://localhost:5000` and is reachable only while Client Portal Gateway is running on the same machine. Complete the managed or external setup below before visiting that URL.

## Connection contract

QuantLab2 reads stock contract definitions, top-of-book snapshots, and historical OHLC bars from an already authenticated local Client Portal Gateway, governed strictly by your existing IBKR account permissions and market-data subscriptions. The adapter has no order-routing, account-balance, position-reading, subscription-management, or automated login capability.

## Optional managed installation

Check **Use IBKR** in the Windows installer to deploy the managed runtime. The installer downloads the official Client Portal Gateway and a checksum-pinned Temurin Java 17 runtime into `<state-directory>/ibkr-gateway/` without touching your system Java installation. It also generates a unique private localhost leaf certificate and pins its exact SHA-256 fingerprint for QuantLab2's Python client—making no changes to Windows certificate stores, the Registry, system services, scheduled tasks, or startup entries, and requiring no administrator rights. The managed Gateway starts only alongside the QuantLab2 workspace process (see [TLS certificate](#tls-certificate)).

On upgrades or reinstalls, **Keep existing IBKR choice** preserves your current enablement and saved settings. To switch states, clear **Keep existing IBKR choice** and either check **Use IBKR** to install and enable it or leave it unchecked to disable it; disabling retains your saved configuration and keys intact.

Command-line installer options map directly to the same behavior:

| Installer option | Result |
| --- | --- |
| `-InstallIBKR` / `--ibkr install` | Download and configure the managed Gateway and enable IBKR |
| `-SkipIBKR` / `--ibkr disabled` | Disable IBKR while retaining saved connection settings |
| No PowerShell switch / `--ibkr keep` | Preserve the existing setting (a fresh installation stays disabled) |

`-InstallIBKR` and `-SkipIBKR` are mutually exclusive. The PowerShell switches apply to `Install-QuantLab2.ps1`, while `--ibkr` applies to `scripts/install_user.py`. Quiet upgrades default to `keep`:

```powershell
.\Install-QuantLab2.ps1 -Quiet -InstallIBKR
.\Install-QuantLab2.ps1 -Quiet -SkipIBKR
```

Managed deployment requires internet access. If downloading the Gateway/Java runtime or generating the private certificate fails, the installer reports a clear error while leaving QuantLab2's application files and saved keys intact so you can fix the network or permission issue and rerun with **Use IBKR** enabled.

Whenever IBKR is enabled with a valid managed configuration, QuantLab2 starts the managed Gateway at workspace launch using a strict `127.0.0.1` allowlist and without terminating any external broker process. Unchecking **Setup → Use IBKR** stops future launches and connection checks without killing an already running Gateway, and QuantLab2 never logs in, renews authentication, or hijacks an active broker session.

When **Connection checks** prompts you with **Open Gateway sign-in**, open the local Gateway URL in your browser, inspect and decide whether to proceed past the browser's self-signed localhost certificate warning yourself (QuantLab2 never bypasses browser warnings or injects OS root trust), and complete IBKR login and MFA manually. Clicking **Recheck** refreshes SSO session status; note that an authenticated SSO session still requires brokerage-session initialization and active market-data entitlements for quote and history endpoints.

## Using an external Gateway

If you prefer running your own Client Portal Gateway instance, check **Setup → Use IBKR**, start your external Gateway manually, and configure its matching port and TLS trust or verified certificate pin in **Sources** (`ibkr_gateway`). Toggling **Use IBKR** inside **Setup** does not download the managed Java runtime—rerun the Windows installer with **Use IBKR** selected if you want managed startup.

1. Follow IBKR's [Gateway installation and authentication guide](https://www.interactivebrokers.com/docs/web-api/authentication/cpgw/installation-authentication): install Java from [java.com](https://www.java.com/) if needed (verify via `java -version`), then download and extract [Client Portal Gateway](https://download2.interactivebrokers.com/portal/clientportal.gw.zip).
2. From the extracted `clientportal.gw` directory, launch `bin\run.bat root\conf.yaml` and leave it running while using the connection. If you customize the Gateway port, enter the same port in QuantLab2.
3. Open `https://localhost:5000` on the same computer to finish IBKR login, MFA, and any required brokerage-session initialization steps in IBKR's own interface or API tools.
4. In QuantLab2 (**Sources → IBKR Client Portal Gateway** or **Setup → Provider keys and settings**), configure `ibkr_gateway` (default port `5000`). Because this adapter authenticates through your local Gateway session rather than an API key, never enter brokerage usernames, passwords, cookies, or session tokens.
5. Finish the TLS certificate step below, then click **Recheck** in **Connection checks**. Always run a contract lookup first so you choose the exact `conid` before requesting quotes or bars.

Interactive Brokers mandates same-machine login and API traffic ([Gateway limitations](https://www.interactivebrokers.com/docs/web-api/authentication/cpgw/limitations-of-the-client-portal-gateway)) as well as daily interactive reauthentication without automated login ([Gateway FAQ](https://www.interactivebrokers.com/docs/web-api/authentication/cpgw/client-portal-gateway-faq)). Managed process startup handles launching the local Gateway binary only—not interactive login.

## OAuth scope

QuantLab2 implements the local Client Portal Gateway workflow only, with no registered OAuth adapter or broker-approved third-party consumer key; pointing it at an IBKR website login page will not authenticate API calls.

IBKR's [OAuth 2.0 registration](https://www.interactivebrokers.com/docs/web-api/authentication/oauth-2/register) currently excludes Individual accounts, and its [first-party OAuth 1.0a registration](https://www.interactivebrokers.com/docs/web-api/authentication/oauth-1a/first-party-oauth/registration-process) targets institutional onboarding. Individual accounts can only authorize a vendor-approved [third-party OAuth 1.0a application](https://www.interactivebrokers.com/docs/web-api/authentication/oauth-1a/third-party-oauth/third-party-o-auth-workflow), which QuantLab2 does not currently operate.

## TLS certificate

Managed installation generates a unique self-signed **server leaf** certificate (`CA:false`, `serverAuth`, `localhost` and `127.0.0.1` SANs) backed by a freshly generated private key rather than IBKR's shared demo keystore. Both `certificate.der` and `managed.json` stay inside the private `ibkr-gateway` runtime directory, and QuantLab2 verifies that exact SHA-256 fingerprint on every Gateway request without touching OS certificate stores, the Registry, or system services.

For an external Gateway, QuantLab2 defaults to verifying the server certificate against the OS trust store for hostname `localhost`. When using a self-signed certificate, verify the Gateway's SHA-256 fingerprint independently and paste the 64-character hexadecimal digest (no colons or spaces) into the optional `tls_certificate_sha256` setup field.

You can inspect the certificate presented on a local port without sending any HTTP request:

```powershell
python -c "import json; from quantlab.ibkr import inspect_certificate; print(json.dumps(inspect_certificate(5000), indent=2))"
```

This helper is strictly read-only—it neither trusts nor saves the certificate. Compare the output against your local Gateway certificate file or browser certificate viewer before saving the pin in source setup. If the Gateway certificate later rotates, QuantLab2 aborts before transmitting HTTP until you re-verify and update the stored pin; there is no option to disable TLS verification.

All transport connections dial numeric `127.0.0.1` directly while validating TLS hostname `localhost`. Remote hosts, alternate URLs, HTTP proxies, custom headers, redirects, and arbitrary API paths are rejected.

## Reading connection status

When **Setup → Use IBKR** is unchecked, **Connection checks** omits IBKR and **Tools → Operations** displays it as disabled while historical validation and ingestion receipts remain intact. Completing **Setup → Setup wizard** without IBKR selected also switches it off while preserving its saved settings.

When enabled, IBKR status reports one of five states (cached across the workspace for one minute):

- **Unavailable:** No Client Portal Gateway responded on the configured local port; verify the managed runtime, start your external Gateway, or check the port number. (This state does not distinguish an uninstalled Gateway from a stopped process.)
- **Setup required:** The port, OS certificate trust, or saved SHA-256 pin needs attention; an untrusted Gateway certificate blocks API checks.
- **Sign in:** The reachable, TLS-verified Gateway reported that local SSO login is required (including an HTTP 401 from the fixed SSO status route); open its local page and complete login/MFA. An HTTP 403 stays **Unverified**.
- **SSO signed in:** Local SSO succeeded, though brokerage-session initialization and market-data permissions are verified separately when fetching quotes or bars.
- **Unverified:** The Gateway returned an unrecognized or ambiguous response (not proof of logout).

## Dated development validation

On **2026-12-07**, a development workstation running a separately staged Client Portal Gateway and portable Java runtime passed the full read-only `IBM` validation workflow: four stock contract listings, explicit selection of NYSE `conid` `8314`, a usable **delayed** quote snapshot, and 19 daily OHLC bars (61 checks and 303 field comparisons passing, with the initial pre-flight quote retained in the audit trail). This receipt documents a dated test on that machine—not a guarantee of installation state, active processes, certificates, or market-data entitlements on another workstation ([validation receipt](evidence/ibkr-validation.json)).

The development staging folder `build/ibkr-local` and its helper script are excluded from releases in favor of the optional per-user managed installer described above. The earlier [readiness receipt](evidence/ibkr-readiness.json) predates that authenticated test. Real-time quotes, all-instrument coverage, and finalization of in-progress bars are never inferred; see [SESSION_START.md](SESSION_START.md).

## Requests and normalized observations

`quantlab.ibkr.fetch(params, credentials)` returns the standard QuantLab2 snapshot structure (`source_id`, redacted request metadata, `retrieved_at`, raw payload, normalized records, warnings, and provenance). Every route uses the fixed `/v1/api` prefix and an explicit GET allowlist:

| Mode | Parameters | Endpoint |
| --- | --- | --- |
| `contracts` | `symbols`: 1–20 uppercase stock symbols | `GET /trsrv/stocks` |
| `snapshot` | `conids`: 1–20 positive integer contract IDs | `GET /iserver/marketdata/snapshot` |
| `history` | `conid`, `period`, `bar`, optional `outside_rth` | `GET /iserver/marketdata/history` |

```python
from quantlab.ibkr import fetch

connection = {"port": "5000", "tls_certificate_sha256": "<verified 64-hex fingerprint>"}
contracts = fetch({"mode": "contracts", "symbols": ["IBM"]}, connection)
# Inspect returned contracts and select the exact exchange/listing conid explicitly.
quotes = fetch({"mode": "snapshot", "conids": [8314]}, connection)
bars = fetch({"mode": "history", "conid": 8314, "period": "1m", "bar": "1d"}, connection)
```

Because [IBKR's stock lookup endpoint](https://www.interactivebrokers.com/docs/web-api/api-reference/trading/trading-contracts/get-stock-by-symbol) can return multiple exchanges or instrument variants for one symbol, QuantLab2 preserves every returned listing instead of silently picking one.

The [market-data snapshot endpoint](https://www.interactivebrokers.com/docs/web-api/api-reference/trading/trading-market-data/get-md-snapshot) requires an initialized brokerage session; because QuantLab2 never invokes account endpoints or session-initialization POSTs, your first snapshot GET may return a pre-flight response without prices—retry after local brokerage initialization rather than expecting automatic polling (see IBKR's [top-of-book documentation](https://www.interactivebrokers.com/docs/web-api/trading/market-data/top-of-book-snapshots) for pre-flight behavior and `_updated` timestamps). Snapshot calls request a fixed public-market field list with `regsnapshot=false`, preventing paid regulatory snapshots or account/P&L fields. Availability field `6509` is preserved alongside explicit delayed/frozen flags without assuming real-time rights when absent; missing prices or timestamps stay null and flag the record incomplete; previous-close prefixes such as `C` remain in raw fields instead of masquerading as current trades; and snapshots never populate historical bar `close` fields.

The [historical bar endpoint](https://www.interactivebrokers.com/docs/web-api/api-reference/trading/trading-market-data/get-md-history) defaults to a one-month window of daily regular-hours `Last` bars and supports `1min`, `5min`, `15min`, `30min`, `1h`, `1d`, `1w`, and `1m` intervals. Provider volume, volume-factor, and delay metadata stay separate with no undocumented adjustments, and bars with missing timestamps, missing OHLC values, or broken high/low ordering are rejected.

All IBKR records populate `retrieved_at` and `known_from` while leaving `available_at` null—neither historical publication times nor bar-completion clocks are inferred from bar timestamps or receipt time, and corporate-action adjustments, survivorship coverage, and historical contract mappings require separate evidence.

Client-side guardrails cap responses at 8 MiB and 10,000 bars, enforce a 15-second socket timeout, serialize history requests one at a time within the process, and pace general calls at ≥0.2 seconds and history calls at ≥1.5 seconds—conservative relative to [IBKR's pacing limits](https://www.interactivebrokers.com/docs/web-api/trading/usage-and-availability/pacing-limitations). Because other local clients share broker-side quotas, HTTP 429 responses surface directly without hidden retries. Offline fixtures prove parsing, route allowlists, and TLS pinning; validating live account entitlements still happens on your own workstation.
