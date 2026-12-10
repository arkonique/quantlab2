// QuantLab2 Native C++20 Windows Signal Listener Background Service, System Tray & WinRT Toast Notifier
// Zero PowerShell: notifications are dispatched directly from QuantLab2 under AppUserModelID "QuantLab2.Desktop".
#ifndef UNICODE
#define UNICODE
#endif
#ifndef _UNICODE
#define _UNICODE
#endif
#define WIN32_LEAN_AND_MEAN

#include <windows.h>
#include <shellapi.h>
#include <shlobj.h>
#include <shlwapi.h>
#include <shobjidl.h>
#include <propkey.h>
#include <propvarutil.h>
#include <roapi.h>
#include <winstring.h>
#include <wrl/client.h>
#include <windows.data.xml.dom.h>
#include <windows.ui.notifications.h>

#include <atomic>
#include <chrono>
#include <filesystem>
#include <string>
#include <thread>
#include <vector>

namespace fs = std::filesystem;
using Microsoft::WRL::ComPtr;

namespace {

constexpr wchar_t kAppUserModelId[] = L"QuantLab2.Desktop";
constexpr UINT WM_TRAYICON = WM_APP + 42;
constexpr UINT ID_TRAY_OPEN = 1001;
constexpr UINT ID_TRAY_TICK = 1002;
constexpr UINT ID_TRAY_EXIT = 1003;

struct ListenerConfig {
    std::wstring home;
    std::wstring python_exe;
    std::wstring app_root;
    int poll_check_seconds = 20;
    bool notify_mode = false;
    bool notify_stdin = false;
    std::wstring notify_title;
    std::wstring notify_message;
    std::wstring notify_severity;
};

ListenerConfig g_cfg;
NOTIFYICONDATAW g_nid{};
HWND g_hwnd = nullptr;
HANDLE g_stop_event = nullptr;
std::atomic<bool> g_running{true};

std::wstring utf8_to_wide(const std::string& utf8) {
    if (utf8.empty()) return L"";
    int n = MultiByteToWideChar(CP_UTF8, 0, utf8.data(), static_cast<int>(utf8.size()), nullptr, 0);
    if (n <= 0) return L"";
    std::wstring out(static_cast<size_t>(n), L'\0');
    MultiByteToWideChar(CP_UTF8, 0, utf8.data(), static_cast<int>(utf8.size()), out.data(), n);
    return out;
}

std::wstring xml_escape(const std::wstring& s) {
    std::wstring out;
    out.reserve(s.size() + 16);
    for (wchar_t c : s) {
        switch (c) {
            case L'&': out += L"&amp;"; break;
            case L'<': out += L"&lt;"; break;
            case L'>': out += L"&gt;"; break;
            case L'"': out += L"&quot;"; break;
            case L'\'': out += L"&apos;"; break;
            default: out += c; break;
        }
    }
    return out;
}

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

void write_stdout_utf8(const std::string& text) {
    HANDLE h = GetStdHandle(STD_OUTPUT_HANDLE);
    if (!h || h == INVALID_HANDLE_VALUE) return;
    DWORD written = 0;
    WriteFile(h, text.data(), static_cast<DWORD>(text.size()), &written, nullptr);
}

std::string read_stdin_utf8() {
    HANDLE h = GetStdHandle(STD_INPUT_HANDLE);
    if (!h || h == INVALID_HANDLE_VALUE) return "";
    std::string out;
    char buf[4096];
    DWORD n = 0;
    while (ReadFile(h, buf, sizeof(buf), &n, nullptr) && n > 0) {
        out.append(buf, buf + n);
        if (out.size() > 65536) break;
    }
    return out;
}

std::string extract_json_string(const std::string& json, const std::string& key) {
    std::string pat = "\"" + key + "\"";
    size_t pos = json.find(pat);
    if (pos == std::string::npos) return "";
    pos = json.find(':', pos + pat.size());
    if (pos == std::string::npos) return "";
    ++pos;
    while (pos < json.size() && (json[pos] == ' ' || json[pos] == '\t' || json[pos] == '\r' || json[pos] == '\n')) ++pos;
    if (pos >= json.size() || json[pos] != '"') return "";
    ++pos;
    std::string val;
    while (pos < json.size() && json[pos] != '"') {
        if (json[pos] == '\\' && pos + 1 < json.size()) {
            char esc = json[++pos];
            if (esc == 'n') val.push_back('\n');
            else if (esc == 'r') val.push_back('\r');
            else if (esc == 't') val.push_back('\t');
            else if (esc == '"' || esc == '\\' || esc == '/') val.push_back(esc);
            else if (esc == 'u' && pos + 4 < json.size()) {
                unsigned int cp = 0;
                for (int k = 1; k <= 4; ++k) {
                    char ch = json[pos + k];
                    cp <<= 4;
                    if (ch >= '0' && ch <= '9') cp |= static_cast<unsigned int>(ch - '0');
                    else if (ch >= 'a' && ch <= 'f') cp |= static_cast<unsigned int>(10 + ch - 'a');
                    else if (ch >= 'A' && ch <= 'F') cp |= static_cast<unsigned int>(10 + ch - 'A');
                }
                pos += 4;
                if (cp < 0x80) val.push_back(static_cast<char>(cp));
                else if (cp < 0x800) {
                    val.push_back(static_cast<char>(0xC0 | (cp >> 6)));
                    val.push_back(static_cast<char>(0x80 | (cp & 0x3F)));
                } else {
                    val.push_back(static_cast<char>(0xE0 | (cp >> 12)));
                    val.push_back(static_cast<char>(0x80 | ((cp >> 6) & 0x3F)));
                    val.push_back(static_cast<char>(0x80 | (cp & 0x3F)));
                }
            }
        } else {
            val.push_back(json[pos]);
        }
        ++pos;
    }
    return val;
}

fs::path find_quantlab_icon(const fs::path& app_root) {
    fs::path ico = app_root / L"desktop" / L"quantlab2.ico";
    if (fs::exists(ico)) return ico;
    fs::path png = app_root / L"web" / L"quantlab2.png";
    if (fs::exists(png)) return png;
    return {};
}

void ensure_aumid_and_shortcut(const fs::path& app_root) {
    // 1. Register HKCU AppUserModelId\QuantLab2.Desktop so Windows labels notifications "QuantLab2"
    HKEY hkey = nullptr;
    if (RegCreateKeyExW(HKEY_CURRENT_USER, L"Software\\Classes\\AppUserModelId\\QuantLab2.Desktop",
                        0, nullptr, 0, KEY_WRITE, nullptr, &hkey, nullptr) == ERROR_SUCCESS) {
        const wchar_t* display = L"QuantLab2";
        RegSetValueExW(hkey, L"DisplayName", 0, REG_SZ, reinterpret_cast<const BYTE*>(display),
                       static_cast<DWORD>((wcslen(display) + 1) * sizeof(wchar_t)));
        const wchar_t* bg = L"FF0B0F1C";
        RegSetValueExW(hkey, L"IconBackgroundColor", 0, REG_SZ, reinterpret_cast<const BYTE*>(bg),
                       static_cast<DWORD>((wcslen(bg) + 1) * sizeof(wchar_t)));
        fs::path icon_path = find_quantlab_icon(app_root);
        if (!icon_path.empty()) {
            std::wstring icon_str = icon_path.wstring();
            RegSetValueExW(hkey, L"IconUri", 0, REG_SZ, reinterpret_cast<const BYTE*>(icon_str.c_str()),
                           static_cast<DWORD>((icon_str.size() + 1) * sizeof(wchar_t)));
        }
        RegCloseKey(hkey);
    }

    // 2. Ensure Start Menu shortcut has System.AppUserModel.ID = QuantLab2.Desktop (required by Windows 10/11 WinRT Toast)
    PWSTR programs_dir = nullptr;
    if (SUCCEEDED(SHGetKnownFolderPath(FOLDERID_Programs, 0, nullptr, &programs_dir)) && programs_dir) {
        fs::path lnk_path = fs::path(programs_dir) / L"QuantLab2.lnk";
        CoTaskMemFree(programs_dir);

        fs::path target_exe = app_root / L"build" / L"QuantLab2.exe";
        if (!fs::exists(target_exe)) {
            wchar_t self_buf[MAX_PATH];
            GetModuleFileNameW(nullptr, self_buf, MAX_PATH);
            target_exe = self_buf;
        }
        fs::path icon_path = find_quantlab_icon(app_root);

        ComPtr<IShellLinkW> shell_link;
        if (SUCCEEDED(CoCreateInstance(CLSID_ShellLink, nullptr, CLSCTX_INPROC_SERVER, IID_PPV_ARGS(&shell_link)))) {
            ComPtr<IPersistFile> persist;
            bool loaded_existing = false;
            if (fs::exists(lnk_path) && SUCCEEDED(shell_link.As(&persist))) {
                loaded_existing = SUCCEEDED(persist->Load(lnk_path.c_str(), STGM_READWRITE));
            }
            if (!loaded_existing) {
                shell_link->SetPath(target_exe.c_str());
                shell_link->SetWorkingDirectory(app_root.c_str());
                shell_link->SetDescription(L"QuantLab2 Quantitative Research Workstation");
                if (!icon_path.empty()) {
                    shell_link->SetIconLocation(icon_path.c_str(), 0);
                }
            }
            ComPtr<IPropertyStore> props;
            if (SUCCEEDED(shell_link.As(&props))) {
                PROPVARIANT pv;
                if (SUCCEEDED(InitPropVariantFromString(kAppUserModelId, &pv))) {
                    props->SetValue(PKEY_AppUserModel_ID, pv);
                    props->Commit();
                    PropVariantClear(&pv);
                }
            }
            if (!persist) shell_link.As(&persist);
            if (persist) {
                persist->Save(lnk_path.c_str(), TRUE);
            }
        }
    }
}

bool send_winrt_toast(const std::wstring& title, const std::wstring& body, const fs::path& app_root) {
    using namespace ABI::Windows::Data::Xml::Dom;
    using namespace ABI::Windows::UI::Notifications;

    HRESULT hr_ro = RoInitialize(RO_INIT_MULTITHREADED);
    bool should_uninit = SUCCEEDED(hr_ro);
    if (FAILED(hr_ro) && hr_ro != RPC_E_CHANGED_MODE) {
        return false;
    }

    bool shown = false;
    {
        fs::path icon_path = find_quantlab_icon(app_root);
        std::wstring img_tag;
        if (!icon_path.empty()) {
            img_tag = L"<image placement=\"appLogoOverride\" src=\"" + xml_escape(icon_path.wstring()) + L"\"/>";
        }
        std::wstring xml_text =
            L"<toast><visual><binding template=\"ToastGeneric\">" +
            img_tag +
            L"<text>" + xml_escape(title) + L"</text>" +
            L"<text>" + xml_escape(body) + L"</text>" +
            L"</binding></visual></toast>";

        HSTRING hs_xml_class = nullptr;
        WindowsCreateString(RuntimeClass_Windows_Data_Xml_Dom_XmlDocument,
                            static_cast<UINT32>(wcslen(RuntimeClass_Windows_Data_Xml_Dom_XmlDocument)),
                            &hs_xml_class);
        ComPtr<IInspectable> xml_insp;
        ComPtr<IXmlDocument> xml_doc;
        ComPtr<IXmlDocumentIO> xml_io;
        if (SUCCEEDED(RoActivateInstance(hs_xml_class, &xml_insp)) &&
            SUCCEEDED(xml_insp.As(&xml_doc)) &&
            SUCCEEDED(xml_doc.As(&xml_io))) {
            HSTRING hs_payload = nullptr;
            WindowsCreateString(xml_text.c_str(), static_cast<UINT32>(xml_text.size()), &hs_payload);
            HRESULT hr_load = xml_io->LoadXml(hs_payload);
            WindowsDeleteString(hs_payload);

            if (SUCCEEDED(hr_load)) {
                HSTRING hs_toast_class = nullptr;
                WindowsCreateString(RuntimeClass_Windows_UI_Notifications_ToastNotification,
                                    static_cast<UINT32>(wcslen(RuntimeClass_Windows_UI_Notifications_ToastNotification)),
                                    &hs_toast_class);
                ComPtr<IToastNotificationFactory> toast_factory;
                ComPtr<IToastNotification> toast;
                if (SUCCEEDED(RoGetActivationFactory(hs_toast_class, IID_PPV_ARGS(&toast_factory))) &&
                    SUCCEEDED(toast_factory->CreateToastNotification(xml_doc.Get(), &toast))) {
                    HSTRING hs_mgr_class = nullptr;
                    WindowsCreateString(RuntimeClass_Windows_UI_Notifications_ToastNotificationManager,
                                        static_cast<UINT32>(wcslen(RuntimeClass_Windows_UI_Notifications_ToastNotificationManager)),
                                        &hs_mgr_class);
                    ComPtr<IToastNotificationManagerStatics> mgr;
                    ComPtr<IToastNotifier> notifier;
                    if (SUCCEEDED(RoGetActivationFactory(hs_mgr_class, IID_PPV_ARGS(&mgr)))) {
                        HSTRING hs_aumid = nullptr;
                        WindowsCreateString(kAppUserModelId, static_cast<UINT32>(wcslen(kAppUserModelId)), &hs_aumid);
                        if (SUCCEEDED(mgr->CreateToastNotifierWithId(hs_aumid, &notifier)) &&
                            SUCCEEDED(notifier->Show(toast.Get()))) {
                            shown = true;
                        }
                        WindowsDeleteString(hs_aumid);
                    }
                    WindowsDeleteString(hs_mgr_class);
                }
                WindowsDeleteString(hs_toast_class);
            }
        }
        WindowsDeleteString(hs_xml_class);
    }

    if (should_uninit) {
        RoUninitialize();
    }
    return shown;
}

bool send_shell_balloon_oneshot(HINSTANCE hInstance, const std::wstring& title, const std::wstring& body) {
    WNDCLASSW wc{};
    wc.lpfnWndProc = DefWindowProcW;
    wc.hInstance = hInstance;
    wc.lpszClassName = L"QuantLab2OneShotNotify";
    RegisterClassW(&wc);
    HWND hwnd = CreateWindowExW(0, wc.lpszClassName, L"QuantLab2", 0, 0, 0, 0, 0, HWND_MESSAGE, nullptr, hInstance, nullptr);
    if (!hwnd) return false;

    HICON icon = LoadIconW(hInstance, MAKEINTRESOURCEW(101));
    if (!icon) icon = LoadIconW(nullptr, IDI_APPLICATION);

    NOTIFYICONDATAW nid{};
    nid.cbSize = sizeof(NOTIFYICONDATAW);
    nid.hWnd = hwnd;
    nid.uID = 4242;
    nid.uFlags = NIF_ICON | NIF_TIP | NIF_INFO;
    nid.hIcon = icon;
    nid.hBalloonIcon = icon;
    nid.dwInfoFlags = NIIF_USER | NIIF_LARGE_ICON;
    wcsncpy_s(nid.szTip, L"QuantLab2", _TRUNCATE);
    wcsncpy_s(nid.szInfoTitle, title.c_str(), _TRUNCATE);
    wcsncpy_s(nid.szInfo, body.c_str(), _TRUNCATE);
    nid.uTimeout = 8000;
    BOOL ok = Shell_NotifyIconW(NIM_ADD, &nid);
    if (ok) {
        std::this_thread::sleep_for(std::chrono::milliseconds(400));
        Shell_NotifyIconW(NIM_DELETE, &nid);
    }
    DestroyWindow(hwnd);
    return ok != FALSE;
}

void show_balloon(const std::wstring& title, const std::wstring& body, DWORD flags = NIIF_USER | NIIF_LARGE_ICON) {
    if (!g_hwnd) return;
    NOTIFYICONDATAW nid = g_nid;
    nid.uFlags = NIF_INFO;
    nid.hBalloonIcon = g_nid.hIcon;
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
        // listener-tick evaluates due listeners and dispatches exact per-alert native QuantLab2 toasts
        run_listener_tick(false);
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
                        show_balloon(L"QuantLab2 Listeners", L"Manual listener check completed.");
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
        else if (a == L"--notify") cfg.notify_mode = true;
        else if (a == L"--notify-stdin") { cfg.notify_mode = true; cfg.notify_stdin = true; }
        else if (a == L"--title" && i + 1 < argc) cfg.notify_title = argv[++i];
        else if (a == L"--message" && i + 1 < argc) cfg.notify_message = argv[++i];
        else if (a == L"--severity" && i + 1 < argc) cfg.notify_severity = argv[++i];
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
    SetCurrentProcessExplicitAppUserModelID(kAppUserModelId);
    HRESULT hr_com = CoInitializeEx(nullptr, COINIT_APARTMENTTHREADED);
    int argc = 0;
    LPWSTR* argv = CommandLineToArgvW(GetCommandLineW(), &argc);
    g_cfg = parse_args(argc, argv);
    if (argv) LocalFree(argv);

    ensure_aumid_and_shortcut(fs::path(g_cfg.app_root));

    // One-shot native C++20 QuantLab2 notification mode (zero PowerShell!)
    if (g_cfg.notify_mode) {
        if (g_cfg.notify_stdin) {
            std::string raw = read_stdin_utf8();
            std::string t = extract_json_string(raw, "title");
            std::string m = extract_json_string(raw, "message");
            if (!t.empty()) g_cfg.notify_title = utf8_to_wide(t);
            if (!m.empty()) g_cfg.notify_message = utf8_to_wide(m);
        }
        if (g_cfg.notify_title.empty()) g_cfg.notify_title = L"QuantLab2";
        if (g_cfg.notify_message.empty()) g_cfg.notify_message = L"QuantLab2 listener notification.";

        bool ok = send_winrt_toast(g_cfg.notify_title, g_cfg.notify_message, fs::path(g_cfg.app_root));
        const char* method = "native_cpp_winrt_toast";
        if (!ok) {
            ok = send_shell_balloon_oneshot(hInstance, g_cfg.notify_title, g_cfg.notify_message);
            method = ok ? "native_cpp_shell_notify" : "native_cpp_unavailable";
        }
        std::string report = std::string("{\"sent\":") + (ok ? "true" : "false") +
                             ",\"method\":\"" + method +
                             "\",\"app_id\":\"QuantLab2.Desktop\",\"source\":\"QuantLab2\"}\n";
        write_stdout_utf8(report);
        if (SUCCEEDED(hr_com)) CoUninitialize();
        return ok ? 0 : 1;
    }

    std::wstring key = fnv1a_hex(g_cfg.home);
    std::wstring mutex_name = L"Local\\QuantLab2SignalListener_" + key;
    HANDLE mutex = CreateMutexW(nullptr, TRUE, mutex_name.c_str());
    if (!mutex || GetLastError() == ERROR_ALREADY_EXISTS) {
        if (mutex) CloseHandle(mutex);
        if (SUCCEEDED(hr_com)) CoUninitialize();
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
    if (SUCCEEDED(hr_com)) CoUninitialize();
    return 0;
}
