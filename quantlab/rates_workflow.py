"""Dated rate inputs and immutable source/curve lineage for native experiments."""
from __future__ import annotations

from datetime import date
import hashlib
import inspect
import math
from pathlib import Path

from . import instruments, rate_instruments, rate_conventions, rates_data, international_rates_data, curve_market_data, saron_data, windows_http, saron_corrections, atlantis_curve_data
from .store import ROOT, digest

_SOURCE_BYTES=Path(__file__).read_bytes()
_SOURCE_HASH=hashlib.sha256(_SOURCE_BYTES).hexdigest()
RATE_METHODS={"overnight_coupon","multicurve_swap","multicurve_bootstrap","multicurve_quote_risk","published_rates_curve"}


def _instant(value):return rate_instruments._utc(value)


def _bind_dataset(store,identifier):
    snapshot=store.dataset(identifier);metadata=snapshot["dataset"]
    store.read_blob(metadata["raw_hash"])
    return snapshot,{**{key:metadata[key] for key in ("id","source_id","records_hash","raw_hash","fetched_at")},
                     "provenance_hash":digest(metadata.get("provenance",{})),"request_hash":digest(metadata.get("request",{}))}


def _archive_dependencies(store):
    modules=(rate_instruments,rate_conventions,instruments,rates_data,international_rates_data,curve_market_data,saron_data,windows_http,saron_corrections,atlantis_curve_data)
    identities=[]
    for module in modules:
        _,sha=store.archive_engine(Path(module.__file__))
        if sha!=module._SOURCE_HASH:raise RuntimeError("Rate convention/provider code changed after startup; restart before preparing a dated rate experiment")
        identities.append({"module":Path(module.__file__).name,"sha256":sha})
    _,sha=store.archive_engine(ROOT/"quantlab/rates_workflow.py")
    if sha!=_SOURCE_HASH:raise RuntimeError("Dated rate workflow changed after startup; restart before running")
    identities.append({"module":"rates_workflow.py","sha256":sha})
    return identities


def _years(symbol):
    count,unit=int(symbol[4:-1]),symbol[-1]
    return count/{"D":365,"W":52,"M":12,"Y":1}[unit]


