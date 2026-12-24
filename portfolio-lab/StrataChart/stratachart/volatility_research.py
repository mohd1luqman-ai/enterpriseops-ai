"""StrataChart v4.3 Layer 4: Causal HAR-RV (Ridge-OLS), EWMA, block bootstrap & Cohen kappa."""
from __future__ import annotations
import math
from typing import Dict, List, Tuple
import numpy as np
import pandas as pd

# Fixed annualized volatility regime thresholds (explicit & non-adaptive to avoid leakage)
REGIME_THRESHOLDS = {
    "LOW": (0.0, 0.35),
    "NORMAL": (0.35, 0.65),
    "ELEVATED": (0.65, 1.00),
    "EXTREME": (1.00, float("inf")),
}
REGIME_ORDER = ["LOW", "NORMAL", "ELEVATED", "EXTREME"]


def classify_regime(ann_vol: float) -> str:
    for name, (lo, hi) in REGIME_THRESHOLDS.items():
        if lo <= ann_vol < hi:
            return name
    return "EXTREME"


def compute_realized_variance_hourly(df: pd.DataFrame, bars_per_year: int = 8760) -> pd.DataFrame:
    """Compute strictly causal realized variance, Parkinson & annualized vol features."""
    out = df.sort_values("open_time_ms").reset_index(drop=True).copy()
    out["log_ret"] = np.log(out["close"] / out["close"].shift(1))
    out["rv_1h"] = out["log_ret"] ** 2
    # Parkinson range estimator per bar: (ln(H/L))^2 / (4 ln 2)
    out["rv_parkinson"] = (np.log(out["high"] / out["low"]) ** 2) / (4.0 * math.log(2.0))
    # Causal rolling horizons shifted by 1 bar when used as predictors
    out["rv_24h"] = out["rv_1h"].rolling(24).mean()
    out["rv_168h"] = out["rv_1h"].rolling(168).mean()
    out["rv_720h"] = out["rv_1h"].rolling(720).mean()
    out["ann_vol_24h"] = np.sqrt(out["rv_24h"].clip(lower=0) * bars_per_year)
    return out


def ridge_ols_fit(X: np.ndarray, y: np.ndarray, alpha: float = 1.0, standardize: bool = True) -> np.ndarray:
    """Closed-form Ridge OLS with unpenalized intercept & optional train-only standardization.

    Standardizing predictors eliminates catastrophic over-shrinkage when RV scale is ~1e-4.
    Returns effective coefficients in ORIGINAL feature space [intercept, b1, b2, ...].
    """
    n, p = X.shape
    if standardize:
        mu = X.mean(axis=0)
        sd = X.std(axis=0)
        sd = np.where(sd < 1e-15, 1.0, sd)
        Xs = (X - mu) / sd
    else:
        mu = np.zeros(p)
        sd = np.ones(p)
        Xs = X
    Xd = np.column_stack([np.ones(n), Xs])
    reg = np.eye(p + 1) * alpha
    reg[0, 0] = 0.0
    beta_s = np.linalg.solve(Xd.T @ Xd + reg, Xd.T @ y)
    # Map standardized slopes back to original scale
    slopes = beta_s[1:] / sd
    intercept = beta_s[0] - float(np.dot(mu, slopes))
    return np.concatenate([[intercept], slopes])


def ridge_ols_predict(beta: np.ndarray, X: np.ndarray) -> np.ndarray:
    Xd = np.column_stack([np.ones(X.shape[0]), X])
    return Xd @ beta


def ewma_forecast(rv_series: np.ndarray, lam: float = 0.94) -> np.ndarray:
    """Causal 1-step-ahead EWMA variance forecast: s^2_{t+1} = lam*s^2_t + (1-lam)*rv_t."""
    out = np.full_like(rv_series, np.nan, dtype=float)
    valid_idx = np.where(~np.isnan(rv_series))[0]
    if len(valid_idx) == 0:
        return out
    first = valid_idx[0]
    s2 = float(rv_series[first])
    for t in range(first + 1, len(rv_series)):
        out[t] = s2
        if not np.isnan(rv_series[t]):
            s2 = lam * s2 + (1.0 - lam) * float(rv_series[t])
    return out


