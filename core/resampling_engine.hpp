#pragma once

#include <algorithm>
#include <cmath>
#include <cstdint>
#include <limits>
#include <numeric>
#include <random>
#include <string>
#include <vector>

namespace ql_resampling {

constexpr size_t kMaxRows = 200000;
constexpr size_t kMaxReplicates = 20000;
constexpr uint64_t kMaxDraws = 50000000;

inline Value finite_or_null(double value) {
    return std::isfinite(value) ? Value(value) : Value();
}

inline double checked(double value, const std::string& label) {
    require(std::isfinite(value), label + " overflowed; rescale the input values");
    return value;
}

inline double average(const Vec& x) {
    if (std::all_of(x.begin(), x.end(), [&](double value) { return value == x.front(); })) return x.front();
    double result = 0.0;
    for (double value : x) result += value / static_cast<double>(x.size());
    return checked(result, "Sample mean");
}

struct Moments {
    double mean = 0.0, sd = 0.0;
};

inline Moments moments(const Vec& x) {
    if (std::all_of(x.begin(), x.end(), [&](double value) { return value == x.front(); })) return {x.front(), 0.0};
    double scale = 0.0;
    for (double value : x) scale = std::max(scale, std::abs(value));
    if (scale == 0.0) return {};
    double mean_scaled = 0.0;
    for (double value : x) mean_scaled += (value / scale) / static_cast<double>(x.size());
    double squares = 0.0;
    for (double value : x) {
        const double delta = value / scale - mean_scaled;
        squares += delta * delta;
    }
    return {checked(mean_scaled * scale, "Sample mean"),
            checked(scale * std::sqrt(squares / static_cast<double>(x.size() - 1)), "Sample standard deviation")};
}

inline double quantile(Vec values, double probability) {
    require(!values.empty() && probability >= 0.0 && probability <= 1.0, "Invalid resampling quantile");
    std::sort(values.begin(), values.end());
    const double position = probability * static_cast<double>(values.size() - 1);
    const size_t lower = static_cast<size_t>(std::floor(position));
    const size_t upper = std::min(lower + 1, values.size() - 1);
    const double fraction = position - static_cast<double>(lower);
    return checked(values[lower] * (1.0 - fraction) + values[upper] * fraction, "Resampling quantile");
}

inline double confidence(const Value& p) {
    const double result = number(p, "confidence", .95);
    require(result > 0.0 && result < 1.0, "confidence must lie in (0,1)");
    return result;
}

inline double significance(const Value& p) {
    const double result = number(p, "alpha", .05);
    require(result > 0.0 && result < 1.0, "alpha must lie in (0,1)");
    return result;
}

inline std::string alternative(const Value& p, const std::string& fallback = "two_sided") {
    const auto result = string(p, "alternative", fallback);
    require(result == "two_sided" || result == "greater" || result == "less", "alternative must be two_sided, greater or less");
    return result;
}

inline double tolerance(double a, double b = 0.0, double reference_scale = 0.0) {
    return 64.0 * std::numeric_limits<double>::epsilon()
        * std::max({std::numeric_limits<double>::min(), std::abs(a), std::abs(b), std::abs(reference_scale)});
}

inline double max_abs(const Vec& values) {
    double scale = 0.0; for (double value : values) scale = std::max(scale, std::abs(value)); return scale;
}

inline bool extreme(double candidate, double observed, const std::string& tail) {
    const double epsilon = tolerance(candidate, observed);
    if (tail == "greater") return candidate >= observed - epsilon;
    if (tail == "less") return candidate <= observed + epsilon;
    return std::abs(candidate) >= std::abs(observed) - epsilon;
}

inline void work_budget(size_t length, size_t replicates, size_t multiplier = 1) {
    require(length > 0 && replicates > 0 && static_cast<uint64_t>(length) * replicates * multiplier <= kMaxDraws,
            "Resampling exceeds 50 million processed observations; reduce history, horizon or replicates");
}

// Avoid implementation-dependent uniform_int_distribution/shuffle mappings.
inline size_t draw_index(std::mt19937_64& generator, size_t bound) {
    const uint64_t width = static_cast<uint64_t>(bound);
    const uint64_t threshold = (uint64_t{0} - width) % width;
    uint64_t value;
    do { value = generator(); } while (value < threshold);
    return static_cast<size_t>(value % width);
}

inline double draw_unit(std::mt19937_64& generator) {
    return static_cast<double>(generator() >> 11) * (1.0 / 9007199254740992.0);
}

inline void shuffle_indices(std::vector<size_t>& indices, std::mt19937_64& generator) {
    for (size_t i = indices.size(); i > 1; --i) std::swap(indices[i - 1], indices[draw_index(generator, i)]);
}

inline void add_summary(Value& rows, const std::string& metric, const Value& value) {
    Value row = Value::object(); row["metric"] = metric; row["value"] = value; rows.a.push_back(row);
}

inline void add_sample(Value& rows, size_t replicate, const Value& statistic) {
    Value row = Value::object(); row["replicate"] = static_cast<double>(replicate); row["statistic"] = statistic; rows.a.push_back(row);
}

inline Value base_result(const std::string& operation, size_t n, int seed) {
    Value result = Value::object();
    result["operation"] = operation; result["n_observations"] = static_cast<double>(n); result["seed"] = seed;
    result["observations"] = static_cast<double>(n);
    result["engine"] = "C++20 seeded resampling";
    result["rng"] = "std::mt19937_64; rejection-mapped integer draws; top-53-bit uniform draws";
    result["replicates"] = Value::array(); result["sample_rows"] = Value::array(); result["summary_rows"] = Value::array(); result["warnings"] = Value::array();
    return result;
}

inline double correlation(const Vec& x, const Vec& y) {
    require(*std::min_element(x.begin(), x.end()) < *std::max_element(x.begin(), x.end())
            && *std::min_element(y.begin(), y.end()) < *std::max_element(y.begin(), y.end()), "Correlation requires variation in both samples");
    double sx = 0.0, sy = 0.0;
    for (double value : x) sx = std::max(sx, std::abs(value));
    for (double value : y) sy = std::max(sy, std::abs(value));
    require(sx > 0.0 && sy > 0.0, "Correlation requires variation in both samples");
    double mx = 0.0, my = 0.0;
    for (size_t i = 0; i < x.size(); ++i) { mx += x[i] / sx / x.size(); my += y[i] / sy / y.size(); }
    double xx = 0.0, yy = 0.0, xy = 0.0;
    for (size_t i = 0; i < x.size(); ++i) {
        const double a = x[i] / sx - mx, b = y[i] / sy - my;
        xx += a * a; yy += b * b; xy += a * b;
    }
    require(xx > 0.0 && yy > 0.0, "Correlation requires variation in both samples");
    return std::clamp(checked(xy / std::sqrt(xx * yy), "Correlation"), -1.0, 1.0);
}

inline double mean_product(const Vec& x, const Vec& y) {
    double sx = 0.0, sy = 0.0;
    for (double value : x) sx = std::max(sx, std::abs(value));
    for (double value : y) sy = std::max(sy, std::abs(value));
    if (sx == 0.0 || sy == 0.0) return 0.0;
    double normalized = 0.0;
    for (size_t i = 0; i < x.size(); ++i) normalized += (x[i] / sx) * (y[i] / sy) / static_cast<double>(x.size());
    const double product = checked((std::clamp(normalized, -1.0, 1.0) * std::max(sx, sy)) * std::min(sx, sy), "Mean product");
    require(product != 0.0 || normalized == 0.0, "Mean product underflowed; rescale the input values");
    return product;
}

inline size_t exact_state_count(const std::string& design, size_t nx, size_t ny) {
    uint64_t states = 1;
    if (design == "independent") {
        const size_t n = nx + ny, k = std::min(nx, ny);
        for (size_t i = 1; i <= k; ++i) {
            states = states * (n - k + i) / i;
            require(states <= kMaxReplicates, "Exact independent permutation exceeds 20000 partitions; use monte_carlo mode");
        }
    } else if (design == "paired") {
        for (size_t i = 0; i < nx; ++i) {
            states *= 2;
            require(states <= kMaxReplicates, "Exact paired permutation exceeds 20000 sign configurations; use monte_carlo mode");
        }
    } else if (design == "association") {
        for (size_t i = 2; i <= nx; ++i) {
            states *= i;
            require(states <= kMaxReplicates, "Exact association permutation exceeds 20000 pairings; use monte_carlo mode");
        }
    } else {
        states = nx;
        require(states <= kMaxReplicates, "Exact circular permutation exceeds 20000 rotations; use monte_carlo mode");
    }
    return static_cast<size_t>(states);
}

inline Value permutation_test(const Value& p) {
    const Vec x = vector(p.at("x"), "x", 2, kMaxRows), y = vector(p.at("y"), "y", 2, kMaxRows);
    const std::string design = string(p, "design", "paired"), mode = string(p, "mode", "monte_carlo");
    require(design == "independent" || design == "paired" || design == "association" || design == "circular", "Unsupported permutation design");
    require(mode == "exact" || mode == "monte_carlo", "mode must be exact or monte_carlo");
    const bool paired_mean = design == "paired", independent_mean = design == "independent";
    const std::string stat = string(p, "statistic", paired_mean || independent_mean ? "mean_difference" : "correlation");
    require((paired_mean || independent_mean) ? stat == "mean_difference" : (stat == "correlation" || stat == "mean_product"),
            "Permutation statistic is incompatible with its design");
    if (!independent_mean) require(x.size() == y.size(), "Paired/alignment permutations require equal input lengths");
    const auto tail = alternative(p); const double alpha = significance(p);
    const int seed = integer(p, "seed", 42, 0, 2147483647);
    const int requested = integer(p, "n_resamples", 1999, 1, static_cast<int>(kMaxReplicates));
    const size_t count = mode == "exact" ? exact_state_count(design, x.size(), y.size()) : static_cast<size_t>(requested);
    work_budget(independent_mean ? x.size() + y.size() : x.size(), count, independent_mean || paired_mean ? 1 : 2);
    Vec difference; if (paired_mean) { for (size_t i = 0; i < x.size(); ++i) difference.push_back(checked(x[i] - y[i], "Paired difference")); }
    const double observed = paired_mean ? average(difference) : independent_mean ? checked(average(x) - average(y), "Mean difference") : stat == "correlation" ? correlation(x, y) : mean_product(x, y);
    Value result = base_result("permutation_test", x.size(), seed);
    result["design"] = design; result["mode"] = mode; result["statistic"] = stat; result["alternative"] = tail; result["alpha"] = alpha;
    result["estimate"] = observed; result["observed_statistic"] = observed; result["n_resamples"] = static_cast<double>(count);
    result["n_requested"] = requested; result["n_y"] = static_cast<double>(y.size()); result["ci_lower"] = Value(); result["ci_upper"] = Value();
    std::mt19937_64 generator(static_cast<uint64_t>(seed));
    Vec pooled = x; if (independent_mean) pooled.insert(pooled.end(), y.begin(), y.end());
    std::vector<size_t> indices(independent_mean ? pooled.size() : y.size()); std::iota(indices.begin(), indices.end(), 0);
    std::vector<size_t> selection(x.size()); std::iota(selection.begin(), selection.end(), 0);
    size_t exceed = 0;
    for (size_t b = 0; b < count; ++b) {
        double statistic = 0.0;
        if (independent_mean) {
            Vec left, right; left.reserve(x.size()); right.reserve(y.size());
            if (mode == "exact") {
                size_t selected = 0;
                for (size_t j = 0; j < pooled.size(); ++j) {
                    if (selected < selection.size() && selection[selected] == j) { left.push_back(pooled[j]); ++selected; }
                    else right.push_back(pooled[j]);
                }
            } else {
                std::iota(indices.begin(), indices.end(), 0); shuffle_indices(indices, generator);
                for (size_t j = 0; j < indices.size(); ++j) (j < x.size() ? left : right).push_back(pooled[indices[j]]);
            }
            statistic = checked(average(left) - average(right), "Permuted mean difference");
            if (mode == "exact" && b + 1 < count) {
                size_t j = selection.size();
                while (j && selection[j - 1] == pooled.size() - selection.size() + j - 1) --j;
                require(j > 0, "Exact partition enumeration ended early"); ++selection[j - 1];
                for (size_t k = j; k < selection.size(); ++k) selection[k] = selection[k - 1] + 1;
            }
        } else if (paired_mean) {
            for (size_t j = 0; j < difference.size(); ++j) {
                const bool positive = mode == "exact" ? ((b >> j) & 1U) != 0 : draw_index(generator, 2) != 0;
                statistic += (positive ? difference[j] : -difference[j]) / static_cast<double>(difference.size());
            }
            checked(statistic, "Permuted paired mean");
        } else {
            Vec shuffled(y.size());
            if (design == "circular") {
                const size_t offset = mode == "exact" ? b : draw_index(generator, y.size());
                for (size_t j = 0; j < y.size(); ++j) shuffled[j] = y[(j + offset) % y.size()];
            } else {
                if (mode != "exact") { std::iota(indices.begin(), indices.end(), 0); shuffle_indices(indices, generator); }
                for (size_t j = 0; j < y.size(); ++j) shuffled[j] = y[indices[j]];
            }
            statistic = stat == "correlation" ? correlation(x, shuffled) : mean_product(x, shuffled);
            if (mode == "exact" && design == "association" && b + 1 < count) require(std::next_permutation(indices.begin(), indices.end()), "Exact pairing enumeration ended early");
        }
        exceed += extreme(statistic, observed, tail);
        result["replicates"].a.emplace_back(statistic); add_sample(result["sample_rows"], b, Value(statistic));
    }
    const double probability = mode == "exact" ? static_cast<double>(exceed) / count : (static_cast<double>(exceed) + 1.0) / (count + 1.0);
    result["p_value"] = probability; result["reject_null"] = probability <= alpha;
    result["inference_available"] = true; result["extreme_count"] = static_cast<double>(exceed);
    result["exceedances"] = static_cast<double>(exceed); result["minimum_p_value"] = 1.0 / (count + (mode == "exact" ? 0.0 : 1.0));
    result["two_sided_convention"] = "Absolute statistic centered at zero; ties included with floating-point tolerance";
    result["p_value_method"] = mode == "exact" ? "Full randomization group: exceedances / configurations" : "Random draws with replacement: (exceedances + 1) / (draws + 1)";
    if (mode == "monte_carlo" && 1.0 / (count + 1.0) > alpha) result["warnings"].a.emplace_back("The requested Monte Carlo count cannot resolve a p-value as small as alpha.");
    result["null_assumption"] = independent_mean ? "Independent sample labels are exchangeable under the equal-distribution null." : paired_mean ? "Paired labels may be swapped independently; differences are sign-exchangeable under the null. Not a generic test for serially dependent returns." : design == "circular" ? "Relative cyclic phase is uniform under the null; stationary/cyclic alignment assumptions are required. Circular boundaries are explicit." : "One sample's pairings are exchangeable relative to the other; unrestricted shuffling does not preserve serial dependence.";
    add_summary(result["summary_rows"], "estimate", Value(observed)); add_summary(result["summary_rows"], "p_value", Value(probability));
    add_summary(result["summary_rows"], "replicates", Value(static_cast<double>(count)));
    return result;
}

struct Sampler {
    std::string method;
    size_t block;
    explicit Sampler(const Value& p, size_t n): method(string(p, "method", "stationary")), block(static_cast<size_t>(integer(p, "block_length", static_cast<int>(std::min<size_t>(5, n)), 1, static_cast<int>(n)))) {
        require(method == "iid" || method == "moving" || method == "circular" || method == "stationary", "method must be iid, moving, circular or stationary");
        if (method == "iid") block = 1;
    }
    std::vector<size_t> draw(size_t n, size_t length, std::mt19937_64& generator) const {
        std::vector<size_t> result; result.reserve(length);
        if (method == "stationary") {
            size_t current = draw_index(generator, n);
            for (size_t i = 0; i < length; ++i) {
                if (i) current = draw_unit(generator) < 1.0 / static_cast<double>(block) ? draw_index(generator, n) : (current + 1) % n;
                result.push_back(current);
            }
        } else {
            while (result.size() < length) {
                const size_t start = draw_index(generator, method == "moving" ? n - block + 1 : n);
                for (size_t j = 0; j < block && result.size() < length; ++j) result.push_back(method == "moving" ? start + j : (start + j) % n);
            }
        }
        return result;
    }
};

inline void sampler_metadata(Value& result, const Sampler& sampler) {
    result["method"] = sampler.method; result["block_length"] = static_cast<double>(sampler.block);
    result["block_units"] = "Ordered observations, not calendar days";
    result["resampling_assumption"] = sampler.method == "iid" ? "Observations are independent and identically distributed." : sampler.method == "moving" ? "Weakly dependent stationary observations. Fixed contiguous blocks do not wrap; boundary observations are sampled less often." : sampler.method == "circular" ? "Weakly dependent stationary observations. Fixed-length blocks wrap from the final observation to the first." : "Weakly dependent stationary observations. Circular blocks have geometric lengths with mean block_length and restart probability 1 / block_length.";
}

inline Vec select(const Vec& values, const std::vector<size_t>& indices) {
    Vec result; result.reserve(indices.size()); for (size_t index : indices) result.push_back(values[index]); return result;
}

struct PathStats { double terminal = 1.0, drawdown = 0.0; bool ruined = false, drawdown_breached = false; };

inline PathStats path_stats(const Vec& returns, double initial = 1.0, double drawdown_threshold = .2, double ruin_threshold = 0.0) {
    PathStats result; result.terminal = initial; double peak = initial;
    for (double change : returns) {
        require(change >= -1.0, "Path and strategy statistics require simple returns >= -1");
        const double prior = result.terminal, multiplier = 1.0 + change;
        result.terminal = checked(prior * multiplier, "Resampled wealth");
        require(!(prior > 0.0 && multiplier > 0.0 && result.terminal == 0.0), "Resampled wealth underflowed; reduce the horizon or rescale wealth");
        peak = std::max(peak, result.terminal);
        result.drawdown = std::max(result.drawdown, 1.0 - result.terminal / peak);
        const double barrier = initial * ruin_threshold;
        const double barrier_tolerance = 64.0 * std::numeric_limits<double>::epsilon() * std::max(std::abs(barrier), std::abs(result.terminal));
        result.ruined = result.ruined || result.terminal <= barrier + barrier_tolerance;
        result.drawdown_breached = result.drawdown_breached || result.drawdown >= drawdown_threshold - tolerance(result.drawdown, drawdown_threshold);
    }
    return result;
}

inline Value sample_statistic(const Vec& x, const std::string& statistic, double ppy) {
    if (statistic == "mean") return Value(average(x));
    if (statistic == "median") {
        Vec sorted = x; const size_t middle = sorted.size() / 2;
        std::nth_element(sorted.begin(), sorted.begin() + middle, sorted.end());
        const double upper = sorted[middle];
        return Value(sorted.size() % 2 ? upper : *std::max_element(sorted.begin(), sorted.begin() + middle) / 2.0 + upper / 2.0);
    }
    if (statistic == "std") return Value(moments(x).sd);
    if (statistic == "sharpe") {
        const auto m = moments(x);
        if (m.sd == 0.0) return Value();
        return Value(checked(m.mean / m.sd * std::sqrt(ppy), "Sharpe ratio"));
    }
    const auto path = path_stats(x);
    return Value(statistic == "total_return" ? checked(path.terminal - 1.0, "Total return") : path.drawdown);
}

inline void interval(Value& result, const Vec& replicates, double conf, double reference_scale = 0.0) {
    const double tail = (1.0 - conf) / 2.0;
    result["confidence"] = conf; result["interval_method"] = "Percentile; linear interpolation at (n-1) * probability";
    result["ci_lower"] = replicates.empty() ? Value() : Value(quantile(replicates, tail));
    result["ci_upper"] = replicates.empty() ? Value() : Value(quantile(replicates, 1.0 - tail));
    const auto bounds = std::minmax_element(replicates.begin(), replicates.end());
    result["degenerate_distribution"] = replicates.empty() || *bounds.second - *bounds.first <= tolerance(*bounds.first, *bounds.second, reference_scale);
}

inline Value block_bootstrap(const Value& p) {
    const Vec x = vector(p.at("x"), "x", 2, kMaxRows);
    const Sampler sampler(p, x.size()); const double conf = confidence(p), ppy = number(p, "periods_per_year", 252);
    require(ppy > 0.0 && ppy <= 1000000.0, "periods_per_year must be in (0,1000000]");
    const std::string statistic = string(p, "statistic", "mean");
    require(statistic == "mean" || statistic == "median" || statistic == "std" || statistic == "sharpe" || statistic == "total_return" || statistic == "max_drawdown", "Unsupported bootstrap statistic");
    const int count = integer(p, "n_resamples", 1999, 1, static_cast<int>(kMaxReplicates)), seed = integer(p, "seed", 42, 0, 2147483647);
    work_budget(x.size(), count);
    Value result = base_result("block_bootstrap", x.size(), seed); sampler_metadata(result, sampler);
    result["statistic"] = statistic; result["n_resamples"] = count; result["periods_per_year"] = ppy;
    result["drawdown_units"] = "Positive peak-to-trough loss fraction including initial wealth; 0.2 means a 20 percent drawdown";
    result["estimate"] = sample_statistic(x, statistic, ppy); Vec values; values.reserve(count);
    std::mt19937_64 generator(static_cast<uint64_t>(seed));
    for (int b = 0; b < count; ++b) {
        const Value value = sample_statistic(select(x, sampler.draw(x.size(), x.size(), generator)), statistic, ppy);
        add_sample(result["sample_rows"], b, value);
        if (value.kind == Value::Number) { values.push_back(value.n); result["replicates"].a.push_back(value); }
    }
    const double scale = statistic == "mean" || statistic == "median" || statistic == "std" ? max_abs(x) : 0.0;
    interval(result, values, conf, scale);
    result["inference_available"] = result["estimate"].kind == Value::Number && values.size() >= 2 && !result["degenerate_distribution"].b;
    result["valid_replicates"] = static_cast<double>(values.size()); result["undefined_replicates"] = static_cast<double>(count - values.size());
    result["interval_conditioning"] = values.size() == static_cast<size_t>(count) ? "All requested replicates are estimable." : "Interval and replicate Series are conditional on estimable draws; inspect sample_rows and undefined_replicates before interpreting Sharpe uncertainty.";
    if (values.size() != static_cast<size_t>(count)) result["warnings"].a.emplace_back("Undefined Sharpe replicates are retained as null rows; the numeric interval is conditional on estimable draws.");
    if (result["degenerate_distribution"].b) result["warnings"].a.emplace_back("The resampled statistic has no variation beyond floating-point roundoff; its point interval does not establish absence of risk.");
    result["uncertainty_scope"] = "Empirical resampling interval under the stated dependence model. Undefined Sharpe draws remain null in sample_rows and are counted; a degenerate interval does not establish absence of risk.";
    add_summary(result["summary_rows"], "estimate", result["estimate"]); add_summary(result["summary_rows"], "ci_lower", result["ci_lower"]);
    add_summary(result["summary_rows"], "ci_upper", result["ci_upper"]); add_summary(result["summary_rows"], "valid_replicates", Value(static_cast<double>(values.size())));
    return result;
}

inline Value strategy_compare(const Value& p) {
    const Vec x = vector(p.at("x"), "strategy", 2, kMaxRows), y = vector(p.at("y"), "benchmark", x.size(), x.size());
    const std::string statistic = string(p, "statistic", "mean_difference");
    require(statistic == "mean_difference", "strategy_compare currently tests the paired per-observation mean difference");
    for (double value : x) require(value >= -1.0, "Strategy requires supplied net simple returns >= -1");
    for (double value : y) require(value >= -1.0, "Benchmark requires supplied net simple returns >= -1");
    const Sampler sampler(p, x.size()); const double conf = confidence(p), alpha = significance(p), null_value = number(p, "null_value", 0.0);
    const auto tail = alternative(p, "greater");
    const int count = integer(p, "n_resamples", 1999, 1, static_cast<int>(kMaxReplicates)), seed = integer(p, "seed", 42, 0, 2147483647);
    work_budget(x.size(), count, 2);
    Vec active; active.reserve(x.size()); for (size_t i = 0; i < x.size(); ++i) active.push_back(checked(x[i] - y[i], "Active return"));
    const double observed = average(active), centered_observed = checked(observed - null_value, "Centered active mean");
    Value result = base_result("strategy_compare", x.size(), seed); sampler_metadata(result, sampler);
    result["statistic"] = statistic; result["estimate"] = observed; result["null_value"] = null_value;
    result["estimate_units"] = "Per-observation paired net simple-return difference, strategy minus benchmark";
    result["n_resamples"] = count; result["alpha"] = alpha; result["alternative"] = tail; result["null_replicates"] = Value::array();
    result["strategy_mean"] = average(x); result["benchmark_mean"] = average(y);
    std::mt19937_64 generator(static_cast<uint64_t>(seed)); Vec values; values.reserve(count); size_t exceed = 0;
    for (int b = 0; b < count; ++b) {
        const auto indices = sampler.draw(x.size(), x.size(), generator);
        const double effect = average(select(active, indices)), null_statistic = checked(effect - observed, "Bootstrap null statistic");
        values.push_back(effect); result["replicates"].a.emplace_back(effect); result["null_replicates"].a.emplace_back(null_statistic);
        Value row = Value::object(); row["replicate"] = b; row["statistic"] = effect; row["null_statistic"] = null_statistic; result["sample_rows"].a.push_back(row);
        exceed += extreme(null_statistic, centered_observed, tail);
    }
    interval(result, values, conf, max_abs(active));
    const bool degenerate = result["degenerate_distribution"].b || moments(active).sd == 0.0;
    const bool at_null = std::abs(centered_observed) <= tolerance(observed, null_value);
    const Value probability = degenerate && !at_null ? Value() : Value((static_cast<double>(exceed) + 1.0) / (count + 1.0));
    result["p_value"] = probability; result["reject_null"] = probability.kind == Value::Number ? Value(probability.n <= alpha) : Value();
    result["inference_estimable"] = probability.kind == Value::Number; result["exceedances"] = static_cast<double>(exceed);
    result["inference_available"] = probability.kind == Value::Number; result["extreme_count"] = static_cast<double>(exceed);
    result["minimum_p_value"] = 1.0 / (count + 1.0);
    result["p_value_method"] = "Approximate centered-null bootstrap: (extreme null draws + 1) / (draws + 1), not an exact randomization p-value";
    result["null_centering"] = "Each jointly resampled active mean is centered by its observed active mean and compared with estimate minus null_value.";
    result["comparison_scope"] = "Aligned paired net simple returns, using identical row indices for strategy and benchmark. Costs are supplied in the inputs; no turnover or fill costs are invented. Follow-up hypotheses from inspected results require new held-out evidence or appropriate complete-family correction.";
    result["degenerate_inference_note"] = degenerate && !at_null ? "Degenerate non-null bootstrap effects cannot supply an empirical uncertainty estimate; inferential p-value and decision are null." : "A bootstrap p-value relies on the stated stationarity/dependence assumptions and does not correct omitted research trials.";
    if (degenerate && !at_null) result["warnings"].a.emplace_back("The bootstrap effect distribution is degenerate; p-value and rejection decision are unavailable. Choose a dependence model with effective resampling variation.");
    add_summary(result["summary_rows"], "mean_difference", Value(observed)); add_summary(result["summary_rows"], "p_value", probability);
    add_summary(result["summary_rows"], "ci_lower", result["ci_lower"]); add_summary(result["summary_rows"], "ci_upper", result["ci_upper"]);
    return result;
}

inline Value monte_carlo_paths(const Value& p) {
    const Vec x = vector(p.at("x"), "net simple returns", 2, kMaxRows);
    for (double value : x) require(value >= -1.0, "Monte Carlo paths require supplied net simple returns >= -1");
    const Sampler sampler(p, x.size()); const double conf = confidence(p), initial = number(p, "initial_wealth", 1.0);
    require(initial > 0.0, "initial_wealth must be positive");
    const double threshold = number(p, "drawdown_threshold", .2), ruin = number(p, "ruin_threshold", 0.0);
    require(threshold > 0.0 && threshold <= 1.0, "drawdown_threshold must be a positive loss fraction in (0,1]");
    require(ruin >= 0.0 && ruin < 1.0, "ruin_threshold must be a fraction of initial wealth in [0,1)");
    const int horizon = integer(p, "horizon", static_cast<int>(x.size()), 1, static_cast<int>(kMaxRows));
    const int count = integer(p, "n_paths", 1999, 1, static_cast<int>(kMaxReplicates)), seed = integer(p, "seed", 42, 0, 2147483647);
    work_budget(horizon, count);
    Value result = base_result("monte_carlo_paths", x.size(), seed); sampler_metadata(result, sampler);
    result["n_paths"] = count; result["horizon"] = horizon; result["initial_wealth"] = initial;
    result["drawdown_threshold"] = threshold; result["ruin_threshold"] = ruin;
    result["terminal_wealths"] = Value::array(); result["drawdowns"] = Value::array(); Vec wealth, drawdowns;
    size_t ruined = 0, breached = 0;
    std::mt19937_64 generator(static_cast<uint64_t>(seed));
    for (int b = 0; b < count; ++b) {
        const auto path = path_stats(select(x, sampler.draw(x.size(), horizon, generator)), initial, threshold, ruin);
        wealth.push_back(path.terminal); drawdowns.push_back(path.drawdown);
        result["replicates"].a.emplace_back(path.terminal); result["terminal_wealths"].a.emplace_back(path.terminal); result["drawdowns"].a.emplace_back(path.drawdown);
        Value row = Value::object(); row["replicate"] = b; row["terminal_wealth"] = path.terminal;
        row["total_return"] = checked(path.terminal / initial - 1.0, "Path total return"); row["max_drawdown"] = path.drawdown;
        row["ruined"] = path.ruined; row["drawdown_breached"] = path.drawdown_breached; result["sample_rows"].a.push_back(row);
        ruined += path.ruined; breached += path.drawdown_breached;
    }
    interval(result, wealth, conf, initial);
    result["inference_available"] = count >= 2 && !result["degenerate_distribution"].b;
    result["estimate"] = quantile(wealth, .5); result["terminal_wealth_mean"] = average(wealth);
    result["terminal_wealth_median"] = result["estimate"]; result["drawdown_median"] = quantile(drawdowns, .5);
    result["drawdown_lower"] = quantile(drawdowns, (1.0 - conf) / 2.0); result["drawdown_upper"] = quantile(drawdowns, 1.0 - (1.0 - conf) / 2.0);
    result["ruin_probability"] = static_cast<double>(ruined) / count; result["drawdown_probability"] = static_cast<double>(breached) / count;
    result["ruin_threshold_units"] = "Fraction of initial wealth, tested at every path observation; zero means total loss";
    result["drawdown_units"] = "Positive loss fraction from the running wealth peak, including initial wealth as the first peak; 0.2 means a 20 percent drawdown";
    result["estimate_units"] = "Median terminal wealth in the same units as initial_wealth";
    result["interval_scope"] = "Percentile range of empirical scenario terminal wealth, not confidence bounds for an unknown population mean";
    result["scenario_scope"] = "Empirical scenarios from the supplied net return history, not a forward forecast or refitted trading strategy. Costs, positions and signal-generation rules are not recomputed. Serial dependence is retained only according to the chosen sampler.";
    add_summary(result["summary_rows"], "terminal_wealth_median", result["estimate"]); add_summary(result["summary_rows"], "terminal_wealth_mean", result["terminal_wealth_mean"]);
    add_summary(result["summary_rows"], "terminal_wealth_lower", result["ci_lower"]); add_summary(result["summary_rows"], "terminal_wealth_upper", result["ci_upper"]);
    add_summary(result["summary_rows"], "drawdown_median", result["drawdown_median"]); add_summary(result["summary_rows"], "ruin_probability", result["ruin_probability"]);
    add_summary(result["summary_rows"], "drawdown_probability", result["drawdown_probability"]);
    return result;
}

} // namespace ql_resampling
