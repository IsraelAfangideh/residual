"""Dataset loaders.

biolearn caches the underlying GEO downloads, so these are thin wrappers that
name the cohorts used in the project and document their roles.

Cohorts
-------
GSE40279          Hannum 2013, ~656 whole-blood 450K samples. Training + held-out
                  test. Has `age`.
GSE42861          Rheumatoid-arthritis study, ~689 whole-blood 450K samples. The
                  external-validation cohort: a different study, narrower age
                  range (18-70), and a disease population. Has `age`, `sex`,
                  `disease`, `smoking`.
BoAChallengeData  2024 Biomarkers-of-Aging Challenge, ~500 diverse individuals,
                  EPIC methylation. Diversity stress-test. Has `sex`, `tissue`,
                  `race1` but NOT `age` (age is the challenge's held-out target),
                  so it is used only to inspect how predictions distribute across
                  groups.
"""

from biolearn.data_library import DataLibrary

TRAINING_ID = "GSE40279"
EXTERNAL_ID = "GSE42861"
CHALLENGE_ID = "BoAChallengeData"


def _load(geo_id):
    return DataLibrary().get(geo_id).load()


def load_training():
    """Hannum 2013 whole blood — training + held-out test set."""
    return _load(TRAINING_ID)


def load_external():
    """GSE42861 — true external-validation cohort (different study)."""
    return _load(EXTERNAL_ID)


def load_challenge():
    """BoAChallengeData — diversity stress-test (no age labels)."""
    return _load(CHALLENGE_ID)
