"""Nested, house-grouped cross-validation on the submetered recordings.

python -m phase3_eval.cross_validate --output-dir reports/phase3/checkpoint3 [--jobs 6]

All experiments of a model use the same rows and the same outer folds. Hyperparameters are tuned inside each
outer training part. Scores use the pooled out-of-fold predictions, never an average over folds.
"""

from __future__ import annotations

import argparse
import json
import warnings
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import confusion_matrix

from phase3.models import FEATURE_SETS, CategoryModel, tune, unit_weights
from phase3.training_data import REPORTS_DIR, check_no_leakage, house_folds, load_table, training_rows

FOLD_SEEDS = (0, 1, 2)  # seed 0 gives the reported results, the others only show the effect of the split
KINDS = ("knn", "rf")
BOOTSTRAP, BOOTSTRAP_SEED = 2000, 0
IDENTITY = ["recording_id", "state", "category", "campaign", "house", "inferred_unit_id"]


def run_fold(task: dict, table: pd.DataFrame) -> pd.DataFrame:
    """Out-of-fold predictions of one experiment for one split."""
    rows = training_rows(table, task["model"])
    if task["split"] == "campaign":
        test_mask = (rows["campaign"] == task["fold"]).to_numpy()
        train_rows, test_rows = rows[~test_mask], rows[test_mask]
    else:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", UserWarning)  # categories with fewer rows than folds (Model B)
            train, test = house_folds(rows, seed=task["split"])[task["fold"]]
        train_rows, test_rows = rows.iloc[train], rows.iloc[test]
    check_no_leakage(train_rows, test_rows)
    if task["train_state"] != "both":
        train_rows = train_rows[train_rows["state"] == task["train_state"]]
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UserWarning)
        params = tune(task["kind"], task["features"], train_rows)
    model = CategoryModel(task["kind"], task["features"], params, train_rows)
    proba = pd.DataFrame(model.predict_proba(test_rows), columns=model.classes, index=test_rows.index)
    out = test_rows[IDENTITY].assign(**{k: str(v) for k, v in task.items()}, params=json.dumps(params),
                                     predicted=model.classes[proba.to_numpy().argmax(axis=1)])
    return pd.concat([out, proba.add_prefix("p:")], axis=1)


def experiments(table: pd.DataFrame) -> list[dict]:
    def add(model, kind, features, split=0, train_state="both"):
        folds = ("2013", "2014") if split == "campaign" else range(5)
        return [dict(model=model, kind=kind, features=features, split=split, train_state=train_state, fold=f) for f in folds]

    tasks = add("A", "majority", "pq") + add("B", "majority", "pq")
    for kind in KINDS:
        for features in FEATURE_SETS:
            tasks += add("B", kind, features) + add("A", kind, features, "campaign")
            for seed in FOLD_SEEDS:
                tasks += add("A", kind, features, seed)
        for state in ("early", "late"):
            for features in ("scale_free", "scale_free_i1"):
                tasks += add("A", kind, features, train_state=state)
    return tasks


def scores(truth, predicted, labels, weights=None) -> dict:
    return scores_from_confusion(confusion_matrix(truth, predicted, labels=labels, sample_weight=weights))


def scores_from_confusion(c: np.ndarray) -> dict:
    """Categories without any true sample are left out of the macro averages."""
    true, found, hit = c.sum(axis=1), c.sum(axis=0), np.diag(c)
    f1 = 2 * hit / np.maximum(true + found, 1e-12)
    present = true > 0
    return dict(macro_f1=f1[present].mean(), weighted_f1=(f1 * true).sum() / true.sum(), accuracy=hit.sum() / true.sum(),
                balanced_accuracy=(hit[present] / true[present]).mean())


def house_resamples(houses: pd.Series) -> np.ndarray:
    """(resamples, houses) counts: how often each house, in sorted order, is drawn."""
    n = houses.nunique()
    return np.random.default_rng(BOOTSTRAP_SEED).multinomial(n, np.full(n, 1 / n), size=BOOTSTRAP)


def macro_f1_resamples(pred: pd.DataFrame, labels: list[str]) -> np.ndarray:
    """Macro-F1 for each house resample; the resamples are identical for experiments on the same rows."""
    per_house = np.array([confusion_matrix(g["category"], g["predicted"], labels=labels) for _, g in pred.groupby("house")])
    return np.array([scores_from_confusion(np.tensordot(n, per_house, axes=1))["macro_f1"] for n in house_resamples(pred["house"])])


