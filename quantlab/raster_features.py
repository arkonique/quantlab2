"""Built-in offline summaries of retained, identity-checked spectral AOIs."""
import base64
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import re
import xml.etree.ElementTree as ET

from .store import canonical, digest, utcnow

SCHEMA = "quantlab2.raster-features.v1"
DEFAULT_SCL_EXCLUSIONS = [0, 1, 2, 3, 8, 9, 10, 11]
GRID_FIELDS = ("collection", "item_id", "width", "height", "bbox", "georeferencing", "resampling", "requested_bbox")
RASTER_FIELDS = ("width", "height", "samples_per_pixel", "bits_per_sample", "sample_format", "extra_samples", "nodata", "bbox", "georeferencing")
EXCLUSION_FIELDS = ("source_mask_excluded_pixels", "nonfinite_input_excluded_pixels", "scl_invalid_excluded_pixels",
                    "scl_class_excluded_pixels", "zero_denominator_excluded_pixels", "nonfinite_result_excluded_pixels")
STATISTICS = ("min", "max", "mean", "std", "p05", "p50", "p95")


def _id(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{32}", value):
        raise ValueError("Select an exact saved spectral AOI dataset")
    return value


def _clock(value, *, nullable=True):
    if value is None and nullable:
        return None
    if not isinstance(value, str):
        raise ValueError("Source clocks must be timezone-aware timestamps or unknown")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            raise ValueError()
        return parsed.astimezone(timezone.utc)
    except (ValueError, OverflowError):
        raise ValueError("Source clocks must be timezone-aware timestamps or unknown") from None


def _calibrated(raw, band):
    calibration, xml = raw.get("calibration"), raw.get("calibration_xml")
    if (raw.get("collection") != "sentinel-2-l2a" or raw.get("assets") != [band] or raw.get("units") != "1"
            or raw.get("data_kind") != "bottom_of_atmosphere_reflectance" or not isinstance(calibration, dict)
            or calibration.get("kind") != "bottom_of_atmosphere_reflectance" or calibration.get("unit") != "1"
            or not isinstance(xml, str) or len(xml.encode()) > 4 * 1024 * 1024 or re.search(r"<!\s*(?:DOCTYPE|ENTITY)\b", xml, re.I)):
        raise ValueError("NDVI requires explicit calibrated Sentinel-2 B04/B08 reflectance, not stored DN or a preview")
    checksum = calibration.get("metadata_sha256")
    if checksum not in {hashlib.sha256(xml.encode()).hexdigest(), hashlib.sha256(b"\xef\xbb\xbf" + xml.encode()).hexdigest()}:
        raise RuntimeError("Retained calibration XML checksum changed")
    try:
        root = ET.fromstring(xml)
        products, quantification, offsets, physical = [], [], {}, {}
        for element in root.iter():
            tag = element.tag.rsplit("}", 1)[-1]
            if tag == "PRODUCT_URI": products.append(element.text)
            elif tag == "BOA_QUANTIFICATION_VALUE": quantification.append(float(element.text))
            elif tag == "BOA_ADD_OFFSET": offsets[element.attrib["band_id"]] = float(element.text)
            elif tag == "Spectral_Information": physical[element.attrib["physicalBand"].replace("B0", "B")] = element.attrib["bandId"]
        band_id = physical[band.replace("B0", "B")]
        q, offset = quantification[0], offsets[band_id]
        product = raw["scene"]["properties"]["s2:product_uri"]
        if len(quantification) != 1 or not math.isfinite(q) or q <= 0 or not math.isfinite(offset) or not isinstance(product, str) or product not in products:
            raise ValueError()
        expected = {"quantification_value": q, "add_offset_dn": offset, "scale": 1 / q, "offset": offset / q, "band_id": band_id}
        if any(calibration.get(key) != value for key, value in expected.items()):
            raise ValueError()
    except (ET.ParseError, KeyError, TypeError, ValueError, OverflowError, IndexError):
        raise RuntimeError("Retained calibration does not match this scene and spectral band") from None


def _asset(store, identifier, band, *, calibrated=False):
    from .satellite_data import _tiff_info
    identifier = _id(identifier)
    snapshot = store.dataset_raw(identifier)
    metadata, raw = snapshot["dataset"], snapshot["raw"]
    records = store.dataset(identifier)["records"]
    if metadata.get("source_id") != "planetary_computer" or not isinstance(raw, dict) or raw.get("record_type") != "satellite_spectral_aoi" or len(records) != 1:
        raise ValueError("Select a retained Planetary Computer numeric spectral AOI, not scene metadata, GIBS or a preview")
    if not isinstance(band, str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,59}", band) or not isinstance(raw.get("assets"), list) or band not in raw["assets"]:
        raise ValueError("Select an exact retained numeric band")
    if (not isinstance(raw.get("assets"), list) or not 1 <= len(raw["assets"]) <= 4 or len(set(raw["assets"])) != len(raw["assets"])
            or raw.get("mask_band") != len(raw["assets"]) + 1 or raw.get("resampling") not in ("nearest", "bilinear", "average")
            or raw.get("data_kind") not in ("stored_numeric_band_values", "bottom_of_atmosphere_reflectance")):
        raise RuntimeError("Retained spectral band/mask metadata is inconsistent")
    try:
        encoded = raw["image_base64"]
        if not isinstance(encoded, str) or len(encoded) > (8 * 1024 * 1024 + 2) // 3 * 4:
            raise ValueError()
        payload = base64.b64decode(encoded, validate=True)
        if not 1 <= len(payload) <= 8 * 1024 * 1024 or raw.get("bytes") != len(payload) or hashlib.sha256(payload).hexdigest() != raw.get("image_sha256"):
            raise ValueError()
        actual = _tiff_info(payload)
        if any(raw.get(key) != actual[key] or records[0].get(key) != actual[key] for key in RASTER_FIELDS):
            raise ValueError()
        if actual["samples_per_pixel"] != len(raw["assets"]) + 1 or not actual["extra_samples"]:
            raise ValueError()
        for key in (*GRID_FIELDS, "assets", "mask_band", "image_sha256", "bytes", "event_time", "calibration", "data_kind", "units"):
            if records[0].get(key) != raw.get(key):
                raise ValueError()
        if raw["scene"]["id"] != raw["item_id"] or raw["scene"]["collection"] != raw["collection"]:
            raise ValueError()
        if _clock(raw["scene"]["properties"].get("datetime")) != _clock(raw.get("event_time")):
            raise ValueError()
    except (ValueError, TypeError, KeyError):
        raise RuntimeError("Retained spectral AOI bytes, scene or grid metadata changed") from None
    if calibrated:
        _calibrated(raw, band)
    identity = {key: metadata[key] for key in ("id", "source_id", "raw_hash", "records_hash")}
    identity.update(metadata_hash=digest(metadata), image_sha256=raw["image_sha256"], band=band)
    clocks = {key: records[0].get(key) for key in ("event_time", "available_at", "known_from", "retrieved_at")}
    for value in clocks.values():
        _clock(value)
    return {"identity": identity, "metadata": metadata, "raw": raw, "clocks": clocks,
            "runtime": {"dataset_id": identifier, "name": "aoi-" + identifier + ".tif", "sha256": raw["image_sha256"],
                        "band": raw["assets"].index(band) + 1, "mask_band": raw["mask_band"], "count": actual["samples_per_pixel"],
                        "width": actual["width"], "height": actual["height"], "transform": actual["georeferencing"]["gdal_geotransform"]}}


def _selection(store, body):
    if not isinstance(body, dict) or body.get("operation") not in ("band_summary", "ndvi"):
        raise ValueError("Choose band_summary or ndvi")
    operation = body["operation"]
    allowed = {"operation", "dataset_id", "band", "name"} if operation == "band_summary" else {"operation", "red_dataset_id", "nir_dataset_id", "scl_dataset_id", "exclude_scl_classes", "name"}
    if set(body) - allowed:
        raise ValueError("Unsupported raster feature fields")
    if "name" in body and (not isinstance(body["name"], str) or not body["name"].strip() or len(body["name"]) > 200 or any(ord(c) < 32 for c in body["name"])):
        raise ValueError("Raster feature name must contain 1..200 printable characters")
    if operation == "band_summary":
        assets = {"band": _asset(store, body.get("dataset_id"), body.get("band"))}
        raw = assets["band"]["raw"]
        if raw.get("data_kind") == "bottom_of_atmosphere_reflectance":
            _calibrated(raw, body["band"])
        elif raw.get("calibration") is not None:
            raise ValueError("Stored DN metadata must not claim an applied reflectance calibration")
        controls = {"operation": operation, "dataset_id": body["dataset_id"], "band": body["band"]}
        unit = "1" if raw.get("data_kind") == "bottom_of_atmosphere_reflectance" else "stored_DN"
        if body["band"] == "SCL":
            raise ValueError("SCL is categorical; select it as an NDVI quality mask rather than averaging class codes")
    else:
        assets = {"red": _asset(store, body.get("red_dataset_id"), "B04", calibrated=True),
                  "nir": _asset(store, body.get("nir_dataset_id"), "B08", calibrated=True)}
        controls = {"operation": operation, "red_dataset_id": body["red_dataset_id"], "nir_dataset_id": body["nir_dataset_id"]}
        if "scl_dataset_id" in body:
            assets["scl"] = _asset(store, body["scl_dataset_id"], "SCL")
            if assets["scl"]["raw"].get("data_kind") != "stored_numeric_band_values" or assets["scl"]["raw"].get("calibration") is not None:
                raise ValueError("SCL must retain original categorical codes, not calibrated spectral values")
            classes = body.get("exclude_scl_classes", DEFAULT_SCL_EXCLUSIONS)
            if not isinstance(classes, list) or len(classes) > 12 or any(type(value) is not int or not 0 <= value <= 11 for value in classes) or len(set(classes)) != len(classes):
                raise ValueError("SCL exclusions must be unique integer codes from 0 to 11")
            if any(item["raw"]["resampling"] != "nearest" for item in assets.values()):
                raise ValueError("Categorical SCL screening requires matching nearest-neighbor AOIs")
            controls.update(scl_dataset_id=body["scl_dataset_id"], exclude_scl_classes=sorted(classes))
        elif "exclude_scl_classes" in body:
            raise ValueError("SCL class exclusions require an exact scl_dataset_id")
        first = assets["red"]["raw"]
        if any({key: item["raw"].get(key) for key in GRID_FIELDS} != {key: first.get(key) for key in GRID_FIELDS} for item in assets.values()):
            raise ValueError("NDVI inputs must share the exact scene, returned grid, bbox, shape and resampling")
        events = [_clock(item["clocks"]["event_time"], nullable=False) for item in assets.values()]
        if len(set(events)) != 1:
            raise ValueError("Same-scene acquisition clocks must agree")
        unit = "1"
    first = next(iter(assets.values()))["raw"]
    context = {"record_type": "raster_feature_summary", "source_id": "raster_features", "operation": operation, "unit": unit,
               "band": controls.get("band"), "collection": first["collection"], "item_id": first["item_id"],
               "bbox": first["bbox"], "width": first["width"], "height": first["height"], "resampling": first["resampling"],
               "symbol": None, "entity_id": None, "parent_clocks": [{"role": role, "dataset_id": item["identity"]["id"], **item["clocks"]} for role, item in assets.items()]}
    for clock in ("event_time", "available_at", "known_from", "retrieved_at"):
        values = [_clock(item["clocks"][clock]) for item in assets.values()]
        context[clock] = max(values).isoformat() if all(value is not None for value in values) else None
    return controls, assets, context


RASTER_SCRIPT = r'''import hashlib,json
from pathlib import Path
import numpy as np
import rasterio
def summarize(arrays,masks,p):
    shape=next(iter(arrays.values())).shape
    assert all(v.shape==shape for v in arrays.values()),'Raster grids differ'
    total=int(np.prod(shape));valid=np.ones(shape,dtype=bool)
    counts={k:0 for k in p['exclusion_fields']}
    def exclude(reason,condition):
        nonlocal valid
        rejected=valid&condition;counts[reason]=int(np.count_nonzero(rejected));valid&=~condition
    roles=['red','nir'] if p['controls']['operation']=='ndvi' else ['band']
    exclude('source_mask_excluded_pixels',~np.logical_and.reduce([masks[r] for r in roles]))
    exclude('nonfinite_input_excluded_pixels',~np.logical_and.reduce([np.isfinite(arrays[r]) for r in roles]))
    if 'scl' in arrays:
        scl=arrays['scl']
        with np.errstate(invalid='ignore'):
            acceptable=masks['scl']&np.isfinite(scl)&(scl==np.floor(scl))&(scl>=0)&(scl<=11)
        exclude('scl_invalid_excluded_pixels',~acceptable)
        exclude('scl_class_excluded_pixels',np.isin(scl,p['controls']['exclude_scl_classes']))
    with np.errstate(divide='ignore',invalid='ignore',over='ignore'):
        if p['controls']['operation']=='ndvi':
            denominator=arrays['nir']+arrays['red']
            exclude('zero_denominator_excluded_pixels',denominator==0)
            result=(arrays['nir']-arrays['red'])/denominator
        else:result=arrays['band']
    bad_result=~np.isfinite(result)
    if p['controls']['operation']=='ndvi':bad_result|=~np.isfinite(denominator)
    exclude('nonfinite_result_excluded_pixels',bad_result)
    values=result[valid];count=int(values.size)
    stats={k:None for k in p['statistic_fields']}
    if count:
        stats=dict(min=float(np.min(values)),max=float(np.max(values)),mean=float(np.mean(values)),std=float(np.std(values,ddof=0)),
                   p05=float(np.quantile(values,.05,method='linear')),p50=float(np.quantile(values,.5,method='linear')),p95=float(np.quantile(values,.95,method='linear')))
        assert all(np.isfinite(v) for v in stats.values()),'Summary statistics overflow'
    row={**p['context'],**stats,**counts,'total_pixels':total,'valid_pixels':count,
         'ndvi_outside_unit_range_pixels':int(np.count_nonzero((values<-1)|(values>1))) if p['controls']['operation']=='ndvi' else 0}
    assert count+sum(counts.values())==total,'Pixel accounting mismatch'
    return row
p=json.loads(Path('/data/input.json').read_text())
manifest=json.loads(Path('/data/manifest.json').read_text())
available={a['dataset_id']:a for a in manifest['assets']}
arrays={};masks={}
for role,s in p['sources'].items():
    asset=available[s['dataset_id']]
    assert hashlib.sha256(Path(asset['path']).read_bytes()).hexdigest()==s['sha256'],'Raster byte identity mismatch'
    with rasterio.open(asset['path']) as src:
        assert (src.width,src.height,src.count)==(s['width'],s['height'],s['count']),'Raster shape mismatch'
        assert src.crs.to_epsg()==4326 and np.allclose(src.transform.to_gdal(),s['transform'],rtol=0,atol=1e-12),'Raster grid mismatch'
        arrays[role]=src.read(s['band']).astype(np.float64)
        alpha=src.read(s['mask_band'])
        masks[role]=(src.read_masks(s['band'])>0)&np.isfinite(alpha)&(alpha>0)
row=summarize(arrays,masks,p)
output={'schema':'quantlab2.raster-features.v1','controls':p['controls'],'records':[row],
        'parser_versions':{'numpy':np.__version__,'rasterio':rasterio.__version__},
        'quantile_method':'linear','std_ddof':0,'ndvi_clipped':False,'exclusion_priority':p['exclusion_fields']}
Path('/outputs/raster-features.json').write_text(json.dumps(output,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False),encoding='utf-8')
print(json.dumps({'valid_pixels':row['valid_pixels'],'total_pixels':row['total_pixels']},sort_keys=True))
'''


def _validate_output(output, controls, context):
    if (not isinstance(output, dict) or output.get("schema") != SCHEMA or output.get("controls") != controls
            or output.get("std_ddof") != 0 or output.get("quantile_method") != "linear" or output.get("ndvi_clipped") is not False
            or output.get("exclusion_priority") != list(EXCLUSION_FIELDS) or not isinstance(output.get("records"), list) or len(output["records"]) != 1):
        raise RuntimeError("Raster feature output identity or numerical contract changed")
    row = output["records"][0]
    if not isinstance(row, dict) or any(row.get(key) != value for key, value in context.items()):
        raise RuntimeError("Raster features changed inherited source identity or clocks")
    total = context["width"] * context["height"]
    for key in (*EXCLUSION_FIELDS, "total_pixels", "valid_pixels", "ndvi_outside_unit_range_pixels"):
        if type(row.get(key)) is not int or not 0 <= row[key] <= total:
            raise RuntimeError("Raster feature pixel counts are invalid")
    if row["total_pixels"] != total or row["valid_pixels"] + sum(row[key] for key in EXCLUSION_FIELDS) != total or row["ndvi_outside_unit_range_pixels"] > row["valid_pixels"]:
        raise RuntimeError("Raster feature exclusion counts do not partition the exact grid")
    for key in STATISTICS:
        value = row.get(key)
        if row["valid_pixels"] == 0:
            if value is not None: raise RuntimeError("Empty raster summaries must retain unknown statistics")
        elif type(value) not in (int, float) or not math.isfinite(value):
            raise RuntimeError("Raster summary statistics must be finite")
    if row["valid_pixels"] and not (row["min"] <= row["p05"] <= row["p50"] <= row["p95"] <= row["max"] and row["min"] <= row["mean"] <= row["max"] and row["std"] >= 0):
        raise RuntimeError("Raster summary statistic ordering is inconsistent")
    if controls["operation"] == "band_summary" and any(row[key] for key in ("zero_denominator_excluded_pixels", "ndvi_outside_unit_range_pixels", "scl_invalid_excluded_pixels", "scl_class_excluded_pixels")):
        raise RuntimeError("Band summary contains unrelated NDVI/SCL counts")


def extract(store, body):
    from . import research_scripts
    controls, assets, context = _selection(store, body)
    source = {"name": "Built-in " + controls["operation"], "language": "python", "code": RASTER_SCRIPT,
              "inputs": {"controls": controls, "sources": {role: item["runtime"] for role, item in assets.items()}, "context": context,
                         "exclusion_fields": list(EXCLUSION_FIELDS), "statistic_fields": list(STATISTICS)},
              "dataset_ids": list(dict.fromkeys(item["identity"]["id"] for item in assets.values())),
              "asset_selections": [{"dataset_id": item["identity"]["id"], "name": item["runtime"]["name"]} for item in assets.values()], "timeout_seconds": 120}
    # One dataset may provide multiple roles; stage its bytes only once.
    source["asset_selections"] = list({item["dataset_id"]: item for item in source["asset_selections"]}.values())
    script = research_scripts.run(store, source)
    if script["status"] != "succeeded":
        raise RuntimeError("Raster extraction failed; inspect retained research run " + script["id"] + ". No provider fetch or host fallback was attempted.")
    produced = next((item for item in script["artifacts"] if item["name"] == "raster-features.json"), None)
    if produced is None:
        raise RuntimeError("Raster extraction did not retain its expected summary output")
    item, payload = research_scripts.artifact(store, script["id"], produced["id"])
    if len(payload) > 1024 * 1024:
        raise RuntimeError("Raster summary output exceeds 1 MiB")
    output = json.loads(payload)
    _validate_output(output, controls, context)
    details = {"schema": SCHEMA, "created_at": utcnow(), "controls": controls,
               "parents": [{"role": role, **asset["identity"]} for role, asset in assets.items()], "context": context,
               "records_hash": digest(output["records"]), "output_hash": digest(output),
               "code_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(), "template_sha256": hashlib.sha256(RASTER_SCRIPT.encode()).hexdigest(),
               "script_id": script["id"], "script_receipt_hash": script["receipt_hash"], "artifact_id": item["id"], "artifact_sha256": item["sha256"]}
    details["receipt_hash"] = digest(details)
    provenance = {"raster_extraction": details, "producer_script_id": script["id"], "producer_receipt_hash": script["receipt_hash"],
                  "producer_artifact_id": item["id"], "producer_artifact_sha256": item["sha256"]}
    metadata = store.save_dataset({"source_id": "raster_features", "raw": {"schema": SCHEMA, "extraction": details, "output": output,
        "extractor_source": Path(__file__).read_bytes().decode("utf-8")}, "records": output["records"], "provenance": provenance,
        "simulated": any(asset["metadata"].get("simulated", False) for asset in assets.values()),
        "warnings": ["Statistics describe pixels on the retained resampled AOI, not independent ground samples, object counts or issuer exposure.",
                     "NDVI is the mean/statistics of individual pixel ratios; it is not a ratio of average bands. No range clipping is applied.",
                     "Required input masks are intersected; optional SCL screening is a declared categorical rule, not a guarantee of cloud-free data.",
                     "Original per-parent clocks are retained. Availability stays unknown if any required parent has unknown availability."]},
        name=body.get("name", "Satellite " + controls["operation"]))
    return {"dataset": metadata, "records": output["records"], "extraction": details, "script_id": script["id"]}


def get(store, identifier):
    from . import research_scripts
    snapshot = store.dataset_raw(_id(identifier))
    metadata, raw = snapshot["dataset"], snapshot["raw"]
    if metadata.get("source_id") != "raster_features" or not isinstance(raw, dict) or raw.get("schema") != SCHEMA:
        raise ValueError("Select a built-in raster feature dataset")
    details = raw.get("extraction")
    if (not isinstance(details, dict) or digest({k: v for k, v in details.items() if k != "receipt_hash"}) != details.get("receipt_hash")
            or metadata.get("provenance", {}).get("raster_extraction") != details or not isinstance(raw.get("extractor_source"), str)
            or hashlib.sha256(raw["extractor_source"].encode()).hexdigest() != details.get("code_sha256")):
        raise RuntimeError("Raster extraction receipt/source integrity failure")
    controls, assets, context = _selection(store, details["controls"])
    if details["parents"] != [{"role": role, **asset["identity"]} for role, asset in assets.items()] or context != details["context"]:
        raise RuntimeError("Raster extraction parent identity or clocks changed")
    output = raw["output"]
    _validate_output(output, controls, context)
    records = store.dataset(identifier)["records"]
    if digest(records) != details["records_hash"] or records != output["records"] or digest(output) != details["output_hash"]:
        raise RuntimeError("Raster extraction records changed")
    script = research_scripts.load_receipt(store, details["script_id"])
    item, payload = research_scripts.artifact(store, script["id"], details["artifact_id"])
    source = store.read_blob(script["source_blob_hash"])
    if (script["receipt_hash"] != details["script_receipt_hash"] or item["sha256"] != details["artifact_sha256"] or json.loads(payload) != output
            or hashlib.sha256(source["script"].encode()).hexdigest() != details["template_sha256"]
            or source["inputs"].get("controls") != controls or source["inputs"].get("context") != context
            or source["inputs"].get("sources") != {role: asset["runtime"] for role, asset in assets.items()}):
        raise RuntimeError("Raster extraction producer evidence changed")
    expected = {"producer_script_id": script["id"], "producer_receipt_hash": script["receipt_hash"], "producer_artifact_id": item["id"], "producer_artifact_sha256": item["sha256"]}
    if any(metadata["provenance"].get(key) != value for key, value in expected.items()):
        raise RuntimeError("Raster extraction producer references changed")
    return {"dataset": metadata, "records": records, "extraction": details, "script_id": script["id"]}


def reproduce(store, identifier):
    from . import research_scripts
    original = get(store, identifier)
    replay = research_scripts.reproduce(store, original["script_id"])
    return {"dataset_id": identifier, "extraction_receipt_hash": original["extraction"]["receipt_hash"], **replay}