def eris_calibration_inputs(snapshot,selection=None):
    """Retain provider cashflow dates and explicitly roll its frozen curve epoch.

    A short zero anchor is derived from the provider's discount factor, labelled
    as such. It is not presented as a separately observed money-market deposit.
    """
    selection={} if selection is None else selection
    if not isinstance(selection,dict) or set(selection)-{"currency","valuation_time","valuation_date","max_years"}:
        raise ValueError("Rate selection: currency, valuation_time, valuation_date, max_years")
    if selection.get("currency","USD")!="USD":raise ValueError("The Eris SOFR curve is USD; it cannot supply another currency's discount curve")
    metadata=snapshot["dataset"]
    if metadata["source_id"]!="eris_sofr":raise ValueError("Bound curve calibration requires an Eris SOFR bundle")
    instant,anchor=rate_instruments._valuation(selection.get("valuation_time") or metadata["fetched_at"],selection.get("valuation_date"))
    if instant<_instant(metadata["fetched_at"]):raise ValueError("Curve data was received after the requested valuation instant")
    maximum=selection.get("max_years",50)
    if type(maximum) not in (int,float) or not math.isfinite(maximum) or not .01<=maximum<=50:
        raise ValueError("max_years must lie in [.01,50]")
    records=snapshot["records"]
    quotes=sorted((r for r in records if r.get("record_type")=="par_quote" and _years(r["symbol"])<=maximum),key=lambda r:(r["payment_date"],r["symbol"]))
    if not quotes:raise ValueError("No Eris SOFR par quotes within selected maturity coverage")
    d={row["date"]:row["discount_factor"] for row in records if row.get("record_type")=="discount_factor"}
    if anchor.isoformat() not in d:raise ValueError("No provider discount factor for the explicitly rolled valuation date")
    if any(date.fromisoformat(q["start_date"])<anchor for q in quotes):
        raise ValueError("The saved Eris curve has already-started calibration instruments; fetch a fresh bundle or provide an explicit fixing-aware calibration")
    anchor_df=d[anchor.isoformat()]
    tf=lambda day:instruments.year_fraction(anchor,day,"ACT/365F")
    availability=(_instant(metadata["fetched_at"])-instant).total_seconds()/(365*86400)
    native_quotes=[];source_inputs=[];source_checks=[]
    first_start=min(q["start_date"] for q in quotes)
    if first_start>anchor.isoformat():
        if first_start not in d:raise ValueError("Provider discount curve lacks the spot-start short anchor")
        t=tf(first_start);zero=-math.log(d[first_start]/anchor_df)/t
        native_quotes.append({"kind":"zero","id":"ERIS_DF_IMPLIED_SHORT_ANCHOR","pillar_time":t,"end_time":t,"quote":zero,"available_time":availability})
        source_inputs.append({"kind":"provider_discount_implied_zero_anchor","date":first_start,"source_discount_factor":d[first_start],
                              "rolled_discount_factor":d[first_start]/anchor_df,"continuous_zero_rate":zero,"time_day_count":"ACT/365F"})
    cashflows={}
    for row in records:
        if row.get("record_type")=="cashflow":cashflows.setdefault((row["symbol"],row["leg_kind"]),[]).append(row)
    for quote in quotes:
        if _instant(quote["available_at"])>instant:raise ValueError("An Eris quote is unavailable at valuation")
        legs=[]
        for kind in ("fixed","overnight"):
            rows=sorted(cashflows.get((quote["symbol"],kind),[]),key=lambda r:(r["payment_date"],r["start_date"]))
            if not rows:raise ValueError("Missing provider cashflow leg")
            coupons=[]
            for row in rows:
                coupon={"start_time":tf(row["start_date"]),"end_time":tf(row["end_date"]),"payment_time":tf(row["payment_date"]),"accrual":row["accrual"]}
                if kind=="overnight":
                    if row["start_date"] not in d or row["end_date"] not in d:raise ValueError("Source curve cannot verify a forecast coupon's endpoints")
                    expected=row["nominal"]*(d[row["start_date"]]/d[row["end_date"]]-1)
                    error=abs(expected-row["model_amount"])
                    if error>1e-7*max(1,row["nominal"]/100):
                        raise ValueError("Provider cashflow does not match plain future SOFR compounding; explicit contractual observations required")
                    source_checks.append({"symbol":row["symbol"],"start":row["start_date"],"end":row["end_date"],"source_amount_error":error})
                    coupon.update(forecast_mode="telescopic_future",observation_shift_weighting="observation_period")
                coupons.append(coupon)
            leg={"kind":kind,"direction":"pay" if kind=="fixed" else "receive","coupons":coupons}
            if kind=="fixed":leg["rate"]=quote["par_rate"]
            else:leg.update(index="USD-SOFR",gearing=1,spread=0)
            legs.append(leg)
        native_quotes.append({"kind":"swap","id":quote["symbol"],"pillar_time":max(c["payment_time"] for leg in legs for c in leg["coupons"]),
                              "quote":quote["par_rate"],"quote_leg":0,"instrument":{"notional":quote["nominal"],"legs":legs},"available_time":availability})
        source_inputs.append({"kind":"provider_par_coupon","symbol":quote["symbol"],"quote":quote["par_rate"],
                              "start_date":quote["start_date"],"accrual_end_date":quote["accrual_end_date"],"payment_date":quote["payment_date"]})
    return {"params":{"discount_quotes":native_quotes,"discount_projection_indices":["USD-SOFR"],"projection_groups":[]},
            "currency":"USD","valuation_time":instant.isoformat().replace("+00:00","Z"),"valuation_date":anchor.isoformat(),
            "source_evaluation_date":metadata["provenance"]["evaluation_date"],"selected_inputs":source_inputs,
            "curve_epoch_policy":"frozen_vendor_curve_rolled_to_valuation_date",
            "roll_anchor_discount_factor":anchor_df,"source_coupon_identity_checks":source_checks,
            "conventions":"Exact provider accrual/payment dates, ACT/360 coupons, ACT/365F curve times; plain future SOFR factors verified against provider daily discount factors before exact telescopic compression.",
            "limitations":["Vendor par quotes/model cashflows are not independent executable quotes.",
                           "The source evaluation date is separate from knowledge/receipt time. Rolling a frozen curve is not a new observed market curve.",
                           "Independent projection/basis inputs must be supplied explicitly; a term reference index is never invented from SOFR overnight fixings."]}


