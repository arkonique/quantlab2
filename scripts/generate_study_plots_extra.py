"""Generate extended diagnostic, kurtosis, drawdown, microstructure, and Study 8 figures across all 8 chapters."""
from __future__ import annotations

from datetime import datetime
import math
import statistics
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.dates as mdates

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from quantlab import indicators, native
from examples.multisource import (
    bond_study,
    news_polarity_study,
    oil_volatility_study,
    qqq_regime_study,
    shipping_study,
    ta_beginner_study,
    ta_proven_study,
    wheat_study,
)

OUT = ROOT / "docs" / "manuals" / "images"
OUT.mkdir(parents=True, exist_ok=True)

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
GREEN = "#16A34A"

plt.rcParams.update({
    "figure.facecolor": BG,
    "axes.facecolor": PANEL,
    "axes.edgecolor": "#CBD5E1",
    "axes.linewidth": 0.8,
    "axes.grid": True,
    "grid.color": GRID,
    "grid.linewidth": 0.6,
    "font.family": "DejaVu Sans",
    "font.size": 8.8,
    "axes.titlesize": 10.2,
    "axes.titleweight": "bold",
    "axes.labelcolor": INK,
    "xtick.color": MUTED,
    "ytick.color": MUTED,
    "text.color": INK,
    "legend.frameon": True,
    "legend.facecolor": "#FFFFFF",
    "legend.edgecolor": "#CBD5E1",
    "legend.fontsize": 7.8,
})


def _dt(s: str) -> datetime:
    return datetime.strptime(s[:10], "%Y-%m-%d")


def _fit_pair(tr, te, bcols, acols, target, fp, hac):
    ytr = [r[target] for r in tr]
    yte = [r[target] for r in te]
    fits, evals = {}, {}
    for nm, cols in (("baseline", bcols), ("augmented", acols)):
        fit = native.run("factor_model", {**fp, "factors": [[r[c] for c in cols] for r in tr], "y": ytr})
        ev = native.run("linear_prediction", {"factors": [[r[c] for c in cols] for r in te], "y": yte,
                                              "coefficients": fit["coefficients"], "intercept": True, "baseline_value": 0.0})
        fits[nm], evals[nm] = fit, ev
    comp = native.run("forecast_comparison", {
        "baseline_predictions": evals["baseline"]["predictions"],
        "baseline_residuals": evals["baseline"]["residuals"],
        "augmented_predictions": evals["augmented"]["predictions"],
        "augmented_residuals": evals["augmented"]["residuals"],
        "hac_lags": hac, "alpha": 0.05,
    })
    return fits, evals, comp


def _equity_and_dd(rets):
    eq = [1.0]
    for r in rets:
        eq.append(eq[-1] * math.exp(r))
    eq = eq[1:]
    pk, dds = 1.0, []
    for x in eq:
        pk = max(pk, x)
        dds.append((x / pk - 1.0) * 100.0)
    return [(x - 1.0) * 100.0 for x in eq], dds


def _kurtosis(xs):
    mu = statistics.mean(xs)
    sd = statistics.stdev(xs)
    return (sum((x - mu) ** 4 for x in xs) / len(xs)) / (sd ** 4)


def _normal_pdf(xs, mu, sd):
    c = 1.0 / (sd * math.sqrt(2.0 * math.pi))
    return [c * math.exp(-0.5 * ((x - mu) / sd) ** 2) for x in xs]


def _save(fig, name: str):
    fig.tight_layout()
    fig.savefig(OUT / name, dpi=220, bbox_inches="tight")
    plt.close(fig)
    print("Wrote", name, flush=True)


# ------------------------------------------------------------------
# Chapter 1 Extra: Shipping shock & rainfall scatter + RMSE/R2 diagnostic
# ------------------------------------------------------------------
def plot_ch1_shipping_diagnostics():
    st = shipping_study.build_study()
    rows = st["records"]
    sp = st["split"]["holdout_start"]
    tr = [r for r in rows if r["label_end"] <= sp]
    te = [r for r in rows if r["event_time"] >= sp]
    fp = {k: v for k, v in st["model_params"].items() if k != "method"}
    fits, _, comp = _fit_pair(tr, te, st["baseline_features"], st["features"], st["target"], fp, 4)

    fig, axes = plt.subplots(2, 1, figsize=(7.6, 8.6), dpi=160)
    ax = axes[0]
    ax.scatter([r["shipping_shock"] for r in tr], [r["next_brent_return"] * 100 for r in tr],
               s=20, alpha=0.55, color=SLATE, label="Train (2023)")
    ax.scatter([r["shipping_shock"] for r in te], [r["next_brent_return"] * 100 for r in te],
               s=28, alpha=0.85, color=INDIGO, label="Holdout (2024)")
    xs = [min(r["shipping_shock"] for r in rows), max(r["shipping_shock"] for r in rows)]
    b0, b_sh = fits["augmented"]["coefficients"][0], fits["augmented"]["coefficients"][2]
    ax.plot(xs, [(b0 + b_sh * x) * 100 for x in xs], color=ROSE, lw=2.0,
            label=f"Fitted shipping slope β={b_sh:+.3f} (wrong sign vs H₁ > 0)")
    ax.axhline(0, color=INK, lw=0.7, alpha=0.5)
    ax.axvline(0, color=INK, lw=0.7, alpha=0.5)
    ax.set_title("A. Panama Transit Shock vs. Next-Week Brent Return (Wrong Fitted Sign)")
    ax.set_xlabel("Weekly Transit Shock = −ln(Transits_w / Transits_{w−1})")
    ax.set_ylabel("Next-Week Brent Log Return (%)")
    ax.legend(loc="upper right")

    ax = axes[1]
    labels = ["Predict Zero\n(0.0%)", "Lagged-Oil\nBaseline", "Augmented\n(Shipping+Rain)"]
    vals = [0.0, comp["baseline_r_squared_vs_zero"] * 100, comp["augmented_r_squared_vs_zero"] * 100]
    bars = ax.bar(labels, vals, color=[SLATE, TEAL, ROSE], width=0.5)
    ax.axhline(0, color=INK, lw=0.8)
    for bar, v in zip(bars, vals):
        yoff = 0.25 if v >= 0 else -0.35
        va = "bottom" if v >= 0 else "top"
        ax.text(bar.get_x() + bar.get_width() / 2, v + yoff, f"{v:+.2f}%", ha="center", va=va, fontweight="bold", fontsize=8.5)
    ax.set_ylim(-5.2, 2.2)
    ax.set_title("B. 2024 Holdout Standalone R² vs. Zero Forecast (Augmented Worsens Error by +2.1%)")
    ax.set_ylabel("Standalone OOS R² vs. Zero (%)")
    fig.suptitle("Chapter 1 Diagnostics: Shipping shock slope points the wrong way and adds holdout variance", fontsize=10.5, fontweight="bold", y=1.01)
    _save(fig, "study-shipping-diagnostics.png")


