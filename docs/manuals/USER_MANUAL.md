# QuantLab2 user manual

This manual covers QuantLab2 Desktop (`QuantLab2.exe`), Terminal CLI (`python -m quantlab`), the C++20 Windows Signal Listener service (`quantlab-listener.exe`), and the local Python SDK. See the [research manual](RESEARCH_MANUAL.md) for study design, the [case studies](CASE_STUDIES.md) for the eight bundled experiments, the [reference manual](REFERENCE_MANUAL.md) for complete model/source/CLI contracts, the [tutorial workbook](TUTORIAL_WORKBOOK.md) for guided exercises, the [custom nodes guide](pdf/CUSTOM_NODES_GUIDE.pdf) for extending the node library, and [limitations](LIMITATIONS.md) for scope boundaries.

## 1. Installation, workspace and compute engine

### Windows installer and C++20 libraries

Run the Windows installer (`QuantLab2-setup.exe` or `Install-QuantLab2.ps1`) as your own user. No administrator account is required. The installer installs:

1. **Applications**: QuantLab2 Desktop (`QuantLab2.exe`), the native C++20 compute engine (`quantlab-core.exe`), the detached Windows background listener daemon (`quantlab-listener.exe`), and the **QuantLab2 Terminal** launcher.
2. **Native C++20 libraries**: Automatically verifies and installs the required runtime libraries alongside `quantlab-core.exe` (`opencv_world4120.dll`, `lib_lightgbm.dll`, `onnxruntime.dll`, and Microsoft Visual C++ Redistributable), paired with statically linked **Eigen 3.4**, **Boost.Math 1.87**, and **TA-Lib 0.6.4**.
3. **Private Python environment and toolchains**: Configures an isolated Python 3.12+ environment, checks for **Microsoft Edge WebView2 Runtime** and **MSVC C++20 Build Tools**, and offers an optional checkbox to install **Cython**.
4. **Optional IBKR Client Portal Gateway**: Unchecked by default on a new install. Selecting it downloads Gateway and a private Java runtime, generates a private localhost certificate and pin, and enables IBKR without changing Windows certificate stores or Registry entries. On reinstall, **Keep existing IBKR choice** preserves your current setting.
5. **Windows Sign-In Startup for the Listener Engine**: Offers a checkbox (**Start QuantLab2 Listener Engine at Windows sign-in**) to register `quantlab-listener.exe` under your user Run key (`HKCU\Software\Microsoft\Windows\CurrentVersion\Run\QuantLab2SignalListener`) and register the native `QuantLab2.Desktop` notification AppUserModelID. You can change this choice at any time later under **Setup → Signal Listener Engine & Windows Startup** or **Listeners → Service & History**.

For a source checkout, run `./scripts/build-core.ps1`, `./scripts/build-desktop.ps1`, and `./scripts/build-listener.ps1`, then verify the environment with `python -m quantlab doctor`.

### User data folder

During installation, choose a **User content** folder (default: `%LOCALAPPDATA%\QuantLab2\state`). User data is stored separately from the versioned application install so upgrades preserve your work. Keep a verified backup before upgrading.

| Location | Contents |
| --- | --- |
| `registry.sqlite3`, `blobs/` | Saved projects, graphs, datasets, run receipts and encrypted connection records |
| `saves/`, `workflows/`, `exports/` | Saved and exported workspace files |
| `custom_nodes/` | Imported Python and C++20 custom-node sources and metadata |
| `listeners/` | Deployed signal listener definitions and evaluation history |
| `config/` | Compute engine budget (`compute.json`) and private copies of imported API setup files |
| `.env` | Local API environment file when supplied; existing contents are never overwritten |
| `engines/`, `research-runtime/` | Retained native engine receipts and optional Docker research-runtime receipts |

Desktop, Listener, and Terminal launchers share the selected user data folder. To open a separate workspace for a single session, pass global `--home` before any CLI subcommand (`python -m quantlab --home "D:/Research/state" doctor`) or `-HomeDirectory` to the launcher.

### Compute engine, GPU and C++20 compiler settings

During installation or at any time under **Setup → Compute Engine, GPU & C++20 Compiler**, configure `<UserData>\config\compute.json`:

- **Max CPU Threads**: OpenMP thread limit for C++20 array, indicator, statistics, and ML operations.
- **Max Allowed Memory (MB)**: Memory budget enforced for compute workloads.
- **GPU Acceleration**: Select **DirectCompute (D3D11 HLSL)** for AMD Radeon, NVIDIA, or Intel GPUs, or **CPU Only**.
- **C++20 Compiler**: Inspect detected MSVC / Clang toolchains used for compiling C++20 custom nodes and Python-to-C++20 transpiled nodes.

### First launch, guided tour and bundled manuals

QuantLab2 Desktop requires Microsoft Edge WebView2 Runtime. On startup, the local service binds a loopback port using a private one-use launch ticket. Never share a launch URL, service token, state backup, or `.env` file.

After initial setup finishes or is deferred, QuantLab2 offers the interactive guided tour. Choose **Start tour**, **Not now**, or **Don't show again**. The nonmodal guide leaves the app interactive, supports **Back / Next**, **Topic / Step**, **Minimize**, and **Pause**, and never executes models, fetches providers, or places orders. Reopen it at any time from **Help / Tour** in the top bar.

Open **Manuals** in the navigation rail (or **Help / Tour → Manuals**) to read or download Markdown copies of all bundled manuals. CLI equivalents are `python -m quantlab manuals` and `python -m quantlab manual user --output USER_MANUAL.md`.

## 2. Desktop interface and navigation

