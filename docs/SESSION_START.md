# Session-start sign-ins

QuantLab2 gathers sign-in and missing-setup requirements for **all configured
connections** when a workspace service or interactive research shell starts.
Unused catalog providers are not requested. Saved API keys remain in the vault;
they are not requested again simply because a new session started.

The dashboard opens one **Connection checks** checklist when action is needed.
**Connections** in the top bar reopens it. **Recheck** refreshes supported session
checks. Newly added or edited connections are included without restarting the
service. Missing keys are entered in masked connection setup.

## IBKR Client Portal Gateway

Client Portal Gateway and Java must be installed separately; the QuantLab2
installer does not bundle or start them. This is the Web API's **Client Portal
Gateway**, not the separate **IB Gateway/TWS** application. Follow the
[local setup instructions](IBKR.md) before signing in.

The checklist checks Client Portal Gateway's SSO session through a fixed read-only
GET endpoint, with the configured TLS trust/pin, a bounded response and a
one-minute cache. Identity fields and tokens are not exposed. A failed or
unrecognized response is labelled unverified; it does not prove logout.

An unavailable Gateway requires installation/startup or a port check, rather
than a login attempt. Certificate/trust errors require connection setup.
When the reachable Gateway requests sign-in, open its same-computer local page
(`https://localhost:5000` by default) and complete IBKR login/MFA. An authenticated
SSO session avoids a redundant login prompt. Brokerage-session
initialization and market-data permissions remain distinct from SSO status.
The connector does not automate login or session takeover. It has no registered
OAuth adapter; approved third-party OAuth is a separate IBKR integration, as
described in the [authentication scope](IBKR.md#oauth-scope).

The fixed, TLS-verified SSO endpoint can return HTTP 401 before login, including
an empty body; the checklist treats this as sign-in required without reading
identity data. HTTP 403 and unrecognized responses remain unverified.

## Custom feeds and other browser-session sources

In a connection's **Session sign-in** section, select **Browser sign-in each
session**, then enter the provider's HTTPS login URL and manual instructions.
This includes the existing custom REST connection. Login URLs cannot contain
credentials, query tokens or fragments. Editing these settings preserves saved
keys when their masked fields are left blank.

Declared logins appear together at startup. **Confirm signed in** records a
self-report for the current running workspace/shell session; it is labelled
**Confirmed by you**, not provider-verified. A new service/shell session requires
confirmation again. Removing a connection also removes its sign-in declaration.

A reminder does not add OAuth support or make a REST connector reuse browser
cookies. The data connector must still support the provider's authentication
method. Credentials belong in masked setup, not sign-in instructions.

## Terminal

The interactive shell displays the grouped checklist before its research prompt.

```powershell
python -m quantlab shell
python -m quantlab session-setup --check
python -m quantlab connect custom_rest --session-login-url https://example.com/login --session-instructions "Complete provider MFA, then update the connection token if required."
```

Inside a running shell, `session-setup --confirm-source custom_rest` records a
manual confirmation for that shell session. A separate one-shot CLI process is
a separate session. No provider password, MFA code or cookie is requested.
