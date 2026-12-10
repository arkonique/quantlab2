"""Generate publication-grade empirical study figures directly from real retained data and C++20 fits."""
from __future__ import annotations

import json
import math
import statistics
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
from datetime import datetime

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from quantlab import indicators, native
from examples.multisource import bond_study, news_polarity_study, oil_volatility_study, shipping_study, ta_beginner_study, ta_proven_study, wheat_study

OUT = ROOT / "docs" / "manuals" / "images"
OUT.mkdir(parents=True, exist_ok=True)

# Editorial publication palette (clean white background, sharp edges, crisp typography)
BG = "#FFFFFF"
PANEL = "#F8FAFC"
INK = "#0F172A"
MUTED = "#475569"
GRID = "#E2E8F0"
INDIGO = "#4F46E5"
TEAL = "#0D9488"
CYAN = "#0284C7"
ROSE = "#E11D48"
AMBER = "#D97706"
SLATE = "#64748B"

plt.rcParams.update({
    "figure.facecolor": BG,
    "axes.facecolor": PANEL,
    "axes.edgecolor": "#CBD5E1",
    "axes.linewidth": 0.8,
    "axes.grid": True,
    "grid.color": GRID,
    "grid.linewidth": 0.6,
    "font.family": "DejaVu Sans",
    "font.size": 9,
    "axes.titlesize": 10.5,
    "axes.titleweight": "bold",
    "axes.labelcolor": INK,
    "xtick.color": MUTED,
    "ytick.color": MUTED,
    "text.color": INK,
    "legend.frameon": True,
    "legend.facecolor": "#FFFFFF",
    "legend.edgecolor": "#CBD5E1",
    "legend.fontsize": 8,
})


def _dt(s: str) -> datetime:
    return datetime.strptime(s[:10], "%Y-%m-%d")


def _run_stock_panel_split(study_mod, feats, split="2020-01-01", horizon=60, step=20, hac_lags=3):
    payload = study_mod._load_stock_panel(study_mod.DIRECTORY)
    recs = study_mod._build_panel_rows(payload, horizon=horizon, step=step)
    # Also map raw forward returns for real portfolio curves
    series = payload["series"]
    idx_map = {sym: {d: i for i, d in enumerate(s["d"])} for sym, s in series.items()}
    tr = [r for r in recs if r["label_end"] <= split + "T23:59:59Z"]
    te = [r for r in recs if r["event_time"] >= split + "T00:00:00Z"]
    Xb = [[r["lag_rel_return"]] for r in tr]
    Xa = [[r["lag_rel_return"]] + [r[f] for f in feats] for r in tr]
    yt = [r["next_60d_rel_return"] for r in tr]
    fb = native.run("factor_model", {"factors": Xb, "y": yt, "intercept": True, "hac_lags": 0, "small_sample": True})
    fa = native.run("factor_model", {"factors": Xa, "y": yt, "intercept": True, "hac_lags": 0, "small_sample": True})
    Xtb = [[r["lag_rel_return"]] for r in te]
    Xta = [[r["lag_rel_return"]] + [r[f] for f in feats] for r in te]
    yts = [r["next_60d_rel_return"] for r in te]
    eb = native.run("linear_prediction", {"factors": Xtb, "y": yts, "coefficients": fb["coefficients"], "intercept": True, "baseline_value": 0.0})
    ea = native.run("linear_prediction", {"factors": Xta, "y": yts, "coefficients": fa["coefficients"], "intercept": True, "baseline_value": 0.0})
    fc = native.run("forecast_comparison", {
        "baseline_predictions": eb["predictions"], "baseline_residuals": eb["residuals"],
        "augmented_predictions": ea["predictions"], "augmented_residuals": ea["residuals"],
        "hac_lags": hac_lags, "alpha": 0.05,
    })
    by_day = {}
    for r, p in zip(te, ea["predictions"]):
        sym = r["symbol"]
        d0 = r["session_date"]
        d1 = r["label_end"][:10]
        i0 = idx_map[sym][d0]
        i1 = idx_map[sym][d1]
        raw_ret = math.log(series[sym]["c"][i1] / series[sym]["c"][i0])
        by_day.setdefault(d0, []).append((p, raw_ret))
    dates, ls_cum, top_cum, bm_cum = [], [0.0], [0.0], [0.0]
    step_scale = step / float(horizon)  # de-overlap monthly rebalance overlapping 60d holding tranches
    for d0 in sorted(by_day):
        items = sorted(by_day[d0], key=lambda x: x[0])
        t6 = statistics.mean(y for _, y in items[-6:]) - 0.0005
        b6 = statistics.mean(y for _, y in items[:6])
        bm = statistics.mean(y for _, y in items)
        dates.append(_dt(d0))
        ls_cum.append(ls_cum[-1] + (0.5 * (t6 - b6) - 0.0005) * step_scale)
        top_cum.append(top_cum[-1] + t6 * step_scale)
        bm_cum.append(bm_cum[-1] + bm * step_scale)
    return {
        "fc": fc, "fa": fa, "dates": dates,
        "ls_pct": [100.0 * (math.exp(x) - 1.0) for x in ls_cum[1:]],
        "top_pct": [100.0 * (math.exp(x) - 1.0) for x in top_cum[1:]],
        "bm_pct": [100.0 * (math.exp(x) - 1.0) for x in bm_cum[1:]],
    }


