#ifdef _WIN32
#ifndef _CRT_SECURE_NO_WARNINGS
#define _CRT_SECURE_NO_WARNINGS
#endif
#ifndef NOMINMAX
#define NOMINMAX
#endif
#ifndef WIN32_LEAN_AND_MEAN
#define WIN32_LEAN_AND_MEAN
#endif
#define boolean win32_rpc_boolean
#include <windows.h>
#include <d3d11.h>
#include <dxgi.h>
#include <d3dcompiler.h>
#include <wrl/client.h>
#undef boolean
#undef small
#undef near
#undef far
#endif
#include <algorithm>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <iomanip>
#include <iostream>
#include <limits>
#include <map>
#include <numeric>
#include <random>
#include <sstream>
#include <stdexcept>
#include <string>
#include <vector>

// A small strict JSON transport, kept independent of the numerical library.
namespace json {
struct Value {
    enum Kind { Null, Number, String, Bool, Array, Object } kind = Null;
    double n = 0; std::string s; bool b = false;
    std::vector<Value> a; std::map<std::string, Value> o;
    Value() = default;
    Value(double x):kind(Number),n(x) { if(!std::isfinite(x)) throw std::invalid_argument("non-finite numerical result; rescale inputs or revise model parameters"); }
    Value(int x):Value(static_cast<double>(x)) {}
    Value(bool x):kind(Bool),b(x) {}
    Value(std::string x):kind(String),s(std::move(x)) {}
    Value(const char* x):Value(std::string(x)) {}
    Value(std::vector<double> xs):kind(Array) { for(double x: xs) a.emplace_back(x); }
    static Value object() { Value v; v.kind=Object; return v; }
    static Value array() { Value v; v.kind=Array; return v; }
    Value& operator[](const std::string& key) { if(kind!=Object) throw std::runtime_error("JSON object expected"); return o[key]; }
    const Value& at(const std::string& key) const { auto it=o.find(key); if(kind!=Object || it==o.end()) throw std::invalid_argument("missing parameter: "+key); return it->second; }
    bool has(const std::string& key) const { return kind==Object && o.count(key); }
};
std::string escape(const std::string& s) {
    std::ostringstream out; out << '"';
    for(unsigned char c:s) {
        if(c=='"') out << "\\\""; else if(c=='\\') out << "\\\\";
        else if(c=='\n') out << "\\n"; else if(c=='\r') out << "\\r";
        else if(c=='\t') out << "\\t"; else if(c<32) out << "\\u" << std::hex << std::setw(4) << std::setfill('0') << int(c) << std::dec;
        else out << c;
    }
    out << '"'; return out.str();
}
std::string dump(const Value& v) {
    std::ostringstream out; out << std::setprecision(17);
    switch(v.kind) {
    case Value::Null: return "null";
    case Value::Number: if(!std::isfinite(v.n)) return "null"; out<<v.n; break;
    case Value::String: return escape(v.s);
    case Value::Bool: return v.b?"true":"false";
    case Value::Array: out<<'['; for(size_t i=0;i<v.a.size();++i) { if(i)out<<',';out<<dump(v.a[i]); } out<<']'; break;
    case Value::Object: out<<'{'; {bool first=true;for(const auto& [k,x]:v.o) {if(!first)out<<',';first=false;out<<escape(k)<<':'<<dump(x);}} out<<'}';break;
    } return out.str();
}
struct Parser {
    const std::string& input; size_t p=0, depth=0;
    void ws() {while(p<input.size() && (input[p]==' '||input[p]=='\n'||input[p]=='\r'||input[p]=='\t'))++p;}
    [[noreturn]] void error() {throw std::invalid_argument("invalid JSON at byte "+std::to_string(p));}
    bool eat(char c) {ws();if(p<input.size() && input[p]==c){++p;return true;}return false;}
    std::string str() {
        if(!eat('"'))error(); std::string s;
        while(p<input.size()) {
            unsigned char c=input[p++];if(c=='"')return s;if(c<32)error();
            if(c!='\\'){s+=char(c);continue;} if(p>=input.size())error();
            char e=input[p++];switch(e) {
            case '"':s+='"';break;case '\\':s+='\\';break;case '/':s+='/';break;
            case 'n':s+='\n';break;case 'r':s+='\r';break;case 't':s+='\t';break;case 'b':s+='\b';break;case 'f':s+='\f';break;
            case 'u': {
                unsigned int cp=0;for(int i=0;i<4;++i){if(p>=input.size())error();char h=input[p++];cp*=16;if(h>='0'&&h<='9')cp+=h-'0';else if(h>='a'&&h<='f')cp+=h-'a'+10;else if(h>='A'&&h<='F')cp+=h-'A'+10;else error();}
                if(cp>=0xd800 && cp<=0xdfff)error();
                if(cp<128)s+=char(cp);else if(cp<2048){s+=char(0xc0|(cp>>6));s+=char(0x80|(cp&63));}else{s+=char(0xe0|(cp>>12));s+=char(0x80|((cp>>6)&63));s+=char(0x80|(cp&63));}break;
            }default:error();}
        }error();
    }
    Value value() {
        ws();if(++depth>64)error();if(p>=input.size())error();Value v;char c=input[p];
        if(c=='{') {++p;v=Value::object();if(!eat('}')) {do {auto k=str();if(!eat(':'))error();if(v.o.count(k))error();v.o[k]=value();}while(eat(','));if(!eat('}'))error();}}
        else if(c=='['){++p;v=Value::array();if(!eat(']')){do{v.a.push_back(value());}while(eat(','));if(!eat(']'))error();}}
        else if(c=='"') v=Value(str());
        else if(input.compare(p,4,"true")==0){p+=4;v=Value(true);}
        else if(input.compare(p,5,"false")==0){p+=5;v=Value(false);}
        else if(input.compare(p,4,"null")==0)p+=4;
        else {
            size_t start=p;if(input[p]=='-')++p;if(p>=input.size())error();
            if(input[p]=='0')++p;else {if(input[p]<'1'||input[p]>'9')error();while(p<input.size()&&input[p]>='0'&&input[p]<='9')++p;}
            if(p<input.size()&&input[p]=='.'){++p;size_t d=p;while(p<input.size()&&input[p]>='0'&&input[p]<='9')++p;if(d==p)error();}
            if(p<input.size()&&(input[p]=='e'||input[p]=='E')){++p;if(p<input.size()&&(input[p]=='+'||input[p]=='-'))++p;size_t d=p;while(p<input.size()&&input[p]>='0'&&input[p]<='9')++p;if(d==p)error();}
            v=Value(std::stod(input.substr(start,p-start)));if(!std::isfinite(v.n))error();
        }--depth;return v;
    }
    Value parse(){auto v=value();ws();if(p!=input.size())error();return v;}
};
}

