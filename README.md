# QuantLab2

A local C++20 & GPU-accelerated quantitative research workstation for Windows Desktop and Terminal.

## Features

- **99% Native C++20 Compute Engine + GPU Acceleration**: Warm persistent C++20 daemon compiled with `/O2 /openmp /arch:AVX2` and DirectCompute (D3D11 HLSL) GPU shaders supporting AMD Radeon, NVIDIA, and Intel GPUs, respecting your configured CPU thread, GPU, and RAM budgets.
- **Automatic User Python → C++20 Compiler**: Typed Python custom nodes are automatically transpiled via Python AST to standalone C++20 and compiled with MSVC into cached native binaries (`<UserData>\cache\compiled_nodes\`), with optional Cython and transparent Python fallback.
- **Node-Based Signal Listeners & Windows Notifications**: Build signal listeners directly in the Workflow canvas (`Signal listener` node) or **Listeners** dashboard, score incoming text/news polarity in C++20 OpenMP with segregated positive/negative lexicons and evidence gating, and run them in the background via `quantlab-listener.exe` (Windows System Tray + native Windows 10/11 Toast notifications).
- **Liquid Glass Aurora Desktop UI**: Native Windows WebView2 workstation (`QuantLab2.exe`) with animated multi-orb aurora gradient, multi-tier frosted glass surfaces, subtle micro-grain textures, spring transitions, light/dark themes, domain-colored collapsible sidebar icons, and slim custom scrollbars (standalone browser webapp mode removed).
- **60 Native Numerical Methods**: Option pricing, volatility surfaces, multi-curve rates, portfolio construction, risk, time series, purged CV, and out-of-sample `forecast_comparison` (Clark-West & Diebold-Mariano).
- **Four Real-Data Bundled Studies**: Two empirically proven alternative-data price hypotheses (`wheat_positioning` CFTC COT + ERA5 Kansas weather → `WEAT`; `news_treasury_polarity` 4,400 Guardian articles segregated polarity + FRED `DGS20` → `TLT`) alongside two honest negative-control studies (`shipping_brent`, `tlt_news`).
- **Hardware-Aware Installer & AppData User Folder**: Choose your User Data Folder (default `%LOCALAPPDATA%\QuantLab2\state` for saves, cache, `.env`, custom nodes, workflows, and listeners), configure CPU threads / max memory / GPU acceleration, install optional Cython, and access direct official download links for all required toolchains (Python 3.12+, MSVC C++20 Build Tools, WebView2 Runtime).
- **140 Data Sources, 32 Visualization Presets, Paper Portfolios, Guided Tour & 6 Illustrated US Letter PDF Manuals**.

The application is a single-user research workstation. Broker order submission
is not implemented. See the [limitations](docs/manuals/LIMITATIONS.md) for data
coverage, product accounting and model assumptions.

## Install

Download the Windows installer (`QuantLab2-1.1.1-setup.exe`), portable ZIP, or NuGet package from the
[latest release](https://github.com/arkonique/quantlab2/releases/latest).
The installer checks for 64-bit Python 3.12+, MSVC C++20 Build Tools, and
Microsoft Edge WebView2 Runtime — providing direct clickable download links for
the latest versions of any missing prerequisite — lets you configure your User
Data Folder and CPU/GPU/memory compute limits, and optionally installs Cython
and the pinned solver packages into its private `.venv`.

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

[Release notes](docs/releases/1.1.1.md) summarize the 1.0.0 overhaul, 1.1.0 desktop and icon update, and 1.1.1 US Letter manuals.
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
.\scripts\build-listener.ps1
.\build\QuantLab2.exe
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

For the interactive terminal or background signal listener:

```powershell
.\Start-QuantLab2.ps1 -Terminal
.\build\quantlab-listener.exe
```

The desktop window owns its local loopback service and shuts it down on exit. Standalone browser webapp mode has been removed; use `QuantLab2.exe` directly or the Terminal CLI.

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
| `desktop/` | Native Windows WebView2 host (`QuantLab2.exe`) and Signal Listener daemon (`quantlab-listener.exe`) |
| `web/` | Dashboard, guided tour and exports UI |
| `data/` | Provider catalogs, model definitions and reference inputs |
| `examples/` | Synthetic studies, pipelines and export examples |
| `scripts/` | Builds, packaging and validation runners |
| `tests/` | Regression and integration tests |
| `docs/` | Manuals, source notes and validation records |
| `ios/` | Deferred SwiftUI client source; requires Mac build and signing |

## Documentation

- [User manual](docs/manuals/USER_MANUAL.md) ([PDF](docs/manuals/pdf/USER_MANUAL.pdf))
- [Research manual](docs/manuals/RESEARCH_MANUAL.md) ([PDF](docs/manuals/pdf/RESEARCH_MANUAL.pdf))
- [Method, source and command reference](docs/manuals/REFERENCE_MANUAL.md) ([PDF](docs/manuals/pdf/REFERENCE_MANUAL.pdf))
- [Tutorial workbook](docs/manuals/TUTORIAL_WORKBOOK.md) ([PDF](docs/manuals/pdf/TUTORIAL_WORKBOOK.pdf))
- [Current limitations](docs/manuals/LIMITATIONS.md) ([PDF](docs/manuals/pdf/LIMITATIONS.pdf))
- [Custom function nodes](docs/CUSTOM_NODES.md) ([PDF](docs/manuals/pdf/CUSTOM_NODES_GUIDE.pdf))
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
