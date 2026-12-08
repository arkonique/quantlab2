#pragma once
#include <complex>

namespace ql_advanced {

using Complex = std::complex<double>;
constexpr double pi = 3.1415926535897932384626433832795;

inline Complex clog1p(Complex z) {
    if (std::abs(z) >= 1e-4) return std::log(Complex(1) + z);
    Complex sum = 0, term = z;
    for (int n = 1; n <= 12; ++n) { sum += (n%2 ? 1. : -1.) * term / static_cast<double>(n); term *= z; }
    return sum;
}

inline Complex cexpm1(Complex z) {
    if (std::abs(z) >= 1e-4) return std::exp(z) - Complex(1);
    Complex sum = 0, term = z;
    for (int n = 1; n <= 12; ++n) { sum += term; term *= z/static_cast<double>(n+1); }
    return sum;
}

inline double integrated_variance(double v0, double kappa, double theta, double t) {
    return kappa == 0 ? v0*t : theta*t + (v0-theta)*(-std::expm1(-kappa*t))/kappa;
}

inline Value heston(const Value& p) {
    Option option(p);
    double v0=number(p,"initial_variance",.04), kappa=number(p,"kappa",2), theta=number(p,"theta",.04),
           sigma=number(p,"vol_of_vol",.3), rho=number(p,"rho",-.7),
           limit=number(p,"integration_limit",150), tolerance=number(p,"tolerance",1e-6);
    int steps=integer(p,"integration_steps",4096,128,32768);
    require(v0>=0 && v0<=100 && kappa>=0 && kappa<=100 && theta>=0 && theta<=100 && sigma>=0 && sigma<=20 && std::abs(rho)<1,
            "Heston requires nonnegative variance/reversion parameters and |rho|<1 within stable ranges");
    require(option.t<=100 && limit>=10 && limit<=2000 && steps%2==0 && tolerance>0 && tolerance<=100,
            "invalid Heston maturity/quadrature/tolerance; integration_steps must be even");
    double total_variance=integrated_variance(v0,kappa,theta,option.t);
    Value out=Value::object(); out["model"]="Heston 1993 European, Lewis Fourier integration";
    out["feller_condition_satisfied"]=2*kappa*theta>=sigma*sigma;
    out["feller_margin"]=2*kappa*theta-sigma*sigma;
    out["expected_integrated_variance"]=total_variance;
    out["parameterization"]="dv=kappa*(theta-v)*dt+vol_of_vol*sqrt(v)*dW; initial_variance and theta are variances, not volatilities";
    if (option.t==0 || sigma==0 || (v0==0 && kappa*theta==0)) {
        Option equivalent=option; equivalent.v=option.t>0?std::sqrt(std::max(0.,total_variance)/option.t):0;
        out["price"]=bs_price(equivalent);out["raw_price"]=bs_price(equivalent);
        out["converged"]=true;out["estimated_numerical_error"]=0.;
        out["deterministic_variance_limit"]=true;out["integration_evaluations"]=0;
        out["validation_limit"]="Exact deterministic integrated-variance/expiry limit. No market calibration is performed.";return out;
    }
    double x=std::log(option.s/option.k)+(option.r-option.q)*option.t;
    require(std::abs(x)<=20, "Heston log-forward moneyness exceeds the validated integration range");
    auto characteristic=[&](Complex z) {
        Complex iz=Complex(0,1)*z, chi=z*z+iz;
        Complex b=kappa-rho*sigma*iz;
        Complex d=std::sqrt(b*b+sigma*sigma*chi);
        if(d.real()<0) d=-d;
        Complex plus=b+d;
        require(std::abs(plus)>1e-30,"Heston characteristic denominator is singular");
        // b-d uses its cancellation-free equivalent; complex log1p preserves the
        // deterministic-variance limit when vol_of_vol is very small.
        Complex minus=-sigma*sigma*chi/plus, g=minus/plus;
        Complex e=std::exp(-d*option.t), one_minus_e=-cexpm1(-d*option.t);
        Complex denominator=Complex(1)-g*e;
        Complex C=(kappa*theta/(sigma*sigma))*(minus*option.t-2.*(clog1p(-g*e)-clog1p(-g)));
        Complex D=-(chi/plus)*one_minus_e/denominator;
        return std::exp(C+D*v0);
    };
    auto integral=[&](double upper,int n) {
        double width=upper/n, sum=0;
        for(int j=0;j<=n;++j) {
            double u=j*width;
            double value=std::real(std::exp(Complex(0,u*x))*characteristic(Complex(u,-.5)))/(u*u+.25);
            require(std::isfinite(value),"Heston integration produced a non-finite integrand");
            sum+=(j==0||j==n?1.:j%2?4.:2.)*value;
        }
        return width*sum/3;
    };
    double stock=option.s*std::exp(-option.q*option.t), strike=option.k*std::exp(-option.r*option.t);
    double multiplier=std::sqrt(option.s)*std::sqrt(option.k)*std::exp(-.5*(option.r+option.q)*option.t)/pi;
    auto call_price=[&](double upper,int n) {return stock-multiplier*integral(upper,n);};
    double coarse=call_price(limit,steps), fine=call_price(limit,steps*2), wide=call_price(limit*2,steps*4);
    double grid_error=std::abs(fine-coarse)/15, tail_error=std::abs(wide-fine), error=std::max(grid_error,tail_error);
    double call_lower=std::max(stock-strike,0.);
    bool bounds=wide>=call_lower-tolerance && wide<=stock+tolerance;
    double raw=option.call?wide:wide-stock+strike;
    double lower=option.call?call_lower:std::max(strike-stock,0.), upper=option.call?stock:strike;
    out["raw_price"]=raw;out["price"]=std::clamp(raw,lower,upper);
    out["converged"]=error<=tolerance && bounds;
    out["estimated_numerical_error"]=error;out["quadrature_grid_error"]=grid_error;out["tail_extension_difference"]=tail_error;
    out["no_arbitrage_bounds_satisfied"]=bounds;out["price_clipping_adjustment"]=std::clamp(raw,lower,upper)-raw;
    out["integration_limit_used"]=2*limit;out["integration_steps_used"]=steps*4;
    out["integration_evaluations"]=steps*7+3;out["deterministic_variance_limit"]=false;
    out["validation_limit"]="European vanilla with supplied risk-neutral parameters, not a calibrated surface. Convergence compares Simpson mesh refinement and doubled truncation domain; the estimate is empirical, not a rigorous error bound. Increase integration settings if converged=false. Feller failure is flagged but does not invalidate the CIR variance process. No stochastic-volatility Greeks are claimed.";
    return out;
}

struct PdeResult {
    double price=0, delta=0, gamma=0, maximum_residual=0;
    int maximum_iterations=0;
    bool solver_converged=true, used_upwind=false;
    Vec stocks, values;
    Value boundaries=Value::array();
};

inline PdeResult pde_solve(const Option& option,bool american,int spaces,int times,double half_width,
                           double solver_tolerance,double omega,int max_iterations) {
    int middle=spaces/2;
    double h=2*half_width/spaces, dt=option.t/times, diffusion=.5*option.v*option.v,
           drift=option.r-option.q-.5*option.v*option.v;
    double lower=diffusion/(h*h)-drift/(2*h),upper=diffusion/(h*h)+drift/(2*h);
    PdeResult out;
    if(lower<0||upper<0) {lower=diffusion/(h*h)+std::max(-drift,0.)/h;upper=diffusion/(h*h)+std::max(drift,0.)/h;out.used_upwind=true;}
    double diagonal=1+dt*(lower+upper+option.r),a=-dt*lower,c=-dt*upper;
    require(1+dt*option.r>0 && diagonal>0,"PDE time step violates monotone implicit discount stability; increase time_steps");
    Vec intrinsic(spaces+1),values(spaces+1),stocks(spaces+1);
    for(int i=0;i<=spaces;++i) {stocks[i]=option.s*std::exp((i-middle)*h);intrinsic[i]=option.payoff(stocks[i]);values[i]=intrinsic[i];}
    Vec rhs(spaces-1),solution(spaces-1),modified_c(spaces-1),modified_rhs(spaces-1);
    for(int step=1;step<=times;++step) {
        double tau=step*dt;
        double left=option.call?0.:std::max(option.k*std::exp(-option.r*tau)-stocks[0]*std::exp(-option.q*tau),0.);
        double right=option.call?std::max(stocks.back()*std::exp(-option.q*tau)-option.k*std::exp(-option.r*tau),0.):0.;
        if(american) {left=std::max(left,intrinsic.front());right=std::max(right,intrinsic.back());}
        for(int i=1;i<spaces;++i) {rhs[i-1]=values[i];solution[i-1]=values[i];}
        rhs.front()-=a*left;rhs.back()-=c*right;
        int iterations=0;
        if(!american) {
            modified_c[0]=c/diagonal;modified_rhs[0]=rhs[0]/diagonal;
            for(int j=1;j<spaces-1;++j) {double denominator=diagonal-a*modified_c[j-1];require(denominator>0,"PDE tridiagonal pivot failure");modified_c[j]=c/denominator;modified_rhs[j]=(rhs[j]-a*modified_rhs[j-1])/denominator;}
            solution.back()=modified_rhs.back();
            for(int j=spaces-3;j>=0;--j) solution[j]=modified_rhs[j]-modified_c[j]*solution[j+1];
        } else {
            bool solved=false;
            for(;iterations<max_iterations;++iterations) {
                double change=0;
                for(int j=0;j<spaces-1;++j) {
                    double residual_rhs=rhs[j]-(j? a*solution[j-1]:0)-(j+1<spaces-1?c*solution[j+1]:0);
                    double next=std::max(intrinsic[j+1],solution[j]+omega*(residual_rhs/diagonal-solution[j]));
                    change=std::max(change,std::abs(next-solution[j]));solution[j]=next;
                }
                if(change<solver_tolerance) {
                    double residual=0;
                    for(int j=0;j<spaces-1;++j) {
                        double w=diagonal*solution[j]+(j?a*solution[j-1]:0)+(j+1<spaces-1?c*solution[j+1]:0)-rhs[j];
                        double gap=solution[j]-intrinsic[j+1];
                        residual=std::max(residual,std::max({std::abs(std::min(gap,w)),std::max(-w,0.),std::max(-gap,0.)}));
                    }
                    if(residual<=solver_tolerance*10) {solved=true;break;}
                }
            }
            out.solver_converged=out.solver_converged&&solved;
        }
        if(american) out.maximum_iterations=std::max(out.maximum_iterations,std::min(iterations+1,max_iterations));
        double residual=0;
        for(int j=0;j<spaces-1;++j) {
            double w=diagonal*solution[j]+(j?a*solution[j-1]:0)+(j+1<spaces-1?c*solution[j+1]:0)-rhs[j];
            double check=american?std::abs(std::min(solution[j]-intrinsic[j+1],w)):std::abs(w);
            residual=std::max(residual,check);
        }
        out.maximum_residual=std::max(out.maximum_residual,residual);
        values.front()=left;values.back()=right;
        for(int j=0;j<spaces-1;++j) values[j+1]=solution[j];
        if(american&&(step==times||step%std::max(1,times/20)==0)) {
            Value boundary=Value::object();boundary["time_remaining"]=tau;Value stock_boundary;
            if(option.call) {for(int i=1;i<spaces;++i) if(intrinsic[i]>0 && std::abs(values[i]-intrinsic[i])<=solver_tolerance*10) {stock_boundary=stocks[i];break;}}
            else {for(int i=spaces-1;i>0;--i) if(intrinsic[i]>0 && std::abs(values[i]-intrinsic[i])<=solver_tolerance*10) {stock_boundary=stocks[i];break;}}
            boundary["boundary_spot"]=stock_boundary;out.boundaries.a.push_back(boundary);
        }
    }
    out.price=values[middle];
    out.delta=(values[middle+1]-values[middle-1])/(stocks[middle+1]-stocks[middle-1]);
    out.gamma=2*((values[middle+1]-values[middle])/(stocks[middle+1]-stocks[middle])-(values[middle]-values[middle-1])/(stocks[middle]-stocks[middle-1]))/(stocks[middle+1]-stocks[middle-1]);
    out.stocks=std::move(stocks);out.values=std::move(values);return out;
}

inline Value finite_difference(const Value& p) {
    Option option(p);bool american=boolean(p,"american",true);
    int spaces=integer(p,"space_steps",200,40,1000),times=integer(p,"time_steps",400,20,5000),max_iterations=integer(p,"max_iterations",10000,1,20000);
    double deviations=number(p,"domain_stddevs",6),tolerance=number(p,"tolerance",.02),solver_tolerance=number(p,"solver_tolerance",1e-8),omega=number(p,"omega",1.2);
    require(spaces%2==0 && static_cast<double>(spaces)*times<=2000000,"space_steps must be even; coarse grid budget is 2 million cells");
    require(deviations>=3&&deviations<=15&&tolerance>0&&solver_tolerance>0&&solver_tolerance<=.01&&omega>=1&&omega<2,"invalid PDE domain/tolerance/relaxation parameters");
    Value out=Value::object();out["model"]="Black-Scholes log-grid monotone implicit finite difference";out["american"]=american;
    out["solver"] = american?"Projected SOR linear complementarity":"Thomas tridiagonal solve";
    if(option.t==0||option.v==0) {
        double price=bs_price(option);
        if(american) {
            auto exercise=[&](double t){return std::exp(-option.r*t)*option.payoff(option.s*std::exp((option.r-option.q)*t));};
            price=std::max(exercise(0),exercise(option.t));
            if(option.r!=option.q&&option.q*option.s!=0) {double ratio=option.r*option.k/(option.q*option.s);if(ratio>0){double t=std::log(ratio)/(option.r-option.q);if(t>0&&t<option.t)price=std::max(price,exercise(t));}}
        }
        out["price"]=price;out["converged"]=true;out["deterministic_limit"]=true;
        out["mesh_price_difference"]=0.;out["domain_price_difference"]=0.;out["delta"]=Value();out["gamma"]=Value();return out;
    }
    double width=std::abs(std::log(option.k/option.s))+std::max(1.,deviations*option.v*std::sqrt(option.t)+std::abs(option.r-option.q)*option.t);
    require(width<30,"PDE log-domain width exceeds stable range");
    PdeResult coarse=pde_solve(option,american,spaces,times,width,solver_tolerance,omega,max_iterations);
    PdeResult fine=pde_solve(option,american,spaces*2,times*2,width,solver_tolerance,omega,max_iterations);
    int wide_spaces=(static_cast<int>(std::ceil(spaces*2*1.25))/2)*2;
    PdeResult wide=pde_solve(option,american,wide_spaces,times*2,width*1.25,solver_tolerance,omega,max_iterations);
    double mesh=std::abs(fine.price-coarse.price),domain=std::abs(wide.price-fine.price);
    bool solved=coarse.solver_converged&&fine.solver_converged&&wide.solver_converged;
    out["price"]=fine.price;out["coarse_price"]=coarse.price;out["domain_check_price"]=wide.price;
    out["delta"]=fine.delta;out["gamma"]=fine.gamma;
    out["mesh_price_difference"]=mesh;out["domain_price_difference"]=domain;
    out["solver_converged"]=solved;out["converged"]=solved&&mesh<=tolerance&&domain<=tolerance;
    out["maximum_complementarity_residual"]=std::max({coarse.maximum_residual,fine.maximum_residual,wide.maximum_residual});
    out["complementarity_acceptance_tolerance"]=solver_tolerance*10;
    out["maximum_psor_iterations"]=std::max({coarse.maximum_iterations,fine.maximum_iterations,wide.maximum_iterations});
    out["used_upwind_drift"]=coarse.used_upwind||fine.used_upwind||wide.used_upwind;
    out["space_steps_used"]=spaces*2;out["time_steps_used"]=times*2;
    out["stock_domain"]=Vec{fine.stocks.front(),fine.stocks.back()};out["european_analytic_reference"]=bs_price(option);
    out["exercise_boundary"]=fine.boundaries;out["deterministic_limit"]=false;
    if(boolean(p,"include_grid",false)) {out["stock_grid"]=fine.stocks;out["option_values"]=fine.values;}
    out["validation_limit"]="Constant-volatility flat-rate/dividend vanilla PDE. Backward Euler is first-order in time; central spatial drift is used only with nonnegative generator coefficients, otherwise monotone upwind. American exercise solves an LCP every step; convergence requires PSOR residual plus independent doubled-mesh and expanded-domain checks. These differences are empirical, not rigorous bounds. No discrete dividends, stochastic volatility, calibration or calendar conventions are inferred.";
    return out;
}

struct CreditCurve {
    Vec hazard_times, hazards, discount_times, discounts;
    double flat_rate=0;
    bool extrapolate=false, extrapolate_hazard=false;

