"""False acceptance and false rejection of the Unknown rule, on submetered recordings only.

python -m phase3_eval.evaluate_unknown --output-dir reports/phase3/checkpoint4 [--jobs 9]

Every run tunes and calibrates on its own training rows and never sees the withheld category there.
- known: nothing withheld, houses held out. Gives the false rejection rate, over rows with known = True only: a
  category of a single house (Model B) is unseen when that house is held out.
- withheld: one category withheld, houses held out. Its signatures in the test houses must be rejected.
- lab (Model B): one category withheld, all other rows kept, including the other lab units; tested on the lab
  unit of the category. The unit is unseen but its house is not.
- external: the complete model, tested on submetered categories that it does not have. For Model B this is Blender,
  whose house (the lab) is in the training rows; the unit is not.

These runs test the rejection of unseen categories, not the recognition of unseen units.
Rejection score: highest probability. The margin between the two highest probabilities and the distance to the
nearest unit are compared at the same budget; they would replace it only if clearly better for Model A: a lower
mean false acceptance over the withheld categories at the 10 % budget, with a paired house-bootstrap interval
that excludes zero.
"""

from __future__ import annotations

import argparse
import warnings
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from pathlib import Path

import numpy as np
import pandas as pd

from phase3.models import INNER_FOLDS, INNER_SEED, CategoryModel, design_matrix, multi_house_categories, tune, unit_weights
from phase3.training_data import EXCLUDED, LAB, check_no_leakage, house_folds, load_table, training_rows
from phase3.unknown import MODELS, TABLE_PATH, threshold_for

from .cross_validate import IDENTITY

BUDGETS = (0.05, 0.10, 0.20)
SCORES = ("probability", "margin", "distance")
KNN = dict(k=1, distance_votes=False, balance=False)


def predict_with_scores(kind, features, params, train_rows, test_rows) -> pd.DataFrame:
    """Predicted category and the three rejection scores (higher = more like a known category)."""
    model = CategoryModel(kind, features, params, train_rows)
    proba = model.predict_proba(test_rows)
    top = np.sort(proba, axis=1)
    near = CategoryModel("knn", features, KNN, train_rows)
    distance = near.unit_distances(near.scaler.transform(design_matrix(test_rows, features))).min(axis=1)
    out = pd.DataFrame(dict(predicted=model.classes[proba.argmax(axis=1)], probability=top[:, -1], margin=top[:, -1] - top[:, -2],
                            distance=-distance), index=test_rows.index)
    return pd.concat([out, pd.DataFrame(proba, columns=model.classes, index=test_rows.index).add_prefix("p:")], axis=1)


def thresholds(kind, features, params, rows) -> dict:
    parts = [predict_with_scores(kind, features, params, rows.iloc[train], rows.iloc[test])
             for train, test in house_folds(rows, INNER_FOLDS, INNER_SEED)]
    held_out = pd.concat(parts).sort_index()
    known = rows["category"].isin(multi_house_categories(rows))
    weights = unit_weights(rows[known])
    return {f"t:{s}:{b}": threshold_for(held_out.loc[known, s].to_numpy(), weights, b) for s in SCORES for b in BUDGETS}


def split(task: dict, table: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    rows, withheld = training_rows(table, task["model"]), task["withheld"]
    in_lab = rows["house"].str.endswith("/" + LAB)
    if task["test"] == "external":
        usable = table[table["quality"] != EXCLUDED].reset_index(drop=True)
        return rows, usable[~usable["category"].isin(rows["category"])]
    if task["test"] == "lab":
        train_rows, test_rows = rows[rows["category"] != withheld], rows[(rows["category"] == withheld) & in_lab]
        if set(train_rows["inferred_unit_id"]) & set(test_rows["inferred_unit_id"]):
            raise ValueError("a unit is in both training and test")
        return train_rows, test_rows
    train, test = house_folds(rows, seed=0)[task["fold"]]
    check_no_leakage(rows.iloc[train], rows.iloc[test])
    train_rows, test_rows = rows.iloc[train], rows.iloc[test]
    if withheld:
        train_rows, test_rows = train_rows[train_rows["category"] != withheld], test_rows[test_rows["category"] == withheld]
    return train_rows, test_rows


def run(task: dict, table: pd.DataFrame) -> pd.DataFrame:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UserWarning)  # categories with fewer rows than folds (Model B)
        train_rows, test_rows = split(task, table)
        if test_rows.empty:
            return pd.DataFrame()
        train_rows = train_rows.reset_index(drop=True)
        kind, features = MODELS[task["model"]]
        params = tune(kind, features, train_rows)
        limits = thresholds(kind, features, params, train_rows)
    result = predict_with_scores(kind, features, params, train_rows, test_rows)
    known = test_rows["category"].isin(train_rows["category"])
    return pd.concat([test_rows[IDENTITY].assign(**task, known=known), result], axis=1).assign(**limits)


