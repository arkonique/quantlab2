#pragma once
// Native C++20 Machine Learning & AI Engine backed by:
// - OpenCV 4.12 cv::ml (RTrees, SVM, ANN_MLP, Boost, DTrees, KNearest, NormalBayesClassifier, EM/GMM, kmeans)
// - Microsoft LightGBM 4.7 C++ API (dynamically loaded lib_lightgbm.dll)
// - Eigen 3.4 (PCA/SVD, Ridge/Lasso/ElasticNet/Logistic Regression, DBSCAN, Mahalanobis Anomaly Detection)
// - Microsoft ONNX Runtime 1.32 C++ API (dynamically loaded onnxruntime.dll)

#include <Eigen/Dense>
#include <opencv2/core.hpp>
#include <opencv2/ml.hpp>
#include <LightGBM/c_api.h>
#include <onnxruntime_c_api.h>

#include <algorithm>
#include <cmath>
#include <cstdint>
#include <filesystem>
#include <fstream>
#include <map>
#include <numeric>
#include <random>
#include <set>
#include <sstream>
#include <string>
#include <vector>

namespace ql_ml {

static cv::Mat to_cv_mat_f32(const Value& v, const std::string& name) {
    require(v.kind == Value::Array && !v.a.empty(), name + " must be a non-empty 2D array");
    int rows = static_cast<int>(v.a.size());
    int cols = 0;
    for (const auto& row : v.a) {
        require(row.kind == Value::Array && !row.a.empty(), name + " rows must be arrays");
        if (cols == 0) cols = static_cast<int>(row.a.size());
        require(static_cast<int>(row.a.size()) == cols, name + " must be rectangular");
    }
    cv::Mat M(rows, cols, CV_32F);
    for (int i = 0; i < rows; ++i) {
        for (int j = 0; j < cols; ++j) {
            const auto& cell = v.a[static_cast<size_t>(i)].a[static_cast<size_t>(j)];
            require(cell.kind == Value::Number && std::isfinite(cell.n), name + " requires finite numbers");
            M.at<float>(i, j) = static_cast<float>(cell.n);
        }
    }
    return M;
}

static Eigen::MatrixXd to_eigen_mat_d(const Value& v, const std::string& name) {
    require(v.kind == Value::Array && !v.a.empty(), name + " must be a non-empty 2D array");
    Eigen::Index rows = static_cast<Eigen::Index>(v.a.size());
    Eigen::Index cols = static_cast<Eigen::Index>(v.a[0].a.size());
    require(cols > 0, name + " must have at least 1 feature");
    Eigen::MatrixXd M(rows, cols);
    for (Eigen::Index i = 0; i < rows; ++i) {
        require(v.a[static_cast<size_t>(i)].kind == Value::Array &&
                static_cast<Eigen::Index>(v.a[static_cast<size_t>(i)].a.size()) == cols,
                name + " must be rectangular");
        for (Eigen::Index j = 0; j < cols; ++j) {
            const auto& cell = v.a[static_cast<size_t>(i)].a[static_cast<size_t>(j)];
            require(cell.kind == Value::Number && std::isfinite(cell.n), name + " requires finite numbers");
            M(i, j) = cell.n;
        }
    }
    return M;
}

static Value eval_metrics_impl(const Vec& y_true, const Vec& y_pred, const std::string& task) {
    require(y_true.size() == y_pred.size() && !y_true.empty(), "y_true and y_pred must have equal non-empty lengths");
    Value z = Value::object();
    size_t n = y_true.size();
    z["observations"] = static_cast<int>(n);
    z["task"] = task;
    if (task == "classification") {
        std::set<int> cls_set;
        for (double v : y_true) cls_set.insert(static_cast<int>(std::llround(v)));
        for (double v : y_pred) cls_set.insert(static_cast<int>(std::llround(v)));
        std::vector<int> classes(cls_set.begin(), cls_set.end());
        std::map<int, size_t> cidx;
        for (size_t i = 0; i < classes.size(); ++i) cidx[classes[i]] = i;
        size_t k = classes.size();
        std::vector<std::vector<int>> cm(k, std::vector<int>(k, 0));
        int correct = 0;
        for (size_t i = 0; i < n; ++i) {
            int yt = static_cast<int>(std::llround(y_true[i]));
            int yp = static_cast<int>(std::llround(y_pred[i]));
            cm[cidx[yt]][cidx[yp]] += 1;
            if (yt == yp) ++correct;
        }
        double macro_p = 0.0, macro_r = 0.0, macro_f1 = 0.0;
        for (size_t c = 0; c < k; ++c) {
            int tp = cm[c][c], fp = 0, fn = 0;
            for (size_t j = 0; j < k; ++j) {
                if (j != c) { fp += cm[j][c]; fn += cm[c][j]; }
            }
            double pr = (tp + fp) > 0 ? static_cast<double>(tp) / (tp + fp) : 0.0;
            double rc = (tp + fn) > 0 ? static_cast<double>(tp) / (tp + fn) : 0.0;
            double f1 = (pr + rc) > 0 ? (2.0 * pr * rc / (pr + rc)) : 0.0;
            macro_p += pr; macro_r += rc; macro_f1 += f1;
        }
        Value cm_v = Value::array();
        for (const auto& row : cm) {
            Value rv = Value::array();
            for (int v : row) rv.a.emplace_back(v);
            cm_v.a.push_back(std::move(rv));
        }
        Value cls_v = Value::array();
        for (int c : classes) cls_v.a.emplace_back(c);
        z["accuracy"] = static_cast<double>(correct) / static_cast<double>(n);
        z["macro_precision"] = macro_p / static_cast<double>(std::max<size_t>(1, k));
        z["macro_recall"] = macro_r / static_cast<double>(std::max<size_t>(1, k));
        z["macro_f1"] = macro_f1 / static_cast<double>(std::max<size_t>(1, k));
        z["classes"] = cls_v;
        z["confusion_matrix"] = cm_v;
    } else {
        double y_mean = mean(y_true);
        double sse = 0.0, sae = 0.0, tss = 0.0, max_err = 0.0;
        for (size_t i = 0; i < n; ++i) {
            double e = y_true[i] - y_pred[i];
            sse += e * e;
            sae += std::abs(e);
            max_err = std::max(max_err, std::abs(e));
            tss += (y_true[i] - y_mean) * (y_true[i] - y_mean);
        }
        z["mse"] = sse / static_cast<double>(n);
        z["rmse"] = std::sqrt(sse / static_cast<double>(n));
        z["mae"] = sae / static_cast<double>(n);
        z["max_error"] = max_err;
        z["r2"] = (tss > 1e-24) ? (1.0 - sse / tss) : 0.0;
    }
    return z;
}

#ifdef _WIN32
static std::wstring exe_directory_w() {
    wchar_t buf[MAX_PATH] = {};
    DWORD len = GetModuleFileNameW(nullptr, buf, MAX_PATH);
    std::wstring path(buf, len);
    auto pos = path.find_last_of(L"\\/");
    return pos == std::wstring::npos ? L"." : path.substr(0, pos);
}

static HMODULE load_runtime_dll(const wchar_t* dll_name) {
    if (HMODULE h = LoadLibraryW(dll_name)) return h;
    std::wstring beside = exe_directory_w() + L"\\" + dll_name;
    if (HMODULE h = LoadLibraryW(beside.c_str())) return h;
    std::wstring deps = exe_directory_w() + L"\\cpp-deps\\lightgbm\\" + dll_name;
    if (HMODULE h = LoadLibraryW(deps.c_str())) return h;
    return nullptr;
}

struct LightGBMApi {
    HMODULE mod = nullptr;
    decltype(&LGBM_DatasetCreateFromMat) DatasetCreateFromMat = nullptr;
    decltype(&LGBM_DatasetSetField) DatasetSetField = nullptr;
    decltype(&LGBM_DatasetFree) DatasetFree = nullptr;
    decltype(&LGBM_BoosterCreate) BoosterCreate = nullptr;
    decltype(&LGBM_BoosterUpdateOneIter) BoosterUpdateOneIter = nullptr;
    decltype(&LGBM_BoosterPredictForMat) BoosterPredictForMat = nullptr;
    decltype(&LGBM_BoosterFeatureImportance) BoosterFeatureImportance = nullptr;
    decltype(&LGBM_BoosterSaveModel) BoosterSaveModel = nullptr;
    decltype(&LGBM_BoosterCreateFromModelfile) BoosterCreateFromModelfile = nullptr;
    decltype(&LGBM_BoosterFree) BoosterFree = nullptr;
    decltype(&LGBM_GetLastError) GetLastError = nullptr;

