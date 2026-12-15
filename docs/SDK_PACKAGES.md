# Python and C++ packages

QuantLab2 has three download choices: the Windows desktop/CLI application, an installable Python wheel, and a C/C++ SDK ZIP. The SDKs use the same platform and numerical implementation as the application. They include the strategy-testing nodes and do not require a source checkout, running desktop window or web server.

| Download | Use |
| --- | --- |
| `QuantLab2-VERSION-setup.exe` or `QuantLab2-VERSION-windows-x64.zip` | Desktop application and terminal CLI. |
| `quantlab2-VERSION-py3-none-win_amd64.whl` | Full Python platform API, CLI, native engine and bundled resources. Import package: `quantlab`. |
| `QuantLab2-VERSION-cpp-windows-x64.zip` | Linkable native DLL, C ABI, C++ wrapper, CMake targets, examples and the accompanying full-platform Python wheel. |

All current binary packages target **64-bit Windows with an AVX2-capable CPU**. They require the Microsoft Visual C++ x64 runtime. The Python platform requires **Python 3.12+**. The native C/C++ calculation library works without Python. The C++ full-platform client requires the accompanying Python package because provider access, persistence, workflow orchestration and other application services currently live in Python. Numerical work retains its existing native C++ paths; the two native HiGHS adapters use the pinned NumPy/SciPy runtime.

No credentials, personal databases, API configuration files, books, user workflows or existing user state are included. Package installation does not register startup tasks or change Windows registry settings. Existing provider access, free-feed coverage, vendor permissions, GPU availability and research-runtime requirements are the same as for the app.

## Install the Python package

Download the wheel from the GitHub release into your Downloads folder. In a new environment:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install ".\quantlab2-2.12.0-py3-none-win_amd64.whl[full]"
```

`[full]` installs the pinned NumPy/SciPy dependencies for the HiGHS allocation and constrained-calibration methods. The plain wheel contains the complete API and native engine, with those two adapters requiring the optional dependencies before execution. External tools retain their normal prerequisites: MSVC Build Tools for compiling custom nodes, Docker for isolated Python/SQL/C++ research or PDF/raster extraction, and API keys or sessions for providers that require them. Nothing silently substitutes a reduced numerical method when a dependency is absent.

The wheel includes its native executables/DLLs, method and provider catalogs, workflow examples, manuals and pictures, runtime recipes, custom-node compiler resources and application assets. Resources resolve from the installed package, independently of your working directory. Your mutable files use an explicit `home` or the normal app user-data directory; they are not written into site-packages.

```python
from pathlib import Path
from quantlab.platform_api import PlatformClient

ql = PlatformClient(home=Path.home() / "QuantLab2Research")
sources = ql.catalog()
methods = ql.methods()
contract = ql.operations()

# A numerical example with explicit inputs.
result = ql.run({
    "method": "pricing",
    "params": {
        "spot": 100, "strike": 100, "rate": 0.05,
        "volatility": 0.2, "maturity": 1, "option": "call"
    }
})
print(result)
```

`PlatformClient` exposes every public Service operation with its exact app signature, including data fetch/import/preparation, all models, graphs/workflows/replay, custom nodes, plots, news/text/imagery tools, paper research, provider setup, listeners and export. It also provides the official file/manual/job/backup helpers. Currently **149 operations** are discoverable. Call `ql.operations()` or inspect [the operation manifest](api/sdk-operations.json) for signatures; the manifest distinguishes Service methods from application helpers.

The generic interface is `ql.call("operation", *args, **kwargs)`. Direct attribute calls such as `ql.graph_capabilities()` use the same contract. Existing `LocalClient` and `APIClient` imports remain available. `LocalClient` retains its convenience signatures and now also supports `call()` and `operations()`; do not assume a convenience wrapper and a Service method have identical argument shapes.

For data-provider setup, inspect `ql.setup_wizard()`. To preview a private config import:

```python
preview = ql.import_setup_file("C:/private/QuantLab2.api-config.json", dry_run=True)
# Apply only after reviewing your own preview:
# ql.import_setup_file("C:/private/QuantLab2.api-config.json")
```

The CLI is available as `quantlab2` in the environment, or `python -m quantlab`. Pass `--home` to choose a separate research directory. Run `quantlab2 --help` for the existing command set.

## Use C++ without Python

Extract the SDK. It contains `include/`, `lib/`, `bin/`, `lib/cmake/QuantLab2/`, `examples/`, notices and `python/`. Keep all DLLs from `bin` together. A consuming CMake project can use:

```cmake
cmake_minimum_required(VERSION 3.20)
project(MyResearch LANGUAGES CXX)
find_package(QuantLab2 2 CONFIG REQUIRED)
add_executable(research main.cpp)
target_link_libraries(research PRIVATE QuantLab2::core)
```

Configure with `-DCMAKE_PREFIX_PATH=C:/SDK/QuantLab2`. The exported targets are relocatable and do not point at the development machine. Public headers require C++17; the library is built with C++20. C consumers use `quantlab2/quantlab2.h` and the import library.

```cpp
#include <quantlab2/quantlab2.hpp>
#include <iostream>

