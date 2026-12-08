# Built-in raster features

The raster feature tool computes band summaries or NDVI from exact retained Planetary Computer spectral AOI datasets. It requires no user-authored code and makes no provider requests. A fixed Python template runs inside the existing isolated research runtime, with the exact TIFFs staged read-only and no network. No new runtime dependencies are needed.

This is a numerical pixel tool. It does not count cars, identify issuers, infer production or turn a rendered map into calibrated measurements.

## Inputs

Band summary:

```json
{"operation":"band_summary","dataset_id":"<saved AOI id>","band":"B04","name":"Red-band summary"}
```

NDVI:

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

`name` is optional, with at most 200 printable characters. Dataset IDs identify saved inputs, not URLs. Unknown fields, user-supplied code, alternate formulas and mutable provider references are rejected.

NDVI requires separate **calibrated Sentinel-2 L2A B04 and B08** AOIs. Both inputs must have the same scene, acquisition time, returned affine grid, CRS, bbox, shape and resampling. Calibration metadata and retained scene-linked XML are checked against the selected band and TIFF identity. Stored DN, STAC scene metadata, GIBS PNGs and stretched previews are rejected for NDVI.

For a band summary, an uncalibrated band retains unit `stored_DN`; it is not called physical reflectance. A verified calibrated spectral band uses dimensionless unit `1`. SCL class codes cannot be averaged as a spectral band.

Optional SCL screening requires an exact retained SCL band with the same scene/grid. All inputs then require nearest-neighbor resampling, preserving the categorical rule. Default exclusions are codes `0,1,2,3,8,9,10,11` (no data, defective/saturated, dark/topographic shadow, cloud shadow, cloud probabilities, cirrus and snow/ice). Explicit overrides, including an empty exclusion list, are retained. Missing, nonfinite, noninteger or out-of-domain SCL pixels remain invalid even with an empty list. SCL classification and resampling do not guarantee cloud-free observations or add spatial resolution.

## Calculation and output

NDVI is calculated **per valid pixel** as `(NIR - red) / (NIR + red)`. Summaries describe these pixel ratios; the tool does not substitute a ratio of averaged bands. Zero denominators and nonfinite inputs/results are masked. Values are not clipped to `[-1,1]`; a separate count reports valid ratios outside that interval.

Each output is a saved dataset containing one summary row:

- `min`, `max`, `mean`, population `std` (`ddof=0`), and `p05`, `p50`, `p95` using linear interpolation.
- `total_pixels`, `valid_pixels` and exact exclusion counts.
- Scene/collection identity, bbox, shape, resampling, unit and original per-parent clocks.
- `entity_id=null` and `symbol=null`; issuer/facility ownership is not inferred.

Exclusions form a disjoint partition in this order:

1. Required spectral input validity-mask intersection: `source_mask_excluded_pixels`.
2. Nonfinite spectral values: `nonfinite_input_excluded_pixels`.
3. Invalid SCL mask/codes: `scl_invalid_excluded_pixels`.
4. Explicitly excluded SCL classes: `scl_class_excluded_pixels`.
5. Zero NDVI denominator: `zero_denominator_excluded_pixels`.
6. Nonfinite NDVI denominator/result: `nonfinite_result_excluded_pixels`.

The count of valid pixels plus these counts must equal the exact grid size. Every statistic is `null` when there are no valid pixels. Zero and negative valid measurements are preserved. Means are pixel-weighted, not ground-area-weighted; resampled pixels are not asserted to be independent samples.

The returned object is `{dataset,records,extraction,script_id}`. `extraction` binds every required parent's dataset/raw/record/metadata/image hashes, selection controls, context, implementation/template hashes, output records, and the retained research script/artifact identities. Reopening checks the complete saved chain. The fixed script, immutable image recipe and original TIFF bytes remain available for archived-runtime reproduction.

## Clocks

`parent_clocks` preserves each parent's original event, availability, retrieval and knowledge clocks. Same-scene NDVI acquisition times must agree. Derived `available_at` is the latest parent availability **only when every required parent has a valid known availability**; otherwise it remains unknown. `known_from` and `retrieved_at` similarly use the latest required input when all are known. The extraction receipt has its own processing timestamp; it is not substituted for historical publication.

