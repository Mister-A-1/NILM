"""Test the group rule on submetered stand-in groups: no aggregate recording is read.

python -m phase3_eval.evaluate_group_rule --output-dir reports/phase3/checkpoint4b [--jobs 9] [--parameters frozen]

The runs are those of evaluate_unknown (known, withheld, lab, external), for Random Forest and KNN. Every run tunes
its parameters and calibrates its group thresholds on its own training rows, so its test houses (in lab and external
runs: its test units) had no influence on them. A stand-in group is the early + late pair of a recording (two
directions) or one signature (one direction). These are not Phase 2.1 groups and not a pipeline evaluation.

With --parameters frozen every run uses the parameters of group_settings.json instead of tuning. That describes the
frozen classifiers, but the parameters were chosen on all training rows, so it is not fully held out.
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

from phase3.group_identification import GROUP_SETTINGS_PATH, KINDS, ONE, TWO, UNCERTAIN, calibrate_groups, stand_in_weights, stand_ins
from phase3.models import CategoryModel, tune
from phase3.training_data import load_table
from phase3.unknown import MODELS, TABLE_PATH, UNKNOWN

from .evaluate_unknown import experiments, split

OUTCOMES = ["correct", "wrong", "unknown", "uncertain"]


def run(task: dict, table: pd.DataFrame, frozen: dict | None = None) -> pd.DataFrame:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UserWarning)  # categories with fewer rows than folds (Model B)
        train_rows, test_rows = split(task, table)
        if test_rows.empty:
            return pd.DataFrame()
        train_rows, features = train_rows.reset_index(drop=True), MODELS[task["model"]][1]
        params = frozen[task["model"]][task["kind"]]["params"] if frozen else tune(task["kind"], features, train_rows)
        limits = {c: r["threshold"] for c, r in calibrate_groups(task["kind"], features, params, train_rows).items()}
    model = CategoryModel(task["kind"], features, params, train_rows)
    groups = stand_ins(test_rows, model.predict_proba(test_rows), model.classes, limits)
    return groups.assign(**task, known=groups["category"].isin(model.classes))


def add_outcomes(groups: pd.DataFrame) -> pd.DataFrame:
    decision = groups["decision"]
    out = groups.assign(unknown=decision == UNKNOWN, uncertain=decision == UNCERTAIN, correct=decision == groups["category"])
    return out.assign(wrong=~(out["unknown"] | out["uncertain"] | out["correct"]))


def rates(groups: pd.DataFrame, by: list[str]) -> pd.DataFrame:
    """Shares of the four outcomes, plain and unit-weighted, and the categories given to accepted groups."""
    def summary(g):
        weights, accepted = stand_in_weights(g), g[g["correct"] | g["wrong"]]
        return pd.Series(dict(units=g["inferred_unit_id"].nunique(), groups=len(g), **{o: g[o].mean() for o in OUTCOMES},
                              **{f"{o}_unit_weighted": np.average(g[o], weights=weights) for o in OUTCOMES},
                              accepted_as=", ".join(f"{k} {v}" for k, v in accepted["decision"].value_counts().head(3).items())))
    groups = add_outcomes(groups)
    return groups.groupby(by)[["inferred_unit_id", "recording_id", "category", "decision", *OUTCOMES]].apply(summary).reset_index()


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description="Evaluate the group rule on submetered stand-in groups.")
    parser.add_argument("--jobs", type=int, default=1)
    parser.add_argument("--parameters", choices=("tuned", "frozen"), default="tuned")
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args(argv)
    if args.output_dir.exists():
        raise FileExistsError(f"{args.output_dir} exists; existing reports are never overwritten")
    table = load_table(TABLE_PATH)
    frozen = json.loads(GROUP_SETTINGS_PATH.read_text(encoding="utf-8"))["models"] if args.parameters == "frozen" else None
    tasks = [dict(task, kind=kind) for kind in KINDS for task in experiments(table)]
    with ProcessPoolExecutor(max_workers=args.jobs) as executor:
        groups = pd.concat(executor.map(partial(run, table=table, frozen=frozen), tasks), ignore_index=True)
    args.output_dir.mkdir(parents=True)
    groups.to_csv(args.output_dir / "stand_in_decisions.csv", index=False)
    result = rates(groups, ["model", "kind", "test", "known", "configuration", "category"])
    result.round(4).to_csv(args.output_dir / "stand_in_rates.csv", index=False)
    print(f"{len(groups)} stand-in groups ({(groups['configuration'] == TWO).sum()} {TWO}, {(groups['configuration'] == ONE).sum()} {ONE}) -> {args.output_dir}")


if __name__ == "__main__":
    main()
