#pragma once
// Native C++20 Computer Vision & Imagery Engine backed by OpenCV 4.12 C++
// (imgcodecs, imgproc, objdetect, features2d, video, dnn).

#include <opencv2/core.hpp>
#include <opencv2/dnn.hpp>
#include <opencv2/features2d.hpp>
#include <opencv2/imgcodecs.hpp>
#include <opencv2/imgproc.hpp>
#include <opencv2/objdetect.hpp>
#include <opencv2/video/tracking.hpp>

#include <algorithm>
#include <cmath>
#include <filesystem>
#include <string>
#include <vector>

namespace ql_vision {

static cv::Mat load_image_strict(const std::string& path) {
    require(!path.empty() && std::filesystem::exists(path), "Image file does not exist: " + path);
    cv::Mat img = cv::imread(path, cv::IMREAD_UNCHANGED);
    require(!img.empty(), "OpenCV failed to decode image: " + path);
    return img;
}

static cv::Mat to_bgr8(const cv::Mat& src) {
    cv::Mat out;
    if (src.depth() != CV_8U) src.convertTo(out, CV_8U);
    else out = src.clone();
    if (out.channels() == 1) cv::cvtColor(out, out, cv::COLOR_GRAY2BGR);
    else if (out.channels() == 4) cv::cvtColor(out, out, cv::COLOR_BGRA2BGR);
    return out;
}

static void save_if_requested(const cv::Mat& img, const std::string& out_path, Value& z) {
    if (!out_path.empty()) {
        auto parent = std::filesystem::path(out_path).parent_path();
        if (!parent.empty()) std::filesystem::create_directories(parent);
        require(cv::imwrite(out_path, img), "Failed to write output image: " + out_path);
        z["output_image"] = out_path;
    }
}

static Value vision_inspect(const Value& p) {
    std::string path = string(p, "image_path", "");
    cv::Mat img = load_image_strict(path);
    cv::Mat bgr = to_bgr8(img);
    cv::Mat gray;
    cv::cvtColor(bgr, gray, cv::COLOR_BGR2GRAY);
    cv::Scalar mean_s, std_s;
    cv::meanStdDev(bgr, mean_s, std_s);
    cv::Mat lap;
    cv::Laplacian(gray, lap, CV_64F);
    cv::Scalar lmean, lstd;
    cv::meanStdDev(lap, lmean, lstd);

    // Shannon entropy on grayscale histogram
    int hist_size = 256;
    float range[] = {0.0f, 256.0f};
    const float* hist_range = {range};
    cv::Mat hist;
    cv::calcHist(&gray, 1, nullptr, cv::Mat(), hist, 1, &hist_size, &hist_range);
    double total = static_cast<double>(gray.rows * gray.cols);
    double entropy = 0.0;
    for (int i = 0; i < 256; ++i) {
        double pr = hist.at<float>(i) / total;
        if (pr > 1e-12) entropy -= pr * std::log2(pr);
    }
    Value z = Value::object();
    z["image_path"] = path;
    z["width"] = img.cols;
    z["height"] = img.rows;
    z["channels"] = img.channels();
    z["mean_bgr"] = Vec{mean_s[0], mean_s[1], mean_s[2]};
    z["std_bgr"] = Vec{std_s[0], std_s[1], std_s[2]};
    z["sharpness_laplacian_var"] = lstd[0] * lstd[0];
    z["entropy_bits"] = entropy;
    z["engine"] = "C++20/OpenCV-4.12";
    return z;
}

static Value vision_transform(const Value& p) {
    cv::Mat img = to_bgr8(load_image_strict(string(p, "image_path", "")));
    std::string mode = string(p, "mode", "gaussian_blur");
    cv::Mat out = img.clone();
    if (mode == "grayscale") {
        cv::cvtColor(img, out, cv::COLOR_BGR2GRAY);
    } else if (mode == "resize") {
        int w = integer(p, "width", std::max(1, img.cols / 2), 1, 16384);
        int h = integer(p, "height", std::max(1, img.rows / 2), 1, 16384);
        cv::resize(img, out, cv::Size(w, h), 0, 0, cv::INTER_AREA);
    } else if (mode == "gaussian_blur") {
        int k = integer(p, "ksize", 5, 1, 99);
        if (k % 2 == 0) ++k;
        cv::GaussianBlur(img, out, cv::Size(k, k), number(p, "sigma", 0.0));
    } else if (mode == "bilateral") {
        cv::bilateralFilter(img, out, integer(p, "d", 9, 1, 31), number(p, "sigma_color", 75.0), number(p, "sigma_space", 75.0));
    } else if (mode == "clahe") {
        cv::Mat lab;
        cv::cvtColor(img, lab, cv::COLOR_BGR2Lab);
        std::vector<cv::Mat> ch;
        cv::split(lab, ch);
        auto clahe = cv::createCLAHE(number(p, "clip_limit", 2.0), cv::Size(8, 8));
        clahe->apply(ch[0], ch[0]);
        cv::merge(ch, lab);
        cv::cvtColor(lab, out, cv::COLOR_Lab2BGR);
    } else if (mode == "sharpen") {
        cv::Mat blurred;
        cv::GaussianBlur(img, blurred, cv::Size(0, 0), 2.0);
        cv::addWeighted(img, 1.5, blurred, -0.5, 0, out);
    } else if (mode == "rotate90") {
        cv::rotate(img, out, cv::ROTATE_90_CLOCKWISE);
    } else {
        throw std::invalid_argument("Unsupported transform mode: " + mode);
    }
    Value z = Value::object();
    z["mode"] = mode;
    z["width"] = out.cols;
    z["height"] = out.rows;
    z["channels"] = out.channels();
    save_if_requested(out, string(p, "output_path", ""), z);
    z["engine"] = "C++20/OpenCV-4.12";
    return z;
}

static Value vision_edges_contours(const Value& p) {
    cv::Mat bgr = to_bgr8(load_image_strict(string(p, "image_path", "")));
    cv::Mat gray, edges;
    cv::cvtColor(bgr, gray, cv::COLOR_BGR2GRAY);
    cv::GaussianBlur(gray, gray, cv::Size(5, 5), 1.0);
    double t1 = number(p, "threshold1", 60.0);
    double t2 = number(p, "threshold2", 150.0);
    cv::Canny(gray, edges, t1, t2);
    std::vector<std::vector<cv::Point>> contours;
    cv::findContours(edges, contours, cv::RETR_EXTERNAL, cv::CHAIN_APPROX_SIMPLE);
    double min_area = number(p, "min_area", 25.0);
    cv::Mat vis = bgr.clone();
    Value boxes = Value::array();
    for (const auto& c : contours) {
        double area = cv::contourArea(c);
        if (area < min_area) continue;
        cv::Rect r = cv::boundingRect(c);
        double perim = cv::arcLength(c, true);
        cv::rectangle(vis, r, cv::Scalar(249, 231, 110), 2);
        Value item = Value::object();
        item["x"] = r.x; item["y"] = r.y; item["width"] = r.width; item["height"] = r.height;
        item["area"] = area; item["perimeter"] = perim;
        boxes.a.push_back(std::move(item));
    }
    Value z = Value::object();
    z["contour_count"] = static_cast<int>(boxes.a.size());
    z["edge_pixel_ratio"] = static_cast<double>(cv::countNonZero(edges)) / static_cast<double>(edges.rows * edges.cols);
    z["regions"] = boxes;
    save_if_requested(vis, string(p, "output_path", ""), z);
    z["engine"] = "C++20/OpenCV-4.12";
    return z;
}

static Value vision_morphology(const Value& p) {
    cv::Mat bgr = to_bgr8(load_image_strict(string(p, "image_path", "")));
    std::string mode = string(p, "mode", "open");
    int k = integer(p, "ksize", 5, 1, 61);
    if (k % 2 == 0) ++k;
    int iters = integer(p, "iterations", 1, 1, 20);
    cv::Mat kernel = cv::getStructuringElement(cv::MORPH_ELLIPSE, cv::Size(k, k));
    int mop = cv::MORPH_OPEN;
    if (mode == "erode") mop = cv::MORPH_ERODE;
    else if (mode == "dilate") mop = cv::MORPH_DILATE;
    else if (mode == "close") mop = cv::MORPH_CLOSE;
    else if (mode == "gradient") mop = cv::MORPH_GRADIENT;
    else if (mode == "tophat") mop = cv::MORPH_TOPHAT;
    else if (mode == "blackhat") mop = cv::MORPH_BLACKHAT;
    cv::Mat out;
    cv::morphologyEx(bgr, out, mop, kernel, cv::Point(-1, -1), iters);
    Value z = Value::object();
    z["mode"] = mode;
    z["width"] = out.cols;
    z["height"] = out.rows;
    save_if_requested(out, string(p, "output_path", ""), z);
    z["engine"] = "C++20/OpenCV-4.12";
    return z;
}

static Value vision_segment(const Value& p) {
    cv::Mat bgr = to_bgr8(load_image_strict(string(p, "image_path", "")));
    std::string mode = string(p, "mode", "otsu");
    cv::Mat out;
    int regions = 0;
    if (mode == "kmeans") {
        int k = integer(p, "n_clusters", 4, 2, 16);
        cv::Mat samples = bgr.reshape(1, bgr.rows * bgr.cols);
        samples.convertTo(samples, CV_32F);
        cv::Mat labels, centers;
        cv::kmeans(samples, k, labels, cv::TermCriteria(cv::TermCriteria::EPS + cv::TermCriteria::MAX_ITER, 40, 1.0), 3, cv::KMEANS_PP_CENTERS, centers);
        centers.convertTo(centers, CV_8U);
        out = cv::Mat(bgr.size(), bgr.type());
        for (int i = 0; i < bgr.rows * bgr.cols; ++i) {
            int c = labels.at<int>(i, 0);
            out.at<cv::Vec3b>(i / bgr.cols, i % bgr.cols) = cv::Vec3b(centers.at<uchar>(c, 0), centers.at<uchar>(c, 1), centers.at<uchar>(c, 2));
        }
        regions = k;
    } else {
        cv::Mat gray, bin;
        cv::cvtColor(bgr, gray, cv::COLOR_BGR2GRAY);
        if (mode == "adaptive") {
            cv::adaptiveThreshold(gray, bin, 255, cv::ADAPTIVE_THRESH_GAUSSIAN_C, cv::THRESH_BINARY, 15, 3);
        } else {
            cv::threshold(gray, bin, 0, 255, cv::THRESH_BINARY | cv::THRESH_OTSU);
        }
        cv::Mat lbls, stats, centroids;
        regions = cv::connectedComponentsWithStats(bin, lbls, stats, centroids) - 1;
        out = bin;
    }
    Value z = Value::object();
    z["mode"] = mode;
    z["segment_count"] = std::max(0, regions);
    save_if_requested(out, string(p, "output_path", ""), z);
    z["engine"] = "C++20/OpenCV-4.12";
    return z;
}

static Value vision_features(const Value& p) {
    cv::Mat bgr = to_bgr8(load_image_strict(string(p, "image_path", "")));
    cv::Mat gray;
    cv::cvtColor(bgr, gray, cv::COLOR_BGR2GRAY);
    std::string detector = string(p, "detector", "orb");
    int max_kp = integer(p, "max_keypoints", 500, 10, 5000);
    std::vector<cv::KeyPoint> kps;
    cv::Mat desc;
    if (detector == "akaze") {
        auto det = cv::AKAZE::create();
        det->detectAndCompute(gray, cv::noArray(), kps, desc);
    } else {
        auto det = cv::ORB::create(max_kp);
        det->detectAndCompute(gray, cv::noArray(), kps, desc);
    }
    if (static_cast<int>(kps.size()) > max_kp) kps.resize(static_cast<size_t>(max_kp));
    cv::Mat vis;
    cv::drawKeypoints(bgr, kps, vis, cv::Scalar(100, 230, 255));
    Value pts = Value::array();
    for (size_t i = 0; i < std::min<size_t>(kps.size(), 100); ++i) {
        Value pt = Value::object();
        pt["x"] = static_cast<double>(kps[i].pt.x);
        pt["y"] = static_cast<double>(kps[i].pt.y);
        pt["size"] = static_cast<double>(kps[i].size);
        pt["response"] = static_cast<double>(kps[i].response);
        pts.a.push_back(std::move(pt));
    }
    Value z = Value::object();
    z["detector"] = detector;
    z["keypoint_count"] = static_cast<int>(kps.size());
    z["descriptor_dims"] = desc.cols;
    z["sample_keypoints"] = pts;
    save_if_requested(vis, string(p, "output_path", ""), z);
    z["engine"] = "C++20/OpenCV-4.12";
    return z;
}

static Value vision_object_detect_or_autolabel(const Value& p, bool auto_label_mode) {
    std::string path = string(p, "image_path", "");
    cv::Mat bgr = to_bgr8(load_image_strict(path));
    std::string backend = string(p, "backend", "salient_regions");
    double conf_thresh = number(p, "confidence", 0.35);
    double nms_thresh = number(p, "nms_threshold", 0.45);
    std::string model_path = string(p, "model_path", "");
    std::string label_format = string(p, "label_format", "coco");

    struct Det { cv::Rect box; double score; std::string label; int class_id; };
    std::vector<Det> dets;

    if (backend == "hog_people") {
        cv::HOGDescriptor hog;
        hog.setSVMDetector(cv::HOGDescriptor::getDefaultPeopleDetector());
        std::vector<cv::Rect> found;
        std::vector<double> weights;
        hog.detectMultiScale(bgr, found, weights, 0.0, cv::Size(8, 8), cv::Size(16, 16), 1.05, 2);
        for (size_t i = 0; i < found.size(); ++i) {
            if (weights[i] >= conf_thresh) dets.push_back({found[i], weights[i], "person", 0});
        }
    } else if (backend == "cascade") {
        require(!model_path.empty() && std::filesystem::exists(model_path), "Cascade XML model_path required");
        cv::CascadeClassifier cas;
        require(cas.load(model_path), "Failed to load cascade classifier");
        cv::Mat gray;
        cv::cvtColor(bgr, gray, cv::COLOR_BGR2GRAY);
        cv::equalizeHist(gray, gray);
        std::vector<cv::Rect> found;
        cas.detectMultiScale(gray, found, 1.1, 3);
        for (const auto& r : found) dets.push_back({r, 1.0, string(p, "default_label", "object"), 0});
    } else if (backend == "dnn" || backend == "onnx_yolo") {
        require(!model_path.empty() && std::filesystem::exists(model_path), "ONNX/DNN model_path required");
        cv::dnn::Net net = cv::dnn::readNet(model_path);
        int in_size = integer(p, "input_size", 640, 128, 1280);
        cv::Mat blob = cv::dnn::blobFromImage(bgr, 1.0 / 255.0, cv::Size(in_size, in_size), cv::Scalar(), true, false);
        net.setInput(blob);
        cv::Mat out = net.forward();
        // Support standard [1, N, 5+C] or [1, 4+C, N] YOLO outputs
        cv::Mat rows_mat;
        if (out.dims == 3) {
            if (out.size[1] < out.size[2]) {
                cv::Mat tmp(out.size[1], out.size[2], CV_32F, out.ptr<float>());
                cv::transpose(tmp, rows_mat);
            } else {
                rows_mat = cv::Mat(out.size[1], out.size[2], CV_32F, out.ptr<float>());
            }
        }
        std::vector<cv::Rect> boxes;
        std::vector<float> scores;
        std::vector<int> cids;
        float sx = static_cast<float>(bgr.cols) / static_cast<float>(in_size);
        float sy = static_cast<float>(bgr.rows) / static_cast<float>(in_size);
        for (int i = 0; i < rows_mat.rows; ++i) {
            const float* row = rows_mat.ptr<float>(i);
            if (rows_mat.cols < 5) continue;
            cv::Mat cls_scores(1, rows_mat.cols - 4, CV_32F, const_cast<float*>(row + 4));
            double max_s = 0.0; cv::Point max_p;
            cv::minMaxLoc(cls_scores, nullptr, &max_s, nullptr, &max_p);
            if (max_s < conf_thresh) continue;
            float cx = row[0] * sx, cy = row[1] * sy, w = row[2] * sx, h = row[3] * sy;
            boxes.emplace_back(static_cast<int>(cx - w / 2), static_cast<int>(cy - h / 2), static_cast<int>(w), static_cast<int>(h));
            scores.push_back(static_cast<float>(max_s));
            cids.push_back(max_p.x);
        }
        std::vector<int> keep;
        cv::dnn::NMSBoxes(boxes, scores, static_cast<float>(conf_thresh), static_cast<float>(nms_thresh), keep);
        for (int idx : keep) {
            dets.push_back({boxes[static_cast<size_t>(idx)] & cv::Rect(0, 0, bgr.cols, bgr.rows),
                            scores[static_cast<size_t>(idx)], "class_" + std::to_string(cids[static_cast<size_t>(idx)]),
                            cids[static_cast<size_t>(idx)]});
        }
    } else {
        // Default general-purpose salient object region detector (works out of the box without model files)
        cv::Mat gray, blur, edges, closed;
        cv::cvtColor(bgr, gray, cv::COLOR_BGR2GRAY);
        cv::GaussianBlur(gray, blur, cv::Size(5, 5), 1.2);
        cv::Canny(blur, edges, 45, 130);
        cv::Mat k = cv::getStructuringElement(cv::MORPH_RECT, cv::Size(9, 9));
        cv::morphologyEx(edges, closed, cv::MORPH_CLOSE, k);
        std::vector<std::vector<cv::Point>> contours;
        cv::findContours(closed, contours, cv::RETR_EXTERNAL, cv::CHAIN_APPROX_SIMPLE);
        double img_area = static_cast<double>(bgr.rows * bgr.cols);
        double min_area = number(p, "min_area", std::max(100.0, img_area * 0.002));
        std::vector<cv::Rect> cand_boxes;
        std::vector<float> cand_scores;
        for (const auto& c : contours) {
            double a = cv::contourArea(c);
            if (a < min_area) continue;
            cv::Rect r = cv::boundingRect(c);
            double fill = a / std::max(1.0, static_cast<double>(r.area()));
            double score = std::clamp(0.4 + 0.6 * fill, 0.0, 1.0);
            if (score >= conf_thresh) {
                cand_boxes.push_back(r);
                cand_scores.push_back(static_cast<float>(score));
            }
        }
        std::vector<int> keep;
        cv::dnn::NMSBoxes(cand_boxes, cand_scores, static_cast<float>(conf_thresh), static_cast<float>(nms_thresh), keep);
        for (int idx : keep) {
            const auto& r = cand_boxes[static_cast<size_t>(idx)];
            double aspect = static_cast<double>(r.width) / std::max(1, r.height);
            std::string cls_name = aspect > 1.6 ? "wide_object" : (aspect < 0.62 ? "tall_object" : "object_region");
            dets.push_back({r, cand_scores[static_cast<size_t>(idx)], cls_name, aspect > 1.6 ? 1 : (aspect < 0.62 ? 2 : 0)});
        }
    }

    cv::Mat vis = bgr.clone();
    Value det_arr = Value::array();
    Value yolo_lines = Value::array();
    for (const auto& d : dets) {
        cv::rectangle(vis, d.box, cv::Scalar(249, 231, 110), 2);
        cv::putText(vis, d.label + " " + std::to_string(static_cast<int>(d.score * 100)) + "%",
                    cv::Point(d.box.x, std::max(14, d.box.y - 5)), cv::FONT_HERSHEY_SIMPLEX, 0.48, cv::Scalar(249, 231, 110), 1);
        Value item = Value::object();
        item["label"] = d.label;
        item["class_id"] = d.class_id;
        item["confidence"] = d.score;
        item["x"] = d.box.x; item["y"] = d.box.y; item["width"] = d.box.width; item["height"] = d.box.height;
        item["cx_norm"] = (d.box.x + 0.5 * d.box.width) / std::max(1, bgr.cols);
        item["cy_norm"] = (d.box.y + 0.5 * d.box.height) / std::max(1, bgr.rows);
        item["w_norm"] = static_cast<double>(d.box.width) / std::max(1, bgr.cols);
        item["h_norm"] = static_cast<double>(d.box.height) / std::max(1, bgr.rows);
        det_arr.a.push_back(std::move(item));
        std::ostringstream yl;
        yl << d.class_id << " " << ((d.box.x + 0.5 * d.box.width) / std::max(1, bgr.cols)) << " "
           << ((d.box.y + 0.5 * d.box.height) / std::max(1, bgr.rows)) << " "
           << (static_cast<double>(d.box.width) / std::max(1, bgr.cols)) << " "
           << (static_cast<double>(d.box.height) / std::max(1, bgr.rows));
        yolo_lines.a.emplace_back(yl.str());
    }
    Value z = Value::object();
    z["backend"] = backend;
    z["image_width"] = bgr.cols;
    z["image_height"] = bgr.rows;
    z["detection_count"] = static_cast<int>(dets.size());
    z["detections"] = det_arr;
    if (auto_label_mode) {
        z["label_format"] = label_format;
        z["yolo_annotations"] = yolo_lines;
    }
    save_if_requested(vis, string(p, "output_path", ""), z);
    z["engine"] = "C++20/OpenCV-4.12";
    return z;
}

static Value vision_change_detect(const Value& p) {
    cv::Mat a = to_bgr8(load_image_strict(string(p, "image_a", "")));
    cv::Mat b = to_bgr8(load_image_strict(string(p, "image_b", "")));
    if (a.size() != b.size()) cv::resize(b, b, a.size());
    cv::Mat ga, gb, diff, mask;
    cv::cvtColor(a, ga, cv::COLOR_BGR2GRAY);
    cv::cvtColor(b, gb, cv::COLOR_BGR2GRAY);
    cv::absdiff(ga, gb, diff);
    double thr = number(p, "threshold", 25.0);
    cv::threshold(diff, mask, thr, 255, cv::THRESH_BINARY);
    cv::Mat flow;
    cv::calcOpticalFlowFarneback(ga, gb, flow, 0.5, 3, 15, 3, 5, 1.2, 0);
    std::vector<cv::Mat> fch(2);
    cv::split(flow, fch);
    cv::Mat mag;
    cv::magnitude(fch[0], fch[1], mag);
    double changed_ratio = static_cast<double>(cv::countNonZero(mask)) / static_cast<double>(mask.rows * mask.cols);
    Value z = Value::object();
    z["changed_ratio"] = changed_ratio;
    z["mean_abs_diff"] = cv::mean(diff)[0];
    z["mean_optical_flow"] = cv::mean(mag)[0];
    save_if_requested(mask, string(p, "output_path", ""), z);
    z["engine"] = "C++20/OpenCV-4.12";
    return z;
}

static Value vision_spectral_index(const Value& p) {
    Vec band_a = vector(p.at("band_a"), "band_a", 1);
    Vec band_b = vector(p.at("band_b"), "band_b", 1);
    require(band_a.size() == band_b.size(), "Spectral bands must have identical length");
    std::string index = string(p, "index", "ndvi");
    Vec out(band_a.size(), 0.0);
    double sum = 0.0, lo = 1e9, hi = -1e9;
    int valid = 0;
    for (size_t i = 0; i < band_a.size(); ++i) {
        double a = band_a[i], b = band_b[i], v = 0.0;
        double denom = a + b;
        if (index == "savi") {
            v = std::abs(denom + 0.5) > 1e-12 ? (1.5 * (a - b) / (denom + 0.5)) : 0.0;
        } else {
            v = std::abs(denom) > 1e-12 ? ((a - b) / denom) : 0.0;
        }
        out[i] = v;
        sum += v; lo = std::min(lo, v); hi = std::max(hi, v); ++valid;
    }
    Value z = Value::object();
    z["index"] = index;
    z["values"] = out;
    z["mean"] = valid > 0 ? sum / valid : 0.0;
    z["min"] = lo;
    z["max"] = hi;
    z["count"] = valid;
    z["engine"] = "C++20/OpenCV";
    return z;
}

static Value vision_compute(const Value& p) {
    std::string op = string(p, "operation", "inspect");
    if (op == "inspect") return vision_inspect(p);
    if (op == "transform") return vision_transform(p);
    if (op == "edges_contours") return vision_edges_contours(p);
    if (op == "morphology") return vision_morphology(p);
    if (op == "segment") return vision_segment(p);
    if (op == "features") return vision_features(p);
    if (op == "object_detect") return vision_object_detect_or_autolabel(p, false);
    if (op == "auto_label") return vision_object_detect_or_autolabel(p, true);
    if (op == "change_detect") return vision_change_detect(p);
    if (op == "spectral_index") return vision_spectral_index(p);
    throw std::invalid_argument("Unknown vision_compute operation: " + op);
}

} // namespace ql_vision
