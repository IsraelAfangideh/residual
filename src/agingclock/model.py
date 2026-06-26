"""The aging clock: a leakage-free ElasticNet on methylation betas.

Pipeline (the *correct* methodology):

1. Split first  -- the test samples never touch any fitting decision.
2. Feature-select inside the training fold only -- rank CpGs by |Pearson r|
   with age computed on TRAIN ONLY, keep the top ``n_features``.
3. Impute + standardize + ElasticNetCV (tunes alpha and l1_ratio by internal
   CV on the training fold).
4. Predict on the untouched test fold.

``leaky=True`` reproduces the flaw in biolearn's ``training_simple_model.py``
template: feature selection on the *entire* dataset before the split, so the
held-out samples helped choose the features. We keep it to quantify how
optimistic that makes the reported error.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.impute import SimpleImputer
from sklearn.linear_model import ElasticNetCV
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

# ElasticNetCV settings shared by every fit so leaky/clean differ ONLY in where
# feature selection happens.
L1_RATIOS = [0.1, 0.5, 0.7, 0.9, 0.95, 0.99, 1.0]
CV_FOLDS = 5
# Methylation betas are highly collinear, so coordinate descent needs many
# iterations (and a slightly looser tolerance) to converge cleanly.
MAX_ITER = 20000
TOL = 1e-3
DEFAULT_N_FEATURES = 10_000
RANDOM_STATE = 42


def prepare_xy(geo_data):
    """GeoData -> (X samples x CpG, y age Series) with aligned samples."""
    X = geo_data.dnam.T  # CpG x sample -> sample x CpG
    y = geo_data.metadata["age"].astype(float)
    common = X.index.intersection(y.index)
    return X.loc[common], y.loc[common]


def correlation_select(X: pd.DataFrame, y: pd.Series, n_features: int):
    """Return the ``n_features`` CpG names most correlated (abs) with age.

    Vectorised Pearson correlation. NaNs are filled with each column's mean so
    that a missing beta contributes zero to both numerator and denominator
    (a conservative, pairwise-style treatment).
    """
    arr = X.to_numpy(dtype=np.float32, copy=True)
    with np.errstate(invalid="ignore"):  # all-NaN columns -> NaN mean (handled below)
        col_mean = np.nanmean(arr, axis=0)

    arr -= col_mean  # center columns; all-NaN columns become NaN
    np.nan_to_num(arr, copy=False)  # NaN/inf -> 0 (a centered "at-the-mean" value)
    yc = y.to_numpy(dtype=np.float64) - float(y.mean())

    arr64 = arr.astype(np.float64)
    del arr  # the float32 copy is no longer needed; free it before the reductions
    with np.errstate(all="ignore"):  # Accelerate BLAS emits spurious matmul warnings
        num = yc @ arr64  # (n_features,)
        # einsum fuses square+sum in one pass, avoiding a full-matrix temporary
        denom = np.sqrt(np.einsum("ij,ij->j", arr64, arr64)) * np.sqrt((yc ** 2).sum())
        corr = np.where(denom > 0, num / denom, 0.0)

    n_features = min(n_features, corr.shape[0])
    top = np.argsort(np.abs(corr))[::-1][:n_features]
    return X.columns[top].tolist()


class AgingClock:
    """ElasticNet methylation age clock."""

    def __init__(self, n_features: int = DEFAULT_N_FEATURES,
                 random_state: int = RANDOM_STATE):
        self.n_features = n_features
        self.random_state = random_state
        self.cpgs_: list[str] | None = None
        self.pipeline_: Pipeline | None = None

    def fit(self, X: pd.DataFrame, y: pd.Series, cpgs: list[str] | None = None):
        """Fit on (samples x CpG, age).

        ``cpgs`` lets the caller inject a pre-chosen feature set (used by the
        leaky variant, which selects on the full data before the split). When
        ``None`` we select inside this training fold -- the correct behaviour.
        """
        self.cpgs_ = cpgs or correlation_select(X, y, self.n_features)
        self.pipeline_ = Pipeline([
            ("impute", SimpleImputer(strategy="median")),
            ("scale", StandardScaler()),
            ("enet", ElasticNetCV(
                l1_ratio=L1_RATIOS, cv=CV_FOLDS, alphas=100, tol=TOL,
                max_iter=MAX_ITER, random_state=self.random_state, n_jobs=-1,
            )),
        ])
        self.pipeline_.fit(X[self.cpgs_], y)
        return self

    def predict(self, X: pd.DataFrame) -> pd.Series:
        """Predict age. Reindexes to the trained CpG set; CpGs absent in ``X``
        become NaN and are filled by the training-fold imputer."""
        if self.pipeline_ is None or self.cpgs_ is None:
            raise RuntimeError("Clock is not fitted.")
        Xa = X.reindex(columns=self.cpgs_)
        preds = self.pipeline_.predict(Xa)
        return pd.Series(preds, index=X.index, name="predicted_age")

    @property
    def n_nonzero_(self) -> int:
        """How many CpGs survived the L1 penalty (the clock's real size)."""
        coef = self.pipeline_.named_steps["enet"].coef_
        return int((coef != 0).sum())
