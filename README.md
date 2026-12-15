# QuantLab2

Local C++20 quantitative research workstation for Windows Desktop and Terminal.

## Architecture & capabilities

- **C++20 Compute Core (`quantlab-core.exe`)**: Compiled with `/O2 /openmp /arch:AVX2` and DirectCompute D3D11 HLSL GPU support, linked against **Eigen 3.4**, **Boost.Math 1.87**, **TA-Lib 0.6.4**, **OpenCV 4.12 C++**, **Microsoft LightGBM 4.7**, and **Microsoft ONNX Runtime 1.32**. Two optimization methods (`cvar_optimize`, `convex_calibrate`) use native HiGHS through the pinned solver adapter.
- **Research Canvas (`Research`)**: Node-based research workbench supporting up to **100 nodes** and **500 edges** with strict color-coded typed sockets (`Table`, `Series`, `OHLCV`, `Float`, `Int`, `Bool`, `Text`, `Array`, `Image`, `Model`, `Plot`, `Signal`).
- **Node Library**: Balanced divisions for **Data Sources** (140 catalog entries), **Data Engineering**, **Logic & Control Flow** (`AND`/`OR`/`NOT`/`XOR`, comparisons, crossovers, arithmetic, `If / Else`, `Switch`, `Condition Gate`, `For Each`, `While Loop`), **Technical Analysis** (112 C++20 TA-Lib & Eigen indicators), **Statistics & Econometrics**, **Machine Learning & AI** (LightGBM, OpenCV ML, Eigen PCA/K-Means/GMM/Anomaly Detection, ONNX Runtime inference), **Computer Vision & Imagery** (object detection, auto-labeling, segmentation, contours, optical flow, spectral NDVI), **Natural Language & Text** (TF-IDF, NMF topics, similarity, sentiment, reviewed extraction), **Quantitative Finance** (60 methods), **Visualizations** (32 presets), and **Code & Custom**.
- **Node-Based Signal Listeners (`Listeners`)**: Wire any research nodes into two dedicated notification types—**Metric Notification** (threshold/range alerts on any calculated metric) and **Signal Notification** (classifying products as **Bullish**, **Bearish**, or **Hold** with notifications like `"QQQ is Bullish"`)—plus **Threshold Trigger**, **Condition Gate**, **Log Event**, and **Webhook Dispatch**, evaluated on schedule by `quantlab-listener.exe` with 100% native C++20 WinRT Windows notifications (`QuantLab2.Desktop`, zero PowerShell) and optional Windows sign-in startup configurable during installation or in **Setup** / **Listeners**.
- **Custom Nodes (`custom_nodes/`)**: Import `.py` or `.cpp` functions; typed Python nodes compile to cached native C++20 binaries via AST-to-C++20 + MSVC (`<UserData>\cache\compiled_nodes\`).
- **Strategy Testing & Robustness**: Native permutation tests, moving/circular/stationary bootstrap distributions, paired benchmark tests, empirical Monte Carlo path stress, family corrections and scalar decisions. [Guide](docs/STRATEGY_TESTING.md) and [two real-data workflow examples](examples/strategy_testing/README.md).
- **One-Click Bundled End-to-End Studies**: Load 8 real-data studies from **Projects**. Five are supported out of sample and three are not. The case-studies manual records each result with full diagnostic plots and build-from-scratch tutorials (including live Signal & Metric Listener deployment).
- **Desktop & Terminal**: Native WebView2 host (`QuantLab2.exe`) with integrated top bar, plus a 116-command CLI (`python -m quantlab`) and Python SDK (`LocalClient` / `APIClient`).

Single-user local workstation; broker order submission is not implemented. See [limitations](docs/manuals/LIMITATIONS.md).

## Choose an interface

| Package | Purpose |
| --- | --- |
| Windows setup EXE / portable ZIP | Desktop application and terminal CLI. |
| Python wheel (`quantlab2-...-win_amd64.whl`) | Full platform API, CLI, native engine and bundled resources; import `quantlab`. |
| C/C++ SDK ZIP (`QuantLab2-...-cpp-windows-x64.zip`) | Linkable native DLL, C ABI, C++ wrappers and CMake targets, plus the accompanying Python wheel for full platform services. |

The native C++ calculation library works without Python. The C++ platform client uses the same Python orchestration as the app for providers, persistence, workflows and other services. Both SDKs expose the complete application API. See [installation, examples and prerequisites](docs/SDK_PACKAGES.md).

## Install

Download the Windows setup EXE, portable ZIP or language package from [GitHub Releases](https://github.com/arkonique/quantlab2/releases/latest) and verify its SHA-256 checksum. This tree is source version 2.12.0; the release page lists the artifacts available for each published version.

The installer provisions native C++20 runtime DLLs (`opencv_world4120.dll`, `lib_lightgbm.dll`, `onnxruntime.dll`, Visual C++ Redistributable), checks for 64-bit Python 3.12+, MSVC C++20 Build Tools, and WebView2 Runtime, configures your **User Data Folder** (`%LOCALAPPDATA%\QuantLab2\state`), CPU/GPU/memory budget, and optional **Windows sign-in startup for the Listener Engine** (editable later in **Setup** or **Listeners**), and optionally installs Cython and IBKR Client Portal Gateway (unchecked by default; no admin rights required).

Release notes: [2.12.0](docs/releases/2.12.0.md). Earlier releases remain available in GitHub Releases.

## Build from source

Requirements: 64-bit Windows, Python 3.12+, Visual Studio Build Tools (**Desktop development with C++**), and [WebView2 Runtime](https://developer.microsoft.com/microsoft-edge/webview2/).

```powershell
python -m pip install -r requirements-solver.txt
.\scripts\build-core.ps1
.\scripts\build-desktop.ps1
.\scripts\build-listener.ps1
.\build\QuantLab2.exe
```

Optional isolated code execution (Python, SQL, C++20, and PDF/raster extraction) requires Docker running Linux containers: build with **Projects → Code → Build research runtime** or `python -m quantlab research-runtime --build`.

Launch Terminal CLI or the background listener daemon directly:

```powershell
.\Start-QuantLab2.ps1 -Terminal
.\build\quantlab-listener.exe
```

## Quick CLI usage

```powershell
python -m quantlab doctor
python -m quantlab setup --config QuantLab2.api-config.json --dry-run
python -m quantlab catalog
python -m quantlab methods
python -m quantlab graphs
python -m quantlab run pricing --file examples/tutorials/pricing-parameters.json --hypothesis "SYNTHETIC exercise"
python -m quantlab listener-tick
```

## Manuals

- [User Manual](docs/manuals/USER_MANUAL.md) ([PDF](docs/manuals/pdf/USER_MANUAL.pdf))
- [Research Manual](docs/manuals/RESEARCH_MANUAL.md) ([PDF](docs/manuals/pdf/RESEARCH_MANUAL.pdf))
- [Case Studies](docs/manuals/CASE_STUDIES.md) ([PDF](docs/manuals/pdf/CASE_STUDIES.pdf))
- [Tutorial Workbook](docs/manuals/TUTORIAL_WORKBOOK.md) ([PDF](docs/manuals/pdf/TUTORIAL_WORKBOOK.pdf))
- [Reference Manual](docs/manuals/REFERENCE_MANUAL.md) ([PDF](docs/manuals/pdf/REFERENCE_MANUAL.pdf))
- [Custom Nodes Guide](docs/CUSTOM_NODES.md) ([PDF](docs/manuals/pdf/CUSTOM_NODES_GUIDE.pdf))
- [Strategy Testing Guide](docs/STRATEGY_TESTING.md) ([PDF](docs/manuals/pdf/STRATEGY_TESTING_GUIDE.pdf))
- [Scope & Limitations](docs/manuals/LIMITATIONS.md) ([PDF](docs/manuals/pdf/LIMITATIONS.pdf))
