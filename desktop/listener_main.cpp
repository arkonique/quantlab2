// QuantLab2 Native C++20 Windows Signal Listener Background Service & System Tray Daemon
#ifndef UNICODE
#define UNICODE
#endif
#ifndef _UNICODE
#define _UNICODE
#endif
#define WIN32_LEAN_AND_MEAN

#include <windows.h>
#include <shellapi.h>
#include <shlwapi.h>
#include <shobjidl.h>
#include <atomic>
#include <chrono>
#include <filesystem>
#include <fstream>
#include <sstream>
#include <string>
#include <thread>
#include <vector>

namespace fs = std::filesystem;

namespace {

constexpr UINT WM_TRAYICON = WM_APP + 42;
constexpr UINT ID_TRAY_OPEN = 1001;
constexpr UINT ID_TRAY_TICK = 1002;
constexpr UINT ID_TRAY_EXIT = 1003;

struct ListenerConfig {
    std::wstring home;
    std::wstring python_exe;
    std::wstring app_root;
    int poll_check_seconds = 20;
};

ListenerConfig g_cfg;
NOTIFYICONDATAW g_nid{};
HWND g_hwnd = nullptr;
HANDLE g_stop_event = nullptr;
std::atomic<bool> g_running{true};

std::wstring quote_arg(const std::wstring& s) {
    std::wstring out = L"\"";
    for (wchar_t c : s) {
        if (c == L'"') out += L"\\\"";
        else out += c;
    }
    out += L"\"";
    return out;
}

std::wstring fnv1a_hex(const std::wstring& s) {
    uint64_t h = 14695981039346656037ULL;
    for (wchar_t c : s) {
        wchar_t lc = (c >= L'A' && c <= L'Z') ? static_cast<wchar_t>(c + 32) : c;
        h ^= static_cast<uint64_t>(lc);
        h *= 1099511628211ULL;
    }
    wchar_t buf[32];
    swprintf_s(buf, L"%016llx", static_cast<unsigned long long>(h));
    return buf;
}

void show_balloon(const std::wstring& title, const std::wstring& body, DWORD flags = NIIF_INFO) {
    if (!g_hwnd) return;
    NOTIFYICONDATAW nid = g_nid;
    nid.uFlags = NIF_INFO;
    wcsncpy_s(nid.szInfoTitle, title.c_str(), _TRUNCATE);
    wcsncpy_s(nid.szInfo, body.c_str(), _TRUNCATE);
    nid.dwInfoFlags = flags;
    nid.uTimeout = 10000;
    Shell_NotifyIconW(NIM_MODIFY, &nid);
}

std::string run_listener_tick(bool force) {
    std::wstring cmd = quote_arg(g_cfg.python_exe) + L" -m quantlab --home " + quote_arg(g_cfg.home) + L" listener-tick";
    if (force) cmd += L" --force";

    SECURITY_ATTRIBUTES sa{};
    sa.nLength = sizeof(sa);
    sa.bInheritHandle = TRUE;
    HANDLE rd = nullptr, wr = nullptr;
    if (!CreatePipe(&rd, &wr, &sa, 0)) return "";
    SetHandleInformation(rd, HANDLE_FLAG_INHERIT, 0);

    STARTUPINFOW si{};
    si.cb = sizeof(si);
    si.dwFlags = STARTF_USESTDHANDLES | STARTF_USESHOWWINDOW;
    si.wShowWindow = SW_HIDE;
    si.hStdOutput = wr;
    si.hStdError = wr;
    si.hStdInput = nullptr;

    PROCESS_INFORMATION pi{};
    std::vector<wchar_t> cmd_buf(cmd.begin(), cmd.end());
    cmd_buf.push_back(L'\0');

    BOOL ok = CreateProcessW(
        nullptr,
        cmd_buf.data(),
        nullptr,
        nullptr,
        TRUE,
        CREATE_NO_WINDOW,
        nullptr,
        g_cfg.app_root.empty() ? nullptr : g_cfg.app_root.c_str(),
        &si,
        &pi
    );
    CloseHandle(wr);

    std::string output;
    if (ok) {
        char buf[4096];
        DWORD read_bytes = 0;
        while (ReadFile(rd, buf, sizeof(buf), &read_bytes, nullptr) && read_bytes > 0) {
            output.append(buf, buf + read_bytes);
        }
        WaitForSingleObject(pi.hProcess, 45000);
        CloseHandle(pi.hProcess);
        CloseHandle(pi.hThread);
    }
    CloseHandle(rd);
    return output;
}

void launch_quantlab_desktop() {
    fs::path exe = fs::path(g_cfg.app_root) / L"build" / L"QuantLab2.exe";
    if (!fs::exists(exe)) return;
    std::wstring params = L"--home " + quote_arg(g_cfg.home) + L" --python " + quote_arg(g_cfg.python_exe) + L" --app-root " + quote_arg(g_cfg.app_root);
    ShellExecuteW(nullptr, L"open", exe.c_str(), params.c_str(), g_cfg.app_root.c_str(), SW_SHOWNORMAL);
}

void poll_worker() {
    while (g_running.load()) {
        std::string out = run_listener_tick(false);
        if (out.find("\"triggered\":") != std::string::npos && out.find("\"triggered\": 0") == std::string::npos && out.find("\"triggered\":0") == std::string::npos) {
            show_balloon(L"QuantLab2 Signal Triggered", L"A node-based signal listener hit its evidence threshold. Open QuantLab2 Listeners to inspect.", NIIF_INFO);
        }
        if (g_stop_event) {
            DWORD wait_res = WaitForSingleObject(g_stop_event, static_cast<DWORD>(g_cfg.poll_check_seconds * 1000));
            if (wait_res == WAIT_OBJECT_0) {
                g_running.store(false);
                if (g_hwnd) PostMessageW(g_hwnd, WM_CLOSE, 0, 0);
                break;
            }
        } else {
            for (int i = 0; i < g_cfg.poll_check_seconds * 4 && g_running.load(); ++i) {
                std::this_thread::sleep_for(std::chrono::milliseconds(250));
            }
        }
    }
}

LRESULT CALLBACK WndProc(HWND hwnd, UINT msg, WPARAM wParam, LPARAM lParam) {
    switch (msg) {
        case WM_TRAYICON:
            if (lParam == WM_RBUTTONUP || lParam == WM_CONTEXTMENU) {
                POINT pt;
                GetCursorPos(&pt);
                HMENU menu = CreatePopupMenu();
                AppendMenuW(menu, MF_STRING, ID_TRAY_OPEN, L"Open QuantLab2");
                AppendMenuW(menu, MF_STRING, ID_TRAY_TICK, L"Check Listeners Now");
                AppendMenuW(menu, MF_SEPARATOR, 0, nullptr);
                AppendMenuW(menu, MF_STRING, ID_TRAY_EXIT, L"Stop Listener Service");
                SetForegroundWindow(hwnd);
                TrackPopupMenu(menu, TPM_RIGHTBUTTON, pt.x, pt.y, 0, hwnd, nullptr);
                DestroyMenu(menu);
            } else if (lParam == WM_LBUTTONDBLCLK) {
                launch_quantlab_desktop();
            }
            return 0;
        case WM_COMMAND:
            switch (LOWORD(wParam)) {
                case ID_TRAY_OPEN:
                    launch_quantlab_desktop();
                    break;
                case ID_TRAY_TICK:
                    std::thread([]() {
                        run_listener_tick(true);
                        show_balloon(L"QuantLab2 Listeners", L"Manual listener check completed.", NIIF_INFO);
                    }).detach();
                    break;
                case ID_TRAY_EXIT:
                    g_running.store(false);
                    if (g_stop_event) SetEvent(g_stop_event);
                    DestroyWindow(hwnd);
                    break;
            }
            return 0;
        case WM_DESTROY:
            Shell_NotifyIconW(NIM_DELETE, &g_nid);
            PostQuitMessage(0);
            return 0;
    }
    return DefWindowProcW(hwnd, msg, wParam, lParam);
}

ListenerConfig parse_args(int argc, wchar_t** argv) {
    ListenerConfig cfg;
    for (int i = 1; i < argc; ++i) {
        std::wstring a = argv[i];
        if (a == L"--home" && i + 1 < argc) cfg.home = argv[++i];
        else if (a == L"--python" && i + 1 < argc) cfg.python_exe = argv[++i];
        else if (a == L"--app-root" && i + 1 < argc) cfg.app_root = argv[++i];
        else if (a == L"--interval" && i + 1 < argc) {
            int val = _wtoi(argv[++i]);
            if (val >= 5 && val <= 3600) cfg.poll_check_seconds = val;
        }
    }
    if (cfg.app_root.empty()) {
        wchar_t exe_path[MAX_PATH];
        GetModuleFileNameW(nullptr, exe_path, MAX_PATH);
        cfg.app_root = fs::path(exe_path).parent_path().parent_path().wstring();
    }
    if (cfg.python_exe.empty()) cfg.python_exe = L"python.exe";
    if (cfg.home.empty()) {
        wchar_t buf[MAX_PATH];
        DWORD n = GetEnvironmentVariableW(L"LOCALAPPDATA", buf, MAX_PATH);
        if (n > 0 && n < MAX_PATH) {
            cfg.home = (fs::path(buf) / L"QuantLab2" / L"state").wstring();
        }
    }
    return cfg;
}

} // namespace

