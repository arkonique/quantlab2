# QuantLab2 tutorial workbook

This workbook provides step-by-step hands-on labs to master QuantLab2's visual Research workbench, typed Data/Variable nodes, Interactive Displays, Signal Listeners, C++20 compute engine, Custom Nodes, and CLI. Use an isolated workspace (`--home`) when practicing so your production state stays clean. For the eight empirical real-data case studies, see [case studies](CASE_STUDIES.md).

## Lab 1. First workspace: frozen datasets and file imports

1. Launch **QuantLab2 Desktop** (or open a clean workspace with `python -m quantlab --home build/lab-state serve`).
2. Complete or defer the **Setup wizard** in **Setup → Setup wizard**. Check **Use local data only** if you want to practice without configuring providers. When connections are already saved, the same control reads **Keep existing sources; skip provider setup**.
3. Open **Sources** and click **Import file** (or **Research → Import file** at the bottom of the left node library).
4. Select any local `.csv`, `.json`, `.parquet`, `.png`/`.jpg`, `.txt`, or `.pdf` file up to 64 MiB:
   - Verify the previewed columns and data types.
   - Leave publication availability as **Unknown** unless you have a verified original release timestamp.
   - Click **Import**. QuantLab2 retains the exact raw bytes and content hashes (`raw_hash`, `records_hash`).
5. Confirm the imported dataset appears in **Sources** and **Tools → Workspace** with its row count and hash.

## Lab 2. Visual research canvas, typed ports and data variables

1. Open **Research** (top icon in the navigation rail) and click **New**.
2. Name the graph `Lab 2 Typed Pipeline` in the top toolbar and enter a short hypothesis in the bottom **Project** dock tab.
3. Add a **Saved Dataset** node from **Data Sources → Local & Saved** and pick the dataset from Lab 1 (or drag **Table / CSV Data** from **Data & Variables → Structured Data** to enter inline CSV or load a local CSV file directly inside the node).
4. Add a **Data Node (Typed Variable)** from **Data & Variables → Typed Variables**:
   - Use the in-node **Type** dropdown to switch between `Float`, `Int`, `Bool`, `Text`, `Series`, `Table / CSV`, `JSON Object`, and `Image File`.
   - Observe how both the input socket (`value`) and output socket (`value`) dynamically switch to the exact matching type and color.
   - Drag a wire from a `Float Variable` into another `Float Variable` to verify wired pass-through (the downstream node switches to `Driven by input wire`).
5. Test strict socket enforcement: drag a `Table` output socket toward empty canvas space or an incompatible socket (such as a `Plot` input or `Series`-only indicator). Incompatible sockets dim automatically and invalid drops are rejected.
6. Double-click empty canvas space (or drag any socket onto empty space) to open keyboard **Quick Add**, which filters to compatible nodes and wires them in one step.

## Lab 3. Technical analysis indicators, in-node sliders and control flow

1. Add a **Saved Dataset** containing OHLCV or price data (or use a **Numeric Series Data** node from **Data & Variables** with comma-separated prices).
2. If starting from a `Table`, add **Series Extract** from **Data Engineering → Series & OHLCV**, connect `Table → Table`, and type the price column name (e.g., `close`) right inside the node.
3. Add two **EMA** nodes and one **RSI** node from **Technical Analysis**:
   - Adjust the fast and slow EMA lookback periods directly using the **in-node sliders**. Both EMA nodes default to period `20`. The RSI node defaults to period `14`.
   - Add an **Integer Variable** node from **Data & Variables**, set its value to `10`, and wire its lime-green `Int` output directly into the first EMA node's `Period` (`Int`) input socket. Notice the slider converts cleanly to a **`Wired`** state driven by the upstream variable; deleting the wire restores the interactive slider.
4. Add **Crosses Above** from **Logic & Control Flow → Comparisons & Crossovers**, wire fast EMA to `A` and slow EMA to `B`.
5. Add **Compare** (`lt`, scalar `35`) on the RSI series, combine both `Bool` outputs with an **AND** gate, and wire the result into an **If / Else** or **Condition Gate** control-flow node.
6. Click **Check** to validate all ports and acyclic wiring, then click **Save & run**.

## Lab 4. Interactive displays, tables and plot exports

1. From **Visualizations → Interactive Displays**, add an **Interactive Plot Display**, an **Interactive Table Display**, and (for OHLCV price tables) a **Candlestick Display** to the Lab 3 canvas.
2. Wire the fast EMA `Series` into the **Interactive Plot Display** (`Viz / Data` socket) and wire the source `Table` into the **Interactive Table Display** (`Viz / Data` socket).
3. Click **Save & run**. Both visualizations render live directly inside their canvas cards without triggering canvas drag or zoom:
   - Inside the **Interactive Plot Display**: hover across the chart to inspect exact `(X, Y)` data-tip readouts, then toggle **Trendline** (displays OLS slope and $R^2$), **MA** (with inline window slider), **±1σ**, **Pts**, **Grid**, and **Log**, or switch between `Line`, `Bar`, `Scatter`, and `Table`.
   - Inside the **Interactive Table Display**: type in **Search all columns**, click any column header to sort ascending/descending, apply a numeric or text **Column Filter** (`contains`, `=`, `>`, `<`, etc.), and click **CSV** to copy filtered rows.
