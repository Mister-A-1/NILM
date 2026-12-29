"""Evaluate phase2.disaggregate() against the ground-truth ON/OFF markers (command line).

Separation from the detector
----------------------------
For each recording the waveforms are loaded with phase2.dataset_loader (voltage, current and
sampling rate only) and disaggregate() is run with its Excel report written to a temporary
directory that is deleted afterwards. Only then are the markers read (ground_truth.load_markers,
Phase 1 reader). The detector's inputs and parameters are the same as in phase2.run.

Event sets
----------
- verified: rows with status "Verified";
- listed: every row of the Appliance Events sheet (Verified + Uncertain). Rejected candidates are
  not reported by the pipeline and are not evaluated.

Matching tolerance
------------------
+-N mains cycles, converted with the frequency measured by the detector from the zero crossings
(Input Summary "Estimated mains frequency"), not the nominal 60 Hz. The primary tolerance is 3
cycles: the detector timestamps the first cycle of a transition (1-cycle resolution), its
change-point uncertainty is +-2 cycles (VerifyConfig.jump_search_cycles) and a switch can fall
anywhere inside a cycle. 6 and 12 cycles are reported as a sensitivity check on marker timing.

Metrics (per recording and overall; for all recordings and for recordings without Phase 1
marker-quality flags): TP, FP, FN, precision, recall, F1, and the timing error |t_det - t_gt| of
the matches (median, 90th percentile, max) plus the signed median. Invalid markers (sample index
outside the recording) are excluded from TP/FN and counted in invalid_markers.csv.

Run (from the project root):
    PYTHONPATH=src .venv/Scripts/python.exe -m phase2_eval.evaluate --first 1878 --last 2452 --out DIR [--jobs 4]
Outputs in DIR: summary.csv, per_recording.csv, matches.csv, invalid_markers.csv, errors.csv.
The outputs are deterministic (sorted; no random elements).
"""

from __future__ import annotations

import argparse
import tempfile
import traceback
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

from phase2.dataset_loader import MASTER_PATH, load_aggregate_recording
from phase2.disaggregation import disaggregate
from phase2.events import VERIFIED
from phase2.report import EVENT_COLUMNS

from .ground_truth import load_markers, open_master
from .matching import match_events, prf

TOLERANCES_CYCLES = (3, 6, 12)
SETS = ("verified", "listed")


def run_detector(recording_id: int, master_path=MASTER_PATH) -> tuple[pd.DataFrame, float]:
    """(Appliance Events sheet, measured mains frequency) of one recording; the xlsx goes to a temp dir."""
    v, i, fs = load_aggregate_recording(recording_id, master_path)
    with tempfile.TemporaryDirectory(prefix="p2eval_") as tmp:
        result = disaggregate(v, i, fs, Path(tmp) / f"recording_{recording_id:04d}.xlsx", recording_id=recording_id)
    return result["events_sheet"], float(result["windowing"]["estimated_frequency_hz"])


def evaluate_recording(recording_id: int, master_path=MASTER_PATH, tolerances=TOLERANCES_CYCLES) -> dict:
    sheet, f_meas = run_detector(recording_id, master_path)  # detector first: it never sees the markers
    with open_master(master_path) as ds:
        markers, info = load_markers(ds, recording_id)
    det_t = sheet[EVENT_COLUMNS[1]].to_numpy(dtype=float)
    det_e = sheet[EVENT_COLUMNS[2]].tolist()
    status = sheet[EVENT_COLUMNS[6]].tolist()
    gt = markers[markers["valid"]].reset_index(drop=True)
    per_rec, matches = [], []
    for name in SETS:
        keep = [k for k in range(len(sheet)) if name == "listed" or status[k] == VERIFIED]
        for n_cyc in tolerances:
            pairs, fn_idx, fp_idx = match_events(gt["time_s"], gt["event"].tolist(), det_t[keep],
                                                 [det_e[k] for k in keep], n_cyc / f_meas)
            per_rec.append(dict(recording=recording_id, set=name, tol_cycles=n_cyc, f_meas_hz=round(f_meas, 4),
                                n_gt_valid=len(gt), n_gt_invalid=int((~markers["valid"]).sum()),
                                marker_flags=";".join(info["marker_flags"]), n_det=len(keep),
                                tp=len(pairs), fp=len(fp_idx), fn=len(fn_idx)))

            def det(k):
                r = sheet.iloc[keep[k]]
                return dict(det_time_s=r[EVENT_COLUMNS[1]], det_event=r[EVENT_COLUMNS[2]], det_dp_w=r[EVENT_COLUMNS[3]],
                            det_status=r[EVENT_COLUMNS[6]])

            def mk(g):
                r = gt.iloc[g]
                return dict(gt_time_s=round(float(r["time_s"]), 6), gt_event=r["event"], gt_appliance=int(r["appliance"]),
                            gt_label=r["label"])

            base = dict(recording=recording_id, set=name, tol_cycles=n_cyc, marker_flags=";".join(info["marker_flags"]))
            matches += [{**base, "kind": "TP", **mk(g), **det(d), "dt_ms": round(1000 * dt, 3)} for g, d, dt in pairs]
            matches += [{**base, "kind": "FN", **mk(g)} for g in fn_idx]
            matches += [{**base, "kind": "FP", **det(d)} for d in fp_idx]
    invalid = markers[~markers["valid"]].assign(marker_flags=";".join(info["marker_flags"]))
    return dict(per_recording=per_rec, matches=matches, invalid=invalid.to_dict("records"))


