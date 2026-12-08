# Data explorer

Open **Data explorer**, choose a saved snapshot, select a view and its fields, then **Render**. Source requests remain in Sources; the explorer reads saved local data. Changing a field marks the view as changed and disables saving/exporting until it is rendered again.

**Inspect retained raw data / assets** adds record arrays found in the provider’s original response. Collection and field paths are component arrays, not executable expressions. Field types are inspected in the first 1,000 rows, with a 240-field limit. The row table shows 50 rows per page and up to 24 fields; CSV includes all discovered fields. The initial collection preview contains at most 1,000 evenly spaced rows.

Some providers retain JSON as text. The explorer decodes at most two JSON-text layers, each limited to 24 MiB; raw collection paths address that decoded JSON. The original retained value and its stored `raw_hash` stay unchanged. XML, malformed JSON and other non-JSON text remain text; their normalized records can still be plotted.

## Views

| Family | Views | Inputs |
|---|---|---|
| Time series and prices | Line, area, bar, candlestick with optional volume, OHLC | X/time, value or open/high/low/close; optional series |
| Distributions and relationships | Scatter, bubble, histogram, 2D histogram, box, violin, correlation | Numeric fields; optional groups, bubble area or numeric color |
| Grids and 3D | Heatmap, contour, surface, 3D scatter, triangulated mesh | X/Y/Z; heatmap categories are allowed |
| Composition and flows | Pie, donut, treemap, sunburst, waterfall, polar, ternary, Sankey | Labels, values, parents, source/target or component fields |
| Geography | 2D map, globe, grouped tracks, country choropleth | Longitude/latitude, supported GeoJSON geometry or ISO-3/ADM0 country codes |
| Assets | Image, scalar/RGB TIFF, georeferenced raster overlay | Retained PNG/JPEG/TIFF bytes, with usable georeferencing for overlays |
| Inspection | Table | Any saved record collection |

Unavailable choices state their field requirements. Selecting a type does not infer a trading signal. Mesh triangles are inferred by the renderer, rather than observed connectivity. Ternary values must be nonnegative and have a positive total. Hierarchical values are each node’s own contribution; descendants add to their parent. Labels must be unique in pie and hierarchical views.

## Sampling, missing values and clocks

The default limit is 5,000 examined rows; the maximum is 20,000. Larger collections use evenly spaced samples including both endpoints. Counts distinguish total, examined, plotted, excluded and not sampled. Distributions and aggregations describe examined rows, rather than the entire source when sampling is active. Meshes are limited to 5,000 points, grids to 250,000 cells and maps to 300,000 retained vertices.

Numeric text accepts decimal/scientific notation. Blank values, booleans, locale-formatted numbers and nonfinite values are not silently converted. Invalid timestamps, coordinates and OHLC ranges are excluded with counts. Lines retain gaps where a selected Y value is invalid. Signed prices are supported on linear OHLC axes; log axes exclude nonpositive prices. Date-only values represent calendar dates; full timestamps need a timezone.

Duplicate grid cells and countries require an explicit sum, mean or count aggregation. Missing cells stay missing. Correlation uses complete rows across the selected numeric fields and leaves constant-field correlations missing. Track groups remain separate; an invalid row breaks its group’s track. Straight segments connect sampled observations and do not establish the unobserved traveled path.

Point inspection includes original source-row identity, dataset ID, provider, retrieval time and discovered event/publication/units fields. Unknown publication time remains unknown. Retrieval time is not substituted for publication time. The source panel retains snapshot hashes, provider warnings and simulation labels.

## Maps and image pixels

MapLibre supplies a real GPU map/globe. The local Natural Earth 110m basemap contains 177 contemporary country features; it is coarse reference geography, not historical boundaries or a complete inventory of small islands. Country joins use ISO-3 or Natural Earth ADM0 codes. Sentinel values such as `-99` do not identify a country. Basic geometry checks cover coordinate bounds, minimum positions and closed polygon rings, not full topology.

The image viewer reads `/api/datasets/<id>/raw`. It accepts retained PNG, JPEG or TIFF bytes; it does not follow arbitrary asset URLs. Display is limited to 1,024 pixels per side. TIFF display uses nearest-neighbor sampling. Scalar-band inspection shows raw pixel values, sampled min/max and nodata counts; no physical calibration is inferred. RGB uses the TIFF photometric conversion. Uniform unsigned RGB16 is scaled from its complete 16-bit range to 8-bit; other RGB precision/format combinations require scalar-band inspection. RGB retains decoder alpha; separate TIFF nodata tags are not applied to RGB.

