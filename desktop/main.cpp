#define NOMINMAX
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <windowsx.h>
#include <shellapi.h>
#include <shlobj.h>
#include <shobjidl.h>
#include <winhttp.h>
#include <bcrypt.h>
#include <dwmapi.h>
#include <wrl.h>
#include <WebView2.h>
#include <algorithm>
#include <chrono>
#include <filesystem>
#include <fstream>
#include <stdexcept>
#include <string>
#include <vector>
#include "installed_settings.hpp"

using Microsoft::WRL::ComPtr;
using Microsoft::WRL::Callback;
namespace fs = std::filesystem;

namespace {
constexpr wchar_t kRuntimeUrl[] = L"https://developer.microsoft.com/en-us/microsoft-edge/webview2/";
constexpr wchar_t kAppUserModelId[] = L"QuantLab2.Desktop";
constexpr UINT kPollTimer = 1;

void RegisterDesktopAppId(const fs::path& appRoot) {
    SetCurrentProcessExplicitAppUserModelID(kAppUserModelId);
    HKEY key = nullptr;
    if (RegCreateKeyExW(HKEY_CURRENT_USER, L"Software\\Classes\\AppUserModelId\\QuantLab2.Desktop",
                        0, nullptr, 0, KEY_SET_VALUE, nullptr, &key, nullptr) == ERROR_SUCCESS) {
        const wchar_t display[] = L"QuantLab2";
        RegSetValueExW(key, L"DisplayName", 0, REG_SZ, reinterpret_cast<const BYTE*>(display), sizeof(display));
        fs::path ico = appRoot / L"desktop" / L"quantlab2.ico";
        if (fs::is_regular_file(ico)) {
            std::wstring uri = ico.wstring();
            RegSetValueExW(key, L"IconUri", 0, REG_SZ, reinterpret_cast<const BYTE*>(uri.c_str()),
                           static_cast<DWORD>((uri.size() + 1) * sizeof(wchar_t)));
        }
        RegCloseKey(key);
    }
}

struct Handle {
    HANDLE value = nullptr;
    Handle() = default;
    explicit Handle(HANDLE h) : value(h) {}
    ~Handle() { reset(); }
    Handle(const Handle&) = delete;
    Handle& operator=(const Handle&) = delete;
    void reset(HANDLE h = nullptr) { if (value && value != INVALID_HANDLE_VALUE) CloseHandle(value); value = h; }
};

std::wstring Utf8(const std::string& text) {
    const int size = MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS, text.data(), static_cast<int>(text.size()), nullptr, 0);
    if (!size) return {};
    std::wstring result(static_cast<size_t>(size), L'\0');
    MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS, text.data(), static_cast<int>(text.size()), result.data(), size);
    return result;
}

std::wstring Quote(const std::wstring& input) {
    std::wstring result = L"\"";
    size_t slashes = 0;
    for (wchar_t c : input) {
        if (c == L'\\') { ++slashes; continue; }
        if (c == L'\"') { result.append(slashes * 2 + 1, L'\\'); result += c; }
        else { result.append(slashes, L'\\'); result += c; }
        slashes = 0;
    }
    result.append(slashes * 2, L'\\');
    return result + L"\"";
}

std::wstring BackendCommand(const fs::path& python, const fs::path& home) {
    // Keep cwd on sys.path for the installed application, while ignoring
    // inherited PYTHONHOME/PYTHONPATH and user-site packages. UTF-8 also keeps
    // the private bootstrap pipe independent of the Windows console locale.
    return Quote(python.wstring()) + L" -E -s -X utf8 -u -m quantlab --home " + Quote(home.wstring()) + L" serve --port 0";
}

int StartupShow(int requested) {
    switch (requested) {
    case SW_HIDE: case SW_SHOWMINIMIZED: case SW_MINIMIZE: case SW_SHOWMINNOACTIVE: case SW_FORCEMINIMIZE:
        return SW_SHOWNORMAL;
    default: return requested;
    }
}

fs::path Executable() {
    std::wstring result(32768, L'\0');
    DWORD size = GetModuleFileNameW(nullptr, result.data(), static_cast<DWORD>(result.size()));
    if (!size || size == result.size()) throw std::runtime_error("Executable path unavailable");
    result.resize(size); return fs::path(result);
}

fs::path LocalAppData() {
    PWSTR raw = nullptr;
    if (FAILED(SHGetKnownFolderPath(FOLDERID_LocalAppData, KF_FLAG_CREATE, nullptr, &raw)))
        throw std::runtime_error("Local application data is unavailable");
    fs::path result(raw); CoTaskMemFree(raw); return result;
}

