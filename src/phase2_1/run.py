"""Command line: python -m phase2_1.run 1877 [1878 ...] [--output-dir reports/phase2_1]

Runs the unchanged Phase 2 detector on aggregate recordings (1877-2452), groups its events and writes
one test_NNNN.xlsx per recording. Reads waveforms only, never labels or markers.
"""

from __future__ import annotations

import argparse
import tempfile
from pathlib import Path

from phase2.dataset_loader import load_aggregate_recording
from phase2.disaggregation import disaggregate

from .grouping import UNASSIGNED, group_events
from .report import write_workbook

REPORTS_DIR = Path(__file__).resolve().parents[2] / "reports" / "phase2_1"


def detect_events(recording_id: int) -> dict:
    """Phase 2 event table (unrounded) and recording facts; the detector's own workbook is discarded."""
    voltage, current, fs = load_aggregate_recording(recording_id)
    with tempfile.TemporaryDirectory(prefix="p21_") as tmp:
        result = disaggregate(voltage, current, fs, Path(tmp) / "detector.xlsx", recording_id=recording_id)
    return {"events": result["events"], "duration_s": voltage.size / fs, "sampling_rate": fs,
            "mains_hz": float(result["windowing"]["estimated_frequency_hz"])}


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description="Group the Phase 2 events of aggregate recordings.")
    parser.add_argument("recording_ids", type=int, nargs="+")
    parser.add_argument("--output-dir", type=Path, default=REPORTS_DIR)
    args = parser.parse_args(argv)
    for recording_id in args.recording_ids:
        found = detect_events(recording_id)
        grouped = group_events(found["events"])
        path = write_workbook(args.output_dir, recording_id, found["duration_s"], found["sampling_rate"], grouped)
        assigned = grouped[grouped["appliance_id"] != UNASSIGNED]
        print(f"Recording {recording_id}: {len(grouped)} events, {assigned['appliance_id'].nunique()} groups, "
              f"{len(assigned)} assigned, {len(grouped) - len(assigned)} Unassigned -> {path}")


if __name__ == "__main__":
    main()
