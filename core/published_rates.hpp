#pragma once

// Preserve complete published discount grids. Loading an observed curve is
// distinct from fitting market par quotes; every numerical conversion is native.
namespace ql_published_rates {
inline ql_rates::Curve input_curve(const Value& v) {
    ql_overnight::keys(v,{"times","discount_factors","zero_rates","extrapolate"},"published curve");
    require(v.has("discount_factors")!=v.has("zero_rates"),"Provide published discount factors or continuous annual decimal zero rates, exclusively");
    Vec times=vector(v.at("times"),"published times",1,100000);
    Vec discounts=vector(v.at(v.has("discount_factors")?"discount_factors":"zero_rates"),"published values",1,100000);
    require(times.size()==discounts.size(),"Published times and values must have equal lengths");
    if(v.has("zero_rates"))for(size_t i=0;i<times.size();++i){require(std::abs(discounts[i])<=10,"Published zero rate outside supported decimal bounds");discounts[i]=std::exp(-discounts[i]*times[i]);}
    return ql_rates::Curve(std::move(times),std::move(discounts),boolean(v,"extrapolate",false),100000);
}
inline ql_rates::Curve rolled(const ql_rates::Curve& source,double anchor) {
    require(anchor>=0&&anchor<source.times.back(),"Published curve roll must remain within observed maturity coverage");
    const double base=source.df(anchor);Vec times,discounts;
    for(size_t i=0;i<source.times.size();++i)if(source.times[i]>anchor){times.push_back(source.times[i]-anchor);discounts.push_back(source.discounts[i]/base);}
    return ql_rates::Curve(std::move(times),std::move(discounts),source.extrapolate,100000);
}
inline Value published_rates_curve(const Value& p) {
    ql_overnight::keys(p,{"curve","projection_curves","projection_indices","roll_time","query_times"},"published_rates_curve parameter");
    const auto original=input_curve(p.at("curve"));
    const double anchor=number(p,"roll_time",0);const auto curve=rolled(original,anchor);
    Value projection=Value::object();size_t nodes=original.times.size();
    if(p.has("projection_curves")){
        const auto& groups=p.at("projection_curves");require(groups.kind==Value::Object&&groups.o.size()<=32,"Published projection curves must be an object with at most32 indices");
        for(const auto& [index,value]:groups.o){require(!index.empty()&&index.size()<=128,"Published projection curve needs a bounded index");auto c=input_curve(value);nodes+=c.times.size();require(nodes<=200000,"Published request exceeds200000 total source nodes");projection[index]=ql_overnight::curve_json(rolled(c,anchor));}
    }
    if(p.has("projection_indices")){
        const auto& aliases=p.at("projection_indices");require(aliases.kind==Value::Array&&aliases.a.size()<=32,"Published projection aliases must be a list of at most32 indices");
        for(const auto& v:aliases.a){require(v.kind==Value::String&&!v.s.empty()&&v.s.size()<=128&&!projection.has(v.s),"Published aliases require unique bounded index identities");projection[v.s]=ql_overnight::curve_json(curve);}
    }
    require(projection.o.size()<=32,"Published curve request exceeds32 projection indices");
    Value out=Value::object();out["discount_curve"]=ql_overnight::curve_json(curve);out["projection_curves"]=projection;
    out["source_node_count"]=static_cast<double>(original.times.size());out["retained_discount_nodes"]=static_cast<double>(curve.times.size());
    out["roll_time"]=anchor;out["roll_anchor_discount_factor"]=original.df(anchor);out["accepted"]=true;out["converged"]=true;
    out["acceptance_scope"]="Numerical loading of a supplied published curve, not independent market-par quote calibration or market-fit approval";
    out["interpolation"]="Positive log-linear discount factors, D(0)=1; frozen source curve rebased as D(t+roll)/D(roll). Original nodes are retained without compression.";
    Value queries=Value::array();
    if(p.has("query_times"))for(double time:vector(p.at("query_times"),"query_times",0,10000)){
        Value row=Value::object();row["time"]=time;row["discount_factor"]=curve.df(time);
        row["continuous_zero_rate"]=time>0?-std::log(curve.df(time))/time:Value();queries.a.push_back(row);
    }
    out["queries"]=queries;return out;
}
}
