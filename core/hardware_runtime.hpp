#pragma once

#include <chrono>
#include <cstdlib>
#include <cstring>
#include <thread>
#ifdef _OPENMP
#include <omp.h>
#endif

// Hardware runtime: OpenMP thread budget, memory guard, DXGI enumeration, and DirectCompute (D3D11) GPU kernels.
namespace ql_hw {

struct Budget {
    int max_threads = 1;
    size_t max_memory_mb = 8192;
    bool gpu_enabled = false;
    int gpu_device_index = -1;
};

inline int read_env_int(const char* name, int fallback, int low, int high) {
    const char* raw = std::getenv(name);
    if (!raw || !*raw) return fallback;
    try {
        int val = std::stoi(raw);
        return std::clamp(val, low, high);
    } catch (...) {
        return fallback;
    }
}

inline Budget& current_budget() {
    static Budget budget = [] {
        Budget b;
        int hw_cores = static_cast<int>(std::max(1u, std::thread::hardware_concurrency()));
        b.max_threads = read_env_int("QUANTLAB_MAX_THREADS",
                                     read_env_int("OMP_NUM_THREADS", hw_cores, 1, 256),
                                     1, 256);
        b.max_memory_mb = static_cast<size_t>(read_env_int("QUANTLAB_MAX_MEMORY_MB", 8192, 256, 1048576));
        b.gpu_enabled = read_env_int("QUANTLAB_GPU_ENABLED", 1, 0, 1) != 0;
        b.gpu_device_index = read_env_int("QUANTLAB_GPU_DEVICE", -1, -1, 32);
#ifdef _OPENMP
        omp_set_num_threads(b.max_threads);
#endif
        return b;
    }();
    return budget;
}

inline void check_memory_budget(size_t requested_bytes, const char* context) {
    const size_t limit_bytes = current_budget().max_memory_mb * 1024ULL * 1024ULL;
    require(requested_bytes <= limit_bytes,
            std::string(context) + " exceeds configured memory budget (" +
            std::to_string(current_budget().max_memory_mb) + " MB)");
}

#ifdef _WIN32
using Microsoft::WRL::ComPtr;

struct GpuAdapterInfo {
    int index = 0;
    std::string name;
    size_t dedicated_vram_mb = 0;
    unsigned int vendor_id = 0;
    bool software = false;
};

inline std::string wide_to_utf8(const wchar_t* wstr) {
    if (!wstr || !*wstr) return {};
    int needed = WideCharToMultiByte(CP_UTF8, 0, wstr, -1, nullptr, 0, nullptr, nullptr);
    if (needed <= 1) return {};
    std::string out(static_cast<size_t>(needed - 1), '\0');
    WideCharToMultiByte(CP_UTF8, 0, wstr, -1, out.data(), needed, nullptr, nullptr);
    return out;
}

inline std::vector<GpuAdapterInfo> enumerate_gpus() {
    std::vector<GpuAdapterInfo> list;
    ComPtr<IDXGIFactory1> factory;
    if (FAILED(CreateDXGIFactory1(IID_PPV_ARGS(&factory)))) return list;
    for (UINT i = 0; ; ++i) {
        ComPtr<IDXGIAdapter1> adapter;
        if (factory->EnumAdapters1(i, &adapter) == DXGI_ERROR_NOT_FOUND) break;
        DXGI_ADAPTER_DESC1 desc{};
        if (FAILED(adapter->GetDesc1(&desc))) continue;
        bool sw = (desc.Flags & DXGI_ADAPTER_FLAG_SOFTWARE) != 0;
        if (sw) continue;
        GpuAdapterInfo info;
        info.index = static_cast<int>(list.size());
        info.name = wide_to_utf8(desc.Description);
        info.dedicated_vram_mb = static_cast<size_t>(desc.DedicatedVideoMemory / (1024ULL * 1024ULL));
        info.vendor_id = desc.VendorId;
        info.software = sw;
        list.push_back(std::move(info));
    }
    return list;
}

// Persistent DirectCompute (D3D11 CS 5.0) engine: works natively on AMD, NVIDIA, and Intel GPUs.
class DirectComputeContext {
public:
    bool initialized = false;
    bool available = false;
    std::string adapter_name;
    size_t dedicated_vram_mb = 0;
    ComPtr<ID3D11Device> device;
    ComPtr<ID3D11DeviceContext> ctx;
    ComPtr<ID3D11ComputeShader> mc_shader;
    ComPtr<ID3D11ComputeShader> gram_shader;

