"""Classify the matched events of the 41 pilot recordings: python -m phase3_eval.pilot_check --output FILE.csv [--jobs 6]

The aggregate recordings use the lab units. Model B was trained on submetered recordings of the same units (except
Laptop, whose lab recordings are unusable), so its result is known-appliance recognition. Model A never saw a lab
unit. "known" means that the category exists in the model. Labels are read only to score the predictions.
"""

from __future__ import annotations

import argparse
import warnings
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import pandas as pd

from phase2_1.grouping import UNASSIGNED
from phase2_1_eval.evaluate import PILOT_RECORDINGS
from phase3.models import FEATURE_SETS, CategoryModel, tune
from phase3.training_data import REPORTS_DIR, load_table, training_rows

from .validate_signatures import pilot_signatures

warnings.filterwarnings("ignore", category=UserWarning, module="sklearn")


def pilot_table(jobs: int) -> pd.DataFrame:
    """Usable pilot events that match a marker, with their features; "true" is the submetered category name."""
    with ProcessPoolExecutor(max_workers=jobs) as executor:
        events = [e for rows in executor.map(pilot_signatures, sorted(PILOT_RECORDINGS)) for e in rows]
    return pd.DataFrame([dict(recording=e["recording"], time_s=e["time_s"], event=e["event"], grouped=e["app"] != UNASSIGNED,
                              true="Fridge" if e["label"] == "Fridge defroster" else e["label"], **e["signature"].features)
                         for e in events if e["label"] is not None and e["signature"].usable])


def predict(task: tuple[str, str, str], table: pd.DataFrame, events: pd.DataFrame) -> pd.DataFrame:
    model_name, kind, features = task
    rows = training_rows(table, model_name)
    model = CategoryModel(kind, features, tune(kind, features, rows), rows)
    return events[["recording", "time_s", "event", "grouped", "true"]].assign(
        model=model_name, kind=kind, features=features, known=events["true"].isin(model.classes), predicted=model.predict(events))


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description="Classify the matched pilot events with Models A and B.")
    parser.add_argument("--jobs", type=int, default=1)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    if args.output.exists():
        raise FileExistsError(f"{args.output} exists; existing reports are never overwritten")
    table, events = load_table(REPORTS_DIR / "training_table.csv"), pilot_table(args.jobs)
    tasks = [(m, k, f) for m in "AB" for k in ("knn", "rf") for f in FEATURE_SETS]
    with ProcessPoolExecutor(max_workers=args.jobs) as executor:
        result = pd.concat(executor.map(predict, tasks, [table] * len(tasks), [events] * len(tasks)), ignore_index=True)
    result.to_csv(args.output, index=False)
    known = result[result["known"]].assign(correct=lambda r: r["true"] == r["predicted"])
    print(known.groupby(["model", "kind", "features"])["correct"].agg(events="size", accuracy="mean").round(3).to_string())


if __name__ == "__main__":
    main()
