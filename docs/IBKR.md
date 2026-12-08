# IBKR Client Portal Gateway connection

## Before using this connection

QuantLab2 connects to **IBKR Client Portal Gateway**, the Java application for
IBKR's Web API. This is a different application from **IB Gateway** or **Trader
Workstation (TWS)** used by the TWS API.

IBKR is optional. The Windows installer can download Client Portal Gateway and
a private Java runtime, prepare its local certificate and enable the connection.
The option is unchecked on a new installation. Leaving IBKR disabled suppresses
its startup checks and sign-in reminders, including for an older saved connection.
Its settings are retained. Saving port/TLS fields alone does not establish that
a Gateway is running or that IBKR has authenticated you.

The local sign-in URL is intentional: IBKR's Gateway login page normally runs at
`https://localhost:5000`. It exists only while Client Portal Gateway is running
on that computer. Follow the setup below before opening it.

## Connection contract

QuantLab2 can read stock contract definitions, top-of-book snapshots and
historical OHLC bars from an already authenticated local IBKR Client Portal
Gateway. Your account permissions and existing market-data entitlements control
what IBKR returns. The adapter cannot create subscriptions, place trades, read
positions or balances, or log in for you.

## Optional managed installation

Select **Use IBKR** in the Windows installer to install the managed component.
It downloads the official Gateway and a checksum-pinned Temurin Java 17 runtime
into `<state-directory>/ibkr-gateway/`. It does not change your system Java.
Setup generates a private localhost server certificate and configures its exact
SHA256 fingerprint for QuantLab2's Python connection. It does not modify a
Windows certificate store, Registry settings, services, scheduled tasks or
autorun entries. The Gateway starts with the QuantLab2 workspace process only.
No administrator account is needed. See [certificate scope](#tls-certificate).

On a reinstall, **Keep existing IBKR choice** preserves the current enablement
and credentials. To change that choice, uncheck **Keep existing IBKR choice**:
select **Use IBKR** to install/enable it, or leave **Use IBKR** unchecked to
disable it. Disabling does not erase the saved connection or remove your keys.

The command-line choices are explicit:

| Installer option | Result |
| --- | --- |
| `-InstallIBKR` / `--ibkr install` | Download/configure the managed Gateway and enable IBKR |
| `-SkipIBKR` / `--ibkr disabled` | Disable IBKR; retain its saved connection and credentials |
| No PowerShell switch / `--ibkr keep` | Preserve the existing choice; a new installation stays disabled |

`-InstallIBKR` and `-SkipIBKR` cannot be combined. PowerShell switches belong to
`Install-QuantLab2.ps1`; `--ibkr` belongs to `scripts/install_user.py`. Quiet
upgrades default to `keep`. For example:

```powershell
.\Install-QuantLab2.ps1 -Quiet -InstallIBKR
.\Install-QuantLab2.ps1 -Quiet -SkipIBKR
```

The downloads require internet access. A failed Gateway download or private
certificate setup is reported as an installation failure; application files and saved
keys remain available for retry. Review the installer result, correct the
reported download/certificate issue and rerun with **Use IBKR** selected.

At workspace startup, QuantLab2 starts its managed Gateway when IBKR is enabled
and the managed configuration is valid. Its request allowlist permits
`127.0.0.1`. It does not terminate another broker process. Clearing
**Setup → Use IBKR** prevents future starts and checks; it does not kill a
Gateway that is already running. It also does not sign in, renew authentication or take over an
existing broker session.

Open the local Gateway page when the checklist offers **Open Gateway sign-in**.
The browser may warn about its private localhost certificate. Review the
certificate and decide whether to continue yourself; QuantLab2 does not bypass
that warning or add OS trust. Complete IBKR login/MFA yourself. **Recheck** refreshes supported session
status. An authenticated SSO session still requires brokerage-session
initialization and market-data permissions for the relevant endpoints.

## Use an external Gateway

You can use an existing Client Portal Gateway instead of the managed component.
Select **Setup → Use IBKR**, start your external Gateway yourself and configure
the matching port and TLS trust or independently verified certificate pin.
Enabling the connection does not download a managed runtime; rerun the installer
with **Use IBKR** selected if you want that runtime.

1. Follow IBKR's [Gateway installation and authentication instructions](https://www.interactivebrokers.com/docs/web-api/authentication/cpgw/installation-authentication).
   Install Java from its [official website](https://www.java.com/) if needed and
   check `java -version`. Download [Client Portal Gateway from IBKR](https://download2.interactivebrokers.com/portal/clientportal.gw.zip)
   and extract it to a local folder.
2. In a terminal, change to the extracted `clientportal.gw` directory and run
   `bin\run.bat root\conf.yaml`. Keep the Gateway running while using this
   connection. If it uses a different port, use that port in QuantLab2 too.
3. Open `https://localhost:5000` on this same computer and complete IBKR's login
   and multifactor steps yourself. Follow its brokerage-session initialization
   instructions in its own interface or API tools as required.
4. In QuantLab2 source setup, configure `ibkr_gateway`. The port defaults to
   `5000`. This connector uses your local Gateway session rather than an API
   key; do not enter your brokerage username, password, cookies or login tokens.
5. Complete the TLS setup described below, then choose **Recheck** in the
   connection checklist. Request contract lookup before selecting the exact
   conid for quotes or history.

IBKR requires same-machine login and API calls; see its
[Gateway limitations](https://www.interactivebrokers.com/docs/web-api/authentication/cpgw/limitations-of-the-client-portal-gateway).
Its [Gateway FAQ](https://www.interactivebrokers.com/docs/web-api/authentication/cpgw/client-portal-gateway-faq)
requires daily interactive reauthentication and does not support automated
login. Managed process startup does not automate those authentication steps.

## OAuth scope

This connector implements the local Gateway flow, with no registered OAuth
adapter or approved third-party consumer key. Replacing the local URL with an
IBKR website login would not authenticate this connector.

IBKR's [OAuth 2.0 registration page](https://www.interactivebrokers.com/docs/web-api/authentication/oauth-2/register)
currently excludes Individual account structures. Its
[first-party OAuth 1.0a registration](https://www.interactivebrokers.com/docs/web-api/authentication/oauth-1a/first-party-oauth/registration-process)
describes institution onboarding. Individual users can authorize an approved
third-party application through IBKR's
[third-party OAuth 1.0a workflow](https://www.interactivebrokers.com/docs/web-api/authentication/oauth-1a/third-party-oauth/third-party-o-auth-workflow);
that requires the vendor's broker approval and consumer-key onboarding.
QuantLab2 does not currently provide that integration.

## TLS certificate

The managed installation generates a unique self-signed **server leaf**
certificate with `CA:false`, `serverAuth` and localhost/`127.0.0.1` identities.
It imports nothing into Windows certificate stores and creates no Registry
settings, system service, scheduled task or autorun entry.
The Gateway uses its private generated key rather than IBKR's shared demo key.
`certificate.der` and `managed.json` are retained under the private
`ibkr-gateway` runtime directory. QuantLab2 checks the configured exact
certificate fingerprint when making its Gateway requests.

For an external Gateway, default TLS mode verifies the certificate using the
operating system's existing trust roots and the hostname `localhost`; it does
not add trust. For a private certificate, explicitly verify and save that Gateway
certificate's SHA256 fingerprint in the optional `tls_certificate_sha256` setup
field. The field is exactly 64 hexadecimal characters, without separators.

This optional helper observes the local certificate and sends **no HTTP
request**:

```powershell
python -c "import json; from quantlab.ibkr import inspect_certificate; print(json.dumps(inspect_certificate(5000), indent=2))"
```

The helper does not trust or save the observed certificate. Compare the
fingerprint with the intended Gateway certificate through its local certificate
details or certificate file, then enter the verified fingerprint explicitly in
source setup. A certificate change causes subsequent requests to fail before
HTTP is sent. Recheck a changed certificate before updating the stored pin.
There is no general-purpose option to disable TLS verification.

Transport always connects directly to numeric `127.0.0.1` while using TLS
identity `localhost`. A remote host, alternate URL, proxy, custom HTTP headers,
redirect target or arbitrary API path cannot be supplied.

## Reading connection status

When **Use IBKR** is off, the connection checklist omits IBKR and Operations
shows its current state as disabled. Older validation and ingestion receipts
remain dated evidence. Completing the source wizard without selecting IBKR also
turns it off while retaining its saved connection.

- **Unavailable:** the enabled Client Portal Gateway cannot be reached. Check
  its managed installation, start an external Gateway, or review its port.
  This does not distinguish an absent installation from a stopped process.
- **Setup required:** review the port, certificate trust or independently verified
  pin. A running Gateway with an untrusted certificate is not ready for API checks.
- **Sign in:** the Gateway responded that local SSO login is required. Open its
  local page and complete MFA. An HTTP 401 from the fixed, TLS-verified SSO
  endpoint also means sign-in is required; an HTTP 403 remains unverified.
- **SSO signed in:** SSO succeeded; brokerage-session initialization and existing
  market-data entitlements still require their own checks.
- **Unverified:** the response could not establish SSO readiness. It does not
  establish logout. Checks are cached for one minute across the workspace.

## Dated development validation

On 2026-12-07, a development machine with separately staged Client Portal Gateway
and portable Java passed the retained read-only IBM workflow: four contract
listings, explicit NYSE conid 8314, a usable **delayed** quote and 19 daily OHLC
bars. The audit passed 61 checks and 303 field comparisons; the first incomplete
quote remains preflight evidence. This is a dated test of that machine, not an
installation, running process, stored certificate or entitlement guarantee for
a new QuantLab2 installation. [Validation receipt](evidence/ibkr-validation.json).

The private development folder `build/ibkr-local` and its restart helper are not
release contents; the optional managed installer uses the separate per-user
runtime described above. The [initial readiness receipt](evidence/ibkr-readiness.json)
predates that login. Real-time entitlement, all-instrument coverage and current
bar finalization are not inferred. [Session-start checks](SESSION_START.md).

## Requests and observations

`quantlab.ibkr.fetch(params, credentials)` returns the standard dataset snapshot
shape: source ID, request, retrieval time, raw response, normalized records,
warnings and provenance. Supported parameters are:

| Mode | Parameters | Endpoint |
|---|---|---|
| `contracts` | `symbols`: 1–20 uppercase stock symbols | GET `/trsrv/stocks` |
| `snapshot` | `conids`: 1–20 positive integer contract IDs | GET `/iserver/marketdata/snapshot` |
| `history` | `conid`, `period`, `bar`, optional `outside_rth` | GET `/iserver/marketdata/history` |

All paths have the fixed `/v1/api` prefix. Examples:

```python
from quantlab.ibkr import fetch

connection = {"port": "5000", "tls_certificate_sha256": "<verified 64-hex fingerprint>"}
contracts = fetch({"mode": "contracts", "symbols": ["IBM"]}, connection)
# Select the intended listing's conid from contracts; do not assume symbol uniqueness.
quotes = fetch({"mode": "snapshot", "conids": [8314]}, connection)
bars = fetch({"mode": "history", "conid": 8314, "period": "1m", "bar": "1d"}, connection)
```

Contract identifiers are examples, not a recommendation or automatic listing
selection. The [stock search endpoint](https://www.interactivebrokers.com/docs/web-api/api-reference/trading/trading-contracts/get-stock-by-symbol)
can return several exchanges or security variants for a symbol. The adapter
retains those identities rather than silently choosing one.

The [snapshot endpoint](https://www.interactivebrokers.com/docs/web-api/api-reference/trading/trading-market-data/get-md-snapshot)
requires a brokerage session and, according to IBKR's instructions, prior
account initialization in its own API tools. QuantLab2's adapter does not call
account endpoints or session-initialization POSTs. Its first quote GET can be
a pre-flight request with no prices. Request again later after the required
local initialization; the adapter does not poll automatically. IBKR's
[top-of-book explanation](https://www.interactivebrokers.com/docs/web-api/trading/market-data/top-of-book-snapshots)
describes this pre-flight behavior and `_updated` quote timestamps.

Snapshot requests use a fixed public-market field list and explicitly set
`regsnapshot=false`. A user cannot request the paid regulatory-snapshot mode
or personal position/P&L fields. Provider field `6509` is retained, with delayed
and frozen markers exposed separately. An absent availability code does not
establish real-time entitlement. Missing timestamps/prices remain missing and
mark the record incomplete. Last-price prefixes such as previous-close `C`
are retained in raw quote fields and are not silently converted into a current
trade. Quotes do not receive a historical bar `close` field.

The [history endpoint](https://www.interactivebrokers.com/docs/web-api/api-reference/trading/trading-market-data/get-md-history)
provides timestamped OHLC bars. Defaults are a one-month period, daily bars,
regular hours only and `Last` source. Supported bar widths are `1min`, `5min`,
`15min`, `30min`, `1h`, `1d`, `1w` and `1m`. Provider volume and volume-factor
fields are retained separately, as are raw delay metadata. No undocumented
price/volume adjustment or delay-unit conversion is applied. Missing timestamps,
missing OHLC or inconsistent high/low ranges are rejected. Bar timestamps do
not establish when a completed bar became available.

Records carry `retrieved_at` and `known_from`; `available_at` remains null.
Neither historical publication times nor retrospective signal availability are
fabricated from observation dates or retrieval time. Corporate-action basis,
survivorship coverage and historical contract mappings need separate evidence.

The adapter caps responses at 8 MiB and history at 10,000 bars, uses a 15-second
socket timeout, and permits one history request at a time within its process.
It paces all requests at least 0.2 seconds apart and history requests at least
1.5 seconds apart. This is conservative relative to the current
[IBKR pacing table](https://www.interactivebrokers.com/docs/web-api/trading/usage-and-availability/pacing-limitations).
Other processes share your broker-side limits; HTTP 429 is surfaced without an
automatic retry. Test fixtures establish parsing, transport restrictions and TLS
pin behavior. An authenticated live account session and actual exchange
entitlements still require validation on your computer.
