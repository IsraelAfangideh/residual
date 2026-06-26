"""End-to-end aging-clock pipeline.

Runs every phase and writes the numbers + figures the README reports:

  Phase A  load GSE40279 (train/test) and GSE42861 (external)
  Phase B  published baseline clocks on the held-out test samples
  Phase C  train the leakage-free ElasticNet clock (+ a leaky twin)
  Phase D  metrics tables, scatter/residual figures, the leakage gap,
           internal->external generalization, and the BoA diversity check

Usage:  python scripts/run_pipeline.py
Outputs: results/*.csv, results/headline.json, figures/*.png
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.model_selection import train_test_split

# numpy 2.x + Apple Accelerate BLAS emits spurious "divide by zero / overflow /
# invalid in matmul" RuntimeWarnings on correct computations. Silence them.
np.seterr(all="ignore")

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from agingclock import baselines, data, evaluate  # noqa: E402
from agingclock.model import (  # noqa: E402
    DEFAULT_N_FEATURES, RANDOM_STATE, AgingClock, correlation_select, prepare_xy,
)

RESULTS = ROOT / "results"
FIGURES = ROOT / "figures"
RESULTS.mkdir(exist_ok=True)
FIGURES.mkdir(exist_ok=True)

# Model knobs (N_FEATURES, SEED) come from the model so they can't drift; the
# train/test ratio is genuinely orchestration-level and lives here.
N_FEATURES = DEFAULT_N_FEATURES
SEED = RANDOM_STATE
TEST_SIZE = 0.2


def log(msg):
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def report_bias(y_true, y_pred, meta, cols, scope, headline=None):
    """Print + save per-group bias for each metadata column; optionally record
    each column's mean residuals into ``headline``."""
    for col in cols:
        if col in meta and meta[col].notna().any():
            bg = evaluate.bias_by_group(y_true, y_pred, meta[col])
            print(f"\nMyClock {scope} bias by {col}:")
            print(bg.round(2).to_string())
            bg.round(3).to_csv(RESULTS / f"bias_by_{col}_{scope}.csv")
            if headline is not None:
                headline[f"{scope}_bias_by_{col}"] = bg["mean_resid"].round(2).to_dict()


def age_strata(y, n_bins=5):
    """Quantile bins so the split keeps the age distribution intact."""
    return pd.qcut(y, q=n_bins, duplicates="drop")