fs::path FindPython(const fs::path& root, const std::wstring& configured) {
    if (!configured.empty()) {
        fs::path path = fs::absolute(configured);
        if (!fs::is_regular_file(path)) throw std::runtime_error("Configured Python is unavailable");
        return path;
    }
    for (const auto& relative : {L".venv\\Scripts\\python.exe", L"venv\\Scripts\\python.exe", L"runtime\\python.exe"}) {
        auto candidate = root / relative;
        if (fs::is_regular_file(candidate)) return candidate;
    }
    // Search PATH while skipping Microsoft Store WindowsApps redirect stubs.
    wchar_t pathEnv[32768]{};
    DWORD len = GetEnvironmentVariableW(L"PATH", pathEnv, 32768);
    if (len > 0 && len < 32768) {
        std::wstring all(pathEnv, len);
        size_t pos = 0;
        while (pos <= all.size()) {
            size_t next = all.find(L';', pos);
            std::wstring dir = all.substr(pos, next == std::wstring::npos ? std::wstring::npos : next - pos);
            if (!dir.empty()) {
                std::wstring lower = dir;
                std::transform(lower.begin(), lower.end(), lower.begin(), [](wchar_t c) { return static_cast<wchar_t>(towlower(c)); });
                if (lower.find(L"windowsapps") == std::wstring::npos) {
                    fs::path cand = fs::path(dir) / L"python.exe";
                    std::error_code ec;
                    if (fs::is_regular_file(cand, ec)) return cand;
                }
            }
            if (next == std::wstring::npos) break;
            pos = next + 1;
        }
    }
    std::wstring found(32768, L'\0');
    DWORD size = SearchPathW(nullptr, L"python.exe", nullptr, static_cast<DWORD>(found.size()), found.data(), nullptr);
    if (!size || size >= found.size()) throw std::runtime_error("Python is unavailable");
    found.resize(size); return fs::path(found);
}

std::wstring StateKey(const fs::path& home) {
    auto text = fs::weakly_canonical(home).wstring();
    std::transform(text.begin(), text.end(), text.begin(), [](wchar_t c) { return static_cast<wchar_t>(towlower(c)); });
    BCRYPT_ALG_HANDLE algorithm = nullptr;
    if (BCryptOpenAlgorithmProvider(&algorithm, BCRYPT_SHA256_ALGORITHM, nullptr, 0) < 0)
        throw std::runtime_error("Profile identity unavailable");
    unsigned char digest[32]{};
    NTSTATUS result = BCryptHash(algorithm, nullptr, 0, reinterpret_cast<PUCHAR>(text.data()),
                                static_cast<ULONG>(text.size() * sizeof(wchar_t)), digest, sizeof(digest));
    BCryptCloseAlgorithmProvider(algorithm, 0);
    if (result < 0) throw std::runtime_error("Profile identity unavailable");
    constexpr wchar_t hex[] = L"0123456789abcdef";
    std::wstring key;
    for (unsigned char byte : digest) { key += hex[byte >> 4]; key += hex[byte & 15]; }
    return key;
}

struct Url {
    INTERNET_SCHEME scheme = static_cast<INTERNET_SCHEME>(0);
    INTERNET_PORT port = 0;
    std::wstring host, path, extra;
    bool valid = false;
};

Url ParseUrl(const std::wstring& value) {
    Url result;
    if (value.empty() || std::any_of(value.begin(), value.end(), [](wchar_t c) { return c <= 32 || c == L'\\'; })) return result;
    URL_COMPONENTS parts{}; parts.dwStructSize = sizeof(parts);
    parts.dwSchemeLength = parts.dwHostNameLength = parts.dwUserNameLength = parts.dwPasswordLength = parts.dwUrlPathLength = parts.dwExtraInfoLength = static_cast<DWORD>(-1);
    if (!WinHttpCrackUrl(value.c_str(), static_cast<DWORD>(value.size()), 0, &parts) || parts.dwUserNameLength || parts.dwPasswordLength) return result;
    result.scheme = parts.nScheme; result.port = parts.nPort;
    result.host.assign(parts.lpszHostName, parts.dwHostNameLength);
    if (parts.dwUrlPathLength) result.path.assign(parts.lpszUrlPath, parts.dwUrlPathLength);
    if (parts.dwExtraInfoLength) result.extra.assign(parts.lpszExtraInfo, parts.dwExtraInfoLength);
    std::transform(result.host.begin(), result.host.end(), result.host.begin(), [](wchar_t c) { return static_cast<wchar_t>(towlower(c)); });
    result.valid = !result.host.empty(); return result;
}

bool SameOrigin(const std::wstring& value, INTERNET_PORT port) {
    const auto url = ParseUrl(value);
    return url.valid && url.scheme == INTERNET_SCHEME_HTTP && url.host == L"127.0.0.1" && url.port == port;
}

bool ExternalHttps(const std::wstring& value) {
    const auto url = ParseUrl(value); return url.valid && url.scheme == INTERNET_SCHEME_HTTPS;
}