def experiments(table: pd.DataFrame) -> list[dict]:
    tasks = []
    for model in MODELS:
        rows = training_rows(table, model)
        tasks += [dict(model=model, test="known", withheld="", fold=f) for f in range(5)]
        tasks += [dict(model=model, test="withheld", withheld=c, fold=f) for c in sorted(rows["category"].unique()) for f in range(5)]
        tasks.append(dict(model=model, test="external", withheld="", fold=0))
        if model == "B":
            in_lab = rows["house"].str.endswith("/" + LAB)
            tasks += [dict(model=model, test="lab", withheld=c, fold=0) for c in sorted(rows.loc[in_lab, "category"].unique())]
    return tasks


def fuse(predictions: pd.DataFrame) -> pd.DataFrame:
    """The frozen rule for several signatures: one row per recording, with the mean probabilities."""
    keys = ["model", "test", "withheld", "fold", "recording_id"]
    columns = sorted(c for c in predictions if c.startswith("p:"))  # ties are broken as in unknown.decide
    out = predictions.drop_duplicates(keys).set_index(keys)
    mean = predictions.groupby(keys)[columns].mean().loc[out.index]
    out["predicted"] = [c[2:] for c in mean.fillna(-1).idxmax(axis=1)]
    out["probability"] = mean.max(axis=1)
    return out.reset_index()


def rejected(predictions: pd.DataFrame, score: str = "probability", budget: float = 0.10) -> pd.Series:
    return predictions[score] < predictions[f"t:{score}:{budget}"]


def rates(predictions: pd.DataFrame, by: list[str], score: str = "probability", budget: float = 0.10) -> pd.DataFrame:
    """Rejection of signatures; correct and wrong are shares of all signatures that were accepted with that outcome."""
    p = predictions.assign(rejected=rejected(predictions, score, budget), hit=predictions["category"] == predictions["predicted"])
    p["correct"], p["wrong"] = ~p["rejected"] & p["hit"], ~p["rejected"] & ~p["hit"]
    def summary(g):
        accepted = g[~g["rejected"]]
        return pd.Series(dict(units=g["inferred_unit_id"].nunique(), signatures=len(g), rejected=g["rejected"].mean(),
                              rejected_unit_weighted=np.average(g["rejected"], weights=unit_weights(g)),
                              correct=g["correct"].mean(), wrong=g["wrong"].mean(),
                              accepted_as=", ".join(f"{k} {v}" for k, v in accepted["predicted"].value_counts().head(3).items())))
    return p.groupby(by)[["inferred_unit_id", "category", "predicted", "rejected", "correct", "wrong"]].apply(summary).reset_index()


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description="Evaluate the Unknown rule on submetered recordings.")
    parser.add_argument("--jobs", type=int, default=1)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args(argv)
    if args.output_dir.exists():
        raise FileExistsError(f"{args.output_dir} exists; existing reports are never overwritten")
    table = load_table(TABLE_PATH)
    with ProcessPoolExecutor(max_workers=args.jobs) as executor:
        predictions = pd.concat(executor.map(partial(run, table=table), experiments(table)), ignore_index=True)
    results = []
    for kind, part in (("signature", predictions), ("recording", fuse(predictions))):
        for score in SCORES if kind == "signature" else ("probability",):
            for budget in BUDGETS:
                results.append(rates(part, ["model", "test", "known", "category"], score, budget).assign(level=kind, score=score, budget=budget))
    args.output_dir.mkdir(parents=True)
    predictions.round(6).to_csv(args.output_dir / "predictions.csv", index=False)
    pd.concat(results).round(4).to_csv(args.output_dir / "rejection_rates.csv", index=False)
    print(f"{len(predictions)} predictions -> {args.output_dir}")


if __name__ == "__main__":
    main()