def main():
    headline = {}

    # ---- Phase A: training data + split-first ---------------------------------
    log("Loading GSE40279 (training)...")
    train_geo = data.load_training()
    X, y = prepare_xy(train_geo)
    log(f"  {X.shape[0]} samples x {X.shape[1]} CpGs")

    X_tr, X_te, y_tr, y_te = train_test_split(
        X, y, test_size=TEST_SIZE, random_state=SEED, stratify=age_strata(y)
    )
    log(f"  split: {len(y_tr)} train / {len(y_te)} test")

    # ---- Phase C: the clock (clean) + a leaky twin ---------------------------
    log("Training leakage-free clock (feature selection inside train fold)...")
    clock = AgingClock(n_features=N_FEATURES, random_state=SEED).fit(X_tr, y_tr)
    log(f"  selected {N_FEATURES} CpGs -> {clock.n_nonzero_} survive L1 penalty")

    log("Training LEAKY clock (feature selection on full data, then split)...")
    leaky_cpgs = correlation_select(X, y, N_FEATURES)  # uses test samples too
    leaky = AgingClock(n_features=N_FEATURES, random_state=SEED).fit(
        X_tr, y_tr, cpgs=leaky_cpgs
    )

    # ---- Phase B: baselines on the SAME held-out test samples ----------------
    log("Running published baselines on the test samples...")
    base_preds_all = baselines.predict_baselines(train_geo)
    test_idx = y_te.index
    preds_internal = {
        "MyClock (clean)": clock.predict(X_te),
        "MyClock (leaky)": leaky.predict(X_te),
    }
    for c in base_preds_all.columns:
        preds_internal[c] = base_preds_all.loc[test_idx, c]

    # ---- Phase D: internal metrics + figures ---------------------------------
    log("Scoring internal held-out test set...")
    tbl_internal = evaluate.metrics_table(y_te, preds_internal)
    print(tbl_internal.round(3).to_string())
    tbl_internal.round(4).to_csv(RESULTS / "metrics_internal.csv")

    evaluate.plot_pred_vs_actual(
        y_te, {k: preds_internal[k] for k in ["MyClock (clean)", "Hannum", "Horvathv1"]},
        FIGURES / "fig1_pred_vs_actual_internal.png",
        "Held-out test (GSE40279): predicted vs actual age",
    )
    evaluate.plot_residuals_vs_age(
        y_te, {"MyClock (clean)": preds_internal["MyClock (clean)"]},
        FIGURES / "fig2_residuals_vs_age_internal.png",
        "MyClock residuals vs age (internal held-out)",
    )
    band_internal = evaluate.residuals_by_age_bin(y_te, preds_internal["MyClock (clean)"])
    print("\nMyClock residuals by age band (internal):")
    print(band_internal.round(2).to_string())
    band_internal.round(3).to_csv(RESULTS / "residuals_by_age_internal.csv")

    headline["leakage_gap_MAE"] = {
        "clean": round(tbl_internal.loc["MyClock (clean)", "MAE"], 3),
        "leaky": round(tbl_internal.loc["MyClock (leaky)", "MAE"], 3),
    }
    headline["internal"] = tbl_internal["MAE"].round(3).to_dict()

    # Fairness lens on the held-out test: bias across ethnicity / sex.
    report_bias(y_te, preds_internal["MyClock (clean)"],
                train_geo.metadata.reindex(test_idx), ["ethnicity", "sex"], "internal")

    # ---- Phase A/D: external validation (GSE42861) ---------------------------
    log("Loading GSE42861 (external validation)...")
    ext_geo = data.load_external()
    Xe, ye = prepare_xy(ext_geo)
    log(f"  {Xe.shape[0]} samples x {Xe.shape[1]} CpGs; age {ye.min():.0f}-{ye.max():.0f}")
    shared = len(set(clock.cpgs_) & set(Xe.columns))
    log(f"  {shared}/{len(clock.cpgs_)} clock CpGs present in external set")

    ext_base = baselines.predict_baselines(ext_geo)
    preds_external = {"MyClock (clean)": clock.predict(Xe)}
    for c in ext_base.columns:
        preds_external[c] = ext_base[c]

    tbl_external = evaluate.metrics_table(ye, preds_external)
    print("\nExternal validation (GSE42861):")
    print(tbl_external.round(3).to_string())
    tbl_external.round(4).to_csv(RESULTS / "metrics_external.csv")

    evaluate.plot_pred_vs_actual(
        ye, {k: preds_external[k] for k in ["MyClock (clean)", "Hannum", "Horvathv1"]},
        FIGURES / "fig3_pred_vs_actual_external.png",
        "External cohort (GSE42861): predicted vs actual age",
    )
    evaluate.plot_residuals_vs_age(
        ye, {"MyClock (clean)": preds_external["MyClock (clean)"]},
        FIGURES / "fig4_residuals_vs_age_external.png",
        "MyClock residuals vs age (external GSE42861)",
    )
    band_external = evaluate.residuals_by_age_bin(ye, preds_external["MyClock (clean)"])
    print("\nMyClock residuals by age band (external):")
    print(band_external.round(2).to_string())
    band_external.round(3).to_csv(RESULTS / "residuals_by_age_external.csv")

    headline["external"] = tbl_external["MAE"].round(3).to_dict()
    headline["internal_to_external_gap_MAE"] = round(
        tbl_external.loc["MyClock (clean)", "MAE"]
        - tbl_internal.loc["MyClock (clean)", "MAE"], 3,
    )

    # Disease / sex bias on the external cohort -- stands in for the (broken) BoA
    # diversity stress-test and is where the research question lives.
    ext_meta = ext_geo.metadata.reindex(Xe.index)
    report_bias(ye, preds_external["MyClock (clean)"], ext_meta,
                ["disease", "sex"], "external", headline=headline)
    evaluate.plot_bias_by_group(
        ye, preds_external["MyClock (clean)"],
        ext_meta[["disease", "sex"]],
        FIGURES / "fig5_external_bias_by_group.png",
        "MyClock residual across subgroups (external GSE42861)",
    )

    # ---- Phase D: diversity stress-test (BoAChallengeData) -------------------
    log("Loading BoAChallengeData (diversity stress-test)...")
    try:
        boa = data.load_challenge()
        if boa.dnam.shape[1] == 0:
            log("  BoA methylation matrix is EMPTY (0 samples) -- skipping. "
                "See README failure note.")
            headline["boa_status"] = "dnam empty (0 samples) via biolearn loader"
        else:
            Xb = boa.dnam.T
            pb = clock.predict(Xb)
            groups = boa.metadata.reindex(Xb.index)[["sex", "tissue", "race1"]]
            evaluate.plot_group_distributions(
                pb, groups, FIGURES / "fig6_boa_group_distributions.png",
                "BoA: predicted-age distribution across groups (no ground truth)",
            )
            pd.DataFrame({"predicted_age": pb}).join(groups).to_csv(
                RESULTS / "boa_predictions.csv")
            headline["boa_status"] = f"scored {len(pb)} samples"
    except Exception as e:  # noqa: BLE001 - report, don't crash the pipeline
        log(f"  BoA load failed: {type(e).__name__}: {e}")
        headline["boa_status"] = f"load failed: {type(e).__name__}"

    (RESULTS / "headline.json").write_text(json.dumps(headline, indent=2))
    log("Done. Wrote results/ and figures/.")
    print("\nHEADLINE:\n" + json.dumps(headline, indent=2))


if __name__ == "__main__":
    main()
