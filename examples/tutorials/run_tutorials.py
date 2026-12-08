"""Runnable synthetic research exercises; no provider calls or broker orders.

Uses LocalClient so calculations, frozen receipts and replay follow the same
application paths as the desktop. Python builds examples; registered models run
in the native C++ engine (or the two declared native HiGHS solver contracts).
"""
from __future__ import annotations
import argparse
from copy import deepcopy
import json
import math
from pathlib import Path
import random
import sys

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))
from quantlab.native import definitions
from quantlab.sdk import LocalClient

PRODUCTS=("stocks","options","forex","futures","bonds","etfs")


def synthetic_fx_series():
    """CAD per USD around an arbitrary fixed anchor; no observed FX data."""
    generator=random.Random(20261207);deviation=.02;values=[]
    for _ in range(240):
        deviation=.85*deviation+generator.gauss(0,.004)
        values.append(deviation)
    return values


def product_cases():
    prices=[100*math.exp(.0003*i+.025*math.sin(i/9)+.008*math.sin(i/2.3)) for i in range(180)]
    returns=[prices[i]/prices[i-1]-1 for i in range(1,len(prices))]
    assets=[[100*math.exp(.0002*i+.02*math.sin(i/8)),80*math.exp(.0001*i+.018*math.cos(i/11)),
             50*math.exp(.00015*i+.012*math.sin(i/15))] for i in range(90)]
    matrix=[[assets[i][j]/assets[i-1][j]-1 for j in range(3)] for i in range(1,len(assets))]
    samples={item["id"]:deepcopy(item["sample_params"]) for item in definitions()}
    option={"spot":100,"strike":100,"rate":.03,"dividend":.01,"volatility":.2,"maturity":.5,"option":"put"}
    bond=deepcopy(samples["bond"])
    fx_training=synthetic_fx_series()[:160]
    cases={
        "stocks":[("walk_forward",{"prices":prices,"train_size":90,"test_size":30,"fast_windows":[5,10],
            "slow_windows":[20,30],"commission_bps":5,"slippage_bps":5,"initial_cash":10000,"periods_per_year":252},
            "Does this prespecified SMA family improve held-out net performance over the declared benchmark? Synthetic software exercise only; economic null remains untested."),
            ("risk",{"returns":returns[-60:],"confidence":.95,"periods_per_year":252},
            "Describe the synthetic held-out return tail; do not interpret 60 observations as validated 95% tail coverage.")],
        "options":[("pricing",option,"European synthetic put baseline under flat GBM; compare model prices rather than claim an observed mispricing."),
            ("binomial",{**option,"american":True,"steps":1000},"Quantify synthetic early-exercise optionality. Confirm lattice refinement separately before comparing an observed American quote."),
            ("portfolio_revalue",samples["portfolio_revalue"],"Stress supplied option/credit parameters; scenarios carry no forecast probability and are not a tradable portfolio margin book.")],
        "forex":[("currency_consolidation",samples["currency_consolidation"],"Measure CAD reporting exposure to a hypothetical USD decline; indicative conversion is not an executable FX trade."),
            ("fx_attribution",samples["fx_attribution"],"Reconcile unchanged holdings into local, FX and interaction P&L under explicitly synthetic endpoint rates."),
            ("stationarity",{"series":fx_training,"regression":"constant","lags":"aic","max_lags":6},
             "Synthetic CAD-per-USD deviations: ADF null is a unit root, alternative stationary around a constant. Test training rows only; rejection is not a profitable FX signal."),
            ("ou_model",{"series":fx_training,"dt":1,"forecast_steps":80},
             "Fit synthetic FX-deviation OU parameters using only 160 training rows; freeze the 80-horizon conditional means before scoring untouched rows. Compare MSE to fixed-origin random-walk means, not a currency-trading backtest.")],
        "futures":[("option_models",{"model":"black76","forward":100,"strike":100,"volatility":.2,
            "maturity":.5,"discount_factor":math.exp(-.03*.5),"option":"call"},
            "Price a hypothetical European option on a futures-style forward under Black76. This does not model daily futures variation margin."),
            ("factor",{"x":[.2,-.4,.3,.6,-.2,.1,.5,-.3,.4,-.1,.7,-.5],
             "y":[.22,-.38,.35,.58,-.23,.09,.54,-.28,.39,-.12,.73,-.47]},
             "Estimate a synthetic spot/futures price-change hedge relation. The coefficient is not a validated hedge ratio, and contract multipliers must be aligned."),
            ("execution_model",samples["execution_model"],"Compare a hypothetical liquidation schedule under supplied temporary impact; no futures contract, expiry, roll or broker order is inferred.")],
        "bonds":[("bond",bond,"Value explicit synthetic settlement-relative cashflows; accrued interest is supplied, not inferred from a real bond convention."),
            ("bond",{**bond,"discount_factors":[math.exp(-.05*t) for t in bond["curve_times"]]},
             "Reprice the identical synthetic cashflows after a +100bp continuous-zero shift. Compare the actual price change to the baseline DV01 approximation.")],
        "etfs":[("multi_asset_backtest",{"prices":assets,
            "target_weights":[[.4,.4,.1] if i%15==0 else None for i in range(len(assets))],
            "availability_indices":list(range(len(assets))),"execution_lag":1,"commission_bps":2,"slippage_bps":3,
            "initial_cash":10000,"periods_per_year":252,"liquidate_final":False},
            "Research a prespecified synthetic three-ETF rebalance rule with one-close lag and costs. Real distributions, splits and fund histories must be supplied separately."),
            ("covariance_model",{"returns":matrix[:60],"method":"oas"},
             "Estimate training-window synthetic ETF covariance without consuming the final holdout. Shrinkage does not validate forecast covariance.")],
    }
    return cases


