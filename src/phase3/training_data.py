"""Training table of the submetered recordings, with inferred appliance units and leakage-safe folds.

Command line: python -m phase3.training_data [--jobs 6] [--output-dir reports/phase3]

Inferred units
--------------
PLAID gives no physical instance IDs, so a unit here is an inference, not dataset information:
1. A house is campaign year + location. house1 of 2013 and house1 of 2014 are different homes.
2. Two recordings belong to one unit if house, appliance type, brand, model and all ratings (wattage,
   current, voltage, year) are equal as stored. The operating mode (status) is not part of the rule.
3. Without brand, model and ratings (all of 2013), a unit is simply "this type in this house", so two
   similar appliances in one house are merged. unit_basis tells the two cases apart, and such a unit
   with more than MAX_USUAL_RECORDINGS recordings of one mode is marked for review. It is not split.
Folds are split by house, so a wrong merge or split inside a house cannot leak between train and test.
PLAID also holds identical waveforms under two houses; only the first copy is usable (exclude_duplicates).

Each recording gives two rows, early and late: two observations of one appliance, not two appliances.
"""

from __future__ import annotations

import argparse
import hashlib
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.model_selection import StratifiedGroupKFold

from nilm_data.loader import NILMDataset
from nilm_data.schema import recording_name
from phase2.dataset_loader import MASTER_PATH

from .signatures import FEATURES, submetered_signatures

SUBMETERED_RECORDINGS = range(1, 1877)
LAB = "CMU lab"
RESTRICTED = {"Blender": "only 2 recordings of one unit"}
RATINGS = {"appliance.brand": "brand", "appliance.model_number": "model", "appliance.wattage": "rated_wattage",
           "appliance.current": "rated_current", "appliance.voltage": "rated_voltage",
           "appliance.manufacture_year": "manufacture_year"}
UNIT_KEY = ["house", "category", *RATINGS.values()]
MAX_USUAL_RECORDINGS = 6  # the PLAID authors took three to six recordings per appliance and state
BY_TYPE, BY_METADATA = "house and type only", "house, type and metadata"
OK, WARNING, EXCLUDED = "ok", "warning", "excluded"
REPORTS_DIR = Path(__file__).resolve().parents[2] / "reports" / "phase3"


def recording_rows(recording_id: int, master_path=MASTER_PATH) -> list[dict]:
    """The early and late row of one submetered recording."""
    if recording_id not in SUBMETERED_RECORDINGS:
        raise ValueError(f"recording {recording_id} is not a submetered recording")
    with NILMDataset(master_path) as dataset:
        name = recording_name(recording_id)
        meta = dataset.metadata(name)
        if meta["source_subset"] != "submetered":
            raise ValueError(f"recording {recording_id} is not a submetered recording")
        voltage, current = dataset.waveforms(name)
    fs = meta["sampling_rate_hz"]
    onset, early, late = submetered_signatures(voltage, current, fs)
    campaign = meta["collection_time"][-4:]
    base = dict(recording_id=recording_id, category=meta["appliance.type"], campaign=campaign,
                house=f"{campaign}/{meta['location']}", **{column: meta[key] for key, column in RATINGS.items()},
                mode=meta["appliance.status"], switch_on_recorded=bool(onset),
                waveform=hashlib.sha256(voltage.tobytes() + current.tobytes()).hexdigest())
    rows = []
    for state, sig in (("early", early), ("late", late)):
        quality = (WARNING if sig.reasons else OK) if sig.usable else EXCLUDED
        after = sig.window[0] - onset if sig.window else np.nan
        rows.append(dict(base, state=state, cycles_after_onset=after, quality=quality, reason="; ".join(sig.reasons), **sig.features))
    return rows


def add_units(table: pd.DataFrame) -> pd.DataFrame:
    """Add inferred_unit_id (numbered by first recording) and unit_basis."""
    out = table.sort_values(["recording_id", "state"], kind="stable").reset_index(drop=True)
    keys = out[UNIT_KEY].drop_duplicates()
    number = keys.groupby(["house", "category"]).cumcount() + 1
    ids = keys["house"] + "/" + keys["category"] + "/" + number.astype(str)
    described = keys[list(RATINGS.values())].ne("").any(axis=1)
    keys = keys.assign(inferred_unit_id=ids, unit_basis=np.where(described, BY_METADATA, BY_TYPE))
    return out.merge(keys, on=UNIT_KEY, how="left", validate="many_to_one")


def exclude_duplicates(table: pd.DataFrame) -> pd.DataFrame:
    """Make every later copy of an identical waveform unusable, whatever its house or unit."""
    out = table.copy()
    first = out.groupby("waveform")["recording_id"].transform("min")
    copy = out["recording_id"] != first
    out.loc[copy, "quality"] = EXCLUDED
    out.loc[copy, "reason"] = "identical waveform to recording " + first[copy].astype(str)
    out.loc[copy, FEATURES] = np.nan
    return out


