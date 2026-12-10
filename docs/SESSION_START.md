# Session-Start Sign-Ins

When a QuantLab2 desktop workspace or interactive research shell starts, it evaluates startup sign-in and missing-configuration requirements strictly for **enabled, configured connections**. Unconfigured catalog providers are ignored, and API keys already saved in the local encrypted vault are never re-prompted simply because a new session started.

Whenever one or more enabled connections need attention, the desktop app opens the **Connection checks** dialog automatically. You can reopen it at any time via **Connections** in the top bar or **Setup → Connection checks**, and click **Recheck** to re-run supported live probes. Connections added or modified during a session appear immediately without restarting the workspace, and any missing credentials are entered through the masked connection form.

Note that interactive session sign-ins apply to the desktop workspace and interactive shell. The background **Listeners** daemon (`quantlab-listener.exe`) evaluates scheduled Metric and Signal Notification graphs using saved vault credentials and does not execute browser logins or MFA challenges on your behalf.

## IBKR Client Portal Gateway

IBKR is optional and disabled by default on new installations. Choosing **Use IBKR** in the Windows installer downloads IBKR's **Client Portal Gateway** alongside a checksum-pinned private Java 17 runtime, generates a private localhost leaf certificate with its exact SHA-256 pin for QuantLab2's client, and enables the connection without modifying Windows certificate stores or the Registry. Client Portal Gateway is distinct from **IB Gateway** and **TWS** (see [IBKR.md](IBKR.md)).

When IBKR is enabled, QuantLab2 launches the managed Gateway process at workspace startup while leaving interactive login and MFA to you. If you disable IBKR via **Setup → Use IBKR** (or finish **Setup → Setup wizard** without selecting IBKR), it disappears from **Connection checks** even though its saved port, fingerprint, and settings remain intact until you re-enable it. Running an external Client Portal Gateway remains supported: launch it yourself and enter its port and TLS pin in **Sources**.

**Connection checks** probes Client Portal Gateway's SSO status over a fixed read-only GET endpoint using your configured TLS trust or certificate pin, a bounded response cap, and a one-minute workspace cache, without exposing identity fields or session tokens:

- **Unavailable** means no Gateway answered on the configured port (install or start the Gateway, or verify the port).
- **Setup required** indicates a port, OS trust, or SHA-256 certificate-pin mismatch that must be fixed in source setup.
- **Sign in** means the reachable, TLS-verified Gateway requires interactive SSO authentication (including an HTTP 401 response, even with an empty body). Open the same-machine local Gateway URL (`https://localhost:5000` by default), inspect any browser certificate warning yourself—QuantLab2 never bypasses browser warnings—and finish IBKR login and MFA.
- **SSO signed in** suppresses redundant login prompts, though brokerage-session initialization and market-data permissions remain separate from SSO status.
- **Unverified** covers HTTP 403 or unrecognized responses without asserting that you have been logged out.

Starting the managed Java process does not authenticate your brokerage account, and QuantLab2 implements neither automated login/session takeover nor registered OAuth (see [OAuth scope](IBKR.md#oauth-scope)).

## Custom feeds and other browser-session sources

For any connection that requires a periodic manual browser login—including `custom_rest`—open its **Session sign-in** section, enable **Browser sign-in each session**, and record the provider's HTTPS login URL along with brief manual instructions. Login URLs cannot embed credentials, query tokens, or fragments, and updating session settings preserves saved credentials whenever masked key fields are left blank.

All declared browser sign-ins appear together in **Connection checks** at startup. Clicking **Confirm signed in** marks the source **Confirmed by you** for the lifetime of the current desktop or shell session (not independently provider-verified); restarting the workspace or shell clears that confirmation, and deleting the connection removes its sign-in declaration. A session reminder does not implement OAuth or extract browser cookies—the underlying adapter still uses its configured authentication mechanism, and actual secrets belong in masked credential fields rather than instruction text.

## Terminal workflow

Running the interactive research shell prints the grouped connection checklist before opening the prompt:

```powershell
python -m quantlab shell
python -m quantlab session-setup --check
python -m quantlab connect custom_rest --session-login-url https://example.com/login --session-instructions "Complete provider MFA, then update the connection token if required."
```

Inside an active shell session, run `session-setup --confirm-source custom_rest` to record your manual sign-in confirmation for that session. Each standalone one-shot CLI invocation runs as its own independent session, and QuantLab2 never asks for provider passwords, MFA codes, or browser cookies.