using json::Value;
using Vec=std::vector<double>;
using Matrix=std::vector<Vec>;
void require(bool yes,const std::string& text) {if(!yes)throw std::invalid_argument(text);}
double number(const Value& p,const std::string& key,double def) {
    if(!p.has(key))return def;auto& v=p.at(key);require(v.kind==Value::Number && std::isfinite(v.n),key+" must be a finite number");return v.n;
}
int integer(const Value& p,const std::string& key,int def,int min,int max) {
    double v=number(p,key,def);require(v>=min && v<=max && v==std::floor(v),key+" must be an integer in ["+std::to_string(min)+", "+std::to_string(max)+"]");return static_cast<int>(v);
}
std::string string(const Value& p,const std::string& key,const std::string& def) {if(!p.has(key))return def;require(p.at(key).kind==Value::String,key+" must be a string");return p.at(key).s;}
bool boolean(const Value& p,const std::string& key,bool def){if(!p.has(key))return def;require(p.at(key).kind==Value::Bool,key+" must be boolean");return p.at(key).b;}
Vec vector(const Value& v,const std::string& name,size_t minimum=1,size_t maximum=1000000) {
    require(v.kind==Value::Array && v.a.size()>=minimum && v.a.size()<=maximum,name+" has invalid length");Vec x;
    for(auto& n:v.a){require(n.kind==Value::Number&&std::isfinite(n.n),name+" requires finite numbers");x.push_back(n.n);}return x;
}
double mean(const Vec& x){return std::accumulate(x.begin(),x.end(),0.0)/static_cast<double>(x.size());}
double variance(const Vec& x){double m=mean(x),v=0;for(double z:x)v+=(z-m)*(z-m);return v/static_cast<double>(x.size()-1);}
double dot(const Vec& a,const Vec& b){return std::inner_product(a.begin(),a.end(),b.begin(),0.0);}
Vec matvec(const Matrix& a,const Vec& b){Vec y;for(auto& row:a)y.push_back(dot(row,b));return y;}
double cdf(double x){return .5*std::erfc(-x/std::sqrt(2.0));}
double density(double x){return std::exp(-x*x/2)/std::sqrt(2*3.14159265358979323846);}