bool LaunchUrl(const std::wstring& value, INTERNET_PORT& port) {
    const auto url = ParseUrl(value);
    constexpr wchar_t prefix[] = L"?launch=";
    if (!url.valid || url.scheme != INTERNET_SCHEME_HTTP || url.host != L"127.0.0.1" || !url.port || url.path != L"/"
            || url.extra.rfind(prefix, 0) != 0 || url.extra.size() < 32 || url.extra.size() > 160) return false;
    auto ticket = url.extra.substr(8);
    if (!std::all_of(ticket.begin(), ticket.end(), [](wchar_t c) { return (c >= L'a' && c <= L'z') || (c >= L'A' && c <= L'Z') || (c >= L'0' && c <= L'9') || c == L'_' || c == L'-'; })) return false;
    port = url.port; return true;
}

struct Options {
    fs::path root, home, python, profile;
    bool selfTest = false;
};

Options ReadOptions() {
    int count = 0; LPWSTR* args = CommandLineToArgvW(GetCommandLineW(), &count);
    if (!args) throw std::runtime_error("Arguments unavailable");
    Options result; std::wstring python;
    try {
        for (int i = 1; i < count; ++i) {
            std::wstring name(args[i]);
            if (name == L"--self-test") { result.selfTest = true; continue; }
            if (i + 1 == count) throw std::runtime_error("An option value is missing");
            if (name == L"--home") result.home = args[++i];
            else if (name == L"--app-root") result.root = args[++i];
            else if (name == L"--python") python = args[++i];
            else throw std::runtime_error("Unknown desktop option");
        }
        LocalFree(args);
    } catch (...) { LocalFree(args); throw; }
    if (result.root.empty()) {
        result.root = Executable().parent_path();
        if (!fs::is_directory(result.root / L"quantlab")) result.root = result.root.parent_path();
    }
    result.root = fs::absolute(result.root);
    if (!fs::is_regular_file(result.root / L"quantlab" / L"__main__.py") || !fs::is_regular_file(result.root / L"web" / L"index.html"))
        throw std::runtime_error("QuantLab2 application files are unavailable");
    if (result.home.empty()) {
        wchar_t home[32768]{}; DWORD length = GetEnvironmentVariableW(L"QUANTLAB_HOME", home, 32768);
        if (length >= 32768) throw std::runtime_error("The selected user-folder path is too long");
        if (length) result.home = fs::path(home);
        else {
            const auto settings = result.root / L"quantlab-installed.json";
            if (fs::exists(settings)) {
                const DWORD attributes = GetFileAttributesW(settings.c_str());
                if (attributes == INVALID_FILE_ATTRIBUTES || (attributes & FILE_ATTRIBUTE_REPARSE_POINT)
                        || !fs::is_regular_file(settings) || fs::file_size(settings) > 16384)
                    throw std::runtime_error("Installed user-folder settings are unreadable or too large");
                std::ifstream input(settings, std::ios::binary);
                if (!input) throw std::runtime_error("Installed user-folder settings could not be opened");
                std::string bytes((std::istreambuf_iterator<char>(input)), std::istreambuf_iterator<char>());
                result.home = ParseInstalledHome(Utf8(bytes));
            } else result.home = LocalAppData() / L"QuantLab2" / L"state";
        }
    }
    result.home = fs::absolute(result.home);
    result.python = FindPython(result.root, python);
    result.profile = LocalAppData() / L"QuantLab2" / L"WebView2" / StateKey(result.home);
    return result;
}

