"""Thin bridge to C++20/TA-Lib 0.6.4 + Eigen technical indicators.

No Python numerical computation: all 105+ indicators execute natively inside
quantlab-core.exe via official TA-Lib and C++20/Eigen extensions, operating
strictly on typed Series and OHLCV inputs.
"""
from __future__ import annotations

import math
from typing import Any

from . import native

# Canonical indicator catalog: (id, display_name, subcategory, input_type, default_params)
INDICATOR_CATALOG: list[tuple[str, str, str, str, dict[str, Any]]] = [
    # Moving Averages & Overlap
    ("sma", "SMA", "Moving averages", "series", {"period": 20}),
    ("ema", "EMA", "Moving averages", "series", {"period": 20}),
    ("wma", "WMA", "Moving averages", "series", {"period": 20}),
    ("hma", "Hull MA", "Moving averages", "series", {"period": 16}),
    ("rma", "Wilder MA", "Moving averages", "series", {"period": 14}),
    ("dema", "DEMA", "Moving averages", "series", {"period": 20}),
    ("tema", "TEMA", "Moving averages", "series", {"period": 20}),
    ("trima", "Triangular MA", "Moving averages", "series", {"period": 20}),
    ("dma", "Displaced MA", "Moving averages", "series", {"period": 20, "displacement": 5}),
    ("kama", "Kaufman Adaptive MA", "Moving averages", "series", {"period": 10, "fast": 2, "slow": 30}),
    ("mcginley", "McGinley Dynamic", "Moving averages", "series", {"period": 14}),
    ("alma", "Arnaud Legoux MA", "Moving averages", "series", {"period": 9, "offset": 0.85, "sigma": 6.0}),
    ("t3", "Tillson T3", "Moving averages", "series", {"period": 10, "vfactor": 0.7}),
    ("gmma", "Guppy Multiple MA", "Moving averages", "series", {}),
    ("mama", "MESA Adaptive MA", "Moving averages", "series", {"fast_limit": 0.5, "slow_limit": 0.05}),
    ("vwap", "VWAP", "Moving averages", "ohlcv", {"period": 0}),
    ("heikin_ashi", "Heikin Ashi", "Moving averages", "ohlcv", {}),
    # Channels, Bands & Stops
    ("bollinger_bands", "Bollinger Bands", "Channels & stops", "series", {"period": 20, "std_mult": 2.0}),
    ("bollinger_bandwidth", "Bollinger Bandwidth", "Channels & stops", "series", {"period": 20, "std_mult": 2.0}),
    ("keltner_channels", "Keltner Channels", "Channels & stops", "ohlcv", {"period": 20, "atr_mult": 2.0}),
    ("donchian_channels", "Donchian Channels", "Channels & stops", "ohlcv", {"period": 20}),
    ("price_envelope", "Price Envelope", "Channels & stops", "series", {"period": 20, "pct": 2.5}),
    ("atr_bands", "ATR Bands", "Channels & stops", "ohlcv", {"period": 14, "mult": 2.0}),
    ("stddev_channels", "StdDev Channel", "Channels & stops", "series", {"period": 20, "std_mult": 2.0}),
    ("parabolic_sar", "Parabolic SAR", "Channels & stops", "ohlcv", {"step": 0.02, "max_step": 0.2}),
    ("supertrend", "Supertrend", "Channels & stops", "ohlcv", {"period": 10, "mult": 3.0}),
    ("chandelier_exit", "Chandelier Exit", "Channels & stops", "ohlcv", {"period": 22, "mult": 3.0}),
    ("chande_kroll_stop", "Chande Kroll Stop", "Channels & stops", "ohlcv", {"p": 10, "x": 1.0, "q": 9}),
    ("atr_trailing_stop", "ATR Trailing Stop", "Channels & stops", "ohlcv", {"period": 14, "mult": 3.0}),
    ("safezone_stop", "SafeZone Stop", "Channels & stops", "ohlcv", {"period": 22, "mult": 2.5}),
    ("ichimoku", "Ichimoku Cloud", "Channels & stops", "ohlcv", {"tenkan": 9, "kijun": 26, "senkou_b": 52}),
    ("pivot_points", "Pivot Points", "Channels & stops", "ohlcv", {"method": "standard"}),
    ("fibonacci_retracement", "Fibonacci Levels", "Channels & stops", "ohlcv", {"period": 50}),
    ("zigzag", "ZigZag", "Channels & stops", "series", {"pct": 5.0}),
    ("alligator", "Alligator", "Channels & stops", "ohlcv", {"jaw": 13, "teeth": 8, "lips": 5}),
    ("gator", "Gator Oscillator", "Channels & stops", "ohlcv", {"jaw": 13, "teeth": 8, "lips": 5}),
    # Momentum & Oscillators
    ("rsi", "RSI", "Momentum", "series", {"period": 14}),
    ("stochastic", "Stochastic Oscillator", "Momentum", "ohlcv", {"k_period": 14, "d_period": 3, "smooth": 3}),
    ("stoch_rsi", "Stochastic RSI", "Momentum", "series", {"period": 14, "k_period": 3, "d_period": 3}),
    ("connors_rsi", "Connors RSI", "Momentum", "series", {"rsi_period": 3, "streak_period": 2, "rank_period": 100}),
    ("macd", "MACD", "Momentum", "series", {"fast": 12, "slow": 26, "signal": 9}),
    ("ppo", "Percentage Price Oscillator", "Momentum", "series", {"fast": 12, "slow": 26, "signal": 9}),
    ("aroon", "Aroon Oscillator", "Momentum", "ohlcv", {"period": 25}),
    ("adx", "ADX / DMI", "Momentum", "ohlcv", {"period": 14}),
    ("roc", "Rate of Change", "Momentum", "series", {"period": 12}),
    ("sroc", "Smoothed ROC", "Momentum", "series", {"ema_period": 13, "roc_period": 21}),
    ("momentum", "Momentum", "Momentum", "series", {"period": 10}),
    ("mass_index", "Mass Index", "Momentum", "ohlcv", {"ema_period": 9, "sum_period": 25}),
    ("cmo", "Chande Momentum", "Momentum", "series", {"period": 14}),
    ("cci", "Commodity Channel Index", "Momentum", "ohlcv", {"period": 20}),
    ("williams_r", "Williams %R", "Momentum", "ohlcv", {"period": 14}),
    ("ultimate_oscillator", "Ultimate Oscillator", "Momentum", "ohlcv", {"p1": 7, "p2": 14, "p3": 28}),
    ("kst", "Know Sure Thing", "Momentum", "series", {}),
    ("trix", "TRIX", "Momentum", "series", {"period": 15, "signal": 9}),
    ("choppiness", "Choppiness Index", "Momentum", "ohlcv", {"period": 14}),
    ("tsi", "True Strength Index", "Momentum", "series", {"long_period": 25, "short_period": 13, "signal": 7}),
    ("schaff_trend_cycle", "Schaff Trend Cycle", "Momentum", "series", {"fast": 23, "slow": 50, "cycle": 10}),
    ("vortex", "Vortex Indicator", "Momentum", "ohlcv", {"period": 14}),
    ("fisher_transform", "Fisher Transform", "Momentum", "ohlcv", {"period": 10}),
    ("ttm_squeeze", "TTM Squeeze", "Momentum", "ohlcv", {"period": 20, "bb_mult": 2.0, "kc_mult": 1.5}),
    ("rvi", "Relative Vigor Index", "Momentum", "ohlcv", {"period": 10}),
    ("elder_ray", "Elder Ray Index", "Momentum", "ohlcv", {"period": 13}),
    ("elder_impulse", "Elder Impulse", "Momentum", "series", {"ema_period": 13}),
    ("coppock", "Coppock Curve", "Momentum", "series", {"wma_period": 10, "roc_long": 14, "roc_short": 11}),
    ("twiggs_momentum", "Twiggs Momentum", "Momentum", "series", {"period": 21}),
    ("mcclellan", "McClellan Oscillator", "Momentum", "series", {"fast": 19, "slow": 39}),
    ("trin", "Arms Index", "Momentum", "ohlcv", {"period": 10}),
    # Volatility
    ("atr", "ATR", "Volatility", "ohlcv", {"period": 14}),
    ("true_range", "True Range", "Volatility", "ohlcv", {}),
    ("natr", "Normalized ATR", "Volatility", "ohlcv", {"period": 14}),
    ("chaikin_volatility", "Chaikin Volatility", "Volatility", "ohlcv", {"ema_period": 10, "roc_period": 10}),
    ("volatility_ratio", "Volatility Ratio", "Volatility", "ohlcv", {"period": 14}),
    ("vhf", "Vertical Horizontal Filter", "Volatility", "series", {"period": 28}),
    ("ulcer_index", "Ulcer Index", "Volatility", "series", {"period": 14}),
    ("gapo", "Gopalakrishnan Range Index", "Volatility", "ohlcv", {"period": 14}),
    ("historical_volatility", "Historical Volatility", "Volatility", "series", {"period": 20, "annualize": 252}),
    ("parkinson_volatility", "Parkinson Volatility", "Volatility", "ohlcv", {"period": 20, "annualize": 252}),
    ("garman_klass_volatility", "Garman-Klass Volatility", "Volatility", "ohlcv", {"period": 20, "annualize": 252}),
    # Volume & Money Flow
    ("obv", "On-Balance Volume", "Volume & flow", "ohlcv", {}),
    ("ad_line", "Accumulation / Distribution", "Volume & flow", "ohlcv", {}),
    ("chaikin_oscillator", "Chaikin Oscillator", "Volume & flow", "ohlcv", {"fast": 3, "slow": 10}),
    ("cmf", "Chaikin Money Flow", "Volume & flow", "ohlcv", {"period": 20}),
    ("mfi", "Money Flow Index", "Volume & flow", "ohlcv", {"period": 14}),
    ("pvt", "Price Volume Trend", "Volume & flow", "ohlcv", {}),
    ("pvi", "Positive Volume Index", "Volume & flow", "ohlcv", {}),
    ("nvi", "Negative Volume Index", "Volume & flow", "ohlcv", {}),
    ("ease_of_movement", "Ease of Movement", "Volume & flow", "ohlcv", {"period": 14}),
    ("force_index", "Force Index", "Volume & flow", "ohlcv", {"period": 13}),
    ("klinger_oscillator", "Klinger Volume Oscillator", "Volume & flow", "ohlcv", {"fast": 34, "slow": 55, "signal": 13}),
    ("volume_oscillator", "Volume Oscillator", "Volume & flow", "ohlcv", {"fast": 5, "slow": 10}),
    ("relative_volume", "Relative Volume", "Volume & flow", "ohlcv", {"period": 20}),
    ("twiggs_money_flow", "Twiggs Money Flow", "Volume & flow", "ohlcv", {"period": 21}),
    ("williams_ad", "Williams A/D", "Volume & flow", "ohlcv", {}),
    # Cycles & Hilbert Transform
    ("ht_dcperiod", "Hilbert Dominant Cycle Period", "Cycles & spectral", "series", {}),
    ("ht_dcphase", "Hilbert Dominant Cycle Phase", "Cycles & spectral", "series", {}),
    ("ht_phasor", "Hilbert Phasor Components", "Cycles & spectral", "series", {}),
    ("ht_trendline", "Hilbert Instantaneous Trendline", "Cycles & spectral", "series", {}),
    ("ht_sine", "Hilbert Sine Wave", "Cycles & spectral", "series", {}),
    ("ht_trendmode", "Hilbert Trend vs Cycle", "Cycles & spectral", "series", {}),
    ("fft_spectrum", "FFT Dominant Frequency", "Cycles & spectral", "series", {"window": 64}),
    ("bandpass_filter", "Bandpass Filter", "Cycles & spectral", "series", {"period": 20, "bandwidth": 0.3}),
    # Price & Rolling Statistical Transforms
    ("typical_price", "Typical Price", "Price & rolling stats", "ohlcv", {}),
    ("median_price", "Median Price", "Price & rolling stats", "ohlcv", {}),
    ("weighted_close", "Weighted Close", "Price & rolling stats", "ohlcv", {}),
    ("midprice", "Midprice", "Price & rolling stats", "ohlcv", {"period": 14}),
    ("linear_regression", "Linear Regression Line", "Price & rolling stats", "series", {"period": 14}),
    ("tsf", "Time Series Forecast", "Price & rolling stats", "series", {"period": 14}),
    ("rolling_beta", "Rolling Beta", "Price & rolling stats", "series_pair", {"period": 20}),
    ("rolling_correlation", "Rolling Correlation", "Price & rolling stats", "series_pair", {"period": 20}),
    ("rolling_zscore", "Rolling Z-Score", "Price & rolling stats", "series", {"period": 20}),
    ("rolling_minmax", "Rolling Min / Max", "Price & rolling stats", "series", {"period": 20}),
    ("price_ratio", "Price Ratio", "Price & rolling stats", "series_pair", {}),
]

