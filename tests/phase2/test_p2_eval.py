"""Tests of the ground-truth evaluation package (src/phase2_eval) and of its separation from the detector."""

import builtins
import math
import re
from pathlib import Path

import h5py
import numpy as np
import pandas as pd
import pytest

import phase2
import phase2_eval
from phase2.dataset_loader import MASTER_PATH
from phase2_eval import evaluate
from phase2_eval.ground_truth import load_markers, open_master
from phase2_eval.matching import match_events, prf

needs_master = pytest.mark.skipif(not MASTER_PATH.exists(), reason="master dataset not present")


# ---------- matching ----------

def test_match_requires_same_direction_and_tolerance():
    pairs, fn, fp = match_events([1.0, 2.0], ["ON", "OFF"], [1.01, 2.0, 3.0], ["ON", "ON", "OFF"], 0.05)
    assert pairs == [(0, 0, pytest.approx(0.01))]
    assert fn == [1] and fp == [1, 2]  # the ON at 2.0 s does not match the OFF marker


def test_match_is_one_to_one_and_closest_first():
    # two detections near one marker: only the closer matches, the other is a false positive
    pairs, fn, fp = match_events([1.0], ["ON"], [0.97, 1.01], ["ON", "ON"], 0.05)
    assert [(g, d) for g, d, _ in pairs] == [(0, 1)] and fp == [0] and fn == []
    # two markers, one detection between them: matched once
    pairs, fn, fp = match_events([1.0, 1.04], ["ON", "ON"], [1.03], ["ON"], 0.05)
    assert [(g, d) for g, d, _ in pairs] == [(1, 0)] and fn == [0] and fp == []


def test_match_boundary_and_empty_inputs():
    assert match_events([1.0], ["ON"], [1.25], ["ON"], 0.25)[0] != []  # |dt| == tol matches (exact binary values)
    assert match_events([1.0], ["ON"], [1.2501], ["ON"], 0.25)[0] == []
    assert match_events([], [], [], [], 0.05) == ([], [], [])
    assert match_events([1.0], ["OFF"], [], [], 0.05) == ([], [0], [])


def test_prf_values():
    p, r, f = prf(8, 2, 2)
    assert (p, r) == (0.8, 0.8) and f == pytest.approx(0.8)
    assert prf(0, 0, 3)[1] == 0.0 and math.isnan(prf(0, 0, 3)[0])
    assert prf(0, 2, 3)[2] == 0.0


# ---------- separation from the detector ----------

def test_detector_package_does_not_import_the_evaluation():
    pattern = re.compile(r"^\s*(from|import)\s+(phase2_eval|\.?ground_truth|nilm_data\.loader)\b", re.M)
    for path in Path(phase2.__file__).parent.glob("*.py"):
        text = path.read_text(encoding="utf-8")
        assert not pattern.search(text), path.name
        assert "NILMDataset" not in text, path.name  # the Phase 1 reader (with markers) is not used by the detector


def test_evaluation_reads_markers_only_through_the_phase1_reader():
    src = Path(phase2_eval.__file__).parent
    gt = (src / "ground_truth.py").read_text(encoding="utf-8")
    assert "from nilm_data.loader import NILMDataset" in gt and "h5py" not in gt
    ev = (src / "evaluate.py").read_text(encoding="utf-8")
    assert "h5py" not in ev and ".appliances(" not in ev  # markers only via ground_truth.load_markers


@needs_master
def test_detector_runs_with_ground_truth_readers_blocked(monkeypatch, tmp_path):
    """run_detector reads the waveforms first; afterwards every reader is blocked, and disaggregate()
    (which the evaluation calls with the arrays only) must still produce the same events."""
    from phase2.dataset_loader import load_aggregate_recording
    from phase2.disaggregation import disaggregate

    v, i, fs = load_aggregate_recording(1878)
    ref = evaluate.run_detector(1878)[0]

    root = Path(phase2.__file__).resolve().parents[2]
    reads = []

    def blocked(*a, **k):
        raise AssertionError("HDF5 file opened during disaggregate()")

    real_open = builtins.open

    def guarded_open(file, mode="r", *a, **k):
        path = Path(str(file)).resolve() if isinstance(file, (str, Path)) else None
        if path is not None and "r" in mode:
            reads.append(path)
            if root in path.parents or path.suffix.lower() in (".h5", ".hdf5", ".csv", ".json", ".mat"):
                raise AssertionError(f"project / data file read during disaggregate(): {path}")
        return real_open(file, mode, *a, **k)

    monkeypatch.setattr(h5py, "File", blocked)
    monkeypatch.setattr(builtins, "open", guarded_open)
    sheet = disaggregate(v, i, fs, tmp_path / "r.xlsx", recording_id=1878)["events_sheet"]
    monkeypatch.undo()
    pd.testing.assert_frame_equal(sheet, ref)
    assert all(root not in p.parents for p in reads)  # only openpyxl's own temporary files were read


# ---------- ground truth ----------

@needs_master
def test_markers_of_1878_are_sample_indices_converted_with_the_sampling_rate():
    with open_master(MASTER_PATH) as ds:
        m, info = load_markers(ds, 1878)
    assert info["sampling_rate_hz"] == 30000.0 and info["n_samples"] == 300000
    assert len(m) == 4 and m["valid"].all()
    assert np.allclose(m["time_s"], m["sample"] / 30000.0)
    assert sorted(m["event"]) == ["OFF", "OFF", "ON", "ON"]
    assert list(m["time_s"]) == sorted(m["time_s"])


@needs_master
def test_out_of_range_markers_are_kept_and_flagged_not_repaired():
    with open_master(MASTER_PATH) as ds:
        m, info = load_markers(ds, 2234)  # Phase 1 flags on_off_index_out_of_range here
    bad = m[~m["valid"]]
    assert len(bad) >= 1 and (bad["sample"] >= info["n_samples"]).all()
    assert (bad["flag"] == "index_out_of_range").all()
    assert "on_off_index_out_of_range" in info["marker_flags"]


@needs_master
def test_evaluate_recording_counts(tmp_path):
    r = evaluate.evaluate_recording(1878, tolerances=(3,))
    pr = pd.DataFrame(r["per_recording"])
    for _, row in pr.iterrows():
        assert row.tp + row.fn == row.n_gt_valid and row.tp + row.fp == row.n_det
    listed = pr[pr.set == "listed"].iloc[0]
    verified = pr[pr.set == "verified"].iloc[0]
    assert verified.n_det <= listed.n_det and verified.tp <= listed.tp
    m = pd.DataFrame(r["matches"])
    tp = m[m.kind == "TP"]
    assert (tp.gt_event == tp.det_event).all()
    assert (tp.dt_ms.abs() <= 1000 * 3 / listed.f_meas_hz + 1e-6).all()


@needs_master
def test_cli_writes_deterministic_csvs(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    evaluate.main(["--first", "1878", "--last", "1879", "--out", str(a), "--tolerances", "3", "6"])
    evaluate.main(["--first", "1878", "--last", "1879", "--out", str(b), "--tolerances", "3", "6"])
    for name in ("summary.csv", "per_recording.csv", "matches.csv", "invalid_markers.csv", "errors.csv"):
        assert (a / name).read_bytes() == (b / name).read_bytes(), name
    s = pd.read_csv(a / "summary.csv")
    assert set(s["set"]) == {"verified", "listed"} and set(s["tol_cycles"]) == {3, 6}
    assert set(s["subset"]) == {"all", "no_marker_flags"}
    assert pd.read_csv(a / "errors.csv").empty
    assert not list(a.glob("*.xlsx"))  # the workbooks went to a temporary directory
