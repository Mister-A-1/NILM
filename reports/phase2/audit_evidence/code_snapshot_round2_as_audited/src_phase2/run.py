"""Command line: python -m phase2.run 1877 [--output reports/phase2/recording_1877.xlsx]"""

from __future__ import annotations

import argparse
from pathlib import Path

from .dataset_loader import load_aggregate_recording
from .disaggregation import disaggregate

REPORTS_DIR = Path(__file__).resolve().parents[2] / "reports" / "phase2"


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description="Run the Phase 2 pipeline on one aggregate recording.")
    parser.add_argument("recording_id", type=int)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    output = args.output or REPORTS_DIR / f"recording_{args.recording_id:04d}.xlsx"
    voltage, current, fs = load_aggregate_recording(args.recording_id)
    result = disaggregate(voltage, current, fs, output, recording_id=args.recording_id)
    for field, value, unit in result["summary_rows"]:
        print(f"{field:45s} {value} {unit}")
    print(f"Report: {result['output_path']}")


if __name__ == "__main__":
    main()