INDICATOR_META = {
    row[0]: {"id": row[0], "name": row[1], "subcategory": row[2], "input_type": row[3], "defaults": row[4]}
    for row in INDICATOR_CATALOG
}


def _finite_list(values: list[Any]) -> list[float | None]:
    out: list[float | None] = []
    for v in values:
        if v is None:
            out.append(None)
        else:
            f = float(v)
            out.append(f if math.isfinite(f) else None)
    return out


def compute_indicator(
    indicator: str,
    primary_input: Any,
    params: dict[str, Any] | None = None,
    secondary_input: Any = None,
) -> dict[str, Any]:
    """Run a technical indicator natively in C++20 (TA-Lib 0.6.4 + Eigen)."""
    ind_id = str(indicator or "").strip().lower()
    if ind_id not in INDICATOR_META:
        raise ValueError(f"Unknown technical indicator: {indicator}")
    meta = INDICATOR_META[ind_id]
    requested_output = ""
    if isinstance(params, dict):
        requested_output = str(params.get("output_key") or "")
    merged_params = dict(meta["defaults"])
    if isinstance(params, dict):
        merged_params.update({key: value for key, value in params.items() if key != "output_key"})

    payload: dict[str, Any] = {"indicator": ind_id, "params": merged_params}
    timestamps: list[Any] = []
    label = meta["name"]

    if isinstance(primary_input, dict) and primary_input.get("kind") == "ohlcv":
        close = _finite_list(primary_input.get("close", []))
        payload["close"] = close
        payload["open"] = _finite_list(primary_input.get("open", close))
        payload["high"] = _finite_list(primary_input.get("high", close))
        payload["low"] = _finite_list(primary_input.get("low", close))
        payload["volume"] = _finite_list(primary_input.get("volume", [0.0] * len(close)))
        timestamps = list(primary_input.get("timestamps") or range(len(close)))
    elif isinstance(primary_input, dict) and primary_input.get("kind") == "series":
        if meta["input_type"] == "ohlcv":
            raise ValueError(f"{meta['name']} requires an OHLCV input, not a single series")
        vals = _finite_list(primary_input.get("values", []))
        payload["series"] = vals
        payload["close"] = vals
        timestamps = list(primary_input.get("timestamps") or range(len(vals)))
    else:
        raise ValueError("Technical indicators strictly require a typed Series or OHLCV input")

    if secondary_input is not None:
        if isinstance(secondary_input, dict) and secondary_input.get("kind") == "series":
            payload["secondary"] = _finite_list(secondary_input.get("values", []))
        elif isinstance(secondary_input, dict) and secondary_input.get("kind") == "ohlcv":
            payload["secondary"] = _finite_list(secondary_input.get("close", []))
        else:
            raise ValueError("Secondary indicator input must be a typed Series or OHLCV object")

    # Normalize parameter aliases for TA-Lib C wrapper
    if "fast" in merged_params and "fast_period" not in merged_params:
        merged_params["fast_period"] = merged_params["fast"]
    if "slow" in merged_params and "slow_period" not in merged_params:
        merged_params["slow_period"] = merged_params["slow"]
    if "signal" in merged_params and "signal_period" not in merged_params:
        merged_params["signal_period"] = merged_params["signal"]
    if "std_mult" in merged_params and "nbdev" not in merged_params:
        merged_params["nbdev"] = merged_params["std_mult"]
    if "step" in merged_params and "acceleration" not in merged_params:
        merged_params["acceleration"] = merged_params["step"]
    if "max_step" in merged_params and "maximum" not in merged_params:
        merged_params["maximum"] = merged_params["max_step"]

    raw = native.run("technical_indicator", payload)
    outputs = raw.get("outputs") or {}
    if requested_output:
        primary_vals = outputs.get(requested_output)
        if not isinstance(primary_vals, list):
            available = ", ".join(outputs) or "value"
            raise ValueError("Indicator output_key must name one returned series: " + available)
    else:
        first_key = next(iter(outputs.keys()), "value")
        primary_vals = outputs.get(first_key, [])
    series_map = {
        k: {"kind": "series", "name": f"{label} ({k})", "values": v, "timestamps": timestamps}
        for k, v in outputs.items()
    }
    return {
        "kind": "series",
        "indicator": ind_id,
        "name": label,
        "values": primary_vals,
        "timestamps": timestamps,
        "outputs": outputs,
        "series_map": series_map,
        "engine": raw.get("engine", "C++20/TA-Lib-0.6.4"),
        "params": merged_params,
    }


def list_indicators() -> list[dict[str, Any]]:
    return [dict(meta) for meta in INDICATOR_META.values()]
