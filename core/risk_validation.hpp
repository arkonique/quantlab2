#pragma once
#include <array>

namespace ql_risk_validation {

inline double bernoulli_log_likelihood(size_t zero,size_t one,double probability) {
    double result=0;
    if(one)result+=one*std::log(probability);
    if(zero)result+=zero*std::log1p(-probability);
    return result;
}

inline Value risk_backtest(const Value& p) {
    Vec losses=vector(p.at("losses"),"losses",2,200000);
    Vec forecasts=vector(p.at("var_forecasts"),"var_forecasts",losses.size(),losses.size());
    double confidence=number(p,"confidence",.99),level=number(p,"test_level",.05);
    require(confidence>0 && confidence<1,"confidence must lie strictly between zero and one");
    require(level>0 && level<1,"test_level must lie strictly between zero and one");
    const double expected=1-confidence;
    Value hits=Value::array(),indices=Value::array();std::vector<int> indicators;
    size_t count=0,longest_run=0,current_run=0;double excess_sum=0,maximum_excess=0,breach_loss_sum=0;
    for(size_t i=0;i<losses.size();++i){
        require(std::abs(losses[i])<=1e100 && std::abs(forecasts[i])<=1e100,"loss/forecast magnitudes exceed the supported numerical bound");
        bool hit=losses[i]>forecasts[i];hits.a.emplace_back(hit);indicators.push_back(hit?1:0);
        if(hit){++count;++current_run;longest_run=std::max(longest_run,current_run);indices.a.emplace_back(static_cast<double>(i));double excess=losses[i]-forecasts[i];excess_sum+=excess;maximum_excess=std::max(maximum_excess,excess);breach_loss_sum+=losses[i];}
        else current_run=0;
    }
    size_t observations=losses.size(),zero=observations-count;
    double observed=static_cast<double>(count)/observations;
    double null_likelihood=bernoulli_log_likelihood(zero,count,expected);
    double fitted_likelihood=bernoulli_log_likelihood(zero,count,observed);
    double coverage_lr=std::max(0.0,2*(fitted_likelihood-null_likelihood));
    double coverage_p=std::erfc(std::sqrt(coverage_lr/2));
    std::array<std::array<size_t,2>,2> transitions{};
    for(size_t i=1;i<observations;++i)++transitions[indicators[i-1]][indicators[i]];
    size_t from_zero=transitions[0][0]+transitions[0][1],from_one=transitions[1][0]+transitions[1][1];
    size_t next_zero=transitions[0][0]+transitions[1][0],next_one=transitions[0][1]+transitions[1][1];
    double transition_rate=static_cast<double>(next_one)/(observations-1);
    bool estimable=from_zero>0 && from_one>0 && next_zero>0 && next_one>0;
    Value counts=Value::object();counts["n00"]=static_cast<double>(transitions[0][0]);counts["n01"]=static_cast<double>(transitions[0][1]);
    counts["n10"]=static_cast<double>(transitions[1][0]);counts["n11"]=static_cast<double>(transitions[1][1]);
    Value probabilities=Value::object();
    probabilities["after_no_breach"]=from_zero?Value(static_cast<double>(transitions[0][1])/from_zero):Value();
    probabilities["after_breach"]=from_one?Value(static_cast<double>(transitions[1][1])/from_one):Value();
    probabilities["unconditional_next_breach"]=transition_rate;
    Value result=Value::object();result["observations"]=static_cast<double>(observations);result["confidence"]=confidence;result["test_level"]=level;
    result["breach_count"]=static_cast<double>(count);result["breach_rate"]=observed;result["expected_breach_rate"]=expected;
    result["expected_breach_count"]=observations*expected;result["breaches"]=hits;result["breach_indices"]=indices;
    result["longest_breach_run"]=static_cast<double>(longest_run);
    result["mean_exceedance_over_var"]=count?Value(excess_sum/count):Value();
    result["maximum_exceedance_over_var"]=count?Value(maximum_excess):Value();
    result["mean_loss_on_breach"]=count?Value(breach_loss_sum/count):Value();
    result["kupiec_lr"]=coverage_lr;result["kupiec_p_value"]=coverage_p;result["reject_unconditional_coverage"]=coverage_p<level;
    result["transition_counts"]=counts;result["transition_probabilities"]=probabilities;result["independence_estimable"]=estimable;
    result["independence_lr"]=Value();result["independence_p_value"]=Value();result["reject_independence"]=Value();
    result["conditional_coverage_lr"]=Value();result["conditional_coverage_p_value"]=Value();result["reject_conditional_coverage"]=Value();
    Value warnings=Value::array();
    if(estimable){
        double p01=static_cast<double>(transitions[0][1])/from_zero,p11=static_cast<double>(transitions[1][1])/from_one;
        double restricted=bernoulli_log_likelihood(next_zero,next_one,transition_rate);
        double unrestricted=bernoulli_log_likelihood(transitions[0][0],transitions[0][1],p01)+bernoulli_log_likelihood(transitions[1][0],transitions[1][1],p11);
        double independence_lr=std::max(0.0,2*(unrestricted-restricted));
        double independence_p=std::erfc(std::sqrt(independence_lr/2));
        double joint_lr=coverage_lr+independence_lr,joint_p=std::exp(-joint_lr/2);
        result["independence_lr"]=independence_lr;result["independence_p_value"]=independence_p;result["reject_independence"]=independence_p<level;
        result["conditional_coverage_lr"]=joint_lr;result["conditional_coverage_p_value"]=joint_p;result["reject_conditional_coverage"]=joint_p<level;
        if(p01==0 || p01==1 || p11==0 || p11==1)warnings.a.emplace_back("A fitted transition probability lies on a boundary; chi-square asymptotics may be unreliable.");
    }else{
        result["independence_unavailable_reason"]=from_zero==0 || from_one==0?"At least one originating breach state was never observed; its transition probability is unidentifiable.":"All transition outcomes are identical; no transition-outcome variation identifies a regular independence comparison.";
    }
    if(count==0 || count==observations)warnings.a.emplace_back("Observed coverage lies on a boundary. Kupiec LR uses continuous 0*log(0)=0 limits, but its chi-square p value is asymptotic and not an exact small-sample binomial test.");
    if(observations*expected<5 || count<5 || zero<5)warnings.a.emplace_back("Few expected or observed observations in a breach category: finite-sample power and chi-square calibration may be poor; no model approval follows from non-rejection.");
    result["warnings"]=warnings;
    result["likelihood_convention"]="Kupiec uses all n hits; independence uses n-1 first-order transitions conditional on the initial hit; conventional conditional-coverage LR is their sum. Chi-square survival degrees of freedom are1,1,2 respectively.";
    result["alignment_requirement"]="Index t loss must match an ex-ante one-period VaR forecast made before that loss period. Inputs share loss sign and units. Strict loss>VaR is a breach; equality is not. Array indices do not verify forecast timestamps or information availability.";
    result["validation_limit"]="Tests concern a single VaR quantile with constant nominal confidence and nonoverlapping one-period outcomes. They do not calibrate expected shortfall, severity, full distributions, or regulatory capital. Passing is non-rejection, not evidence of safety or correct specification.";
    return result;
}

} // namespace ql_risk_validation
