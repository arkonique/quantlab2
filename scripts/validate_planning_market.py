"""Exercise the planner on an isolated paper book with actual saved IBM quotes.

Forecasts, initial allocation and the future withdrawal are explicit synthetic
assumptions. This checks accounting, liquidity and frozen execution, not forecast
accuracy or observed strategy performance. No provider requests are performed.
"""
from copy import deepcopy
from datetime import datetime,timedelta,timezone
from decimal import Decimal,localcontext
from pathlib import Path
import argparse,hashlib,json,sys,uuid
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from quantlab import native,paper
from quantlab.service import Service
from quantlab.store import digest,utcnow


def validate(home,dataset_id):
    source=Service(home);identifier=uuid.uuid4().hex
    isolated=source.store.home/"development"/("planning-market-"+identifier)
    service=Service(isolated);checks=[];replays=[];plans=[]
    report={"id":identifier,"kind":"saved-quote-and-synthetic-forecast-planning-validation","started_at":utcnow(),
        "engine_sha256":hashlib.sha256(native.engine_path().read_bytes()).hexdigest(),
        "validator_sha256":hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),"checks":checks,"plans":plans,"replays":replays,
        "assumptions":"Synthetic USD100000 paper capital, initial80percent IBM allocation, per-week mean2percent/variance0.0004, future USD70000 withdrawal. These are test inputs, not recommendations or forecasts."}
    def check(label,actual,expected=True,tolerance="0"):
        if isinstance(actual,bool) or isinstance(expected,bool):passed=actual==expected;row={"case":label,"passed":passed}
        else:
            a,b=Decimal(str(actual)),Decimal(str(expected));error=abs(a-b);passed=a.is_finite() and b.is_finite() and error<=Decimal(tolerance)
            row={"case":label,"passed":passed,"absolute_error":float(error),"absolute_tolerance":float(Decimal(tolerance))}
        checks.append(row)
        if not passed:raise AssertionError("Planning validation failed: "+label)
    try:
        snapshot=source.store.dataset(dataset_id);metadata=snapshot["dataset"];raw=source.store.read_blob(metadata["raw_hash"])
        parsed=json.loads(raw) if isinstance(raw,str) else raw
        check("Actual saved IBM source",metadata["source_id"]=="alpha_vantage" and not metadata.get("simulated") and paper._request_symbol(metadata)=="IBM")
        check("Raw daily prices are retained",isinstance(parsed,dict) and bool(parsed.get("Time Series (Daily)")))
        fields={key:deepcopy(metadata[key]) for key in ("source_id","request","fetched_at","provenance","warnings","simulated") if key in metadata}
        copied=service.store.save_dataset({**fields,"raw":raw,"records":snapshot["records"]},"Actual saved IBM raw daily planner validation")
        for key in ("raw_hash","records_hash","fetched_at"):check("Unchanged copied "+key,copied[key]==metadata[key])
        report["source"]={key:metadata[key] for key in ("id","source_id","raw_hash","records_hash","fetched_at","count")}|{"copied_dataset_id":copied["id"]}
        with patch.object(service,"fetch",side_effect=AssertionError("No provider fetch in saved planning proof")) as fetch:
            opening=(datetime.now(timezone.utc)-timedelta(minutes=2)).isoformat()
            account=service.paper({"action":"create","request_id":"OPEN","name":"Synthetic actual-quote planner validation","base_currency":"USD","initial_cash":100000,"as_of":opening})["account_id"]
            binding={"instrument_id":"IBM","symbol":"IBM","currency":"USD","source_id":"alpha_vantage","source_symbol":"IBM","price_basis":"raw","asset_type":"equity"}
            preview=service.paper({"action":"rebalance_preview","account_id":account,"expected_revision":0,"request_id":"INITIAL_PREVIEW","as_of":utcnow(),
                "target_weights":{"IBM":.8},"dataset_ids":[copied["id"]],"instruments":[binding],"commission_bps":1,"slippage_bps":2,"fixed_fee":0,"allow_fractional":True})
            initial=service.paper({"action":"rebalance_commit","account_id":account,"expected_revision":0,"request_id":"INITIAL_COMMIT","as_of":utcnow(),"preview_id":preview["id"]})
            quote=initial["quotes"]["IBM"];day=quote["event_time"][:10]
            price=Decimal(parsed["Time Series (Daily)"][day]["4. close"])
            check("Frozen quote equals original raw close",quote["price"],price,"0.0000000001")
            report["source"].update(quote_date=day,currency_basis=quote.get("currency_basis"),availability_basis=quote.get("availability_basis"))
            baseline=service.paper_account(account);today=datetime.now(timezone.utc).date()
            period={"date":today.isoformat(),"expected_returns":[.02],"covariance":[[.0004]],"cash_return":0,"cash_flow":0,
                "cash_floor":1000,"lower_bounds":[0],"upper_bounds":[1],"turnover_limit":2}
            def selection(periods,terminal):
                cutoff=utcnow()
                return {"account_id":account,"expected_revision":1,"as_of":cutoff,"forecast_as_of":cutoff,"asset_ids":["IBM"],
                    "periods":periods,"terminal_date":terminal.isoformat(),"risk_aversion":1,"commission_bps":1,"slippage_bps":2,
                    "max_execution_delay_seconds":900}
            one=service.planning({"action":"run",**selection([deepcopy(period)],today+timedelta(days=7))})
            second={**deepcopy(period),"date":(today+timedelta(days=7)).isoformat(),"cash_flow":-70000}
            horizon=service.planning({"action":"run",**selection([deepcopy(period),second],today+timedelta(days=14))})
            for plan in (one,horizon):
                check("Native plan accepted",plan["result"].get("accepted") is True and plan["result"].get("converged") is True)
                check("Native trajectory reconciles",plan["result"]["reconciliation"]["passed"])
                plans.append({"id":plan["id"],"receipt_hash":plan["receipt_hash"],"forecast_hash":plan["data_binding"]["forecast_payload_hash"],
                    "period_count":len(plan["result"]["periods"]),"accepted":True,"engine_sha256":plan["engine"]["sha256"]})
            check("Planning leaves paper revision unchanged",service.paper_account(account)["revision"]==1)
            check("Future withdrawal changes today's optimal allocation",one["result"]["periods"][0]["holdings"]["IBM"]-horizon["result"]["periods"][0]["holdings"]["IBM"]>50000)
            check("Withdrawal cash is reserved before next trade",horizon["result"]["periods"][0]["cash_after"]>=70000)
            check("Future withdrawal does not occur today",horizon["result"]["periods"][0]["cash_flow"]==0)
            with localcontext() as context:
                context.prec=50;previous_cash=Decimal(str(baseline["state"]["cash"]))
                previous_value=Decimal(str(baseline["positions"][0]["quantity"]))*price
                total_return=Decimal(0);total_cost=Decimal(0);total_flows=Decimal(0)
                for i,row in enumerate(horizon["result"]["periods"]):
                    if i:previous_value*=Decimal("1.02")
                    flow=Decimal(str(row["cash_flow"]));trade=Decimal(str(row["trades"]["IBM"]))
                    cost=abs(trade)*(Decimal(".0002")+Decimal(".0001")*(1+(Decimal(".0002") if trade>=0 else -Decimal(".0002"))))
                    expected_cash=previous_cash+flow-trade-cost;held=previous_value+trade
                    check("Decimal projected cash "+str(i),row["cash_after"],expected_cash,"0.000001")
                    check("Decimal projected execution cost "+str(i),row["execution_cost"],cost,"0.000001")
                    check("Decimal projected holdings "+str(i),row["holdings"]["IBM"],held,"0.000001")
                    check("Decimal projected equity "+str(i),row["equity_after"],expected_cash+held,"0.000001")
                    check("Strict projected cash and exposure constraints "+str(i),row["cash_before_trade"]>=0 and row["cash_after"]>=row["cash_floor"] and row["constraint_violation"]<=horizon["result"]["solver_diagnostics"]["acceptance_tolerance"])
                    total_return+=held*Decimal(".02");total_cost+=cost;total_flows+=flow
                    previous_value=held;previous_cash=expected_cash
                terminal=previous_cash+previous_value*Decimal("1.02")
                check("Decimal forecast terminal wealth",horizon["result"]["forecast_terminal_equity"],terminal,"0.000001")
                initial_equity=Decimal(str(baseline["state"]["equity"]))
                check("Decimal whole-horizon wealth identity",terminal,initial_equity+total_flows+total_return-total_cost,"0.000001")
            preview_body={"action":"preview","plan_id":horizon["id"],"account_id":account,"expected_revision":1,"request_id":"PLAN_PREVIEW","as_of":utcnow()}
            frozen=service.planning(preview_body)
            check("Frozen preview exactly matches native first-step parameters",digest(frozen["params"])==digest(horizon["result"]["first_step"]["rebalance_params"]))
            check("Frozen preview exactly matches first-step fills and costs",digest(frozen["result"])==digest(horizon["result"]["first_step"]["rebalance_result"]))
            check("Preview is idempotent",service.planning(preview_body)["id"]==frozen["id"])
            commit_body={"action":"commit","preview_id":frozen["id"],"account_id":account,"expected_revision":1,"request_id":"PLAN_COMMIT","as_of":utcnow()}
            committed=service.planning(commit_body);final=service.paper_account(account)
            check("Exactly first step adds one revision",final["revision"]==2)
            check("Future projected withdrawal was not booked",final["state"]["external_flows"]==baseline["state"]["external_flows"]==0)
            check("Committed cash equals accepted first step",final["state"]["cash"],horizon["result"]["periods"][0]["cash_after"],"0.000001")
            check("Committed holdings equal accepted first step",final["positions"][0]["market_value"],horizon["result"]["periods"][0]["holdings"]["IBM"],"0.000001")
            check("Strict actual nonnegative cash",final["state"]["cash"]>=70000)
            check("Commit and original preview retries stay idempotent",service.planning(commit_body)["id"]==committed["id"] and service.planning(preview_body)["id"]==frozen["id"])
            try:service.planning({**preview_body,"request_id":"NEW_STALE_PREVIEW","as_of":utcnow()});stale_rejected=False
            except ValueError:stale_rejected=True
            check("Changed account blocks a new stale-plan preview",stale_rejected)
            for plan in (one,horizon):
                replay=service.planning({"action":"replay","id":plan["id"]});check("Archived plan reproduces after book changed",replay["matches"])
                replays.append({"id":plan["id"],"kind":"plan","reproduced":True})
            for receipt in (initial,frozen,committed):
                replay=service.paper_replay({"receipt_id":receipt["id"]});check("Archived paper financial/plan replay",replay["matches"])
                replays.append({"id":receipt["id"],"kind":receipt["kind"],"reproduced":True})
            from quantlab.jobs import Jobs
            check("No future operations scheduled",not Jobs(service.store).list())
            check("No provider requests or credentials copied",fetch.call_count==0 and not service.store.connections())
            report["workflow"]={"initial_revision":1,"final_revision":final["revision"],"future_cash_flow_posted":False,"future_trades_scheduled":False,
                "first_step_committed":True,"forecast_affected_first_step":True,"paper_request_idempotency":"passed","no_provider_requests":True}
    except (ValueError,RuntimeError,KeyError,TypeError,ArithmeticError,AssertionError,OSError) as error:
        report["error"]={"type":type(error).__name__,"message":str(error)}
    report.update(finished_at=utcnow(),check_count=len(checks),failed_check_count=sum(not row["passed"] for row in checks),replay_count=len(replays),
        status="passed" if "error" not in report and all(row["passed"] for row in checks) else "failed",
        limitations=["Actual saved raw IBM prices are valuation inputs, not executable quotes. USD and raw adjustment semantics remain explicit source bindings.",
            "Forecast returns, covariance, capital and future withdrawal are synthetic declared assumptions; no prediction accuracy or investment performance claim.",
            "Deterministic single-currency fractional planning with proportional fees and first-step-only paper execution; no stochastic recourse, fixed-fee/lot optimization, live orders or automatic future funding."])
    report["receipt_hash"]=digest(report);path=isolated/"planning-market.json";path.write_text(json.dumps(report,indent=2)+"\n",encoding="utf-8")
    summary={key:report[key] for key in ("id","status","finished_at","check_count","failed_check_count","replay_count","receipt_hash")}|{"path":str(path)}
    source.store.set_setting("latest_planning_validation",summary)
    if report["status"]=="passed":
        (ROOT/"docs/evidence/planning-market.json").write_text(json.dumps(report,indent=2)+"\n",encoding="utf-8")
        text=["# Portfolio planning validation","",f"Passed {report['finished_at']}: {len(checks)} checks and {len(replays)} exact archived plan/paper replays.","",
            "An actual saved IBM raw daily snapshot was copied unchanged into an isolated store. Original source bytes, normalized hashes and actual receipt availability were preserved. The paper account and forecasts are explicitly synthetic; no user holdings, credentials, provider requests or broker operations were involved.","",
            "The case starts a USD100,000 paper account, allocates80% to IBM with1bp commission and2bp slippage, and compares one- and two-period plans. A declared USD70,000 withdrawal in the second period changes the first allocation and requires advance cash preparation. Only the separately reviewed first paper rebalance commits; the future withdrawal and later trades never post.","",
            "Independent50-digit Decimal equations verify every projected cash transition, proportional execution cost, holding value, terminal wealth and conservation identity. Currency comparisons allow0.000001; native feasibility/KKT checks have their own recorded normalized tolerances. Frozen preview parameters and fill/cost outputs match the accepted first step exactly. Duplicate requests return the same receipts; a changed account rejects a new stale preview. Archived plans and paper receipts reproduce after the book changes.","",
            "The illustrative interval forecasts (mean2%, variance0.0004) and planned withdrawal are test assumptions, not observations or recommendations. This proves this bounded deterministic accounting/execution workflow; it does not validate expected returns, investment performance, executable liquidity or stochastic recourse.","",
            "Reproduce with `python scripts/validate_planning_market.py --dataset SAVED_IBM_DATASET_ID`; add `--home PATH` for another private state directory.","",
            "[Aggregate receipt](evidence/planning-market.json), [planner workflow and limits](PORTFOLIO_PLANNING.md), [independent optimization reference](evidence/planning-reference.json).",""]
        prose="\n".join(text)
        for before,after in (("USD100","USD 100"),("allocates80","allocates 80"),("with1bp","with 1 bp"),("and2bp","and 2 bp"),("USD70","USD 70"),("Independent50","Independent 50"),("allow0.","allow 0."),("mean2%","mean 2%"),("variance0.","variance 0.")):prose=prose.replace(before,after)
        (ROOT/"docs/PLANNING_VALIDATION.md").write_text(prose,encoding="utf-8")
    print(json.dumps(summary),flush=True);return report


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument("--home");parser.add_argument("--dataset",required=True)
    args=parser.parse_args();raise SystemExit(validate(args.home,args.dataset)["status"]!="passed")