def qlike_loss(y_true: np.ndarray, y_pred: np.ndarray, eps: float = 1e-12) -> np.ndarray:
    yt = np.clip(y_true, eps, None)
    yp = np.clip(y_pred, eps, None)
    return (yt / yp) - np.log(yt / yp) - 1.0


def block_bootstrap_ci(
    losses: np.ndarray,
    block_len: int = 24,
    n_boot: int = 1000,
    alpha: float = 0.05,
    seed: int = 42,
) -> Tuple[float, float, float]:
    """Circular moving-block bootstrap CI for mean loss preserving serial autocorrelation."""
    rng = np.random.default_rng(seed)
    n = len(losses)
    if n == 0:
        return (float("nan"), float("nan"), float("nan"))
    block_len = max(1, min(block_len, n))
    n_blocks = int(math.ceil(n / block_len))
    means = np.empty(n_boot, dtype=float)
    for b in range(n_boot):
        starts = rng.integers(0, n, size=n_blocks)
        idx = np.concatenate([(s + np.arange(block_len)) % n for s in starts])[:n]
        means[b] = losses[idx].mean()
    lo = float(np.quantile(means, alpha / 2.0))
    hi = float(np.quantile(means, 1.0 - alpha / 2.0))
    return (float(losses.mean()), lo, hi)


def cohens_kappa(y_true: List[str], y_pred: List[str]) -> float:
    """Unweighted Cohen's kappa across fixed volatility regimes."""
    assert len(y_true) == len(y_pred) and len(y_true) > 0
    n = len(y_true)
    po = sum(1 for a, b in zip(y_true, y_pred) if a == b) / n
    labels = sorted(set(y_true) | set(y_pred))
    pe = sum((y_true.count(k) / n) * (y_pred.count(k) / n) for k in labels)
    if abs(1.0 - pe) < 1e-12:
        return 1.0 if abs(po - 1.0) < 1e-12 else 0.0
    return (po - pe) / (1.0 - pe)


