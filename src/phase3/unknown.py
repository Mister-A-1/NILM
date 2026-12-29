"""Frozen Phase 3 models with Unknown handling.

Command line: python -m phase3.unknown   (tunes, calibrates and writes SETTINGS_PATH once)

Decision rule
-------------
1. Without a usable signature the answer is Unknown, with the extraction reason.
2. The class probabilities of the usable signatures of one appliance are averaged.
3. If the highest probability is below the threshold the answer is Unknown, otherwise that category.

Threshold
---------
It is the value that rejects FALSE_REJECTION_BUDGET of the known signatures when their houses are held out
(inner house folds of the training rows, every unit weighted equally). Only known categories are used, so
no unseen category can influence it. Categories from a single house are left out of the calibration: with
their house held out they are not known.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd
import sklearn

from .models import INNER_FOLDS, INNER_SEED, TREES, CategoryModel, multi_house_categories, tune, unit_weights
from .training_data import EXCLUDED, REPORTS_DIR, house_folds, load_table, training_rows

UNKNOWN = "Unknown"
FALSE_REJECTION_BUDGET = 0.10
MODELS = {"A": ("rf", "scale_free"), "B": ("rf", "scale_free_i1")}
TABLE_PATH = REPORTS_DIR / "training_table.csv"
SETTINGS_PATH = Path(__file__).with_name("frozen_settings.json")


def held_out_probabilities(kind: str, features: str, params: dict, rows: pd.DataFrame) -> tuple[pd.DataFrame, np.ndarray]:
    """(training rows of multi-house categories, their highest probability with their house held out)."""
    best = np.empty(len(rows))
    for train, test in house_folds(rows, INNER_FOLDS, INNER_SEED):
        best[test] = CategoryModel(kind, features, params, rows.iloc[train]).predict_proba(rows.iloc[test]).max(axis=1)
    known = rows["category"].isin(multi_house_categories(rows)).to_numpy()
    return rows[known], best[known]


def threshold_for(scores: np.ndarray, weights: np.ndarray, budget: float) -> float:
    """Largest observed score t for which the weight of scores below t is at most budget."""
    order = np.argsort(scores, kind="stable")
    ordered, share = scores[order], np.cumsum(weights[order]) / weights.sum()
    below = np.concatenate([[0.0], share])[np.searchsorted(ordered, ordered, side="left")]
    return float(ordered[below <= budget + 1e-12].max())


def calibrate(kind: str, features: str, rows: pd.DataFrame, budget: float = FALSE_REJECTION_BUDGET) -> tuple[dict, float]:
    """(tuned parameters, threshold) from training rows only."""
    params = tune(kind, features, rows)
    known, best = held_out_probabilities(kind, features, params, rows)
    return params, threshold_for(best, unit_weights(known), budget)


def decide(probabilities: np.ndarray, classes: np.ndarray, threshold: float) -> tuple[str, float]:
    """(category or Unknown, confidence) for the usable signatures (rows) of one appliance."""
    mean = np.asarray(probabilities).mean(axis=0)
    best = int(mean.argmax())
    return (str(classes[best]) if mean[best] >= threshold else UNKNOWN), float(mean[best])


class Identifier:
    """A frozen model: fitted on the training table with the saved parameters and threshold."""

    def __init__(self, model: str, settings_path=SETTINGS_PATH, table_path=TABLE_PATH):
        settings = json.loads(Path(settings_path).read_text(encoding="utf-8"))
        if settings["training_table_sha256"] != _sha256(table_path):
            raise ValueError("the training table differs from the one used to freeze the models")
        if settings["scikit_learn"] != sklearn.__version__:
            raise ValueError(f"the models were frozen with scikit-learn {settings['scikit_learn']}")
        chosen = settings["models"][model]
        self.threshold = chosen["threshold"]
        self.model = CategoryModel(chosen["kind"], chosen["features"], chosen["params"],
                                   training_rows(load_table(table_path), model), trees=settings["trees"])

    def identify(self, signatures: pd.DataFrame) -> tuple[str, float, str]:
        """(category or Unknown, confidence, reason) of one appliance from rows with features, quality and reason."""
        usable = signatures[signatures["quality"] != EXCLUDED]
        if usable.empty:
            return UNKNOWN, float("nan"), "; ".join(dict.fromkeys(signatures["reason"])) or "no signature"
        category, confidence = decide(self.model.predict_proba(usable), self.model.classes, self.threshold)
        return category, confidence, "confidence below the threshold" if category == UNKNOWN else ""


def _sha256(path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main() -> None:
    if SETTINGS_PATH.exists():
        raise FileExistsError(f"{SETTINGS_PATH} exists; the settings are frozen")
    table, models = load_table(TABLE_PATH), {}
    for name, (kind, features) in MODELS.items():
        params, threshold = calibrate(kind, features, training_rows(table, name))
        models[name] = dict(kind=kind, features=features, params=params, threshold=threshold)
    settings = dict(models=models, trees=TREES, false_rejection_budget=FALSE_REJECTION_BUDGET,
                    training_table_sha256=_sha256(TABLE_PATH), scikit_learn=sklearn.__version__)
    SETTINGS_PATH.write_text(json.dumps(settings, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(settings, indent=2))


if __name__ == "__main__":
    main()
