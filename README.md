# QuantLab2

A local quantitative research workbench for Windows. C++20 runs the numerical
models; Python supplies the API, data connectors and experiment store. Use the
native desktop window, browser dashboard or terminal.

## Features

- 58 numerical methods covering option pricing, volatility, rates, portfolio
  construction, risk, time series and strategy validation.
- A 98-entry source catalog with connection setup, free and paid API-key fields,
  source-specific coverage notes and saved data snapshots. Catalog entries have
  separate implemented, configurable and manual/candidate states.
- Saved hypotheses and calculation receipts with input, source and engine hashes
  and archived replay.
- Cash/share paper portfolios, rebalancing, monitoring, portfolio planning and
  CAD-based currency reporting.
- Light and dark themes, a pausable guided tour and manuals. The complete tour
  takes about 120–160 minutes; data collection and research exercises take longer.
- SMA-rule exports to TradingView Pine v6 and read-only IBKR/Questrade Python
  scripts. Other model families are not translated automatically.

The application is a single-user research workstation. Broker order submission
is not implemented. See the [limitations](docs/manuals/LIMITATIONS.md) for data
coverage, product accounting and model assumptions.

## Install

Download the [Windows installer](https://github.com/arkonique/quantlab2/releases/download/v0.12.2/QuantLab2-0.12.2-setup.exe)
or [portable ZIP](https://github.com/arkonique/quantlab2/releases/download/v0.12.2/QuantLab2-0.12.2-windows-x64.zip)
from the [latest release](https://github.com/arkonique/quantlab2/releases/latest).
Both include the compiled C++ engine and native Windows host. You still need
64-bit Python 3.12+ and Microsoft's WebView2 Runtime for the desktop window.
The installer can install the pinned solver packages into its own environment.

[Release notes](docs/releases/0.12.2.md) include setup requirements and verification
scope. [SHA256SUMS](https://github.com/arkonique/quantlab2/releases/download/v0.12.2/SHA256SUMS)
contains the download checksums. Personal credentials and research state are
not included.

## Build from source

Use 64-bit Windows, Python 3.12 or newer, and Visual Studio Build Tools with
**Desktop development with C++**. The native window also needs Microsoft's
[WebView2 Runtime](https://developer.microsoft.com/microsoft-edge/webview2/).
Run these commands from the checkout:

```powershell
python -m pip install -r requirements-solver.txt
.\scripts\build-core.ps1
.\scripts\build-desktop.ps1
.\Start-QuantLab2.ps1
```

The solver dependencies are pinned NumPy/SciPy packages. They supply native HiGHS
for the two solver-backed methods. The desktop build downloads the pinned
WebView2 SDK and verifies its checksum. Compiled binaries and installer archives
are excluded from Git; build them locally.

For the browser or interactive terminal:

```powershell
.\Start-QuantLab2.ps1 -Web
.\Start-QuantLab2.ps1 -Terminal
```

The service binds to loopback and requires authentication. The desktop window
owns its backend process; closing it stops that process. The browser service
stops with Ctrl+C in its terminal.

## Set up data sources

The first-run wizard lets you choose sources and enter their keys, including
keys for free services. Windows DPAPI encrypts saved credentials for the current
Windows user. IBKR Gateway and user-declared browser feeds request sign-in when
their session needs it.

You can also copy [the config example](examples/api-config.example.json) to
`QuantLab2.api-config.json` and [the environment template](.env.example) to `.env`.
Fill in your own values, then import the config through Setup or the terminal:

```powershell
python -m quantlab setup --config QuantLab2.api-config.json
```

The [setup guide](docs/SETUP_CONFIG.md) describes the format. Personal config
files, credentials, local datasets and backups are ignored by Git.

## Run a study

```powershell
python -m quantlab doctor
python -m quantlab run pricing --file examples/pricing.json
python -m quantlab import-csv examples/prices.csv
python -m quantlab experiments
python -m quantlab reproduce EXPERIMENT_ID
```

The [research manual](docs/manuals/RESEARCH_MANUAL.md) includes stock, option,
forex, futures, bond and ETF hypotheses, with data requirements, testing steps
and rejection criteria. [Runnable tutorials](examples/tutorials/README.md) use
synthetic inputs so they work without API keys. Reproducing those exercises
checks calculations, not investment performance.

## Test

Build the numerical core first, install the solver dependencies, then run:

```powershell
.\scripts\verify.ps1
```

The verification script runs the Python suite, checks dashboard JavaScript and
reports runtime availability. JavaScript checks require Node.js. Docker Desktop
is needed only for isolated user scripts and optional Docker integration tests;
see [the sandbox guide](docs/SCRIPT_SANDBOX.md). The latest recorded full run has
1,030 passing tests. [Validation records](docs/VALIDATION.md) describe their scope
and distinguish local checks from live provider checks.

## Project layout

| Directory | Contents |
| --- | --- |
| `core/` | C++ numerical methods and their contracts |
| `quantlab/` | Local service, CLI, SDK, connectors and persistence |
| `desktop/` | Native Windows WebView2 host |
| `web/` | Dashboard, guided tour and exports UI |
| `data/` | Provider catalogs, model definitions and reference inputs |
| `examples/` | Synthetic studies, pipelines and export examples |
| `scripts/` | Builds, packaging and validation runners |
| `tests/` | Regression and integration tests |
| `docs/` | Manuals, source notes and validation records |
| `ios/` | Deferred SwiftUI client source; requires Mac build and signing |

## Documentation

- [User manual](docs/manuals/USER_MANUAL.md)
- [Research manual](docs/manuals/RESEARCH_MANUAL.md)
- [Method, source and command reference](docs/manuals/REFERENCE_MANUAL.md)
- [Current limitations](docs/manuals/LIMITATIONS.md)
- [Numerical contracts](core/README.md)
- [Strategy exports](examples/exports/README.md)

## Local state

Research state lives in `.quantlab/`, or in `QUANTLAB_HOME` when set. It contains
the SQLite registry, snapshots, receipts and encrypted credentials. Stop the
service before restoring state. Create a consistent backup with:

```powershell
python -m quantlab backup quantlab-backup.zip
```

Credentials in a backup remain tied to the original Windows account/machine.
Books and personal market data are not part of this source repository.
Third-party notices are retained in `desktop/`.