struct App {
    Options options;
    HWND window = nullptr;
    Handle job, process, output;
    ComPtr<ICoreWebView2Controller> controller;
    ComPtr<ICoreWebView2> web;
    std::wstring launch, message = L"Starting local service…";
    std::string pending;
    INTERNET_PORT port = 0;
    bool closing = false, failed = false;
    void Stop() {
        if (controller) controller->Close();
        web.Reset(); controller.Reset();
        job.reset(); // JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE: only our process tree.
        process.reset(); output.reset();
    }
    void Error(const wchar_t* text) {
        if (closing || failed) return;
        failed = true; message = text; InvalidateRect(window, nullptr, TRUE);
        MessageBoxW(window, text, L"QuantLab2", MB_OK | MB_ICONERROR);
    }
    void Resize() {
        if (controller && window) {
            RECT bounds{};
            GetClientRect(window, &bounds);
            controller->put_Bounds(bounds);
            if (web) {
                std::wstring script = IsZoomed(window)
                    ? L"if(document.documentElement){document.documentElement.dataset.qlDesktop='1';document.documentElement.dataset.qlMaximized='1';}window.dispatchEvent(new CustomEvent('ql-window-state',{detail:{maximized:true}}));"
                    : L"if(document.documentElement){document.documentElement.dataset.qlDesktop='1';document.documentElement.dataset.qlMaximized='0';}window.dispatchEvent(new CustomEvent('ql-window-state',{detail:{maximized:false}}));";
                web->ExecuteScript(script.c_str(), nullptr);
            }
        }
    }
    void Drain() {
        if (!output.value) return;
        DWORD available = 0;
        while (PeekNamedPipe(output.value, nullptr, 0, nullptr, &available, nullptr) && available) {
            char buffer[4096]; DWORD read = 0;
            if (!ReadFile(output.value, buffer, std::min(available, static_cast<DWORD>(sizeof(buffer))), &read, nullptr) || !read) break;
            if (!launch.empty()) continue; // Discard private output; never log it.
            pending.append(buffer, read);
            size_t end;
            while ((end = pending.find('\n')) != std::string::npos) {
                std::string line = pending.substr(0, end); pending.erase(0, end + 1);
                if (!line.empty() && line.back() == '\r') line.pop_back();
                constexpr char prefix[] = "Open this one-use launch URL: ";
                if (line.rfind(prefix, 0) == 0) {
                    auto candidate = Utf8(line.substr(sizeof(prefix) - 1));
                    if (LaunchUrl(candidate, port)) { launch = std::move(candidate); pending.clear(); break; }
                }
            }
            if (pending.size() > 8192) pending.clear();
        }
    }
    void StartBackend() {
        fs::create_directories(options.home);
        SECURITY_ATTRIBUTES inherit{sizeof(inherit), nullptr, TRUE};
        HANDLE read = nullptr, write = nullptr;
        if (!CreatePipe(&read, &write, &inherit, 0)) throw std::runtime_error("Private service pipe unavailable");
        output.reset(read); Handle writer(write);
        if (!SetHandleInformation(output.value, HANDLE_FLAG_INHERIT, 0)) throw std::runtime_error("Private pipe isolation unavailable");
        Handle input(CreateFileW(L"NUL", GENERIC_READ, FILE_SHARE_READ | FILE_SHARE_WRITE, &inherit, OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL, nullptr));
        if (input.value == INVALID_HANDLE_VALUE) throw std::runtime_error("Service input unavailable");
        job.reset(CreateJobObjectW(nullptr, nullptr));
        JOBOBJECT_EXTENDED_LIMIT_INFORMATION limits{}; limits.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE;
        if (!job.value || !SetInformationJobObject(job.value, JobObjectExtendedLimitInformation, &limits, sizeof(limits))) throw std::runtime_error("Service ownership unavailable");
        STARTUPINFOEXW info{}; info.StartupInfo.cb = sizeof(info);
        info.StartupInfo.dwFlags = STARTF_USESTDHANDLES;
        info.StartupInfo.hStdOutput = info.StartupInfo.hStdError = writer.value; info.StartupInfo.hStdInput = input.value;
        SIZE_T bytes = 0; InitializeProcThreadAttributeList(nullptr, 1, 0, &bytes);
        std::vector<unsigned char> attributes(bytes);
        info.lpAttributeList = reinterpret_cast<PPROC_THREAD_ATTRIBUTE_LIST>(attributes.data());
        if (!InitializeProcThreadAttributeList(info.lpAttributeList, 1, 0, &bytes)) throw std::runtime_error("Service handle isolation unavailable");
        HANDLE allowed[] = {writer.value, input.value};
        if (!UpdateProcThreadAttribute(info.lpAttributeList, 0, PROC_THREAD_ATTRIBUTE_HANDLE_LIST, allowed, sizeof(allowed), nullptr, nullptr)) {
            DeleteProcThreadAttributeList(info.lpAttributeList); throw std::runtime_error("Service handle isolation unavailable");
        }
        auto command = BackendCommand(options.python, options.home);
        PROCESS_INFORMATION child{};
        BOOL created = CreateProcessW(options.python.c_str(), command.data(), nullptr, nullptr, TRUE,
            CREATE_NO_WINDOW | CREATE_SUSPENDED | EXTENDED_STARTUPINFO_PRESENT, nullptr, options.root.c_str(), &info.StartupInfo, &child);
        DeleteProcThreadAttributeList(info.lpAttributeList);
        if (!created) throw std::runtime_error("Local service could not start");
        process.reset(child.hProcess); Handle thread(child.hThread);
        if (!AssignProcessToJobObject(job.value, process.value)) { TerminateProcess(process.value, 1); throw std::runtime_error("Local service ownership could not be established"); }
        if (ResumeThread(thread.value) == static_cast<DWORD>(-1)) throw std::runtime_error("Local service could not resume");
        writer.reset();
        auto deadline = std::chrono::steady_clock::now() + std::chrono::seconds(45);
        while (launch.empty() && !closing && std::chrono::steady_clock::now() < deadline) {
            Drain();
            if (WaitForSingleObject(process.value, 0) == WAIT_OBJECT_0) break;
            MSG msg{}; while (PeekMessageW(&msg, nullptr, 0, 0, PM_REMOVE)) {
                if (msg.message == WM_QUIT) { closing = true; break; }
                TranslateMessage(&msg); DispatchMessageW(&msg);
            }
            if (!closing) MsgWaitForMultipleObjects(0, nullptr, FALSE, 40, QS_ALLINPUT);
        }
        pending.clear();
        if (!closing && launch.empty()) throw std::runtime_error("Local service did not become ready");
    }
    void OpenExternal(const std::wstring& uri, BOOL userInitiated) {
        if (userInitiated && ExternalHttps(uri)) ShellExecuteW(window, L"open", uri.c_str(), nullptr, nullptr, SW_SHOWNORMAL);
    }
    void StartWebView() {
        fs::create_directories(options.profile);
        auto result = CreateCoreWebView2EnvironmentWithOptions(nullptr, options.profile.c_str(), nullptr,
            Callback<ICoreWebView2CreateCoreWebView2EnvironmentCompletedHandler>([this](HRESULT hr, ICoreWebView2Environment* environment) -> HRESULT {
                if (closing) return S_OK;
                if (FAILED(hr) || !environment) { Error(L"The desktop view could not start. Update Microsoft Edge WebView2 Runtime."); return S_OK; }
                return environment->CreateCoreWebView2Controller(window,
                    Callback<ICoreWebView2CreateCoreWebView2ControllerCompletedHandler>([this](HRESULT error, ICoreWebView2Controller* created) -> HRESULT {
                        if (closing) return S_OK;
                        if (FAILED(error) || !created) { Error(L"The desktop view could not open. Restart QuantLab2."); return S_OK; }
                        controller = created; controller->get_CoreWebView2(&web);
                        if (!web) { Error(L"The desktop view is unavailable."); return S_OK; }
                        ComPtr<ICoreWebView2Settings> settings; web->get_Settings(&settings);
                        settings->put_AreHostObjectsAllowed(FALSE); settings->put_IsWebMessageEnabled(TRUE);
                        settings->put_AreDevToolsEnabled(FALSE); settings->put_IsStatusBarEnabled(FALSE);
                        settings->put_AreDefaultContextMenusEnabled(FALSE);
                        ComPtr<ICoreWebView2Settings4> privateSettings;
                        if (SUCCEEDED(settings.As(&privateSettings))) {
                            privateSettings->put_IsPasswordAutosaveEnabled(FALSE); privateSettings->put_IsGeneralAutofillEnabled(FALSE);
                        }
                        ComPtr<ICoreWebView2Settings9> ncSettings;
                        if (SUCCEEDED(settings.As(&ncSettings))) {
                            ncSettings->put_IsNonClientRegionSupportEnabled(TRUE);
                        }
                        web->AddScriptToExecuteOnDocumentCreated(
                            L"window.__qlDesktop=true;"
                            L"(function(){var m=function(){if(document.documentElement)document.documentElement.dataset.qlDesktop='1';};"
                            L"m();document.addEventListener('DOMContentLoaded',m);})();",
                            nullptr);
                        EventRegistrationToken registration{};
                        web->add_WebMessageReceived(Callback<ICoreWebView2WebMessageReceivedEventHandler>([this](ICoreWebView2*, ICoreWebView2WebMessageReceivedEventArgs* args) -> HRESULT {
                            LPWSTR src = nullptr; args->get_Source(&src); std::wstring source(src ? src : L""); CoTaskMemFree(src);
                            if (!SameOrigin(source, port)) return S_OK;
                            LPWSTR raw = nullptr;
                            if (FAILED(args->TryGetWebMessageAsString(&raw)) || !raw) { if (raw) CoTaskMemFree(raw); return S_OK; }
                            std::wstring cmd(raw); CoTaskMemFree(raw);
                            if (cmd == L"minimize") ShowWindow(window, SW_MINIMIZE);
                            else if (cmd == L"maximize") ShowWindow(window, IsZoomed(window) ? SW_RESTORE : SW_MAXIMIZE);
                            else if (cmd == L"close") PostMessageW(window, WM_CLOSE, 0, 0);
                            else if (cmd == L"reload" && web) web->Reload();
                            else if (cmd == L"drag") {
                                ReleaseCapture();
                                PostMessageW(window, WM_SYSCOMMAND, SC_MOVE | HTCAPTION, 0);
                            }
                            return S_OK;
                        }).Get(), &registration);
                        auto navigation = Callback<ICoreWebView2NavigationStartingEventHandler>([this](ICoreWebView2*, ICoreWebView2NavigationStartingEventArgs* args) -> HRESULT {
                            LPWSTR value = nullptr; args->get_Uri(&value); std::wstring uri(value ? value : L""); CoTaskMemFree(value);
                            if (!SameOrigin(uri, port)) { args->put_Cancel(TRUE); BOOL user = FALSE; args->get_IsUserInitiated(&user); OpenExternal(uri, user); }
                            return S_OK;
                        });
                        web->add_NavigationStarting(navigation.Get(), &registration); web->add_FrameNavigationStarting(navigation.Get(), &registration);
                        web->add_NewWindowRequested(Callback<ICoreWebView2NewWindowRequestedEventHandler>([this](ICoreWebView2*, ICoreWebView2NewWindowRequestedEventArgs* args) -> HRESULT {
                            args->put_Handled(TRUE); LPWSTR value = nullptr; args->get_Uri(&value); std::wstring uri(value ? value : L""); CoTaskMemFree(value);
                            BOOL user = FALSE; args->get_IsUserInitiated(&user);
                            if (user && SameOrigin(uri, port)) web->Navigate(uri.c_str()); else OpenExternal(uri, user);
                            return S_OK;
                        }).Get(), &registration);
                        web->add_PermissionRequested(Callback<ICoreWebView2PermissionRequestedEventHandler>([](ICoreWebView2*, ICoreWebView2PermissionRequestedEventArgs* args) -> HRESULT {
                            return args->put_State(COREWEBVIEW2_PERMISSION_STATE_DENY);
                        }).Get(), &registration);
                        web->add_ProcessFailed(Callback<ICoreWebView2ProcessFailedEventHandler>([this](ICoreWebView2*, ICoreWebView2ProcessFailedEventArgs*) -> HRESULT {
                            Error(L"The desktop view stopped. Close and reopen QuantLab2; your saved state is retained."); return S_OK;
                        }).Get(), &registration);
                        Resize(); controller->put_IsVisible(TRUE); web->Navigate(launch.c_str());
                        std::fill(launch.begin(), launch.end(), L'\0'); launch.clear();
                        message.clear(); return S_OK;
                    }).Get());
            }).Get());
        if (FAILED(result)) Error(L"The desktop view could not initialize. Update Microsoft Edge WebView2 Runtime.");
    }
};