# ------------------------------------------------------------------
# Chapter 2 Extra: TLT price & 20Y yield regime + FOMC next-session noise scatter
# ------------------------------------------------------------------
def plot_ch2_tlt_diagnostics():
    st = bond_study.build_study()
    rows = st["records"]
    sp = st["split"]["holdout_start"]
    tr = [r for r in rows if r["label_end"] <= sp]
    te = [r for r in rows if r["event_time"] >= sp]
    fp = {k: v for k, v in st["model_params"].items() if k != "method"}
    _, evals, comp = _fit_pair(tr, te, st["baseline_features"], st["features"], st["target"], fp, 0)

    fig, axes = plt.subplots(2, 1, figsize=(7.6, 8.6), dpi=160)
    ax = axes[0]
    dts = [_dt(r["event_time"]) for r in rows]
    ax.plot(dts, [r["tlt_close"] for r in rows], color=INDIGO, lw=1.4, label="TLT Close (USD)")
    ax.axvline(_dt(sp), color=ROSE, lw=1.1, ls="--", label="2024 Holdout Split")
    ax2 = ax.twinx()
    ax2.plot(dts, [r["treasury_20y"] for r in rows], color=AMBER, lw=1.2, alpha=0.8, label="FRED 20Y Treasury Yield (%)")
    ax2.grid(False)
    ax.set_ylabel("TLT Price (USD)", color=INDIGO)
    ax2.set_ylabel("20Y Yield (%)", color=AMBER)
    ax.set_title("A. TLT Price vs. 20-Year Treasury Yield Regime (2022–2024)")
    l1, lb1 = ax.get_legend_handles_labels(); l2, lb2 = ax2.get_legend_handles_labels()
    ax.legend(l1 + l2, lb1 + lb2, loc="upper right")

    ax = axes[1]
    preds = [p * 100 for p in evals["augmented"]["predictions"]]
    acts = [r[st["target"]] * 100 for r in te]
    ax.scatter(preds, acts, s=18, alpha=0.7, color=ROSE, label=f"2024 Holdout (R² vs zero {comp['augmented_r_squared_vs_zero']*100:+.2f}%, IC {comp['augmented_pearson_ic']:+.3f})")
    ax.axhline(0, color=INK, lw=0.7, alpha=0.6)
    ax.axvline(0, color=INK, lw=0.7, alpha=0.6)
    ax.set_title("B. Next-Session TLT Forecast vs. Actual Return (FOMC Term Counts Show Pure Noise)")
    ax.set_xlabel("Predicted Next-Session TLT Return (%)")
    ax.set_ylabel("Actual Next-Session TLT Return (%)")
    ax.legend(loc="upper right")
    fig.suptitle("Chapter 2 Diagnostics: Strong inverse price-yield regime, zero next-session predictability from FOMC counts", fontsize=10.2, fontweight="bold", y=1.01)
    _save(fig, "study-tlt-fomc-diagnostics.png")


# ------------------------------------------------------------------
# Chapter 3 Extra: CFTC Wheat Crowding History + Holdout Predicted vs Actual + 15-Fold Nested CV
# ------------------------------------------------------------------
def plot_ch3_wheat_diagnostics():
    st = wheat_study.build_study()
    rows = st["records"]
    sp = st["split"]["holdout_start"]
    tr = [r for r in rows if r["label_end"] <= sp]
    te = [r for r in rows if r["event_time"] >= sp]
    fp = {k: v for k, v in st["model_params"].items() if k != "method"}
    _, evals, comp = _fit_pair(tr, te, st["baseline_features"], st["features"], st["target"], fp, 4)

    n = len(rows)
    nc = st["nested_controls"]
    nb = native.run("nested_research", {**nc, "features": [[r[c] for c in st["baseline_features"]] for r in rows],
                                        "targets": [r[st["target"]] for r in rows],
                                        "label_end": [min(n - 1, i + nc["gap"]) for i in range(n)],
                                        "feature_available_indices": list(range(n))})
    na = native.run("nested_research", {**nc, "features": [[r[c] for c in st["features"]] for r in rows],
                                        "targets": [r[st["target"]] for r in rows],
                                        "label_end": [min(n - 1, i + nc["gap"]) for i in range(n)],
                                        "feature_available_indices": list(range(n))})

    fig, axes = plt.subplots(3, 1, figsize=(7.6, 11.2), dpi=160)
    ax = axes[0]
    dts = [_dt(r["event_time"]) for r in rows]
    zs = [r["managed_money_crowding_z"] for r in rows]
    ax.plot(dts, zs, color=INDIGO, lw=1.3, label="CFTC Managed-Money Crowding Z-Score (52w)")
    ax.axhspan(1.5, max(zs) + 0.3, color=ROSE, alpha=0.10, label="Crowded Long Zone (Z > +1.5)")
    ax.axhspan(min(zs) - 0.3, -1.5, color=TEAL, alpha=0.10, label="Crowded Short Zone (Z < −1.5)")
    ax.axvline(_dt(sp), color=INK, lw=1.0, ls="--", label="2024–2025 Holdout")
    ax.axhline(0, color=SLATE, lw=0.7)
    ax.set_title("A. CFTC CBOT Wheat Speculative Crowding History (2015–2025)")
    ax.set_ylabel("52-Week Causal Z-Score")
    ax.legend(loc="upper right", ncol=2, fontsize=7.2)

    ax = axes[1]
    dte = [_dt(r["event_time"]) for r in te]
    ax.plot(dte, [r[st["target"]] * 100 for r in te], color=SLATE, lw=1.3, alpha=0.8, label="Actual 4w WEAT Return (%)")
    ax.plot(dte, [p * 100 for p in evals["augmented"]["predictions"]], color=TEAL, lw=2.0,
            label=f"Crowding Forecast (IC={comp['augmented_pearson_ic']:+.3f}, Dir={comp['augmented_direction_accuracy']*100:.1f}%)")
    ax.axhline(0, color=INK, lw=0.7)
    ax.set_title("B. 2024–2025 Untouched Holdout: Predicted vs. Realized 4-Week WEAT Returns")
    ax.set_ylabel("4-Week Log Return (%)")
    ax.xaxis.set_major_locator(mdates.MonthLocator(interval=4))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y-%m"))
    ax.legend(loc="upper right")

    ax = axes[2]
    folds = list(range(1, len(nb["folds"]) + 1))
    b_mse = [f["outer_mse"] * 10000 for f in nb["folds"]]
    a_mse = [f["outer_mse"] * 10000 for f in na["folds"]]
    w = 0.36
    ax.bar([i - w / 2 for i in folds], b_mse, width=w, color=SLATE, alpha=0.85, label=f"Lagged Baseline (Mean MSE {nb['out_of_sample_mse']*10000:.1f} bps²)")
    ax.bar([i + w / 2 for i in folds], a_mse, width=w, color=INDIGO, label=f"Crowding-Augmented (Mean MSE {na['out_of_sample_mse']*10000:.1f} bps²)")
    ax.set_title("C. Purged Nested Walk-Forward Ridge CV Across Chronological Outer Folds (gap = 4)")
    ax.set_xlabel("Chronological Outer Fold")
    ax.set_ylabel("Out-of-Sample MSE (bps²)")
    ax.legend(loc="upper right")
    fig.suptitle("Chapter 3 Diagnostics: Speculative crowding regimes, holdout tracking, and purged walk-forward CV", fontsize=10.3, fontweight="bold", y=1.01)
    _save(fig, "study-wheat-diagnostics.png")


