"""Verify portable bundle launch from a new temporary extraction."""
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import subprocess
import sys
import tempfile
import zipfile
from datetime import datetime, timedelta, timezone


def smoke_learning_exports(root,home,environment,command):
    """Exercise bundled help and standalone artifacts using isolated state."""
    def verify_manifest(artifact):
        serialized=artifact["manifest_json"].encode("utf-8")
        canonical=json.dumps(artifact["manifest"],sort_keys=True,separators=(",",":"),ensure_ascii=False,allow_nan=False).encode("utf-8")
        if serialized!=canonical or json.loads(serialized)!=artifact["manifest"]:
            raise RuntimeError("Extracted export manifest JSON differs from its exact canonical bytes")
        unsigned={key:value for key,value in artifact["manifest"].items() if key!="manifest_sha256"}
        expected_hash=hashlib.sha256(json.dumps(unsigned,sort_keys=True,separators=(",",":"),ensure_ascii=False,allow_nan=False).encode()).hexdigest()
        if expected_hash!=artifact["manifest"]["manifest_sha256"]:
            raise RuntimeError("Extracted export manifest hash failed")
    learning=command("learning")
    expected=learning.get("coverage",{})
    steps=[step for chapter in learning.get("chapters",[]) for step in chapter["steps"]]
    source_ids={row.get("id",row.get("source_id")) for row in command("catalog")}
    method_ids={row["id"] for row in command("methods")}
    if (expected.get("steps")!=len(steps) or len({step["id"] for step in steps})!=len(steps)
            or {step["source_id"] for step in steps if "source_id" in step}!=source_ids
            or {step["method_id"] for step in steps if "method_id" in step}!=method_ids
            or expected.get("sources")!=len(source_ids) or expected.get("methods")!=len(method_ids)):
        raise RuntimeError("Extracted learning feature coverage differs from the release contract")
    if learning["progress"]["status"]!="new" or learning["progress"]["visited_step_ids"]:
        raise RuntimeError("Extracted release unexpectedly contains saved tour progress")
    estimate=learning.get("estimated_minutes",{})
    if (not isinstance(estimate.get("min"),int) or not isinstance(estimate.get("max"),int)
            or estimate["min"]<sum(step.get("minutes",.5) for step in steps) or estimate["max"]<estimate["min"]):
        raise RuntimeError("Extracted full-tour duration estimate is missing")
    manuals=command("manuals")
    if {row["id"] for row in manuals}!={"user","research","reference","limitations","tutorial","case-studies"}:raise RuntimeError("Extracted release is missing a bundled manual")
    for entry in manuals:
        manual=command("manual",entry["id"])
        if manual["filename"]!=entry["filename"] or len(manual["markdown"])<100:
            raise RuntimeError("Extracted bundled manual could not be read")
    progress_code='''import json
from unittest.mock import patch
from quantlab.sdk import LocalClient
from quantlab.service import Service
c=LocalClient()
with patch.object(Service,"fetch",side_effect=AssertionError("Reading the tour must not fetch")),patch.object(Service,"run",side_effect=AssertionError("Reading the tour must not run a model")):
    tour=c.learning();first=tour["chapters"][0]["steps"][0]["id"]
    assert c.learning_progress("accept")["status"]=="accepted"
    assert c.learning_progress("visit",first)["visited_step_ids"]==[first]
    saved=c.learning_progress("later")
    assert saved["status"]=="later" and saved["step_id"]==first
print(json.dumps({"step_id":first,"status":saved["status"]}))
'''
    prepared=subprocess.run([sys.executable,"-c",progress_code],cwd=root,env=environment,
                            capture_output=True,text=True,timeout=30)
    if prepared.returncode:raise RuntimeError("Extracted tour opt-in/progress workflow failed")
    saved=json.loads(prepared.stdout);restarted=command("learning")
    if restarted["progress"]["status"]!="later" or restarted["progress"]["visited_step_ids"]!=[saved["step_id"]]:
        raise RuntimeError("Extracted tour progress did not persist across process restart")
    matrix=command("export-capabilities")
    if matrix["supported_methods"]!=["backtest"] or matrix["live_orders"]:
        raise RuntimeError("Extracted script-export capability boundaries changed")
    if {row["id"] for row in matrix["targets"]}!={"tradingview","ibkr","questrade"}:
        raise RuntimeError("Extracted script-export targets are missing")
    output=home.parent/"learning-export-smoke";output.mkdir()
    self_tests=0
    for target in ("tradingview","ibkr","questrade"):
        arguments=("export-strategy","--target",target,"--file","examples/exports/sma-rule.json")
        artifact=command(*arguments)
        verify_manifest(artifact)
        path=output/artifact["filename"]
        exported=command(*arguments,"--output",str(path))
        payload=path.read_bytes()
        if (payload!=artifact["content"].encode("utf-8") or b"\r\n" in payload or
                hashlib.sha256(payload).hexdigest()!=artifact["manifest"]["content_sha256"] or
                exported["manifest"]!=artifact["manifest"] or artifact["metadata"]["live_orders"] or
                exported["manifest_json"]!=artifact["manifest_json"] or
                artifact["metadata"]["credentials_embedded"]):
            raise RuntimeError("Extracted script content, exact-byte hash or read-only boundary failed")
        again=subprocess.run([sys.executable,"-m","quantlab",*arguments,"--output",str(path)],
            cwd=root,env=environment,capture_output=True,text=True,timeout=30)
        if again.returncode==0 or path.read_bytes()!=payload:
            raise RuntimeError("Extracted script export overwrote an existing file")
        if target=="tradingview":
            if not payload.startswith(b"//@version=6\n") or b"process_orders_on_close=true" not in payload:
                raise RuntimeError("Extracted Pine v6 source is missing its declared execution timing")
        else:
            child=subprocess.run([sys.executable,"-I",str(path),"--self-test"],cwd=output,
                env=environment,capture_output=True,text=True,timeout=30)
            if child.returncode:raise RuntimeError("Extracted standalone signal script failed its offline self-test")
            result=json.loads(child.stdout)
            if not result["self_test"] or result["network_requests"]!=0 or result["live_orders"]:
                raise RuntimeError("Extracted signal self-test requested external access")
            self_tests+=1
    defaults=output/"default-rule.json"
    defaults.write_text(json.dumps({"schema":"quantlab2.sma.v1"}),encoding="utf-8")
    default_export=command("export-strategy","--target","ibkr","--file",str(defaults))
    verify_manifest(default_export)
    if type(default_export["manifest"]["rule"]["commission_bps"]) is not float:
        raise RuntimeError("Extracted default-rule float manifest case was not exercised")
    backtest=command("run","backtest","--params",json.dumps({"prices":[100,110,120,130,140,100,90,110,120],
        "fast":1,"slow":2,"commission_bps":20,"slippage_bps":10,"initial_cash":100}))
    bound=command("export-strategy","--target","ibkr","--receipt",backtest["id"])
    verify_manifest(bound)
    origin=bound["manifest"]["origin"]
    if origin["receipt_hash"]!=backtest["receipt_hash"] or not origin["native_receipt_verified"]:
        raise RuntimeError("Extracted saved-backtest export did not preserve its verified native receipt")
    report=output/"synthetic-bonds-tutorial.json"
    tutorial=subprocess.run([sys.executable,"examples/tutorials/run_tutorials.py","--product","bonds",
        "--home",str(home.parent/"synthetic-tutorial-state"),"--output",str(report)],cwd=root,env=environment,
        capture_output=True,text=True,timeout=30)
    if tutorial.returncode:raise RuntimeError("Extracted synthetic bonds tutorial failed")
    summary=json.loads(tutorial.stdout);evidence=json.loads(report.read_text(encoding="utf-8"))
    if (not summary["computational_replay_passed"] or summary["runs"]!=2 or summary["economic_null_rejected"] or
            len(evidence["runs"])!=2 or not all(row["replay_matches"] for row in evidence["runs"])):
        raise RuntimeError("Extracted tutorial did not retain/replay both native calculations")
    return {"learning_coverage":expected,"tour_opt_in_persistence":"passed","bundled_manuals_read":len(manuals),
        "strategy_export_targets":3,"strategy_export_content_hashes":"passed","strategy_export_no_clobber":"passed",
        "strategy_export_manifest_canonical_bytes":"passed",
        "standalone_signal_self_tests":self_tests,"native_backtest_export_replay":"passed",
        "pine_v6_source_generation":"passed","pine_runtime_verified":False,
        "synthetic_tutorial_native_replays":2}