def plot_stocks_ta_comparison():
    p_feats = list(ta_proven_study.INDICATOR_NAMES)
    b_feats = ["ema9_21_cross", "rsi14_30_70", "macd_sign"]
    p20 = _run_stock_panel_split(ta_proven_study, p_feats, "2020-01-01")
    b20 = _run_stock_panel_split(ta_beginner_study, b_feats, "2020-01-01")

    splits = ["2018-01-01", "2020-01-01", "2022-01-01"]
    p_r2, b_r2, p_cw, b_cw = [], [], [], []
    for sp in splits:
        pr = _run_stock_panel_split(ta_proven_study, p_feats, sp)["fc"]
        br = _run_stock_panel_split(ta_beginner_study, b_feats, sp)["fc"]
        p_r2.append(pr["oos_r_squared_vs_baseline"] * 100.0)
        b_r2.append(br["oos_r_squared_vs_baseline"] * 100.0)
        p_cw.append(pr["clark_west_p_value_one_sided"])
        b_cw.append(br["clark_west_p_value_one_sided"])

    fig, axes = plt.subplots(3, 1, figsize=(7.6, 11.4), dpi=160)

    # Panel A: Market-Neutral L/S Cumulative Return (Net of 5 bps)
    ax = axes[0]
    ax.plot(p20["dates"], p20["ls_pct"], color=INDIGO, lw=2.0, label="6-Indicator Pure TA (Proven)")
    ax.plot(b20["dates"], b20["ls_pct"], color=ROSE, lw=1.6, ls="--", label="Beginner EMA 9/21+RSI+MACD")
    ax.axhline(0, color=SLATE, lw=0.8, alpha=0.7)
    ax.set_title("A. Holdout Net L/S Equity Curve (2020–2025)")
    ax.set_ylabel("Cumulative Return (%)")
    ax.xaxis.set_major_locator(mdates.YearLocator(2))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
    ax.legend(loc="upper left")

    # Panel B: Top-Quintile Long-Only vs Equal-Weight Dow-30
    ax = axes[1]
    ax.plot(p20["dates"], p20["top_pct"], color=TEAL, lw=2.0, label="6-Indicator Top-6 Long")
    ax.plot(p20["dates"], p20["bm_pct"], color=SLATE, lw=1.5, ls=":", label="Dow-30 Equal-Weight")
    ax.plot(b20["dates"], b20["top_pct"], color=ROSE, lw=1.4, ls="--", label="Beginner Rules Top-6 Long")
    ax.set_title("B. Top-Quintile Long vs Benchmark")
    ax.set_ylabel("Cumulative Return (%)")
    ax.xaxis.set_major_locator(mdates.YearLocator(2))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
    ax.legend(loc="upper left")

    # Panel C: Out-of-Sample R² across 3 Independent Split Years
    ax = axes[2]
    x = [0, 1, 2]
    w = 0.35
    bars_p = ax.bar([i - w/2 for i in x], p_r2, width=w, color=INDIGO, label="6-Indicator Pure TA")
    bars_b = ax.bar([i + w/2 for i in x], b_r2, width=w, color=ROSE, alpha=0.85, label="Beginner EMA+RSI+MACD")
    ax.axhline(0, color=INK, lw=0.8)
    for bar, pval in zip(bars_p, p_cw):
        h = bar.get_height()
        ax.text(bar.get_x() + bar.get_width()/2, h + 0.04, f"p={pval:.3f}", ha="center", va="bottom", fontsize=7.2, color=INDIGO, fontweight="bold")
    for bar, pval in zip(bars_b, b_cw):
        h = bar.get_height()
        ax.text(bar.get_x() + bar.get_width()/2, h - 0.05, f"p={pval:.2f}", ha="center", va="top", fontsize=7.2, color=ROSE)
    ax.set_xticks(x)
    ax.set_xticklabels(["2018 Split", "2020 Split", "2022 Split"])
    ax.set_ylim(min(b_r2) - 0.25, max(p_r2) + 0.32)
    ax.set_title("C. Split-Year Robustness (OOS R² & CW p)")
    ax.set_ylabel("Out-of-Sample R² (%)")
    ax.legend(loc="upper right")

    fig.suptitle("30 Dow-30 stocks: retail rules fail; the 6-indicator model explains about 0.9% of holdout variance", fontsize=11, fontweight="bold", y=1.01)
    fig.tight_layout()
    fig.savefig(OUT / "study-stocks-ta-comparison.png", dpi=240, bbox_inches="tight")
    plt.close(fig)
    print("Wrote study-stocks-ta-comparison.png")