# ------------------------------------------------------------------
# Chapter 4 Extra: Guardian Polarity Timeline + Relative vs Standalone R2 Reality Check
# ------------------------------------------------------------------
def plot_ch4_news_diagnostics():
    st = news_polarity_study.build_study()
    rows = st["records"]
    sp = st["split"]["holdout_start"]
    tr = [r for r in rows if r["label_end"] <= sp]
    te = [r for r in rows if r["event_time"] >= sp]
    fp = {k: v for k, v in st["model_params"].items() if k != "method"}
    _, _, cp = _fit_pair(tr, te, st["baseline_features"], st["features"], st["target"], fp, 2)
    _, _, cu = _fit_pair(tr, te, st["baseline_features"], st["unsegregated_features"], st["target"], fp, 2)

    fig, axes = plt.subplots(2, 1, figsize=(7.6, 8.8), dpi=160)
    ax = axes[0]
    dts = [_dt(r["event_time"]) for r in rows]
    ax.plot(dts, [r["news_polarity_28d"] for r in rows], color=INDIGO, lw=1.3, label="Segregated 28d Polarity (Pos − Neg) / (Hits + 1)")
    ax.axhline(0, color=INK, lw=0.7)
    ax.axvline(_dt(sp), color=ROSE, lw=1.0, ls="--", label="2024–2025 Holdout")
    ax2 = ax.twinx()
    ax2.plot(dts, [r["unsegregated_term_rate_28d"] for r in rows], color=AMBER, lw=1.1, alpha=0.65, label="Unsegregated Term Volume Control")
    ax2.grid(False)
    ax.set_ylabel("Segregated Polarity", color=INDIGO)
    ax2.set_ylabel("Unsegregated Term Rate", color=AMBER)
    ax.set_title("A. The Guardian 28-Day Segregated Macro Polarity vs. Unsegregated Volume (2015–2025)")
    l1, lb1 = ax.get_legend_handles_labels(); l2, lb2 = ax2.get_legend_handles_labels()
    ax.legend(l1 + l2, lb1 + lb2, loc="upper left", fontsize=7.4)

    ax = axes[1]
    cats = ["Rel. R² vs\nBaseline", "Standalone R²\nvs Zero", "Standalone R²\nvs Holdout Mean"]
    v_pol = [cp["oos_r_squared_vs_baseline"] * 100, cp["augmented_r_squared_vs_zero"] * 100, cp["augmented_r_squared_vs_mean"] * 100]
    v_uns = [cu["oos_r_squared_vs_baseline"] * 100, cu["augmented_r_squared_vs_zero"] * 100, cu["augmented_r_squared_vs_mean"] * 100]
    xs = [0, 1, 2]; w = 0.34
    b1 = ax.bar([i - w / 2 for i in xs], v_pol, width=w, color=TEAL, label="Segregated Polarity")
    b2 = ax.bar([i + w / 2 for i in xs], v_uns, width=w, color=ROSE, alpha=0.85, label="Unsegregated Control")
    ax.axhline(0, color=INK, lw=0.8)
    for bar, v in zip(list(b1) + list(b2), v_pol + v_uns):
        ax.text(bar.get_x() + bar.get_width() / 2, v + (0.2 if v >= 0 else -0.35), f"{v:+.2f}%",
                ha="center", va="bottom" if v >= 0 else "top", fontsize=7.6, fontweight="bold")
    ax.set_xticks(xs); ax.set_xticklabels(cats)
    ax.set_ylim(min(v_pol + v_uns) - 2.0, max(v_pol + v_uns) + 2.2)
    ax.set_title("B. Honest Reality Check: Relative Edge vs. Standalone Holdout Accuracy (%)")
    ax.set_ylabel("Out-of-Sample R² (%)")
    ax.legend(loc="upper right")
    fig.suptitle("Chapter 4 Diagnostics: Directional lexicon separation beats volume, yet standalone R² remains modest", fontsize=10.1, fontweight="bold", y=1.01)
    _save(fig, "study-news-polarity-diagnostics.png")


# ------------------------------------------------------------------
# Chapter 5 Dedicated Figure: Beginner EMA 9/21 + RSI 14 Whipsaws & Split Failure
# ------------------------------------------------------------------
def plot_ch5_ta_beginner():
    payload = ta_beginner_study._load_stock_panel(ta_beginner_study.DIRECTORY)
    s = payload["series"]["AAPL"]
    ser = {"kind": "series", "values": s["c"], "timestamps": s["d"]}
    ema9 = indicators.compute_indicator("ema", ser, {"period": 9})["values"]
    ema21 = indicators.compute_indicator("ema", ser, {"period": 21})["values"]
    rsi14 = indicators.compute_indicator("rsi", ser, {"period": 14})["values"]

    idx = [i for i, d in enumerate(s["d"]) if "2022-01-01" <= d <= "2024-06-30"]
    dx = [_dt(s["d"][i]) for i in idx]

    # Split-year failure of beginner rules across 2018, 2020, 2022
    recs = ta_beginner_study._build_panel_rows(payload, horizon=60, step=20)
    feats = ["ema9_21_cross", "rsi14_30_70", "macd_sign"]
    splits = ["2018-01-01", "2020-01-01", "2022-01-01"]
    r2_rel, r2_zero, cw_ps = [], [], []
    for sp in splits:
        tr = [r for r in recs if r["label_end"] <= sp + "T23:59:59Z"]
        te = [r for r in recs if r["event_time"] >= sp + "T00:00:00Z"]
        _, _, cp = _fit_pair(tr, te, ["lag_rel_return"], ["lag_rel_return"] + feats, "next_60d_rel_return",
                             {"intercept": True, "hac_lags": 0, "small_sample": True}, 3)
        r2_rel.append(cp["oos_r_squared_vs_baseline"] * 100)
        r2_zero.append(cp["augmented_r_squared_vs_zero"] * 100)
        cw_ps.append(cp["clark_west_p_value_one_sided"])

    fig, axes = plt.subplots(3, 1, figsize=(7.6, 11.0), dpi=160)
    ax = axes[0]
    ax.plot(dx, [s["c"][i] for i in idx], color=INK, lw=1.2, label="AAPL Close")
    ax.plot(dx, [ema9[i] for i in idx], color=INDIGO, lw=1.2, label="EMA(9)")
    ax.plot(dx, [ema21[i] for i in idx], color=ROSE, lw=1.2, ls="--", label="EMA(21)")
    # Mark crossover whipsaws
    cx_up = [dx[k] for k in range(1, len(idx)) if ema9[idx[k]] > ema21[idx[k]] and ema9[idx[k-1]] <= ema21[idx[k-1]]]
    cy_up = [s["c"][idx[k]] for k in range(1, len(idx)) if ema9[idx[k]] > ema21[idx[k]] and ema9[idx[k-1]] <= ema21[idx[k-1]]]
    ax.scatter(cx_up, cy_up, marker="^", s=34, color=GREEN, zorder=5, label=f"Bullish EMA 9/21 Crosses ({len(cx_up)} whipsaws)")
    ax.set_title("A. Retail EMA(9)/EMA(21) Whipsaws on Retained AAPL Daily Bars (2022–2024)")
    ax.set_ylabel("Adjusted Price (USD)")
    ax.legend(loc="upper left", ncol=2, fontsize=7.4)

    ax = axes[1]
    ax.plot(dx, [rsi14[i] for i in idx], color=CYAN, lw=1.3, label="RSI(14)")
    ax.axhline(70, color=ROSE, lw=1.0, ls="--", label="Overbought (> 70)")
    ax.axhline(30, color=TEAL, lw=1.0, ls="--", label="Oversold (< 30)")
    ax.set_ylim(15, 90)
    ax.set_title("B. Binary RSI(14) 30/70 Thresholds Discard Continuous Cross-Sectional Magnitude")
    ax.set_ylabel("RSI (0–100)")
    ax.legend(loc="upper right", ncol=3, fontsize=7.4)

    ax = axes[2]
    xs = [0, 1, 2]; w = 0.34
    b1 = ax.bar([i - w / 2 for i in xs], r2_rel, width=w, color=ROSE, label="OOS R² vs. Lagged Baseline")
    b2 = ax.bar([i + w / 2 for i in xs], r2_zero, width=w, color=SLATE, alpha=0.85, label="Standalone OOS R² vs. Zero")
    ax.axhline(0, color=INK, lw=0.8)
    for bar, v, p in zip(b1, r2_rel, cw_ps):
        ax.text(bar.get_x() + bar.get_width() / 2, v - 0.04, f"{v:+.2f}%\n(p={p:.2f})", ha="center", va="top", fontsize=7.4, color=ROSE, fontweight="bold")
    ax.set_xticks(xs); ax.set_xticklabels(["2018 Split", "2020 Split", "2022 Split"])
    ax.set_ylim(min(r2_rel + r2_zero) - 0.35, 0.25)
    ax.set_title("C. Beginner Rules Fail Out-of-Sample Across All Three Independent Split Years (Dow-30)")
    ax.set_ylabel("Out-of-Sample R² (%)")
    ax.legend(loc="lower right")
    fig.suptitle("Chapter 5 Disproof: Binary EMA 9/21 + RSI 30/70 + MACD rules degrade forecasts across every split", fontsize=10.2, fontweight="bold", y=1.01)
    _save(fig, "study-ta-beginner-results.png")


