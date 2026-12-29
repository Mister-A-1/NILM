"""Phase 2 entry point: disaggregate(voltage, current, sampling_rate, output_path).

Current status: stages 1-6 and 8-9 (validation, preprocessing, cycle features, adaptive CUSUM,
steady-state verification, differential signatures, ON/OFF events, Excel report). Stage 7
(anonymous appliance grouping) is not implemented yet, so every event's Appliance ID is "Unassigned".
The Events sheet lists Verified and Uncertain events; Rejected CUSUM candidates are only counted
in the summary (they remain in the returned "events" table for traceability).

The function takes only waveforms and a sampling rate; it has no access to labels or markers.

Final behaviour (round 5)
-------------------------
Every listed row is one event: "Verified" (exactly one clean switch with a reliable ΔP, within
max(3 W, 10 %)) or "Uncertain: <reasons>" (see the status list in events.py: transients, close or
merged switches, cancelling ON/OFF pairs with the net change, soft transitions, ramps, load wander,
boundary effects). A change without significant jump evidence that fails the soft-transition tests
is Rejected (counted in the summary only). Events are missed when they are below min ΔP (8 noise
sigmas), merged with a switch fewer than 5 cycles away (then flagged on the merged row), hidden in
slow load wander, or soft starts outside the soft-transition rules (events.py, limitations).
Appliance grouping is not part of this phase: every row is "Unassigned".

Tests: PYTHONPATH=src .venv/Scripts/python.exe -m pytest tests/phase2
Ground-truth evaluation (separate package, reads markers only after the detector ran):
PYTHONPATH=src .venv/Scripts/python.exe -m phase2_eval.evaluate --first 1878 --last 2452 --out DIR
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from .cusum import CusumConfig, detect_changes
from .events import REJECTED_PREFIX, VerifyConfig, verify_events
from .features import cycle_features
from .report import EVENT_COLUMNS, write_report
from .validation import validate_inputs

UNASSIGNED = "Unassigned"
GROUPING_NOT_IMPLEMENTED = "Not computed (grouping not implemented yet)"


def _events_sheet(events) -> pd.DataFrame:
    """One row per Verified/Uncertain event in the report's column layout."""
    shown = events[~events["status"].str.startswith(REJECTED_PREFIX)]
    return pd.DataFrame(
        {
            EVENT_COLUMNS[0]: UNASSIGNED,
            EVENT_COLUMNS[1]: shown["time_s"].round(4),
            EVENT_COLUMNS[2]: shown["event"],
            EVENT_COLUMNS[3]: shown["dp_w"].round(2),
            EVENT_COLUMNS[4]: shown["dq_var"].round(2),
            EVENT_COLUMNS[5]: shown["dirms_a"].round(4),
            EVENT_COLUMNS[6]: shown["status"],
        },
        columns=EVENT_COLUMNS,
    ).reset_index(drop=True)


def _rms(x: np.ndarray) -> float:
    return float(np.sqrt(np.mean(x**2)))


def _initial_reference(cusum_info: dict, features: pd.DataFrame) -> str:
    """Where the first steady reference began; earlier cycles were covered only by the backward pass."""
    c = cusum_info["initial_reference_cycle"]
    if c is None:
        return "none (no reference window found)"
    if c == 0:
        return "cycle 0 (0.000 s); a switch before the first complete cycle has no pre-level; one inside cycle 0-1 has an unreliable dP"
    return (f"cycle {c} ({features['time_s'].iloc[c]:.3f} s); cycles 0-{c - 1} checked by backward CUSUM only "
            "(at most one change; none before the first complete cycle)")


def disaggregate(voltage, current, sampling_rate, output_path, recording_id=None,
                 cusum_config: CusumConfig | None = None, verify_config: VerifyConfig | None = None) -> dict:
    """Run the pipeline on aggregate waveforms and write an .xlsx report.

    recording_id is optional and used only as a label in the report.
    Returns {"summary_rows", "features", "windowing", "candidates", "cusum", "events",
    "verification", "events_sheet", "output_path"}.
    """
    v, i, fs = validate_inputs(voltage, current, sampling_rate)
    features, win = cycle_features(v, i, fs)
    candidates, cusum_info = detect_changes(features["p_w"].to_numpy(), cusum_config)
    events, ver = verify_events(features, candidates, cusum_info["sigma_w"], fs, win["consistent"], verify_config)
    sheet = _events_sheet(events)

    window_check = "PASS" if win["consistent"] else "FAIL"
    dq_note = "Reported (windowing PASS)" if win["consistent"] else "Not reported (windowing FAIL)"
    summary_rows = [
        ("Recording ID", recording_id if recording_id is not None else "n/a", ""),
        ("Number of samples", int(v.size), ""),
        ("Sampling rate", fs, "Hz"),
        ("Duration", round(v.size / fs, 3), "s"),
        ("Voltage RMS", round(_rms(v), 2), "V"),
        ("Voltage min / max", f"{v.min():.2f} / {v.max():.2f}", "V"),
        ("Current RMS", round(_rms(i), 4), "A"),
        ("Current min / max", f"{i.min():.3f} / {i.max():.3f}", "A"),
        ("Mean active power P", round(float(features["p_w"].mean()), 2), "W"),
        ("Mean reactive power Q (fundamental)", round(float(features["q_var"].mean()), 2), "var"),
        ("Estimated mains frequency (zero crossings)", round(win["estimated_frequency_hz"], 3), "Hz"),
        ("Median cycle length", round(win["median_period_samples"], 2), "samples"),
        ("Complete cycles analysed", win["n_cycles"], ""),
        ("Irregular cycles (>5% from median)", win["n_irregular_cycles"], ""),
        ("Cycle windowing check", window_check, ""),
        ("P noise sigma (robust) / CUSUM k / h", f"{cusum_info['sigma_w']:.3f} / {cusum_info['k_w']:.2f} / {cusum_info['h_w']:.2f}", "W"),
        ("Initial reference start", _initial_reference(cusum_info, features), ""),
        ("Cycles not monitored (settling after alarms)", cusum_info["settling_cycles_skipped"],
         "cycles (CUSUM paused; scanned for jumps)"),
        ("CUSUM candidates", cusum_info["n_candidates"], ""),
        ("Detected events", len(sheet), ""),
        ("Verified / Uncertain events", f"{ver['n_verified']} / {ver['n_uncertain']}", ""),
        ("Rejected candidates (not listed)", ver["n_rejected"], ""),
        ("ΔQ reliability", dq_note, ""),
        ("Anonymous appliance groups", GROUPING_NOT_IMPLEMENTED, ""),
    ]
    path = write_report(output_path, summary_rows, sheet)
    return {
        "summary_rows": summary_rows, "features": features, "windowing": win, "candidates": candidates,
        "cusum": cusum_info, "events": events, "verification": ver, "events_sheet": sheet, "output_path": path,
    }