App* current = nullptr;

LRESULT CALLBACK WindowProc(HWND window, UINT message, WPARAM wparam, LPARAM lparam) {
    switch (message) {
    case WM_NCCALCSIZE:
        if (wparam == TRUE) {
            auto* params = reinterpret_cast<NCCALCSIZE_PARAMS*>(lparam);
            UINT dpi = GetDpiForWindow(window);
            int padX = GetSystemMetricsForDpi(SM_CXFRAME, dpi) + GetSystemMetricsForDpi(SM_CXPADDEDBORDER, dpi);
            int padY = GetSystemMetricsForDpi(SM_CYFRAME, dpi) + GetSystemMetricsForDpi(SM_CXPADDEDBORDER, dpi);
            params->rgrc[0].left += padX;
            params->rgrc[0].right -= padX;
            params->rgrc[0].bottom -= padY;
            if (IsZoomed(window)) {
                params->rgrc[0].top += padY;
            }
            return 0;
        }
        return 0;
    case WM_NCHITTEST: {
        if (IsZoomed(window)) return HTCLIENT;
        RECT rc{};
        GetWindowRect(window, &rc);
        POINT pt{GET_X_LPARAM(lparam), GET_Y_LPARAM(lparam)};
        constexpr int border = 6;
        bool left = pt.x < rc.left + border;
        bool right = pt.x >= rc.right - border;
        bool top = pt.y < rc.top + border;
        bool bottom = pt.y >= rc.bottom - border;
        if (top && left) return HTTOPLEFT;
        if (top && right) return HTTOPRIGHT;
        if (bottom && left) return HTBOTTOMLEFT;
        if (bottom && right) return HTBOTTOMRIGHT;
        if (left) return HTLEFT;
        if (right) return HTRIGHT;
        if (top) return HTTOP;
        if (bottom) return HTBOTTOM;
        return HTCLIENT;
    }
    case WM_SIZE: if (current) current->Resize(); return 0;
    case WM_GETMINMAXINFO: {
        auto info = reinterpret_cast<MINMAXINFO*>(lparam); info->ptMinTrackSize = {960, 620}; return 0;
    }
    case WM_TIMER:
        if (current && current->process.value) {
            current->Drain();
            if (!current->failed && WaitForSingleObject(current->process.value, 0) == WAIT_OBJECT_0)
                current->Error(L"The local service stopped. Close and reopen QuantLab2; your saved state is retained.");
        }
        return 0;
    case WM_PAINT: {
        PAINTSTRUCT paint{}; HDC dc = BeginPaint(window, &paint); RECT area{}; GetClientRect(window, &area);
        FillRect(dc, &area, reinterpret_cast<HBRUSH>(COLOR_WINDOW + 1));
        if (current && !current->message.empty()) {
            SetBkMode(dc, TRANSPARENT); SetTextColor(dc, RGB(214, 85, 12));
            HFONT title = CreateFontW(-36, 0, 0, 0, FW_BOLD, FALSE, FALSE, FALSE, DEFAULT_CHARSET, OUT_DEFAULT_PRECIS, CLIP_DEFAULT_PRECIS, CLEARTYPE_QUALITY, DEFAULT_PITCH, L"Georgia");
            auto original = SelectObject(dc, title); RECT text{48, 42, area.right - 48, 105}; DrawTextW(dc, L"QuantLab2", -1, &text, DT_LEFT);
            SelectObject(dc, original); DeleteObject(title); SetTextColor(dc, RGB(30, 30, 30));
            HFONT body = CreateFontW(-18, 0, 0, 0, FW_NORMAL, FALSE, FALSE, FALSE, DEFAULT_CHARSET, OUT_DEFAULT_PRECIS, CLIP_DEFAULT_PRECIS, CLEARTYPE_QUALITY, DEFAULT_PITCH, L"Segoe UI");
            original = SelectObject(dc, body); text.top = 116; text.bottom = area.bottom - 30;
            DrawTextW(dc, current->message.c_str(), -1, &text, DT_LEFT | DT_WORDBREAK); SelectObject(dc, original); DeleteObject(body);
        }
        EndPaint(window, &paint); return 0;
    }
    case WM_CLOSE: if (current) { current->closing = true; current->Stop(); } DestroyWindow(window); return 0;
    case WM_DESTROY: PostQuitMessage(0); return 0;
    default: return DefWindowProcW(window, message, wparam, lparam);
    }
}