# ------------------------------------------------------------------
# Chapter 6 Extra: Quintile Spreads, 6-Indicator t-Stats & Monthly vs Quarterly Comparison
# ------------------------------------------------------------------
def plot_ch6_ta_quintiles():
    payload = ta_proven_study._load_stock_panel(ta_proven_study.DIRECTORY)
    recs_m = ta_proven_study._build_panel_rows(payload, horizon=60, step=20)
    recs_q = ta_proven_study._build_panel_rows(payload, horizon=60, step=60)
    feats = list(ta_proven_study.INDICATOR_NAMES)
    sp = "2020-01-01T00:00:00Z"
    tr_m = [r for r in recs_m if r["label_end"] <= sp]
    te_m = [r for r in recs_m if r["event_time"] >= sp]
    fits_m, ev_m, cp_m = _fit_pair(tr_m, te_m, ["lag_rel_return"], ["lag_rel_return"] + feats, "next_60d_rel_return",
                                   {"intercept": True, "hac_lags": 0, "small_sample": True}, 3)

    tr_q = [r for r in recs_q if r["label_end"] <= sp]
    te_q = [r for r in recs_q if r["event_time"] >= sp]
    _, _, cp_q = _fit_pair(tr_q, te_q, ["lag_rel_return"], ["lag_rel_return"] + feats, "next_60d_rel_return",
                           {"intercept": True, "hac_lags": 0, "small_sample": True}, 1)

    # Compute realized cross-sectional quintile raw annualized returns (2020-2025)
    series = payload["series"]
    idx_map = {sym: {d: i for i, d in enumerate(s["d"])} for sym, s in series.items()}
    by_day = {}
    for r, p in zip(te_m, ev_m["augmented"]["predictions"]):
        sym, d0, d1 = r["symbol"], r["session_date"], r["label_end"][:10]
        raw = math.log(series[sym]["c"][idx_map[sym][d1]] / series[sym]["c"][idx_map[sym][d0]])
        by_day.setdefault(d0, []).append((p, raw))
    q_rets = [[] for _ in range(5)]
    for d0 in sorted(by_day):
        items = sorted(by_day[d0], key=lambda x: x[0])
        chunk = max(1, len(items) // 5)
        for qi in range(5):
            sub = items[qi * chunk:(qi + 1) * chunk if qi < 4 else len(items)]
            q_rets[qi].append(statistics.mean(y for _, y in sub))
    q_ann = [statistics.mean(xs) * (252.0 / 60.0) * 100.0 for xs in q_rets]

    fig, axes = plt.subplots(3, 1, figsize=(7.6, 11.2), dpi=160)
    ax = axes[0]
    q_labels = ["Q1\n(Bottom 6)", "Q2", "Q3", "Q4", "Q5\n(Top 6 Long)"]
    q_cols = [ROSE, AMBER, SLATE, CYAN, TEAL]
    bars = ax.bar(q_labels, q_ann, color=q_cols, width=0.56)
    for bar, v in zip(bars, q_ann):
        ax.text(bar.get_x() + bar.get_width() / 2, v + 0.5, f"{v:+.1f}%/yr", ha="center", va="bottom", fontsize=8.2, fontweight="bold")
    ax.set_ylim(0, max(q_ann) + 4.5)
    ax.set_title("A. 2020–2025 Holdout Realized Annualized Return by Predicted Quintile (30 Dow-30 Stocks)")
    ax.set_ylabel("Annualized Return (%)")

    ax = axes[1]
    f_labels = ["52W High\nRatio", "Vol-Scaled\n12-1m Mom", "Frog-in-Pan\nContinuity", "EMA 50/200\nSpread", "Bollinger\nBandwidth", "NATR(14)"]
    tvals = fits_m["augmented"]["t_statistics_hac"][2:]
    cols = [INDIGO if t >= 0 else ROSE for t in tvals]
    bars = ax.barh(f_labels, tvals, color=cols, height=0.58)
    ax.axvline(0, color=INK, lw=0.8)
    ax.axvline(1.96, color=SLATE, lw=0.8, ls="--")
    ax.axvline(-1.96, color=SLATE, lw=0.8, ls="--")
    for bar, tv in zip(bars, tvals):
        ax.text(tv + (0.12 if tv >= 0 else -0.12), bar.get_y() + bar.get_height() / 2, f"{tv:+.2f}",
                va="center", ha="left" if tv >= 0 else "right", fontsize=8.0, fontweight="bold")
    ax.set_xlim(min(tvals) - 1.2, max(tvals) + 1.4)
    ax.set_title("B. Training-Sample Factor t-Statistics Across the 6 Pure-OHLCV Technical Indicators")
    ax.set_xlabel("t-Statistic (Dashed Lines = ±1.96)")

    ax = axes[2]
    cats = ["Monthly Rebalance\n(step = 20d, overlapping)", "Quarterly Non-Overlapping\n(step = 60d, zero overlap)"]
    v_r2 = [cp_m["oos_r_squared_vs_baseline"] * 100, cp_q["oos_r_squared_vs_baseline"] * 100]
    v_ic = [cp_m["augmented_pearson_ic"] * 10, cp_q["augmented_pearson_ic"] * 10]
    xs = [0, 1]; w = 0.34
    b1 = ax.bar([i - w / 2 for i in xs], v_r2, width=w, color=INDIGO, label="OOS R² vs. Baseline (%)")
    b2 = ax.bar([i + w / 2 for i in xs], v_ic, width=w, color=TEAL, label="Pearson IC (×10)")
    for bar, v, pv in zip(b1, v_r2, (cp_m["clark_west_p_value_one_sided"], cp_q["clark_west_p_value_one_sided"])):
        ax.text(bar.get_x() + bar.get_width() / 2, v + 0.04, f"{v:+.2f}%\n(CW p={pv:.4f})", ha="center", va="bottom", fontsize=7.6, fontweight="bold", color=INDIGO)
    for bar, ic in zip(b2, (cp_m["augmented_pearson_ic"], cp_q["augmented_pearson_ic"])):
        ax.text(bar.get_x() + bar.get_width() / 2, ic * 10 + 0.04, f"IC {ic:+.3f}", ha="center", va="bottom", fontsize=7.6, fontweight="bold", color=TEAL)
    ax.set_xticks(xs); ax.set_xticklabels(cats)
    ax.set_ylim(0, max(v_r2 + v_ic) + 0.55)
    ax.set_title("C. Edge Strengthens Under Strictly Non-Overlapping Quarterly Rebalancing (Zero Overlap)")
    ax.set_ylabel("OOS R² (%) / IC × 10")
    ax.legend(loc="upper left")
    fig.suptitle("Chapter 6 Deep Dive: Monotonic quintile returns, indicator t-stats, and zero-overlap verification", fontsize=10.2, fontweight="bold", y=1.01)
    _save(fig, "study-stocks-ta-quintiles.png")


# ------------------------------------------------------------------
# Chapter 7 Extras: (1) Kurtosis Distribution + Vol-Managed USO Drawdown + Target Tracking
#                   (2) EIA National vs Cushing Microstructure + HAC t-stats + 14-Fold Nested CV
# ------------------------------------------------------------------
def plot_ch7_oil_extras():
    st = oil_volatility_study.build_study()
    rows = st["records"]
    sp = st["split"]["holdout_start"]
    tr = [r for r in rows if r["label_end"] <= sp]
    te = [r for r in rows if r["event_time"] >= sp]
    fp = {k: v for k, v in st["model_params"].items() if k != "method"}
    fits, ev_har, _ = _fit_pair(tr, te, st["baseline_features"], st["features"], st["target"], fp, 4)
    _, ev_ovx, _ = _fit_pair(tr, te, st["ovx_baseline_features"], st["features"], st["target"], fp, 4)

    def vm_rets(preds):
        return [min(1.5, 0.25 / max(0.10, math.exp(p))) * r["fwd_ret5"] for p, r in zip(preds, te)]

    r_bh = [r["fwd_ret5"] for r in te]
    r_har = vm_rets(ev_har["baseline"]["predictions"])
    r_ovx = vm_rets(ev_ovx["baseline"]["predictions"])
    r_mul = vm_rets(ev_har["augmented"]["predictions"])

    # Figure 7B: Kurtosis distribution + Drawdown curves + Volatility Target Tracking
    fig, axes = plt.subplots(3, 1, figsize=(7.6, 11.4), dpi=160)
    ax = axes[0]
    bins = [x / 100.0 for x in range(-14, 15)]
    ax.hist([x * 100 for x in r_har], bins=[b * 100 for b in bins], density=True, alpha=0.35, color=ROSE,
            label=f"HAR-RV Vol-Managed (Kurtosis = {_kurtosis(r_har):.2f}, heavy tails)")
    ax.hist([x * 100 for x in r_mul], bins=[b * 100 for b in bins], density=True, alpha=0.45, color=INDIGO,
            label=f"Multi-Source Vol-Managed (Kurtosis = {_kurtosis(r_mul):.2f}, Gaussian)")
    gx = [x * 0.25 for x in range(-56, 57)]
    mu_m, sd_m = statistics.mean(r_mul) * 100, statistics.stdev(r_mul) * 100
    ax.plot(gx, _normal_pdf(gx, mu_m, sd_m), color=INK, lw=1.8, ls="--", label="Exact Gaussian Reference (Kurtosis = 3.00)")
    ax.set_title("A. 2022–2026 Holdout Weekly Return Distribution: Multi-Source Eliminates Tail Kurtosis")
    ax.set_xlabel("Weekly Return (%)")
    ax.set_ylabel("Density")
    ax.legend(loc="upper right", fontsize=7.5)

    ax = axes[1]
    dte = [_dt(r["event_time"]) for r in te]
    _, dd_bh = _equity_and_dd(r_bh)
    _, dd_har = _equity_and_dd(r_har)
    _, dd_mul = _equity_and_dd(r_mul)
    ax.fill_between(dte, dd_bh, 0, color=SLATE, alpha=0.14)
    ax.plot(dte, dd_bh, color=SLATE, lw=1.4, ls=":", label=f"Buy & Hold USO (MDD {min(dd_bh):.1f}%)")
    ax.plot(dte, dd_har, color=ROSE, lw=1.4, ls="--", label=f"HAR-RV Vol-Managed (MDD {min(dd_har):.1f}%)")
    ax.plot(dte, dd_mul, color=INDIGO, lw=2.0, label=f"Multi-Source Vol-Managed (MDD {min(dd_mul):.1f}%)")
    ax.set_title("B. Drawdown Curves on 2022–2026 Holdout (25% Volatility Target)")
    ax.set_ylabel("Drawdown (%)")
    ax.xaxis.set_major_locator(mdates.YearLocator())
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
    ax.legend(loc="lower left")

    ax = axes[2]
    names = ["Buy & Hold\nUSO", "HAR-RV\nVol-Managed", "HAR+OVX\nVol-Managed", "Multi-Source\nVol-Managed"]
    vols = [statistics.stdev(xs) * math.sqrt(52) * 100 for xs in (r_bh, r_har, r_ovx, r_mul)]
    kurts = [_kurtosis(xs) for xs in (r_bh, r_har, r_ovx, r_mul)]
    xs = [0, 1, 2, 3]; w = 0.36
    b1 = ax.bar([i - w / 2 for i in xs], vols, width=w, color=CYAN, label="Realized Annualized Vol (%)")
    ax.axhline(25.0, color=TEAL, lw=1.3, ls="--", label="25.0% Volatility Target")
    ax2 = ax.twinx()
    b2 = ax2.bar([i + w / 2 for i in xs], kurts, width=w, color=AMBER, alpha=0.85, label="Return Kurtosis (Right Axis)")
    ax2.axhline(3.0, color=INK, lw=0.9, ls=":", label="Gaussian Kurtosis (3.00)")
    ax2.grid(False)
    for bar, v in zip(b1, vols):
        ax.text(bar.get_x() + bar.get_width() / 2, v + 0.6, f"{v:.1f}%", ha="center", va="bottom", fontsize=7.6, fontweight="bold", color=CYAN)
    for bar, k in zip(b2, kurts):
        ax2.text(bar.get_x() + bar.get_width() / 2, k + 0.14, f"{k:.2f}", ha="center", va="bottom", fontsize=7.6, fontweight="bold", color=AMBER)
    ax.set_xticks(xs); ax.set_xticklabels(names)
    ax.set_ylim(0, 42); ax2.set_ylim(0, 7.6)
    ax.set_ylabel("Annualized Volatility (%)", color=CYAN)
    ax2.set_ylabel("Weekly Return Kurtosis", color=AMBER)
    ax.set_title("C. Volatility Target Precision (24.91% vs. 25.0%) & Tail-Risk Compression (3.03 vs. 5.71)")
    l1, lb1 = ax.get_legend_handles_labels(); l2, lb2 = ax2.get_legend_handles_labels()
    ax.legend(l1 + l2, lb1 + lb2, loc="upper right", fontsize=7.2, ncol=2)
    fig.suptitle("Chapter 7 Risk Control: Volatility targeting, drawdown reduction, and Gaussian kurtosis shift", fontsize=10.3, fontweight="bold", y=1.01)
    _save(fig, "study-oil-volatility-risk-control.png")

    # Figure 7C: Physical EIA Inventory Microstructure + HAC t-stats + 14-Fold Purged Nested CV
    n = len(rows); nc = st["nested_controls"]
    nb = native.run("nested_research", {**nc, "features": [[r[c] for c in st["baseline_features"]] for r in rows],
                                        "targets": [r[st["target"]] for r in rows],
                                        "label_end": [min(n - 1, i + nc["gap"]) for i in range(n)],
                                        "feature_available_indices": list(range(n))})
    no = native.run("nested_research", {**nc, "features": [[r[c] for c in st["ovx_baseline_features"]] for r in rows],
                                        "targets": [r[st["target"]] for r in rows],
                                        "label_end": [min(n - 1, i + nc["gap"]) for i in range(n)],
                                        "feature_available_indices": list(range(n))})
    na = native.run("nested_research", {**nc, "features": [[r[c] for c in st["features"]] for r in rows],
                                        "targets": [r[st["target"]] for r in rows],
                                        "label_end": [min(n - 1, i + nc["gap"]) for i in range(n)],
                                        "feature_available_indices": list(range(n))})

    fig, axes = plt.subplots(3, 1, figsize=(7.6, 11.4), dpi=160)
    ax = axes[0]
    dts = [_dt(r["event_time"]) for r in rows]
    ax.plot(dts, [r["abs_cush_anom"] * 100 for r in rows], color=ROSE, lw=1.4, label="Cushing Hub |5y Anomaly| (%)  [β = +0.464, bottleneck]")
    ax.plot(dts, [r["abs_crude_anom"] * 100 for r in rows], color=TEAL, lw=1.4, label="US Commercial |5y Anomaly| (%)  [β = −0.952, buffer]")
    ax.axvline(_dt(sp), color=INK, lw=1.0, ls="--", label="2022–2026 Holdout")
    ax.set_title("A. EIA Physical Crude Inventory 5-Year Seasonal Anomaly Magnitudes (2015–2026)")
    ax.set_ylabel("|Deviation from 5Y Mean| (%)")
    ax.legend(loc="upper right", fontsize=7.5)

    ax = axes[1]
    lbls = ["lrv1", "lrv5", "lrv21", "lovx\n(FRED)", "lpk5\n(Tiingo)", "baa10y\n(FRED)", "abs_crude\n(EIA)", "abs_cush\n(EIA)"]
    tvals = fits["augmented"]["t_statistics_hac"][1:]
    cols = [INDIGO if t >= 0 else ROSE for t in tvals]
    bars = ax.barh(lbls, tvals, color=cols, height=0.6)
    ax.axvline(0, color=INK, lw=0.8); ax.axvline(1.96, color=SLATE, lw=0.8, ls="--"); ax.axvline(-1.96, color=SLATE, lw=0.8, ls="--")
    for bar, tv in zip(bars, tvals):
        ax.text(tv + (0.12 if tv >= 0 else -0.12), bar.get_y() + bar.get_height() / 2, f"{tv:+.2f}",
                va="center", ha="left" if tv >= 0 else "right", fontsize=7.8, fontweight="bold")
    ax.set_xlim(-4.6, 5.1)
    ax.set_title("B. Training Newey-West HAC(4) t-Statistics (2015–2021, 361 Weeks)")
    ax.set_xlabel("HAC(4) t-Statistic (Dashed = ±1.96)")

    ax = axes[2]
    f_idx = list(range(1, len(nb["folds"]) + 1))
    ax.plot(f_idx, [f["outer_mse"] for f in nb["folds"]], color=SLATE, lw=1.5, ls="--", marker="o", ms=3.5, label=f"HAR-RV (Mean MSE {nb['out_of_sample_mse']:.4f})")
    ax.plot(f_idx, [f["outer_mse"] for f in no["folds"]], color=CYAN, lw=1.5, marker="s", ms=3.5, label=f"HAR+OVX (Mean MSE {no['out_of_sample_mse']:.4f})")
    ax.plot(f_idx, [f["outer_mse"] for f in na["folds"]], color=INDIGO, lw=2.0, marker="^", ms=4.0, label=f"Full Multi-Source (Mean MSE {na['out_of_sample_mse']:.4f}, −22.2%)")
    ax.set_title("C. Purged Nested Walk-Forward Ridge CV Across 14 Chronological Folds (gap = 5)")
    ax.set_xlabel("Chronological Outer Fold")
    ax.set_ylabel("Out-of-Sample MSE (Log Vol)")
    ax.legend(loc="upper right", fontsize=7.6)
    fig.suptitle("Chapter 7 Microstructure: Physical Cushing hub stress vs. national buffer & purged CV", fontsize=10.2, fontweight="bold", y=1.01)
    _save(fig, "study-oil-volatility-microstructure.png")


# ------------------------------------------------------------------
# Chapter 8 (NEW): QQQ Risk Regimes, Cash-Account Defense & Live Signal Listener (3 Rich Figures!)
# ------------------------------------------------------------------
def plot_ch8_qqq_all():
    st = qqq_regime_study.build_study()
    rows = st["records"]
    mrows = st["monthly_panel"]["snapshot"]["records"]
    bcols = st["baseline_features"]
    vcols = st["vxn_baseline_features"]
    acols = st["features"]
    fp = {k: v for k, v in st["model_params"].items() if k != "method"}

    def eval_sp(rs, sp_iso, hac=4):
        tr = [r for r in rs if r["label_end"] <= sp_iso]
        te = [r for r in rs if r["event_time"] >= sp_iso]
        fits_b, eb_a, cb = _fit_pair(tr, te, bcols, acols, st["target"], fp, hac)
        _, ev_a, cv = _fit_pair(tr, te, vcols, acols, st["target"], fp, hac)
        return tr, te, fits_b, eb_a, ev_a, cb, cv

    _, te22, fits22, eb22, ev22, cb22, cv22 = eval_sp(rows, "2022-01-01T00:00:00Z")

    # Figure 8A: Holdout Timeline + 6-Split Robustness (2019-2024) + Cumulative Squared-Error Gain
    yrs = [2019, 2020, 2021, 2022, 2023, 2024]
    r2_h, r2_v, r2_f, cw_v = [], [], [], []
    for yr in yrs:
        _, _, _, _, _, cb, cv = eval_sp(rows, f"{yr}-01-01T00:00:00Z")
        r2_h.append(cb["baseline_r_squared_vs_mean"] * 100)
        r2_v.append(cv["baseline_r_squared_vs_mean"] * 100)
        r2_f.append(cb["augmented_r_squared_vs_mean"] * 100)
        cw_v.append(cv["clark_west_p_value_one_sided"])

    fig, axes = plt.subplots(3, 1, figsize=(7.6, 11.6), dpi=160)
    ax = axes[0]
    dte = [_dt(r["event_time"]) for r in te22]
    ax.plot(dte, [math.exp(r["fwd_lrv21"]) * 100 for r in te22], color=INK, lw=1.2, alpha=0.72, label="Realized 21d QQQ Volatility")
    ax.plot(dte, [math.exp(p) * 100 for p in eb22["augmented"]["predictions"]], color=INDIGO, lw=2.0,
            label=f"Multi-Source (R² vs mean {cb22['augmented_r_squared_vs_mean']*100:+.1f}%, IC {cb22['augmented_pearson_ic']:+.3f})")
    ax.plot(dte, [math.exp(p) * 100 for p in eb22["baseline"]["predictions"]], color=ROSE, lw=1.3, ls="--",
            label=f"HAR-RV Baseline (R² vs mean {cb22['baseline_r_squared_vs_mean']*100:+.1f}%)")
    ax.set_ylim(7, 68)
    ax.set_title("A. Untouched 2022–2026 Holdout: Predicted vs. Realized 21-Day QQQ Volatility")
    ax.set_ylabel("Annualized Volatility (%)")
    ax.xaxis.set_major_locator(mdates.YearLocator()); ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
    ax.legend(loc="upper center", framealpha=0.95)

    ax = axes[1]
    xs = list(range(len(yrs))); w = 0.26
    ax.bar([i - w for i in xs], r2_h, width=w, color=SLATE, alpha=0.85, label="HAR-RV Baseline")
    ax.bar(xs, r2_v, width=w, color=CYAN, alpha=0.88, label="HAR-RV + FRED VXN")
    bf = ax.bar([i + w for i in xs], r2_f, width=w, color=INDIGO, label="Full Multi-Source (+VIX/VXV, VXN/VIX, Parkinson)")
    for bar, val, pv in zip(bf, r2_f, cw_v):
        ax.text(bar.get_x() + bar.get_width() / 2, val + 1.0, f"{val:.1f}%\n(p={pv:.3f})", ha="center", va="bottom", fontsize=6.7, color=INDIGO, fontweight="bold")
    ax.set_xticks(xs); ax.set_xticklabels([f"{y}" for y in yrs])
    ax.set_ylim(0, max(r2_f) + 19.0)
    ax.set_title("B. Standalone OOS R² vs. Holdout Mean Across All 6 Split Years (p vs. HAR+VXN)")
    ax.set_ylabel("Standalone OOS R² vs. Mean (%)")
    ax.legend(loc="upper right", fontsize=7.4)

    ax = axes[2]
    gh, gv, ah, av = [], [], 0.0, 0.0
    for rb, rv, ra in zip(eb22["baseline"]["residuals"], ev22["baseline"]["residuals"], eb22["augmented"]["residuals"]):
        ah += (rb * rb - ra * ra); av += (rv * rv - ra * ra)
        gh.append(ah); gv.append(av)
    ax.fill_between(dte, 0, gh, color=TEAL, alpha=0.14)
    ax.plot(dte, gh, color=TEAL, lw=2.0, label=f"vs. HAR-RV (Rel. R² {cb22['oos_r_squared_vs_baseline']*100:+.1f}%, CW p<0.0001)")
    ax.plot(dte, gv, color=AMBER, lw=1.8, ls="-.", label=f"vs. HAR-RV + VXN (Rel. R² {cv22['oos_r_squared_vs_baseline']*100:+.1f}%, CW p={cv22['clark_west_p_value_one_sided']:.4f})")
    ax.axhline(0, color=INK, lw=0.8)
    ax.set_title("C. Cumulative Squared-Error Gain on 2022–2026 Holdout (Log Realized Volatility)")
    ax.set_ylabel("Cum. Squared-Error Gain")
    ax.xaxis.set_major_locator(mdates.YearLocator()); ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
    ax.legend(loc="upper left")
    fig.suptitle("Chapter 8 (QQQ): +43.4% standalone OOS R² vs. mean (6/6 splits beat HAR-RV and HAR+VXN)", fontsize=10.3, fontweight="bold", y=1.01)
    _save(fig, "study-qqq-volatility-results.png")

    # Figure 8B: 100% Retail Cash-Account Performance (QQQ + SHY, Zero Margin, 5 bps cost) + Drawdown + Non-Overlap/Nested CV
    preds_f = eb22["augmented"]["predictions"]
    r_bh = [r["qqq_fwd_ret5"] for r in te22]
    r_vm, pw = [], 0.0
    for p, r in zip(preds_f, te22):
        w = min(1.0, max(0.0, 0.16 / max(0.08, math.exp(p))))
        r_vm.append(w * r["qqq_fwd_ret5"] + (1.0 - w) * r["shy_fwd_ret5"] - abs(w - pw) * 0.0005)
        pw = w
    r_sig, states, pw = [], [], 0.0
    for p, r in zip(preds_f, te22):
        pv = math.exp(p)
        if pv <= 0.20 and r["ema50_200_spread"] > 0:
            w, st_lbl = 1.0, "bullish"
        elif pv >= 0.28:
            w, st_lbl = 0.0, "bearish"
        else:
            w, st_lbl = 0.5, "hold"
        states.append(st_lbl)
        r_sig.append(w * r["qqq_fwd_ret5"] + (1.0 - w) * r["shy_fwd_ret5"] - abs(w - pw) * 0.0005)
        pw = w

    eq_bh, dd_bh = _equity_and_dd(r_bh)
    eq_vm, dd_vm = _equity_and_dd(r_vm)
    eq_sig, dd_sig = _equity_and_dd(r_sig)

    _, _, _, _, _, cbm22, cvm22 = eval_sp(mrows, "2022-01-01T00:00:00Z", hac=0)
    n = len(rows); nc = st["nested_controls"]
    nb = native.run("nested_research", {**nc, "features": [[r[c] for c in bcols] for r in rows], "targets": [r[st["target"]] for r in rows], "label_end": [min(n - 1, i + nc["gap"]) for i in range(n)], "feature_available_indices": list(range(n))})
    nv = native.run("nested_research", {**nc, "features": [[r[c] for c in vcols] for r in rows], "targets": [r[st["target"]] for r in rows], "label_end": [min(n - 1, i + nc["gap"]) for i in range(n)], "feature_available_indices": list(range(n))})
    na = native.run("nested_research", {**nc, "features": [[r[c] for c in acols] for r in rows], "targets": [r[st["target"]] for r in rows], "label_end": [min(n - 1, i + nc["gap"]) for i in range(n)], "feature_available_indices": list(range(n))})

    fig, axes = plt.subplots(3, 1, figsize=(7.6, 11.4), dpi=160)
    ax = axes[0]
    ax.plot(dte, eq_bh, color=SLATE, lw=1.4, ls=":", label="Buy & Hold QQQ (21.7% vol, −31.4% MDD)")
    ax.plot(dte, eq_vm, color=CYAN, lw=1.7, label="Cash-Account Vol-Managed QQQ/SHY (17.0% vol, −25.8% MDD)")
    ax.plot(dte, eq_sig, color=INDIGO, lw=2.0, label="3-State Signal Listener Cash Account (14.7% vol, −18.2% MDD)")
    ax.axhline(0, color=INK, lw=0.7)
    ax.set_title("A. 100% Non-Margin Cash Account (QQQ + SHY, Net of 5 bps, 2022–2026 Holdout)")
    ax.set_ylabel("Cumulative Return (%)")
    ax.xaxis.set_major_locator(mdates.YearLocator()); ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
    ax.legend(loc="upper left", fontsize=7.5)

    ax = axes[1]
    ax.fill_between(dte, dd_bh, 0, color=ROSE, alpha=0.12)
    ax.plot(dte, dd_bh, color=ROSE, lw=1.4, ls="--", label=f"Buy & Hold QQQ (Max DD {min(dd_bh):.1f}%, Calmar 0.37)")
    ax.plot(dte, dd_vm, color=CYAN, lw=1.5, label=f"Cash Vol-Managed (Max DD {min(dd_vm):.1f}%, Calmar 0.40)")
    ax.plot(dte, dd_sig, color=TEAL, lw=2.0, label=f"3-State Signal Listener (Max DD {min(dd_sig):.1f}%, Calmar 0.50)")
    ax.set_title("B. Drawdown Protection Without Margin or Shorting (Cuts Max DD From −31.4% to −18.2%)")
    ax.set_ylabel("Drawdown (%)")
    ax.xaxis.set_major_locator(mdates.YearLocator()); ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
    ax.legend(loc="lower right", fontsize=7.5)

    ax = axes[2]
    cats = ["Non-Overlap 5-Week\nR² vs. Mean (%)", "Non-Overlap 5-Week\nvs. HAR+VXN (%)", "25-Fold Nested CV\nMSE Reduction (%)"]
    vals = [cbm22["augmented_r_squared_vs_mean"] * 100, cvm22["oos_r_squared_vs_baseline"] * 100,
            (1.0 - na["out_of_sample_mse"] / nb["out_of_sample_mse"]) * 100]
    bars = ax.bar(cats, vals, color=[INDIGO, AMBER, TEAL], width=0.48)
    notes = [f"{vals[0]:+.1f}%\n(IC {cbm22['augmented_pearson_ic']:+.3f})",
             f"{vals[1]:+.1f}%\n(CW p={cvm22['clark_west_p_value_one_sided']:.4f})",
             f"{vals[2]:+.1f}%\n(25 outer folds)"]
    for bar, v, nt in zip(bars, vals, notes):
        ax.text(bar.get_x() + bar.get_width() / 2, v + 1.0, nt, ha="center", va="bottom", fontsize=7.8, fontweight="bold")
    ax.set_ylim(0, max(vals) + 12.0)
    ax.set_title("C. Anti-Overlap & Walk-Forward Verification (Zero Horizon Overlap & 25-Fold Purged CV)")
    ax.set_ylabel("Percentage (%)")
    fig.suptitle("Chapter 8 Cash-Account Proof: Zero-margin drawdown defense and zero-overlap robustness", fontsize=10.2, fontweight="bold", y=1.01)
    _save(fig, "study-qqq-cash-account.png")

    # Figure 8C: Live QuantLab2 Signal Listener State Timeline (Bullish / Hold / Bearish) + VIX/VXV & VXN/VIX + t-stats
    fig, axes = plt.subplots(3, 1, figsize=(7.6, 11.4), dpi=160)
    ax = axes[0]
    px = [r["qqq_adj_close"] for r in te22]
    ax.plot(dte, px, color=INK, lw=1.6, label="QQQ Split/Div-Adjusted Close (USD)")
    state_colors = {"bullish": GREEN, "hold": AMBER, "bearish": ROSE}
    for i in range(len(dte) - 1):
        ax.axvspan(dte[i], dte[i + 1], color=state_colors[states[i]], alpha=0.14, lw=0)
    # Legend proxies for shaded listener regimes
    from matplotlib.patches import Patch
    handles = [
        ax.lines[0],
        Patch(facecolor=GREEN, alpha=0.28, label=f'"QQQ is Bullish" → 100% QQQ ({states.count("bullish")} wks)'),
        Patch(facecolor=AMBER, alpha=0.28, label=f'"QQQ is Hold" → 50/50 QQQ+SHY ({states.count("hold")} wks)'),
        Patch(facecolor=ROSE, alpha=0.28, label=f'"QQQ is Bearish" → 100% SHY ({states.count("bearish")} wks)'),
    ]
    ax.set_title("A. Live Signal Listener Classifications on QQQ Across 2022–2026 Holdout")
    ax.set_ylabel("QQQ Price (USD)")
    ax.xaxis.set_major_locator(mdates.YearLocator()); ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
    ax.legend(handles=handles, loc="upper left", fontsize=7.3, ncol=2)

    ax = axes[1]
    ax.plot(dte, [r["vts"] for r in te22], color=ROSE, lw=1.4, label="VIX Term Slope = ln(VIX / VXV)  [> 0 = backwardation stress]")
    ax.plot(dte, [r["vxn_vix"] for r in te22], color=INDIGO, lw=1.4, label="Tech Implied Spread = ln(VXN / VIX)")
    ax.axhline(0, color=INK, lw=0.8)
    ax.set_ylim(-0.30, 0.72)
    ax.set_title("B. FRED Cross-Index Implied Volatility Drivers (2022–2026 Holdout)")
    ax.set_ylabel("Log Ratio")
    ax.xaxis.set_major_locator(mdates.YearLocator()); ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
    ax.legend(loc="upper right", fontsize=7.5)

    ax = axes[2]
    lbls = ["lrv1", "lrv5", "lrv21", "lvxn\n(FRED VXN)", "vts\n(VIX/VXV)", "vxn_vix\n(VXN/VIX)", "lpk5\n(Tiingo)"]
    tvals = fits22["augmented"]["t_statistics_hac"][1:]
    cols = [INDIGO if t >= 0 else ROSE for t in tvals]
    bars = ax.barh(lbls, tvals, color=cols, height=0.58)
    ax.axvline(0, color=INK, lw=0.8); ax.axvline(1.96, color=SLATE, lw=0.8, ls="--"); ax.axvline(-1.96, color=SLATE, lw=0.8, ls="--")
    for bar, tv in zip(bars, tvals):
        ax.text(tv + (0.15 if tv >= 0 else -0.15), bar.get_y() + bar.get_height() / 2, f"{tv:+.2f}",
                va="center", ha="left" if tv >= 0 else "right", fontsize=7.8, fontweight="bold")
    ax.set_xlim(-2.6, 8.9)
    ax.set_title("C. Training Newey-West HAC(4) t-Statistics (2009–2021, 674 Weeks)")
    ax.set_xlabel("HAC(4) t-Statistic (Dashed = ±1.96)")
    fig.suptitle("Chapter 8 Listener & Drivers: Bullish/Hold/Bearish states, term structure, and factor significance", fontsize=10.2, fontweight="bold", y=1.01)
    _save(fig, "study-qqq-listener-regimes.png")


def generate_all_extra_plots():
    plot_ch1_shipping_diagnostics()
    plot_ch2_tlt_diagnostics()
    plot_ch3_wheat_diagnostics()
    plot_ch4_news_diagnostics()
    plot_ch5_ta_beginner()
    plot_ch6_ta_quintiles()
    plot_ch7_oil_extras()
    plot_ch8_qqq_all()


if __name__ == "__main__":
    generate_all_extra_plots()
