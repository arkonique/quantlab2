# QuantLab2

A local C++20 & GPU-accelerated quantitative research workstation for Windows Desktop and Terminal.

## Features

- **Native C++20 Compute Core**: All numerical, statistical, technical-analysis, machine-learning, computer-vision, and text-matrix computation runs natively inside `quantlab-core.exe` linked against **Eigen 3.4**, **Boost.Math 1.87**, **TA-Lib 0.6.4**, **OpenCV 4.12 C++**, **Microsoft LightGBM 4.7**, and **Microsoft ONNX Runtime 1.32**, with OpenMP multithreading and DirectCompute GPU acceleration.
- **Typed Visual Research Workbench**: Node-based research canvas (**Research**) supporting up to 100 nodes and 500 edges with color-coded typed ports (`Table`, `Series`, `OHLCV`, `Float`, `Int`, `Bool`, `Text`, `Array`, `Image`, `Model`, `Plot`, `Signal`, `Object`) and strict connection validation.
- **General-Purpose Node Library**: Balanced divisions for **Data Sources**, **Data Engineering**, **Logic & Control Flow** (`AND`/`OR`/`NOT`/`XOR`, comparisons, crossovers, arithmetic, `If / Else`, `Switch`, `Gate`, `For Each`, `While Loop`), **Technical Analysis** (105+ TA-Lib and C++20 indicators on typed `Series`/`OHLCV` inputs), **Statistics & Econometrics**, **Machine Learning & AI** (LightGBM, Random Forest, SVM, MLP, AdaBoost, KNN, Naive Bayes, K-Means, GMM, PCA, Anomaly Detection, ONNX Runtime inference), **Computer Vision & Imagery** (object detection, auto-labeling, segmentation, contours, morphology, optical flow, spectral indices), **Natural Language & Text** (TF-IDF, similarity, NMF topic modeling, clustering, summarization, entity extraction), **Quantitative Finance** (60 methods), **Visualizations**, and **Code & Custom**.
- **Node-Based Signal Listeners & Native Windows Notifications**: Dedicated **Listeners** studio where any node graph wires into triggers and notification/log/webhook outputs, evaluated on schedule by `quantlab-listener.exe` and delivered as native **QuantLab2** Windows notifications.
- **Frameless Windows Desktop Shell**: Native WebView2 application (`QuantLab2.exe`) with an integrated title bar, auto-collapsing navigation rail, high-DPI icon, and automatic native C++ library provisioning during installation.
- **Automatic Python → C++20 Custom Node Compiler**: Typed Python custom nodes are transpiled via AST to C++20 and compiled with MSVC into cached native binaries (`<UserData>\cache\compiled_nodes\`).
- **Four Real-Data Bundled Studies**, **140 Data Sources**, **32 Visualization Presets**, **Guided Tour**, and **6 PDF Manuals**.

The application is a single-user research workstation. Broker order submission
is not implemented. See the [limitations](docs/manuals/LIMITATIONS.md) for data
coverage, product accounting and model assumptions.

## Install

Download the Windows installer (`QuantLab2-2.9.0-setup.exe`), portable ZIP, or NuGet package from the
[latest release](https://github.com/arkonique/quantlab2/releases/latest).
The installer verifies and installs all required C++20 native runtime libraries
(`opencv_world4120.dll`, `lib_lightgbm.dll`, `onnxruntime.dll`, Visual C++ Redistributable),
checks for 64-bit Python 3.12+, MSVC C++20 Build Tools, and Microsoft Edge WebView2 Runtime,
lets you configure your User Data Folder and CPU/GPU/memory compute limits, and optionally
installs Cython and the pinned solver packages into its private `.venv`.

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

See [release notes](docs/releases/2.9.0.md) for version history and distribution files.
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

The desktop window owns its local loopback service and shuts it down on exit. Use `QuantLab2.exe` or the Terminal CLI.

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