int SelfTest(const Options& options) {
    int checks = 0; bool passed = true;
    auto check = [&](bool condition) { ++checks; passed = passed && condition; };
    INTERNET_PORT port = 0;
    check(LaunchUrl(L"http://127.0.0.1:12345/?launch=abcdefghijklmnopqrstuvwxyz0123456789_-ABCDEFG", port));
    check(port == 12345);
    for (const auto* uri : {L"http://localhost:12345/?launch=abcdefghijklmnopqrstuvwxyz0123456789", L"https://127.0.0.1:12345/?launch=abcdefghijklmnopqrstuvwxyz0123456789",
             L"http://evil.test:12345/?launch=abcdefghijklmnopqrstuvwxyz0123456789", L"http://user@127.0.0.1:12345/?launch=abcdefghijklmnopqrstuvwxyz0123456789",
             L"http://127.0.0.1:12345/?launch=short", L"http://127.0.0.1:12345/?launch=abcdefghijklmnopqrstuvwxyz0123456789&key=secret"}) check(!LaunchUrl(uri, port));
    check(SameOrigin(L"http://127.0.0.1:12345/api/health", 12345));
    for (const auto* uri : {L"http://127.0.0.1:54321/", L"http://127.0.0.1.evil.test:12345/", L"https://127.0.0.1:12345/", L"file:///C:/Windows/", L"javascript:alert(1)", L"http://127.0.0.1:12345\\@evil.test/"}) check(!SameOrigin(uri, 12345));
    check(ExternalHttps(L"https://fred.stlouisfed.org/docs/api/api_key.html"));
    for (const auto* uri : {L"http://provider.test/", L"file:///C:/test", L"javascript:alert(1)", L"https://user:password@provider.test/", L"https://provider.test/\ncommand"}) check(!ExternalHttps(uri));
    check(Quote(L"C:\\path with spaces\\") == L"\"C:\\path with spaces\\\\\"");
    const auto command = BackendCommand(L"C:\\test runtime\\python.exe", L"C:\\test state\\");
    check(command.rfind(L"\"C:\\test runtime\\python.exe\" -E -s -X utf8 -u -m quantlab ", 0) == 0);
    check(command.find(L"--home \"C:\\test state\\\\\" serve --port 0") != std::wstring::npos);
    for (int show : {SW_HIDE, SW_SHOWMINIMIZED, SW_MINIMIZE, SW_SHOWMINNOACTIVE, SW_FORCEMINIMIZE}) check(StartupShow(show) == SW_SHOWNORMAL);
    check(StartupShow(SW_SHOWMAXIMIZED) == SW_SHOWMAXIMIZED); check(StartupShow(SW_SHOWNORMAL) == SW_SHOWNORMAL);
    check(ParseInstalledHome(LR"({"schema":"quantlab2.installed.v1","state_directory":"D:\\Research files\\QuantLab2"})") == fs::path(L"D:\\Research files\\QuantLab2"));
    check(ParseInstalledHome(LR"({"state_directory":"D:/\u7814\u7a76","schema":"quantlab2.installed.v1"})") == fs::path(L"D:/研究"));
    for (const auto* settings : {LR"({"schema":"quantlab2.installed.v1","state_directory":"relative"})",
             LR"({"schema":"quantlab2.installed.v1","state_directory":"D:/x\u0000hidden"})",
             LR"({"schema":"quantlab2.installed.v1","schema":"D:/x"})",
             LR"({"schema":"wrong","state_directory":"D:/x"})",
             LR"({"schema":"quantlab2.installed.v1","state_directory":"D:/\ud800"})"}) {
        bool rejected = false; try { ParseInstalledHome(settings); } catch (const std::exception&) { rejected = true; }
        check(rejected);
    }
    check(fs::is_regular_file(options.python)); check(fs::is_regular_file(options.root / L"quantlab" / L"__main__.py"));
    check(options.profile != options.home && options.profile != options.root);
    LPWSTR runtime = nullptr; bool available = SUCCEEDED(GetAvailableCoreWebView2BrowserVersionString(nullptr, &runtime)) && runtime;
    CoTaskMemFree(runtime); check(available);
    const auto homeKey = StateKey(options.home);
    std::string printableKey;
    for (wchar_t digit : homeKey) printableKey += static_cast<char>(digit);
    std::string report = "{\"checks\":" + std::to_string(checks) + ",\"passed\":" + (passed ? "true" : "false")
        + ",\"runtime_available\":" + (available ? "true" : "false") + ",\"user_home_key\":\"" + printableKey + "\"}\n";
    DWORD written = 0; WriteFile(GetStdHandle(STD_OUTPUT_HANDLE), report.data(), static_cast<DWORD>(report.size()), &written, nullptr);
    return passed ? 0 : 1;
}
} // namespace

