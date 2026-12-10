#pragma once
// Vectorized logic, comparison, crossover, arithmetic, and math transforms
// powered by Eigen 3.4 (C++20).

#include <Eigen/Dense>
#include <algorithm>
#include <cmath>
#include <limits>
#include <string>
#include <vector>

namespace ql_logic {

static double nan_val() { return std::numeric_limits<double>::quiet_NaN(); }

static std::vector<double> parse_nullable_vec(const Value& v, const std::string& name) {
    require(v.kind == Value::Array && !v.a.empty() && v.a.size() <= 2000000,
            name + " must be a non-empty array");
    std::vector<double> out;
    out.reserve(v.a.size());
    for (const auto& item : v.a) {
        if (item.kind == Value::Number && std::isfinite(item.n)) {
            out.push_back(item.n);
        } else if (item.kind == Value::Bool) {
            out.push_back(item.b ? 1.0 : 0.0);
        } else {
            out.push_back(nan_val());
        }
    }
    return out;
}

static Value to_nullable_json(const Eigen::ArrayXd& arr) {
    Value out = Value::array();
    out.a.reserve(static_cast<size_t>(arr.size()));
    for (Eigen::Index i = 0; i < arr.size(); ++i) {
        if (std::isfinite(arr[i])) out.a.emplace_back(arr[i]);
        else out.a.emplace_back();
    }
    return out;
}

static Value to_bool_json(const std::vector<int>& flags) {
    Value out = Value::array();
    out.a.reserve(flags.size());
    for (int f : flags) {
        if (f < 0) out.a.emplace_back();
        else out.a.emplace_back(f != 0);
    }
    return out;
}

static Value compute_compare(const Value& p) {
    auto a_vec = parse_nullable_vec(p.at("a"), "a");
    std::string op = string(p, "operator", "gt");
    bool has_b_series = p.has("b") && p.at("b").kind == Value::Array;
    std::vector<double> b_vec;
    double b_scalar = number(p, "scalar", 0.0);
    if (has_b_series) {
        b_vec = parse_nullable_vec(p.at("b"), "b");
        require(b_vec.size() == a_vec.size(), "Series a and b must have identical length");
    }
    size_t n = a_vec.size();
    std::vector<int> mask(n, -1);
    int true_count = 0, valid_count = 0;
    for (size_t i = 0; i < n; ++i) {
        double x = a_vec[i];
        double y = has_b_series ? b_vec[i] : b_scalar;
        if (!std::isfinite(x) || !std::isfinite(y)) continue;
        ++valid_count;
        bool res = false;
        if (op == "gt" || op == ">") res = x > y;
        else if (op == "gte" || op == ">=") res = x >= y;
        else if (op == "lt" || op == "<") res = x < y;
        else if (op == "lte" || op == "<=") res = x <= y;
        else if (op == "eq" || op == "==") res = std::abs(x - y) <= 1e-12;
        else if (op == "neq" || op == "!=") res = std::abs(x - y) > 1e-12;
        else throw std::invalid_argument("Unsupported comparison operator: " + op);
        mask[i] = res ? 1 : 0;
        if (res) ++true_count;
    }
    Value z = Value::object();
    z["values"] = to_bool_json(mask);
    z["true_count"] = true_count;
    z["valid_count"] = valid_count;
    z["last_value"] = (!mask.empty() && mask.back() >= 0) ? Value(mask.back() != 0) : Value();
    z["any"] = true_count > 0;
    z["all"] = valid_count > 0 && true_count == valid_count;
    z["engine"] = "C++20/Eigen";
    return z;
}

static Value compute_crossover(const Value& p) {
    auto fast = parse_nullable_vec(p.at("a"), "a");
    bool has_b_series = p.has("b") && p.at("b").kind == Value::Array;
    std::vector<double> slow;
    double level = number(p, "scalar", 0.0);
    if (has_b_series) {
        slow = parse_nullable_vec(p.at("b"), "b");
        require(slow.size() == fast.size(), "Series a and b must have identical length");
    }
    std::string direction = string(p, "direction", "above");
    size_t n = fast.size();
    std::vector<int> events(n, 0);
    Value indices = Value::array();
    int last_idx = -1;
    for (size_t i = 1; i < n; ++i) {
        double f0 = fast[i - 1], f1 = fast[i];
        double s0 = has_b_series ? slow[i - 1] : level;
        double s1 = has_b_series ? slow[i] : level;
        if (!std::isfinite(f0) || !std::isfinite(f1) || !std::isfinite(s0) || !std::isfinite(s1)) {
            events[i] = -1;
            continue;
        }
        bool hit = false;
        if (direction == "above") hit = (f0 <= s0) && (f1 > s1);
        else if (direction == "below") hit = (f0 >= s0) && (f1 < s1);
        else if (direction == "either") hit = ((f0 <= s0) && (f1 > s1)) || ((f0 >= s0) && (f1 < s1));
        else throw std::invalid_argument("Unsupported crossover direction: " + direction);
        events[i] = hit ? 1 : 0;
        if (hit) {
            indices.a.emplace_back(static_cast<double>(i));
            last_idx = static_cast<int>(i);
        }
    }
    Value z = Value::object();
    z["values"] = to_bool_json(events);
    z["indices"] = indices;
    z["count"] = static_cast<int>(indices.a.size());
    z["triggered_last"] = (!events.empty() && events.back() == 1);
    z["last_index"] = last_idx >= 0 ? Value(last_idx) : Value();
    z["direction"] = direction;
    z["engine"] = "C++20/Eigen";
    return z;
}

static Value compute_boolean_op(const Value& p) {
    std::string op = string(p, "operator", "and");
    auto a = parse_nullable_vec(p.at("a"), "a");
    size_t n = a.size();
    std::vector<double> b;
    if (op != "not" && op != "any" && op != "all") {
        b = parse_nullable_vec(p.at("b"), "b");
        require(b.size() == n, "Boolean series a and b must have identical length");
    }
    std::vector<int> out(n, -1);
    int true_count = 0, valid_count = 0;
    for (size_t i = 0; i < n; ++i) {
        if (!std::isfinite(a[i])) continue;
        bool ba = a[i] != 0.0;
        if (op == "not") {
            ++valid_count;
            bool r = !ba;
            out[i] = r ? 1 : 0;
            if (r) ++true_count;
            continue;
        }
        if (op == "any" || op == "all") {
            ++valid_count;
            out[i] = ba ? 1 : 0;
            if (ba) ++true_count;
            continue;
        }
        if (!std::isfinite(b[i])) continue;
        bool bb = b[i] != 0.0;
        ++valid_count;
        bool r = false;
        if (op == "and") r = ba && bb;
        else if (op == "or") r = ba || bb;
        else if (op == "xor") r = ba != bb;
        else if (op == "nand") r = !(ba && bb);
        else if (op == "nor") r = !(ba || bb);
        else throw std::invalid_argument("Unsupported boolean operator: " + op);
        out[i] = r ? 1 : 0;
        if (r) ++true_count;
    }
    Value z = Value::object();
    if (op == "any") {
        z["result"] = true_count > 0;
    } else if (op == "all") {
        z["result"] = valid_count > 0 && true_count == valid_count;
    } else {
        z["values"] = to_bool_json(out);
        z["last_value"] = (!out.empty() && out.back() >= 0) ? Value(out.back() != 0) : Value();
    }
    z["true_count"] = true_count;
    z["valid_count"] = valid_count;
    z["engine"] = "C++20/Eigen";
    return z;
}

static Value compute_arithmetic(const Value& p) {
    auto a_vec = parse_nullable_vec(p.at("a"), "a");
    std::string op = string(p, "operator", "add");
    Eigen::Index n = static_cast<Eigen::Index>(a_vec.size());
    Eigen::Map<const Eigen::ArrayXd> A(a_vec.data(), n);
    Eigen::ArrayXd B(n);
    if (p.has("b") && p.at("b").kind == Value::Array) {
        auto b_vec = parse_nullable_vec(p.at("b"), "b");
        require(b_vec.size() == a_vec.size(), "Series a and b must have identical length");
        B = Eigen::Map<const Eigen::ArrayXd>(b_vec.data(), n);
    } else {
        B.setConstant(number(p, "scalar", 0.0));
    }
    Eigen::ArrayXd R(n);
    if (op == "add" || op == "+") R = A + B;
    else if (op == "sub" || op == "-") R = A - B;
    else if (op == "mul" || op == "*") R = A * B;
    else if (op == "div" || op == "/") {
        for (Eigen::Index i = 0; i < n; ++i)
            R[i] = (std::isfinite(A[i]) && std::isfinite(B[i]) && std::abs(B[i]) > 1e-15) ? (A[i] / B[i]) : nan_val();
    } else if (op == "pow") {
        for (Eigen::Index i = 0; i < n; ++i) R[i] = std::pow(A[i], B[i]);
    } else if (op == "min") {
        for (Eigen::Index i = 0; i < n; ++i)
            R[i] = (std::isfinite(A[i]) && std::isfinite(B[i])) ? std::min(A[i], B[i]) : nan_val();
    } else if (op == "max") {
        for (Eigen::Index i = 0; i < n; ++i)
            R[i] = (std::isfinite(A[i]) && std::isfinite(B[i])) ? std::max(A[i], B[i]) : nan_val();
    } else if (op == "ratio_pct") {
        for (Eigen::Index i = 0; i < n; ++i)
            R[i] = (std::isfinite(A[i]) && std::isfinite(B[i]) && std::abs(B[i]) > 1e-15) ? ((A[i] / B[i] - 1.0) * 100.0) : nan_val();
    } else {
        throw std::invalid_argument("Unsupported arithmetic operator: " + op);
    }
    Value z = Value::object();
    z["values"] = to_nullable_json(R);
    z["count"] = static_cast<int>(n);
    z["last_value"] = (n > 0 && std::isfinite(R[n - 1])) ? Value(R[n - 1]) : Value();
    z["engine"] = "C++20/Eigen";
    return z;
}

static Value compute_math_transform(const Value& p) {
    auto a_vec = parse_nullable_vec(p.at("a"), "a");
    std::string fn = string(p, "function", "abs");
    Eigen::Index n = static_cast<Eigen::Index>(a_vec.size());
    Eigen::Map<const Eigen::ArrayXd> A(a_vec.data(), n);
    Eigen::ArrayXd R = Eigen::ArrayXd::Constant(n, nan_val());

    if (fn == "abs") R = A.abs();
    else if (fn == "neg") R = -A;
    else if (fn == "log") {
        for (Eigen::Index i = 0; i < n; ++i) R[i] = (std::isfinite(A[i]) && A[i] > 0.0) ? std::log(A[i]) : nan_val();
    } else if (fn == "log10") {
        for (Eigen::Index i = 0; i < n; ++i) R[i] = (std::isfinite(A[i]) && A[i] > 0.0) ? std::log10(A[i]) : nan_val();
    } else if (fn == "exp") R = A.exp();
    else if (fn == "sqrt") {
        for (Eigen::Index i = 0; i < n; ++i) R[i] = (std::isfinite(A[i]) && A[i] >= 0.0) ? std::sqrt(A[i]) : nan_val();
    } else if (fn == "sin") R = A.sin();
    else if (fn == "cos") R = A.cos();
    else if (fn == "tanh") R = A.tanh();
    else if (fn == "sigmoid") R = 1.0 / (1.0 + (-A).exp());
    else if (fn == "clip") {
        double lo = number(p, "min_val", -1e9), hi = number(p, "max_val", 1e9);
        for (Eigen::Index i = 0; i < n; ++i) R[i] = std::isfinite(A[i]) ? std::clamp(A[i], lo, hi) : nan_val();
    } else if (fn == "shift" || fn == "lag") {
        int k = integer(p, "periods", 1, -100000, 100000);
        for (Eigen::Index i = 0; i < n; ++i) {
            Eigen::Index src = i - k;
            if (src >= 0 && src < n) R[i] = A[src];
        }
    } else if (fn == "diff") {
        int k = integer(p, "periods", 1, 1, 100000);
        for (Eigen::Index i = k; i < n; ++i) R[i] = A[i] - A[i - k];
    } else if (fn == "pct_change") {
        int k = integer(p, "periods", 1, 1, 100000);
        for (Eigen::Index i = k; i < n; ++i)
            R[i] = (std::isfinite(A[i]) && std::isfinite(A[i - k]) && std::abs(A[i - k]) > 1e-15)
                       ? (A[i] / A[i - k] - 1.0)
                       : nan_val();
    } else if (fn == "cumsum") {
        double acc = 0.0;
        for (Eigen::Index i = 0; i < n; ++i) {
            if (std::isfinite(A[i])) { acc += A[i]; R[i] = acc; }
        }
    } else if (fn == "zscore") {
        std::vector<double> valid;
        for (Eigen::Index i = 0; i < n; ++i) if (std::isfinite(A[i])) valid.push_back(A[i]);
        require(valid.size() >= 2, "zscore requires at least 2 finite values");
        Eigen::Map<const Eigen::ArrayXd> V(valid.data(), static_cast<Eigen::Index>(valid.size()));
        double mu = V.mean();
        double sd = std::sqrt((V - mu).square().sum() / static_cast<double>(valid.size() - 1));
        if (sd > 1e-15) R = (A - mu) / sd;
        else R.setZero();
    } else if (fn == "minmax") {
        double lo = std::numeric_limits<double>::infinity(), hi = -std::numeric_limits<double>::infinity();
        for (Eigen::Index i = 0; i < n; ++i) if (std::isfinite(A[i])) { lo = std::min(lo, A[i]); hi = std::max(hi, A[i]); }
        if (hi > lo) R = (A - lo) / (hi - lo);
        else R.setZero();
    } else if (fn == "rolling_mean" || fn == "rolling_std" || fn == "rolling_min" || fn == "rolling_max" || fn == "rolling_sum") {
        int w = integer(p, "window", 20, 2, 100000);
        for (Eigen::Index i = w - 1; i < n; ++i) {
            auto seg = A.segment(i - w + 1, w);
            if (!seg.isFinite().all()) continue;
            if (fn == "rolling_mean") R[i] = seg.mean();
            else if (fn == "rolling_sum") R[i] = seg.sum();
            else if (fn == "rolling_min") R[i] = seg.minCoeff();
            else if (fn == "rolling_max") R[i] = seg.maxCoeff();
            else {
                double mu = seg.mean();
                R[i] = std::sqrt((seg - mu).square().sum() / static_cast<double>(w - 1));
            }
        }
    } else {
        throw std::invalid_argument("Unsupported math transform: " + fn);
    }
    Value z = Value::object();
    z["values"] = to_nullable_json(R);
    z["count"] = static_cast<int>(n);
    z["last_value"] = (n > 0 && std::isfinite(R[n - 1])) ? Value(R[n - 1]) : Value();
    z["engine"] = "C++20/Eigen";
    return z;
}

static Value logic_compute(const Value& p) {
    std::string op = string(p, "operation", "");
    if (op == "compare") return compute_compare(p);
    if (op == "crossover") return compute_crossover(p);
    if (op == "boolean") return compute_boolean_op(p);
    if (op == "arithmetic") return compute_arithmetic(p);
    if (op == "math_transform") return compute_math_transform(p);
    throw std::invalid_argument("Unknown logic_compute operation: " + op);
}

} // namespace ql_logic
