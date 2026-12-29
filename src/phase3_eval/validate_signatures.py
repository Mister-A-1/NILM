"""Compare aggregate event signatures with submetered ones: python -m phase3_eval.validate_signatures [--jobs 6]

Uses the 41 pilot recordings only. Signatures are extracted first; the markers then tell which lab appliance
each event belongs to. The reference is the mean waveform of the 2017 lab submetered recordings of that
appliance, which is the same physical unit. No classifier is involved.
"""

from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pandas as pd

from nilm_data.schema import recording_name
from phase2.dataset_loader import MASTER_PATH, load_aggregate_recording
from phase2_1.grouping import UNASSIGNED, group_events
from phase2_1.run import detect_events
from phase2_1_eval.evaluate import PILOT_RECORDINGS, TOLERANCE_CYCLES
from phase2_eval.ground_truth import load_markers, open_master
from phase2_eval.matching import match_events
from phase3.signatures import SCALE_FREE_FEATURES, cycle_phasors, event_signatures, similarity, submetered_signature

LAB_RECORDINGS = range(1745, 1877)
AGGREGATE_NAMES = {"Iron solder": "Soldering Iron"}  # aggregate label -> submetered label


def lab_signature(recording_id: int) -> dict:
    with open_master(MASTER_PATH) as dataset:
        name = recording_name(recording_id)
        meta, (voltage, current) = dataset.metadata(name), dataset.waveforms(name)
    if meta["location"] != "CMU lab":
        raise ValueError(f"recording {recording_id} is not a lab recording")
    label = "Fridge defroster" if meta["appliance.status"] == "off-defroster" else meta["appliance.type"]
    return dict(recording=recording_id, label=label, signature=submetered_signature(voltage, current, meta["sampling_rate_hz"]))


def pilot_signatures(recording_id: int) -> list[dict]:
    if recording_id not in PILOT_RECORDINGS:
        raise ValueError(f"recording {recording_id} is not a pilot recording")
    found = detect_events(recording_id)
    events = group_events(found["events"])
    voltage, current, fs = load_aggregate_recording(recording_id)
    signatures = event_signatures(voltage, current, fs, events)
    raw_cycles = cycle_phasors(voltage, current, fs)

    with open_master(MASTER_PATH) as dataset:
        markers, _ = load_markers(dataset, recording_id)
    markers = markers[markers["valid"]].reset_index(drop=True)
    matched, _, _ = match_events(markers["time_s"], markers["event"].tolist(), events["time_s"], events["event"].tolist(),
                                 TOLERANCE_CYCLES / found["mains_hz"])
    label = {d: AGGREGATE_NAMES.get(markers["label"][g], markers["label"][g]) for g, d, _ in matched}
    return [dict(recording=recording_id, time_s=e.time_s, event=e.event, dp_w=e.dp_w, dq_var=e.dq_var, app=e.appliance_id,
                 label=label.get(k), signature=signatures[k], irregular_cycles=int(np.isnan(raw_cycles.voltage[:, 1]).sum()))
            for k, e in enumerate(events.itertuples())]


def references(lab: pd.DataFrame) -> dict[str, np.ndarray]:
    """Mean size-normalised current phasors per lab appliance (usable signatures only)."""
    usable = lab[[s.usable for s in lab["signature"]]]
    return {label: np.mean([s.current / np.linalg.norm(s.current[1:]) for s in rows["signature"]], axis=0)
            for label, rows in usable.groupby("label")}


def shape_error(a: np.ndarray, b: np.ndarray) -> float:
    """RMS difference of two size-normalised waveforms, relative to their RMS (0 = same shape)."""
    return float(np.sqrt(max(0.0, 2 * (1 - similarity(a, b)))))


def compare(pilot: pd.DataFrame, lab: pd.DataFrame) -> pd.DataFrame:
    """One row per usable, matched event: waveform shape error and feature differences to its reference."""
    refs = references(lab)
    lab_features = pd.DataFrame([dict(label=r.label, **r.signature.features) for r in lab.itertuples() if r.signature.usable])
    lab_median = lab_features.groupby("label").median()
    rows = []
    for r in pilot.itertuples():
        if r.label not in refs or not r.signature.usable:
            continue
        f, ref = r.signature.features, lab_median.loc[r.label]
        turn = complex(f["cos_phi1"], f["sin_phi1"]) * complex(ref["cos_phi1"], -ref["sin_phi1"])
        rows.append(dict(recording=r.recording, time_s=r.time_s, label=r.label, event=r.event, warned=bool(r.signature.reasons),
                         grouped=r.app != UNASSIGNED, shape_error=shape_error(r.signature.current, refs[r.label]),
                         phase_diff_deg=np.degrees(np.angle(turn)), current_ratio=f["i1_rms_a"] / ref["i1_rms_a"],
                         **{f"d_{n}": f[n] - ref[n] for n in SCALE_FREE_FEATURES}))
    return pd.DataFrame(rows)


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description="Compare pilot event signatures with lab submetered signatures.")
    parser.add_argument("--jobs", type=int, default=1)
    args = parser.parse_args(argv)
    with ProcessPoolExecutor(max_workers=args.jobs) as executor:
        lab = pd.DataFrame(executor.map(lab_signature, LAB_RECORDINGS, chunksize=8))
        pilot = pd.DataFrame([r for rows in executor.map(pilot_signatures, sorted(PILOT_RECORDINGS)) for r in rows])
    pd.set_option("display.width", 200, "display.max_columns", 30, "display.max_rows", 200)

    for name, table in (("Lab submetered", lab), ("Pilot events", pilot)):
        usable = [s.usable for s in table["signature"]]
        warned = [s.usable and bool(s.reasons) for s in table["signature"]]
        print(f"\n{name}: {len(table)}, usable {sum(usable)} (with warnings {sum(warned)})")
        print(table["signature"].map(lambda s: ("" if s.usable else "UNUSABLE ") + ("; ".join(s.reasons) or "ok"))
              .groupby(table["label"].fillna("(no marker)")).value_counts().to_string())
    print("\nIrregular voltage cycles in pilot recordings:", pilot.drop_duplicates("recording")["irregular_cycles"].sum())

    ok = pilot[[s.usable for s in pilot["signature"]]]
    sign = ok["event"].map({"ON": 1, "OFF": -1})
    for column, feature in (("dp_w", "p_w"), ("dq_var", "q_var")):
        error = pd.Series([s.features[feature] for s in ok["signature"]], index=ok.index) - sign * ok[column]
        print(f"{feature} minus Phase 2 {column}: median {error.median():.2f}, 90% within {error.abs().quantile(0.9):.2f}")

    table = compare(pilot, lab)
    print(f"\nMatched, usable events with a lab reference: {len(table)}")
    shown = ["shape_error", "phase_diff_deg", "current_ratio", "d_power_factor", "d_thd", "d_crest_factor", "d_h3_ratio"]
    for columns in (["label", "event"], ["warned"], ["grouped"]):
        print(table.groupby(columns)[shown].median().round(3).join(
            table.groupby(columns)["shape_error"].agg(n="size", worst="max").round(3)).to_string())
    print("\nEvents with a shape error above 0.10")
    print(table[table["shape_error"] > 0.10][["recording", "time_s", "label", "event", "warned", "shape_error", "phase_diff_deg",
                                             "current_ratio"]].round(3).to_string(index=False))
    refs = references(lab)
    print("\nShape error between the lab references")
    print(pd.DataFrame({a: {b: shape_error(refs[a], refs[b]) for b in refs} for a in refs}).round(2).to_string())


if __name__ == "__main__":
    main()
