# Satellite data access

QuantLab2 connects to three public keyless remote-sensing interfaces: `planetary_computer` for numeric spectral AOI cutouts, `nasa_cmr` for NASA collection and granule UMM metadata, and `nasa_earthdata` (preserving its original modes while adding `gibs_layers` and `gibs_image` for validated NASA GIBS rendered maps). None of these discovery and cutout routes requires a user API key, though downloading full NASA science archives directly may still require a separate free Earthdata Login—nothing in these adapters implies those archive files were retrieved.

## Spectral scene discovery and bounded AOIs (`planetary_computer`)

Microsoft publishes the Planetary Computer [STAC API](https://planetarycomputer.microsoft.com/api/stac/v1) and [Data API OpenAPI specification](https://planetarycomputer.microsoft.com/api/data/v1/openapi.json), and its [official data-access examples](https://github.com/microsoft/PlanetaryComputerExamples/blob/main/quickstarts/using-the-data-api.ipynb) distinguish rendered visual previews from numeric raster retrieval.

Supported modes:

| Mode | Controls | Retained output |
| --- | --- | --- |
| `collections` | `limit` | Public collection metadata, spatial/temporal extent, and declared assets |
| `search` | `collection`, `bbox`, paired dates, optional `max_cloud_cover`, and `limit` | Exact scene IDs, acquisition times, original properties, footprints, and asset metadata |
| `item` | `collection`, `item_id` | Single verified STAC scene record |
| `aoi` | Exact scene, explicit numeric assets, `bbox`, `width`/`height`, `resampling`, `calibration` | Numeric GeoTIFF bytes, returned affine transform/CRS, bands, validity mask, and calibration evidence |

Search ranges use `YYYY-MM-DD` dates spanning at most 366 days over `[west, south, east, north]` bounding boxes. Pagination tokens are saved in provenance without automatically crawling subsequent pages:

```json
{"mode":"search","collection":"sentinel-2-l2a","bbox":[-79.4,43.6,-79.3,43.7],"start":"2024-06-01","end":"2024-08-01","max_cloud_cover":10,"limit":5}
```

Pass an actual scene ID returned by `search` into `aoi` (the example below illustrates the request contract rather than recommending a site or guaranteeing uptime):

```json
{"mode":"aoi","collection":"sentinel-2-l2a","item_id":"S2B_MSIL2A_20240729T160829_R140_T17TPJ_20240729T203026","assets":["B04","B08","SCL"],"bbox":[-79.72,43.74,-79.66,43.8],"width":512,"height":512,"calibration":"none","resampling":"nearest"}
```

This request returns red (`B04`), near-infrared (`B08`), and scene-classification (`SCL`) bands followed by an explicit final validity-mask band. Nominal source ground sample distance is 10 m for `B04`/`B08` and 20 m for `SCL`; server-side resampling maps them onto the requested grid without creating additional spatial resolution. QuantLab2 inspects the returned GeoTIFF directly for pixel scale, tiepoints/affine transform, raster type, dimensions, sample formats, and block layout rather than guessing transforms from scene IDs or copying full-scene headers onto cutouts.

Reading bounded AOIs server-side avoids transferring full ~10,980×10,980 Sentinel-2 tiles. Downloads are capped at 8 MiB with a conservative 6 MiB uncompressed pixel/band budget, `width` and `height` between 16 and 1,024 pixels, and up to four single-band data assets per request. Over-budget requests must lower dimensions or band count; display previews, arbitrary asset URLs, and caller-supplied expressions are rejected.

### Stored digital numbers versus physical reflectance

Setting `calibration="none"` retains stored numeric values without calling them physical reflectance. Because internal GeoTIFF scale and offset tags can read `1` and `0` even on Sentinel-2 baselines that require an additive radiometric offset, enabling the raster API's `unscale` flag alone is insufficient proof of calibration.

Setting `calibration="reflectance"` accepts a single Sentinel-2 L2A spectral band per request. The adapter verifies the scene-linked product metadata URL, requests a public read-only SAS signature in memory, validates the signature's host, path, permissions, and expiry, checks the XML `PRODUCT_URI` against the requested scene, and extracts the band's declared `BOA_ADD_OFFSET` and `BOA_QUANTIFICATION_VALUE`. If metadata is missing or mismatched, conversion fails—baseline-dependent offsets are never guessed.

Per the [Copernicus Sentinel-2 product specification](https://sentinels.copernicus.eu/documents/247904/685211/S2-PDGS-TAS-DI-PSD-V14.9.pdf):

```text
BOA reflectance = (DN + BOA_ADD_OFFSET) / QUANTIFICATION_VALUE
```

The raster API executes only this metadata-derived arithmetic and returns a floating-point GeoTIFF plus validity mask with no color stretch or colormap. Receipts preserve the formula, XML SHA-256 hash, band, query parameters, requested grid, and returned transform, while scrubbing temporary public signatures from stored requests, XML, and errors.

To compute calibrated NDVI (see [RASTER_FEATURES.md](RASTER_FEATURES.md)), request `assets:["B04"]` with `calibration:"reflectance"` and repeat for `assets:["B08"]` on the identical scene and grid. Acquiring calibrated bands separately keeps output shapes and byte budgets explicit. Reflectance values below `0` or above `1` are preserved without silent clipping. Always apply the validity mask and appropriate SCL cloud, shadow, and quality screening—a low scene-wide cloud percentage does not guarantee that a small AOI is cloud-free.

Satellite acquisition timestamps remain separate from unknown historical catalog publication clocks. At 10–20 m resolution, Sentinel-2 reflectance alone does not establish corporate ownership, plant utilization, vehicle counts, or production volume without external evidence and validated models.

## NASA science metadata discovery (`nasa_cmr`)

The `nasa_cmr` connector queries [NASA Common Metadata Repository (CMR)](https://cmr.earthdata.nasa.gov/search/site/docs/search/api.html) UMM JSON records for collections and granules, retaining complete descriptions, platforms, instruments, spatial/temporal bounds, access conditions, file/checksum metadata, and related URLs.

`mode="collections"` filters by keyword, short name, version, provider, concept ID, platform, instrument, processing level, `bbox`, date range, `page`, and `limit`. `mode="granules"` requires at least one collection, short name, concept, or provider constraint, plus optional granule URI, cloud-cover range, and day/night flags, with date windows capped at 366 days and page sizes capped at 100 records (`total_results` and `has_more` remain explicit).

```json
{"mode":"granules","short_name":"MOD13Q1","version":"061","bbox":[-80,43,-79,44],"start":"2024-06-01","end":"2024-07-01","limit":5,"page":1}
```

CMR queries never follow referenced file URLs automatically. A collection's overall temporal span is not a single observation timestamp, individual granules often represent multi-day composites, and CMR revision timestamps are not immutable first-release clocks. Referenced science files may require separate authorization, so metadata discovery is never equated with downloaded science pixels.

## NASA GIBS rendered maps (`nasa_earthdata`)

Using NASA's [GIBS WMS specification](https://nasa-gibs.github.io/gibs-api-docs/access-basics/), `gibs_layers` queries live capabilities to return layer identifiers, titles, abstracts, styles, legend references, CRS declarations, and complete time-dimension domains with local `query`, `offset`, and `limit` filtering.

Before issuing `GetMap`, `gibs_image` validates the requested layer, style, and date strictly against live capabilities, rejecting dates inside published gaps or off the declared cadence rather than substituting the nearest date. Requests target WMS 1.1.1 in `EPSG:4326` with explicit longitude/latitude bounds and verified PNG dimensions:

```json
{"mode":"gibs_image","layer":"VIIRS_Black_Marble","date":"2016-01-01","bbox":[-80,43,-79,44],"width":512,"height":512}
```

The saved georeferencing metadata is explicitly labeled as the **WMS output-grid contract** rather than native granule geometry, and `requested_date` is never asserted to be the acquisition instant of every contributing swath. Night-light and MODIS/VIIRS GIBS PNGs are visual browse products rather than calibrated radiance or reflectance measurements; locate underlying scientific granules via `nasa_cmr`. Existing `layers` and `image` modes remain available on the geospatial adapter.

## Upstream dashboard audit

Source-code audits of third-party intelligence dashboards clarify why QuantLab2 implements direct spectral connectors above:

- The inspected [Osiris Sentinel route](https://github.com/simplifaisoul/osiris/blob/master/src/app/api/sentinel/route.ts) searches Earth Search for Sentinel-1 metadata, falls back to Sentinel-2 when empty, and then queries Copernicus metadata—returning scene dates, platform/orbit metadata, footprints, and thumbnail links rather than calibrated red/NIR arrays or guaranteed SAR imagery.
- The inspected [World Monitor orbital route](https://github.com/koala73/worldmonitor/blob/main/server/worldmonitor/orbital/v1/list-imaging-satellites.ts) serves cached orbital elements paired with sensor profiles and staleness flags; orbital geometry is useful context, not captured imagery or proof that an AOI was observed.

Static captures and retrieval notes from both audits are stored under `build/satellite-discovery/`.

## Validation evidence

`tests/test_satellite_data.py` exercises scene identity verification, data-versus-visual asset separation, GeoTIFF grid/block validation, band-and-mask lineage, XML product matching and offset extraction, SAS signature redaction, byte/pixel budgets, CMR metadata retention, GIBS time-gap rejection, and legacy mode dispatch. A separate offline Service test verifies retained AOI bytes and roles without touching the network.

Bounded live receipts under `build/satellite-live/` document public STAC scene discovery, raw and calibrated `B04`/`B08` cutouts, NASA CMR granule searches, VIIRS night-light GIBS PNGs, larger inland `B04`/`B08`/`SCL` arrays, and two distinct acquisition dates. Independent GeoTIFF decoding verified actual pixels and validity masks—the tested 512×512 inland `B04` and `B08` reflectance conversions matched all 262,144 valid pixels identically against the scene XML formula, and the night-light PNG contained genuine non-transparent varying imagery while remaining labeled as a browse product. These receipts document bounded tests rather than guaranteeing uninterrupted third-party uptime or downstream model validity.
