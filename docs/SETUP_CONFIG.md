# Setup wizard and API configuration

Run `Install-QuantLab2.ps1` beside a portable release ZIP, or use the Windows
setup executable. Choose an installation folder and a separate state folder.
Python 3.12 or later must already be installed. The default solver option
installs the pinned NumPy/SciPy wheels into the application's own virtual
environment. Existing Python packages and older application versions stay intact.
The installer can import an API config before opening the dashboard. The native
Windows C++ desktop host embeds WebView2 in its own window. Microsoft's Evergreen
WebView2 Runtime must be installed; the app identifies a missing runtime and
provides the official installation link. Web and terminal launchers remain
available. Closing the desktop stops only its own local backend process tree.

Without a config, the dashboard opens **Sources → Keys → Review** on first run.
Select the sources you want, enter their keys (including free keys), and save.
Optional free keys are offered too. Providers without API support appear disabled.
Reopen this flow through **Setup → Setup wizard**. Blank saved-key fields keep
the existing value. Choosing fewer sources does not remove existing connections.
Session sign-ins follow setup; IBKR and declared custom browser logins still
require an interactive sign-in when their session is unavailable.

## JSON format

[Complete example](../examples/api-config.example.json):

```json
{
  "schema": "quantlab2.setup.v1",
  "env_file": ".env",
  "sources": [
    {"source_id": "fred", "credentials": {"api_key": {"env": "FRED_API_KEY"}}},
    {"source_id": "bank_of_canada", "credentials": {}}
  ],
  "entitlement": {
    "personal_use": true,
    "storage": true,
    "display": true,
    "redistribution": false
  }
}
```

Use source IDs and credential field names from `python -m quantlab catalog`.
Each credential is either a literal string or an explicit `{"env":"NAME"}`
reference. Prefer references so the config does not duplicate keys. An optional
`session_auth` object uses the [session setup format](SESSION_START.md).
The entitlement declaration records your intended permitted use; it does not
grant provider rights or accept provider terms on your behalf.

The environment file contains plain `NAME=value` lines, with optional matching
single/double quotes, `export ` prefixes, blank lines and whole-line comments.
No shell expansion or executable code runs. Duplicate names and missing referenced
values reject the import. Inline comments are treated as part of a value.

## Import

In **Setup wizard → Import API config**, choose the JSON and, when it contains
environment references, explicitly choose its `.env` file. Then select **Import
and save config**. The browser never reads a server-side file based on `env_file`.

From the terminal:

```powershell
python -m quantlab setup --config .\QuantLab2.api-config.json --dry-run
python -m quantlab setup --config .\QuantLab2.api-config.json
```

The terminal and installer resolve `env_file` relative to the JSON file's folder.
The explicit file overrides same-named process environment variables. Omit
`env_file` to use process variables alone. The dry run validates without saving
credentials or contacting providers. Import also makes no provider data requests.

All sources and fields are validated before saving begins. A storage failure
during saving reports the saved subset and leaves setup incomplete for a retry.
No connection is deleted. Keys enter the local credential vault and are omitted
from responses and installer logs. The import config sets up connections; it does
not transfer research datasets or bypass login/MFA.

Your personal `QuantLab2.api-config.json` is kept outside release payloads.
Keep it beside your private `.env` when moving it to another installation.
For a deliberate setup with no providers, use `"sources":[]` and
`"local_only":true`; existing connections remain saved.

## Installation controls

The PowerShell installer supports `-Quiet`, `-NoLaunch`, `-NoShortcuts`,
`-SkipSolver`, `-InstallRoot`, `-StateDirectory`, `-ApiConfig`, `-Archive` and
`-Python`. The setup executable and desktop host are unsigned. No administrator access or global
execution-policy change is required. Data is retained independently of versioned
application files; choosing an existing state folder reuses that workspace.