def per_category(pred: pd.DataFrame, labels: list[str]) -> pd.DataFrame:
    c = confusion_matrix(pred["category"], pred["predicted"], labels=labels)
    hit, true, found = np.diag(c), c.sum(axis=1), c.sum(axis=0)
    counts = pred.groupby("category").agg(units=("inferred_unit_id", "nunique"), recordings=("recording_id", "nunique"))
    return counts.reindex(labels).assign(signatures=true, precision=hit / np.maximum(found, 1), recall=hit / np.maximum(true, 1),
                                         f1=2 * hit / np.maximum(true + found, 1)).rename_axis("category").reset_index()


def fuse(pred: pd.DataFrame) -> pd.DataFrame:
    """One prediction per recording that has both states: the category with the highest mean probability."""
    columns = [c for c in pred.columns if c.startswith("p:") and pred[c].notna().all()]
    both = pred[pred.groupby("recording_id")["state"].transform("nunique") == 2]
    mean = both.groupby("recording_id")[columns].mean()
    fused = both.drop_duplicates("recording_id").set_index("recording_id").loc[mean.index].reset_index()
    return fused.assign(predicted=np.array([c[2:] for c in columns])[mean.to_numpy().argmax(axis=1)], state="fused")


def summarise(predictions: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """(metrics of every experiment and test subset, per-category results of the same)."""
    keys = ["model", "kind", "features", "split", "train_state"]
    metrics, categories = [], []
    for key, pred in predictions.groupby(keys, sort=False):
        labels = sorted(pred["category"].unique())
        subsets = {"all": pred}
        if key[0] == "A" and key[3] == "0":
            both = pred[pred.groupby("recording_id")["state"].transform("nunique") == 2]
            subsets |= {"early": both[both["state"] == "early"], "late": both[both["state"] == "late"], "fused": fuse(pred),
                        "2013": pred[pred["campaign"] == "2013"], "2014": pred[pred["campaign"] == "2014"]}
        elif key[3] == "campaign":
            subsets = {f"tested on {f}": g for f, g in pred.groupby("fold")}
        elif key[0] == "B":
            houses = pred.groupby("category")["house"].nunique()
            subsets = {"11 home categories": pred[pred["category"].map(houses) > 1], "all 15 categories": pred}
        for name, part in subsets.items():
            row = dict(zip(keys, key), tested_on=name, signatures=len(part), units=part["inferred_unit_id"].nunique(),
                       **scores(part["category"], part["predicted"], labels),
                       unit_weighted_macro_f1=scores(part["category"], part["predicted"], labels, unit_weights(part))["macro_f1"])
            if key[3] == "0" and name in ("all", "11 home categories"):
                row["macro_f1_low"], row["macro_f1_high"] = np.percentile(macro_f1_resamples(part, labels), [2.5, 97.5])
            metrics.append(row)
            categories.append(per_category(part, labels).assign(**dict(zip(keys, key)), tested_on=name))
    order = [*keys, "tested_on", "category"]
    categories = pd.concat(categories)
    return pd.DataFrame(metrics), categories[order + [c for c in categories if c not in order]]


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description="Compare the classifiers by house-grouped cross-validation.")
    parser.add_argument("--jobs", type=int, default=1)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args(argv)
    if args.output_dir.exists():
        raise FileExistsError(f"{args.output_dir} exists; existing reports are never overwritten")
    table = load_table(REPORTS_DIR / "training_table.csv")
    tasks = experiments(table)
    with ProcessPoolExecutor(max_workers=args.jobs) as executor:
        predictions = pd.concat(executor.map(partial(run_fold, table=table), tasks), ignore_index=True)
    metrics, categories = summarise(predictions)
    args.output_dir.mkdir(parents=True)
    main_runs = predictions[(predictions["split"] == "0") & (predictions["train_state"] == "both")]
    main_runs.drop(columns=["split", "train_state"]).round(6).to_csv(args.output_dir / "oof_predictions.csv", index=False)
    metrics.round(4).to_csv(args.output_dir / "metrics.csv", index=False)
    categories.round(4).to_csv(args.output_dir / "per_category.csv", index=False)
    for (model, kind, features), pred in main_runs.groupby(["model", "kind", "features"]):
        labels = sorted(pred["category"].unique())
        matrix = pd.DataFrame(confusion_matrix(pred["category"], pred["predicted"], labels=labels), labels, labels)
        matrix.to_csv(args.output_dir / f"confusion_{model}_{kind}_{features}.csv", index_label="true \\ predicted")
    print(metrics[metrics["tested_on"].isin(["all", "11 home categories"]) & (metrics["split"] == "0")].round(3).to_string(index=False))


if __name__ == "__main__":
    main()