struct Option {
    double s,k,r,q,v,t;bool call;
    explicit Option(const Value& p):s(number(p,"spot",100)),k(number(p,"strike",100)),r(number(p,"rate",.05)),q(number(p,"dividend",0)),v(number(p,"volatility",.2)),t(number(p,"maturity",1)),call(string(p,"option","call")=="call") {
        require(s>0&&k>0&&v>=0&&t>=0,"spot/strike must be positive; volatility/maturity nonnegative");
        auto kind=string(p,"option","call");require(kind=="call"||kind=="put","option must be call or put");
        require(std::abs(r*t)<500 && std::abs(q*t)<500 && v*std::sqrt(t)<100,"option parameters outside stable numerical range");
    }
    double payoff(double stock)const {return std::max((call?1.:-1.)*(stock-k),0.);}
};
double bs_price(const Option& o) {
    if(o.t==0)return o.payoff(o.s);
    double a=o.s*std::exp(-o.q*o.t),b=o.k*std::exp(-o.r*o.t);
    if(o.v==0)return std::max((o.call?1.:-1.)*(a-b),0.);
    double d1=(std::log(o.s/o.k)+(o.r-o.q+.5*o.v*o.v)*o.t)/(o.v*std::sqrt(o.t)),d2=d1-o.v*std::sqrt(o.t);
    return o.call?a*cdf(d1)-b*cdf(d2):b*cdf(-d2)-a*cdf(-d1);
}
Value pricing(const Value& p) {
    Option o(p);Value z=Value::object();z["price"]=bs_price(o);z["model"]="Black-Scholes-Merton";
    z["greek_units"]="vega/rho per unit (1.0) change; theta per calendar year";
    if(o.t==0||o.v==0){z["delta"]=Value();z["gamma"]=Value();z["vega"]=Value();z["theta"]=Value();z["rho"]=Value();z["note"]="Greeks omitted at expiry or zero volatility; price is exact limiting payoff.";return z;}
    double rt=std::sqrt(o.t),dq=std::exp(-o.q*o.t),dr=std::exp(-o.r*o.t),d1=(std::log(o.s/o.k)+(o.r-o.q+.5*o.v*o.v)*o.t)/(o.v*rt),d2=d1-o.v*rt,sgn=o.call?1.:-1.;
    z["delta"]=sgn*dq*cdf(sgn*d1);z["gamma"]=dq*density(d1)/(o.s*o.v*rt);z["vega"]=o.s*dq*density(d1)*rt;
    z["theta"]=-o.s*dq*density(d1)*o.v/(2*rt)-sgn*o.r*o.k*dr*cdf(sgn*d2)+sgn*o.q*o.s*dq*cdf(sgn*d1);
    z["rho"]=sgn*o.k*o.t*dr*cdf(sgn*d2);return z;
}
Value implied_vol(const Value& p) {
    Option o(p);double price=number(p,"price",-1);require(o.t>0,"implied volatility requires positive maturity");
    double lower=std::max((o.call?1.:-1.)*(o.s*std::exp(-o.q*o.t)-o.k*std::exp(-o.r*o.t)),0.),upper=o.call?o.s*std::exp(-o.q*o.t):o.k*std::exp(-o.r*o.t);
    require(price>=lower-1e-10 && price<upper,"price outside European no-arbitrage bounds");
    Value z=Value::object();z["lower_bound"]=lower;z["upper_bound"]=upper;
    if(std::abs(price-lower)<1e-10){z["volatility"]=0.;z["iterations"]=0;return z;}
    double lo=0,hi=1;while(hi<32){o.v=hi;if(bs_price(o)>=price)break;hi*=2;}
    o.v=hi;require(bs_price(o)>=price,"could not bracket implied volatility within numerical range");
    int it=0;for(;it<150;++it){o.v=(lo+hi)/2;double x=bs_price(o);if(std::abs(x-price)<1e-11)break;if(x<price)lo=o.v;else hi=o.v;}
    z["volatility"]=o.v;z["iterations"]=it+1;z["repriced"]=bs_price(o);return z;
}
Value binomial(const Value& p) {
    Option o(p);int n=integer(p,"steps",500,1,5000);bool american=boolean(p,"american",true);Value z=Value::object();z["model"]="Cox-Ross-Rubinstein";z["steps"]=n;z["american"]=american;
    if(o.t==0){z["price"]=o.payoff(o.s);return z;}
    double dt=o.t/n,disc=std::exp(-o.r*dt);
    if(o.v==0){double val=o.payoff(o.s*std::exp((o.r-o.q)*o.t));for(int i=n-1;i>=0;--i){val*=disc;if(american)val=std::max(val,o.payoff(o.s*std::exp((o.r-o.q)*dt*i)));}z["price"]=val;return z;}
    double u=std::exp(o.v*std::sqrt(dt)),d=1/u,prob=(std::exp((o.r-o.q)*dt)-d)/(u-d);
    require(prob>=0 && prob<=1,"CRR probability outside [0,1]; increase steps or revise model parameters");
    require(n*std::log(u)<600,"tree exceeds stable stock-price range");Vec values(static_cast<size_t>(n)+1);
    for(int j=0;j<=n;++j)values[j]=o.payoff(o.s*std::exp((2*j-n)*std::log(u)));
    for(int i=n-1;i>=0;--i)for(int j=0;j<=i;++j){values[j]=disc*(prob*values[j+1]+(1-prob)*values[j]);if(american)values[j]=std::max(values[j],o.payoff(o.s*std::exp((2*j-i)*std::log(u))));}
    z["price"]=values[0];return z;
}
Value monte_carlo(const Value& p) {
    Option o(p);int paths=integer(p,"paths",100000,100,2000000),seed=integer(p,"seed",42,0,2147483647);require(paths%2==0,"paths must be even for antithetic sampling");
    std::mt19937_64 rng(static_cast<uint64_t>(seed));std::normal_distribution<double> normal;double avg=0,m2=0,drift=(o.r-o.q-.5*o.v*o.v)*o.t,diff=o.v*std::sqrt(o.t),disc=std::exp(-o.r*o.t);int pairs=paths/2;
    require(std::abs(drift)+12*diff<600,"Monte Carlo parameters exceed stable range");
    for(int i=1;i<=pairs;++i){double e=normal(rng),pay=.5*disc*(o.payoff(o.s*std::exp(drift+diff*e))+o.payoff(o.s*std::exp(drift-diff*e)));double delta=pay-avg;avg+=delta/i;m2+=delta*(pay-avg);}
    double se=std::sqrt((m2/(pairs-1))/pairs);Value z=Value::object();z["price"]=avg;z["standard_error"]=se;z["ci95"]=Vec{avg-1.959963984540054*se,avg+1.959963984540054*se};z["paths"]=paths;z["independent_pairs"]=pairs;z["seed"]=seed;z["analytic_price"]=bs_price(o);z["model"]="GBM exact terminal sampling, antithetic pairs";return z;
}
Value risk(const Value& p) {
    Vec r=vector(p.at("returns"),"returns",2);for(double x:r)require(x>=-1,"simple returns must be >= -1");
    double conf=number(p,"confidence",.95),ppy=number(p,"periods_per_year",252);require(conf>0&&conf<1,"confidence must lie strictly between 0 and 1");require(ppy>0&&ppy<=1000000,"periods_per_year out of range");
    double avg=mean(r),vol=std::sqrt(variance(r)),equity=1,peak=1,mdd=0;Vec losses;losses.reserve(r.size());
    for(double x:r){equity*=1+x;peak=std::max(peak,equity);mdd=std::min(mdd,equity/peak-1);losses.push_back(-x);require(std::isfinite(equity),"return compounding overflow");}
    std::sort(losses.begin(),losses.end());size_t idx=static_cast<size_t>(std::ceil(conf*r.size()))-1;double var=losses[idx];
    // ES is the mean of the worst (1-c)*n observations with fractional boundary mass.
    double mass=(1-conf)*r.size(),sum=0,remaining=mass;for(size_t i=losses.size();i>0 && remaining>0;--i){double take=std::min(1.,remaining);sum+=take*losses[i-1];remaining-=take;}
    Value z=Value::object();z["observations"]=static_cast<double>(r.size());z["mean_return"]=avg;z["annualized_mean"]=avg*ppy;z["annualized_volatility"]=vol*std::sqrt(ppy);z["sharpe_zero_rf"]=vol>0?Value(avg/vol*std::sqrt(ppy)):Value();
    z["historical_var"]=var;z["historical_expected_shortfall"]=sum/mass;z["confidence"]=conf;z["total_return"]=equity-1;z["max_drawdown"]=mdd;z["tail_units"]="one-period loss fraction; negative loss denotes gain";z["quantile_method"]="inverse empirical CDF; ES integrates fractional tail mass";return z;
}
Vec simplex(Vec y) {
    Vec u=y;std::sort(u.begin(),u.end(),std::greater<double>());double sum=0,theta=0;
    for(size_t j=0;j<u.size();++j){sum+=u[j];double t=(sum-1)/(j+1);if(u[j]>t)theta=t;}
    for(double& x:y)x=std::max(x-theta,0.);return y;
}
Value portfolio(const Value& p) {
    const auto& rows=p.at("returns");require(rows.kind==Value::Array && rows.a.size()>=3 && rows.a.size()<=100000,"returns needs at least 3 time rows");Matrix data;size_t n=0;
    for(auto& row:rows.a){Vec x=vector(row,"returns row",1,100);if(n==0)n=x.size();require(x.size()==n,"returns matrix must be rectangular");for(double y:x)require(y>=-1,"simple returns must be >= -1");data.push_back(std::move(x));}
    double shrink=number(p,"shrinkage",.1),ppy=number(p,"periods_per_year",252);require(shrink>=0&&shrink<=1,"shrinkage must lie in [0,1]");require(ppy>0&&ppy<=1000000,"periods_per_year out of range");
    Vec means(n,0);for(auto& row:data)for(size_t j=0;j<n;++j)means[j]+=row[j]/data.size();Matrix cov(n,Vec(n,0));
    for(auto& row:data)for(size_t i=0;i<n;++i)for(size_t j=0;j<n;++j)cov[i][j]+=(row[i]-means[i])*(row[j]-means[j])/(data.size()-1);
    double trace=0;for(size_t i=0;i<n;++i)trace+=cov[i][i];require(trace>1e-24,"portfolio needs nonzero sample variance");
    for(size_t i=0;i<n;++i)for(size_t j=0;j<n;++j)cov[i][j]=(1-shrink)*cov[i][j]+(i==j?shrink*trace/n:0.);
    std::string method=string(p,"method","minimum_variance");require(method=="minimum_variance"||method=="risk_parity","unknown portfolio method");Vec w(n,1./n);int iter=0;bool converged=false;
    if(method=="minimum_variance") {
        double lipschitz=0;for(auto& row:cov){double sum=0;for(double x:row)sum+=std::abs(x);lipschitz=std::max(lipschitz,sum);}double step=1/lipschitz;
        for(;iter<20000;++iter){auto grad=matvec(cov,w);Vec next=w;for(size_t i=0;i<n;++i)next[i]-=step*grad[i];next=simplex(std::move(next));double diff=0;for(size_t i=0;i<n;++i)diff=std::max(diff,std::abs(next[i]-w[i]));w=std::move(next);if(diff<1e-11){converged=true;break;}}
    } else {
        // Coordinate descent on .5*x'C*x - sum(log(x))/n; normalize x afterwards.
        for(double& x:w)x=1/std::sqrt(trace);
        for(;iter<20000;++iter){double diff=0;for(size_t i=0;i<n;++i){require(cov[i][i]>0,"risk parity requires positive diagonal variance");double b=dot(cov[i],w)-cov[i][i]*w[i],old=w[i],c=1./n;w[i]=b>=0?2*c/(b+std::sqrt(b*b+4*cov[i][i]*c)):(-b+std::sqrt(b*b+4*cov[i][i]*c))/(2*cov[i][i]);diff=std::max(diff,std::abs(w[i]-old)/(1+std::abs(old)));}if(diff<1e-11){converged=true;break;}}
        double total=std::accumulate(w.begin(),w.end(),0.);for(double& x:w)x/=total;
    }
    Vec marginal=matvec(cov,w);double var=dot(w,marginal);require(var>=-1e-12*trace,"portfolio variance became numerically negative");var=std::max(var,0.);Value contrib=Value::array();for(size_t i=0;i<n;++i)contrib.a.push_back(var>1e-24?Value(w[i]*marginal[i]/var):Value());
    Value z=Value::object(),covjson=Value::array();for(auto& row:cov)covjson.a.emplace_back(row);
    z["weights"]=w;z["risk_contributions"]=contrib;z["annualized_volatility"]=std::sqrt(var*ppy);z["annualized_mean"]=dot(w,means)*ppy;z["covariance"]=covjson;z["shrinkage"]=shrink;z["method"]=method;z["converged"]=converged;z["iterations"]=std::min(iter+1,20000);z["constraints"]="long-only, fully invested";if(var<=1e-24)z["note"]="Zero portfolio variance; fractional risk contributions are undefined.";return z;
}
Value backtest(const Value& p) {
    Vec prices=vector(p.at("prices"),"prices",3);for(double x:prices)require(x>0,"prices must be strictly positive");int fast=integer(p,"fast",5,1,100000),slow=integer(p,"slow",20,2,100000);require(fast<slow&&static_cast<size_t>(slow)<prices.size(),"need fast < slow < number of prices");
    double commission=number(p,"commission_bps",1),slippage=number(p,"slippage_bps",1),cash=number(p,"initial_cash",100000);require(commission>=0&&slippage>=0&&commission+slippage<10000,"costs must total less than 10000 bps");require(cash>0,"initial_cash must be positive");
    double cost=(commission+slippage)/10000,position=0,equity=cash,pending=0,fastsum=0,slowsum=0,totalcost=0;Vec returns,equities{cash},positions{0},benchmark{cash};Value trades=Value::array();
    // A close-t signal is executed at close t+1. The held weight earns the preceding close return.
    for(size_t i=0;i<prices.size();++i){fastsum+=prices[i];slowsum+=prices[i];if(i>=static_cast<size_t>(fast))fastsum-=prices[i-fast];if(i>=static_cast<size_t>(slow))slowsum-=prices[i-slow];
        if(i>0){double before=equity;equity*=1+position*(prices[i]/prices[i-1]-1);double turnover=std::abs(pending-position);if(turnover>0){double fee=equity*cost*turnover;equity-=fee;totalcost+=fee;Value trade=Value::object();trade["index"]=static_cast<double>(i);trade["signal_index"]=static_cast<double>(i-1);trade["price"]=prices[i];trade["from_weight"]=position;trade["to_weight"]=pending;trade["cost"]=fee;trades.a.push_back(trade);}position=pending;returns.push_back(equity/before-1);equities.push_back(equity);positions.push_back(position);benchmark.push_back(cash*prices[i]/prices[0]);}
        pending=i+1>=static_cast<size_t>(slow) && fastsum/fast>slowsum/slow?1.:0.;
    }
    Value riskparams=Value::object();riskparams["returns"]=returns;riskparams["confidence"]=number(p,"confidence",.95);riskparams["periods_per_year"]=number(p,"periods_per_year",252);
    Value z=risk(riskparams);z["strategy"]="long/cash moving-average crossover";z["equity_curve"]=equities;z["positions"]=positions;z["returns"]=returns;z["benchmark_curve"]=benchmark;z["trades"]=trades;z["total_cost"]=totalcost;z["final_equity"]=equity;z["execution"]="close-t signal executes close t+1, then earns subsequent returns";z["data_requirements"]="split/dividend-consistent prices, stable universe; delistings and liquidity not inferred";return z;
}
Vec ranks(const Vec& v) {std::vector<size_t> ix(v.size());std::iota(ix.begin(),ix.end(),0);std::stable_sort(ix.begin(),ix.end(),[&](size_t a,size_t b){return v[a]<v[b];});Vec r(v.size());for(size_t i=0;i<ix.size();){size_t j=i+1;while(j<ix.size()&&v[ix[j]]==v[ix[i]])++j;for(size_t k=i;k<j;++k)r[ix[k]]=(i+j-1)/2.;i=j;}return r;}
double correlation(const Vec& x,const Vec& y){double mx=mean(x),my=mean(y),xx=0,yy=0,xy=0;for(size_t i=0;i<x.size();++i){xx+=(x[i]-mx)*(x[i]-mx);yy+=(y[i]-my)*(y[i]-my);xy+=(x[i]-mx)*(y[i]-my);}return xx>0&&yy>0?xy/std::sqrt(xx*yy):std::numeric_limits<double>::quiet_NaN();}
Value factor(const Value& p) {
    Vec x=vector(p.at("x"),"x",3),y=vector(p.at("y"),"y",3);require(x.size()==y.size(),"x/y lengths differ");double mx=mean(x),my=mean(y),xx=0,xy=0,tss=0;
    for(size_t i=0;i<x.size();++i){xx+=(x[i]-mx)*(x[i]-mx);xy+=(x[i]-mx)*(y[i]-my);tss+=(y[i]-my)*(y[i]-my);}require(xx>1e-24,"x has no variance");double beta=xy/xx,alpha=my-beta*mx;Vec residuals;double sse=0;for(size_t i=0;i<x.size();++i){double e=y[i]-alpha-beta*x[i];residuals.push_back(e);sse+=e*e;}
    double se=std::sqrt(sse/(x.size()-2)/xx),pearson=correlation(x,y),spearman=correlation(ranks(x),ranks(y));Value z=Value::object();z["alpha"]=alpha;z["beta"]=beta;z["beta_standard_error_iid"]=se;z["beta_t_iid"]=se>0?Value(beta/se):Value();z["r_squared"]=tss>0?Value(std::max(0.,1-sse/tss)):Value();z["pearson_ic"]=std::isfinite(pearson)?Value(pearson):Value();z["spearman_ic"]=std::isfinite(spearman)?Value(spearman):Value();z["residuals"]=residuals;z["observations"]=static_cast<double>(x.size());z["assumption"]="User aligns x with subsequent y; IID standard errors are not HAC-adjusted.";return z;
}

