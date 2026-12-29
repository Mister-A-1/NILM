from pathlib import Path

import numpy as np
import pytest
from openpyxl import load_workbook
from p2_synth import sine_pair

import phase2
from phase2.dataset_loader import MASTER_PATH, load_aggregate_recording
from phase2.disaggregation import disaggregate
from phase2.report import EVENT_COLUMNS, EVENTS_SHEET, SUMMARY_SHEET

needs_master = pytest.mark.skipif(not MASTER_PATH.exists(), reason="master dataset not present")

# Tokens that would indicate access to ground truth (labels, switching markers, appliance groups).
FORBIDDEN = ("appliances", "on_indices", "off_indices", "APPLIANCES_GROUP", "APPLIANCE_ON", "APPLIANCE_OFF",
             '"labels"', "'labels'", ".recording(", ".metadata(")


# ---------- loader ----------

@pytest.mark.parametrize("rid", [1, 1876, 2453, 0, -5])
def test_loader_rejects_non_aggregate_ids(rid):
    with pytest.raises(ValueError, match="not an aggregate"):
        load_aggregate_recording(rid)


@pytest.mark.parametrize("rid", [True, 1877.0, "1877"])
def test_loader_rejects_non_integer_ids(rid):
    with pytest.raises(TypeError):
        load_aggregate_recording(rid)


@needs_master
def test_loader_bit_exact_against_phase1_loader():
    from nilm_data.loader import NILMDataset

    v, i, fs = load_aggregate_recording(1877)
    with NILMDataset(MASTER_PATH) as ds:
        v_ref, i_ref = ds.waveforms("recording_1877")
    assert v.dtype == v_ref.dtype == np.float64 and i.dtype == i_ref.dtype
    assert v.tobytes() == v_ref.tobytes() and i.tobytes() == i_ref.tobytes()
    assert fs == 30000.0 and v.size == 300000


def test_phase2_sources_do_not_touch_ground_truth():
    for path in Path(phase2.__file__).parent.glob("*.py"):
        text = path.read_text(encoding="utf-8")
        hits = [tok for tok in FORBIDDEN if tok in text]
        assert not hits, f"{path.name} references ground-truth tokens: {hits}"


# ---------- report / pipeline ----------

def test_disaggregate_writes_two_sheet_report(tmp_path):
    v, i, fs = sine_pair(seconds=1.0, phi_deg=30)
    v0, i0 = v.copy(), i.copy()
    out = tmp_path / "sub" / "r.xlsx"
    result = disaggregate(v, i, fs, out, recording_id="synthetic")
    assert np.array_equal(v, v0) and np.array_equal(i, i0)
    wb = load_workbook(out)
    assert wb.sheetnames == [SUMMARY_SHEET, EVENTS_SHEET]
    summary = {row[0]: row[1] for row in wb[SUMMARY_SHEET].iter_rows(min_row=2, values_only=True)}
    assert summary["Recording ID"] == "synthetic"
    assert summary["Number of samples"] == 30000
    assert summary["Sampling rate"] == 30000
    assert summary["Duration"] == pytest.approx(1.0)
    assert summary["Voltage RMS"] == pytest.approx(120, rel=1e-3)
    assert summary["Cycle windowing check"] == "PASS"
    assert summary["Detected events"] == 0  # constant load: no switching events
    assert "grouping not implemented" in summary["Anonymous appliance groups"]
    events_header = next(wb[EVENTS_SHEET].iter_rows(max_row=1, values_only=True))
    assert list(events_header) == EVENT_COLUMNS
    assert wb[EVENTS_SHEET].max_row == 1  # header only: no events invented
    assert result["output_path"] == out


def test_report_requires_xlsx(tmp_path):
    v, i, fs = sine_pair(seconds=0.5)
    with pytest.raises(ValueError, match="xlsx"):
        disaggregate(v, i, fs, tmp_path / "r.csv")
