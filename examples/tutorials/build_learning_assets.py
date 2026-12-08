"""Refresh curated tour/model samples from the shipped public method registry."""
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))
from quantlab.native import definitions


# No provider catalog steps here: the application adds every current source
# from its live catalog, with current key requirements and adapter status.
WORKFLOWS=[
 ("start","Install and set up",[
  ("welcome","Workspace and learning route","overview",1,"Inspect the native-engine state, saved datasets and recent runs. This tour is guided inspection; it does not fetch data or execute models automatically. Open the User manual for the complete operating sequence."),
  ("state","Choose and protect state","settings",2,"Confirm which local state directory this session uses. Desktop, browser and terminal can share it. Application files, private model state and WebView2 profiles are distinct; updates should retain state, and backups contain private information."),
  ("wizard","Select sources and supply every key","settings",2,"Open the setup wizard and inspect source selection, required/free API keys, optional fields and the review step. Use provider registration links for your own keys. Saved secrets stay masked; do not put credentials into research examples."),
  ("local-only","Local-only and configuration setup","settings",1,"Inspect local-only setup and reopening the wizard. Prepared installations can dry-run a setup configuration before applying it, with external environment references. Unselected providers remain unconfigured rather than failing connectivity checks."),
  ("signins","Session-start sign-ins","settings",1,"Review the checklist for every configured provider and custom browser feed. Complete login/MFA in the normal browser, then recheck supported status or record a session-scoped manual confirmation. A login confirmation does not prove market-data entitlement."),
  ("ibkr","IBKR session and exact listing","catalog",1,"Inspect ibkr_gateway's local port, TLS identity and read-only modes. Use exact listing/conid selection. IBM delayed quote/history was the verified workflow; this does not establish universal product coverage or an order route. Read the Canadian API boundary in Limitations.")]),
 ("data","Sources, data and securities",[
  ("catalog-states","Read source states","catalog",1,"Compare implemented, configurable, manual and candidate entries. Free access can still require a key and does not imply complete historical coverage. The complete provider chapter visits each current entry separately."),
  ("fetch","Fetch a bounded request","catalog",1,"Inspect the selected source's allowed/sample parameters, then review a saved response's count, request identity, source date and warnings. Fetching is explicit; the tour does not spend quotas or contact providers."),
  ("imports","Import reviewed CSV or JSON","catalog",1,"Inspect import controls and required event_time/close fields. Preserve symbol, raw/adjusted basis and evidenced availability. An imported publication assertion is not independent provider transport verification; never invent a timestamp to make as-of selection pass."),
  ("quality","Inspect clocks and quality","catalog",1,"Distinguish observation, publication and local receipt clocks. Inspect missing/duplicate values and dataset hashes. Historical as-of selection excludes unavailable rows; missing historical fixings are not forecast or silently forward-filled."),
  ("universe","Historical listing universes","security",1,"Choose exact-date retrospective versus observed universe scope. Inspect unresolved aliases, active/delisted episode coverage and retained raw evidence. Current symbol coverage does not supply permanent historical IDs or delisting outcomes."),
  ("events-coverage","Events, reviewed IDs and coverage","security",1,"Inspect event reconciliation, coverage certification and reviewed identity resolution. Read rejected/unresolved rows and reproduce the retained report. An incomplete free security master is an accepted scope limit, not permission to fabricate issue identity.")]),
 ("numerical","Run and retain research",[
  ("contract","Choose a model contract","models",1,"Select a model and load its complete hypothetical sample. Read allowed parameters and assumptions. All 58 current methods receive individual steps later; selecting a step loads a sample but does not run it."),
  ("units","Check units before execution","models",1,"Check decimal rates, year fractions, per-period returns and matching covariance horizon. Bachelier volatility is absolute forward units; Heston variance is squared volatility. Native FX maps use pivot units per foreign unit. Unknown parameters reject."),
  ("diagnostics","Interpret numerical diagnostics","models",1,"Inspect convergence, acceptance, fit error, holdout error, constraints and reconciliation separately. A result can be computed and replayable while rejected for downstream use. Do not relax a threshold just to obtain an accepted result."),
  ("runs-replay","Runs, hypotheses and archived replay","experiments",1,"Inspect a run's hypothesis, resolved parameters, source binding, warnings, contract and executable hash. Reproduce the archived run. Matching computation does not verify data truth, an economic hypothesis or future returns.")]),
 ("specialized","Options, surfaces, rates and simulation",[
  ("option-pricing","Option conventions and error","pricing",1,"Compare European pricing, American CRR, Monte Carlo uncertainty and implied-volatility bounds using compatible exercise/carry conventions. A model disagreement does not establish an actionable mispricing."),
  ("surfaces","Calibration and approved surfaces","surface",1,"Inspect bid/ask normalization, strike/expiry holdouts, independent optimizer/pricing/arbitrage/fit gates and accepted parent binding. Some quote sets reject; accepted convex use can be restricted to calibrated maturities."),
  ("rates","Dated currencies, curves and fixings","rates",1,"Select currency, index, calendars, dated trade and explicit fixing datasets. Distinguish published discount loading from par-quote calibration and full-refit quote PV01. CAD has a public model curve; current SARON and full free AUD/NZD OIS remain bounded."),
  ("portfolio-risk","Risk, estimation and allocation","risk",1,"Inspect aligned returns, tail confidence, covariance horizon and exposure units. Numerical optimization does not validate forecasts. Distinguish soft L2 regularization from hard L1 turnover/cost constraints and inspect residuals."),
  ("backtest","Backtests and causal holdouts","backtest",1,"Review signal availability, positive execution lag, costs, benchmark and held-out periods. Split generation alone does not make a feature causal. Daily participation assumptions do not establish live queue fills or borrow availability.")]),
 ("paper","Cash/share paper portfolios",[
  ("paper-create","Create an explicit research account","paper",1,"Inspect account name, base currency, initial cash and cost policy. These are long-only single-currency cash/share accounts, not derivative margin books. Name synthetic books clearly."),
  ("paper-trade","Quotes, buys and sells","paper",1,"Review instrument/source identity, raw price basis, quote freshness and expected revision. Manual quotes remain labeled manual scenarios. Post-cost cash and average-cost realized/unrealized P&L are reconciled; no broker orders are sent."),
  ("paper-actions","Funding and corporate actions","paper",1,"Inspect deposits/withdrawals versus income, explicit split ratio, total-cash dividend, fee and interest controls. Unitized returns remove external funding effects. Do not combine adjusted prices with duplicate raw-price action events."),
  ("paper-preview","Frozen rebalance preview and commit","paper",1,"Review target weights, quantities, reference prices, costs, lot deviations and residual cash in the preview. Commit that exact preview only if the account revision and source assertions remain valid. Reuse an unchanged logical request ID for retries."),
  ("paper-history","All retained history pages","paper",1,"Switch valuations, events and receipts. Older/previous pages retain a frozen snapshot and later commits do not move them. Latest starts a new snapshot. Current and older page cursors are bound to account, section and page size."),
  ("paper-replay","Paper receipt and ledger replay","paper",1,"Inspect current state, attribution and retained receipt identity. Replay one historical receipt or the account ledger. Exact arithmetic replay is separate from whether the synthetic or market marks were economically appropriate.")]),
 ("planning-fx","Planning and currency reporting",[
  ("plan-forecasts","Declare a multi-period plan","planning",1,"Inspect interval expected returns/covariance, decision dates, funding/withdrawals, cash reserves and holding/turnover constraints. These are declared forecasts with one horizon; planned future decisions are not actual orders."),
  ("plan-first","Review only the first executable paper step","planning",1,"Inspect native feasibility/KKT and conservation checks, then separately preview and commit the frozen first step if desired. New observations or a changed book require a new plan; later projected flows and trades are not posted."),
  ("fx-report","CAD-pivot reporting and stress","fx",1,"Choose frozen accounts, reporting currency, common observed FX date and permitted lag. Inspect converted equity/exposure and explicit hypothetical shocks. Indicative daily rates are not executable conversions or original historical publication vintages."),
  ("fx-bridge","Fixed-holding and ledger P&L bridges","fx",1,"Use fixed-holding attribution only for unchanged quantities/cash. Use the ledger bridge when funding, trades, income or actions occurred. Local, FX, interaction and converted external flows must reconcile; reporting-currency money attribution is not a linked percentage return.")]),
 ("operations","Monitor, automate, export and recover",[
  ("monitor-rules","Monitoring rules and saved inputs","monitoring",1,"Review account and input-distribution thresholds, eligible saved observations and drift baselines. Automatic marks consume retained snapshots; provider fetching remains separate. PSI/KS diagnostics do not prove forecast deterioration."),
  ("monitor-alerts","Evaluations and alert review","monitoring",1,"Inspect frozen evaluation details and replay, then acknowledge or resolve an alert with its review state. Acknowledgment is not remediation. Verify the local worker remains running for schedules."),
  ("source-evidence","Dated source observations","operations",1,"Compare latest observation, last explicit check and latest successful ingestion. data_ingested is a dated stored download, not a fresh passing validation. A later failed attempt stays visible; a local/request error is not automatically a provider outage."),
  ("jobs","Durable jobs and cancellation","operations",1,"Inspect queued, running, succeeded and failed jobs, payload/receipt identity and safe errors. Cancel queued work or investigate a failure before retrying. Repeated logical paper requests retain idempotent identity."),
  ("pipelines-scripts","Pipelines and script boundaries","experiments",1,"Inspect retained workflow steps and failed convergence gates. Trusted local SDK scripts have your user privileges; bounded Docker scripts require their separate runtime. Exact source/engine identities remain part of replay."),
  ("portable-export","Export the supported strategy subset","backtest",1,"Inspect the portable strategy specification and target manifest. Only supported retained backtests/specifications translate; arbitrary notes or every native model do not. Pine uses TradingView's simulator; broker-oriented exports remain GET-only signal/data examples."),
  ("backup","Backup, restore and readiness review","operations",1,"Create a new verified backup and test it in separate state. Credentials are bound to Windows identity/machine protection. Review Limitations before external use; iOS, order routing and unsupported derivative ledgers are not delivered capabilities.")]),
 ("product-exercises","Six synthetic product studies",[
  ("study-stocks","Stocks: momentum null and costs","backtest",1.5,"Read the stock study in the Research manual. The runnable exercise uses 180 synthetic prices, rolling train/test windows and explicit 5bp commission plus 5bp slippage. Define the net benchmark, untouched holdout and falsification rule before replacing inputs."),
  ("study-options","Options: exercise and uncertainty","pricing",1.5,"Run the optional synthetic options exercise yourself to compare European/American values and supplied shocks. For a real study retain bid/ask, exercise, multiplier, carry and timestamps. Model differences inside spread/parameter uncertainty do not establish profit."),
  ("study-forex","Forex: mean reversion and CAD exposure","fx",1.5,"Read the synthetic FX study: training-only ADF unit-root testing and OU persistence estimation, frozen forecasts scored on untouched observations, plus CAD-pivot exposure/reconciliation. ADF rejection is not profit evidence; executable costs, carry and real held-out data remain separate."),
  ("study-futures","Futures: forward option and hedge research","models",1.5,"The futures exercise demonstrates Black76 pricing, a price-change regression and assumed-impact schedule. It does not provide futures margin, contract rolls or delivery. Obtain contract-specific data and multipliers before testing any real hedge hypothesis."),
  ("study-bonds","Bonds: cashflows and rate scenarios","rates",1.5,"The bond exercise compares explicit cashflow PV with an exact +100bp continuous-zero scenario. Check accrued, settlement times and DV01 units; a local linear approximation need not match a large shock. No custody/settlement book is inferred."),
  ("study-etfs","ETFs: delayed multi-asset rebalancing","backtest",1.5,"The ETF exercise uses three synthetic paths, delayed periodic targets, costs and training-only covariance. Real fund data requires distributions/splits, inception and currency conventions. Compare an aligned net benchmark and try to falsify the untouched holdout effect.")]),
]