double normal_quantile(double probability) {
    double lo=-12,hi=12;for(int i=0;i<100;++i){double mid=(lo+hi)/2;if(cdf(mid)<probability)lo=mid;else hi=mid;}return (lo+hi)/2;
}

Value event_study(const Value& p) {
    const auto& input=p.at("abnormal_returns");require(input.kind==Value::Array && input.a.size()>=2 && input.a.size()<=10000,"abnormal_returns requires 2 to 10000 event rows");
    Matrix events;size_t columns=0;
    for(const auto& row:input.a){auto x=vector(row,"event abnormal_returns",1,1000);if(columns==0)columns=x.size();require(x.size()==columns,"event windows must have equal lengths");events.push_back(std::move(x));}
    require(events.size()*columns<=1000000,"event matrix exceeds 1000000 values");
    int event_offset=integer(p,"event_offset",static_cast<int>((columns-1)/2),0,static_cast<int>(columns)-1);double confidence=number(p,"confidence",.95);require(confidence>0&&confidence<1,"confidence must lie strictly between 0 and 1");
    double critical=-normal_quantile((1-confidence)/2);Vec aar,car,aarse,carse,offsets;Value aart=Value::array(),cart=Value::array(),aarci=Value::array(),carci=Value::array();Vec cumulative(events.size(),0);
    for(size_t col=0;col<columns;++col){Vec observations;observations.reserve(events.size());for(size_t i=0;i<events.size();++i){observations.push_back(events[i][col]);cumulative[i]+=events[i][col];}double a=mean(observations),c=mean(cumulative),ase=std::sqrt(variance(observations)/events.size()),cse=std::sqrt(variance(cumulative)/events.size());aar.push_back(a);car.push_back(c);aarse.push_back(ase);carse.push_back(cse);offsets.push_back(static_cast<double>(col)-event_offset);aart.a.push_back(ase>0?Value(a/ase):Value());cart.a.push_back(cse>0?Value(c/cse):Value());aarci.a.emplace_back(Vec{a-critical*ase,a+critical*ase});carci.a.emplace_back(Vec{c-critical*cse,c+critical*cse});}
    Value z=Value::object();z["event_count"]=static_cast<double>(events.size());z["event_offset"]=event_offset;z["offsets"]=offsets;z["aar"]=aar;z["car"]=car;z["aar_standard_errors"]=aarse;z["car_standard_errors"]=carse;z["aar_t_statistics"]=aart;z["car_t_statistics"]=cart;z["aar_confidence_intervals"]=aarci;z["car_confidence_intervals"]=carci;z["confidence"]=confidence;z["interval_method"]="pointwise normal approximation, no multiple-window correction";z["inference_assumption"]="Cross-sectional sample SE assumes independent event rows. Overlapping events/common shocks invalidate IID inference; dependence is not inferred from this matrix.";z["abnormal_return_assumption"]="User supplies ex-ante benchmark-adjusted abnormal returns. CAR is arithmetic cumulative abnormal return from the first window column, not compounded wealth.";return z;
}