def published_curve_inputs(snapshot,selection=None,projection_snapshots=None):
    """Retain complete source knots and declare a frozen-curve model roll.

    Published clearing/fitted curves are not independently observed par quotes.
    The native loader performs zero/DF conversion, log interpolation and rebasing.
    """
    selection={} if selection is None else selection
    if not isinstance(selection,dict) or set(selection)-{"currency","valuation_time","valuation_date","max_age_days","projection_dataset_ids"}:
        raise ValueError("Published curve selection: currency, valuation_time/date, max_age_days, projection_dataset_ids")
    metadata=snapshot["dataset"];rows=snapshot["records"]
    if metadata["source_id"] not in curve_market_data.SOURCE_IDS or not rows:raise ValueError("Choose a verified published curve source")
    profile=rate_instruments.rate_profile(selection.get("currency",rows[0].get("currency")))
    currency=profile["currency"];index=profile["index"]
    instant,anchor=rate_instruments._valuation(selection.get("valuation_time") or metadata["fetched_at"],selection.get("valuation_date"))
    if instant<_instant(metadata["fetched_at"]):raise ValueError("Published curve snapshot was received after the valuation cutoff")
    maximum=selection.get("max_age_days",7)
    if type(maximum) is not int or not 0<=maximum<=3660:raise ValueError("max_age_days must be an explicit integer in [0,3660]")
    curve_date=date.fromisoformat(rows[0]["curve_date"])
    age=(anchor-curve_date).days
    if age<0 or age>maximum:raise ValueError("Published curve date exceeds the chosen age/valuation boundary; fetch a fresh curve or explicitly change max_age_days")
    def source_curve(source,role):
        meta=source["dataset"];records=source["records"]
        if meta["source_id"] not in curve_market_data.SOURCE_IDS or not records:raise ValueError("Projection data must use a declared published curve source")
        if _instant(meta["fetched_at"])>instant:raise ValueError("A projection curve was received after valuation")
        identity={r.get("curve_id") for r in records};indices={r.get("index") for r in records}
        if len(identity)!=1 or len(indices)!=1:raise ValueError("Each source snapshot must contain one explicit curve identity")
        name=next(iter(indices));rate_conventions.check_index_currency(name,currency)
        expected_quality={"eurex_curves":"clearing_settlement_curve","boe_ois_curve":"official_fitted_ois_curve","bluegamma_curves":"vendor_derived_discount_curve","atlantis_cad_ois":"vendor_derived_discount_curve"}[meta["source_id"]]
        if meta.get("provenance",{}).get("quality_scope")!=expected_quality:raise ValueError("Published source curve family is not a supported OIS/projection family")
        if meta["source_id"]=="eurex_curves" and curve_market_data.EUREX_CURVES.get(next(iter(identity)),())[:3]!=(currency,name,role):
            raise ValueError("Eurex curve identifier disagrees with its currency, benchmark or role")
        if meta["source_id"]=="atlantis_cad_ois" and (currency,name,role,next(iter(identity)))!=("CAD","CAD-CORRA","discount",atlantis_curve_data.CURVE_ID):
            raise ValueError("Atlantis curve identity must be the verified CAD CORRA discount export")
        if role=="discount" and name!=index:raise ValueError("The discount curve must match the selected currency's overnight benchmark")
        ordered=sorted(records,key=lambda r:r.get("node_time_years",-1));times=[];values=[]
        use_zero=meta["source_id"]=="boe_ois_curve"
        for row in ordered:
            if row.get("record_type")!="curve_node" or row.get("currency")!=currency or row.get("curve_role")!=role or row.get("curve_date")!=curve_date.isoformat() or row.get("native_time_basis")!="ACT/365F" or row.get("quality_scope")!=expected_quality:
                raise ValueError("Published curve currency, role, family, date or time basis conflict")
            if _instant(row["available_at"])>instant:raise ValueError("A published node is unavailable at valuation")
            time=row["node_time_years"]
            if type(time) not in (int,float) or not math.isfinite(time) or not 0<=time<=200:raise ValueError("Published curve node time is outside coverage")
            if row.get("node_date") is not None and abs(instruments.year_fraction(curve_date,row["node_date"],"ACT/365F")-time)>1e-12:
                raise ValueError("Published node maturity date disagrees with its time coordinate")
            if time==0:
                if abs(row["discount_factor"]-1)>1e-12:raise ValueError("Published zero-time discount factor must be one")
                continue
            if times and time<=times[-1]:raise ValueError("Published source has duplicate or reversed nodes")
            value=row["zero_rate"] if use_zero else row["discount_factor"]
            if type(value) not in (int,float) or not math.isfinite(value):raise ValueError("Published source value must be finite")
            if use_zero and row.get("rate_compounding")!="continuous":raise ValueError("Published source zero-rate compounding must be explicit")
            if not use_zero and not 0<value<1e100:raise ValueError("Published discount factors must be positive")
            times.append(time);values.append(value)
        if not times or len(times)>100000:raise ValueError("Published source node count is outside the native limit")
        return name,{"times":times,"zero_rates" if use_zero else "discount_factors":values,"extrapolate":False},next(iter(identity))
    _,discount,curve_id=source_curve(snapshot,"discount")
    projections={};details=[]
    for source in projection_snapshots or []:
        name,curve,identifier=source_curve(source,"projection")
        if name in projections or name==index:raise ValueError("Published projection indices must be unique and separate from the discount alias")
        projections[name]=curve;details.append({"index":name,"curve_id":identifier,"source_id":source["dataset"]["source_id"]})
    return {"params":{"curve":discount,"projection_indices":[index],"projection_curves":projections,
                       "roll_time":instruments.year_fraction(curve_date,anchor,"ACT/365F")},
            "currency":currency,"valuation_time":instant.isoformat().replace("+00:00","Z"),"valuation_date":anchor.isoformat(),
            "source_evaluation_date":curve_date.isoformat(),"curve_id":curve_id,"source_index":index,
            "curve_epoch_policy":"full_published_grid_frozen_roll_to_declared_date","source_age_days":age,"max_age_days":maximum,
            "source_quality_scope":rows[0].get("quality_scope"),"projection_sources":details,
            "calibration_basis":"Published source discount/zero curve; numerical loading is separate from market-par quote calibration.",
            "limitations":["All source knots are retained. Continuous zero conversion, log-discount interpolation and the frozen-curve roll are explicit model operations.",
                           "Clearing/fitted/vendor curve outputs are not independent executable bid/ask par quotes; their source fitting inputs and collateral conventions remain provider declarations.",
                           "No missing currency curve is synthesized from government yields, overnight history or a different benchmark."]}


