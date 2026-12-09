# QuantLab2 UI assets

Static HTML/CSS/JavaScript frontend served to `QuantLab2.exe` (WebView2) by the local authenticated Python service. The desktop launcher exchanges a one-use ticket for an `HttpOnly`, `SameSite=Strict` session cookie. No token or provider credential is stored in `localStorage` or `sessionStorage`.

Views include:

- **Workflow**: visual node editor for sources, preparation, text/imagery extraction, native models, visualizations, signal listeners, and custom nodes.
- **Projects**, **Sources**, **Explorer**, **Listeners**, and model/portfolio/rates/risk/FX/paper workbenches backed by the C++20 core.
- **Runs**, **Operations**, **Setup**, and **Manuals** for saved receipts, reproducibility checks, credentials, compute budgets, and documentation.

Check JavaScript syntax with `node --check web/app.js`. Numerical computation runs in the C++20 core (`core/`), not in the frontend.
