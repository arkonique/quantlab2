#pragma once

// Original cashflow and analytical rate-model implementations. Included after
// the shared JSON/numerical primitives in main.cpp.
namespace ql_rates {

inline Value matrix_json(const Matrix& rows) {
    Value result = Value::array();
    for (const auto& row : rows) result.a.emplace_back(row);
    return result;
}

struct Curve {
    Vec times, discounts;
    bool extrapolate = false;
    size_t pillar_limit = 500;

    Curve(Vec t, Vec d, bool allow = false, size_t max_pillars = 500): times(std::move(t)), discounts(std::move(d)), extrapolate(allow), pillar_limit(max_pillars) {
        require(!times.empty() && times.size() == discounts.size() && times.size() <= max_pillars,
                "curve_times/discount_factors need equal nonempty lengths within the declared pillar limit");
        double prior = 0;
        for (size_t i = 0; i < times.size(); ++i) {
            require(times[i] > prior && times[i] <= 200 && discounts[i] > 0 && discounts[i] < 1e100,
                    "curve times must strictly increase above zero; discount factors must be positive");
            prior = times[i];
        }
    }

    double df(double t) const {
        require(t >= 0 && t <= 200, "curve query time must lie in [0,200]");
        if (t == 0) return 1;
        auto upper = std::lower_bound(times.begin(), times.end(), t);
        if (upper == times.end()) {
            require(extrapolate, "cashflow/query beyond final curve pillar; explicitly enable extrapolate if intended");
            size_t i = times.size() - 1;
            double previous_t = i ? times[i - 1] : 0;
            double previous_log = i ? std::log(discounts[i - 1]) : 0;
            double slope = (std::log(discounts[i]) - previous_log) / (times[i] - previous_t);
            return std::exp(std::log(discounts[i]) + slope * (t - times[i]));
        }
        size_t i = static_cast<size_t>(upper - times.begin());
        double previous_t = i ? times[i - 1] : 0;
        double previous_log = i ? std::log(discounts[i - 1]) : 0;
        double weight = (t - previous_t) / (times[i] - previous_t);
        return std::exp(previous_log + weight * (std::log(discounts[i]) - previous_log));
    }