4. Add a **Data table** or **Line & Indicator Overlay** node from **Visualizations → Tables** / **2D plots**, open its Inspector, enable **Save plot/table to user folder (`exports\plots`)**, and set an optional export filename prefix (e.g., `lab4_ema`).
5. Run the graph and confirm the saved `.svg`, `.csv`, and `.json` files appear under `<UserData>\exports\plots\` (`%LOCALAPPDATA%\QuantLab2\state\exports\plots\`) while the interactive chart also displays in the bottom **Chart** dock.

## Lab 5. Statistics, machine learning and model evaluation

1. Start from a retained tabular dataset (at least 50 rows with numeric features and a target column).
2. Wire the dataset into **Train / Test Split** (`Data Engineering → Feature Engineering`), set `test_size = 0.3` using the in-node slider, and leave `shuffle` unchecked for chronological time-series splits.
3. Wire the `Train` output into **LightGBM Regressor** (`Machine Learning & AI → Supervised Regression`), enter the target column name, and tune `n_estimators`, `max_depth`, and `learning_rate` using the in-node sliders (or wire `Int`/`Float` Data nodes into their matching parameter ports).
4. Wire `Model` and `Test` into **Model Predict**, then wire actual and predicted `Series` into **Model Evaluate** (`task = regression`).
5. Add **Descriptive Statistics** or **Two-Sample Welch t-Test** (`Statistics & Econometrics`) on residuals or feature series to compute Boost.Math statistics natively in C++20.
6. Wire predictions into an **Interactive Display** node, click **Save & run**, and inspect metrics in both the Display card and the bottom **Runs** / **Data** tabs.

## Lab 6. Node-based signal listeners and Windows notifications

1. Open **Listeners** in the navigation rail directly beneath **Research**.
2. Open **Starter templates…** or build a listener graph from scratch: connect any **Data Source**, **Saved Dataset**, **Indicator**, **ML**, **Vision**, or **Logic** node into either:
   - **Metric Notification (Value Threshold)** (`Listener Actions → Notifications`) to alert whenever a calculated metric crosses a threshold or range; or
   - **Signal Notification (Bullish / Bearish / Hold)** (`Listener Actions → Notifications`) to classify a product as **Bullish**, **Bearish**, or **Hold** (via score thresholds or explicit `bullish_condition` / `bearish_condition` boolean wires) and send notifications such as `"QQQ is Bullish"`.
3. Adjust thresholds using the in-node sliders or by wiring a **Float Variable** node into `Threshold` / `Bullish Threshold` / `Bearish Threshold`.
4. Click **Deploy Listener** in the toolbar, choose a polling interval, alert cooldown, and **Notify only on state changes**, then start the background `quantlab-listener.exe` daemon under **Service & History** (and optionally toggle **Start listener engine at Windows sign-in** here or under **Setup → Signal Listener Engine & Windows Startup**).
5. Click **Evaluate now** on the deployed listener card to run its graph immediately and verify trigger status, colored `BULLISH` / `BEARISH` / `HOLD` / `METRIC` history badges, and native C++20 WinRT Windows notifications delivered directly by **QuantLab2** (never PowerShell).

## Lab 7. Compute engine, GPU benchmark, custom C++20 nodes and CLI

### Compute budget and GPU acceleration

1. Open **Setup** (`#settings`) and locate the **Compute Engine, GPU & C++20 Compiler** card.
2. Configure **Max CPU threads (OpenMP)**, **Max allowed memory (MB)**, and **GPU acceleration** (`Auto`, specific DXGI adapter, or `CPU Only`).
3. Click **Save compute budget**, then click **Run GPU vs CPU Benchmark** to measure 1,000,000-path GBM simulation throughput on your hardware.

### Custom Python and C++20 nodes

1. Open **Research → Node library → Code & Custom → Manage custom nodes**.
2. Import a `.py` or `.cpp` function file (or click **Open custom nodes folder** to edit directly in `<UserData>\custom_nodes\`).
3. When automatic Python-to-C++20 compilation is enabled, eligible numeric Python functions compile cleanly to native C++20 binaries automatically. See [custom nodes guide](../CUSTOM_NODES.md) for the full contract.

### Terminal CLI automation

Open **QuantLab2 Terminal** from the Start Menu (or run from the workspace folder):

```powershell
python -m quantlab --home "build/lab-state" status
python -m quantlab --home "build/lab-state" manuals
python -m quantlab --home "build/lab-state" manual case-studies --output CASE_STUDIES.md
python -m quantlab --home "build/lab-state" backup --output "build/lab-backup.zip"
```

## Lab 8. Running and reproducing the eight bundled case studies

1. Open **Projects** and scroll to **Bundled end-to-end studies** at the top of the page.
2. Pick any of the eight bundled real-data studies (`shipping_brent`, `tlt_news`, `wheat_positioning`, `news_treasury_polarity`, `ta_beginner_crossover_disproved`, `ta_multi_indicator_stock_edge`, `oil_volatility_multisource`, `qqq_cash_regime`) and click **Install & Open Project**.
3. Under **Linked Research graphs**, click **Open on Canvas** on the native C++20 companion graph (or **QQQ Cash Account · Signal & Metric Listener** inside `qqq_cash_regime`) and click **Run graph** to execute against the retained snapshots on `quantlab-core.exe` (no Docker or external API calls required during replay).
4. To execute the econometric holdout, Clark-West, and purged nested Ridge CV graphs (including the optional Python output-formatting node), build the local research runtime once via **Projects → Code → Build research runtime**, then run the graph and click **Reproduce** to verify exact hash-matched replay.
5. Follow the full science-notebook writeup and build-from-scratch Research + Listener canvas tutorials for every study in **[case studies](CASE_STUDIES.md)** (`CASE_STUDIES.pdf`).