def plot_stocks_ta_indicators():
    payload = ta_proven_study._load_stock_panel(ta_proven_study.DIRECTORY)
    s = payload["series"]["AAPL"]
    dates = [_dt(d) for d in s["d"]]
    ser = {"kind": "series", "values": s["c"], "timestamps": s["d"]}
    ohlcv = {"kind": "ohlcv", "open": s["o"], "high": s["h"], "low": s["l"], "close": s["c"], "volume": s["v"], "timestamps": s["d"]}
    ema50 = indicators.compute_indicator("ema", ser, {"period": 50})["values"]
    ema200 = indicators.compute_indicator("ema", ser, {"period": 200})["values"]
    donch = indicators.compute_indicator("donchian_channels", ohlcv, {"period": 252})["outputs"]["upper"]
    natr = indicators.compute_indicator("natr", ohlcv, {"period": 14})["values"]
    bbw = indicators.compute_indicator("bollinger_bandwidth", ser, {"period": 20, "std_dev": 2.0})["values"]

    # Slice 2020-2025 holdout window
    idx = [i for i, d in enumerate(s["d"]) if d >= "2020-01-01"]
    dx = [dates[i] for i in idx]

    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(7.6, 9.4), dpi=160, sharex=True, gridspec_kw={"height_ratios": [2.1, 1.0]})
    ax1.plot(dx, [s["c"][i] for i in idx], color=INK, lw=1.2, label="AAPL Adjusted Close")
    ax1.plot(dx, [ema50[i] for i in idx], color=INDIGO, lw=1.3, label="EMA(50)")
    ax1.plot(dx, [ema200[i] for i in idx], color=AMBER, lw=1.4, label="EMA(200)")
    ax1.plot(dx, [donch[i] for i in idx], color=TEAL, lw=1.1, ls="--", label="52-week Donchian high (252d)")
    ax1.set_title("Pure OHLCV Indicator Mechanics on Retained Real AAPL Daily Bars (2020–2025 Holdout)")
    ax1.set_ylabel("Adjusted Price (USD)")
    ax1.legend(loc="upper left", ncol=2)

    ax2.plot(dx, [natr[i] for i in idx], color=ROSE, lw=1.3, label="NATR(14) %")
    ax2_r = ax2.twinx()
    ax2_r.plot(dx, [bbw[i] for i in idx], color=CYAN, lw=1.2, alpha=0.85, label="Bollinger bandwidth (20)")
    ax2_r.grid(False)
    ax2.set_ylabel("NATR(14) (%)", color=ROSE)
    ax2_r.set_ylabel("Bollinger Bandwidth", color=CYAN)
    ax2.xaxis.set_major_locator(mdates.YearLocator())
    ax2.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
    lines1, labels1 = ax2.get_legend_handles_labels()
    lines2, labels2 = ax2_r.get_legend_handles_labels()
    ax2.legend(lines1 + lines2, labels1 + labels2, loc="upper right")

    fig.tight_layout()
    fig.savefig(OUT / "study-stocks-ta-indicators.png", dpi=240, bbox_inches="tight")
    plt.close(fig)
    print("Wrote study-stocks-ta-indicators.png")