def main():
    archive_path = Path(sys.argv[1]).resolve()
    with tempfile.TemporaryDirectory(prefix="quantlab-release-") as temporary:
        extracted = Path(temporary)
        with zipfile.ZipFile(archive_path) as archive:
            for member in archive.namelist():
                path = PurePosixPath(member)
                if path.is_absolute() or ".." in path.parts or "\\" in member or ":" in member or not member.startswith("QuantLab2/"):
                    raise RuntimeError("Unsafe archive path")
            manifest = json.loads(archive.read("QuantLab2/MANIFEST.sha256.json"))
            for name, expected in manifest.items():
                if hashlib.sha256(archive.read("QuantLab2/" + name)).hexdigest() != expected:
                    raise RuntimeError("Hash mismatch: " + name)
            archive.extractall(extracted)
        root = extracted / "QuantLab2"
        environment = dict(os.environ, QUANTLAB_HOME=str(extracted / "isolated-state"))
        def command(*arguments):
            process = subprocess.run([sys.executable, "-m", "quantlab", *arguments], cwd=root, env=environment, capture_output=True, text=True, timeout=30)
            if process.returncode:
                raise RuntimeError(process.stderr)
            return json.loads(process.stdout)
        health = command("doctor")
        learning_exports=smoke_learning_exports(root,extracted/"isolated-state",environment,command)
        desktop = subprocess.run([str(root / "build/QuantLab2.exe"), "--self-test", "--app-root", str(root),
                                  "--home", str(extracted / "isolated-state"), "--python", sys.executable],
                                 capture_output=True, text=True, timeout=30)
        if desktop.returncode or not json.loads(desktop.stdout).get("passed"):
            raise RuntimeError("Extracted Windows desktop runtime/policy checks failed")
        if command("session-setup")["pending_count"] != 0:
            raise RuntimeError("Fresh extraction has unexpected sign-in requirements")
        setup_inventory_fixture='''from quantlab.service import Service
s=Service()
r=s.setup_wizard()
assert not r["setup_complete"] and r["selected_source_ids"]==[]
fred=next(row for row in r["sources"] if row["id"]=="fred")
assert fred["missing_fields"]==["api_key"] and fred["credential_fields"][0]["secret"]
census=next(row for row in r["sources"] if row["id"]=="census")
assert any(field["name"]=="api_key" and field["secret"] for field in census["credential_fields"])
assert r["sources"] and all(row["selectable"] for row in r["sources"])
assert {row["id"] for row in r["sources"]}=={row["id"] for row in s.catalog()}
assert s.connections()==[]
'''
        def setup_fixture(code,description):
            prepared=subprocess.run([sys.executable,"-c",code],cwd=root,env=environment,capture_output=True,text=True,timeout=30)
            if prepared.returncode:raise RuntimeError(description+": "+prepared.stderr)
        setup_fixture(setup_inventory_fixture,"Extracted first-run setup inventory failed")
        setup_folder=extracted/"setup config folder";setup_folder.mkdir()
        setup_config=setup_folder/"API setup.json"
        setup_keys={"fred":"SYNTHETIC-PORTABLE-FRED-KEY","census":"SYNTHETIC-PORTABLE-CENSUS-KEY"}
        setup_document={"schema":"quantlab2.setup.v1","env_file":"private setup.env",
            "sources":[{"source_id":"fred","credentials":{"api_key":{"env":"FRED_API_KEY"}}},
                       {"source_id":"census","credentials":{"api_key":{"env":"CENSUS_API_KEY"}}},
                       {"source_id":"bank_of_canada","credentials":{}}],
            "entitlement":{"personal_use":True,"storage":True,"display":True,"redistribution":False}}
        setup_config.write_text(json.dumps(setup_document),encoding="utf-8")
        (setup_folder/"private setup.env").write_text("FRED_API_KEY="+setup_keys["fred"]+"\nCENSUS_API_KEY="+setup_keys["census"]+"\n",encoding="utf-8")
        setup_dry=command("setup","--config",str(setup_config),"--dry-run")
        if not setup_dry["valid"] or setup_dry["env_references_resolved"]!=2:
            raise RuntimeError("Extracted CLI config dry-run failed")
        setup_fixture(setup_inventory_fixture,"Extracted config dry-run changed first-run state")
        setup_imported=command("setup","--config",str(setup_config))
        if not setup_imported["setup_complete"] or setup_imported["config_import"]["source_count"]!=3:
            raise RuntimeError("Extracted CLI setup config import failed")
        if any(key in json.dumps(setup_imported) for key in setup_keys.values()):
            raise RuntimeError("Extracted config import exposed a credential")
        setup_document["sources"][0]["credentials"]={}
        setup_document["sources"][1]["credentials"]={"api_key":""}
        setup_config.write_text(json.dumps(setup_document),encoding="utf-8")
        setup_reopened=command("setup","--config",str(setup_config))
        if not setup_reopened["setup_complete"] or any(key in json.dumps(setup_reopened) for key in setup_keys.values()):
            raise RuntimeError("Extracted saved-key config reopening failed")
        setup_fixture('''import json
from quantlab.service import Service
s=Service()
assert s.store.credentials("fred")["api_key"]=="SYNTHETIC-PORTABLE-FRED-KEY"
assert s.store.credentials("census")["api_key"]=="SYNTHETIC-PORTABLE-CENSUS-KEY"
r=s.setup_wizard()
assert r["setup_complete"] and set(r["completed_source_ids"])=={"fred","census","bank_of_canada"}
assert "SYNTHETIC-PORTABLE-FRED-KEY" not in json.dumps(r)
assert "SYNTHETIC-PORTABLE-CENSUS-KEY" not in json.dumps(r)
for source_id in ("fred","census","bank_of_canada"):s.remove_connection(source_id)
assert s.connections()==[]
''',"Extracted config key preservation and inventory failed")
        receipt = command("run", "pricing", "--file", "examples/pricing.json")
        reproduced = command("reproduce", receipt["id"])
        sources = command("catalog")
        methods = command("methods")
        ssvi = next(item for item in methods if item["id"] == "ssvi_calibrate")
        fitted = command("run", "ssvi_calibrate", "--params", json.dumps(ssvi["sample_params"]))
        if not fitted["result"]["accepted"] or not command("reproduce", fitted["id"])["matches"]:
            raise RuntimeError("Extracted surface calibration/replay failed")
        query = {"queries": [{"maturity": .5, "forward": 100, "discount_factor": 1, "strike": 100}]}
        surface = command("run", "ssvi_surface", "--surface-fit", fitted["id"], "--params", json.dumps(query))
        if not command("reproduce", surface["id"])["matches"] or surface["data_binding"]["fit_id"] != fitted["id"]:
            raise RuntimeError("Extracted bound surface evaluation/replay failed")
        heston = next(item for item in methods if item["id"] == "heston")
        valuation = command("run", "heston", "--params", json.dumps(heston["sample_params"]))
        pipeline = command("pipeline", "--file", "examples/institutional_pipeline.json")
        constrained = next(item for item in methods if item["id"]=="constrained_portfolio")
        allocation = command("run","constrained_portfolio","--params",json.dumps(constrained["sample_params"]))
        dated = command("instrument","year_fraction","--params",json.dumps({"start":"2024-01-01","end":"2025-01-01","convention":"ACT/ACT ISDA"}))
        queued = command("queue","--file","examples/scheduled_research.json")
        worked = command("worker","--once")
        dated_rates = command("pipeline","--file","examples/multicurve_pipeline.json")
        if dated_rates["status"]!="completed" or len(dated_rates["steps"])!=3:
            raise RuntimeError("Extracted multi-curve calibration/valuation/refit-risk workflow failed")
        if not all(command("reproduce",step["experiment_id"])["matches"] for step in dated_rates["steps"]):
            raise RuntimeError("Extracted multi-curve workflow replay failed")
        currencies=command("instrument","rate_profiles")
        if {item["currency"] for item in currencies["result"]}!={"USD","CAD","EUR","GBP","JPY","CHF","AUD","NZD"}:
            raise RuntimeError("Extracted major-currency profiles are incomplete")
        cad_rates=command("pipeline","--file","examples/cad_rates_pipeline.json")
        if cad_rates["status"]!="completed" or len(cad_rates["steps"])!=3:
            raise RuntimeError("Extracted CAD dated calibration/valuation/parent-refit workflow failed")
        if not all(command("reproduce",step["experiment_id"])["matches"] for step in cad_rates["steps"]):
            raise RuntimeError("Extracted CAD currency-bound workflow replay failed")
        rates_fixture='''from quantlab.service import Service
from tests.test_rates_service import market_fixture,dated_trade
s=Service()
d=s.store.save_dataset(market_fixture(),"Synthetic extracted-release rates fixture")
c=s.run({"method":"multicurve_bootstrap","dataset_id":d["id"]})
assert c["result"]["accepted"]
p=s.run({"method":"multicurve_swap","rate_curve_fit_id":c["id"],"dated_trade":dated_trade()})
assert s.reproduce(c["id"])["matches"] and s.reproduce(p["id"])["matches"]
'''
        prepared_rates=subprocess.run([sys.executable,"-c",rates_fixture],cwd=root,env=environment,capture_output=True,text=True,timeout=30)
        if prepared_rates.returncode:raise RuntimeError("Extracted dated-rate source/parent binding failed: "+prepared_rates.stderr)
        # The public administrator correction source is exercised offline with
        # explicit synthetic PDF bytes; no provider or user credentials are used.
        saron_correction_fixture='''import os
from datetime import datetime,timedelta,timezone
from pathlib import Path
from quantlab import saron_corrections as corrections
from quantlab.service import Service
from tests.test_saron_corrections_service import synthetic_document,historical_trade
s=Service(Path(os.environ["QUANTLAB_HOME"])/"saron-corrections")
source=s.source(corrections.SOURCE_ID)
assert source["free_tier"] and not source["key_required"]
s.save_connection({"source_id":corrections.SOURCE_ID,"credentials":{},
    "entitlement":{"personal_use":True,"storage":True,"display":True}})
with synthetic_document():
    saved=s.fetch({"source_id":corrections.SOURCE_ID,"params":{},"name":"Synthetic extracted-release SARON correction document"})
snapshot=s.store.dataset(saved["id"])
assert saved["count"]==14 and len(snapshot["records"])==14
assert all(row["source_id"]==corrections.SOURCE_ID and row["benchmark_isin"]=="CH0049613687" for row in snapshot["records"])
assert s.store.read_blob(saved["raw_hash"])["document_format"]=="application/pdf"
trade=historical_trade((datetime.now(timezone.utc)+timedelta(seconds=1)).isoformat())
try:
    s.run({"method":"overnight_coupon","dated_trade":trade})
except ValueError as error:
    assert "Missing verified fixing" in str(error)
else:
    raise AssertionError("Missing historical SARON fixing was accepted")
run=s.run({"method":"overnight_coupon","dated_trade":trade,"fixing_dataset_ids":[saved["id"]]})
manifest=run["data_binding"]["fixing_manifest"]
assert len(manifest)==1 and manifest[0]["source_id"]==corrections.SOURCE_ID
assert abs(manifest[0]["value"]+0.00027541)<1e-15
assert s.reproduce(run["id"])["matches"]
assert Service(s.store.home).reproduce(run["id"])["matches"]
'''
        prepared_saron_correction=subprocess.run([sys.executable,"-c",saron_correction_fixture],cwd=root,env=environment,capture_output=True,text=True,timeout=30)
        if prepared_saron_correction.returncode:raise RuntimeError("Extracted SARON correction source binding/replay failed: "+prepared_saron_correction.stderr)
        published_fixture='''import json
from quantlab.service import Service
from quantlab.curve_market_data import normalize_eurex
from tests.test_curve_market_data import eurex_fixture,RECEIVED,REQUEST
s=Service()
d=s.store.save_dataset(normalize_eurex(eurex_fixture("EUR.ESTR.1D",offsets=(3,30,365,730)),currency="EUR",fetched_at=RECEIVED,request=REQUEST),"Synthetic extracted-release published curve")
c=s.run({"method":"published_rates_curve","dataset_id":d["id"],"rate_selection":{"currency":"EUR"},"params":{"query_times":[.1]}})
assert c["result"]["accepted"] and c["result"]["source_node_count"]==4
terms={"start":"2026-12-09","end":"2027-01-08","frequency_months":12}
t={"currency":"EUR","valuation_time":RECEIVED,"valuation_date":"2026-12-06","notional":1000,"legs":[{"kind":"fixed","direction":"pay","rate":.03,**terms},{"kind":"overnight","direction":"receive","index":"EUR-ESTR",**terms}]}
p=s.run({"method":"multicurve_swap","rate_curve_fit_id":c["id"],"dated_trade":t,"params":{"risk_bump":.0001}})
assert "zero_curve_risk" in p["result"]
assert s.reproduce(c["id"])["matches"] and s.reproduce(p["id"])["matches"]
try:s.run({"method":"multicurve_quote_risk","rate_curve_fit_id":c["id"],"dated_trade":t})
except ValueError:pass
else:raise AssertionError("Published nodes cannot be relabelled market calibration quotes")
from quantlab.atlantis_curve_data import normalize as cad_normalize
from tests.test_atlantis_curve_data import fixture as cad_fixture,REQUEST as CAD_REQUEST,RECEIVED as CAD_RECEIVED
cad=s.store.save_dataset(cad_normalize(json.dumps(cad_fixture()),fetched_at=CAD_RECEIVED,request=CAD_REQUEST),"Synthetic extracted-release CAD curve")
cp=s.run({"method":"published_rates_curve","dataset_id":cad["id"],"rate_selection":{"currency":"CAD"},"params":{"query_times":[0,1,29]}})
assert cp["result"]["accepted"] and cp["result"]["source_node_count"]==32
ct={"currency":"CAD","valuation_time":CAD_RECEIVED,"notional":1000,"legs":[{"kind":"fixed","direction":"pay","rate":.03,"start":"2026-12-08","end":"2027-12-08","frequency_months":12},{"kind":"overnight","direction":"receive","index":"CAD-CORRA","start":"2026-12-08","end":"2027-12-08","frequency_months":12}]}
cv=s.run({"method":"multicurve_swap","rate_curve_fit_id":cp["id"],"dated_trade":ct})
assert s.reproduce(cp["id"])["matches"] and s.reproduce(cv["id"])["matches"]
assert Service(s.store.home).reproduce(cv["id"])["matches"]
'''
        prepared_published=subprocess.run([sys.executable,"-c",published_fixture],cwd=root,env=environment,capture_output=True,text=True,timeout=30)
        if prepared_published.returncode:raise RuntimeError("Extracted published-curve parent pricing/replay failed: "+prepared_published.stderr)
        session_fixture='''import json
from quantlab.service import Service
s=Service()
ent={"personal_use":True,"storage":True,"display":True,"redistribution":False}
auth={"auth_kind":"browser_session","session_login_url":"https://example.com/login","manual_instructions":"Synthetic portable feed sign-in"}
s.save_connection({"source_id":"custom_rest","credentials":{"api_key":"SYNTHETIC-PORTABLE-KEY"},"entitlement":ent,"session_auth":auth})
r=s.session_setup()
assert r["pending_count"]==1 and r["entries"][0]["status"]=="needs_signin"
assert "SYNTHETIC-PORTABLE-KEY" not in json.dumps(r)
r=s.session_setup({"confirm_source_id":"custom_rest"})
assert r["entries"][0]["status"]=="manual_confirmed" and r["entries"][0]["verification"]=="manual"
s.save_connection({"source_id":"custom_rest","credentials":{},"preserve_credentials":True,"entitlement":ent,"session_auth":dict(auth,manual_instructions="Updated portable feed sign-in")})
assert s.store.credentials("custom_rest")["api_key"]=="SYNTHETIC-PORTABLE-KEY"
assert s.session_setup()["pending_count"]==1
assert s.session_setup({"confirm_source_id":"custom_rest"})["pending_count"]==0
'''
        prepared_session=subprocess.run([sys.executable,"-c",session_fixture],cwd=root,env=environment,capture_output=True,text=True,timeout=30)
        if prepared_session.returncode:raise RuntimeError("Extracted session-start custom feed setup failed: "+prepared_session.stderr)
        restarted_session=command("session-setup")
        if restarted_session["pending_count"]!=1 or restarted_session["entries"][0]["status"]!="needs_signin":
            raise RuntimeError("Manual sign-in confirmation incorrectly survived a new process session")
        command("disconnect","custom_rest")
        if command("session-setup")["pending_count"]!=0:
            raise RuntimeError("Removed custom connection retained sign-in requirements")
        # Each CLI command starts a fresh host process. These synthetic paper
        # scenarios exercise actual persistent state, not an in-memory mock.
        paper_start=datetime.now(timezone.utc)-timedelta(days=2)
        stamp=lambda hours:(paper_start+timedelta(hours=hours)).isoformat()
        created=command("paper","--params",json.dumps({"action":"create","name":"Synthetic extracted-release paper account",
            "base_currency":"CAD","initial_cash":10000,"as_of":stamp(0),"request_id":"extracted-create",
            "policy":{"commission_bps":2,"slippage_bps":3,"fixed_fee":.5}}))
        paper_id=created["account_id"]
        def paper_action(action,revision,hours,**controls):
            body={"action":action,"account_id":paper_id,"expected_revision":revision,"request_id":"extracted-"+action,
                  "as_of":stamp(hours),**controls}
            return command("paper","--params",json.dumps(body))
        def paper_quotes(hours,price_a=110):
            return {symbol:{"symbol":symbol,"price":price,"currency":"CAD","event_time":stamp(hours),
                "available_at":stamp(hours),"source_reference":"Explicit synthetic extracted-release scenario",
                "price_basis":"raw","manual":True} for symbol,price in (("EXTRACTED_A",price_a),("EXTRACTED_B",50))}
        traded=paper_action("trade",0,1,instrument_id="EXTRACTED_A",side="buy",quantity=10,quotes=paper_quotes(1,100))
        duplicate=paper_action("trade",0,1,instrument_id="EXTRACTED_A",side="buy",quantity=10,quotes=paper_quotes(1,100))
        if duplicate["id"]!=traded["id"]:raise RuntimeError("Extracted paper idempotency failed")
        marked=paper_action("mark",traded["revision"],2,quotes=paper_quotes(2))
        preview=paper_action("rebalance_preview",marked["revision"],3,target_weights={"EXTRACTED_A":.6,"EXTRACTED_B":.3},quotes=paper_quotes(3))
        if not preview["proposal"]["accepted"] or not command("paper-replay",preview["id"],"--receipt")["matches"]:
            raise RuntimeError("Extracted frozen paper rebalance preview/replay failed")
        committed=paper_action("rebalance_commit",marked["revision"],3.01,preview_id=preview["id"])
        detail=command("paper-account",paper_id)
        paper_history_pages={}
        for section in ("valuations","events","receipts"):
            page=command("paper-history",paper_id,"--section",section,"--limit","1")
            if (page["account_id"]!=paper_id or page["section"]!=section or len(page["items"])!=1
                    or page["snapshot_revision"]!=committed["revision"] or page["offset"]!=0
                    or not page["cursor"] or not page["next_cursor"]):
                raise RuntimeError("Extracted paper-history first page or frozen snapshot failed")
            older=command("paper-history",paper_id,"--section",section,"--limit","1","--cursor",page["next_cursor"])
            if older["offset"]!=1 or older["snapshot_revision"]!=page["snapshot_revision"] or older["total"]!=page["total"]:
                raise RuntimeError("Extracted paper-history older page failed")
            paper_history_pages[section]=(page,older)
        persisted=next((item for item in command("paper-accounts") if item["id"]==paper_id),None)
        if persisted is None or detail["latest_receipt_id"]!=committed["id"] or detail["revision"]!=committed["revision"] or persisted["revision"]!=detail["revision"]:
            raise RuntimeError("Extracted paper state did not survive process restart")
        if detail["state"]["cash"]<0 or not detail["state"]["reconciliation"]["passed"] or len(detail["positions"])!=2:
            raise RuntimeError("Extracted paper cash, positions or attribution failed")
        if not command("paper-replay",paper_id)["matches"] or not command("paper-replay",traded["id"],"--receipt")["matches"]:
            raise RuntimeError("Extracted current/historical paper receipt replay failed")
        command("monitoring","--params",json.dumps({"action":"save_account_rule","account_id":paper_id,"auto_mark":False,
            "drawdown_limit":.2,"concentration_limit":.5,"max_quote_age_seconds":7*86400}))
        evaluated=command("monitoring","--params",json.dumps({"action":"evaluate","account_id":paper_id}))
        evaluations=evaluated["evaluations"]
        if len(evaluations)!=1 or evaluations[0]["status"]=="error" or "manual_price" not in {a["code"] for a in evaluations[0]["alerts"]}:
            raise RuntimeError("Extracted paper monitoring did not retain scenario-price alerts")
        if not command("monitoring","--params",json.dumps({"action":"replay","evaluation_id":evaluations[0]["id"]}))["matches"]:
            raise RuntimeError("Extracted monitoring receipt replay failed")
        alerts=command("monitoring")["alerts"]
        active=next((alert for alert in alerts if alert.get("account_id")==paper_id and alert["resolved_at"] is None),None)
        if active is None:raise RuntimeError("Extracted local paper alert was not persisted")
        command("monitoring","--params",json.dumps({"action":"acknowledge","alert_id":active["id"]}))
        if not next(alert for alert in command("monitoring")["alerts"] if alert["id"]==active["id"])["acknowledged"]:
            raise RuntimeError("Extracted paper alert acknowledgment did not persist")
        # Freeze source-backed currency reporting across two independent books.
        # The BoC-shaped observations below are explicitly synthetic fixtures,
        # stored only inside this extraction's isolated state; no fetch occurs.
        usd_created=command("paper","--params",json.dumps({"action":"create","name":"Synthetic extracted-release USD cash",
            "base_currency":"USD","initial_cash":1000,"as_of":stamp(0),"request_id":"extracted-fx-usd-create"}))
        usd_id=usd_created["account_id"]
        fx_fixture='''import json,sys
from quantlab.service import Service
s=Service()
items=[]
for day,received,rate in json.loads(sys.argv[1]):
    series="FXUSDCAD"
    raw={"terms":{"url":"https://www.bankofcanada.ca/terms/"},"seriesDetail":{series:{"label":"USD/CAD",
        "description":"Daily average exchange rate of the US dollar in Canadian dollars.","dimension":{"key":"d","name":"Date"},
        "dateFormat":"daily","metadata":{"unit":"Canadian dollars per US dollar","frequency":"Business daily"}}},
        "observations":[{"d":day,series:{"v":str(rate)}}]}
    row={"event_time":day,"available_at":None,"series":series,"value":rate}
    item=s.store.save_dataset({"source_id":"bank_of_canada","raw":raw,"records":[row],"fetched_at":received,
        "request":{"url":"https://www.bankofcanada.ca/valet/observations/FXUSDCAD/json","params":{"recent":1},"method":"GET","body":None},
        "provenance":{"explicit_synthetic_test_fixture":True}},"Synthetic extracted-release FX fixture")
    items.append({"id":item["id"],"date":day})
print(json.dumps(items))
'''
        fx_fixture_input=[[(paper_start+timedelta(hours=hours)).date().isoformat(),stamp(hours+4),rate]
            for hours,rate in ((0,1.4),(24,1.3))]
        prepared_fx=subprocess.run([sys.executable,"-c",fx_fixture,json.dumps(fx_fixture_input)],cwd=root,env=environment,capture_output=True,text=True,timeout=30)
        if prepared_fx.returncode:raise RuntimeError("Extracted synthetic FX fixture failed: "+prepared_fx.stderr)
        fx_start,fx_end=json.loads(prepared_fx.stdout)
        fx_request={"action":"run","method":"currency_consolidation","account_ids":[paper_id,usd_id],
            "dataset_ids":[fx_start["id"]],"fx_date":fx_start["date"],"reporting_currency":"CAD",
            "scenarios":[{"id":"USD_down_10pct_hypothetical","shocks":{"USD":-.1}}]}
        fx_file=root/"synthetic-fx-consolidation.json"
        fx_file.write_text(json.dumps(fx_request),encoding="utf-8")
        consolidated=command("fx","--file",str(fx_file))
        expected_cad=detail["state"]["equity"]+1400
        if (abs(consolidated["result"]["equity"]-expected_cad)>1e-8
                or abs(consolidated["result"]["scenarios"][0]["pnl"]+140)>1e-8
                or consolidated["params"]["fx_rates"]!={"CAD":1,"USD":1.4}
                or consolidated["data_binding"]["kind"]!="cross_currency_portfolio"):
            raise RuntimeError("Extracted source-bound CAD consolidation/FX stress failed")
        usd_consolidated=command("fx","--params",json.dumps({**fx_request,"reporting_currency":"USD","scenarios":[]}))
        cad_row=next(row for row in usd_consolidated["result"]["accounts"] if row["currency"]=="CAD")
        usd_row=next(row for row in usd_consolidated["result"]["accounts"] if row["currency"]=="USD")
        if (abs(usd_consolidated["result"]["equity"]-expected_cad/1.4)>1e-8
                or abs(cad_row["fx_rate"]-1/1.4)>1e-14 or usd_row["fx_rate"]!=1):
            raise RuntimeError("Extracted native reporting cross-rate conversion failed")
        cad_fx_end=paper_action("mark",committed["revision"],27,quotes=paper_quotes(27,120),request_id="extracted-fx-cad-end-mark")
        for section,(first,older) in paper_history_pages.items():
            retained_first=command("paper-history",paper_id,"--section",section,"--limit","1","--cursor",first["cursor"])
            retained_older=command("paper-history",paper_id,"--section",section,"--limit","1","--cursor",older["cursor"])
            if retained_first!=first or retained_older!=older:
                raise RuntimeError("Extracted paper-history cursor drifted after a later committed valuation")
        usd_fx_end=command("paper","--params",json.dumps({"action":"mark","account_id":usd_id,"expected_revision":0,
            "request_id":"extracted-fx-usd-end-mark","as_of":stamp(27),"quotes":{}}))
        attribution_request={"action":"run","method":"fx_attribution","reporting_currency":"CAD",
            "start_receipt_ids":[committed["id"],usd_created["id"]],"end_receipt_ids":[cad_fx_end["id"],usd_fx_end["id"]],
            "start_dataset_ids":[fx_start["id"]],"end_dataset_ids":[fx_end["id"]],
            "start_fx_date":fx_start["date"],"end_fx_date":fx_end["date"]}
        attributed=command("fx","--params",json.dumps(attribution_request))
        asset_pnl=cad_fx_end["state"]["equity"]-detail["state"]["equity"]
        result=attributed["result"]
        if (abs(result["asset_pnl"]-asset_pnl)>1e-8 or abs(result["fx_pnl"]+100)>1e-8
                or result["interaction_pnl"]!=0 or abs(result["total_pnl"]-(asset_pnl-100))>1e-8
                or not result["reconciliation"]["passed"] or not command("fx-replay",attributed["id"])["matches"]):
            raise RuntimeError("Extracted fixed-holdings source-bound FX attribution/replay failed")
        funded_usd=command("paper","--params",json.dumps({"action":"fund","account_id":usd_id,
            "expected_revision":usd_fx_end["revision"],"request_id":"extracted-fx-fund-rejection-proof","as_of":stamp(29),"amount":10}))
        invalid_interval={**attribution_request,"end_receipt_ids":[cad_fx_end["id"],funded_usd["id"]]}
        rejected=subprocess.run([sys.executable,"-m","quantlab","fx","--params",json.dumps(invalid_interval)],
            cwd=root,env=environment,capture_output=True,text=True,timeout=30)
        if rejected.returncode==0 or "only valuation marks" not in rejected.stderr:
            raise RuntimeError("Extracted FX attribution failed to reject an external-flow interval")
        # Old reports must still reproduce after newer marks and funding have
        # advanced both paper books; replay must use archived source identities.
        if (not command("fx-replay",consolidated["id"])["matches"]
                or not command("fx-replay",usd_consolidated["id"])["matches"]
                or not command("paper-replay",committed["id"],"--receipt")["matches"]
                or not command("paper-replay",usd_created["id"],"--receipt")["matches"]):
            raise RuntimeError("Extracted frozen FX source/paper receipt replay failed after account changes")
        fx_status=command("fx")
        if (len(fx_status["currencies"])!=8 or not any(item["id"]==consolidated["id"] for item in fx_status["recent_runs"])
                or not any(item["id"]==attributed["id"] for item in fx_status["recent_runs"])):
            raise RuntimeError("Extracted FX status did not retain reports across process restarts")
        # All retained transactions are attributed in a separate synthetic book.
        # The isolated subhome prevents account/request identities from sharing
        # state with the earlier CLI paper and planning scenarios.
        ledger_fx_fixture='''import os
from datetime import datetime,timezone
from pathlib import Path
from quantlab.service import Service
from tests.test_fx_ledger_clients import ledger_fixture
s=Service(Path(os.environ["QUANTLAB_HOME"])/"ledger-fx")
selection,start,end=ledger_fixture(s)
before=s.paper_account(start["account_id"])
assert before["revision"]==9
saved=s.fx({"action":"run","method":"fx_ledger_attribution",**selection})
r=saved["result"]
assert r["accepted"] and r["converged"] and r["reconciliation"]["passed"]
assert abs(r["net_external_flows"]-124)<1e-9
assert abs(r["gross_value_change"]-r["total_pnl"]-r["net_external_flows"])<1e-8
assert abs(r["total_pnl"]-r["local_pnl"]-r["fx_pnl"]-r["interaction_pnl"])<1e-8
assert len(r["stages"])==9 and r["stage_count"]==9
assert len(saved["data_binding"]["accounts"][0]["checkpoints"])==10
assert s.paper_account(start["account_id"])==before
assert s.fx({"action":"replay","id":saved["id"]})["matches"]
s.paper({"action":"fund","account_id":start["account_id"],"expected_revision":9,
    "request_id":"AFTER_ATTRIBUTION","as_of":datetime.now(timezone.utc).isoformat(),"amount":1})
assert s.paper_account(start["account_id"])["revision"]==10
assert Service(s.store.home).fx({"action":"replay","id":saved["id"]})["matches"]
'''
        prepared_ledger_fx=subprocess.run([sys.executable,"-c",ledger_fx_fixture],cwd=root,env=environment,capture_output=True,text=True,timeout=30)
        if prepared_ledger_fx.returncode:raise RuntimeError("Extracted ledger FX cashflow/checkpoint/replay failed: "+prepared_ledger_fx.stderr)
        # A separate convex-compatible book exercises source-bound planning.
        # The saved user_records snapshot is explicitly synthetic; source
        # identities and first-step fills are nevertheless real archived inputs.
        planner_opened=command("paper","--params",json.dumps({"action":"create","name":"Synthetic extracted-release planner",
            "base_currency":"CAD","initial_cash":10000,"as_of":(datetime.now(timezone.utc)-timedelta(hours=1)).isoformat(),
            "request_id":"extracted-planner-open","policy":{"fixed_fee":0,"allow_fractional":True,"commission_bps":1,"slippage_bps":2}}))
        planner_account=planner_opened["account_id"]
        planning_source_fixture='''import json,sys
from quantlab.service import Service
s=Service()
terms=json.loads(sys.argv[1])
row={"symbol":"SYNTH_PLAN","currency":"CAD","close":terms["price"],"event_time":terms["event_time"],"available_at":None,"price_basis":"raw"}
saved=s.store.save_dataset({"source_id":"user_records","fetched_at":terms["fetched_at"],"records":[row],
    "raw":{"explicit_synthetic_release_fixture":row},"request":{"symbol":"SYNTH_PLAN"},
    "provenance":{"explicit_synthetic_test_fixture":True}},"Explicit synthetic extracted-release planner source")
print(json.dumps({"id":saved["id"]}))
'''
        def save_planning_fixture(price,observed,received):
            prepared=subprocess.run([sys.executable,"-c",planning_source_fixture,json.dumps({"price":price,"event_time":observed,"fetched_at":received})],
                cwd=root,env=environment,capture_output=True,text=True,timeout=30)
            if prepared.returncode:raise RuntimeError("Extracted synthetic planner source failed: "+prepared.stderr)
            return json.loads(prepared.stdout)
        fixture_time=datetime.now(timezone.utc)
        planner_source=save_planning_fixture(100,(fixture_time-timedelta(minutes=10)).isoformat(),(fixture_time-timedelta(minutes=5)).isoformat())
        planning_time=datetime.now(timezone.utc)
        forecast_periods=[{"date":(planning_time.date()+timedelta(days=7*i)).isoformat(),"expected_returns":[.03],
            "covariance":[[.04]],"cash_return":0,"cash_flow":0 if i==0 else 1000,"cash_floor":100,
            "lower_bounds":[0],"upper_bounds":[.75],"turnover_limit":1.5} for i in range(2)]
        planning_spec={"action":"run","account_id":planner_account,"expected_revision":0,
            "as_of":planning_time.isoformat(),"forecast_as_of":planning_time.isoformat(),"asset_ids":["SYNTH_PLAN"],
            "periods":forecast_periods,"terminal_date":(planning_time.date()+timedelta(days=14)).isoformat(),
            "risk_aversion":5,"commission_bps":1,"slippage_bps":2,"fixed_fee":0,"allow_fractional":True,
            "dataset_ids":[planner_source["id"]],"instruments":[{"instrument_id":"SYNTH_PLAN","symbol":"SYNTH_PLAN",
                "currency":"CAD","source_id":"user_records","source_symbol":"SYNTH_PLAN","price_basis":"raw"}]}
        planning_file=root/"synthetic-multi-period-plan.json"
        def planning_command(body):
            planning_file.write_text(json.dumps(body),encoding="utf-8")
            return command("planning","--file",str(planning_file))
        planned=planning_command(planning_spec)
        untouched=command("paper-account",planner_account)
        if (not planned["result"]["accepted"] or not planned["result"]["converged"]
                or planned["data_binding"]["kind"]!="multi_period_portfolio_plan"
                or len(planned["result"]["periods"])!=2 or planned["result"]["forecast_total_cash_flows"]!=1000
                or untouched["revision"]!=0 or untouched["state"]["cash"]!=10000 or untouched["events"]):
            raise RuntimeError("Extracted source-bound multi-period planning mutated the book or failed native acceptance")
        # A later saved observation cannot reprice the reviewed first step.
        later_source_time=datetime.now(timezone.utc)
        save_planning_fixture(150,later_source_time.isoformat(),later_source_time.isoformat())
        planner_preview_body={"action":"preview","plan_id":planned["id"],"account_id":planner_account,"expected_revision":0,
            "request_id":"extracted-planner-preview","as_of":datetime.now(timezone.utc).isoformat()}
        planner_preview=planning_command(planner_preview_body)
        planner_preview_duplicate=planning_command(planner_preview_body)
        first=planned["result"]["first_step"]
        if (planner_preview_duplicate["id"]!=planner_preview["id"] or planner_preview["params"]!=first["rebalance_params"]
                or planner_preview["result"]!=first["rebalance_result"] or planner_preview["quotes"]["SYNTH_PLAN"]["price"]!=100
                or planner_preview["quotes"]["SYNTH_PLAN"]["dataset_id"]!=planner_source["id"]):
            raise RuntimeError("Extracted planner frozen source, preview or duplicate request failed")
        planner_commit_body={"action":"commit","preview_id":planner_preview["id"],"account_id":planner_account,"expected_revision":0,
            "request_id":"extracted-planner-commit","as_of":datetime.now(timezone.utc).isoformat()}
        planner_committed=planning_command(planner_commit_body)
        if (planning_command(planner_commit_body)["id"]!=planner_committed["id"]
                or planning_command(planner_preview_body)["id"]!=planner_preview["id"]):
            raise RuntimeError("Extracted planner committed request retry was not idempotent")
        planned_book=command("paper-account",planner_account)
        actual_fills=[event["native"] for event in planned_book["events"] if event["native"]["type"]=="fill"]
        if (planned_book["revision"]!=1 or planned_book["state"]["external_flows"]!=0
                or any(event["native"]["type"]=="external_flow" for event in planned_book["events"])
                or actual_fills!=first["rebalance_result"]["events"]
                or planned_book["event_count"]!=1+len(actual_fills)
                or planned_book["state"]["cash"]<0 or planned_book["state"]["equity"]>10000
                or abs(planned_book["state"]["cash"]-first["rebalance_result"]["cash_after"])>1e-8):
            raise RuntimeError("Extracted planner posted a future event or changed its frozen first fills")
        planner_later=command("paper","--params",json.dumps({"action":"fund","account_id":planner_account,
            "expected_revision":1,"request_id":"extracted-planner-later-explicit-fund","as_of":datetime.now(timezone.utc).isoformat(),"amount":50}))
        stale_preview={**planner_preview_body,"request_id":"extracted-planner-changed-book-rejection","as_of":datetime.now(timezone.utc).isoformat()}
        planning_file.write_text(json.dumps(stale_preview),encoding="utf-8")
        stale=subprocess.run([sys.executable,"-m","quantlab","planning","--file",str(planning_file)],
            cwd=root,env=environment,capture_output=True,text=True,timeout=30)
        if stale.returncode==0 or not any(text in stale.stderr for text in ("revision","changed after planning")):
            raise RuntimeError("Extracted planner accepted a changed account against the old forecast baseline")
        if (not command("planning-replay",planned["id"])["matches"]
                or not command("paper-replay",planner_preview["id"],"--receipt")["matches"]
                or not command("paper-replay",planner_committed["id"],"--receipt")["matches"]
                or not command("paper-replay",planner_account)["matches"]):
            raise RuntimeError("Extracted archived planner/preview/ledger replay failed after account changes")
        planner_status=command("planning")
        if (not any(item["id"]==planned["id"] for item in planner_status["recent_runs"])
                or command("paper-account",planner_account)["revision"]!=planner_later["revision"]):
            raise RuntimeError("Extracted planner receipts or changed ledger did not survive CLI restart")
        # Exercise the new historical workflow in the extracted code without
        # credentials or network. Synthetic listing fixtures stay isolated.
        fixture_code='''from quantlab.service import Service
from quantlab.listings import HEADERS,normalize_listing_csv
s=Service()
for state,symbol,end in (("active","FIXTURE","null"),("delisted","OLD","2018-01-01")):
    raw=",".join(HEADERS)+"\\n"+f"{symbol},Synthetic release fixture,NYSE,Stock,2011-01-01,{end},{state.title()}\\n"
    s.store.save_dataset(normalize_listing_csv(raw,{"date":"2019-12-31","state":state},fetched_at="2026-12-05T12:00:00Z"),allow_empty=True)
'''
        prepared=subprocess.run([sys.executable,"-c",fixture_code],cwd=root,env=environment,capture_output=True,text=True,timeout=30)
        if prepared.returncode:raise RuntimeError("Extracted listing fixtures failed: "+prepared.stderr)
        historical=command("universe","2019-12-31")
        historical_page=command("universe-view",historical["id"],"--limit","1")
        historical_replay=command("reproduce-universe",historical["id"])
        cutoff=command("universe","2019-12-31","--policy","observed","--knowledge-as-of","2019-12-31T23:59:59Z")
        if historical["status"]!="ready" or historical_page["total"]!=1 or not historical_replay["matches"] or cutoff["status"]!="blocked":
            raise RuntimeError("Extracted historical listing/view/replay checks failed")
        evidence_code='''import json
from pathlib import Path
from quantlab.service import Service
from tests.test_security_events import fixture,interval,review_all
from tests.test_coverage import fixture as coverage_fixture,SCOPE
s=Service()
manifest,raw=fixture([interval()])
manifest["documents"][0].update(authority_id="sec",source_url="https://www.sec.gov/synthetic-release-fixture")
s.store.set_setting("security_event_reviews",review_all(manifest))
Path("synthetic-events.json").write_text(json.dumps({"manifest":manifest,"artifacts":raw}),encoding="utf-8")
master=coverage_fixture()
artifacts={master["source"]["artifact_hashes"][0]:"Synthetic historical instrument master fixture; not market data"}
Path("synthetic-coverage.json").write_text(json.dumps({"scope":SCOPE,"bundle":master,"artifacts":artifacts}),encoding="utf-8")
'''
        prepared=subprocess.run([sys.executable,"-c",evidence_code],cwd=root,env=environment,capture_output=True,text=True,timeout=30)
        if prepared.returncode:raise RuntimeError("Extracted evidence fixtures failed: "+prepared.stderr)
        events=command("reconcile-events","synthetic-events.json")
        event_replay=command("reproduce-history",events["id"])
        coverage=command("certify-coverage","synthetic-coverage.json")
        coverage_replay=command("reproduce-history",coverage["id"])
        if events["status"]!="reconciled" or not event_replay["matches"] or coverage["status"]!="blocked" or not coverage_replay["matches"]:
            raise RuntimeError("Extracted event/coverage evidence checks failed")
        if not all(any(source["id"]==identifier for source in sources) for identifier in ("sharadar_tickers","sharadar_actions","sharadar_stocks","sharadar_funds")):
            raise RuntimeError("Extracted optional-source setup definitions are missing")
        if not health["native_available"] or abs(receipt["result"]["price"] - 10.450583572185565) > 1e-10 or not reproduced["matches"] or len(sources) != learning_exports["learning_coverage"]["sources"] or len(methods) != learning_exports["learning_coverage"]["methods"] or not valuation["result"]["converged"] or pipeline["status"] != "completed":
            raise RuntimeError("Extracted release did not satisfy smoke checks")
        if not allocation["result"]["converged"] or dated["result"]!=1 or worked["id"]!=queued["id"] or worked["state"]!="succeeded":
            raise RuntimeError("Extracted allocation/date/job checks failed: "+json.dumps({"allocation":allocation["result"].get("converged"),"dated":dated["result"],"job_state":worked["state"],"error":worked.get("error"),"result":worked.get("result")}))
        solver_status="not_installed"
        if health["solver"]["available"]:
            cvar=next(item for item in methods if item["id"]=="cvar_optimize")
            optimized=command("run","cvar_optimize","--params",json.dumps(cvar["sample_params"]))
            if not optimized["result"]["converged"] or not command("reproduce",optimized["id"])["matches"]:
                raise RuntimeError("Extracted native HiGHS allocation/replay failed")
            convex=command("pipeline","--file","examples/surface_pipeline.json")
            if convex["status"]!="completed" or len(convex["steps"])!=2:
                raise RuntimeError("Extracted convex surface calibration/pricing pipeline failed")
            if not all(command("reproduce",step["experiment_id"])["matches"] for step in convex["steps"]):
                raise RuntimeError("Extracted convex surface archived solver/C++ replay failed")
            solver_status="passed"
        print(json.dumps({**learning_exports,"portable_launch": "passed", "native_desktop_self_test":"passed", "setup_config_import":"passed", "setup_wizard_inventory":"passed", "receipt_reproduction": "passed", "surface_calibration_replay":"passed", "multicurve_pipeline":"passed", "currency_profiles":8,"cad_parent_quote_refit_pipeline":"passed", "dated_rate_source_binding_replay":"passed", "saron_correction_source_bound_replay":"passed", "cad_published_curve_source_bound_replay":"passed", "session_startup_custom_feed":"passed", "session_credentials_preserved":"passed", "manual_signin_session_scope":"passed", "accepted_surface_binding_replay":"passed", "heston_numerical_acceptance": "passed", "institutional_pipeline": "passed", "constrained_allocation":"passed","dated_instruments":"passed","durable_job":"passed","historical_listing_replay":"passed","historical_knowledge_cutoff":"passed","official_event_replay":"passed","incomplete_coverage_blocks":"passed","coverage_replay":"passed","paper_ledger_trade_attribution":"passed","paper_idempotency":"passed","paper_frozen_rebalance_commit":"passed","paper_restart_persistence":"passed","paper_current_historical_replay":"passed","paper_history_frozen_pages":"passed","paper_monitor_evaluate_replay":"passed","paper_alert_acknowledgment":"passed","currency_consolidation":"passed","fx_stress":"passed","fx_source_paper_replay":"passed","fx_attribution":"passed","fx_cashflow_interval_rejected":"passed","fx_ledger_attribution":"passed","fx_ledger_cashflow_exclusion":"passed","fx_ledger_checkpoint_replay":"passed","multi_period_planning":"passed","planning_first_step_preview_commit":"passed","planning_idempotency":"passed","planning_future_events_not_posted":"passed","planning_changed_account_rejected":"passed","planning_archived_replay":"passed","native_highs_replay":solver_status,"models": len(methods), "catalog_entries": len(sources), "manifest_files_verified": len(manifest)}, indent=2))


if __name__ == "__main__":
    main()
