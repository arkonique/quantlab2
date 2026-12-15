#pragma once
#include "quantlab2.h"
#include <stdexcept>
#include <string>
#include <string_view>
#include <utility>

namespace quantlab2 {

class Error : public std::runtime_error {
public:
    Error(ql2_status status, std::string payload): std::runtime_error(payload), status_(status) {}
    ql2_status status() const noexcept { return status_; }
private:
    ql2_status status_;
};

namespace detail {
struct Buffer {
    ql2_buffer value{nullptr, 0};
    ~Buffer() { ql2_buffer_free(&value); }
    std::string result(ql2_status status) const {
        std::string text = value.data ? std::string(value.data, value.size) : std::string();
        if (status != QL2_OK) throw Error(status, text.empty() ? "QuantLab2 operation failed" : text);
        return text;
    }
};
inline std::string quote(std::string_view value) {
    constexpr char hex[]="0123456789abcdef";
    std::string output="\"";
    for (unsigned char c:value) {
        if (c=='"' || c=='\\') { output+='\\'; output+=char(c); }
        else if(c<32) { output+="\\u00"; output+=hex[c>>4]; output+=hex[c&15]; }
        else output+=char(c);
    }
    output+='"';
    return output;
}
}

class Engine {
public:
    static std::string evaluate(std::string_view request) {
        detail::Buffer buffer;
        auto status=ql2_evaluate_json(request.data(), request.size(), &buffer.value);
        return buffer.result(status);
    }
    static std::string call(std::string_view method, std::string_view params_json="{}") {
        return evaluate("{\"method\":"+detail::quote(method)+",\"params\":"+std::string(params_json)+"}");
    }
};

class PlatformClient {
public:
    PlatformClient(const std::string& python_executable, const std::string& home, uint32_t timeout_ms=120000) {
        ql2_platform_options options{sizeof(ql2_platform_options), timeout_ms, python_executable.c_str(), home.c_str()};
        detail::Buffer error;
        auto status=ql2_platform_open(&options, &platform_, &error.value);
        error.result(status);
    }
    ~PlatformClient() { ql2_platform_close(platform_); }
    PlatformClient(const PlatformClient&)=delete;
    PlatformClient& operator=(const PlatformClient&)=delete;
    PlatformClient(PlatformClient&& other) noexcept: platform_(std::exchange(other.platform_,nullptr)) {}
    PlatformClient& operator=(PlatformClient&& other) noexcept {
        if(this!=&other) { ql2_platform_close(platform_); platform_=std::exchange(other.platform_,nullptr); }
        return *this;
    }
    std::string call(const std::string& method, const std::string& args_json="[]", const std::string& kwargs_json="{}") {
        detail::Buffer output;
        auto status=ql2_platform_call(platform_,method.c_str(),args_json.c_str(),kwargs_json.c_str(),&output.value);
        return output.result(status);
    }
private:
    ql2_platform* platform_=nullptr;
};

}