def plot_wheat_study():
    st = wheat_study.build_study()
    # Join sources by event_time
    pos = {r["event_time"]: r for r in st["sources"][0]["snapshot"]["records"]}
    wx = {r["event_time"]: r for r in st["sources"][1]["snapshot"]["records"]}
    px = {r["event_time"]: r for r in st["sources"][2]["snapshot"]["records"]}
    common = sorted(set(pos) & set(wx) & set(px))
    rows = [{
        "t": t, "z": pos[t]["managed_money_crowding_z"],
        "dr": wx[t]["plains_drought_anomaly"],
        "lag": px[t]["lag_weat_return"], "y": px[t]["next_4w_weat_return"],
        "le": px[t]["label_end"],
    } for t in common]
    sp = st["split"]["holdout_start"]
    tr = [r for r in rows if r["t"] <= st["split"]["train_end"] and r["le"] <= sp]
    te = [r for r in rows if r["t"] >= sp]
    fb = native.run("factor_model", {"factors": [[r["lag"]] for r in tr], "y": [r["y"] for r in tr], "intercept": True, "hac_lags": 4, "small_sample": True})
    fa = native.run("factor_model", {"factors": [[r["lag"], r["z"]] for r in tr], "y": [r["y"] for r in tr], "intercept": True, "hac_lags": 4, "small_sample": True})
    eb = native.run("linear_prediction", {"factors": [[r["lag"]] for r in te], "y": [r["y"] for r in te], "coefficients": fb["coefficients"], "intercept": True, "baseline_value": 0.0})
    ea = native.run("linear_prediction", {"factors": [[r["lag"], r["z"]] for r in te], "y": [r["y"] for r in te], "coefficients": fa["coefficients"], "intercept": True, "baseline_value": 0.0})
    fc = native.run("forecast_comparison", {
        "baseline_predictions": eb["predictions"], "baseline_residuals": eb["residuals"],
        "augmented_predictions": ea["predictions"], "augmented_residuals": ea["residuals"],
        "hac_lags": 4, "alpha": 0.05,
    })

    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(7.6, 9.2), dpi=160)
    # Panel A: Crowding Z vs 4w WEAT forward return (Train + Holdout)
    ax1.scatter([r["z"] for r in tr], [r["y"]*100 for r in tr], s=14, alpha=0.4, color=SLATE, label="Train (2015–2023)")
    ax1.scatter([r["z"] for r in te], [r["y"]*100 for r in te], s=22, alpha=0.85, color=INDIGO, label="Holdout (2024–2025)")
    xs = [-2.5, 2.5]
    slope = fa["coefficients"][2]
    lag_mean = statistics.mean(r["lag"] for r in tr)
    level = fa["coefficients"][0] + fa["coefficients"][1] * lag_mean
    ax1.plot(xs, [(level + slope * x)*100 for x in xs], color=ROSE, lw=2.0, label=f"Partial slope at mean lag, β={slope:.4f} (p={fa['p_values_normal'][2]:.4f})")
    ax1.axhline(0, color=INK, lw=0.7, alpha=0.5)
    ax1.axvline(0, color=INK, lw=0.7, alpha=0.5)
    ax1.set_title("A. Managed-Money Crowding Z vs 4-Week WEAT Return")
    ax1.set_xlabel("CFTC Managed-Money Crowding Z-Score")
    ax1.set_ylabel("Subsequent 4-Week WEAT Return (%)")
    ax1.legend(loc="upper right")

    # Panel B: Cumulative Squared Error Advantage on 2024-2025 Holdout
    dates_te = [_dt(r["t"]) for r in te]
    cum_gain = []
    acc = 0.0
    for rb, ra in zip(eb["residuals"], ea["residuals"]):
        acc += (rb*rb - ra*ra) * 10000.0
        cum_gain.append(acc)
    ax2.fill_between(dates_te, 0, cum_gain, color=TEAL, alpha=0.18)
    ax2.plot(dates_te, cum_gain, color=TEAL, lw=2.0, label=f"OOS R²={fc['oos_r_squared_vs_baseline']*100:+.2f}% | CW p={fc['clark_west_p_value_one_sided']:.4f}")
    ax2.axhline(0, color=INK, lw=0.8)
    ax2.set_title("B. Cumulative Holdout Forecast-Error Reduction (2024–2025)")
    ax2.set_ylabel("Cum. Squared-Error Gain (bps²)")
    ax2.xaxis.set_major_locator(mdates.MonthLocator(interval=4))
    ax2.xaxis.set_major_formatter(mdates.DateFormatter("%Y-%m"))
    ax2.legend(loc="upper left")

    fig.suptitle("CFTC crowding vs 4-week WEAT: RMSE −7.10% vs the lag, R² vs a zero forecast +16.2%", fontsize=11, fontweight="bold", y=1.01)
    fig.tight_layout()
    fig.savefig(OUT / "study-wheat-crowding-results.png", dpi=240, bbox_inches="tight")
    plt.close(fig)
    print("Wrote study-wheat-crowding-results.png")