The currently retained Planetary Computer acquisitions have unknown publication clocks. Computing NDVI does not resolve that uncertainty or establish point-in-time trading eligibility.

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

Local and HTTP SDK clients expose `raster_features(operation, **selection)`, `raster_feature(id)` and `reproduce_raster_features(id)`.

| HTTP | Meaning |
| --- | --- |
| `POST /api/research/raster-features` | Run the fixed tool using the input body above |
| `GET /api/research/raster-features/{dataset_id}` | Verify and reopen a saved feature dataset |
| `POST /api/research/raster-features/{dataset_id}/reproduce` with `{}` | Recompute with the retained script/runtime and compare actual artifacts, metrics and logs |

CLI: `raster-features --file selection.json`, `raster-feature ID`, `reproduce-raster-feature ID`. Authentication and existing same-origin/browser CSRF protections apply to HTTP mutations.

Workflow steps wrap tool inputs in `params` to distinguish the workflow operation from the raster operation:

```json
{
  "steps":[
    {"id":"vegetation","operation":"raster_features","params":{"operation":"ndvi","red_dataset_id":"<red id>","nir_dataset_id":"<nir id>"}},
    {"id":"features","operation":"prepare","dataset_id":{"$ref":"vegetation.dataset.id"},"operations":[{"op":"select","fields":["mean","valid_pixels","event_time"]}]}
  ]
}
```

Preparation retains the source clocks. Publishing or scheduling a workflow does not silently fetch new satellite scenes or assert missing availability.

## Verification and limits

Public validation: [Raster feature validation evidence](evidence/raster-feature-validation.json). It includes input/output identities, bounded scene/AOI scope, pixel counts, comparison checks and replay outcomes; source rows, image pixels and local state paths are excluded.

`tests/test_raster_features.py` checks source/calibration/grid rejection, clock unions, all-invalid output, exact exclusion accounting, immutable producer references, API authentication/origin checks, SDK access and a raster-to-preparation workflow. Arithmetic tests execute the fixed template's numerical function against independently specified expected values, including zero denominators, overflow, negative inputs, missing values and out-of-range ratios. These arithmetic-only checks use NumPy when already present on the test host; production TIFF decoding stays inside the isolated runtime.

Actual cached-data proof uses a 512×512 Sentinel-2 AOI at `[-79.72,43.74,-79.66,43.8]`, scene `S2B_MSIL2A_20240729T160829_R140_T17TPJ_20240729T203026`. SCL screening left 262,044 of 262,144 pixels, with exactly 100 excluded by the requested class rule. Mean NDVI was `0.45734360382605127`. An independent bundled GeoTIFF.js decoder, pixel loop and Welford variance calculation matched counts exactly and statistics within `6e-15`. The actual isolated runtime run, saved reopen and archived replay succeeded with cleanup complete.

Evidence: `build/raster-feature-ndvi-live.json`, `build/raster-feature-raw-band-live.json`, `build/raster-feature-independent-pixels.json`, `build/raster-feature-replay.json`. `build/raster-feature-workflow-live.json` additionally verifies the actual built-in raster-to-preparation chain, saved reopen and exact reproduction with zero provider requests. These checks used retained data; they are not new provider availability tests. The parent AOI bounds, dates and cloud screening remain explicit. No downstream company hypothesis or predictive value is established by the pixel calculation alone.

References: [NASA NDVI formulation](https://science.nasa.gov/earth/earth-observatory/measuring-vegetation-ndvi-evi/), [Copernicus Sentinel-2 processing and SCL](https://sentiwiki.copernicus.eu/web/s2-processing), [Copernicus Sentinel-2 L2A bands and SCL units](https://documentation.dataspace.copernicus.eu/APIs/SentinelHub/Data/S2L2A.html), and the scene acquisition/calibration contract in [SATELLITE_DATA.md](SATELLITE_DATA.md).
