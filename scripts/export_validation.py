"""Export credential-free validation summaries, never private raw snapshots."""
import hashlib
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from quantlab.service import Service
from quantlab.store import utcnow


_OBSERVATION_FIELDS=("source_id","status","checked_at","count","reason","missing_fields","records_hash","raw_hash","validation_id",
                     "dataset_id","fetched_at","basis","provider_outage_established","scope","request_started_at","verified_at",
                     "id","kind","receipt_hash")
_PROOF_FIELDS=("adapter_sha256","adapter_artifact","normalizer_contract_unchanged","original_response_reproduces_records",
               "request_hash","provenance_hash","adapter_blob_hash","normalizer_ast_sha256","verification_policy")
_SAFE_ERROR_TYPES={"ValueError","RuntimeError","TypeError","KeyError","OSError","ConnectionError","TimeoutError","HTTPError","URLError"}


def _observation_summary(row):
    if not isinstance(row,dict):return None
    result={key:row[key] for key in _OBSERVATION_FIELDS if key in row}
    if "error" in row:
        # Historical receipts may contain adapter exception text. Keep that
        # private; current checks record a safe exception class only.
        result["error"]=row["error"] if isinstance(row["error"],str) and row["error"] in _SAFE_ERROR_TYPES else "Details retained in the private local receipt"
    if isinstance(row.get("proof"),dict):
        result["proof"]={key:row["proof"][key] for key in _PROOF_FIELDS if key in row["proof"]}
    return result


def source_summary(row):
    """Export the dated projection and its separate, allowlisted evidence."""
    result=_observation_summary(row)
    for key in ("last_explicit_check","latest_ingestion","latest_successful_ingestion"):
        result[key]=_observation_summary(row.get(key))
    result["explicit_check_superseded"]=bool(row.get("explicit_check_superseded"))
    return result


def main():
    service=Service()
    status=service.validation_status()
    evidence=ROOT/"docs"/"evidence"
    evidence.mkdir(exist_ok=True)
    sources=[source_summary(row) for row in status["sources"]]
    reference=status["reference"]
    if reference:
        original=service.store.home/"evidence"/reference["id"]/"reference-validation.json"
        (evidence/"reference-validation.json").write_bytes(original.read_bytes())
    market=status["market_calibration"]
    fits=[]
    if market:
        report=json.loads((service.store.home/"evidence"/market["id"]/"market-calibration.json").read_text())
        for run in report["runs"]:
            result=run.get("result",{})
            fits.append({"method":run["method"],"expiries":run["expiries"],"accepted":run["accepted"],"reproduced":run.get("reproduced"),"train":result.get("train_metrics"),"holdout":result.get("holdout_metrics"),"optimizer_converged":result.get("optimizer_converged"),"pricing_converged":result.get("pricing_converged"),"engine_sha256":run.get("engine",{}).get("sha256"),"receipt_hash":run.get("receipt_hash")})
    exported={"created_at":utcnow(),"sources":sources,"summary":status["summary"],"market_fits":fits,"reference_checks":reference["checks"] if reference else None,"engine_sha256":hashlib.sha256((ROOT/"build"/"quantlab-core.exe").read_bytes()).hexdigest(),"scope":"Sanitized dated source observations, explicit query checks and numerical summaries only; data_ingested is not a fresh passing validation query. Credentials, raw responses, complete quote chains and personal registry are excluded."}
    (evidence/"live-validation.json").write_text(json.dumps(exported,indent=2,allow_nan=False)+"\n",encoding="utf-8")
    lines=["# Live API and model validation", "", "The dated receipts below identify source observations from this Windows installation.", "A passing explicit check means its specific bounded query was fetched and normalized.", "`data_ingested` identifies a dated stored download; it is not a fresh passing", "validation query. Offline verification preserves the download's original time.", "Older explicit checks remain visible separately, and a later failed attempt is", "not hidden by an older success. These observations do not establish current", "uptime, every dataset, historical publication time, entitlement tier or production SLA.", "", "## Latest source observations", "", "| State | Count |", "|---|---:|"]
    lines += [f"| {key.replace('_',' ')} | {count} |" for key,count in status["summary"].items()]
    lines += ["", "| Provider | Latest observation | Rows | Observed at | Basis | Last explicit check | Checked at |", "|---|---|---:|---|---|---|---|"]
    for row in sources:
        check=row.get("last_explicit_check") or {}
        lines.append(f"| `{row['source_id']}` | {row['status']} | {row.get('count','')} | {row['checked_at']} | {row.get('basis','')} | {check.get('status','')} | {check.get('checked_at','')} |")
    lines += ["", "## Independent numerical evidence", "", f"QuantLib 1.44 and NumPy/SciPy comparisons: **{reference['checks'] if reference else 0} checks; status {reference['status'] if reference else 'not checked'}** against the final engine. See [reference evidence](evidence/reference-validation.json).", "", "## Current-chain calibration", "", "| Model | Expiries | Accepted | Train spread RMSE | Holdout spread RMSE | Exact replay |", "|---|---|---|---:|---:|---|"]
    for fit in fits:
        train=(fit["train"] or {}).get("spread_rmse")
        held=(fit["holdout"] or {}).get("spread_rmse")
        train_text=f"{train:.6f}" if train is not None else "n/a"
        held_text=f"{held:.6f}" if held is not None else "n/a"
        lines.append(f"| {fit['method']} | {', '.join(e[:10] for e in fit['expiries'])} | {fit['accepted']} | {train_text} | {held_text} | {fit['reproduced']} |")
    lines += ["", "The fixed acceptance threshold is RMSE <= 2 in half-spread units for training", "and held-out quotes, alongside optimization/pricing/strike-grid arbitrage gates.", "Acceptance does not mean every individual fitted price lies inside its spread.", "A current single-venue inverse crypto chain is not historical OPRA. Thresholds", "are retained in experiment receipts. Rejected fits remain visible and stop", "downstream accepted pipelines.", "", "## External blockers", "", "IBKR requires your locally running authenticated Client Portal Gateway, TLS", "trust or an explicitly verified certificate pin, and existing market-data rights.", "[Setup guide](IBKR.md). There is no API-key-only retail connection or enabled", "order route. Missing provider credentials remain unconfigured; no subscriptions", "are purchased. Generic REST needs an explicit authorized endpoint and mapping.", "Manual/candidate entries are named integration gaps, not connected products.", "", "Historical instrument history is an accepted reduced capability. XVA,", "venue queue/borrow/funding calibration, distributed", "compute and independent institutional approval remain boundaries documented in", "[MODEL_COVERAGE.md](MODEL_COVERAGE.md).", "", "FRED/ALFRED, Census, BEA and SEC checks used locally configured credentials/identity.", "Keys and contact values are not in these summaries. Full raw snapshots and", "immutable experiment receipts remain under the private local `.quantlab` state.", "[Machine-readable sanitized evidence](evidence/live-validation.json).", ""]
    (ROOT/"docs"/"LIVE_VALIDATION.md").write_text("\n".join(lines),encoding="utf-8")
    print(json.dumps({"sources":len(sources),"summary":status["summary"],"market_runs":len(fits),"reference_checks":exported["reference_checks"]}))


if __name__=="__main__":main()