def _currency_indices(value,currency):
    """A declared single-currency contract must not silently include foreign indices.

    Numerical curve points do not prove an economic currency; the explicit
    currency anchor and provider/import assertions remain part of the receipt.
    """
    def index(name):
        rate_conventions.check_index_currency(name,currency)
    if isinstance(value,dict):
        for key,item in value.items():
            if key=="index":index(item)
            elif key in {"discount_projection_indices","projection_indices"}:
                if not isinstance(item,list):raise ValueError("discount_projection_indices must be a list")
                for name in item:index(name)
            elif key=="projection_curves":
                if not isinstance(item,dict):raise ValueError("projection_curves must be an object")
                for name in item:index(name)
            _currency_indices(item,currency)
    elif isinstance(value,list):
        for item in value:_currency_indices(item,currency)


def _explicit_curve_anchor(selection,params):
    if not isinstance(selection,dict) or set(selection)-{"currency","valuation_time","valuation_date"}:
        raise ValueError("Supplied rate quotes require rate_selection currency, valuation_time and optional valuation_date")
    if "currency" not in selection or "valuation_time" not in selection:
        raise ValueError("Supplied rate quotes require explicit currency and valuation_time")
    currency=rate_instruments.rate_profile(selection["currency"])["currency"]
    instant,anchor=rate_instruments._valuation(selection["valuation_time"],selection.get("valuation_date"))
    _currency_indices(params,currency)
    return {"currency":currency,"valuation_time":instant.isoformat().replace("+00:00","Z"),"valuation_date":anchor.isoformat(),
            "curve_epoch_policy":"explicit_supplied_quote_anchor",
            "calibration_basis":"Supplied numerical quotes, index identities and availability offsets are declared assertions; no provider dataset is bound.",
            "limitations":["Supplied curve inputs require the user's market-data rights and independent source validation; numerical convergence does not certify market availability."]}