BASE_DESCRIPTIONS={
 "pricing":"Price a European vanilla option under flat GBM and inspect analytical sensitivities. Match dividend, rate, maturity and currency units; no discrete dividends or observed mispricing is inferred.",
 "binomial":"Compare European versus American CRR exercise. Refine the step count and inspect numerical behavior before interpreting early-exercise value; flat carry assumptions remain explicit.",
 "monte_carlo":"Simulate a European terminal GBM payoff with antithetic sampling, a retained seed and reported uncertainty. More paths reduce sampling error but do not validate the process assumption.",
 "implied_vol":"Invert a compatible European price under the declared bounds and root tolerance. Implied volatility is model-dependent and is not a realized-volatility forecast.",
 "risk":"Describe historical return tails, moments and drawdown using the declared confidence and sampling frequency. Small or dependent samples limit tail inference.",
 "portfolio":"Compare baseline long-only allocations from the supplied aligned return matrix. Covariance/shrinkage and annualization assumptions do not validate future expected returns.",
 "backtest":"Replay a lagged single-asset SMA rule with explicit proportional fees and slippage. Treat results as retrospective unless source identity and information availability are independently supported.",
 "factor":"Fit a supplied single-factor relationship and inspect coefficients and residuals. Correlation/regression does not establish causality, economic identity or a stable hedge.",
 "event_study":"Aggregate supplied abnormal returns around an explicit event offset. The caller must construct a valid benchmark, event sample and information clock before economic inference.",
 "walk_forward":"Select only within each training window and evaluate the subsequent held-out window. Log the complete candidate family and compare net outcomes to a predeclared benchmark.",
}