int main() {
    std::cout << quantlab2::Engine::call("pricing", R"({
        "spot":100,"strike":100,"rate":0.05,
        "volatility":0.2,"maturity":1,"option":"call"
    })") << '\n';
}
```

This calls the exact numerical dispatch used by `quantlab-core.exe`, including its pricing, portfolio, risk, statistics, resampling, technical-analysis, machine-learning, text and vision operations. It does not start a Python process. Requests use the existing `{method, params}` JSON contract, allowing your own JSON library without imposing another public dependency.

## Use the full platform from C++

Install the included wheel into a Python environment, using `[full]` for the solver dependencies. Link `QuantLab2::platform` and pass the **absolute** interpreter path and a private user-data directory:

```cpp
#include <quantlab2/quantlab2.hpp>

quantlab2::PlatformClient ql(
    "C:/Research/.venv/Scripts/python.exe",
    "C:/Research/QuantLab2Data"
);
auto contract = ql.call("sdk.capabilities");
auto sources = ql.call("catalog");
auto graphs = ql.call("research_graphs");
// Positional arguments and keyword arguments are JSON arrays/objects.
auto graph = ql.call("research_graph", R"(["YOUR_SAVED_GRAPH_ID"])");
```

The client owns one hidden local Python process over private stdin/stdout pipes. It does not open a network port or require the GUI. Calls share the same 149-operation contract as the Python platform API. The C++ wrapper manages buffers and the child process; no C++ exceptions cross the C ABI. Consult the included SDK README for C buffer ownership, timeouts, thread use and DLL deployment.

Plain results are JSON. Binary files use a tagged base64 object with byte count and SHA-256; tuples and dictionaries containing the reserved tag also have explicit representations. Integers outside JavaScript's exact integer range are represented as `{"$ql2_type":"integer","decimal":"9007199254740993"}`, preserving provider IDs and high-resolution timestamps. The operation manifest includes the wire schemas. The Python API returns normal Python bytes, tuples and integers directly.

The local SDK has the current user's application/file privileges. It is not the isolated custom-code runtime. Credential operations use the normal protected local vault; provider keys do not need to travel through a public service. Keep your home/config private. An interrupted or timed-out write may already have committed, so inspect its receipt before retrying; timeout does not mean rollback.

## Build packages from source

Build the existing native core, desktop host and listener, and the frontend as usual. Then build/install the C++ SDK with an x64 MSVC developer environment:

```powershell
cmake -S sdk/cpp -B build/sdk-cpp -DCMAKE_BUILD_TYPE=Release
cmake --build build/sdk-cpp --config Release
cmake --install build/sdk-cpp --config Release --prefix build/sdk-cpp/install
python scripts/package_modules.py
```

The packaging command writes the wheel and C++ ZIP to `releases/`, with exact file manifests and SHA-256 sidecars. Existing release artifacts are preserved. The wheel has a dependency-free PEP 517 build backend; `python -m pip wheel . --no-deps --no-build-isolation` also works after native binaries/assets have been prepared. Source archives require those normal native build steps before building a wheel.

Standard formats: [Python wheel specification](https://packaging.python.org/en/latest/specifications/binary-distribution-format/) and [CMake importing/exporting guide](https://cmake.org/cmake/help/latest/guide/importing-exporting/index.html). The supplied third-party notices accompany both packages, including [the pinned LightGBM license](https://github.com/lightgbm-org/LightGBM/blob/v4.7.0/LICENSE).