QuantLab2 Desktop uses an integrated window top bar and an auto-collapsing navigation rail on the left:

- **Top bar**: Displays the current view breadcrumb, C++ engine readiness indicator, **Appearance** selector (**System**, **Light**, **Dark**), **Help / Tour**, **Refresh**, and native window controls (**Minimize**, **Maximize / Restore**, **Close**). Drag empty top-bar space to move the window; double-click to maximize or restore.
- **Navigation rail**: Collapses to an icon rail when unhovered and expands on hover or keyboard focus. **Research** is the primary canvas at the top, followed immediately by **Listeners**, **Projects**, **Sources**, **Explorer**, the expandable **Tools** group, **Setup**, and **Manuals**.

| View | Main task | Key checks before interpreting results |
| --- | --- | --- |
| Research | Visual node-based workbench with typed color-coded sockets | Saved graph revision, port types, source clocks, node warnings |
| Listeners | Visual node-based signal listeners and Windows notification service | Deployed graph revision, poll interval, cooldown, service status |
| Projects | Hypothesis records, linked evidence, data preparation, code and recurring runs | Project revision, frozen inputs, feature/label clocks, run lineage |
| Sources | Configure, fetch, import and inspect data source snapshots | Adapter status, key requirements, publication clocks, raw/adjusted basis |
| Explorer | Interactive charts, 2D/3D maps and retained raster/image inspection | Field mappings, sampled/excluded counts, source hashes, georeferencing |
| Tools → Workspace | Engine status, compute budget, saved datasets and recent activity | State directory, C++ library readiness, synthetic vs real data |
| Tools → Model library | Inspect any registered quantitative model's contract and sample | Units, assumptions, convergence and acceptance gates |
| Tools → Options | European/American pricing, simulation and implied volatility | Exercise convention, dividend/rate assumptions, solver error |
| Tools → Volatility | Fit and evaluate saved implied-volatility smiles and surfaces | Quote conventions, train/holdout gates, maturity scope |
| Tools → Rates | Dated trades, discount curves, calendars and fixings | Index identity, day-count conventions, fixing availability |
| Tools → Portfolio risk | Historical/conditional risk and portfolio allocation | Return alignment, horizon, exposure units, residual diagnostics |
| Tools → Backtest | Lagged strategy simulation | Costs, signal availability, holdout split, source binding |
| Tools → Paper portfolios | Persistent cash/share books, history and rebalances | Base currency, account revision, frozen rebalance preview |
| Tools → Portfolio planner | Multi-period allocation planning and first-step preview | Forecast horizon, costs, cash constraints, baseline revision |
| Tools → Currencies | Multi-currency reporting, FX stress and P&L bridges | Common FX date, lag, fixed-holding vs ledger scope |
| Tools → Monitoring | Local portfolio/input diagnostic rules and alerts | Worker activity, eligible saved observations, thresholds |
| Tools → Runs | Inspect, reproduce and compare retained calculations | Resolved inputs, dataset/engine hashes, warnings |
| Tools → Operations | Source validation evidence, durable jobs and queue state | Latest observation vs explicit check vs ingestion time |
| Setup | Source wizard, credentials, IBKR, traffic feeds, compute budget | Required fields, active connection status, thread/GPU limits |
| Manuals | Read and download bundled Markdown manuals | Installed version and reference appendices |

## 3. Data sources, connections and imports

### First-run source wizard and configuration import

Open **Setup → Setup wizard** (or run it on first launch) to configure data connections:

1. Select only the sources you intend to use; filter by category, status, or access tier. Free sources may still require a personal API key.
2. Enter required credentials for each selected provider. Saved secrets are never disclosed in the UI; leaving a saved field blank retains the stored value.
3. Configure browser sign-in instructions for providers requiring interactive login. Never paste browser cookies or brokerage passwords into API key fields.
4. Confirm personal research, storage, and display permissions.
5. Review and finish. Check **Use local data only** (or **Keep existing sources; skip provider setup** when connections are already saved) to finish without adding a provider and work with imported files or the retained bundled studies.

For repeatable setup from a JSON config and `.env` file, preview with `python -m quantlab setup --config PATH --dry-run` before running `python -m quantlab setup --config PATH`. See [SETUP_CONFIG.md](../SETUP_CONFIG.md) for the schema. In file-based imports, `<UserData>\.env` takes precedence over the config's referenced environment file.

### Session-start sign-ins and IBKR Client Portal Gateway

The session checklist tracks enabled connections that require interactive browser authentication, including custom browser-session feeds and IBKR. Open each listed login in your browser, complete login/MFA, and recheck status.

IBKR connects locally through **Client Portal Gateway**. If installed via the installer's optional IBKR component, QuantLab2 manages the local Gateway whenever **Setup → Use IBKR** is enabled. You can also point QuantLab2 to an external local Gateway by setting its port and certificate SHA-256 fingerprint. QuantLab2's IBKR adapter is read-only (listing lookup, quotes, and daily history); it does not import positions or submit orders. See [IBKR.md](../IBKR.md) for exact setup and verified scope.

### State and provincial traffic feeds

Open **Setup → Traffic feeds** to configure supported North American road, camera, and traffic event feeds one provider at a time. Keyless feeds such as California Caltrans and New York public cameras/events are marked **No API key** and can be opened immediately. Issued-key providers (such as Ontario, PennDOT, and Minnesota) store credentials locally; **Test saved connection** runs a bounded check and records validation evidence. See [TRAFFIC_SETUP.md](../TRAFFIC_SETUP.md) for registration links and the 50-state/DC capability matrix.

### Fetch, import and inspect datasets