def main():
    methods=definitions()
    chapters=[]
    for chapter_id,title,steps in WORKFLOWS:
        chapters.append({"id":chapter_id,"title":title,"steps":[{"id":identifier,"title":name,"route":route,"minutes":minutes,"body":body}
            for identifier,name,route,minutes,body in steps]})
    method_steps=[]
    for item in methods:
        body=BASE_DESCRIPTIONS.get(item["id"])
        if body is None:
            assumptions=item.get("assumptions",[])
            body=item.get("description",item["name"])+" "+" ".join(assumptions[:2])
        method_steps.append({"id":"model-"+item["id"],"title":item["name"],"route":"models","target":"#model-select",
            "method_id":item["id"],"minutes":.5,"body":body+" Inspect the complete sample and assumptions in the reference. Running is optional and preserves diagnostic flags."})
    chapters.append({"id":"all-models","title":"Every registered model","steps":method_steps})
    minutes=sum(step["minutes"] for chapter in chapters for step in chapter["steps"])
    document={"version":"1","estimated_minutes":{"min":minutes,"max":minutes+32},"chapters":chapters,
        "manuals":[{"id":"user","title":"User manual","filename":"USER_MANUAL.md"},
                   {"id":"research","title":"Research manual","filename":"RESEARCH_MANUAL.md"},
                   {"id":"reference","title":"Reference manual","filename":"REFERENCE_MANUAL.md"},
                   {"id":"limitations","title":"Readiness and limitations","filename":"LIMITATIONS.md"}]}
    (ROOT/"data/learning.json").write_text(json.dumps(document,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
    samples={"synthetic":True,"scope":"Exact hypothetical registered method templates; no market evidence or recommendations.","methods":methods}
    (ROOT/"examples/tutorials/method_samples.json").write_text(json.dumps(samples,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
    pricing=next(item for item in methods if item["id"]=="pricing")["sample_params"]
    (ROOT/"examples/tutorials/pricing-parameters.json").write_text(json.dumps(pricing,indent=2)+"\n",encoding="utf-8")
    ids=[step.get("method_id") for chapter in chapters for step in chapter["steps"] if step.get("method_id")]
    assert len(ids)==len(set(ids))==len(methods) and set(ids)=={item["id"] for item in methods}
    print(json.dumps({"curated_chapters":len(chapters),"steps":sum(len(chapter["steps"]) for chapter in chapters),"methods":len(ids),"minutes":minutes,
        "source_steps":"Application appends every live provider entry separately"}))


if __name__=="__main__":main()
