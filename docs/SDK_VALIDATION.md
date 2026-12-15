# SDK package validation

The Python wheel and C/C++ ZIP expose the same platform implementation as the current desktop/terminal source. They are Windows x64/AVX2 packages, not cross-platform binaries or a rewrite of the orchestration layer in C++.

## Executed checks

- **101 focused Python tests:** 99 passed, two existing Docker skips. This includes CLI encoding, the SDK protocol/platform, resource discovery, user paths, native resampling, graphs and workflows.
- **13 SDK platform tests:** all public Service bindings, a real subprocess, binary import/download, Boolean False, exact large integers, error sanitization, frame bounds and native graph reproduction passed.
- **Five live C ABI tests:** allocation/ownership, CLI/native numerical parity, threaded calls, full-platform access and exact large integers passed.
- **Relocated CMake consumers:** fresh external C and C++ executables configured using `find_package(QuantLab2)`, inherited the exported language requirement, linked the packaged import library and executed. The compiled C++ client accessed all 140 provider catalog entries through the local platform host.
- **Actual wheel installation:** `pip --no-index --no-deps` into a fresh environment; Python `-I` from a temporary working directory with checkout reads and network calls blocked by audit guards. Verified bundle manifests/source snapshots, native pricing and block bootstrap, 140 source definitions, 60 model definitions, 149 operation declarations, all eight PDF downloads, installed CLI, a 19-node retained-real-data graph, cold-process reproduction, native MSVC custom-node compilation/cache, and the local JSON-lines host.
- **Artifact integrity:** exact wheel RECORD hashes, C++ ZIP file manifest, included runtime notices and SHA-256 sidecars. All previous release artifacts are retained.
- **Privacy:** scanned the candidate wheel against 29 private values from the local environment file; zero matches. Private root configuration/state, books and the unrelated user document were excluded.

The 149-operation inventory consists of all 125 public Service methods, 22 official application helpers and two discovery methods. Every declared binding/signature was checked. Live provider requests, credential writes, notifications and destructive operations were not executed merely to test API coverage.

## Validation boundaries

The offline installation deliberately did not resolve optional dependencies. The pinned NumPy/SciPy `[full]`/`[solver]` extra and HiGHS solves were not executed in that environment. Docker research jobs, interactive GUI behavior, live providers, broker login/MFA and Windows notification delivery were also outside this package check. These keep their existing application prerequisites and limitations; exposing their operations does not establish a new live-provider or release-wide certification.

The earlier full Python discovery run had unrelated credential/environment and dated-fixture failures; see [strategy-testing validation](STRATEGY_TESTING_VALIDATION.md). The focused SDK checks are passing, and no vault, Windows security, registry or startup settings were changed.

## Reproduce

After building the app binaries and C++ SDK:

```powershell
python -m unittest tests.test_platform_sdk tests.test_python_resources tests.test_user_paths tests.test_resampling_reference tests.test_resampling_nodes tests.test_research_graphs tests.test_research_workflows -v
python sdk/cpp/tests/test_sdk.py --core build/quantlab-core.exe
powershell -NoProfile -File sdk/cpp/tests/validate-consumer.ps1
python scripts/package_modules.py --output build/sdk-candidate
python scripts/verify_module_packages.py --directory build/sdk-candidate --output build/installed-sdk-validation.json
```

Local evidence is retained under `build/` (SDK ABI/consumer proof, installed-wheel proof, focused test log and privacy check). Release checksums identify the exact downloadable bytes. The release workflow repeats the build, focused checks, package installation and consumer checks on a clean Windows runner before creating the three download choices.