struct SmaResult {
    Vec returns,equity,positions;Value trades=Value::array();double total_cost=0;
};
bool sma_signal(const Vec& prefix,size_t index,size_t history_start,int fast,int slow) {
    if(index+1<history_start+static_cast<size_t>(slow))return false;
    return (prefix[index+1]-prefix[index+1-fast])/fast>(prefix[index+1]-prefix[index+1-slow])/slow;
}
SmaResult simulate_fold(const Vec& prices,const Vec& prefix,size_t history_start,size_t begin,size_t end,int fast,int slow,double cost,double initial) {
    require(begin>0&&begin<end&&end<=prices.size(),"invalid simulation interval");
    SmaResult result;double equity=initial,position=0;result.equity.push_back(initial);result.positions.push_back(0);
    for(size_t i=begin;i<end;++i){double previous=equity;equity*=1+position*(prices[i]/prices[i-1]-1);bool last=i+1==end;double target=last?0.:(sma_signal(prefix,i-1,history_start,fast,slow)?1.:0.);double turnover=std::abs(target-position);
        if(turnover>0){double fee=equity*cost*turnover;equity-=fee;result.total_cost+=fee;Value trade=Value::object();trade["index"]=static_cast<double>(i);trade["signal_index"]=last?Value():Value(static_cast<double>(i-1));trade["price"]=prices[i];trade["from_weight"]=position;trade["to_weight"]=target;trade["cost"]=fee;trade["reason"]=last?"fold_liquidation":"prior_close_signal";result.trades.a.push_back(trade);}position=target;result.returns.push_back(equity/previous-1);result.equity.push_back(equity);result.positions.push_back(position);
    }return result;
}
std::vector<int> windows(const Value& p,const std::string& key,const Vec& defaults) {
    Vec vals=p.has(key)?vector(p.at(key),key,1,25):defaults;std::vector<int> result;for(double v:vals){require(v>=1&&v<=100000&&v==std::floor(v),key+" must contain integer windows in [1,100000]");result.push_back(static_cast<int>(v));}std::sort(result.begin(),result.end());result.erase(std::unique(result.begin(),result.end()),result.end());return result;
}
Value walk_forward(const Value& p) {
    Vec prices=vector(p.at("prices"),"prices",6);for(double x:prices)require(x>0,"prices must be strictly positive");int train=integer(p,"train_size",120,3,100000),test=integer(p,"test_size",30,2,100000);require(prices.size()>=static_cast<size_t>(train)+2,"need at least train_size + 2 prices");
    auto fasts=windows(p,"fast_windows",{5,10}),slows=windows(p,"slow_windows",{20,40});std::vector<std::pair<int,int>> candidates;for(int f:fasts)for(int s:slows)if(f<s&&s<train)candidates.emplace_back(f,s);require(!candidates.empty(),"no valid fast < slow < train_size window pairs");require(candidates.size()<=100,"at most 100 valid window pairs are supported");
    size_t fold_count=(prices.size()-train+test-1)/test;require(static_cast<double>(fold_count)*candidates.size()*train<=50000000,"walk-forward training budget exceeds 50 million candidate bars; reduce grid or history");
    double commission=number(p,"commission_bps",1),slippage=number(p,"slippage_bps",1),initial=number(p,"initial_cash",100000),ppy=number(p,"periods_per_year",252);require(commission>=0&&slippage>=0&&commission+slippage<10000,"costs must total less than 10000 bps");require(initial>0,"initial_cash must be positive");require(ppy>0&&ppy<=1000000,"periods_per_year out of range");double cost=(commission+slippage)/10000;
    Vec prefix(1,0);for(double x:prices){prefix.push_back(prefix.back()+x);require(std::isfinite(prefix.back()),"price prefix sum overflow");}Vec all_returns,equity_curve{initial},all_positions{0},indices{static_cast<double>(train-1)};Value folds=Value::array(),trades=Value::array();double equity=initial,totalcost=0;
    for(size_t begin=train;begin<prices.size();begin+=test){size_t end=std::min(begin+test,prices.size()),history=begin-train;double best_score=-std::numeric_limits<double>::infinity();size_t selected=0;bool scored=false;Value train_sharpe;
        for(size_t j=0;j<candidates.size();++j){auto [fast,slow]=candidates[j];auto fitted=simulate_fold(prices,prefix,history,history+1,begin,fast,slow,cost,1);double vol=std::sqrt(variance(fitted.returns));if(vol>1e-15){double score=mean(fitted.returns)/vol*std::sqrt(ppy);if(!scored||score>best_score+1e-12){scored=true;best_score=score;selected=j;train_sharpe=score;}}}
        auto [fast,slow]=candidates[selected];auto out=simulate_fold(prices,prefix,history,begin,end,fast,slow,cost,equity);Value fold=Value::object();fold["fold"]=static_cast<double>(folds.a.size());fold["train_start"]=static_cast<double>(history);fold["train_end"]=static_cast<double>(begin);fold["test_start"]=static_cast<double>(begin);fold["test_end"]=static_cast<double>(end);fold["fast"]=fast;fold["slow"]=slow;fold["train_sharpe_zero_rf"]=train_sharpe;fold["training_score_estimable"]=scored;fold["oos_return"]=out.equity.back()/equity-1;fold["initial_equity"]=equity;fold["final_equity"]=out.equity.back();fold["total_cost"]=out.total_cost;fold["trade_count"]=static_cast<double>(out.trades.a.size());folds.a.push_back(fold);
        all_returns.insert(all_returns.end(),out.returns.begin(),out.returns.end());equity_curve.insert(equity_curve.end(),out.equity.begin()+1,out.equity.end());all_positions.insert(all_positions.end(),out.positions.begin()+1,out.positions.end());for(size_t i=begin;i<end;++i)indices.push_back(static_cast<double>(i));for(auto trade:out.trades.a){trade["fold"]=static_cast<double>(folds.a.size()-1);trades.a.push_back(trade);}totalcost+=out.total_cost;equity=out.equity.back();
    }
    Value rp=Value::object();rp["returns"]=all_returns;rp["periods_per_year"]=ppy;rp["confidence"]=number(p,"confidence",.95);Value z=risk(rp);z["folds"]=folds;z["equity_curve"]=equity_curve;z["positions"]=all_positions;z["price_indices"]=indices;z["returns"]=all_returns;z["trades"]=trades;z["total_cost"]=totalcost;z["initial_cash"]=initial;z["final_equity"]=equity;z["candidate_count"]=static_cast<double>(candidates.size());z["training_objective"]="maximize sample zero-risk-free Sharpe after costs and terminal liquidation, using training observations only; deterministic lexicographic tie break";z["unestimable_score_policy"]="Candidates with zero sample return variance have no Sharpe and are excluded when estimable candidates exist; otherwise choose first valid pair with null train score.";z["execution"]="Each fold starts cash; training-tail warmup is permitted, first OOS trade at first OOS close on preceding-close signal. Every fold liquidates at final test close; costs charged on entry/exit; cash equity carries to next fold.";z["validation_limit"]="Rolling chronological holdout, not nested model selection or proof against repeated research/multiple testing. Test windows do not overlap; terminal folds may be shorter. Adjusted prices and coverage remain user responsibilities.";return z;
}