int WINAPI wWinMain(HINSTANCE instance, HINSTANCE, PWSTR, int show) {
    SetProcessDpiAwarenessContext(DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2);
    HRESULT initialized = CoInitializeEx(nullptr, COINIT_APARTMENTTHREADED);
    if (FAILED(initialized)) return 1;
    int result = 1;
    try {
        App app; app.options = ReadOptions();
        if (app.options.selfTest) { result = SelfTest(app.options); CoUninitialize(); return result; }
        LPWSTR runtime = nullptr; HRESULT runtimeStatus = GetAvailableCoreWebView2BrowserVersionString(nullptr, &runtime); CoTaskMemFree(runtime);
        if (FAILED(runtimeStatus)) {
            if (MessageBoxW(nullptr, L"QuantLab2 Desktop needs Microsoft Edge WebView2 Runtime. Open Microsoft's official download page?\n\nQuantLab2 Terminal remains available from the Start menu.", L"QuantLab2", MB_YESNO | MB_ICONINFORMATION) == IDYES)
                ShellExecuteW(nullptr, L"open", kRuntimeUrl, nullptr, nullptr, SW_SHOWNORMAL);
            CoUninitialize(); return 2;
        }
        RegisterDesktopAppId(app.options.root);
        current = &app;
        WNDCLASSEXW type{sizeof(type)}; type.lpfnWndProc = WindowProc; type.hInstance = instance;
        type.hIcon = LoadIconW(instance, MAKEINTRESOURCEW(101));
        if (!type.hIcon) type.hIcon = LoadIconW(nullptr, IDI_APPLICATION);
        type.hIconSm = type.hIcon; type.hCursor = LoadCursorW(nullptr, IDC_ARROW);
        type.hbrBackground = reinterpret_cast<HBRUSH>(COLOR_WINDOW + 1); type.lpszClassName = L"QuantLab2Desktop";
        RegisterClassExW(&type);
        app.window = CreateWindowExW(0, type.lpszClassName, L"QuantLab2", WS_OVERLAPPEDWINDOW, CW_USEDEFAULT, CW_USEDEFAULT, 1440, 940, nullptr, nullptr, instance, nullptr);
        if (!app.window) throw std::runtime_error("Desktop window unavailable");
        BOOL darkMode = TRUE; DwmSetWindowAttribute(app.window, 20, &darkMode, sizeof(darkMode));
        DWORD cornerPref = 2; DwmSetWindowAttribute(app.window, 33, &cornerPref, sizeof(cornerPref));
        MARGINS frameMargins{0, 0, 1, 0}; DwmExtendFrameIntoClientArea(app.window, &frameMargins);
        SetWindowPos(app.window, nullptr, 0, 0, 0, 0, SWP_FRAMECHANGED | SWP_NOMOVE | SWP_NOSIZE | SWP_NOZORDER);
        ShowWindow(app.window, StartupShow(show));
        // STARTUPINFO may override the first ShowWindow call. Restore once at
        // initial launch only; later user minimize/restore remains untouched.
        if (!IsWindowVisible(app.window) || IsIconic(app.window)) ShowWindow(app.window, SW_RESTORE);
        UpdateWindow(app.window);
        try { app.StartBackend(); if (!app.closing) { SetTimer(app.window, kPollTimer, 250, nullptr); app.StartWebView(); } }
        catch (...) { app.Stop(); app.Error(L"QuantLab2 could not start its local service. Check the selected Python installation and writable user data folder, or run QuantLab2 Terminal for diagnostics."); }
        MSG message{};
        while (!app.closing && GetMessageW(&message, nullptr, 0, 0) > 0) { TranslateMessage(&message); DispatchMessageW(&message); }
        app.Stop(); current = nullptr; result = app.failed ? 1 : 0;
    } catch (const std::exception& ex) {
        std::wstring detail = Utf8(ex.what());
        std::wstring msg = L"QuantLab2 Desktop could not open (" + detail + L"). Check the installation, Python runtime and application paths, or use QuantLab2 Terminal.";
        MessageBoxW(nullptr, msg.c_str(), L"QuantLab2", MB_OK | MB_ICONERROR);
    } catch (...) {
        MessageBoxW(nullptr, L"QuantLab2 Desktop could not open. Check the installation, Python runtime and application paths. Use QuantLab2 Terminal or repair the installation.", L"QuantLab2", MB_OK | MB_ICONERROR);
    }
    CoUninitialize(); return result;
}