def walk_forward_har_eval(
    df: pd.DataFrame,
    horizon: int = 24,
    min_train_bars: int = 900,
    refit_every: int = 72,
    ridge_alpha: float = 5.0,
    ewma_lambda: float = 0.94,
    purge_gap: int = 24,
    bars_per_year: int = 8760,
) -> Tuple[pd.DataFrame, Dict]:
    """Strictly causal expanding-window walk-forward evaluation predicting next-24h RV.

    Target y_t = mean RV over [t, t+horizon-1]; predictors strictly use info up to t-1.
    Includes purge_gap unused hours between training target end and test origin t to stop overlap leakage.
    """
    if horizon < 1 or purge_gap < 0 or refit_every < 1 or min_train_bars < 1:
        raise ValueError("Invalid evaluation window")
    if "symbol" in df and df.symbol.nunique(dropna=False) != 1:
        raise ValueError("Evaluate one symbol per call")
    if df.open_time_ms.isna().any() or not df.open_time_ms.sort_values().diff().iloc[1:].eq(3600000).all():
        raise ValueError("Unique consecutive hourly bars required")
    if not np.isfinite(df.close).all() or (df.close <= 0).any():
        raise ValueError("Finite positive closes required")
    feat = compute_realized_variance_hourly(df, bars_per_year=bars_per_year)
    # Predictors observed strictly at t-1
    feat["x_d"] = feat["rv_24h"].shift(1)
    feat["x_w"] = feat["rv_168h"].shift(1)
    feat["x_m"] = feat["rv_720h"].shift(1)
    # Forward target: realized mean hourly variance over [t, t+horizon-1]
    feat["y_fwd_rv"] = feat["rv_1h"].iloc[::-1].rolling(horizon).mean().iloc[::-1]
    # EWMA baseline computed causally on past 1h RV
    ewma_1h = ewma_forecast(feat["rv_1h"].to_numpy(), lam=ewma_lambda)
    feat["pred_ewma"] = ewma_1h
    feat["pred_naive"] = feat["x_d"]

    clean = feat.dropna(subset=["x_d", "x_w", "x_m", "y_fwd_rv", "pred_ewma", "pred_naive"]).reset_index(drop=True)
    X_all = clean[["x_d", "x_w", "x_m"]].to_numpy(dtype=float)
    y_all = clean["y_fwd_rv"].to_numpy(dtype=float)
    ewma_all = clean["pred_ewma"].to_numpy(dtype=float)
    naive_all = clean["pred_naive"].to_numpy(dtype=float)

    # Scale floor to prevent division-by-zero in QLIKE
    eps = 1e-10
    rows = []
    beta = None
    last_fit_i = -10**9
    for i in range(min_train_bars + horizon - 1 + purge_gap, len(clean)):
        train_end = i - purge_gap - horizon + 1
        if train_end < 100:
            continue
        if beta is None or (i - last_fit_i) >= refit_every:
            beta = ridge_ols_fit(X_all[:train_end], y_all[:train_end], alpha=ridge_alpha)
            last_fit_i = i
        pred_har = float(max(eps, ridge_ols_predict(beta, X_all[i : i + 1])[0]))
        pred_ewma = float(max(eps, ewma_all[i]))
        pred_naive = float(max(eps, naive_all[i]))
        pred_mean = float(max(eps, y_all[:train_end].mean()))
        y_true = float(max(eps, y_all[i]))
        rows.append({
            "har_train_last_target_ms": int(clean.loc[last_fit_i - purge_gap - 1, "open_time_ms"]),
            "mean_train_last_target_ms": int(clean.loc[i - purge_gap - 1, "open_time_ms"]),
            "open_time_ms": int(clean.loc[i, "open_time_ms"]),
            "y_true_rv": y_true,
            "pred_har_rv": pred_har,
            "pred_ewma": pred_ewma,
            "pred_naive": pred_naive,
            "pred_hist_mean": pred_mean,
            "true_ann_vol": math.sqrt(y_true * bars_per_year),
            "har_ann_vol": math.sqrt(pred_har * bars_per_year),
            "ewma_ann_vol": math.sqrt(pred_ewma * bars_per_year),
            "true_regime": classify_regime(math.sqrt(y_true * bars_per_year)),
            "har_regime": classify_regime(math.sqrt(pred_har * bars_per_year)),
            "ewma_regime": classify_regime(math.sqrt(pred_ewma * bars_per_year)),
        })

    oos = pd.DataFrame(rows)
    if oos.empty:
        return oos, {"error": "insufficient bars for walk-forward window"}

    metrics = {"n_oos": int(len(oos)), "horizon_hours": horizon, "purge_gap_hours": purge_gap, "ridge_alpha": ridge_alpha, "ewma_lambda": ewma_lambda}
    yt = oos["y_true_rv"].to_numpy()
    for name, col in [("har_rv", "pred_har_rv"), ("ewma", "pred_ewma"), ("naive", "pred_naive"), ("hist_mean", "pred_hist_mean")]:
        yp = oos[col].to_numpy()
        se = (yt - yp) ** 2
        ae = np.abs(yt - yp)
        ql = qlike_loss(yt, yp)
        q_mean, q_lo, q_hi = block_bootstrap_ci(ql, block_len=24, n_boot=500, seed=42)
        metrics[name] = {
            "rmse": float(np.sqrt(se.mean())),
            "mae": float(ae.mean()),
            "qlike_mean": q_mean,
            "qlike_ci95_lo": q_lo,
            "qlike_ci95_hi": q_hi,
        }
    metrics["har_regime_cohens_kappa"] = float(cohens_kappa(oos["true_regime"].tolist(), oos["har_regime"].tolist()))
    metrics["ewma_regime_cohens_kappa"] = float(cohens_kappa(oos["true_regime"].tolist(), oos["ewma_regime"].tolist()))
    metrics["har_regime_accuracy"] = float((oos["true_regime"] == oos["har_regime"]).mean())
    metrics["ewma_regime_accuracy"] = float((oos["true_regime"] == oos["ewma_regime"]).mean())
    # Paired QLIKE diff (HAR - EWMA; negative means HAR outperforms EWMA)
    ql_diff = qlike_loss(yt, oos["pred_har_rv"].to_numpy()) - qlike_loss(yt, oos["pred_ewma"].to_numpy())
    d_mean, d_lo, d_hi = block_bootstrap_ci(ql_diff, block_len=24, n_boot=500, seed=123)
    metrics["har_minus_ewma_qlike"] = {"mean": d_mean, "ci95_lo": d_lo, "ci95_hi": d_hi}
    return oos, metrics
