#pragma once
#include <set>

// Requires main.cpp JSON/helpers and calibration_models.hpp's bounded LM.
// This is one conservative globally certified SSVI family, not unconstrained SVI.
namespace ql_surface {
inline void keys(const Value& v,std::initializer_list<const char*> allowed,const std::string& context) {
    require(v.kind==Value::Object,context+" must be an object");
    for(const auto& [key,value]:v.o){(void)value;bool ok=false;for(const char* known:allowed)if(key==known)ok=true;require(ok,"unknown "+context+" field: "+key);}
}
inline double required_number(const Value& v,const std::string& key) {require(v.has(key),"missing required field: "+key);return number(v,key,0);}
inline double m_gamma(double gamma) {double a=1-2*gamma;return a==0?1.:std::exp(a*std::log(a)-(1+a)*std::log1p(a));}
inline double eta_cap(double rho,double gamma) {double h=1+std::abs(rho);return std::min(4/h,2/std::sqrt(h*m_gamma(gamma)));}
struct Surface {
    double rho=0,eta=0,gamma=.25;Vec t,theta;std::string extrapolation="none";
};
inline void validate(const Surface& s) {
    require(std::abs(s.rho)<1,"SSVI rho must be strictly inside (-1,1)");require(s.gamma>=0&&s.gamma<=.5,"SSVI gamma must be in [0,0.5]");require(s.eta>=0,"SSVI eta must be nonnegative");
    require(s.eta*(1+std::abs(s.rho))<4,"global SSVI wing bound eta*(1+abs(rho)) must be strictly below 4");
    require(s.eta*s.eta*(1+std::abs(s.rho))*m_gamma(s.gamma)<=4,"global SSVI curvature bound eta^2*(1+abs(rho))*M_gamma must be <= 4");
    require(!s.t.empty()&&s.t.size()<=32&&s.t.size()==s.theta.size(),"SSVI requires 1 to 32 matching maturity/theta nodes");
    require(s.extrapolation=="none"||s.extrapolation=="flat_forward_variance","extrapolation must be none or flat_forward_variance");
    for(size_t j=0;j<s.t.size();++j){require(s.t[j]>0&&s.t[j]<=100,"node maturities must be in (0,100]");require(s.theta[j]>0&&s.theta[j]<=100,"ATM total variance nodes must be in (0,100]");if(j){require(s.t[j]>s.t[j-1],"node maturities must be strictly increasing");require(s.theta[j]>=s.theta[j-1],"ATM total variance nodes must be nondecreasing for calendar control");}}
}
inline Surface read_surface(const Value& v) {
    keys(v,{"rho","eta","gamma","maturities","atm_total_variances","extrapolation"},"surface");Surface s;
    s.rho=required_number(v,"rho");s.eta=required_number(v,"eta");s.gamma=required_number(v,"gamma");s.t=vector(v.at("maturities"),"maturities",1,32);s.theta=vector(v.at("atm_total_variances"),"atm_total_variances",1,32);s.extrapolation=string(v,"extrapolation","none");validate(s);return s;
}
inline Value surface_json(const Surface& s) {Value v=Value::object();v["rho"]=s.rho;v["eta"]=s.eta;v["gamma"]=s.gamma;v["maturities"]=s.t;v["atm_total_variances"]=s.theta;v["extrapolation"]=s.extrapolation;return v;}
struct Term {double theta,left,right;std::string region;};
inline Term term(const Surface& s,double t) {
    require(t>=0&&t<=1000,"query maturity must lie in [0,1000] years");double first=s.theta[0]/s.t[0];
    if(t<s.t[0])return {first*t,first,first,"origin_linear"};
    for(size_t j=0;j<s.t.size();++j){double left=j?(s.theta[j]-s.theta[j-1])/(s.t[j]-s.t[j-1]):first;
        if(t==s.t[j]){double right=j+1<s.t.size()?(s.theta[j+1]-s.theta[j])/(s.t[j+1]-s.t[j]):(s.extrapolation=="flat_forward_variance"?left:std::numeric_limits<double>::quiet_NaN());return{s.theta[j],left,right,"node"};}
        if(j+1<s.t.size()&&t<s.t[j+1]){double slope=(s.theta[j+1]-s.theta[j])/(s.t[j+1]-s.t[j]);return{s.theta[j]+slope*(t-s.t[j]),slope,slope,"interpolated"};}}
    require(s.extrapolation=="flat_forward_variance","query exceeds last maturity; choose explicit flat_forward_variance extrapolation");size_t n=s.t.size();double slope=n==1?first:(s.theta[n-1]-s.theta[n-2])/(s.t[n-1]-s.t[n-2]);return{s.theta.back()+slope*(t-s.t.back()),slope,slope,"flat_forward_variance"};
}
struct Smile {double w,wk,wkk,wtheta,g,phi;};
inline Smile smile(const Surface& s,double theta,double k) {
    require(theta>0&&theta<=1e6,"evaluated ATM total variance outside stable (0,1e6] range");require(std::abs(k)<=50,"numerical evaluation requires abs(log_moneyness) <= 50; certificate is not grid-limited");
    double phi=s.eta==0?0:s.eta*std::exp(-s.gamma*std::log(theta)-(1-s.gamma)*std::log1p(theta));double x=phi*k,d=std::hypot(x+s.rho,std::sqrt(1-s.rho*s.rho)),a=s.rho+(x+s.rho)/d;
    double w=.5*theta*(1+s.rho*x+d),wk=.5*theta*phi*a,wkk=.5*theta*phi*phi*(1-s.rho*s.rho)/(d*d*d),q=(1-s.gamma)/(1+theta);
    double wt=.5*(1+(1+s.rho*x)/d+q*x*a),g=std::pow(1-k*wk/(2*w),2)-wk*wk/4*(1/w+.25)+wkk/2;
    require(w>0&&std::isfinite(w)&&std::isfinite(wk)&&std::isfinite(wkk)&&std::isfinite(wt)&&std::isfinite(g),"SSVI numerical overflow");require(g>=-1e-10&&wt>=-1e-10,"numerical SSVI density/calendar identity failed; query outside reliable precision");return{w,wk,wkk,wt,g,phi};
}
inline Value certificate(const Surface& s) {
    Value out=Value::object();double h=1+std::abs(s.rho),m=m_gamma(s.gamma);out["passed"]=true;out["kind"]="analytic_sufficient_conditions";out["family"]="constant-rho modified-power-law SSVI";
    out["all_real_log_moneyness"]=true;out["all_supported_expiries"]=true;out["all_positive_expiries"]=s.extrapolation=="flat_forward_variance";
    out["minimum_maturity"]=0.;out["maximum_maturity"]=s.extrapolation=="none"?Value(s.t.back()):Value();out["M_gamma"]=m;out["wing_global_bound"]=s.eta*h;out["wing_margin"]=4-s.eta*h;out["curvature_global_bound"]=s.eta*s.eta*h*m;out["curvature_margin"]=4-s.eta*s.eta*h*m;
    out["calendar_ratio_upper_bound"]=1-s.gamma;out["lee_wing_slope_global_upper_bound"]=.5*s.eta*h;out["short_end"]="ATM total variance linear through origin; w(k,T) tends to zero at fixed finite k";
    out["calendar_coordinates"]="Monotone total variance and normalized call prices at fixed k=log(K/F(T)). Arbitrary caller-supplied F(T),discount curves are not certified by this surface.";
    out["proof_scope"]="Theorem-based sufficient bounds for the entire mathematical family, not a finite-strike or finite-expiry grid test. Nonsmooth term knots have nonnegative one-sided calendar slopes.";
    out["source"]="https://arxiv.org/html/1204.0646v4#S4";return out;
}
struct Query {double t,f,df,k,strike;bool call;};
inline Query read_query(const Value& v) {
    keys(v,{"maturity","forward","discount_factor","strike","log_moneyness","option"},"query");Query q;q.t=required_number(v,"maturity");q.f=required_number(v,"forward");q.df=required_number(v,"discount_factor");
    require(q.t>=0&&q.t<=1000&&q.f>0&&q.f<=1e12&&q.df>0&&q.df<=100,"query maturity/forward/discount outside supported ranges");require(v.has("strike")!=v.has("log_moneyness"),"query requires exactly one of strike and log_moneyness");
    if(v.has("strike")){q.strike=required_number(v,"strike");require(q.strike>0&&q.strike<=1e12,"query strike must be positive and <=1e12");q.k=std::log(q.strike/q.f);}else{q.k=required_number(v,"log_moneyness");q.strike=q.f*std::exp(q.k);require(std::isfinite(q.strike)&&q.strike>0,"implied query strike outside numerical range");}
    require(std::abs(q.k)<=50,"numerical query requires abs(log_moneyness)<=50");std::string kind=string(v,"option","call");require(kind=="call"||kind=="put","option must be call or put");q.call=kind=="call";return q;
}
inline double black_price(double f,double strike,double df,double w,bool call) {
    if(w<=0)return df*std::max((call?1.:-1.)*(f-strike),0.);double sd=std::sqrt(w),d1=std::log(f/strike)/sd+.5*sd,d2=d1-sd;
    // Price the OTM side first, then use parity to avoid ITM cancellation.
    double c,p;if(strike>=f){c=df*(f*cdf(d1)-strike*cdf(d2));p=c+df*(strike-f);}else{p=df*(strike*cdf(-d2)-f*cdf(-d1));c=p+df*(f-strike);}return call?c:p;
}
inline Value evaluate(const Surface& s,const Query& q) {
    Term a=term(s,q.t);Value v=Value::object();v["maturity"]=q.t;v["forward"]=q.f;v["discount_factor"]=q.df;v["strike"]=q.strike;v["log_moneyness"]=q.k;v["option"]=q.call?"call":"put";v["atm_total_variance"]=a.theta;v["term_region"]=a.region;
    if(q.t==0){v["total_variance"]=0.;v["implied_volatility"]=Value();v["price"]=black_price(q.f,q.strike,q.df,0,q.call);v["normalized_call_price"]=std::max(1-q.strike/q.f,0.);for(const char* field:{"w_k","w_kk","w_theta","g","terminal_density","normalized_density","log_moneyness_density","strike_delta","strike_gamma","digital_call_probability","forward_delta_frozen_surface","forward_gamma_frozen_surface","forward_delta_fixed_black_vol","forward_gamma_fixed_black_vol","vega_fixed_black_vol","price_maturity_derivative_left_frozen_carry","price_maturity_derivative_right_frozen_carry"})v[field]=Value();v["note"]="Expiry payoff; limiting distribution has an atom, so smooth density/Greeks are undefined.";return v;}
    Smile b=smile(s,a.theta,q.k);double sd=std::sqrt(b.w),d1=-q.k/sd+.5*sd,d2=d1-sd,n1=density(d1),n2=density(d2),digital=cdf(d2)-n2*b.wk/(2*sd),terminal=n2/(q.strike*sd)*b.g;
    v["total_variance"]=b.w;v["implied_volatility"]=std::sqrt(b.w/q.t);v["price"]=black_price(q.f,q.strike,q.df,b.w,q.call);v["normalized_call_price"]=black_price(1,std::exp(q.k),1,b.w,true);v["phi"]=b.phi;v["w_k"]=b.wk;v["w_kk"]=b.wkk;v["w_theta"]=b.wtheta;v["g"]=b.g;
    v["terminal_density"]=terminal;v["normalized_density"]=q.f*terminal;v["log_moneyness_density"]=q.strike*terminal;v["digital_call_probability"]=digital;v["strike_delta"]=q.df*(-digital+(q.call?0:1));v["strike_gamma"]=q.df*terminal;
    v["forward_delta_frozen_surface"]=q.df*(cdf(d1)-n1*b.wk/(2*sd)-(q.call?0:1));v["forward_gamma_frozen_surface"]=q.df*n1/(q.f*sd)*b.g;v["forward_delta_fixed_black_vol"]=q.df*(cdf(d1)-(q.call?0:1));v["forward_gamma_fixed_black_vol"]=q.df*n1/(q.f*sd);v["vega_fixed_black_vol"]=q.df*q.f*n1*std::sqrt(q.t);
    double pricew=q.df*q.f*n1/(2*sd);v["price_maturity_derivative_left_frozen_carry"]=pricew*b.wtheta*a.left;v["price_maturity_derivative_right_frozen_carry"]=std::isfinite(a.right)?Value(pricew*b.wtheta*a.right):Value();v["w_maturity_derivative_left"]=b.wtheta*a.left;v["w_maturity_derivative_right"]=std::isfinite(a.right)?Value(b.wtheta*a.right):Value();
    v["greek_convention"]="frozen_surface holds SSVI parameters/ATM term curve fixed while k=log(K/F) moves; fixed_black_vol holds local implied volatility fixed. Carry/discount frozen, no recalibration or spot/rate dynamics implied.";return v;
}
inline Value ssvi_surface(const Value& p) {
    keys(p,{"surface","queries"},"ssvi_surface parameter");Surface s=read_surface(p.at("surface"));const auto& queries=p.at("queries");require(queries.kind==Value::Array&&!queries.a.empty()&&queries.a.size()<=4096,"queries must contain 1 to 4096 evaluations");Value rows=Value::array();for(const auto& q:queries.a)rows.a.push_back(evaluate(s,read_query(q)));Value out=Value::object();out["model"]="modified_power_law_ssvi";out["surface"]=surface_json(s);out["certificate"]=certificate(s);out["evaluations"]=rows;out["warnings"]=Value::array();if(s.eta==0)out["warnings"].a.emplace_back("eta=0 gives a strike-flat surface; rho and gamma are unidentified.");return out;
}

struct Quote {Query q;double bid,ask,mid,scale;bool holdout,whole;std::string id;Value input;size_t node=0;};
inline std::vector<Quote> read_quotes(const Value& p,Vec& train_times) {
    const auto& rows=p.at("quotes");require(rows.kind==Value::Array&&rows.a.size()>=8&&rows.a.size()<=1000,"SSVI calibration requires 8 to 1000 quotes");Vec held=p.has("holdout_expiries")?vector(p.at("holdout_expiries"),"holdout_expiries",0,32):Vec{};for(double t:held)require(t>0&&t<=100,"holdout_expiries must lie in (0,100]");
    std::set<double> holdtimes(held.begin(),held.end());require(holdtimes.size()==held.size(),"holdout_expiries must be unique");std::set<double> observed;std::map<double,std::pair<double,double>> carry;std::map<double,std::set<double>> trainstrikes;std::set<std::string> ids;std::vector<Quote> quotes;double floor=number(p,"price_floor",1e-5);require(floor>0&&floor<=1e6,"price_floor must be in (0,1e6]");
    for(size_t i=0;i<rows.a.size();++i){const auto& v=rows.a[i];keys(v,{"maturity","forward","discount_factor","strike","bid","ask","option","holdout","id"},"quote");Value query=v;query.o.erase("bid");query.o.erase("ask");query.o.erase("holdout");query.o.erase("id");Query q=read_query(query);require(q.t>0&&q.t<=100,"calibration quote maturity must lie in (0,100]");double bid=required_number(v,"bid"),ask=required_number(v,"ask"),lower=q.df*std::max((q.call?1.:-1.)*(q.f-q.strike),0.),upper=q.df*(q.call?q.f:q.strike);
        require(bid>=0&&ask>=bid&&ask>0,"quote requires nonnegative uncrossed two-sided bid/ask");require(ask>=lower-1e-10&&bid<upper,"quote bid/ask does not intersect European no-arbitrage bounds");double mid=(bid+ask)/2;require(mid>=lower-1e-10&&mid<upper,"quote midpoint must lie within European no-arbitrage bounds");
        if(carry.count(q.t)){auto [f,df]=carry[q.t];require(std::abs(q.f-f)<=1e-10*std::max(1.,std::abs(f))&&std::abs(q.df-df)<=1e-10*std::max(1.,std::abs(df)),"all quotes at an expiry require consistent explicit forward/discount_factor");}else carry[q.t]={q.f,q.df};
        observed.insert(q.t);bool flag=boolean(v,"holdout",false),whole=holdtimes.count(q.t)>0,holdout=whole||flag;std::string id=string(v,"id",std::to_string(i));require(!id.empty()&&ids.insert(id).second,"quote ids must be nonempty and unique");quotes.push_back({q,bid,ask,mid,std::max((ask-bid)/2,floor),holdout,whole,id,v,0});if(!holdout)trainstrikes[q.t].insert(q.strike);
    }
    for(double t:holdtimes)require(observed.count(t)>0,"holdout_expiries contains an unobserved maturity");require(trainstrikes.size()>=2&&trainstrikes.size()<=32,"SSVI calibration requires 2 to 32 training expiries");for(const auto& [t,strikes]:trainstrikes){require(strikes.size()>=3,"each training expiry needs at least three distinct training strikes");train_times.push_back(t);}size_t training=0;for(auto& q:quotes)if(!q.holdout){q.node=static_cast<size_t>(std::lower_bound(train_times.begin(),train_times.end(),q.q.t)-train_times.begin());++training;}require(training>train_times.size()+3,"more training quotes than 3 shape plus ATM-node parameters are required");return quotes;
}
inline double quote_iv(const Quote& q) {
    double lo=0,hi=1;auto price=[&](double vol){return black_price(q.q.f,q.q.strike,q.q.df,vol*vol*q.q.t,q.q.call);};while(price(hi)<q.mid&&hi<32)hi*=2;require(price(hi)>=q.mid-1e-10,"training midpoint implied volatility cannot be bracketed below 32");for(int i=0;i<70;++i){double m=(lo+hi)/2;if(price(m)>q.mid)hi=m;else lo=m;}return(lo+hi)/2;
}
inline Surface decode(const Vec& x,const Vec& times,const std::string& extrapolation) {
    Surface s;s.rho=-.999+1.998*x[0];s.gamma=.5*x[2];s.eta=x[1]*(1-1e-8)*eta_cap(s.rho,s.gamma);s.t=times;s.extrapolation=extrapolation;double theta=0;
    for(size_t j=0;j<times.size();++j){theta+=std::exp(std::log(1e-8)+x[3+j]*std::log(4/1e-8));s.theta.push_back(theta);}return s;
}
inline Value metrics(const std::vector<Quote>& quotes,const Vec& prices,const std::string& role) {
    int count=0,inside=0;double ss=0,weighted=0,maxerror=0;
    for(size_t i=0;i<quotes.size();++i){const auto& q=quotes[i];bool select=role=="training"?!q.holdout:role=="holdout"?q.holdout:role=="whole_expiry_holdout"?q.whole:(q.holdout&&!q.whole);if(!select)continue;++count;double e=prices[i]-q.mid,r=e/q.scale;ss+=e*e;weighted+=r*r;maxerror=std::max(maxerror,std::abs(r));inside+=prices[i]>=q.bid-1e-10&&prices[i]<=q.ask+1e-10;}
    Value v=Value::object();v["count"]=count;v["price_rmse"]=count?Value(std::sqrt(ss/count)):Value();v["spread_rmse"]=count?Value(std::sqrt(weighted/count)):Value();v["max_spread_residual"]=count?Value(maxerror):Value();v["within_bid_ask_fraction"]=count?Value(static_cast<double>(inside)/count):Value();return v;
}
inline Value conditioning(const Matrix& j) {
    size_t n=j[0].size();Vec norm(n,0);for(const auto& row:j)for(size_t k=0;k<n;++k)norm[k]+=row[k]*row[k];for(double& v:norm)v=std::sqrt(v);Matrix gram(n,Vec(n));for(const auto& row:j)for(size_t k=0;k<n;++k)for(size_t l=0;l<n;++l)if(norm[k]>1e-16&&norm[l]>1e-16)gram[k][l]+=(row[k]/norm[k])*(row[l]/norm[l]);
    for(int sweep=0;sweep<40;++sweep){double off=0;for(size_t p=0;p<n;++p)for(size_t q=p+1;q<n;++q){double v=gram[p][q];off=std::max(off,std::abs(v));if(std::abs(v)<1e-14)continue;double tau=(gram[q][q]-gram[p][p])/(2*v),t=(tau>=0?1.:-1.)/(std::abs(tau)+std::hypot(1.,tau)),c=1/std::sqrt(1+t*t),s=t*c,ap=gram[p][p],aq=gram[q][q];for(size_t k=0;k<n;++k)if(k!=p&&k!=q){double a=gram[k][p],b=gram[k][q];gram[k][p]=gram[p][k]=c*a-s*b;gram[k][q]=gram[q][k]=s*a+c*b;}gram[p][p]=c*c*ap-2*s*c*v+s*s*aq;gram[q][q]=s*s*ap+2*s*c*v+c*c*aq;gram[p][q]=gram[q][p]=0;}if(off<1e-12)break;}
    Vec eig;for(size_t k=0;k<n;++k)eig.push_back(std::max(gram[k][k],0.));std::sort(eig.begin(),eig.end());double largest=eig.back();int rank=0;for(double e:eig)rank+=e>std::max(1e-10*largest,1e-12);Value out=Value::object();out["available"]=true;out["rank"]=rank;out["parameter_count"]=static_cast<double>(n);out["column_norms"]=norm;out["normalized_gram_eigenvalues"]=eig;out["condition_estimate"]=rank==static_cast<int>(n)?Value(std::sqrt(largest/eig.front())):Value();out["weakly_identified"]=rank<static_cast<int>(n)||(rank==static_cast<int>(n)&&std::sqrt(largest/eig.front())>1e6);out["scope"]="Local finite-difference Jacobian of training spread residuals in bounded optimizer coordinates; columns normalized before rank/conditioning. Not parameter confidence intervals or proof of uniqueness.";return out;
}
inline Value ssvi_calibrate(const Value& p) {
    keys(p,{"quotes","holdout_expiries","extrapolation","max_iterations","starts","tolerance","price_floor","max_train_spread_rmse","min_train_within_bid_ask_fraction","max_holdout_spread_rmse","min_holdout_within_bid_ask_fraction","max_evaluations"},"ssvi_calibrate parameter");Vec times;auto quotes=read_quotes(p,times);std::string extrap=string(p,"extrapolation","none");require(extrap=="none"||extrap=="flat_forward_variance","extrapolation must be none or flat_forward_variance");for(const auto& q:quotes)require(extrap!="none"||q.q.t<=times.back(),"held-out expiry above training domain requires explicit flat_forward_variance extrapolation");
    int iterations=integer(p,"max_iterations",100,1,400),starts=integer(p,"starts",4,1,12),maxeval=integer(p,"max_evaluations",20000,50,100000);double tol=number(p,"tolerance",1e-6),maxtrain=number(p,"max_train_spread_rmse",1),mintrain=number(p,"min_train_within_bid_ask_fraction",.8),maxhold=number(p,"max_holdout_spread_rmse",maxtrain),minhold=number(p,"min_holdout_within_bid_ask_fraction",mintrain);require(tol>=1e-10&&tol<=1e-2,"tolerance must lie in [1e-10,1e-2]");require(maxtrain>0&&maxhold>0&&mintrain>=0&&mintrain<=1&&minhold>=0&&minhold<=1,"fit thresholds must have positive RMSE limits and fractions in [0,1]");
    // Neither held-out strikes nor held-out expiries contribute to nodes, seeds,
    // residuals, or parameter coordinates. Only training targets initialize theta.
    Vec theta(times.size(),0),closest(times.size(),1e100);for(const auto& q:quotes)if(!q.holdout&&std::abs(q.q.k)<closest[q.node]){double vol=quote_iv(q);theta[q.node]=std::clamp(vol*vol*q.q.t,1e-7,3.5);closest[q.node]=std::abs(q.q.k);}for(size_t j=1;j<theta.size();++j)theta[j]=std::max(theta[j],theta[j-1]+1e-7);
    Vec seed(3+times.size(),.5);for(size_t j=0;j<times.size();++j){double delta=theta[j]-(j?theta[j-1]:0);seed[3+j]=std::clamp(std::log(std::max(delta,1e-8)/1e-8)/std::log(4/1e-8),0.,1.);}
    int evaluations=0;bool budget=false;auto residual=[&](const Vec& x){if(evaluations>=maxeval){budget=true;throw std::invalid_argument("surface objective evaluation budget exhausted");}++evaluations;Surface s=decode(x,times,extrap);Vec r;for(const auto& q:quotes)if(!q.holdout){double w=smile(s,s.theta[q.node],q.q.k).w;r.push_back((black_price(q.q.f,q.q.strike,q.q.df,w,q.q.call)-q.mid)/q.scale);}return r;};
    ql_calibration::Fit best;Value attempts=Value::array();bool have=false;for(int j=0;j<starts;++j){if(evaluations>=maxeval)break;Vec x=seed;static const double rhos[]={-.4,.2,-.7,.6,0.,-.2,.8,-.8};double rho=rhos[j%8],gamma=(j%3==0?.25:j%3==1?.1:.45),eta=.6;
        x[0]=(rho+.999)/1.998;x[1]=std::clamp(eta/((1-1e-8)*eta_cap(rho,gamma)),0.,1.);x[2]=2*gamma;auto f=ql_calibration::optimize(x,residual,iterations,tol);Value a=Value::object();a["start"]=j;a["converged"]=f.converged;a["reason"]=budget?"evaluation_budget":f.reason;a["iterations"]=f.iterations;a["objective"]=f.cost;attempts.a.push_back(a);if(!have||f.cost<best.cost){best=f;have=true;}if(budget)break;}
    require(have&&best.x.size()==seed.size()&&std::isfinite(best.cost)&&best.cost<1e99,"no valid SSVI calibration candidate");Surface fitted=decode(best.x,times,extrap);validate(fitted);Vec prices;for(const auto& q:quotes){double w=smile(fitted,term(fitted,q.q.t).theta,q.q.k).w;prices.push_back(black_price(q.q.f,q.q.strike,q.q.df,w,q.q.call));}
    Value diagnostics=Value::object();diagnostics["available"]=false;diagnostics["reason"]="insufficient evaluation budget for final training Jacobian";if(evaluations+static_cast<int>(2*seed.size())<=maxeval){int local=0;diagnostics=conditioning(ql_calibration::jacobian(best.x,best.r,residual,local));}
    Value train=metrics(quotes,prices,"training"),hold=metrics(quotes,prices,"holdout"),strikehold=metrics(quotes,prices,"strike_holdout"),expiryhold=metrics(quotes,prices,"whole_expiry_holdout");auto gate=[](const Value& m,double limit,double fraction){return m.at("count").n==0||(m.at("spread_rmse").n<=limit&&m.at("within_bid_ask_fraction").n+1e-12>=fraction);};bool trainpass=gate(train,maxtrain,mintrain),holdpass=gate(hold,maxhold,minhold)&&gate(strikehold,maxhold,minhold)&&gate(expiryhold,maxhold,minhold),converged=best.converged&&!budget,accepted=converged&&trainpass&&holdpass;
    Value rows=Value::array();for(size_t i=0;i<quotes.size();++i){const auto& q=quotes[i];Value v=Value::object();v["input"]=q.input;v["id"]=q.id;v["role"]=q.whole?"whole_expiry_holdout":q.holdout?"strike_holdout":"training";v["model_price"]=prices[i];v["midpoint"]=q.mid;v["spread_residual"]=(prices[i]-q.mid)/q.scale;v["within_bid_ask"]=prices[i]>=q.bid-1e-10&&prices[i]<=q.ask+1e-10;v["implied_volatility"]=std::sqrt(smile(fitted,term(fitted,q.q.t).theta,q.q.k).w/q.q.t);rows.a.push_back(v);}
    Value fit=Value::object();fit["training"]=train;fit["holdout"]=hold;fit["strike_holdout"]=strikehold;fit["whole_expiry_holdout"]=expiryhold;fit["training_passed"]=trainpass;fit["holdout_passed"]=holdpass;fit["converged"]=converged;fit["accepted"]=accepted;fit["reason"]=budget?"evaluation_budget":best.reason;fit["objective"]=best.cost;fit["objective_evaluations"]=evaluations;fit["max_evaluations"]=maxeval;fit["iterations"]=best.iterations;fit["parameter_count"]=static_cast<double>(seed.size());fit["attempts"]=attempts;fit["conditioning"]=diagnostics;fit["training_only_construction"]=true;fit["loss"]="sum of squared training midpoint errors scaled by max(half bid/ask spread,price_floor); no held-out targets used for nodes, seeds, or optimization";
    Value thresholds=Value::object();thresholds["max_train_spread_rmse"]=maxtrain;thresholds["min_train_within_bid_ask_fraction"]=mintrain;thresholds["max_holdout_spread_rmse"]=maxhold;thresholds["min_holdout_within_bid_ask_fraction"]=minhold;fit["thresholds"]=thresholds;
    Value out=Value::object();out["model"]="modified_power_law_ssvi";out["accepted"]=accepted;out["converged"]=converged;out["surface"]=surface_json(fitted);out["certificate"]=certificate(fitted);out["fit"]=fit;out["quote_fits"]=rows;out["warnings"]=Value::array();out["warnings"].a.emplace_back("Bounded local multistart calibration does not prove parameter uniqueness. A certified family need not fit arbitrary input quote bands.");if(hold.at("count").n==0)out["warnings"].a.emplace_back("No held-out quotes were supplied; acceptance is training fit only and does not establish holdout validation.");if(!accepted)out["warnings"].a.emplace_back("Calibration rejected for downstream approved use: inspect convergence and training/holdout gates.");if(fitted.eta<1e-7||(diagnostics.has("weakly_identified")&&diagnostics.at("weakly_identified").b))out["warnings"].a.emplace_back("Local training Jacobian indicates weak parameter identification; inspect conditioning before interpreting rho/eta/gamma separately.");return out;
}
}
