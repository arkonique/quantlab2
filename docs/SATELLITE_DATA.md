# Satellite data access

`planetary_computer` retrieves real spectral AOIs; `nasa_cmr` searches full NASA collection/granule metadata. The existing `nasa_earthdata` source retains its original modes and gains `gibs_layers` / `gibs_image` for validated rendered map requests. These public interfaces require no user key. Related NASA science-file downloads can have separate free Earthdata Login requirements; this adapter does not imply those files were acquired.

## Spectral scene → bounded AOI

Microsoft publishes the [STAC API](https://planetarycomputer.microsoft.com/api/stac/v1) and [Data API OpenAPI specification](https://planetarycomputer.microsoft.com/api/data/v1/openapi.json). Its [official data-access examples](https://github.com/microsoft/PlanetaryComputerExamples/blob/main/quickstarts/using-the-data-api.ipynb) distinguish rendered previews from source data access.

Supported modes:

| Mode | Controls | Retained output |
|---|---|---|
| `collections` | `limit` | Public collection metadata, extent and declared assets |
| `search` | `collection`, bbox, paired dates, optional scene cloud percentage and limit | Exact scene IDs, acquisition time, original properties, geometry and all asset metadata |
| `item` | `collection`, `item_id` | One verified scene identity |
| `aoi` | Exact scene, explicit numeric assets, bbox, width/height, resampling, calibration | Numeric GeoTIFF bytes, actual returned transform/CRS, bands, mask, source and calibration evidence |

Search dates use `YYYY-MM-DD`, up to 366 days. Bbox is `[west,south,east,north]`. Searches retain provider pagination evidence without automatically following returned URLs. A useful search example is:

```json
{"mode":"search","collection":"sentinel-2-l2a","bbox":[-79.4,43.6,-79.3,43.7],"start":"2024-06-01","end":"2024-08-01","max_cloud_cover":10,"limit":5}
```

Use an actual returned scene ID for the next request. The following is an acquisition example, not a recommendation about the site or a promise of source uptime:

```json
{"mode":"aoi","collection":"sentinel-2-l2a","item_id":"S2B_MSIL2A_20240729T160829_R140_T17TPJ_20240729T203026","assets":["B04","B08","SCL"],"bbox":[-79.72,43.74,-79.66,43.8],"width":512,"height":512,"calibration":"none","resampling":"nearest"}
```

The output is red, NIR and scene-classification arrays plus an explicit final validity-mask band. B04/B08 have 10 m nominal source GSD; SCL has 20 m nominal source GSD. The requested geographic grid is resampled and does not increase native resolution. Its actual GeoTIFF pixel scale, tiepoints/affine transform, raster type, dimensions, sample formats and pixel-block boundaries are inspected. A transform is not guessed from the scene name or copied from the full-scene asset onto a cutout.

The service reads the AOI server-side rather than downloading a roughly 10,980×10,980 full Sentinel band. Output remains capped at 8 MiB, with a conservative 6 MiB uncompressed pixel/band budget. Width/height are 16–1,024, with up to four explicitly selected single-band data assets. Requests over budget must reduce dimensions or band count. Display previews, arbitrary asset URLs and caller expressions are refused.

### Stored values versus physical reflectance

`calibration=none` preserves numeric stored values; it does not relabel them physical reflectance. Internal TIFF scale/offset values can be `1/0` even where the Sentinel product specification requires a radiometric offset. Applying the raster API’s `unscale` option alone is therefore insufficient evidence of calibration.

For `calibration=reflectance`, select one Sentinel-2 L2A spectral band. The adapter verifies the scene-linked product metadata URL, requests a public read-only signature in memory, validates the signature’s host/path/permissions/expiry and checks the XML product URI against the selected scene. It extracts that band’s declared offset and BOA quantification value. Missing or mismatched metadata rejects conversion; a baseline-dependent offset is never guessed.

The [Copernicus product specification](https://sentinels.copernicus.eu/documents/247904/685211/S2-PDGS-TAS-DI-PSD-V14.9.pdf) defines:

```
BOA reflectance = (DN + BOA_ADD_OFFSET) / QUANTIFICATION_VALUE
```

The official raster API applies only the generated metadata-derived arithmetic and returns a float GeoTIFF with a validity mask. No color stretch or colormap is added. The receipt retains the formula, exact metadata/XML hash, source band, query, requested grid and returned transform. Public read signatures are absent from stored requests, XML and error messages.

Example: change the previous request to `assets:["B04"]` and `calibration:"reflectance"`; repeat with `B08` on the identical scene/grid. Calibrated bands are acquired separately to keep shapes and output limits explicit. Negative or above-one reflectance is not silently clipped. Use the final mask and appropriate SCL/cloud/shadow/quality screening before analysis. Scene-wide cloud percentage does not prove a clear AOI.

Satellite acquisition dates remain separate from unknown historical publication. The data does not establish company ownership, production, vehicle detections or car counts. Those require separate evidence and validated methods; the native resolution remains a real limit.

## NASA science discovery

[NASA CMR](https://cmr.earthdata.nasa.gov/search/site/docs/search/api.html) supports structured UMM JSON for collections and granules. The adapter retains the complete UMM record and provider metadata, including scientific descriptions, platforms/instruments, temporal/spatial extent, access conditions, file/distribution/checksum metadata and related URLs where provided.

`mode=collections` supports keyword, short name, version, provider, concept ID, platform, instrument, processing level, bbox, dates, page and limit. `mode=granules` requires a collection/short name/concept/provider constraint, with optional granule URI, cloud-cover range and day/night filter. Granule ranges are capped at 366 days and pages at 100 results. `total_results` and `has_more` remain explicit.

```json
{"mode":"granules","short_name":"MOD13Q1","version":"061","bbox":[-80,43,-79,44],"start":"2024-06-01","end":"2024-07-01","limit":5,"page":1}
```

The adapter does not follow referenced file URLs. A collection’s temporal extent is not an individual observation. Granule time can cover a composite period, and CMR revision time is not an immutable first-release clock. Related files may require separate provider authorization; successful metadata search is not described as downloaded science pixels.

## NASA GIBS rendered maps

[GIBS WMS documentation](https://nasa-gibs.github.io/gibs-api-docs/access-basics/) describes its declared layers and map grids. `gibs_layers` returns layer names, titles/abstracts, styles/legend references, CRS declarations and complete time-dimension values. Query, offset and limit filter the actual current capabilities.

`gibs_image` checks the exact layer, style and date against those declarations before GetMap. Dates in published gaps or outside the declared time step are refused rather than replaced with a nearest date. The request uses WMS1.1.1 / EPSG4326 with explicit longitude/latitude bbox and dimensions. Returned PNG dimensions are verified.

```json
{"mode":"gibs_image","layer":"VIIRS_Black_Marble","date":"2016-01-01","bbox":[-80,43,-79,44],"width":512,"height":512}
```

The retained transform is labelled as the **WMS output-grid contract**, not native granule georeferencing. `requested_date` is retained; it is not asserted as every contributing acquisition time. Night-light and MODIS/VIIRS PNG colors are browse/display products, not calibrated radiance/reflectance arrays. Scientific source granules can be identified separately through CMR. Existing `layers` / `image` modes remain available through the original geospatial adapter.

## Upstream app audit

The inspected [Osiris Sentinel route](https://github.com/simplifaisoul/osiris/blob/master/src/app/api/sentinel/route.ts) searches Earth Search for Sentinel-1 metadata, falls back to Sentinel-2 when empty and then attempts Copernicus metadata. Its result exposes scene/date/platform/orbit, footprints and thumbnail/preview references. It does not retrieve calibrated red/NIR arrays; treating that route as a SAR-only or calibrated-image endpoint would misstate its result.

The inspected [WorldMonitor orbital route](https://github.com/koala73/worldmonitor/blob/main/server/worldmonitor/orbital/v1/list-imaging-satellites.ts) serves cached orbital elements and matched sensor profiles, with explicit staleness. Orbital context is real data, but it is not captured satellite imagery or proof that an AOI was imaged. Neither route replaces the direct numeric AOI acquisition above. Public source captures and their retrieval results are retained under `build/satellite-discovery/`.

## Validation evidence

`tests/test_satellite_data.py` covers scene identity, data versus visual assets, actual TIFF grid metadata and pixel bounds, multi-band/mask lineage, calibration product matching and offset extraction, private-signature rejection/redaction, byte/pixel budgets, CMR concepts and full metadata, GIBS dimensions/styles/time gaps and legacy dispatch. A separate isolated Service test verifies retained AOI bytes and roles without requiring a network call.

Bounded live receipts are in `build/satellite-live/`. They include public scene discovery, raw and calibrated red/NIR, spatial/temporal NASA granules, declared night-light imagery, larger inland red/NIR/SCL arrays and two real acquisition dates. Independent GeoTIFF decoding checks actual pixels and masks; the tested inland 512² red and NIR conversion matched all 262,144 valid pixels exactly against the scene XML formula. The night-light PNG contains real nontransparent, varying pixels; it remains labelled rendered imagery. These are documented examples, not a claim of uninterrupted provider access or general scientific/model validity.