TIFF decoding is bounded by input bytes, 16,384 pixels per side, 64 million source pixels, 16 bands and 128 MiB estimated uncompressed samples. Browser/codec support may still reject a specific compression. TIFFs without a CRS or affine transform remain viewable as native pixels.

Geographic overlays support EPSG:4326, EPSG:3857 and WGS84 UTM zones (EPSG:32601–32660 / 32701–32760). Affine transforms account for nonzero tiepoints, rotation and PixelIsPoint. The overlay densifies its source perimeter and inverse-warps display pixels into Mercator; it does not stretch projected pixels into longitude/latitude corners. Unsupported CRS, singular/inconsistent georeferencing, polar areas beyond Mercator bounds and global/antimeridian images stay in native pixel view. This is a bounded browse renderer, not a general GIS reprojection pipeline.

## Saved plots and exports

**Save plot** creates an immutable `quantlab2.plot.v1` definition via `/api/plots`. It records dataset and records/raw hashes, collection path, field mappings, options and renderer versions. It contains no credentials, executable code or copied source observations. Reopening verifies the immutable source identity. Saving changes creates another definition. **Spec JSON** downloads the same renderer-independent definition; **Import plot JSON** reopens it when the referenced dataset exists in the workspace.

PNG exports include source and quality details. Map PNGs contain the actual canvas and a Natural Earth/source footer; interactive popups and controls are not exported. SVG is available for Plotly charts; WebGL traces can be raster images embedded in that SVG. Maps and TIFF pixels export as PNG. CSV contains the plotted source rows with proper quoting. Spreadsheet safety is enabled by default and prefixes formula-like text; turn it off for exact source text. Numeric negatives remain numeric.

The public UI bridge is `QuantLabExplorer.mount(container, {datasets, api?})`, `open(dataset_id, spec?)`, `openPlot(plot_id)` and `dispose()`. App callers can use `QuantLabApp.openDataset(id)` / `openPlot(id)`. Navigation cancels source requests, discards stale completions and removes chart/map resources. No browser storage is used for source data or credentials.

## Local dependencies and policy

Pinned browser files and licenses are under `web/vendor`; `manifest.json` records their checksums. `scripts/vendor_explorer.py` reproduces the pinned assets without a package manager or executing vendor scripts. Runtime scripts, workers, basemap and source data are same-origin. There are no default remote styles, tiles, fonts, telemetry or Chart Studio links.

| Dependency | Pin | License |
|---|---|---|
| Plotly strict full browser bundle | 4.3.1 | MIT |
| MapLibre CSP browser build and worker | 5.24.1 | BSD-3-Clause, with bundled notices |
| GeoTIFF.js | 3.0.5 | MIT |
| Proj4.js | 2.23.0 | MIT, with retained notices |
| Natural Earth Admin 0 countries | 5.1.1 | Public domain |

The response policy allows a same-origin worker, blob/data images and embedded WebAssembly (`wasm-unsafe-eval` plus `data:` fetch for packaged decoders). JavaScript `unsafe-eval` and external script/connect origins remain absent. These are browser response directives; no Windows policy, registry or certificate-store setting is changed.

Primary references: [Plotly strict bundles](https://raw.githubusercontent.com/plotly/plotly.js/v4.3.1/dist/README.md), [MapLibre v5 globe](https://github.com/maplibre/maplibre-gl-js/blob/v5.24.1/developer-guides/globe.md), [GeoTIFF.js](https://geotiffjs.github.io/geotiff.js/), [Proj4.js](https://proj4js.org/), [Natural Earth terms](https://www.naturalearthdata.com/about/terms-of-use/).

## Validation boundary

`tests/test_explorer_ui.py` checks transforms, sampling, quality accounting, real TIFF decoding, projections and pinned assets. `tests/test_explorer_dom.py` executes actual UI handlers with a synthetic DOM and renderer stubs to check lifecycle, saves, stale requests and export bytes. These checks do not establish GPU appearance, browser image exports, native file selection or accessibility layout; those require real WebView/browser QA.
