# QuantLab2

A local quantitative research workstation for Windows, the browser and the terminal.

## Features

- A node workflow with typed connections, structured controls, saved revisions,
  individual-node execution and data, chart, diagnostic and run-history panels.
- A categorized node library, favorites and double-click quick search. Browse
  sources by subject, analysis by discipline and 32 visualization presets by type.
- 58 numerical methods covering option pricing, volatility, rates, portfolio
  construction, risk, time series and strategy validation.
- Broad financial, news, trade, shipping, satellite, weather, environmental,
  transport and public-record data. Working APIs and typed imports have explicit
  scopes; unmet named-provider requirements remain in the
  [source audit](docs/DATA_SOURCE_COVERAGE.md).
- Masked connection setup and API configuration-file import, with free and
  optional BYO credentials, source-specific coverage notes and frozen snapshots.
- Versioned hypothesis projects linking frozen datasets, entity mappings, code,
  visualizations, workflows and model runs; comparisons retain parameters and diagnostics.
- Python, SQL and C++ research against selected tables and retained images, with
  scientific and geospatial libraries in an optional offline Docker runtime.
- Dataset preparation and publication-aware bindings to the existing C++ factor,
  nested validation and execution models; saved fetch-to-model workflows and replay.
- Built-in filing/PDF text extraction, reviewed numeric/text features, raster
  summaries and calibrated NDVI. Ordinary research uses forms and Data wires.
- Interactive charts, candlesticks, 3D plots, maps, a globe and retained imagery
  with saved specifications and exports.
- Cash/share paper portfolios, rebalancing, monitoring, portfolio planning and
  CAD-based currency reporting.
- A shared glass interface with animated gradients, soft shadows, light/dark
  themes and bundled Manrope/Fraunces fonts; a pausable tour and illustrated manuals.
  The first-launch prompt estimates the complete tour from its current steps.
- Exact saved-source exports, explicit frozen-signal replay exports, and SMA-rule
  translation to TradingView Pine v6 and read-only IBKR/Questrade companions.

The application is a single-user research workstation. Broker order submission
is not implemented. See the [limitations](docs/manuals/LIMITATIONS.md) for data
coverage, product accounting and model assumptions.

## Install

Download the Windows installer or portable ZIP from the
[latest release](https://github.com/arkonique/quantlab2/releases/latest).
Both include the compiled C++ engine and native Windows host. You still need
64-bit Python 3.12+ and Microsoft's WebView2 Runtime for the desktop window.
The installer can install the pinned solver packages into its own environment.

**IBKR is optional.** Its installer option is unchecked on a new installation.
Select it to download IBKR Client Portal Gateway and a private Java runtime.
QuantLab2 then starts its managed Gateway when IBKR is enabled; you complete
IBKR login and MFA in its local browser page. Setup generates a private Gateway
certificate and configures its exact fingerprint for the Python connection.
It changes no Windows certificate store or Registry settings. Your browser may
show a local certificate warning; review that page yourself before proceeding.
Administrator access is not required.

Leave IBKR off if you do not use it. Disabled IBKR connections do not start a
Gateway or request sign-in, even when older connection settings remain saved.
Rerun the installer with IBKR selected to add the managed runtime later. You can
also use your own Client Portal Gateway and select **Setup → Use IBKR**.
The [IBKR guide](docs/IBKR.md) covers both choices and unattended installation.

[Release notes](docs/releases/0.12.4.md) describe the optional installation flow.
Use the selected release's `SHA256SUMS` to check downloads. Personal credentials
and research state are not included.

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

For built-in PDF/raster processing or user-written Python, SQL or C++ research, Docker must already be running
Linux containers. Open **Research → Code → Research runtime → Build research
runtime**, or run `python -m quantlab research-runtime --build`. This explicit
setup downloads the pinned image and scientific dependencies. QuantLab2 does
not install Docker or change Windows features or security settings. Core models,
data inspection, HTML/plain-text extraction, text features, preparation and
projects work without this optional image.
See [runtime setup](docs/RESEARCH_RUNTIME.md) and
[saved workflows](docs/RESEARCH_WORKFLOWS.md).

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
Windows user. Enabled IBKR connections and user-declared browser feeds request
sign-in when their session needs it. An installed Gateway does not replace IBKR
login, MFA, account permissions or market-data entitlements.

You can also copy [the config example](examples/api-config.example.json) to
`QuantLab2.api-config.json` and [the environment template](.env.example) to `.env`.
Fill in your own values, then import the config through Setup or the terminal:

```powershell
python -m quantlab setup --config QuantLab2.api-config.json
```

The [setup guide](docs/SETUP_CONFIG.md) describes the format. Personal config
files, credentials, local datasets and backups are ignored by Git.

## Run a study

Open **Research** to create a hypothesis project, link selected snapshots,
prepare features, run code or test a signal using the C++ models. Use **Explorer**
to inspect tables, raw collections and retained imagery. Save variants and
compare their exact inputs, then reproduce the retained work without refetching.
The [source audit](docs/DATA_SOURCE_COVERAGE.md) maps the original plan to each
implemented subset, import path and remaining external access restriction.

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
see [the sandbox guide](docs/SCRIPT_SANDBOX.md). Recorded full-suite evidence
includes 1,030 passing tests. [Validation records](docs/VALIDATION.md) describe their scope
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