int WINAPI wWinMain(HINSTANCE hInstance, HINSTANCE, PWSTR, int) {
    SetCurrentProcessExplicitAppUserModelID(L"QuantLab2.Desktop");
    int argc = 0;
    LPWSTR* argv = CommandLineToArgvW(GetCommandLineW(), &argc);
    g_cfg = parse_args(argc, argv);
    if (argv) LocalFree(argv);

    std::wstring key = fnv1a_hex(g_cfg.home);
    std::wstring mutex_name = L"Local\\QuantLab2SignalListener_" + key;
    HANDLE mutex = CreateMutexW(nullptr, TRUE, mutex_name.c_str());
    if (!mutex || GetLastError() == ERROR_ALREADY_EXISTS) {
        if (mutex) CloseHandle(mutex);
        return 0;
    }

    // Named stop event so QuantLab2 UI/CLI can stop the service cleanly
    std::wstring stop_name = L"Local\\QuantLab2SignalListenerStop_" + key;
    g_stop_event = CreateEventW(nullptr, TRUE, FALSE, stop_name.c_str());

    WNDCLASSW wc{};
    wc.lpfnWndProc = WndProc;
    wc.hInstance = hInstance;
    wc.lpszClassName = L"QuantLab2SignalListenerWindow";
    RegisterClassW(&wc);

    g_hwnd = CreateWindowExW(0, wc.lpszClassName, L"QuantLab2 Signal Listener", 0, 0, 0, 0, 0, HWND_MESSAGE, nullptr, hInstance, nullptr);

    g_nid.cbSize = sizeof(NOTIFYICONDATAW);
    g_nid.hWnd = g_hwnd;
    g_nid.uID = 1;
    g_nid.uFlags = NIF_MESSAGE | NIF_ICON | NIF_TIP;
    g_nid.uCallbackMessage = WM_TRAYICON;
    g_nid.hIcon = LoadIconW(hInstance, MAKEINTRESOURCEW(101));
    if (!g_nid.hIcon) g_nid.hIcon = LoadIconW(nullptr, IDI_APPLICATION);
    wcsncpy_s(g_nid.szTip, L"QuantLab2 Signal Listener (Active)", _TRUNCATE);
    Shell_NotifyIconW(NIM_ADD, &g_nid);

    std::thread worker(poll_worker);

    MSG msg{};
    while (GetMessageW(&msg, nullptr, 0, 0) > 0) {
        TranslateMessage(&msg);
        DispatchMessageW(&msg);
    }

    g_running.store(false);
    if (g_stop_event) SetEvent(g_stop_event);
    if (worker.joinable()) worker.join();
    if (g_stop_event) CloseHandle(g_stop_event);
    ReleaseMutex(mutex);
    CloseHandle(mutex);
    return 0;
}
