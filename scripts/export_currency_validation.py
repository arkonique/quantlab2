"""Export numerical and aggregate receipt evidence; never export rate tables."""
import hashlib
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from quantlab.service import Service
from quantlab.store import digest


def main():
    service=Service();engine=hashlib.sha256((ROOT/"build/quantlab-core.exe").read_bytes()).hexdigest()
    candidates=[]
    for path in sorted(service.store.home.glob("evidence/*-currency-rates-reference-*/currency-rates-reference.json")):
        report=json.loads(path.read_text(encoding="utf-8"))
        if not report.get("calendars_only") and set(report.get("currencies",[]))=={"USD","CAD","EUR","GBP","JPY","CHF","AUD","NZD"} and report["engine_sha256"]==engine:
            candidates.append((path,report))
    if not candidates:raise RuntimeError("Run final eight-currency reference validation first")
    path,reference=candidates[-1]
    if reference["status"]!="passed":raise RuntimeError("Latest complete currency reference validation failed")
    if digest({k:v for k,v in reference.items() if k!="receipt_hash"})!=reference["receipt_hash"]:raise RuntimeError("Currency reference receipt integrity failure")
    for name,sha in reference["dependencies"].items():
        if hashlib.sha256((ROOT/name).read_bytes()).hexdigest()!=sha:raise RuntimeError("Currency reference dependency changed: "+name)
    evidence=ROOT/"docs/evidence";evidence.mkdir(exist_ok=True)
    (evidence/"currency-rates-reference.json").write_bytes(path.read_bytes())
    latest=service.store.setting("latest_currency_validation")
    if not latest:raise RuntimeError("Run saved official currency market validation first")
    market=json.loads(Path(latest["path"]).read_text(encoding="utf-8"))
    if digest({k:v for k,v in market.items() if k!="receipt_hash"})!=market["receipt_hash"]:raise RuntimeError("Currency market receipt integrity failure")
    if market["engine_sha256"]!=engine:raise RuntimeError("Currency market validation engine changed")
    for name,sha in market["module_hashes"].items():
        if hashlib.sha256((ROOT/"quantlab"/name).read_bytes()).hexdigest()!=sha:raise RuntimeError("Currency market module changed: "+name)
    summary={k:market[k] for k in ("id","kind","status","started_at","finished_at","engine_sha256","module_hashes","currencies","limits","check_count","failed_check_count","currency_count","receipt_hash")}
    summary.update(experiment_count=len(market["experiments"]),all_reproduced=all(x["reproduced"] for x in market["experiments"]),
                   scope="Aggregate source identities, realized growth comparisons and control outcomes; complete rate vectors and raw source tables excluded.")
    if "cad_compounded_index" in market:summary["cad_compounded_index"]=market["cad_compounded_index"]
    (evidence/"currency-market.json").write_text(json.dumps(summary,indent=2,allow_nan=False)+"\n",encoding="utf-8")
    dates=sum(row["individual_dates_compared"] for row in reference["calendar_comparisons"])
    lines=["# Major-currency rates validation","",
        f"**{reference['checks']:,} independent checks passed**, including {dates:,} individual calendar dates across USD, CAD, EUR, GBP, JPY, CHF, AUD and NZD. Calendar comparisons are grouped by month; the date count is not added again to the numerical-check total.","",
        "The independent runner compares QuantLib schedules, day counts, realized/future overnight coupons, negative rates, shifted/locked observations, historical term fixings, OIS/term/basis calibration and full quote-refit risk. Inputs in that runner are explicitly synthetic. [Reference evidence](evidence/currency-rates-reference.json).","",
        f"Saved primary and explicitly identified redistributed observations passed {market['check_count']} comparisons/controls across {market['currency_count']} currencies. {len(market['experiments'])} native experiments were retained; exact archived replay: {summary['all_reproduced']}.","",
        "Full-precision SARON closing history is now fetched automatically from the exact SNB zirepo/H0 series. The received full snapshot ends on 2026-11-13 and omits 14 administrator correction dates. Historical realized-rate comparisons do not establish current freshness or complete history. See [published-curve and SARON coverage](PUBLISHED_CURVES.md).","",
        "| Currency | Source or redistributor | State | Realized period | Day count |","|---|---|---|---|---|"]
    for row in market["currencies"]:
        source=row.get("source",{}).get("source_id",row.get("source_id",""))
        lines.append(f"| {row['currency']} | `{source}` | {row['status']} | {row.get('start','')} to {row.get('end','')} | {row.get('day_count','')} |")
    lines += ["", "These checks compare native realized amounts against a separate product over the source's actual observation dates. Missing and late required values reject. CAD's official compounded index provides an additional rounding-bounded comparison where the saved index covers the interval.","",
        "Official historical fixing access does not provide or validate every forward discount, term or basis curve. USD SOFR has separate public Eris curve/cashflow checks; published EUR, GBP, JPY and CHF curves have separate raw-source, QuantLib and replay checks. CAD/AUD/NZD full free curves remain unverified. Numerical loading is distinct from observed par-quote fit validation.","",
        "Built-in calendar rules are bounded and labelled projections outside verified observations. Japan ends in 2099; NZD ends in 2052. Known UK/Japan one-off closures and the NZD 2026 anniversary-calendar change are retained. UTC receipt availability is distinct from a local fixing date and original publication vintage.","",
        "The release tests currency mixing, foreign parent rejection, exact index/tenor, calendar/source artifact integrity, explicit anchors, authenticated HTTP, terminal/SDK/pipelines and archived replay. The dashboard defaults to CAD and separates published-curve loading from quote calibration. Full market-quote refits require an actual quote-calibrated parent.","",
        "[Currency profiles and scope](CURRENCY_RATES.md), [workflow setup](RATES_WORKFLOW.md), [aggregate source evidence](evidence/currency-market.json).",""]
    (ROOT/"docs/CURRENCY_VALIDATION.md").write_text("\n".join(lines),encoding="utf-8")
    print(json.dumps({"reference_checks":reference["checks"],"calendar_dates":dates,"market_checks":market["check_count"],"currencies":market["currency_count"],"market_status":market["status"]}))


if __name__=="__main__":main()
