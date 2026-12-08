#pragma once

// Original portfolio algorithms; relies on the common transport/numerical types.
namespace ql_port {

inline Value matrix_json(const Matrix& matrix) {
    Value out = Value::array();
    for (const auto& row : matrix) out.a.emplace_back(row);
    return out;
}

inline Matrix read_matrix(const Value& input, const std::string& label,
                          size_t minimum_rows = 1, size_t maximum_rows = 100) {
    require(input.kind == Value::Array && input.a.size() >= minimum_rows &&
            input.a.size() <= maximum_rows, label + " has invalid row count");
    Matrix matrix;
    size_t columns = 0;
    for (const auto& row : input.a) {
        Vec values = vector(row, label + " row", 1, 100);
        if (!columns) columns = values.size();
        require(values.size() == columns, label + " must be rectangular");
        matrix.push_back(std::move(values));
    }
    return matrix;
}

inline Matrix covariance(const Value& p) {
    Matrix c = read_matrix(p.at("covariance"), "covariance");
    const size_t n = c.size();
    require(c[0].size() == n, "covariance must be square");
    double scale = 0;
    for (size_t i = 0; i < n; ++i) {
        require(c[i][i] >= 0, "covariance diagonal must be nonnegative");
        scale = std::max(scale, c[i][i]);
    }
    require(scale > 0, "covariance needs a positive variance");
    for (size_t i = 0; i < n; ++i)
        for (size_t j = i; j < n; ++j) {
            require(std::abs(c[i][j] - c[j][i]) <= 1e-10 * scale,
                    "covariance must be symmetric");
            c[i][j] = c[j][i] = .5 * (c[i][j] + c[j][i]);
        }
    // Pivot-free LDL checks positive semidefiniteness, including zero pivots.
    Matrix l(n, Vec(n, 0));
    Vec d(n, 0);
    const double tolerance = 1e-12 * scale;
    for (size_t i = 0; i < n; ++i) {
        l[i][i] = 1;
        double diagonal = c[i][i];
        for (size_t k = 0; k < i; ++k) diagonal -= l[i][k] * l[i][k] * d[k];
        require(diagonal >= -tolerance, "covariance is not positive semidefinite");
        d[i] = std::max(diagonal, 0.);
        for (size_t j = i + 1; j < n; ++j) {
            double residual = c[j][i];
            for (size_t k = 0; k < i; ++k) residual -= l[j][k] * l[i][k] * d[k];
            if (d[i] <= tolerance) {
                require(std::abs(residual) <= tolerance,
                        "covariance is not positive semidefinite");
                l[j][i] = 0;
            } else l[j][i] = residual / d[i];
        }
    }
    return c;
}

inline Matrix cholesky(const Matrix& a, const std::string& label) {
    const size_t n = a.size();
    Matrix l(n, Vec(n, 0));
    double scale = 0;
    for (size_t i = 0; i < n; ++i) scale = std::max(scale, std::abs(a[i][i]));
    require(scale > 0, label + " must be positive definite");
    for (size_t i = 0; i < n; ++i) {
        require(a[i].size() == n, label + " must be square");
        for (size_t j = 0; j <= i; ++j) {
            require(std::abs(a[i][j] - a[j][i]) <= 1e-10 * scale,
                    label + " must be symmetric");
            double value = a[i][j];
            for (size_t k = 0; k < j; ++k) value -= l[i][k] * l[j][k];
            if (i == j) {
                require(value > 1e-12 * scale, label + " is singular or not positive definite");
                l[i][j] = std::sqrt(value);
            } else l[i][j] = value / l[j][j];
        }
    }
    return l;
}

inline Vec solve_cholesky(const Matrix& l, const Vec& b) {
    const size_t n = l.size();
    Vec y(n, 0), x(n, 0);
    for (size_t i = 0; i < n; ++i) {
        double v = b[i];
        for (size_t j = 0; j < i; ++j) v -= l[i][j] * y[j];
        y[i] = v / l[i][i];
    }
    for (size_t ii = n; ii > 0; --ii) {
        size_t i = ii - 1;
        double v = y[i];
        for (size_t j = i + 1; j < n; ++j) v -= l[j][i] * x[j];
        x[i] = v / l[i][i];
    }
    return x;
}

inline Vec optional_vector(const Value& p, const std::string& name, size_t n, double fallback) {
    Vec values = p.has(name) ? vector(p.at(name), name, n, n) : Vec(n, fallback);
    return values;
}

inline Vec project_box_simplex(const Vec& y, const Vec& lower, const Vec& upper) {
    double lo = y[0] - upper[0], hi = y[0] - lower[0];
    for (size_t i = 0; i < y.size(); ++i) {
        lo = std::min(lo, y[i] - upper[i]);
        hi = std::max(hi, y[i] - lower[i]);
    }
    for (int iteration = 0; iteration < 100; ++iteration) {
        double alpha = .5 * (lo + hi), sum = 0;
        for (size_t i = 0; i < y.size(); ++i)
            sum += std::clamp(y[i] - alpha, lower[i], upper[i]);
        if (sum > 1) lo = alpha; else hi = alpha;
    }
    Vec out(y.size());
    for (size_t i = 0; i < y.size(); ++i)
        out[i] = std::clamp(y[i] - .5 * (lo + hi), lower[i], upper[i]);
    return out;
}

inline Vec project_constraints(const Vec& y, const Vec& lower, const Vec& upper,
                               const Vec& expected, bool has_target, double target) {
    Vec out = project_box_simplex(y, lower, upper);
    if (!has_target || dot(out, expected) >= target - 1e-13) return out;
    // Lagrange dual of the return halfspace: projection of y + beta*mu.
    double lo = 0, hi = 1;
    auto shifted = [&](double beta) {
        Vec shifted_y = y;
        for (size_t i = 0; i < y.size(); ++i) shifted_y[i] += beta * expected[i];
        return project_box_simplex(shifted_y, lower, upper);
    };
    for (int iteration = 0; iteration < 80; ++iteration) {
        out = shifted(hi);
        if (dot(out, expected) >= target - 1e-12) break;
        hi *= 2;
        require(std::isfinite(hi), "return projection could not bracket its dual multiplier");
    }
    require(dot(out, expected) >= target - 1e-10,
            "target return projection did not find a feasible point");
    for (int iteration = 0; iteration < 90; ++iteration) {
        double beta = .5 * (lo + hi);
        out = shifted(beta);
        if (dot(out, expected) < target) lo = beta; else hi = beta;
    }
    return shifted(hi);
}

inline Value portfolio_optimize(const Value& p) {
    Matrix c = covariance(p);
    const size_t n = c.size();
    Vec expected = optional_vector(p, "expected_returns", n, 0);
    Vec lower = optional_vector(p, "lower_bounds", n, 0);
    Vec upper = optional_vector(p, "upper_bounds", n, 1);
    Vec prior = optional_vector(p, "prior_weights", n, 1. / n);
    double lower_sum = 0, upper_sum = 0, prior_sum = 0;
    for (size_t i = 0; i < n; ++i) {
        require(0 <= lower[i] && lower[i] <= upper[i] && upper[i] <= 1,
                "bounds require 0 <= lower <= upper <= 1");
        require(prior[i] >= 0 && prior[i] <= 1, "prior_weights must be long-only");
        lower_sum += lower[i]; upper_sum += upper[i]; prior_sum += prior[i];
    }
    require(lower_sum <= 1 + 1e-12 && upper_sum >= 1 - 1e-12,
            "infeasible box bounds for a fully invested portfolio");
    require(std::abs(prior_sum - 1) <= 1e-9, "prior_weights must sum to one");
    double aversion = number(p, "risk_aversion", 1), penalty = number(p, "turnover_penalty", 0);
    require(aversion > 0 && aversion <= 1e6 && penalty >= 0 && penalty <= 1e6,
            "risk_aversion must be positive; turnover_penalty nonnegative (both <=1e6)");
    const bool has_target = p.has("target_return");
    double target = number(p, "target_return", 0);
    if (has_target) {
        Vec maximal = lower;
        double left = 1 - lower_sum;
        std::vector<size_t> order(n);
        std::iota(order.begin(), order.end(), 0);
        std::stable_sort(order.begin(), order.end(), [&](size_t a, size_t b) { return expected[a] > expected[b]; });
        for (size_t i : order) { double take = std::min(left, upper[i] - lower[i]); maximal[i] += take; left -= take; }
        require(dot(maximal, expected) >= target - 1e-12,
                "infeasible target_return under the supplied box bounds");
    }
    double lipschitz = 0;
    for (const auto& row : c) {
        double bound = 0;
        for (double value : row) bound += std::abs(value);
        lipschitz = std::max(lipschitz, aversion * bound + penalty);
    }
    require(lipschitz > 0 && std::isfinite(lipschitz), "unstable optimization scale");
    Vec w = project_constraints(prior, lower, upper, expected, has_target, target);
    const int maximum_iterations = integer(p, "max_iterations", 20000, 1, 100000);
    const double tolerance = number(p, "tolerance", 1e-10);
    require(tolerance >= 1e-14 && tolerance <= 1e-4, "tolerance must be between 1e-14 and 1e-4");
    bool converged = false;
    int iterations = 0;
    double residual = 0;
    for (; iterations < maximum_iterations; ++iterations) {
        Vec gradient = matvec(c, w), y = w;
        for (size_t i = 0; i < n; ++i) {
            gradient[i] = aversion * gradient[i] - expected[i] + penalty * (w[i] - prior[i]);
            y[i] -= gradient[i] / lipschitz;
        }
        Vec next = project_constraints(y, lower, upper, expected, has_target, target);
        residual = 0;
        for (size_t i = 0; i < n; ++i)
            residual = std::max(residual, std::abs(next[i] - w[i]) * lipschitz);
        w = std::move(next);
        if (residual <= tolerance) { converged = true; ++iterations; break; }
    }
    Vec gradient = matvec(c, w), y = w;
    for (size_t i = 0; i < n; ++i) {
        gradient[i] = aversion * gradient[i] - expected[i] + penalty * (w[i] - prior[i]);
        y[i] -= gradient[i] / lipschitz;
    }
    Vec projected = project_constraints(y, lower, upper, expected, has_target, target);
    residual = 0;
    double bound_violation = 0, turnover = 0, penalty_value = 0;
    for (size_t i = 0; i < n; ++i) {
        residual = std::max(residual, std::abs(w[i] - projected[i]) * lipschitz);
        bound_violation = std::max(bound_violation, std::max(lower[i] - w[i], w[i] - upper[i]));
        turnover += std::abs(w[i] - prior[i]);
        penalty_value += (w[i] - prior[i]) * (w[i] - prior[i]);
    }
    double sum_residual = std::abs(std::accumulate(w.begin(), w.end(), 0.) - 1);
    double return_violation = has_target ? std::max(target - dot(w, expected), 0.) : 0.;
    converged = residual <= tolerance && sum_residual <= 1e-8 && bound_violation <= 1e-8 && return_violation <= 1e-8;
    double var = std::max(dot(w, matvec(c, w)), 0.);
    Value out = Value::object();
    out["weights"] = w; out["expected_return"] = dot(w, expected);
    out["variance"] = var; out["volatility"] = std::sqrt(var);
    out["objective"] = .5 * aversion * var - dot(w, expected) + .5 * penalty * penalty_value;
    out["converged"] = converged; out["iterations"] = iterations;
    out["projected_gradient_residual"] = residual;
    out["sum_constraint_residual"] = sum_residual;
    out["bound_constraint_violation"] = bound_violation;
    out["return_constraint_violation"] = return_violation;
    out["turnover_l1"] = turnover;
    out["penalty_convention"] = "turnover_penalty is quadratic L2 shrinkage toward prior_weights, not transaction costs or a hard turnover cap";
    out["constraints"] = "fully invested long-only box bounds; optional minimum expected-return constraint";
    out["validation_limit"] = "Supplied covariance/expected returns must share a horizon; no asset/group, leverage, or market-liquidity constraints are inferred.";
    return out;
}

inline Value black_litterman(const Value& p) {
    Matrix c = covariance(p);
    cholesky(c, "covariance");
    const size_t n = c.size();
    Vec market = vector(p.at("market_weights"), "market_weights", n, n);
    for (double w : market) require(w >= 0, "market_weights must be nonnegative");
    require(std::abs(std::accumulate(market.begin(), market.end(), 0.) - 1) <= 1e-9,
            "market_weights must sum to one");
    double delta = number(p, "risk_aversion", 2.5), tau = number(p, "tau", .05);
    require(delta > 0 && delta <= 1e6 && tau > 0 && tau <= 100,
            "risk_aversion and tau must be positive within supported scale");
    Vec prior = matvec(c, market);
    for (double& v : prior) v *= delta;
    Matrix views;
    if (p.has("views")) {
        const Value& rows = p.at("views");
        require(rows.kind == Value::Array && rows.a.size() <= 100, "views requires at most 100 rows");
        for (const auto& row : rows.a) views.push_back(vector(row, "view row", n, n));
    }
    const size_t k = views.size();
    Vec posterior = prior;
    Matrix mean_covariance = c;
    for (auto& row : mean_covariance) for (double& v : row) v *= tau;
    Matrix omega(k, Vec(k, 0));
    if (k) {
        Vec q = vector(p.at("view_returns"), "view_returns", k, k);
        Matrix cp(n, Vec(k, 0));
        for (size_t i = 0; i < n; ++i)
            for (size_t j = 0; j < k; ++j) cp[i][j] = tau * dot(c[i], views[j]);
        Matrix a(k, Vec(k, 0));
        for (size_t i = 0; i < k; ++i)
            for (size_t j = 0; j < k; ++j)
                for (size_t asset = 0; asset < n; ++asset) a[i][j] += views[i][asset] * cp[asset][j];
        if (p.has("view_uncertainty")) {
            const auto& uncertainty = p.at("view_uncertainty");
            require(uncertainty.kind == Value::Array && uncertainty.a.size() == k,
                    "view_uncertainty must match view count");
            if (uncertainty.a[0].kind == Value::Array) {
                omega = read_matrix(uncertainty, "view_uncertainty", k, k);
                require(omega[0].size() == k, "view_uncertainty matrix must be square");
            } else {
                Vec diagonal = vector(uncertainty, "view_uncertainty", k, k);
                for (size_t i = 0; i < k; ++i) omega[i][i] = diagonal[i];
            }
        } else {
            for (size_t i = 0; i < k; ++i) omega[i][i] = a[i][i];
        }
        cholesky(omega, "view_uncertainty");
        for (size_t i = 0; i < k; ++i)
            for (size_t j = 0; j < k; ++j) a[i][j] += omega[i][j];
        Matrix l = cholesky(a, "view covariance system");
        Vec innovation(k);
        for (size_t i = 0; i < k; ++i) innovation[i] = q[i] - dot(views[i], prior);
        Vec adjustment = solve_cholesky(l, innovation);
        for (size_t i = 0; i < n; ++i) posterior[i] += dot(cp[i], adjustment);
        for (size_t j = 0; j < n; ++j) {
            Vec solved = solve_cholesky(l, cp[j]);
            for (size_t i = 0; i < n; ++i) mean_covariance[i][j] -= dot(cp[i], solved);
        }
    } else {
        if (p.has("view_returns")) require(p.at("view_returns").kind == Value::Array && p.at("view_returns").a.empty(), "view_returns requires views");
        if (p.has("view_uncertainty")) require(p.at("view_uncertainty").kind == Value::Array && p.at("view_uncertainty").a.empty(), "view_uncertainty requires views");
    }
    Matrix predictive = c;
    for (size_t i = 0; i < n; ++i)
        for (size_t j = 0; j < n; ++j) predictive[i][j] += mean_covariance[i][j];
    Value out = Value::object();
    out["equilibrium_excess_returns"] = prior; out["posterior_excess_returns"] = posterior;
    out["posterior_mean_covariance"] = matrix_json(mean_covariance);
    out["posterior_predictive_covariance"] = matrix_json(predictive);
    out["view_uncertainty"] = matrix_json(omega); out["view_count"] = static_cast<double>(k);
    out["tau"] = tau; out["risk_aversion"] = delta;
    out["convention"] = "Gaussian Black-Litterman excess returns: pi=delta*Sigma*market_weights; predictive covariance=Sigma+posterior covariance of mean";
    out["validation_limit"] = "Posterior estimates are inputs to allocation, not constrained weights; covariance, views and priors require the same horizon. Views are user assertions, not validated forecasts.";
    return out;
}

inline double cluster_variance(const Matrix& c, const std::vector<size_t>& order, size_t begin, size_t end) {
    double norm = 0;
    Vec weights(end - begin);
    for (size_t i = begin; i < end; ++i) { weights[i - begin] = 1 / c[order[i]][order[i]]; norm += weights[i - begin]; }
    for (double& value : weights) value /= norm;
    double var = 0;
    for (size_t i = begin; i < end; ++i)
        for (size_t j = begin; j < end; ++j)
            var += weights[i - begin] * c[order[i]][order[j]] * weights[j - begin];
    return std::max(var, 0.);
}

inline void bisect_weights(const Matrix& c, const std::vector<size_t>& order, size_t begin, size_t end, Vec& weights) {
    if (end - begin <= 1) return;
    size_t mid = begin + (end - begin) / 2;
    double vl = cluster_variance(c, order, begin, mid), vr = cluster_variance(c, order, mid, end);
    require(vl + vr > 0, "HRP bisection has zero total cluster variance");
    double left_weight = vr / (vl + vr);
    for (size_t i = begin; i < mid; ++i) weights[order[i]] *= left_weight;
    for (size_t i = mid; i < end; ++i) weights[order[i]] *= 1 - left_weight;
    bisect_weights(c, order, begin, mid, weights);
    bisect_weights(c, order, mid, end, weights);
}

inline Value hrp(const Value& p) {
    Matrix c = covariance(p);
    cholesky(c, "covariance");
    const size_t n = c.size();
    Matrix distance(n, Vec(n, 0));
    for (size_t i = 0; i < n; ++i)
        for (size_t j = 0; j < n; ++j) {
            double correlation = std::clamp(c[i][j] / std::sqrt(c[i][i] * c[j][j]), -1., 1.);
            distance[i][j] = std::sqrt(.5 * (1 - correlation));
        }
    std::map<size_t, std::vector<size_t>> clusters;
    for (size_t i = 0; i < n; ++i) clusters[i] = {i};
    Value linkage = Value::array();
    for (size_t step = 0; clusters.size() > 1; ++step) {
        double nearest = std::numeric_limits<double>::infinity();
        size_t first = 0, second = 0;
        for (auto a = clusters.begin(); a != clusters.end(); ++a) {
            auto b = a; ++b;
            for (; b != clusters.end(); ++b) {
                double between = std::numeric_limits<double>::infinity();
                for (size_t i : a->second) for (size_t j : b->second) between = std::min(between, distance[i][j]);
                if (between < nearest) { nearest = between; first = a->first; second = b->first; }
            }
        }
        std::vector<size_t> merged = clusters.at(first);
        merged.insert(merged.end(), clusters.at(second).begin(), clusters.at(second).end());
        linkage.a.emplace_back(Vec{static_cast<double>(first), static_cast<double>(second), nearest, static_cast<double>(merged.size())});
        clusters.erase(first); clusters.erase(second); clusters[n + step] = std::move(merged);
    }
    const auto& order = clusters.begin()->second;
    Vec weights(n, 1);
    bisect_weights(c, order, 0, n, weights);
    Value order_json = Value::array();
    for (size_t index : order) order_json.a.emplace_back(static_cast<double>(index));
    Value out = Value::object();
    out["weights"] = weights; out["leaf_order"] = order_json; out["linkage"] = linkage;
    out["variance"] = dot(weights, matvec(c, weights));
    out["volatility"] = std::sqrt(number(out, "variance", 0));
    out["algorithm"] = "single-link correlation distance sqrt((1-rho)/2), dendrogram leaf order, recursive bisection with inverse-variance cluster portfolios";
    out["validation_limit"] = "HRP is an allocation heuristic, not a mean-variance optimum. Tied clustering distances and leaf ordering can change bisection allocations; ties resolve by input index.";
    return out;
}

inline Value multi_asset_backtest(const Value& p) {
    Matrix prices = read_matrix(p.at("prices"), "prices", 3, 100000);
    size_t times = prices.size(), assets = prices[0].size();
    require(times * assets <= 2000000, "multi-asset simulation exceeds two million price cells");
    for (size_t t = 0; t < times; ++t)
        for (size_t j = 0; j < assets; ++j) {
            require(prices[t][j] >= 0 && (t || prices[t][j] > 0), "prices must be nonnegative and initial prices positive");
            if (t && prices[t - 1][j] == 0) require(prices[t][j] == 0, "zero-price delisting must remain absorbing");
        }
    const auto& targets_json = p.at("target_weights");
    require(targets_json.kind == Value::Array && targets_json.a.size() == times,
            "target_weights requires one row per price close; null means no new signal");
    std::vector<Vec> targets(times);
    for (size_t t = 0; t < times; ++t) {
        if (targets_json.a[t].kind == Value::Null) continue;
        targets[t] = vector(targets_json.a[t], "target weight row", assets, assets);
        double sum = 0;
        for (double weight : targets[t]) { require(weight >= 0 && weight <= 1, "target weights must be long-only"); sum += weight; }
        require(sum <= 1 + 1e-12, "target weights may not borrow cash or sum above one");
        if (sum > 1) for (double& weight : targets[t]) weight /= sum;
    }
    Vec availability = p.has("availability_indices") ? vector(p.at("availability_indices"), "availability_indices", times, times) : Vec(times);
    if (!p.has("availability_indices")) for (size_t t = 0; t < times; ++t) availability[t] = static_cast<double>(t);
    for (size_t t = 0; t < times; ++t)
        require(availability[t] >= t && availability[t] <= 200000 && availability[t] == std::floor(availability[t]),
                "availability_indices must be integer publication closes no earlier than their signal row");
    int lag = integer(p, "execution_lag", 1, 1, 100000);
    double commission = number(p, "commission_bps", 1), slippage = number(p, "slippage_bps", 1);
    require(commission >= 0 && slippage >= 0 && commission + slippage < 10000,
            "nonnegative transaction costs must total less than 10000 bps");
    double cost = (commission + slippage) / 10000;
    double initial = number(p, "initial_cash", 100000);
    require(initial > 0, "initial_cash must be positive");
    bool liquidate = boolean(p, "liquidate_final", false);
    Vec shares(assets, 0), equity{initial}, cash_curve{initial}, returns, cash_weights{1};
    Matrix weights(1, Vec(assets, 0));
    double cash = initial, total_cost = 0;
    bool bankrupt = false;
    Value trades = Value::array();
    int active = -1;
    // Schedule sorted by publication then signal index, so delayed publications
    // are not overwritten by signals that were actually published earlier.
    std::vector<size_t> publications;
    for (size_t t = 0; t < times; ++t) if (!targets[t].empty()) publications.push_back(t);
    std::stable_sort(publications.begin(), publications.end(), [&](size_t a, size_t b) {
        if (availability[a] != availability[b]) return availability[a] < availability[b];
        return a < b;
    });
    size_t next_publication = 0;
    for (size_t t = 1; t < times; ++t) {
        Vec current_values(assets);
        double pre_equity = cash;
        for (size_t j = 0; j < assets; ++j) { current_values[j] = shares[j] * prices[t][j]; pre_equity += current_values[j]; }
        require(pre_equity >= 0 && std::isfinite(pre_equity), "portfolio equity became negative or non-finite");
        if (pre_equity == 0) {
            bankrupt = true;
            returns.push_back(equity.back() > 0 ? -1. : 0.);
            equity.push_back(0); cash_curve.push_back(0); cash_weights.push_back(0);
            weights.emplace_back(assets, 0);
            continue;
        }
        int eligible = active;
        while (next_publication < publications.size() && availability[publications[next_publication]] + lag <= t) {
            eligible = static_cast<int>(publications[next_publication]); ++next_publication;
        }
        bool terminal = liquidate && t + 1 == times;
        if (eligible != active || terminal) {
            Vec target = terminal ? Vec(assets, 0) : targets[static_cast<size_t>(eligible)];
            for (size_t j = 0; j < assets; ++j)
                require(prices[t][j] > 0 || target[j] == 0,
                        "cannot allocate to an explicitly zero-price/delisted asset");
            auto cost_at = [&](double post_equity) {
                double traded = 0;
                for (size_t j = 0; j < assets; ++j) traded += std::abs(post_equity * target[j] - current_values[j]);
                return cost * traded;
            };
            double lo = 0, hi = pre_equity;
            for (int iteration = 0; iteration < 100; ++iteration) {
                double post = .5 * (lo + hi);
                if (post + cost_at(post) > pre_equity) hi = post; else lo = post;
            }
            double post_equity = .5 * (lo + hi), fee = cost_at(post_equity), traded = 0;
            Vec notionals(assets);
            for (size_t j = 0; j < assets; ++j) {
                notionals[j] = post_equity * target[j] - current_values[j];
                traded += std::abs(notionals[j]);
                shares[j] = prices[t][j] > 0 ? post_equity * target[j] / prices[t][j] : 0;
            }
            cash = post_equity * std::max(1 - std::accumulate(target.begin(), target.end(), 0.), 0.);
            total_cost += fee;
            Value trade = Value::object();
            trade["execution_index"] = static_cast<double>(t);
            trade["signal_index"] = terminal ? Value() : Value(eligible);
            trade["available_index"] = terminal ? Value() : Value(availability[static_cast<size_t>(eligible)]);
            trade["notionals"] = notionals; trade["cost"] = fee;
            trade["turnover"] = traded / pre_equity;
            trade["pre_trade_equity"] = pre_equity; trade["post_trade_equity"] = post_equity;
            trade["reason"] = terminal ? "terminal_liquidation" : "published_target";
            trades.a.push_back(trade); active = eligible;
        }
        double marked = cash;
        Vec current_weights(assets);
        for (size_t j = 0; j < assets; ++j) marked += shares[j] * prices[t][j];
        require(marked > 0 && std::isfinite(marked), "portfolio equity exhausted or non-finite");
        for (size_t j = 0; j < assets; ++j) current_weights[j] = shares[j] * prices[t][j] / marked;
        returns.push_back(marked / equity.back() - 1); equity.push_back(marked);
        cash_curve.push_back(cash); cash_weights.push_back(cash / marked); weights.push_back(current_weights);
    }
    Value rp = Value::object(); rp["returns"] = returns;
    rp["periods_per_year"] = number(p, "periods_per_year", 252); rp["confidence"] = number(p, "confidence", .95);
    Value out = risk(rp);
    out["equity_curve"] = equity; out["cash_curve"] = cash_curve; out["cash_weights"] = cash_weights;
    out["weights"] = matrix_json(weights); out["returns"] = returns; out["trades"] = trades;
    out["initial_cash"] = initial; out["final_equity"] = equity.back(); out["total_cost"] = total_cost;
    out["execution_lag"] = lag; out["liquidate_final"] = liquidate;
    out["bankrupt"] = bankrupt;
    out["execution"] = "Published targets execute at publication close index plus positive execution_lag; holdings drift between distinct signal rows. Cash/share accounting solves post-fee target equity self-consistently.";
    out["validation_limit"] = "Long-only fractional holdings; zero-rate cash; fixed proportional commission/slippage fees; no borrow, volume/capacity, stochastic fills, market impact, calendars or automatic corporate-action adjustments. Zero prices represent an explicit absorbing total-loss delisting, not missing data. After total bankruptcy, equity remains zero, reported weights are zero and subsequent returns are zero by convention.";
    return out;
}

} // namespace ql_port