    bool ensure_ready() {
        if (initialized) return available;
        initialized = true;
        const Budget& b = current_budget();
        if (!b.gpu_enabled) return false;

        ComPtr<IDXGIFactory1> factory;
        if (FAILED(CreateDXGIFactory1(IID_PPV_ARGS(&factory)))) return false;

        ComPtr<IDXGIAdapter1> chosen;
        size_t best_vram = 0;
        int hw_index = 0;
        for (UINT i = 0; ; ++i) {
            ComPtr<IDXGIAdapter1> adapter;
            if (factory->EnumAdapters1(i, &adapter) == DXGI_ERROR_NOT_FOUND) break;
            DXGI_ADAPTER_DESC1 desc{};
            if (FAILED(adapter->GetDesc1(&desc)) || (desc.Flags & DXGI_ADAPTER_FLAG_SOFTWARE)) continue;
            if (b.gpu_device_index >= 0) {
                if (hw_index == b.gpu_device_index) { chosen = adapter; break; }
            } else {
                size_t vram = static_cast<size_t>(desc.DedicatedVideoMemory);
                if (!chosen || vram > best_vram) { chosen = adapter; best_vram = vram; }
            }
            ++hw_index;
        }
        if (!chosen) return false;

        D3D_FEATURE_LEVEL levels[] = { D3D_FEATURE_LEVEL_11_1, D3D_FEATURE_LEVEL_11_0 };
        D3D_FEATURE_LEVEL actual{};
        HRESULT hr = D3D11CreateDevice(
            chosen.Get(), D3D_DRIVER_TYPE_UNKNOWN, nullptr, 0,
            levels, 2, D3D11_SDK_VERSION, &device, &actual, &ctx);
        if (FAILED(hr) || !device || !ctx) return false;

        DXGI_ADAPTER_DESC1 desc{};
        if (SUCCEEDED(chosen->GetDesc1(&desc))) {
            adapter_name = wide_to_utf8(desc.Description);
            dedicated_vram_mb = static_cast<size_t>(desc.DedicatedVideoMemory / (1024ULL * 1024ULL));
        }

        // Compile HLSL CS 5.0 antithetic GBM Monte Carlo shader (runs on AMD RDNA, NVIDIA, Intel).
        static const char* kMcHlsl = R"(
cbuffer Params : register(b0) {
    float spot;
    float strike;
    float drift;
    float diff;
    float disc;
    uint is_call;
    uint seed;
    uint num_pairs;
};
RWStructuredBuffer<float2> out_stats : register(u0); // (sum_payoff, sum_payoff_sq) per thread

uint pcg_hash(uint v) {
    uint state = v * 747796405u + 2891336453u;
    uint word = ((state >> ((state >> 28u) + 4u)) ^ state) * 277803737u;
    return (word >> 22u) ^ word;
}

float u01(uint h) {
    return (float(h & 0x00FFFFFFu) + 0.5f) / 16777216.0f;
}

[numthreads(256, 1, 1)]
void main(uint3 tid : SV_DispatchThreadID) {
    uint idx = tid.x;
    if (idx >= num_pairs) return;
    uint h1 = pcg_hash(idx * 2u + seed * 1664525u + 1013904223u);
    uint h2 = pcg_hash(h1 ^ 0x9E3779B9u);
    float u1 = max(u01(h1), 1e-7f);
    float u2 = u01(h2);
    float r = sqrt(-2.0f * log(u1));
    float z = r * cos(6.28318530718f * u2);
    float s1 = spot * exp(drift + diff * z);
    float s2 = spot * exp(drift - diff * z);
    float p1 = is_call ? max(s1 - strike, 0.0f) : max(strike - s1, 0.0f);
    float p2 = is_call ? max(s2 - strike, 0.0f) : max(strike - s2, 0.0f);
    float pay = 0.5f * disc * (p1 + p2);
    out_stats[idx] = float2(pay, pay * pay);
}
)";
        ComPtr<ID3DBlob> blob, err;
        hr = D3DCompile(kMcHlsl, std::strlen(kMcHlsl), "mc_gbm.hlsl", nullptr, nullptr,
                        "main", "cs_5_0", D3DCOMPILE_OPTIMIZATION_LEVEL3, 0, &blob, &err);
        if (FAILED(hr) || !blob) return false;
        if (FAILED(device->CreateComputeShader(blob->GetBufferPointer(), blob->GetBufferSize(), nullptr, &mc_shader)))
            return false;

