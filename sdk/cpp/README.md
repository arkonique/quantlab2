# QuantLab2 C and C++ SDK

The Windows x64 SDK has two interfaces:

* `quantlab2::Engine` calls every numerical method in the existing QuantLab2 C++
  dispatch in-process. It needs no Python. It includes pricing, risk, portfolio,
  statistics and strategy tests, technical indicators, ML, NLP and vision.
* `quantlab2::PlatformClient` accesses the complete application platform through
  its installed Python host: providers and configuration, datasets, projects,
  workflows, custom nodes, plots, exports and the other public service methods.
  It uses the same platform implementation as the GUI and CLI. Python coordinates
  these services; native methods retain their existing C++ computation paths.

The SDK does not require a running GUI or a web server. Platform calls run with
the current user's normal file and credential privileges. Use a separate user
home for experiments; the SDK never chooses or clears an existing home for you.

## Use the prebuilt package

Install the accompanying QuantLab2 Python wheel into Python 3.12 or newer when
using full platform features. Numerical-only C/C++ programs do not need it.
Windows x64 and the Microsoft Visual C++ x64 runtime are required. The native
build uses AVX2; the CPU must support AVX2. Keep the vendor runtime DLLs with
`quantlab2.dll`. Put all SDK `bin` DLLs beside your application executable, or add
that `bin` directory to the application's DLL search path before process startup.
No installer or registry changes are required by this SDK.

Configure a consumer with the extracted package's absolute root:

```powershell
cmake -S examples -B build -DCMAKE_PREFIX_PATH=C:/SDK/QuantLab2
cmake --build build --config Release
```

The exported targets are `QuantLab2::core` and `QuantLab2::platform` (the platform
target also links the core). `find_package(QuantLab2 2 CONFIG REQUIRED)`
uses relocatable CMake files; the import target does not reference this repository
or the build machine's dependency paths. Public headers require C++17; the
implementation is C++20. A C-compatible header is also included.

```cpp
#include <quantlab2/quantlab2.hpp>

auto price = quantlab2::Engine::call("pricing",
    R"({"spot":100,"strike":100,"rate":0.05,"volatility":0.2,"maturity":1})");

quantlab2::PlatformClient platform(
    "C:/Python312/python.exe", "C:/Users/me/AppData/Local/QuantLab2");
auto operations = platform.call("sdk.capabilities");
auto sources = platform.call("catalog");
// Positional args and named kwargs are JSON arrays/objects:
auto stored = platform.call("workflow", R"(["WORKFLOW_ID"])");
```

Results are JSON strings to support your preferred JSON library. Native requests
have exactly the same `{method, params}` protocol, validation, numerical methods
and defaults as `quantlab-core.exe`. Platform method names and signatures are
listed by `sdk.capabilities`/`operations`; private names are rejected by the host.
Use the discovered service signatures rather than assuming convenience-client
signatures. A false research finding is a valid result, not a transport error.

The full-platform wire preserves bytes as
`{"$ql2_type":"bytes","encoding":"base64","data":"...","size":N,"sha256":"..."}`,
tuples as `{"$ql2_type":"tuple","items":[...]}`, and dictionaries containing the
reserved tag as `{"$ql2_type":"dict","items":[[key,value],...]}`. Ordinary JSON
values are unchanged. Integers outside the exactly representable JSON-double
range are tagged `{"$ql2_type":"integer","decimal":"9007199254740993"}` on
output. The same tag is accepted as input, and caller-supplied raw JSON integer
tokens are preserved exactly. The C++ interface retains these tagged objects;
decode them when consuming binary files, and use the same tags for binary input.

## Ownership, errors and execution

The C ABI is version 1 (`ql2_abi_version`). Initialize each `ql2_buffer` to
`{NULL,0}` and release it with `ql2_buffer_free` even on failure. The allocator
never crosses a CRT ownership boundary. Buffer size excludes the terminating
NUL; the buffer-free function clears both fields and tolerates a null pointer.
Output buffers must be empty before reuse. C++ RAII wrappers free every result
and throw `quantlab2::Error` on nonzero status, retaining the JSON error payload.
No C++ exception crosses the C ABI.

Engine calls are serialized around the shared native/vendor runtime state.
Each platform client serializes its own calls to one persistent, hidden Python
process. The process is launched directly, without a shell. Do not destroy a
client while another thread is calling it. Requests/responses are bounded:
native requests 32 MiB; platform requests 128 MiB and responses 256 MiB. A call's
timeout defaults to 120 seconds and can be set to 1–3,600,000 milliseconds.
Timeout terminates the host; create another client to continue. An interrupted
operation can already have committed user data, so inspect its receipts before
retrying a write. A timeout does not imply rollback.

## Build from the source repository

Fetch/build the existing native dependencies first with
`scripts/build-core.ps1`. Configure this directory with an x64 MSVC
developer shell and CMake. `QL2_SOURCE_ROOT`, `QL2_DEPS_DIR` and
`QL2_TALIB_LIBRARY` override source/dependency locations. Then:

```powershell
cmake -S sdk/cpp -B build/sdk-cpp -DCMAKE_BUILD_TYPE=Release
cmake --build build/sdk-cpp --config Release
cmake --install build/sdk-cpp --config Release --prefix build/sdk-cpp/install
```

The library compiles the existing core translation unit with only its CLI
entry point omitted. Numerical formulas and dispatch are not copied. TA-Lib is
linked statically; OpenCV is linked through its import library. LightGBM and
ONNX retain the core's dynamic APIs; their DLLs are loaded from the SDK library
directory using absolute paths. All three vendor runtime DLLs are installed in
`bin`. Retain the accompanying third-party license notices when redistributing.
