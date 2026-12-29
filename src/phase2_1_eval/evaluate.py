"""Evaluate Phase 2.1 grouping against the PLAID markers: python -m phase2_1_eval.evaluate [--jobs 6]

All predictions are made first; only then are the markers read. The 41 pilot recordings, on which the
matching tolerances were chosen, are always excluded.

An event is identified by the marker it matches (phase2_eval.matching: one-to-one, same direction,
+-3 mains cycles). Each consecutive ON -> OFF in a group is a predicted pair:
- correct: both events match markers of one appliance, and the OFF is that appliance's next OFF;
- wrong: both match markers, but not so;
- unverifiable: at least one event matches no valid marker.
Precision is given over the verifiable pairs and, as a lower bound, over all pairs. Recall is correct
pairs over the true ON -> OFF pairs whose two switches were both detected; end-to-end recall is over all
valid true pairs, so it includes switches that the detector missed. Coverage is the share of
events assigned; it says nothing about correctness.
"""

from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor

import pandas as pd

from phase2.dataset_loader import AGGREGATE_FIRST, AGGREGATE_LAST, MASTER_PATH
from phase2_1.grouping import UNASSIGNED, group_events
from phase2_1.run import detect_events
from phase2_eval.ground_truth import load_markers, open_master
from phase2_eval.matching import match_events

PILOT_RECORDINGS = frozenset({1877, 1878, 2000, 2200, 2452} | set(range(1885, 2453, 16)))  # 41 recordings
EVALUATION_RECORDINGS = [r for r in range(AGGREGATE_FIRST, AGGREGATE_LAST + 1) if r not in PILOT_RECORDINGS]
TOLERANCE_CYCLES = 3


def predict(recording_id: int) -> tuple[int, pd.DataFrame, float]:
    found = detect_events(recording_id)
    return recording_id, group_events(found["events"]), found["mains_hz"]


def true_pairs(markers: pd.DataFrame) -> list[tuple[int, int]]:
    """(ON marker, OFF marker) rows of each appliance's consecutive ON -> OFF switches."""
    pairs = []
    for _, rows in markers.groupby("appliance"):
        order = rows.sort_values("time_s", kind="stable")
        ids, kinds = order.index.tolist(), order["event"].tolist()
        pairs += [(ids[k], ids[k + 1]) for k in range(len(ids) - 1) if kinds[k : k + 2] == ["ON", "OFF"]]
    return pairs


def score(grouped: pd.DataFrame, markers: pd.DataFrame, tol_s: float) -> tuple[dict, list[dict]]:
    """(counts of one recording, one row per detected true pair)."""
    gt = markers[markers["valid"]].reset_index(drop=True)
    matched, _, _ = match_events(gt["time_s"], gt["event"].tolist(), grouped["time_s"], grouped["event"].tolist(), tol_s)
    marker_of = {d: g for g, d, _ in matched}
    detected = {g for g, _, _ in matched}
    all_true = true_pairs(gt)
    truth = {p for p in all_true if set(p) <= detected}

    assigned = grouped[grouped["appliance_id"] != UNASSIGNED]
    correct, wrong, unverifiable = set(), 0, 0
    n_groups = mixed = 0
    for _, rows in assigned.groupby("appliance_id"):
        n_groups += 1
        mixed += len({gt["appliance"][marker_of[k]] for k in rows.index if k in marker_of}) > 1
        for a, b in zip(rows.index, rows.index[1:]):
            if (rows["event"][a], rows["event"][b]) != ("ON", "OFF"):
                continue
            if a not in marker_of or b not in marker_of:
                unverifiable += 1
            elif (marker_of[a], marker_of[b]) in truth:
                correct.add((marker_of[a], marker_of[b]))
            else:
                wrong += 1
    counts = dict(events=len(grouped), assigned=len(assigned), groups=n_groups, mixed_groups=mixed, correct=len(correct),
                  wrong=wrong, unverifiable=unverifiable, true_pairs=len(truth), all_true_pairs=len(all_true),
                  larger_groups=int((assigned.groupby("appliance_id").size() > 2).sum()))
    return counts, [dict(label=gt["label"][p[0]], correct=p in correct) for p in truth]


def _ratio(a, b) -> str:
    return f"{a / b:.3f}" if b else "n/a"


def summarise(name: str, r: pd.DataFrame) -> None:
    t = r.drop(columns=["recording", "flagged"]).sum()
    print(f"\n{name}: {len(r)} recordings")
    print(f"  events {t.events}, assigned {t.assigned} (coverage {_ratio(t.assigned, t.events)}), "
          f"Unassigned {t.events - t.assigned} ({_ratio(t.events - t.assigned, t.events)}), groups {t.groups}")
    print(f"  predicted pairs: correct {t.correct}, wrong {t.wrong}, unverifiable {t.unverifiable}; "
          f"groups mixing appliances {t.mixed_groups}")
    print(f"  pair precision {_ratio(t.correct, t.correct + t.wrong)} (verifiable), "
          f"{_ratio(t.correct, t.correct + t.wrong + t.unverifiable)} (all pairs, lower bound)")
    print(f"  pair recall {_ratio(t.correct, t.true_pairs)} ({t.correct} of {t.true_pairs} detected true pairs); "
          f"end-to-end {_ratio(t.correct, t.all_true_pairs)} (of {t.all_true_pairs} valid true pairs)")
    print(f"  groups with more than one ON/OFF pair or a joined event: {t.larger_groups} of {t.groups}")


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description="Evaluate the grouping on the non-pilot recordings.")
    parser.add_argument("--jobs", type=int, default=1)
    args = parser.parse_args(argv)
    with ProcessPoolExecutor(max_workers=args.jobs) as executor:
        predictions = list(executor.map(predict, EVALUATION_RECORDINGS, chunksize=8))

    rows, pairs = [], []
    with open_master(MASTER_PATH) as dataset:
        for recording_id, grouped, mains_hz in predictions:
            markers, info = load_markers(dataset, recording_id)
            counts, true = score(grouped, markers, TOLERANCE_CYCLES / mains_hz)
            flagged = bool(info["marker_flags"])
            rows.append(dict(recording=recording_id, flagged=flagged, **counts))
            pairs += [dict(flagged=flagged, **p) for p in true]
    table, pairs = pd.DataFrame(rows), pd.DataFrame(pairs)
    print(f"Excluded pilot recordings: {len(PILOT_RECORDINGS)}")
    summarise("All evaluation recordings", table)
    summarise("Without Phase 1 marker flags", table[~table["flagged"]])
    by_label = pairs[~pairs["flagged"]].groupby("label")["correct"].agg(detected_true_pairs="size", grouped="sum")
    by_label["recall"] = (by_label["grouped"] / by_label["detected_true_pairs"]).round(3)
    print("\nPair recall by appliance type (without marker flags; types are read for evaluation only)")
    print(by_label.sort_values("detected_true_pairs", ascending=False).to_string())
    bad = table[(table["wrong"] > 0) | (table["mixed_groups"] > 0)]
    print("\nRecordings with a wrong pair or mixed group:", bad["recording"].tolist())


if __name__ == "__main__":
    main()