    explicit CreditCurve(const Value& p):hazard_times(vector(p.at("hazard_times"),"hazard_times",1,500)),
        hazards(vector(p.at("hazard_rates"),"hazard_rates",1,500)),flat_rate(number(p,"rate",.03)),
        extrapolate(boolean(p,"extrapolate",false)),extrapolate_hazard(boolean(p,"extrapolate_hazard",false)) {
        require(hazard_times.size()==hazards.size(),"hazard_times/hazard_rates need equal length");
        double previous=0;
        for(size_t i=0;i<hazards.size();++i) {require(hazard_times[i]>previous&&hazard_times[i]<=200&&hazards[i]>=0&&hazards[i]<=10,"hazard times must increase and rates lie in [0,10]");previous=hazard_times[i];}
        require(p.has("curve_times")==p.has("discount_factors"),"provide both curve_times and discount_factors");
        if(p.has("curve_times")) {
            require(!p.has("rate"),"use rate or curve_times/discount_factors, not both");
            discount_times=vector(p.at("curve_times"),"curve_times",1,500);discounts=vector(p.at("discount_factors"),"discount_factors",1,500);
            require(discount_times.size()==discounts.size(),"discount-curve lengths must match");previous=0;
            for(size_t i=0;i<discount_times.size();++i){require(discount_times[i]>previous&&discount_times[i]<=200&&discounts[i]>0,"discount times must increase and discounts be positive");previous=discount_times[i];}
        }
    }
    double survival(double t)const {
        require(t>=0&&t<=200,"credit query times must lie in [0,200]");
        require(t<=hazard_times.back()||extrapolate_hazard,"credit cashflow/query exceeds hazard coverage");
        double cumulative=0,previous=0;
        for(size_t i=0;i<hazards.size()&&t>previous;++i){double end=std::min(t,hazard_times[i]);cumulative+=hazards[i]*(end-previous);previous=end;}
        if(t>previous)cumulative+=hazards.back()*(t-previous);
        return std::exp(-cumulative);
    }
    double hazard(double t)const {auto i=std::lower_bound(hazard_times.begin(),hazard_times.end(),t);if(i==hazard_times.end()){require(extrapolate_hazard,"hazard rate beyond curve coverage");return hazards.back();}return hazards[static_cast<size_t>(i-hazard_times.begin())];}
    double discount(double t)const {
        require(t>=0&&t<=200,"discount query outside [0,200]");
        if(discount_times.empty()){require(std::abs(flat_rate*t)<500,"flat discount rate/time exceeds numerical range");return std::exp(-flat_rate*t);}
        if(t==0)return 1;
        auto it=std::lower_bound(discount_times.begin(),discount_times.end(),t);
        size_t i=static_cast<size_t>(it-discount_times.begin());
        if(i==discount_times.size()){require(extrapolate,"credit cashflow/query exceeds discount coverage");i=discount_times.size()-1;}
        double previous=i?discount_times[i-1]:0,previous_log=i?std::log(discounts[i-1]):0;
        double slope=(std::log(discounts[i])-previous_log)/(discount_times[i]-previous);
        return std::exp(previous_log+slope*(t-previous));
    }
    double default_integral(double start,double end,double age_start=0,bool age_weighted=false)const {
        require(end>=start&&start>=0,"invalid default integral range");
        (void)survival(end);(void)discount(end);
        Vec cuts{start,end};for(double t:hazard_times)if(t>start&&t<end)cuts.push_back(t);for(double t:discount_times)if(t>start&&t<end)cuts.push_back(t);
        std::sort(cuts.begin(),cuts.end());cuts.erase(std::unique(cuts.begin(),cuts.end()),cuts.end());
        double result=0;
        for(size_t i=1;i<cuts.size();++i) {
            double a=cuts[i-1],b=cuts[i],h=b-a,lambda=hazard((a+b)/2),base=discount(a)*survival(a);
            double rate=-(std::log(discount(b))-std::log(discount(a)))/h,k=rate+lambda,z=k*h;
            double i0=std::abs(z)<1e-8?h*(1-z/2+z*z/6):-std::expm1(-z)/k;
            double i1=0;
            if(std::abs(z)<1e-4){double term=h*h;for(int n=0;n<12;++n){i1+=term/(n+2);term*=-z/(n+1);}}
            else i1=(1-std::exp(-z)*(1+z))/(k*k);
            result+=lambda*base*(age_weighted?(a-age_start)*i0+i1:i0);
        }
        return result;
    }
};

inline Value credit_survival(const Value& p) {
    CreditCurve curve(p);
    double notional=number(p,"notional",100),recovery=number(p,"recovery_rate",.4),maturity=number(p,"maturity",5);
    require(notional>0&&recovery>=0&&recovery<=1&&maturity>0&&maturity<=200,"invalid notional/recovery/maturity");
    require(p.has("cashflow_times")==p.has("cashflows"),"provide both cashflow_times and cashflows");
    Vec times=p.has("cashflow_times")?vector(p.at("cashflow_times"),"cashflow_times",1,2000):Vec{maturity};
    Vec cashflows=p.has("cashflows")?vector(p.at("cashflows"),"cashflows",1,2000):Vec{notional};
    require(times.size()==cashflows.size(),"cashflow lengths differ");
    double prior=0,surviving=0;
    for(size_t i=0;i<times.size();++i){require(times[i]>prior&&cashflows[i]>=0,"cashflow times must increase and amounts be nonnegative");prior=times[i];surviving+=cashflows[i]*curve.discount(times[i])*curve.survival(times[i]);}
    if(p.has("cashflow_times")){require(!p.has("maturity")||std::abs(maturity-times.back())<1e-10,"maturity must equal last cashflow time when both supplied");maturity=times.back();}
    double default_pv=curve.default_integral(0,maturity),recovery_pv=notional*recovery*default_pv;
    Vec queries;
    if(p.has("query_times")) queries=vector(p.at("query_times"),"query_times",1,2000);
    else {for(double t:curve.hazard_times)if(t<=maturity)queries.push_back(t);if(queries.empty()||queries.back()<maturity)queries.push_back(maturity);}
    Vec survivals,defaults,discounts;
    for(double t:queries){double s=curve.survival(t);survivals.push_back(s);defaults.push_back(1-s);discounts.push_back(curve.discount(t));}
    Value out=Value::object();out["model"]="Piecewise-constant hazard, deterministic discount curve";
    out["query_times"]=queries;out["survival_probabilities"]=survivals;out["cumulative_default_probabilities"]=defaults;out["discount_factors"]=discounts;
    out["surviving_cashflow_pv"]=surviving;out["recovery_pv"]=recovery_pv;out["defaultable_bond_pv"]=surviving+recovery_pv;
    out["discounted_default_probability"]=default_pv;
    require(p.has("cds_payment_times")==p.has("cds_accruals"),"provide both cds_payment_times and cds_accruals");
    if(p.has("cds_payment_times")) {
        Vec dates=vector(p.at("cds_payment_times"),"cds_payment_times",1,2000),accruals=vector(p.at("cds_accruals"),"cds_accruals",1,2000);
        require(dates.size()==accruals.size(),"CDS schedule lengths differ");double annuity=0,accrued_annuity=0,previous=0;
        bool accrued=boolean(p,"premium_accrual_on_default",true);
        for(size_t i=0;i<dates.size();++i) {
            require(dates[i]>previous&&accruals[i]>0,"CDS times must increase and accruals be positive");
            annuity+=accruals[i]*curve.discount(dates[i])*curve.survival(dates[i]);
            if(accrued)accrued_annuity+=accruals[i]/(dates[i]-previous)*curve.default_integral(previous,dates[i],previous,true);
            previous=dates[i];
        }
        double protection=(1-recovery)*curve.default_integral(0,dates.back()),total_annuity=annuity+accrued_annuity;
        require(total_annuity>0,"CDS risky annuity is zero; revise hazard/rate range");
        double par=protection/total_annuity,spread=number(p,"cds_spread",par);
        require(spread>=0,"CDS spread must be nonnegative");
        out["cds_par_spread"]=par;out["cds_par_spread_bps"]=par*10000;out["cds_risky_annuity"]=total_annuity;
        out["cds_scheduled_premium_annuity"]=annuity;out["cds_default_accrual_annuity"]=accrued_annuity;
        out["cds_protection_leg_pv"]=notional*protection;out["cds_premium_leg_pv"]=notional*spread*total_annuity;
        out["cds_protection_buyer_pv"]=notional*(protection-spread*total_annuity);out["premium_accrual_on_default"]=accrued;
    }
    out["conventions"]="Hazard rates apply on successive intervals ending at hazard_times; Q(0)=1. Discount factors are log-linear with D(0)=1, or flat continuous rate. Recovery of notional is paid at default; coupons/principal are paid only on survival. CDS protection/default accrual are integrated exactly over piecewise-constant hazard and log-linear discounts. Explicit year fractions are user supplied. No step-in date, front-end protection, settlement lag, accrual rebate or ISDA-standard compliance is claimed. Hazards are supplied, not calibrated from CDS quotes.";
    return out;
}

} // namespace ql_advanced