def _safe(recording_id, master_path, tolerances):
    try:
        return recording_id, evaluate_recording(recording_id, master_path, tolerances), None
    except Exception:  # recorded in errors.csv, never hidden
        return recording_id, None, traceback.format_exc()


def summarise(per_rec: pd.DataFrame, matches: pd.DataFrame) -> pd.DataFrame:
    rows = []
    subsets = {"all": per_rec, "no_marker_flags": per_rec[per_rec["marker_flags"].fillna("") == ""]}
    for sub, pr in subsets.items():
        recs = set(pr["recording"])
        for (name, n_cyc), g in pr.groupby(["set", "tol_cycles"], sort=True):
            tp, fp, fn = int(g.tp.sum()), int(g.fp.sum()), int(g.fn.sum())
            p, r, f = prf(tp, fp, fn)
            m = matches[(matches["set"] == name) & (matches["tol_cycles"] == n_cyc) & (matches["kind"] == "TP")
                        & matches["recording"].isin(recs)]
            adt = m["dt_ms"].abs()
            rows.append(dict(subset=sub, set=name, tol_cycles=n_cyc, n_recordings=g.recording.nunique(),
                             n_gt_valid=int(g.n_gt_valid.sum()), n_gt_invalid=int(g.n_gt_invalid.sum()), n_det=int(g.n_det.sum()),
                             tp=tp, fp=fp, fn=fn, precision=round(p, 4), recall=round(r, 4), f1=round(f, 4),
                             dt_abs_median_ms=round(float(adt.median()), 2) if len(adt) else np.nan,
                             dt_abs_p90_ms=round(float(adt.quantile(0.9)), 2) if len(adt) else np.nan,
                             dt_abs_max_ms=round(float(adt.max()), 2) if len(adt) else np.nan,
                             dt_signed_median_ms=round(float(m["dt_ms"].median()), 2) if len(adt) else np.nan))
    return pd.DataFrame(rows)


def run(first: int, last: int, out: Path, master_path=MASTER_PATH, tolerances=TOLERANCES_CYCLES, jobs: int = 1) -> pd.DataFrame:
    out.mkdir(parents=True, exist_ok=True)
    ids = list(range(first, last + 1))
    if jobs > 1:
        with ProcessPoolExecutor(max_workers=jobs) as ex:
            results = list(ex.map(_safe, ids, [master_path] * len(ids), [tolerances] * len(ids)))
    else:
        results = [_safe(k, master_path, tolerances) for k in ids]
    results.sort(key=lambda r: r[0])
    per_rec = pd.DataFrame([x for _, r, _ in results if r for x in r["per_recording"]])
    matches = pd.DataFrame([x for _, r, _ in results if r for x in r["matches"]])
    invalid = pd.DataFrame([x for _, r, _ in results if r for x in r["invalid"]],
                           columns=["recording", "appliance", "label", "event", "sample", "time_s", "valid", "flag",
                                    "marker_flags"])
    errors = pd.DataFrame([dict(recording=k, error=e) for k, _, e in results if e], columns=["recording", "error"])
    summary = summarise(per_rec, matches)
    per_rec.to_csv(out / "per_recording.csv", index=False)
    matches.to_csv(out / "matches.csv", index=False)
    invalid.to_csv(out / "invalid_markers.csv", index=False)
    errors.to_csv(out / "errors.csv", index=False)
    summary.to_csv(out / "summary.csv", index=False)
    return summary


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description="Evaluate phase2 events against ground-truth markers.")
    ap.add_argument("--first", type=int, default=1878)
    ap.add_argument("--last", type=int, default=2452)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--tolerances", type=int, nargs="+", default=list(TOLERANCES_CYCLES), help="in mains cycles")
    ap.add_argument("--master", type=Path, default=MASTER_PATH)
    ap.add_argument("--jobs", type=int, default=1)
    a = ap.parse_args(argv)
    summary = run(a.first, a.last, a.out, a.master, tuple(a.tolerances), a.jobs)
    with pd.option_context("display.width", 250, "display.max_columns", 30):
        print(summary.to_string(index=False))
    print(f"Outputs: {a.out}")


if __name__ == "__main__":
    main()
