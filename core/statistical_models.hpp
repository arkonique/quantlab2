#pragma once
#include <array>

// Statistical estimators use per-observation decimal returns throughout.
namespace ql_stats {

inline Matrix matrix_input(const Value& input, const std::string& label,
                           size_t minimum_rows = 2, size_t maximum_columns = 50) {
    require(input.kind == Value::Array && input.a.size() >= minimum_rows && input.a.size() <= 20000,
            label + " needs " + std::to_string(minimum_rows) + "..20000 observation rows");
    Matrix data;
    size_t columns = 0;
    for (const auto& row : input.a) {
        Vec values = vector(row, label + " row", 1, maximum_columns);
        if (columns == 0) columns = values.size();
        require(values.size() == columns, label + " must be rectangular");
        data.push_back(std::move(values));
    }
    require(data.size() * columns <= 1000000, label + " exceeds one million values");
    return data;
}

inline Value as_json(const Matrix& matrix) {
    Value result = Value::array();
    for (const auto& row : matrix) result.a.emplace_back(row);
    return result;
}

inline Matrix zeros(size_t n, size_t m) { return Matrix(n, Vec(m, 0.0)); }

struct Spectrum { Vec values; Matrix vectors; bool converged; };

inline Spectrum symmetric_eigen(Matrix a) {
    const size_t n = a.size();
    Matrix v = zeros(n, n);
    double scale = 0;
    for (size_t i = 0; i < n; ++i) { v[i][i] = 1; scale = std::max(scale, std::abs(a[i][i])); }
    bool converged = n == 1;
    for (size_t iteration = 0; iteration < 60 * n * n && n > 1; ++iteration) {
        size_t p = 0, q = 1; double largest = 0;
        for (size_t i = 0; i < n; ++i) for (size_t j = i + 1; j < n; ++j)
            if (std::abs(a[i][j]) > largest) { largest = std::abs(a[i][j]); p = i; q = j; }
        if (largest <= 1e-13 * std::max(scale, 1e-30)) { converged = true; break; }
        double angle = .5 * std::atan2(2 * a[p][q], a[q][q] - a[p][p]);
        double c = std::cos(angle), s = std::sin(angle);
        double app = a[p][p], aqq = a[q][q], apq = a[p][q];
        a[p][p] = c*c*app - 2*c*s*apq + s*s*aqq;
        a[q][q] = s*s*app + 2*c*s*apq + c*c*aqq;
        a[p][q] = a[q][p] = 0;
        for (size_t k = 0; k < n; ++k) {
            if (k != p && k != q) {
                double kp = a[k][p], kq = a[k][q];
                a[k][p] = a[p][k] = c*kp - s*kq;
                a[k][q] = a[q][k] = s*kp + c*kq;
            }
            double vp = v[k][p], vq = v[k][q];
            v[k][p] = c*vp - s*vq; v[k][q] = s*vp + c*vq;
        }
    }
    std::vector<size_t> order(n); std::iota(order.begin(), order.end(), 0);
    std::stable_sort(order.begin(), order.end(), [&](size_t i, size_t j) { return a[i][i] > a[j][j]; });
    Vec values(n); Matrix eigenvectors = zeros(n, n);
    for (size_t j = 0; j < n; ++j) {
        require(a[order[j]][order[j]] >= -1e-9 * std::max(scale, 1e-30), "covariance is numerically indefinite");
        values[j] = std::max(a[order[j]][order[j]], 0.0);
        size_t pivot = 0;
        for (size_t i = 1; i < n; ++i) if (std::abs(v[i][order[j]]) > std::abs(v[pivot][order[j]])) pivot = i;
        double sign = v[pivot][order[j]] < 0 ? -1.0 : 1.0;
        for (size_t i = 0; i < n; ++i) eigenvectors[i][j] = sign * v[i][order[j]];
    }
    return {values, eigenvectors, converged};
}

struct Covariance { Matrix covariance; Vec means; Vec weights; double shrinkage = 0; double effective_n = 0; };

inline Covariance estimate_covariance(const Matrix& data, const std::string& method,
                                      double decay, bool center) {
    const size_t n = data.size(), d = data[0].size();
    require(method == "sample" || method == "ewma" || method == "oas", "covariance method must be sample, ewma, or oas");
    require(decay > 0 && decay < 1, "decay must lie strictly between zero and one");
    Covariance output{zeros(d, d), Vec(d, 0), Vec(n, 1.0 / n)};
    if (method == "ewma") {
        double total = 0, weight = 1;
        for (size_t i = n; i > 0; --i) { output.weights[i-1] = weight; total += weight; weight *= decay; }
        for (double& w : output.weights) w /= total;
    }
    double weight_square = 0;
    for (size_t t = 0; t < n; ++t) {
        weight_square += output.weights[t] * output.weights[t];
        if (center) for (size_t j = 0; j < d; ++j) output.means[j] += output.weights[t] * data[t][j];
    }
    output.effective_n = 1 / weight_square;
    double correction = method == "sample" && center ? static_cast<double>(n) / (n - 1) : 1.0;
    for (size_t t = 0; t < n; ++t) for (size_t i = 0; i < d; ++i) for (size_t j = 0; j < d; ++j)
        output.covariance[i][j] += correction * output.weights[t] * (data[t][i] - output.means[i]) * (data[t][j] - output.means[j]);
    if (method == "oas" && d > 1) {
        double trace = 0, trace_square = 0;
        for (size_t i = 0; i < d; ++i) {
            trace += output.covariance[i][i];
            for (size_t j = 0; j < d; ++j) trace_square += output.covariance[i][j] * output.covariance[i][j];
        }
        double denominator = (n + 1.0) * (trace_square - trace * trace / d);
        output.shrinkage = denominator <= 0 ? 1.0 : std::min((trace_square + trace*trace) / denominator, 1.0);
        for (size_t i = 0; i < d; ++i) for (size_t j = 0; j < d; ++j)
            output.covariance[i][j] = (1-output.shrinkage) * output.covariance[i][j] + (i == j ? output.shrinkage*trace/d : 0);
    }
    return output;
}

inline Value covariance_model(const Value& p) {
    Matrix data = matrix_input(p.at("returns"), "returns");
    std::string method = string(p, "method", "oas");
    Covariance estimate = estimate_covariance(data, method, number(p, "decay", .94), boolean(p, "center", true));
    auto spectrum = symmetric_eigen(estimate.covariance);
    size_t d = data[0].size();
    int components = integer(p, "components", static_cast<int>(d), 1, static_cast<int>(d));
    double trace = std::accumulate(spectrum.values.begin(), spectrum.values.end(), 0.0);
    Vec ratios; for (double eigenvalue : spectrum.values) ratios.push_back(trace > 0 ? eigenvalue/trace : 0);
    Matrix loading = zeros(d, components);
    for (size_t i = 0; i < d; ++i) for (int j = 0; j < components; ++j) loading[i][j] = spectrum.vectors[i][j];
    Value correlation_matrix = Value::array();
    for (size_t i = 0; i < d; ++i) {
        Value row = Value::array();
        for (size_t j = 0; j < d; ++j) {
            double denominator = std::sqrt(estimate.covariance[i][i] * estimate.covariance[j][j]);
            row.a.push_back(denominator > 0 ? Value(std::clamp(estimate.covariance[i][j]/denominator, -1., 1.)) : Value());
        }
        correlation_matrix.a.push_back(row);
    }
    Value result = Value::object();
    result["covariance"] = as_json(estimate.covariance); result["correlation"] = correlation_matrix;
    result["mean"] = estimate.means; result["method"] = method; result["shrinkage"] = estimate.shrinkage;
    result["effective_observations"] = estimate.effective_n; result["eigenvalues"] = spectrum.values;
    result["eigenvectors"] = as_json(loading); result["explained_variance_ratio"] = ratios;
    result["eigensolver_converged"] = spectrum.converged;
    double smallest = spectrum.values.back(), largest = spectrum.values.front();
    result["condition_number"] = smallest > 1e-12 * largest && smallest > 0 ? Value(largest/smallest) : Value();
    result["singular"] = smallest <= 1e-12 * largest || smallest == 0;
    result["estimator_convention"] = method == "sample" ? "Centered sample uses n-1; center=false returns uncentered second moment with n denominator." : method == "oas" ? "OAS uses ML n-denominator covariance and the scikit-learn simplified OAS intensity (2/p terms omitted). Gaussian-moment shrinkage target is scaled identity." : "Finite-history exponentially weighted population covariance; weights normalized to one; weighted mean if centered; no unbiased correction.";
    result["units"] = "covariance per observation; PCA eigenvectors are columns; no annualization";
    return result;
}

inline Value factor_model(const Value& p) {
    Matrix factors = matrix_input(p.at("factors"), "factors", 3, 32);
    Vec y = vector(p.at("y"), "y", 3, 20000);
    require(y.size() == factors.size(), "factors/y observation counts differ");
    const size_t n = y.size(); bool intercept = boolean(p, "intercept", true);
    const size_t k = factors[0].size() + (intercept ? 1 : 0);
    require(n > k, "regression needs more observations than coefficients");
    require(n*k*k <= 40000000, "regression operation budget exceeded");
    int lags = integer(p, "hac_lags", 0, 0, static_cast<int>(std::min<size_t>(n-1, 1000)));
    require(static_cast<double>(n)*k*k*(lags+1) <= 100000000, "HAC operation budget exceeded; reduce observations, factors or lags");
    bool correction = boolean(p, "small_sample", true);
    Matrix x = zeros(n,k);
    for (size_t t = 0; t < n; ++t) {
        if (intercept) x[t][0] = 1;
        for (size_t j = 0; j < factors[0].size(); ++j) x[t][j+(intercept?1:0)] = factors[t][j];
    }
    // Column-scaled, column-pivoted Householder QR. Never solve normal equations for beta.
    Vec scales(k,0);
    Matrix a = x; Vec transformed = y;
    for (size_t j = 0; j < k; ++j) {
        for (size_t t = 0; t < n; ++t) scales[j] = std::hypot(scales[j], a[t][j]);
        require(scales[j] > 0 && std::isfinite(scales[j]), "zero or overflowed regression column");
        for (size_t t = 0; t < n; ++t) a[t][j] /= scales[j];
    }
    std::vector<size_t> permutation(k); std::iota(permutation.begin(),permutation.end(),0);
    double minimum_diagonal = 1, maximum_diagonal = 0;
    for (size_t j = 0; j < k; ++j) {
        size_t pivot = j; double best = -1;
        for (size_t c = j; c < k; ++c) {
            double norm = 0; for (size_t t = j; t < n; ++t) norm = std::hypot(norm,a[t][c]);
            if (norm > best) { best = norm; pivot = c; }
        }
        require(best > 1e-10, "rank-deficient or severely ill-conditioned factor design");
        if (pivot != j) { for (size_t t = 0; t < n; ++t) std::swap(a[t][pivot],a[t][j]); std::swap(permutation[pivot],permutation[j]); }
        double norm = 0; for (size_t t = j; t < n; ++t) norm = std::hypot(norm,a[t][j]);
        double diagonal = -std::copysign(norm,a[j][j]);
        Vec householder(n-j); for (size_t t = j; t < n; ++t) householder[t-j] = a[t][j];
        householder[0] -= diagonal; double vv = dot(householder,householder);
        require(vv > 0, "degenerate Householder reflector");
        for (size_t c = j; c < k; ++c) {
            double projection = 0; for (size_t t = j; t < n; ++t) projection += householder[t-j]*a[t][c];
            projection *= 2/vv;
            for (size_t t = j; t < n; ++t) a[t][c] -= projection*householder[t-j];
        }
        double projection = 0; for (size_t t = j; t < n; ++t) projection += householder[t-j]*transformed[t];
        projection *= 2/vv; for (size_t t = j; t < n; ++t) transformed[t] -= projection*householder[t-j];
        a[j][j] = diagonal; for (size_t t = j+1; t < n; ++t) a[t][j] = 0;
        minimum_diagonal = std::min(minimum_diagonal,std::abs(diagonal)); maximum_diagonal = std::max(maximum_diagonal,std::abs(diagonal));
    }
    Vec pivoted_beta(k,0), coefficients(k,0);
    for (size_t j = k; j > 0; --j) {
        size_t row = j-1; double rhs = transformed[row];
        for (size_t c = row+1; c < k; ++c) rhs -= a[row][c]*pivoted_beta[c];
        pivoted_beta[row] = rhs/a[row][row];
        coefficients[permutation[row]] = pivoted_beta[row]/scales[permutation[row]];
    }
    Matrix inverse_r = zeros(k,k), bread = zeros(k,k);
    for (size_t column = 0; column < k; ++column) for (size_t j = k; j > 0; --j) {
        size_t row = j-1; double rhs = row == column ? 1.0 : 0.0;
        for (size_t c = row+1; c < k; ++c) rhs -= a[row][c]*inverse_r[c][column];
        inverse_r[row][column] = rhs/a[row][row];
    }
    for (size_t i = 0; i < k; ++i) for (size_t j = 0; j < k; ++j) {
        double element = dot(inverse_r[i], inverse_r[j]);
        bread[permutation[i]][permutation[j]] = element/(scales[permutation[i]]*scales[permutation[j]]);
    }
    Vec residuals(n), fitted(n); double sse = 0, tss = 0, ym = intercept ? mean(y) : 0;
    Matrix scores = zeros(n,k);
    for (size_t t = 0; t < n; ++t) {
        fitted[t] = dot(x[t],coefficients); residuals[t] = y[t]-fitted[t];
        sse += residuals[t]*residuals[t]; tss += (y[t]-ym)*(y[t]-ym);
        for (size_t j = 0; j < k; ++j) scores[t][j] = x[t][j]*residuals[t];
    }
    Matrix meat = zeros(k,k), covariance = zeros(k,k), iid = zeros(k,k);
    for (size_t t = 0; t < n; ++t) for (size_t i = 0; i < k; ++i) for (size_t j = 0; j < k; ++j) meat[i][j] += scores[t][i]*scores[t][j];
    for (int lag = 1; lag <= lags; ++lag) {
        double weight = 1.0-static_cast<double>(lag)/(lags+1);
        for (size_t t = lag; t < n; ++t) for (size_t i = 0; i < k; ++i) for (size_t j = 0; j < k; ++j)
            meat[i][j] += weight*(scores[t][i]*scores[t-lag][j]+scores[t-lag][i]*scores[t][j]);
    }
    double finite_correction = correction ? static_cast<double>(n)/(n-k) : 1.0;
    Matrix intermediate = zeros(k,k);
    for (size_t i = 0; i < k; ++i) for (size_t j = 0; j < k; ++j) for (size_t c = 0; c < k; ++c) intermediate[i][j] += bread[i][c]*meat[c][j];
    for (size_t i = 0; i < k; ++i) for (size_t j = 0; j < k; ++j) {
        for (size_t c = 0; c < k; ++c) covariance[i][j] += finite_correction*intermediate[i][c]*bread[c][j];
        iid[i][j] = sse/(n-k)*bread[i][j];
    }
    Vec se; Value tstats = Value::array(), probabilities = Value::array();
    for (size_t i = 0; i < k; ++i) {
        double standard_error = std::sqrt(std::max(covariance[i][i],0.0)); se.push_back(standard_error);
        tstats.a.push_back(standard_error > 0 ? Value(coefficients[i]/standard_error) : Value());
        probabilities.a.push_back(standard_error > 0 ? Value(2*cdf(-std::abs(coefficients[i]/standard_error))) : Value());
    }
    Value result = Value::object(); result["coefficients"] = coefficients; result["standard_errors_hac"] = se;
    result["t_statistics_hac"] = tstats; result["p_values_normal"] = probabilities;
    result["covariance_hac"] = as_json(covariance); result["covariance_iid"] = as_json(iid);
    result["residuals"] = residuals; result["fitted"] = fitted;
    result["r_squared"] = tss > 0 ? Value(1-sse/tss) : Value();
    result["adjusted_r_squared"] = tss > 0 ? Value(1-(sse/(n-k))/(tss/(n-(intercept?1:0)))) : Value();
    result["residual_variance"] = sse/(n-k); result["observations"] = static_cast<double>(n);
    result["coefficient_count"] = static_cast<double>(k); result["intercept"] = intercept; result["hac_lags"] = lags;
    result["small_sample_correction"] = finite_correction; result["scaled_qr_diagonal_ratio"] = maximum_diagonal/minimum_diagonal;
    result["solver"] = "column-scaled column-pivoted Householder QR; scaled QR diagonal ratio is a diagnostic, not a matrix condition number";
    result["inference_assumption"] = "Newey-West Bartlett HAC for consecutive equally spaced observations; asymptotic normal two-sided p values. No cluster, multiple-test, or information-time alignment inference.";
    return result;
}

inline Value linear_prediction(const Value& p) {
    Matrix factors = matrix_input(p.at("factors"), "factors", 1, 32);
    Vec y = vector(p.at("y"), "y", 1, 20000);
    Vec coefficients = vector(p.at("coefficients"), "coefficients", 1, 33);
    bool intercept = boolean(p, "intercept", true);
    require(y.size() == factors.size(), "factors/y observation counts differ");
    require(coefficients.size() == factors[0].size() + (intercept ? 1 : 0), "frozen coefficients do not match the feature order");
    double baseline = number(p, "baseline_value", 0), squared = 0, absolute = 0, baseline_squared = 0, correct = 0;
    Vec predictions, residuals; Matrix contributions;
    for (size_t i = 0; i < y.size(); ++i) {
        Vec terms;
        if (intercept) terms.push_back(coefficients[0]);
        double prediction = intercept ? coefficients[0] : 0;
        for (size_t j = 0; j < factors[i].size(); ++j) {
            double term = factors[i][j] * coefficients[j + (intercept ? 1 : 0)];
            terms.push_back(term); prediction += term;
        }
        double residual = y[i] - prediction;
        squared += residual * residual; absolute += std::abs(residual);
        baseline_squared += (y[i] - baseline) * (y[i] - baseline);
        if ((prediction > 0) == (y[i] > 0) && (prediction == 0) == (y[i] == 0)) correct += 1;
        predictions.push_back(prediction); residuals.push_back(residual); contributions.push_back(terms);
    }
    Value result = Value::object();
    result["predictions"] = predictions; result["residuals"] = residuals;
    result["contributions"] = as_json(contributions); result["coefficients"] = coefficients;
    result["observations"] = static_cast<double>(y.size()); result["mse"] = squared / y.size();
    result["rmse"] = std::sqrt(squared / y.size()); result["mae"] = absolute / y.size();
    result["baseline_mse"] = baseline_squared / y.size(); result["baseline_value"] = baseline;
    result["r_squared_vs_baseline"] = baseline_squared > 0 ? Value(1 - squared / baseline_squared) : Value();
    result["direction_accuracy"] = correct / y.size(); result["fitted_on_evaluation_rows"] = false;
    result["scope"] = "Frozen supplied coefficients; no fitting or tuning on evaluation observations. Contributions are model terms, not identified causal effects.";
    return result;
}

inline double hac_long_run_variance(const Vec& series, int lags) {
    const size_t n = series.size();
    double m = mean(series);
    Vec centered(n);
    for (size_t i = 0; i < n; ++i) centered[i] = series[i] - m;
    double lrv = 0;
    for (size_t i = 0; i < n; ++i) lrv += centered[i] * centered[i];
    lrv /= static_cast<double>(n);
    for (int lag = 1; lag <= lags && static_cast<size_t>(lag) < n; ++lag) {
        double weight = 1.0 - static_cast<double>(lag) / (lags + 1.0);
        double cov = 0;
        for (size_t t = lag; t < n; ++t) cov += centered[t] * centered[t - lag];
        cov /= static_cast<double>(n);
        lrv += 2.0 * weight * cov;
    }
    return lrv;
}

inline Value forecast_comparison(const Value& p) {
    Vec base_pred = vector(p.at("baseline_predictions"), "baseline_predictions", 3, 20000);
    const size_t n = base_pred.size();
    Vec base_res = vector(p.at("baseline_residuals"), "baseline_residuals", n, n);
    Vec aug_pred = vector(p.at("augmented_predictions"), "augmented_predictions", n, n);
    Vec aug_res = vector(p.at("augmented_residuals"), "augmented_residuals", n, n);
    int lags = integer(p, "hac_lags", 0, 0, static_cast<int>(std::min<size_t>(n - 1, 1000)));
    double alpha = number(p, "alpha", 0.05);
    require(alpha > 0 && alpha < 1, "alpha must lie strictly between 0 and 1");
    Vec y(n), cw(n), dm(n), dir_returns(n);
    double base_sq = 0, aug_sq = 0, base_abs = 0, aug_abs = 0, base_dir = 0, aug_dir = 0;
    for (size_t i = 0; i < n; ++i) {
        double y_base = base_pred[i] + base_res[i];
        double y_aug = aug_pred[i] + aug_res[i];
        require(std::abs(y_base - y_aug) <= 1e-6 * (1.0 + std::max(std::abs(y_base), std::abs(y_aug))),
                "baseline and augmented predictions must evaluate the exact same target observations");
        y[i] = y_aug;
        double e_b2 = base_res[i] * base_res[i];
        double e_a2 = aug_res[i] * aug_res[i];
        double diff_p = base_pred[i] - aug_pred[i];
        base_sq += e_b2; aug_sq += e_a2;
        base_abs += std::abs(base_res[i]); aug_abs += std::abs(aug_res[i]);
        if ((base_pred[i] > 0) == (y[i] > 0) && (base_pred[i] == 0) == (y[i] == 0)) base_dir += 1.0;
        if ((aug_pred[i] > 0) == (y[i] > 0) && (aug_pred[i] == 0) == (y[i] == 0)) aug_dir += 1.0;
        dm[i] = e_b2 - e_a2;
        cw[i] = e_b2 - e_a2 + diff_p * diff_p;
        double sign = aug_pred[i] > 0 ? 1.0 : (aug_pred[i] < 0 ? -1.0 : 0.0);
        dir_returns[i] = sign * y[i];
    }
    double base_mse = base_sq / n, aug_mse = aug_sq / n;
    double base_rmse = std::sqrt(base_mse), aug_rmse = std::sqrt(aug_mse);
    double cw_lrv = hac_long_run_variance(cw, lags), dm_lrv = hac_long_run_variance(dm, lags);
    double cw_se = cw_lrv > 1e-30 ? std::sqrt(cw_lrv / n) : 0.0;
    double dm_se = dm_lrv > 1e-30 ? std::sqrt(dm_lrv / n) : 0.0;
    double cw_stat = cw_se > 0 ? mean(cw) / cw_se : std::numeric_limits<double>::quiet_NaN();
    double dm_stat = dm_se > 0 ? mean(dm) / dm_se : std::numeric_limits<double>::quiet_NaN();
    double cw_p1 = std::isfinite(cw_stat) ? 1.0 - cdf(cw_stat) : std::numeric_limits<double>::quiet_NaN();
    double dm_p2 = std::isfinite(dm_stat) ? 2.0 * cdf(-std::abs(dm_stat)) : std::numeric_limits<double>::quiet_NaN();
    double pearson = correlation(aug_pred, y);
    double spearman = correlation(ranks(aug_pred), ranks(y));
    double base_pearson = correlation(base_pred, y);
    double base_spearman = correlation(ranks(base_pred), ranks(y));
    double y_sq = 0, y_sum = 0;
    for (double value : y) { y_sq += value * value; y_sum += value; }
    double y_mean = y_sum / static_cast<double>(n);
    double mean_sq = 0;
    for (double value : y) { double dev = value - y_mean; mean_sq += dev * dev; }
    auto skill_ratio = [](double sse, double denom) -> Value {
        return denom > 0 && std::isfinite(sse) ? Value(1.0 - sse / denom) : Value();
    };
    double dir_sd = std::sqrt(variance(dir_returns));
    bool supported = (aug_mse < base_mse) && std::isfinite(cw_p1) && (cw_p1 <= alpha) && std::isfinite(pearson) && (pearson > 0);
    Value result = Value::object();
    result["observations"] = static_cast<double>(n);
    result["hac_lags"] = lags;
    result["alpha"] = alpha;
    result["baseline_mse"] = base_mse;
    result["augmented_mse"] = aug_mse;
    result["baseline_rmse"] = base_rmse;
    result["augmented_rmse"] = aug_rmse;
    result["rmse_improvement_pct"] = base_rmse > 0 ? Value(100.0 * (1.0 - aug_rmse / base_rmse)) : Value();
    result["oos_r_squared_vs_baseline"] = base_mse > 0 ? Value(1.0 - aug_mse / base_mse) : Value();
    result["baseline_mae"] = base_abs / n;
    result["augmented_mae"] = aug_abs / n;
    result["baseline_direction_accuracy"] = base_dir / n;
    result["augmented_direction_accuracy"] = aug_dir / n;
    result["baseline_pearson_ic"] = std::isfinite(base_pearson) ? Value(base_pearson) : Value();
    result["baseline_spearman_ic"] = std::isfinite(base_spearman) ? Value(base_spearman) : Value();
    result["augmented_pearson_ic"] = std::isfinite(pearson) ? Value(pearson) : Value();
    result["augmented_spearman_ic"] = std::isfinite(spearman) ? Value(spearman) : Value();
    result["zero_forecast_rmse"] = std::sqrt(y_sq / static_cast<double>(n));
    result["mean_forecast_rmse"] = std::sqrt(mean_sq / static_cast<double>(n));
    result["baseline_r_squared_vs_zero"] = skill_ratio(base_sq, y_sq);
    result["augmented_r_squared_vs_zero"] = skill_ratio(aug_sq, y_sq);
    result["baseline_r_squared_vs_mean"] = skill_ratio(base_sq, mean_sq);
    result["augmented_r_squared_vs_mean"] = skill_ratio(aug_sq, mean_sq);
    result["clark_west_statistic"] = std::isfinite(cw_stat) ? Value(cw_stat) : Value();
    result["clark_west_p_value_one_sided"] = std::isfinite(cw_p1) ? Value(cw_p1) : Value();
    result["diebold_mariano_statistic"] = std::isfinite(dm_stat) ? Value(dm_stat) : Value();
    result["diebold_mariano_p_value_two_sided"] = std::isfinite(dm_p2) ? Value(dm_p2) : Value();
    result["directional_sharpe_per_obs"] = dir_sd > 0 ? Value(mean(dir_returns) / dir_sd) : Value();
    result["edge_supported"] = supported;
    result["inference_assumption"] = "Bartlett Newey-West HAC asymptotic normal inference for Clark-West (2007) nested MSPE-adjusted test (one-sided upper tail) and Diebold-Mariano (1995) squared-error differential (two-sided).";
    result["scope"] = "Evaluates frozen out-of-sample forecast errors on identical targets. Skill versus zero uses a forecast of 0. Skill versus the mean uses this holdout sample's own mean, which is a diagnostic constant and not a forecast known in advance. edge_supported requires lower augmented MSE, positive augmented Pearson correlation, and a Clark-West one-sided p-value at or below alpha. This does not adjust for multiple hypothesis searches or transaction costs.";
    return result;
}

struct GarchParameters { double omega, alpha, beta; };

inline double garch_objective(const Vec& residuals, double initial, const GarchParameters& parameters,
                              Vec* conditional = nullptr) {
    double h = initial, objective = 0;
    if (conditional) conditional->clear();
    for (size_t t = 0; t < residuals.size(); ++t) {
        if (t) h = parameters.omega + parameters.alpha*residuals[t-1]*residuals[t-1] + parameters.beta*h;
        if (!(h > 1e-300) || !std::isfinite(h)) return 1e100;
        objective += .5*(std::log(2*3.14159265358979323846)+std::log(h)+residuals[t]*residuals[t]/h);
        if (conditional) conditional->push_back(h);
    }
    return objective;
}

inline double logistic(double x) { return x >= 0 ? 1/(1+std::exp(-x)) : std::exp(x)/(1+std::exp(x)); }
inline double logit(double x) { return std::log(x/(1-x)); }
inline GarchParameters unpack(const std::array<double,3>& x) {
    double persistence = .999*logistic(x[1]), share = logistic(x[2]);
    return {std::exp(std::clamp(x[0],-20.0,5.0)),persistence*share,persistence*(1-share)};
}

struct Minimum { std::array<double,3> x; double value; int iterations; bool converged; };

inline Minimum minimize_garch(const Vec& residuals, std::array<double,3> start, int maximum) {
    using Point = std::pair<double,std::array<double,3>>;
    auto evaluate = [&](const std::array<double,3>& x) { return garch_objective(residuals,1.0,unpack(x)); };
    std::array<Point,4> simplex;
    simplex[0] = {evaluate(start),start};
    for (int j = 0; j < 3; ++j) { auto x=start; x[j]+=.25; simplex[j+1]={evaluate(x),x}; }
    bool converged = false; int iteration = 0;
    for (; iteration < maximum; ++iteration) {
        std::sort(simplex.begin(),simplex.end(),[](const Point& a,const Point& b){return a.first<b.first;});
        double diameter=0;
        for (int i=1;i<4;++i) for(int j=0;j<3;++j) diameter=std::max(diameter,std::abs(simplex[i].second[j]-simplex[0].second[j]));
        if(diameter<1e-5 && simplex[3].first-simplex[0].first<1e-8*(1+std::abs(simplex[0].first))) { converged=true; break; }
        std::array<double,3> centroid{};
        for(int i=0;i<3;++i) for(int j=0;j<3;++j) centroid[j]+=simplex[i].second[j]/3;
        auto affine=[&](double scale){std::array<double,3> x{};for(int j=0;j<3;++j)x[j]=centroid[j]+scale*(centroid[j]-simplex[3].second[j]);return x;};
        auto reflection=affine(1);double reflected=evaluate(reflection);
        if(reflected<simplex[0].first){auto expansion=affine(2);double expanded=evaluate(expansion);simplex[3]=expanded<reflected?Point{expanded,expansion}:Point{reflected,reflection};}
        else if(reflected<simplex[2].first) simplex[3]={reflected,reflection};
        else {
            auto contraction=affine(reflected<simplex[3].first?.5:-.5);double contracted=evaluate(contraction);
            if(contracted<std::min(reflected,simplex[3].first)) simplex[3]={contracted,contraction};
            else for(int i=1;i<4;++i){for(int j=0;j<3;++j)simplex[i].second[j]=.5*(simplex[i].second[j]+simplex[0].second[j]);simplex[i].first=evaluate(simplex[i].second);}
        }
    }
    std::sort(simplex.begin(),simplex.end(),[](const Point& a,const Point& b){return a.first<b.first;});
    return {simplex[0].second,simplex[0].first,iteration,converged};
}

inline Value garch(const Value& p) {
    Vec returns = vector(p.at("returns"),"returns",2,5000);
    bool fit = boolean(p,"fit",true); require(!fit || returns.size()>=30,"GARCH fitting requires at least 30 observations");
    double average = number(p,"mean",mean(returns));
    Vec residuals; double scale_square=0;
    for(double x:returns){double residual=x-average;residuals.push_back(residual);scale_square+=residual*residual/returns.size();}
    require(scale_square>1e-20 && std::isfinite(scale_square),"GARCH requires nonzero finite residual variance");
    int maximum=integer(p,"max_iterations",1000,1,3000),horizon=integer(p,"forecast_steps",10,1,1000);
    GarchParameters parameters{number(p,"omega",.05*scale_square),number(p,"alpha",.1),number(p,"beta",.85)};
    require(parameters.omega>0 && parameters.alpha>=0 && parameters.beta>=0 && parameters.alpha+parameters.beta<1,
            "GARCH requires omega>0, alpha/beta>=0 and alpha+beta<1");
    bool converged=!fit;int iterations=0;
    double starting_objective=garch_objective(residuals,scale_square,parameters);
    if(fit) {
        Vec normalized=residuals;for(double& value:normalized)value/=std::sqrt(scale_square);
        double persistence=std::clamp(parameters.alpha+parameters.beta,.001,.998),share=std::clamp(parameters.alpha/std::max(parameters.alpha+parameters.beta,1e-20),.001,.999);
        std::vector<std::array<double,3>> starts{{std::log(parameters.omega/scale_square),logit(persistence/.999),logit(share)},
            {std::log(.1),logit(.9/.999),logit(.1/.9)},{std::log(.2),logit(.7/.999),logit(.2/.7)}};
        Minimum best{{},1e100,0,false};
        for(const auto& start:starts){auto candidate=minimize_garch(normalized,start,maximum);iterations+=candidate.iterations;if(candidate.value<best.value)best=candidate;}
        parameters=unpack(best.x);parameters.omega*=scale_square;converged=best.converged;
    }
    Vec conditional;double objective=garch_objective(residuals,scale_square,parameters,&conditional);
    require(objective < 1e99 && conditional.size() == returns.size(), "GARCH variance recursion exceeded its numerical range");
    Vec standardized;for(size_t i=0;i<returns.size();++i)standardized.push_back(residuals[i]/std::sqrt(conditional[i]));
    Vec forecasts;double next=parameters.omega+parameters.alpha*residuals.back()*residuals.back()+parameters.beta*conditional.back();
    for(int h=0;h<horizon;++h){forecasts.push_back(next);next=parameters.omega+(parameters.alpha+parameters.beta)*next;}
    Value result=Value::object();result["omega"]=parameters.omega;result["alpha"]=parameters.alpha;result["beta"]=parameters.beta;
    result["persistence"]=parameters.alpha+parameters.beta;result["mean"]=average;result["initial_variance"]=scale_square;
    result["unconditional_variance"]=parameters.omega/(1-parameters.alpha-parameters.beta);
    result["conditional_variances"]=conditional;result["standardized_residuals"]=standardized;result["forecast_variances"]=forecasts;
    result["log_likelihood"]=-objective;result["starting_log_likelihood"]=-starting_objective;result["converged"]=converged;
    result["iterations"]=iterations;result["fit"]=fit;result["observations"]=static_cast<double>(returns.size());
    result["model"]="Gaussian GARCH(1,1), stationary positive variance";
    result["estimation_note"]="Mean is supplied or plug-in sample mean (not jointly optimized). Variance starts at full-sample residual second moment. Fitting is three-start deterministic Nelder-Mead Gaussian QMLE with transformed persistence<0.999 and scaled omega bounds exp(-20)..exp(5); local convergence is not global identification. No parameter standard errors claimed.";
    result["forecast_note"]="Forecasts are conditional variance per observation; first step uses last residual; subsequent steps revert toward stationary variance. Full-sample calibration is not a historical out-of-sample volatility replay.";
    return result;
}

inline std::pair<double,double> empirical_tail(Vec losses,double confidence) {
    std::sort(losses.begin(),losses.end());
    size_t index=static_cast<size_t>(std::ceil(confidence*losses.size()))-1;
    double remaining=(1-confidence)*losses.size(),mass=remaining,total=0;
    for(size_t i=losses.size();i>0 && remaining>0;--i){double take=std::min(1.0,remaining);total+=take*losses[i-1];remaining-=take;}
    return {losses[index],total/mass};
}

inline Value risk_model(const Value& p) {
    Matrix data=matrix_input(p.at("returns"),"returns");size_t n=data.size(),d=data[0].size();
    Vec weights=p.has("weights")?vector(p.at("weights"),"weights",d,d):Vec(d,1.0/d);
    double gross=0;for(double w:weights)gross+=std::abs(w);require(gross>0 && gross<=100,"gross absolute exposure must lie in (0,100]");
    double confidence=number(p,"confidence",.99),decay=number(p,"decay",.94),value=number(p,"portfolio_value",1);
    require(confidence>0 && confidence<1,"confidence must lie strictly between zero and one");require(value>0,"portfolio_value must be positive");
    require(decay>0 && decay<1,"decay must lie strictly between zero and one");
    bool center=boolean(p,"center",true);std::string method=string(p,"method","gaussian");
    require(method=="gaussian" || method=="filtered_historical","risk method must be gaussian or filtered_historical");
    std::string covariance_method=string(p,"covariance_method","sample");
    Covariance estimate=estimate_covariance(data,covariance_method,decay,center);
    Vec marginal=matvec(estimate.covariance,weights);double portfolio_variance=dot(weights,marginal);
    require(portfolio_variance>=-1e-15,"portfolio variance is numerically negative");portfolio_variance=std::max(portfolio_variance,0.0);
    double sigma=std::sqrt(portfolio_variance),expected_return=dot(weights,estimate.means),z=normal_quantile(confidence),normal_multiplier=density(z)/(1-confidence);
    double var=-expected_return+sigma*z,es=-expected_return+sigma*normal_multiplier;
    Vec component_variance;Value component_es=Value::array(),component_volatility=Value::array();
    for(size_t j=0;j<d;++j){component_variance.push_back(weights[j]*marginal[j]);component_volatility.a.push_back(sigma>0?Value(weights[j]*marginal[j]/sigma):Value());component_es.a.push_back(sigma>0?Value(-weights[j]*estimate.means[j]+normal_multiplier*weights[j]*marginal[j]/sigma):Value());}
    Value result=Value::object();
    if(method=="filtered_historical") {
        Vec mu(d,0);if(center)for(const auto& row:data)for(size_t j=0;j<d;++j)mu[j]+=row[j]/n;
        Vec h(d,0);for(const auto& row:data)for(size_t j=0;j<d;++j)h[j]+=(row[j]-mu[j])*(row[j]-mu[j])/n;
        for(double x:h)require(x>1e-20,"filtered historical model requires nonzero variance for every asset");
        Matrix standardized=zeros(n,d);
        for(size_t t=0;t<n;++t)for(size_t j=0;j<d;++j){double e=data[t][j]-mu[j];standardized[t][j]=e/std::sqrt(h[j]);h[j]=decay*h[j]+(1-decay)*e*e;}
        Vec losses;for(size_t t=0;t<n;++t){double outcome=0;for(size_t j=0;j<d;++j)outcome+=weights[j]*(mu[j]+std::sqrt(h[j])*standardized[t][j]);losses.push_back(-outcome);}
        auto tails=empirical_tail(losses,confidence);var=tails.first;es=tails.second;
        result["forecast_asset_variances"]=h;result["filtered_scenario_losses"]=losses;
        result["filtered_note"]="Assetwise EWMA standardized residual vectors preserve simultaneous empirical dependence, then rescale by next-step asset volatility. Equal historical scenario probabilities. Initialization and optional means use the full calibration sample; not an out-of-sample replay.";
    }
    result["method"]=method;result["confidence"]=confidence;result["var_loss"]=var;result["expected_shortfall_loss"]=es;
    result["var_amount"]=value*var;result["expected_shortfall_amount"]=value*es;result["portfolio_value"]=value;
    result["gaussian_mean_return"]=expected_return;result["gaussian_volatility"]=sigma;result["covariance"]=as_json(estimate.covariance);
    result["component_variance"]=component_variance;result["component_gaussian_volatility"]=component_volatility;result["component_gaussian_expected_shortfall"]=component_es;
    result["weights"]=weights;result["gross_exposure"]=gross;
    if(p.has("scenarios")) {
        Matrix scenarios=matrix_input(p.at("scenarios"),"scenarios",1,d);require(scenarios[0].size()==d,"scenario width must match weights");
        Vec pnl;for(const auto& scenario:scenarios)pnl.push_back(value*dot(scenario,weights));result["scenario_pnl"]=pnl;
        result["scenario_note"]="User-defined one-period linear return shocks, not assigned probabilities; no option convexity, liquidity or credit migration inferred.";
    }
    result["risk_units"]="one-observation loss fractions and currency amounts; losses may be negative; component labels remain Gaussian diagnostics even in filtered mode";
    result["validation_limit"]="Linear exposure model; normal tail assumptions can understate extremes. No automatic horizon scaling, nonlinear repricing, liquidity adjustment, or regulatory capital interpretation.";
    return result;
}

} // namespace ql_stats
