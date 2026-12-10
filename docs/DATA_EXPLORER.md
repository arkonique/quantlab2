# Data Explorer and Canvas Visualizations

QuantLab2 provides two complementary ways to inspect local research data visually without contacting external providers:

1. **Data explorer**: the full interactive charting, mapping, raster inspection, and plot-authoring workspace backed by Plotly, MapLibre, GeoTIFF.js, and Proj4.js.
2. **Research canvas Interactive Display and Plot nodes**: inline canvas inspection widgets and automated folder exports built directly into visual **Research** graphs ([RESEARCH_GRAPHS.md](RESEARCH_GRAPHS.md)).

## Using Data explorer

Open **Data explorer**, pick a saved local snapshot, choose a visualization type and field mappings, and click **Render**. Source fetching stays in **Sources**; the explorer reads only saved local snapshots. Editing any field mapping marks the current view as stale and disables saving or exporting until you render again.

Toggle **Inspect retained raw data / assets** to explore record arrays nested inside a provider's original response. Collection and field paths are structured component arrays rather than executable expressions. Schema inspection samples the first 1,000 rows (up to 240 discovered fields). The browser table displays 50 rows per page across up to 24 visible columns, while CSV export writes all discovered fields. Initial collection previews display up to 1,000 evenly spaced rows.

When a provider stores JSON encoded inside a text string, Explorer decodes up to two JSON-text layers (at most 24 MiB each) so raw collection paths can inspect nested structures while keeping the stored raw payload and `raw_hash` untouched. XML, malformed JSON, and other text payloads remain plain text, and their normalized records remain plottable.

## Supported Explorer views

| Family | Views | Required inputs |
| --- | --- | --- |
| Time series and prices | Line, area, bar, candlestick (with optional volume), OHLC | X/time and value or open/high/low/close; optional grouping series |
| Distributions and relationships | Scatter, bubble, histogram, 2D histogram, box, violin, correlation | Numeric fields; optional groups, bubble area, or numeric color |
| Grids and 3D | Heatmap, contour, surface, 3D scatter, triangulated mesh | X, Y, and Z (categorical X/Y allowed for heatmaps) |
| Composition and flows | Pie, donut, treemap, sunburst, waterfall, polar, ternary, Sankey | Labels, values, parents, source/target, or ternary component fields |
| Geography | 2D map, 3D globe, grouped tracks, country choropleth | Longitude/latitude, supported GeoJSON geometry, or ISO-3/ADM0 country codes |
| Assets | Image, scalar/RGB TIFF, georeferenced raster overlay | Retained PNG, JPEG, or TIFF bytes (with supported georeferencing for overlays) |
| Inspection | Table | Any saved record collection |

Views whose input requirements are not met explain the missing field types directly, and selecting a chart type never infers a trading signal. Triangulated 3D meshes are constructed geometrically by the renderer rather than from observed connectivity; ternary inputs must be nonnegative with a positive total; hierarchical values represent each node's own contribution with descendants rolling up to their parent; and labels must be unique across pie and hierarchical charts.

## Sampling, missing values, and clocks

Explorer examines 5,000 rows by default (configurable up to 20,000). Larger collections use evenly spaced sampling that preserves both endpoints, and summary counters separate total, examined, plotted, excluded, and unsampled rows—distributions and aggregations reflect the examined rows whenever sampling is active. Geometry caps are 5,000 points for 3D meshes, 250,000 cells for grids, and 300,000 retained vertices for maps.

Numeric strings in standard decimal or scientific notation parse cleanly, whereas blanks, booleans, locale-formatted strings, and nonfinite values are never silently coerced. Invalid timestamps, coordinates, and inconsistent OHLC bounds are excluded and counted explicitly. Line traces preserve breaks across missing Y values; linear OHLC axes allow signed prices while logarithmic axes exclude nonpositive prices. Date-only strings remain calendar labels, and full timestamps require explicit timezone offsets.