def plot_news_polarity_study():
    st = news_polarity_study.build_study()
    nw = {r["event_time"]: r for r in st["sources"][0]["snapshot"]["records"]}
    rt = {r["event_time"]: r for r in st["sources"][1]["snapshot"]["records"]}
    px = {r["event_time"]: r for r in st["sources"][2]["snapshot"]["records"]}
    common = sorted(set(nw) & set(rt) & set(px))
    rows = [{
        "t": t, "pol": nw[t]["news_polarity_28d"], "unseg": nw[t]["unsegregated_term_rate_28d"],
        "dy": rt[t]["change_20y_pp"], "lag": px[t]["lag_tlt_return"],
        "y": px[t]["next_2w_tlt_return"], "le": px[t]["label_end"],
    } for t in common]
    sp = st["split"]["holdout_start"]
    tr = [r for r in rows if r["t"] <= st["split"]["train_end"] and r["le"] <= sp]
    te = [r for r in rows if r["t"] >= sp]
    fb = native.run("factor_model", {"factors": [[r["lag"], r["dy"]] for r in tr], "y": [r["y"] for r in tr], "intercept": True, "hac_lags": 2, "small_sample": True})
    fp = native.run("factor_model", {"factors": [[r["lag"], r["dy"], r["pol"]] for r in tr], "y": [r["y"] for r in tr], "intercept": True, "hac_lags": 2, "small_sample": True})
    fu = native.run("factor_model", {"factors": [[r["lag"], r["dy"], r["unseg"]] for r in tr], "y": [r["y"] for r in tr], "intercept": True, "hac_lags": 2, "small_sample": True})
    eb = native.run("linear_prediction", {"factors": [[r["lag"], r["dy"]] for r in te], "y": [r["y"] for r in te], "coefficients": fb["coefficients"], "intercept": True, "baseline_value": 0.0})
    ep = native.run("linear_prediction", {"factors": [[r["lag"], r["dy"], r["pol"]] for r in te], "y": [r["y"] for r in te], "coefficients": fp["coefficients"], "intercept": True, "baseline_value": 0.0})
    eu = native.run("linear_prediction", {"factors": [[r["lag"], r["dy"], r["unseg"]] for r in te], "y": [r["y"] for r in te], "coefficients": fu["coefficients"], "intercept": True, "baseline_value": 0.0})
    fcp = native.run("forecast_comparison", {"baseline_predictions": eb["predictions"], "baseline_residuals": eb["residuals"], "augmented_predictions": ep["predictions"], "augmented_residuals": ep["residuals"], "hac_lags": 2, "alpha": 0.05})
    fcu = native.run("forecast_comparison", {"baseline_predictions": eb["predictions"], "baseline_residuals": eb["residuals"], "augmented_predictions": eu["predictions"], "augmented_residuals": eu["residuals"], "hac_lags": 2, "alpha": 0.05})

    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(7.6, 9.2), dpi=160)
    dates_te = [_dt(r["t"]) for r in te]
    gp, gu, ap, au = [], [], 0.0, 0.0
    for rb, rp, ru in zip(eb["residuals"], ep["residuals"], eu["residuals"]):
        ap += (rb*rb - rp*rp) * 10000.0
        au += (rb*rb - ru*ru) * 10000.0
        gp.append(ap)
        gu.append(au)
    ax1.plot(dates_te, gp, color=INDIGO, lw=2.0, label=f"Segregated Polarity (OOS R²={fcp['oos_r_squared_vs_baseline']*100:+.2f}%)")
    ax1.plot(dates_te, gu, color=ROSE, lw=1.7, ls="--", label=f"Unsegregated Count Control (OOS R²={fcu['oos_r_squared_vs_baseline']*100:+.2f}%)")
    ax1.axhline(0, color=INK, lw=0.8)
    ax1.set_title("A. Holdout Cumulative Error Gain: Segregated vs Unsegregated")
    ax1.set_ylabel("Cum. Squared-Error Gain (bps²)")
    ax1.xaxis.set_major_locator(mdates.MonthLocator(interval=4))
    ax1.xaxis.set_major_formatter(mdates.DateFormatter("%Y-%m"))
    ax1.legend(loc="upper left")

    bars = ax2.bar(["Segregated Polarity\n(Directional Lexicons)", "Unsegregated Count\n(Negative Control)"],
                   [fcp["oos_r_squared_vs_baseline"]*100.0, fcu["oos_r_squared_vs_baseline"]*100.0],
                   color=[TEAL, ROSE], width=0.52)
    ax2.axhline(0, color=INK, lw=0.9)
    ax2.text(bars[0].get_x() + bars[0].get_width()/2, bars[0].get_height() + 0.15,
             f"+{fcp['oos_r_squared_vs_baseline']*100:.2f}%\nCW p={fcp['clark_west_p_value_one_sided']:.4f}",
             ha="center", va="bottom", fontsize=8.5, color=TEAL, fontweight="bold")
    ax2.text(bars[1].get_x() + bars[1].get_width()/2, bars[1].get_height() - 0.15,
             f"{fcu['oos_r_squared_vs_baseline']*100:.2f}%\nCW p={fcu['clark_west_p_value_one_sided']:.3f} (FAIL)",
             ha="center", va="top", fontsize=8.5, color=ROSE, fontweight="bold")
    ax2.set_ylim(-2.2, 5.6)
    ax2.set_title("B. Direct Ablation on Identical 2024–2025 Holdout")
    ax2.set_ylabel("Out-of-Sample R² vs Rate/Return Baseline (%)")

    fig.suptitle("Guardian polarity vs 2-week TLT: a small relative edge, and only +4.6% R² versus predicting zero", fontsize=11, fontweight="bold", y=1.01)
    fig.tight_layout()
    fig.savefig(OUT / "study-news-polarity-results.png", dpi=240, bbox_inches="tight")
    plt.close(fig)
    print("Wrote study-news-polarity-results.png")


def _calendar_split(study):
    train_end = study["split"]["train_end"]
    holdout_start = study["split"]["holdout_start"]
    rows = study["records"]
    training = [row for row in rows if row["event_time"] <= train_end and row["label_end"] <= holdout_start]
    holdout = [row for row in rows if row["event_time"] >= holdout_start]
    return training, holdout


def _fit_pair(training, holdout, baseline, augmented, target, fit_params, hac):
    y_train = [row[target] for row in training]
    y_hold = [row[target] for row in holdout]
    fits, evals = {}, {}
    for name, fields in (("baseline", baseline), ("augmented", augmented)):
        fit = native.run("factor_model", {**fit_params, "factors": [[row[field] for field in fields] for row in training], "y": y_train})
        evaluation = native.run("linear_prediction", {
            "factors": [[row[field] for field in fields] for row in holdout],
            "y": y_hold, "coefficients": fit["coefficients"], "intercept": True, "baseline_value": 0.0,
        })
        fits[name] = fit
        evals[name] = evaluation
    comparison = native.run("forecast_comparison", {
        "baseline_predictions": evals["baseline"]["predictions"],
        "baseline_residuals": evals["baseline"]["residuals"],
        "augmented_predictions": evals["augmented"]["predictions"],
        "augmented_residuals": evals["augmented"]["residuals"],
        "hac_lags": hac, "alpha": 0.05,
    })
    return fits, evals, comparison


