# QuantLab2 UI assets

Static HTML, CSS, and JavaScript frontend served to `QuantLab2.exe` (WebView2) by the local authenticated Python service. At launch, the desktop host exchanges a one-use ticket for an `HttpOnly`, `SameSite=Strict` session cookie; no API token or provider credential is ever written to `localStorage` or `sessionStorage`.

Primary views:

- **Research** (`#workflow`): Typed node-based workbench supporting Data & Variables, Data Sources, Data Engineering, Logic & Control Flow, Technical Analysis, Statistics, Machine Learning, Computer Vision, NLP, Quantitative Finance, Interactive Displays, and Custom Nodes.
- **Listeners** (`#listeners`): Visual Signal Studio for deploying **Metric Notification** and **Signal Notification (Bullish / Bearish / Hold)** listeners, managing `quantlab-listener.exe`, and toggling Windows sign-in startup.
- **Projects**, **Sources**, **Explorer**, **Tools** (Options, Volatility, Rates, Portfolio Risk, Backtest, Paper Portfolios, Planner, Currencies, Monitoring, Runs, Operations), **Setup**, and **Manuals**.

Validate JavaScript syntax with `node --check web/app.js`. All numerical, statistical, ML, vision, and NLP work executes natively in the C++20 core (`core/`), never in the browser frontend.
