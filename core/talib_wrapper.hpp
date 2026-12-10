#pragma once
// Official TA-Lib 0.6.4 C bridge for technical indicators, falling through to
// C++20 extensions in core/technical_indicators.hpp for non-TA-Lib modern indicators.

#include <ta_libc.h>
#include "technical_indicators.hpp"

namespace ql_talib {

static void ensure_talib_init() {
    static bool initialized = []() {
        TA_Initialize();
        return true;
    }();
    (void)initialized;
}

static Value ta_align_single(int n, int out_beg, int out_nb, const std::vector<double>& buf) {
    std::vector<double> full(static_cast<size_t>(n), ql_ta::kNaN);
    for (int i = 0; i < out_nb && (out_beg + i) < n; ++i) {
        full[static_cast<size_t>(out_beg + i)] = buf[static_cast<size_t>(i)];
    }
    return ql_ta::to_json_vec(full);
}

static bool has_no_nans(const std::vector<double>& v) {
    for (double x : v) if (!std::isfinite(x)) return false;
    return !v.empty();
}

static Value compute_indicator(const Value& req) {
    ensure_talib_init();
    std::string id = string(req, "indicator", "");
    std::string id_u = id;
    std::transform(id_u.begin(), id_u.end(), id_u.begin(), [](unsigned char c) { return static_cast<char>(std::toupper(c)); });
    Value params = req.has("params") ? req.at("params") : Value::object();

    auto close = ql_ta::read_vec(req, "close");
    if (close.empty()) close = ql_ta::read_vec(req, "series");
    auto high = ql_ta::read_vec(req, "high");
    auto low = ql_ta::read_vec(req, "low");
    auto open = ql_ta::read_vec(req, "open");
    auto volume = ql_ta::read_vec(req, "volume");

    int n = static_cast<int>(close.size());
    bool clean_c = has_no_nans(close);
    bool clean_hlc = clean_c && static_cast<int>(high.size()) == n && static_cast<int>(low.size()) == n && has_no_nans(high) && has_no_nans(low);
    bool clean_ohlc = clean_hlc && static_cast<int>(open.size()) == n && has_no_nans(open);
    bool clean_vol = clean_c && static_cast<int>(volume.size()) == n && has_no_nans(volume);

    int beg = 0, nb = 0;
    std::vector<double> out1(static_cast<size_t>(std::max(1, n)), 0.0);
    std::vector<double> out2(static_cast<size_t>(std::max(1, n)), 0.0);
    std::vector<double> out3(static_cast<size_t>(std::max(1, n)), 0.0);
    int period = ql_ta::param_int(params, "period", 14);
    int fast_p = ql_ta::param_int(params, "fast_period", 12);
    int slow_p = ql_ta::param_int(params, "slow_period", 26);
    int sig_p = ql_ta::param_int(params, "signal_period", 9);

    auto fallback = [&]() -> Value {
        Value raw = ql_ta::technical_indicator(req);
        Value outputs = Value::object();
        for (const auto& [k, v] : raw.o) {
            if (k != "indicator" && k != "engine") outputs[k] = v;
        }
        Value z = Value::object();
        z["indicator"] = id;
        z["outputs"] = outputs;
        z["length"] = n;
        z["engine"] = "C++20/TA-Lib+Eigen";
        return z;
    };

    auto wrap1 = [&](const std::string& name, TA_RetCode rc) -> Value {
        if (rc != TA_SUCCESS) return fallback();
        Value outputs = Value::object();
        outputs[name] = ta_align_single(n, beg, nb, out1);
        Value z = Value::object();
        z["indicator"] = id;
        z["outputs"] = outputs;
        z["length"] = n;
        z["engine"] = "C++20/TA-Lib-0.6.4";
        return z;
    };

    if (clean_c && n >= 2) {
        if (id_u == "SMA") return wrap1("value", TA_SMA(0, n - 1, close.data(), period, &beg, &nb, out1.data()));
        if (id_u == "EMA") return wrap1("value", TA_EMA(0, n - 1, close.data(), period, &beg, &nb, out1.data()));
        if (id_u == "WMA") return wrap1("value", TA_WMA(0, n - 1, close.data(), period, &beg, &nb, out1.data()));
        if (id_u == "DEMA") return wrap1("value", TA_DEMA(0, n - 1, close.data(), period, &beg, &nb, out1.data()));
        if (id_u == "TEMA") return wrap1("value", TA_TEMA(0, n - 1, close.data(), period, &beg, &nb, out1.data()));
        if (id_u == "TRIMA") return wrap1("value", TA_TRIMA(0, n - 1, close.data(), period, &beg, &nb, out1.data()));
        if (id_u == "KAMA") return wrap1("value", TA_KAMA(0, n - 1, close.data(), period, &beg, &nb, out1.data()));
        if (id_u == "T3") return wrap1("value", TA_T3(0, n - 1, close.data(), period, ql_ta::param_num(params, "vfactor", 0.7), &beg, &nb, out1.data()));
        if (id_u == "RSI") return wrap1("value", TA_RSI(0, n - 1, close.data(), period, &beg, &nb, out1.data()));
        if (id_u == "MOM") return wrap1("value", TA_MOM(0, n - 1, close.data(), period, &beg, &nb, out1.data()));
        if (id_u == "ROC") return wrap1("value", TA_ROC(0, n - 1, close.data(), period, &beg, &nb, out1.data()));
        if (id_u == "ROCP") return wrap1("value", TA_ROCP(0, n - 1, close.data(), period, &beg, &nb, out1.data()));
        if (id_u == "ROCR") return wrap1("value", TA_ROCR(0, n - 1, close.data(), period, &beg, &nb, out1.data()));
        if (id_u == "CMO") return wrap1("value", TA_CMO(0, n - 1, close.data(), period, &beg, &nb, out1.data()));
        if (id_u == "TRIX") return wrap1("value", TA_TRIX(0, n - 1, close.data(), period, &beg, &nb, out1.data()));
        if (id_u == "APO") return wrap1("value", TA_APO(0, n - 1, close.data(), fast_p, slow_p, TA_MAType_EMA, &beg, &nb, out1.data()));
        if (id_u == "PPO") return wrap1("value", TA_PPO(0, n - 1, close.data(), fast_p, slow_p, TA_MAType_EMA, &beg, &nb, out1.data()));
        if (id_u == "STDDEV") return wrap1("value", TA_STDDEV(0, n - 1, close.data(), period, ql_ta::param_num(params, "nbdev", 1.0), &beg, &nb, out1.data()));
        if (id_u == "VAR") return wrap1("value", TA_VAR(0, n - 1, close.data(), period, ql_ta::param_num(params, "nbdev", 1.0), &beg, &nb, out1.data()));
        if (id_u == "LINEARREG") return wrap1("value", TA_LINEARREG(0, n - 1, close.data(), period, &beg, &nb, out1.data()));
        if (id_u == "LINEARREG_SLOPE") return wrap1("value", TA_LINEARREG_SLOPE(0, n - 1, close.data(), period, &beg, &nb, out1.data()));
        if (id_u == "LINEARREG_ANGLE") return wrap1("value", TA_LINEARREG_ANGLE(0, n - 1, close.data(), period, &beg, &nb, out1.data()));
        if (id_u == "LINEARREG_INTERCEPT") return wrap1("value", TA_LINEARREG_INTERCEPT(0, n - 1, close.data(), period, &beg, &nb, out1.data()));
        if (id_u == "TSF") return wrap1("value", TA_TSF(0, n - 1, close.data(), period, &beg, &nb, out1.data()));
        if (id_u == "MIDPOINT") return wrap1("value", TA_MIDPOINT(0, n - 1, close.data(), period, &beg, &nb, out1.data()));
        if (id_u == "HT_TRENDLINE") return wrap1("value", TA_HT_TRENDLINE(0, n - 1, close.data(), &beg, &nb, out1.data()));
        if (id_u == "HT_DCPERIOD") return wrap1("value", TA_HT_DCPERIOD(0, n - 1, close.data(), &beg, &nb, out1.data()));
        if (id_u == "HT_DCPHASE") return wrap1("value", TA_HT_DCPHASE(0, n - 1, close.data(), &beg, &nb, out1.data()));
        if (id_u == "HT_TRENDMODE") {
            std::vector<int> iv(static_cast<size_t>(n), 0);
            if (TA_HT_TRENDMODE(0, n - 1, close.data(), &beg, &nb, iv.data()) == TA_SUCCESS) {
                for (int i = 0; i < nb; ++i) out1[static_cast<size_t>(i)] = static_cast<double>(iv[static_cast<size_t>(i)]);
                return wrap1("value", TA_SUCCESS);
            }
        }
        if (id_u == "BBANDS" || id_u == "BOLLINGER") {
            double nbdev = ql_ta::param_num(params, "nbdev", 2.0);
            if (TA_BBANDS(0, n - 1, close.data(), ql_ta::param_int(params, "period", 20), nbdev, nbdev, TA_MAType_SMA, &beg, &nb, out1.data(), out2.data(), out3.data()) == TA_SUCCESS) {
                Value outputs = Value::object();
                outputs["upper"] = ta_align_single(n, beg, nb, out1);
                outputs["middle"] = ta_align_single(n, beg, nb, out2);
                outputs["lower"] = ta_align_single(n, beg, nb, out3);
                Value z = Value::object();
                z["indicator"] = id; z["outputs"] = outputs; z["length"] = n; z["engine"] = "C++20/TA-Lib-0.6.4";
                return z;
            }
        }
        if (id_u == "MACD") {
            if (TA_MACD(0, n - 1, close.data(), fast_p, slow_p, sig_p, &beg, &nb, out1.data(), out2.data(), out3.data()) == TA_SUCCESS) {
                Value outputs = Value::object();
                outputs["macd"] = ta_align_single(n, beg, nb, out1);
                outputs["signal"] = ta_align_single(n, beg, nb, out2);
                outputs["histogram"] = ta_align_single(n, beg, nb, out3);
                Value z = Value::object();
                z["indicator"] = id; z["outputs"] = outputs; z["length"] = n; z["engine"] = "C++20/TA-Lib-0.6.4";
                return z;
            }
        }
        if (id_u == "MAMA") {
            if (TA_MAMA(0, n - 1, close.data(), ql_ta::param_num(params, "fast_limit", 0.5), ql_ta::param_num(params, "slow_limit", 0.05), &beg, &nb, out1.data(), out2.data()) == TA_SUCCESS) {
                Value outputs = Value::object();
                outputs["mama"] = ta_align_single(n, beg, nb, out1);
                outputs["fama"] = ta_align_single(n, beg, nb, out2);
                Value z = Value::object();
                z["indicator"] = id; z["outputs"] = outputs; z["length"] = n; z["engine"] = "C++20/TA-Lib-0.6.4";
                return z;
            }
        }
        if (id_u == "STOCHRSI") {
            if (TA_STOCHRSI(0, n - 1, close.data(), period, ql_ta::param_int(params, "fastk_period", 5), ql_ta::param_int(params, "fastd_period", 3), TA_MAType_SMA, &beg, &nb, out1.data(), out2.data()) == TA_SUCCESS) {
                Value outputs = Value::object();
                outputs["fastk"] = ta_align_single(n, beg, nb, out1);
                outputs["fastd"] = ta_align_single(n, beg, nb, out2);
                Value z = Value::object();
                z["indicator"] = id; z["outputs"] = outputs; z["length"] = n; z["engine"] = "C++20/TA-Lib-0.6.4";
                return z;
            }
        }
        if (id_u == "HT_SINE") {
            if (TA_HT_SINE(0, n - 1, close.data(), &beg, &nb, out1.data(), out2.data()) == TA_SUCCESS) {
                Value outputs = Value::object();
                outputs["sine"] = ta_align_single(n, beg, nb, out1);
                outputs["leadsine"] = ta_align_single(n, beg, nb, out2);
                Value z = Value::object();
                z["indicator"] = id; z["outputs"] = outputs; z["length"] = n; z["engine"] = "C++20/TA-Lib-0.6.4";
                return z;
            }
        }
        if (id_u == "HT_PHASOR") {
            if (TA_HT_PHASOR(0, n - 1, close.data(), &beg, &nb, out1.data(), out2.data()) == TA_SUCCESS) {
                Value outputs = Value::object();
                outputs["inphase"] = ta_align_single(n, beg, nb, out1);
                outputs["quadrature"] = ta_align_single(n, beg, nb, out2);
                Value z = Value::object();
                z["indicator"] = id; z["outputs"] = outputs; z["length"] = n; z["engine"] = "C++20/TA-Lib-0.6.4";
                return z;
            }
        }
    }

    if (clean_hlc && n >= 2) {
        if (id_u == "ATR") return wrap1("value", TA_ATR(0, n - 1, high.data(), low.data(), close.data(), period, &beg, &nb, out1.data()));
        if (id_u == "NATR") return wrap1("value", TA_NATR(0, n - 1, high.data(), low.data(), close.data(), period, &beg, &nb, out1.data()));
        if (id_u == "TRANGE") return wrap1("value", TA_TRANGE(0, n - 1, high.data(), low.data(), close.data(), &beg, &nb, out1.data()));
        if (id_u == "ADX") return wrap1("value", TA_ADX(0, n - 1, high.data(), low.data(), close.data(), period, &beg, &nb, out1.data()));
        if (id_u == "ADXR") return wrap1("value", TA_ADXR(0, n - 1, high.data(), low.data(), close.data(), period, &beg, &nb, out1.data()));
        if (id_u == "DX") return wrap1("value", TA_DX(0, n - 1, high.data(), low.data(), close.data(), period, &beg, &nb, out1.data()));
        if (id_u == "PLUS_DI") return wrap1("value", TA_PLUS_DI(0, n - 1, high.data(), low.data(), close.data(), period, &beg, &nb, out1.data()));
        if (id_u == "MINUS_DI") return wrap1("value", TA_MINUS_DI(0, n - 1, high.data(), low.data(), close.data(), period, &beg, &nb, out1.data()));
        if (id_u == "PLUS_DM") return wrap1("value", TA_PLUS_DM(0, n - 1, high.data(), low.data(), period, &beg, &nb, out1.data()));
        if (id_u == "MINUS_DM") return wrap1("value", TA_MINUS_DM(0, n - 1, high.data(), low.data(), period, &beg, &nb, out1.data()));
        if (id_u == "CCI") return wrap1("value", TA_CCI(0, n - 1, high.data(), low.data(), close.data(), period, &beg, &nb, out1.data()));
        if (id_u == "WILLR") return wrap1("value", TA_WILLR(0, n - 1, high.data(), low.data(), close.data(), period, &beg, &nb, out1.data()));
        if (id_u == "SAR") return wrap1("value", TA_SAR(0, n - 1, high.data(), low.data(), ql_ta::param_num(params, "acceleration", 0.02), ql_ta::param_num(params, "maximum", 0.2), &beg, &nb, out1.data()));
        if (id_u == "AROONOSC") return wrap1("value", TA_AROONOSC(0, n - 1, high.data(), low.data(), period, &beg, &nb, out1.data()));
        if (id_u == "ULTOSC") return wrap1("value", TA_ULTOSC(0, n - 1, high.data(), low.data(), close.data(), 7, 14, 28, &beg, &nb, out1.data()));
        if (id_u == "MIDPRICE") return wrap1("value", TA_MIDPRICE(0, n - 1, high.data(), low.data(), period, &beg, &nb, out1.data()));
        if (id_u == "MEDPRICE") return wrap1("value", TA_MEDPRICE(0, n - 1, high.data(), low.data(), &beg, &nb, out1.data()));
        if (id_u == "TYPPRICE") return wrap1("value", TA_TYPPRICE(0, n - 1, high.data(), low.data(), close.data(), &beg, &nb, out1.data()));
        if (id_u == "WCLPRICE") return wrap1("value", TA_WCLPRICE(0, n - 1, high.data(), low.data(), close.data(), &beg, &nb, out1.data()));
        if (id_u == "AROON") {
            if (TA_AROON(0, n - 1, high.data(), low.data(), period, &beg, &nb, out1.data(), out2.data()) == TA_SUCCESS) {
                Value outputs = Value::object();
                outputs["aroon_down"] = ta_align_single(n, beg, nb, out1);
                outputs["aroon_up"] = ta_align_single(n, beg, nb, out2);
                Value z = Value::object();
                z["indicator"] = id; z["outputs"] = outputs; z["length"] = n; z["engine"] = "C++20/TA-Lib-0.6.4";
                return z;
            }
        }
        if (id_u == "STOCH") {
            if (TA_STOCH(0, n - 1, high.data(), low.data(), close.data(), ql_ta::param_int(params, "fastk_period", 14), ql_ta::param_int(params, "slowk_period", 3), TA_MAType_SMA, ql_ta::param_int(params, "slowd_period", 3), TA_MAType_SMA, &beg, &nb, out1.data(), out2.data()) == TA_SUCCESS) {
                Value outputs = Value::object();
                outputs["slowk"] = ta_align_single(n, beg, nb, out1);
                outputs["slowd"] = ta_align_single(n, beg, nb, out2);
                Value z = Value::object();
                z["indicator"] = id; z["outputs"] = outputs; z["length"] = n; z["engine"] = "C++20/TA-Lib-0.6.4";
                return z;
            }
        }
        if (id_u == "STOCHF") {
            if (TA_STOCHF(0, n - 1, high.data(), low.data(), close.data(), ql_ta::param_int(params, "fastk_period", 14), ql_ta::param_int(params, "fastd_period", 3), TA_MAType_SMA, &beg, &nb, out1.data(), out2.data()) == TA_SUCCESS) {
                Value outputs = Value::object();
                outputs["fastk"] = ta_align_single(n, beg, nb, out1);
                outputs["fastd"] = ta_align_single(n, beg, nb, out2);
                Value z = Value::object();
                z["indicator"] = id; z["outputs"] = outputs; z["length"] = n; z["engine"] = "C++20/TA-Lib-0.6.4";
                return z;
            }
        }
    }

    if (clean_ohlc && n >= 2) {
        if (id_u == "BOP") return wrap1("value", TA_BOP(0, n - 1, open.data(), high.data(), low.data(), close.data(), &beg, &nb, out1.data()));
        if (id_u == "AVGPRICE") return wrap1("value", TA_AVGPRICE(0, n - 1, open.data(), high.data(), low.data(), close.data(), &beg, &nb, out1.data()));
    }

    if (clean_vol && n >= 2) {
        if (id_u == "OBV") return wrap1("value", TA_OBV(0, n - 1, close.data(), volume.data(), &beg, &nb, out1.data()));
        if (clean_hlc && id_u == "MFI") return wrap1("value", TA_MFI(0, n - 1, high.data(), low.data(), close.data(), volume.data(), period, &beg, &nb, out1.data()));
        if (clean_hlc && id_u == "AD") return wrap1("value", TA_AD(0, n - 1, high.data(), low.data(), close.data(), volume.data(), &beg, &nb, out1.data()));
        if (clean_hlc && id_u == "ADOSC") return wrap1("value", TA_ADOSC(0, n - 1, high.data(), low.data(), close.data(), volume.data(), ql_ta::param_int(params, "fast_period", 3), ql_ta::param_int(params, "slow_period", 10), &beg, &nb, out1.data()));
    }

    // Modern non-TA-Lib indicators (HMA, ALMA, Supertrend, Keltner, Donchian, Ichimoku, TTM Squeeze, etc.)
    return fallback();
}

} // namespace ql_talib