    bool load() {
        if (mod) return true;
        mod = load_runtime_dll(L"lib_lightgbm.dll");
        if (!mod) return false;
        auto sym = [&](const char* name) { return GetProcAddress(mod, name); };
        DatasetCreateFromMat = reinterpret_cast<decltype(DatasetCreateFromMat)>(sym("LGBM_DatasetCreateFromMat"));
        DatasetSetField = reinterpret_cast<decltype(DatasetSetField)>(sym("LGBM_DatasetSetField"));
        DatasetFree = reinterpret_cast<decltype(DatasetFree)>(sym("LGBM_DatasetFree"));
        BoosterCreate = reinterpret_cast<decltype(BoosterCreate)>(sym("LGBM_BoosterCreate"));
        BoosterUpdateOneIter = reinterpret_cast<decltype(BoosterUpdateOneIter)>(sym("LGBM_BoosterUpdateOneIter"));
        BoosterPredictForMat = reinterpret_cast<decltype(BoosterPredictForMat)>(sym("LGBM_BoosterPredictForMat"));
        BoosterFeatureImportance = reinterpret_cast<decltype(BoosterFeatureImportance)>(sym("LGBM_BoosterFeatureImportance"));
        BoosterSaveModel = reinterpret_cast<decltype(BoosterSaveModel)>(sym("LGBM_BoosterSaveModel"));
        BoosterCreateFromModelfile = reinterpret_cast<decltype(BoosterCreateFromModelfile)>(sym("LGBM_BoosterCreateFromModelfile"));
        BoosterFree = reinterpret_cast<decltype(BoosterFree)>(sym("LGBM_BoosterFree"));
        GetLastError = reinterpret_cast<decltype(GetLastError)>(sym("LGBM_GetLastError"));
        return DatasetCreateFromMat && DatasetSetField && DatasetFree && BoosterCreate &&
               BoosterUpdateOneIter && BoosterPredictForMat && BoosterFree;
    }
};

static LightGBMApi& lgbm_api() {
    static LightGBMApi api;
    return api;
}
#endif

static Value train_lightgbm(const Value& p, const std::string& task, const std::string& model_path) {
#ifndef _WIN32
    throw std::runtime_error("LightGBM runtime loader is configured for Windows x64");
#else
    auto& api = lgbm_api();
    require(api.load(), "lib_lightgbm.dll not found; run QuantLab2 installer or scripts/fetch-cpp-deps.ps1");
    Eigen::MatrixXd X = to_eigen_mat_d(p.at("X"), "X");
    Vec y_vec = vector(p.at("y"), "y", 4);
    require(static_cast<size_t>(X.rows()) == y_vec.size(), "X and y lengths must match");
    int n_rows = static_cast<int>(X.rows());
    int n_cols = static_cast<int>(X.cols());
    std::vector<double> flat_x(static_cast<size_t>(n_rows) * static_cast<size_t>(n_cols));
    for (int i = 0; i < n_rows; ++i)
        for (int j = 0; j < n_cols; ++j)
            flat_x[static_cast<size_t>(i) * n_cols + j] = X(i, j);
    std::vector<float> label_f(static_cast<size_t>(n_rows));
    std::set<int> cls;
    for (int i = 0; i < n_rows; ++i) {
        label_f[static_cast<size_t>(i)] = static_cast<float>(y_vec[static_cast<size_t>(i)]);
        if (task == "classification") cls.insert(static_cast<int>(std::llround(y_vec[static_cast<size_t>(i)])));
    }
    int n_est = integer(p, "n_estimators", 80, 5, 2000);
    int max_depth = integer(p, "max_depth", 6, -1, 32);
    int num_leaves = integer(p, "num_leaves", 31, 4, 255);
    double lr = number(p, "learning_rate", 0.08);
    int min_child = integer(p, "min_data_in_leaf", std::max(2, n_rows / 20), 1, 500);

    std::ostringstream params;
    if (task == "classification") {
        if (cls.size() <= 2) params << "objective=binary ";
        else params << "objective=multiclass num_class=" << cls.size() << " ";
    } else {
        params << "objective=regression ";
    }
    params << "learning_rate=" << lr << " num_leaves=" << num_leaves
           << " max_depth=" << max_depth << " min_data_in_leaf=" << min_child
           << " verbose=-1 force_col_wise=true num_threads=2";
    std::string param_str = params.str();

    DatasetHandle ds = nullptr;
    int rc = api.DatasetCreateFromMat(flat_x.data(), C_API_DTYPE_FLOAT64, n_rows, n_cols, 1, param_str.c_str(), nullptr, &ds);
    require(rc == 0, std::string("LightGBM DatasetCreate failed: ") + (api.GetLastError ? api.GetLastError() : "unknown"));
    rc = api.DatasetSetField(ds, "label", label_f.data(), n_rows, C_API_DTYPE_FLOAT32);
    if (rc != 0) { api.DatasetFree(ds); throw std::runtime_error("LightGBM label setup failed"); }

    BoosterHandle booster = nullptr;
    rc = api.BoosterCreate(ds, param_str.c_str(), &booster);
    if (rc != 0) { api.DatasetFree(ds); throw std::runtime_error("LightGBM BoosterCreate failed"); }

    int finished = 0;
    for (int it = 0; it < n_est; ++it) {
        if (api.BoosterUpdateOneIter(booster, &finished) != 0 || finished) break;
    }

    int num_class_out = (task == "classification" && cls.size() > 2) ? static_cast<int>(cls.size()) : 1;
    std::vector<double> raw_pred(static_cast<size_t>(n_rows) * static_cast<size_t>(num_class_out), 0.0);
    int64_t out_len = 0;
    api.BoosterPredictForMat(booster, flat_x.data(), C_API_DTYPE_FLOAT64, n_rows, n_cols, 1,
                             C_API_PREDICT_NORMAL, 0, -1, "", &out_len, raw_pred.data());

    Vec preds(static_cast<size_t>(n_rows));
    if (task == "classification") {
        if (num_class_out == 1) {
            for (int i = 0; i < n_rows; ++i) preds[static_cast<size_t>(i)] = raw_pred[static_cast<size_t>(i)] >= 0.5 ? 1.0 : 0.0;
        } else {
            for (int i = 0; i < n_rows; ++i) {
                int best_c = 0;
                double best_p = -1.0;
                for (int c = 0; c < num_class_out; ++c) {
                    double pv = raw_pred[static_cast<size_t>(i) * num_class_out + c];
                    if (pv > best_p) { best_p = pv; best_c = c; }
                }
                preds[static_cast<size_t>(i)] = static_cast<double>(best_c);
            }
        }
    } else {
        preds = raw_pred;
    }

    std::vector<double> imp(static_cast<size_t>(n_cols), 0.0);
    if (api.BoosterFeatureImportance) {
        api.BoosterFeatureImportance(booster, 0, C_API_FEATURE_IMPORTANCE_GAIN, imp.data());
    }
    if (!model_path.empty() && api.BoosterSaveModel) {
        std::filesystem::create_directories(std::filesystem::path(model_path).parent_path());
        api.BoosterSaveModel(booster, 0, -1, C_API_FEATURE_IMPORTANCE_GAIN, model_path.c_str());
    }
    api.BoosterFree(booster);
    api.DatasetFree(ds);

    Value z = Value::object();
    z["algorithm"] = task == "classification" ? "lightgbm_classifier" : "lightgbm_regressor";
    z["task"] = task;
    z["predictions"] = preds;
    z["feature_importance"] = imp;
    z["metrics"] = eval_metrics_impl(y_vec, preds, task);
    if (!model_path.empty()) z["model_path"] = model_path;
    z["engine"] = "C++20/LightGBM-4.7";
    return z;
#endif
}

static Value predict_lightgbm(const Value& p) {
#ifndef _WIN32
    throw std::runtime_error("LightGBM runtime loader is configured for Windows x64");
#else
    auto& api = lgbm_api();
    require(api.load(), "lib_lightgbm.dll not found");
    std::string model_path = string(p, "model_path", "");
    require(!model_path.empty() && std::filesystem::exists(model_path), "model_path does not exist");
    Eigen::MatrixXd X = to_eigen_mat_d(p.at("X"), "X");
    int n_rows = static_cast<int>(X.rows()), n_cols = static_cast<int>(X.cols());
    std::vector<double> flat_x(static_cast<size_t>(n_rows) * static_cast<size_t>(n_cols));
    for (int i = 0; i < n_rows; ++i)
        for (int j = 0; j < n_cols; ++j)
            flat_x[static_cast<size_t>(i) * n_cols + j] = X(i, j);
    int n_iters = 0;
    BoosterHandle booster = nullptr;
    require(api.BoosterCreateFromModelfile(model_path.c_str(), &n_iters, &booster) == 0, "Failed to load LightGBM model");
    std::string task = string(p, "task", "regression");
    int num_classes = integer(p, "num_classes", 1, 1, 100);
    std::vector<double> out(static_cast<size_t>(n_rows) * static_cast<size_t>(num_classes), 0.0);
    int64_t out_len = 0;
    api.BoosterPredictForMat(booster, flat_x.data(), C_API_DTYPE_FLOAT64, n_rows, n_cols, 1,
                             C_API_PREDICT_NORMAL, 0, -1, "", &out_len, out.data());
    api.BoosterFree(booster);
    Vec preds(static_cast<size_t>(n_rows));
    if (task == "classification") {
        if (num_classes <= 2) {
            for (int i = 0; i < n_rows; ++i) preds[static_cast<size_t>(i)] = out[static_cast<size_t>(i)] >= 0.5 ? 1.0 : 0.0;
        } else {
            for (int i = 0; i < n_rows; ++i) {
                int best_c = 0; double best_v = -1.0;
                for (int c = 0; c < num_classes; ++c) {
                    if (out[static_cast<size_t>(i) * num_classes + c] > best_v) {
                        best_v = out[static_cast<size_t>(i) * num_classes + c];
                        best_c = c;
                    }
                }
                preds[static_cast<size_t>(i)] = static_cast<double>(best_c);
            }
        }
    } else {
        preds.assign(out.begin(), out.begin() + n_rows);
    }
    Value z = Value::object();
    z["predictions"] = preds;
    z["engine"] = "C++20/LightGBM-4.7";
    return z;
#endif
}

static Value ml_train(const Value& p) {
    std::string algo = string(p, "algorithm", "random_forest_regressor");
    std::string task = string(p, "task",
                              (algo.find("classifier") != std::string::npos || algo == "naive_bayes" || algo == "logistic_regression")
                                  ? "classification" : "regression");
    std::string model_path = string(p, "model_path", "");

    if (algo == "lightgbm_regressor" || algo == "lightgbm_classifier" || algo == "gradient_boosting") {
        return train_lightgbm(p, task, model_path);
    }

    if (algo == "ridge_regression" || algo == "lasso_regression" || algo == "elastic_net") {
        Eigen::MatrixXd Xraw = to_eigen_mat_d(p.at("X"), "X");
        Vec yv = vector(p.at("y"), "y", 4);
        require(static_cast<size_t>(Xraw.rows()) == yv.size(), "X and y lengths must match");
        Eigen::VectorXd y(Xraw.rows());
        for (Eigen::Index i = 0; i < Xraw.rows(); ++i) y[i] = yv[static_cast<size_t>(i)];
        double alpha = number(p, "alpha", 1.0);
        double l1_ratio = (algo == "lasso_regression") ? 1.0 : (algo == "ridge_regression" ? 0.0 : number(p, "l1_ratio", 0.5));
        Eigen::RowVectorXd mu_x = Xraw.colwise().mean();
        double mu_y = y.mean();
        Eigen::MatrixXd Xc = Xraw.rowwise() - mu_x;
        Eigen::VectorXd yc = y.array() - mu_y;
        Eigen::Index k = Xc.cols();
        Eigen::VectorXd w = Eigen::VectorXd::Zero(k);
        if (l1_ratio <= 1e-12) {
            w = (Xc.transpose() * Xc + alpha * Eigen::MatrixXd::Identity(k, k)).ldlt().solve(Xc.transpose() * yc);
        } else {
            double l1 = alpha * l1_ratio * static_cast<double>(Xc.rows());
            double l2 = alpha * (1.0 - l1_ratio) * static_cast<double>(Xc.rows());
            Eigen::VectorXd col_norm2 = Xc.colwise().squaredNorm();
            for (int iter = 0; iter < 500; ++iter) {
                double max_diff = 0.0;
                for (Eigen::Index j = 0; j < k; ++j) {
                    double old = w[j];
                    Eigen::VectorXd r = yc - Xc * w + Xc.col(j) * old;
                    double rho = Xc.col(j).dot(r);
                    double denom = col_norm2[j] + l2;
                    if (denom > 1e-15) {
                        if (rho > l1) w[j] = (rho - l1) / denom;
                        else if (rho < -l1) w[j] = (rho + l1) / denom;
                        else w[j] = 0.0;
                    }
                    max_diff = std::max(max_diff, std::abs(w[j] - old));
                }
                if (max_diff < 1e-8) break;
            }
        }
        double intercept = mu_y - mu_x.dot(w);
        Eigen::VectorXd pred = (Xraw * w).array() + intercept;
        Vec preds(pred.data(), pred.data() + pred.size());
        Value z = Value::object();
        z["algorithm"] = algo;
        z["task"] = "regression";
        z["coefficients"] = Vec(w.data(), w.data() + w.size());
        z["intercept"] = intercept;
        z["predictions"] = preds;
        z["metrics"] = eval_metrics_impl(yv, preds, "regression");
        z["engine"] = "C++20/Eigen";
        return z;
    }

    if (algo == "logistic_regression") {
        Eigen::MatrixXd Xraw = to_eigen_mat_d(p.at("X"), "X");
        Vec yv = vector(p.at("y"), "y", 4);
        require(static_cast<size_t>(Xraw.rows()) == yv.size(), "X and y lengths must match");
        Eigen::Index n = Xraw.rows(), k = Xraw.cols();
        Eigen::MatrixXd X(n, k + 1);
        X.col(0).setOnes();
        X.rightCols(k) = Xraw;
        Eigen::VectorXd y(n);
        for (Eigen::Index i = 0; i < n; ++i) y[i] = yv[static_cast<size_t>(i)] > 0.5 ? 1.0 : 0.0;
        double reg = number(p, "alpha", 1.0);
        Eigen::VectorXd w = Eigen::VectorXd::Zero(k + 1);
        for (int it = 0; it < 50; ++it) {
            Eigen::VectorXd z = (X * w).array().max(-30.0).min(30.0);
            Eigen::VectorXd prob = 1.0 / (1.0 + (-z.array()).exp());
            Eigen::VectorXd W = (prob.array() * (1.0 - prob.array())).max(1e-6);
            Eigen::VectorXd grad = X.transpose() * (prob - y) + reg * w;
            grad[0] -= reg * w[0];
            Eigen::MatrixXd H = X.transpose() * W.asDiagonal() * X + reg * Eigen::MatrixXd::Identity(k + 1, k + 1);
            H(0, 0) -= reg;
            Eigen::VectorXd step = H.ldlt().solve(grad);
            w -= step;
            if (step.norm() < 1e-7) break;
        }
        Eigen::VectorXd prob = 1.0 / (1.0 + (-(X * w).array()).exp());
        Vec preds(static_cast<size_t>(n)), probs(static_cast<size_t>(n));
        for (Eigen::Index i = 0; i < n; ++i) {
            probs[static_cast<size_t>(i)] = prob[i];
            preds[static_cast<size_t>(i)] = prob[i] >= 0.5 ? 1.0 : 0.0;
        }
        Value z = Value::object();
        z["algorithm"] = "logistic_regression";
        z["task"] = "classification";
        z["intercept"] = w[0];
        z["coefficients"] = Vec(w.data() + 1, w.data() + k + 1);
        z["probabilities"] = probs;
        z["predictions"] = preds;
        z["metrics"] = eval_metrics_impl(yv, preds, "classification");
        z["engine"] = "C++20/Eigen";
        return z;
    }

    // OpenCV 4.12 cv::ml algorithms
    cv::Mat X = to_cv_mat_f32(p.at("X"), "X");
    Vec yv = vector(p.at("y"), "y", 4);
    require(static_cast<size_t>(X.rows) == yv.size(), "X and y lengths must match");
    bool is_cls = (task == "classification");
    cv::Mat y_mat(X.rows, 1, is_cls ? CV_32S : CV_32F);
    for (int i = 0; i < X.rows; ++i) {
        if (is_cls) y_mat.at<int>(i, 0) = static_cast<int>(std::llround(yv[static_cast<size_t>(i)]));
        else y_mat.at<float>(i, 0) = static_cast<float>(yv[static_cast<size_t>(i)]);
    }
    auto tdata = cv::ml::TrainData::create(X, cv::ml::ROW_SAMPLE, y_mat);
    Vec preds(static_cast<size_t>(X.rows), 0.0);
    Vec var_imp;

    if (algo == "random_forest_regressor" || algo == "random_forest_classifier" || algo == "random_forest") {
        auto rf = cv::ml::RTrees::create();
        rf->setMaxDepth(integer(p, "max_depth", 10, 1, 30));
        rf->setMinSampleCount(integer(p, "min_samples_split", 2, 1, 200));
        rf->setCalculateVarImportance(true);
        int n_trees = integer(p, "n_estimators", 100, 5, 1000);
        rf->setTermCriteria(cv::TermCriteria(cv::TermCriteria::MAX_ITER, n_trees, 1e-4));
        rf->train(tdata);
        cv::Mat out;
        rf->predict(X, out);
        for (int i = 0; i < X.rows; ++i) preds[static_cast<size_t>(i)] = static_cast<double>(out.at<float>(i, 0));
        cv::Mat imp = rf->getVarImportance();
        if (!imp.empty()) {
            for (int j = 0; j < imp.cols; ++j) var_imp.push_back(static_cast<double>(imp.at<float>(0, j)));
        }
        if (!model_path.empty()) {
            std::filesystem::create_directories(std::filesystem::path(model_path).parent_path());
            rf->save(model_path);
        }
    } else if (algo == "decision_tree_regressor" || algo == "decision_tree_classifier" || algo == "decision_tree") {
        auto dt = cv::ml::DTrees::create();
        dt->setMaxDepth(integer(p, "max_depth", 8, 1, 30));
        dt->setMinSampleCount(integer(p, "min_samples_split", 2, 1, 200));
        dt->setCVFolds(0);
        dt->train(tdata);
        cv::Mat out;
        dt->predict(X, out);
        for (int i = 0; i < X.rows; ++i) preds[static_cast<size_t>(i)] = static_cast<double>(out.at<float>(i, 0));
        if (!model_path.empty()) {
            std::filesystem::create_directories(std::filesystem::path(model_path).parent_path());
            dt->save(model_path);
        }
    } else if (algo == "svm_regressor" || algo == "svm_classifier" || algo == "svm") {
        auto svm = cv::ml::SVM::create();
        svm->setType(is_cls ? cv::ml::SVM::C_SVC : cv::ml::SVM::EPS_SVR);
        std::string kernel = string(p, "kernel", "rbf");
        if (kernel == "linear") svm->setKernel(cv::ml::SVM::LINEAR);
        else if (kernel == "poly") svm->setKernel(cv::ml::SVM::POLY);
        else if (kernel == "sigmoid") svm->setKernel(cv::ml::SVM::SIGMOID);
        else svm->setKernel(cv::ml::SVM::RBF);
        svm->setC(number(p, "C", 1.0));
        svm->setGamma(number(p, "gamma", 1.0 / std::max(1, X.cols)));
        if (!is_cls) svm->setP(number(p, "epsilon", 0.1));
        svm->setTermCriteria(cv::TermCriteria(cv::TermCriteria::MAX_ITER + cv::TermCriteria::EPS, 2000, 1e-6));
        svm->train(tdata);
        cv::Mat out;
        svm->predict(X, out);
        for (int i = 0; i < X.rows; ++i) preds[static_cast<size_t>(i)] = static_cast<double>(out.at<float>(i, 0));
        if (!model_path.empty()) {
            std::filesystem::create_directories(std::filesystem::path(model_path).parent_path());
            svm->save(model_path);
        }
    } else if (algo == "knn_regressor" || algo == "knn_classifier" || algo == "knn") {
        auto knn = cv::ml::KNearest::create();
        int k = integer(p, "n_neighbors", 5, 1, std::max(1, X.rows - 1));
        knn->setDefaultK(k);
        knn->setIsClassifier(is_cls);
        knn->train(tdata);
        cv::Mat out;
        knn->findNearest(X, k, out);
        for (int i = 0; i < X.rows; ++i) preds[static_cast<size_t>(i)] = static_cast<double>(out.at<float>(i, 0));
        if (!model_path.empty()) {
            std::filesystem::create_directories(std::filesystem::path(model_path).parent_path());
            knn->save(model_path);
        }
    } else if (algo == "naive_bayes") {
        auto nb = cv::ml::NormalBayesClassifier::create();
        nb->train(tdata);
        cv::Mat out;
        nb->predict(X, out);
        for (int i = 0; i < X.rows; ++i) preds[static_cast<size_t>(i)] = static_cast<double>(out.at<int>(i, 0));
        if (!model_path.empty()) {
            std::filesystem::create_directories(std::filesystem::path(model_path).parent_path());
            nb->save(model_path);
        }
    } else if (algo == "boost_classifier" || algo == "adaboost") {
        auto boost = cv::ml::Boost::create();
        boost->setBoostType(cv::ml::Boost::REAL);
        boost->setWeakCount(integer(p, "n_estimators", 50, 5, 500));
        boost->setMaxDepth(integer(p, "max_depth", 3, 1, 10));
        boost->train(tdata);
        cv::Mat out;
        boost->predict(X, out);
        for (int i = 0; i < X.rows; ++i) preds[static_cast<size_t>(i)] = static_cast<double>(out.at<float>(i, 0));
        if (!model_path.empty()) {
            std::filesystem::create_directories(std::filesystem::path(model_path).parent_path());
            boost->save(model_path);
        }
    } else if (algo == "mlp_regressor" || algo == "mlp_classifier" || algo == "mlp") {
        auto mlp = cv::ml::ANN_MLP::create();
        int hidden = integer(p, "hidden_units", 32, 4, 256);
        std::set<int> classes;
        int out_dim = 1;
        if (is_cls) {
            for (double v : yv) classes.insert(static_cast<int>(std::llround(v)));
            out_dim = std::max(2, static_cast<int>(classes.size()));
        }
        cv::Mat layers = (cv::Mat_<int>(3, 1) << X.cols, hidden, out_dim);
        mlp->setLayerSizes(layers);
        mlp->setActivationFunction(cv::ml::ANN_MLP::SIGMOID_SYM, 1.0, 1.0);
        mlp->setTrainMethod(cv::ml::ANN_MLP::RPROP);
        mlp->setTermCriteria(cv::TermCriteria(cv::TermCriteria::MAX_ITER + cv::TermCriteria::EPS,
                                              integer(p, "max_iter", 300, 10, 3000), 1e-4));
        cv::Mat y_train;
        std::vector<int> cls_vec(classes.begin(), classes.end());
        if (is_cls) {
            y_train = cv::Mat::zeros(X.rows, out_dim, CV_32F);
            for (int i = 0; i < X.rows; ++i) {
                int c = static_cast<int>(std::llround(yv[static_cast<size_t>(i)]));
                auto it = std::find(cls_vec.begin(), cls_vec.end(), c);
                int idx = it == cls_vec.end() ? 0 : static_cast<int>(std::distance(cls_vec.begin(), it));
                y_train.at<float>(i, idx) = 1.0f;
            }
        } else {
            y_train = y_mat;
        }
        mlp->train(X, cv::ml::ROW_SAMPLE, y_train);
        cv::Mat out;
        mlp->predict(X, out);
        if (is_cls) {
            for (int i = 0; i < X.rows; ++i) {
                cv::Point max_loc;
                cv::minMaxLoc(out.row(i), nullptr, nullptr, nullptr, &max_loc);
                preds[static_cast<size_t>(i)] = static_cast<double>(cls_vec[static_cast<size_t>(max_loc.x)]);
            }
        } else {
            for (int i = 0; i < X.rows; ++i) preds[static_cast<size_t>(i)] = static_cast<double>(out.at<float>(i, 0));
        }
        if (!model_path.empty()) {
            std::filesystem::create_directories(std::filesystem::path(model_path).parent_path());
            mlp->save(model_path);
        }
    } else {
        throw std::invalid_argument("Unsupported ML algorithm: " + algo);
    }

    Value z = Value::object();
    z["algorithm"] = algo;
    z["task"] = task;
    z["predictions"] = preds;
    if (!var_imp.empty()) z["feature_importance"] = var_imp;
    z["metrics"] = eval_metrics_impl(yv, preds, task);
    if (!model_path.empty()) z["model_path"] = model_path;
    z["engine"] = "C++20/OpenCV-ML";
    return z;
}

static Value ml_predict(const Value& p) {
    std::string algo = string(p, "algorithm", "random_forest_regressor");
    if (algo == "lightgbm_regressor" || algo == "lightgbm_classifier" || algo == "gradient_boosting") {
        return predict_lightgbm(p);
    }
    std::string model_path = string(p, "model_path", "");
    require(!model_path.empty() && std::filesystem::exists(model_path), "model_path does not exist");
    cv::Mat X = to_cv_mat_f32(p.at("X"), "X");
    cv::Mat out;
    if (algo.find("random_forest") != std::string::npos) {
        auto m = cv::Algorithm::load<cv::ml::RTrees>(model_path);
        m->predict(X, out);
    } else if (algo.find("decision_tree") != std::string::npos) {
        auto m = cv::Algorithm::load<cv::ml::DTrees>(model_path);
        m->predict(X, out);
    } else if (algo.find("svm") != std::string::npos) {
        auto m = cv::Algorithm::load<cv::ml::SVM>(model_path);
        m->predict(X, out);
    } else if (algo.find("knn") != std::string::npos) {
        auto m = cv::Algorithm::load<cv::ml::KNearest>(model_path);
        m->findNearest(X, m->getDefaultK(), out);
    } else if (algo == "naive_bayes") {
        auto m = cv::Algorithm::load<cv::ml::NormalBayesClassifier>(model_path);
        m->predict(X, out);
    } else if (algo.find("boost") != std::string::npos) {
        auto m = cv::Algorithm::load<cv::ml::Boost>(model_path);
        m->predict(X, out);
    } else if (algo.find("mlp") != std::string::npos) {
        auto m = cv::Algorithm::load<cv::ml::ANN_MLP>(model_path);
        m->predict(X, out);
    } else {
        throw std::invalid_argument("Unsupported predict algorithm: " + algo);
    }
    Vec preds(static_cast<size_t>(X.rows));
    for (int i = 0; i < X.rows; ++i) {
        if (out.type() == CV_32S) preds[static_cast<size_t>(i)] = static_cast<double>(out.at<int>(i, 0));
        else if (out.cols > 1) {
            cv::Point max_loc;
            cv::minMaxLoc(out.row(i), nullptr, nullptr, nullptr, &max_loc);
            preds[static_cast<size_t>(i)] = static_cast<double>(max_loc.x);
        } else preds[static_cast<size_t>(i)] = static_cast<double>(out.at<float>(i, 0));
    }
    Value z = Value::object();
    z["predictions"] = preds;
    z["engine"] = "C++20/OpenCV-ML";
    return z;
}

static Value ml_unsupervised(const Value& p) {
    std::string algo = string(p, "algorithm", "kmeans");
    if (algo == "pca") {
        Eigen::MatrixXd X = to_eigen_mat_d(p.at("X"), "X");
        int n_comp = integer(p, "n_components", std::min<int>(3, static_cast<int>(X.cols())), 1, static_cast<int>(std::min(X.rows(), X.cols())));
        bool standardize = boolean(p, "standardize", true);
        Eigen::RowVectorXd mu = X.colwise().mean();
        Eigen::MatrixXd Xc = X.rowwise() - mu;
        if (standardize) {
            for (Eigen::Index j = 0; j < Xc.cols(); ++j) {
                double sd = std::sqrt(Xc.col(j).squaredNorm() / std::max<Eigen::Index>(1, Xc.rows() - 1));
                if (sd > 1e-12) Xc.col(j) /= sd;
            }
        }
        Eigen::BDCSVD<Eigen::MatrixXd> svd(Xc, Eigen::ComputeThinU | Eigen::ComputeThinV);
        Eigen::VectorXd s = svd.singularValues();
        Eigen::VectorXd eig = s.array().square() / std::max(1.0, static_cast<double>(X.rows() - 1));
        double tot = std::max(1e-24, eig.sum());
        Eigen::MatrixXd comps = svd.matrixV().leftCols(n_comp);
        Eigen::MatrixXd proj = Xc * comps;

        Value proj_v = Value::array(), comp_v = Value::array();
        for (Eigen::Index i = 0; i < proj.rows(); ++i) {
            Value r = Value::array();
            for (int j = 0; j < n_comp; ++j) r.a.emplace_back(proj(i, j));
            proj_v.a.push_back(std::move(r));
        }
        for (int j = 0; j < n_comp; ++j) {
            Value r = Value::array();
            for (Eigen::Index c = 0; c < comps.rows(); ++c) r.a.emplace_back(comps(c, j));
            comp_v.a.push_back(std::move(r));
        }
        Vec evr;
        for (int j = 0; j < n_comp; ++j) evr.push_back(eig[j] / tot);
        Value z = Value::object();
        z["algorithm"] = "pca";
        z["n_components"] = n_comp;
        z["explained_variance_ratio"] = evr;
        z["components"] = comp_v;
        z["projected"] = proj_v;
        z["engine"] = "C++20/Eigen-BDCSVD";
        return z;
    }
    if (algo == "kmeans") {
        cv::Mat X = to_cv_mat_f32(p.at("X"), "X");
        int k = integer(p, "n_clusters", 3, 2, std::max(2, X.rows));
        cv::Mat labels, centers;
        double compactness = cv::kmeans(X, k, labels,
                                        cv::TermCriteria(cv::TermCriteria::EPS + cv::TermCriteria::MAX_ITER, 200, 1e-4),
                                        5, cv::KMEANS_PP_CENTERS, centers);
        Value lbl_v = Value::array(), ctr_v = Value::array();
        std::vector<int> counts(static_cast<size_t>(k), 0);
        for (int i = 0; i < X.rows; ++i) {
            int c = labels.at<int>(i, 0);
            lbl_v.a.emplace_back(c);
            if (c >= 0 && c < k) counts[static_cast<size_t>(c)]++;
        }
        for (int i = 0; i < centers.rows; ++i) {
            Value r = Value::array();
            for (int j = 0; j < centers.cols; ++j) r.a.emplace_back(static_cast<double>(centers.at<float>(i, j)));
            ctr_v.a.push_back(std::move(r));
        }
        Value cnt_v = Value::array();
        for (int c : counts) cnt_v.a.emplace_back(c);
        Value z = Value::object();
        z["algorithm"] = "kmeans";
        z["n_clusters"] = k;
        z["inertia"] = compactness;
        z["labels"] = lbl_v;
        z["centers"] = ctr_v;
        z["cluster_sizes"] = cnt_v;
        z["engine"] = "C++20/OpenCV";
        return z;
    }
    if (algo == "gmm" || algo == "em") {
        cv::Mat X = to_cv_mat_f32(p.at("X"), "X");
        int k = integer(p, "n_clusters", 3, 2, std::max(2, X.rows / 2));
        auto em = cv::ml::EM::create();
        em->setClustersNumber(k);
        em->setCovarianceMatrixType(cv::ml::EM::COV_MAT_DIAGONAL);
        cv::Mat logliks, labels, probs;
        em->trainEM(X, logliks, labels, probs);
        Value lbl_v = Value::array();
        double total_ll = 0.0;
        for (int i = 0; i < X.rows; ++i) {
            lbl_v.a.emplace_back(labels.at<int>(i, 0));
            total_ll += logliks.at<double>(i, 0);
        }
        Value z = Value::object();
        z["algorithm"] = "gmm";
        z["n_clusters"] = k;
        z["labels"] = lbl_v;
        z["log_likelihood"] = total_ll;
        z["engine"] = "C++20/OpenCV-EM";
        return z;
    }
    if (algo == "anomaly_detection" || algo == "mahalanobis" || algo == "knn_anomaly") {
        Eigen::MatrixXd X = to_eigen_mat_d(p.at("X"), "X");
        double contamination = number(p, "contamination", 0.05);
        require(contamination > 0.0 && contamination < 0.5, "contamination must be in (0, 0.5)");
        Eigen::RowVectorXd mu = X.colwise().mean();
        Eigen::MatrixXd Xc = X.rowwise() - mu;
        Eigen::MatrixXd cov = (Xc.transpose() * Xc) / std::max(1.0, static_cast<double>(X.rows() - 1));
        cov += 1e-6 * Eigen::MatrixXd::Identity(cov.rows(), cov.cols());
        Eigen::MatrixXd inv_cov = cov.completeOrthogonalDecomposition().pseudoInverse();
        Vec scores(static_cast<size_t>(X.rows()));
        for (Eigen::Index i = 0; i < X.rows(); ++i) {
            double d2 = Xc.row(i) * inv_cov * Xc.row(i).transpose();
            scores[static_cast<size_t>(i)] = std::sqrt(std::max(0.0, d2));
        }
        Vec sorted = scores;
        std::sort(sorted.begin(), sorted.end());
        size_t cut = std::min(sorted.size() - 1, static_cast<size_t>(std::floor((1.0 - contamination) * sorted.size())));
        double threshold = sorted[cut];
        Value flags = Value::array(), indices = Value::array();
        for (size_t i = 0; i < scores.size(); ++i) {
            bool is_anom = scores[i] > threshold;
            flags.a.emplace_back(is_anom);
            if (is_anom) indices.a.emplace_back(static_cast<int>(i));
        }
        Value z = Value::object();
        z["algorithm"] = "anomaly_detection";
        z["scores"] = scores;
        z["threshold"] = threshold;
        z["is_anomaly"] = flags;
        z["anomaly_indices"] = indices;
        z["anomaly_count"] = static_cast<int>(indices.a.size());
        z["engine"] = "C++20/Eigen";
        return z;
    }
    throw std::invalid_argument("Unsupported unsupervised algorithm: " + algo);
}

static Value ml_evaluate(const Value& p) {
    Vec yt = vector(p.at("y_true"), "y_true", 2);
    Vec yp = vector(p.at("y_pred"), "y_pred", 2);
    std::string task = string(p, "task", "regression");
    Value z = eval_metrics_impl(yt, yp, task);
    z["engine"] = "C++20";
    return z;
}

static Value onnx_infer(const Value& p) {
#ifndef _WIN32
    throw std::runtime_error("ONNX Runtime dynamic loader is configured for Windows x64");
#else
    HMODULE mod = load_runtime_dll(L"onnxruntime.dll");
    require(mod != nullptr, "onnxruntime.dll not found; run QuantLab2 installer or scripts/fetch-cpp-deps.ps1");
    using GetApiBaseFn = const OrtApiBase* (ORT_API_CALL*)();
    auto get_base = reinterpret_cast<GetApiBaseFn>(GetProcAddress(mod, "OrtGetApiBase"));
    require(get_base != nullptr, "OrtGetApiBase symbol missing in onnxruntime.dll");
    const OrtApi* ort = get_base()->GetApi(ORT_API_VERSION);
    if (!ort) ort = get_base()->GetApi(17);
    require(ort != nullptr, "Compatible ONNX Runtime C API version not found");

    std::string model_path = string(p, "model_path", "");
    require(!model_path.empty() && std::filesystem::exists(model_path), "ONNX model_path does not exist");
    std::wstring wpath = std::filesystem::path(model_path).wstring();

    auto check = [&](OrtStatus* st) {
        if (st) {
            std::string msg = ort->GetErrorMessage(st);
            ort->ReleaseStatus(st);
            throw std::runtime_error("ONNX Runtime error: " + msg);
        }
    };

    OrtEnv* env = nullptr;
    OrtSessionOptions* opts = nullptr;
    OrtSession* session = nullptr;
    check(ort->CreateEnv(ORT_LOGGING_LEVEL_WARNING, "QuantLab2", &env));
    check(ort->CreateSessionOptions(&opts));
    check(ort->SetIntraOpNumThreads(opts, 2));
    check(ort->CreateSession(env, wpath.c_str(), opts, &session));

    OrtAllocator* alloc = nullptr;
    check(ort->GetAllocatorWithDefaultOptions(&alloc));
    char* in_name = nullptr;
    char* out_name = nullptr;
    check(ort->SessionGetInputName(session, 0, alloc, &in_name));
    check(ort->SessionGetOutputName(session, 0, alloc, &out_name));

    Eigen::MatrixXd X = to_eigen_mat_d(p.at("X"), "X");
    std::vector<float> flat(static_cast<size_t>(X.rows() * X.cols()));
    for (Eigen::Index i = 0; i < X.rows(); ++i)
        for (Eigen::Index j = 0; j < X.cols(); ++j)
            flat[static_cast<size_t>(i * X.cols() + j)] = static_cast<float>(X(i, j));
    int64_t shape[2] = {static_cast<int64_t>(X.rows()), static_cast<int64_t>(X.cols())};

    OrtMemoryInfo* mem = nullptr;
    OrtValue* in_tensor = nullptr;
    OrtValue* out_tensor = nullptr;
    check(ort->CreateCpuMemoryInfo(OrtArenaAllocator, OrtMemTypeDefault, &mem));
    check(ort->CreateTensorWithDataAsOrtValue(mem, flat.data(), flat.size() * sizeof(float), shape, 2, ONNX_TENSOR_ELEMENT_DATA_TYPE_FLOAT, &in_tensor));

    const char* in_names[1] = {in_name};
    const char* out_names[1] = {out_name};
    check(ort->Run(session, nullptr, in_names, &in_tensor, 1, out_names, 1, &out_tensor));

    OrtTensorTypeAndShapeInfo* info = nullptr;
    size_t elem_count = 0;
    check(ort->GetTensorTypeAndShape(out_tensor, &info));
    check(ort->GetTensorShapeElementCount(info, &elem_count));
    float* out_data = nullptr;
    check(ort->GetTensorMutableData(out_tensor, reinterpret_cast<void**>(&out_data)));

    Vec outputs(elem_count);
    for (size_t i = 0; i < elem_count; ++i) outputs[i] = static_cast<double>(out_data[i]);

    ort->ReleaseTensorTypeAndShapeInfo(info);
    ort->ReleaseValue(out_tensor);
    ort->ReleaseValue(in_tensor);
    ort->ReleaseMemoryInfo(mem);
    check(ort->AllocatorFree(alloc, in_name));
    check(ort->AllocatorFree(alloc, out_name));
    ort->ReleaseSession(session);
    ort->ReleaseSessionOptions(opts);
    ort->ReleaseEnv(env);

    Value z = Value::object();
    z["outputs"] = outputs;
    z["output_count"] = static_cast<int>(elem_count);
    z["model_path"] = model_path;
    z["engine"] = "C++20/ONNXRuntime-1.32";
    return z;
#endif
}

} // namespace ql_ml
