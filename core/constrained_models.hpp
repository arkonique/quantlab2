#pragma once

// General convex allocation via original ADMM splitting. This is deliberately
// distinct from the reviewed HiGHS LP backend in quantlab/solvers.py.
namespace ql_constrained {

inline double norm_inf(const Vec& values) {
    double maximum=0; for(double v:values) maximum=std::max(maximum,std::abs(v)); return maximum;
}

inline Vec l1_projection(const Vec& values, double radius) {
    double total=0; for(double v:values) total+=std::abs(v);
    if(total<=radius) return values;
    if(radius==0) return Vec(values.size(),0);
    Vec ordered; for(double v:values) ordered.push_back(std::abs(v));
    std::sort(ordered.begin(),ordered.end(),std::greater<double>());
    double cumulative=0,threshold=0;
    for(size_t i=0;i<ordered.size();++i){cumulative+=ordered[i];double t=(cumulative-radius)/(i+1);if(ordered[i]>t)threshold=t;}
    Vec projected=values;
    for(double& v:projected)v=std::copysign(std::max(std::abs(v)-threshold,0.),v);
    return projected;
}

inline Vec bound_vector(const Value& p,const std::string& name,size_t count,double fallback) {
    if(!p.has(name)) return Vec(count,fallback);
    const auto& input=p.at(name);
    require(input.kind==Value::Array && input.a.size()==count,name+" length must match the exposure rows");
    Vec result;
    for(const auto& value:input.a){
        if(value.kind==Value::Null)result.push_back(fallback);
        else{require(value.kind==Value::Number && std::isfinite(value.n),name+" must contain finite numbers or null");result.push_back(value.n);}
    }
    return result;
}

inline Vec transpose_times(const Matrix& matrix,const Vec& values,size_t n) {
    Vec result(n,0);
    for(size_t i=0;i<matrix.size();++i)for(size_t j=0;j<n;++j)result[j]+=matrix[i][j]*values[i];
    return result;
}

inline Value constrained_portfolio(const Value& p) {
    Matrix covariance=ql_port::covariance(p);
    const size_t n=covariance.size();
    double aversion=number(p,"risk_aversion",1),budget=number(p,"budget",1);
    require(aversion>0 && aversion<=1e6 && std::abs(budget)<=100,"invalid risk_aversion or budget");
    Vec expected=ql_port::optional_vector(p,"expected_returns",n,0);
    Vec lower=ql_port::optional_vector(p,"lower_bounds",n,0),upper=ql_port::optional_vector(p,"upper_bounds",n,1);
    for(size_t i=0;i<n;++i)require(lower[i]<=upper[i] && std::abs(lower[i])<=100 && std::abs(upper[i])<=100,"position bounds must be ordered and within [-100,100]");
    require(std::accumulate(lower.begin(),lower.end(),0.)<=budget+1e-12 && std::accumulate(upper.begin(),upper.end(),0.)>=budget-1e-12,"net budget is infeasible within position bounds");
    bool has_gross=p.has("gross_limit"),has_prior=p.has("prior_weights"),has_turnover=p.has("turnover_limit");
    double gross=number(p,"gross_limit",1000),turnover=number(p,"turnover_limit",1000);
    require(gross>=std::abs(budget)-1e-12 && gross<=1000 && turnover>=0 && turnover<=1000,"invalid gross/turnover limit; gross cannot be below absolute budget");
    Vec prior=has_prior?vector(p.at("prior_weights"),"prior_weights",n,n):Vec(n,0);
    if(has_prior){
        require(norm_inf(prior)<=100,"prior_weights must lie within [-100,100]");
        require(std::abs(std::accumulate(prior.begin(),prior.end(),0.)-budget)<=1e-8,"prior_weights must have the specified net budget");
    }
    Vec costs(n,0);
    if(p.has("transaction_cost_bps")) {
        const auto& input=p.at("transaction_cost_bps");
        costs=input.kind==Value::Array?vector(input,"transaction_cost_bps",n,n):Vec(n,number(p,"transaction_cost_bps",0));
        for(double& cost:costs){require(cost>=0 && cost<=10000,"transaction_cost_bps must lie in [0,10000]");cost/=10000;}
    }
    bool has_cost=std::any_of(costs.begin(),costs.end(),[](double c){return c>0;});
    bool turn_block=has_turnover||has_cost;
    require(!turn_block||has_prior,"turnover constraints/costs require prior_weights");
    Matrix exposures;
    if(p.has("linear_matrix")) {
        const auto& input=p.at("linear_matrix");
        require(input.kind==Value::Array && input.a.size()<=200,"at most 200 linear exposure rows supported");
        for(const auto& row:input.a)exposures.push_back(vector(row,"linear_matrix row",n,n));
    }
    Vec exposure_lo=bound_vector(p,"linear_lower",exposures.size(),-std::numeric_limits<double>::infinity());
    Vec exposure_hi=bound_vector(p,"linear_upper",exposures.size(),std::numeric_limits<double>::infinity());
    for(size_t i=0;i<exposures.size();++i)require(exposure_lo[i]<=exposure_hi[i],"linear exposure bounds are reversed");
    if(p.has("target_return")){exposures.push_back(expected);exposure_lo.push_back(number(p,"target_return",0));exposure_hi.push_back(std::numeric_limits<double>::infinity());}
    Matrix c(n,Vec(n,0));Vec cl=lower,cu=upper;
    for(size_t i=0;i<n;++i)c[i][i]=1;
    c.push_back(Vec(n,1));cl.push_back(budget);cu.push_back(budget);
    for(size_t i=0;i<exposures.size();++i){
        double scale=std::max(norm_inf(exposures[i]),1.);
        Vec row=exposures[i];for(double&v:row)v/=scale;
        c.push_back(row);cl.push_back(exposure_lo[i]/scale);cu.push_back(exposure_hi[i]/scale);
    }
    Matrix q=covariance;double objective_scale=0;
    for(size_t i=0;i<n;++i)for(size_t j=0;j<n;++j){q[i][j]*=aversion;objective_scale=std::max(objective_scale,std::abs(q[i][j]));}
    double rho=number(p,"rho",std::max(objective_scale,1e-4));
    double tolerance=number(p,"tolerance",1e-7);
    int maximum=integer(p,"max_iterations",20000,1,100000);
    require(rho>0 && rho<=1e6 && tolerance>=1e-12 && tolerance<=.01,"invalid ADMM rho or tolerance");
    Matrix normal(n,Vec(n,0));
    for(const auto& row:c)for(size_t i=0;i<n;++i)for(size_t j=0;j<n;++j)normal[i][j]+=row[i]*row[j];
    for(size_t i=0;i<n;++i)normal[i][i]+=(has_gross?1.:0.)+(turn_block?1.:0.);
    auto factorize=[&](){Matrix h=q;for(size_t i=0;i<n;++i)for(size_t j=0;j<n;++j)h[i][j]+=rho*normal[i][j];return ql_port::cholesky(h,"ADMM linear system");};
    Matrix factor=factorize();
    Vec w=has_prior?prior:Vec(n,budget/n),zc=matvec(c,w),uc(c.size(),0),zg=w,ug(n,0),zt(n,0),ut(n,0);
    for(size_t i=0;i<zc.size();++i)zc[i]=std::clamp(zc[i],cl[i],cu[i]);
    if(has_gross)zg=l1_projection(w,gross);
    if(turn_block)for(size_t i=0;i<n;++i)zt[i]=w[i]-prior[i];
    double primal=1e100,dual=1e100;int iteration=0;bool converged=false;
    for(;iteration<maximum;++iteration) {
        Vec right=expected,shift(zc.size());
        for(size_t i=0;i<shift.size();++i)shift[i]=zc[i]-uc[i];
        Vec correction=transpose_times(c,shift,n);
        for(size_t i=0;i<n;++i){right[i]+=rho*correction[i];if(has_gross)right[i]+=rho*(zg[i]-ug[i]);if(turn_block)right[i]+=rho*(zt[i]+prior[i]-ut[i]);}
        w=ql_port::solve_cholesky(factor,right);
        Vec cw=matvec(c,w),old_zc=zc,old_zg=zg,old_zt=zt;
        require(std::all_of(w.begin(),w.end(),[](double v){return std::isfinite(v);}) &&
                std::all_of(cw.begin(),cw.end(),[](double v){return std::isfinite(v);}),
                "ADMM numerical overflow; rescale the supplied returns, covariance and exposure coefficients");
        for(size_t i=0;i<zc.size();++i)zc[i]=std::clamp(cw[i]+uc[i],cl[i],cu[i]);
        if(has_gross){Vec v=w;for(size_t i=0;i<n;++i)v[i]+=ug[i];zg=l1_projection(v,gross);}
        if(turn_block){
            Vec v=w;for(size_t i=0;i<n;++i){v[i]=w[i]-prior[i]+ut[i];v[i]=std::copysign(std::max(std::abs(v[i])-costs[i]/rho,0.),v[i]);}
            zt=has_turnover?l1_projection(v,turnover):v;
        }
        primal=0;
        for(size_t i=0;i<zc.size();++i){double residual=cw[i]-zc[i];uc[i]+=residual;primal=std::max(primal,std::abs(residual));}
        for(size_t i=0;i<n;++i){if(has_gross){double r=w[i]-zg[i];ug[i]+=r;primal=std::max(primal,std::abs(r));}if(turn_block){double r=w[i]-prior[i]-zt[i];ut[i]+=r;primal=std::max(primal,std::abs(r));}}
        Vec delta(zc.size());for(size_t i=0;i<delta.size();++i)delta[i]=zc[i]-old_zc[i];
        Vec dual_vector=transpose_times(c,delta,n);
        for(size_t i=0;i<n;++i){if(has_gross)dual_vector[i]+=zg[i]-old_zg[i];if(turn_block)dual_vector[i]+=zt[i]-old_zt[i];dual_vector[i]*=rho;}
        dual=norm_inf(dual_vector);
        double eps_primal=tolerance*(1+std::max(norm_inf(cw),norm_inf(w)));
        double eps_dual=tolerance*(1+std::max(norm_inf(expected),norm_inf(matvec(q,w))));
        if(primal<=eps_primal && dual<=eps_dual){converged=true;++iteration;break;}
        if((iteration+1)%25==0){
            double next=rho;
            if(primal>10*dual && rho<1e5)next=rho*2;
            else if(dual>10*primal && rho>1e-9)next=rho/2;
            if(next!=rho){double ratio=rho/next;for(double&v:uc)v*=ratio;for(double&v:ug)v*=ratio;for(double&v:ut)v*=ratio;rho=next;factor=factorize();}
        }
    }
    double sum=std::accumulate(w.begin(),w.end(),0.),gross_actual=0,turnover_actual=0,transaction_cost=0,bound_violation=0,linear_violation=0;
    for(size_t i=0;i<n;++i){gross_actual+=std::abs(w[i]);turnover_actual+=std::abs(w[i]-prior[i]);transaction_cost+=costs[i]*std::abs(w[i]-prior[i]);bound_violation=std::max({bound_violation,lower[i]-w[i],w[i]-upper[i]});}
    Vec exposure_actual;
    for(size_t i=0;i<exposures.size();++i){double value=dot(exposures[i],w);require(std::isfinite(value),"linear exposure evaluation overflow");exposure_actual.push_back(value);linear_violation=std::max({linear_violation,exposure_lo[i]-value,value-exposure_hi[i]});}
    double gross_violation=has_gross?std::max(0.,gross_actual-gross):0;
    double turnover_violation=has_turnover?std::max(0.,turnover_actual-turnover):0;
    double feasibility=std::max({std::abs(sum-budget),bound_violation,linear_violation,gross_violation,turnover_violation});
    Vec stationarity=matvec(q,w),multiplier=transpose_times(c,uc,n);
    for(size_t i=0;i<n;++i){stationarity[i]-=expected[i];stationarity[i]+=rho*multiplier[i];if(has_gross)stationarity[i]+=rho*ug[i];if(turn_block)stationarity[i]+=rho*ut[i];}
    bool feasible=feasibility<=10*tolerance*(1+norm_inf(w));
    converged=converged && feasible && norm_inf(stationarity)<=10*tolerance*(1+norm_inf(expected));
    double portfolio_variance=dot(w,matvec(covariance,w));
    require(std::isfinite(portfolio_variance) && std::isfinite(dot(expected,w)) &&
            std::all_of(stationarity.begin(),stationarity.end(),[](double v){return std::isfinite(v);}),
            "ADMM objective/stationarity overflow; rescale the supplied inputs");
    Value out=Value::object();out["weights"]=w;out["converged"]=converged;out["feasible"]=feasible;
    out["status"]=converged?"solved":"iteration_limit_or_numerical_acceptance_failure";
    out["solver"]="Original convex ADMM QP with box/linear/L1 splitting; independently cross-checked, not a reviewed external solver";
    out["iterations"]=std::min(iteration,maximum);out["rho_final"]=rho;out["primal_residual"]=primal;out["dual_residual"]=dual;
    out["stationarity_residual"]=norm_inf(stationarity);out["constraint_violation"]=feasibility;
    out["budget_residual"]=std::abs(sum-budget);out["bound_violation"]=bound_violation;out["linear_violation"]=linear_violation;
    out["gross_exposure"]=gross_actual;out["gross_violation"]=gross_violation;
    out["l1_turnover"]=has_prior?Value(turnover_actual):Value();out["turnover_violation"]=turnover_violation;
    out["linear_exposures"]=exposure_actual;out["transaction_cost"]=transaction_cost;
    out["expected_return"]=dot(expected,w);out["variance"]=std::max(0.,portfolio_variance);
    out["objective"]=.5*aversion*portfolio_variance-dot(expected,w)+transaction_cost;
    out["certificate_available"]=false;
    out["limitations"]="L1 turnover is sum(abs(new-old)), not half-turnover. No infeasibility certificate: unresolved cases remain nonconverged. Covariance and expected returns share one horizon; future investment validity is not inferred.";
    return out;
}

} // namespace ql_constrained