In **Sources**, select an **implemented** source, verify its sample request, adjust only declared parameters, and run a bounded fetch. **Configurable** REST sources accept your own authorized endpoint and response mapping; **manual** and **candidate** entries document external data you can import locally.

Saved datasets retain original raw bytes and normalized records in content-hashed snapshots. Observation time, publication time, and download time are stored separately—an unknown original publication time stays unknown and is never invented or forward-filled in historical `as_of` queries.

Use **Import file** (in **Research**, **Sources**, or **Projects → Import file**) to import generic CSV/JSON tables, Parquet files, PNG/JPEG/TIFF images, UTF-8 text, or PDFs up to 64 MiB:

- Generic tables do not require market-specific `close` or `symbol` columns.
- In **Projects → Import file**, set explicit column types and publication clock mappings. Unspecified CSV columns remain text; JSON preserves nested types.
- The legacy `import-csv` CLI command imports market price series requiring `event_time` and `close` columns. Use raw prices when explicit splits and dividends are applied separately to avoid double-counting.

## 4. Research canvas (node-based workbench)

Open **Research** (top item in the navigation rail) to build end-to-end visual research pipelines. Graphs support up to **100 nodes** and **500 edges**.

### Typed color-coded ports and socket validation

Every node input and output declares a strict data type indicated by socket color, shape, and label:

| Port type | Color | Shape | Purpose |
| --- | --- | --- | --- |
| `Table` | Blue | Circle | Tabular dataset with named columns and lineage hashes |
| `Series` | Teal | Circle | 1D numeric time series or vector (required by TA indicators) |
| `OHLCV` | Indigo | Circle | Open/High/Low/Close/Volume market bar table |
| `Float` / `Int` | Cyan / Sky | Circle | Scalar numeric values |
| `Bool` | Amber | Diamond | Boolean flags and trigger conditions |
| `Text` | Pink | Circle | Strings, documents, and text collections |
| `Array` | Slate | Square | Ordered numeric or general lists |
| `Image` | Purple | Square | Retained image bytes or multi-band raster assets |
| `Model` | Violet | Square | Fitted ML, statistical, or calibration model artifacts |
| `Plot` | Rose | Square | Rendered visualization specification |
| `Signal` | Orange | Diamond | Triggered listener or trading signal payloads |

While dragging a wire from any socket, incompatible sockets dim automatically and invalid drops are rejected (for example, a `Table` cannot connect directly to a `Plot` input or a `Series`-only indicator without passing through **Series Extract**).

### Node library divisions

The left **Node library** organizes all operations into balanced divisions:

- **Data & Variables**: Typed intermediate and variable nodes (**Data Node**, **Float**, **Int**, **Bool**, **Text**, **Numeric Series**, **Table / CSV**, **JSON Object**, and **Image File**). Selecting a type dynamically matches both the input and output socket types and colors; provide values via inline fields, local file pickers, or an upstream wire.
- **Data Sources**: Configured provider connectors, **Saved Dataset**, and **Import File**.
- **Data Engineering**: Column selection, filtering, sorting, deduplication, imputation, joins (`Join Tables`, `Observation Join`, `Time-Aware As-Of Join`, `Stack Tables`), grouped aggregations, returns and feature transforms (`Log Return`, `Column Math`, `Threshold Code`, `Calendar Sum`, `Sample Dates`, `Grouped Indicator`, `Group Standardize`, `Group Demean`, `Lagged Window Standardize`, `Rolling Feature`), normalization, and chronological train/test splitting.
- **Logic & Control Flow**: Boolean gates, comparisons, series crossovers, scalar arithmetic, conditionals, and loops.
- **Technical Analysis**: 105+ native C++20 TA-Lib and Eigen technical indicators operating on `Series` and `OHLCV` sockets.
- **Statistics & Econometrics**: Hypothesis tests, distributions, regressions, correlation/cointegration, and time-series diagnostics.
- **Machine Learning & AI**: Gradient boosting, trees, SVM, clustering, PCA, anomaly detection, and ONNX model inference.
- **Computer Vision & Imagery**: Object detection, auto-labeling, segmentation, contours, morphology, optical flow, and satellite spectral/NDVI indices.
- **Natural Language & Text**: Document extraction, sentiment, TF-IDF, keywords, tokenization, and human-reviewed text evidence.
- **Quantitative Finance**: Pricing, volatility surfaces, rates, risk, portfolio optimization, factor models, and backtesting.
- **Visualizations**: **Interactive Displays** (`Interactive Display`, `Interactive Table Display`, `Interactive Plot Display`, `Candlestick Display`, `OHLC Display`) that render live inside the Research workspace—with searchable, sortable, column-filterable tables, volume-backed candlestick charts, and hover data-tips, OLS trendlines, moving averages, and ±1σ bands on plots—plus 2D plots, financial charts, 3D plots, maps & globes, hierarchy/flows, images/rasters, and **Tables** (`Data table`, `Sorted data table`, `Summary aggregated table`). Every visualization node always renders its output, and includes an optional **Save plot/table to user folder** toggle to export standalone `.svg`, `.csv`, and `.json` files directly into `<UserData>\exports\plots\`.
- **Code & Custom**: Sandboxed Python/SQL/C++20 code nodes plus imported Python and C++20 custom nodes.

Parameterized nodes across Technical Analysis, Statistics, Machine Learning, Vision, NLP, Data Engineering, Logic, Control Flow, and Listeners render compact **in-node sliders and controls** with sensible defaults, and expose every numeric slider parameter as a typed `Int` or `Float` input socket so values can also be driven dynamically from upstream **Data & Variables** nodes.

Use the search box to filter by name or category, star frequent nodes into **Favorites**, and use **Filters** to narrow by division or include paid/BYO providers. Double-click empty canvas space (or click **Add node**) for keyboard quick-search; drag a socket onto empty canvas space to search only compatible nodes and insert-and-connect in one step.

### Building, running, reopening and exporting graphs

1. Add a **Saved Dataset**, source connector, or **Import File** node and configure its fields in the right **Inspector**.
2. Wire preparation, indicator, logic, ML, vision, finance, or visualization nodes together. One `Table` wire carries both the dataset and its provenance hashes.
3. Click **Check** to validate required controls and typed connections without executing anything.
4. Click **Save** to store an immutable graph revision (incomplete drafts can be saved), then **Run graph** or **Save & run**. Data fetches and calculations run only after this explicit action.
5. Inspect outputs in the bottom **Data**, **Chart**, **Runs**, and **Project** tabs. **Undo / Redo** modify the graph draft only; they do not roll back completed fetches or saved receipts.

Partial and repeatable execution controls:

- **Run node + inputs**: Executes the selected node and its upstream prerequisites (upstream Fetch nodes run fresh requests).
- **Use saved inputs**: Executes only the selected node using verified completed predecessor outputs from a retained run of the same graph revision, rejecting missing, failed, or stale predecessors.
- **Saved graphs… / Saved revision**: Reopens any stored graph or historical revision. Saving requires the current revision ID so concurrent edits never overwrite silently.
- **Reproduce**: Replays a completed run from frozen evidence without making provider requests.
- **••• → Export saved graph / Import graph**: Exports or imports an exact recipe and hash (excluding datasets, credentials, and foreign project links).

### Bundled real-source studies

Eight complete real-data studies ship with QuantLab2 under **Projects → Bundled end-to-end studies**. Installing a study loads its retained snapshots, project revision, econometric evaluation graphs, and native C++20 companion workflows locally so you can inspect and replay every step without calling external providers. To refresh or recollect the underlying raw series from EIA, FRED, Tiingo, CFTC, or The Guardian, configure those provider keys under **Setup → Connections**.

| Study | Bundle ID | Outcome |
| --- | --- | --- |
| Panama Canal Shipping, Rainfall, and Brent Crude | `shipping_brent` | 🔴 |
| Treasury ETF Returns, Interest Rates, and Federal Reserve Statements | `tlt_news` | 🔴 |
| CFTC Wheat Positioning, Plains Weather, and WEAT Returns | `wheat_positioning` | 🟢 |
| Financial News Polarity and Long-Duration Treasury Returns | `news_treasury_polarity` | 🟢 |
| Short-Term Moving Average, RSI, and MACD Stock Signals | `ta_beginner_crossover_disproved` | 🔴 |
| Multi-Indicator Technical Stock Selection | `ta_multi_indicator_stock_edge` | 🟢 |
| Crude Oil Realized Volatility, Physical Inventories, and Credit Stress | `oil_volatility_multisource` | 🟢 |
| Nasdaq-100 (`QQQ`) Risk Regimes, Volatility Term Structure, and Cash-Account Defense | `qqq_cash_regime` | 🟢 |

Read the complete science-notebook writeup—**Aim**, **Hypothesis**, **Procedure**, **Results**, step-by-step **Implementation** tutorial, and **Conclusion**—for every study in [case studies](CASE_STUDIES.md) (`CASE_STUDIES.pdf`), or follow Lab 8 in the [tutorial workbook](TUTORIAL_WORKBOOK.md).

## 5. Technical analysis, logic and control flow

### Technical analysis indicators (C++20 TA-Lib & Eigen)

The **Technical Analysis** division provides 112 native C++20 indicators executed by **TA-Lib 0.6.4** and **Eigen 3.4**:

- **Overlap & moving averages**: SMA, EMA, WMA, DEMA, TEMA, TRIMA, KAMA, MAMA, T3, Bollinger Bands, Keltner Channels, Donchian Channels, Parabolic SAR, Ichimoku, VWAP, Supertrend, Hull MA.
- **Momentum & oscillators**: RSI, MACD, Stochastic (`STOCH`, `STOCHF`, `STOCHRSI`), ADX, ADXR, AROON, CCI, CMO, MFI, MOM, PPO, ROC, TRIX, Ultimate Oscillator, Williams %R.
- **Volatility & volume**: ATR, NATR, True Range, OBV, Chaikin A/D, Chaikin Oscillator, Force Index, Ease of Movement, Historical Volatility, Parkinson/Garman-Klass estimators.
- **Candlestick pattern recognition & cycle transforms**: Full TA-Lib pattern detectors and Hilbert Transform indicators.

Single-series indicators accept strictly typed `Series` inputs (use **Series Extract** to pull a named column such as `close` from a `Table`), while bar-based indicators accept `OHLCV` inputs. Indicators output typed `Series` sockets so you can chain indicators (for example, an EMA of an RSI) or feed two moving averages directly into a **Crosses Above / Crosses Below** node to test crossover hypotheses.

### Boolean logic, comparisons and control flow

The **Logic & Control Flow** division enables full visual programming inside graphs:

- **Boolean & comparison operators**: `AND`, `OR`, `NOT`, `XOR`, `>`, `>=`, `<`, `<=`, `==`, `!=`, `In Range`, `Crosses Above`, and `Crosses Below`.
- **Scalar & series math**: Add, subtract, multiply, divide, log, power, absolute value, clamp, and rolling/aggregate reductions (`Mean`, `Median`, `Min`, `Max`, `Sum`, `Last Value`).
- **Branching & loops**: **If / Else**, **Switch**, **Condition Gate** (blocks or passes downstream execution based on a `Bool` input), **For Each** (iterates over array/table items), and **While Loop** (bounded iterative evaluation with explicit max-iteration guard).

## 6. Statistics, machine learning, computer vision and NLP

All numerical, statistical, ML, vision, and NLP nodes run natively in `quantlab-core.exe` (C++20).

### Statistics and econometrics

Powered by **Eigen 3.4** and **Boost.Math 1.87**:

- **Descriptive & distributions**: Summary statistics, quantiles, skewness/kurtosis, Normal, Student-t, Chi-Square, F, Beta, Gamma, Poisson, and empirical CDF/PDF evaluations.
- **Hypothesis testing**: One/two-sample t-test, Welch t-test, paired t-test, Mann-Whitney U, Kolmogorov-Smirnov, Chi-Square goodness-of-fit/independence, ANOVA, Shapiro-Wilk/Jarque-Bera normality, ADF stationarity, and Granger causality.
- **Regression & time series**: OLS, WLS, Ridge/Lasso, GLM, ARIMA, SARIMA, ACF/PACF, seasonal decomposition, rolling correlation/beta, cointegration, and Kalman filtering.

### Machine learning, AI and ONNX Runtime

Powered by **Microsoft LightGBM 4.7**, **OpenCV 4.12 ML**, **Eigen 3.4**, and **Microsoft ONNX Runtime 1.32**:

- **Supervised learning**: LightGBM Gradient Boosted Trees (classification & regression), Decision Trees, Random Forests, Support Vector Machines (SVM), Logistic Regression, Linear/Ridge/Lasso Regression, and k-Nearest Neighbors.
- **Unsupervised learning & anomaly detection**: K-Means, DBSCAN, Gaussian Mixture Models, PCA, SVD, Isolation/statistical Anomaly Detection, and Feature Importance.
- **Evaluation & external models**: Cross-validation, confusion matrix, ROC/AUC, regression error metrics, and **ONNX Model Inference** to execute exported PyTorch, TensorFlow, or scikit-learn `.onnx` models directly inside C++20 workflows.

### Computer vision and imagery

Powered by **OpenCV 4.12 C++**:

- **Object detection & auto-labeling**: Salient-region, Haar/HOG, contour-based, and ONNX-backed object detection nodes plus **Auto-Label** nodes that generate structured bounding-box tables and class labels from retained images.
- **Image processing & segmentation**: Resize/crop, color-space conversion, histogram equalization, Gaussian/bilateral/median filtering, Canny/Sobel edge detection, thresholding, watershed/K-Means segmentation, connected components, contour extraction, morphological operations, template matching, feature keypoints, and optical flow.
- **Satellite & spectral imagery**: **Spectral band summary** and **NDVI + quality mask** for calibrated Sentinel-2 B04/B08 scenes on matching grids with optional SCL quality screening. Inspect valid/excluded pixel counts and acquisition clocks; thumbnails or uncalibrated RGB previews are not reflectance measurements.

![Retained Sentinel-2 B04, B08, and SCL inputs connected to NDVI](images/workflow-raster-join.png)

### Natural language processing and text review

- **C++20 text analytics**: Tokenization, n-grams, TF-IDF vectorization, cosine similarity, keyword/entity extraction, and lexicon/polarity scoring.
- **Document extraction & human-reviewed evidence**: Connect **Saved Dataset → Extract document text** (HTML, UTF-8 text, or selected digital PDF pages) and feed **Text features / review** to preview candidate sentences, numbers, currencies, units, ranges, and entity/date spans. Select candidates, assign reviewed feature names and units, and explicitly publish reviewed features before joining them by available time with **Join by available time**. New previews never auto-approve candidates.

![Text review: selecting a quantity and reviewing feature name, unit, entity, and date evidence](images/workflow-text-review.png)

![Retained Fed statement showing the 0 to 1/4 percent source span](images/study-tlt-news-source.jpg)

## 7. Node-based signal listeners and Windows notifications

Open **Listeners** (second item in the navigation rail) to build, deploy, and monitor continuous node-based signal listeners.

![Signal Listeners studio and background service controls](images/listeners-dashboard.png)

### Listener canvas, two notification types, and starter templates

The **Node Canvas** tab embeds the full typed node workbench with dedicated **Listener Actions** nodes supporting two first-class notification types:

1. **Metric Notification (`Metric Notification (Value Threshold)`)**: Alerts whenever any metric or series you compute—predicted volatility, RSI, inventory anomaly, drawdown, or custom ML score—hits your configured threshold or range (`>`, `>=`, `<`, `<=`, `==`, `between`, `outside`), sending a native QuantLab2 toast such as `"QQQ · 21d Predicted Volatility"`.
2. **Signal Notification (`Signal Notification (Bullish / Bearish / Hold)`)**: Classifies any chosen product as **Bullish**, **Bearish**, or **Hold** using either numeric score thresholds (with `higher_is_bullish` or `lower_is_bullish` direction—for example, low volatility + uptrend = Bullish, stress volatility = Bearish) or explicit upstream boolean condition wires (`bullish_condition`, `bearish_condition`). Emits native Windows notifications titled `"QQQ is Bullish"`, `"QQQ is Bearish"`, or `"QQQ is Hold"` (configurable via `notify_on_hold`), alongside color-coded `BULLISH` / `BEARISH` / `HOLD` badges in the listener history.

Wire **any** combination of Data Sources, Saved Datasets, Technical Indicators, Logic/Crossovers, Statistical tests, ML/ONNX predictions, Vision object detectors, or NLP nodes into **Signal Notification (Bullish / Bearish / Hold)**, **Metric Notification (Value Threshold)**, **Threshold Trigger**, **Condition Gate**, **Custom Windows Notification**, **Log Event**, and **Webhook Dispatch**. Use the **Starter templates…** selector in the header to load an editable starting graph (**Signal Notification (Bullish/Bearish/Hold)**, **Metric Notification (Value Threshold)**, **EMA Crossover Graph**, **Anomaly Monitor Graph**, or **Vision Detection Graph**) onto the canvas and customize any node.

### Deploying listeners, Windows startup, and native QuantLab2 notifications

1. Build and test your graph on the **Node Canvas**, then click **Deploy Listener** in the canvas toolbar.
2. Specify the **poll interval** (15–86,400 seconds), **alert cooldown** (0–604,800 seconds), and whether to **Notify only on state changes** (recommended for Signal Notifications so QuantLab2 notifies on regime transitions such as `Hold → Bullish` or `Hold → Bearish` without repeating identical alerts).
3. Switch to **Active Listeners** to evaluate any listener immediately (**Evaluate now**), reopen its graph (**Open graph**), pause/resume, or delete it.
4. Switch to **Service & History** (or open **Setup → Signal Listener Engine & Windows Startup**) to start or stop the detached C++20 Windows background daemon (`quantlab-listener.exe`), toggle **Start listener engine at Windows sign-in** (modifiable at any time even if you skipped it during installation), dispatch a **Test Notification**, run **Check All Now**, and inspect full trigger and notification history.

All Windows notifications are dispatched natively from C++20 (`quantlab-listener.exe`) using the Windows Runtime Toast API (`IToastNotificationManagerStatics::CreateToastNotifierWithId(L"QuantLab2.Desktop")`) with a registered Start Menu shortcut and HKCU `AppUserModelId\QuantLab2.Desktop`—never through PowerShell—so Windows Action Center always displays **QuantLab2** as the sender. See Chapter 8 of [case studies](CASE_STUDIES.md) for a complete walkthrough building and deploying both notification types on `QQQ`.

## 8. Data explorer: charts, maps and imagery

Open **Explorer**, choose a **Saved snapshot**, select a **Record collection** (or **Inspect retained raw data / assets** for raw JSON arrays and retained PNG/JPEG/TIFF bytes), choose a **Visualization**, map its fields, and click **Render**.

Field discovery inspects up to 1,000 rows and 240 fields. Blanks, booleans, and nonfinite values are excluded rather than coerced to zero.

| Family | Views | Required mapping or source |
| --- | --- | --- |
| Time and prices · 5 | Line, area, bar, candlestick + volume, OHLC | X/time plus value; candles/OHLC require open, high, low, close; volume optional |
| Statistics · 7 | Scatter, bubble, histogram, 2D histogram, box, violin, correlation matrix | Numeric values; pairs for relationships, nonnegative bubble area, optional groups |
| Grids and 3D · 5 | Heatmap, contour, 3D surface, 3D scatter, 3D triangulated mesh | X/Y/Z or grid cell values |
| Composition and flows · 8 | Pie, donut, treemap, sunburst, waterfall, polar, ternary, Sankey | Labels and values, optional hierarchy, source/target nodes or ternary components |
| Geography · 4 | Map · 2D, globe · 3D, geographic tracks, country choropleth | Valid longitude/latitude or GeoJSON; ISO-3/ADM0 codes for choropleths |
| Images · 2 | Image asset, GeoTIFF raster / pixels | Retained image bytes; supported CRS and affine transform for map overlay |
| Inspection · 1 | Table | Any supported saved record collection |

After rendering, inspect **Quality, sampling and source** (default 5,000 examined rows; maximum 20,000 evenly sampled rows retaining both endpoints). Supported GeoTIFF/COG rasters allow band selection, raw scalar inspection, RGB display conversion, and map placement for EPSG:4326, EPSG:3857, or WGS84 UTM transforms (display capped at 1,024 px/side; decoder bounds 16,384 px/side, 64M pixels, 16 bands).

- **Save plot / Reopen a plot**: Stores an immutable plot specification bound to dataset and renderer hashes.
- **Spec JSON / Import plot JSON**: Exports or imports definitions up to 64 KiB within the same workspace.
- **PNG / SVG / CSV export**: Exports rendered charts, map canvases, or plotted rows (with CSV formula-prefix safety enabled by default).

See [DATA_EXPLORER.md](../DATA_EXPLORER.md) for complete raster, geometry, and export specifications.

## 9. Research projects, custom code and custom nodes

### Projects, data preparation and signal tests

Open **Projects** (or click **Open project / compare / report** from a graph's **Project** tab) to maintain immutable research records:

- **Create project / Save revision**: Links frozen datasets, graphs, plots, code runs, and model receipts under a documented hypothesis. Older revisions are read-only.
- **Prepare a saved dataset**: Builds deterministic multi-step pipelines (select, rename, filter, group aggregate, returns, lagged rolling features, publication-aware as-of joins) that output a new derived dataset while keeping parents untouched. Use **Verify reproduction** to verify lineage hashes offline.
- **Test a signal**: Binds a prepared dataset to native C++20 `factor`, `factor_model`, `nested_research`, `purged_cv`, or `execution_backtest` with explicit feature, target, decision, publication, and maturity columns.

### Custom nodes (Python, C++20 and Python-to-C++20 transpiler)

Extend the node library with your own reusable functions:

1. Click **Import custom node** in the Research node library header, or place `.py` or `.cpp` files directly into `<UserData>\custom_nodes` and click **Rescan folder**.
2. Type annotations map directly to QuantLab2's color-coded typed ports (`float`, `int`, `bool`, `str`, `list`, `dict`, `Table`, `Series`, `Image`).
3. Python custom nodes can be transpiled to native **C++20** for compiled execution alongside `quantlab-core.exe`.

See the [Custom Nodes Guide](pdf/CUSTOM_NODES_GUIDE.pdf) and [CUSTOM_NODES.md](../CUSTOM_NODES.md) for signatures, compilation, and worked examples.

### Isolated custom code and recurring schedules

Under **Projects → Code**, write or import **Python**, **SQL (DuckDB)**, or **C++20** scripts bound to selected frozen datasets and retained assets:

- Saving a code draft does not require Docker.
- Executing custom code or built-in PDF/raster container jobs uses the optional offline Linux **research runtime** (no network access, no host execution fallback). Click **Build research runtime** using an existing Docker installation.
- Publish script outputs (JSON/CSV tables or images) as new datasets with explicit type and publication-clock policies.

Under **Projects → Recurring runs**, create schedules linked to a retained workflow, model, or code run. Schedules start paused unless explicitly enabled, skip missed slots without overlapping active jobs, and require the local worker (`python -m quantlab worker`) or desktop service to be running.

## 10. Quantitative finance workbenches

Access specialized finance tools under **Tools** in the navigation rail (or add any of their underlying C++20 methods directly as nodes in **Research**):

### Model library, options, volatility and rates

- **Model library**: Browse all 60 registered quantitative models, inspect exact input schemas, units, assumptions, and hypothetical samples, run calculations, and replay receipts under **Runs**.
- **Options**: European and American pricing (Black-Scholes, Binomial Tree, Monte Carlo), Greeks, and implied volatility solvers.
- **Volatility**: Fit, validate, and store implied-volatility smiles and surfaces with train/holdout acceptance gates.
- **Rates**: Dated fixed-income cashflows, discount curve bootstrapping, calendars, day-count conventions, and fixing coverage checks.

### Portfolio risk, backtesting and paper portfolios

- **Portfolio risk & Backtest**: Historical/conditional risk metrics (VaR, CVaR, drawdown, factor exposures), portfolio construction, lagged moving-average and execution backtests, event studies, and walk-forward validation.
- **Paper portfolios**: Persistent long-only cash/share books in a single base currency. Supports explicit buys, sells, deposits, withdrawals, splits, dividends, fees, interest, and two-step preview-and-commit rebalancing. Every mutation requires the expected account revision and a unique logical request ID. Use the paginated **valuations**, **events**, and **receipts** tabs and **Replay** to audit any historical balance. See [PAPER_HISTORY.md](../PAPER_HISTORY.md).

### Portfolio planner, currencies and monitoring

- **Portfolio planner**: Multi-period optimization with cash flows, reserves, turnover/holding constraints, and transaction costs; only the first accepted step can be staged into a reviewed paper rebalance preview.
- **Currencies**: Multi-currency consolidation, FX stress scenarios, fixed-holding attribution, and ledger P&L bridges using explicit common-date FX rates.
- **Monitoring**: Local diagnostic rules, threshold evaluations, and alert acknowledgment/resolution workflows.

## 11. Terminal CLI (`QuantLab2 Terminal` and `python -m quantlab`)

Every major QuantLab2 capability is scriptable from **QuantLab2 Terminal** or any shell via `python -m quantlab`. Global options precede the subcommand:

```powershell
python -m quantlab [--home "PATH_TO_STATE_DIR"] <command> [options]
```

Run `python -m quantlab --help` for the complete list of 116 subcommands, or `python -m quantlab <command> --help` for exact flags. Start an interactive session with `python -m quantlab shell`.

### CLI command groups

| Group | Key subcommands | Purpose |
| --- | --- | --- |
| Diagnostics & server | `doctor`, `validation`, `serve`, `token`, `shell`, `demo` | Verify C++20 engine & libraries, inspect validation evidence, start local server, launch interactive CLI, generate synthetic tutorial data |
| Setup & connections | `setup`, `connect`, `connections`, `disconnect`, `session-setup`, `validate-sources` | Import JSON/`.env` API config (`--dry-run` supported), manage masked keys, check session sign-ins, run bounded provider checks |
| Data & datasets | `catalog`, `fetch`, `import-file`, `import-csv`, `import-json`, `datasets`, `dataset`, `inspect-data`, `research-file` | Browse 140+ sources, fetch bounded data, import tables/images/PDFs, inspect snapshot quality and clocks |
| Research graphs | `graphs`, `graph-capabilities`, `graph-create`, `graph-validate`, `graph-compile`, `graph-save`, `graph-run`, `graph-runs`, `graph-run-receipt`, `graph-export`, `graph-import` | Inspect typed node capabilities, validate/compile/save/run visual graphs from the terminal, inspect run receipts, export/import graph recipes |
| Models & pipelines | `methods`, `run`, `experiments`, `experiment`, `reproduce`, `pipeline`, `workflows`, `workflow`, `reproduce-workflow` | List 60 model contracts, execute C++20 methods with JSON parameter files, run multi-step pipelines, replay archived receipts |
| Projects, prep & code | `projects`, `project`, `project-create`, `project-revise`, `project-compare`, `project-report`, `project-entities`, `research-prepare`, `research-get`, `research-reproduce`, `research-runtime`, `research-save`, `research-execute`, `research-scripts`, `research-script`, `research-script-reproduce`, `research-artifact`, `research-publish`, `research-export` | Manage immutable projects, prepare derived datasets, build/run isolated Python/SQL/C++20 code, publish artifacts |
| Text & raster built-ins | `extract-document`, `extracted-document`, `reproduce-document`, `text-features`, `raster-features`, `raster-feature`, `reproduce-raster-feature` | Run deterministic PDF/text extraction, review/publish text features, compute spectral band summaries and calibrated NDVI |
| Custom nodes | `custom-nodes`, `custom-node-import`, `custom-node-run`, `custom-node-result` | Discover, import, execute, and inspect Python and C++20 custom nodes |
| Signal listeners & jobs | `listener-tick`, `listener-daemon`, `jobs`, `job`, `queue`, `worker`, `cancel-job`, `research-schedules`, `research-schedule`, `research-schedule-save`, `research-schedule-action` | Evaluate due listeners, run the listener polling loop, manage durable background jobs and recurring research schedules |
| Paper, FX, planning & securities | `paper-accounts`, `paper-account`, `paper-history`, `paper`, `paper-replay`, `fx`, `fx-refresh`, `fx-replay`, `planning`, `planning-replay`, `monitoring`, `security-master`, `universe-views`, `universe`, `universe-view`, `reproduce-universe`, `history-reports`, `reconcile-events`, `certify-coverage`, `resolve-history`, `instrument` | Manage paper books and replay receipts, run FX attribution and multi-period planning, maintain point-in-time security master and calendars |
| Exports, manuals & backups | `export-capabilities`, `export-strategy`, `export-signals`, `manuals`, `manual`, `learning`, `backup`, `restore` | Export Pine v6 / Python signal scripts, list or save bundled manuals, inspect tour state, create and verify full workspace backups |

### Common CLI workflows

Check engine, native C++20 libraries, and workspace health:

```powershell
python -m quantlab doctor
python -m quantlab --home "D:/Research/state" doctor
```

Configure sources, fetch or import data, and inspect snapshots:

```powershell
python -m quantlab setup --config "C:/Research/api-config.json" --dry-run
python -m quantlab catalog
python -m quantlab import-file "C:/Research/observations.csv" --name "Reviewed input"
python -m quantlab datasets
python -m quantlab inspect-data DATASET_ID
```

Run C++20 models, compile/run research graphs, and replay receipts:

```powershell
python -m quantlab methods
python -m quantlab run pricing --file "examples/tutorials/pricing-parameters.json" --hypothesis "SYNTHETIC numerical exercise"
python -m quantlab reproduce RUN_ID
python -m quantlab graphs
python -m quantlab graph-compile GRAPH_ID
python -m quantlab graph-run GRAPH_ID
```

Manage custom nodes, signal listeners, and paper accounts:

```powershell
python -m quantlab custom-nodes
python -m quantlab custom-node-import "C:/Research/my_signal.cpp"
python -m quantlab listener-tick
python -m quantlab paper-history ACCOUNT_ID --section valuations --limit 25
python -m quantlab paper-replay ACCOUNT_ID
```

Run the complete simulated research pipeline without API keys:

```powershell
python examples/research/complete_workflow.py --home "build/research-tutorial-state" --output "build/research-tutorial.json"
```

## 12. Evidence, strategy exports, backup and recovery

### Reproducibility, integrity checks and operations

Opening any saved project, plot, prepared dataset, or linked artifact verifies its content hashes. Missing or tampered evidence rejects the read rather than silently substituting a newer snapshot or repairing a hash. In **Projects**, an unverifiable project is flagged **Integrity check failed** (or **Unreadable project** if its revision chain fails) while healthy projects remain usable.

In **Operations**, QuantLab2 separates **latest observation**, **last explicit provider check**, and **latest successful ingestion**. A historical credential failure remains recorded even if a later ingestion succeeds.

### Exporting strategy rules and signal packages

QuantLab2 supports three distinct export operations:

1. **Source / artifact download**: Copies exact retained Python/SQL/C++20 script bytes or output artifacts without translation.
2. **Projects → Export signals** (`export-signals`): Packages a reviewed saved target/signal table with source, decision, and availability metadata for offline replay.
3. **Supported SMA hypothesis export** (`export-strategy`): Translates a verified single-series, long/cash SMA backtest receipt (or explicit SMA rule) into **TradingView · Pine v6**, **IBKR · Python signals**, or **Questrade · Python signals** with a provenance manifest:

```powershell
python -m quantlab export-capabilities
python -m quantlab export-strategy --receipt BACKTEST_ID --target tradingview --output NEW_STRATEGY.pine
python -m quantlab export-strategy --file examples/exports/sma-rule.json --target ibkr --output NEW_IBKR_SCRIPT.py
python -m quantlab export-strategy --file examples/exports/sma-rule.json --target questrade --output NEW_QUESTRADE_SCRIPT.py
```

Generated scripts never overwrite existing files, exclude credentials and private notes, and output signals only (no automated order submission). Test generated Python scripts with `python SCRIPT.py --self-test` before use. See [examples/exports/README.md](../../examples/exports/README.md).

### Backup, verification and recovery

Create a consistent workspace backup (SQLite database, immutable snapshots, blobs, receipts, and recipes) and test restoring it into a new directory before replacing working state:

```powershell
python -m quantlab --home CURRENT_STATE backup NEW_BACKUP.zip
python -m quantlab restore NEW_BACKUP.zip --destination NEW_RESTORED_STATE
python -m quantlab --home NEW_RESTORED_STATE doctor
```

Restore verifies all member hashes, SQLite integrity, and retained runtime receipts, and never overwrites an existing destination. Encrypted credentials are bound to the original Windows user/machine profile and must be re-entered on a different profile or machine. Never delete your original state folder while troubleshooting.
