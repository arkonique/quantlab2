# Windows desktop and background listener binaries

This directory builds two native C++20 Windows executables:

1. **`build/QuantLab2.exe` (`main.cpp`)**: Native Win32 desktop host embedding Microsoft Edge WebView2 with an integrated window title bar. It spawns an owned, hidden loopback Python service on an ephemeral localhost port and terminates that backend cleanly when the window closes, leaving independently started terminal sessions untouched.
2. **`build/quantlab-listener.exe` (`listener_main.cpp`)**: Detached C++20 background daemon that evaluates deployed **Metric Notification** and **Signal Notification (Bullish / Bearish / Hold)** listeners on schedule and delivers Windows Action Center notifications natively via the Windows Runtime Toast API (`IToastNotificationManagerStatics::CreateToastNotifierWithId(L"QuantLab2.Desktop")`, never PowerShell), registering the Start Menu `.lnk` `PKEY_AppUserModel_ID` and HKCU `AppUserModelId\QuantLab2.Desktop`.

## Building from source

Build both binaries on Windows with Visual C++ x64 Build Tools and the Windows SDK:

```powershell
powershell -File scripts/build-desktop.ps1
powershell -File scripts/build-listener.ps1
```

`build-desktop.ps1` verifies the pinned Microsoft WebView2 NuGet SDK (`webview2-sdk.json`), links its x64 loader statically, and writes the resulting executable hash to `build/desktop-build.json` (pass `-Offline` to build from the verified local package cache). Installed workstations require the [WebView2 Evergreen Runtime](https://learn.microsoft.com/en-us/microsoft-edge/webview2/concepts/distribution); if missing, `QuantLab2.exe` directs the user to Microsoft's official installer.

## Command-line options and security model

```powershell
QuantLab2.exe --app-root APP_ROOT --python VENV_PYTHON --home STATE_DIRECTORY
QuantLab2.exe --self-test --app-root APP_ROOT --python VENV_PYTHON
quantlab-listener.exe --home STATE_DIRECTORY --python VENV_PYTHON --app-root APP_ROOT
```

- **Workspace isolation**: State defaults to `%LOCALAPPDATA%\QuantLab2\state` (or `QUANTLAB_HOME` when set), and WebView2 browser profiles are isolated per state identity under `%LOCALAPPDATA%\QuantLab2\WebView2\<state-identity>`.
- **Zero leaked credentials**: The launch ticket is exchanged over a private pipe without logging or console output; API keys are never passed on the process command line. Normal navigation stays pinned to the owned loopback origin while external HTTPS links open in the default browser, and host objects, web messages, saved passwords, autofill, and device permissions remain disabled.
- **Self-test**: `--self-test` verifies URL policy, argument quoting, application and Python paths, profile separation, and WebView2 runtime availability without opening a window (`42` checks).
