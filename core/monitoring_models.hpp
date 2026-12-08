#pragma once

// Explicit local monitoring thresholds. Distribution drift is a diagnostic,
// never a claim of predictive model failure or regulatory approval.
namespace ql_monitor {
inline Value paper_monitor(const Value& p) {
    ql_overnight::keys(p,{"unit_nav_history","position_values","equity","quote_ages","max_quote_age_seconds","drawdown_limit","concentration_limit","reference_values","current_values","psi_threshold","min_samples","bins"},"paper_monitor");
    Value out=Value::object(),alerts=Value::array();
    auto alert=[&](const std::string& code,const std::string& message,double actual,double threshold,const std::string& symbol=""){
        Value a=Value::object();a["code"]=code;a["message"]=message;a["severity"]="warning";a["actual"]=actual;a["threshold"]=threshold;if(!symbol.empty())a["symbol"]=symbol;alerts.a.push_back(a);
    };
    const double drawdown_limit=number(p,"drawdown_limit",.2),weight_limit=number(p,"concentration_limit",.6),max_age=number(p,"max_quote_age_seconds",259200),psi_limit=number(p,"psi_threshold",.2);
    require(drawdown_limit>0&&drawdown_limit<=1&&weight_limit>0&&weight_limit<=1,"Drawdown and concentration limits must be in (0,1]");
    require(max_age>=1&&max_age<=3660.*86400&&psi_limit>0&&psi_limit<=100,"Monitoring age/PSI thresholds are outside bounds");
    if(p.has("unit_nav_history")) {
        Vec nav=vector(p.at("unit_nav_history"),"unit_nav_history",1,100000);
        require(nav.front()>0,"The initial unit NAV must be positive");
        double peak=nav.front(),maximum=0,current=0;
        for(double value:nav){require(value>=0&&value<=1e15,"Unit NAV must be nonnegative and bounded");peak=std::max(peak,value);current=peak>0?1-value/peak:0;maximum=std::max(maximum,current);}
        out["current_drawdown"]=current;out["maximum_drawdown"]=maximum;out["time_weighted_return"]=nav.back()/nav.front()-1;
        if(current>=drawdown_limit)alert("drawdown","Cash-flow-neutral drawdown exceeds its configured limit",current,drawdown_limit);
    }
    if(p.has("position_values")) {
        const auto& values=p.at("position_values");require(values.kind==Value::Object&&values.o.size()<=500,"position_values must contain at most500 instruments");
        double equity=number(p,"equity",-1),sum=0;require(equity>=0&&equity<=1e15,"Monitoring equity must be nonnegative and bounded");
        Value weights=Value::object();
        for(const auto& [symbol,item]:values.o){require(!symbol.empty()&&symbol.size()<=128&&item.kind==Value::Number&&item.n>=0&&item.n<=1e15,"Invalid monitored position value");sum+=item.n;double weight=equity>0?item.n/equity:0;weights[symbol]=weight;if(weight>=weight_limit)alert("concentration","Position weight exceeds its configured limit",weight,weight_limit,symbol);}
        require(sum<=equity+1e-8*std::max(1.,equity),"Position values exceed monitored account equity");out["position_weights"]=weights;
    }
    if(p.has("quote_ages")) {
        const auto& ages=p.at("quote_ages");require(ages.kind==Value::Object&&ages.o.size()<=500,"quote_ages must contain at most500 instruments");
        for(const auto& [symbol,item]:ages.o){require(!symbol.empty()&&symbol.size()<=128&&item.kind==Value::Number&&item.n>=0&&item.n<=1e12,"Quote ages must be nonnegative bounded seconds");if(item.n>max_age)alert("stale_quote","Price observation is older than its configured limit",item.n,max_age,symbol);}
    }
    require(p.has("reference_values")==p.has("current_values"),"Drift monitoring needs both reference and current samples");
    if(p.has("reference_values")) {
        Vec reference=vector(p.at("reference_values"),"reference_values",0,100000),current=vector(p.at("current_values"),"current_values",0,100000);
        const int minimum=integer(p,"min_samples",20,2,10000),bins=integer(p,"bins",10,2,50);
        Value drift=Value::object();drift["reference_count"]=static_cast<double>(reference.size());drift["current_count"]=static_cast<double>(current.size());
        if(reference.size()<static_cast<size_t>(minimum)||current.size()<static_cast<size_t>(minimum)) {
            drift["status"]="insufficient_samples";alert("drift_insufficient_samples","Not enough post-baseline observations to evaluate distribution drift",static_cast<double>(std::min(reference.size(),current.size())),minimum);
        } else {
            std::sort(reference.begin(),reference.end());std::sort(current.begin(),current.end());Vec cuts;
            if(reference.front()==reference.back()){
                double value=reference.front();require(std::abs(value)<1e100,"Constant reference exceeds supported scale");
                cuts={std::nextafter(value,-std::numeric_limits<double>::infinity()),std::nextafter(value,std::numeric_limits<double>::infinity())};
            }else for(int i=1;i<bins;++i){double cut=ql_research::empirical_quantile(reference,static_cast<double>(i)/bins);if(cuts.empty()||cut>cuts.back())cuts.push_back(cut);}
            Vec r(cuts.size()+1,0),c(r.size(),0);for(double v:reference)++r[static_cast<size_t>(std::upper_bound(cuts.begin(),cuts.end(),v)-cuts.begin())];for(double v:current)++c[static_cast<size_t>(std::upper_bound(cuts.begin(),cuts.end(),v)-cuts.begin())];
            double psi=0;Value buckets=Value::array();for(size_t i=0;i<r.size();++i){double rp=(r[i]+.5)/(reference.size()+.5*r.size()),cp=(c[i]+.5)/(current.size()+.5*c.size());psi+=(cp-rp)*std::log(cp/rp);Value b=Value::object();b["reference_fraction"]=rp;b["current_fraction"]=cp;b["reference_count"]=r[i];b["current_count"]=c[i];buckets.a.push_back(b);}
            size_t i=0,j=0;double ks=0;while(i<reference.size()||j<current.size()){double x=i==reference.size()?current[j]:j==current.size()?reference[i]:std::min(reference[i],current[j]);while(i<reference.size()&&reference[i]<=x)++i;while(j<current.size()&&current[j]<=x)++j;ks=std::max(ks,std::abs(static_cast<double>(i)/reference.size()-static_cast<double>(j)/current.size()));}
            drift["status"]="evaluated";drift["psi"]=psi;drift["ks_statistic"]=ks;drift["bin_edges"]=cuts;drift["bins"]=buckets;drift["smoothing_count_per_bin"]=.5;drift["threshold"]=psi_limit;
            if(psi>=psi_limit)alert("distribution_drift","Input distribution PSI exceeds its configured diagnostic threshold",psi,psi_limit);
        }
        drift["scope"]="Reference-only quantile bins; ties collapse; half-count smoothing. PSI/KS are descriptive diagnostics, not a calibrated hypothesis test or predictive-performance approval.";out["drift"]=drift;
    }
    out["alerts"]=alerts;out["alert_count"]=static_cast<double>(alerts.a.size());out["converged"]=true;out["accepted"]=true;out["scope"]="Numerically valid monitoring diagnostics; threshold breaches remain alerts, not numerical rejection.";return out;
}
}
