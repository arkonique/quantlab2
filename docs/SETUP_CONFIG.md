# Setup Wizard, Installation, and API Configuration

Install QuantLab2 on 64-bit Windows by running `QuantLab2-2.11.1-setup.exe` or placing `Install-QuantLab2.ps1` alongside a portable release ZIP. Choose an application install folder and a separate **User Data Folder** (`state`, defaulting to `%LOCALAPPDATA%\QuantLab2\state`). 64-bit Python 3.12 or later must already be installed; the installer checks for MSVC C++20 Build Tools and Microsoft's Evergreen WebView2 Runtime (showing the official download link if WebView2 is absent), provisions the bundled native C++20 runtime DLLs (`opencv_world4120.dll`, `lib_lightgbm.dll`, `onnxruntime.dll`, and Visual C++ Redistributable), and installs the pinned HiGHS/SciPy/NumPy solver wheels required by `cvar_optimize` and `convex_calibrate` into QuantLab2's isolated virtual environment without altering system Python packages or overwriting previous versioned installs.

During setup you can also configure your hardware compute budget (CPU OpenMP threads, memory limit, and DirectCompute GPU mode/adapter), optionally install Cython or the managed IBKR Client Portal Gateway (unchecked by default), optionally import an API config before first launch, and decide whether **QuantLab2 Listener Engine (`quantlab-listener.exe`)** should start automatically at Windows sign-in so native WinRT **Metric** and **Signal** notifications (`QuantLab2.Desktop`) run even when the desktop window is closed. The native desktop host (`QuantLab2.exe`) embeds WebView2 in its own window and shuts down only its own local backend process tree on exit, while terminal (`.\Start-QuantLab2.ps1 -Terminal`) and web launchers remain available.

## First-run wizard and the Setup view

If no API configuration was imported during installation, the first launch opens **Data source setup** (**Choose data sources → Keys and connection settings → Review setup**). Select the working sources you want from the 140-entry catalog (unimplemented original-plan provider names are omitted from working **Sources** and setup choices; see [SOURCE_IMPLEMENTATION_AUDIT.md](SOURCE_IMPLEMENTATION_AUDIT.md)), supply required or optional free keys, and save.

You can reopen this workflow anytime from **Setup → Setup wizard**, or manage every workstation setting directly in **Setup**:

- **Compute Engine, GPU & C++20 Compiler:** adjust OpenMP threads, maximum memory budget, DirectCompute GPU mode/device, automatic Python-to-C++20 node compilation, and run the built-in GPU vs. CPU Monte Carlo benchmark.
- **Signal Listener Engine & Windows Startup:** start or stop `quantlab-listener.exe` and toggle automatic startup at Windows sign-in (also accessible under **Listeners → Service & History**).
- **IBKR:** toggle **Use IBKR** without erasing saved port or certificate-pin settings ([IBKR.md](IBKR.md)).
- **Traffic feeds:** add optional state/provincial roadway API keys incrementally ([TRAFFIC_SETUP.md](TRAFFIC_SETUP.md)).
- **Provider keys and settings & Saved connections:** configure individual connections or check saved vault entries. Leaving a masked key field blank preserves the existing secret, and deselecting sources in the wizard never deletes saved connections.

After saving connections, **Connection checks** surfaces any interactive sign-ins needed for enabled sources such as IBKR or browser-authenticated custom feeds ([SESSION_START.md](SESSION_START.md)).

## API config JSON format

See the [complete example](../examples/api-config.example.json):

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

Use exact `source_id` values and credential field names from `python -m quantlab catalog`. Each credential accepts either a literal string or an `{"env": "NAME"}` reference; prefer environment references so secrets stay out of the JSON file. An optional `session_auth` block follows the structure documented in [SESSION_START.md](SESSION_START.md). The `entitlement` block records your intended permitted usage locally—it neither grants provider rights nor accepts vendor terms on your behalf.

Referenced `.env` files accept plain `NAME=value` entries with optional matching single or double quotes, optional `export ` prefixes, blank lines, and whole-line `#` comments. No shell expansion or code execution occurs, inline `#` characters remain part of the value, and duplicate variable names or unresolved references cause the import to fail cleanly.

## Importing an API config

In the desktop app, open **Setup → Setup wizard**, expand **Import API config**, select your JSON file (and explicitly pick the companion `.env` file when environment references are used), and click **Import and save config**. For security, the web UI never reads arbitrary server-side paths from `env_file` automatically.

From the terminal:

```powershell
python -m quantlab setup --config .\QuantLab2.api-config.json --dry-run
python -m quantlab setup --config .\QuantLab2.api-config.json
```

Both the CLI and the installer resolve `env_file` relative to the JSON file's directory, with values in that `.env` file overriding matching process environment variables (omit `env_file` to read process environment variables directly). `--dry-run` validates schemas and references without writing to the vault or contacting providers, and full import makes no remote provider requests either.

Every source and credential field is validated before any write occurs. If local vault storage fails mid-save, QuantLab2 reports which subset succeeded and leaves setup incomplete for retry without deleting existing connections. Saved secrets reside in the local encrypted credential vault and are scrubbed from API responses and installer logs. Keep your personal `QuantLab2.api-config.json` and private `.env` outside release artifacts and copy both together when migrating workstations; importing a config sets up connections only—it does not copy datasets or bypass interactive MFA. To initialize a local-only workspace with no configured providers (preserving any prior connections), use `"sources": []` with `"local_only": true`.

## Installer switches

`Install-QuantLab2.ps1` supports unattended and scripted installs without administrator privileges or global PowerShell execution-policy changes:

- **Execution & shortcuts:** `-Quiet`, `-NoLaunch`, `-NoShortcuts`, `-NoStartMenu`, `-NoDesktopShortcut`
- **Paths & archive:** `-InstallRoot`, `-StateDirectory`, `-ApiConfig`, `-Archive`, `-Python`
- **Compute & optional runtimes:** `-CpuThreads`, `-MaxMemoryMB`, `-GpuMode` (`auto` | `gpu` | `cpu_only`), `-GpuDevice`, `-SkipSolver`, `-InstallCython`
- **IBKR & Listener startup:** `-InstallIBKR`, `-SkipIBKR`, `-ListenerAutostart`, `-NoListenerAutostart`

The underlying helper (`scripts/install_user.py`) exposes matching flags including `--ibkr` (`install` | `disabled` | `keep`) and `--listener-autostart` (`enable` | `disable` | `keep`). Both the setup executable and `QuantLab2.exe` are currently unsigned. Because your state folder (`saves`, `cache`, `workflows`, `custom_nodes`, `listeners`, `config`, `exports`, `blobs`, `engines`) stays separate from versioned application directories, pointing an upgrade at your existing state folder preserves all research projects, credentials, and listeners automatically.
