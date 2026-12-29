"""Phase 2 ground-truth evaluation (separate from the detector).

This package compares the events reported by phase2.disaggregate() with the appliance ON/OFF
markers stored in the Phase 1 master file. It is the only Phase 2 code that reads ground truth,
and it does so through the Phase 1 reader (nilm_data.loader.NILMDataset, read-only) *after* the
detector has produced its events. Nothing in src/phase2 imports this package.

Modules
-------
- ground_truth: per-recording markers (sample index, time, direction) with validity flags.
- matching: one-to-one, same-direction matching of detections to markers within a tolerance.
- evaluate: runs the detector on aggregate recordings, matches, and writes CSV metrics (CLI).

Run (from the project root):
    PYTHONPATH=src .venv/Scripts/python.exe -m phase2_eval.evaluate --first 1878 --last 2452 --out DIR
Tests: PYTHONPATH=src .venv/Scripts/python.exe -m pytest tests/phase2/test_p2_eval.py
"""
