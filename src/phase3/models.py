"""Category classifiers: majority baseline, KNN over inferred units and Random Forest.

Every inferred unit counts equally, however many recordings, modes or states it has: KNN gives each unit
one vote, at the distance of its closest signature, and Random Forest gives the rows of a unit a total weight of 1.
Scaling and hyperparameters are fitted on the rows passed in, which must be training rows only.
"""

from __future__ import annotations

from itertools import product

import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import f1_score
from sklearn.preprocessing import StandardScaler

from .signatures import SCALE_FREE_FEATURES
from .training_data import house_folds

FEATURE_SETS = {
    "pq": ["p_w", "q_var"],
    "scale_free": SCALE_FREE_FEATURES,
    "scale_free_i1": SCALE_FREE_FEATURES + ["i1_rms_a"],
    "combined": SCALE_FREE_FEATURES + ["i1_rms_a", "p_w", "q_var"],
}
GRIDS = {
    "majority": [{}],
    "knn": [dict(k=k, distance_votes=d, balance=b) for k, d, b in product((1, 3, 5, 9), (False, True), (False, True))],
    "rf": [dict(min_samples_leaf=m, max_features=f, balance=b) for m, f, b in product((1, 4), ("sqrt", 0.5), (False, True))],
}
INNER_FOLDS, INNER_SEED = 4, 1
TREES, TUNING_TREES = 300, 50


def design_matrix(rows: pd.DataFrame, feature_set: str) -> np.ndarray:
    """Features as model inputs; current and power sizes are used on a (signed) log scale."""
    x = rows[FEATURE_SETS[feature_set]].astype(float).copy()
    for name in x.columns.intersection(["p_w", "q_var"]):
        x[name] = np.sign(x[name]) * np.log10(1 + x[name].abs())
    if "i1_rms_a" in x:
        x["i1_rms_a"] = np.log10(x["i1_rms_a"])
    if not np.isfinite(x.to_numpy()).all():
        raise ValueError("unusable signatures must be removed before modelling")
    return x.to_numpy()


def unit_weights(rows: pd.DataFrame, balance: bool = False) -> np.ndarray:
    """Row weights that sum to 1 per unit; with balance, every category also gets the same total."""
    weights = 1 / rows.groupby("inferred_unit_id")["inferred_unit_id"].transform("size").to_numpy(dtype=float)
    if balance:
        units = rows.groupby("category")["inferred_unit_id"].transform("nunique").to_numpy()
        weights = weights * rows["inferred_unit_id"].nunique() / (rows["category"].nunique() * units)
    return weights


class CategoryModel:
    """A fitted classifier; classes are the sorted categories of the training rows."""

    def __init__(self, kind: str, feature_set: str, params: dict, rows: pd.DataFrame, seed: int = 0, trees: int = TREES):
        self.kind, self.feature_set, self.params = kind, feature_set, params
        self.classes = np.array(sorted(rows["category"].unique()))
        units = rows.drop_duplicates("inferred_unit_id")["category"].value_counts()
        self.units_per_class = units.reindex(self.classes).to_numpy()
        if kind == "majority":
            return
        x, code = design_matrix(rows, feature_set), np.searchsorted(self.classes, rows["category"])
        if kind == "knn":
            self.scaler = StandardScaler().fit(x, sample_weight=unit_weights(rows))
            order = np.argsort(rows["inferred_unit_id"].to_numpy(), kind="stable")
            self.x = self.scaler.transform(x)[order]
            _, self.unit_start = np.unique(rows["inferred_unit_id"].to_numpy()[order], return_index=True)
            self.unit_class = code[order][self.unit_start]
        elif kind == "rf":
            self.forest = RandomForestClassifier(trees, min_samples_leaf=params["min_samples_leaf"],
                                                 max_features=params["max_features"], random_state=seed)
            self.forest.fit(x, code, sample_weight=unit_weights(rows, params["balance"]))
        else:
            raise ValueError(f"unknown model kind {kind!r}")

    def predict_proba(self, rows: pd.DataFrame) -> np.ndarray:
        if self.kind == "majority":
            return np.tile(np.eye(len(self.classes))[self.units_per_class.argmax()], (len(rows), 1))
        x = design_matrix(rows, self.feature_set)
        return self.forest.predict_proba(x) if self.kind == "rf" else self._votes(self.scaler.transform(x))

    def unit_distances(self, x: np.ndarray) -> np.ndarray:
        """Distance of each scaled row to the closest signature of every training unit (KNN only)."""
        squared = (x**2).sum(1)[:, None] + (self.x**2).sum(1) - 2 * x @ self.x.T
        return np.minimum.reduceat(np.sqrt(np.maximum(squared, 0)), self.unit_start, axis=1)

    def _votes(self, x: np.ndarray) -> np.ndarray:
        to_unit = self.unit_distances(x)
        nearest = np.argsort(to_unit, axis=1, kind="stable")[:, : self.params["k"]]
        classes = self.unit_class[nearest]
        vote = np.ones(nearest.shape)
        if self.params["distance_votes"]:
            vote = 1 / (np.take_along_axis(to_unit, nearest, axis=1) + 1e-6)
        if self.params["balance"]:
            vote = vote / self.units_per_class[classes]
        total = np.zeros((len(x), len(self.classes)))
        np.add.at(total, (np.arange(len(x))[:, None], classes), vote)
        return total / total.sum(axis=1, keepdims=True)

    def predict(self, rows: pd.DataFrame) -> np.ndarray:
        return self.classes[self.predict_proba(rows).argmax(axis=1)]


def multi_house_categories(rows: pd.DataFrame) -> list[str]:
    houses = rows.groupby("category")["house"].nunique()
    return sorted(houses.index[houses > 1])


def tune(kind: str, feature_set: str, rows: pd.DataFrame) -> dict:
    """Best parameters by pooled macro-F1 over inner house folds of the training rows.

    Categories found in a single house cannot be learned in these folds and do not count in the score.
    """
    if len(GRIDS[kind]) == 1:
        return GRIDS[kind][0]
    scored = multi_house_categories(rows)
    folds = house_folds(rows, INNER_FOLDS, INNER_SEED)
    scores = []
    for params in GRIDS[kind]:
        predicted = np.empty(len(rows), dtype=object)
        for train, test in folds:
            model = CategoryModel(kind, feature_set, params, rows.iloc[train], trees=TUNING_TREES)
            predicted[test] = model.predict(rows.iloc[test])
        scores.append(f1_score(rows["category"], predicted.astype(str), labels=scored, average="macro", zero_division=0))
    return GRIDS[kind][int(np.argmax(scores))]
