# IBKR local market-data connection

## Current installation and actual validation

The official Client Portal Gateway and a checksum-verified portable Temurin 17
runtime are staged privately under `build/ibkr-local`. The Gateway is running at
`https://localhost:5000`, with its request allowlist restricted to `127.0.0.1`.
It uses a unique local TLS keypair rather than the vendor's shared demo key.
The observed server certificate matches an independent keytool export, and its
exact SHA256 pin and port are already configured in QuantLab2.

Restart, if needed, from the project root:

```powershell
./build/ibkr-local/Start-IBKR-Gateway.ps1
```

After the user's local sign-in, the actual read-only IBM workflow passed:
four contract listings, explicit NYSE conid 8314, a usable **delayed** quote and
19 daily historical OHLC bars. The independent source audit passed 61 checks
and 303 field comparisons. The first incomplete quote is retained as preflight
evidence. Real-time entitlement, all-instrument coverage and finalization of
the current day's bar are not inferred.
[Actual validation](evidence/ibkr-validation.json).

Future sessions still require the user's local browser login/MFA when expired,
and any required brokerage-session initialization. The new session-start
checklist probes SSO without collecting identity fields. SSO status alone does
not establish market-data coverage. [Session-start checks](SESSION_START.md).
The [initial readiness record](evidence/ibkr-readiness.json) predates the user's
login and remains a dated setup receipt.

## Connection contract

QuantLab2 can read stock contract definitions, top-of-book snapshots and
historical OHLC bars from an already authenticated local IBKR Client Portal
Gateway. Your account permissions and existing market-data entitlements control
what IBKR returns. The adapter cannot create subscriptions, place trades, read
positions or balances, or log in for you.

## Local setup

1. Follow IBKR's [Gateway installation and authentication instructions](https://www.interactivebrokers.com/docs/web-api/authentication/cpgw/installation-authentication).
   Install Java and download the Gateway from the official linked download.
   Run `bin\run.bat root\conf.yaml` in the Gateway directory.
2. Open `https://localhost:5000` on this same computer and complete IBKR's login
   and multifactor steps yourself. Follow its brokerage-session initialization
   instructions in its own interface or API tools as required.
3. In QuantLab2 source setup, configure `ibkr_gateway`. The port defaults to
   `5000`. This connector uses your local Gateway session rather than an API
   key; do not enter your brokerage username, password, cookies or login tokens.
4. Complete the TLS setup described below, then request contract lookup before
   selecting the exact conid for quotes or history.

IBKR requires same-machine login and API calls; see its
[Gateway limitations](https://www.interactivebrokers.com/docs/web-api/authentication/cpgw/limitations-of-the-client-portal-gateway).
Its [Gateway FAQ](https://www.interactivebrokers.com/docs/web-api/authentication/cpgw/client-portal-gateway-faq)
requires daily interactive reauthentication and does not support automated
login. QuantLab2 does not launch, authenticate, renew or compete for a session.

## TLS certificate

Default TLS mode verifies the certificate using the operating system's trust
roots and the hostname `localhost`. The Gateway's bundled certificate normally
requires additional local trust configuration. Either install an appropriate
trusted localhost certificate, or explicitly verify and save that Gateway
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
