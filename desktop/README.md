# Windows desktop

`build/QuantLab2.exe` is a C++20 Win32 application embedding Microsoft WebView2.
It opens the QuantLab2 dashboard in its own native window and starts an owned,
hidden Python backend on an ephemeral loopback port. Closing the window stops
that backend process tree. Independently started web and terminal sessions remain
independent. The existing native numerical engine is unchanged.

Build with `powershell -File scripts/build-desktop.ps1`. Visual C++ x64 Build Tools
and Windows SDK are required. The build verifies the pinned official NuGet SDK
and links its x64 loader statically. `webview2-sdk.json` records the version,
SHA-256 and Microsoft documentation. `build/desktop-build.json` records the exact
executable hash. `-Offline` uses only the verified cached package.

The installed application also needs the [WebView2 Evergreen Runtime](https://learn.microsoft.com/en-us/microsoft-edge/webview2/concepts/distribution).
If it is absent, the desktop host offers Microsoft's official download page.
The separate QuantLab2 Web launcher remains available.

Native arguments:

```
QuantLab2.exe --app-root APP_ROOT --python VENV_PYTHON --home STATE_DIRECTORY
QuantLab2.exe --self-test --app-root APP_ROOT --python VENV_PYTHON
```

The default state directory is `%LOCALAPPDATA%/QuantLab2/state`, or
`QUANTLAB_HOME` when set. The installer supplies the shared state and application
venv explicitly. WebView2 profiles live separately under
`%LOCALAPPDATA%/QuantLab2/WebView2/<state-identity>`.

The private pipe captures and consumes the one-use launch ticket without logging
it or displaying a console. Normal navigation stays on the owned backend's exact
loopback origin. User-opened HTTPS links use the default browser. Host objects,
web messages, saved passwords, autofill and device permissions are disabled.
The backend ignores inherited Python environment overrides and user-site
packages, and runs with UTF-8 enabled while retaining the application directory.
No API keys are passed on the process command line. There is no embedded-browser
"open in browser" command that would reuse a consumed launch ticket; use the
separate web launcher.

`--self-test` checks URL policy, argument quoting, application/Python paths,
profile separation and runtime availability without opening a GUI. It does not
verify rendered desktop behavior.