def dated_trade_inputs(trade,fixings):
    if not isinstance(trade,dict) or set(trade)-{"currency","valuation_time","valuation_date","notional","legs"}:
        raise ValueError("dated_trade fields: currency, valuation_time, optional valuation_date/notional, and legs")
    currency=rate_instruments.rate_profile(trade.get("currency","USD"))["currency"]
    instant,anchor=rate_instruments._valuation(trade.get("valuation_time"),trade.get("valuation_date"))
    raw=trade.get("legs")
    if not isinstance(raw,list) or not 1<=len(raw)<=8:raise ValueError("A dated trade requires 1 to 8 legs")
    legs=[];evidence=[];manifest=[]
    functions={"fixed":rate_instruments.fixed_leg,"overnight":rate_instruments.overnight_leg,"term":rate_instruments.term_leg}
    for description in raw:
        if not isinstance(description,dict) or description.get("kind") not in functions:raise ValueError("Choose fixed, overnight or term dated legs")
        kind=description["kind"];function=functions[kind]
        kwargs={k:v for k,v in description.items() if k!="kind"}
        if set(kwargs)&{"currency","valuation_time","valuation_date","fixings"}:raise ValueError("Currency, valuation and fixing sources are supplied at the trade level")
        _currency_indices(kwargs,currency)
        kwargs.update(currency=currency,valuation_time=trade["valuation_time"],valuation_date=anchor.isoformat())
        if kind!="fixed":kwargs["fixings"]=fixings
        try:inspect.signature(function).bind(**kwargs)
        except TypeError as exc:raise ValueError(str(exc)) from exc
        try:prepared=function(**kwargs)
        except TypeError as exc:raise ValueError(str(exc)) from exc
        legs.append(prepared["leg"]);evidence.append({k:v for k,v in prepared.items() if k!="leg"});manifest.extend(prepared.get("fixing_manifest",[]))
    notional=trade.get("notional",1000000)
    if type(notional) not in (int,float) or not math.isfinite(notional) or not 0<notional<=1e15:raise ValueError("notional must be positive finite and no greater than 1e15")
    return {"instrument":{"notional":notional,"legs":legs},"valuation_time":instant.isoformat().replace("+00:00","Z"),
            "currency":currency,"valuation_date":anchor.isoformat(),"conventions":evidence,"fixing_manifest":manifest}