#include "rates_models.hpp"
#include "statistical_models.hpp"
#include "portfolio_models.hpp"
#include "research_models.hpp"
#include "advanced_pricing.hpp"
#include "time_series_models.hpp"
#include "risk_validation.hpp"
#include "constrained_models.hpp"
#include "protocol_models.hpp"
#include "calibration_models.hpp"
#include "vol_surface_models.hpp"
#include "convex_surface_models.hpp"
#include "overnight_models.hpp"
#include "multicurve_models.hpp"
#include "published_rates.hpp"
#include "paper_models.hpp"
#include "monitoring_models.hpp"
#include "fx_models.hpp"
#include "fx_ledger_models.hpp"
#include "planning_models.hpp"
#include "hardware_runtime.hpp"
#include "engine_accelerators.hpp"
#include "logic_engine.hpp"
#include "talib_wrapper.hpp"
#include "stats_engine.hpp"
#include "ml_engine.hpp"
#include "vision_engine.hpp"
#include "nlp_engine.hpp"

static Value dispatch_request(const Value& request) {
    require(request.kind==Value::Object,"request must be an object");
    auto method=string(request,"method","");
    auto p=request.has("params")?request.at("params"):Value::object();
    require(p.kind==Value::Object,"params must be an object");
    if(method=="pricing")return pricing(p);
    else if(method=="implied_vol")return implied_vol(p);
    else if(method=="binomial")return binomial(p);
    else if(method=="monte_carlo")return monte_carlo(p);
    else if(method=="risk")return risk(p);
    else if(method=="portfolio")return portfolio(p);
    else if(method=="backtest")return backtest(p);
    else if(method=="factor")return factor(p);
    else if(method=="event_study")return event_study(p);
    else if(method=="walk_forward")return walk_forward(p);
    else if(method=="rates_curve")return ql_rates::rates_curve(p);
    else if(method=="bond")return ql_rates::bond(p);
    else if(method=="swap")return ql_rates::swap(p);
    else if(method=="option_models")return ql_rates::option_models(p);
    else if(method=="sabr")return ql_rates::sabr(p);
    else if(method=="factor_model")return ql_stats::factor_model(p);
    else if(method=="linear_prediction")return ql_stats::linear_prediction(p);
    else if(method=="forecast_comparison")return ql_stats::forecast_comparison(p);
    else if(method=="covariance_model")return ql_stats::covariance_model(p);
    else if(method=="garch")return ql_stats::garch(p);
    else if(method=="risk_model")return ql_stats::risk_model(p);
    else if(method=="portfolio_optimize")return ql_port::portfolio_optimize(p);
    else if(method=="black_litterman")return ql_port::black_litterman(p);
    else if(method=="hrp")return ql_port::hrp(p);
    else if(method=="multi_asset_backtest")return ql_port::multi_asset_backtest(p);
    else if(method=="performance")return ql_research::performance(p);
    else if(method=="purged_cv")return ql_research::purged_cv(p);
    else if(method=="multiple_testing")return ql_research::multiple_testing(p);
    else if(method=="attribution")return ql_research::attribution(p);
    else if(method=="execution_model")return ql_research::execution_model(p);
    else if(method=="heston")return ql_advanced::heston(p);
    else if(method=="finite_difference")return ql_advanced::finite_difference(p);
    else if(method=="credit_survival")return ql_advanced::credit_survival(p);
    else if(method=="kalman_filter")return ql_ts::kalman_filter(p);
    else if(method=="stationarity")return ql_ts::stationarity(p);
    else if(method=="ou_model")return ql_ts::ou_model(p);
    else if(method=="risk_backtest")return ql_risk_validation::risk_backtest(p);
    else if(method=="constrained_portfolio")return ql_constrained::constrained_portfolio(p);
    else if(method=="nested_research")return ql_protocol::nested_research(p);
    else if(method=="execution_backtest")return ql_protocol::execution_backtest(p);
    else if(method=="portfolio_revalue")return ql_protocol::portfolio_revalue(p);
    else if(method=="sabr_calibrate")return ql_calibration::sabr_calibrate(p);
    else if(method=="heston_calibrate")return ql_calibration::heston_calibrate(p);
    else if(method=="ssvi_surface")return ql_surface::ssvi_surface(p);
    else if(method=="ssvi_calibrate")return ql_surface::ssvi_calibrate(p);
    else if(method=="convex_surface")return ql_convex_surface::convex_surface(p);
    else if(method=="overnight_coupon")return ql_overnight::overnight_coupon(p);
    else if(method=="multicurve_swap")return ql_multicurve::multicurve_swap(p);
    else if(method=="multicurve_bootstrap")return ql_multicurve::multicurve_bootstrap(p);
    else if(method=="multicurve_quote_risk")return ql_multicurve::multicurve_quote_risk(p);
    else if(method=="published_rates_curve")return ql_published_rates::published_rates_curve(p);
    else if(method=="paper_portfolio")return ql_paper::paper_portfolio(p);
    else if(method=="paper_rebalance")return ql_paper::paper_rebalance(p);
    else if(method=="paper_monitor")return ql_monitor::paper_monitor(p);
    else if(method=="currency_consolidation")return ql_fx::currency_consolidation(p);
    else if(method=="fx_attribution")return ql_fx::fx_attribution(p);
    else if(method=="fx_ledger_attribution")return ql_fx_ledger::fx_ledger_attribution(p);
    else if(method=="multi_period_portfolio")return ql_plan::multi_period_portfolio(p);
    else if(method=="hardware_info")return ql_hw::hardware_info(p);
    else if(method=="gpu_benchmark")return ql_hw::gpu_benchmark(p);
    else if(method=="text_polarity_batch")return ql_accel::text_polarity_batch(p);
    else if(method=="raster_ndvi")return ql_accel::raster_ndvi(p);
    else if(method=="table_transform")return ql_accel::table_transform(p);
    else if(method=="evaluate_signal_rule")return ql_accel::evaluate_signal_rule(p);
    else if(method=="logic_compute")return ql_logic::logic_compute(p);
    else if(method=="technical_indicator")return ql_talib::compute_indicator(p);
    else if(method=="stats_compute")return ql_stats_v2::stats_compute(p);
    else if(method=="ml_train")return ql_ml::ml_train(p);
    else if(method=="ml_predict")return ql_ml::ml_predict(p);
    else if(method=="ml_unsupervised")return ql_ml::ml_unsupervised(p);
    else if(method=="ml_evaluate")return ql_ml::ml_evaluate(p);
    else if(method=="onnx_infer")return ql_ml::onnx_infer(p);
    else if(method=="vision_compute")return ql_vision::vision_compute(p);
    else if(method=="nlp_compute")return ql_nlp::nlp_compute(p);
    else if(method=="version"){Value result=Value::object();result["version"]="2.12.0";result["engine"]="C++20 + Eigen 3.4 + Boost.Math 1.87 + TA-Lib 0.6.4 + OpenCV 4.12 + LightGBM 4.7 + ONNX Runtime 1.32";return result;}
    else throw std::invalid_argument("unknown method: "+method);
}

