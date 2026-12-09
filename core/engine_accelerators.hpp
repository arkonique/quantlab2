#pragma once

#include <cctype>
#include <chrono>
#include <unordered_set>

// Native C++20 implementations for text polarity, raster NDVI, table transforms, and signal evaluation.
namespace ql_accel {

inline std::string to_lower_ascii(const std::string& s) {
    std::string out;
    out.reserve(s.size());
    for (unsigned char c : s) out.push_back(static_cast<char>(std::tolower(c)));
    return out;
}

inline bool is_word_char(unsigned char c) {
    return std::isalnum(c) || c == '_' || c >= 128;
}

inline std::string mask_html_and_urls(const std::string& text) {
    std::string out = text;
    const size_t n = out.size();
    for (size_t i = 0; i < n; ++i) {
        if (out[i] == '<') {
            size_t end = out.find('>', i + 1);
            if (end != std::string::npos) {
                for (size_t k = i; k <= end; ++k) out[k] = ' ';
                i = end;
            }
        } else if (i + 7 < n && (out.compare(i, 7, "http://") == 0 || out.compare(i, 8, "https://") == 0)) {
            size_t end = i;
            while (end < n && !std::isspace(static_cast<unsigned char>(out[end])) && out[end] != '<' && out[end] != '>') ++end;
            for (size_t k = i; k < end; ++k) out[k] = ' ';
            i = end;
        }
    }
    return out;
}

inline int count_phrase_matches(const std::string& lower_text, const std::string& lower_phrase) {
    if (lower_phrase.empty() || lower_phrase.size() > lower_text.size()) return 0;
    int hits = 0;
    size_t pos = 0;
    while ((pos = lower_text.find(lower_phrase, pos)) != std::string::npos) {
        bool left_ok = (pos == 0) || !is_word_char(static_cast<unsigned char>(lower_text[pos - 1]));
        size_t end = pos + lower_phrase.size();
        bool right_ok = (end == lower_text.size()) || !is_word_char(static_cast<unsigned char>(lower_text[end]));
        if (left_ok && right_ok) {
            ++hits;
            pos = end;
        } else {
            ++pos;
        }
    }
    return hits;
}

inline int count_non_overlapping_lexicon(const std::string& lower_text, const std::vector<std::string>& phrases) {
    if (phrases.empty()) return 0;
    std::vector<std::pair<size_t, size_t>> spans;
    for (const auto& phrase : phrases) {
        if (phrase.empty() || phrase.size() > lower_text.size()) continue;
        size_t pos = 0;
        while ((pos = lower_text.find(phrase, pos)) != std::string::npos) {
            bool left_ok = (pos == 0) || !is_word_char(static_cast<unsigned char>(lower_text[pos - 1]));
            size_t end = pos + phrase.size();
            bool right_ok = (end == lower_text.size()) || !is_word_char(static_cast<unsigned char>(lower_text[end]));
            if (left_ok && right_ok) spans.emplace_back(pos, end);
            ++pos;
        }
    }
    if (spans.empty()) return 0;
    std::sort(spans.begin(), spans.end(), [](const auto& a, const auto& b) {
        if (a.first != b.first) return a.first < b.first;
        return (a.second - a.first) > (b.second - b.first);
    });
    int count = 0;
    size_t covered = 0;
    for (const auto& sp : spans) {
        if (sp.first >= covered) {
            ++count;
            covered = sp.second;
        }
    }
    return count;
}

// Parallel batch text polarity and term extraction.
inline Value text_polarity_batch(const Value& p) {
    const auto& docs = p.at("documents");
    require(docs.kind == Value::Array && docs.a.size() <= 100000, "documents must be an array of at most 100000 texts");
    std::vector<std::string> texts;
    texts.reserve(docs.a.size());
    for (const auto& d : docs.a) {
        require(d.kind == Value::String, "each document must be a string");
        texts.push_back(d.s);
    }
    auto read_terms = [&](const char* key) {
        std::vector<std::string> res;
        if (!p.has(key)) return res;
        const auto& arr = p.at(key);
        require(arr.kind == Value::Array && arr.a.size() <= 128, std::string(key) + " must be an array of at most 128 phrases");
        for (const auto& t : arr.a) {
            require(t.kind == Value::String && !t.s.empty(), "terms must be nonempty strings");
            res.push_back(to_lower_ascii(t.s));
        }
        return res;
    };
    const auto pos_terms = read_terms("positive_terms");
    const auto neg_terms = read_terms("negative_terms");
    const auto neutral_terms = read_terms("terms");

    static const std::unordered_set<std::string> kNegation = {
        "not", "no", "never", "neither", "nor", "without", "isn't", "wasn't", "didn't"
    };
    static const std::unordered_set<std::string> kForecast = {
        "expects", "expected", "expect", "forecast", "forecasts", "guidance",
        "outlook", "projected", "projects", "estimate", "estimates", "anticipates",
        "could", "would", "may", "will"
    };

    const size_t n = texts.size();
    struct DocFeat {
        int chars = 0, words = 0, pos = 0, neg = 0, negations = 0, forecasts = 0, term_hits = 0;
        double net_polarity = 0.0;
        std::vector<int> term_counts;
    };
    std::vector<DocFeat> results(n);

#ifdef _OPENMP
#pragma omp parallel for schedule(dynamic, 32)
#endif
    for (int i = 0; i < static_cast<int>(n); ++i) {
        DocFeat f;
        f.chars = static_cast<int>(texts[i].size());
        std::string masked = to_lower_ascii(mask_html_and_urls(texts[i]));
        // Tokenize words
        size_t pos = 0;
        while (pos < masked.size()) {
            while (pos < masked.size() && !std::isalpha(static_cast<unsigned char>(masked[pos]))) ++pos;
            if (pos >= masked.size()) break;
            size_t start = pos;
            while (pos < masked.size() && (std::isalpha(static_cast<unsigned char>(masked[pos])) || masked[pos] == '\'' || masked[pos] == '-')) ++pos;
            std::string word = masked.substr(start, pos - start);
            ++f.words;
            if (kNegation.count(word)) ++f.negations;
            if (kForecast.count(word)) ++f.forecasts;
        }
        f.pos = count_non_overlapping_lexicon(masked, pos_terms);
        f.neg = count_non_overlapping_lexicon(masked, neg_terms);
        f.net_polarity = static_cast<double>(f.pos - f.neg) / static_cast<double>(f.pos + f.neg + 1);
        f.term_counts.resize(neutral_terms.size(), 0);
        for (size_t j = 0; j < neutral_terms.size(); ++j) {
            int c = count_phrase_matches(masked, neutral_terms[j]);
            f.term_counts[j] = c;
            f.term_hits += c;
        }
        results[i] = std::move(f);
    }

    Value arr = Value::array();
    int total_pos = 0, total_neg = 0;
    for (const auto& f : results) {
        Value row = Value::object();
        row["character_count"] = f.chars;
        row["word_count"] = f.words;
        row["positive_hits"] = f.pos;
        row["negative_hits"] = f.neg;
        row["polarity_spread"] = f.pos - f.neg;
        row["net_polarity"] = f.net_polarity;
        row["negation_count"] = f.negations;
        row["forecast_count"] = f.forecasts;
        row["term_hits"] = f.term_hits;
        for (size_t j = 0; j < f.term_counts.size(); ++j)
            row["term_" + std::to_string(j) + "_count"] = f.term_counts[j];
        arr.a.push_back(row);
        total_pos += f.pos;
        total_neg += f.neg;
    }
    Value out = Value::object();
    out["documents"] = arr;
    out["document_count"] = static_cast<double>(n);
    out["total_positive_hits"] = total_pos;
    out["total_negative_hits"] = total_neg;
    out["aggregate_net_polarity"] = static_cast<double>(total_pos - total_neg) / static_cast<double>(total_pos + total_neg + 1);
    out["engine"] = "C++20 OpenMP";
    return out;
}

// Parallel raster NDVI and quality-mask summary.
inline Value raster_ndvi(const Value& p) {
    Vec red = vector(p.at("red"), "red", 1, 2000000);
    Vec nir = vector(p.at("nir"), "nir", red.size(), red.size());
    Vec mask;
    bool has_mask = p.has("valid_mask");
    if (has_mask) mask = vector(p.at("valid_mask"), "valid_mask", red.size(), red.size());
    const size_t n = red.size();
    Vec valid_vals;
    valid_vals.reserve(n);
    double sum = 0.0, sum_sq = 0.0;
    double mn = std::numeric_limits<double>::infinity(), mx = -std::numeric_limits<double>::infinity();
    size_t valid_count = 0, masked_count = 0;
    for (size_t i = 0; i < n; ++i) {
        if (has_mask && mask[i] <= 0.0) { ++masked_count; continue; }
        double denom = nir[i] + red[i];
        if (std::abs(denom) <= 1e-12) { ++masked_count; continue; }
        double ndvi = std::clamp((nir[i] - red[i]) / denom, -1.0, 1.0);
        valid_vals.push_back(ndvi);
        sum += ndvi;
        sum_sq += ndvi * ndvi;
        mn = std::min(mn, ndvi);
        mx = std::max(mx, ndvi);
        ++valid_count;
    }
    Value out = Value::object();
    out["pixel_count"] = static_cast<double>(n);
    out["valid_pixels"] = static_cast<double>(valid_count);
    out["masked_pixels"] = static_cast<double>(masked_count);
    out["valid_fraction"] = static_cast<double>(valid_count) / static_cast<double>(n);
    if (valid_count > 0) {
        double mu = sum / static_cast<double>(valid_count);
        double var = valid_count > 1 ? std::max(0.0, (sum_sq - sum * mu) / static_cast<double>(valid_count - 1)) : 0.0;
        std::sort(valid_vals.begin(), valid_vals.end());
        auto pct = [&](double q) {
            double idx = q * static_cast<double>(valid_vals.size() - 1);
            size_t lo = static_cast<size_t>(std::floor(idx));
            size_t hi = std::min(lo + 1, valid_vals.size() - 1);
            return valid_vals[lo] + (idx - lo) * (valid_vals[hi] - valid_vals[lo]);
        };
        out["mean"] = mu;
        out["std"] = std::sqrt(var);
        out["min"] = mn;
        out["p10"] = pct(0.10);
        out["median"] = pct(0.50);
        out["p90"] = pct(0.90);
        out["max"] = mx;
    } else {
        out["mean"] = Value(); out["std"] = Value(); out["min"] = Value();
        out["p10"] = Value(); out["median"] = Value(); out["p90"] = Value(); out["max"] = Value();
    }
    out["engine"] = "C++20";
    return out;
}

// Numeric rolling and return transforms over tabular series.
inline Value table_transform(const Value& p) {
    Vec values = vector(p.at("values"), "values", 2, 1000000);
    std::string op = string(p, "operation", "rolling_mean");
    int window = integer(p, "window", 5, 1, 100000);
    int lag = integer(p, "lag", 0, 0, 100000);
    const size_t n = values.size();
    Value out_vals = Value::array();
    out_vals.a.resize(n);

    if (op == "returns" || op == "log_returns") {
        bool is_log = (op == "log_returns");
        for (size_t i = 0; i < n; ++i) {
            if (i < static_cast<size_t>(window)) { out_vals.a[i] = Value(); continue; }
            double a = values[i - window], b = values[i];
            if (a <= 0.0 || (is_log && b <= 0.0)) { out_vals.a[i] = Value(); continue; }
            out_vals.a[i] = is_log ? Value(std::log(b / a)) : Value(b / a - 1.0);
        }
    } else if (op == "rolling_mean" || op == "rolling_sum" || op == "rolling_std" || op == "rolling_zscore") {
        for (size_t i = 0; i < n; ++i) {
            if (i < static_cast<size_t>(lag + window - 1)) { out_vals.a[i] = Value(); continue; }
            size_t end = i - lag + 1;
            size_t start = end - window;
            double s = 0.0, s2 = 0.0;
            for (size_t k = start; k < end; ++k) { s += values[k]; s2 += values[k] * values[k]; }
            double mu = s / window;
            if (op == "rolling_sum") out_vals.a[i] = Value(s);
            else if (op == "rolling_mean") out_vals.a[i] = Value(mu);
            else {
                double var = window > 1 ? std::max(0.0, (s2 - s * mu) / (window - 1)) : 0.0;
                double sd = std::sqrt(var);
                if (op == "rolling_std") out_vals.a[i] = Value(sd);
                else out_vals.a[i] = sd > 1e-14 ? Value((values[i] - mu) / sd) : Value(0.0);
            }
        }
    } else if (op == "rolling_min" || op == "rolling_max") {
        bool is_max = (op == "rolling_max");
        for (size_t i = 0; i < n; ++i) {
            if (i < static_cast<size_t>(lag + window - 1)) { out_vals.a[i] = Value(); continue; }
            size_t end = i - lag + 1;
            size_t start = end - window;
            double best = values[start];
            for (size_t k = start + 1; k < end; ++k) best = is_max ? std::max(best, values[k]) : std::min(best, values[k]);
            out_vals.a[i] = Value(best);
        }
    } else {
        throw std::invalid_argument("Unsupported table_transform operation: " + op);
    }
    Value res = Value::object();
    res["operation"] = op;
    res["window"] = window;
    res["lag"] = lag;
    res["values"] = out_vals;
    res["engine"] = "C++20";
    return res;
}

// Threshold and directional evidence evaluator for signal listeners.
inline Value evaluate_signal_rule(const Value& p) {
    double value = number(p, "value", 0.0);
    double pos_thresh = number(p, "positive_threshold", 0.35);
    double neg_thresh = number(p, "negative_threshold", -0.35);
    double evidence = number(p, "evidence_count", 1.0);
    double min_evidence = number(p, "min_evidence", 1.0);
    require(neg_thresh < pos_thresh, "negative_threshold must be strictly below positive_threshold");
    std::string signal = "neutral";
    bool triggered = false;
    double strength = 0.0;
    if (evidence >= min_evidence) {
        if (value >= pos_thresh) {
            signal = "positive";
            triggered = true;
            strength = value - pos_thresh;
        } else if (value <= neg_thresh) {
            signal = "negative";
            triggered = true;
            strength = neg_thresh - value;
        }
    }
    Value out = Value::object();
    out["signal"] = signal;
    out["triggered"] = triggered;
    out["value"] = value;
    out["evidence_count"] = evidence;
    out["min_evidence"] = min_evidence;
    out["positive_threshold"] = pos_thresh;
    out["negative_threshold"] = neg_thresh;
    out["excess_strength"] = strength;
    out["engine"] = "C++20";
    return out;
}

} // namespace ql_accel
