#pragma once
// Native C++20 Natural Language & Text Analytics Engine backed by
// Eigen 3.4 (TF-IDF, cosine similarity, NMF/SVD topic modeling, TextRank summarization)
// and OpenCV 4.12 (cv::kmeans document clustering).

#include <Eigen/Dense>
#include <opencv2/core.hpp>

#include <algorithm>
#include <cctype>
#include <cmath>
#include <map>
#include <numeric>
#include <random>
#include <regex>
#include <set>
#include <sstream>
#include <string>
#include <vector>

namespace ql_nlp {

static const std::set<std::string>& stopwords() {
    static const std::set<std::string> sw = {
        "a","an","and","are","as","at","be","by","for","from","has","have","he","in","is","it",
        "its","of","on","or","that","the","to","was","were","will","with","this","these","those",
        "but","not","they","their","we","our","you","your","can","could","would","should","about",
        "into","over","after","before","under","between","through","during","without","within"
    };
    return sw;
}

static std::vector<std::string> tokenize_doc(const std::string& text, bool remove_sw = true, size_t min_len = 2) {
    std::vector<std::string> toks;
    std::string cur;
    const auto& sw = stopwords();
    auto flush = [&]() {
        if (cur.size() >= min_len && (!remove_sw || !sw.count(cur))) toks.push_back(cur);
        cur.clear();
    };
    for (unsigned char c : text) {
        if (std::isalnum(c)) cur.push_back(static_cast<char>(std::tolower(c)));
        else flush();
    }
    flush();
    return toks;
}

static std::vector<std::string> parse_docs(const Value& p) {
    const auto& d = p.at("documents");
    require(d.kind == Value::Array && !d.a.empty(), "documents must be a non-empty array of strings");
    std::vector<std::string> docs;
    docs.reserve(d.a.size());
    for (const auto& item : d.a) {
        require(item.kind == Value::String, "Each document must be a string");
        docs.push_back(item.s);
    }
    return docs;
}

struct TfidfData {
    std::vector<std::string> vocab;
    Eigen::MatrixXd mat; // docs x vocab, L2-normalized rows
};

static TfidfData build_tfidf(const std::vector<std::string>& docs, int max_features) {
    std::vector<std::vector<std::string>> tokenized;
    std::map<std::string, int> df;
    for (const auto& doc : docs) {
        auto toks = tokenize_doc(doc, true, 2);
        std::set<std::string> uniq(toks.begin(), toks.end());
        for (const auto& t : uniq) df[t]++;
        tokenized.push_back(std::move(toks));
    }
    std::vector<std::pair<int, std::string>> ranked;
    ranked.reserve(df.size());
    for (const auto& [term, cnt] : df) ranked.emplace_back(cnt, term);
    std::sort(ranked.begin(), ranked.end(), [](const auto& a, const auto& b) {
        return a.first != b.first ? a.first > b.first : a.second < b.second;
    });
    size_t v_size = std::min(ranked.size(), static_cast<size_t>(std::max(1, max_features)));
    TfidfData out;
    out.vocab.reserve(v_size);
    std::map<std::string, Eigen::Index> v_idx;
    for (size_t i = 0; i < v_size; ++i) {
        v_idx[ranked[i].second] = static_cast<Eigen::Index>(i);
        out.vocab.push_back(ranked[i].second);
    }
    Eigen::Index n = static_cast<Eigen::Index>(docs.size());
    Eigen::Index m = static_cast<Eigen::Index>(v_size);
    out.mat = Eigen::MatrixXd::Zero(n, std::max<Eigen::Index>(1, m));
    if (m == 0) return out;
    for (Eigen::Index i = 0; i < n; ++i) {
        std::map<Eigen::Index, double> tf;
        for (const auto& tok : tokenized[static_cast<size_t>(i)]) {
            auto it = v_idx.find(tok);
            if (it != v_idx.end()) tf[it->second] += 1.0;
        }
        for (const auto& [col, cnt] : tf) {
            double idf = std::log((1.0 + static_cast<double>(n)) / (1.0 + static_cast<double>(df[out.vocab[static_cast<size_t>(col)]]))) + 1.0;
            out.mat(i, col) = (1.0 + std::log(cnt)) * idf;
        }
        double norm = out.mat.row(i).norm();
        if (norm > 1e-12) out.mat.row(i) /= norm;
    }
    return out;
}

static Value nlp_tfidf(const Value& p) {
    auto docs = parse_docs(p);
    int max_f = integer(p, "max_features", 200, 5, 2000);
    int top_k = integer(p, "top_k", 5, 1, 50);
    auto tf = build_tfidf(docs, max_f);
    Value top_terms = Value::array();
    for (Eigen::Index i = 0; i < tf.mat.rows(); ++i) {
        std::vector<std::pair<double, std::string>> pairs;
        for (size_t j = 0; j < tf.vocab.size(); ++j) {
            double w = tf.mat(i, static_cast<Eigen::Index>(j));
            if (w > 0.0) pairs.emplace_back(w, tf.vocab[j]);
        }
        std::sort(pairs.begin(), pairs.end(), [](const auto& a, const auto& b) { return a.first > b.first; });
        Value doc_top = Value::array();
        for (size_t k = 0; k < std::min<size_t>(pairs.size(), static_cast<size_t>(top_k)); ++k) {
            Value item = Value::object();
            item["term"] = pairs[k].second;
            item["weight"] = pairs[k].first;
            doc_top.a.push_back(std::move(item));
        }
        top_terms.a.push_back(std::move(doc_top));
    }
    Value vocab_v = Value::array();
    for (const auto& t : tf.vocab) vocab_v.a.emplace_back(t);
    Value z = Value::object();
    z["document_count"] = static_cast<int>(docs.size());
    z["vocabulary_size"] = static_cast<int>(tf.vocab.size());
    z["vocabulary"] = vocab_v;
    z["top_terms_per_doc"] = top_terms;
    z["engine"] = "C++20/Eigen";
    return z;
}

static Value nlp_similarity(const Value& p) {
    auto docs = parse_docs(p);
    auto tf = build_tfidf(docs, integer(p, "max_features", 300, 5, 2000));
    Eigen::MatrixXd sim = tf.mat * tf.mat.transpose();
    Value mat_v = Value::array();
    for (Eigen::Index i = 0; i < sim.rows(); ++i) {
        Value row = Value::array();
        for (Eigen::Index j = 0; j < sim.cols(); ++j) row.a.emplace_back(std::clamp(sim(i, j), 0.0, 1.0));
        mat_v.a.push_back(std::move(row));
    }
    Value z = Value::object();
    z["document_count"] = static_cast<int>(docs.size());
    z["similarity_matrix"] = mat_v;
    z["engine"] = "C++20/Eigen";
    return z;
}

static Value nlp_topic_model(const Value& p) {
    auto docs = parse_docs(p);
    int n_topics = integer(p, "n_topics", 3, 2, std::max(2, static_cast<int>(docs.size())));
    int top_w = integer(p, "top_words", 6, 2, 30);
    auto tf = build_tfidf(docs, integer(p, "max_features", 300, 5, 2000));
    Eigen::Index n = tf.mat.rows(), m = static_cast<Eigen::Index>(tf.vocab.size());
    require(m >= 2, "Corpus vocabulary too small for topic modeling");
    Eigen::Index k = std::min<Eigen::Index>(n_topics, std::min(n, m));
    std::mt19937_64 rng(42);
    std::uniform_real_distribution<double> u(0.05, 1.0);
    Eigen::MatrixXd W(n, k), H(k, m);
    for (Eigen::Index i = 0; i < n; ++i) for (Eigen::Index j = 0; j < k; ++j) W(i, j) = u(rng);
    for (Eigen::Index i = 0; i < k; ++i) for (Eigen::Index j = 0; j < m; ++j) H(i, j) = u(rng);
    // Multiplicative updates for NMF: V ~ W * H
    for (int it = 0; it < 60; ++it) {
        Eigen::MatrixXd num_h = W.transpose() * tf.mat;
        Eigen::MatrixXd den_h = (W.transpose() * W * H).array() + 1e-12;
        H = H.array() * (num_h.array() / den_h.array());
        Eigen::MatrixXd num_w = tf.mat * H.transpose();
        Eigen::MatrixXd den_w = (W * H * H.transpose()).array() + 1e-12;
        W = W.array() * (num_w.array() / den_w.array());
    }
    Value topics = Value::array();
    for (Eigen::Index t = 0; t < k; ++t) {
        std::vector<std::pair<double, std::string>> terms;
        for (Eigen::Index j = 0; j < m; ++j) terms.emplace_back(H(t, j), tf.vocab[static_cast<size_t>(j)]);
        std::sort(terms.begin(), terms.end(), [](const auto& a, const auto& b) { return a.first > b.first; });
        Value tw = Value::array();
        for (size_t i = 0; i < std::min<size_t>(terms.size(), static_cast<size_t>(top_w)); ++i) tw.a.emplace_back(terms[i].second);
        Value obj = Value::object();
        obj["topic"] = static_cast<int>(t);
        obj["top_words"] = tw;
        topics.a.push_back(std::move(obj));
    }
    Value doc_topics = Value::array();
    for (Eigen::Index i = 0; i < n; ++i) {
        Eigen::Index best = 0;
        W.row(i).maxCoeff(&best);
        doc_topics.a.emplace_back(static_cast<int>(best));
    }
    Value z = Value::object();
    z["n_topics"] = static_cast<int>(k);
    z["topics"] = topics;
    z["dominant_topic"] = doc_topics;
    z["engine"] = "C++20/Eigen-NMF";
    return z;
}

static Value nlp_cluster_docs(const Value& p) {
    auto docs = parse_docs(p);
    int k = integer(p, "n_clusters", 3, 2, std::max(2, static_cast<int>(docs.size())));
    auto tf = build_tfidf(docs, integer(p, "max_features", 300, 5, 2000));
    cv::Mat X(static_cast<int>(tf.mat.rows()), static_cast<int>(tf.mat.cols()), CV_32F);
    for (int i = 0; i < X.rows; ++i)
        for (int j = 0; j < X.cols; ++j)
            X.at<float>(i, j) = static_cast<float>(tf.mat(i, j));
    cv::Mat labels, centers;
    double inertia = cv::kmeans(X, k, labels, cv::TermCriteria(cv::TermCriteria::EPS + cv::TermCriteria::MAX_ITER, 100, 1e-4), 5, cv::KMEANS_PP_CENTERS, centers);
    Value lbl = Value::array();
    for (int i = 0; i < X.rows; ++i) lbl.a.emplace_back(labels.at<int>(i, 0));
    Value z = Value::object();
    z["n_clusters"] = k;
    z["labels"] = lbl;
    z["inertia"] = inertia;
    z["engine"] = "C++20/Eigen+OpenCV";
    return z;
}

static Value nlp_summarize(const Value& p) {
    std::string text = string(p, "text", "");
    require(!text.empty(), "text must be non-empty");
    int max_sent = integer(p, "max_sentences", 3, 1, 20);
    std::vector<std::string> sents;
    std::string cur;
    for (char c : text) {
        cur.push_back(c);
        if (c == '.' || c == '!' || c == '?') {
            auto s = cur;
            while (!s.empty() && std::isspace(static_cast<unsigned char>(s.front()))) s.erase(s.begin());
            if (s.size() > 5) sents.push_back(s);
            cur.clear();
        }
    }
    if (cur.size() > 5) sents.push_back(cur);
    if (sents.size() <= static_cast<size_t>(max_sent)) {
        Value z = Value::object();
        z["summary"] = text;
        z["sentence_count"] = static_cast<int>(sents.size());
        z["engine"] = "C++20/Eigen";
        return z;
    }
    auto tf = build_tfidf(sents, 300);
    Eigen::MatrixXd sim = tf.mat * tf.mat.transpose();
    sim.diagonal().setZero();
    Eigen::VectorXd scores = sim.rowwise().sum();
    std::vector<size_t> idx(sents.size());
    std::iota(idx.begin(), idx.end(), 0);
    std::sort(idx.begin(), idx.end(), [&](size_t a, size_t b) { return scores[static_cast<Eigen::Index>(a)] > scores[static_cast<Eigen::Index>(b)]; });
    idx.resize(static_cast<size_t>(max_sent));
    std::sort(idx.begin(), idx.end());
    std::ostringstream out;
    for (size_t i = 0; i < idx.size(); ++i) {
        if (i) out << " ";
        out << sents[idx[i]];
    }
    Value z = Value::object();
    z["summary"] = out.str();
    z["sentence_count"] = static_cast<int>(sents.size());
    z["selected_sentences"] = static_cast<int>(idx.size());
    z["engine"] = "C++20/Eigen-TextRank";
    return z;
}

static Value nlp_extract_entities(const Value& p) {
    std::string text = string(p, "text", "");
    auto find_all = [&](const std::string& pat) {
        std::regex re(pat);
        Value arr = Value::array();
        for (std::sregex_iterator it(text.begin(), text.end(), re), end; it != end; ++it) {
            arr.a.emplace_back(it->str());
        }
        return arr;
    };
    Value z = Value::object();
    z["numbers"] = find_all(R"([-+]?\d+(?:,\d{3})*(?:\.\d+)?%?)");
    z["currencies"] = find_all(R"(\$\d+(?:,\d{3})*(?:\.\d+)?[BMKbmk]?)");
    z["dates"] = find_all(R"(\b\d{4}-\d{2}-\d{2}\b|\b\d{1,2}/\d{1,2}/\d{2,4}\b)");
    z["urls"] = find_all(R"(https?://[^\s]+)");
    z["emails"] = find_all(R"([A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,})");
    z["engine"] = "C++20/Regex";
    return z;
}

static Value nlp_compute(const Value& p) {
    std::string op = string(p, "operation", "tfidf");
    if (op == "tfidf") return nlp_tfidf(p);
    if (op == "similarity") return nlp_similarity(p);
    if (op == "topic_model") return nlp_topic_model(p);
    if (op == "cluster") return nlp_cluster_docs(p);
    if (op == "summarize") return nlp_summarize(p);
    if (op == "extract_entities") return nlp_extract_entities(p);
    throw std::invalid_argument("Unknown nlp_compute operation: " + op);
}

} // namespace ql_nlp