Duplicate grid cells and choropleth countries require an explicit `sum`, `mean`, or `count` aggregation, while missing cells remain empty. Correlation matrices use complete rows across selected numeric fields and leave constant-column correlations empty. Geographic track groups stay separated, invalid rows split their track segment, and straight lines between sampled fixes do not establish the unobserved path between observations.

Hover and point inspection report the source row index, dataset ID, provider, local retrieval timestamp, and any discovered event, publication, or unit columns. Unknown publication times remain unknown—retrieval time is never substituted for historical release time—and the source panel displays snapshot hashes, provider warnings, and simulation flags.

## Maps and image/TIFF pixel inspection

MapLibre provides GPU-accelerated 2D maps and 3D globes over a bundled local Natural Earth 110m basemap containing 177 contemporary country polygons (coarse reference geography rather than historical borders or an exhaustive catalog of small islands). Country joins match ISO-3 or Natural Earth ADM0 codes, ignoring sentinel values such as `-99`. Geometry checks verify coordinate bounds, minimum vertex counts, and closed polygon rings rather than full topological validity.

The image viewer reads `/api/datasets/<id>/raw` for retained PNG, JPEG, or TIFF bytes without following external asset URLs. On-screen display is capped at 1,024 pixels per side using nearest-neighbor sampling for TIFFs. Scalar-band inspection reports raw pixel values, sampled min/max, and nodata counts without assuming physical calibration. RGB mode applies TIFF photometric conversion and scales uniform unsigned 16-bit RGB across the full 16-bit range to 8-bit while retaining decoder alpha (separate TIFF nodata tags are not applied in RGB mode, and mixed or non-standard RGB formats require scalar-band inspection).

TIFF decoding caps source images at 16,384 pixels per side, 64 million pixels, 16 bands, and 128 MiB of estimated uncompressed samples (individual browser codecs may still reject unsupported compressions). TIFFs without a CRS or affine transform remain viewable in native pixel coordinates.

Georeferenced raster overlays support `EPSG:4326`, `EPSG:3857`, and WGS84 UTM zones (`EPSG:32601`–`32660` and `EPSG:32701`–`32760`), accounting for nonzero tiepoints, rotation, and `PixelIsPoint` conventions. Overlays densify the source perimeter and inverse-warp display pixels into Mercator rather than stretching projected corners into lon/lat bounds. Unsupported CRS definitions, singular transforms, polar extents outside Mercator limits, and antimeridian/global rasters fall back cleanly to native pixel view—Explorer is a bounded inspection viewer, not a general GIS reprojection engine.

## Saved plots and Explorer exports

Clicking **Save plot** persists an immutable `quantlab2.plot.v1` definition through `/api/plots`, sealing the dataset ID, `records_hash`, `raw_hash`, collection path, field mappings, options, and renderer versions with no credentials, executable code, or copied source rows. Reopening verifies the immutable dataset hashes, and saving modifications creates a new plot ID. **Spec JSON** exports that same renderer-independent definition, and **Import plot JSON** reloads it whenever the referenced dataset exists locally.

- **PNG export**: embeds source and quality metadata (map PNGs capture the rendered GPU canvas plus a Natural Earth and source footer, excluding interactive popups and UI overlays).
- **SVG export**: available for Plotly charts (WebGL traces embed as raster layers inside the SVG); maps and TIFF rasters export as PNG.
- **CSV export**: writes plotted source rows with proper quoting and formula-injection protection enabled by default (prefixing formula-like strings while keeping negative numbers numeric); disable spreadsheet safety only when exact unmodified source text is required.

## Research canvas Interactive Display nodes and Plot folder exports

Alongside the standalone **Data explorer** page, the visual **Research** canvas offers two built-in inspection and export mechanisms:

