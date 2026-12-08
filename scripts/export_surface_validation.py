"""Export surface validation summaries without private quote chains or credentials."""
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from quantlab.service import Service


def main():
    service = Service()
    evidence = ROOT / "docs/evidence"
    evidence.mkdir(exist_ok=True)
    reference_summaries = []
    for pattern, filename, exported in (
        ("*-surface-reference-*", "surface-reference.json", "surface-reference.json"),
        ("*-convex-reference-*", "convex-reference.json", "convex-reference.json"),
    ):
        paths = sorted(service.store.home.glob("evidence/" + pattern + "/" + filename))
        if not paths:
            raise RuntimeError("Missing independent evidence: " + filename)
        content = paths[-1].read_bytes()
        report = json.loads(content)
        if report["status"] != "passed":
            raise RuntimeError("Latest independent evidence failed: " + filename)
        (evidence / exported).write_bytes(content)
        reference_summaries.append({"file": exported, "checks": report["checks"], "status": report["status"],
                                    "engine_sha256": report["engine_sha256"]})
    latest = service.store.setting("latest_surface_validation")
    if not latest:
        raise RuntimeError("Run fixed-policy live surface validation first")
    original = json.loads(Path(latest["path"]).read_text(encoding="utf-8"))
    rows = []
    for run in original["runs"]:
        selection = run.get("selection", {})
        result = run.get("result", {})
        rows.append({key: run.get(key) for key in ("dataset_id", "method", "mode", "fetched_at", "records_hash", "raw_hash",
                        "accepted", "converged", "reproduced", "workflow_verified", "receipt_hash", "error", "approval_scope")}
                    | {"currency": selection.get("provenance", {}).get("premium_currency"),
                       "selected_quote_count": selection.get("quality", {}).get("selected_quotes"),
                       "split_counts": selection.get("quality", {}).get("role_counts"),
                       "engine": run.get("engine"), "fit": result.get("fit"), "certificate": result.get("certificate"),
                       "bound_evaluation": run.get("bound_evaluation"),
                       "rejected_fit_use_blocked": run.get("rejected_fit_use_blocked")})
    summary = {key: original[key] for key in ("id", "policy", "status", "workflow_verified", "accepted_fits", "rejected_fits",
                  "accepted_calibrated_expiry_fits", "accepted_expiry_holdout_fits", "finished_at", "receipt_hash", "limitations")}
    summary.update(runs=rows, independent=reference_summaries,
                   engine_sha256=hashlib.sha256((ROOT / "build/quantlab-core.exe").read_bytes()).hexdigest(),
                   scope="Sanitized diagnostics only; complete quote chains, raw responses, credentials and user registry excluded.")
    (evidence / "surface-market.json").write_text(json.dumps(summary, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    lines = ["# Volatility-surface validation", "", "The native C++ evaluators and native HiGHS calibration have separate mathematical,",
             "numerical, quote-fit and interface checks. Fixed selection and price gates were", "declared before the final public-chain snapshots were fetched.", "",
             "## Independent numerical evidence", "", "| Family | Checks | Status |", "|---|---:|---|"]
    for ref in reference_summaries:
        lines.append(f"| [{ref['file']}](evidence/{ref['file']}) | {ref['checks']} | {ref['status']} |")
    lines += ["", "## Final received public chains", "", "| Currency | Family | Mode | Accepted | Train RMSE | Strike holdout RMSE | Whole-expiry RMSE | Replay |",
              "|---|---|---|---|---:|---:|---:|---|"]
    number = lambda v: "n/a" if v is None else f"{v:.6f}"
    for row in rows:
        fit = row.get("fit") or {}
        lines.append(f"| {row['currency'] or '?'} | `{row['method']}` | `{row['mode']}` | {row['accepted']} | "
                     f"{number(fit.get('training',{}).get('spread_rmse'))} | {number(fit.get('strike_holdout',{}).get('spread_rmse'))} | "
                     f"{number(fit.get('whole_expiry_holdout',{}).get('spread_rmse'))} | {row['reproduced']} |")
    lines += ["", "RMSE is measured in half-spreads. Default gates are RMSE <= 1 and at least 80%",
              "inside bid/ask, separately for training and supplied holdout classes. Solver", "convergence, strict model constraints and archived replay are additional checks.", "",
              "`expiry_holdout` excludes complete interior expiries from fitting. Rejected", "fits remain rejected and accepted-fit binding blocks them. `observed_expiries`",
              "uses every selected expiry node, retaining fixed strike holdouts. Its approval", "is restricted to exact calibrated maturities; other bound queries are rejected.",
              "An explicit model scenario does not inherit that market approval. A passing", "mathematical certificate does not establish unseen-expiry prediction accuracy.", "",
              "The convex family assumes bounded terminal support and atomic distributions.", "It reports atom masses and one-sided Greeks; smooth density at the atoms is not", "invented. SSVI supplies a smooth but more restrictive shared smile shape.", "",
              "These are received current BTC/ETH inverse-option snapshots from one venue.", "Index/forward discounting follows that venue's convention. This does not prove", "historical, equity-option, cross-venue or execution coverage. See", "[sanitized market evidence](evidence/surface-market.json),", "[SSVI contracts](SURFACES.md) and [convex surfaces](CONVEX_SURFACES.md).", ""]
    (ROOT / "docs/SURFACE_VALIDATION.md").write_text("\n".join(lines), encoding="utf-8")
    print(json.dumps({"market_runs": len(rows), "independent_checks": sum(row["checks"] for row in reference_summaries),
                      "accepted_calibrated_expiry_fits": summary["accepted_calibrated_expiry_fits"],
                      "accepted_expiry_holdout_fits": summary["accepted_expiry_holdout_fits"]}))


if __name__ == "__main__":
    main()