        // Compile HLSL CS 5.0 Gram Matrix (X^T * X) shader for fast covariance/factor cross-products.
        static const char* kGramHlsl = R"(
cbuffer GramParams : register(b0) {
    uint rows;
    uint cols;
    uint pad0;
    uint pad1;
};
StructuredBuffer<float> X : register(t0);
RWStructuredBuffer<float> G : register(u0);

[numthreads(16, 16, 1)]
void main(uint3 tid : SV_DispatchThreadID) {
    uint r = tid.y;
    uint c = tid.x;
    if (r >= cols || c >= cols) return;
    float acc = 0.0f;
    for (uint i = 0; i < rows; ++i) {
        acc += X[i * cols + r] * X[i * cols + c];
    }
    G[r * cols + c] = acc;
}
)";
        ComPtr<ID3DBlob> gblob, gerr;
        hr = D3DCompile(kGramHlsl, std::strlen(kGramHlsl), "gram.hlsl", nullptr, nullptr,
                        "main", "cs_5_0", D3DCOMPILE_OPTIMIZATION_LEVEL3, 0, &gblob, &gerr);
        if (SUCCEEDED(hr) && gblob) {
            device->CreateComputeShader(gblob->GetBufferPointer(), gblob->GetBufferSize(), nullptr, &gram_shader);
        }