    Curve bumped(double rate_shift, int pillar = -1) const {
        Vec shifted = discounts;
        for (size_t i = 0; i < shifted.size(); ++i)
            if (pillar < 0 || static_cast<size_t>(pillar) == i)
                shifted[i] *= std::exp(-rate_shift * times[i]);
        return Curve(times, shifted, extrapolate, pillar_limit);
    }
};

inline Curve curve_from(const Value& p) {
    return Curve(vector(p.at("curve_times"), "curve_times", 1, 500),
                 vector(p.at("discount_factors"), "discount_factors", 1, 500),
                 boolean(p, "extrapolate", false));
}

inline void schedule_check(const Vec& times, const Vec& accruals, double start = 0) {
    require(times.size() == accruals.size() && times.size() <= 1000,
            "payment_times and accruals must have equal lengths, at most 1000");
    double prior = start;
    for (size_t i = 0; i < times.size(); ++i) {
        require(times[i] > prior && times[i] <= 200 && accruals[i] > 0 && accruals[i] <= 20,
                "payment times must increase beyond start; accrual fractions must be positive");
        prior = times[i];
    }
}

inline Value rates_curve(const Value& p) {
    struct Quote { double maturity, rate, accrual; Vec times, accruals; bool deposit; };
    std::vector<Quote> quotes;
    for (const auto& kind : {std::string("deposits"), std::string("swaps")}) {
        if (!p.has(kind)) continue;
        const Value& input = p.at(kind);
        require(input.kind == Value::Array && input.a.size() <= 200, kind + " must be an array with at most 200 instruments");
        for (const auto& item : input.a) {
            require(item.kind == Value::Object, "curve quote must be an object");
            double maturity = number(item, "maturity", -1), rate = number(item, "rate", 0);
            require(maturity > 0 && maturity <= 200 && std::abs(rate) <= 10, "invalid curve quote maturity/rate");
            if (kind == "deposits") {
                double accrual = number(item, "accrual", maturity);
                require(accrual > 0 && 1 + rate * accrual > 0, "deposit accrual must be positive and 1+rate*accrual > 0");
                quotes.push_back({maturity, rate, accrual, {}, {}, true});
            } else {
                Vec times = vector(item.at("payment_times"), "payment_times", 1, 1000);
                Vec accruals = vector(item.at("accruals"), "accruals", 1, 1000);
                schedule_check(times, accruals);
                require(std::abs(times.back() - maturity) < 1e-10, "last swap payment must equal maturity");
                quotes.push_back({maturity, rate, 0, std::move(times), std::move(accruals), false});
            }
        }
    }
    require(!quotes.empty() && quotes.size() <= 200, "provide 1 to 200 deposit/swap quotes");
    std::sort(quotes.begin(), quotes.end(), [](const Quote& a, const Quote& b){ return a.maturity < b.maturity; });
    Vec times, dfs;
    Value residuals = Value::array();
    double max_error = 0;
    for (const auto& quote : quotes) {
        require(times.empty() || quote.maturity > times.back() + 1e-10, "curve quote maturities must be unique");
        double discount = 0;
        if (quote.deposit) discount = 1 / (1 + quote.rate * quote.accrual);
        else {
            auto objective = [&](double terminal_log_df) {
                Vec trial_t = times, trial_df = dfs;
                trial_t.push_back(quote.maturity); trial_df.push_back(std::exp(terminal_log_df));
                Curve trial(std::move(trial_t), std::move(trial_df));
                double annuity = 0;
                for (size_t i = 0; i < quote.times.size(); ++i) annuity += quote.accruals[i] * trial.df(quote.times[i]);
                return quote.rate * annuity + trial.df(quote.maturity) - 1;
            };
            double low = -50, high = 50, fl = objective(low), fh = objective(high);
            require(fl <= 0 && fh >= 0, "swap quote cannot be bootstrapped within positive discount-factor bracket");
            for (int iteration = 0; iteration < 180; ++iteration) {
                double middle = (low + high) / 2;
                if (objective(middle) > 0) high = middle; else low = middle;
            }
            discount = std::exp((low + high) / 2);
        }
        times.push_back(quote.maturity); dfs.push_back(discount);
        Curve current(times, dfs);
        double reconstructed = 0;
        if (quote.deposit) reconstructed = (1 / discount - 1) / quote.accrual;
        else {
            double annuity = 0;
            for (size_t i = 0; i < quote.times.size(); ++i) annuity += quote.accruals[i] * current.df(quote.times[i]);
            reconstructed = (1 - discount) / annuity;
        }
        max_error = std::max(max_error, std::abs(reconstructed - quote.rate));
        Value check = Value::object(); check["maturity"] = quote.maturity; check["input_rate"] = quote.rate;
        check["repriced_rate"] = reconstructed; check["residual"] = reconstructed - quote.rate;
        residuals.a.push_back(check);
    }
    Curve result_curve(times, dfs, boolean(p, "extrapolate", false));
    Vec queries = p.has("query_times") ? vector(p.at("query_times"), "query_times", 1, 2000) : times;
    Vec query_dfs, zeros, forwards;
    for (double t : queries) { double d = result_curve.df(t); query_dfs.push_back(d); zeros.push_back(t == 0 ? -std::log(dfs[0])/times[0] : -std::log(d)/t); }
    double previous_t = 0, previous_log = 0;
    for (size_t i = 0; i < times.size(); ++i) {
        forwards.push_back(-(std::log(dfs[i]) - previous_log) / (times[i] - previous_t));
        previous_t = times[i]; previous_log = std::log(dfs[i]);
    }
    Value out = Value::object(); out["curve_times"] = times; out["discount_factors"] = dfs;
    out["query_times"] = queries; out["query_discounts"] = query_dfs; out["continuous_zero_rates"] = zeros;
    out["segment_continuous_forwards"] = forwards; out["quote_repricing"] = residuals;
    out["max_quote_residual"] = max_error; out["converged"] = max_error < 1e-9;
    out["interpolation"] = "log-linear discount factors with D(0)=1; optional terminal flat-forward extrapolation";
    out["negative_forward_segments"] = static_cast<double>(std::count_if(forwards.begin(), forwards.end(), [](double f){ return f < 0; }));
    out["assumptions"] = "Single-curve spot-start deposit/par-swap bootstrap. Explicit accruals and times are user inputs; no holiday/day-count convention is inferred. Negative rates/forwards are permitted.";
    return out;
}

inline Value bond(const Value& p) {
    Vec times = vector(p.at("cashflow_times"), "cashflow_times", 1, 2000);
    Vec cashflows = vector(p.at("cashflows"), "cashflows", 1, 2000);
    require(times.size() == cashflows.size(), "cashflow_times and cashflows must have equal lengths");
    double previous = 0, total_cash = 0;
    for (size_t i = 0; i < times.size(); ++i) {
        require(times[i] > previous && times[i] <= 200 && cashflows[i] >= 0, "cashflow times must increase; nonnegative cashflows required");
        previous = times[i]; total_cash += cashflows[i];
    }
    require(total_cash > 0, "at least one positive cashflow is required");
    Curve curve = curve_from(p);
    auto pv = [&](const Curve& c) { double value = 0; for (size_t i = 0; i < times.size(); ++i) value += cashflows[i] * c.df(times[i]); return value; };
    double dirty = pv(curve), accrued = number(p, "accrued", 0);
    require(accrued >= 0, "accrued interest must be nonnegative");
    double target = p.has("market_price") ? number(p, "market_price", 0) + accrued : dirty;
    require(target > 0 && dirty > 0, "dirty market/model price must be positive");
    int frequency = integer(p, "yield_frequency", 2, 1, 365);
    auto yield_pv = [&](double y) { double value = 0; for (size_t i = 0; i < times.size(); ++i) value += cashflows[i] * std::exp(std::min(690., -frequency * times[i] * std::log1p(y/frequency))); return value; };
    double low = -frequency + 1e-10, high = 1;
    while (yield_pv(high) > target && high < 1000000) high *= 2;
    require(yield_pv(low) >= target && yield_pv(high) <= target, "yield cannot be bracketed for the supplied market price");
    for (int iteration = 0; iteration < 180; ++iteration) { double middle = (low + high)/2; if (yield_pv(middle) > target) low = middle; else high = middle; }
    double y = (low + high)/2, yield_price = yield_pv(y), duration = 0, convexity = 0;
    for (size_t i = 0; i < times.size(); ++i) {
        double discounted = cashflows[i] * std::exp(-frequency * times[i] * std::log1p(y/frequency));
        duration += times[i] * discounted / (1 + y/frequency);
        convexity += times[i] * (times[i] + 1./frequency) * discounted / std::pow(1+y/frequency, 2);
    }
    duration /= yield_price; convexity /= yield_price;
    Vec key_dv01;
    for (size_t i = 0; i < curve.times.size(); ++i) key_dv01.push_back((pv(curve.bumped(-.0001, static_cast<int>(i))) - pv(curve.bumped(.0001, static_cast<int>(i))))/2);
    double up = pv(curve.bumped(.0001)), down = pv(curve.bumped(-.0001));
    Value out = Value::object(); out["dirty_price"] = dirty; out["clean_price"] = dirty - accrued;
    out["accrued"] = accrued; out["yield_to_maturity"] = y; out["yield_price"] = yield_price;
    out["yield_price_residual"] = yield_price - target; out["modified_duration"] = duration;
    out["macaulay_duration"] = duration * (1+y/frequency); out["yield_convexity"] = convexity;
    out["yield_dv01"] = yield_price * duration * .0001; out["curve_dv01"] = (down-up)/2;
    out["key_rate_times"] = curve.times; out["key_rate_dv01"] = key_dv01;
    out["curve_convexity"] = (up + down - 2*dirty)/(dirty*1e-8);
    out["conventions"] = "Times are years from settlement; cashflows and accrued are in identical currency/notional units. YTM is nominal compounded at yield_frequency. Curve DV01/key-rate DV01 are central +/-1bp continuous-zero-rate bumps, currency per bp. Clean market_price is optional; YTM otherwise solves the curve dirty price. No credit/default/optionality model.";
    return out;
}

inline Value swap(const Value& p) {
    Vec times = vector(p.at("payment_times"), "payment_times", 1, 1000);
    Vec accruals = vector(p.at("accruals"), "accruals", 1, 1000);
    double start = number(p, "start_time", 0); require(start >= 0, "start_time must be nonnegative");
    schedule_check(times, accruals, start);
    Curve discount = curve_from(p), projection = discount;
    require(p.has("projection_times") == p.has("projection_discounts"), "provide both projection_times and projection_discounts");
    if (p.has("projection_times")) projection = Curve(vector(p.at("projection_times"), "projection_times", 1, 500), vector(p.at("projection_discounts"), "projection_discounts", 1, 500), boolean(p, "extrapolate", false));
    double fixed = number(p, "fixed_rate", .04), notional = number(p, "notional", 1000000), spread = number(p, "spread", 0);
    require(notional > 0 && std::abs(fixed) <= 10 && std::abs(spread) <= 10, "invalid notional/fixed_rate/spread");
    bool payer = boolean(p, "payer", true);
    auto value = [&](const Curve& dc, const Curve& pc) {
        double annuity = 0, floating = 0, prior = start;
        for (size_t i = 0; i < times.size(); ++i) {
            double df = dc.df(times[i]); annuity += accruals[i] * df;
            floating += (pc.df(prior)/pc.df(times[i])-1+spread*accruals[i])*df; prior = times[i];
        }
        return Vec{notional*(payer?1.:-1.)*(floating-fixed*annuity), annuity, floating};
    };
    Vec base = value(discount, projection);
    double up = value(discount.bumped(.0001), projection.bumped(.0001))[0];
    double down = value(discount.bumped(-.0001), projection.bumped(-.0001))[0];
    Vec forwards; double prior = start;
    for (size_t i = 0; i < times.size(); ++i) { forwards.push_back((projection.df(prior)/projection.df(times[i])-1)/accruals[i]); prior=times[i]; }
    Value out = Value::object(); out["pv"] = base[0]; out["par_rate"] = base[2]/base[1];
    out["fixed_leg_pv"] = notional*fixed*base[1]; out["floating_leg_pv"] = notional*base[2];
    out["annuity"] = base[1]; out["projected_forward_rates"] = forwards;
    out["pv_change_up_1bp"] = up-base[0]; out["pv01_central"] = (down-up)/2;
    out["payer"] = payer; out["multi_curve"] = p.has("projection_times");
    out["conventions"] = "Explicit future accrual/payment schedule; projected simple forwards, discounted on discount curve; fixed payer receives floating. Par rate includes floating spread. PV01 jointly bumps discount and projection continuous-zero curves by +/-1bp. No fixing history, payment lag, OIS compounding, collateral basis calibration or counterparty adjustment is inferred.";
    return out;
}

inline Value option_models(const Value& p) {
    std::string model = string(p, "model", "black76"), option = string(p, "option", "call");
    require(model == "black76" || model == "bachelier", "model must be black76 or bachelier");
    require(option == "call" || option == "put", "option must be call or put");
    double forward = number(p,"forward",100), strike = number(p,"strike",100), vol = number(p,"volatility",.2), time = number(p,"maturity",1), df = number(p,"discount_factor",1), shift = number(p,"shift",0), sign = option=="call"?1.:-1.;
    require(vol>=0 && time>=0 && time<=200 && df>0 && df<1e100, "invalid volatility/maturity/discount_factor");
    double f = forward+shift, k = strike+shift;
    if (model=="black76") require(f>0 && k>0 && vol*std::sqrt(time)<100, "Black76 requires positive shifted forward/strike and stable total volatility");
    else require(shift==0, "Bachelier already supports negative forwards/strikes; shift must be zero");
    Value out=Value::object(); out["model"]=model; out["option"]=option;
    out["greek_units"]="forward delta/gamma; vega per unit volatility; theta per year with discount_factor held fixed. Black vol is relative; normal vol is absolute forward units per sqrt(year).";
    if (time==0 || vol==0) {
        out["price"]=df*std::max(sign*(forward-strike),0.);
        for (const auto& field : {"delta","gamma","vega","theta"}) out[field]=Value();
        out["note"]="Exact expiry/zero-volatility payoff; singular limiting Greeks are omitted."; return out;
    }
    double root=std::sqrt(time), sd=vol*root;
    if (model=="black76") {
        double d1=std::log(f/k)/sd+.5*sd,d2=d1-sd;
        out["price"]=df*sign*(f*cdf(sign*d1)-k*cdf(sign*d2));
        out["delta"]=df*sign*cdf(sign*d1); out["gamma"]=df*density(d1)/(f*sd);
        out["vega"]=df*f*density(d1)*root; out["theta"]=-df*f*density(d1)*vol/(2*root);
    } else {
        double d=(forward-strike)/sd;
        out["price"]=df*(sign*(forward-strike)*cdf(sign*d)+sd*density(d));
        out["delta"]=df*sign*cdf(sign*d); out["gamma"]=df*density(d)/sd;
        out["vega"]=df*root*density(d); out["theta"]=-df*vol*density(d)/(2*root);
    }
    return out;
}

inline double sabr_vol(double f,double k,double t,double alpha,double beta,double rho,double nu) {
    double one=1-beta, logfk=std::log(f/k), a=std::pow(f*k,one/2);
    double correction=one*one*alpha*alpha/(24*a*a)+rho*beta*nu*alpha/(4*a)+(2-3*rho*rho)*nu*nu/24;
    double denominator=a*(1+one*one*logfk*logfk/24+std::pow(one*logfk,4)/1920);
    double z=(nu/alpha)*a*logfk, ratio=1;
    if (std::abs(z)<1e-5) ratio=1-rho*z/2+(2-3*rho*rho)*z*z/12;
    else {
        double root=std::sqrt((z-rho)*(z-rho)+1-rho*rho);
        double numerator=root+z-rho;
        // Stable equivalent when cancellation occurs for a large negative z.
        double x = numerator>1e-10 ? std::log(numerator/(1-rho)) : std::log((1+rho)/(root-z+rho));
        ratio=z/x;
    }
    double result=alpha/denominator*ratio*(1+correction*t);
    require(result>0 && std::isfinite(result) && result*std::sqrt(t)<100,
            "SABR approximation produced invalid/unstable volatility; revise parameters or use a calibrated arbitrage-controlled model");
    return result;
}

inline Value sabr(const Value& p) {
    double forward=number(p,"forward",.03),t=number(p,"maturity",1),alpha=number(p,"alpha",.02),beta=number(p,"beta",.5),rho=number(p,"rho",-.2),nu=number(p,"nu",.4),shift=number(p,"shift",0),df=number(p,"discount_factor",1);
    Vec strikes=vector(p.at("strikes"),"strikes",1,2000);
    require(forward+shift>0 && alpha>0 && beta>=0 && beta<=1 && std::abs(rho)<1 && nu>=0 && t>=0 && t<=200 && df>0,
            "SABR needs positive shifted forward/alpha, beta in [0,1], |rho|<1, nu>=0 and nonnegative maturity");
    Vec vols,prices;
    double prior=-std::numeric_limits<double>::infinity();
    for(double strike:strikes) {
        require(strike>prior && strike+shift>0,"SABR strikes must strictly increase and be positive after shift"); prior=strike;
        double vol=sabr_vol(forward+shift,strike+shift,t,alpha,beta,rho,nu);
        vols.push_back(vol);
        Value op=Value::object(); op["model"]="black76";op["forward"]=forward;op["strike"]=strike;op["volatility"]=vol;op["maturity"]=t;op["discount_factor"]=df;op["shift"]=shift;
        prices.push_back(option_models(op).at("price").n);
    }
    Value violations=Value::array();
    for(size_t i=1;i<prices.size();++i) {
        double slope=(prices[i]-prices[i-1])/(strikes[i]-strikes[i-1]);
        if(slope>1e-9 || slope < -df-1e-9) { Value v=Value::object();v["index"]=static_cast<double>(i);v["kind"]="vertical_spread_bound";violations.a.push_back(v); }
        if(i>1) {double previous_slope=(prices[i-1]-prices[i-2])/(strikes[i-1]-strikes[i-2]);if(slope<previous_slope-1e-9){Value v=Value::object();v["index"]=static_cast<double>(i);v["kind"]="butterfly_convexity";violations.a.push_back(v);}}
    }
    Value out=Value::object();out["model"]="Hagan 2002 shifted-lognormal SABR asymptotic approximation";
    out["strikes"]=strikes;out["implied_black_volatilities"]=vols;out["call_prices"]=prices;out["atm_volatility"]=sabr_vol(forward+shift,forward+shift,t,alpha,beta,rho,nu);
    out["strike_arbitrage_violations"]=violations;out["high_vol_of_vol_time_warning"]=nu*std::sqrt(t)>1;
    out["validation_limit"]="Asymptotic single-expiry smile, not an exact SABR price or an arbitrage-free calibrated surface. Finite-grid spread/convexity checks are diagnostics only; they do not certify continuous-strike/calendar arbitrage or extrapolation. User supplies parameters; no automatic calibration.";
    return out;
}

} // namespace ql_rates