def build_table(recording_ids=SUBMETERED_RECORDINGS, jobs: int = 1) -> pd.DataFrame:
    with ProcessPoolExecutor(max_workers=jobs) as executor:
        rows = [row for pair in executor.map(recording_rows, recording_ids, chunksize=16) for row in pair]
    table = add_units(exclude_duplicates(pd.DataFrame(rows)))
    front = ["recording_id", "state", "category", "campaign", "house", "inferred_unit_id", "unit_basis", *RATINGS.values(),
             "mode", "switch_on_recorded", "cycles_after_onset", "quality", "reason", "waveform"]
    return table[front + FEATURES]


def load_table(path) -> pd.DataFrame:
    """Read a saved training table; metadata stays text exactly as stored, missing metadata stays ""."""
    table = pd.read_csv(path, dtype=str, keep_default_na=False)
    numbers = ["cycles_after_onset", *FEATURES]
    table[numbers] = table[numbers].replace("", "nan").astype(float)
    table["recording_id"] = table["recording_id"].astype(int)
    table["switch_on_recorded"] = table["switch_on_recorded"] == "True"
    return table


def training_rows(table: pd.DataFrame, model: str) -> pd.DataFrame:
    """Usable rows for model "A" (home recordings) or "B" (home and lab), without restricted categories."""
    if model not in ("A", "B"):
        raise ValueError(f"model must be 'A' or 'B', got {model!r}")
    keep = (table["quality"] != EXCLUDED) & ~table["category"].isin(list(RESTRICTED))
    if model == "A":
        keep &= ~table["house"].str.endswith("/" + LAB)
    return table[keep].reset_index(drop=True)


def check_no_leakage(train: pd.DataFrame, test: pd.DataFrame) -> None:
    for column in ("house", "inferred_unit_id", "recording_id", "waveform"):
        shared = set(train[column]) & set(test[column])
        if shared:
            raise ValueError(f"{column} in both train and test: {sorted(shared)[:3]}")


def house_folds(rows: pd.DataFrame, n_splits: int = 5, seed: int = 0) -> list[tuple[np.ndarray, np.ndarray]]:
    """[(train positions, test positions)] with every house on one side, balanced by category."""
    splitter = StratifiedGroupKFold(n_splits=n_splits, shuffle=True, random_state=seed)
    folds = list(splitter.split(rows, rows["category"], groups=rows["house"]))
    for train, test in folds:
        check_no_leakage(rows.iloc[train], rows.iloc[test])
    return folds


def unit_summary(table: pd.DataFrame) -> pd.DataFrame:
    """One row per inferred unit."""
    def summary(rows):
        usable = rows[rows["quality"] != EXCLUDED]
        return pd.Series(dict(
            recordings=rows["recording_id"].nunique(), first_recording=rows["recording_id"].min(),
            last_recording=rows["recording_id"].max(), modes=", ".join(sorted(set(rows["mode"]))),
            usable_early=int((usable["state"] == "early").sum()), usable_late=int((usable["state"] == "late").sum())))
    columns = ["inferred_unit_id", "unit_basis", *UNIT_KEY]
    units = table.groupby(columns, sort=False)[["recording_id", "mode", "quality", "state"]].apply(summary).reset_index()
    per_mode = table.groupby(["inferred_unit_id", "mode"])["recording_id"].nunique().groupby("inferred_unit_id").max()
    many = (units["unit_basis"] == BY_TYPE) & (units["inferred_unit_id"].map(per_mode) > MAX_USUAL_RECORDINGS)
    return units.assign(review=np.where(many, "possible merge: many recordings without metadata", ""))


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description="Build the Phase 3 training table.")
    parser.add_argument("--jobs", type=int, default=1)
    parser.add_argument("--output-dir", type=Path, default=REPORTS_DIR)
    args = parser.parse_args(argv)
    paths = [args.output_dir / name for name in ("training_table.csv", "inferred_units.csv")]
    for path in paths:
        if path.exists():
            raise FileExistsError(f"{path} exists; existing reports are never overwritten")
    table = build_table(jobs=args.jobs)
    args.output_dir.mkdir(parents=True, exist_ok=True)
    table.to_csv(paths[0], index=False)
    unit_summary(table).to_csv(paths[1], index=False)
    print(f"{table['recording_id'].nunique()} recordings, {len(table)} rows, {table['inferred_unit_id'].nunique()} inferred units, "
          f"{table['category'].nunique()} categories -> {args.output_dir}")


if __name__ == "__main__":
    main()