#ifndef QL2_NO_MAIN
int main(int argc, char** argv) {
    (void)ql_hw::current_budget();
    bool daemon = (argc >= 2 && std::string(argv[1]) == "--daemon");
    if (daemon) {
        std::string line;
        while (std::getline(std::cin, line)) {
            if (line.empty()) continue;
            try {
                require(line.size()<=32*1024*1024,"request exceeds 32 MiB");
                auto request=json::Parser{line}.parse();
                auto result=dispatch_request(request);
                std::cout<<json::dump(result)<<'\n'<<std::flush;
            } catch(const std::exception& e) {
                Value err=Value::object();err["error"]=e.what();
                std::cout<<json::dump(err)<<'\n'<<std::flush;
            }
        }
        return 0;
    }
    try {
        std::string input;input.reserve(4096);char block[8192];while(std::cin){std::cin.read(block,sizeof(block));input.append(block,static_cast<size_t>(std::cin.gcount()));require(input.size()<=32*1024*1024,"request exceeds 32 MiB");}
        auto request=json::Parser{input}.parse();
        auto result=dispatch_request(request);
        std::cout<<json::dump(result)<<'\n';return 0;
    }catch(const std::exception& e){Value err=Value::object();err["error"]=e.what();std::cout<<json::dump(err)<<'\n';return 2;}
}
#endif