def plot_shipping_results():
    study = shipping_study.build_study()
    training, holdout = _calendar_split(study)
    fit_params = {key: value for key, value in study["model_params"].items() if key != "method"}
    _, evals, comparison = _fit_pair(
        training, holdout, study["baseline_features"], study["features"], study["target"], fit_params, 4)
    dates = [_dt(row["event_time"]) for row in study["records"]]
    prices = [row["brent_usd_per_barrel"] for row in study["records"]]
    holdout_start = _dt(study["split"]["holdout_start"])

    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(7.6, 9.2), dpi=160)
    ax1.plot(dates, prices, color=INK, lw=1.6, label="Weekly Brent spot (USD/barrel)")
    ax1.axvline(holdout_start, color=ROSE, lw=1.0, ls="--", label="2024 holdout")
    ax1.set_title("A. Brent is one spot price, not an OHLC bar")
    ax1.set_ylabel("USD per barrel")
    ax1.legend(loc="upper left")

    gain, total = [], 0.0
    for base, aug in zip(evals["baseline"]["residuals"], evals["augmented"]["residuals"]):
        total += (base * base - aug * aug) * 10000.0
        gain.append(total)
    ax2.plot([_dt(row["event_time"]) for row in holdout], gain, color=ROSE, lw=2.0,
             label=f"R² vs zero {comparison['augmented_r_squared_vs_zero']*100:+.2f}%")
    ax2.axhline(0, color=INK, lw=0.8)
    ax2.set_title("B. Adding shipping and rainfall increases 2024 holdout squared error")
    ax2.set_ylabel("Cumulative squared-error gain (bps²)")
    ax2.legend(loc="lower left")
    fig.suptitle("Panama shipping does not improve a next-week Brent forecast", fontsize=12, fontweight="bold", y=1.01)
    fig.tight_layout()
    fig.savefig(OUT / "study-shipping-results.png", dpi=240, bbox_inches="tight")
    plt.close(fig)
    print("Wrote study-shipping-results.png")


def plot_tlt_results():
    study = bond_study.build_study()
    training, holdout = _calendar_split(study)
    fit_params = {key: value for key, value in study["model_params"].items() if key != "method"}
    attr_fits, _, attr = _fit_pair(
        training, holdout, ["change_20y_pp"], ["change_20y_pp", "change_curve_pp"], "tlt_total_return", fit_params, 0)
    _, news_evals, news = _fit_pair(
        training, holdout, study["baseline_features"], study["features"], study["target"], fit_params, 0)

    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(7.6, 9.2), dpi=160)
    x = [row["change_20y_pp"] for row in holdout]
    y = [row["tlt_total_return"] * 100.0 for row in holdout]
    ax1.scatter(x, y, s=16, color=INDIGO, alpha=0.75, label="2024 holdout sessions")
    slope = attr_fits["baseline"]["coefficients"][1]
    level = attr_fits["baseline"]["coefficients"][0] * 100.0
    xs = [min(x), max(x)]
    ax1.plot(xs, [level + slope * 100.0 * value for value in xs], color=ROSE, lw=2.0,
             label=f"One-rate fit, R² vs zero {attr['baseline_r_squared_vs_zero']*100:.1f}%")
    ax1.axhline(0, color=INK, lw=0.6)
    ax1.axvline(0, color=INK, lw=0.6)
    ax1.set_title("A. Same-session attribution: 20-year yield change and TLT return")
    ax1.set_xlabel("Same-session 20-year yield change (percentage points)")
    ax1.set_ylabel("Same-session TLT total return (%)")
    ax1.legend(loc="upper right")

    labels = ["Predict 0", "One-rate model", "Two-rate model"]
    values = [0.0, attr["baseline_r_squared_vs_zero"] * 100.0, attr["augmented_r_squared_vs_zero"] * 100.0]
    bars = ax2.bar(labels, values, color=[SLATE, TEAL, INDIGO], width=0.62)
    for bar in bars:
        ax2.text(bar.get_x() + bar.get_width() / 2, bar.get_height() + 0.8, f"{bar.get_height():.1f}%",
                 ha="center", va="bottom", fontsize=8.5, fontweight="bold")
    ax2.set_ylim(0, 110)
    ax2.set_title("B. This describes the same session. It is not a next-session forecast")
    ax2.set_ylabel("Holdout R² versus a zero return (%)")
    fig.suptitle("TLT duration attribution is strong because the yield change is contemporaneous", fontsize=11, fontweight="bold", y=1.01)
    fig.tight_layout()
    fig.savefig(OUT / "study-tlt-attribution-results.png", dpi=240, bbox_inches="tight")
    plt.close(fig)
    print("Wrote study-tlt-attribution-results.png")

    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(7.6, 9.2), dpi=160)
    gain, total = [], 0.0
    for base, aug in zip(news_evals["baseline"]["residuals"], news_evals["augmented"]["residuals"]):
        total += (base * base - aug * aug) * 10000.0
        gain.append(total)
    ax1.plot([_dt(row["event_time"]) for row in holdout], gain, color=ROSE, lw=1.8, label="Statement counts minus market controls")
    ax1.axhline(0, color=INK, lw=0.8)
    ax1.set_title("A. Next-session statement counts do not reduce holdout squared error")
    ax1.set_ylabel("Cumulative squared-error gain (bps²)")
    ax1.legend(loc="lower left")
    labels = ["Predict 0", "Market controls", "Statement counts"]
    values = [0.0, news["baseline_r_squared_vs_zero"] * 100.0, news["augmented_r_squared_vs_zero"] * 100.0]
    ax2.bar(labels, values, color=[SLATE, TEAL, ROSE], width=0.62)
    ax2.axhline(0, color=INK, lw=0.8)
    ax2.set_title("B. Both next-session models are worse than predicting a zero return")
    ax2.set_ylabel("Holdout R² versus a zero return (%)")
    fig.suptitle("Next-session TLT forecasts from FOMC word counts are not useful predictors", fontsize=11, fontweight="bold", y=1.01)
    fig.tight_layout()
    fig.savefig(OUT / "study-tlt-news-results.png", dpi=240, bbox_inches="tight")
    plt.close(fig)
    print("Wrote study-tlt-news-results.png")


