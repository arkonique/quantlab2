#pragma once
// General-purpose Statistics & Econometrics engine backed by Eigen 3.4 and
// Boost.Math 1.87 standalone distributions (zero hand-rolled CDF approximations).

#ifndef BOOST_MATH_STANDALONE
#define BOOST_MATH_STANDALONE
#endif

#include <Eigen/Dense>
#include <boost/math/distributions/chi_squared.hpp>
#include <boost/math/distributions/fisher_f.hpp>
#include <boost/math/distributions/normal.hpp>
#include <boost/math/distributions/students_t.hpp>
#include <algorithm>
#include <cmath>
#include <numeric>
#include <random>
#include <string>
#include <vector>
#include "resampling_engine.hpp"

namespace ql_stats_v2 {

static Eigen::VectorXd to_eigen_vec(const Value& v, const std::string& name, size_t min_n = 2) {
    Vec raw = vector(v, name, min_n);
    Eigen::VectorXd out(static_cast<Eigen::Index>(raw.size()));
    for (size_t i = 0; i < raw.size(); ++i) out[static_cast<Eigen::Index>(i)] = raw[i];
    return out;
}

static Eigen::MatrixXd to_eigen_mat(const Value& v, const std::string& name, size_t min_rows = 2) {
    require(v.kind == Value::Array && v.a.size() >= min_rows && v.a.size() <= 500000,
            name + " must be a 2D numeric matrix");
    size_t rows = v.a.size();
    size_t cols = 0;
    std::vector<Vec> buf;
    buf.reserve(rows);
    for (const auto& row : v.a) {
        Vec r = vector(row, name + " row", 1, 2000);
        if (cols == 0) cols = r.size();
        require(r.size() == cols, name + " must be rectangular");
        buf.push_back(std::move(r));
    }
    Eigen::MatrixXd M(static_cast<Eigen::Index>(rows), static_cast<Eigen::Index>(cols));
    for (size_t i = 0; i < rows; ++i)
        for (size_t j = 0; j < cols; ++j)
            M(static_cast<Eigen::Index>(i), static_cast<Eigen::Index>(j)) = buf[i][j];
    return M;
}

static double sorted_quantile(const std::vector<double>& sorted, double q) {
    double pos = q * static_cast<double>(sorted.size() - 1);
    size_t lo = static_cast<size_t>(std::floor(pos));
    size_t hi = std::min(sorted.size() - 1, lo + 1);
    double frac = pos - static_cast<double>(lo);
    return sorted[lo] * (1.0 - frac) + sorted[hi] * frac;
}

static Eigen::VectorXd average_ranks(const Eigen::VectorXd& x) {
    Eigen::Index n = x.size();
    std::vector<Eigen::Index> idx(static_cast<size_t>(n));
    std::iota(idx.begin(), idx.end(), 0);
    std::stable_sort(idx.begin(), idx.end(), [&](Eigen::Index a, Eigen::Index b) { return x[a] < x[b]; });
    Eigen::VectorXd r(n);
    for (size_t i = 0; i < idx.size();) {
        size_t j = i + 1;
        while (j < idx.size() && x[idx[j]] == x[idx[i]]) ++j;
        double avg = 0.5 * static_cast<double>(i + j - 1) + 1.0;
        for (size_t k = i; k < j; ++k) r[idx[k]] = avg;
        i = j;
    }
    return r;
}

static Value descriptive_stats(const Value& p) {
    Eigen::VectorXd x = to_eigen_vec(p.at("x"), "x", 2);
    double n = static_cast<double>(x.size());
    double mu = x.mean();
    Eigen::ArrayXd dev = x.array() - mu;
    double m2 = dev.square().sum() / n;
    double var_s = dev.square().sum() / (n - 1.0);
    double sd_s = std::sqrt(var_s);
    double m3 = dev.cube().sum() / n;
    double m4 = dev.pow(4).sum() / n;
    double skew = (m2 > 1e-24) ? (m3 / std::pow(m2, 1.5)) : 0.0;
    double excess_kurt = (m2 > 1e-24) ? (m4 / (m2 * m2) - 3.0) : 0.0;
    double jb = (n / 6.0) * (skew * skew + 0.25 * excess_kurt * excess_kurt);
    boost::math::chi_squared chi2(2.0);
    double jb_p = 1.0 - boost::math::cdf(chi2, std::max(0.0, jb));

    std::vector<double> s(x.data(), x.data() + x.size());
    std::sort(s.begin(), s.end());
    double q25 = sorted_quantile(s, 0.25);
    double q50 = sorted_quantile(s, 0.50);
    double q75 = sorted_quantile(s, 0.75);

    Value z = Value::object();
    z["count"] = static_cast<int>(x.size());
    z["mean"] = mu;
    z["std"] = sd_s;
    z["variance"] = var_s;
    z["sem"] = sd_s / std::sqrt(n);
    z["min"] = s.front();
    z["q05"] = sorted_quantile(s, 0.05);
    z["q25"] = q25;
    z["median"] = q50;
    z["q75"] = q75;
    z["q95"] = sorted_quantile(s, 0.95);
    z["max"] = s.back();
    z["iqr"] = q75 - q25;
    z["skewness"] = skew;
    z["excess_kurtosis"] = excess_kurt;
    z["jarque_bera_stat"] = jb;
    z["jarque_bera_pvalue"] = jb_p;
    z["normal_at_5pct"] = jb_p >= 0.05;
    z["engine"] = "C++20/Eigen+Boost.Math";
    return z;
}

static Value hypothesis_test(const Value& p) {
    std::string test = string(p, "test", "ttest_2sample");
    double alpha = number(p, "alpha", 0.05);
    require(alpha > 0.0 && alpha < 1.0, "alpha must be in (0, 1)");
    Value z = Value::object();
    z["test"] = test;
    z["alpha"] = alpha;
    z["engine"] = "C++20/Eigen+Boost.Math";

    if (test == "ttest_1sample") {
        Eigen::VectorXd x = to_eigen_vec(p.at("x"), "x", 2);
        double mu0 = number(p, "popmean", 0.0);
        double n = static_cast<double>(x.size());
        double mu = x.mean();
        double sd = std::sqrt((x.array() - mu).square().sum() / (n - 1.0));
        require(sd > 1e-18, "Sample has zero variance");
        double se = sd / std::sqrt(n);
        double tstat = (mu - mu0) / se;
        double df = n - 1.0;
        boost::math::students_t dist(df);
        double pval = 2.0 * (1.0 - boost::math::cdf(dist, std::abs(tstat)));
        double crit = boost::math::quantile(dist, 1.0 - alpha / 2.0);
        z["statistic"] = tstat;
        z["df"] = df;
        z["pvalue"] = pval;
        z["reject_null"] = pval < alpha;
        z["mean"] = mu;
        z["ci"] = Vec{mu - crit * se, mu + crit * se};
        return z;
    }
    if (test == "ttest_2sample" || test == "ttest_welch" || test == "ttest_student") {
        Eigen::VectorXd x = to_eigen_vec(p.at("x"), "x", 2);
        Eigen::VectorXd y = to_eigen_vec(p.at("y"), "y", 2);
        bool equal_var = (test == "ttest_student") || boolean(p, "equal_var", false);
        double n1 = static_cast<double>(x.size()), n2 = static_cast<double>(y.size());
        double m1 = x.mean(), m2 = y.mean();
        double v1 = (x.array() - m1).square().sum() / (n1 - 1.0);
        double v2 = (y.array() - m2).square().sum() / (n2 - 1.0);
        double se = 0.0, df = 0.0;
        if (equal_var) {
            double sp2 = ((n1 - 1.0) * v1 + (n2 - 1.0) * v2) / (n1 + n2 - 2.0);
            se = std::sqrt(sp2 * (1.0 / n1 + 1.0 / n2));
            df = n1 + n2 - 2.0;
        } else {
            double a1 = v1 / n1, a2 = v2 / n2;
            se = std::sqrt(a1 + a2);
            df = (a1 + a2) * (a1 + a2) / ((a1 * a1) / (n1 - 1.0) + (a2 * a2) / (n2 - 1.0));
        }
        require(se > 1e-18, "Samples have zero combined variance");
        double tstat = (m1 - m2) / se;
        boost::math::students_t dist(df);
        double pval = 2.0 * (1.0 - boost::math::cdf(dist, std::abs(tstat)));
        double crit = boost::math::quantile(dist, 1.0 - alpha / 2.0);
        double pooled_sd = std::sqrt(((n1 - 1.0) * v1 + (n2 - 1.0) * v2) / (n1 + n2 - 2.0));
        z["statistic"] = tstat;
        z["df"] = df;
        z["pvalue"] = pval;
        z["reject_null"] = pval < alpha;
        z["mean_diff"] = m1 - m2;
        z["cohens_d"] = pooled_sd > 1e-18 ? Value((m1 - m2) / pooled_sd) : Value();
        z["ci"] = Vec{(m1 - m2) - crit * se, (m1 - m2) + crit * se};
        return z;
    }
    if (test == "ttest_paired") {
        Eigen::VectorXd x = to_eigen_vec(p.at("x"), "x", 2);
        Eigen::VectorXd y = to_eigen_vec(p.at("y"), "y", 2);
        require(x.size() == y.size(), "Paired t-test requires equal lengths");
        Eigen::VectorXd d = x - y;
        double n = static_cast<double>(d.size());
        double mu = d.mean();
        double sd = std::sqrt((d.array() - mu).square().sum() / (n - 1.0));
        require(sd > 1e-18, "Paired differences have zero variance");
        double se = sd / std::sqrt(n);
        double tstat = mu / se;
        boost::math::students_t dist(n - 1.0);
        double pval = 2.0 * (1.0 - boost::math::cdf(dist, std::abs(tstat)));
        z["statistic"] = tstat;
        z["df"] = n - 1.0;
        z["pvalue"] = pval;
        z["reject_null"] = pval < alpha;
        z["mean_diff"] = mu;
        return z;
    }
    if (test == "anova_oneway") {
        const auto& grp_val = p.at("groups");
        require(grp_val.kind == Value::Array && grp_val.a.size() >= 2, "ANOVA requires at least 2 groups");
        std::vector<Eigen::VectorXd> groups;
        double grand_sum = 0.0;
        size_t total_n = 0;
        for (const auto& g : grp_val.a) {
            auto v = to_eigen_vec(g, "group", 2);
            grand_sum += v.sum();
            total_n += static_cast<size_t>(v.size());
            groups.push_back(std::move(v));
        }
        double grand_mean = grand_sum / static_cast<double>(total_n);
        double ssb = 0.0, ssw = 0.0;
        for (const auto& g : groups) {
            double gm = g.mean();
            ssb += static_cast<double>(g.size()) * (gm - grand_mean) * (gm - grand_mean);
            ssw += (g.array() - gm).square().sum();
        }
        double dfb = static_cast<double>(groups.size() - 1);
        double dfw = static_cast<double>(total_n - groups.size());
        require(dfw > 0.0 && ssw > 1e-24, "ANOVA requires positive within-group variance");
        double fstat = (ssb / dfb) / (ssw / dfw);
        boost::math::fisher_f dist(dfb, dfw);
        double pval = 1.0 - boost::math::cdf(dist, std::max(0.0, fstat));
        z["statistic"] = fstat;
        z["df_between"] = dfb;
        z["df_within"] = dfw;
        z["pvalue"] = pval;
        z["eta_squared"] = ssb / (ssb + ssw);
        z["reject_null"] = pval < alpha;
        return z;
    }
    if (test == "chi_square") {
        Eigen::MatrixXd obs = to_eigen_mat(p.at("table"), "table", 2);
        require(obs.cols() >= 2 && (obs.array() >= 0.0).all(), "Contingency table must be >= 2x2 and non-negative");
        double total = obs.sum();
        require(total > 0.0, "Contingency table sum must be positive");
        Eigen::VectorXd row_s = obs.rowwise().sum();
        Eigen::RowVectorXd col_s = obs.colwise().sum();
        Eigen::MatrixXd exp = (row_s * col_s) / total;
        double stat = 0.0;
        for (Eigen::Index i = 0; i < obs.rows(); ++i)
            for (Eigen::Index j = 0; j < obs.cols(); ++j)
                if (exp(i, j) > 1e-15) stat += std::pow(obs(i, j) - exp(i, j), 2) / exp(i, j);
        double df = static_cast<double>((obs.rows() - 1) * (obs.cols() - 1));
        boost::math::chi_squared dist(df);
        double pval = 1.0 - boost::math::cdf(dist, std::max(0.0, stat));
        double min_dim = static_cast<double>(std::min(obs.rows(), obs.cols()) - 1);
        z["statistic"] = stat;
        z["df"] = df;
        z["pvalue"] = pval;
        z["cramers_v"] = std::sqrt(stat / (total * std::max(1.0, min_dim)));
        z["reject_null"] = pval < alpha;
        return z;
    }
    if (test == "mann_whitney") {
        Eigen::VectorXd x = to_eigen_vec(p.at("x"), "x", 2);
        Eigen::VectorXd y = to_eigen_vec(p.at("y"), "y", 2);
        Eigen::VectorXd combined(x.size() + y.size());
        combined << x, y;
        Eigen::VectorXd r = average_ranks(combined);
        double n1 = static_cast<double>(x.size()), n2 = static_cast<double>(y.size());
        double r1 = r.head(x.size()).sum();
        double u1 = r1 - n1 * (n1 + 1.0) / 2.0;
        double u2 = n1 * n2 - u1;
        double u = std::min(u1, u2);
        double mu = n1 * n2 / 2.0;
        double sigma = std::sqrt(n1 * n2 * (n1 + n2 + 1.0) / 12.0);
        double zstat = (sigma > 1e-15) ? ((u1 - mu) / sigma) : 0.0;
        boost::math::normal norm(0.0, 1.0);
        double pval = 2.0 * (1.0 - boost::math::cdf(norm, std::abs(zstat)));
        z["statistic"] = u;
        z["z_score"] = zstat;
        z["pvalue"] = pval;
        z["reject_null"] = pval < alpha;
        return z;
    }
    if (test == "ks_2sample") {
        Vec x = vector(p.at("x"), "x", 2);
        Vec y = vector(p.at("y"), "y", 2);
        std::sort(x.begin(), x.end());
        std::sort(y.begin(), y.end());
        size_t i = 0, j = 0;
        double dmax = 0.0;
        double n1 = static_cast<double>(x.size()), n2 = static_cast<double>(y.size());
        while (i < x.size() && j < y.size()) {
            double v = std::min(x[i], y[j]);
            while (i < x.size() && x[i] <= v) ++i;
            while (j < y.size() && y[j] <= v) ++j;
            dmax = std::max(dmax, std::abs(static_cast<double>(i) / n1 - static_cast<double>(j) / n2));
        }
        double en = std::sqrt((n1 * n2) / (n1 + n2));
        double lam = (en + 0.12 + 0.11 / en) * dmax;
        double pval = 0.0;
        for (int k = 1; k <= 100; ++k) {
            double term = 2.0 * ((k % 2 == 1) ? 1.0 : -1.0) * std::exp(-2.0 * k * k * lam * lam);
            pval += term;
            if (std::abs(term) < 1e-12) break;
        }
        pval = std::clamp(pval, 0.0, 1.0);
        z["statistic"] = dmax;
        z["pvalue"] = pval;
        z["reject_null"] = pval < alpha;
        return z;
    }
    throw std::invalid_argument("Unsupported hypothesis test: " + test);
}

static Value correlation_matrix(const Value& p) {
    Eigen::MatrixXd X = to_eigen_mat(p.at("data"), "data", 3);
    std::string method = string(p, "method", "pearson");
    Eigen::Index n = X.rows(), m = X.cols();
    Eigen::MatrixXd W = X;
    if (method == "spearman") {
        for (Eigen::Index j = 0; j < m; ++j) W.col(j) = average_ranks(X.col(j));
    }
    Eigen::MatrixXd centered = W.rowwise() - W.colwise().mean();
    Eigen::MatrixXd corr = Eigen::MatrixXd::Identity(m, m);
    Eigen::MatrixXd pvals = Eigen::MatrixXd::Zero(m, m);
    boost::math::students_t tdist(static_cast<double>(n - 2));
    for (Eigen::Index i = 0; i < m; ++i) {
        double ni = centered.col(i).norm();
        for (Eigen::Index j = i + 1; j < m; ++j) {
            double nj = centered.col(j).norm();
            double r = (ni > 1e-15 && nj > 1e-15) ? (centered.col(i).dot(centered.col(j)) / (ni * nj)) : 0.0;
            r = std::clamp(r, -1.0, 1.0);
            corr(i, j) = corr(j, i) = r;
            double pv = 0.0;
            if (std::abs(r) < 1.0 - 1e-12) {
                double t = r * std::sqrt(static_cast<double>(n - 2) / (1.0 - r * r));
                pv = 2.0 * (1.0 - boost::math::cdf(tdist, std::abs(t)));
            }
            pvals(i, j) = pvals(j, i) = pv;
        }
    }
    auto to_mat_json = [](const Eigen::MatrixXd& M) {
        Value arr = Value::array();
        for (Eigen::Index i = 0; i < M.rows(); ++i) {
            Value row = Value::array();
            for (Eigen::Index j = 0; j < M.cols(); ++j) row.a.emplace_back(M(i, j));
            arr.a.push_back(std::move(row));
        }
        return arr;
    };
    Value z = Value::object();
    z["method"] = method;
    z["observations"] = static_cast<int>(n);
    z["features"] = static_cast<int>(m);
    z["matrix"] = to_mat_json(corr);
    z["pvalues"] = to_mat_json(pvals);
    z["engine"] = "C++20/Eigen+Boost.Math";
    return z;
}

static Value ols_regression(const Value& p) {
    Eigen::MatrixXd Xraw = to_eigen_mat(p.at("X"), "X", 3);
    Eigen::VectorXd y = to_eigen_vec(p.at("y"), "y", 3);
    require(Xraw.rows() == y.size(), "X and y must have matching row counts");
    bool add_intercept = boolean(p, "intercept", true);
    double ridge_alpha = number(p, "alpha", 0.0);
    Eigen::Index n = Xraw.rows();
    Eigen::Index k = Xraw.cols() + (add_intercept ? 1 : 0);
    require(n > k, "Need more observations than parameters");

    Eigen::MatrixXd X(n, k);
    if (add_intercept) {
        X.col(0).setOnes();
        X.rightCols(Xraw.cols()) = Xraw;
    } else {
        X = Xraw;
    }
    Eigen::VectorXd beta;
    if (ridge_alpha > 0.0) {
        Eigen::MatrixXd reg = Eigen::MatrixXd::Identity(k, k) * ridge_alpha;
        if (add_intercept) reg(0, 0) = 0.0;
        beta = (X.transpose() * X + reg).ldlt().solve(X.transpose() * y);
    } else {
        beta = X.colPivHouseholderQr().solve(y);
    }
    Eigen::VectorXd yhat = X * beta;
    Eigen::VectorXd resid = y - yhat;
    double rss = resid.squaredNorm();
    double tss = (y.array() - y.mean()).square().sum();
    double r2 = (tss > 1e-24) ? std::max(0.0, 1.0 - rss / tss) : 0.0;
    double adj_r2 = 1.0 - (1.0 - r2) * static_cast<double>(n - 1) / static_cast<double>(n - k);
    double sigma2 = rss / static_cast<double>(n - k);
    Eigen::MatrixXd cov = (X.transpose() * X).completeOrthogonalDecomposition().pseudoInverse() * sigma2;

    boost::math::students_t tdist(static_cast<double>(n - k));
    Value coef_v = Value::array(), se_v = Value::array(), t_v = Value::array(), p_v = Value::array();
    for (Eigen::Index j = 0; j < k; ++j) {
        double b = beta[j];
        double se = std::sqrt(std::max(0.0, cov(j, j)));
        coef_v.a.emplace_back(b);
        se_v.a.emplace_back(se);
        if (se > 1e-15) {
            double t = b / se;
            t_v.a.emplace_back(t);
            p_v.a.emplace_back(2.0 * (1.0 - boost::math::cdf(tdist, std::abs(t))));
        } else {
            t_v.a.emplace_back();
            p_v.a.emplace_back();
        }
    }
    double fstat = 0.0, fpval = 1.0;
    if (k > (add_intercept ? 1 : 0) && rss > 1e-24) {
        double df1 = static_cast<double>(k - (add_intercept ? 1 : 0));
        double df2 = static_cast<double>(n - k);
        fstat = ((tss - rss) / df1) / (rss / df2);
        if (fstat > 0.0) {
            boost::math::fisher_f fdist(df1, df2);
            fpval = 1.0 - boost::math::cdf(fdist, fstat);
        }
    }
    double dw_num = 0.0;
    for (Eigen::Index i = 1; i < n; ++i) dw_num += std::pow(resid[i] - resid[i - 1], 2);
    double dw = (rss > 1e-24) ? (dw_num / rss) : 2.0;
    double loglik = -0.5 * static_cast<double>(n) * (std::log(2.0 * 3.14159265358979323846) + std::log(std::max(rss / static_cast<double>(n), 1e-30)) + 1.0);
    double aic = 2.0 * static_cast<double>(k) - 2.0 * loglik;
    double bic = std::log(static_cast<double>(n)) * static_cast<double>(k) - 2.0 * loglik;

    Value z = Value::object();
    z["coefficients"] = coef_v;
    z["std_errors"] = se_v;
    z["t_statistics"] = t_v;
    z["pvalues"] = p_v;
    z["r_squared"] = r2;
    z["adj_r_squared"] = adj_r2;
    z["rmse"] = std::sqrt(rss / static_cast<double>(n));
    z["f_statistic"] = fstat;
    z["f_pvalue"] = fpval;
    z["durbin_watson"] = dw;
    z["aic"] = aic;
    z["bic"] = bic;
    z["fitted"] = Vec(yhat.data(), yhat.data() + yhat.size());
    z["residuals"] = Vec(resid.data(), resid.data() + resid.size());
    z["observations"] = static_cast<int>(n);
    z["engine"] = "C++20/Eigen+Boost.Math";
    return z;
}

static Value acf_pacf(const Value& p) {
    Eigen::VectorXd x = to_eigen_vec(p.at("x"), "x", 5);
    int max_lag = integer(p, "nlags", std::min(20, static_cast<int>(x.size()) / 2), 1, static_cast<int>(x.size()) - 2);
    Eigen::Index n = x.size();
    Eigen::VectorXd d = x.array() - x.mean();
    double c0 = d.squaredNorm();
    require(c0 > 1e-24, "Series has zero variance");
    Vec acf(static_cast<size_t>(max_lag) + 1, 0.0);
    acf[0] = 1.0;
    for (int k = 1; k <= max_lag; ++k) {
        acf[static_cast<size_t>(k)] = d.head(n - k).dot(d.tail(n - k)) / c0;
    }
    // Durbin-Levinson for PACF
    Vec pacf(static_cast<size_t>(max_lag) + 1, 0.0);
    pacf[0] = 1.0;
    std::vector<double> phi(static_cast<size_t>(max_lag) + 1, 0.0);
    for (int k = 1; k <= max_lag; ++k) {
        double num = acf[static_cast<size_t>(k)];
        double den = 1.0;
        for (int j = 1; j < k; ++j) {
            num -= phi[static_cast<size_t>(j)] * acf[static_cast<size_t>(k - j)];
            den -= phi[static_cast<size_t>(j)] * acf[static_cast<size_t>(j)];
        }
        double pk = (std::abs(den) > 1e-12) ? (num / den) : 0.0;
        std::vector<double> next_phi = phi;
        next_phi[static_cast<size_t>(k)] = pk;
        for (int j = 1; j < k; ++j)
            next_phi[static_cast<size_t>(j)] = phi[static_cast<size_t>(j)] - pk * phi[static_cast<size_t>(k - j)];
        phi = std::move(next_phi);
        pacf[static_cast<size_t>(k)] = pk;
    }
    double qstat = 0.0;
    for (int k = 1; k <= max_lag; ++k) qstat += (acf[static_cast<size_t>(k)] * acf[static_cast<size_t>(k)]) / static_cast<double>(n - k);
    qstat *= static_cast<double>(n) * static_cast<double>(n + 2);
    boost::math::chi_squared chi2(static_cast<double>(max_lag));
    double lb_p = 1.0 - boost::math::cdf(chi2, std::max(0.0, qstat));

    Value z = Value::object();
    z["acf"] = acf;
    z["pacf"] = pacf;
    z["conf_bound"] = 1.959963984540054 / std::sqrt(static_cast<double>(n));
    z["ljung_box_q"] = qstat;
    z["ljung_box_pvalue"] = lb_p;
    z["engine"] = "C++20/Eigen+Boost.Math";
    return z;
}

static Value granger_causality(const Value& p) {
    Eigen::VectorXd x = to_eigen_vec(p.at("x"), "x", 8);
    Eigen::VectorXd y = to_eigen_vec(p.at("y"), "y", 8);
    require(x.size() == y.size(), "x and y must have equal lengths");
    int lag = integer(p, "max_lag", 2, 1, std::min(12, static_cast<int>(x.size()) / 4));
    Eigen::Index n = x.size() - lag;
    Eigen::VectorXd Y = y.tail(n);
    Eigen::MatrixXd Xr(n, lag + 1);
    Eigen::MatrixXd Xu(n, 2 * lag + 1);
    Xr.col(0).setOnes();
    Xu.col(0).setOnes();
    for (int l = 1; l <= lag; ++l) {
        Xr.col(l) = y.segment(lag - l, n);
        Xu.col(l) = y.segment(lag - l, n);
        Xu.col(lag + l) = x.segment(lag - l, n);
    }
    double rss_r = (Y - Xr * Xr.colPivHouseholderQr().solve(Y)).squaredNorm();
    double rss_u = (Y - Xu * Xu.colPivHouseholderQr().solve(Y)).squaredNorm();
    double df1 = static_cast<double>(lag);
    double df2 = static_cast<double>(n - (2 * lag + 1));
    require(df2 > 0 && rss_u > 1e-24, "Insufficient degrees of freedom for Granger test");
    double fstat = std::max(0.0, ((rss_r - rss_u) / df1) / (rss_u / df2));
    boost::math::fisher_f fdist(df1, df2);
    double pval = 1.0 - boost::math::cdf(fdist, fstat);

    Value z = Value::object();
    z["lag"] = lag;
    z["f_statistic"] = fstat;
    z["df1"] = df1;
    z["df2"] = df2;
    z["pvalue"] = pval;
    z["granger_causes_at_5pct"] = pval < 0.05;
    z["engine"] = "C++20/Eigen+Boost.Math";
    return z;
}

struct ArmaTerm {
    int lag = 0;
    bool moving_average = false;
    bool seasonal = false;
    bool cross = false;
    int regular_order = 0;
    int seasonal_order = 0;
    std::string name;
};

static void add_arma_lag(std::vector<ArmaTerm>& terms, int lag, bool moving_average, bool seasonal, bool cross,
                         int regular_order, int seasonal_order, const std::string& name) {
    if (lag <= 0) return;
    for (const auto& term : terms) if (term.lag == lag && term.moving_average == moving_average) return;
    terms.push_back(ArmaTerm{lag, moving_average, seasonal, cross, regular_order, seasonal_order, name});
}

static bool solve_full_rank(const Eigen::MatrixXd& X, const Eigen::VectorXd& Y, Eigen::VectorXd& beta) {
    Eigen::ColPivHouseholderQR<Eigen::MatrixXd> qr(X);
    // A moving-average column can be numerically zero on the first pass. Keep the
    // identifiable coefficients and leave the dependent ones at zero.
    if (qr.rank() <= 0) return false;
    beta = qr.solve(Y);
    for (Eigen::Index i = 0; i < beta.size(); ++i) if (!std::isfinite(beta[i])) return false;
    return true;
}

static std::vector<double> difference_polynomial(int d, int D, int season) {
    std::vector<double> poly(1, 1.0);
    for (int step = 0; step < d; ++step) {
        std::vector<double> next(poly.size() + 1, 0.0);
        for (size_t i = 0; i < poly.size(); ++i) { next[i] += poly[i]; next[i + 1] -= poly[i]; }
        poly.swap(next);
    }
    for (int step = 0; step < D; ++step) {
        std::vector<double> next(poly.size() + static_cast<size_t>(season), 0.0);
        for (size_t i = 0; i < poly.size(); ++i) {
            next[i] += poly[i];
            next[i + static_cast<size_t>(season)] -= poly[i];
        }
        poly.swap(next);
    }
    return poly;
}

// Conditional least squares, not state-space MLE. Intervals ignore parameter uncertainty.
static Value fit_sarima(const Value& p, bool seasonal_model) {
    Eigen::VectorXd raw = to_eigen_vec(p.at("x"), "x", 4);
    int order_p = integer(p, "p", seasonal_model ? 1 : 2, 0, 12);
    int order_d = integer(p, "d", 1, 0, 2);
    int order_q = integer(p, "q", seasonal_model ? 1 : 0, 0, 6);
    int order_P = seasonal_model ? integer(p, "P", 1, 0, 2) : 0;
    int order_D = seasonal_model ? integer(p, "D", 0, 0, 2) : 0;
    int order_Q = seasonal_model ? integer(p, "Q", 1, 0, 2) : 0;
    int season = seasonal_model ? integer(p, "seasonal_period", 5, 2, 366) : 0;
    int horizon = integer(p, "horizon", 10, 1, 252);
    bool intercept = boolean(p, "intercept", true);

    std::vector<ArmaTerm> terms;
    for (int i = 1; i <= order_p; ++i) add_arma_lag(terms, i, false, false, false, i, 0, "ar" + std::to_string(i));
    for (int j = 1; j <= order_P; ++j) add_arma_lag(terms, j * season, false, true, false, 0, j, "sar" + std::to_string(j));
    for (int i = 1; i <= order_p; ++i) for (int j = 1; j <= order_P; ++j)
        add_arma_lag(terms, i + j * season, false, false, true, i, j, "ar" + std::to_string(i) + "_sar" + std::to_string(j));
    for (int i = 1; i <= order_q; ++i) add_arma_lag(terms, i, true, false, false, i, 0, "ma" + std::to_string(i));
    for (int j = 1; j <= order_Q; ++j) add_arma_lag(terms, j * season, true, true, false, 0, j, "sma" + std::to_string(j));
    for (int i = 1; i <= order_q; ++i) for (int j = 1; j <= order_Q; ++j)
        add_arma_lag(terms, i + j * season, true, false, true, i, j, "ma" + std::to_string(i) + "_sma" + std::to_string(j));
    bool has_ma = false;
    int max_lag = 0;
    for (const auto& term : terms) { has_ma = has_ma || term.moving_average; max_lag = std::max(max_lag, term.lag); }

    Eigen::VectorXd series = raw;
    std::vector<double> regular_levels;
    for (int step = 0; step < order_d; ++step) {
        require(series.size() > 1, "Series too short for the requested orders");
        regular_levels.push_back(series[series.size() - 1]);
        Eigen::VectorXd next(series.size() - 1);
        for (Eigen::Index i = 1; i < series.size(); ++i) next[i - 1] = series[i] - series[i - 1];
        series = std::move(next);
    }
    std::vector<std::vector<double>> seasonal_tails;
    for (int step = 0; step < order_D; ++step) {
        require(series.size() > season, "Series too short for the requested orders");
        std::vector<double> tail;
        for (Eigen::Index i = series.size() - season; i < series.size(); ++i) tail.push_back(series[i]);
        seasonal_tails.push_back(std::move(tail));
        Eigen::VectorXd next(series.size() - season);
        for (Eigen::Index i = season; i < series.size(); ++i) next[i - season] = series[i] - series[i - season];
        series = std::move(next);
    }
    const Eigen::VectorXd z = series;
    const int n = static_cast<int>(z.size());
    require(n >= 1, "Series too short for the requested orders");
    const int start = max_lag;
    const int rows = n - start;
    const int cols = (intercept ? 1 : 0) + static_cast<int>(terms.size());
    if (cols > 0) require(rows > cols, "Series too short for the requested orders");

    std::vector<double> resid(static_cast<size_t>(n), 0.0);
    if (has_ma) {
        int long_order = std::min(std::max(max_lag, 10), std::min(n / 4, 24));
        while (long_order > 0 && (n - long_order) <= (long_order + 1)) --long_order;
        bool armed = false;
        if (long_order >= 1 && (n - long_order) > (long_order + 1)) {
            int rows_l = n - long_order;
            Eigen::MatrixXd XL(rows_l, long_order + 1);
            Eigen::VectorXd YL(rows_l);
            for (int r = 0; r < rows_l; ++r) {
                int t = long_order + r;
                XL(r, 0) = 1.0;
                for (int lag = 1; lag <= long_order; ++lag) XL(r, lag) = z[t - lag];
                YL[r] = z[t];
            }
            Eigen::VectorXd b;
            if (solve_full_rank(XL, YL, b)) {
                for (int r = 0; r < rows_l; ++r) {
                    int t = long_order + r;
                    double pred = b[0];
                    for (int lag = 1; lag <= long_order; ++lag) pred += b[lag] * z[t - lag];
                    resid[static_cast<size_t>(t)] = z[t] - pred;
                }
                armed = true;
            }
        }
        if (!armed) {
            double mu = z.mean();
            for (int t = 0; t < n; ++t) resid[static_cast<size_t>(t)] = z[t] - mu;
        }
    }

    auto design_row = [&](int t, const std::vector<double>& errors, const Eigen::VectorXd& coef, double& pred) {
        pred = 0.0;
        int c = 0;
        if (intercept) pred += coef[c++];
        for (const auto& term : terms) {
            double weight = coef[c++];
            if (term.moving_average) {
                int src = t - term.lag;
                if (src >= 0 && src < n) pred += weight * errors[static_cast<size_t>(src)];
            } else pred += weight * z[t - term.lag];
        }
    };

    Eigen::VectorXd beta;
    int iterations = 0;
    if (cols == 0) {
        for (int t = 0; t < n; ++t) resid[static_cast<size_t>(t)] = z[t];
    } else {
        bool solved = false;
        const int limit = has_ma ? 12 : 1;
        for (int iter = 0; iter < limit; ++iter) {
            Eigen::MatrixXd X(rows, cols);
            Eigen::VectorXd Y(rows);
            for (int r = 0; r < rows; ++r) {
                int t = start + r;
                int c = 0;
                if (intercept) X(r, c++) = 1.0;
                for (const auto& term : terms) {
                    if (term.moving_average) {
                        int src = t - term.lag;
                        X(r, c++) = (src >= 0 && src < n) ? resid[static_cast<size_t>(src)] : 0.0;
                    } else X(r, c++) = z[t - term.lag];
                }
                Y[r] = z[t];
            }
            Eigen::VectorXd next;
            if (!solve_full_rank(X, Y, next)) {
                if (!solved) throw std::invalid_argument("reduce p, q, or the seasonal orders");
                break;
            }
            double delta = 0.0;
            if (solved) for (Eigen::Index i = 0; i < next.size(); ++i) delta = std::max(delta, std::abs(next[i] - beta[i]));
            beta = next;
            solved = true;
            iterations = iter + 1;
            std::vector<double> updated(static_cast<size_t>(n), 0.0);
            for (int r = 0; r < rows; ++r) {
                int t = start + r;
                double pred = 0.0;
                design_row(t, resid, beta, pred);
                updated[static_cast<size_t>(t)] = z[t] - pred;
            }
            resid.swap(updated);
            if (!has_ma || (iter > 0 && delta < 1e-8)) break;
        }
    }

    std::vector<double> hist(z.data(), z.data() + z.size());
    std::vector<double> errors = resid;
    std::vector<double> diff_fc;
    diff_fc.reserve(static_cast<size_t>(horizon));
    for (int h = 0; h < horizon; ++h) {
        double pred = 0.0;
        int t = static_cast<int>(hist.size());
        int c = 0;
        if (cols > 0 && intercept) pred += beta[c++];
        if (cols > 0) for (const auto& term : terms) {
            double weight = beta[c++];
            if (term.moving_average) {
                int src = t - term.lag;
                if (src >= 0 && src < static_cast<int>(errors.size())) pred += weight * errors[static_cast<size_t>(src)];
            } else pred += weight * hist[static_cast<size_t>(t - term.lag)];
        }
        if (!std::isfinite(pred)) throw std::invalid_argument("forecast is not finite; reduce the orders or horizon");
        hist.push_back(pred);
        errors.push_back(0.0);
        diff_fc.push_back(pred);
    }

    auto integrate = [&](const std::vector<double>& diff_path) {
        std::vector<double> path = diff_path;
        for (int step = order_D - 1; step >= 0; --step) {
            std::vector<double> acc = seasonal_tails[static_cast<size_t>(step)];
            std::vector<double> next;
            next.reserve(path.size());
            for (double value : path) {
                double level = value + acc[acc.size() - static_cast<size_t>(season)];
                acc.push_back(level);
                next.push_back(level);
            }
            path.swap(next);
        }
        for (int step = order_d - 1; step >= 0; --step) {
            double acc = regular_levels[static_cast<size_t>(step)];
            for (double& value : path) { acc += value; value = acc; }
        }
        return path;
    };
    std::vector<double> forecast = integrate(diff_fc);
    std::vector<double> phi(static_cast<size_t>(horizon), 0.0), theta(static_cast<size_t>(horizon), 0.0);
    if (cols > 0) {
        int c = intercept ? 1 : 0;
        for (const auto& term : terms) {
            double weight = beta[c++];
            if (term.lag > 0 && term.lag < horizon) {
                if (term.moving_average) theta[static_cast<size_t>(term.lag)] += weight;
                else phi[static_cast<size_t>(term.lag)] += weight;
            }
        }
    }
    std::vector<double> psi(static_cast<size_t>(horizon), 0.0);
    psi[0] = 1.0;
    for (int k = 1; k < horizon; ++k) {
        double value = theta[static_cast<size_t>(k)];
        for (int lag = 1; lag <= k; ++lag) value += phi[static_cast<size_t>(lag)] * psi[static_cast<size_t>(k - lag)];
        psi[static_cast<size_t>(k)] = value;
    }
    std::vector<double> zero = integrate(std::vector<double>(static_cast<size_t>(horizon), 0.0));
    std::vector<double> variance(static_cast<size_t>(horizon), 0.0);
    for (int j = 0; j < horizon; ++j) {
        std::vector<double> shock(static_cast<size_t>(horizon), 0.0);
        for (int k = 0; k < horizon - j; ++k) shock[static_cast<size_t>(j + k)] = psi[static_cast<size_t>(k)];
        std::vector<double> response = integrate(shock);
        for (int h = j; h < horizon; ++h) {
            double effect = response[static_cast<size_t>(h)] - zero[static_cast<size_t>(h)];
            variance[static_cast<size_t>(h)] += effect * effect;
        }
    }
    double rss = 0.0;
    const int used = cols == 0 ? n : rows;
    for (int t = (cols == 0 ? 0 : start); t < n; ++t) rss += resid[static_cast<size_t>(t)] * resid[static_cast<size_t>(t)];
    double sigma = std::sqrt(rss / std::max(1.0, static_cast<double>(used - cols)));
    double loglik = -0.5 * static_cast<double>(used) * (std::log(2.0 * 3.14159265358979323846) + std::log(std::max(rss / static_cast<double>(used), 1e-30)) + 1.0);
    double aic = 2.0 * static_cast<double>(cols) - 2.0 * loglik;
    double bic = std::log(static_cast<double>(std::max(used, 1))) * static_cast<double>(cols) - 2.0 * loglik;

    Vec fc, lo, hi;
    for (int h = 0; h < horizon; ++h) {
        double point = forecast[static_cast<size_t>(h)];
        if (!std::isfinite(point)) throw std::invalid_argument("forecast is not finite; reduce the orders or horizon");
        double band = 1.959963984540054 * sigma * std::sqrt(std::max(0.0, variance[static_cast<size_t>(h)]));
        fc.push_back(point);
        lo.push_back(point - band);
        hi.push_back(point + band);
    }

    std::vector<double> poly = difference_polynomial(order_d, order_D, std::max(season, 1));
    int offset = order_d + order_D * season;
    std::vector<double> zhat(static_cast<size_t>(n), 0.0);
    std::vector<char> zhat_ok(static_cast<size_t>(n), 0);
    if (cols == 0) {
        for (int t = 0; t < n; ++t) zhat_ok[static_cast<size_t>(t)] = 1;
    } else for (int t = start; t < n; ++t) {
        zhat[static_cast<size_t>(t)] = z[t] - resid[static_cast<size_t>(t)];
        zhat_ok[static_cast<size_t>(t)] = 1;
    }
    Value fitted = Value::array();
    for (Eigen::Index i = 0; i < raw.size(); ++i) {
        int di = static_cast<int>(i) - offset;
        if (di < 0 || di >= n || !zhat_ok[static_cast<size_t>(di)]) { fitted.a.emplace_back(); continue; }
        double yhat = zhat[static_cast<size_t>(di)];
        bool ok = std::isfinite(yhat);
        for (size_t j = 1; ok && j < poly.size(); ++j) {
            if (poly[j] == 0.0) continue;
            Eigen::Index src = i - static_cast<Eigen::Index>(j);
            if (src < 0) { ok = false; break; }
            yhat -= poly[j] * raw[src];
        }
        if (!ok || !std::isfinite(yhat)) fitted.a.emplace_back();
        else fitted.a.emplace_back(yhat);
    }

    Value names = Value::array(), coefs = Value::array(), ar = Value::array(), ma = Value::array();
    if (cols > 0) {
        int c = 0;
        if (intercept) { names.a.emplace_back(std::string("intercept")); coefs.a.emplace_back(beta[c++]); }
        for (const auto& term : terms) { names.a.emplace_back(term.name); coefs.a.emplace_back(beta[c++]); }
        if (!seasonal_model && order_q == 0) {
            for (Eigen::Index i = 0; i < beta.size(); ++i) ar.a.emplace_back(beta[i]);
        } else {
            c = intercept ? 1 : 0;
            for (const auto& term : terms) {
                double weight = beta[c++];
                if (!term.seasonal && !term.cross && !term.moving_average && term.regular_order > 0) ar.a.emplace_back(weight);
            }
            c = intercept ? 1 : 0;
            for (const auto& term : terms) {
                double weight = beta[c++];
                if (!term.seasonal && !term.cross && term.moving_average && term.regular_order > 0) ma.a.emplace_back(weight);
            }
        }
    }
    std::string model = seasonal_model
        ? "SARIMA(" + std::to_string(order_p) + "," + std::to_string(order_d) + "," + std::to_string(order_q) + ")("
            + std::to_string(order_P) + "," + std::to_string(order_D) + "," + std::to_string(order_Q) + ")[" + std::to_string(season) + "]"
        : "ARIMA(" + std::to_string(order_p) + "," + std::to_string(order_d) + "," + std::to_string(order_q) + ")";
    Value result = Value::object();
    result["model"] = model;
    result["estimator"] = "conditional least squares";
    result["interval_note"] = "95% intervals use the residual scale and undifferenced psi-weights. They ignore parameter uncertainty. This fit is conditional least squares, not state-space maximum likelihood.";
    result["p"] = order_p;
    result["d"] = order_d;
    result["q"] = order_q;
    result["P"] = order_P;
    result["D"] = order_D;
    result["Q"] = order_Q;
    result["seasonal"] = seasonal_model;
    if (seasonal_model) result["seasonal_period"] = season;
    else result["seasonal_period"] = Value();
    result["include_intercept"] = intercept;
    if (cols > 0 && intercept) result["intercept"] = beta[0];
    else result["intercept"] = Value();
    result["regression_coefficients"] = coefs;
    result["coefficient_names"] = names;
    result["ar_coefficients"] = ar;
    result["ma_coefficients"] = ma;
    result["residual_std"] = sigma;
    result["css_iterations"] = iterations;
    result["aic"] = aic;
    result["bic"] = bic;
    result["observations"] = used;
    result["fitted"] = fitted;
    result["forecast"] = fc;
    result["ci95_lower"] = lo;
    result["ci95_upper"] = hi;
    result["engine"] = "C++20/Eigen+Boost.Math";
    return result;
}

static Value arima_forecast(const Value& p) { return fit_sarima(p, false); }

static Value sarima_forecast(const Value& p) { return fit_sarima(p, true); }

static Value bootstrap_ci(const Value& p) {
    Eigen::VectorXd x = to_eigen_vec(p.at("x"), "x", 3);
    int n_boot = integer(p, "n_boot", 2000, 100, 20000);
    double conf = number(p, "confidence", 0.95);
    require(conf > 0.0 && conf < 1.0, "confidence must lie in (0,1)");
    int seed = integer(p, "seed", 42, 0, 2147483647);
    std::string stat_name = string(p, "statistic", "mean");
    std::mt19937_64 rng(static_cast<uint64_t>(seed));
    std::uniform_int_distribution<Eigen::Index> dist(0, x.size() - 1);
    std::vector<double> boots;
    boots.reserve(static_cast<size_t>(n_boot));
    std::vector<double> buf(static_cast<size_t>(x.size()));
    for (int b = 0; b < n_boot; ++b) {
        double sum = 0.0;
        for (Eigen::Index i = 0; i < x.size(); ++i) {
            double v = x[dist(rng)];
            buf[static_cast<size_t>(i)] = v;
            sum += v;
        }
        if (stat_name == "mean") {
            boots.push_back(sum / static_cast<double>(x.size()));
        } else if (stat_name == "median") {
            std::nth_element(buf.begin(), buf.begin() + buf.size() / 2, buf.end());
            boots.push_back(buf[buf.size() / 2]);
        } else {
            double mu = sum / static_cast<double>(x.size());
            double sq = 0.0;
            for (double v : buf) sq += (v - mu) * (v - mu);
            boots.push_back(std::sqrt(sq / static_cast<double>(x.size() - 1)));
        }
    }
    std::sort(boots.begin(), boots.end());
    double alpha = 1.0 - conf;
    Value z = Value::object();
    z["statistic"] = stat_name;
    z["estimate"] = x.mean();
    z["ci_lower"] = sorted_quantile(boots, alpha / 2.0);
    z["ci_upper"] = sorted_quantile(boots, 1.0 - alpha / 2.0);
    z["confidence"] = conf;
    z["n_boot"] = n_boot;
    z["engine"] = "C++20/Eigen";
    return z;
}

static Value stats_compute(const Value& p) {
    std::string op = string(p, "operation", "descriptive");
    if (op == "descriptive") return descriptive_stats(p);
    if (op == "hypothesis_test") return hypothesis_test(p);
    if (op == "correlation") return correlation_matrix(p);
    if (op == "regression" || op == "ols" || op == "ridge") return ols_regression(p);
    if (op == "acf_pacf") return acf_pacf(p);
    if (op == "granger") return granger_causality(p);
    if (op == "arima") return arima_forecast(p);
    if (op == "sarima") return sarima_forecast(p);
    if (op == "bootstrap") return bootstrap_ci(p);
    if (op == "permutation_test") return ql_resampling::permutation_test(p);
    if (op == "block_bootstrap") return ql_resampling::block_bootstrap(p);
    if (op == "strategy_compare") return ql_resampling::strategy_compare(p);
    if (op == "monte_carlo_paths") return ql_resampling::monte_carlo_paths(p);
    throw std::invalid_argument("Unknown stats_compute operation: " + op);
}

} // namespace ql_stats_v2