def prepare(service,method,params,body):
    if body.get("as_of"):raise ValueError("Dated rates use an explicit valuation_time and observed source receipts; generic as_of is not a substitute")
    store=service.store;params=dict(params);datasets=[];warnings=[];binding={"kind":"dated_multicurve_rates","dependencies":_archive_dependencies(store)}
    if body.get("rate_selection") and method not in {"multicurve_bootstrap","multicurve_quote_risk","published_rates_curve"}:
        raise ValueError("rate_selection is for curve calibration or quote-refit risk; use dated_trade for a valuation anchor")
    identifier=body.get("dataset_id")
    supplied_anchor=False
    if not identifier and method=="multicurve_bootstrap" and body.get("rate_selection"):
        explicit=_explicit_curve_anchor(body["rate_selection"],params)
        binding.update(explicit);warnings.extend(explicit["limitations"]);supplied_anchor=True
    if identifier:
        if method not in {"multicurve_bootstrap","multicurve_quote_risk","published_rates_curve"}:raise ValueError("Bound curve data is for calibration, published loading or refit quote risk")
        if body.get("as_of"):raise ValueError("Use explicit rate_selection.valuation_time and observed receipt visibility")
        snapshot,metadata=_bind_dataset(store,identifier);datasets.append(metadata)
        selection=body.get("rate_selection")
        if body.get("dated_trade"):
            if selection is not None and not isinstance(selection,dict):raise ValueError("rate_selection must be an object")
            selection=dict(selection or {});trade=body["dated_trade"]
            for key in ("currency","valuation_time","valuation_date"):
                if trade.get(key) is not None:
                    if selection.get(key) is not None and selection[key]!=trade[key]:raise ValueError("Trade and calibration valuation clocks conflict")
                    selection[key]=trade[key]
        if method=="published_rates_curve":
            if selection is None:selection={}
            if not isinstance(selection,dict):raise ValueError("rate_selection must be an object")
            projection_ids=selection.get("projection_dataset_ids",[])
            if not isinstance(projection_ids,list) or len(projection_ids)>8 or any(not isinstance(x,str) for x in projection_ids) or len(set(projection_ids))!=len(projection_ids):
                raise ValueError("projection_dataset_ids must contain at most8 unique saved IDs")
            projection_sources=[]
            for source_id in projection_ids:
                extra,extra_meta=_bind_dataset(store,source_id);projection_sources.append(extra);datasets.append(extra_meta)
            prepared=published_curve_inputs(snapshot,selection,projection_sources)
        else:prepared=eris_calibration_inputs(snapshot,selection)
        binding.update({key:value for key,value in prepared.items() if key!="params"})
        warnings.extend(prepared["limitations"])
        if method=="published_rates_curve":
            if set(params)-{"query_times"}:raise ValueError("Bound published curve inputs are frozen by the source; only query_times are supplied as native controls")
            params={**prepared["params"],**params}
        elif method=="multicurve_bootstrap":
            if set(params)&{"discount_quotes","discount_projection_indices"}:raise ValueError("Bound discount quotes/aliases come from the saved bundle")
            params={**prepared["params"],**params}
        else:
            if "calibration" in params:raise ValueError("Provide bound data or an explicit calibration, not both")
            params["calibration"]=prepared["params"]
    parent_id=body.get("rate_curve_fit_id")
    if parent_id:
        if body.get("rate_selection"):raise ValueError("A saved parent supplies its currency and calibration clocks; rate_selection cannot override it")
        if method not in {"multicurve_swap","overnight_coupon","multicurve_quote_risk"} or identifier or set(params)&{"discount_curve","projection_curves","projection_curve","calibration"}:
            raise ValueError("rate_curve_fit_id requires valuation with no explicit curves or calibration dataset")
        parent=store.experiment(parent_id)
        if parent["method"] not in {"multicurve_bootstrap","published_rates_curve"} or parent["result"].get("accepted") is not True:
            raise ValueError("Dated valuation requires an accepted curve calibration")
        if parent["method"]=="published_rates_curve" and method=="multicurve_quote_risk":
            raise ValueError("Published discount nodes are not independent market calibration quotes; use zero-curve risk or supply an actual quote calibration")
        parent_binding=parent.get("data_binding") or {}
        if parent_binding.get("kind")!="dated_multicurve_rates":raise ValueError("Curve fit lacks a dated anchor; supply explicit curves with your declared anchor")
        verify_binding(store,parent_binding)
        for source in parent_binding.get("datasets",[]):
            current,meta=_bind_dataset(store,source["id"])
            if meta["records_hash"]!=source["records_hash"] or meta["raw_hash"]!=source["raw_hash"]:raise RuntimeError("Parent curve source identity changed")
            datasets.append(meta)
        binding["curve_fit"]={"id":parent_id,"receipt_hash":parent["receipt_hash"],"curves_hash":digest({key:parent["result"][key] for key in ("discount_curve","projection_curves")})}
        binding["parent_curve_valuation_date"]=parent_binding["valuation_date"]
        binding["parent_curve_valuation_time"]=parent_binding["valuation_time"]
        binding["parent_curve_currency"]=parent_binding.get("currency","USD")
        if method=="multicurve_quote_risk":params["calibration"]=parent["params"]
        else:params.update(discount_curve=parent["result"]["discount_curve"],projection_curves=parent["result"]["projection_curves"])
    fixing_ids=body.get("fixing_dataset_ids",[])
    if not isinstance(fixing_ids,list) or len(fixing_ids)>10 or any(not isinstance(x,str) for x in fixing_ids):raise ValueError("fixing_dataset_ids must contain at most ten saved IDs")
    fixings=[]
    for fixing_id in fixing_ids:
        snapshot,metadata=_bind_dataset(store,fixing_id)
        official={"nyfed_sofr_fixings"}|set(international_rates_data.FIXING_SOURCE_IDS)
        if metadata["source_id"] not in official|{"user_records","custom_rest"}:
            raise ValueError("Bound fixings require official overnight observations or explicitly typed imported/custom-provider fixing records")
        if metadata["source_id"] not in official:
            required={"record_type","index","tenor","fixing_date","value","available_at","source_id","source_reference","source_verified"}
            if any(not required<=set(row) or row["record_type"]!="fixing" for row in snapshot["records"]):
                raise ValueError("Imported/custom-provider snapshots must contain only explicit typed fixing records")
            assertion={"dataset_id":fixing_id,"source_id":metadata["source_id"],"basis":"User/provider-declared index, tenor, publication and source-identity assertions; immutable receipt is verified, vendor semantics are not independently certified."}
            binding.setdefault("declared_fixing_sources",[]).append(assertion)
            warnings.append(assertion["basis"])
        datasets.append(metadata);fixings.extend(snapshot["records"])
    trade=body.get("dated_trade")
    if trade:
        prepared=dated_trade_inputs(trade,fixings)
        currency=prepared["currency"]
        if binding.get("currency") and currency!=binding["currency"]:raise ValueError("Trade and calibration currencies differ")
        if parent_id and currency!=binding["parent_curve_currency"]:raise ValueError("Trade and parent curve currencies differ")
        _currency_indices(params,currency)
        if method=="multicurve_quote_risk" and not identifier and not parent_id:
            if body.get("rate_selection"):
                explicit=_explicit_curve_anchor(body["rate_selection"],params.get("calibration",{}))
                if explicit["currency"]!=currency or explicit["valuation_date"]!=prepared["valuation_date"] or _instant(explicit["valuation_time"])>_instant(prepared["valuation_time"]):
                    raise ValueError("Trade and supplied calibration currency/valuation clocks conflict")
                binding.update(explicit)
                binding["supplied_calibration_anchor"]={key:explicit[key] for key in ("currency","valuation_time","valuation_date")}
            binding.setdefault("calibration_basis","Supplied numerical calibration quotes and availability offsets are declared assertions; no provider dataset is bound.")
            warnings.append(binding["calibration_basis"])
        if binding.get("valuation_date") and prepared["valuation_date"]!=binding["valuation_date"]:raise ValueError("Trade and calibration curve epochs differ")
        if parent_id:
            if prepared["valuation_date"]!=binding["parent_curve_valuation_date"]:raise ValueError("Trade must use the calibrated curve's exact valuation date")
            if _instant(prepared["valuation_time"])<_instant(binding["parent_curve_valuation_time"]):raise ValueError("Curve calibration was unavailable at the trade valuation instant")
        binding.update({k:v for k,v in prepared.items() if k!="instrument"})
        if method=="multicurve_swap":
            if set(params)&{"legs","notional"}:raise ValueError("Trade legs/notional are supplied by dated_trade")
            params.update(prepared["instrument"])
        elif method=="multicurve_quote_risk":
            if "instrument" in params:raise ValueError("Provide a dated or explicit instrument, not both")
            params["instrument"]=prepared["instrument"]
        elif method=="overnight_coupon":
            if set(params)&{"coupon","notional","spread","gearing"}:raise ValueError("Coupon/notional/spread/gearing are supplied by dated_trade; explicit values would conflict")
            legs=prepared["instrument"]["legs"]
            if len(legs)!=1 or legs[0]["kind"]!="overnight" or len(legs[0]["coupons"])!=1:raise ValueError("overnight_coupon needs exactly one dated overnight coupon")
            leg=legs[0]
            if parent_id:
                projections=params.pop("projection_curves")
                if leg["index"] in projections:params["projection_curve"]=projections[leg["index"]]
                params.pop("discount_curve",None)
            params.update(coupon=leg["coupons"][0],notional=prepared["instrument"]["notional"],spread=leg["spread"],gearing=leg["gearing"])
        else:raise ValueError("dated_trade is for swap/coupon valuation or curve refit risk")
    elif parent_id or fixing_ids:raise ValueError("A dated_trade is required with bound curves or fixings")
    if not identifier and not trade and not supplied_anchor:raise ValueError("Provide a dated trade, a bound rate calibration dataset or an explicit supplied quote anchor")
    if binding.get("currency"):_currency_indices(params,binding["currency"])
    binding["datasets"]=list({row["id"]:row for row in datasets}.values())
    return params,binding,(datasets[0]["records_hash"] if identifier else None),warnings


def verify_binding(store,binding):
    for dependency in binding["dependencies"]:
        path=store.home/"engines"/(dependency["sha256"]+".py")
        if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest()!=dependency["sha256"]:raise RuntimeError("Archived dated rate dependency integrity failure")
    for expected in binding["datasets"]:
        _,metadata=_bind_dataset(store,expected["id"])
        if any(metadata[key]!=expected[key] for key in ("id","source_id","fetched_at","records_hash","raw_hash")):raise RuntimeError("Dated rate source identity changed")
        if any(key in expected and metadata[key]!=expected[key] for key in ("provenance_hash","request_hash")):raise RuntimeError("Dated rate source convention metadata identity changed")
    if binding.get("curve_fit"):
        expected=binding["curve_fit"];parent=store.experiment(expected["id"])
        curves={key:parent["result"][key] for key in ("discount_curve","projection_curves")}
        if parent["receipt_hash"]!=expected["receipt_hash"] or digest(curves)!=expected["curves_hash"]:raise RuntimeError("Parent curve receipt identity changed")