        available = true;
        return true;
    }

    bool run_monte_carlo(double spot, double strike, double drift, double diff, double disc,
                         bool is_call, uint32_t seed, uint32_t pairs,
                         double& out_mean, double& out_se) {
        if (!ensure_ready() || !mc_shader || pairs == 0 || pairs > 2000000u) return false;
        struct alignas(16) McConst {
            float spot, strike, drift, diff, disc;
            uint32_t is_call, seed, num_pairs;
        } cb{
            static_cast<float>(spot), static_cast<float>(strike),
            static_cast<float>(drift), static_cast<float>(diff), static_cast<float>(disc),
            is_call ? 1u : 0u, seed, pairs
        };

        D3D11_BUFFER_DESC cbd{};
        cbd.ByteWidth = sizeof(McConst);
        cbd.Usage = D3D11_USAGE_IMMUTABLE;
        cbd.BindFlags = D3D11_BIND_CONSTANT_BUFFER;
        D3D11_SUBRESOURCE_DATA cbData{ &cb, 0, 0 };
        ComPtr<ID3D11Buffer> cbBuf;
        if (FAILED(device->CreateBuffer(&cbd, &cbData, &cbBuf))) return false;

        D3D11_BUFFER_DESC outDesc{};
        outDesc.ByteWidth = pairs * sizeof(float) * 2;
        outDesc.Usage = D3D11_USAGE_DEFAULT;
        outDesc.BindFlags = D3D11_BIND_UNORDERED_ACCESS;
        outDesc.MiscFlags = D3D11_RESOURCE_MISC_BUFFER_STRUCTURED;
        outDesc.StructureByteStride = sizeof(float) * 2;
        ComPtr<ID3D11Buffer> gpuBuf;
        if (FAILED(device->CreateBuffer(&outDesc, nullptr, &gpuBuf))) return false;

        D3D11_UNORDERED_ACCESS_VIEW_DESC uavDesc{};
        uavDesc.ViewDimension = D3D11_UAV_DIMENSION_BUFFER;
        uavDesc.Format = DXGI_FORMAT_UNKNOWN;
        uavDesc.Buffer.NumElements = pairs;
        ComPtr<ID3D11UnorderedAccessView> uav;
        if (FAILED(device->CreateUnorderedAccessView(gpuBuf.Get(), &uavDesc, &uav))) return false;

        D3D11_BUFFER_DESC stageDesc = outDesc;
        stageDesc.Usage = D3D11_USAGE_STAGING;
        stageDesc.BindFlags = 0;
        stageDesc.CPUAccessFlags = D3D11_CPU_ACCESS_READ;
        ComPtr<ID3D11Buffer> stageBuf;
        if (FAILED(device->CreateBuffer(&stageDesc, nullptr, &stageBuf))) return false;

        ctx->CSSetShader(mc_shader.Get(), nullptr, 0);
        ID3D11Buffer* cbs[] = { cbBuf.Get() };
        ctx->CSSetConstantBuffers(0, 1, cbs);
        ID3D11UnorderedAccessView* uavs[] = { uav.Get() };
        ctx->CSSetUnorderedAccessViews(0, 1, uavs, nullptr);
        UINT groups = (pairs + 255u) / 256u;
        ctx->Dispatch(groups, 1, 1);

        ID3D11UnorderedAccessView* nullUav[] = { nullptr };
        ctx->CSSetUnorderedAccessViews(0, 1, nullUav, nullptr);
        ctx->CopyResource(stageBuf.Get(), gpuBuf.Get());

        D3D11_MAPPED_SUBRESOURCE mapped{};
        if (FAILED(ctx->Map(stageBuf.Get(), 0, D3D11_MAP_READ, 0, &mapped))) return false;
        const float* ptr = static_cast<const float*>(mapped.pData);
        double sum = 0.0, sum_sq = 0.0;
        for (uint32_t i = 0; i < pairs; ++i) {
            double p = static_cast<double>(ptr[i * 2]);
            sum += p;
            sum_sq += p * p;
        }
        ctx->Unmap(stageBuf.Get(), 0);
        out_mean = sum / static_cast<double>(pairs);
        double var = std::max(0.0, (sum_sq - sum * out_mean) / std::max(1.0, static_cast<double>(pairs - 1)));
        out_se = std::sqrt(var / static_cast<double>(pairs));
        return std::isfinite(out_mean) && std::isfinite(out_se);
    }
};

inline DirectComputeContext& gpu_context() {
    static DirectComputeContext instance;
    return instance;
}
#endif

inline Value hardware_info(const Value&) {
    const Budget& b = current_budget();
    Value out = Value::object();
    out["logical_cores"] = static_cast<double>(std::max(1u, std::thread::hardware_concurrency()));
    out["configured_threads"] = b.max_threads;
    out["configured_memory_mb"] = static_cast<double>(b.max_memory_mb);
    out["gpu_enabled"] = b.gpu_enabled;
    out["gpu_device_index"] = b.gpu_device_index;
#ifdef _OPENMP
    out["openmp_enabled"] = true;
    out["openmp_max_threads"] = omp_get_max_threads();
#else
    out["openmp_enabled"] = false;
    out["openmp_max_threads"] = 1;
#endif
#ifdef __AVX2__
    out["simd"] = "AVX2";
#else
    out["simd"] = "SSE2/x64";
#endif
    Value gpus = Value::array();
#ifdef _WIN32
    auto adapters = enumerate_gpus();
    for (const auto& a : adapters) {
        Value item = Value::object();
        item["index"] = a.index;
        item["name"] = a.name;
        item["dedicated_vram_mb"] = static_cast<double>(a.dedicated_vram_mb);
        item["vendor_id"] = static_cast<double>(a.vendor_id);
        item["backend"] = "DirectCompute (D3D11)";
        gpus.a.push_back(item);
    }
    auto& dc = gpu_context();
    bool ready = b.gpu_enabled && dc.ensure_ready();
    out["directcompute_ready"] = ready;
    out["active_gpu"] = ready ? Value(dc.adapter_name) : Value("CPU Only");
#else
    out["directcompute_ready"] = false;
    out["active_gpu"] = "CPU Only";
#endif
    out["gpus"] = gpus;
    return out;
}

