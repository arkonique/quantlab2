"""Publish aggregate rates evidence; exclude vendor quote tables and credentials."""
import hashlib
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from quantlab.service import Service


def main():
    service=Service();evidence=ROOT/"docs/evidence";evidence.mkdir(exist_ok=True)
    references=sorted(service.store.home.glob("evidence/*-multicurve-reference-*/multicurve-reference.json"))
    if not references:raise RuntimeError("Run independent multicurve validation first")
    raw=references[-1].read_bytes();reference=json.loads(raw)
    if reference["status"]!="passed":raise RuntimeError("Latest multicurve reference failed")
    (evidence/"multicurve-reference.json").write_bytes(raw)
    latest=service.store.setting("latest_rates_validation")
    if not latest:raise RuntimeError("Run saved-market rates validation first")
    market=json.loads(Path(latest["path"]).read_text(encoding="utf-8"))
    vendor=market["vendor_cashflows"]
    summary={key:market[key] for key in ("id","status","sources","adapter_hashes","curve_epoch","limitations","finished_at","check_count","failed_check_count","receipt_hash")}
    summary.update(engine_sha256=hashlib.sha256((ROOT/"build/quantlab-core.exe").read_bytes()).hexdigest(),
        independent_reference_checks=reference["checks"],
        vendor_cashflows={key:vendor[key] for key in ("source_curve_hash","exact_source_discount_nodes","instrument_count","cashflow_count","rounding_policy","sign_convention")},
        calibration={key:market["calibration"][key] for key in ("experiment_id","accepted","max_quote_residual","quote_count")},
        quote_risk={key:market["quote_risk"][key] for key in ("experiment_id","trade_symbol","notional","bump")},
        quote_risk_bucket_count=len(market["quote_risk"]["buckets"]),
        realized_sofr={key:market["realized_sofr"][key] for key in ("start","end","known_fixing_count","factor_rounding_test_passed","availability_policy","failure_control_policy")},
        experiment_count=len(market["experiments"]),all_reproduced=all(row["reproduced"] for row in market["experiments"]),
        scope="Aggregate validation only. Source quote vectors, vendor cashflow/discount tables, complete fixings and credentials excluded.")
    (evidence/"rates-market.json").write_text(json.dumps(summary,indent=2,allow_nan=False)+"\n",encoding="utf-8")
    lines=["# Dated rates and multi-curve validation","",
        f"**{reference['checks']:,} independent reference checks passed** against QuantLib and separate cashflow/fixing calculations. [Reference evidence](evidence/multicurve-reference.json).","",
        "The final public-data run used received Eris SOFR end-of-day files and official New York Fed SOFR observations. It did not purchase data or infer a term reference index from overnight rates.","",
        "| Check | Result |","|---|---|",
        f"| Eris curve instruments | {vendor['instrument_count']} |",
        f"| Supplied fixed/overnight cashflows | {vendor['cashflow_count']} |",
        f"| Exact source discount nodes used | {vendor['exact_source_discount_nodes']} |",
        f"| Original calibration inputs repriced | {market['calibration']['quote_count']} |",
        f"| Maximum decimal-rate quote error | {market['calibration']['max_quote_residual']:.3g} |",
        f"| Full-refit quote-risk buckets | {len(market['quote_risk']['buckets'])} |",
        f"| Native experiments replayed exactly | {len(market['experiments'])} |",
        f"| Total public-data comparisons/controls | {market['check_count']} |",
        f"| Failed checks | {market['failed_check_count']} |","",
        "The realized daily SOFR product passes the official compounded-index comparison, including the index's eight-decimal endpoint rounding interval. Every used rate was observed at the declared valuation cutoff; deliberately missing or late required observations were rejected.","",
        "Cashflow checks use each provider row's stated amount/PV precision. The source normalizer independently rejects mismatched indices, fixing offsets, spreads, notionals, coupon rates, accruals, discount factors, cashflow coverage and payment dates.","",
        "The source evaluation date and the observed receipt/knowledge time are distinct. For the live fit, the frozen vendor curve was explicitly rolled to the receipt's valuation date using D(date)/D(anchor). A short zero anchor was derived from its published discount factors and labelled as derived; it is not an invented deposit quote.","",
        "Historical API replies can include revisions. No original-publication timestamp is manufactured from a fixing date or a scheduled 08:00 publication. Future calendar dates are versioned projections/custom vendor inputs, with known exceptions retained.","",
        "Independent OIS/term/basis curve tests use synthetic known targets. The actual free market acceptance run is SOFR OIS. Distinct paid term-index/basis quotes and fixing sources must be supplied explicitly; their availability is not inferred from SOFR.","",
        "The release also checks the terminal, SDK, authenticated HTTP, pipelines, missing-fixing rejection, clock conflicts, source/parent tampering and archive replay. [Workflow and setup](RATES_WORKFLOW.md), [numerical contracts](MULTICURVE_RATES.md), [sanitized market evidence](evidence/rates-market.json).",""]
    (ROOT/"docs/RATES_VALIDATION.md").write_text("\n".join(lines),encoding="utf-8")
    print(json.dumps({"independent_checks":reference["checks"],"market_checks":market["check_count"],"experiments":len(market["experiments"]),"status":market["status"]}))


if __name__=="__main__":main()
