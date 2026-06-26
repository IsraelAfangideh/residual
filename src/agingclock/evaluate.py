"""Metrics and figures for Phase D."""

from __future__ import annotations

import matplotlib

matplotlib.use("Agg")  # headless
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy.stats import pearsonr


def metrics(y_true: pd.Series, y_pred: pd.Series) -> dict:
    """MAE, median AE, RMSE, Pearson r, and bias (mean signed residual)."""
    common = y_true.index.intersection(y_pred.index)
    yt = y_true.loc[common].to_numpy(dtype=float)
    yp = y_pred.loc[common].to_numpy(dtype=float)
    resid = yp - yt
    return {
        "n": int(len(common)),
        "MAE": float(np.mean(np.abs(resid))),
        "medAE": float(np.median(np.abs(resid))),
        "RMSE": float(np.sqrt(np.mean(resid ** 2))),
        "r": float(pearsonr(yp, yt)[0]),
        "bias": float(np.mean(resid)),
    }


def metrics_table(y_true: pd.Series, preds: dict[str, pd.Series]) -> pd.DataFrame:
    """One row per model: {name -> predicted-age Series} into a metrics table."""
    rows = {name: metrics(y_true, p) for name, p in preds.items()}
    return pd.DataFrame(rows).T[["n", "MAE", "medAE", "RMSE", "r", "bias"]]


def plot_pred_vs_actual(y_true, preds: dict[str, pd.Series], path, title):
    """Predicted-vs-actual scatter with the y=x line, one panel per model."""
    n = len(preds)
    fig, axes = plt.subplots(1, n, figsize=(4.2 * n, 4.2), squeeze=False)
    lo = float(y_true.min()) - 5
    hi = float(y_true.max()) + 5
    for ax, (name, p) in zip(axes[0], preds.items()):
        common = y_true.index.intersection(p.index)
        yt, yp = y_true.loc[common], p.loc[common]
        m = metrics(yt, yp)
        ax.scatter(yt, yp, s=10, alpha=0.5, edgecolor="none")
        ax.plot([lo, hi], [lo, hi], "k--", lw=1, label="y = x")
        ax.set_xlim(lo, hi); ax.set_ylim(lo, hi)
        ax.set_xlabel("Chronological age")
        ax.set_ylabel("Predicted age")
        ax.set_title(f"{name}\nMAE={m['MAE']:.2f}  r={m['r']:.3f}")
        ax.legend(loc="upper left", fontsize=8)
    fig.suptitle(title, y=1.02, fontsize=12)
    fig.tight_layout()
    fig.savefig(path, dpi=130, bbox_inches="tight")
    plt.close(fig)


def plot_residuals_vs_age(y_true, preds: dict[str, pd.Series], path, title):
    """Residual (pred - true) vs true age -- reveals degradation at the extremes."""
    fig, ax = plt.subplots(figsize=(7, 4.5))
    for name, p in preds.items():
        common = y_true.index.intersection(p.index)
        yt, yp = y_true.loc[common], p.loc[common]
        ax.scatter(yt, yp - yt, s=10, alpha=0.4, label=name, edgecolor="none")
    ax.axhline(0, color="k", lw=1)
    ax.set_xlabel("Chronological age")
    ax.set_ylabel("Residual (predicted - true)")
    ax.set_title(title)
    ax.legend(fontsize=8)
    fig.tight_layout()
    fig.savefig(path, dpi=130, bbox_inches="tight")
    plt.close(fig)


def residuals_by_age_bin(y_true, y_pred, bins=(0, 40, 55, 70, 120)) -> pd.DataFrame:
    """Mean signed residual + MAE within age bands -- where does the clock skew?"""
    common = y_true.index.intersection(y_pred.index)
    yt, yp = y_true.loc[common], y_pred.loc[common]
    band = pd.cut(yt, bins=list(bins))
    df = pd.DataFrame({"true": yt, "resid": yp - yt, "abs": (yp - yt).abs(), "band": band})
    g = df.groupby("band", observed=True)
    return pd.DataFrame({
        "n": g.size(),
        "mean_resid": g["resid"].mean(),
        "MAE": g["abs"].mean(),
    })


def bias_by_group(y_true, y_pred, group: pd.Series) -> pd.DataFrame:
    """Per-group n, mean signed residual (bias), and MAE.

    The fairness/robustness lens: does the clock systematically over- or
    under-predict for one subgroup (sex, disease status, ethnicity)?
    """
    common = y_true.index.intersection(y_pred.index).intersection(group.index)
    yt, yp, g = y_true.loc[common], y_pred.loc[common], group.loc[common]
    df = pd.DataFrame({"resid": yp - yt, "abs": (yp - yt).abs(), "g": g.astype(str)})
    grp = df.groupby("g", observed=True)
    return pd.DataFrame({
        "n": grp.size(),
        "mean_resid": grp["resid"].mean(),
        "MAE": grp["abs"].mean(),
    })


def _grouped_boxplots(value: pd.Series, groups: pd.DataFrame, path, title,
                      ylabel, title_fmt, zero_line=False):
    """One boxplot of ``value`` per level, per non-empty column of ``groups``."""
    cols = [c for c in groups.columns if groups[c].notna().any()]
    fig, axes = plt.subplots(1, len(cols), figsize=(4.5 * len(cols), 4.5), squeeze=False)
    for ax, c in zip(axes[0], cols):
        df = pd.DataFrame({"v": value, "g": groups[c]}).dropna()
        order = sorted(df["g"].astype(str).unique())
        data = [df.loc[df["g"].astype(str) == lvl, "v"] for lvl in order]
        ax.boxplot(data, tick_labels=order, showmeans=True)
        if zero_line:
            ax.axhline(0, color="k", lw=1)
        ax.set_title(title_fmt.format(c))
        ax.set_ylabel(ylabel)
        ax.tick_params(axis="x", rotation=30)
    fig.suptitle(title, y=1.02)
    fig.tight_layout()
    fig.savefig(path, dpi=130, bbox_inches="tight")
    plt.close(fig)


def plot_bias_by_group(y_true, y_pred, groups: pd.DataFrame, path, title):
    """Residual (pred - true) boxplots per subgroup -- visualises group bias."""
    common = y_true.index.intersection(y_pred.index)
    resid = y_pred.loc[common] - y_true.loc[common]
    _grouped_boxplots(resid, groups.loc[common], path, title,
                      ylabel="Residual (predicted - true)",
                      title_fmt="Residual by {}", zero_line=True)


def plot_group_distributions(pred: pd.Series, groups: pd.DataFrame, path, title):
    """Boxplots of predicted age across categorical groups (sex/tissue/race).

    Used for the diversity stress-test, where no ground-truth age exists -- we
    look for systematic shifts between groups, not accuracy.
    """
    _grouped_boxplots(pred, groups, path, title, ylabel="Predicted age",
                      title_fmt="Predicted age by {}")
