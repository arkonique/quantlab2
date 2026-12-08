# QuantLab2 iOS client

Native SwiftUI source for iPhone and iPad, targeting iOS 17+. The client connects to the same authenticated API used by the dashboard and terminal; the numerical methods execute in the C++ service core. It provides provider setup (including free keys), data fetches, numerical research, and saved experiment receipts.

This source has **not been compiled, signed, or tested in Xcode in this Windows workspace**. It is not an installed or App Store app. A Mac with Xcode is required to finish device validation and signing.

## Build on macOS

1. Install Xcode, open it once, and install the iOS SDK. Install [XcodeGen](https://github.com/yonaskolb/XcodeGen) if not already present.
2. From this directory, run `xcodegen generate`, then open `QuantLab2.xcodeproj`.
3. Select the QuantLab2 target, choose your development team in Signing & Capabilities, and change the bundle identifier if needed.
4. Choose an iOS 17+ simulator or your provisioned iPhone, then build and run.
5. In the app’s Settings tab, enter the service URL and bearer token supplied by the QuantLab2 terminal. Tokens are stored in Keychain, not UserDefaults. Source API keys are submitted to the service vault and are not persisted by the app.

## Connecting

- The current service vault uses **Windows DPAPI**; the local service does not start on macOS with an equivalent vault yet. The iOS client itself is native SwiftUI. For simulator integration, securely forward the Mac’s loopback port 8765 to your Windows service, then use `http://127.0.0.1:8765` in the simulator. For example, if you already have an authorized SSH server on the Windows machine, a Mac command is `ssh -N -L 8765:127.0.0.1:8765 YOUR_USER@YOUR_WINDOWS_HOST`. This requires your own SSH configuration; QuantLab2 does not install it. HTTP is accepted only for loopback addresses.
- An iPhone’s `127.0.0.1` is the phone itself, not your Windows computer. Remote use requires an authenticated HTTPS gateway or private VPN deployment that forwards to the Windows service. A gateway must preserve `Authorization`, rewrite the upstream `Host` header to `127.0.0.1:8765` (or the configured service port), and must not publish unauthenticated static or API routes. A production remote deployment requires security review beyond the local workstation release.
- The app requires TLS for non-loopback endpoints, validates certificates through the system URL loading stack, and does not include broad App Transport Security exceptions. A URLSession delegate refuses every redirect, including 307/308, so tokens and credential request bodies are not replayed to a redirect destination. Configure the final service URL directly.
- In the Data tab, review provider documentation and terms, provide your own credentials (including free keys), and explicitly confirm permitted personal research, local storage, and display. Manual and candidate catalog entries remain labeled as such.
- In Research, parameter templates for pricing describe hypothetical contracts. Risk, portfolio, backtest, factor, event-study, and walk-forward templates leave data arrays empty so no simulated data are mistaken for market observations.

## Required release checks on a Mac

Compile and run on simulator; test invalid token and TLS errors; verify 301/302/307/308 responses are rejected and no credential body reaches a second origin; test catalog setup and credential redaction; verify a saved pricing result matches the desktop receipt; test risk inputs and failure states; verify Keychain persistence and token removal; test Dynamic Type and VoiceOver; then sign and test on a physical device. No such results are claimed by the Windows build.