def diagnostics(value,path="result"):
    output={}
    if isinstance(value,dict):
        for key,item in value.items():
            current=path+"."+key
            if key in {"accepted","converged","optimizer_converged","pricing_converged","reconciled","matches"}:
                output[current]=item
            elif isinstance(item,dict):output.update(diagnostics(item,current))
    return output


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    selection=parser.add_mutually_exclusive_group(required=True)
    selection.add_argument("--product",choices=PRODUCTS)
    selection.add_argument("--all",action="store_true",help="Run all six product exercises")
    selection.add_argument("--method",help="Run one exact synthetic sample from the current method registry")
    selection.add_argument("--all-methods",action="store_true",help="Run all registered samples; some acceptance flags may reject")
    parser.add_argument("--home",type=Path,required=True,help="Explicit isolated tutorial state directory")
    parser.add_argument("--output",type=Path,required=True,help="New report file; existing reports are preserved")
    args=parser.parse_args(argv)
    if args.output.exists():parser.error("Report already exists; choose a new output filename")
    client=LocalClient(args.home)
    contracts=definitions();by_id={item["id"]:item for item in contracts}
    if args.method and args.method not in by_id:parser.error("Unknown method; inspect quantlab methods")
    jobs=[]
    if args.method or args.all_methods:
        for item in contracts:
            if args.method and item["id"]!=args.method:continue
            jobs.append(("method-catalog",item["id"],deepcopy(item["sample_params"]),
                "SYNTHETIC CONTRACT EXERCISE: "+item["name"]+". Numerical/template demonstration only; no market observation or investment conclusion."))
    else:
        for product,cases in product_cases().items():
            if args.product and product!=args.product:continue
            jobs.extend((product,method,params,hypothesis) for method,params,hypothesis in cases)
    result={"synthetic":True,"economic_null_rejected":False,"market_data_requested":False,"broker_orders_sent":False,
            "scope":"Synthetic workflow and numerical exercises only. Replay verifies retained computation, not an economic hypothesis.",
            "state_directory":str(args.home.resolve()),"runs":[],"errors":[]}
    fx_results={}
    for product,method,params,hypothesis in jobs:
        print("Running synthetic "+product+" / "+method,file=sys.stderr,flush=True)
        try:
            receipt=client.run(method,params,hypothesis="SYNTHETIC TUTORIAL — "+hypothesis)
            replay=client.reproduce(receipt["id"])
            if replay.get("matches") is not True:raise RuntimeError("Archived replay mismatch")
            result["runs"].append({"product":product,"method":method,"id":receipt["id"],"receipt_hash":receipt["receipt_hash"],
                "hypothesis":receipt["hypothesis"],"diagnostics":diagnostics(receipt["result"]),"replay_matches":True})
            if product=="forex" and method in {"stationarity","ou_model"}:fx_results[method]=receipt["result"]
        except (ValueError,RuntimeError,OSError) as error:
            result["errors"].append({"product":product,"method":method,"error":str(error)})
    if set(fx_results)=={"stationarity","ou_model"}:
        values=synthetic_fx_series();training=values[:160];holdout=values[160:]
        fitted=fx_results["ou_model"];forecasts=fitted["forecast_means"]
        mse=sum((actual-prediction)**2 for actual,prediction in zip(holdout,forecasts))/len(holdout)
        baseline=sum((actual-training[-1])**2 for actual in holdout)/len(holdout)
        ratio=mse/baseline if baseline>0 else None
        result["synthetic_fx_holdout"]={"quote_direction":"CAD per USD","arbitrary_level_anchor":1.35,
            "sample_count":240,"train_count":160,"holdout_count":80,"dt_units":"one equally spaced observation",
            "protocol":"One frozen fit; score native fixed-origin conditional means across 80 dependent forecast horizons. Random-walk baseline repeats final training value. No refit or threshold selection on holdout.",
            "adf_null":"unit root","adf_alternative":"stationary around constant","training_adf_p_value":fx_results["stationarity"]["p_value_approximate"],
            "training_adf_reject_5pct":fx_results["stationarity"]["reject_unit_root_5pct"],"valid_ou":fitted["valid_ou"],"training_phi":fitted["ar1_phi"],
            "ou_holdout_mse":mse,"random_walk_holdout_mse":baseline,"mse_ratio":ratio,"illustrative_max_mse_ratio":.90,
            "illustrative_forecast_gate_passed":bool(fitted["valid_ou"] and ratio is not None and ratio<=.90),
            "scope":"Synthetic statistical/forecast exercise only; correlated horizons are not 80 independent tests. No market economic null, executable FX strategy, roll/carry or transaction-cost profitability is established."}
    result["computational_replay_passed"]=bool(result["runs"]) and not result["errors"]
    args.output.parent.mkdir(parents=True,exist_ok=True)
    with args.output.open("x",encoding="utf-8") as stream:json.dump(result,stream,indent=2,ensure_ascii=False,allow_nan=False);stream.write("\n")
    print(json.dumps({"report":str(args.output.resolve()),"runs":len(result["runs"]),"errors":result["errors"],
                      "computational_replay_passed":result["computational_replay_passed"],"economic_null_rejected":False},ensure_ascii=False))
    return 0 if result["computational_replay_passed"] else 1


if __name__=="__main__":raise SystemExit(main())