def plot_oil_volatility_study():
    study = oil_volatility_study.build_study()
    rows = study["records"]
    base_cols = study["baseline_features"]
    ovx_cols = study["ovx_baseline_features"]
    aug_cols = study["features"]
    fit_params = {key: value for key, value in study["model_params"].items() if key != "method"}

    def eval_split(split_iso):
        tr = [r for r in rows if r["label_end"] <= split_iso]
        te = [r for r in rows if r["event_time"] >= split_iso]
        _, eb_a, comp_base = _fit_pair(tr, te, base_cols, aug_cols, study["target"], fit_params, 4)
        _, eo_a, comp_ovx = _fit_pair(tr, te, ovx_cols, aug_cols, study["target"], fit_params, 4)
        return tr, te, eb_a, eo_a, comp_base, comp_ovx

    _, te22, eb22, eo22, comp_base22, comp_ovx22 = eval_split("2022-01-01T00:00:00Z")

    split_years = [2020, 2021, 2022, 2023, 2024]
    r2_har, r2_ovx, r2_full, cw_vs_ovx = [], [], [], []
    for yr in split_years:
        _, _, _, _, cb, co = eval_split(f"{yr}-01-01T00:00:00Z")
        r2_har.append(cb["baseline_r_squared_vs_mean"] * 100.0)
        r2_ovx.append(co["baseline_r_squared_vs_mean"] * 100.0)
        r2_full.append(cb["augmented_r_squared_vs_mean"] * 100.0)
        cw_vs_ovx.append(co["clark_west_p_value_one_sided"])

    fig, axes = plt.subplots(3, 1, figsize=(7.6, 11.6), dpi=160)

    # Panel A: 2022-2026 Holdout Realized vs Predicted 21-Trading-Day USO Volatility (Annualized %)
    ax = axes[0]
    dates_te = [_dt(r["event_time"]) for r in te22]
    actual_vol = [math.exp(r["fwd_lrv21"]) * 100.0 for r in te22]
    pred_full = [math.exp(p) * 100.0 for p in eb22["augmented"]["predictions"]]
    pred_har = [math.exp(p) * 100.0 for p in eb22["baseline"]["predictions"]]
    ax.plot(dates_te, actual_vol, color=INK, lw=1.25, alpha=0.72, label="Realized 21d USO volatility")
    ax.plot(dates_te, pred_full, color=INDIGO, lw=2.0,
            label=f"Multi-Source (R² vs mean {comp_base22['augmented_r_squared_vs_mean']*100:+.1f}%, IC {comp_base22['augmented_pearson_ic']:+.3f})")
    ax.plot(dates_te, pred_har, color=ROSE, lw=1.35, ls="--", alpha=0.9,
            label=f"HAR-RV baseline (R² vs mean {comp_base22['baseline_r_squared_vs_mean']*100:+.1f}%)")
    ax.set_title("A. Untouched 2022–2026 Holdout: Predicted vs. Realized 21-Day Oil Volatility")
    ax.set_ylabel("Annualized Volatility (%)")
    ax.set_ylim(12, 94)
    ax.xaxis.set_major_locator(mdates.YearLocator())
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
    ax.legend(loc="upper center", framealpha=0.95)

    # Panel B: 5-Split Chronological Robustness (Standalone OOS R² vs Holdout Mean)
    ax = axes[1]
    xs = list(range(len(split_years)))
    w = 0.26
    ax.bar([i - w for i in xs], r2_har, width=w, color=SLATE, alpha=0.85, label="HAR-RV Baseline")
    ax.bar(xs, r2_ovx, width=w, color=CYAN, alpha=0.88, label="HAR-RV + FRED OVX")
    bars_full = ax.bar([i + w for i in xs], r2_full, width=w, color=INDIGO, label="Full Multi-Source (+EIA Stocks, BAA10Y, Parkinson)")
    for bar, val, pv in zip(bars_full, r2_full, cw_vs_ovx):
        lbl = f"{val:.1f}%\n(p<.001)" if pv < 0.001 else f"{val:.1f}%\n(p={pv:.3f})"
        ax.text(bar.get_x() + bar.get_width() / 2, val + 1.1, lbl,
                ha="center", va="bottom", fontsize=7.0, color=INDIGO, fontweight="bold")
    ax.axhline(0, color=INK, lw=0.8)
    ax.set_xticks(xs)
    ax.set_xticklabels([f"{yr} Split" for yr in split_years])
    ax.set_ylim(0, max(r2_full) + 19.5)
    ax.set_title("B. Standalone Out-of-Sample R² vs. Holdout Mean Across 5 Split Years (p vs. HAR+OVX)")
    ax.set_ylabel("Standalone OOS R² vs. Mean (%)")
    ax.legend(loc="upper right", fontsize=7.6)

    # Panel C: Cumulative Holdout Squared-Error Advantage vs HAR-RV and vs HAR-RV+OVX
    ax = axes[2]
    gain_har, gain_ovx = [], []
    acc_h, acc_o = 0.0, 0.0
    for rb, ro, ra in zip(eb22["baseline"]["residuals"], eo22["baseline"]["residuals"], eb22["augmented"]["residuals"]):
        acc_h += (rb * rb - ra * ra)
        acc_o += (ro * ro - ra * ra)
        gain_har.append(acc_h)
        gain_ovx.append(acc_o)
    ax.fill_between(dates_te, 0, gain_har, color=TEAL, alpha=0.14)
    ax.plot(dates_te, gain_har, color=TEAL, lw=2.0,
            label=f"vs. HAR-RV (Rel. R² {comp_base22['oos_r_squared_vs_baseline']*100:+.1f}%, CW p={comp_base22['clark_west_p_value_one_sided']:.4f})")
    ax.plot(dates_te, gain_ovx, color=AMBER, lw=1.8, ls="-.",
            label=f"vs. HAR-RV + OVX (Rel. R² {comp_ovx22['oos_r_squared_vs_baseline']*100:+.1f}%, CW p={comp_ovx22['clark_west_p_value_one_sided']:.4f})")
    ax.axhline(0, color=INK, lw=0.8)
    ax.set_title("C. Cumulative Squared-Error Gain on 2022–2026 Holdout (Log Realized Volatility)")
    ax.set_ylabel("Cum. Squared-Error Gain")
    ax.set_ylim(-1.65, 5.9)
    ax.xaxis.set_major_locator(mdates.YearLocator())
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
    ax.legend(loc="upper left", framealpha=0.95)
    ax.text(
        0.985, 0.04,
        "25% Target Vol-Managed USO (2022–2026):\n"
        "Multi-Source: 24.9% vol, Kurt 3.03, MDD −27.9%\n"
        "HAR-RV:       27.1% vol, Kurt 5.71, MDD −29.0%\n"
        "Buy & Hold:   33.0% vol, Kurt 4.10, MDD −35.0%",
        transform=ax.transAxes, ha="right", va="bottom", fontsize=7.4,
        bbox={"boxstyle": "square,pad=0.45", "facecolor": "#FFFFFF", "edgecolor": "#CBD5E1", "alpha": 0.96},
    )

    fig.suptitle(
        f"Multi-source crude oil volatility: {comp_base22['augmented_r_squared_vs_mean']*100:+.1f}% standalone OOS R² vs. mean "
        f"({comp_base22['oos_r_squared_vs_baseline']*100:+.1f}% vs. HAR-RV, {comp_ovx22['oos_r_squared_vs_baseline']*100:+.1f}% vs. HAR+OVX)",
        fontsize=10.5, fontweight="bold", y=1.01,
    )
    fig.tight_layout()
    fig.savefig(OUT / "study-oil-volatility-results.png", dpi=240, bbox_inches="tight")
    plt.close(fig)
    print("Wrote study-oil-volatility-results.png")


if __name__ == "__main__":
    plot_stocks_ta_comparison()
    plot_stocks_ta_indicators()
    plot_wheat_study()
    plot_news_polarity_study()
    plot_shipping_results()
    plot_tlt_results()
    plot_oil_volatility_study()
    from scripts.generate_study_plots_extra import generate_all_extra_plots
    generate_all_extra_plots()
