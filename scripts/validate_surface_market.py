"""Validate saved public option chains with fixed surface selection and fit gates.

Fetch via QuantLab2 Connections first. This script makes no network requests,
never changes fit tolerances after observing residuals, and retains rejected fits.
"""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import uuid

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from quantlab.service import Service
from quantlab.store import digest, utcnow


def validate(home=None, dataset_ids=None, methods=None, modes=None):
    service = Service(home)
    methods = methods or ["ssvi_calibrate", "convex_calibrate"]
    modes = modes or ["expiry_holdout", "observed_expiries"]
    if not dataset_ids:
        latest = {}
        for dataset in service.store.datasets():
            if dataset["source_id"] == "deribit_options":
                currency = dataset.get("provenance",{}).get("currency") or dataset.get("request", {}).get("currency")
                if currency in {"BTC", "ETH"}:
                    latest.setdefault(currency, dataset["id"])
        dataset_ids = list(latest.values())
    if not dataset_ids:
        raise ValueError("Save a Deribit BTC/ETH option snapshot first")
    report = {"id": uuid.uuid4().hex, "created_at": utcnow(), "kind": "public-market-volatility-surfaces",
              "runs": [], "policy": {"surface_selection": {}, "params": {},
              "selection": "adapter defaults fixed before fitting; no residual-based quote or expiry removal",
              "acceptance": "native default spread RMSE <= 1 and within-bid/ask fraction >= .8 for training, strike holdouts and whole-expiry holdouts; optimizer must converge"},
              "script_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
              "limitations": ["Observed current single-venue BTC/ETH inverse options; no historical or equity option coverage claim.",
                              "Index/forward discounting is the venue quote convention, not an independently observed USD curve.",
                              "The analytic model certificate and empirical quote-fit acceptance are separate results.",
                              "Rejected fits are preserved and cannot be used by accepted-fit-bound evaluation."]}
    for identifier, method, mode in [(identifier, method, mode) for identifier in dataset_ids for method in methods for mode in modes]:
        entry = {"dataset_id": identifier, "method": method, "mode": mode}
        try:
            dataset = service.store.dataset(identifier)["dataset"]
            entry.update(records_hash=dataset["records_hash"], raw_hash=dataset["raw_hash"], fetched_at=dataset["fetched_at"])
            print(json.dumps({"running": identifier, "method": method, "fetched_at": dataset["fetched_at"]}), flush=True)
            receipt = service.run({"method": method, "dataset_id": identifier,
                                   "surface_selection": {"mode": mode},
                                   "hypothesis": "Predeclared default surface fit to received public chain, including interior whole-expiry holdouts"})
            result = receipt["result"]
            replay = service.reproduce(receipt["id"])
            entry.update(experiment_id=receipt["id"], receipt_hash=receipt["receipt_hash"], engine=receipt["engine"],
                         selection=receipt["data_binding"], approval_scope=receipt["surface_approval"], accepted=result["accepted"], converged=result["converged"],
                         reproduced=replay["matches"], result=result)
            if result["accepted"]:
                # Preserve the supplied expiry carry covariates. No inferred
                # interest/dividend curve is introduced by this validation.
                carries = {}
                for quote in receipt["params"]["quotes"]:
                    if quote["maturity"] in result["surface"]["maturities"]:
                        carries.setdefault(quote["maturity"], (quote["forward"], quote["discount_factor"]))
                queries = [{"maturity": t, "forward": f, "discount_factor": df, "log_moneyness": k,
                            "option": option} for t, (f, df) in sorted(carries.items())
                           for k in (-2., -.6, -.3, 0., .3, .6, 2.) for option in ("call", "put")]
                evaluation_method = {"ssvi_calibrate":"ssvi_surface", "convex_calibrate":"convex_surface"}[method]
                evaluated = service.run({"method": evaluation_method, "surface_fit_id": receipt["id"],
                                         "params": {"queries": queries}})
                priced_replay = service.reproduce(evaluated["id"])
                rows = evaluated["result"]["evaluations"]
                finite = all(row["price"] >= 0 and (row.get("terminal_density") is None or row["terminal_density"] >= -1e-12) for row in rows)
                entry["bound_evaluation"] = {"experiment_id": evaluated["id"], "queries": len(rows),
                                             "reproduced": priced_replay["matches"], "nonnegative_price_density": finite}
                entry["workflow_verified"] = replay["matches"] and priced_replay["matches"] and finite
            else:
                # A failed model fit is an expected observable outcome, and its
                # failed acceptance must remain an effective downstream gate.
                blocked = False
                try:
                    service.run({"method": "ssvi_surface" if method=="ssvi_calibrate" else "convex_surface", "surface_fit_id": receipt["id"], "params": {"queries": []}})
                except ValueError as exc:
                    blocked = "accepted surface" in str(exc)
                entry["rejected_fit_use_blocked"] = blocked
                entry["workflow_verified"] = replay["matches"] and blocked
            print(json.dumps({"dataset_id": identifier, "method": method, "mode": mode,"accepted": entry["accepted"], "converged": entry["converged"],
                              "workflow_verified": entry["workflow_verified"], "fit": result["fit"]}), flush=True)
        except (ValueError, RuntimeError, KeyError) as exc:
            entry.update(accepted=False, workflow_verified=False, error=str(exc))
            print(json.dumps({"dataset_id": identifier, "error": str(exc)}), flush=True)
        report["runs"].append(entry)
    report.update(workflow_verified=all(row["workflow_verified"] for row in report["runs"]),
                  accepted_fits=sum(row["accepted"] for row in report["runs"]),
                  rejected_fits=sum(not row["accepted"] for row in report["runs"]), finished_at=utcnow())
    report["accepted_calibrated_expiry_fits"]=sum(row["accepted"] and row["mode"]=="observed_expiries" for row in report["runs"])
    report["accepted_expiry_holdout_fits"]=sum(row["accepted"] and row["mode"]=="expiry_holdout" for row in report["runs"])
    report["status"] = "verified" if report["workflow_verified"] else "failed"
    report["receipt_hash"] = digest(report)
    destination = service.store.home / "evidence" / report["id"]
    destination.mkdir(parents=True)
    path = destination / "surface-market.json"
    path.write_text(json.dumps(report, indent=2, allow_nan=False), encoding="utf-8")
    service.store.set_setting("latest_surface_validation", {key: report[key] for key in
        ("id", "status", "workflow_verified", "accepted_fits", "rejected_fits", "accepted_calibrated_expiry_fits","accepted_expiry_holdout_fits", "finished_at") } | {"path": str(path)})
    print(json.dumps({"status": report["status"], "accepted_fits": report["accepted_fits"],
                      "rejected_fits": report["rejected_fits"], "path": str(path)}), flush=True)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--home")
    parser.add_argument("--dataset", action="append", help="Saved dataset ID; repeat for BTC and ETH")
    parser.add_argument("--method", action="append", choices=("ssvi_calibrate", "convex_calibrate"))
    parser.add_argument("--mode", action="append", choices=("expiry_holdout", "observed_expiries"))
    args = parser.parse_args()
    report = validate(args.home, args.dataset, args.method, args.mode)
    return int(not report["workflow_verified"])


if __name__ == "__main__":
    raise SystemExit(main())
