#pragma once
#include "statistical_models.hpp"

namespace ql_ts {

inline Value kalman_filter(const Value& p) {
    const auto& data=p.at("observations");
    require(data.kind==Value::Array && !data.a.empty() && data.a.size()<=100000,"observations needs 1..100000 numbers or nulls");
    double q=number(p,"process_variance",.01),r=number(p,"observation_variance",1);
    double state=number(p,"initial_mean",0),variance=number(p,"initial_variance",1);
    require(q>=0 && r>0 && variance>=0,"process/initial variances must be nonnegative and observation variance positive");
    bool smooth=boolean(p,"smooth",false);
    Vec predicted,predicted_variances,filtered,filtered_variances,gains;
    Value innovations=Value::array(),innovation_variances=Value::array(),standardized=Value::array();
    double likelihood=0;int observed=0;
    for(size_t t=0;t<data.a.size();++t){
        if(t)variance+=q;
        double prior=state,prior_variance=variance;
        require(std::isfinite(prior_variance),"Kalman prediction variance overflow");
        predicted.push_back(prior);predicted_variances.push_back(prior_variance);
        const auto& observation=data.a[t];
        if(observation.kind==Value::Null){
            innovations.a.push_back(Value());innovation_variances.a.push_back(Value());standardized.a.push_back(Value());gains.push_back(0);
        }else{
            require(observation.kind==Value::Number && std::isfinite(observation.n),"observations must contain finite numbers or nulls");
            double innovation=observation.n-prior,innovation_variance=prior_variance+r;
            require(std::isfinite(innovation_variance) && innovation_variance>0,"Kalman innovation variance exceeds numerical range");
            double gain=prior_variance/innovation_variance;
            state=prior+gain*innovation;
            // Joseph form protects nonnegative posterior variance near unit gain.
            variance=(1-gain)*(1-gain)*prior_variance+gain*gain*r;
            innovations.a.push_back(innovation);innovation_variances.a.push_back(innovation_variance);standardized.a.push_back(innovation/std::sqrt(innovation_variance));gains.push_back(gain);
            likelihood-=.5*(std::log(2*3.14159265358979323846)+std::log(innovation_variance)+innovation*innovation/innovation_variance);
            require(std::isfinite(likelihood),"Kalman likelihood exceeds numerical range");++observed;
        }
        filtered.push_back(state);filtered_variances.push_back(variance);
    }
    require(observed>0,"at least one observed value is required");
    Value result=Value::object();result["predicted_states"]=predicted;result["predicted_variances"]=predicted_variances;
    result["filtered_states"]=filtered;result["filtered_variances"]=filtered_variances;result["kalman_gains"]=gains;
    result["innovations"]=innovations;result["innovation_variances"]=innovation_variances;result["standardized_innovations"]=standardized;
    result["log_likelihood"]=likelihood;result["observed_count"]=observed;result["missing_count"]=static_cast<double>(data.a.size()-observed);
    result["next_state_mean"]=state;result["next_state_variance"]=variance+q;result["next_observation_variance"]=variance+q+r;
    result["model"]="Gaussian univariate local level: observation=state+measurement noise; state follows random walk";
    result["initialization"]="initial_mean/initial_variance are the prior for the first state; process variance is added only between observations";
    result["availability_note"]="Predicted state at t uses observations before t. Filtered state at t includes observation t and cannot be used before its availability. Missing observations propagate the prior without updating.";
    result["parameters_estimated"]=false;
    if(smooth){
        Vec smoothed=filtered,smoothed_variances=filtered_variances;
        for(size_t index=data.a.size()-1;index>0;--index){
            size_t t=index-1;double denominator=predicted_variances[index];
            double gain=denominator>0?filtered_variances[t]/denominator:0;
            smoothed[t]=filtered[t]+gain*(smoothed[index]-predicted[index]);
            double v=filtered_variances[t]+gain*gain*(smoothed_variances[index]-denominator);
            require(v>=-1e-12*std::max(filtered_variances[t],1e-30),"RTS smoothing variance became numerically negative");
            smoothed_variances[t]=std::max(v,0.0);
        }
        result["smoothed_states"]=smoothed;result["smoothed_variances"]=smoothed_variances;
        result["smoother_uses_future"]=true;
        result["smoothing_warning"]="RTS fixed-interval smoothing uses future observations. Smoothed values are retrospective estimates, not causal backtest features.";
    }else result["smoother_uses_future"]=false;
    return result;
}

inline Value adf_regression(const Vec& series,int lags,bool trend,size_t start) {
    Value parameters=Value::object(),factors=Value::array();Vec differences;
    for(size_t t=start;t<series.size();++t){
        Vec row{series[t-1]};
        if(trend)row.push_back(static_cast<double>(t)/series.size());
        for(int lag=1;lag<=lags;++lag)row.push_back(series[t-lag]-series[t-lag-1]);
        factors.a.emplace_back(row);differences.push_back(series[t]-series[t-1]);
    }
    parameters["factors"]=factors;parameters["y"]=differences;parameters["intercept"]=true;parameters["hac_lags"]=0;
    return ql_stats::factor_model(parameters);
}

inline double mackinnon_pvalue(double statistic,bool trend) {
    // N=1 ADF response-surface coefficients: MacKinnon (1994), as tabulated
    // in statsmodels tsa/adfvalues.py. This is NOT a normal t-statistic p value.
    double minimum=trend?-16.18:-18.83,maximum=trend?.7:2.74,split=trend?-2.89:-1.61;
    if(statistic<minimum)return 0;if(statistic>maximum)return 1;
    double polynomial;
    if(statistic<=split){
        polynomial=trend?3.2512+1.6047*statistic+.049588*statistic*statistic:
                         2.1659+1.4412*statistic+.038269*statistic*statistic;
    }else{
        polynomial=trend?2.5261+.61654*statistic-.37956*statistic*statistic-.060285*statistic*statistic*statistic:
                         1.7339+.93202*statistic-.12745*statistic*statistic-.010368*statistic*statistic*statistic;
    }
    return cdf(polynomial);
}

inline Value adf_critical_values(size_t observations,bool trend) {
    const double constant[3][4]={{-3.43035,-6.5393,-16.786,-79.433},{-2.86154,-2.8903,-4.234,-40.040},{-2.56677,-1.5384,-2.809,0}};
    const double trending[3][4]={{-3.95877,-9.0531,-28.428,-134.155},{-3.41049,-4.3904,-9.036,-45.374},{-3.12705,-2.5856,-3.925,-22.380}};
    const auto& table=trend?trending:constant;
    double inverse=1.0/observations;Value result=Value::object();
    const char* names[]={"1%","5%","10%"};
    for(int i=0;i<3;++i)result[names[i]]=table[i][0]+inverse*(table[i][1]+inverse*(table[i][2]+inverse*table[i][3]));
    return result;
}

inline Value stationarity(const Value& p) {
    Vec series=vector(p.at("series"),"series",25,5000);
    std::string deterministic=string(p,"regression","constant");
    require(deterministic=="constant" || deterministic=="trend","regression must be constant or trend");
    bool trend=deterministic=="trend";int terms=trend?2:1;
    int admissible=std::min({28,static_cast<int>(series.size()/2)-terms-1,static_cast<int>(series.size())-21});
    require(admissible>=0,"not enough observations for ADF deterministic terms");
    bool autolag=p.has("lags") && p.at("lags").kind==Value::String;
    int chosen=0;Value selection=Value::array();Value selected_aic;
    if(autolag){
        require(p.at("lags").s=="aic","string lags selection must be aic");
        int suggested=std::min(admissible,static_cast<int>(std::ceil(12*std::pow(series.size()/100.0,.25))));
        while(suggested>0 && series.size()*std::pow(suggested+terms+1.0,3)>60000000)--suggested;
        int maximum=integer(p,"max_lags",suggested,0,admissible);
        require(series.size()*std::pow(maximum+terms+1.0,3)<=60000000,"ADF autolag operation budget exceeded; reduce max_lags");
        size_t common_start=maximum+1,nobs=series.size()-common_start;
        bool found=false;double best=std::numeric_limits<double>::infinity();
        for(int lag=0;lag<=maximum;++lag){
            Value candidate=Value::object();candidate["lags"]=lag;
            try{
                Value fit=adf_regression(series,lag,trend,common_start);double sse=0;
                for(const auto& residual:fit.at("residuals").a)sse+=residual.n*residual.n;
                require(sse>1e-28,"ADF regression has zero residual variation");
                double aic=nobs*(std::log(2*3.14159265358979323846)+1+std::log(sse/nobs))+2*(terms+1+lag);
                candidate["aic"]=aic;candidate["observations"]=static_cast<double>(nobs);candidate["usable"]=true;
                if(!found || aic<best-1e-12){found=true;best=aic;chosen=lag;selected_aic=aic;}
            }catch(const std::invalid_argument&){candidate["usable"]=false;candidate["reason"]="singular design or degenerate residual variance";}
            selection.a.push_back(candidate);
        }
        require(found,"no estimable ADF lag candidate");
    }else{
        require(!p.has("max_lags"),"max_lags is used only with lags=aic");
        chosen=integer(p,"lags",0,0,admissible);
    }
    Value fit=adf_regression(series,chosen,trend,chosen+1);
    double gamma=fit.at("coefficients").a[1].n;
    double standard_error=std::sqrt(fit.at("covariance_iid").a[1].a[1].n);
    require(standard_error>1e-15 && std::isfinite(standard_error),"ADF statistic is undefined for degenerate residual variance");
    double statistic=gamma/standard_error;size_t nobs=series.size()-chosen-1;
    Value critical=adf_critical_values(nobs,trend),result=Value::object();
    result["adf_statistic"]=statistic;result["p_value_approximate"]=mackinnon_pvalue(statistic,trend);
    result["critical_values"]=critical;result["reject_unit_root_5pct"]=statistic<critical.at("5%").n;
    result["lags"]=chosen;result["observations"]=static_cast<double>(nobs);result["regression"]=deterministic;
    result["lagged_level_coefficient"]=gamma;result["lagged_level_standard_error_iid"]=standard_error;
    result["regression_coefficients"]=fit.at("coefficients");result["residuals"]=fit.at("residuals");
    result["autolag"]=autolag;result["selection_aic"]=selected_aic;result["lag_selection"]=selection;
    result["null_hypothesis"]="The univariate level series has a unit root; alternative is stationary around the specified constant or deterministic linear trend.";
    result["calibration"]="N=1 ADF: MacKinnon 1994 asymptotic p-value response surface and MacKinnon 2010 finite-sample critical-value polynomials. These are not ordinary Gaussian t p values and are not residual-based cointegration critical values.";
    result["selection_note"]="AIC candidates use a common max-lag-trimmed sample; selected lag is refitted using all observations available at that lag. No automatic correction for repeated testing, structural breaks, or heteroskedastic innovations.";
    return result;
}

inline Value ou_model(const Value& p) {
    Vec series=vector(p.at("series"),"series",4,20000);double dt=number(p,"dt",1);
    require(dt>0,"dt must be positive");int horizon=integer(p,"forecast_steps",10,1,1000);
    size_t count=series.size()-1;Vec x(series.begin(),series.end()-1),y(series.begin()+1,series.end());
    double mx=mean(x),my=mean(y),xx=0,xy=0;
    for(size_t i=0;i<count;++i){xx+=(x[i]-mx)*(x[i]-mx);xy+=(x[i]-mx)*(y[i]-my);}
    require(xx>1e-24 && std::isfinite(xx) && std::isfinite(xy),"OU calibration needs finite nonconstant lagged observations");
    double phi=xy/xx,intercept=my-phi*mx,sse=0;Vec residuals;
    for(size_t i=0;i<count;++i){double residual=y[i]-intercept-phi*x[i];residuals.push_back(residual);sse+=residual*residual;}
    double innovation=sse/count;bool ar_stationary=std::abs(phi)<1,valid_ou=phi>0 && phi<1;
    Value result=Value::object();result["ar1_phi"]=phi;result["ar1_intercept"]=intercept;
    result["innovation_variance_ml"]=innovation;result["residuals"]=residuals;result["transitions"]=static_cast<double>(count);result["dt"]=dt;
    result["ar1_phi_standard_error_iid"]=std::sqrt(sse/(count-2)/xx);result["stationary_ar1"]=ar_stationary;result["valid_ou"]=valid_ou;
    result["conditional_log_likelihood"]=innovation>0?Value(-.5*count*(std::log(2*3.14159265358979323846)+1+std::log(innovation))):Value();
    if(valid_ou){
        double theta=-std::log(phi)/dt,equilibrium=intercept/(1-phi),diffusion=std::sqrt(innovation*2*theta/(1-phi*phi));
        result["mean_reversion_speed"]=theta;result["half_life"]=std::log(2.0)/theta;result["long_run_mean"]=equilibrium;
        result["diffusion_sigma"]=diffusion;result["stationary_variance"]=innovation/(1-phi*phi);
        Vec means,variances;
        for(int h=1;h<=horizon;++h){double decay=std::pow(phi,h);means.push_back(equilibrium+(series.back()-equilibrium)*decay);variances.push_back(innovation*(1-decay*decay)/(1-phi*phi));}
        result["forecast_means"]=means;result["forecast_variances"]=variances;
    }else{
        for(const char* field:{"mean_reversion_speed","half_life","long_run_mean","diffusion_sigma","stationary_variance"})result[field]=Value();
        result["forecast_means"]=Value::array();result["forecast_variances"]=Value::array();
        result["conversion_warning"]="Fitted AR(1) phi is outside (0,1); no stationary scalar continuous-time OU conversion exists. Negative phi can be stationary discrete AR(1), but is not scalar OU.";
    }
    result["estimator"]="Conditional Gaussian AR(1) OLS with intercept; innovation variance is ML SSE divided by number of transitions; exact OU mapping, not Euler approximation.";
    result["validation_limit"]="Equal spacing dt is a user assertion. Conditional finite-sample estimates can be biased; fitted stationarity is not a calibrated stationarity or cointegration test. No inference of executable mean-reversion profitability.";
    return result;
}

} // namespace ql_ts
