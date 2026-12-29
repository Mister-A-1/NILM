"""Phase 2.1 workbook, runner and evaluation. The last tests use real recording 1877."""

import h5py
import openpyxl
import pandas as pd
import pytest

from nilm_data.loader import NILMDataset
from phase2.dataset_loader import MASTER_PATH
from phase2_1 import run
from phase2_1.grouping import group_events
from phase2_1.report import COLUMNS, SHEET, next_test_number, write_workbook
from phase2_1_eval.evaluate import EVALUATION_RECORDINGS, PILOT_RECORDINGS, score

needs_master = pytest.mark.skipif(not MASTER_PATH.exists(), reason="master dataset not available")


def table(*rows):
    return pd.DataFrame([dict(time_s=t, event="ON" if p > 0 else "OFF", dp_w=p, dq_var=0.1234567, dirms_a=p / 120,
                              status="Verified") for t, p in rows])


GROUPED = group_events(table((1.123456789, 100.123456789), (2.0, -99.0), (3.0, 700.0)))


def test_workbook_layout_and_exact_values(tmp_path):
    path = write_workbook(tmp_path, 1877, 10.0, 30000.0, GROUPED)
    assert path.name == "test_0001.xlsx"
    wb = openpyxl.load_workbook(path)
    assert wb.sheetnames == [SHEET]
    rows = list(wb[SHEET].iter_rows(values_only=True))
    assert dict(r[:2] for r in rows[:9]) == {
        "Test number": 1, "Recording ID": 1877, "Dataset": "PLAID", "Recording duration (s)": 10,
        "Sampling rate (Hz)": 30000, "Appliance groups": 1, "Total events": 3, "Assigned events": 2, "Unassigned events": 1}
    first = [r[0] for r in rows]
    app, rest = first.index("App1 (confidence: High)"), first.index("Unassigned")
    header = tuple(c[0] for c in COLUMNS)
    assert rows[app + 1] == rows[rest + 1] == header
    source = [c[1] for c in COLUMNS]
    assert rows[app + 2] == tuple(GROUPED[source].iloc[0])  # unrounded
    assert rows[app + 3] == tuple(GROUPED[source].iloc[1])
    assert rows[rest + 2][0] == 3 and rows[rest + 2][8].startswith("No match")


def test_workbook_without_events(tmp_path):
    write_workbook(tmp_path, 1, 1.0, 30000.0, GROUPED.iloc[:0])
    assert (tmp_path / "test_0001.xlsx").exists()


def test_numbering_with_gaps_and_unrelated_files(tmp_path):
    assert next_test_number(tmp_path) == 1
    for name in ("test_0001.xlsx", "test_0004.xlsx", "test_0009.csv", "~$test_0011.xlsx", "test_x.xlsx"):
        (tmp_path / name).write_bytes(b"keep")
    assert write_workbook(tmp_path, 1, 1.0, 30000.0, GROUPED).name == "test_0005.xlsx"
    assert (tmp_path / "test_0004.xlsx").read_bytes() == b"keep"


def test_existing_workbook_survives_a_race(tmp_path, monkeypatch):
    (tmp_path / "test_0001.xlsx").write_bytes(b"keep")
    numbers = iter([1, 2])  # the first number was taken after it was looked up
    monkeypatch.setattr("phase2_1.report.next_test_number", lambda d: next(numbers))
    assert write_workbook(tmp_path, 1, 1.0, 30000.0, GROUPED).name == "test_0002.xlsx"
    assert (tmp_path / "test_0001.xlsx").read_bytes() == b"keep"


def test_evaluation_excludes_the_41_pilot_recordings():
    assert len(PILOT_RECORDINGS) == 41 and {1877, 1878, 2000, 2200, 2452} <= PILOT_RECORDINGS
    assert not PILOT_RECORDINGS & set(EVALUATION_RECORDINGS)
    assert len(EVALUATION_RECORDINGS) == 576 - 41


def markers(*rows):
    return pd.DataFrame([dict(time_s=t, event=e, appliance=a, label=f"L{a}", valid=True) for t, e, a in rows])


def test_score_counts_correct_wrong_and_unverifiable_pairs():
    grouped = group_events(table((1, 100), (2, -100), (3, 400), (4, -400), (5, 30), (6, -30)))
    gt = markers((1, "ON", 0), (2, "OFF", 0), (3, "ON", 1), (4, "OFF", 2), (4.5, "OFF", 1), (5, "ON", 3))
    counts, true = score(grouped, gt, 0.05)
    assert (counts["groups"], counts["correct"], counts["wrong"], counts["unverifiable"]) == (3, 1, 1, 1)
    assert counts["mixed_groups"] == 1 and counts["true_pairs"] == 1 and counts["all_true_pairs"] == 2
    assert true == [dict(label="L0", correct=True)]


@needs_master
def test_run_on_1877_reads_no_labels_and_keeps_measurements(tmp_path, monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("ground-truth reader used")

    opened = []
    getitem = h5py.Group.__getitem__
    monkeypatch.setattr(NILMDataset, "__init__", refuse)
    monkeypatch.setattr(h5py.Group, "__getitem__", lambda self, key: (opened.append(key), getitem(self, key))[1])
    run.main(["1877", "--output-dir", str(tmp_path)])
    assert set(opened) == {"recordings", "recording_1877", "metadata", "voltage", "current"}

    source = run.detect_events(1877)["events"]
    source = source[~source["status"].str.startswith("Rejected")]
    rows = list(openpyxl.load_workbook(tmp_path / "test_0001.xlsx")[SHEET].iter_rows(values_only=True))
    written = sorted(r[1:7] for r in rows if isinstance(r[0], int))
    expected = sorted(source[["time_s", "event", "dp_w", "dq_var", "dirms_a", "status"]].itertuples(index=False, name=None))
    assert len(written) == len(expected)
    for got, want in zip(written, expected):
        assert (got[1], got[5]) == (want[1], want[5])
        assert [got[0], *got[2:5]] == pytest.approx([want[0], *want[2:5]], rel=1e-14)  # .xlsx keeps 16 digits