inline Value gpu_benchmark(const Value& p) {
    int paths = integer(p, "paths", 400000, 10000, 2000000);
    if (paths % 2 != 0) ++paths;
    const uint32_t pairs = static_cast<uint32_t>(paths / 2);
    const double s = 100.0, k = 100.0, r = 0.05, v = 0.20, t = 1.0;
    const double drift = (r - 0.5 * v * v) * t, diff = v * std::sqrt(t), disc = std::exp(-r * t);

    // CPU OpenMP timed run
    auto t0 = std::chrono::steady_clock::now();
    double cpu_sum = 0.0;
#ifdef _OPENMP
#pragma omp parallel for reduction(+:cpu_sum) schedule(static)
#endif
    for (int i = 0; i < static_cast<int>(pairs); ++i) {
        uint32_t h1 = static_cast<uint32_t>(i) * 2u + 42u * 1664525u + 1013904223u;
        h1 = h1 * 747796405u + 2891336453u;
        h1 = ((h1 >> ((h1 >> 28u) + 4u)) ^ h1) * 277803737u;
        h1 = (h1 >> 22u) ^ h1;
        uint32_t h2 = (h1 ^ 0x9E3779B9u) * 747796405u + 2891336453u;
        h2 = ((h2 >> ((h2 >> 28u) + 4u)) ^ h2) * 277803737u;
        h2 = (h2 >> 22u) ^ h2;
        double u1 = std::max((static_cast<double>(h1 & 0x00FFFFFFu) + 0.5) / 16777216.0, 1e-7);
        double u2 = (static_cast<double>(h2 & 0x00FFFFFFu) + 0.5) / 16777216.0;
        double z = std::sqrt(-2.0 * std::log(u1)) * std::cos(6.283185307179586 * u2);
        double p1 = std::max(s * std::exp(drift + diff * z) - k, 0.0);
        double p2 = std::max(s * std::exp(drift - diff * z) - k, 0.0);
        cpu_sum += 0.5 * disc * (p1 + p2);
    }
    auto t1 = std::chrono::steady_clock::now();
    double cpu_ms = std::chrono::duration<double, std::milli>(t1 - t0).count();
    double cpu_price = cpu_sum / static_cast<double>(pairs);

    Value out = Value::object();
    out["paths"] = paths;
    out["cpu_threads"] = current_budget().max_threads;
    out["cpu_openmp_ms"] = cpu_ms;
    out["cpu_price"] = cpu_price;
    out["analytic_bs_price"] = bs_price(Option(Value::object()));

#ifdef _WIN32
    auto& dc = gpu_context();
    if (current_budget().gpu_enabled && dc.ensure_ready()) {
        double gpu_mean = 0.0, gpu_se = 0.0;
        // Warmup shader pipeline once
        dc.run_monte_carlo(s, k, drift, diff, disc, true, 42u, 1024u, gpu_mean, gpu_se);
        auto g0 = std::chrono::steady_clock::now();
        bool ok = dc.run_monte_carlo(s, k, drift, diff, disc, true, 42u, pairs, gpu_mean, gpu_se);
        auto g1 = std::chrono::steady_clock::now();
        double gpu_ms = std::chrono::duration<double, std::milli>(g1 - g0).count();
        out["gpu_used"] = ok;
        out["gpu_adapter"] = dc.adapter_name;
        out["gpu_directcompute_ms"] = ok ? Value(gpu_ms) : Value();
        out["gpu_price"] = ok ? Value(gpu_mean) : Value();
        out["gpu_standard_error"] = ok ? Value(gpu_se) : Value();
        out["gpu_speedup_vs_cpu"] = (ok && gpu_ms > 0) ? Value(cpu_ms / gpu_ms) : Value();
    } else {
        out["gpu_used"] = false;
        out["gpu_adapter"] = "CPU Only";
    }
#else
    out["gpu_used"] = false;
#endif
    return out;
}

} // namespace ql_hw
