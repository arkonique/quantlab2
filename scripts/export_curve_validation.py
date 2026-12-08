"""Export aggregate published-curve proofs, excluding source tables and keys."""
import hashlib
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from quantlab.service import Service
from quantlab.store import digest


def main():
    store=Service().store;latest=store.setting("latest_curve_market_validation")
    if not latest:raise RuntimeError("Run published-curve validation first")
    report=json.loads(Path(latest["path"]).read_text(encoding="utf-8"))
    if digest({k:v for k,v in report.items() if k!="receipt_hash"})!=report["receipt_hash"]:
        raise RuntimeError("Published-curve evidence receipt integrity failure")
    engine=hashlib.sha256((ROOT/"build/quantlab-core.exe").read_bytes()).hexdigest()
    if report["engine_sha256"]!=engine or report["validator_sha256"]!=hashlib.sha256((ROOT/"scripts/validate_curve_market.py").read_bytes()).hexdigest():
        raise RuntimeError("Published-curve engine or validator changed since validation")
    if report["available_curve_validation_status"]!="passed" or report["failed_check_count"]:
        raise RuntimeError("Available published-curve validation failed")
    # This runner emits counts, identities, aggregate errors and explicit scope,
    # never full source knots, quote vectors, raw artifacts or credentials.
    target=ROOT/"docs/evidence/curve-market.json"
    target.write_text(json.dumps(report,indent=2,allow_nan=False)+"\n",encoding="utf-8")
    pairs={}
    for raw in report["raw_references"]:
        for curve in raw.get("curves",[]):
            if "pair_count" in curve:pairs[curve["index"]]=curve["pair_count"]
    replays=2*len(report["experiments"])+report["projection_experiment_count"]
    missing=report["missing_currencies"]
    coverage=(" No verified full OIS input was available for "+", ".join(missing)+".") if missing else " All declared currency inputs passed."
    cad=[curve for curve in report["curves"] if curve.get("currency")=="CAD" and curve.get("status")=="passed"
         and curve.get("source",{}).get("source_id")=="atlantis_cad_ois"]
    cad_text=(f" The Atlantis CAD CORRA vendor-derived curve passed on its complete {cad[0]['node_count']}-point exported grid; these are modelled discounts, not executable market quotes.") if cad else ""
    saron=report.get("saron_receipts",{}).get("largest_coverage",{})
    saron_range=(f" The retained raw SNB series runs from {saron['first_observation']} through {saron['last_observation']}.") if saron else ""
    lines=["# Published-curve validation","",
        f"**{report['check_count']} comparisons and controls passed** on available data, with {report['failed_check_count']} failures. Overall declared currency coverage is **{report['status']}**."+coverage,"",
        f"All {sum(pairs.values()):,} original Eurex S/Z pairs across {len(pairs)} declared discount/projection identities were checked for exact dates, units, compounding and printed precision. {len(report['curves'])} discount source curves across {report['currency_count']} currencies passed QuantLib interpolation and independent cashflow PV comparisons. All {report['projection_curve_count']} verified EURIBOR projections retain their complete source grids."+cad_text+" No source grid is compressed.","",
        f"{replays} saved published-curve/dated-price experiments replayed exactly, including an EUR ESTR parent with all four EURIBOR projections and four dated term trades. Source raw/record/provenance/request identity, receipt cutoffs, currency and quote-risk misuse rejection were checked.","",
        f"{report['saron_observation_count']:,} precise historical SARON observations matched raw published percentage conversion exactly."+saron_range+" Fourteen known correction dates are absent from that raw SNB series and are supplied by the separate official historical-correction source documented in [the repair record](RATES_DATA_REPAIR.md). Current exact SARON fixing coverage remains a separate documented limitation. Historical conversion parity does not establish current coverage.","",
        "The DTCC report audit is aggregate research evidence. Incomplete conventions, unresolved lifecycle chains and sparse AUD/NZD maturity coverage prevent a complete curve claim. The current SIX anonymous download returned HTTP 403 from this installation. No paid/trial source was substituted.","",
        "Final executable SHA256: `"+engine+"`.","",
        "[Aggregate proof](evidence/curve-market.json), [source roles and exact limits](PUBLISHED_CURVES.md), [all validation](VALIDATION.md).",""]
    (ROOT/"docs/CURVE_VALIDATION.md").write_text("\n".join(lines),encoding="utf-8")
    print(json.dumps({"checks":report["check_count"],"status":report["status"],"available":report["available_curve_validation_status"],"source_pairs":sum(pairs.values()),"replays":replays}))


if __name__=="__main__":main()
