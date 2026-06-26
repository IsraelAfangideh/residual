"""Published reference clocks via biolearn.

These are the decades-tuned clocks we benchmark against (Phase B). We do NOT
re-implement them -- biolearn runs them with their original coefficients.
PhenoAge predicts *phenotypic* age, not chronological, so a larger MAE against
chronological age is expected and is itself a talking point.
"""

from biolearn.mortality import run_predictions

BASELINE_CLOCKS = ["Horvathv1", "Hannum", "PhenoAge"]


def predict_baselines(geo_data, clocks=BASELINE_CLOCKS):
    """Return a (sample x clock) DataFrame of predicted ages.

    Note: Hannum was originally trained on GSE40279, so its number there is an
    in-sample fit, not a held-out one -- we flag this in the write-up rather
    than pretending it is a fair comparison.
    """
    return run_predictions(geo_data, {c: "Predicted" for c in clocks})
