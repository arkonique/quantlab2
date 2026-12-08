#pragma once
#include <functional>
#include <tuple>

// Requires main.cpp transport helpers, rates_models.hpp and advanced_pricing.hpp.
// Bounded multi-start nonlinear least squares. Optimizer stationarity, price
// integration accuracy, market fit, and finite-grid arbitrage are separate gates.
namespace ql_calibration {
struct Quote {
    double f,k,t,df,bid,ask,mid,scale; bool call,holdout; std::string id;
};
inline double black(const Quote& q,double vol,double shift=0) {
    double f=q.f+shift,k=q.k+shift,sd=vol*std::sqrt(q.t),sg=q.call?1.:-1.;
    if(sd<1e-14)return q.df*std::max(sg*(f-k),0.);
    double d1=std::log(f/k)/sd+.5*sd,d2=d1-sd;
    return q.df*sg*(f*cdf(sg*d1)-k*cdf(sg*d2));
}
inline double iv(const Quote& q,double price,double shift=0) {
    double low=q.df*std::max((q.call?1.:-1.)*(q.f-q.k),0.),upper=q.df*((q.call?q.f:q.k)+shift);
    if(price<low-1e-10 || price>=upper)return -1;
    double a=0,b=1;while(black(q,b,shift)<price&&b<32)b*=2;
    if(black(q,b,shift)<price)return -1;
    for(int j=0;j<70;++j){double m=(a+b)/2;if(black(q,m,shift)>price)b=m;else a=m;}
    return (a+b)/2;
}
inline std::vector<Quote> read_quotes(const Value& p,int dimensions,double shift) {
    require(p.has("quotes")&&p.at("quotes").kind==Value::Array,"quotes must be an array");
    const auto& rows=p.at("quotes").a;require(rows.size()>=size_t(dimensions+1)&&rows.size()<=128,"calibration requires parameter_count+1 to 128 quotes");
    double floor=number(p,"price_floor",1e-5);require(floor>0,"price_floor must be positive");
    std::vector<Quote> qs;int train=0;
    for(size_t i=0;i<rows.size();++i) {
        const auto& r=rows[i];require(r.kind==Value::Object,"each quote must be an object");
        for(const auto& key:{"forward","strike","maturity","bid","ask"})require(r.has(key),"quote missing "+std::string(key));
        Quote q{number(r,"forward",0),number(r,"strike",0),number(r,"maturity",0),number(r,"discount_factor",1),number(r,"bid",0),number(r,"ask",0),0,0,true,boolean(r,"holdout",false),string(r,"id",std::to_string(i))};
        std::string kind=string(r,"option","call");require(kind=="call"||kind=="put","quote option must be call or put");q.call=kind=="call";
        require(q.f>0&&q.k>0&&q.f+shift>0&&q.k+shift>0&&q.t>0&&q.t<=100&&q.df>0&&q.df<=100,"quote forward/strike/discount must be positive and maturity in (0,100]");
        require(q.bid>=0&&q.ask>=q.bid&&q.ask>0,"quote requires nonnegative uncrossed two-sided bid/ask");
        double lower=q.df*std::max((q.call?1.:-1.)*(q.f-q.k),0.),upper=q.df*((q.call?q.f:q.k)+shift);
        require(q.ask>=lower-1e-10&&q.bid<=upper+1e-10,"quote bid/ask interval does not intersect European no-arbitrage bounds");
        q.mid=(q.bid+q.ask)/2;q.scale=std::max((q.ask-q.bid)/2,floor);qs.push_back(q);train+=!q.holdout;
    }
    require(train>dimensions,"more training quotes than fitted parameters are required");return qs;
}
struct Bound {double lo,hi;bool log;};
inline double physical(double x,const Bound& b){if(x<=0)return b.lo;if(x>=1)return b.hi;return b.log?std::exp(std::log(b.lo)+x*std::log(b.hi/b.lo)):b.lo+x*(b.hi-b.lo);}
inline double coordinate(double x,const Bound& b){return b.log?std::log(x/b.lo)/std::log(b.hi/b.lo):(x-b.lo)/(b.hi-b.lo);}
inline Vec decode(const Vec& x,const std::vector<Bound>& bounds){Vec p;for(size_t i=0;i<x.size();++i)p.push_back(physical(x[i],bounds[i]));return p;}
inline bool solve(Matrix a,Vec b,Vec& x) {
    size_t n=b.size();for(size_t j=0;j<n;++j){size_t pivot=j;for(size_t i=j+1;i<n;++i)if(std::abs(a[i][j])>std::abs(a[pivot][j]))pivot=i;
        if(std::abs(a[pivot][j])<1e-18)return false;std::swap(a[j],a[pivot]);std::swap(b[j],b[pivot]);
        double d=a[j][j];for(size_t k=j;k<n;++k)a[j][k]/=d;b[j]/=d;
        for(size_t i=0;i<n;++i)if(i!=j){double m=a[i][j];for(size_t k=j;k<n;++k)a[i][k]-=m*a[j][k];b[i]-=m*b[j];}
    }x=b;return true;
}
inline Vec eigenvalues(Matrix a) {
    size_t n=a.size();for(int it=0;it<200;++it){size_t p=0,q=1;double max=0;for(size_t i=0;i<n;++i)for(size_t j=i+1;j<n;++j)if(std::abs(a[i][j])>max){p=i;q=j;max=std::abs(a[i][j]);}
        if(max<1e-13)break;double angle=.5*std::atan2(2*a[p][q],a[q][q]-a[p][p]),c=std::cos(angle),s=std::sin(angle),ap=a[p][p],aq=a[q][q],v=a[p][q];
        for(size_t k=0;k<n;++k)if(k!=p&&k!=q){double kp=a[k][p],kq=a[k][q];a[k][p]=a[p][k]=c*kp-s*kq;a[k][q]=a[q][k]=s*kp+c*kq;}
        a[p][p]=c*c*ap-2*s*c*v+s*s*aq;a[q][q]=s*s*ap+2*s*c*v+c*c*aq;a[p][q]=a[q][p]=0;
    }Vec out;for(size_t j=0;j<n;++j)out.push_back(std::max(0.,a[j][j]));std::sort(out.begin(),out.end());return out;
}
struct Fit {Vec x,r;double cost=1e100;int iterations=0,evaluations=0;bool converged=false;std::string reason="iteration_limit";};
using Prices=std::function<Vec(const Vec&)>;
inline Vec residuals(const Vec& prices,const std::vector<Quote>& qs) {
    Vec r;for(size_t i=0;i<qs.size();++i)if(!qs[i].holdout){double v=(prices[i]-qs[i].mid)/qs[i].scale;require(std::isfinite(v),"nonfinite model residual");r.push_back(v);}return r;
}
inline Matrix jacobian(const Vec& x,const Vec& r,const std::function<Vec(const Vec&)>& residual,int& evaluations) {
    Matrix j(r.size(),Vec(x.size()));for(size_t k=0;k<x.size();++k){Vec a=x,b=x;double h=2e-5;a[k]=std::max(0.,x[k]-h);b[k]=std::min(1.,x[k]+h);Vec ra=residual(a),rb=residual(b);evaluations+=2;for(size_t i=0;i<r.size();++i)j[i][k]=(rb[i]-ra[i])/(b[k]-a[k]);}return j;
}
inline void normal(const Matrix& j,const Vec& r,Matrix& a,Vec& g) {
    size_t n=j[0].size();a=Matrix(n,Vec(n));g=Vec(n);for(size_t i=0;i<j.size();++i)for(size_t k=0;k<n;++k){g[k]+=j[i][k]*r[i];for(size_t l=0;l<n;++l)a[k][l]+=j[i][k]*j[i][l];}
}
inline Fit optimize(Vec x,const std::function<Vec(const Vec&)>& residual,int maxit,double tol) {
    Fit f;f.x=x;try{f.r=residual(x);f.cost=dot(f.r,f.r)/2;f.evaluations=1;}catch(const std::exception&){f.reason="invalid_initial_model";return f;}
    double lambda=1e-3;
    for(int it=0;it<maxit;++it){f.iterations=it+1;Matrix j;
        try{j=jacobian(f.x,f.r,residual,f.evaluations);}catch(const std::exception&){f.reason="invalid_finite_difference";break;}
        Matrix a;Vec g;normal(j,f.r,a,g);std::vector<bool> active(g.size(),false);double projected=0;for(size_t k=0;k<g.size();++k){double pg=g[k];if((f.x[k]<1e-9&&pg>0)||(f.x[k]>1-1e-9&&pg<0)){pg=0;active[k]=true;}projected=std::max(projected,std::abs(pg)/std::sqrt(std::max(a[k][k],1e-20)));}
        if(f.cost<tol*tol || projected<tol*(1+std::sqrt(2*f.cost))){f.converged=true;f.reason="projected_gradient";break;}
        bool accepted=false;double stepnorm=0,improvement=0;
        for(int trial=0;trial<14;++trial){Matrix damped=a;Vec rhs=g,step;for(size_t k=0;k<g.size();++k){damped[k][k]+=lambda*std::max(a[k][k],1.);rhs[k]=-rhs[k];}
            // An outward gradient at an active bound fixes that coordinate for
            // this step. Clipping an unconstrained correlated step alone can
            // stall the remaining free coordinates before KKT stationarity.
            for(size_t k=0;k<g.size();++k)if(active[k]){for(size_t l=0;l<g.size();++l)damped[k][l]=damped[l][k]=0;damped[k][k]=1;rhs[k]=0;}
            if(!solve(damped,rhs,step)){lambda*=10;continue;}Vec candidate=f.x;stepnorm=0;for(size_t k=0;k<step.size();++k){candidate[k]=std::clamp(f.x[k]+step[k],0.,1.);stepnorm=std::max(stepnorm,std::abs(candidate[k]-f.x[k]));}
            try{Vec r=residual(candidate);++f.evaluations;double cost=dot(r,r)/2;if(cost<f.cost){improvement=f.cost-cost;f.x=candidate;f.r=r;f.cost=cost;accepted=true;lambda=std::max(1e-12,lambda/3);break;}}catch(const std::exception&){}
            lambda=std::min(lambda*8,1e18);
        }
        if(!accepted){f.reason="no_decreasing_step";break;}
        if(stepnorm<tol&&improvement<tol*(1+f.cost)){f.converged=true;f.reason="small_step_and_objective_change";break;}
    }return f;
}
inline Vec heston_prices(const std::vector<Quote>& qs,const Vec& p,int steps,double limit) {
    using C=std::complex<double>;const C ii(0,1);double v0=p[0],kappa=p[1],theta=p[2],sigma=p[3],rho=p[4];
    Vec prices(qs.size());std::map<double,std::vector<size_t>> groups;for(size_t j=0;j<qs.size();++j)groups[qs[j].t].push_back(j);
    for(const auto& [t,indices]:groups){std::vector<C> phi(steps+1);double h=limit/steps;
        for(int j=0;j<=steps;++j){C z(j*h,-.5),iz=ii*z,chi=z*z+iz,b=kappa-rho*sigma*iz,d=std::sqrt(b*b+sigma*sigma*chi);if(d.real()<0)d=-d;
            C plus=b+d,minus=-sigma*sigma*chi/plus,g=minus/plus,e=std::exp(-d*t),one=-ql_advanced::cexpm1(-d*t);
            C cc=(kappa*theta/(sigma*sigma))*(minus*t-2.*(ql_advanced::clog1p(-g*e)-ql_advanced::clog1p(-g)));
            C dd=-(chi/plus)*one/(1.-g*e);phi[j]=std::exp(cc+dd*v0);
        }
        for(size_t index:indices){const Quote& q=qs[index];double x=std::log(q.f/q.k),integral=0;
            for(int j=0;j<=steps;++j){double u=j*h;integral+=(j==0||j==steps?1:(j%2?4:2))*(std::exp(ii*u*x)*phi[j]).real()/(u*u+.25);}
            double call=q.df*(q.f-std::sqrt(q.f*q.k)*integral*h/(3*ql_advanced::pi));prices[index]=q.call?call:call-q.df*(q.f-q.k);
        }
    }return prices;
}
inline Value metrics(const std::vector<Quote>& qs,const Vec& prices,bool heldout) {
    int count=0,inside=0;double squares=0,weighted=0,maxres=0;for(size_t i=0;i<qs.size();++i)if(qs[i].holdout==heldout){++count;double e=prices[i]-qs[i].mid;squares+=e*e;weighted+=e*e/(qs[i].scale*qs[i].scale);maxres=std::max(maxres,std::abs(e)/qs[i].scale);inside+=prices[i]>=qs[i].bid-1e-10&&prices[i]<=qs[i].ask+1e-10;}
    Value out=Value::object();out["count"]=count;out["price_rmse"]=count?Value(std::sqrt(squares/count)):Value();out["spread_rmse"]=count?Value(std::sqrt(weighted/count)):Value();out["max_spread_residual"]=count?Value(maxres):Value();out["within_bid_ask_fraction"]=count?Value(double(inside)/count):Value();return out;
}
inline Value arbitrate(const std::vector<Quote>& qs,const Vec& prices,double shift=0) {
    Value violations=Value::array();std::map<std::tuple<double,double,double>,std::vector<std::pair<double,double>>> slices;
    for(size_t i=0;i<qs.size();++i){const auto& q=qs[i];double lower=q.df*std::max((q.call?1.:-1.)*(q.f-q.k),0.),upper=q.df*((q.call?q.f:q.k)+shift);if(prices[i]<lower-1e-7||prices[i]>upper+1e-7){Value v=Value::object();v["kind"]="price_bounds";v["quote_id"]=q.id;violations.a.push_back(v);}slices[{q.t,q.f,q.df}].push_back({q.k,prices[i]+(q.call?0:q.df*(q.f-q.k))});}
    int checks=0;for(auto& [key,points]:slices){std::sort(points.begin(),points.end());double prior=-1e100;bool have=false;double df=std::get<2>(key);for(size_t i=1;i<points.size();++i){double dk=points[i].first-points[i-1].first;if(dk<=1e-10)continue;double slope=(points[i].second-points[i-1].second)/dk;++checks;if(slope>1e-7||slope<-df-1e-7||(have&&slope<prior-1e-7)){Value v=Value::object();v["kind"]="vertical_or_butterfly";v["strike"]=points[i].first;violations.a.push_back(v);}prior=slope;have=true;}}
    Value out=Value::object();out["passed"]=violations.a.empty();out["checks"]=checks;out["violations"]=violations;out["scope"]="Quoted strike grid only, grouped by identical forward, discount, maturity. No global wing or calendar-arbitrage certificate.";return out;
}
inline Value calibrate(const Value& p,bool heston) {
    double beta=number(p,"beta",.5),shift=number(p,"shift",0);require(beta>=0&&beta<=1,"beta must be in [0,1]");require(!heston||shift==0,"Heston does not support a shift");
    int dim=heston?5:3;auto qs=read_quotes(p,dim,shift);
    if(!heston)for(const auto& q:qs)require(std::abs(q.t-qs[0].t)<1e-9&&std::abs(q.f/qs[0].f-1)<1e-9,"one SABR fit requires a common maturity and forward");
    int starts=integer(p,"multi_starts",3,1,12),maxit=integer(p,"max_iterations",100,1,400),steps=integer(p,"integration_steps",4096,256,8192);require(steps%2==0,"integration_steps must be even");
    double tol=number(p,"tolerance",1e-7),limit=number(p,"integration_limit",300),fitlimit=number(p,"max_spread_rmse",2),pricingtol=number(p,"pricing_tolerance",1e-7);
    require(tol>0&&tol<.1&&limit>=50&&limit<=1000&&fitlimit>0&&pricingtol>0,"invalid solver tolerances or integration limit");
    double near=1e100,vol=.5;for(const auto& q:qs)if(!q.holdout&&std::abs(std::log(q.f/q.k))<near){double v=iv(q,q.mid,shift);if(v>0){near=std::abs(std::log(q.f/q.k));vol=v;}}
    std::vector<std::string> names=heston?std::vector<std::string>{"initial_variance","kappa","theta","vol_of_vol","rho"}:std::vector<std::string>{"alpha","rho","nu"};
    double factor=std::pow(qs[0].f+shift,1-beta);std::vector<Bound> bounds=heston?std::vector<Bound>{{1e-5,4,true},{.05,50,true},{1e-5,4,true},{.01,10,true},{-.98,.98,false}}:std::vector<Bound>{{.001*factor,3*factor,true},{-.98,.98,false},{.001,5,true}};
    Vec guess=heston?Vec{vol*vol,2,vol*vol,.5,-.4}:Vec{vol*factor,-.2,.5};
    if(p.has("parameter_bounds"))require(p.at("parameter_bounds").kind==Value::Object,"parameter_bounds must be an object");
    if(p.has("initial_parameters"))require(p.at("initial_parameters").kind==Value::Object,"initial_parameters must be an object");
    for(const auto& field:{"parameter_bounds","initial_parameters"})if(p.has(field))for(const auto& entry:p.at(field).o)
        require(std::find(names.begin(),names.end(),entry.first)!=names.end(),"unknown "+std::string(field)+" parameter: "+entry.first);
    for(int k=0;k<dim;++k){if(p.has("parameter_bounds")&&p.at("parameter_bounds").has(names[k])){Vec pair=vector(p.at("parameter_bounds").at(names[k]),names[k],2,2);require(pair[0]<pair[1]&&(!bounds[k].log||pair[0]>0),"parameter bounds must be ordered and positive for scale parameters");bounds[k].lo=pair[0];bounds[k].hi=pair[1];}
        if(names[k]=="rho")require(bounds[k].lo> -1&&bounds[k].hi<1,"rho bounds must lie inside (-1,1)");
        if(heston&&k<4)require(bounds[k].hi<=(k==3?20:100),"Heston bounds exceed supported numerical parameter range");
        if(p.has("initial_parameters"))guess[k]=number(p.at("initial_parameters"),names[k],guess[k]);
        guess[k]=std::clamp(guess[k],bounds[k].lo,bounds[k].hi);
    }
    Prices model=[&](const Vec& physicals){if(heston)return heston_prices(qs,physicals,steps,limit);Vec out;for(const auto& q:qs){double v=ql_rates::sabr_vol(q.f+shift,q.k+shift,q.t,physicals[0],beta,physicals[1],physicals[2]);out.push_back(black(q,v,shift));}return out;};
    auto residual=[&](const Vec& x){return residuals(model(decode(x,bounds)),qs);};Vec initial;for(int k=0;k<dim;++k)initial.push_back(coordinate(guess[k],bounds[k]));
    Fit best;Value trials=Value::array();int totalEvaluations=0,bestStart=-1;double minimumObjective=1e100;
    for(int s=0;s<starts;++s){Vec seed=initial;if(s>0)for(int k=0;k<dim;++k)seed[k]=std::clamp(initial[k]+.24*std::sin(double((s+1)*(k+2))*2.399963229728653),.02,.98);
        Fit trial=optimize(seed,residual,maxit,tol);totalEvaluations+=trial.evaluations;minimumObjective=std::min(minimumObjective,trial.cost);Value item=Value::object();item["start"]=s;item["objective"]=trial.cost;item["iterations"]=trial.iterations;item["converged"]=trial.converged;item["reason"]=trial.reason;trials.a.push_back(item);
        double equivalentTolerance=tol*(1+minimumObjective);bool equivalent=std::abs(trial.cost-best.cost)<=equivalentTolerance;
        bool replace=best.x.empty()||trial.cost<best.cost-equivalentTolerance||(equivalent&&((trial.converged&&!best.converged)||(trial.converged==best.converged&&trial.cost<best.cost)));
        if(replace){best=trial;bestStart=s;}
    }
    require(!best.x.empty(),"all calibration starts failed");Vec fitted=decode(best.x,bounds),candidate=model(fitted),prices=candidate;bool pricingConverged=true;double maxNumericalError=0,maxGridDifference=0;
    if(heston)for(size_t i=0;i<qs.size();++i){const auto& q=qs[i];Value hp=Value::object();hp["spot"]=1.;hp["strike"]=q.k/q.f;hp["rate"]=0.;hp["dividend"]=0.;hp["maturity"]=q.t;hp["option"]=q.call?"call":"put";hp["initial_variance"]=fitted[0];hp["kappa"]=fitted[1];hp["theta"]=fitted[2];hp["vol_of_vol"]=fitted[3];hp["rho"]=fitted[4];hp["integration_steps"]=std::max(1024,steps);hp["integration_limit"]=limit;hp["tolerance"]=pricingtol;
        auto checked=ql_advanced::heston(hp);prices[i]=checked.at("price").n*q.f*q.df;pricingConverged=pricingConverged&&checked.at("converged").b;maxGridDifference=std::max(maxGridDifference,std::abs(prices[i]-candidate[i])/q.scale);if(checked.has("estimated_numerical_error"))maxNumericalError=std::max(maxNumericalError,checked.at("estimated_numerical_error").n*q.f*q.df);
    }
    auto train=metrics(qs,prices,false),held=metrics(qs,prices,true);bool fitAccepted=train.at("spread_rmse").n<=fitlimit&&(held.at("count").n==0||held.at("spread_rmse").n<=fitlimit);
    auto arb=arbitrate(qs,prices,shift);Value out=Value::object(),parameters=Value::object(),boundary=Value::array();for(int k=0;k<dim;++k){parameters[names[k]]=fitted[k];if(best.x[k]<1e-4||best.x[k]>1-1e-4)boundary.a.emplace_back(names[k]);}if(!heston){parameters["beta"]=beta;parameters["shift"]=shift;}
    Matrix j=jacobian(best.x,best.r,residual,totalEvaluations),a;Vec g;normal(j,best.r,a,g);Vec ev=eigenvalues(a);bool rankDeficient=ev.front()<std::max(1e-12,ev.back()*1e-10);Value diagnostics=Value::object();diagnostics["normal_matrix_eigenvalues"]=Value(ev);diagnostics["jacobian_condition_number"]=ev.front()>0?Value(std::sqrt(ev.back()/ev.front())):Value();diagnostics["rank_deficient"]=rankDeficient;diagnostics["coordinates"]="Unit interval; log coordinates for positive parameters, linear rho. No covariance or statistical confidence is asserted.";
    out["model"]=heston?"Heston bounded bid/ask calibration":"SABR Hagan bounded bid/ask calibration";out["fitted_parameters"]=parameters;out["optimizer_converged"]=best.converged;out["pricing_converged"]=pricingConverged&&maxGridDifference<=.1;out["fit_within_tolerance"]=fitAccepted;out["arbitrage_checks"]=arb;out["converged"]=best.converged&&pricingConverged&&maxGridDifference<=.1&&fitAccepted&&arb.at("passed").b;
    out["train_metrics"]=train;out["holdout_metrics"]=held;out["objective"]=best.cost;out["evaluations"]=totalEvaluations;out["iterations"]=best.iterations;out["termination_reason"]=best.reason;out["multi_start_results"]=trials;out["boundary_parameters"]=boundary;out["conditioning"]=diagnostics;out["max_candidate_final_difference_spread_units"]=maxGridDifference;out["max_estimated_price_integration_error"]=maxNumericalError;
    out["selected_start"]=bestStart;out["best_observed_objective"]=minimumObjective;out["start_selection_objective_tolerance"]=tol*(1+minimumObjective);out["start_selection_rule"]="Prefer a converged start among objectives equivalent within tolerance*(1+minimum observed objective); retain a materially lower nonconverged objective without changing its convergence status.";
    Value details=Value::array();double volSquares=0;int volCount=0;for(size_t i=0;i<qs.size();++i){const auto& q=qs[i];Value row=Value::object();row["id"]=q.id;row["holdout"]=q.holdout;row["bid"]=q.bid;row["ask"]=q.ask;row["mid"]=q.mid;row["model_price"]=prices[i];row["price_residual"]=prices[i]-q.mid;row["spread_residual"]=(prices[i]-q.mid)/q.scale;double observed=iv(q,q.mid,shift),predicted=iv(q,prices[i],shift);row["mid_implied_volatility"]=observed>=0?Value(observed):Value();row["model_implied_volatility"]=predicted>=0?Value(predicted):Value();row["volatility_residual"]=observed>=0&&predicted>=0?Value(predicted-observed):Value();if(observed>=0&&predicted>=0&&!q.holdout){volSquares+=(predicted-observed)*(predicted-observed);++volCount;}details.a.push_back(row);}
    out["quotes"]=details;out["train_volatility_rmse"]=volCount?Value(std::sqrt(volSquares/volCount)):Value();
    Value warnings=Value::array();if(rankDeficient)warnings.a.emplace_back("Local weighted Jacobian is ill conditioned or rank deficient; parameter identification is weak.");if(boundary.a.size())warnings.a.emplace_back("One or more fitted parameters hit their bounds; inspect or revise bounds.");if(held.at("count").n==0)warnings.a.emplace_back("No holdout quotes supplied; out-of-sample fit has not been checked.");if(!heston)warnings.a.emplace_back("Hagan SABR is an asymptotic smile approximation; finite-grid checks do not certify global arbitrage freedom.");else {std::map<double,int> ts;for(auto& q:qs)ts[q.t]++;if(ts.size()<2)warnings.a.emplace_back("Single-expiry Heston fit: mean reversion and long-run variance can be weakly identified.");out["feller_condition_satisfied"]=2*fitted[1]*fitted[2]>=fitted[3]*fitted[3];}out["warnings"]=warnings;
    out["objective_definition"]="Sum of squared midpoint residuals divided by max(half bid/ask spread,price_floor); held-out quotes excluded. Fit acceptance uses train and holdout spread RMSE.";return out;
}
inline Value sabr_calibrate(const Value& p){return calibrate(p,false);}
inline Value heston_calibrate(const Value& p){return calibrate(p,true);}
}
