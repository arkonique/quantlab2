#pragma once

// Research validation and attribution. Included after the shared numerical primitives.
namespace ql_research {

double normal_quantile(double probability) {
    require(probability > 0 && probability < 1, "normal probability must lie in (0,1)");
    double lo = -12, hi = 12;
    for (int i = 0; i < 100; ++i) {
        double mid = (lo + hi) / 2;
        if (cdf(mid) < probability) lo = mid; else hi = mid;
    }
    return (lo + hi) / 2;
}

double empirical_quantile(Vec values, double probability) {
    require(!values.empty(), "quantile requires observations");
    std::sort(values.begin(), values.end());
    double index = probability * (values.size() - 1);
    size_t lower = static_cast<size_t>(std::floor(index));
    size_t upper = std::min(lower + 1, values.size() - 1);
    return values[lower] + (index - lower) * (values[upper] - values[lower]);
}

Value multiple_testing(const Value& p) {
    Vec values = vector(p.at("p_values"), "p_values", 1, 100000);
    for (double v : values) require(v >= 0 && v <= 1, "p-values must lie in [0,1]");
    double alpha = number(p, "alpha", .05);
    require(alpha > 0 && alpha < 1, "alpha must lie in (0,1)");
    std::string method = string(p, "method", "by");
    require(method == "bh" || method == "by" || method == "holm", "method must be bh, by or holm");
    std::vector<size_t> order(values.size());
    std::iota(order.begin(), order.end(), 0);
    std::stable_sort(order.begin(), order.end(), [&](size_t a, size_t b) { return values[a] < values[b]; });
    Vec adjusted(values.size());
    if (method == "holm") {
        double previous = 0;
        for (size_t rank = 0; rank < order.size(); ++rank) {
            previous = std::min(1., std::max(previous, (values.size() - rank) * values[order[rank]]));
            adjusted[order[rank]] = previous;
        }
    } else {
        double dependence = 1;
        if (method == "by") {
            dependence = 0;
            for (size_t i = 1; i <= values.size(); ++i) dependence += 1. / i;
        }
        double next = 1;
        for (size_t j = order.size(); j > 0; --j) {
            size_t rank = j - 1;
            next = std::min(next, values[order[rank]] * values.size() * dependence / j);
            adjusted[order[rank]] = next;
        }
    }
    Value result = Value::object(), rejected = Value::array();
    int count = 0;
    for (double value : adjusted) { rejected.a.emplace_back(value <= alpha); if (value <= alpha) ++count; }
    result["method"] = method;
    result["alpha"] = alpha;
    result["adjusted_p_values"] = adjusted;
    result["rejected"] = rejected;
    result["rejection_count"] = count;
    result["inference_assumption"] = method == "bh" ? "BH FDR control assumes independence or suitable positive dependence; supply the complete planned testing family." : method == "by" ? "BY FDR correction permits arbitrary dependence; valid marginal p-values and the complete testing family are required." : "Holm controls family-wise error under arbitrary dependence when supplied marginal p-values are valid.";
    return result;
}

Value purged_cv(const Value& p) {
    Vec ends = vector(p.at("label_end"), "label_end", 2, 20000);
    Vec starts;
    if (p.has("label_start")) starts = vector(p.at("label_start"), "label_start", ends.size(), ends.size());
    else { starts.resize(ends.size()); std::iota(starts.begin(), starts.end(), 0.); }
    for (size_t i = 0; i < starts.size(); ++i) {
        require(starts[i] >= 0 && starts[i] <= 1e9 && starts[i] == std::floor(starts[i]), "label_start must be nonnegative integer time indices");
        require(ends[i] >= starts[i] && ends[i] <= 1e9 && ends[i] == std::floor(ends[i]), "label_end must be integer and not before its start");
        if (i) require(starts[i] >= starts[i - 1], "label_start must be chronologically sorted");
    }
    int splits = integer(p, "n_splits", static_cast<int>(std::min<size_t>(5, ends.size())), 2, static_cast<int>(std::min<size_t>(50, ends.size())));
    int embargo = integer(p, "embargo", 0, 0, 1000000);
    int gap = integer(p, "gap", 0, 0, 1000000);
    bool forward = boolean(p, "forward_only", true);
    Value folds = Value::array();
    for (int fold = 0; fold < splits; ++fold) {
        size_t begin = ends.size() * fold / splits;
        size_t end = ends.size() * (fold + 1) / splits;
        std::vector<std::pair<double,double>> intervals;
        double max_end = 0;
        for (size_t i = begin; i < end; ++i) {
            max_end = std::max(max_end, ends[i]);
            if (intervals.empty() || starts[i] > intervals.back().second) intervals.emplace_back(starts[i], ends[i]);
            else intervals.back().second = std::max(intervals.back().second, ends[i]);
        }
        Value train = Value::array(), test = Value::array(), purged = Value::array(), embargoed = Value::array(), future = Value::array();
        for (size_t i = 0; i < ends.size(); ++i) {
            if (i >= begin && i < end) { test.a.emplace_back(static_cast<double>(i)); continue; }
            if (forward && i >= begin) { future.a.emplace_back(static_cast<double>(i)); continue; }
            auto interval = std::lower_bound(intervals.begin(), intervals.end(), starts[i], [](const auto& pair, double t) { return pair.second < t; });
            bool overlap = interval != intervals.end() && interval->first <= ends[i];
            bool before_gap = starts[i] < starts[begin] && ends[i] >= starts[begin] - gap;
            if (overlap || before_gap) purged.a.emplace_back(static_cast<double>(i));
            else if (starts[i] > max_end && starts[i] <= max_end + embargo) embargoed.a.emplace_back(static_cast<double>(i));
            else train.a.emplace_back(static_cast<double>(i));
        }
        Value item = Value::object();
        item["fold"] = fold; item["train"] = train; item["test"] = test;
        item["purged"] = purged; item["embargoed"] = embargoed; item["excluded_future"] = future;
        item["usable"] = !train.a.empty();
        folds.a.push_back(item);
    }
    Value result = Value::object();
    result["folds"] = folds; result["n_splits"] = splits; result["forward_only"] = forward;
    result["interval_policy"] = "Closed label-information intervals: touching boundaries overlap. Gap/embargo use the input integer time-index units, not wall-clock days.";
    result["validation_limit"] = "Returns split indices only; does not fit models. The first forward fold can have no train rows. Feature construction, model fitting, tuning, and preprocessing must all remain inside each training fold. Nonforward CV uses future training observations and is not a causal walk-forward replay.";
    return result;
}

Value performance(const Value& p) {
    Vec returns = vector(p.at("returns"), "returns", 4, 200000);
    double ppy = number(p, "periods_per_year", 252), rf = number(p, "risk_free_per_period", 0);
    double confidence = number(p, "confidence", .95), threshold = number(p, "benchmark_sharpe", 0);
    require(ppy > 0 && ppy <= 1000000 && rf > -1, "invalid annualization or per-period risk-free return");
    require(confidence > 0 && confidence < 1, "confidence must lie in (0,1)");
    Vec excess = returns;
    for (size_t i = 0; i < returns.size(); ++i) {
        require(returns[i] >= -1, "simple returns must be >= -1"); excess[i] -= rf;
    }
    Value base = Value::object(); base["returns"] = returns; base["periods_per_year"] = ppy; base["confidence"] = confidence;
    Value result = risk(base);
    double total_return = result.at("total_return").n;
    double cagr = total_return <= -1 ? -1 : std::expm1(std::log1p(total_return)*ppy/returns.size());
    result["cagr"] = cagr;
    double drawdown = result.at("max_drawdown").n;
    result["calmar"] = drawdown < 0 ? Value(cagr/-drawdown) : Value();
    double avg = mean(excess), vol = std::sqrt(variance(excess));
    double population_var = 0, third = 0, fourth = 0, downside = 0;
    for (double value : excess) {
        double d = value - avg; population_var += d*d; third += d*d*d; fourth += d*d*d*d;
        downside += std::min(value, 0.) * std::min(value, 0.);
    }
    population_var /= excess.size(); third /= excess.size(); fourth /= excess.size(); downside /= excess.size();
    double skew = population_var > 0 ? third / std::pow(population_var, 1.5) : 0;
    double kurt = population_var > 0 ? fourth / (population_var * population_var) : 0;
    result["risk_free_per_period"] = rf;
    result["sortino"] = downside > 0 ? Value(avg / std::sqrt(downside) * std::sqrt(ppy)) : Value();
    result["skewness"] = population_var > 0 ? Value(skew) : Value();
    result["kurtosis_non_excess"] = population_var > 0 ? Value(kurt) : Value();
    result["sharpe"] = vol > 0 ? Value(avg / vol * std::sqrt(ppy)) : Value();
    result["probabilistic_sharpe"] = Value(); result["deflated_sharpe"] = Value();
    if (vol > 0) {
        double sr = avg / vol;
        double denominator = 1 - skew * sr + (kurt - 1) * sr * sr / 4;
        if (denominator > 0) {
            double scale = std::sqrt((excess.size() - 1) / denominator);
            result["probabilistic_sharpe"] = cdf((sr - threshold) * scale);
            if (p.has("trial_sharpes")) {
                Vec trials = vector(p.at("trial_sharpes"), "trial_sharpes", 2, 100000);
                double n = static_cast<double>(trials.size()), gamma = .5772156649015329;
                double expected = std::sqrt(variance(trials)) * ((1 - gamma) * normal_quantile(1 - 1/n) + gamma * normal_quantile(1 - 1/(n*std::exp(1.))));
                result["expected_max_trial_sharpe"] = expected;
                result["deflated_sharpe"] = cdf((sr - expected) * scale);
                result["trial_count"] = static_cast<double>(trials.size());
            }
        }
    }
    if (p.has("benchmark")) {
        Vec benchmark = vector(p.at("benchmark"), "benchmark", returns.size(), returns.size());
        Vec active(returns.size()); double bm = mean(benchmark), cov = 0;
        for (size_t i = 0; i < returns.size(); ++i) { require(benchmark[i] >= -1, "benchmark simple returns must be >= -1"); active[i] = returns[i] - benchmark[i]; cov += (returns[i] - (avg+rf)) * (benchmark[i] - bm); }
        cov /= returns.size() - 1;
        double tracking = std::sqrt(variance(active)), bvar = variance(benchmark);
        result["tracking_error"] = tracking * std::sqrt(ppy);
        result["information_ratio"] = tracking > 0 ? Value(mean(active)/tracking*std::sqrt(ppy)) : Value();
        result["beta"] = bvar > 0 ? Value(cov/bvar) : Value();
    }
    int samples = integer(p, "bootstrap_samples", static_cast<int>(std::min<size_t>(500,20000000/returns.size())), 0, 5000);
    int block = integer(p, "block_size", static_cast<int>(std::min<size_t>(5,returns.size())), 1, static_cast<int>(returns.size()));
    int seed = integer(p, "seed", 42, 0, 2147483647);
    require(static_cast<double>(samples) * returns.size() <= 20000000, "bootstrap exceeds 20 million sampled observations; reduce samples/history");
    if (samples) {
        std::mt19937_64 generator(seed);
        std::uniform_int_distribution<size_t> draw(0, excess.size()-1);
        Vec means, sharpes;
        for (int s = 0; s < samples; ++s) {
            Vec sample; sample.reserve(excess.size());
            while (sample.size() < excess.size()) {
                size_t start = draw(generator);
                for (int j = 0; j < block && sample.size() < excess.size(); ++j) sample.push_back(excess[(start+j)%excess.size()]);
            }
            double m = mean(sample), sigma = std::sqrt(variance(sample));
            means.push_back(m * ppy);
            if (sigma > 0) sharpes.push_back(m / sigma * std::sqrt(ppy));
        }
        double tail = (1-confidence)/2;
        result["annualized_excess_mean_ci"] = Vec{empirical_quantile(means, tail), empirical_quantile(means, 1-tail)};
        result["sharpe_ci"] = sharpes.empty() ? Value() : Value(Vec{empirical_quantile(sharpes, tail), empirical_quantile(sharpes, 1-tail)});
        result["estimable_sharpe_bootstraps"] = static_cast<double>(sharpes.size());
    }
    result["bootstrap_samples"] = samples; result["block_size"] = block; result["seed"] = seed;
    result["sharpe_threshold_units"] = "benchmark_sharpe and trial_sharpes are PER-OBSERVATION Sharpe estimates; output sharpe and its bootstrap CI are annualized.";
    result["inference_assumption"] = "PSR/DSR use asymptotic IID moment formulas; DSR assumes comparable independent trials and complete trial history. Circular moving-block percentile bootstrap preserves dependence only within selected blocks. Neither procedure proves alpha or removes an incomplete research log.";
    return result;
}

Value attribution(const Value& p) {
    Vec wp = vector(p.at("portfolio_weights"), "portfolio_weights", 1, 1000);
    Vec wb = vector(p.at("benchmark_weights"), "benchmark_weights", wp.size(), wp.size());
    Vec rp = vector(p.at("portfolio_returns"), "portfolio_returns", wp.size(), wp.size());
    Vec rb = vector(p.at("benchmark_returns"), "benchmark_returns", wp.size(), wp.size());
    require(std::abs(std::accumulate(wp.begin(),wp.end(),0.)-1) < 1e-8 && std::abs(std::accumulate(wb.begin(),wb.end(),0.)-1) < 1e-8, "weights must each sum to one");
    double portfolio_return = dot(wp,rp), benchmark_return = dot(wb,rb);
    Vec allocation, selection, interaction;
    for (size_t i = 0; i < wp.size(); ++i) {
        allocation.push_back((wp[i]-wb[i])*(rb[i]-benchmark_return));
        selection.push_back(wb[i]*(rp[i]-rb[i]));
        interaction.push_back((wp[i]-wb[i])*(rp[i]-rb[i]));
    }
    double explained = std::accumulate(allocation.begin(),allocation.end(),0.) + std::accumulate(selection.begin(),selection.end(),0.) + std::accumulate(interaction.begin(),interaction.end(),0.);
    Value result = Value::object();
    result["allocation"] = allocation; result["selection"] = selection; result["interaction"] = interaction;
    result["portfolio_return"] = portfolio_return; result["benchmark_return"] = benchmark_return;
    result["active_return"] = portfolio_return-benchmark_return;
    result["reconciliation_error"] = portfolio_return-benchmark_return-explained;
    result["model"] = "Single-period arithmetic Brinson-Fachler allocation/selection/interaction";
    result["inference_assumption"] = "Weights must be beginning-of-period exposures and bucket returns must be aligned. No multi-period geometric linking or transaction-cost residual is inferred.";
    return result;
}

Value execution_model(const Value& p) {
    std::string model = string(p,"model","square_root");
    double quantity = number(p,"quantity",10000);
    require(quantity > 0 && quantity <= 1e12,"quantity must be positive and within numerical limits");
    Value result = Value::object(); result["model"] = model;
    if (model == "square_root") {
        double price = number(p,"price",100), adv = number(p,"adv",1000000), volatility = number(p,"daily_volatility",.02);
        double spread = number(p,"spread_bps",5), commission = number(p,"commission_bps",1), eta = number(p,"impact_coefficient",.1), days = number(p,"horizon_days",1);
        require(price>0 && adv>0 && days>0 && volatility>=0 && spread>=0 && commission>=0 && eta>=0,"invalid liquidity/cost inputs");
        double impact = eta*volatility*std::sqrt(quantity/(adv*days));
        double spread_cost = quantity*price*spread/20000;
        double commissions = quantity*price*commission/10000;
        double impact_cost = quantity*price*impact;
        result["participation"] = quantity/(adv*days); result["estimated_impact_bps"] = impact*10000;
        result["spread_cost"] = spread_cost; result["commission_cost"] = commissions; result["impact_cost"] = impact_cost;
        result["estimated_total_cost"] = spread_cost+commissions+impact_cost;
        result["execution"] = "Scenario estimate: half the quoted full spread plus commission and calibrated square-root impact. Coefficient is user-supplied; no fitted venue model or fill guarantee.";
    } else if (model == "almgren_chriss") {
        int intervals = integer(p,"intervals",20,1,10000);
        double horizon = number(p,"horizon",1), eta = number(p,"temporary_impact",.00001), sigma = number(p,"price_volatility",2), lambda = number(p,"risk_aversion",.000001);
        require(horizon>0 && eta>0 && sigma>=0 && lambda>=0,"invalid execution optimization parameters");
        double step = horizon/intervals;
        double theta = std::acosh(1+lambda*sigma*sigma*step*step/(2*eta));
        require(std::isfinite(theta),"execution curvature overflow");
        Vec inventory, trades; double cost = 0, variance_cost = 0;
        for (int j=0;j<=intervals;++j) {
            double fraction;
            if (j==intervals) fraction=0;
            else if (theta<1e-8) fraction=1.-static_cast<double>(j)/intervals;
            else fraction=std::exp(-j*theta)*(-std::expm1(-2*(intervals-j)*theta))/(-std::expm1(-2*intervals*theta));
            inventory.push_back(quantity*fraction);
            if(j) {
                double traded=inventory[j-1]-inventory[j]; trades.push_back(traded);
                cost+=eta*traded*traded/step;
                variance_cost+=sigma*sigma*inventory[j]*inventory[j]*step;
            }
        }
        result["inventory"] = inventory; result["trade_quantities"] = trades;
        result["temporary_impact_cost"] = cost; result["execution_variance"] = variance_cost;
        result["objective"] = cost+lambda*variance_cost;
        result["execution"] = "Discrete liquidation minimizes eta*sum(n_k^2/dt)+lambda*sigma^2*dt*sum(x_k^2). Units: horizon=time, sigma=currency/sqrt(time), eta=currency*time/share, lambda=1/currency. No permanent impact, drift, volume caps or stochastic liquidity.";
    } else throw std::invalid_argument("unknown execution model");
    return result;
}

} // namespace ql_research