- **Interactive Display (`display`) nodes**: connect any `Plot`, `Table`, `Dataset`, `Series`, `OHLCV`, `Image`, or `Model`/JSON output directly to a `display` node to explore results inline on the canvas as soon as a graph finishes running. The widget lets you switch live among:
  - **Table**: up to 2,000 rows with full-text search, per-column filters (`contains`, `=`, `≠`, `>`, `≥`, `<`, `≤`), click-to-sort headers, pagination, and one-click filtered CSV clipboard copy.
  - **Interactive charts (`Line`, `Bar`, `Scatter`, `Candles`, `OHLC`)**: inline X/Y column pickers, hover crosshair tooltips, candlestick volume sub-panel, and live toggles for an OLS trendline (displaying slope and $R^2$), moving-average overlay with an inline window slider, $\pm 1\sigma$ mean bands, data-point markers, gridlines, and logarithmic Y scaling.
  - **Image** and **JSON**: inline image preview with object-detection counts when present, plus searchable raw JSON inspection.
- **Plot and Display save-to-folder exports**: enabling **Save to user folder** (`options.save_to_disk: true`, with optional `options.export_filename`) on a `plot` node—or on a `display` node with rows—automatically writes three standalone files into `<state>/exports/plots/` using the sanitized filename prefix and receipt ID suffix:
  - `<stem>.json` containing the verified plot receipt and row count,
  - `<stem>.csv` containing the bounded tabular rows (when tabular), and
  - `<stem>.svg` containing a zero-dependency standalone SVG chart or table preview.
  The resulting receipt records `export_dir` and `exported_files`, and the Display widget surfaces the output folder path directly on the node.

## JavaScript bridge, pinned dependencies, and policy

The frontend bridge exposes `QuantLabExplorer.mount(container, {datasets, api?})`, `open(dataset_id, spec?)`, `openPlot(plot_id)`, and `dispose()`, with app-level helpers `QuantLabApp.openDataset(id)` and `QuantLabApp.openPlot(id)`. Navigating away aborts in-flight data requests, discards stale completions, and releases chart and GPU map resources cleanly without writing source data or credentials to browser storage.

All browser libraries and license notices are vendored under `web/vendor` with checksums tracked in `manifest.json` and reproduced offline by `scripts/vendor_explorer.py` without invoking a package manager or executing vendor scripts. Scripts, workers, basemap geometry, and dataset payloads load strictly from same-origin endpoints with no remote styles, tiles, fonts, telemetry, or Chart Studio links.

| Dependency | Version | License |
| --- | --- | --- |
| Plotly strict full browser bundle | 4.3.1 | MIT |
| MapLibre CSP browser build and worker | 5.24.1 | BSD-3-Clause (with bundled notices) |
| GeoTIFF.js | 3.0.5 | MIT |
| Proj4.js | 2.23.0 | MIT (with retained notices) |
| Natural Earth Admin 0 countries | 5.1.1 | Public domain |

HTTP CSP headers permit only a same-origin worker, `blob:`/`data:` images, and packaged WebAssembly decoders (`wasm-unsafe-eval` plus `data:` fetch), while disallowing JavaScript `unsafe-eval` and external script or network origins. These are HTTP response headers only and alter no Windows policies, registry entries, or certificate stores.

Primary upstream references: [Plotly strict bundles](https://raw.githubusercontent.com/plotly/plotly.js/v4.3.1/dist/README.md), [MapLibre v5 globe](https://github.com/maplibre/maplibre-gl-js/blob/v5.24.1/developer-guides/globe.md), [GeoTIFF.js](https://geotiffjs.github.io/geotiff.js/), [Proj4.js](https://proj4js.org/), and [Natural Earth terms](https://www.naturalearthdata.com/about/terms-of-use/).

## Validation boundary

`tests/test_explorer_ui.py` tests data transforms, sampling, quality counters, real TIFF decoding, projections, and pinned vendor assets, while `tests/test_explorer_dom.py` runs the actual Explorer UI handlers against a synthetic DOM and renderer stubs to verify lifecycle cleanup, plot saving, stale-request cancellation, and export byte output. GPU rendering fidelity, native browser image exports, file-picker behavior, and visual accessibility layout are outside headless unit tests and require real WebView/browser QA.
