"""Generate notebooks/aging_clock.ipynb (no nbformat dependency).

The notebook is a narrative walk-through that reuses the ``agingclock`` package
and loads the heavy results from ``results/`` (produced by scripts/run_pipeline.py)
so it renders quickly without re-running the ~10-minute ElasticNetCV fit.
"""

import json
from pathlib import Path


def md(text):
    return {"cell_type": "markdown", "metadata": {}, "source": text.strip("\n").splitlines(keepends=True)}


def code(text):
    return {"cell_type": "code", "metadata": {}, "execution_count": None,
            "outputs": [], "source": text.strip("\n").splitlines(keepends=True)}


cells = [
    md("""
# Aging Clock — a leakage-free DNA-methylation age clock, benchmarked honestly

Train an ElasticNet methylation clock on **GSE40279** (Hannum 2013, whole blood),
benchmark it against the published clocks **biolearn** ships (Horvath, Hannum,
PhenoAge), validate it on a **truly external** cohort (**GSE42861**), and document
where it breaks.

The heavy fit lives in `scripts/run_pipeline.py`; this notebook narrates the
workflow and loads its saved results from `results/`.
"""),
    code("""
import sys; sys.path.insert(0, "../src")
import json
import numpy as np
import pandas as pd
from agingclock import data, baselines, evaluate
np.seterr(all="ignore")  # silence spurious Accelerate-BLAS matmul warnings
"""),
    md("## Phase A — the data (concrete first move)"),
    code("""
train = data.load_training()           # GSE40279
print("dnam (CpG x sample):", train.dnam.shape)
train.metadata["age"].describe()
"""),
    md("""
## Phase B — published baselines

biolearn runs the published clocks with their original coefficients. These are the
reference line. (Hannum was trained *on* GSE40279, so its number here is in-sample.)
"""),
    code("""
base = baselines.predict_baselines(train)
age = train.metadata["age"].astype(float)
evaluate.metrics_table(age, {c: base[c] for c in base.columns}).round(3)
"""),
    md("""
## Phase C — the clock, done without leakage

The methodology that matters (see `src/agingclock/model.py`):

1. **Split first** — test samples never inform any fitting decision.
2. **Feature-select inside the training fold only** — rank CpGs by |corr| with age
   on *train*, keep the top 10,000.
3. **ElasticNetCV** tunes `alpha` and `l1_ratio` by internal CV.
4. Evaluate on the untouched test fold.

The leaky twin selects features on the *full* dataset before the split — exactly the
flaw in biolearn's `training_simple_model.py` — to quantify the optimism.

Running the full fit takes several minutes:

```python
from sklearn.model_selection import train_test_split
from agingclock.model import AgingClock, prepare_xy
X, y = prepare_xy(train)
Xtr, Xte, ytr, yte = train_test_split(X, y, test_size=0.2, random_state=42,
                                      stratify=pd.qcut(y, 5, duplicates="drop"))
clock = AgingClock(n_features=10000, random_state=42).fit(Xtr, ytr)
```

Instead we load the saved metrics.
"""),
    md("## Phase D — results and failure modes"),
    code("""
internal = pd.read_csv("../results/metrics_internal.csv", index_col=0)
external = pd.read_csv("../results/metrics_external.csv", index_col=0)
print("Held-out test (GSE40279):"); display(internal.round(3))
print("External cohort (GSE42861):"); display(external.round(3))
print("\\nHeadline numbers:")
print(json.dumps(json.load(open("../results/headline.json")), indent=2))
"""),
    code("""
from IPython.display import Image, display
for f in ["fig1_pred_vs_actual_internal.png", "fig3_pred_vs_actual_external.png",
          "fig4_residuals_vs_age_external.png"]:
    display(Image(filename=f"../figures/{f}"))
"""),
    md("""
## Failure modes & research question

See `README.md` for the full write-up. In brief:

- **Leakage tax** — the corrected pipeline reports a slightly worse but honest MAE
  than the leaky template.
- **Internal → external gap** — MAE rises on GSE42861, the real generalization story.
- **Age extremes** — residuals skew at the young/old tails.
- **BoA caveat** — biolearn's `BoAChallengeData` loader returns an empty methylation
  matrix in v0.9.1, so the EPIC diversity stress-test could not be run as specified.

The research question falls out of whichever failure is largest — stated at the end
of the README.
"""),
]

nb = {
    "cells": cells,
    "metadata": {
        "kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
        "language_info": {"name": "python", "version": "3.11"},
    },
    "nbformat": 4,
    "nbformat_minor": 5,
}

out = Path(__file__).parent / "aging_clock.ipynb"
out.write_text(json.dumps(nb, indent=1))
print("wrote", out)
