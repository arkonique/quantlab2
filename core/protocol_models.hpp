#pragma once
#include <set>

// Nested chronological research and explicit cash/share execution ledgers.
namespace ql_protocol {

inline Value matrix_json(const Matrix& matrix) {
    Value out = Value::array();
    for (const auto& row : matrix) out.a.emplace_back(row);
    return out;
}

inline Vec index_values(const std::vector<size_t>& indices) {
    Vec out; for (size_t index : indices) out.push_back(static_cast<double>(index)); return out;
}

struct RidgeFit {
    Vec means, scales, coefficients;
    double intercept = 0;
    double diagonal_ratio = 0;
    double predict(const Vec& row) const {
        double value = intercept;
        for (size_t j=0;j<row.size();++j) value += coefficients[j]*row[j];
        require(std::isfinite(value), "ridge prediction overflow");
        return value;
    }
};

inline RidgeFit fit_ridge(const Matrix& x, const Vec& y,
                          const std::vector<size_t>& indices, double alpha) {
    size_t d = x[0].size(), n = indices.size();
    require(n >= d+2 && alpha > 0 && alpha <= 1e12, "ridge needs d+2 training rows and alpha in (0,1e12]");
    RidgeFit fit{Vec(d,0),Vec(d,0),Vec(d,0)};
    double ym = 0;
    for (size_t i : indices) {
        ym += y[i]/n;
        for(size_t j=0;j<d;++j) fit.means[j] += x[i][j]/n;
    }
    for(size_t i : indices) for(size_t j=0;j<d;++j) {
        double delta=x[i][j]-fit.means[j]; fit.scales[j] += delta*delta/n;
    }
    for(double& scale : fit.scales) { scale=std::sqrt(scale); if(scale<1e-14) scale=1; }
    Matrix a(n+d,Vec(d,0)); Vec b(n+d,0);
    for(size_t i=0;i<n;++i) {
        b[i]=y[indices[i]]-ym;
        for(size_t j=0;j<d;++j) a[i][j]=(x[indices[i]][j]-fit.means[j])/fit.scales[j];
    }
    for(size_t j=0;j<d;++j) a[n+j][j]=std::sqrt(alpha);
    // Augmented least squares avoids normal-equation condition-number squaring.
    double smallest=std::numeric_limits<double>::infinity(),largest=0;
    for(size_t j=0;j<d;++j) {
        double norm=0; for(size_t i=j;i<a.size();++i) norm=std::hypot(norm,a[i][j]);
        require(norm>0 && std::isfinite(norm),"ridge augmented design has invalid scale");
        double diagonal=-std::copysign(norm,a[j][j]);
        Vec h(a.size()-j);
        for(size_t i=j;i<a.size();++i) h[i-j]=a[i][j];
        h[0]-=diagonal;
        double hnorm=0;for(double value:h) hnorm=std::hypot(hnorm,value);
        require(hnorm>0 && std::isfinite(hnorm),"ridge Householder reflector failed");
        for(double& value:h) value/=hnorm;
        for(size_t column=j;column<d;++column) {
            double projection=0;for(size_t i=j;i<a.size();++i) projection+=h[i-j]*a[i][column];
            for(size_t i=j;i<a.size();++i) a[i][column]-=2*h[i-j]*projection;
        }
        double projection=0;for(size_t i=j;i<a.size();++i) projection+=h[i-j]*b[i];
        for(size_t i=j;i<a.size();++i) b[i]-=2*h[i-j]*projection;
        smallest=std::min(smallest,std::abs(a[j][j]));largest=std::max(largest,std::abs(a[j][j]));
    }
    require(smallest>1e-12*largest,"ridge augmented system is too ill-conditioned; increase regularization");
    Vec beta(d,0);
    for(size_t jj=d;jj>0;--jj) {
        size_t j=jj-1;double value=b[j];
        for(size_t k=j+1;k<d;++k) value-=a[j][k]*beta[k];
        beta[j]=value/a[j][j];
    }
    fit.intercept=ym;
    for(size_t j=0;j<d;++j) {
        fit.coefficients[j]=beta[j]/fit.scales[j];
        fit.intercept-=fit.coefficients[j]*fit.means[j];
    }
    fit.diagonal_ratio=smallest/largest;
    require(std::isfinite(fit.intercept),"ridge intercept overflow");
    return fit;
}

inline Value fit_json(const RidgeFit& fit) {
    Value out=Value::object();out["means"]=fit.means;out["scales"]=fit.scales;
    out["coefficients_original_units"]=fit.coefficients;out["intercept"]=fit.intercept;
    out["qr_diagonal_ratio"]=fit.diagonal_ratio;return out;
}

inline Value nested_research(const Value& p) {
    Matrix features=ql_stats::matrix_input(p.at("features"),"features",12,16);
    const size_t n=features.size(),d=features[0].size();
    Vec targets=vector(p.at("targets"),"targets",n,n);
    Vec label_end(n),available(n);
    for(size_t i=0;i<n;++i){label_end[i]=static_cast<double>(i+1);available[i]=static_cast<double>(i);}
    if(p.has("label_end")) label_end=vector(p.at("label_end"),"label_end",n,n);
    if(p.has("feature_available_indices")) available=vector(p.at("feature_available_indices"),"feature_available_indices",n,n);
    for(size_t i=0;i<n;++i) {
        require(label_end[i]>=i && label_end[i]<=1e9 && label_end[i]==std::floor(label_end[i]),"label_end must be integer information endpoints no earlier than the observation row");
        require(available[i]>=i && available[i]<=1e9 && available[i]==std::floor(available[i]),"feature availability must be integer and no earlier than its observation row");
    }
    int train=integer(p,"outer_train_size",120,8,10000),test=integer(p,"outer_test_size",30,1,10000);
    int inner=integer(p,"inner_splits",3,2,10),gap=integer(p,"gap",0,0,10000);
    require(static_cast<size_t>(train)<n,"need observations after the first outer training window");
    Vec alphas=p.has("ridge_alphas")?vector(p.at("ridge_alphas"),"ridge_alphas",1,20):Vec{.01,.1,1};
    for(double alpha:alphas)require(alpha>0&&alpha<=1e12,"ridge_alphas must lie in (0,1e12]");
    std::sort(alphas.begin(),alphas.end());alphas.erase(std::unique(alphas.begin(),alphas.end()),alphas.end());
    size_t outer_count=(n-train+test-1)/test;
    require(outer_count<=100 && static_cast<double>(outer_count)*inner*alphas.size()*train*d*d<=200000000,"nested research operation budget exceeded");
    Value predictions=Value::array();for(size_t i=0;i<n;++i)predictions.a.emplace_back();
    Value folds=Value::array();Vec evaluated_predictions,evaluated_targets,evaluated_indices;
    for(size_t begin=train;begin<n;begin+=test) {
        size_t end=std::min(begin+test,n),start=begin-train;
        struct InnerFold{std::vector<size_t> train,validation;};
        std::vector<InnerFold> inner_folds;Value inner_log=Value::array();
        for(int fold=0;fold<inner;++fold) {
            size_t validation_begin=start+static_cast<size_t>(train)*(fold+1)/(inner+1);
            size_t validation_end=start+static_cast<size_t>(train)*(fold+2)/(inner+1);
            InnerFold split;
            for(size_t i=start;i<validation_begin;++i)
                if(available[i]<=i && label_end[i]<static_cast<double>(validation_begin)-gap)split.train.push_back(i);
            for(size_t i=validation_begin;i<validation_end;++i)
                if(available[i]<=i && label_end[i]<static_cast<double>(begin)-gap)split.validation.push_back(i);
            Value item=Value::object();item["inner_fold"]=fold;
            item["validation_start"]=static_cast<double>(validation_begin);item["validation_end"]=static_cast<double>(validation_end);
            item["training_label_cutoff_exclusive"]=static_cast<double>(validation_begin)-gap;item["selection_label_cutoff_exclusive"]=static_cast<double>(begin)-gap;
            item["train_indices"]=index_values(split.train);item["validation_indices"]=index_values(split.validation);
            item["usable"]=split.train.size()>=d+2&&!split.validation.empty();
            inner_log.a.push_back(item);inner_folds.push_back(std::move(split));
        }
        double best=std::numeric_limits<double>::infinity(),selected=0;
        Value candidates=Value::array();bool selected_any=false;
        for(double alpha:alphas) {
            Value trial=Value::object(),scores=Value::array();double sse=0;size_t observations=0;bool failed=false;
            for(size_t k=0;k<inner_folds.size();++k) {
                const auto& split=inner_folds[k];
                if(split.train.size()<d+2||split.validation.empty())continue;
                Value score=Value::object();score["inner_fold"]=static_cast<double>(k);
                try {
                    RidgeFit fit=fit_ridge(features,targets,split.train,alpha);double error=0;
                    for(size_t i:split.validation){double residual=targets[i]-fit.predict(features[i]);error+=residual*residual;}
                    require(std::isfinite(error),"inner validation squared error overflow");
                    sse+=error;observations+=split.validation.size();
                    score["mse"]=error/split.validation.size();score["observations"]=static_cast<double>(split.validation.size());score["fitted_transform"]=fit_json(fit);
                } catch(const std::invalid_argument& error) {failed=true;score["error"]=error.what();}
                scores.a.push_back(score);
            }
            bool eligible=!failed&&observations>0;
            trial["alpha"]=alpha;trial["inner_scores"]=scores;trial["eligible"]=eligible;
            trial["validation_observations"]=static_cast<double>(observations);
            trial["pooled_validation_mse"]=eligible?Value(sse/observations):Value();
            if(eligible&&(!selected_any||sse/observations<best-1e-15)) {selected_any=true;best=sse/observations;selected=alpha;}
            candidates.a.push_back(trial);
        }
        require(selected_any,"no usable purged inner validation folds; increase training window or shorten label horizon/features");
        std::vector<size_t> outer_train;
        for(size_t i=start;i<begin;++i)if(available[i]<=i&&label_end[i]<static_cast<double>(begin)-gap)outer_train.push_back(i);
        RidgeFit fit=fit_ridge(features,targets,outer_train,selected);
        Value outer_predictions=Value::array();double squared=0,absolute=0;size_t scored=0,skipped=0;
        for(size_t i=begin;i<end;++i) {
            if(available[i]>i){++skipped;continue;}
            double prediction=fit.predict(features[i]);predictions.a[i]=prediction;
            Value item=Value::object();item["index"]=static_cast<double>(i);item["prediction"]=prediction;
            bool mature=label_end[i]<n;
            item["target_mature_by_input_end"]=mature;
            if(mature) {
                double residual=targets[i]-prediction;squared+=residual*residual;absolute+=std::abs(residual);++scored;
                evaluated_predictions.push_back(prediction);evaluated_targets.push_back(targets[i]);evaluated_indices.push_back(static_cast<double>(i));
            }
            outer_predictions.a.push_back(item);
        }
        Value fold=Value::object();fold["outer_fold"]=static_cast<double>(folds.a.size());
        fold["train_start"]=static_cast<double>(start);fold["test_start"]=static_cast<double>(begin);fold["test_end"]=static_cast<double>(end);
        fold["outer_train_indices"]=index_values(outer_train);fold["inner_folds"]=inner_log;fold["candidate_trials"]=candidates;
        fold["selected_alpha"]=selected;fold["selected_inner_mse"]=best;fold["fitted_transform"]=fit_json(fit);
        fold["predictions"]=outer_predictions;fold["scored_observations"]=static_cast<double>(scored);fold["skipped_unavailable_features"]=static_cast<double>(skipped);
        fold["outer_mse"]=scored?Value(squared/scored):Value();fold["outer_mae"]=scored?Value(absolute/scored):Value();
        folds.a.push_back(fold);
    }
    double sse=0,absolute=0,tss=0;
    if(!evaluated_targets.empty()) {
        double average=mean(evaluated_targets);
        for(size_t i=0;i<evaluated_targets.size();++i){double e=evaluated_targets[i]-evaluated_predictions[i];sse+=e*e;absolute+=std::abs(e);tss+=(evaluated_targets[i]-average)*(evaluated_targets[i]-average);}
    }
    Value out=Value::object();out["folds"]=folds;out["predictions"]=predictions;out["evaluated_indices"]=evaluated_indices;
    out["scored_observations"]=static_cast<double>(evaluated_targets.size());
    out["out_of_sample_mse"]=evaluated_targets.empty()?Value():Value(sse/evaluated_targets.size());
    out["out_of_sample_mae"]=evaluated_targets.empty()?Value():Value(absolute/evaluated_targets.size());
    out["out_of_sample_r_squared"]=tss>0?Value(1-sse/tss):Value();out["ridge_alphas"]=alphas;
    out["converged"]=true;
    out["protocol"]="Rolling outer holdouts; each alpha is selected by pooled forward inner validation MSE. Every fit learns feature means/scales from its own training rows only. Closed label endpoints must mature strictly before validation/test start minus gap. Features unavailable at their observation row are excluded. Complete candidate scores and fitted transforms are retained.";
    out["validation_limit"]="Predictive squared-error protocol, not a trading P&L backtest. Input feature construction and label endpoints are user assertions. Scoring uses only targets matured by the final supplied index. Multiple experiments outside this trial grid, cross-entity dependence and market/universe completeness remain separate controls.";
    return out;
}

inline Matrix optional_matrix(const Value& p,const std::string& key,size_t rows,size_t columns,double fallback) {
    if(!p.has(key))return Matrix(rows,Vec(columns,fallback));
    Matrix output=ql_stats::matrix_input(p.at(key),key,rows,columns);
    require(output.size()==rows&&output[0].size()==columns,key+" shape must match prices");return output;
}

inline Value execution_backtest(const Value& p) {
    Matrix prices=ql_stats::matrix_input(p.at("prices"),"prices",3,50);
    size_t n=prices.size(),d=prices[0].size();require(n*d<=200000,"execution simulation exceeds 200000 cells");
    Matrix volumes=ql_stats::matrix_input(p.at("volumes"),"volumes",n,d);
    require(volumes.size()==n&&volumes[0].size()==d,"volumes shape must match prices");
    Matrix splits=optional_matrix(p,"split_ratios",n,d,1),dividends=optional_matrix(p,"dividends",n,d,0),ages=optional_matrix(p,"quote_age",n,d,0);
    std::string basis=string(p,"price_basis","raw");require(basis=="raw"||basis=="adjusted","price_basis must be raw or adjusted");
    require(basis=="raw"||(!p.has("split_ratios")&&!p.has("dividends")),"adjusted prices cannot also apply split/dividend actions");
    double participation=number(p,"max_participation",.1),commission=number(p,"commission_bps",1)/10000,halfspread=number(p,"spread_bps",5)/20000;
    double eta=number(p,"impact_coefficient",.1),initial=number(p,"initial_cash",100000),cash_rate=number(p,"cash_return_per_period",0),max_age=number(p,"max_quote_age",0);
    require(participation>0&&participation<=1&&commission>=0&&halfspread>=0&&commission+halfspread<.5&&eta>=0&&eta<=10&&initial>0&&cash_rate>-1&&max_age>=0,"invalid execution/cash parameters");
    Vec volatility=p.has("daily_volatility")?vector(p.at("daily_volatility"),"daily_volatility",d,d):Vec(d,.02);
    for(double v:volatility)require(v>=0&&v<=5,"daily_volatility must lie in [0,5]");
    std::vector<std::vector<bool>> tradable(n,std::vector<bool>(d,true));
    if(p.has("tradable")) {
        const auto& mask=p.at("tradable");require(mask.kind==Value::Array&&mask.a.size()==n,"tradable shape must match prices");
        for(size_t t=0;t<n;++t){require(mask.a[t].kind==Value::Array&&mask.a[t].a.size()==d,"tradable shape must match prices");for(size_t j=0;j<d;++j){require(mask.a[t].a[j].kind==Value::Bool,"tradable entries must be booleans");tradable[t][j]=mask.a[t].a[j].b;}}
    }
    for(size_t t=0;t<n;++t)for(size_t j=0;j<d;++j) {
        require(prices[t][j]>=0&&(t||prices[t][j]>0)&&volumes[t][j]>=0&&splits[t][j]>0&&dividends[t][j]>=0&&ages[t][j]>=0,"invalid price/volume/action/quote age");
        if(t==0)require(splits[t][j]==1&&dividends[t][j]==0,"first price row cannot apply an action without prior holdings");
        if(t&&prices[t-1][j]==0)require(prices[t][j]==0&&dividends[t][j]==0&&splits[t][j]==1,"total-loss delisting must be absorbing without later actions");
    }
    const auto& target_json=p.at("target_weights");require(target_json.kind==Value::Array&&target_json.a.size()==n,"target_weights requires one row per price close, null for no new signal");
    std::vector<Vec> targets(n);
    for(size_t t=0;t<n;++t)if(target_json.a[t].kind!=Value::Null) {
        targets[t]=vector(target_json.a[t],"target row",d,d);double sum=0;
        for(double w:targets[t]){require(w>=0&&w<=1,"execution is long-only, target weights must lie in [0,1]");sum+=w;}
        require(sum<=1+1e-12,"target weights cannot borrow cash");if(sum>1)for(double& w:targets[t])w/=sum;
    }
    Vec availability(n);for(size_t i=0;i<n;++i)availability[i]=static_cast<double>(i);
    if(p.has("availability_indices"))availability=vector(p.at("availability_indices"),"availability_indices",n,n);
    for(size_t i=0;i<n;++i)require(availability[i]>=i&&availability[i]<=1e9&&availability[i]==std::floor(availability[i]),"invalid signal availability index");
    int lag=integer(p,"execution_lag",1,1,100000);bool liquidate=boolean(p,"liquidate_final",false);
    std::vector<size_t> publications;for(size_t t=0;t<n;++t)if(!targets[t].empty())publications.push_back(t);
    std::stable_sort(publications.begin(),publications.end(),[&](size_t a,size_t b){return availability[a]==availability[b]?a<b:availability[a]<availability[b];});
    size_t cursor=0;int active=-1;Vec shares(d,0),desired(d,0),equity{initial},cash_curve{initial},returns,dividend_curve{0};
    Matrix holdings{shares},open_orders(1,Vec(d,0));Value trades=Value::array(),orders=Value::array(),actions=Value::array();
    double cash=initial,total_commission=0,total_spread=0,total_impact=0,total_dividends=0,total_interest=0;size_t stale_marks=0;
    for(size_t t=1;t<n;++t) {
        double interest=cash*cash_rate;cash+=interest;total_interest+=interest;double dividend_cash=0;
        for(size_t j=0;j<d;++j) {
            shares[j]*=splits[t][j];desired[j]*=splits[t][j];double payment=shares[j]*dividends[t][j];cash+=payment;dividend_cash+=payment;
            if(splits[t][j]!=1||dividends[t][j]!=0){Value action=Value::object();action["index"]=static_cast<double>(t);action["asset"]=static_cast<double>(j);action["split_ratio"]=splits[t][j];action["dividend_cash"]=payment;action["shares_after_split"]=shares[j];actions.a.push_back(action);}
            if(ages[t][j]>max_age&&shares[j]>0)++stale_marks;
        }
        total_dividends+=dividend_cash;
        double marked=cash;for(size_t j=0;j<d;++j)marked+=shares[j]*prices[t][j];
        require(marked>=0&&std::isfinite(marked),"execution portfolio equity became invalid");
        int eligible=active;while(cursor<publications.size()&&availability[publications[cursor]]+lag<=t){eligible=static_cast<int>(publications[cursor]);++cursor;}
        bool terminal=liquidate&&t+1==n;
        if(eligible!=active||terminal) {
            Vec target=terminal?Vec(d,0):targets[static_cast<size_t>(eligible)];
            for(size_t j=0;j<d;++j){require(prices[t][j]>0||target[j]==0,"cannot target a zero-price delisted asset");desired[j]=prices[t][j]>0?target[j]*marked/prices[t][j]:0;}
            Value order=Value::object();order["index"]=static_cast<double>(t);order["signal_index"]=terminal?Value():Value(eligible);order["desired_shares"]=desired;order["reason"]=terminal?"capacity_constrained_terminal_liquidation":"new_published_target";orders.a.push_back(order);active=eligible;
        }
        Vec fills(d,0),participations(d,0);double bar_commission=0,bar_spread=0,bar_impact=0;
        auto impact_rate=[&](size_t j,double quantity){return quantity>0&&volumes[t][j]>0?eta*volatility[j]*std::sqrt(quantity/volumes[t][j]):0.;};
        auto expense=[&](size_t j,double quantity){return quantity*prices[t][j]*(commission+halfspread+impact_rate(j,quantity));};
        auto record=[&](size_t j,double signed_quantity) {
            double absolute=std::abs(signed_quantity),notional=absolute*prices[t][j],impact=impact_rate(j,absolute);
            require(commission+halfspread+impact<1,"execution cost model implies a nonpositive sell price; revise impact parameters");
            double com=notional*commission,spr=notional*halfspread,imp=notional*impact;
            cash-=signed_quantity*prices[t][j]+com+spr+imp;shares[j]+=signed_quantity;
            if(std::abs(shares[j])<1e-12)shares[j]=0;
            bar_commission+=com;bar_spread+=spr;bar_impact+=imp;fills[j]=signed_quantity;participations[j]=absolute/volumes[t][j];
            Value trade=Value::object();trade["index"]=static_cast<double>(t);trade["asset"]=static_cast<double>(j);trade["signal_index"]=active>=0?Value(active):Value();trade["quantity"]=signed_quantity;trade["mid_price"]=prices[t][j];trade["effective_price_ex_commission"]=prices[t][j]*(1+(signed_quantity>0?1.:-1.)*(halfspread+impact));trade["commission"]=com;trade["spread_cost"]=spr;trade["impact_cost"]=imp;trade["participation"]=absolute/volumes[t][j];trade["cash_after_fill"]=cash;trades.a.push_back(trade);
        };
        Vec buy(d,0);
        for(size_t j=0;j<d;++j) {
            if(!tradable[t][j]||ages[t][j]>max_age||volumes[t][j]==0||prices[t][j]==0)continue;
            double order=desired[j]-shares[j],capacity=participation*volumes[t][j];
            if(order< -1e-12)record(j,-std::min({-order,capacity,shares[j]}));
            else if(order>1e-12)buy[j]=std::min(order,capacity);
        }
        auto buy_cost=[&](double scale){double needed=0;for(size_t j=0;j<d;++j)if(buy[j]>0){double q=buy[j]*scale;needed+=q*prices[t][j]+expense(j,q);}return needed;};
        double scale=1;
        if(buy_cost(1)>cash){double lo=0,hi=1;for(int i=0;i<80;++i){double mid=(lo+hi)/2;if(buy_cost(mid)>cash)hi=mid;else lo=mid;}scale=lo;}
        for(size_t j=0;j<d;++j)if(buy[j]*scale>1e-12)record(j,buy[j]*scale);
        require(cash>=-1e-7*std::max(1.,initial),"execution cash constraint violated");if(cash<0)cash=0;
        double post=cash;Vec pending(d);
        for(size_t j=0;j<d;++j){post+=shares[j]*prices[t][j];pending[j]=desired[j]-shares[j];}
        require(post>=0&&std::isfinite(post),"execution post-trade equity invalid");
        returns.push_back(equity.back()>0?post/equity.back()-1:0);equity.push_back(post);cash_curve.push_back(cash);holdings.push_back(shares);open_orders.push_back(pending);dividend_curve.push_back(dividend_cash);
        total_commission+=bar_commission;total_spread+=bar_spread;total_impact+=bar_impact;
    }
    Value rp=Value::object();rp["returns"]=returns;rp["confidence"]=number(p,"confidence",.95);rp["periods_per_year"]=number(p,"periods_per_year",252);
    Value out=risk(rp);out["equity_curve"]=equity;out["cash_curve"]=cash_curve;out["shares"]=matrix_json(holdings);out["open_orders"]=matrix_json(open_orders);out["returns"]=returns;out["trades"]=trades;out["order_events"]=orders;out["corporate_actions"]=actions;out["dividend_cash_curve"]=dividend_curve;
    out["total_commission"]=total_commission;out["total_spread_cost"]=total_spread;out["total_impact_cost"]=total_impact;out["total_cost"]=total_commission+total_spread+total_impact;out["total_dividends"]=total_dividends;out["total_cash_interest"]=total_interest;out["final_equity"]=equity.back();out["stale_position_marks"]=static_cast<double>(stale_marks);
    double open=0;for(double q:shares)open+=std::abs(q);out["terminal_liquidation_complete"]=liquidate?Value(open<1e-10):Value();
    out["execution"]="Published targets activate after positive lag; desired share orders are fixed at activation and carried subject to realized-bar volume caps. New targets supersede unfinished orders. Sells precede proportionally cash-scaled buys. Splits adjust holdings and open orders; dividends pay per post-split held share before trades. Terminal liquidation remains subject to capacity.";
    out["validation_limit"]="Long-only fractional shares and nonnegative cash; no borrow/shorting, permanent impact, stochastic queue/fill probability or endogenous volume. daily_volatility is a supplied daily-bar fractional volatility, not calibrated here. Capacity uses realized daily-bar volume retrospectively, so this is a bar simulation, not a live order-book execution system. Stale/tradable masks block fills but supplied stale marks still value holdings; no prices are silently filled. Impact coefficients and raw corporate actions remain user/provider assertions.";
    return out;
}

inline Value revalue_model(const std::string& model,const Value& parameters) {
    static const std::map<std::string,std::set<std::string>> fields{
        {"pricing",{"spot","strike","rate","dividend","volatility","maturity","option"}},
        {"heston",{"spot","strike","rate","dividend","maturity","option","initial_variance","kappa","theta","vol_of_vol","rho","integration_limit","integration_steps","tolerance"}},
        {"option_models",{"model","forward","strike","volatility","maturity","discount_factor","option","shift"}},
        {"bond",{"cashflow_times","cashflows","curve_times","discount_factors","accrued","yield_frequency","market_price","extrapolate"}},
        {"swap",{"payment_times","accruals","curve_times","discount_factors","fixed_rate","notional","payer","spread","start_time","projection_times","projection_discounts","extrapolate"}},
        {"credit_survival",{"hazard_times","hazard_rates","rate","curve_times","discount_factors","cashflow_times","cashflows","maturity","notional","recovery_rate","query_times","cds_payment_times","cds_accruals","cds_spread","premium_accrual_on_default","extrapolate","extrapolate_hazard"}}
    };
    auto contract=fields.find(model);require(contract!=fields.end(),"unsupported full-revaluation model");
    for(const auto& entry:parameters.o)require(contract->second.count(entry.first)>0,"unknown "+model+" position parameter: "+entry.first);
    if(model=="pricing")return pricing(parameters);
    if(model=="heston")return ql_advanced::heston(parameters);
    if(model=="option_models")return ql_rates::option_models(parameters);
    if(model=="bond")return ql_rates::bond(parameters);
    if(model=="swap")return ql_rates::swap(parameters);
    if(model=="credit_survival")return ql_advanced::credit_survival(parameters);
    throw std::invalid_argument("unsupported full-revaluation model");
}

inline std::string valuation_field(const std::string& model) {
    if(model=="bond")return "dirty_price";if(model=="swap")return "pv";if(model=="credit_survival")return "defaultable_bond_pv";return "price";
}

inline Value shocked_parameters(const std::string& model,Value p,const Value& shocks) {
    require(shocks.kind==Value::Object,"scenario shocks must be an object");
    const std::set<std::string> allowed{"spot_relative","rate_shift","volatility_shift","hazard_multiplier"};
    for(const auto& entry:shocks.o)require(allowed.count(entry.first)>0,"unknown scenario shock: "+entry.first);
    double spot=number(shocks,"spot_relative",0),rate=number(shocks,"rate_shift",0),vol=number(shocks,"volatility_shift",0),hazard=number(shocks,"hazard_multiplier",1);
    require(spot>-1&&hazard>=0&&std::abs(rate)<=10&&std::abs(vol)<=10,"invalid scenario shock bounds");
    bool equity=model=="pricing"||model=="heston",forward=model=="option_models",curved=model=="bond"||model=="swap"||model=="credit_survival";
    if(equity)p["spot"]=number(p,"spot",100)*(1+spot);
    if(forward)p["forward"]=number(p,"forward",100)*(1+spot);
    if(model=="heston") {
        double initial=std::sqrt(number(p,"initial_variance",.04))+vol,longrun=std::sqrt(number(p,"theta",.04))+vol;
        require(initial>=0&&longrun>=0,"volatility shock produces negative root variance");p["initial_variance"]=initial*initial;p["theta"]=longrun*longrun;
    } else if(equity||forward) {double v=number(p,"volatility",.2)+vol;require(v>=0,"scenario volatility must remain nonnegative");p["volatility"]=v;}
    if(equity)p["rate"]=number(p,"rate",.05)+rate;
    if(forward)p["discount_factor"]=number(p,"discount_factor",1)*std::exp(-rate*number(p,"maturity",1));
    if(curved) {
        if(p.has("curve_times")) {
            Vec times=vector(p.at("curve_times"),"curve_times"),discounts=vector(p.at("discount_factors"),"discount_factors",times.size(),times.size());
            for(size_t i=0;i<times.size();++i)discounts[i]*=std::exp(-rate*times[i]);p["discount_factors"]=discounts;
        } else if(model=="credit_survival")p["rate"]=number(p,"rate",.03)+rate;
        if(model=="swap"&&p.has("projection_times")) {
            Vec times=vector(p.at("projection_times"),"projection_times"),discounts=vector(p.at("projection_discounts"),"projection_discounts",times.size(),times.size());
            for(size_t i=0;i<times.size();++i)discounts[i]*=std::exp(-rate*times[i]);p["projection_discounts"]=discounts;
        }
    }
    if(model=="credit_survival") {Vec hazards=vector(p.at("hazard_rates"),"hazard_rates");for(double& h:hazards)h*=hazard;p["hazard_rates"]=hazards;}
    return p;
}

inline Value portfolio_revalue(const Value& p) {
    const auto& positions=p.at("positions"),scenarios=p.at("scenarios");
    require(positions.kind==Value::Array&&positions.a.size()>=1&&positions.a.size()<=200,"positions requires 1..200 instrument specifications");
    require(scenarios.kind==Value::Array&&scenarios.a.size()>=1&&scenarios.a.size()<=100&&positions.a.size()*scenarios.a.size()<=5000,"scenario repricing budget exceeded");
    Vec values,quantities;Value baseline=Value::array();double base_total=0;bool converged=true;
    size_t heston_count=0;
    for(const auto& position:positions.a) {
        require(position.kind==Value::Object&&position.has("params")&&position.at("params").kind==Value::Object,"position requires model and params object");
        for(const auto& entry:position.o)require(entry.first=="model"||entry.first=="params"||entry.first=="quantity","unknown position field: "+entry.first);
        std::string model=string(position,"model","");if(model=="heston")++heston_count;
        double quantity=number(position,"quantity",1);require(std::abs(quantity)<=1e12,"position quantity exceeds bounds");
        Value value=revalue_model(model,position.at("params"));double unit=value.at(valuation_field(model)).n;
        if(value.has("converged")&&!value.at("converged").b)converged=false;
        quantities.push_back(quantity);values.push_back(unit);base_total+=quantity*unit;
        Value item=Value::object();item["model"]=model;item["quantity"]=quantity;item["unit_value"]=unit;item["position_value"]=quantity*unit;baseline.a.push_back(item);
    }
    require(heston_count*(scenarios.a.size()+1)<=100,"Heston scenario repricing limited to 100 instrument-scenarios");
    Value output_scenarios=Value::array();
    for(size_t s=0;s<scenarios.a.size();++s) {
        const auto& scenario=scenarios.a[s];require(scenario.kind==Value::Object&&scenario.has("shocks"),"scenario requires shocks object");
        for(const auto& entry:scenario.o)require(entry.first=="name"||entry.first=="shocks","unknown scenario field: "+entry.first);
        Value pnl=Value::array(),position_values=Value::array();double total=0;
        for(size_t i=0;i<positions.a.size();++i) {
            const auto& position=positions.a[i];std::string model=string(position,"model","");
            Value shocked=shocked_parameters(model,position.at("params"),scenario.at("shocks"));
            Value result=revalue_model(model,shocked);double unit=result.at(valuation_field(model)).n;
            if(result.has("converged")&&!result.at("converged").b)converged=false;
            position_values.a.emplace_back(quantities[i]*unit);pnl.a.emplace_back(quantities[i]*(unit-values[i]));total+=quantities[i]*unit;
        }
        Value result=Value::object();result["name"]=string(scenario,"name","scenario_"+std::to_string(s));result["position_values"]=position_values;result["position_pnl"]=pnl;result["portfolio_value"]=total;result["portfolio_pnl"]=total-base_total;result["relative_pnl"]=std::abs(base_total)>1e-14?Value((total-base_total)/base_total):Value();output_scenarios.a.push_back(result);
    }
    Value out=Value::object();out["baseline_positions"]=baseline;out["baseline_value"]=base_total;out["scenarios"]=output_scenarios;out["converged"]=converged;
    out["validation_limit"]="Instantaneous same-currency full repricing with supplied instrument specifications; no time roll, FX conversion, funding, closeout/netting, XVA or scenario probability. Global spot/vol shocks apply only to supported equity/forward options, hazard multipliers only to credit, and rate shifts to supported rate/discount exposures; zero exposure to an irrelevant factor leaves that model unchanged. Heston volatility shifts apply to sqrt(initial_variance) and sqrt(theta), not vol-of-vol. Rate shocks shift continuous-zero curves and supplied swap projection curves together; forward-option discounting changes while its supplied forward is independently shocked.";
    return out;
}

} // namespace ql_protocol
