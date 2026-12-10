# Built-in raster features

The built-in raster feature tool computes numeric band summaries and normalized difference vegetation index (NDVI) statistics directly from retained Planetary Computer spectral AOI snapshots—no user-authored code or provider calls are involved. Internally, it executes a pinned Python (`rasterio` / `numpy`) template inside the optional isolated Docker research runtime, mounting the verified GeoTIFF bytes read-only with no network access and no host execution fallback.

This tool is strictly a deterministic pixel-statistics calculator: it does not detect vehicles or objects, map sites to corporate issuers, estimate industrial output, or convert rendered browse maps into physical reflectance. (General image processing, contour analysis, segmentation, and object detection on retained images are handled separately by QuantLab2's native OpenCV 4.12 C++ nodes under **Research → Computer Vision & Imagery**.)

## Inputs and calibration rules

Band summary:

```json
{"operation":"band_summary","dataset_id":"<saved AOI id>","band":"B04","name":"Red-band summary"}
```

NDVI with optional Scene Classification Layer (SCL) screening:

```json
{
  "operation":"ndvi",
  "red_dataset_id":"<calibrated B04 AOI id>",
  "nir_dataset_id":"<calibrated B08 AOI id>",
  "scl_dataset_id":"<same-grid SCL AOI id>",
  "exclude_scl_classes":[0,1,2,3,8,9,10,11],
  "name":"Reviewed vegetation features"
}
```

The optional `name` accepts up to 200 printable characters, and all dataset IDs must identify immutable saved inputs rather than remote URLs. Unknown fields, inline code, alternate formulas, and mutable provider links are rejected.

NDVI requires two separately acquired, **calibrated Sentinel-2 L2A `B04` and `B08`** AOI snapshots matching in scene ID, acquisition timestamp, returned affine transform, CRS, bounding box, dimensions, and resampling method. Before running, QuantLab2 verifies the retained calibration metadata and scene-linked XML checksum against the selected band and TIFF bytes. Uncalibrated stored digital numbers (DN), STAC scene metadata, NASA GIBS PNGs, and color-stretched previews are rejected for NDVI.

For `band_summary`, uncalibrated bands retain the unit `stored_DN` rather than being relabeled as physical reflectance, whereas verified calibrated spectral bands carry dimensionless unit `1`. Categorical SCL bands cannot be averaged as numeric spectral bands.

When SCL screening is supplied, the `scl_dataset_id` snapshot must match the exact scene and grid, and all inputs must use `nearest` resampling so categorical class codes are not interpolated. By default, classes `[0, 1, 2, 3, 8, 9, 10, 11]` are excluded (no data, defective/saturated, dark/topographic shadow, cloud shadow, medium/high cloud probability, thin cirrus, and snow/ice). Explicit overrides—including an empty list `[]`—are preserved, though missing, nonfinite, noninteger, or out-of-domain SCL values are always excluded regardless of the list. Keep in mind that SCL screening neither certifies cloud-free conditions nor improves native sensor resolution.

## Calculation, masking and output

NDVI is computed **per valid pixel** as `(NIR - red) / (NIR + red)` rather than as a ratio of band averages. Zero denominators and nonfinite inputs or outputs are masked out. Valid pixel ratios are never clipped to `[-1, 1]`; instead, `ndvi_outside_unit_range_pixels` reports how many valid pixels fall outside that range.

Each run saves an immutable single-row summary dataset containing:

- Summary statistics: `min`, `max`, `mean`, population standard deviation `std` (`ddof=0`), and linearly interpolated quantiles `p05`, `p50`, and `p95`.
- Pixel accounting: `total_pixels`, `valid_pixels`, `ndvi_outside_unit_range_pixels`, and all six exclusion counts.
- Spatial and source lineage: scene/collection ID, bounding box, raster dimensions, resampling mode, physical unit, and original per-parent clocks.
- Null entity bindings (`entity_id=null`, `symbol=null`), because pixel extraction never infers facility ownership or security tickers.

Pixel exclusions form a strict disjoint partition evaluated in the following priority order:

1. `source_mask_excluded_pixels`: pixels masked out by the intersection of required spectral input validity masks.
2. `nonfinite_input_excluded_pixels`: remaining pixels with nonfinite spectral values.
3. `scl_invalid_excluded_pixels`: remaining pixels with invalid SCL mask values or out-of-domain/noninteger class codes.
4. `scl_class_excluded_pixels`: remaining pixels matching `exclude_scl_classes`.
5. `zero_denominator_excluded_pixels`: remaining NDVI pixels where `NIR + red == 0`.
6. `nonfinite_result_excluded_pixels`: remaining pixels with nonfinite NDVI denominators or ratios.

`valid_pixels` plus the six exclusion counts must equal the exact pixel count (`width * height`). If zero valid pixels remain, every summary statistic is stored as `null`. Valid zeros and negative measurements are preserved as computed. Averages are unweighted across grid pixels rather than ground-area weighted, and resampled pixels are not asserted to be statistically independent observations.

The operation returns `{dataset, records, extraction, script_id}`. The `extraction` receipt cryptographically binds every required parent's dataset, raw, record, metadata, and image hashes alongside selection parameters, implementation/template hashes, output rows, and the retained script and artifact IDs. Reopening a dataset re-verifies the entire saved chain, while the pinned script, immutable container image recipe, and original GeoTIFF bytes stay archived for exact offline reproduction.

## Clocks

`parent_clocks` retains each parent dataset's original event, availability, retrieval, and knowledge clocks, and same-scene NDVI inputs must agree on acquisition time. Derived `available_at` takes the latest parent availability **only when every required parent carries a valid known availability timestamp**; otherwise it stays unknown (`null`). `known_from` and `retrieved_at` similarly propagate the latest parent value when all are known. The receipt's local processing timestamp is stored separately and never replaces historical publication time.

Because currently retained Planetary Computer scenes carry unknown historical publication clocks, computing NDVI from them does not establish point-in-time trading eligibility on its own.

## Interfaces

Python module:

```python
from quantlab.raster_features import extract, get, reproduce

result = extract(store, {
    "operation": "ndvi",
    "red_dataset_id": red_id,
    "nir_dataset_id": nir_id,
    "scl_dataset_id": scl_id,
})
saved = get(store, result["dataset"]["id"])
check = reproduce(store, result["dataset"]["id"])
```

Both `LocalClient` and `APIClient` expose `raster_features(operation, **selection)`, `raster_feature(id)`, and `reproduce_raster_features(id)`.

| HTTP endpoint | Behavior |
| --- | --- |
| `POST /api/research/raster-features` | Execute the fixed band-summary or NDVI extraction using the JSON request body above |
| `GET /api/research/raster-features/{dataset_id}` | Verify provenance hashes and reopen a saved raster feature dataset |
| `POST /api/research/raster-features/{dataset_id}/reproduce` (body `{}`) | Re-run the retained script inside its archived runtime image and verify matching artifacts, metrics, and logs |

CLI commands are `python -m quantlab raster-features --file selection.json`, `python -m quantlab raster-feature ID`, and `python -m quantlab reproduce-raster-feature ID`. Standard authentication and same-origin/CSRF protections apply to HTTP mutations.

In workflow definitions (and corresponding **Research** canvas spectral nodes), wrap the extraction input inside `params` so the workflow step `operation` stays distinct from the raster `operation`:

```json
{
  "steps":[
    {"id":"vegetation","operation":"raster_features","params":{"operation":"ndvi","red_dataset_id":"<red id>","nir_dataset_id":"<nir id>"}},
    {"id":"features","operation":"prepare","dataset_id":{"$ref":"vegetation.dataset.id"},"operations":[{"op":"select","fields":["mean","valid_pixels","event_time"]}]}
  ]
}
```

Downstream preparation inherits parent source clocks; publishing or scheduling a workflow never silently downloads new satellite imagery or invents missing availability clocks.

## Verification and limits

Sanitized verification metrics are recorded in [Raster feature validation evidence](evidence/raster-feature-validation.json), listing bounded scene/AOI scope, pixel counts, independent cross-checks, and replay status while excluding raw rows, pixel payloads, and local paths.

Unit and integration tests in `tests/test_raster_features.py` verify source/calibration/grid rejection, clock propagation, all-invalid outputs, disjoint exclusion accounting, immutable lineage checks, HTTP authentication/CSRF guards, SDK wrappers, and raster-to-preparation workflows. Numerical unit tests validate the template function directly against analytically specified edge cases (zero denominators, overflow, negative inputs, missing values, and out-of-range ratios) using host NumPy where available, while production GeoTIFF decoding remains strictly inside the isolated research runtime.

End-to-end cached-data proof uses a 512×512 Sentinel-2 L2A AOI over `[-79.72, 43.74, -79.66, 43.8]` from scene `S2B_MSIL2A_20240729T160829_R140_T17TPJ_20240729T203026`. Default SCL screening retained 262,044 of 262,144 pixels (excluding exactly 100 pixels by SCL class) with mean NDVI `0.45734360382605127`. An independent bundled GeoTIFF.js decoder with a direct pixel loop and Welford variance matched every pixel count identically and all statistics within `6e-15`, and isolated-runtime execution, reopen verification, and archived replay all completed cleanly.

Local build artifacts documenting these runs are `build/raster-feature-ndvi-live.json`, `build/raster-feature-raw-band-live.json`, `build/raster-feature-independent-pixels.json`, `build/raster-feature-replay.json`, and `build/raster-feature-workflow-live.json` (verifying the full raster-to-preparation chain, reopen, and offline replay with zero network calls). Because these proofs ran against retained local scenes, they do not test live provider uptime, nor does a pixel index alone validate any downstream corporate hypothesis or trading signal.

References: [NASA NDVI formulation](https://science.nasa.gov/earth/earth-observatory/measuring-vegetation-ndvi-evi/), [Copernicus Sentinel-2 processing and SCL](https://sentiwiki.copernicus.eu/web/s2-processing), [Copernicus Sentinel-2 L2A bands and SCL units](https://documentation.dataspace.copernicus.eu/APIs/SentinelHub/Data/S2L2A.html), and the scene acquisition and calibration contract in [SATELLITE_DATA.md](SATELLITE_DATA.md).
