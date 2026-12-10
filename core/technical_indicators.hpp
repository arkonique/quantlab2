#pragma once
// Native C++20 + OpenMP Technical Analysis Engine (105 indicators on Series / OHLCV).
#include <algorithm>
#include <cmath>
#include <complex>
#include <limits>
#include <map>
#include <numeric>
#include <stdexcept>
#include <string>
#include <vector>

namespace ql_ta {

using json::Value;

constexpr double kPi = 3.14159265358979323846;
constexpr double kNaN = std::numeric_limits<double>::quiet_NaN();

inline bool is_fin(double x) { return std::isfinite(x); }

inline std::vector<double> read_vec(const Value& obj, const std::string& key) {
    std::vector<double> out;
    if (!obj.has(key)) return out;
    const Value& v = obj.at(key);
    if (v.kind != Value::Array) return out;
    out.reserve(v.a.size());
    for (const auto& item : v.a) {
        if (item.kind == Value::Number && std::isfinite(item.n)) out.push_back(item.n);
        else out.push_back(kNaN);
    }
    return out;
}

inline Value to_json_vec(const std::vector<double>& xs) {
    Value arr = Value::array();
    arr.a.reserve(xs.size());
    for (double x : xs) {
        if (std::isfinite(x)) {
            double r = std::round(x * 1e8) / 1e8;
            arr.a.emplace_back(r);
        } else {
            arr.a.emplace_back(); // JSON null
        }
    }
    return arr;
}

inline double param_num(const Value& params, const std::string& key, double def_val) {
    if (params.has(key) && params.at(key).kind == Value::Number && std::isfinite(params.at(key).n))
        return params.at(key).n;
    return def_val;
}

inline int param_int(const Value& params, const std::string& key, int def_val) {
    return static_cast<int>(std::llround(param_num(params, key, static_cast<double>(def_val))));
}

inline std::vector<double> sma(const std::vector<double>& x, int period) {
    int p = std::max(1, period);
    size_t n = x.size();
    std::vector<double> out(n, kNaN);
    if (static_cast<int>(n) < p) return out;
    for (size_t i = static_cast<size_t>(p - 1); i < n; ++i) {
        double sum = 0.0;
        bool ok = true;
        for (int j = 0; j < p; ++j) {
            double v = x[i - static_cast<size_t>(j)];
            if (!is_fin(v)) { ok = false; break; }
            sum += v;
        }
        if (ok) out[i] = sum / p;
    }
    return out;
}

inline std::vector<double> ema(const std::vector<double>& x, int period) {
    int p = std::max(1, period);
    size_t n = x.size();
    std::vector<double> out(n, kNaN);
    std::vector<size_t> idx;
    idx.reserve(n);
    for (size_t i = 0; i < n; ++i) if (is_fin(x[i])) idx.push_back(i);
    if (static_cast<int>(idx.size()) < p) return out;
    double sum = 0.0;
    for (int i = 0; i < p; ++i) sum += x[idx[static_cast<size_t>(i)]];
    size_t start = idx[static_cast<size_t>(p - 1)];
    out[start] = sum / p;
    double alpha = 2.0 / (p + 1.0);
    for (size_t i = start + 1; i < n; ++i) {
        out[i] = is_fin(x[i]) ? (alpha * x[i] + (1.0 - alpha) * out[i - 1]) : out[i - 1];
    }
    return out;
}

inline std::vector<double> rma(const std::vector<double>& x, int period) {
    int p = std::max(1, period);
    size_t n = x.size();
    std::vector<double> out(n, kNaN);
    std::vector<size_t> idx;
    for (size_t i = 0; i < n; ++i) if (is_fin(x[i])) idx.push_back(i);
    if (static_cast<int>(idx.size()) < p) return out;
    double sum = 0.0;
    for (int i = 0; i < p; ++i) sum += x[idx[static_cast<size_t>(i)]];
    size_t start = idx[static_cast<size_t>(p - 1)];
    out[start] = sum / p;
    double alpha = 1.0 / p;
    for (size_t i = start + 1; i < n; ++i) {
        out[i] = is_fin(x[i]) ? (alpha * x[i] + (1.0 - alpha) * out[i - 1]) : out[i - 1];
    }
    return out;
}

inline std::vector<double> wma(const std::vector<double>& x, int period) {
    int p = std::max(1, period);
    size_t n = x.size();
    std::vector<double> out(n, kNaN);
    double wsum = p * (p + 1.0) / 2.0;
    for (size_t i = static_cast<size_t>(p - 1); i < n; ++i) {
        double sum = 0.0;
        bool ok = true;
        for (int j = 0; j < p; ++j) {
            double v = x[i - static_cast<size_t>(p - 1 - j)];
            if (!is_fin(v)) { ok = false; break; }
            sum += v * (j + 1);
        }
        if (ok) out[i] = sum / wsum;
    }
    return out;
}

inline std::vector<double> rolling_std(const std::vector<double>& x, int period) {
    int p = std::max(2, period);
    size_t n = x.size();
    std::vector<double> out(n, kNaN);
    for (size_t i = static_cast<size_t>(p - 1); i < n; ++i) {
        double s = 0.0;
        bool ok = true;
        for (int j = 0; j < p; ++j) {
            double v = x[i - static_cast<size_t>(j)];
            if (!is_fin(v)) { ok = false; break; }
            s += v;
        }
        if (!ok) continue;
        double m = s / p;
        double sq = 0.0;
        for (int j = 0; j < p; ++j) {
            double d = x[i - static_cast<size_t>(j)] - m;
            sq += d * d;
        }
        out[i] = std::sqrt(sq / p);
    }
    return out;
}

inline std::vector<double> rolling_max(const std::vector<double>& x, int period) {
    int p = std::max(1, period);
    size_t n = x.size();
    std::vector<double> out(n, kNaN);
    for (size_t i = static_cast<size_t>(p - 1); i < n; ++i) {
        double mx = -std::numeric_limits<double>::infinity();
        bool any = false;
        for (int j = 0; j < p; ++j) {
            double v = x[i - static_cast<size_t>(j)];
            if (is_fin(v)) { mx = std::max(mx, v); any = true; }
        }
        if (any) out[i] = mx;
    }
    return out;
}

inline std::vector<double> rolling_min(const std::vector<double>& x, int period) {
    int p = std::max(1, period);
    size_t n = x.size();
    std::vector<double> out(n, kNaN);
    for (size_t i = static_cast<size_t>(p - 1); i < n; ++i) {
        double mn = std::numeric_limits<double>::infinity();
        bool any = false;
        for (int j = 0; j < p; ++j) {
            double v = x[i - static_cast<size_t>(j)];
            if (is_fin(v)) { mn = std::min(mn, v); any = true; }
        }
        if (any) out[i] = mn;
    }
    return out;
}

inline std::vector<double> true_range(const std::vector<double>& h, const std::vector<double>& l, const std::vector<double>& c) {
    size_t n = c.size();
    std::vector<double> tr(n, kNaN);
    if (n == 0) return tr;
    tr[0] = h[0] - l[0];
    for (size_t i = 1; i < n; ++i) {
        tr[i] = std::max({h[i] - l[i], std::fabs(h[i] - c[i - 1]), std::fabs(l[i] - c[i - 1])});
    }
    return tr;
}

inline std::vector<double> roc(const std::vector<double>& x, int period) {
    int p = std::max(1, period);
    size_t n = x.size();
    std::vector<double> out(n, kNaN);
    for (size_t i = static_cast<size_t>(p); i < n; ++i) {
        if (is_fin(x[i]) && is_fin(x[i - static_cast<size_t>(p)]) && x[i - static_cast<size_t>(p)] != 0.0) {
            out[i] = (x[i] - x[i - static_cast<size_t>(p)]) / x[i - static_cast<size_t>(p)] * 100.0;
        }
    }
    return out;
}

inline std::vector<double> rsi_vec(const std::vector<double>& x, int period) {
    int p = std::max(2, period);
    size_t n = x.size();
    std::vector<double> gains(n, kNaN), losses(n, kNaN);
    for (size_t i = 1; i < n; ++i) {
        if (is_fin(x[i]) && is_fin(x[i - 1])) {
            double d = x[i] - x[i - 1];
            gains[i] = d > 0.0 ? d : 0.0;
            losses[i] = d < 0.0 ? -d : 0.0;
        }
    }
    auto ag = rma(gains, p);
    auto al = rma(losses, p);
    std::vector<double> out(n, kNaN);
    for (size_t i = 0; i < n; ++i) {
        if (is_fin(ag[i]) && is_fin(al[i])) {
            out[i] = (al[i] == 0.0) ? 100.0 : (100.0 - 100.0 / (1.0 + ag[i] / al[i]));
        }
    }
    return out;
}

struct LinRegOut {
    std::vector<double> line, slope, intercept, angle;
};

inline LinRegOut linreg(const std::vector<double>& x, int period) {
    int p = std::max(2, period);
    size_t n = x.size();
    LinRegOut r{std::vector<double>(n, kNaN), std::vector<double>(n, kNaN),
                std::vector<double>(n, kNaN), std::vector<double>(n, kNaN)};
    double tm = 0.5 * (p - 1);
    double denom = 0.0;
    for (int j = 0; j < p; ++j) denom += (j - tm) * (j - tm);
    for (size_t i = static_cast<size_t>(p - 1); i < n; ++i) {
        double wm = 0.0;
        bool ok = true;
        for (int j = 0; j < p; ++j) {
            double v = x[i - static_cast<size_t>(p - 1 - j)];
            if (!is_fin(v)) { ok = false; break; }
            wm += v;
        }
        if (!ok) continue;
        wm /= p;
        double num = 0.0;
        for (int j = 0; j < p; ++j) {
            num += (j - tm) * (x[i - static_cast<size_t>(p - 1 - j)] - wm);
        }
        double b = num / denom;
        double a = wm - b * tm;
        r.slope[i] = b;
        r.intercept[i] = a;
        r.line[i] = a + b * (p - 1);
        r.angle[i] = std::atan(b) * (180.0 / kPi);
    }
    return r;
}

// Pure C++20 Hilbert Transform via Radix-2 / DFT analytic signal
inline void hilbert_analytic(const std::vector<double>& x,
                             std::vector<double>& inphase,
                             std::vector<double>& quad,
                             std::vector<double>& inst_period) {
    size_t n = x.size();
    inphase.assign(n, 0.0);
    quad.assign(n, 0.0);
    inst_period.assign(n, 20.0);
    if (n < 4) return;
    double mean = 0.0;
    size_t cnt = 0;
    for (double v : x) if (is_fin(v)) { mean += v; ++cnt; }
    mean = cnt ? (mean / cnt) : 0.0;
    std::vector<double> clean(n, mean);
    for (size_t i = 0; i < n; ++i) if (is_fin(x[i])) clean[i] = x[i];
    auto tr = ema(clean, std::min(30, std::max(5, static_cast<int>(n / 4))));
    std::vector<double> det(n, 0.0);
    for (size_t i = 0; i < n; ++i) det[i] = is_fin(tr[i]) ? (clean[i] - tr[i]) : 0.0;

    // Radix-2 FFT size
    size_t m = 1;
    while (m < n) m <<= 1;
    std::vector<std::complex<double>> buf(m, {0.0, 0.0});
    for (size_t i = 0; i < n; ++i) buf[i] = {det[i], 0.0};

    auto fft_inplace = [](std::vector<std::complex<double>>& a, bool inv) {
        size_t sz = a.size();
        for (size_t i = 1, j = 0; i < sz; ++i) {
            size_t bit = sz >> 1;
            for (; j & bit; bit >>= 1) j ^= bit;
            j ^= bit;
            if (i < j) std::swap(a[i], a[j]);
        }
        for (size_t len = 2; len <= sz; len <<= 1) {
            double ang = 2.0 * kPi / static_cast<double>(len) * (inv ? 1.0 : -1.0);
            std::complex<double> wlen(std::cos(ang), std::sin(ang));
            for (size_t i = 0; i < sz; i += len) {
                std::complex<double> w(1.0, 0.0);
                for (size_t j = 0; j < len / 2; ++j) {
                    auto u = a[i + j];
                    auto v = a[i + j + len / 2] * w;
                    a[i + j] = u + v;
                    a[i + j + len / 2] = u - v;
                    w *= wlen;
                }
            }
        }
        if (inv) for (auto& z : a) z /= static_cast<double>(sz);
    };

    fft_inplace(buf, false);
    for (size_t i = 1; i < m / 2; ++i) buf[i] *= 2.0;
    for (size_t i = m / 2 + 1; i < m; ++i) buf[i] = {0.0, 0.0};
    fft_inplace(buf, true);

    std::vector<double> phase(n, 0.0);
    for (size_t i = 0; i < n; ++i) {
        inphase[i] = buf[i].real();
        quad[i] = buf[i].imag();
        phase[i] = std::atan2(quad[i], inphase[i]);
    }
    // Unwrap phase
    for (size_t i = 1; i < n; ++i) {
        double dp = phase[i] - phase[i - 1];
        while (dp > kPi) dp -= 2.0 * kPi;
        while (dp < -kPi) dp += 2.0 * kPi;
        phase[i] = phase[i - 1] + dp;
        double adp = std::fabs(dp);
        double per = adp > 1e-4 ? (2.0 * kPi / adp) : 20.0;
        inst_period[i] = std::clamp(per, 6.0, 50.0);
    }
}

inline Value technical_indicator(const Value& p) {
    std::string ind = p.at("indicator").s;
    Value params = p.has("params") && p.at("params").kind == Value::Object ? p.at("params") : Value::object();

    std::vector<double> x = read_vec(p, "series");
    std::vector<double> xb = read_vec(p, "series_b");
    std::vector<double> o = read_vec(p, "open");
    std::vector<double> h = read_vec(p, "high");
    std::vector<double> l = read_vec(p, "low");
    std::vector<double> c = read_vec(p, "close");
    std::vector<double> v = read_vec(p, "volume");

    if (c.empty() && !x.empty()) c = x;
    if (x.empty() && !c.empty()) x = c;
    size_t n = x.size();
    if (o.size() != n) o = c;
    if (h.size() != n) h = c;
    if (l.size() != n) l = c;
    if (v.size() != n) v.assign(n, 0.0);

    std::map<std::string, std::vector<double>> out;
    auto tr = true_range(h, l, c);
    std::vector<double> tp(n, kNaN);
    for (size_t i = 0; i < n; ++i) tp[i] = (h[i] + l[i] + c[i]) / 3.0;

    // --- Moving Averages & Overlap ---
    if (ind == "sma") out["series"] = sma(x, param_int(params, "period", 20));
    else if (ind == "ema") out["series"] = ema(x, param_int(params, "period", 20));
    else if (ind == "wma") out["series"] = wma(x, param_int(params, "period", 20));
    else if (ind == "rma") out["series"] = rma(x, param_int(params, "period", 14));
    else if (ind == "hma") {
        int per = std::max(2, param_int(params, "period", 16));
        auto half = wma(x, std::max(1, per / 2));
        auto full = wma(x, per);
        std::vector<double> diff(n, kNaN);
        for (size_t i = 0; i < n; ++i) if (is_fin(half[i]) && is_fin(full[i])) diff[i] = 2.0 * half[i] - full[i];
        out["series"] = wma(diff, std::max(1, static_cast<int>(std::llround(std::sqrt(per)))));
    } else if (ind == "dema") {
        int per = param_int(params, "period", 20);
        auto e1 = ema(x, per);
        auto e2 = ema(e1, per);
        std::vector<double> r(n, kNaN);
        for (size_t i = 0; i < n; ++i) if (is_fin(e1[i]) && is_fin(e2[i])) r[i] = 2.0 * e1[i] - e2[i];
        out["series"] = r;
    } else if (ind == "tema") {
        int per = param_int(params, "period", 20);
        auto e1 = ema(x, per), e2 = ema(e1, per), e3 = ema(e2, per);
        std::vector<double> r(n, kNaN);
        for (size_t i = 0; i < n; ++i) if (is_fin(e1[i]) && is_fin(e2[i]) && is_fin(e3[i])) r[i] = 3.0 * e1[i] - 3.0 * e2[i] + e3[i];
        out["series"] = r;
    } else if (ind == "dma") {
        auto base = sma(x, param_int(params, "period", 20));
        int disp = param_int(params, "displacement", 5);
        std::vector<double> r(n, kNaN);
        for (size_t i = 0; i < n; ++i) {
            long long src = static_cast<long long>(i) - disp;
            if (src >= 0 && src < static_cast<long long>(n)) r[i] = base[static_cast<size_t>(src)];
        }
        out["series"] = r;
    } else if (ind == "kama") {
        int per = std::max(2, param_int(params, "period", 10));
        double fast_sc = 2.0 / (param_int(params, "fast", 2) + 1.0);
        double slow_sc = 2.0 / (param_int(params, "slow", 30) + 1.0);
        std::vector<double> r(n, kNaN);
        if (static_cast<int>(n) > per) {
            r[static_cast<size_t>(per - 1)] = x[static_cast<size_t>(per - 1)];
            for (size_t i = static_cast<size_t>(per); i < n; ++i) {
                double chg = std::fabs(x[i] - x[i - static_cast<size_t>(per)]);
                double vol = 0.0;
                for (int j = 0; j < per; ++j) vol += std::fabs(x[i - static_cast<size_t>(j)] - x[i - static_cast<size_t>(j + 1)]);
                double er = vol > 1e-12 ? (chg / vol) : 0.0;
                double sc = std::pow(er * (fast_sc - slow_sc) + slow_sc, 2.0);
                r[i] = r[i - 1] + sc * (x[i] - r[i - 1]);
            }
        }
        out["series"] = r;
    } else if (ind == "mcginley") {
        int per = std::max(2, param_int(params, "period", 14));
        std::vector<double> r(n, kNaN);
        if (n > 0) {
            r[0] = x[0];
            for (size_t i = 1; i < n; ++i) {
                if (is_fin(x[i]) && is_fin(r[i - 1]) && r[i - 1] != 0.0) {
                    double denom = per * std::pow(x[i] / r[i - 1], 4.0);
                    r[i] = r[i - 1] + (x[i] - r[i - 1]) / std::max(denom, 1e-6);
                } else r[i] = x[i];
            }
        }
        out["series"] = r;
    } else if (ind == "alma") {
        int per = std::max(2, param_int(params, "period", 9));
        double offset = param_num(params, "offset", 0.85);
        double sigma = std::max(0.1, param_num(params, "sigma", 6.0));
        double m = offset * (per - 1);
        double s = per / sigma;
        std::vector<double> w(static_cast<size_t>(per));
        double wsum = 0.0;
        for (int j = 0; j < per; ++j) { w[static_cast<size_t>(j)] = std::exp(-((j - m) * (j - m)) / (2.0 * s * s)); wsum += w[static_cast<size_t>(j)]; }
        for (double& wj : w) wj /= wsum;
        std::vector<double> r(n, kNaN);
        for (size_t i = static_cast<size_t>(per - 1); i < n; ++i) {
            double acc = 0.0;
            bool ok = true;
            for (int j = 0; j < per; ++j) {
                double val = x[i - static_cast<size_t>(per - 1 - j)];
                if (!is_fin(val)) { ok = false; break; }
                acc += val * w[static_cast<size_t>(j)];
            }
            if (ok) r[i] = acc;
        }
        out["series"] = r;
    } else if (ind == "gmma") {
        int sp[] = {3, 5, 8, 10, 12, 15};
        int lp[] = {30, 35, 40, 45, 50, 60};
        std::vector<std::vector<double>> sg, lg;
        for (int p0 : sp) sg.push_back(ema(x, p0));
        for (int p0 : lp) lg.push_back(ema(x, p0));
        std::vector<double> s_avg(n, kNaN), l_avg(n, kNaN), hist(n, kNaN);
        for (size_t i = 0; i < n; ++i) {
            double ss = 0, ls = 0; int sc = 0, lc = 0;
            for (const auto& vec : sg) if (is_fin(vec[i])) { ss += vec[i]; ++sc; }
            for (const auto& vec : lg) if (is_fin(vec[i])) { ls += vec[i]; ++lc; }
            if (sc) s_avg[i] = ss / sc;
            if (lc) l_avg[i] = ls / lc;
            if (sc && lc) hist[i] = s_avg[i] - l_avg[i];
        }
        out["series"] = s_avg; out["signal_line"] = l_avg; out["histogram"] = hist;
    } else if (ind == "mama") {
        double fl = param_num(params, "fast_limit", 0.5);
        double sl = param_num(params, "slow_limit", 0.05);
        std::vector<double> ip, qd, per_est;
        hilbert_analytic(x, ip, qd, per_est);
        std::vector<double> m_v(n, kNaN), f_v(n, kNaN);
        if (n > 0) {
            m_v[0] = f_v[0] = x[0];
            for (size_t i = 1; i < n; ++i) {
                double alpha = std::clamp(fl / std::max(per_est[i] / 6.0, 1.0), sl, fl);
                m_v[i] = alpha * x[i] + (1.0 - alpha) * m_v[i - 1];
                f_v[i] = 0.5 * alpha * m_v[i] + (1.0 - 0.5 * alpha) * f_v[i - 1];
            }
        }
        out["series"] = m_v; out["signal_line"] = f_v;
    } else if (ind == "vwap") {
        int per = param_int(params, "period", 0);
        std::vector<double> r(n, kNaN);
        if (per <= 0) {
            double cpv = 0.0, cv = 0.0;
            for (size_t i = 0; i < n; ++i) {
                if (is_fin(tp[i]) && is_fin(v[i])) { cpv += tp[i] * v[i]; cv += v[i]; }
                if (cv > 0.0) r[i] = cpv / cv;
            }
        } else {
            for (size_t i = static_cast<size_t>(per - 1); i < n; ++i) {
                double pv = 0.0, vs = 0.0;
                for (int j = 0; j < per; ++j) { pv += tp[i - static_cast<size_t>(j)] * v[i - static_cast<size_t>(j)]; vs += v[i - static_cast<size_t>(j)]; }
                if (vs > 0.0) r[i] = pv / vs;
            }
        }
        out["series"] = r;
    } else if (ind == "heikin_ashi") {
        std::vector<double> ha_o(n, kNaN), ha_h(n, kNaN), ha_l(n, kNaN), ha_c(n, kNaN);
        for (size_t i = 0; i < n; ++i) {
            ha_c[i] = (o[i] + h[i] + l[i] + c[i]) / 4.0;
            ha_o[i] = (i == 0) ? ((o[0] + c[0]) / 2.0) : ((ha_o[i - 1] + ha_c[i - 1]) / 2.0);
            ha_h[i] = std::max({h[i], ha_o[i], ha_c[i]});
            ha_l[i] = std::min({l[i], ha_o[i], ha_c[i]});
        }
        out["series"] = ha_c; out["open"] = ha_o; out["high"] = ha_h; out["low"] = ha_l; out["close"] = ha_c;
    }
    // --- Channels, Bands & Stops ---
    else if (ind == "bollinger_bands" || ind == "bollinger_bandwidth") {
        int per = param_int(params, "period", 20);
        double k = param_num(params, "std_mult", 2.0);
        auto mid = sma(x, per), sd = rolling_std(x, per);
        std::vector<double> up(n, kNaN), lo(n, kNaN), bw(n, kNaN);
        for (size_t i = 0; i < n; ++i) {
            if (is_fin(mid[i]) && is_fin(sd[i])) {
                up[i] = mid[i] + k * sd[i];
                lo[i] = mid[i] - k * sd[i];
                if (mid[i] != 0.0) bw[i] = (2.0 * k * sd[i]) / mid[i];
            }
        }
        if (ind == "bollinger_bands") { out["series"] = mid; out["upper"] = up; out["lower"] = lo; }
        else out["series"] = bw;
    } else if (ind == "keltner_channels") {
        int per = param_int(params, "period", 20);
        double m = param_num(params, "atr_mult", 2.0);
        auto mid = ema(c, per), av = rma(tr, per);
        std::vector<double> up(n, kNaN), lo(n, kNaN);
        for (size_t i = 0; i < n; ++i) if (is_fin(mid[i]) && is_fin(av[i])) { up[i] = mid[i] + m * av[i]; lo[i] = mid[i] - m * av[i]; }
        out["series"] = mid; out["upper"] = up; out["lower"] = lo;
    } else if (ind == "donchian_channels") {
        int per = param_int(params, "period", 20);
        auto hi = rolling_max(h, per), lo = rolling_min(l, per);
        std::vector<double> mid(n, kNaN);
        for (size_t i = 0; i < n; ++i) if (is_fin(hi[i]) && is_fin(lo[i])) mid[i] = 0.5 * (hi[i] + lo[i]);
        out["series"] = mid; out["upper"] = hi; out["lower"] = lo;
    } else if (ind == "price_envelope") {
        auto mid = sma(x, param_int(params, "period", 20));
        double pct = param_num(params, "pct", 2.5) / 100.0;
        std::vector<double> up(n, kNaN), lo(n, kNaN);
        for (size_t i = 0; i < n; ++i) if (is_fin(mid[i])) { up[i] = mid[i] * (1.0 + pct); lo[i] = mid[i] * (1.0 - pct); }
        out["series"] = mid; out["upper"] = up; out["lower"] = lo;
    } else if (ind == "atr_bands") {
        auto av = rma(tr, param_int(params, "period", 14));
        double m = param_num(params, "mult", 2.0);
        std::vector<double> up(n, kNaN), lo(n, kNaN);
        for (size_t i = 0; i < n; ++i) if (is_fin(av[i])) { up[i] = c[i] + m * av[i]; lo[i] = c[i] - m * av[i]; }
        out["series"] = c; out["upper"] = up; out["lower"] = lo;
    } else if (ind == "stddev_channels") {
        int per = param_int(params, "period", 20);
        double k = param_num(params, "std_mult", 2.0);
        auto lr = linreg(x, per);
        auto sd = rolling_std(x, per);
        std::vector<double> up(n, kNaN), lo(n, kNaN);
        for (size_t i = 0; i < n; ++i) if (is_fin(lr.line[i]) && is_fin(sd[i])) { up[i] = lr.line[i] + k * sd[i]; lo[i] = lr.line[i] - k * sd[i]; }
        out["series"] = lr.line; out["upper"] = up; out["lower"] = lo;
    } else if (ind == "parabolic_sar") {
        double step = param_num(params, "step", 0.02), max_step = param_num(params, "max_step", 0.2);
        std::vector<double> sar(n, kNaN);
        if (n >= 2) {
            bool bull = c[1] >= c[0];
            double af = step, ep = bull ? h[0] : l[0];
            sar[0] = bull ? l[0] : h[0];
            for (size_t i = 1; i < n; ++i) {
                double curr = sar[i - 1] + af * (ep - sar[i - 1]);
                if (bull) {
                    curr = std::min({curr, l[i - 1], l[i >= 2 ? i - 2 : 0]});
                    if (l[i] < curr) { bull = false; curr = ep; ep = l[i]; af = step; }
                    else if (h[i] > ep) { ep = h[i]; af = std::min(af + step, max_step); }
                } else {
                    curr = std::max({curr, h[i - 1], h[i >= 2 ? i - 2 : 0]});
                    if (h[i] > curr) { bull = true; curr = ep; ep = h[i]; af = step; }
                    else if (l[i] < ep) { ep = l[i]; af = std::min(af + step, max_step); }
                }
                sar[i] = curr;
            }
        }
        out["series"] = sar;
    } else if (ind == "supertrend") {
        auto av = rma(tr, param_int(params, "period", 10));
        double m = param_num(params, "mult", 3.0);
        std::vector<double> ub(n, kNaN), lb(n, kNaN), st(n, kNaN), dir(n, 1.0);
        for (size_t i = 0; i < n; ++i) if (is_fin(av[i])) { double hl2 = 0.5 * (h[i] + l[i]); ub[i] = hl2 + m * av[i]; lb[i] = hl2 - m * av[i]; }
        for (size_t i = 1; i < n; ++i) {
            if (!is_fin(ub[i]) || !is_fin(lb[i])) continue;
            if (is_fin(ub[i - 1]) && !(ub[i] < ub[i - 1] || c[i - 1] > ub[i - 1])) ub[i] = ub[i - 1];
            if (is_fin(lb[i - 1]) && !(lb[i] > lb[i - 1] || c[i - 1] < lb[i - 1])) lb[i] = lb[i - 1];
            dir[i] = (dir[i - 1] == 1.0) ? (c[i] < lb[i] ? -1.0 : 1.0) : (c[i] > ub[i] ? 1.0 : -1.0);
            st[i] = (dir[i] == 1.0) ? lb[i] : ub[i];
        }
        out["series"] = st; out["signal_line"] = dir;
    } else if (ind == "chandelier_exit") {
        int per = param_int(params, "period", 22);
        double m = param_num(params, "mult", 3.0);
        auto av = rma(tr, per), hi = rolling_max(h, per), lo = rolling_min(l, per);
        std::vector<double> le(n, kNaN), se(n, kNaN);
        for (size_t i = 0; i < n; ++i) if (is_fin(av[i])) { le[i] = hi[i] - m * av[i]; se[i] = lo[i] + m * av[i]; }
        out["series"] = le; out["upper"] = se;
    } else if (ind == "chande_kroll_stop") {
        int pp = param_int(params, "p", 10), qq = param_int(params, "q", 9);
        double xm = param_num(params, "x", 1.0);
        auto av = rma(tr, pp), hi = rolling_max(h, pp), lo = rolling_min(l, pp);
        std::vector<double> fh(n, kNaN), fl(n, kNaN);
        for (size_t i = 0; i < n; ++i) if (is_fin(av[i])) { fh[i] = hi[i] - xm * av[i]; fl[i] = lo[i] + xm * av[i]; }
        out["upper"] = rolling_max(fh, qq); out["lower"] = rolling_min(fl, qq); out["series"] = out["lower"];
    } else if (ind == "atr_trailing_stop") {
        auto av = rma(tr, param_int(params, "period", 14));
        double m = param_num(params, "mult", 3.0);
        std::vector<double> stop(n, kNaN);
        for (size_t i = 1; i < n; ++i) {
            if (!is_fin(av[i])) continue;
            double cl = c[i] - m * av[i], cs = c[i] + m * av[i];
            if (!is_fin(stop[i - 1])) stop[i] = cl;
            else stop[i] = (c[i] > stop[i - 1]) ? std::max(stop[i - 1], cl) : std::min(stop[i - 1], cs);
        }
        out["series"] = stop;
    } else if (ind == "safezone_stop") {
        int per = std::max(2, param_int(params, "period", 22));
        double m = param_num(params, "mult", 2.5);
        std::vector<double> dn(n, 0.0), up(n, 0.0);
        for (size_t i = 1; i < n; ++i) { dn[i] = std::max(0.0, l[i - 1] - l[i]); up[i] = std::max(0.0, h[i] - h[i - 1]); }
        auto ad = sma(dn, per), au = sma(up, per);
        std::vector<double> sl(n, kNaN), su(n, kNaN);
        for (size_t i = 0; i < n; ++i) if (is_fin(ad[i])) { sl[i] = l[i] - m * ad[i]; su[i] = h[i] + m * au[i]; }
        out["series"] = sl; out["upper"] = su;
    } else if (ind == "ichimoku") {
        int t_p = param_int(params, "tenkan", 9), k_p = param_int(params, "kijun", 26), s_p = param_int(params, "senkou_b", 52);
        auto th = rolling_max(h, t_p), tl = rolling_min(l, t_p);
        auto kh = rolling_max(h, k_p), kl = rolling_min(l, k_p);
        auto sh = rolling_max(h, s_p), sl = rolling_min(l, s_p);
        std::vector<double> ten(n, kNaN), kij(n, kNaN), sa(n, kNaN), sb(n, kNaN);
        for (size_t i = 0; i < n; ++i) {
            ten[i] = 0.5 * (th[i] + tl[i]);
            kij[i] = 0.5 * (kh[i] + kl[i]);
            sa[i] = 0.5 * (ten[i] + kij[i]);
            sb[i] = 0.5 * (sh[i] + sl[i]);
        }
        out["series"] = ten; out["signal_line"] = kij; out["upper"] = sa; out["lower"] = sb;
    } else if (ind == "pivot_points") {
        std::vector<double> pp(n, kNaN), r1(n, kNaN), s1(n, kNaN);
        for (size_t i = 1; i < n; ++i) {
            double pv = (h[i - 1] + l[i - 1] + c[i - 1]) / 3.0;
            pp[i] = pv; r1[i] = 2.0 * pv - l[i - 1]; s1[i] = 2.0 * pv - h[i - 1];
        }
        out["series"] = pp; out["upper"] = r1; out["lower"] = s1;
    } else if (ind == "fibonacci_retracement") {
        int per = param_int(params, "period", 50);
        auto hi = rolling_max(h, per), lo = rolling_min(l, per);
        std::vector<double> f50(n, kNaN), f38(n, kNaN), f62(n, kNaN);
        for (size_t i = 0; i < n; ++i) if (is_fin(hi[i]) && is_fin(lo[i])) {
            double d = hi[i] - lo[i];
            f50[i] = hi[i] - 0.5 * d; f38[i] = hi[i] - 0.382 * d; f62[i] = hi[i] - 0.618 * d;
        }
        out["series"] = f50; out["upper"] = f38; out["lower"] = f62;
    } else if (ind == "zigzag") {
        double pct = std::max(0.1, param_num(params, "pct", 5.0)) / 100.0;
        std::vector<double> zz(n, kNaN);
        if (n > 0) {
            size_t last_i = 0; double last_v = x[0]; int trend = 0; zz[0] = x[0];
            for (size_t i = 1; i < n; ++i) {
                if (!is_fin(x[i])) continue;
                double chg = (x[i] - last_v) / std::max(std::fabs(last_v), 1e-12);
                if (trend == 0 && std::fabs(chg) >= pct) { trend = chg > 0 ? 1 : -1; last_i = i; last_v = x[i]; zz[i] = x[i]; }
                else if (trend == 1) {
                    if (x[i] > last_v) { zz[last_i] = kNaN; last_i = i; last_v = x[i]; zz[i] = x[i]; }
                    else if (chg <= -pct) { trend = -1; last_i = i; last_v = x[i]; zz[i] = x[i]; }
                } else if (trend == -1) {
                    if (x[i] < last_v) { zz[last_i] = kNaN; last_i = i; last_v = x[i]; zz[i] = x[i]; }
                    else if (chg >= pct) { trend = 1; last_i = i; last_v = x[i]; zz[i] = x[i]; }
                }
            }
        }
        out["series"] = zz;
    } else if (ind == "alligator" || ind == "gator") {
        std::vector<double> hl2(n, kNaN);
        for (size_t i = 0; i < n; ++i) hl2[i] = 0.5 * (h[i] + l[i]);
        auto jaw = rma(hl2, param_int(params, "jaw", 13));
        auto teeth = rma(hl2, param_int(params, "teeth", 8));
        auto lips = rma(hl2, param_int(params, "lips", 5));
        if (ind == "alligator") { out["series"] = lips; out["signal_line"] = teeth; out["lower"] = jaw; }
        else {
            std::vector<double> up(n, kNaN), lo(n, kNaN), tot(n, kNaN);
            for (size_t i = 0; i < n; ++i) if (is_fin(jaw[i]) && is_fin(teeth[i]) && is_fin(lips[i])) {
                up[i] = std::fabs(jaw[i] - teeth[i]);
                lo[i] = -std::fabs(teeth[i] - lips[i]);
                tot[i] = up[i] + std::fabs(lo[i]);
            }
            out["series"] = tot; out["upper"] = up; out["lower"] = lo;
        }
    }
    // --- Momentum & Oscillators ---
    else if (ind == "rsi") out["series"] = rsi_vec(x, param_int(params, "period", 14));
    else if (ind == "stochastic") {
        int kp = param_int(params, "k_period", 14), dp = param_int(params, "d_period", 3), sm = param_int(params, "smooth", 3);
        auto lo = rolling_min(l, kp), hi = rolling_max(h, kp);
        std::vector<double> rk(n, kNaN);
        for (size_t i = 0; i < n; ++i) if (hi[i] > lo[i]) rk[i] = (c[i] - lo[i]) / (hi[i] - lo[i]) * 100.0;
        auto kl = sma(rk, sm);
        out["series"] = kl; out["signal_line"] = sma(kl, dp);
    } else if (ind == "stoch_rsi") {
        int per = param_int(params, "period", 14);
        auto r = rsi_vec(x, per), lo = rolling_min(r, per), hi = rolling_max(r, per);
        std::vector<double> raw(n, kNaN);
        for (size_t i = 0; i < n; ++i) if (hi[i] > lo[i]) raw[i] = (r[i] - lo[i]) / (hi[i] - lo[i]) * 100.0;
        auto kl = sma(raw, param_int(params, "k_period", 3));
        out["series"] = kl; out["signal_line"] = sma(kl, param_int(params, "d_period", 3));
    } else if (ind == "connors_rsi") {
        auto r1 = rsi_vec(x, param_int(params, "rsi_period", 3));
        std::vector<double> streak(n, 0.0);
        for (size_t i = 1; i < n; ++i) {
            if (x[i] > x[i - 1]) streak[i] = streak[i - 1] > 0 ? streak[i - 1] + 1.0 : 1.0;
            else if (x[i] < x[i - 1]) streak[i] = streak[i - 1] < 0 ? streak[i - 1] - 1.0 : -1.0;
        }
        auto r2 = rsi_vec(streak, param_int(params, "streak_period", 2));
        auto ret = roc(x, 1);
        int rp = std::max(2, param_int(params, "rank_period", 100));
        std::vector<double> cr(n, kNaN);
        for (size_t i = static_cast<size_t>(rp); i < n; ++i) {
            if (!is_fin(r1[i]) || !is_fin(r2[i]) || !is_fin(ret[i])) continue;
            int lt = 0;
            for (int j = 1; j <= rp; ++j) if (ret[i - static_cast<size_t>(j)] < ret[i]) ++lt;
            cr[i] = (r1[i] + r2[i] + 100.0 * lt / rp) / 3.0;
        }
        out["series"] = cr;
    } else if (ind == "macd" || ind == "ppo") {
        auto fa = ema(x, param_int(params, "fast", 12)), sl = ema(x, param_int(params, "slow", 26));
        std::vector<double> line(n, kNaN);
        for (size_t i = 0; i < n; ++i) if (is_fin(fa[i]) && is_fin(sl[i])) {
            line[i] = (ind == "macd") ? (fa[i] - sl[i]) : (sl[i] != 0.0 ? (fa[i] - sl[i]) / sl[i] * 100.0 : kNaN);
        }
        auto sig = ema(line, param_int(params, "signal", 9));
        std::vector<double> hist(n, kNaN);
        for (size_t i = 0; i < n; ++i) if (is_fin(line[i]) && is_fin(sig[i])) hist[i] = line[i] - sig[i];
        out["series"] = line; out["signal_line"] = sig; out["histogram"] = hist;
    } else if (ind == "aroon") {
        int per = std::max(2, param_int(params, "period", 25));
        std::vector<double> up(n, kNaN), dn(n, kNaN), osc(n, kNaN);
        for (size_t i = static_cast<size_t>(per); i < n; ++i) {
            int bi_h = 0, bi_l = 0;
            double mh = -1e300, ml = 1e300;
            for (int j = 0; j <= per; ++j) {
                size_t idx = i - static_cast<size_t>(per - j);
                if (h[idx] >= mh) { mh = h[idx]; bi_h = j; }
                if (l[idx] <= ml) { ml = l[idx]; bi_l = j; }
            }
            up[i] = 100.0 * bi_h / per; dn[i] = 100.0 * bi_l / per; osc[i] = up[i] - dn[i];
        }
        out["series"] = osc; out["upper"] = up; out["lower"] = dn;
    } else if (ind == "adx") {
        int per = std::max(2, param_int(params, "period", 14));
        std::vector<double> pdm(n, 0.0), mdm(n, 0.0);
        for (size_t i = 1; i < n; ++i) {
            double um = h[i] - h[i - 1], dm = l[i - 1] - l[i];
            if (um > dm && um > 0) pdm[i] = um;
            if (dm > um && dm > 0) mdm[i] = dm;
        }
        auto av = rma(tr, per), sp = rma(pdm, per), sm = rma(mdm, per);
        std::vector<double> pdi(n, kNaN), mdi(n, kNaN), dx(n, kNaN);
        for (size_t i = 0; i < n; ++i) if (is_fin(av[i]) && av[i] > 0) {
            pdi[i] = 100.0 * sp[i] / av[i]; mdi[i] = 100.0 * sm[i] / av[i];
            if (pdi[i] + mdi[i] > 0) dx[i] = 100.0 * std::fabs(pdi[i] - mdi[i]) / (pdi[i] + mdi[i]);
        }
        out["series"] = rma(dx, per); out["upper"] = pdi; out["lower"] = mdi;
    } else if (ind == "roc") out["series"] = roc(x, param_int(params, "period", 12));
    else if (ind == "sroc") out["series"] = roc(ema(x, param_int(params, "ema_period", 13)), param_int(params, "roc_period", 21));
    else if (ind == "momentum") {
        int per = std::max(1, param_int(params, "period", 10));
        std::vector<double> r(n, kNaN);
        for (size_t i = static_cast<size_t>(per); i < n; ++i) r[i] = x[i] - x[i - static_cast<size_t>(per)];
        out["series"] = r;
    } else if (ind == "mass_index") {
        std::vector<double> hl(n, kNaN);
        for (size_t i = 0; i < n; ++i) hl[i] = h[i] - l[i];
        int ep = param_int(params, "ema_period", 9), sp = std::max(2, param_int(params, "sum_period", 25));
        auto e1 = ema(hl, ep), e2 = ema(e1, ep);
        std::vector<double> ratio(n, kNaN), r(n, kNaN);
        for (size_t i = 0; i < n; ++i) if (is_fin(e2[i]) && e2[i] != 0.0) ratio[i] = e1[i] / e2[i];
        for (size_t i = static_cast<size_t>(sp - 1); i < n; ++i) {
            double s = 0.0; bool ok = true;
            for (int j = 0; j < sp; ++j) { double val = ratio[i - static_cast<size_t>(j)]; if (!is_fin(val)) { ok = false; break; } s += val; }
            if (ok) r[i] = s;
        }
        out["series"] = r;
    } else if (ind == "cmo") {
        int per = std::max(2, param_int(params, "period", 14));
        std::vector<double> r(n, kNaN);
        for (size_t i = static_cast<size_t>(per); i < n; ++i) {
            double su = 0, sd = 0;
            for (int j = 0; j < per; ++j) { double d = x[i - static_cast<size_t>(j)] - x[i - static_cast<size_t>(j + 1)]; if (d > 0) su += d; else sd -= d; }
            r[i] = (su + sd > 0) ? (100.0 * (su - sd) / (su + sd)) : 0.0;
        }
        out["series"] = r;
    } else if (ind == "cci") {
        int per = std::max(2, param_int(params, "period", 20));
        auto ma = sma(tp, per);
        std::vector<double> r(n, kNaN);
        for (size_t i = static_cast<size_t>(per - 1); i < n; ++i) {
            if (!is_fin(ma[i])) continue;
            double mad = 0.0;
            for (int j = 0; j < per; ++j) mad += std::fabs(tp[i - static_cast<size_t>(j)] - ma[i]);
            mad /= per;
            if (mad > 1e-12) r[i] = (tp[i] - ma[i]) / (0.015 * mad);
        }
        out["series"] = r;
    } else if (ind == "williams_r") {
        int per = param_int(params, "period", 14);
        auto hi = rolling_max(h, per), lo = rolling_min(l, per);
        std::vector<double> r(n, kNaN);
        for (size_t i = 0; i < n; ++i) if (hi[i] > lo[i]) r[i] = -100.0 * (hi[i] - c[i]) / (hi[i] - lo[i]);
        out["series"] = r;
    } else if (ind == "ultimate_oscillator") {
        int p1 = param_int(params, "p1", 7), p2 = param_int(params, "p2", 14), p3 = param_int(params, "p3", 28);
        std::vector<double> bp(n, 0.0), tru(n, 0.0);
        for (size_t i = 0; i < n; ++i) {
            double pc = i ? c[i - 1] : c[0];
            bp[i] = c[i] - std::min(l[i], pc);
            tru[i] = std::max(h[i], pc) - std::min(l[i], pc);
        }
        auto avg_r = [&](int per) {
            std::vector<double> res(n, kNaN);
            for (size_t i = static_cast<size_t>(per - 1); i < n; ++i) {
                double sb = 0, st = 0;
                for (int j = 0; j < per; ++j) { sb += bp[i - static_cast<size_t>(j)]; st += tru[i - static_cast<size_t>(j)]; }
                if (st > 1e-12) res[i] = sb / st;
            }
            return res;
        };
        auto a1 = avg_r(p1), a2 = avg_r(p2), a3 = avg_r(p3);
        std::vector<double> r(n, kNaN);
        for (size_t i = 0; i < n; ++i) if (is_fin(a1[i]) && is_fin(a2[i]) && is_fin(a3[i])) r[i] = 100.0 * (4.0 * a1[i] + 2.0 * a2[i] + a3[i]) / 7.0;
        out["series"] = r;
    } else if (ind == "kst") {
        auto r1 = sma(roc(x, 10), 10), r2 = sma(roc(x, 15), 10), r3 = sma(roc(x, 20), 10), r4 = sma(roc(x, 30), 15);
        std::vector<double> kst(n, kNaN);
        for (size_t i = 0; i < n; ++i) if (is_fin(r1[i]) && is_fin(r2[i]) && is_fin(r3[i]) && is_fin(r4[i])) kst[i] = r1[i] + 2.0 * r2[i] + 3.0 * r3[i] + 4.0 * r4[i];
        out["series"] = kst; out["signal_line"] = sma(kst, 9);
    } else if (ind == "trix") {
        int per = param_int(params, "period", 15);
        auto tx = roc(ema(ema(ema(x, per), per), per), 1);
        out["series"] = tx; out["signal_line"] = ema(tx, param_int(params, "signal", 9));
    } else if (ind == "choppiness") {
        int per = std::max(2, param_int(params, "period", 14));
        auto hi = rolling_max(h, per), lo = rolling_min(l, per);
        std::vector<double> r(n, kNaN);
        for (size_t i = static_cast<size_t>(per - 1); i < n; ++i) {
            double s = 0.0;
            for (int j = 0; j < per; ++j) s += tr[i - static_cast<size_t>(j)];
            double rng = hi[i] - lo[i];
            if (rng > 1e-12 && s > 0) r[i] = 100.0 * std::log10(s / rng) / std::log10(static_cast<double>(per));
        }
        out["series"] = r;
    } else if (ind == "tsi") {
        std::vector<double> pc(n, kNaN), apc(n, kNaN);
        for (size_t i = 1; i < n; ++i) { pc[i] = x[i] - x[i - 1]; apc[i] = std::fabs(pc[i]); }
        int lp = param_int(params, "long_period", 25), sp = param_int(params, "short_period", 13);
        auto num = ema(ema(pc, lp), sp), den = ema(ema(apc, lp), sp);
        std::vector<double> tsi(n, kNaN);
        for (size_t i = 0; i < n; ++i) if (is_fin(den[i]) && den[i] != 0.0) tsi[i] = 100.0 * num[i] / den[i];
        out["series"] = tsi; out["signal_line"] = ema(tsi, param_int(params, "signal", 7));
    } else if (ind == "schaff_trend_cycle") {
        auto fa = ema(x, param_int(params, "fast", 23)), sl = ema(x, param_int(params, "slow", 50));
        std::vector<double> ml(n, kNaN);
        for (size_t i = 0; i < n; ++i) if (is_fin(fa[i]) && is_fin(sl[i])) ml[i] = fa[i] - sl[i];
        int cy = std::max(2, param_int(params, "cycle", 10));
        auto lo1 = rolling_min(ml, cy), hi1 = rolling_max(ml, cy);
        std::vector<double> f1(n, kNaN);
        for (size_t i = 0; i < n; ++i) if (is_fin(ml[i]) && hi1[i] > lo1[i]) f1[i] = (ml[i] - lo1[i]) / (hi1[i] - lo1[i]) * 100.0;
        auto pf = ema(f1, 3);
        auto lo2 = rolling_min(pf, cy), hi2 = rolling_max(pf, cy);
        std::vector<double> f2(n, kNaN);
        for (size_t i = 0; i < n; ++i) if (is_fin(pf[i]) && hi2[i] > lo2[i]) f2[i] = (pf[i] - lo2[i]) / (hi2[i] - lo2[i]) * 100.0;
        out["series"] = ema(f2, 3);
    } else if (ind == "vortex") {
        int per = std::max(2, param_int(params, "period", 14));
        std::vector<double> vp(n, 0.0), vm(n, 0.0), vip(n, kNaN), vim(n, kNaN);
        for (size_t i = 1; i < n; ++i) { vp[i] = std::fabs(h[i] - l[i - 1]); vm[i] = std::fabs(l[i] - h[i - 1]); }
        for (size_t i = static_cast<size_t>(per); i < n; ++i) {
            double sp = 0, sm = 0, st = 0;
            for (int j = 0; j < per; ++j) { sp += vp[i - static_cast<size_t>(j)]; sm += vm[i - static_cast<size_t>(j)]; st += tr[i - static_cast<size_t>(j)]; }
            if (st > 1e-12) { vip[i] = sp / st; vim[i] = sm / st; }
        }
        out["series"] = vip; out["signal_line"] = vim;
    } else if (ind == "fisher_transform") {
        int per = std::max(2, param_int(params, "period", 10));
        std::vector<double> hl2(n, kNaN);
        for (size_t i = 0; i < n; ++i) hl2[i] = 0.5 * (h[i] + l[i]);
        auto lo = rolling_min(hl2, per), hi = rolling_max(hl2, per);
        std::vector<double> val(n, 0.0), fish(n, kNaN), sig(n, kNaN);
        for (size_t i = static_cast<size_t>(per - 1); i < n; ++i) {
            double rng = hi[i] - lo[i];
            double raw = rng > 1e-12 ? (2.0 * ((hl2[i] - lo[i]) / rng - 0.5)) : 0.0;
            val[i] = std::clamp(0.33 * raw + 0.67 * val[i - 1], -0.999, 0.999);
            double prev = is_fin(fish[i - 1]) ? fish[i - 1] : 0.0;
            fish[i] = 0.5 * std::log((1.0 + val[i]) / (1.0 - val[i])) + 0.5 * prev;
            if (i > 0) sig[i] = fish[i - 1];
        }
        out["series"] = fish; out["signal_line"] = sig;
    } else if (ind == "ttm_squeeze") {
        int per = param_int(params, "period", 20);
        auto mid = sma(c, per), sd = rolling_std(c, per), av = rma(tr, per), ec = ema(c, per);
        double bm = param_num(params, "bb_mult", 2.0), km = param_num(params, "kc_mult", 1.5);
        auto hi = rolling_max(h, per), lo = rolling_min(l, per);
        std::vector<double> sq(n, 0.0), delta(n, kNaN);
        for (size_t i = 0; i < n; ++i) if (is_fin(mid[i]) && is_fin(sd[i]) && is_fin(av[i])) {
            sq[i] = ((mid[i] - bm * sd[i] > ec[i] - km * av[i]) && (mid[i] + bm * sd[i] < ec[i] + km * av[i])) ? 1.0 : 0.0;
            delta[i] = c[i] - 0.5 * (0.5 * (hi[i] + lo[i]) + mid[i]);
        }
        out["series"] = linreg(delta, per).line; out["signal_line"] = sq;
    } else if (ind == "rvi") {
        int per = std::max(2, param_int(params, "period", 10));
        std::vector<double> co(n, kNaN), hl(n, kNaN);
        for (size_t i = 0; i < n; ++i) { co[i] = c[i] - o[i]; hl[i] = h[i] - l[i]; }
        auto num = sma(co, per), den = sma(hl, per);
        std::vector<double> rvi(n, kNaN);
        for (size_t i = 0; i < n; ++i) if (is_fin(den[i]) && den[i] > 1e-12) rvi[i] = num[i] / den[i];
        out["series"] = rvi; out["signal_line"] = wma(rvi, 4);
    } else if (ind == "elder_ray") {
        auto e = ema(c, param_int(params, "period", 13));
        std::vector<double> bull(n, kNaN), bear(n, kNaN), tot(n, kNaN);
        for (size_t i = 0; i < n; ++i) if (is_fin(e[i])) { bull[i] = h[i] - e[i]; bear[i] = l[i] - e[i]; tot[i] = bull[i] + bear[i]; }
        out["series"] = tot; out["upper"] = bull; out["lower"] = bear;
    } else if (ind == "elder_impulse") {
        auto e = ema(x, param_int(params, "ema_period", 13));
        auto f = ema(x, 12), s = ema(x, 26);
        std::vector<double> ml(n, kNaN);
        for (size_t i = 0; i < n; ++i) if (is_fin(f[i]) && is_fin(s[i])) ml[i] = f[i] - s[i];
        auto sig = ema(ml, 9);
        std::vector<double> imp(n, 0.0);
        for (size_t i = 1; i < n; ++i) {
            if (!is_fin(e[i]) || !is_fin(e[i - 1]) || !is_fin(ml[i]) || !is_fin(sig[i]) || !is_fin(ml[i - 1]) || !is_fin(sig[i - 1])) continue;
            double h0 = ml[i - 1] - sig[i - 1], h1 = ml[i] - sig[i];
            if (e[i] > e[i - 1] && h1 > h0) imp[i] = 1.0;
            else if (e[i] < e[i - 1] && h1 < h0) imp[i] = -1.0;
        }
        out["series"] = imp;
    } else if (ind == "coppock") {
        auto r1 = roc(x, param_int(params, "roc_long", 14)), r2 = roc(x, param_int(params, "roc_short", 11));
        std::vector<double> sum(n, kNaN);
        for (size_t i = 0; i < n; ++i) if (is_fin(r1[i]) && is_fin(r2[i])) sum[i] = r1[i] + r2[i];
        out["series"] = wma(sum, param_int(params, "wma_period", 10));
    } else if (ind == "twiggs_momentum") {
        int per = param_int(params, "period", 21);
        out["series"] = ema(roc(x, per), std::max(2, per / 2));
    } else if (ind == "mcclellan") {
        auto fa = ema(x, param_int(params, "fast", 19)), sl = ema(x, param_int(params, "slow", 39));
        std::vector<double> r(n, kNaN);
        for (size_t i = 0; i < n; ++i) if (is_fin(fa[i]) && is_fin(sl[i])) r[i] = fa[i] - sl[i];
        out["series"] = r;
    } else if (ind == "trin") {
        int per = std::max(2, param_int(params, "period", 10));
        std::vector<double> r(n, kNaN);
        for (size_t i = static_cast<size_t>(per - 1); i < n; ++i) {
            double uc = 0, dc = 0, uv = 0, dv = 0;
            for (int j = 0; j < per; ++j) {
                size_t k = i - static_cast<size_t>(j);
                if (c[k] >= o[k]) { uc += 1.0; uv += v[k]; } else { dc += 1.0; dv += v[k]; }
            }
            if (dc > 0 && dv > 0 && uv > 0) r[i] = (uc / dc) / (uv / dv);
        }
        out["series"] = r;
    }
    // --- Volatility ---
    else if (ind == "atr") out["series"] = rma(tr, param_int(params, "period", 14));
    else if (ind == "true_range") out["series"] = tr;
    else if (ind == "natr") {
        auto av = rma(tr, param_int(params, "period", 14));
        std::vector<double> r(n, kNaN);
        for (size_t i = 0; i < n; ++i) if (is_fin(av[i]) && c[i] != 0.0) r[i] = 100.0 * av[i] / c[i];
        out["series"] = r;
    } else if (ind == "chaikin_volatility") {
        std::vector<double> hl(n, kNaN);
        for (size_t i = 0; i < n; ++i) hl[i] = h[i] - l[i];
        out["series"] = roc(ema(hl, param_int(params, "ema_period", 10)), param_int(params, "roc_period", 10));
    } else if (ind == "volatility_ratio") {
        auto av = rma(tr, param_int(params, "period", 14));
        std::vector<double> r(n, kNaN);
        for (size_t i = 0; i < n; ++i) if (is_fin(av[i]) && av[i] > 1e-12) r[i] = tr[i] / av[i];
        out["series"] = r;
    } else if (ind == "vhf") {
        int per = std::max(2, param_int(params, "period", 28));
        std::vector<double> r(n, kNaN);
        for (size_t i = static_cast<size_t>(per); i < n; ++i) {
            double hi = -1e300, lo = 1e300, denom = 0.0;
            for (int j = 0; j < per; ++j) {
                size_t k = i - static_cast<size_t>(j);
                hi = std::max(hi, x[k]); lo = std::min(lo, x[k]);
                denom += std::fabs(x[k] - x[k - 1]);
            }
            if (denom > 1e-12) r[i] = (hi - lo) / denom;
        }
        out["series"] = r;
    } else if (ind == "ulcer_index") {
        int per = std::max(2, param_int(params, "period", 14));
        std::vector<double> r(n, kNaN);
        for (size_t i = static_cast<size_t>(per - 1); i < n; ++i) {
            double peak = -1e300, sq = 0.0;
            for (int j = per - 1; j >= 0; --j) {
                double val = x[i - static_cast<size_t>(j)];
                peak = std::max(peak, val);
                double dd = peak != 0.0 ? (val - peak) / peak * 100.0 : 0.0;
                sq += dd * dd;
            }
            r[i] = std::sqrt(sq / per);
        }
        out["series"] = r;
    } else if (ind == "gapo") {
        int per = std::max(2, param_int(params, "period", 14));
        auto hi = rolling_max(h, per), lo = rolling_min(l, per);
        std::vector<double> r(n, kNaN);
        for (size_t i = 0; i < n; ++i) if (hi[i] > lo[i]) r[i] = std::log10(hi[i] - lo[i]) / std::log10(static_cast<double>(per));
        out["series"] = r;
    } else if (ind == "historical_volatility") {
        int per = std::max(2, param_int(params, "period", 20));
        double ann = std::sqrt(param_num(params, "annualize", 252.0));
        std::vector<double> lr(n, kNaN);
        for (size_t i = 1; i < n; ++i) if (x[i] > 0 && x[i - 1] > 0) lr[i] = std::log(x[i] / x[i - 1]);
        auto sd = rolling_std(lr, per);
        for (double& val : sd) if (is_fin(val)) val *= ann;
        out["series"] = sd;
    } else if (ind == "parkinson_volatility") {
        int per = std::max(2, param_int(params, "period", 20));
        double ann = param_num(params, "annualize", 252.0);
        std::vector<double> sq(n, kNaN);
        for (size_t i = 0; i < n; ++i) if (h[i] > 0 && l[i] > 0) { double lg = std::log(h[i] / l[i]); sq[i] = lg * lg; }
        auto m = sma(sq, per);
        for (double& val : m) if (is_fin(val)) val = std::sqrt(val / (4.0 * std::log(2.0)) * ann);
        out["series"] = m;
    } else if (ind == "garman_klass_volatility") {
        int per = std::max(2, param_int(params, "period", 20));
        double ann = param_num(params, "annualize", 252.0);
        std::vector<double> gk(n, kNaN);
        double k2 = 2.0 * std::log(2.0) - 1.0;
        for (size_t i = 0; i < n; ++i) if (h[i] > 0 && l[i] > 0 && c[i] > 0 && o[i] > 0) {
            double hl = std::log(h[i] / l[i]), co = std::log(c[i] / o[i]);
            gk[i] = 0.5 * hl * hl - k2 * co * co;
        }
        auto m = sma(gk, per);
        for (double& val : m) if (is_fin(val)) val = std::sqrt(std::max(0.0, val) * ann);
        out["series"] = m;
    }
    // --- Volume & Money Flow ---
    else if (ind == "obv") {
        std::vector<double> r(n, 0.0);
        for (size_t i = 1; i < n; ++i) r[i] = r[i - 1] + (c[i] > c[i - 1] ? v[i] : (c[i] < c[i - 1] ? -v[i] : 0.0));
        out["series"] = r;
    } else if (ind == "ad_line" || ind == "chaikin_oscillator") {
        std::vector<double> ad(n, 0.0);
        double acc = 0.0;
        for (size_t i = 0; i < n; ++i) {
            double mfm = (h[i] > l[i]) ? (((c[i] - l[i]) - (h[i] - c[i])) / (h[i] - l[i])) : 0.0;
            acc += mfm * v[i]; ad[i] = acc;
        }
        if (ind == "ad_line") out["series"] = ad;
        else {
            auto fa = ema(ad, param_int(params, "fast", 3)), sl = ema(ad, param_int(params, "slow", 10));
            std::vector<double> r(n, kNaN);
            for (size_t i = 0; i < n; ++i) if (is_fin(fa[i]) && is_fin(sl[i])) r[i] = fa[i] - sl[i];
            out["series"] = r;
        }
    } else if (ind == "cmf") {
        int per = std::max(2, param_int(params, "period", 20));
        std::vector<double> mfv(n, 0.0), r(n, kNaN);
        for (size_t i = 0; i < n; ++i) mfv[i] = ((h[i] > l[i]) ? (((c[i] - l[i]) - (h[i] - c[i])) / (h[i] - l[i])) : 0.0) * v[i];
        for (size_t i = static_cast<size_t>(per - 1); i < n; ++i) {
            double sm = 0, sv = 0;
            for (int j = 0; j < per; ++j) { sm += mfv[i - static_cast<size_t>(j)]; sv += v[i - static_cast<size_t>(j)]; }
            if (sv > 0) r[i] = sm / sv;
        }
        out["series"] = r;
    } else if (ind == "mfi") {
        int per = std::max(2, param_int(params, "period", 14));
        std::vector<double> pos(n, 0.0), neg(n, 0.0), r(n, kNaN);
        for (size_t i = 1; i < n; ++i) {
            double mf = tp[i] * v[i];
            if (tp[i] > tp[i - 1]) pos[i] = mf; else if (tp[i] < tp[i - 1]) neg[i] = mf;
        }
        for (size_t i = static_cast<size_t>(per); i < n; ++i) {
            double sp = 0, sn = 0;
            for (int j = 0; j < per; ++j) { sp += pos[i - static_cast<size_t>(j)]; sn += neg[i - static_cast<size_t>(j)]; }
            r[i] = (sn == 0.0) ? 100.0 : (100.0 - 100.0 / (1.0 + sp / sn));
        }
        out["series"] = r;
    } else if (ind == "pvt") {
        std::vector<double> r(n, 0.0);
        for (size_t i = 1; i < n; ++i) r[i] = r[i - 1] + (c[i - 1] != 0.0 ? v[i] * (c[i] - c[i - 1]) / c[i - 1] : 0.0);
        out["series"] = r;
    } else if (ind == "pvi" || ind == "nvi") {
        std::vector<double> r(n, 1000.0);
        for (size_t i = 1; i < n; ++i) {
            bool cond = (ind == "pvi") ? (v[i] > v[i - 1]) : (v[i] < v[i - 1]);
            r[i] = (cond && c[i - 1] != 0.0) ? (r[i - 1] * (1.0 + (c[i] - c[i - 1]) / c[i - 1])) : r[i - 1];
        }
        out["series"] = r;
    } else if (ind == "ease_of_movement") {
        std::vector<double> emv(n, kNaN);
        for (size_t i = 1; i < n; ++i) {
            double dm = 0.5 * (h[i] + l[i]) - 0.5 * (h[i - 1] + l[i - 1]);
            double br = (v[i] / 1e6) / std::max(h[i] - l[i], 1e-9);
            emv[i] = br > 1e-12 ? (dm / br) : 0.0;
        }
        out["series"] = sma(emv, param_int(params, "period", 14));
    } else if (ind == "force_index") {
        std::vector<double> fi(n, kNaN);
        for (size_t i = 1; i < n; ++i) fi[i] = (c[i] - c[i - 1]) * v[i];
        out["series"] = ema(fi, param_int(params, "period", 13));
    } else if (ind == "klinger_oscillator") {
        std::vector<double> vf(n, 0.0);
        double trend = 1.0, cm = 0.0;
        for (size_t i = 1; i < n; ++i) {
            double dm = h[i] - l[i], nt = (tp[i] > tp[i - 1]) ? 1.0 : -1.0;
            cm = (nt == trend) ? (cm + dm) : ((h[i - 1] - l[i - 1]) + dm);
            trend = nt;
            vf[i] = v[i] * std::fabs(2.0 * (dm / std::max(cm, 1e-9)) - 1.0) * trend * 100.0;
        }
        auto fa = ema(vf, param_int(params, "fast", 34)), sl = ema(vf, param_int(params, "slow", 55));
        std::vector<double> kvo(n, kNaN);
        for (size_t i = 0; i < n; ++i) if (is_fin(fa[i]) && is_fin(sl[i])) kvo[i] = fa[i] - sl[i];
        out["series"] = kvo; out["signal_line"] = ema(kvo, param_int(params, "signal", 13));
    } else if (ind == "volume_oscillator") {
        auto fa = ema(v, param_int(params, "fast", 5)), sl = ema(v, param_int(params, "slow", 10));
        std::vector<double> r(n, kNaN);
        for (size_t i = 0; i < n; ++i) if (is_fin(sl[i]) && sl[i] > 0) r[i] = 100.0 * (fa[i] - sl[i]) / sl[i];
        out["series"] = r;
    } else if (ind == "relative_volume") {
        auto avg = sma(v, param_int(params, "period", 20));
        std::vector<double> r(n, kNaN);
        for (size_t i = 0; i < n; ++i) if (is_fin(avg[i]) && avg[i] > 0) r[i] = v[i] / avg[i];
        out["series"] = r;
    } else if (ind == "twiggs_money_flow") {
        int per = param_int(params, "period", 21);
        std::vector<double> ad(n, 0.0);
        for (size_t i = 0; i < n; ++i) {
            double pc = i ? c[i - 1] : c[0];
            double trh = std::max(h[i], pc), trl = std::min(l[i], pc);
            if (trh > trl) ad[i] = ((c[i] - trl) - (trh - c[i])) / (trh - trl) * v[i];
        }
        auto num = rma(ad, per), den = rma(v, per);
        std::vector<double> r(n, kNaN);
        for (size_t i = 0; i < n; ++i) if (is_fin(den[i]) && den[i] > 0) r[i] = num[i] / den[i];
        out["series"] = r;
    } else if (ind == "williams_ad") {
        std::vector<double> r(n, 0.0);
        for (size_t i = 1; i < n; ++i) {
            if (c[i] > c[i - 1]) r[i] = r[i - 1] + (c[i] - std::min(l[i], c[i - 1]));
            else if (c[i] < c[i - 1]) r[i] = r[i - 1] + (c[i] - std::max(h[i], c[i - 1]));
            else r[i] = r[i - 1];
        }
        out["series"] = r;
    }
    // --- Cycles & Hilbert ---
    else if (ind == "ht_dcperiod" || ind == "ht_dcphase" || ind == "ht_phasor" ||
             ind == "ht_trendline" || ind == "ht_sine" || ind == "ht_trendmode") {
        std::vector<double> ip, qd, per_est;
        hilbert_analytic(x, ip, qd, per_est);
        std::vector<double> ph(n, 0.0);
        for (size_t i = 0; i < n; ++i) ph[i] = std::atan2(qd[i], ip[i]) * (180.0 / kPi);
        if (ind == "ht_dcperiod") out["series"] = per_est;
        else if (ind == "ht_dcphase") out["series"] = ph;
        else if (ind == "ht_phasor") { out["series"] = ip; out["signal_line"] = qd; }
        else if (ind == "ht_trendline") {
            std::vector<double> tmp = per_est;
            std::nth_element(tmp.begin(), tmp.begin() + tmp.size() / 2, tmp.end());
            int p_med = std::max(4, static_cast<int>(std::llround(tmp[tmp.size() / 2] * 0.5)));
            out["series"] = ema(x, p_med);
        } else if (ind == "ht_sine") {
            std::vector<double> s1(n, 0.0), s2(n, 0.0);
            for (size_t i = 0; i < n; ++i) { double rad = ph[i] * kPi / 180.0; s1[i] = std::sin(rad); s2[i] = std::sin(rad + kPi * 0.25); }
            out["series"] = s1; out["signal_line"] = s2;
        } else {
            auto trl = ema(x, 20), sd = rolling_std(x, 20);
            std::vector<double> tm(n, 0.0);
            for (size_t i = 0; i < n; ++i) if (is_fin(trl[i]) && is_fin(sd[i])) tm[i] = (std::fabs(x[i] - trl[i]) > 0.75 * sd[i]) ? 1.0 : 0.0;
            out["series"] = tm;
        }
    } else if (ind == "fft_spectrum") {
        int w = std::max(8, std::min(param_int(params, "window", 64), static_cast<int>(n)));
        std::vector<double> r(n, kNaN);
        for (size_t i = static_cast<size_t>(w - 1); i < n; ++i) {
            double mean = 0.0; bool ok = true;
            for (int j = 0; j < w; ++j) { double val = x[i - static_cast<size_t>(w - 1 - j)]; if (!is_fin(val)) { ok = false; break; } mean += val; }
            if (!ok) continue;
            mean /= w;
            int best_k = 1; double best_mag = -1.0;
            for (int k = 1; k <= w / 2; ++k) {
                double re = 0.0, im = 0.0;
                for (int j = 0; j < w; ++j) {
                    double ang = 2.0 * kPi * k * j / w;
                    double v0 = x[i - static_cast<size_t>(w - 1 - j)] - mean;
                    re += v0 * std::cos(ang); im -= v0 * std::sin(ang);
                }
                double mag = re * re + im * im;
                if (mag > best_mag) { best_mag = mag; best_k = k; }
            }
            r[i] = static_cast<double>(w) / best_k;
        }
        out["series"] = r;
    } else if (ind == "bandpass_filter") {
        double per = std::max(4.0, param_num(params, "period", 20.0));
        double bw = std::clamp(param_num(params, "bandwidth", 0.3), 0.05, 0.9);
        double beta = std::cos(2.0 * kPi / per);
        double gamma = 1.0 / std::cos(2.0 * kPi * bw / per);
        double alpha = gamma - std::sqrt(std::max(0.0, gamma * gamma - 1.0));
        std::vector<double> bp(n, 0.0);
        for (size_t i = 2; i < n; ++i) {
            double x0 = is_fin(x[i]) ? x[i] : 0.0, x2 = is_fin(x[i - 2]) ? x[i - 2] : 0.0;
            bp[i] = 0.5 * (1.0 - alpha) * (x0 - x2) + beta * (1.0 + alpha) * bp[i - 1] - alpha * bp[i - 2];
        }
        out["series"] = bp;
    }
    // --- Price & Rolling Statistical Transforms ---
    else if (ind == "typical_price") out["series"] = tp;
    else if (ind == "median_price") {
        std::vector<double> r(n, kNaN);
        for (size_t i = 0; i < n; ++i) r[i] = 0.5 * (h[i] + l[i]);
        out["series"] = r;
    } else if (ind == "weighted_close") {
        std::vector<double> r(n, kNaN);
        for (size_t i = 0; i < n; ++i) r[i] = (h[i] + l[i] + 2.0 * c[i]) / 4.0;
        out["series"] = r;
    } else if (ind == "midprice") {
        int per = param_int(params, "period", 14);
        auto hi = rolling_max(h, per), lo = rolling_min(l, per);
        std::vector<double> r(n, kNaN);
        for (size_t i = 0; i < n; ++i) r[i] = 0.5 * (hi[i] + lo[i]);
        out["series"] = r;
    } else if (ind == "linear_regression") {
        auto lr = linreg(x, param_int(params, "period", 14));
        out["series"] = lr.line; out["slope"] = lr.slope; out["intercept"] = lr.intercept; out["angle"] = lr.angle;
    } else if (ind == "tsf") {
        auto lr = linreg(x, param_int(params, "period", 14));
        std::vector<double> r(n, kNaN);
        for (size_t i = 0; i < n; ++i) if (is_fin(lr.line[i]) && is_fin(lr.slope[i])) r[i] = lr.line[i] + lr.slope[i];
        out["series"] = r;
    } else if (ind == "rolling_zscore") {
        int per = param_int(params, "period", 20);
        auto m = sma(x, per), sd = rolling_std(x, per);
        std::vector<double> r(n, kNaN);
        for (size_t i = 0; i < n; ++i) if (is_fin(sd[i]) && sd[i] > 1e-12) r[i] = (x[i] - m[i]) / sd[i];
        out["series"] = r;
    } else if (ind == "rolling_minmax") {
        int per = param_int(params, "period", 20);
        out["series"] = rolling_max(x, per); out["lower"] = rolling_min(x, per);
    } else if (ind == "price_ratio" || ind == "rolling_correlation" || ind == "rolling_beta") {
        size_t m = std::min(x.size(), xb.size());
        std::vector<double> a(x.end() - static_cast<std::ptrdiff_t>(m), x.end());
        std::vector<double> b(xb.end() - static_cast<std::ptrdiff_t>(m), xb.end());
        if (ind == "price_ratio") {
            std::vector<double> r(m, kNaN);
            for (size_t i = 0; i < m; ++i) if (is_fin(a[i]) && is_fin(b[i]) && b[i] != 0.0) r[i] = a[i] / b[i];
            out["series"] = r;
        } else {
            int per = std::max(3, param_int(params, "period", 20));
            std::vector<double> r(m, kNaN);
            for (size_t i = static_cast<size_t>(per - 1); i < m; ++i) {
                double ma = 0, mb = 0; bool ok = true;
                for (int j = 0; j < per; ++j) {
                    double va = a[i - static_cast<size_t>(j)], vb = b[i - static_cast<size_t>(j)];
                    if (!is_fin(va) || !is_fin(vb)) { ok = false; break; }
                    ma += va; mb += vb;
                }
                if (!ok) continue;
                ma /= per; mb /= per;
                double cov = 0, va2 = 0, vb2 = 0;
                for (int j = 0; j < per; ++j) {
                    double da = a[i - static_cast<size_t>(j)] - ma, db = b[i - static_cast<size_t>(j)] - mb;
                    cov += da * db; va2 += da * da; vb2 += db * db;
                }
                if (ind == "rolling_correlation" && va2 > 1e-12 && vb2 > 1e-12) r[i] = cov / std::sqrt(va2 * vb2);
                else if (ind == "rolling_beta" && vb2 > 1e-12) r[i] = cov / vb2;
            }
            out["series"] = r;
        }
    } else {
        throw std::invalid_argument("unknown technical indicator: " + ind);
    }

    Value result = Value::object();
    result["indicator"] = ind;
    result["engine"] = "C++20";
    for (const auto& kv : out) result[kv.first] = to_json_vec(kv.second);
    return result;
}

} // namespace ql_ta
