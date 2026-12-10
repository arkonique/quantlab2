# Research & Listener visual graph frontend

Local React / ReactFlow visual node editor mounted through `window.QuantLabWorkflow.mount(container, options)` (exposing `dispose()` and `openGraph(id)`). It powers both the **Research** workbench and **Listeners → Signal Studio**, enforcing strict color-coded port types (`Table`, `Series`, `OHLCV`, `Float`, `Int`, `Bool`, `Text`, `Array`, `Image`, `Model`, `Plot`, `Signal`, `Object`), rendering in-node sliders wired to typed parameter ports, and embedding live **Interactive Display** cards (searchable tables, candlestick charts, and plots with trendlines and data-tips). App routing, API authentication, provider credentials, and the native Win32 shell remain outside this bundle.

From this directory:

```powershell
npm ci --ignore-scripts
npm run build
npm test
```

`npm run build` outputs the packaged `web/workflow.js`, `web/workflow.css`, license notices, and asset manifest with zero CDN scripts or telemetry. Runtime charts reuse the locally packaged strict Plotly renderer, and maps/rasters reuse the local Explorer module.

`tests/*.test.mjs` runs the same source test suite invoked by `python -m unittest tests.test_workflow_ui`, covering typed sockets, immutable graph history, safe field paths, data/plot wiring, text-publication review gates, stale run selection, and forms. Saved graph JSON holds node requests and immutable dataset references—never credentials or raw source bytes—and editing a graph never triggers provider fetches or model runs.
