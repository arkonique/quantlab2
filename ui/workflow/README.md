# Workflow frontend

The local React/ReactFlow editor mounts through `window.QuantLabWorkflow.mount(container, options)` and exposes `dispose()` and `openGraph(id)`. App routing, API authentication, provider credentials and the native shell remain outside this bundle.

From this directory:

```sh
npm ci --ignore-scripts
npm run build
npm test
```

The build emits packaged `web/workflow.js`, CSS, license notices and an asset manifest. No CDN scripts or telemetry are used. Runtime plots reuse the packaged strict Plotly renderer; maps/raster previews use the existing Explorer instance.

`tests/*.test.mjs` runs the same source harnesses as `python -m unittest tests.test_workflow_ui`. Checks cover typed inputs, immutable graph history, safe paths, data/plot wires, publication review, stale async/run selection, forms, file headers and result paths. They use in-memory compilation for React form checks. Real browser layout, pointer interaction, rendering, downloads and native file selection are separate checks.

Graph state contains requests and immutable data references, not provider credentials or source-file bytes. Edits never run providers or models. Text publication requires an explicitly reviewed retained preview. Generic numeric model arrays use ordinal axes; only event times attached to the actual output rows can supply their time axis. Source clocks and masks remain part of retained backend receipts.
