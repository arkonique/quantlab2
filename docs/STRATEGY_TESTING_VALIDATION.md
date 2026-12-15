# Strategy-testing validation

The additions were built against the current 2.11.3 checkout at `fe2a362`, after reviewing the redesigned typed canvas, current native compute stack, listeners, compiled custom nodes and eight existing studies. Existing saved state was not migrated or rewritten. The previous project engine was backed up before deploying the tested engine to `build/quantlab-core.exe`. No registry, startup, service, credential, provider or security configuration changes were made.

## Passing checks

| Check | Result |
| --- | --- |
| Independent C++ numerical oracles | 16 passed: hand-enumerated exact nulls, randomized plus-one p-values, block boundary invariants, paired sampling, unit scaling, undefined inference, positive drawdown and first-passage ruin. |
| New adapter, port and saved-input tests | 20 passed, including timestamp alignment, missing-data rejection, nullable inference, False decisions, correction sockets and replay identities. |
| Combined new and existing native workbench/graph/workflow suite | 85 tests: 83 passed, 2 existing Docker skips. |
| Installed project engine smoke/regression | All 36 new numerical/adapter tests passed against the actual default engine path. |
| Frontend | 107 tests passed, including actual App retained-output selection and rejection of a stale response for another selected result. |
| Real-data graphs | Both imported, validated, completed and cold-reopened; all nine native statistics steps actually reran with matching hashes. No provider calls. |
| Build and assets | C++20 release build and UI build passed. Native runtime DLLs and existing CSS bytes unchanged. Asset manifest hashes verified. |

The frontend baseline had 84 passes and 10 failures before this work. Those assertions referred to older group names, plot counts, custom-node placement and permissive sockets. They were updated to match the already-committed 2.11.3 architecture; existing UI behavior was not changed to satisfy them.

## Wider suite boundaries

The full Python discovery run executed **2,031 tests: 1,833 passed, 17 skipped, 11 failed and 170 errored**. This is not a clean full-suite pass. Classification of the 181 failing cases found:

- 163 direct failures of Windows DPAPI credential or HTTP-token setup in the restricted execution context.
- 16 downstream setup/config failures after those credential writes could not complete.
- One installer subprocess returned no JSON output. The current shell's Restricted execution policy is a likely cause; that traceback did not preserve the child's stderr, so the cause is not proved by the log alone.
- One pre-existing paper test uses fixed December 6 quotes with a seven-day freshness policy against the execution host's December 15 clock. Staleness is reported before the test's expected same-time conflict.

The implicated vault, setup, installer and paper implementation/test files are unchanged from HEAD. No failure traceback implicated the new resampling implementation. This classification is not a rerun of the complete old checkout and does not establish that all unrelated features are healthy in another environment. Credentials and Windows security were left unchanged.

Manual desktop visual inspection was not completed. The browser automation host was unavailable, and automatic approval review blocked selecting the user's unrelated personal Edge window. The temporary isolated QA server was stopped. Automated React, typed-port, graph and numerical checks passed; the illustrated guide uses a clearly labeled workflow schematic and actual result plots rather than claiming a browser screenshot.

## Evidence

Local, ignored artifacts under `build/` retain the numerical and regression logs, full discovery log, sanitized failure classification, original-engine backup/deployment hashes, actual example execution receipts, frontend baseline/final logs and guide rendering review. The source examples and their price provenance are in [examples/strategy_testing](../examples/strategy_testing/README.md).

The path simulator is empirical historical resampling, not a forecast. Follow-up hypotheses designed after reading these results remain exploratory. Original vendor publication/correction timestamps and execution costs are not established by the example data. Exact reproduction requires unchanged binary, DLL and adapter identities.
